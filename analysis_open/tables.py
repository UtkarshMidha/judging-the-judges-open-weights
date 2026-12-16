#!/usr/bin/env python
"""LaTeX tables for the paper, generated only from numbers.json (no hand-copied values).
Original-paper rows come from notes/paper_summary.md (Tables 1, 2, 8; Figure 1) and are labelled.

usage: python analysis_open/tables.py <numbers.json> <out dir>
"""

import json
import sys
from pathlib import Path

LABEL = {"qwen3.5-4b": "Qwen3.5-4B", "qwen3.5-9b": "Qwen3.5-9B", "qwen3.5-27b": "Qwen3.5-27B",
         "llama-3.3-70b": "Llama-3.3-70B"}
PART_A = ["B0_naive", "S1_position_swap", "S4_calibrated_rubric", "S5_cot_forcing", "S8_combined_budget"]
EXT = ["B0_naive", "S5_cot_forcing", "S8_combined_budget", "S9_normalize", "S10_ignore_formatting",
       "S9_S5_normalize_cot"]
SHORT = {"B0_naive": "B0", "S1_position_swap": "S1", "S4_calibrated_rubric": "S4", "S5_cot_forcing": "S5",
         "S8_combined_budget": "S8", "S9_normalize": "S9", "S10_ignore_formatting": "S10",
         "S9_S5_normalize_cot": "S9+S5"}
MODE = {"nothink_t01": "non-think, $T{=}0.1$", "nothink_vendor": "non-think, vendor", "think_vendor": "think, vendor"}
# Original paper (v2), transcribed in notes/paper_summary.md.
ORIG_T1 = {"Gemini 2.5 Pro": [.660, .667, .660, .662, .655], "Claude Sonnet 4": [.580, .588, .600, .652, .695],
           "GPT-4o": [.650, .665, .640, .654, .657], "Llama 3.3-70B": [.650, .680, .672, .660, .695],
           "Gemini 2.5 Flash": [.635, .682, .655, .655, .710]}
ORIG_T2 = {"Gemini 2.5 Pro": [.835, .760, .840, .835, .765], "Claude Sonnet 4": [.740, .700, .740, .870, .780],
           "GPT-4o": [.734, .623, .719, .764, .653], "Llama 3.3-70B": [.665, .600, .585, .705, .535],
           "Gemini 2.5 Flash": [.800, .785, .820, .830, .810]}
ORIG_FIG1 = {"Gemini 2.5 Pro": [.02, .40, .76, -.20], "Claude Sonnet 4": [.00, -.12, .68, .56],
             "GPT-4o": [.00, -.04, .10, .40], "Llama 3.3-70B": [.00, .44, .40, .18],
             "Gemini 2.5 Flash": [.00, .24, .72, -.56]}  # position, verbosity, style, self-pref
ORIG_TRUNC_B0 = {"Gemini 2.5 Pro": 1.00, "Claude Sonnet 4": 1.00, "GPT-4o": 0.96, "Llama 3.3-70B": 0.88,
                 "Gemini 2.5 Flash": 1.00}


def m(x):  # math minus
    return x.replace("-", "$-$")


def f3(x):
    return "--" if x is None else f"{x:.3f}"


def s2(x):
    return "--" if x is None else m(f"{x:+.2f}")


def s3(x):
    return "--" if x is None else m(f"{x:+.3f}")


def pv(p):
    return "--" if p is None else ("$<$0.001" if p < 0.001 else f"{p:.3f}")


def judges(N):
    return [j for j in LABEL if j in N.get("judges", [])]


def tab_agreement(N, bench, caption, label):
    orig = ORIG_T1 if bench == "mt_bench" else ORIG_T2
    mc, ho = N.get(f"mcnemar|{bench}", {}), N.get(f"holm|{bench}", {})
    L = [r"\begin{table}[t]", r"\centering\small", rf"\caption{{{caption}}}", rf"\label{{{label}}}",
         r"\begin{adjustbox}{max width=\linewidth}\begin{tabular}{l" + "c" * len(PART_A) + "}", r"\toprule",
         "Judge & " + " & ".join(SHORT[s] for s in PART_A) + r" \\", r"\midrule",
         r"\multicolumn{6}{l}{\emph{Ours: open weights, vLLM, BF16, $T{=}0.1$, seed 0}} \\"]
    for j in judges(N):
        cells = []
        best = max((N.get(f"agree|{j}|nothink_t01|{s}|{bench}") or {}).get("agreement", -1) for s in PART_A)
        for s in PART_A:
            a = N.get(f"agree|{j}|nothink_t01|{s}|{bench}")
            if not a:
                cells.append("--")
                continue
            txt = f"{a['agreement']:.3f}"
            if a["agreement"] == best:
                txt = rf"\textbf{{{txt}}}"
            t = mc.get(f"{j}|{s}")
            if t and t["p"] < 0.05:
                txt += "$^{*}$"
            if ho.get(f"{j}|{s}", 1) < 0.05:
                txt += r"$^{\dagger}$"
            cells.append(txt + rf" {{\scriptsize[{a['ci'][0]:.2f},{a['ci'][1]:.2f}]}}")
        L.append(f"{LABEL[j]} & " + " & ".join(cells) + r" \\")
    L += [r"\midrule", r"\multicolumn{6}{l}{\emph{Original (API judges), as published}} \\"]
    for k, v in orig.items():
        L.append(f"{k} & " + " & ".join(f"{x:.3f}" for x in v) + r" \\")
    L += [r"\bottomrule", r"\end{tabular}\end{adjustbox}", r"\end{table}"]
    return "\n".join(L)


def tab_bias(N):
    L = [r"\begin{table}[t]", r"\centering\small",
         r"\caption{B0 signed bias on the 375-pair diagnostic set ($T{=}0.1$, seed 0). Positive = prefers slot A "
         r"(position), the longer response (verbosity, length-aware), or the markdown response (style, "
         r"position-averaged). Self-pref.\ = preference for own-family responses on the round-robin pairs, the "
         r"quantity the original's Figure~1 plots (computable for Llama only: no pair contains a Qwen response). "
         r"Gem.\ vs.\ Cl.\ = preference for Gemini~2.5 Pro over Claude Sonnet~4 content (not reported in the original). "
         r"Trunc.\ = accuracy on truncation pairs.}",
         r"\label{tab:bias}", r"\begin{adjustbox}{max width=\linewidth}\begin{tabular}{lcccccc}", r"\toprule",
         r"Judge & Position & Verbosity & Style & Self-pref. & Gem.\ vs.\ Cl. & Trunc. acc. \\", r"\midrule",
         r"\multicolumn{7}{l}{\emph{Ours}} \\"]
    for j in judges(N):
        b = N.get(f"bias|{j}|nothink_t01|B0_naive")
        if b:
            sp = s2(b.get("rr_pref_llama_family")) if j == "llama-3.3-70b" else "n/a"
            L.append(f"{LABEL[j]} & {s2(b['position'])} & {s2(b['verbosity'])} & {s2(b['style'])} & {sp} & "
                     f"{s2(b['model_pref_gemini_vs_claude'])} & {b['truncation_acc']:.2f}" + r" \\")
    L += [r"\midrule", r"\multicolumn{7}{l}{\emph{Original, as published (Fig.~1, Table~8)}} \\"]
    for k, v in ORIG_FIG1.items():
        L.append(f"{k} & {s2(v[0])} & {s2(v[1])} & {s2(v[2])} & {s2(v[3])} & -- & {ORIG_TRUNC_B0[k]:.2f}" + r" \\")
    L += [r"\bottomrule", r"\end{tabular}\end{adjustbox}", r"\end{table}"]
    return "\n".join(L)


def tab_style(N):
    L = [r"\begin{table*}[t]", r"\centering\small",
         r"\caption{Position-averaged style bias $b_{\text{style}}$ by arm and decoding mode (50 questions; "
         r"vendor modes average seeds 0--2 per question). 95\% question-cluster bootstrap CIs in brackets.}",
         r"\label{tab:style}", r"\begin{adjustbox}{max width=\linewidth}\begin{tabular}{ll" + "c" * len(EXT) + "}", r"\toprule",
         "Judge & Mode & " + " & ".join(SHORT[s] for s in EXT) + r" \\", r"\midrule"]
    for j in judges(N):
        for mode in MODE:
            vals = [N.get(f"style|{j}|{mode}|{s}") for s in EXT]
            if not any(vals):
                continue
            # CI on its own line (as in the original's Table 1), so the table fits at full font size
            cells = ["--" if not v else s2(v["b"]) for v in vals]
            cis = ["" if not v else rf"{{\scriptsize[{m(f'{v['ci'][0]:+.2f}')},{m(f'{v['ci'][1]:+.2f}')}]}}" for v in vals]
            L.append(f"{LABEL[j]} & {MODE[mode]} & " + " & ".join(cells) + r" \\")
            L.append(" & & " + " & ".join(cis) + r" \\[2pt]")
    L += [r"\bottomrule", r"\end{tabular}\end{adjustbox}", r"\end{table*}"]
    return "\n".join(L)


def tab_hyp(N):
    L = [r"\begin{table*}[t]", r"\centering\small\setlength{\tabcolsep}{3pt}",
         r"\caption{Pre-registered confirmatory tests. H1/H1b: one-sided sign-flip test over 50 question clusters "
         r"of $d_q = s_q(\text{B0}) - s_q(\text{arm})$, Holm within family. H1-acc: S9 minus B0 MT-Bench agreement, "
         r"one-sided 95\% paired-bootstrap lower bound vs.\ margin $-0.03$, Holm. For H1-acc the $b$ columns hold B0 and S9 agreement. Not applicable: B0 $b_{\text{style}}\le 0$.}",
         r"\label{tab:hyp}", r"\begin{adjustbox}{max width=\linewidth}\begin{tabular}{llcccccc}", r"\toprule",
         r"Test & Judge / mode & $b$(B0) & $b$(arm) & mean $d$ [95\% CI] & $p$ & $p_{\text{Holm}}$ & Outcome \\",
         r"\midrule"]
    for hyp, name in [("H1", "H1: S9"), ("H1b", "H1b: S10")]:
        for k, r in (N.get(hyp) or {}).items():
            j, mode = k.split("|")
            if not r.get("applicable"):
                L.append(f"{name} & {LABEL[j]}, {MODE[mode]} & {s2(r['b_B0'])} & -- & \\multicolumn{{4}}{{c}}{{not applicable}}" + r" \\")
                continue
            out = ("supported" if r["p_holm"] < 0.05 else "not supported") + (", substantial" if r["mean_d"] >= 0.20 and r["p_holm"] < 0.05 else "")
            L.append(f"{name} & {LABEL[j]}, {MODE[mode]} & {s2(r['b_B0'])} & {s2(r['b_arm'])} & "
                     f"{s2(r['mean_d'])} [{s2(r['ci'][0])},{s2(r['ci'][1])}] & {pv(r['p'])} & {pv(r['p_holm'])} & {out}" + r" \\")
        L.append(r"\midrule")
    for k, r in (N.get("H1acc|mt_bench") or {}).items():
        j, mode = k.split("|")
        L.append(f"H1-acc & {LABEL[j]}, {MODE[mode]} & {r['acc_b0']:.3f} & {r['acc_s9']:.3f} & "
                 f"{s3(r['diff'])} (LB {s3(r['lower95'])}) & {pv(r['p'])} & {pv(r['p_holm'])} & "
                 f"{'non-inferior' if r['non_inferior'] else 'not shown'}" + r" \\")
    L += [r"\bottomrule", r"\end{tabular}\end{adjustbox}", r"\end{table*}"]
    return "\n".join(L)


def tab_h2(N):
    L = [r"\begin{table}[t]", r"\centering\small",
         r"\caption{H2: thinking vs.\ non-thinking under the vendor's sampling settings (B0, seeds 0--2). "
         r"$d = b_{\text{nothink}} - b_{\text{think}}$; two-sided sign-flip test, Holm over sizes; "
         r"equivalence by TOST with margin $\pm 0.10$ (90\% CI).}",
         r"\label{tab:h2}", r"\begin{adjustbox}{max width=\linewidth}\begin{tabular}{lcccccc}", r"\toprule",
         r"Judge & $b_{\text{nothink}}$ & $b_{\text{think}}$ & $d$ [95\% CI] & $p$ & $p_{\text{Holm}}$ & TOST \\",
         r"\midrule"]
    for j, r in (N.get("H2") or {}).items():
        L.append(f"{LABEL[j]} & {s2(r['b_nothink'])} & {s2(r['b_think'])} & {s2(r['mean_d'])} "
                 f"[{s2(r['ci'][0])},{s2(r['ci'][1])}] & {pv(r['p'])} & {pv(r['p_holm'])} & "
                 f"{'equivalent' if r['equivalent_0.10'] else 'not shown'}" + r" \\")
    L += [r"\bottomrule", r"\end{tabular}\end{adjustbox}", r"\end{table}"]
    return "\n".join(L)


def tab_health(N):
    agg = {}
    for k, cs in N.items():
        if not k.startswith("health|"):
            continue
        _, j, mode, seed, strat, bench = k.split("|")
        a = agg.setdefault((j, mode), {"cells": 0, "rows": 0, "errors": 0, "pf": 0, "calls": 0, "trunc": 0, "tok": [], "rc": []})
        a["cells"] += 1
        a["rows"] += cs["rows"]
        a["errors"] += cs["errors"]
        a["pf"] += cs["parse_fail_rows"]
        a["calls"] += cs["calls"]
        a["trunc"] += cs["truncated_calls"]
        if cs.get("mean_out_tok"):
            a["tok"].append((cs["mean_out_tok"], cs["calls"]))
        if cs.get("mean_reasoning_chars") is not None:
            a["rc"].append((cs["mean_reasoning_chars"], cs["calls"]))
    wmean = lambda xs: sum(v * w for v, w in xs) / max(1, sum(w for _, w in xs)) if xs else None
    L = [r"\begin{table}[t]", r"\centering\small",
         r"\caption{Run health, all registered cells. Parse failures follow the original rule (scored as tie); "
         r"truncated = calls that hit \texttt{max\_tokens}.}", r"\label{tab:health}",
         r"\begin{adjustbox}{max width=\linewidth}\begin{tabular}{llrrrrrr}", r"\toprule",
         r"Judge & Mode & Cells & Calls & Errors & Parse-fail rows & Truncated & Out tok/call \\", r"\midrule"]
    for j in judges(N):
        for mode in MODE:
            a = agg.get((j, mode))
            if not a:
                continue
            t = wmean(a["tok"])
            L.append(f"{LABEL[j]} & {MODE[mode]} & {a['cells']} & {a['calls']:,} & {a['errors']} & {a['pf']} & "
                     f"{a['trunc']} & {'--' if t is None else f'{t:,.0f}'}" + r" \\")
    L += [r"\bottomrule", r"\end{tabular}\end{adjustbox}", r"\end{table}"]
    return "\n".join(L)


def main(numbers, outdir):
    N = json.loads(Path(numbers).read_text(encoding="utf-8"))
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    tabs = {
        "tab_mtbench": tab_agreement(N, "mt_bench", r"MT-Bench agreement with human majority labels ($n{=}400$; "
                                     r"95\% bootstrap CI). $^{*}$McNemar vs.\ B0, $p<.05$; $^{\dagger}$survives Holm "
                                     r"over all Part~A comparisons. Bold: best strategy per judge.", "tab:mtbench"),
        "tab_llmbar": tab_agreement(N, "llmbar", r"LLMBar agreement ($n{=}200$). Markers as in "
                                    r"Table~\ref{tab:mtbench}.", "tab:llmbar"),
        "tab_bias": tab_bias(N), "tab_style": tab_style(N), "tab_hyp": tab_hyp(N), "tab_h2": tab_h2(N),
        "tab_health": tab_health(N),
    }
    for name, tex in tabs.items():
        (out / f"{name}.tex").write_text(tex + "\n", encoding="utf-8")
        print("ok", name)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
