"""One credential-free analysis per process, with kernel limits before imports."""
import json
from pathlib import Path
import sys
from time import monotonic


def main():
    started = monotonic()
    limits = None
    if sys.platform == 'linux':
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
        resource.setrlimit(resource.RLIMIT_AS, (384*1024**2, 384*1024**2))
        limits = {'cpu_seconds': list(resource.getrlimit(resource.RLIMIT_CPU)),
                  'address_space_bytes': list(resource.getrlimit(resource.RLIMIT_AS))}
    elif sys.platform != 'win32':
        print(json.dumps({'error': {'code': 'unsupported', 'message': 'Linux worker limits are unavailable'}}))
        return
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from poker_spot.liars_dice import HistoryError, ModelUnavailable, load_model
    from poker_spot.liars_dice_tool import MAX_OUTPUT_BYTES

    try:
        body = sys.stdin.buffer.read(16_385)
        if len(body) > 16_384:
            raise ValueError('Request exceeds body budget')
        args = json.loads(body)
        from poker_spot.dice_strategy_tool import NAME as STRATEGY
        if sys.argv[1:] == [STRATEGY]:
            from poker_spot.dice_strategy import study
            result = study(args)
        else:
            result = load_model().analyze(args)
        encoded = json.dumps(result, allow_nan=False, separators=(',', ':'))
        measurement = {'platform': sys.platform, 'limits': limits, 'budget_enforced': limits is not None,
                       'worker_wall_seconds': monotonic()-started}
        if sys.platform == 'linux':
            usage = resource.getrusage(resource.RUSAGE_SELF)
            measurement['worker_cpu_seconds'] = usage.ru_utime+usage.ru_stime
            measurement['memory_bytes'] = {k: int(v.split()[0])*1024
                                           for line in Path('/proc/self/status').read_text().splitlines()
                                           for k, _, v in [line.partition(':')] if k in ('VmPeak', 'VmHWM')}
        response = '{"result":'+encoded+',"measurement":'+json.dumps(measurement, allow_nan=False)+'}'
        if len(response.encode()) > MAX_OUTPUT_BYTES:
            print(json.dumps({'error': {'code': 'output_limit', 'message': 'Dice analysis exceeds output budget'}}))
        else:
            print(response)
    except ModelUnavailable:
        print(json.dumps({'error': {'code': 'model_unavailable', 'message': 'Frozen Dice model unavailable'}}))
    except HistoryError as exc:
        print(json.dumps({'error': {'code': 'invalid_input', 'message': str(exc)}}))
    except MemoryError:
        print(json.dumps({'error': {'code': 'resource_limit', 'message': 'Worker address-space limit reached'}}))
    except (ValueError, TypeError, KeyError):
        print(json.dumps({'error': {'code': 'invalid_input', 'message': 'Invalid Dice analysis arguments'}}))


if __name__ == '__main__':
    main()
