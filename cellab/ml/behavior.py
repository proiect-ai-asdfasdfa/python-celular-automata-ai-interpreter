"""
Partea C (bonus): prezicerea comportamentului pe termen lung.

Întrebare: privind starea inițială (și eventual primele câteva generații), putem ghici dacă sistemul
va ajunge într-o stare STABILĂ, va intra într-un CICLU sau va rămâne ACTIV până la orizontul ales?

Un exemplu = o rulare întreagă (deci avem doar câteva sute de exemple, nu milioane ca în Partea B).
Intrări comparate:
  - doar densitatea inițială (regresie logistică), cel mai simplu indiciu posibil;
  - starea inițială aplatizată (MLP);
  - trăsături simple din primele k generații: densitatea fiecărei stări active la fiecare pas
    și fracția de celule care se schimbă între pași consecutivi (MLP), pentru k = 0, 5, 10, 25, 50.
Clasele sunt dezechilibrate, așa că modelele primesc ponderi echilibrate pe clase.
Metrica principală este acuratețea echilibrată (media recall-ului pe clase; hazardul = 1 / nr. clase).
"""

import json
import os
import warnings
from dataclasses import asdict, dataclass

import numpy as np
from sklearn.dummy import DummyClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.utils.class_weight import compute_sample_weight

from cellab.ml import plots
from cellab.ml.dataset import LABELS
from cellab.ml.train import evaluate


@dataclass(frozen=True)
class BehaviorParams:
    k_generations: int = 10   # câte generații de la început „vede" modelul cu trăsături
    k_values: tuple = (0, 5, 10, 25, 50)  # pentru curba „cât din evoluție vede modelul"
    test_size: float = 0.15
    val_size: float = 0.15


def summary_features(ds, k):
    """(rulări, trăsături): densitățile stărilor active la t = 0..k + fracția de celule schimbate la fiecare pas."""
    g = ds.generations[:, :k + 1].reshape(len(ds.generations), k + 1, -1)
    active = [i for i in range(ds.n_states) if i != ds.dead_index]
    dens = np.stack([(g == i).mean(axis=2) for i in active], axis=2).reshape(len(g), -1)
    change = (g[:, 1:] != g[:, :-1]).mean(axis=2)
    return np.concatenate([dens, change], axis=1).astype(np.float32)


def initial_state_features(ds):
    """Starea inițială aplatizată, one-hot pe stările active (starea moartă = toate zero)."""
    g0 = ds.generations[:, 0].reshape(len(ds.generations), -1)
    active = [i for i in range(ds.n_states) if i != ds.dead_index]
    return np.concatenate([(g0 == i) for i in active], axis=1).astype(np.float32)


def initial_density(ds):
    g0 = ds.generations[:, 0].reshape(len(ds.generations), -1)
    return (g0 != ds.dead_index).mean(axis=1, keepdims=True).astype(np.float32)


def _split(n, y, seed, params):
    idx = np.arange(n)
    try:
        rest, test = train_test_split(idx, test_size=params.test_size, stratify=y, random_state=seed)
        train, val = train_test_split(rest, test_size=params.val_size / (1 - params.test_size),
                                      stratify=y[rest], random_state=seed)
        stratified = True
    except ValueError:  # o clasă are prea puține rulări pentru stratificare
        rest, test = train_test_split(idx, test_size=params.test_size, random_state=seed)
        train, val = train_test_split(rest, test_size=params.val_size / (1 - params.test_size), random_state=seed)
        stratified = False
    return train, val, test, stratified


def _fit_and_evaluate(model, X, y, train, val, test, names, present):
    """
    Antrenează un pipeline sklearn. Clasele sunt foarte dezechilibrate, deci MLP-urile primesc ponderi
    invers proporționale cu frecvența clasei (altfel ar prezice mereu clasa majoritară).
    """
    last_name, last = model.steps[-1]
    fit_params = {}
    if isinstance(last, MLPClassifier):
        fit_params[f"{last_name}__sample_weight"] = compute_sample_weight("balanced", y[train])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ConvergenceWarning)
        model.fit(X[train], y[train], **fit_params)
    return {"dimensiune_intrare": int(X.shape[1]),
            "train_accuracy": float(np.mean(model.predict(X[train]) == y[train])),
            "val": evaluate(y[val], model.predict(X[val]), names, macro_labels=present),
            "test": evaluate(y[test], model.predict(X[test]), names, macro_labels=present)}


def run_behavior_experiment(ds, out_dir, seed, params=BehaviorParams(), verbose=True):
    os.makedirs(out_dir, exist_ok=True)
    log = print if verbose else (lambda *a, **k: None)
    y = ds.labels.astype(int)
    counts = {LABELS[i]: int(np.sum(y == i)) for i in range(3)}
    out = {"automat": ds.spec.title, "parametri": asdict(params), "orizont_etichete": ds.params.label_horizon,
           "distributie_etichete": counts}
    log(f"  Etichete ({ds.params.label_horizon} generații): {counts}")

    present = [i for i in range(3) if counts[LABELS[i]] > 0]
    if len(present) < 2:
        out["degenerat"] = True
        out["explicatie"] = (f"Toate cele {len(y)} rulări au eticheta „{LABELS[present[0]]}\" în primele "
                             f"{ds.params.label_horizon} generații, deci nu există nimic de clasificat: "
                             "orice model care spune mereu această etichetă are 100% acuratețe.")
        log("  " + out["explicatie"])
        with open(os.path.join(out_dir, "metrici_comportament.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, ensure_ascii=False)
        return out

    train, val, test, stratified = _split(len(y), y, seed, params)
    out.update({"degenerat": False, "impartire": {"train": len(train), "val": len(val), "test": len(test),
                                                   "stratificat": stratified}})
    k_max = ds.params.n_generations
    k_values = sorted({min(k, k_max) for k in params.k_values})
    inputs = {"densitate": initial_density(ds), "stare_initiala": initial_state_features(ds)}
    for k in sorted(set(k_values) | {params.k_generations, k_max}):
        inputs[f"primele_{k}_generatii"] = summary_features(ds, k)

    def mlp_on_features():
        return make_pipeline(StandardScaler(), MLPClassifier(hidden_layer_sizes=(32, 16), alpha=1e-2,
                                                             max_iter=2000, random_state=seed))

    models = [
        ("Baseline: clasa majoritară", "densitate", make_pipeline(DummyClassifier(strategy="most_frequent"))),
        ("Regresie logistică pe densitate", "densitate",
         make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced",
                                                            random_state=seed))),
        ("MLP pe starea inițială", "stare_initiala",
         make_pipeline(MLPClassifier(hidden_layer_sizes=(64,), alpha=1e-2, max_iter=1000, random_state=seed))),
        (f"MLP pe primele {params.k_generations} generații", f"primele_{params.k_generations}_generatii",
         mlp_on_features()),
        (f"MLP pe primele {k_max} generații", f"primele_{k_max}_generatii", mlp_on_features()),
    ]
    out["modele"] = {}
    names = LABELS
    for name, key, model in models:
        r = _fit_and_evaluate(model, inputs[key], y, train, val, test, names, present)
        r["intrare"] = key
        out["modele"][name] = r
        log(f"    {name:<38} test: acc {r['test']['accuracy']:.3f} | acc echilibrată "
            f"{r['test']['balanced_accuracy']:.3f} | F1 macro {r['test']['macro_f1']:.3f}  "
            f"(train acc {r['train_accuracy']:.3f})")

    # Cât de mult din evoluție trebuie să vadă modelul ca să prezică bine?
    curve = []
    for k in k_values:
        r = _fit_and_evaluate(mlp_on_features(), inputs[f"primele_{k}_generatii"], y, train, val, test, names, present)
        curve.append({"k": k, "balanced_accuracy": r["test"]["balanced_accuracy"], "macro_f1": r["test"]["macro_f1"],
                      "accuracy": r["test"]["accuracy"]})
        log(f"    MLP pe primele {k:>2} generații: acc echilibrată {r['test']['balanced_accuracy']:.3f}, "
            f"F1 macro {r['test']['macro_f1']:.3f}")
    out["curba_k_generatii"] = curve
    plots.behavior_vs_k(curve, 1 / len(present),
                        f"{ds.spec.title}: cât din evoluție trebuie să vadă rețeaua?",
                        os.path.join(out_dir, "comportament_vs_generatii.png"),
                        f"MLP cu ponderare echilibrată a claselor; test = {len(test)} rulări (eșantion mic, "
                        f"rezultatele variază de la un seed la altul). Eticheta privește primele "
                        f"{ds.params.label_horizon} generații.")

    best = max(out["modele"], key=lambda n: (out["modele"][n]["val"]["macro_f1"], -list(out["modele"]).index(n)))
    out["cel_mai_bun_pe_validare"] = best
    plots.confusion(out["modele"][best]["test"]["confusion_matrix"], names,
                    f"{ds.spec.title}: comportament pe termen lung, {best}",
                    os.path.join(out_dir, "confuzie_comportament.png"),
                    f"Setul de test: {len(test)} rulări. Modelul a fost ales după F1 macro pe validare. "
                    "Procent din fiecare rând (clasa reală); între paranteze, numărul de rulări.")
    with open(os.path.join(out_dir, "metrici_comportament.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    return out
