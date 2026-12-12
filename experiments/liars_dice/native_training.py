"""Run a compiled crossed chance update with the existing public graph layout."""
import ctypes
from pathlib import Path

import numpy as np

from recall_training import RecallTrainer


class NativeTrainer(RecallTrainer):
    """One-bid full-rule trainer, or the same recurrence on a supplied fixture layout."""

    def __init__(self, game, library, seed, *, size=8, linear=False, layout=None):
        if type(size) is not int or size not in (1, 8):
            raise ValueError('Native crossed blocks have size one or eight')
        if type(linear) is not bool:
            raise ValueError('Linear averaging must be Boolean')
        super().__init__(game, seed)
        if layout is not None:
            if layout.game is not game:
                raise ValueError('Layout and trainer require the same game')
            self.layout = layout
            self.array_bytes = layout.entries * 16
            if self.array_bytes > 128 * 1024**2:
                raise MemoryError('Regret/average array budget exceeded before allocation')
            self.regret = np.zeros(layout.entries)
            self.average = np.zeros_like(self.regret)
        graph = self.layout.graph
        nodes = len(graph.keys)
        self.size, self.linear = size, linear
        self._hand_ids = range(len(game.hands))
        self._library = ctypes.CDLL(str(Path(library).resolve(strict=True)))
        self._step = self._library.dice_cfr_step
        self._step.argtypes = (
            [ctypes.c_int] * 4 + [ctypes.c_void_p] * 7 + [ctypes.c_double] + [ctypes.c_void_p] * 6
        )
        self._step.restype = ctypes.c_int

        self._starts = np.cumsum([0] + [len(row) for row in graph.actions], dtype=np.int32)
        self._children = np.concatenate(self.layout.children).astype(np.int32)
        self._players = np.asarray(self.layout.players, dtype=np.int32)
        self._last = np.asarray([h[-1] if h else -1 for _, h in graph.keys], dtype=np.int32)
        self._quantities = np.asarray([bid.quantity for bid in game.bids], dtype=np.int32)
        self._counts = np.ascontiguousarray(game.counts, dtype=np.int32)
        self._policy = np.empty(int(self._starts[-1]) * size)
        self._reach = np.empty(nodes * 2 * size)
        self._values = np.empty(nodes * size**2)
        self._result = np.empty(2)
        self._tables = (self._starts, self._children, self._players, self._last, self._quantities, self._counts)
        self._scratch = (self._policy, self._reach, self._values, self._result)
        self._failed = False

    def step(self, hands=None):
        if self._failed:
            raise ArithmeticError('A nonfinite native update invalidated this trainer')
        size = self.size
        if hands is None:
            sampled = self.rng.choices(self._hand_ids, weights=self.game.prior, k=2*size)
            hands = (sampled[:size], sampled[size:])
        if len(hands) != 2 or any(len(row) != size for row in hands):
            raise ValueError('Two hand lists matching the declared batch size required')
        if any(type(hand) is not int or hand not in self._hand_ids for row in hands for hand in row):
            raise ValueError('Valid integer hand indices required')
        deals = np.asarray(hands, dtype=np.int32)
        weight = float(self.iterations + 1 if self.linear else 1)
        status = self._step(
            size, len(self._players), len(self._hand_ids), len(self._quantities),
            *(array.ctypes.data for array in (*self._tables, deals)), weight,
            *(array.ctypes.data for array in (self.regret, self.average, *self._scratch)),
        )
        if status:
            self._failed = True
            raise ArithmeticError(f'Native CFR update failed with status {status}')
        for seat in (0, 1):
            np.add.at(self.visits[seat], deals[seat], 1)
        self.iterations += 1
        value, reach = self._result
        self.maximum_reach = max(self.maximum_reach, float(reach))
        return float(value)

    def freeze(self):
        if self._failed:
            raise ArithmeticError('A nonfinite native update invalidated this trainer')
        return super().freeze()
