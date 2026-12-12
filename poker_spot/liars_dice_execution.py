"""Opt-in Dice dispatch using the existing service's shared admission slot."""
import asyncio
import json
import os
from pathlib import Path
import sys
from time import monotonic

from .dice_strategy_tool import NAME as STRATEGY, StrategyInput, StrategyOutput
from .execution import CalculationError, Runner
from .liars_dice_tool import AnalysisOutput, MAX_OUTPUT_BYTES, NAME, prepare


class DiceRunner(Runner):
    liars_dice = True

    def __init__(self, timeout=20, rate=30, *, turn_pilot=False, dice_strategy=False):
        self.dice_strategy = dice_strategy
        super().__init__(min(timeout, 20), min(rate, 30), turn_pilot=turn_pilot)

    async def run(self, name, arguments):
        strategy = self.dice_strategy and name == STRATEGY
        if name != NAME and not strategy:
            return await super().run(name, arguments)
        try:
            args = StrategyInput.model_validate(arguments).model_dump() if strategy else prepare(arguments)
        except (ValueError, TypeError):
            raise CalculationError('invalid_input', 'Invalid Dice analysis arguments; check the tool schema') from None
        now = monotonic()
        while self.starts and self.starts[0] < now-60:
            self.starts.popleft()
        if len(self.starts) >= self.rate:
            raise CalculationError('rate_limited', 'Service calculation allowance exhausted; retry after one minute')
        if self.busy:
            raise CalculationError('busy', 'One calculation is already running; retry later')
        self.busy = True
        self.starts.append(now)
        try:
            return await self._run_dice(args, strategy)
        finally:
            self.busy = False

    async def _run_dice(self, args, strategy=False):
        process = None
        started = monotonic()
        try:
            async with asyncio.timeout(min(self.timeout, 20)):
                env = {k: v for k, v in os.environ.items() if k.upper() in {
                    'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP'}}
                env.update(OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1')
                spawn = asyncio.create_task(asyncio.create_subprocess_exec(
                    sys.executable, '-I', str(Path(__file__).with_name('liars_dice_worker.py')),
                    STRATEGY if strategy else NAME,
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL, env=env))
                try:
                    process = await asyncio.shield(spawn)
                except BaseException:
                    # Once launched the child must be assigned and reaped even on cancellation.
                    process = await spawn
                    raise
                body = json.dumps(args, allow_nan=False, separators=(',', ':')).encode()
                if len(body) > 16_384:
                    raise CalculationError('invalid_input', 'Dice request exceeds body budget')
                process.stdin.write(body)
                await process.stdin.drain()
                process.stdin.close()
                # Allow the worker's terminating newline and read one extra byte as an oversize sentinel.
                output = bytearray()
                while chunk := await process.stdout.read(MAX_OUTPUT_BYTES+2-len(output)):
                    output.extend(chunk)
                    if len(output) > MAX_OUTPUT_BYTES+1:
                        raise CalculationError('output_limit', 'Dice worker exceeded output budget')
                await process.wait()
                if process.returncode:
                    raise CalculationError('worker_failed', 'Dice worker stopped by resource limit or internal error')
                data = json.loads(output)
                if 'error' in data:
                    raise CalculationError(data['error']['code'], data['error']['message'])
                measurement = data['measurement']
                if sys.platform == 'linux' and (
                        measurement['limits'] != {'cpu_seconds': [20, 20], 'address_space_bytes': [384*1024**2]*2}
                        or measurement['budget_enforced'] is not True
                        or not 0 < measurement['worker_cpu_seconds'] <= 20
                        or not 0 < measurement['memory_bytes']['VmHWM'] <= measurement['memory_bytes']['VmPeak']
                        <= 384*1024**2):
                    raise CalculationError('resource_limit', 'Dice worker budget receipt failed')
                result = {**data['result'], 'execution': dict(measurement, parent_wall_seconds=monotonic()-started)}
                (StrategyOutput if strategy else AnalysisOutput).model_validate(result)
                return result
        except TimeoutError:
            raise CalculationError('timeout', 'Dice calculation exceeded its wall-clock limit') from None
        except (BrokenPipeError, ConnectionResetError):
            raise CalculationError('worker_failed', 'Dice worker stopped before reading its request') from None
        except (ValueError, KeyError, TypeError):
            raise CalculationError('worker_failed', 'Invalid Dice worker response') from None
        finally:
            if process is not None and process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                await process.wait()
