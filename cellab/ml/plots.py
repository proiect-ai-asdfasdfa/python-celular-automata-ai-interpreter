"""Graficele pentru Deliverable 3 (salvate ca PNG, fără fereastră: backend Agg)."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, ListedColormap  # noqa: E402

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]   # culori categorice, mereu în această ordine
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
SEQ = LinearSegmentedColormap.from_list(
    "seq_blue", ["#ffffff", "#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"])
ERR = "#ec4647"

plt.rcParams.update({
    "font.size": 10, "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlecolor": INK,
    "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "text.color": INK,
    "axes.edgecolor": AXIS, "legend.frameon": False, "figure.dpi": 100, "savefig.dpi": 150,
    "savefig.bbox": "tight", "figure.facecolor": "white", "axes.facecolor": "white",
})


def _style(ax, grid_axis="y"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    if grid_axis:
        ax.grid(axis=grid_axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def _caption(fig, text):
    if text:
        fig.text(0.01, -0.02, text, ha="left", va="top", fontsize=8.5, color=INK2, wrap=True)


def confusion(cm, labels, title, path, caption=None):
    """Matrice de confuzie normalizată pe rânduri (procent din fiecare clasă reală), cu numerele absolute."""
    cm = np.asarray(cm, dtype=float)
    rows = cm.sum(axis=1, keepdims=True)
    norm = np.divide(cm, rows, out=np.zeros_like(cm), where=rows > 0)
    n = len(labels)
    fig, ax = plt.subplots(figsize=(max(6.0, 1.3 * n + 2.2), 1.1 * n + 1.8))
    ax.imshow(norm, cmap=SEQ, vmin=0, vmax=1)
    for i in range(n):
        for j in range(n):
            color = "white" if norm[i, j] > 0.55 else INK
            ax.text(j, i, f"{100 * norm[i, j]:.1f}%\n({int(cm[i, j]):_})".replace("_", "."),
                    ha="center", va="center", fontsize=9, color=color)
    ax.set_xticks(range(n), labels)
    ax.set_yticks(range(n), labels)
    ax.set_xlabel("Clasa prezisă")
    ax.set_ylabel("Clasa reală")
    fig.suptitle(title, x=0.01, ha="left", fontsize=12, fontweight="bold", color=INK)
    for s in ax.spines.values():
        s.set_visible(False)
    _caption(fig, caption or "Procent din fiecare rând (clasa reală); între paranteze, numărul de exemple.")
    fig.savefig(path)
    plt.close(fig)


def rollout_curves(steps, curves, title, path, caption):
    """curves: listă de (nume, medie[T], minim[T], maxim[T]); banda min–max doar pentru prima serie."""
    fig, ax = plt.subplots(figsize=(7, 4))
    for i, (name, mean, lo, hi) in enumerate(curves):
        color = SERIES[i % len(SERIES)]
        if i == 0:
            ax.fill_between(steps, 100 * lo, 100 * hi, color=color, alpha=0.15, linewidth=0)
        ax.plot(steps, 100 * mean, color=color, linewidth=2, label=name)
    ymin = min(100 * c[2].min() for c in curves)
    ax.set_ylim(max(0, ymin - 3), 101)
    ax.set_xlim(steps[0], steps[-1])
    ax.set_xlabel("Generația (pași aplicați doar de rețea, pe propriile predicții)")
    ax.set_ylabel("Celule corecte față de simulator (%)")
    ax.set_title(title, loc="left")
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0))
    _style(ax)
    _caption(fig, caption)
    fig.savefig(path)
    plt.close(fig)


def learning_curve(rows, title, path, n_patterns_total, caption):
    """rows: listă de dict cu n_train, macro_f1, erori_regula. Două panouri, fiecare cu axa lui."""
    n = np.array([r["n_train"] for r in rows])
    f1 = np.array([r["macro_f1"] for r in rows])
    err = np.array([r["erori_regula"] for r in rows])
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 3.8))
    a1.plot(n, f1, color=SERIES[0], linewidth=2, marker="o", markersize=7)
    a1.set_xscale("log")
    a1.set_ylim(min(0.95 * f1.min(), 0.9), 1.005)
    a1.set_xlabel("Exemple de antrenare (scală logaritmică)")
    a1.set_ylabel("F1 macro pe setul de test")
    a1.set_title("F1 macro (test)", loc="left")
    a1.annotate(f"{f1[-1]:.4f}", (n[-1], f1[-1]), textcoords="offset points", xytext=(0, -16),
                ha="center", fontsize=9, color=INK2)
    a1.annotate(f"{f1[0]:.3f}", (n[0], f1[0]), textcoords="offset points", xytext=(0, 8),
                ha="center", fontsize=9, color=INK2)
    _style(a1)
    a2.plot(n, err, color=SERIES[0], linewidth=2, marker="o", markersize=7)
    a2.set_xscale("log")
    a2.set_ylim(bottom=0, top=max(1, err.max()) * 1.15)
    a2.set_xlabel("Exemple de antrenare (scală logaritmică)")
    a2.set_ylabel(f"Vecinătăți greșite (din {n_patterns_total:_})".replace("_", "."))
    a2.set_title("Erori în tabelul complet al regulii", loc="left")
    for x, e in zip(n, err):
        a2.annotate(str(int(e)), (x, e), textcoords="offset points", xytext=(0, 8), ha="center",
                    fontsize=9, color=INK2)
    _style(a2)
    fig.suptitle(title, x=0.01, ha="left", fontsize=12, fontweight="bold", color=INK)
    fig.tight_layout()
    _caption(fig, caption)
    fig.savefig(path)
    plt.close(fig)


def rollout_example_2d(truth, preds, steps, state_colors, state_names, title, path):
    """Grilă de imagini: rândul 1 simulatorul, apoi câte un rând pentru fiecare model; erorile cu roșu."""
    cmap = ListedColormap(state_colors)
    n_rows = 1 + len(preds)
    fig, axes = plt.subplots(n_rows, len(steps), figsize=(2.0 * len(steps) + 1.2, 2.1 * n_rows + 0.6))
    axes = np.atleast_2d(axes)
    for j, t in enumerate(steps):
        axes[0, j].imshow(truth[t], cmap=cmap, vmin=0, vmax=len(state_colors) - 1, interpolation="nearest")
        axes[0, j].set_title(f"t = {t}", fontsize=10, fontweight="normal")
        for i, (name, traj) in enumerate(preds, start=1):
            ax = axes[i, j]
            ax.imshow(traj[t], cmap=cmap, vmin=0, vmax=len(state_colors) - 1, interpolation="nearest")
            wrong = traj[t] != truth[t]
            overlay = np.zeros(wrong.shape + (4,))
            overlay[wrong] = matplotlib.colors.to_rgba(ERR)
            ax.imshow(overlay, interpolation="nearest")
            ax.set_xlabel(f"{100 * (1 - wrong.mean()):.1f}% corect", fontsize=8.5, color=INK2)
    row_names = ["Simulator"] + [name for name, _ in preds]
    for i, name in enumerate(row_names):
        axes[i, 0].set_ylabel(name, fontsize=10, color=INK)
    for ax in axes.ravel():
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_color(AXIS)
    fig.suptitle(title, x=0.01, ha="left", fontsize=12, fontweight="bold", color=INK)
    legend = ", ".join(f"{n} = {c}" for n, c in zip(state_names, state_colors))
    _caption(fig, f"Culorile stărilor din JSON ({legend}). Celulele greșite față de simulator sunt marcate cu roșu.")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def rollout_example_1d(truth, preds, state_colors, title, path):
    """Diagrame spațiu-timp (timpul în jos): simulator + modele; erorile cu roșu."""
    cmap = ListedColormap(state_colors)
    panels = [("Simulator", truth, None)] + [(n, p, p != truth) for n, p in preds]
    fig, axes = plt.subplots(1, len(panels), figsize=(3.3 * len(panels), 3.6))
    for ax, (name, img, wrong) in zip(axes, panels):
        ax.imshow(img, cmap=cmap, vmin=0, vmax=len(state_colors) - 1, interpolation="nearest", aspect="auto")
        if wrong is not None:
            overlay = np.zeros(wrong.shape + (4,))
            overlay[wrong] = matplotlib.colors.to_rgba(ERR)
            ax.imshow(overlay, interpolation="nearest", aspect="auto")
            name = f"{name}\n{100 * (1 - wrong.mean()):.1f}% corect"
        ax.set_title(name, fontsize=10, fontweight="normal")
        ax.set_xticks([])
        ax.set_xlabel("celule")
    axes[0].set_ylabel("generația")
    fig.suptitle(title, x=0.01, ha="left", fontsize=12, fontweight="bold", color=INK, y=1.04)
    _caption(fig, "Fiecare rând este o generație (timpul curge în jos). Celulele greșite sunt marcate cu roșu.")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def label_distribution(table, labels, title, path):
    """table: dict automat -> listă de număr de rulări pe etichetă. Bare grupate."""
    names = list(table)
    x = np.arange(len(names))
    w = 0.8 / len(labels)
    fig, ax = plt.subplots(figsize=(7, 3.8))
    for i, lab in enumerate(labels):
        vals = [table[n][i] for n in names]
        ax.bar(x + (i - (len(labels) - 1) / 2) * w, vals, width=w - 0.02, color=SERIES[i], label=lab,
               edgecolor="white", linewidth=1)
    ax.set_xticks(x, names)
    ax.set_ylabel("Număr de rulări")
    ax.set_ylim(0, 1.2 * max(max(v) for v in table.values()))
    ax.set_title(title, loc="left")
    ax.legend(loc="upper right", ncols=len(labels))
    _style(ax)
    fig.savefig(path)
    plt.close(fig)


def behavior_vs_k(rows, chance, title, path, caption):
    """Acuratețea echilibrată (test) în funcție de câte generații de la început vede modelul."""
    k = np.array([r["k"] for r in rows])
    ba = np.array([r["balanced_accuracy"] for r in rows])
    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.axhline(chance, color=INK2, linewidth=1, linestyle="--")
    ax.annotate(f"nivelul hazardului ({chance:.2f})", (k[-1], chance), textcoords="offset points",
                xytext=(0, -14), ha="right", fontsize=9, color=INK2)
    ax.plot(k, ba, color=SERIES[0], linewidth=2, marker="o", markersize=7)
    for x, v in zip(k, ba):
        ax.annotate(f"{v:.2f}", (x, v), textcoords="offset points", xytext=(0, 9), ha="center",
                    fontsize=9, color=INK2)
    ax.set_ylim(0, 1.05)
    ax.set_xticks(k)
    ax.set_xlabel("Generații observate de model (0 = doar starea inițială)")
    ax.set_ylabel("Acuratețe echilibrată (test)")
    ax.set_title(title, loc="left")
    _style(ax)
    _caption(fig, caption)
    fig.savefig(path)
    plt.close(fig)
