"""Restore only the old third decision while holding the new opening fixed."""
import argparse
import json
from pathlib import Path
from time import perf_counter, process_time

import numpy as np

from prefix_bounds import frontier, reply_scores
from run_fixed_strategy import peak_memory
from run_third import ThirdPolicy, load_third
from verify_prefix import replay
from train_defense import source_hashes


def ablate(folder):
    start, cpu = perf_counter(), process_time()
    profile, model, training = load_third(folder)
    evaluation = json.loads((folder/'evaluation.json').read_bytes())
    if evaluation['sha256'] != training['sha256']:
        raise ValueError('Mismatched third-decision evaluation')
    control = ThirdPolicy(model.base, model.opening, model.replies, {})
    prior = np.asarray(profile.game.prior)
    bids = training['openings']
    report = dict(sha256=training['sha256'], replies_sha256=evaluation['replies_sha256'],
                  sources_lf=source_hashes(('ablate_third.py', 'run_third.py', 'prefix_bounds.py', 'verify_prefix.py')))
    for reveal, label in ((False, 'lower'), (True, 'upper')):
        _, two, selected, mass = reply_scores(profile, model.opening, frontier(profile, 1, reveal), len(bids))
        if abs(1.-mass) > 1e-12 or set(selected) != set(bids):
            raise ArithmeticError('Incomplete opening support')
        attack = float(prior @ two)
        checked = replay(control, 1, reveal, bids)
        np.testing.assert_allclose(checked, attack, rtol=0, atol=1e-11)
        # The changed seat-zero moves cannot affect its own best response.
        report[label] = [evaluation[label][0], attack]
        report[f'replay_{label}'] = checked
        report[f'nashconv_{label}'] = sum(report[label])
        print(label, report[label], report[f'nashconv_{label}'], flush=True)
        if not reveal:
            values = frontier(profile, 0, False)
            ev = 0.
            for a in bids:
                reach = prior*model.opening[:, profile.game.actions(()).index(a)]
                for b, row in zip(profile.game.actions((a,)), control.replies[a].T, strict=True):
                    if b == -1:
                        counts = profile.counts[a]
                        truth = np.add.outer(counts, counts) >= profile.game.bids[a].quantity
                        payoff = np.where(truth, 1., -1.)
                    else:
                        payoff = values[profile._node(0, (b,))]
                    ev += float(reach @ payoff @ (prior*row))
            report['profile_ev'] = [ev, -ev]
            del values
    report.update(width=report['nashconv_upper']-report['nashconv_lower'],
                  wall_seconds=perf_counter()-start, cpu_seconds=process_time()-cpu, peak=peak_memory())
    (folder/'ablation.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n', newline='\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, required=True)
    ablate(parser.parse_args().out_dir)
