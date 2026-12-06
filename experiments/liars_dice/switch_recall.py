"""Selective recall after early same-face mode changes."""
import random

import numpy as np

from fixed_strategy import PublicGraph
from recall_bridge import MAX_ARRAY_BYTES, MAX_STATES
from recall_training import Layout
from regret_updates import RegretUpdateTrainer


class SwitchGraph(PublicGraph):
    def __init__(self, game, max_states=MAX_STATES):
        super().__init__(game, 1, max_states=max_states)

    def key(self, player, history):
        if len(history) >= 2:
            previous, bid = (self.game.bids[a] for a in history[-2:])
            if previous.mode != bid.mode and previous.face == bid.face and bid.quantity <= 4:
                return player, tuple(history[-2:])
        return player, tuple(history[-1:])


class SwitchLayout(Layout):
    def __init__(self, game):
        self.game = game
        self.graph = SwitchGraph(game)
        self.offsets = np.cumsum([0]+[len(row)*len(game.hands) for row in self.graph.actions])
        self.entries = int(self.offsets[-1])
        self.children = [np.array([-1 if c is None else c for c in row]) for row in self.graph.children]
        self.players = [p for p, _ in self.graph.keys]


class SwitchTrainer(RegretUpdateTrainer):
    def __init__(self, game, seed, size=8):
        self.layout = SwitchLayout(game)
        self.game = game
        self.array_bytes = self.layout.entries*16
        if self.array_bytes > MAX_ARRAY_BYTES:
            raise MemoryError('Bridge trainer arrays exceed 32 MiB')
        self.regret = np.zeros(self.layout.entries)
        self.average = np.zeros_like(self.regret)
        self.rng = random.Random(seed)
        self.visits = np.zeros((2, len(game.hands)), dtype=np.int64)
        self.iterations = 0
        self.maximum_reach = 0.
        self.linear_average, self.clip_regret = True, False
        self.configure_batch(size, True)


def inventory(graph):
    """Table storage arithmetic only. Graph metadata and work arrays are excluded."""
    edges = sum(map(len, graph.actions))
    return {'states': len(graph.keys), 'action_edges': edges,
            'two_float64_tables_bytes': edges*len(graph.game.hands)*16}
