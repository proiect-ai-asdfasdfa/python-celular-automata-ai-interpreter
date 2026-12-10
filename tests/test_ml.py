"""
Teste rapide pentru Deliverable 3 (cellab/ml). Rulare: python -m unittest tests.test_ml
Sunt sărite automat dacă numpy / scikit-learn nu sunt instalate.
"""

import random
import unittest

try:
    import numpy as np
    import sklearn  # noqa: F401
    HAVE_ML = True
except ImportError:
    HAVE_ML = False

if HAVE_ML:
    from cellab.automaton import CellularAutomata
    from cellab.config import load_config
    from cellab.ml import features as F
    from cellab.ml.dataset import ACTIVE, SPECS, STABLE, simulate_run
    from cellab.ml.train import simulator_rule_table


@unittest.skipUnless(HAVE_ML, "numpy / scikit-learn nu sunt instalate")
class FeatureConsistencyTests(unittest.TestCase):
    """Vecinătățile extrase cu numpy + tabelul regulii trebuie să reproducă exact un step() al simulatorului."""

    def _check(self, key, grid_shape):
        spec = SPECS[key]
        config = load_config(spec.config_path)
        ca = CellularAutomata(config)
        n = len(ca.states)
        size = 9 if spec.kind == "2d" else 3
        patterns = F.all_patterns(size, n) if n ** size <= 1000 else None
        rng = np.random.default_rng(0)
        state = rng.integers(0, n, grid_shape).astype(np.uint8)
        names = [[ca.states[v] for v in row] for row in np.atleast_2d(state)]
        if spec.kind == "2d":
            ca.set_grid(names)
            ca.step()
            expected = np.array([[ca.states.index(c) for c in row] for row in ca.grid])
        else:
            ca.set_grid(names + [[ca.dead_state] * grid_shape[0]])
            ca.step()
            expected = np.array([ca.states.index(c) for c in ca.grid[1]])
        X = F.neighborhoods(state, spec.kind)
        if patterns is None:  # Brian's Brain: calculăm adevărul doar pentru vecinătățile care apar
            patterns = X
            table = simulator_rule_table(spec, config, patterns)
            predicted = table.reshape(expected.shape)
        else:
            table = simulator_rule_table(spec, config, patterns)
            predicted = table[F.pattern_codes(X, n)].reshape(expected.shape)
        np.testing.assert_array_equal(predicted, expected)

    def test_life(self):
        self._check("life", (8, 10))

    def test_brain(self):
        self._check("brain", (6, 7))

    def test_rule30(self):
        self._check("rule30", (20,))

    def test_center_column_is_the_cell_itself(self):
        g = np.arange(12, dtype=np.uint8).reshape(3, 4)
        np.testing.assert_array_equal(F.neighborhoods(g, "2d")[:, F.CENTER["2d"]], g.reshape(-1))


@unittest.skipUnless(HAVE_ML, "numpy / scikit-learn nu sunt instalate")
class DatasetTests(unittest.TestCase):

    def test_reproducible(self):
        spec = SPECS["life"]
        config = load_config(spec.config_path)
        a = simulate_run(spec, config, 0.3, 123, 5, 10)
        random.seed(999)  # starea globală nu trebuie să conteze
        b = simulate_run(spec, config, 0.3, 123, 5, 10)
        np.testing.assert_array_equal(a[0], b[0])
        self.assertEqual(a[1:], b[1:])
        self.assertEqual(a[0].shape, (6, 32, 32))

    def test_empty_grid_is_stable(self):
        for key in ("life", "brain", "rule30"):
            spec = SPECS[key]
            _, label, period, onset = simulate_run(spec, load_config(spec.config_path), 0.0, 1, 5, 10)
            self.assertEqual((label, period, onset), (STABLE, 1, 0), key)

    def test_rule30_stays_active(self):
        spec = SPECS["rule30"]
        _, label, _, _ = simulate_run(spec, load_config(spec.config_path), 0.4, 7, 5, 50)
        self.assertEqual(label, ACTIVE)

    def test_split_by_runs(self):
        tr, va, te = F.split_runs(100, 42)
        self.assertEqual(len(set(tr) | set(va) | set(te)), 100)
        self.assertEqual(len(tr) + len(va) + len(te), 100)
        self.assertEqual((len(tr), len(va), len(te)), (70, 15, 15))

    def test_balance(self):
        y = np.array([0] * 900 + [1] * 100)
        X = np.zeros((1000, 1), dtype=np.uint8)
        _, yb = F.balance(X, y, 3.0, np.random.default_rng(0))
        self.assertEqual(np.sum(yb == 1), 100)
        self.assertEqual(np.sum(yb == 0), 300)


if __name__ == "__main__":
    unittest.main()
