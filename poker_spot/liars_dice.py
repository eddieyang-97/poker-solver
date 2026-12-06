"""Bounded exact-history inference for a single packaged frozen opponent model."""
from functools import lru_cache
import hashlib
import io
from pathlib import Path

import numpy as np

from .liars_dice_tool import ARTIFACT_SHA256, MODEL_ID, RULES_ID, prepare

ARTIFACT = Path(__file__).with_name('data')/'liars_dice_v1.npz'
MAX_ARTIFACT_BYTES = 65_536
EPSILON = 1e-12
MODES = ('fly', 'zhai')
MODEL_NAME = '23-policy frozen research population'


class ModelUnavailable(ValueError):
    """Missing, corrupt, or incompatible deployment artifact."""


class HistoryError(ValueError):
    """A well-formed history includes an illegal bid."""


def describe_bid(row):
    quantity, face, mode = row
    return {'quantity': int(quantity), 'face': int(face), 'mode': MODES[mode]}


class FrozenModel:
    def __init__(self, data):
        if hashlib.sha256(data).hexdigest() != ARTIFACT_SHA256:
            raise ModelUnavailable('Packaged model checksum mismatch')
        with np.load(io.BytesIO(data), allow_pickle=False) as tables:
            if tables['model_id'].item() != MODEL_ID:
                raise ModelUnavailable('Incompatible packaged version')
            self.bids = tables['bids']
            self.legal = tables['legal']
            self.hands = tuple(map(tuple, tables['hands'].tolist()))
            self.counts = tables['counts'].astype(int)
            self.weights = tables['weights'].astype(int)
            self.choices = tables['prior_choices']
            self.mixtures = tables['mixtures']
            self.heuristics = tables['heuristic']
        self.prior = self.weights/7776
        self.hand_ids = {hand: i for i, hand in enumerate(self.hands)}
        self.bid_ids = {(int(q), int(f), MODES[m]): i for i, (q, f, m) in enumerate(self.bids)}
        self.actions = tuple(np.flatnonzero(row)-1 for row in self.legal)
        self.raises = tuple(np.asarray(sorted((a for a in row if a >= 0), key=self._tie), dtype=int)
                            for row in self.actions)
        self.views, self.view_index = np.unique(self.counts.T, axis=0, return_inverse=True)
        self.need = np.clip(self.bids[np.newaxis, :, 0].astype(int)-self.counts, 0, 8)
        for values in (self.bids, self.legal, self.counts, self.weights, self.choices, self.mixtures,
                       self.heuristics, self.prior, self.views, self.view_index, self.need, *self.actions, *self.raises):
            values.flags.writeable = False

    def _tie(self, action):
        quantity, face, mode = map(int, self.bids[action])
        return quantity, -face, mode

    def history_ids(self, history):
        ids = []
        row = 0
        for index, b in enumerate(history):
            action = self.bid_ids.get((b['quantity'], b['face'], b['mode']))
            if action is None or not self.legal[row, action+1]:
                raise HistoryError(f'Illegal bid at history index {index}')
            ids.append(action)
            row = action+1
        return ids

    def truth(self, weights):
        hist = np.array([np.bincount(view, weights=weights, minlength=8) for view in self.views])
        tails = np.column_stack((np.cumsum(hist[:, ::-1], axis=1)[:, ::-1], np.zeros(len(hist))))
        return tails[self.view_index[np.newaxis, :], self.need]

    def model_choices(self, row, beliefs):
        actions = self.raises[row]
        if len(actions) == 0:
            return np.full((23, len(self.hands)), -1, dtype=np.int16)
        levels = self.bids[actions, 0].astype(int)
        choices = np.empty((23, len(self.hands)), dtype=np.int16)
        choices[:15] = self.choices[row]
        truths = {}
        for i, (threshold, aspiration, tremble) in enumerate(self.heuristics):
            key = (i//4, tremble)
            if key not in truths:
                truths[key] = self.truth(beliefs[key])
            truth = truths[key]
            values = truth[:, actions]
            choice = actions[np.argmax(values >= values.max(axis=1, keepdims=True)-EPSILON, axis=1)]
            if aspiration >= 0:
                supported = values >= aspiration-EPSILON
                best_q = np.where(supported, levels, -1).max(axis=1, keepdims=True)
                eligible = supported & (levels == best_q)
                scores = np.where(eligible, values, -1)
                highest = (best_q >= 0).ravel()
                indices = np.argmax(eligible & (scores >= scores.max(axis=1, keepdims=True)-EPSILON), axis=1)
                choice[highest] = actions[indices[highest]]
            if row:
                choice[truth[:, row-1] < threshold] = -1
            choices[15+i] = choice
        return choices

    def posterior(self, ids, hero_seat):
        reach = np.ones((2, 23, len(self.hands)), dtype=bool)
        beliefs = {(i//4, tremble): np.tile(self.prior, (2, 1))
                   for i, (_, _, tremble) in enumerate(self.heuristics)}
        posterior = self.prior.copy()
        row = 0
        for index, action in enumerate(ids):
            actor = index % 2
            chosen = self.model_choices(row, {key: b[actor] for key, b in beliefs.items()}) == action
            prior_action = 1/len(self.actions[row])
            weights = self.mixtures[:, actor, :, None] * reach[actor]
            denominator = weights.sum(axis=1)
            observed = np.divide((weights*chosen).sum(axis=1), denominator,
                                 out=np.full_like(denominator, prior_action), where=denominator > 0)
            if actor != hero_seat:
                posterior *= observed[-1]
                total = posterior.sum()
                if total == 0:
                    return None
                posterior /= total
            for (reference, tremble), b in beliefs.items():
                b[1-actor] *= (1-tremble)*observed[reference]+tremble*prior_action
                b[1-actor] /= b[1-actor].sum()
            reach[actor] &= chosen
            row = action+1
        if not np.isfinite(posterior).all() or not np.isclose(posterior.sum(), 1., atol=EPSILON, rtol=0):
            raise ArithmeticError('Invalid posterior normalization')
        return posterior

    def analyze(self, arguments):
        args = prepare(arguments)
        ids = self.history_ids(args['history'])
        seat = args['hero_seat']
        hand = tuple(sorted(args['hero_hand']))
        posterior = self.posterior(ids, seat)
        row = ids[-1]+1 if ids else 0
        legal = [{'action': 'challenge'} if a == -1 else describe_bid(self.bids[a]) for a in self.actions[row]]
        challenge = None
        if ids:
            bid = ids[-1]
            own = int(self.counts[self.hand_ids[hand], bid])
            truth = self.counts[:, bid]+own >= int(self.bids[bid, 0])
            probability = None if posterior is None else float(truth @ posterior)
            if probability is not None:
                if not -EPSILON <= probability <= 1+EPSILON:
                    raise ArithmeticError('Invalid challenge truth probability')
                probability = min(1., max(0., probability))
            challenge = {'own_contribution': own,
                         'prior_truth_probability': int(truth @ self.weights)/7776,
                         'model_truth_probability': probability,
                         'model_ev': None if probability is None else 1-2*probability}
        return {
            'format': 'liars-dice-analysis-v1',
            'input': {**args, 'hero_hand': list(hand)},
            'model': {'id': MODEL_ID, 'name': MODEL_NAME, 'rules_id': RULES_ID, 'artifact_sha256': ARTIFACT_SHA256,
                      'assumption': 'Experimental fixed opponent population with substantial measured vulnerability.'},
            'status': 'ok' if posterior is not None else 'zero_model_support',
            'legal_actions': legal, 'challenge': challenge,
            'challenge_utility': {'win': 1, 'loss': -1, 'scope': 'Immediate challenge only. Raises have continuation value.'},
            'posterior': {
                'supported_hand_types': 0 if posterior is None else int(np.count_nonzero(posterior)),
                'hand_order': 'Lexicographic sorted dice multisets' if args['include_posterior'] else None,
                'probabilities': posterior.tolist() if args['include_posterior'] and posterior is not None else None,
            },
            'continuation': {'status': 'abstain', 'reason': 'Full-game strategy quality is unvalidated'},
            'gto_recommendation': None,
        }


@lru_cache(maxsize=1)
def load_model():
    try:
        with ARTIFACT.open('rb') as stream:
            data = stream.read(MAX_ARTIFACT_BYTES+1)
        if len(data) > MAX_ARTIFACT_BYTES:
            raise ModelUnavailable('Packaged model exceeds size limit')
        return FrozenModel(data)
    except (OSError, KeyError) as exc:
        raise ModelUnavailable('Packaged model unavailable') from exc
