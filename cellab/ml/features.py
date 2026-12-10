"""
Transformarea generațiilor în exemple de antrenare.

Un exemplu = (vecinătatea unei celule la generația t)  ->  (starea celulei la generația t+1).
  - 2D: vecinătatea 3x3 (Moore + celula însăși), citită rând cu rând: 9 valori, centrul are indexul 4.
  - 1D: (stânga, centru, dreapta): 3 valori, centrul are indexul 1.
Marginile sunt toroidale (wrap), exact ca în configurațiile folosite de simulator.

Valorile sunt indecșii stărilor (0, 1, 2...). Pentru rețea:
  - 2 stări: valorile 0/1 sunt folosite direct;
  - mai mult de 2 stări: one-hot (ex. Brian's Brain: 9 celule x 3 stări = 27 de intrări).
"""

import itertools

import numpy as np

CENTER = {"2d": 4, "1d": 1}


def neighborhoods(grids, kind):
    """
    grids: (..., H, W) pentru 2D sau (..., W) pentru 1D, uint8.
    Returnează (număr_celule, 9 sau 3), în ordinea celulelor din `grids`.
    np.roll(g, -d)[i] == g[i + d], cu întoarcere la margine (wrap).
    """
    if kind == "2d":
        cols = [np.roll(grids, shift=(-dr, -dc), axis=(-2, -1)) for dr in (-1, 0, 1) for dc in (-1, 0, 1)]
    else:
        cols = [np.roll(grids, shift=-d, axis=-1) for d in (-1, 0, 1)]
    return np.stack(cols, axis=-1).reshape(-1, len(cols))


def transition_pairs(generations, kind):
    """generations: (rulări, T+1, ...) -> X (vecinătăți la t), y (starea centrală la t+1)."""
    X = neighborhoods(generations[:, :-1], kind)
    y = generations[:, 1:].reshape(-1)
    return X, y


def encode(X, n_states):
    """Intrarea rețelei: 0/1 direct pentru 2 stări, one-hot pentru mai multe."""
    if n_states == 2:
        return X.astype(np.float32)
    return np.eye(n_states, dtype=np.float32)[X].reshape(len(X), -1)


def pattern_codes(X, n_states):
    """Fiecare vecinătate ca un număr întreg (în baza n_states): util pentru a număra vecinătăți distincte."""
    weights = n_states ** np.arange(X.shape[1] - 1, -1, -1, dtype=np.int64)
    return X.astype(np.int64) @ weights


def all_patterns(size, n_states):
    """Toate vecinătățile posibile (ex. 2^9 = 512 pentru Life), în ordinea codurilor 0, 1, 2..."""
    return np.array(list(itertools.product(range(n_states), repeat=size)), dtype=np.uint8)


def split_runs(n_runs, seed, fractions=(0.7, 0.15, 0.15)):
    """Împărțire pe RULĂRI (nu pe celule): o rulare ajunge în întregime într-un singur set."""
    perm = np.random.default_rng(seed).permutation(n_runs)
    n_train = int(round(fractions[0] * n_runs))
    n_val = int(round(fractions[1] * n_runs))
    return np.sort(perm[:n_train]), np.sort(perm[n_train:n_train + n_val]), np.sort(perm[n_train + n_val:])


def collect_pairs(generations, run_ids, kind, max_rows, rng, chunk=20):
    """
    Exemplele din rulările date, eșantionate UNIFORM până la cel mult `max_rows`
    (distribuția claselor rămâne cea reală). Se procesează pe bucăți ca să nu ocupe multă memorie.
    """
    cells_per_run = (generations.shape[1] - 1) * int(np.prod(generations.shape[2:]))
    total = len(run_ids) * cells_per_run
    keep = min(1.0, max_rows / max(total, 1))
    Xs, ys = [], []
    for i in range(0, len(run_ids), chunk):
        X, y = transition_pairs(generations[run_ids[i:i + chunk]], kind)
        if keep < 1.0:
            mask = rng.random(len(y)) < keep
            X, y = X[mask], y[mask]
        Xs.append(X)
        ys.append(y)
    X, y = np.concatenate(Xs), np.concatenate(ys)
    if len(y) > max_rows:
        idx = rng.choice(len(y), max_rows, replace=False)
        X, y = X[idx], y[idx]
    return X, y


def balance(X, y, max_ratio, rng):
    """
    Subeșantionează clasa majoritară astfel încât să fie de cel mult `max_ratio` ori
    mai numeroasă decât toate celelalte clase la un loc. Celelalte clase rămân întregi.
    Regula automatului e deterministă, deci asta nu „strică" ce trebuie învățat:
    doar face ca vecinătățile rare (cele care produc celule vii) să fie văzute mai des.
    """
    counts = np.bincount(y)
    major = int(np.argmax(counts))
    others = len(y) - counts[major]
    cap = int(max_ratio * others)
    if others == 0 or counts[major] <= cap:
        return X, y
    major_idx = np.flatnonzero(y == major)
    keep = np.concatenate([np.flatnonzero(y != major), rng.choice(major_idx, cap, replace=False)])
    keep = rng.permutation(keep)
    return X[keep], y[keep]
