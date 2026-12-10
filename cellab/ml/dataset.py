"""
Partea A: construirea dataset-ului de generații.

Toate generațiile sunt produse de simulatorul existent (`cellab.CellularAutomata.step`);
aici doar alegem stările inițiale, rulăm simulatorul și salvăm rezultatul în format numpy.

Pentru fiecare rulare se salvează:
  - generațiile 0..n_generations (stările sunt codificate ca indexul lor în lista `states` din JSON);
  - densitatea inițială și seed-ul rulării;
  - eticheta de comportament: stabil / ciclic / activ (+ perioada ciclului și generația în care începe),
    calculată pe un orizont mai lung (`label_horizon`) decât cel salvat.
"""

import json
import os
import random
import time
import zlib
from dataclasses import asdict, dataclass

import numpy as np

from cellab.automaton import CellularAutomata
from cellab.config import load_config
from cellab.paths import PROJECT_ROOT

ML_DIR = os.path.dirname(os.path.abspath(__file__))
DATASETS_DIR = os.path.join(PROJECT_ROOT, "data", "datasets")
FORMAT_VERSION = 1

LABELS = ["stabil", "ciclic", "activ"]
STABLE, CYCLIC, ACTIVE = 0, 1, 2


@dataclass(frozen=True)
class AutomatonSpec:
    """Ce automat simulăm și cum arată grila lui."""
    key: str
    title: str
    config_path: str
    kind: str              # "2d" sau "1d"
    shape: tuple           # (rânduri, coloane) pentru 2D, (lățime,) pentru 1D
    active_split: tuple    # cum se împarte densitatea între stările active (în ordinea din `states`)


SPECS = {
    "life": AutomatonSpec("life", "Game of Life",
                          os.path.join(ML_DIR, "configs", "game_of_life.json"), "2d", (32, 32), (1.0,)),
    "brain": AutomatonSpec("brain", "Brian's Brain",
                           os.path.join(PROJECT_ROOT, "brians_brain.json"), "2d", (32, 32), (0.8, 0.2)),
    "rule30": AutomatonSpec("rule30", "Rule 30",
                            os.path.join(PROJECT_ROOT, "elementary_rule30.json"), "1d", (64,), (1.0,)),
}


@dataclass(frozen=True)
class DatasetParams:
    n_runs: int = 300            # număr de rulări (fiecare cu stare inițială aleatoare)
    n_generations: int = 50      # generații salvate pentru fiecare rulare
    label_horizon: int = 200     # până la ce generație căutăm stabilitate / ciclu
    density_min: float = 0.1
    density_max: float = 0.6
    seed: int = 42


@dataclass
class Dataset:
    spec: AutomatonSpec
    params: DatasetParams
    states: list           # numele stărilor, în ordinea codificării 0, 1, 2...
    dead_index: int
    colors: list           # culorile din JSON (pentru grafice)
    generations: np.ndarray   # (rulări, n_generations+1, H, W) sau (rulări, n_generations+1, W), uint8
    densities: np.ndarray
    labels: np.ndarray        # 0 = stabil, 1 = ciclic, 2 = activ
    periods: np.ndarray       # perioada ciclului (1 = stabil, 0 = activ)
    onsets: np.ndarray        # generația de la care starea începe să se repete (-1 = activ)
    run_seeds: np.ndarray
    meta: dict

    @property
    def n_states(self):
        return len(self.states)


# ---------------------------------------------------------------------------
# Simularea unei rulări cu motorul existent
# ---------------------------------------------------------------------------

def initial_probabilities(automaton, spec, density):
    """Probabilitățile stărilor la generația 0: starea moartă primește 1 - densitate,
    stările active își împart densitatea după `spec.active_split`."""
    active = [s for s in automaton.states if s != automaton.dead_state]
    split = dict(zip(active, spec.active_split))
    return [1.0 - density if s == automaton.dead_state else density * split.get(s, 0.0)
            for s in automaton.states]


def _encoder(states):
    index = {s: i for i, s in enumerate(states)}

    def encode(grid):
        return np.array([[index[cell] for cell in row] for row in grid], dtype=np.uint8)
    return encode


def simulate_run(spec, config, density, run_seed, n_store, horizon):
    """
    Rulează simulatorul pornind dintr-o stare aleatoare cu densitatea dată.
    Returnează (generațiile 0..n_store ca uint8, etichetă, perioadă, generația de start a ciclului).

    Detecția comportamentului: păstrăm un dicționar hash(stare) -> prima generație în care a apărut.
    Când o stare se repetă: perioada = t - prima apariție; perioada 1 = stabil, > 1 = ciclic.
    Dacă nu se repetă nimic până la `horizon`, eticheta este „activ".
    """
    ca = CellularAutomata(config)
    encode = _encoder(ca.states)
    probs = initial_probabilities(ca, spec, density)

    random.seed(run_seed)  # simulatorul folosește modulul `random` pentru starea inițială
    if spec.kind == "2d":
        rows, cols = spec.shape
        ca.generate_random_grid(rows, cols, probs)

        def current():
            return encode(ca.grid)
    else:
        # La 1D grila simulatorului este diagrama spațiu-timp: rândul t = generația t.
        # O facem destul de înaltă ca să nu se deruleze (scroll) în timpul rulării.
        (width,) = spec.shape
        ca.generate_random_grid(max(horizon, n_store) + 1, width, probs)

        def current():
            return encode([ca.grid[ca.generation]])[0]

    first = current()
    stored = [first]
    seen = {first.tobytes(): 0}
    label, period, onset = ACTIVE, 0, -1

    t = 0
    while t < max(horizon, n_store):
        ca.step()
        t += 1
        state = current()
        if t <= n_store:
            stored.append(state)
        if label == ACTIVE and t <= horizon:
            key = state.tobytes()
            if key in seen:
                onset = seen[key]
                period = t - onset
                label = STABLE if period == 1 else CYCLIC
            else:
                seen[key] = t
        if t >= n_store and (label != ACTIVE or t >= horizon):
            break  # avem tot ce ne trebuie: generațiile salvate + eticheta

    return np.stack(stored), label, period, onset


def _check_against_detect_cycle(spec, config, generations, labels, periods, horizon, n_check=5):
    """Verificare de consistență: eticheta noastră coincide cu `CellularAutomata.detect_cycle` din proiect?"""
    if spec.kind != "2d":
        return {"aplicabil": False,
                "motiv": "la 1D, detect_cycle compară toată diagrama spațiu-timp (inclusiv istoricul), "
                         "nu doar rândul curent, deci eticheta se calculează doar pe rândul curent"}
    ca = CellularAutomata(config)
    agree = 0
    n_check = min(n_check, len(generations))
    for i in range(n_check):
        ca.set_grid([[ca.states[v] for v in row] for row in generations[i, 0]])
        has_cycle, period, _, _ = ca.detect_cycle(max_steps=horizon)
        ours_has = labels[i] != ACTIVE
        if has_cycle == ours_has and (not has_cycle or period == periods[i]):
            agree += 1
    return {"aplicabil": True, "rulari_verificate": n_check, "coincid": agree}


# ---------------------------------------------------------------------------
# Generare, salvare, încărcare
# ---------------------------------------------------------------------------

def dataset_paths(key, suffix=""):
    base = os.path.join(DATASETS_DIR, f"{key}{suffix}")
    return base + ".npz", base + ".json"


def _rng_for(params, key, *extra):
    return np.random.default_rng([params.seed, zlib.crc32(key.encode()), *extra])


def generate_dataset(spec, params, suffix="", verbose=True):
    config = load_config(spec.config_path)
    rng = _rng_for(params, spec.key)
    densities = rng.uniform(params.density_min, params.density_max, params.n_runs)
    run_seeds = rng.integers(0, 2**31 - 1, params.n_runs)

    gens, labels, periods, onsets = [], [], [], []
    start = time.time()
    for i in range(params.n_runs):
        g, lab, per, ons = simulate_run(spec, config, float(densities[i]), int(run_seeds[i]),
                                        params.n_generations, params.label_horizon)
        gens.append(g)
        labels.append(lab)
        periods.append(per)
        onsets.append(ons)
        if verbose and ((i + 1) % 50 == 0 or i + 1 == params.n_runs):
            print(f"    {spec.title}: {i + 1}/{params.n_runs} rulări ({time.time() - start:.1f} s)")
    elapsed = time.time() - start

    generations = np.stack(gens).astype(np.uint8)
    labels = np.array(labels, dtype=np.int8)
    periods = np.array(periods, dtype=np.int32)
    onsets = np.array(onsets, dtype=np.int32)

    states = config["states"]
    counts = np.bincount(generations.reshape(-1), minlength=len(states))
    label_counts = np.bincount(labels, minlength=3)
    cyc_periods = periods[labels == CYCLIC]
    period_hist = {int(p): int(c) for p, c in zip(*np.unique(cyc_periods, return_counts=True))}

    meta = {
        "format_version": FORMAT_VERSION,
        "automat": spec.title,
        "cheie": spec.key,
        "fisier_config": os.path.relpath(spec.config_path, PROJECT_ROOT).replace("\\", "/"),
        "config": config,
        "tip": spec.kind,
        "dimensiune_grila": list(spec.shape),
        "conditii_margine": config.get("boundary", "wrap"),
        "vecinatate": "left, current, right" if spec.kind == "1d" else config.get("neighborhood", "moore"),
        "stari": states,
        "codificare_stari": {s: i for i, s in enumerate(states)},
        "parametri": asdict(params),
        "impartire_densitate_stari_active": list(spec.active_split),
        "forma_generations": list(generations.shape),
        "numar_perechi_t_t1": int(params.n_runs * params.n_generations),
        "numar_exemple_celule": int(params.n_runs * params.n_generations * int(np.prod(spec.shape))),
        "distributie_stari": {s: {"numar": int(c), "procent": round(100 * c / counts.sum(), 2)}
                              for s, c in zip(states, counts)},
        "distributie_etichete": {name: int(c) for name, c in zip(LABELS, label_counts)},
        "perioade_cicluri": period_hist,
        "verificare_detect_cycle": _check_against_detect_cycle(
            spec, config, generations, labels, periods, params.label_horizon),
        "timp_generare_secunde": round(elapsed, 2),
    }

    os.makedirs(DATASETS_DIR, exist_ok=True)
    npz_path, json_path = dataset_paths(spec.key, suffix)
    np.savez_compressed(npz_path, generations=generations, densities=densities, labels=labels,
                        periods=periods, onsets=onsets, run_seeds=run_seeds)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    return _make_dataset(spec, params, config, generations, densities, labels, periods, onsets, run_seeds, meta)


def _make_dataset(spec, params, config, generations, densities, labels, periods, onsets, run_seeds, meta):
    states = config["states"]
    dead = config.get("dead_state", states[0])
    colors = [config.get("colors", {}).get(s, "#888888") for s in states]
    return Dataset(spec, params, states, states.index(dead), colors, generations, densities,
                   labels, periods, onsets, run_seeds, meta)


def load_or_generate(key, params, suffix="", regenerate=False, verbose=True):
    """Încarcă dataset-ul din cache dacă a fost generat cu aceiași parametri; altfel îl generează."""
    spec = SPECS[key]
    npz_path, json_path = dataset_paths(key, suffix)
    config = load_config(spec.config_path)
    if not regenerate and os.path.exists(npz_path) and os.path.exists(json_path):
        with open(json_path, encoding="utf-8") as f:
            meta = json.load(f)
        if (meta.get("format_version") == FORMAT_VERSION and meta.get("parametri") == asdict(params)
                and meta.get("config") == config):
            data = np.load(npz_path)
            if verbose:
                print(f"    {spec.title}: încărcat din cache ({os.path.relpath(npz_path, PROJECT_ROOT)})")
            return _make_dataset(spec, params, config, data["generations"], data["densities"],
                                 data["labels"], data["periods"], data["onsets"], data["run_seeds"], meta)
    return generate_dataset(spec, params, suffix, verbose)


def describe(ds):
    """Statistici despre dataset, pentru consolă."""
    m = ds.meta
    lines = [
        f"  Automat: {ds.spec.title}  |  grilă {'x'.join(map(str, ds.spec.shape))}  |  margini: {m['conditii_margine']}",
        f"  Rulări: {ds.params.n_runs}  |  generații salvate / rulare: {ds.params.n_generations}  "
        f"|  orizont etichete: {ds.params.label_horizon}",
        f"  Exemple (celulă, t -> t+1): {m['numar_exemple_celule']:_}".replace("_", "."),
        "  Distribuția stărilor: " + ", ".join(f"{s} {v['procent']}%" for s, v in m["distributie_stari"].items()),
        "  Etichete comportament: " + ", ".join(f"{k} {v}" for k, v in m["distributie_etichete"].items()),
    ]
    if m["perioade_cicluri"]:
        lines.append("  Perioade cicluri: " + ", ".join(f"{p}: {c}" for p, c in m["perioade_cicluri"].items()))
    chk = m["verificare_detect_cycle"]
    if chk.get("aplicabil"):
        lines.append(f"  Verificare cu detect_cycle din proiect: {chk['coincid']}/{chk['rulari_verificate']} coincid")
    return "\n".join(lines)
