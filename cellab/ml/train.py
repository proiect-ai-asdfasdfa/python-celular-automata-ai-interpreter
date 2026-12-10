"""
Partea B: rețeaua învață regula automatului doar din exemple.

Pași:
  1. împărțim RULĂRILE în train / validare / test (70 / 15 / 15);
  2. transformăm perechile (t, t+1) în exemple vecinătate -> starea următoare;
  3. antrenăm baseline-uri + regresie logistică (model liniar) + MLP (rețea neuronală);
  4. evaluăm: acuratețe, F1 per clasă, matrice de confuzie, rollout față de simulator,
     tabelul COMPLET al regulii (toate vecinătățile posibile) și curba de învățare.
"""

import copy
import json
import os
import time
from dataclasses import asdict, dataclass

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, confusion_matrix, f1_score,
                             precision_recall_fscore_support)
from sklearn.neural_network import MLPClassifier

from cellab.automaton import CellularAutomata
from cellab.config import load_config
from cellab.ml import features as F
from cellab.ml import plots
from cellab.ml.dataset import _rng_for, simulate_run


@dataclass(frozen=True)
class RuleParams:
    max_pool: int = 1_000_000        # câte celule din rulările de train citim (eșantion uniform)
    max_train: int = 100_000         # câte exemple folosim efectiv la antrenare (după echilibrare)
    max_val: int = 50_000
    max_test: int = 300_000
    max_ratio: float = 3.0           # clasa majoritară: cel mult de 3 ori restul claselor la un loc
    hidden: tuple = (64, 32)         # MLP: 2 straturi ascunse
    max_samples_seen: int = 4_000_000  # bugetul de antrenare (exemple procesate în total)
    max_epochs: int = 3000
    patience: int = 6                # oprire timpurie: evaluări pe validare fără îmbunătățire
    fractions: tuple = (0.001, 0.01, 0.05, 0.2, 1.0)  # curba de învățare
    n_rollouts: int = 10
    rollout_steps: int = 50


# ---------------------------------------------------------------------------
# Modele: toate primesc vecinătăți brute (uint8) și întorc stări prezise
# ---------------------------------------------------------------------------

class IdentityBaseline:
    """Baseline: „celula rămâne în aceeași stare"."""
    name = "Baseline: celula nu se schimbă"

    def __init__(self, center):
        self.center = center

    def predict_raw(self, X):
        return X[:, self.center]


class MajorityBaseline:
    """Baseline: prezice mereu clasa cea mai frecventă din train (distribuția reală)."""
    name = "Baseline: clasa majoritară"

    def __init__(self, label):
        self.label = label

    def predict_raw(self, X):
        return np.full(len(X), self.label, dtype=np.uint8)


class SklearnModel:
    def __init__(self, name, model, n_states):
        self.name, self.model, self.n_states = name, model, n_states

    def predict_raw(self, X):
        return self.model.predict(F.encode(X, self.n_states)).astype(np.uint8)


def train_logreg(X, y, n_states, seed):
    model = LogisticRegression(max_iter=2000, random_state=seed)
    model.fit(F.encode(X, n_states), y)
    return SklearnModel("Regresie logistică (liniar)", model, n_states)


def train_mlp(X, y, Xval, yval, n_states, seed, params, name="MLP"):
    """
    MLP antrenat epocă cu epocă (partial_fit). După fiecare câteva epoci măsurăm F1 macro
    pe setul de VALIDARE (rulări separate) și păstrăm cea mai bună versiune (early stopping).
    """
    E, Ev = F.encode(X, n_states), F.encode(Xval, n_states)
    classes = np.arange(n_states)
    model = MLPClassifier(hidden_layer_sizes=params.hidden, activation="relu", solver="adam",
                          learning_rate_init=1e-3, alpha=1e-4, batch_size=min(256, len(E)),
                          random_state=seed)
    rng = np.random.default_rng(seed)
    n = len(E)
    max_epochs = int(min(params.max_epochs, max(20, np.ceil(params.max_samples_seen / n))))
    eval_every = max(1, int(np.ceil(50_000 / n)))
    best, best_score, wait, history = None, -1.0, 0, []
    for epoch in range(1, max_epochs + 1):
        perm = rng.permutation(n)
        model.partial_fit(E[perm], y[perm], classes=classes)
        if epoch % eval_every and epoch != max_epochs:
            continue
        score = f1_score(yval, model.predict(Ev), average="macro", labels=classes, zero_division=0)
        history.append({"epoca": epoch, "loss": round(float(model.loss_), 6), "val_macro_f1": round(float(score), 6)})
        if score > best_score + 1e-6:
            best, best_score, wait = copy.deepcopy(model), score, 0
        else:
            wait += 1
            if wait >= params.patience:
                break
    return SklearnModel(name, best, n_states), history


# ---------------------------------------------------------------------------
# Evaluare
# ---------------------------------------------------------------------------

def evaluate(y_true, y_pred, names, macro_labels=None):
    """
    Metrici de clasificare. `macro_labels` = clasele incluse în media F1 macro
    (implicit toate; în Partea C doar clasele care există în dataset).
    """
    labels = np.arange(len(names))
    macro_labels = labels if macro_labels is None else np.asarray(macro_labels)
    p, r, f, s = precision_recall_fscore_support(y_true, y_pred, labels=labels, average=None, zero_division=0)
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "macro_f1": float(f1_score(y_true, y_pred, labels=macro_labels, average="macro", zero_division=0)),
        "per_clasa": {names[i]: {"precision": float(p[i]), "recall": float(r[i]), "f1": float(f[i]),
                                 "support": int(s[i])} for i in labels},
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=labels).tolist(),
    }


def simulator_rule_table(spec, config, patterns):
    """
    Răspunsul CORECT pentru fiecare vecinătate posibilă, calculat cu simulatorul existent.
    2D: pe o grilă 3x3 cu margini wrap, cei 8 vecini ai celulei centrale sunt exact celelalte 8 celule,
        deci punem vecinătatea în grilă, facem un step() și citim celula din centru.
    1D: rândul [stânga, centru, dreapta] cu wrap, un step(), citim celula din mijloc.
    """
    ca = CellularAutomata(config)
    if ca.boundary != "wrap":
        raise ValueError("Verificarea tabelului complet presupune margini wrap.")
    index = {s: i for i, s in enumerate(ca.states)}
    out = np.empty(len(patterns), dtype=np.uint8)
    for k, p in enumerate(patterns):
        names = [ca.states[v] for v in p]
        if spec.kind == "2d":
            ca.set_grid([names[0:3], names[3:6], names[6:9]])
        else:
            ca.set_grid([names, [ca.dead_state] * 3])
        ca.step()
        out[k] = index[ca.grid[1][1]]
    return out


def describe_pattern(p, kind, states, dead_index):
    if kind == "1d":
        return "".join(states[v] for v in p)
    center = states[p[4]]
    neigh = np.delete(p, 4)
    parts = [f"{np.sum(neigh == i)} vecini {states[i]}" for i in range(len(states)) if i != dead_index]
    return f"centru {center}, " + ", ".join(parts)


def rule_table_errors(model, patterns, truth, kind, states, dead_index, seen_mask):
    pred = model.predict_raw(patterns)
    wrong = np.flatnonzero(pred != truth)
    examples = [{"vecinatate": "".join(map(str, patterns[i])),
                 "descriere": describe_pattern(patterns[i], kind, states, dead_index),
                 "real": states[truth[i]], "prezis": states[pred[i]],
                 "vazuta_la_antrenare": bool(seen_mask[i])} for i in wrong[:25]]
    return {"erori": int(len(wrong)), "erori_pe_vecinatati_vazute": int(np.sum(seen_mask[wrong])),
            "erori_pe_vecinatati_nevazute": int(np.sum(~seen_mask[wrong])), "exemple_erori": examples}


def _pct(v):
    return f"{100 * v:.3f}%" if v == 1.0 or 100 * v < 99.9995 else ">99.999%"


def rollout(model, initial, n_steps, kind):
    """Aplicăm modelul generație după generație, DOAR pe propriile predicții."""
    traj = [initial]
    for _ in range(n_steps):
        state = traj[-1]
        traj.append(model.predict_raw(F.neighborhoods(state, kind)).reshape(state.shape))
    return np.stack(traj)


# ---------------------------------------------------------------------------
# Experimentul complet pentru un automat
# ---------------------------------------------------------------------------

def run_rule_experiment(ds, out_dir, seed, params, verbose=True):
    t_start = time.time()
    os.makedirs(out_dir, exist_ok=True)
    spec, n_states, names = ds.spec, ds.n_states, ds.states
    config = load_config(spec.config_path)
    kind, center = spec.kind, F.CENTER[spec.kind]
    log = print if verbose else (lambda *a, **k: None)

    # 1. împărțire pe rulări + exemple
    train_ids, val_ids, test_ids = F.split_runs(ds.params.n_runs, seed)
    rng = _rng_for(ds.params, spec.key, 1)
    X_pool, y_pool = F.collect_pairs(ds.generations, train_ids, kind, params.max_pool, rng)
    majority = int(np.argmax(np.bincount(y_pool, minlength=n_states)))
    X_bal, y_bal = F.balance(X_pool, y_pool, params.max_ratio, rng)
    perm = rng.permutation(len(y_bal))[:params.max_train]   # ordine aleatoare -> subseturi imbricate
    X_tr, y_tr = X_bal[perm], y_bal[perm]
    X_val, y_val = F.collect_pairs(ds.generations, val_ids, kind, params.max_val, rng)
    X_te, y_te = F.collect_pairs(ds.generations, test_ids, kind, params.max_test, rng)

    def dist(y):
        c = np.bincount(y, minlength=n_states)
        return {names[i]: round(float(100 * c[i] / c.sum()), 2) for i in range(n_states)}

    log(f"  Rulări train/val/test: {len(train_ids)}/{len(val_ids)}/{len(test_ids)}  |  exemple: "
        f"train {len(y_tr):_} (echilibrat), val {len(y_val):_}, test {len(y_te):_}".replace("_", "."))
    log(f"  Clase în train (pool real): {dist(y_pool)}  ->  după echilibrare: {dist(y_tr)}")

    # 2. modele
    models = [IdentityBaseline(center), MajorityBaseline(majority)]
    t = time.time()
    logreg = train_logreg(X_tr, y_tr, n_states, seed)
    models.append(logreg)
    log(f"  Regresie logistică antrenată ({time.time() - t:.1f} s)")
    t = time.time()
    mlp, history = train_mlp(X_tr, y_tr, X_val, y_val, n_states, seed, params,
                             name=f"MLP {params.hidden}")
    models.append(mlp)
    log(f"  MLP {params.hidden} antrenat: {history[-1]['epoca']} epoci, cel mai bun F1 macro pe validare "
        f"{max(h['val_macro_f1'] for h in history):.4f} ({time.time() - t:.1f} s)")

    # 3. evaluare pe test
    results = {}
    for m in models:
        results[m.name] = evaluate(y_te, m.predict_raw(X_te), names)
        r = results[m.name]
        log(f"    {m.name:<38} acc {r['accuracy']:.4f} | acc echilibrată {r['balanced_accuracy']:.4f} "
            f"| F1 macro {r['macro_f1']:.4f}")
    val_metrics = evaluate(y_val, mlp.predict_raw(X_val), names)
    plots.confusion(results[mlp.name]["confusion_matrix"], names,
                    f"{spec.title}: matricea de confuzie, MLP, test (t -> t+1)",
                    os.path.join(out_dir, "confuzie_mlp.png"))
    plots.confusion(results[logreg.name]["confusion_matrix"], names,
                    f"{spec.title}: matricea de confuzie, regresie logistică, test",
                    os.path.join(out_dir, "confuzie_regresie_logistica.png"))

    # 4. tabelul complet al regulii
    patterns = F.all_patterns(9 if kind == "2d" else 3, n_states)
    t = time.time()
    truth = simulator_rule_table(spec, config, patterns)
    seen_codes = np.unique(F.pattern_codes(X_tr, n_states))
    seen_mask = np.zeros(len(patterns), dtype=bool)
    seen_mask[seen_codes] = True
    table = {"numar_vecinatati_posibile": int(len(patterns)),
             "vazute_la_antrenare": int(seen_mask.sum()),
             "modele": {m.name: rule_table_errors(m, patterns, truth, kind, names, ds.dead_index, seen_mask)
                        for m in (logreg, mlp)}}
    log(f"  Tabel complet ({len(patterns):_} vecinătăți, adevărul din simulator în {time.time() - t:.1f} s; "
        f"{seen_mask.sum():_} apar în datele de antrenare):".replace("_", "."))
    for name, r in table["modele"].items():
        log(f"    {name:<38} greșește {r['erori']} vecinătăți "
            f"({r['erori_pe_vecinatati_vazute']} văzute, {r['erori_pe_vecinatati_nevazute']} nevăzute la antrenare)")

    # 5. curba de învățare (subseturi imbricate ale datelor de antrenare)
    curve, small_model = [], None
    for frac in params.fractions:
        n = max(50, int(round(frac * len(y_tr))))
        if frac >= 1.0:
            model_f = mlp
        else:
            model_f, _ = train_mlp(X_tr[:n], y_tr[:n], X_val, y_val, n_states, seed, params,
                                   name=f"MLP, {100 * frac:g}% din date")
        ev = evaluate(y_te, model_f.predict_raw(X_te), names)
        err = rule_table_errors(model_f, patterns, truth, kind, names, ds.dead_index, seen_mask)["erori"]
        curve.append({"fractie": frac, "n_train": int(min(n, len(y_tr))), "accuracy": ev["accuracy"],
                      "balanced_accuracy": ev["balanced_accuracy"], "macro_f1": ev["macro_f1"], "erori_regula": err})
        log(f"    curba de învățare: {100 * frac:>5g}% ({min(n, len(y_tr)):>7_} ex.) -> F1 macro {ev['macro_f1']:.4f}, "
            f"vecinătăți greșite {err}".replace("_", "."))
        if abs(frac - 0.01) < 1e-9:
            small_model = model_f
    plots.learning_curve(curve, f"{spec.title}: cât de multe date îi trebuie rețelei?",
                         os.path.join(out_dir, "curba_invatare.png"), len(patterns),
                         "Același MLP, antrenat pe subseturi tot mai mari din datele de train; evaluat pe aceleași rulări de test.")

    # 6. rollout: rețeaua simulează singură, pornind din stări inițiale noi
    roll_rng = _rng_for(ds.params, spec.key, 2)
    dens = roll_rng.uniform(ds.params.density_min, ds.params.density_max, params.n_rollouts)
    seeds = roll_rng.integers(0, 2**31 - 1, params.n_rollouts)
    roll_models = [mlp] + ([small_model] if small_model else []) + [logreg, models[0]]
    acc = {m.name: [] for m in roll_models}
    example = None
    for i in range(params.n_rollouts):
        truth_traj, _, _, _ = simulate_run(spec, config, float(dens[i]), int(seeds[i]),
                                           params.rollout_steps, params.rollout_steps)
        trajs = {m.name: rollout(m, truth_traj[0], params.rollout_steps, kind) for m in roll_models}
        axes = tuple(range(1, truth_traj.ndim))
        for name, traj in trajs.items():
            acc[name].append((traj == truth_traj).mean(axis=axes))
        if example is None:
            example = (truth_traj, trajs)
    steps = np.arange(params.rollout_steps + 1)
    curves = [(name, np.mean(a, axis=0), np.min(a, axis=0), np.max(a, axis=0)) for name, a in acc.items()]
    plots.rollout_curves(steps, curves, f"{spec.title}: rollout, rețeaua față de simulator",
                         os.path.join(out_dir, "rollout_acuratete.png"),
                         f"Medie pe {params.n_rollouts} stări inițiale noi (nefolosite la antrenare); "
                         f"banda = minim–maxim pentru {mlp.name}.")
    truth_traj, trajs = example
    shown = [(m.name, trajs[m.name]) for m in roll_models[:-1]]
    if kind == "2d":
        plots.rollout_example_2d(truth_traj, shown, [0, 1, 5, 20, params.rollout_steps], ds.colors, names,
                                 f"{spec.title}: simulator vs. rețea (rollout)", os.path.join(out_dir, "rollout_exemplu.png"))
    else:
        plots.rollout_example_1d(truth_traj, shown, ds.colors, f"{spec.title}: simulator vs. rețea (rollout)",
                                 os.path.join(out_dir, "rollout_exemplu.png"))
    rollout_summary = {name: {"medie_pe_pas": [round(float(v), 5) for v in np.mean(a, axis=0)],
                              "acuratete_finala_medie": float(np.mean(a, axis=0)[-1]),
                              "rollouturi_perfecte": int(sum(bool(np.all(x == 1.0)) for x in a)),
                              "generatii_cu_erori": [int(t) for t in np.flatnonzero(np.min(a, axis=0) < 1.0)]}
                       for name, a in acc.items()}
    for name, r in rollout_summary.items():
        log(f"    rollout {name:<36} după {params.rollout_steps} generații: {_pct(r['acuratete_finala_medie'])} "
            f"celule corecte; {r['rollouturi_perfecte']}/{params.n_rollouts} rollout-uri perfecte"
            + (f"; erori doar la generațiile {r['generatii_cu_erori']}" if 0 < len(r['generatii_cu_erori']) <= 5 else ""))

    out = {
        "automat": spec.title,
        "parametri": asdict(params),
        "rulari": {"train": len(train_ids), "val": len(val_ids), "test": len(test_ids)},
        "exemple": {"train_pool_uniform": int(len(y_pool)), "train_echilibrat": int(len(y_tr)),
                    "val": int(len(y_val)), "test": int(len(y_te))},
        "distributie_clase": {"train_real": dist(y_pool), "train_echilibrat": dist(y_tr), "test": dist(y_te)},
        "test": results,
        "mlp_validare": val_metrics,
        "mlp_istoric_antrenare": history,
        "tabel_complet": table,
        "curba_invatare": curve,
        "rollout": rollout_summary,
        "timp_secunde": round(time.time() - t_start, 1),
    }
    with open(os.path.join(out_dir, "metrici_regula.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    return out
