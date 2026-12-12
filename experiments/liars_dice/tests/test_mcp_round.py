import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from game import Game
from opening_audit import OpeningAudit

OUT = BASE/'outputs'
POLICY = OUT/'native-training'/'native-linear-490221.npz'
AUDIT = OUT/'opening-audit'/'open-120000.json'


class StdioDiceTests(unittest.TestCase):
    def test_real_sdk_discovery_and_calls(self):
        fingerprint = sha256(POLICY.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, 'exact loaded model'):
            OpeningAudit.load(Game(), AUDIT, '0'*64)
        asyncio.run(self.call_tool(fingerprint))

    async def call_tool(self, expected):
        args = [str(BASE/'mcp_round.py'), '--policy', str(POLICY), '--opening-audit', str(AUDIT)]
        if sys.platform == 'linux':
            limits = ('import resource, runpy, sys; from pathlib import Path; '
                      'resource.setrlimit(resource.RLIMIT_AS, (384*2**20, 384*2**20)); '
                      'resource.setrlimit(resource.RLIMIT_CPU, (20, 20)); '
                      'sys.argv = sys.argv[1:]; sys.path.insert(0, str(Path(sys.argv[0]).parent)); '
                      'runpy.run_path(sys.argv[0], run_name="__main__")')
            args = ['-c', limits, *args]
        params = StdioServerParameters(
            command=sys.executable, args=args,
            env={**os.environ, 'OPENBLAS_NUM_THREADS': '1', 'PYTHONDONTWRITEBYTECODE': '1'},
        )
        name = 'solve_liars_dice_round'
        async with asyncio.timeout(20 if sys.platform == "linux" else 30):
            async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                self.assertEqual([tool.name for tool in tools], [name])
                request = {'hero_hand': [1, 1, 2, 3, 5], 'hero_seat': 0, 'history': []}
                call = await session.call_tool(name, {'request': request})
                self.assertFalse(call.isError, call.content)
                result = call.structuredContent
                self.assertEqual(result['policy_sha256'], expected)
                self.assertEqual(result['strategy']['method'], 'single_strategic_reply')
                self.assertTrue(result['strategy']['precomputed'])
                self.assertEqual(result['strategy']['status'], 'computed')
                self.assertEqual(len(result['actions']), 144)
                bid = next(a for a in result['actions'] if (a['quantity'], a['face'], a['mode']) == (3, 2, 'fly'))
                self.assertEqual(bid['own_contribution'], 3)
                self.assertAlmostEqual(bid['model_truth_probability'], 1.)
                self.assertAlmostEqual(sum(row['strategy_probability'] for row in result['actions']), 1.)
                report = json.loads(AUDIT.read_bytes())
                failed = next(i for i, regret in enumerate(report['private_rows']['regrets']) if regret > .02)
                opening = await session.call_tool(name, {'request': {**request, 'hero_hand': list(Game().hands[failed])}})
                self.assertFalse(opening.isError, opening.content)
                opening_data = opening.structuredContent
                self.assertEqual(opening_data['strategy']['status'], 'abstain')
                self.assertTrue(all(row['strategy_probability'] is None for row in opening_data['actions']))
                forced = {'hero_hand': [6]*5, 'hero_seat': 1,
                          'history': [{'quantity': 14, 'face': 6, 'mode': 'zhai'}]}
                call = await session.call_tool(name, {'request': forced})
                self.assertFalse(call.isError, call.content)
                endgame = call.structuredContent
                self.assertEqual(endgame['strategy']['method'], 'full_history_suffix')
                challenge, = endgame['actions']
                self.assertAlmostEqual(challenge['fair_prior_truth_probability'], 1/7776, places=14)
                rejected = await session.call_tool(name, {'request': {**request, 'hero_seat': 1}})
                self.assertTrue(rejected.isError)
                leaked = await session.call_tool(name, {'request': {**request, 'opponent_hand': [6]*5}})
                self.assertTrue(leaked.isError)


if __name__ == '__main__':
    unittest.main()
