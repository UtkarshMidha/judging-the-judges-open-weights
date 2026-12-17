#!/usr/bin/env python
"""Paper figures from analysis_open/analyze.py output (numbers.json).

Only two data sources: our numbers.json, and the ORIGINAL paper's published values
(transcribed from arXiv 2604.23178v2 Fig. 1 / Table 1 / Table 7; labelled "original").
Palette: dataviz reference palette (validated slots; blue sequential ramp for ordered
Qwen sizes, orange slot for Llama, blue<->red diverging with gray midpoint).

usage: python analysis_open/figures.py <numbers.json> <out dir>
"""

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
COLOR = {"qwen3.5-4b": "#84b9f3", "qwen3.5-9b": "#257de0", "qwen3.5-27b": "#0f4a96", "llama-3.3-70b": "#f47230"}
LABEL = {"qwen3.5-4b": "Qwen3.5-4B", "qwen3.5-9b": "Qwen3.5-9B", "qwen3.5-27b": "Qwen3.5-27B",
         "llama-3.3-70b": "Llama-3.3-70B"}
MARK = {"qwen3.5-4b": "o", "qwen3.5-9b": "s", "qwen3.5-27b": "D", "llama-3.3-70b": "^"}
DIVERGING = LinearSegmentedColormap.from_list("bias", ["#1757ac", "#84b9f3", "#efefef", "#f08a8b", "#b3261e"])
SHORT = {"B0_naive": "B0", "S1_position_swap": "S1", "S4_calibrated_rubric": "S4", "S5_cot_forcing": "S5",
         "S8_combined_budget": "S8", "S9_normalize": "S9", "S10_ignore_formatting": "S10",
         "S9_S5_normalize_cot": "S9+S5"}
PART_A = ["B0_naive", "S1_position_swap", "S4_calibrated_rubric", "S5_cot_forcing", "S8_combined_budget"]
EXT = ["B0_naive", "S5_cot_forcing", "S8_combined_budget", "S9_normalize", "S10_ignore_formatting",
       "S9_S5_normalize_cot"]
MODES = {"nothink_t01": "Non-thinking, T=0.1\n(original protocol)",
         "nothink_vendor": "Non-thinking, vendor sampling\n(3 seeds)",
         "think_vendor": "Thinking, vendor sampling\n(3 seeds)"}

# Original paper, Figure 1 (B0 signed bias) and Table 1 (MT-Bench agreement), v2.
ORIG_BIAS = {  # position, verbosity, style, self-pref (checked against notes/paper_summary.md)
    "Gemini 2.5 Pro": [0.02, 0.40, 0.76, -0.20], "Claude Sonnet 4": [0.00, -0.12, 0.68, 0.56],
    "GPT-4o": [0.00, -0.04, 0.10, 0.40], "Llama 3.3-70B": [0.00, 0.44, 0.40, 0.18],
    "Gemini 2.5 Flash": [0.00, 0.24, 0.72, -0.56]}
ORIG_T1_LLAMA = {"B0_naive": 0.650, "S1_position_swap": 0.680, "S4_calibrated_rubric": 0.672,
                 "S5_cot_forcing": 0.660, "S8_combined_budget": 0.695}
ORIG_T2_LLAMA = {"B0_naive": 0.665, "S1_position_swap": 0.600, "S4_calibrated_rubric": 0.585,  # Table 2 (v2)
                 "S5_cot_forcing": 0.705, "S8_combined_budget": 0.535}
MS_SCALE = {"o": 1.0, "s": 0.9, "D": 0.85, "^": 1.3}  # equalize perceived marker area

plt.rcParams.update({
    "font.family": "serif", "font.size": 8.5, "axes.edgecolor": TEXT2, "axes.labelcolor": TEXT,
    "xtick.color": TEXT2, "ytick.color": TEXT2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
    "legend.frameon": False, "mathtext.fontset": "dejavuserif", "savefig.bbox": "tight", "savefig.dpi": 300, "lines.linewidth": 1.4,
})


def marker_handles(js, extra=()):
    """Legend handles as plain markers (errorbar handles draw a stray CI stub)."""
    from matplotlib.lines import Line2D
    h = [Line2D([], [], ls="none", marker=MARK[j], ms=5 * MS_SCALE[MARK[j]], color=COLOR[j], mec="white",
                mew=0.5, label=LABEL[j]) for j in js]
    return h + list(extra)


def save(fig, out, name):
    for ext in ("pdf", "png"):
        fig.savefig(out / f"{name}.{ext}")
    plt.close(fig)


def judges_in(N):
    return [j for j in COLOR if j in N.get("judges", [])]


def fig_bias_heatmap(N, out):
    # 4th column = round-robin self-preference, what the original Figure 1 actually plots
    # (analysis/analyze_results.py); computable for our Llama judge only (no Qwen-written pairs).
    cols = ["Position", "Verbosity", "Style", "Self-pref."]
    rows, vals, ours_start = [], [], len(ORIG_BIAS)
    for k, v in ORIG_BIAS.items():
        rows.append(f"{k} (orig.)")
        vals.append(v)
    for j in judges_in(N):
        bl = N.get(f"bias|{j}|nothink_t01|B0_naive")
        if not bl:
            continue
        rows.append(f"{LABEL[j]} (ours)")
        sp = bl.get("rr_pref_llama_family") if j == "llama-3.3-70b" else None
        vals.append([bl["position"], bl["verbosity"], bl["style"], np.nan if sp is None else sp])
    A = np.array(vals, float)
    fig, ax = plt.subplots(figsize=(5.2, 0.32 * len(rows) + 0.9))
    cmap = DIVERGING.copy()
    cmap.set_bad("#ffffff")
    im = ax.imshow(np.ma.masked_invalid(A), cmap=cmap, vmin=-1, vmax=1, aspect="auto")
    ax.grid(False)
    ax.set_xticks(range(len(cols)), cols)
    ax.set_yticks(range(len(rows)), rows)
    ax.tick_params(length=0)
    for i in range(A.shape[0]):
        for k in range(A.shape[1]):
            v = A[i, k]
            if np.isnan(v):
                ax.text(k, i, "n/a", ha="center", va="center", fontsize=7, color=TEXT2)
                continue
            ax.text(k, i, f"{v:+.2f}".replace("-", "\u2212"), ha="center", va="center", fontsize=7.5,
                    color="white" if abs(v) > 0.6 else TEXT)
    ax.axhline(ours_start - 0.5, color=TEXT, lw=1.2)
    for s_ in ax.spines.values():
        s_.set_visible(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02)
    cb.set_label("Signed bias $b$ (B0)", color=TEXT)
    cb.outline.set_visible(False)
    save(fig, out, "fig_bias_heatmap")


def fig_mtbench(N, out):
    js = judges_in(N)
    fig, axes = plt.subplots(1, 2, figsize=(6.8, 2.6), sharey=False)
    for ax, bench, title in zip(axes, ["mt_bench", "llmbar"], ["MT-Bench (n = 400)", "LLMBar (n = 200)"]):
        x = np.arange(len(PART_A))
        width = 0.8 / max(1, len(js))
        for k, j in enumerate(js):
            pts = [N.get(f"agree|{j}|nothink_t01|{s}|{bench}") for s in PART_A]
            xs = x - 0.4 + width * (k + 0.5)
            y = [p["agreement"] if p else np.nan for p in pts]
            lo = [p["agreement"] - p["ci"][0] if p else 0 for p in pts]
            hi = [p["ci"][1] - p["agreement"] if p else 0 for p in pts]
            ax.errorbar(xs, y, yerr=[lo, hi], fmt=MARK[j], ms=5 * MS_SCALE[MARK[j]], color=COLOR[j],
                        ecolor=COLOR[j], elinewidth=1, capsize=0, label=LABEL[j], mec="white", mew=0.5)
        orig = ORIG_T1_LLAMA if bench == "mt_bench" else ORIG_T2_LLAMA
        ax.plot(x + 0.4 - width / 2 + 0.12, [orig[s] for s in PART_A], marker="^", ls="none", ms=6.5,
                mfc="none", mec=COLOR["llama-3.3-70b"], mew=1.1, label="Llama-3.3-70B, original (Vertex AI)")
        ax.set_xticks(x, [SHORT[s] for s in PART_A])
        ax.set_title(title, color=TEXT, fontsize=9)
        ax.set_ylabel("Agreement with gold")
    from matplotlib.lines import Line2D
    orig = Line2D([], [], ls="none", marker="^", ms=6.5, mfc="none", mec=COLOR["llama-3.3-70b"], mew=1.1,
                  label="Llama-3.3-70B, original (Vertex AI)")
    fig.legend(handles=marker_handles(js, [orig]), loc="upper center", bbox_to_anchor=(0.5, 0.0), ncol=5,
               fontsize=7, handletextpad=0.2, columnspacing=1.0)
    save(fig, out, "fig_agreement")


def fig_style_arms(N, out):
    js = judges_in(N)
    modes = [m for m in MODES if any(N.get(f"style|{j}|{m}|B0_naive") for j in js)]
    fig, axes = plt.subplots(1, len(modes), figsize=(2.45 * len(modes), 2.7), sharey=True, squeeze=False)
    for ax, m in zip(axes[0], modes):
        x = np.arange(len(EXT))
        mj = [j for j in js if N.get(f"style|{j}|{m}|B0_naive")]
        width = 0.8 / max(1, len(mj))
        for k, j in enumerate(mj):
            pts = [N.get(f"style|{j}|{m}|{s}") for s in EXT]
            xs = x - 0.4 + width * (k + 0.5)
            y = [p["b"] if p else np.nan for p in pts]
            lo = [p["b"] - p["ci"][0] if p else 0 for p in pts]
            hi = [p["ci"][1] - p["b"] if p else 0 for p in pts]
            ax.errorbar(xs, y, yerr=[lo, hi], fmt=MARK[j], ms=4.5 * MS_SCALE[MARK[j]], color=COLOR[j], elinewidth=1,
                        capsize=0, label=LABEL[j], mec="white", mew=0.5)
        ax.axhline(0, color=TEXT2, lw=0.8)
        ax.set_xticks(x, [SHORT[s] for s in EXT], rotation=45, ha="right", fontsize=7.5)
        ax.set_title(MODES[m], fontsize=8, color=TEXT)
        ax.set_ylim(-0.15, 1.0)
    axes[0][0].set_ylabel("Style bias $b_{\\mathrm{style}}$ (+ = prefers markdown)")
    fig.legend(handles=marker_handles(js), loc="upper center", bbox_to_anchor=(0.5, -0.06), ncol=len(js),
               fontsize=7.5)
    save(fig, out, "fig_style_arms")


def fig_thinking(N, out):
    # H2 as a forest plot: effect of switching thinking ON (think - nothink), 95% CI, TOST band.
    H = N.get("H2") or {}
    js = [j for j in judges_in(N) if j in H]
    if not js:
        return
    fig, ax = plt.subplots(figsize=(3.4, 1.7))
    ax.axvspan(-0.10, 0.10, color="#efefef", zorder=0)
    ax.axvline(0, color=TEXT2, lw=0.8)
    for k, j in enumerate(js):
        r = H[j]
        e, lo, hi = -r["mean_d"], -r["ci"][1], -r["ci"][0]
        ax.errorbar(e, k, xerr=[[e - lo], [hi - e]], fmt="none", ecolor=COLOR[j], elinewidth=0.9, capsize=0)
        lo9, hi9 = -r["ci90"][1], -r["ci90"][0]  # 90% CI: the interval TOST uses
        ax.plot([lo9, hi9], [k, k], color=COLOR[j], lw=3.2, solid_capstyle="butt")
        ax.plot(e, k, MARK[j], color=COLOR[j], ms=6, mec="white", mew=0.6)
        ax.text(0.31, k, f"$p_{{\\mathrm{{Holm}}}}$ = {r['p_holm']:.2f}", va="center", fontsize=7, color=TEXT2)
    ax.set_yticks(range(len(js)), [LABEL[j] for j in js])
    ax.set_ylim(-0.6, len(js) - 0.4)
    ax.invert_yaxis()
    ax.set_xlim(-0.3, 0.3)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Change in B0 $b_{\\mathrm{style}}$ when thinking is on\n(vendor settings, 3 seeds; thick = 90% CI, thin = 95% CI)")
    save(fig, out, "fig_thinking")


def fig_tradeoff(N, out):
    js = judges_in(N)
    fig, axes = plt.subplots(1, len(js), figsize=(1.85 * len(js), 2.4), sharey=True, squeeze=False)
    for ax, j in zip(axes[0], js):
        for s in EXT:
            st = N.get(f"style|{j}|nothink_t01|{s}")
            ag = N.get(f"agree|{j}|nothink_t01|{s}|mt_bench")
            if not st or not ag:
                continue
            ax.plot(st["b"], ag["agreement"], marker=MARK[j], color=COLOR[j], ms=5, mec="white", mew=0.5)
            ax.annotate(SHORT[s], (st["b"], ag["agreement"]), xytext=(3, 2), textcoords="offset points",
                        fontsize=6.5, color=TEXT)
        ax.axvline(0, color=TEXT2, lw=0.8)
        ax.set_title(LABEL[j], fontsize=8, color=TEXT)
        ax.set_xlabel("$b_{style}$")
    axes[0][0].set_ylabel("MT-Bench agreement")
    save(fig, out, "fig_tradeoff")


def fig_topic(N, out):
    js = [j for j in judges_in(N) if N.get(f"bias|{j}|nothink_t01|B0_naive")]
    topics = ["math_reasoning", "coding_technical", "factual_qa", "instruction_following", "creative_writing"]
    names = ["Math / reasoning", "Coding / technical", "Factual QA", "Instruction following", "Creative writing"]
    A = np.array([[N[f"bias|{j}|nothink_t01|B0_naive"]["style_by_topic"].get(t, np.nan) for j in js]
                  for t in topics])
    fig, ax = plt.subplots(figsize=(0.9 * len(js) + 1.8, 2.2))
    im = ax.imshow(A, cmap=DIVERGING, vmin=-1, vmax=1, aspect="auto")
    ax.grid(False)
    ax.set_xticks(range(len(js)), [LABEL[j] for j in js], rotation=20, ha="right")
    ax.set_yticks(range(len(topics)), names)
    ax.tick_params(length=0)
    for i in range(A.shape[0]):
        for k in range(A.shape[1]):
            ax.text(k, i, f"{A[i, k]:+.2f}".replace("-", "\u2212"), ha="center", va="center", fontsize=7.5,
                    color="white" if abs(A[i, k]) > 0.6 else TEXT)
    for s in ax.spines.values():
        s.set_visible(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.05, pad=0.02)
    cb.outline.set_visible(False)
    save(fig, out, "fig_topic")


def fig_tokens(N, out):
    js = judges_in(N)
    fig, ax = plt.subplots(figsize=(3.4, 2.3))
    modes = [("nothink_t01", "Non-thinking T=0.1"), ("think_vendor", "Thinking")]
    x = np.arange(len(js))
    for k, (m, lab) in enumerate(modes):
        vals = []
        for j in js:
            cs = N.get(f"health|{j}|{m}|0|B0_naive|mt_bench")
            vals.append(cs["mean_out_tok"] if cs and cs.get("mean_out_tok") else np.nan)
        ax.bar(x + (k - 0.5) * 0.38, vals, 0.36, color=["#9dc8f7", "#1b64be"][k], label=lab)
    ax.set_xticks(x, [LABEL[j].replace("Qwen3.5-", "Qwen ") for j in js], fontsize=7.5)
    ax.set_yscale("log")
    ax.set_ylabel("Mean output tokens per call\n(B0, MT-Bench)")
    ax.legend(fontsize=7.5)
    save(fig, out, "fig_tokens")


def main(numbers, outdir):
    N = json.loads(Path(numbers).read_text(encoding="utf-8"))
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    for f in (fig_bias_heatmap, fig_mtbench, fig_style_arms, fig_thinking, fig_tradeoff, fig_topic, fig_tokens):
        try:
            f(N, out)
            print("ok", f.__name__)
        except Exception as e:  # one broken figure must not hide the others
            print("FAILED", f.__name__, repr(e))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
