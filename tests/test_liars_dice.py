from copy import deepcopy
from dataclasses import asdict
from itertools import product
import asyncio
import json
from pathlib import Path
import random
import socket
import sys
from threading import Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import numpy as np
import uvicorn

from poker_spot.auth import Settings
from poker_spot.dice_strategy import study
from poker_spot.dice_strategy_tool import NAME as STRATEGY, StrategyOutput
from poker_spot.execution import CalculationError, Runner
from poker_spot.http_server import create_app, create_hosted_turn_pilot_app
from poker_spot.liars_dice import ARTIFACT, FrozenModel, ModelUnavailable, describe_bid, load_model
from poker_spot.liars_dice_execution import DiceRunner
from poker_spot.liars_dice_tool import MAX_OUTPUT_BYTES, MODEL_ID, NAME

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT/'experiments'/'liars_dice'
TOKEN = 'local-test-only-' * 4


def bid(quantity, face=4, mode='fly'):
    return dict(quantity=quantity, face=face, mode=mode)


def request(history=(), hand=(1, 1, 2, 3, 5), diagnostics=False):
    return {'history': list(history), 'hero_seat': len(history)%2, 'hero_hand': list(hand),
            'model_id': MODEL_ID, 'include_posterior': diagnostics}


def longest_history():
    model = load_model()
    paths = [()] * len(model.bids)
    for action in sorted(range(len(paths)), key=lambda i: (
            2*int(model.bids[i, 0])+3*int(model.bids[i, 2]), int(model.bids[i, 1]))):
        if model.legal[0, action+1] and not paths[action]:
            paths[action] = (action,)
        if paths[action]:
            for successor in model.raises[action+1]:
                if len(paths[action])+1 > len(paths[successor]):
                    paths[successor] = (*paths[action], successor)
    return [describe_bid(model.bids[a]) for a in max(paths, key=len)]


class FrozenDiceTests(unittest.TestCase):
    def test_runtime_artifact_and_strict_model_identity(self):
        data = ARTIFACT.read_bytes()
        with self.assertRaises(ModelUnavailable):
            FrozenModel(data+b'changed')
        with patch('poker_spot.liars_dice.ARTIFACT', ARTIFACT.with_name('absent.npz')):
            load_model.cache_clear()
            with self.assertRaises(ModelUnavailable):
                load_model()
        model = load_model()
        for invalid in ({'model_id': MODEL_ID[:-1]+'1'}, {'hero_seat': False},
                        {'hero_hand': [True, 2, 3, 4, 5]}, {'history': [bid(3)]*151},
                        {'opponent_hand': [1]*5}, {'include_posterior': 1}):
            with self.assertRaises(ValueError):
                model.analyze(request() | invalid)
        original = model.analyze(request([bid(5)]))
        self.assertIsNone(original['posterior']['probabilities'])
        original['legal_actions'].clear()
        self.assertTrue(model.analyze(request([bid(5)]))['legal_actions'])
        self.assertEqual(load_model.cache_info().currsize, 1)

    def test_exact_prior_matches_7776_raw_rolls(self):
        def own_count(dice, face, mode):
            if len(set(dice)) == 1 and (dice[0] == face or dice[0] == 1 and mode == 'fly'):
                return 7
            count = sum(d == face or (mode == 'fly' and d == 1) for d in dice)
            return 6 if mode == 'fly' and face != 1 and count == 5 else count

        histories = ([bid(6)], [bid(5), bid(4, 4, 'zhai')], [bid(5), bid(4, 4, 'zhai'), bid(6)])
        model = load_model()
        for h, dice in zip(histories, ((1, 4, 1, 4, 1), (4,)*5, (1,)*5), strict=True):
            q, face, mode = (h[-1][k] for k in ('quantity', 'face', 'mode'))
            own = own_count(dice, face, mode)
            wins = sum(own+own_count(roll, face, mode) >= q for roll in product(range(1, 7), repeat=5))
            challenge = model.analyze(request(h, dice))['challenge']
            self.assertEqual(challenge['own_contribution'], own)
            self.assertEqual(challenge['prior_truth_probability'], wins/7776)

    def test_research_parity_full_histories_and_private_input_isolation(self):
        sys.path.insert(0, str(RESEARCH))
        try:
            from streaming_analysis import Analyzer

            ref = Analyzer((RESEARCH/'outputs'/'analysis-model.json').read_bytes())
        finally:
            sys.path.remove(str(RESEARCH))
        compiled = load_model()
        rng = random.Random(50001)
        paths = [[], [bid(4)], [bid(3), bid(2, 4, 'zhai'), bid(4)], [bid(14, 1, 'zhai')]]
        for trial in range(42):
            history = ()
            for _ in range(trial % 12 + 1):
                raises = [a for a in ref.game.actions(history) if a >= 0]
                if not raises:
                    break
                chosen = raises[0] if trial%3 == 0 else rng.choice(raises)
                history += (chosen,)
            paths.append([asdict(ref.game.bids[a]) for a in history])
        supported = set()
        for h in paths:
            payload = request(h, tuple(rng.choices(range(1, 7), k=5)), diagnostics=True)
            expected = ref.analyze(payload['hero_hand'], payload['hero_seat'], h, MODEL_ID)
            actual = compiled.analyze(payload)
            self.assertEqual(actual['status'], expected['status'])
            self.assertEqual(actual['legal_actions'], expected['legal_actions'])
            posterior = actual['posterior']['probabilities']
            if posterior is None:
                self.assertIsNone(expected['opponent_posterior'])
            else:
                supported.add(payload['hero_seat'])
                np.testing.assert_allclose(posterior, expected['opponent_posterior'], rtol=0, atol=1e-12)
            if h:
                for key, value in expected['challenge'].items():
                    if value is None:
                        self.assertIsNone(actual['challenge'][key])
                    else:
                        self.assertAlmostEqual(actual['challenge'][key], value, places=12)
            self.assertIsNone(actual['gto_recommendation'])
        self.assertEqual(supported, {0, 1})
        first, second = [bid(4)], [bid(3), bid(2, 4, 'zhai'), bid(4)]
        one = compiled.analyze(request(first, diagnostics=True))
        two = compiled.analyze(request(second, diagnostics=True))
        self.assertEqual(one['challenge']['prior_truth_probability'], two['challenge']['prior_truth_probability'])
        self.assertNotEqual(one['posterior']['probabilities'], two['posterior']['probabilities'])
        self.assertEqual(two['posterior'], compiled.analyze(request(second, (2, 3, 4, 5, 6), True))['posterior'])


class StrategyTests(unittest.TestCase):
    def test_every_saved_frequency_and_gate(self):
        model = load_model()
        measured = 0
        for name in ('open-120000', 'ordinary-120000', 'switch-65536'):
            report = json.loads((RESEARCH/'outputs'/'refined-decisions'/f'{name}.json').read_bytes())
            history = [describe_bid(model.bids[a]) for a in report['history']]
            rows = report['private_rows']
            for index, hand in enumerate(model.hands):
                output = study(dict(hero_hand=list(reversed(hand)), history=history, hero_seat=len(history)%2))
                self.assertEqual(output['scope'], 'single_reply')
                self.assertEqual(output['reply_nashconv'], report['continuation_nashconv'])
                self.assertEqual(output['hand_regret'], rows['regrets'][index])
                expected = [dict(move=({'action': 'challenge'} if a == -1 else describe_bid(model.bids[a])),
                                 probability=prob)
                            for a, prob in zip(report['root_actions'], rows['probabilities'][index], strict=True) if prob]
                expected.sort(key=lambda x: -x['probability'])
                self.assertEqual(output['frequencies'], expected)
                StrategyOutput.model_validate(dict(output, execution=dict(
                    platform='win32', limits=None, budget_enforced=False, worker_wall_seconds=0., parent_wall_seconds=0.)))
                measured = max(measured, len(json.dumps(output).encode()))
        self.assertLess(measured, MAX_OUTPUT_BYTES-1024)

    def test_exact_history_and_challenge_boundary(self):
        args = dict(hero_hand=[2]*5, hero_seat=1, history=[bid(3), bid(2, 4, 'zhai'), bid(4)])
        self.assertIsNone(study(args)['frequencies'])
        self.assertEqual(study(dict(args, history=[bid(7)]))['status'], 'abstain')
        self.assertEqual(study(dict(args, history=[bid(8)]))['scope'], 'certain_challenge')
        with patch('poker_spot.dice_strategy.ARTIFACT', ARTIFACT):
            with self.assertRaises(ModelUnavailable):
                study(args)


class DiceTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_official_sdk_discovery_worker_and_error(self):
        await self.check_transport(False)

    async def test_strategy_sdk(self):
        await self.check_transport(True)

    async def check_transport(self, strategy):
        sock = socket.socket()
        self.addCleanup(sock.close)
        sock.bind(('127.0.0.1', 0))
        url = f'http://127.0.0.1:{sock.getsockname()[1]}/mcp'
        server = uvicorn.Server(uvicorn.Config(create_app(Settings(local_token=TOKEN), liars_dice=True, dice_strategy=strategy),
                                              log_level='warning', ws='none'))
        thread = Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
        thread.start()

        def stop():
            server.should_exit = True
            thread.join(10)
            self.assertFalse(thread.is_alive())

        self.addCleanup(stop)
        until = monotonic()+8
        while not server.started and monotonic() < until:
            sleep(.02)
        self.assertTrue(server.started)
        import httpx

        async with httpx.AsyncClient(headers={'Authorization': f'Bearer {TOKEN}'}, timeout=24) as http_client:
            async with streamable_http_client(url, http_client=http_client) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    names = {tool.name for tool in (await session.list_tools()).tools}
                    expected = {'solve_river', 'evaluate_river_call', NAME}
                    if strategy:
                        self.assertEqual(names, expected | {STRATEGY})
                        for history, scope in (([], 'single_reply'), ([bid(4)], 'single_reply'),
                                               ([bid(3), bid(2, 4, 'zhai')], 'single_reply'),
                                               ([bid(3)], 'unsupported_history'), (longest_history(), 'certain_challenge')):
                            args = dict(hero_hand=[1, 1, 2, 3, 5], history=history, hero_seat=len(history)%2)
                            call = await session.call_tool(STRATEGY, args)
                            self.assertFalse(call.isError, call.content)
                            data = call.structuredContent
                            self.assertEqual(data['scope'], scope)
                            self.assertEqual(data, json.loads(call.content[0].text))
                            if sys.platform == 'linux':
                                self.assertTrue(data['execution']['budget_enforced'])
                            print('STRATEGY_SDK', len(history), data['execution'], flush=True)
                        for invalid in (dict(args, hero_seat=1), dict(args, opponent_hand=[1]*5),
                                        dict(args, history=[bid(2)], hero_seat=1)):
                            self.assertTrue((await session.call_tool(STRATEGY, invalid)).isError)
                        return
                    self.assertEqual(names, expected)
                    timings = []
                    for args, status in ((request(), 'ok'), (request([bid(5)]), 'ok'),
                                         (request([bid(3), bid(2, 4, 'zhai')]), 'ok'),
                                         (request([bid(14, 1, 'zhai')], diagnostics=True), 'zero_model_support'),
                                         (request([bid(5)]), 'ok')):
                        started = monotonic()
                        result = await session.call_tool(NAME, args)
                        self.assertFalse(result.isError)
                        self.assertEqual(result.structuredContent['status'], status)
                        self.assertEqual(result.structuredContent, json.loads(result.content[0].text))
                        self.assertIsNone(result.structuredContent['gto_recommendation'])
                        timings.append({'bids': len(args['history']), 'status': status,
                                        'client_wall_seconds': monotonic()-started,
                                        'structured_bytes': len(json.dumps(result.structuredContent).encode()),
                                        'worker': result.structuredContent['execution']})
                    print('DICE_LOCAL_SDK '+json.dumps(timings, sort_keys=True), flush=True)
                    result = await session.call_tool(NAME, request([bid(2)]))
                    self.assertTrue(result.isError)
                    self.assertEqual(result.structuredContent['error']['code'], 'invalid_input')

    async def test_shared_admission_timeout_recovery_and_maximum_history(self):
        self.assertEqual(len(longest_history()), 150)
        args = request(longest_history(), diagnostics=True)
        disabled = Runner()
        with self.assertRaises(CalculationError) as error:
            await disabled.run(NAME, args)
        self.assertEqual(error.exception.code, 'invalid_input')
        runner = DiceRunner(timeout=.001)
        task = asyncio.create_task(runner.run(NAME, args))
        await asyncio.sleep(0)
        with self.assertRaises(CalculationError) as error:
            await runner.run('evaluate_river_call', {
                'board': 'Ks9s5hTdTs', 'hero_hand': 'KdQd', 'villain_betting_range': 'AsJh',
                'pot': 505, 'bet': 450})
        self.assertEqual(error.exception.code, 'busy')
        with self.assertRaises(CalculationError) as error:
            await task
        self.assertEqual(error.exception.code, 'timeout')
        self.assertFalse(runner.busy)
        runner.timeout = 20
        output = await runner.run(NAME, deepcopy(args))
        self.assertEqual(len(output['input']['history']), 150)
        self.assertLess(len(json.dumps(output, allow_nan=False).encode()), MAX_OUTPUT_BYTES)
        sample = output['execution']
        self.assertLess(sample['parent_wall_seconds'], 20)
        if sys.platform == 'linux':
            self.assertEqual(sample['limits']['address_space_bytes'], [384 * 1024**2]*2)
            self.assertEqual(sample['limits']['cpu_seconds'], [20, 20])
            self.assertLess(sample['memory_bytes']['VmPeak'], 384 * 1024**2)
            self.assertLess(sample['worker_cpu_seconds'], 20)
        print('DICE_MAX_HISTORY_WORKER '+json.dumps(sample, sort_keys=True), flush=True)

    def test_hosted_opt_in_requires_render_oauth(self):
        with patch.dict('os.environ', {'POKER_MODE': 'local', 'POKER_LIARS_DICE_V1': '1'}, clear=True):
            with self.assertRaisesRegex(ValueError, 'requires Render Linux'):
                create_hosted_turn_pilot_app()

    def test_existing_hosted_factory_remains_unchanged_and_dice_requires_auth(self):
        from starlette.testclient import TestClient

        settings = Settings(resource='https://poker.example/mcp', issuer='https://issuer.example/',
                            jwks_url='https://issuer.example/keys', subjects=frozenset({'owner'}))
        with patch.dict('os.environ', {'POKER_MODE': 'hosted', 'RENDER': 'true'}, clear=True), \
                patch('poker_spot.http_server.sys.platform', 'linux'), \
                patch.object(Settings, 'from_env', return_value=settings):
            original = create_hosted_turn_pilot_app()
            with patch.dict('os.environ', {'POKER_LIARS_DICE_V1': '1'}):
                opted_in = create_hosted_turn_pilot_app()
                self.assertFalse(getattr(create_app(settings).state.runner, 'liars_dice', False))
            with patch.dict('os.environ', {'POKER_LIARS_DICE_V1': '1', 'POKER_DICE_STRATEGY_V1': '1'}):
                strategy_app = create_hosted_turn_pilot_app()
            with TestClient(strategy_app, base_url='https://poker.example') as client:
                self.assertEqual(client.get('/health').json()['additional_tools'], [NAME, STRATEGY])
                self.assertEqual(client.post('/mcp', json={}).status_code, 401)
            with TestClient(opted_in, base_url='https://poker.example') as client:
                self.assertFalse(getattr(original.state.runner, 'liars_dice', False))
                self.assertTrue(client.app.state.runner.turn_pilot)
                self.assertEqual(client.get('/health').json()['additional_tools'], [NAME])
                refused = client.post('/mcp', json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
                self.assertEqual(refused.status_code, 401)


if __name__ == '__main__':
    unittest.main()
