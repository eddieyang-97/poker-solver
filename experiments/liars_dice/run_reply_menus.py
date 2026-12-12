"""Full-rule bounds for reply menu candidates with a common opening and suffix."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter, process_time

import numpy as np

from prefix_bounds import frontier, scores
from run_fixed_strategy import peak_memory
from run_prefix_bounds import PrefixPolicy, check_order, load_targets, read_replies
from train_defense import source_hashes
from train_menus import PAIRED, SCHEDULE
from verify_prefix import replay


def load_menus(folder):
    profile, policy, digest, _, openings, replies, _ = load_targets(PAIRED)
    report = json.loads((folder/'menus.json').read_bytes())
    if report['policy_sha256'] != digest or set(report['runs']) != {f'{k}-{n}' for k, n in SCHEDULE}:
        raise ValueError('Unexpected policy or incomplete schedule')
    targets = {'control': replies['revealed8']}
    for key, row in report['runs'].items():
        targets[key] = read_replies(folder/f'{key}.npz', row['sha256'], report['openings'], replies['original'])
    return profile, policy, openings['opening144'], targets, report


def evaluate(folder):
    start, cpu = perf_counter(), process_time()
    profile, policy, opening, targets, training = load_menus(folder)
    prior = np.asarray(profile.game.prior)
    root = profile.game.actions(())
    control = json.loads((PAIRED/'bounds.json').read_bytes())['targets']['opening144_revealed8']
    report = dict(opening='opening144', policy_sha256=training['policy_sha256'],
                  sources_lf=source_hashes(('run_reply_menus.py', 'prefix_bounds.py', 'verify_prefix.py',
                                           'train_menus.py', 'run_prefix_bounds.py', 'run_profile_response.py')),
                  opening_sha256=sha256((PAIRED/'opening144.npy').read_bytes()).hexdigest(),
                  targets={k: {} for k in targets})

    # Seat one's best response depends on the unchanged seat-zero policy.
    # Recompute it independently before reusing it across the seven targets.
    control_model = PrefixPolicy(policy, opening, targets['control'])
    order = np.argsort(-(prior @ opening), kind='stable')
    selected = [root[i] for i in order[:16]]
    report['deep_openings'] = selected
    for reveal, label in ((False, 'lower'), (True, 'upper')):
        seat1 = replay(control_model, 1, reveal, selected)
        if abs(seat1-control[label][1]) > 1e-11:
            raise ArithmeticError('Opponent response changed under a fixed opening and suffix')
        values = frontier(profile, 0, reveal)
        for key, rows in targets.items():
            result = report['targets'][key]
            one, two = scores(profile, (), prior, rows, values, deepen=True)
            check_order(one, two, reveal)
            seat0 = float(prior @ two.max(axis=1))
            result[label] = [seat0, seat1]
            result[f'nashconv_{label}'] = seat0+seat1
            best = np.bincount(two.argmax(axis=1), weights=prior, minlength=len(root))
            result[f'{label}_attack_openings'] = {str(a): float(w) for a, w in zip(root, best, strict=True) if w}
            if not reveal:
                ev = float(prior @ (one*opening).sum(axis=1))
                result['profile_ev'] = [ev, -ev]
            else:
                expected = (control['upper'][0] if key == 'control' else
                            training['runs'][key]['trace'][-1]['upper'])
                if abs(expected-seat0) > 1e-11:
                    raise ArithmeticError('Training and replay disagree')
                result['width'] = result['nashconv_upper']-result['nashconv_lower']
                for value, lower, upper in zip(result['profile_ev'], result['lower'], result['upper'], strict=True):
                    if not -1-1e-11 <= value <= lower+1e-11 <= upper+2e-11 <= 1+3e-11:
                        raise ArithmeticError('Inconsistent response bounds')
                print(key, result['nashconv_lower'], result['nashconv_upper'], flush=True)
        del values

    best_key = min(targets, key=lambda k: report['targets'][k]['nashconv_upper'])
    model = PrefixPolicy(policy, opening, targets[best_key])
    report['verified'] = best_key
    for reveal, label in ((False, 'lower'), (True, 'upper')):
        response = replay(model, 0, reveal, selected)
        np.testing.assert_allclose(response, report['targets'][best_key][label][0], rtol=0, atol=1e-11)
        report[f'replay_{label}'] = response
    report.update(cpu_seconds=process_time()-cpu, wall_seconds=perf_counter()-start, peak=peak_memory())
    (folder/'comparison.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n', newline='\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, required=True)
    evaluate(parser.parse_args().out_dir)
