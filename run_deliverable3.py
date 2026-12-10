"""
Deliverable 3: dataset de generații + experimente cu rețele neuronale, cu o singură comandă.

    python run_deliverable3.py              # rularea completă (câteva minute; dataset-urile se păstrează în cache)
    python run_deliverable3.py --quick      # variantă mică (~1 minut), pentru demonstrații live
    python run_deliverable3.py --regenerate # regenerează dataset-urile chiar dacă există în cache
    python run_deliverable3.py --automata life rule30

Ieșiri:
    data/datasets/<automat>.npz + .json          dataset-ul + metadate
    results/deliverable3/<automat>/*.png, *.json  grafice și metrici pentru fiecare automat
    results/deliverable3/sumar.csv, metrici.json, RAPORT.md

Nu se face niciun apel la vreun LLM / serviciu extern. Totul este determinist (seed fix).
"""

import argparse
import csv
import json
import os
import random
import sys
import time
import warnings

import numpy as np

from cellab.ml import plots
from cellab.ml.behavior import BehaviorParams, run_behavior_experiment
from cellab.ml.dataset import LABELS, SPECS, DatasetParams, describe, load_or_generate
from cellab.ml.train import RuleParams, run_rule_experiment
from cellab.paths import PROJECT_ROOT

SEED = 42


def parse_args():
    p = argparse.ArgumentParser(description="CelLab, Deliverable 3: dataset + experimente NN")
    p.add_argument("--quick", action="store_true", help="variantă mică, pentru demonstrații (~1 minut)")
    p.add_argument("--regenerate", action="store_true", help="regenerează dataset-urile (ignoră cache-ul)")
    p.add_argument("--automata", nargs="+", choices=list(SPECS), default=list(SPECS))
    p.add_argument("--seed", type=int, default=SEED)
    return p.parse_args()


def pct(v):
    """Procent cu 3 zecimale, fără să rotunjească la 100% ceva ce nu e exact 100%."""
    return f"{100 * v:.3f}%" if v == 1.0 or 100 * v < 99.9995 else ">99.999%"


def fmt(x, digits=4):
    return f"{x:.{digits}f}"


def write_report(path, datasets, rule_res, beh_res, args, elapsed):
    L = []
    L.append("# CelLab, Deliverable 3: raport generat automat\n")
    L.append(f"Generat de `run_deliverable3.py` (seed {args.seed}{', mod --quick' if args.quick else ''}), "
             f"timp total {elapsed:.0f} s. Fără niciun apel la vreun LLM.\n")

    L.append("## Partea A: dataset-ul de generații\n")
    L.append("| Automat | Grilă | Rulări | Generații / rulare | Exemple (celulă, t→t+1) | Distribuția stărilor | Etichete (stabil / ciclic / activ) |")
    L.append("|---|---|---|---|---|---|---|")
    for ds in datasets.values():
        m = ds.meta
        st = ", ".join(f"{s}: {v['procent']}%" for s, v in m["distributie_stari"].items())
        lab = " / ".join(str(m["distributie_etichete"][k]) for k in LABELS)
        L.append(f"| {ds.spec.title} | {'×'.join(map(str, ds.spec.shape))}, {m['conditii_margine']} | "
                 f"{ds.params.n_runs} | {ds.params.n_generations} | {m['numar_exemple_celule']:_} | {st} | {lab} |"
                 .replace("_", "."))
    any_ds = next(iter(datasets.values()))
    L.append(f"\nDensitatea inițială a fiecărei rulări este aleasă uniform în "
             f"[{any_ds.params.density_min}, {any_ds.params.density_max}]. Etichetele de comportament sunt calculate pe "
             f"{any_ds.params.label_horizon} generații, cu hash-uri ale stărilor: o stare care se repetă după 1 pas înseamnă "
             "*stabil*, după mai mulți pași *ciclic*, iar dacă nicio stare nu se repetă rezultă *activ*.\n")
    L.append("![Distribuția etichetelor](distributie_etichete.png)\n")

    L.append("## Partea B: rețeaua învață regula (vecinătatea la t → starea celulei la t+1)\n")
    L.append("Împărțirea se face pe **rulări** (70/15/15), deci nicio rulare nu apare în două seturi. Setul de antrenare "
             "este echilibrat (clasa majoritară e redusă la cel mult 3× celelalte clase). Validarea și testul păstrează "
             "distribuția reală.\n")
    for key, r in rule_res.items():
        ds = datasets[key]
        L.append(f"### {ds.spec.title}\n")
        L.append(f"Exemple: train {r['exemple']['train_echilibrat']:_} (echilibrat), val {r['exemple']['val']:_}, "
                 f"test {r['exemple']['test']:_}. Distribuția reală a claselor în test: "
                 f"{r['distributie_clase']['test']} (%).\n".replace("_", "."))
        L.append("| Model | Acuratețe | Acuratețe echilibrată | F1 macro |")
        L.append("|---|---|---|---|")
        for name, m in r["test"].items():
            L.append(f"| {name} | {fmt(m['accuracy'])} | {fmt(m['balanced_accuracy'])} | {fmt(m['macro_f1'])} |")
        mlp_name = list(r["test"])[-1]
        pc = r["test"][mlp_name]["per_clasa"]
        L.append(f"\nF1 pe fiecare clasă ({mlp_name}): " + ", ".join(f"{s}: {fmt(v['f1'])}" for s, v in pc.items()) + "\n")
        t = r["tabel_complet"]
        L.append(f"**Tabelul complet al regulii**: {t['numar_vecinatati_posibile']:_} vecinătăți posibile, "
                 f"{t['vazute_la_antrenare']:_} apar în datele de antrenare.\n".replace("_", "."))
        for name, e in t["modele"].items():
            L.append(f"- {name}: **{e['erori']} vecinătăți greșite** ({e['erori_pe_vecinatati_vazute']} văzute, "
                     f"{e['erori_pe_vecinatati_nevazute']} nevăzute la antrenare)")
        mlp_err = t["modele"][mlp_name]["exemple_erori"]
        if mlp_err:
            L.append(f"\nExemple de vecinătăți greșite de {mlp_name}:\n")
            for e in mlp_err[:8]:
                L.append(f"- `{e['vecinatate']}` ({e['descriere']}): real **{e['real']}**, prezis {e['prezis']}"
                         f"{'' if e['vazuta_la_antrenare'] else ' (nevăzută la antrenare)'}")
        L.append("\n**Rollout** (rețeaua aplică singură regula, pornind din stări inițiale noi):\n")
        for name, ro in r["rollout"].items():
            L.append(f"- {name}: {pct(ro['acuratete_finala_medie'])} celule corecte după "
                     f"{r['parametri']['rollout_steps']} generații, {ro['rollouturi_perfecte']}/{r['parametri']['n_rollouts']} "
                     "rollout-uri perfecte"
                     + (f" (erori doar la generațiile {ro['generatii_cu_erori']}, apoi se corectează)"
                        if 0 < len(ro["generatii_cu_erori"]) <= 5 and ro["acuratete_finala_medie"] == 1.0 else ""))
        L.append("\n**Curba de învățare**:\n")
        L.append("| Fracție din train | Exemple | Acuratețe | F1 macro | Vecinătăți greșite |")
        L.append("|---|---|---|---|---|")
        for c in r["curba_invatare"]:
            L.append(f"| {100 * c['fractie']:g}% | {c['n_train']:_} | {fmt(c['accuracy'])} | {fmt(c['macro_f1'])} | "
                     f"{c['erori_regula']} |".replace("_", "."))
        L.append("")
        for img in ("confuzie_mlp.png", "rollout_acuratete.png", "rollout_exemplu.png", "curba_invatare.png"):
            L.append(f"![{img}]({key}/{img})")
        L.append("")

    L.append("## Partea C (bonus): prezicerea comportamentului pe termen lung\n")
    for key, r in beh_res.items():
        ds = datasets[key]
        L.append(f"### {ds.spec.title}\n")
        L.append(f"Etichete: {r['distributie_etichete']}.\n")
        if r.get("degenerat"):
            L.append(r["explicatie"] + "\n")
            continue
        sp = r["impartire"]
        L.append(f"Rulări train/val/test: {sp['train']}/{sp['val']}/{sp['test']}"
                 f"{' (stratificat pe etichete)' if sp['stratificat'] else ''}.\n")
        L.append("| Model | Intrare (dimensiune) | Acuratețe test | Acuratețe echilibrată | F1 macro | Acuratețe train |")
        L.append("|---|---|---|---|---|---|")
        for name, m in r["modele"].items():
            L.append(f"| {name} | {m['intrare']} ({m['dimensiune_intrare']}) | {fmt(m['test']['accuracy'], 3)} | "
                     f"{fmt(m['test']['balanced_accuracy'], 3)} | {fmt(m['test']['macro_f1'], 3)} | {fmt(m['train_accuracy'], 3)} |")
        L.append(f"\nCel mai bun pe validare: {r['cel_mai_bun_pe_validare']}. Hazardul (acuratețe echilibrată) este "
                 f"{1 / sum(1 for v in r['distributie_etichete'].values() if v):.3f}. MLP-urile și regresia logistică "
                 "folosesc ponderi echilibrate pe clase.\n")
        L.append("**Cât din evoluție vede modelul** (MLP pe trăsăturile primelor k generații):\n")
        L.append("| k generații | Acuratețe echilibrată | F1 macro |")
        L.append("|---|---|---|")
        for c in r["curba_k_generatii"]:
            L.append(f"| {c['k']} | {fmt(c['balanced_accuracy'], 3)} | {fmt(c['macro_f1'], 3)} |")
        L.append(f"\n![confuzie]({key}/confuzie_comportament.png)")
        L.append(f"![k]({key}/comportament_vs_generatii.png)\n")

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def main():
    args = parse_args()
    warnings.filterwarnings("ignore", category=UserWarning, module="sklearn")
    random.seed(args.seed)
    np.random.seed(args.seed)

    if args.quick:
        d_params = DatasetParams(n_runs=60, n_generations=50, label_horizon=100, seed=args.seed)
        r_params = RuleParams(max_train=20_000, max_test=100_000, max_samples_seen=1_000_000,
                              fractions=(0.01, 0.1, 1.0), n_rollouts=5)
        suffix, out_root = "_quick", os.path.join(PROJECT_ROOT, "results", "deliverable3", "quick")
    else:
        d_params, r_params = DatasetParams(seed=args.seed), RuleParams()
        suffix, out_root = "", os.path.join(PROJECT_ROOT, "results", "deliverable3")
    os.makedirs(out_root, exist_ok=True)
    t0 = time.time()

    print("=" * 70)
    print(" CelLab, Deliverable 3: dataset de generații + rețea neuronală")
    print("=" * 70)

    print("\n[A] Dataset-ul de generații (simulatorul din cellab/)")
    datasets = {}
    for key in args.automata:
        datasets[key] = load_or_generate(key, d_params, suffix, regenerate=args.regenerate)
        print(describe(datasets[key]))
    plots.label_distribution({datasets[k].spec.title: [datasets[k].meta["distributie_etichete"][l] for l in LABELS]
                              for k in datasets}, LABELS,
                             f"Comportamentul rulărilor în primele {d_params.label_horizon} generații",
                             os.path.join(out_root, "distributie_etichete.png"))

    rule_res, beh_res = {}, {}
    for key, ds in datasets.items():
        print(f"\n[B] {ds.spec.title}: rețeaua învață regula")
        rule_res[key] = run_rule_experiment(ds, os.path.join(out_root, key), args.seed, r_params)
    for key, ds in datasets.items():
        print(f"\n[C] {ds.spec.title}: comportamentul pe termen lung")
        beh_res[key] = run_behavior_experiment(ds, os.path.join(out_root, key), args.seed, BehaviorParams())

    rows = []
    for key, r in rule_res.items():
        for name, m in r["test"].items():
            err = r["tabel_complet"]["modele"].get(name, {}).get("erori", "")
            rows.append([datasets[key].spec.title, "B: regula (t -> t+1)", name, m["accuracy"],
                         m["balanced_accuracy"], m["macro_f1"], err])
    for key, r in beh_res.items():
        for name, m in r.get("modele", {}).items():
            rows.append([datasets[key].spec.title, "C: comportament", name, m["test"]["accuracy"],
                         m["test"]["balanced_accuracy"], m["test"]["macro_f1"], ""])
    with open(os.path.join(out_root, "sumar.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["automat", "experiment", "model", "accuracy", "balanced_accuracy", "macro_f1",
                    "vecinatati_gresite_tabel_complet"])
        w.writerows(rows)
    with open(os.path.join(out_root, "metrici.json"), "w", encoding="utf-8") as f:
        json.dump({"seed": args.seed, "quick": args.quick,
                   "dataset": {k: d.meta for k, d in datasets.items()},
                   "regula": rule_res, "comportament": beh_res}, f, indent=2, ensure_ascii=False)
    elapsed = time.time() - t0
    write_report(os.path.join(out_root, "RAPORT.md"), datasets, rule_res, beh_res, args, elapsed)

    print("\n" + "=" * 70)
    print(f" Gata în {elapsed:.0f} s. Rezultate: {os.path.relpath(out_root, PROJECT_ROOT)}"
          f"{os.sep}RAPORT.md, sumar.csv, *.png")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
