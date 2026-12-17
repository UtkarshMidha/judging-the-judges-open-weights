#!/usr/bin/env python
"""LaTeX tables for the paper, generated only from numbers.json (no hand-copied values).
Original-paper rows come from notes/paper_summary.md (Tables 1, 2, 8; Figure 1) and are labelled.

usage: python analysis_open/tables.py <numbers.json> <out dir> [extras.json]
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


def tab_hyp(N, X):
    L = [r"\begin{table*}[t]", r"\centering\small\setlength{\tabcolsep}{3pt}",
         r"\caption{Pre-registered confirmatory tests of style-bias reduction. One-sided sign-flip test over 50 "
         r"question clusters of $d_q = s_q(\text{B0}) - s_q(\text{arm})$, Holm within each family of seven cells "
         r"(the registered family of six plus Llama; with six, every decision is unchanged, Appendix~\ref{app:deviations}). "
         r"Not supported means inconclusive: no cell passes TOST equivalence at $\pm0.10$ (90\% CI).}",
         r"\label{tab:hyp}", r"\begin{adjustbox}{max width=\linewidth}\begin{tabular}{llccccccc}", r"\toprule",
         r"Test & Judge / mode & $b$(B0) & $b$(arm) & mean $d$ [95\% CI] & 90\% CI & $p$ & $p_{\text{Holm}}$ & Outcome \\",
         r"\midrule"]
    for hyp, name in [("H1", "H1: S9"), ("H1b", "H1b: S10")]:
        ex = X.get(f"{hyp}_extra", {})
        for k, r in (N.get(hyp) or {}).items():
            j, mode = k.split("|")
            if not r.get("applicable"):
                L.append(f"{name} & {LABEL[j]}, {MODE[mode]} & {s2(r['b_B0'])} & -- & \\multicolumn{{5}}{{c}}{{not applicable}}" + r" \\")
                continue
            c90 = ex.get(k, {}).get("ci90")
            out = (("supported" + (", substantial" if r["mean_d"] >= 0.20 else "")) if r["p_holm"] < 0.05
                   else "inconclusive")
            L.append(f"{name} & {LABEL[j]}, {MODE[mode]} & {s2(r['b_B0'])} & {s2(r['b_arm'])} & "
                     f"{s2(r['mean_d'])} [{s2(r['ci'][0])},{s2(r['ci'][1])}] & "
                     f"{'--' if not c90 else f'[{s3(c90[0])},{s3(c90[1])}]'} & {pv(r['p'])} & {pv(r['p_holm'])} & {out}" + r" \\")
        if hyp == "H1":
            L.append(r"\midrule")
    L += [r"\bottomrule", r"\end{tabular}\end{adjustbox}", r"\end{table*}"]
    return "\n".join(L)


def tab_h1acc(N):
    L = [r"\begin{table}[t]", r"\centering\small\setlength{\tabcolsep}{4pt}",
         r"\caption{H1-acc: S9 minus B0 agreement (MT-Bench primary, $n{=}400$; LLMBar secondary, $n{=}200$). "
         r"LB = lower bound of the one-sided 95\% paired-bootstrap interval (10,000 instance resamples); "
         r"$p$ = share of bootstrap draws with a difference $\le -0.03$; Holm over the seven cells of each benchmark. "
         r"Non-inferior if LB $> -0.03$ and $p_{\text{Holm}}<.05$.}",
         r"\label{tab:h1acc}", r"\begin{adjustbox}{max width=\linewidth}\begin{tabular}{llcccccc}", r"\toprule",
         r"Bench. & Judge / mode & B0 & S9 & Diff. & LB & $p_{\text{Holm}}$ & Outcome \\", r"\midrule"]
    for bench, bn in [("mt_bench", "MT-Bench"), ("llmbar", "LLMBar")]:
        for k, r in (N.get(f"H1acc|{bench}") or {}).items():
            j, mode = k.split("|")
            L.append(f"{bn} & {LABEL[j]}, {MODE[mode]} & {r['acc_b0']:.3f} & {r['acc_s9']:.3f} & {s3(r['diff'])} & "
                     f"{s3(r['lower95'])} & {pv(r['p_holm'])} & {'non-inferior' if r['non_inferior'] else 'not shown'}" + r" \\")
        if bench == "mt_bench":
            L.append(r"\midrule")
    L += [r"\bottomrule", r"\end{tabular}\end{adjustbox}", r"\end{table}"]
    return "\n".join(L)


def tab_decomp(X):
    D = X.get("style_decomposition", {})
    L = [r"\begin{table*}[t]", r"\centering\small\setlength{\tabcolsep}{4pt}",
         r"\caption{Decomposition of style bias, $b_{\text{style}} = (1-t)(2m-1)$: tie rate $t$ on the style pairs "
         r"and share $m$ of decisive verdicts that pick the markdown response, shown as $t$\,/\,$m$ "
         r"(rows pooled over seeds; added after data collection).}",
         r"\label{tab:decomp}", r"\begin{adjustbox}{max width=\linewidth}\begin{tabular}{ll" + "c" * len(EXT) + "}",
         r"\toprule", "Judge & Mode & " + " & ".join(SHORT[s] for s in EXT) + r" \\", r"\midrule"]
    for j in LABEL:
        for mode in MODE:
            cells = [D.get(f"{j}|{mode}|{s}") for s in EXT]
            if not any(cells):
                continue
            L.append(f"{LABEL[j]} & {MODE[mode]} & " + " & ".join(
                "--" if not c else f"{c['tie_rate']:.2f}\\,/\\,{c['md_share_decisive']:.2f}" for c in cells) + r" \\")
    L += [r"\bottomrule", r"\end{tabular}\end{adjustbox}", r"\end{table*}"]
    return "\n".join(L)


def tab_extra_agree(X):
    A, M = X.get("agreement_all_modes", {}), X.get("mcnemar_all_modes", {})
    arms = PART_A + EXT[3:]
    L = [r"\begin{table*}[t]", r"\centering\small\setlength{\tabcolsep}{4pt}",
         r"\caption{Agreement for all arms, including the Part~B arms and thinking mode (seed 0), with Cohen's "
         r"$\kappa$ and the tie rate of the judge's verdicts below each value. $^{*}$McNemar vs.\ B0 of the same mode, "
         r"$p<.05$ (uncorrected; exploratory). Thinking mode ran B0, S5, S8 and the Part~B arms only.}",
         r"\label{tab:extra_agree}", r"\begin{adjustbox}{max width=\linewidth}\begin{tabular}{lll" + "c" * len(arms) + "}",
         r"\toprule", "Bench. & Judge & Mode & " + " & ".join(SHORT[s] for s in arms) + r" \\", r"\midrule"]
    for bench, bn in [("mt_bench", "MT-Bench"), ("llmbar", "LLMBar")]:
        for j in LABEL:
            for mode in ["nothink_t01", "think_vendor"]:
                vals = [A.get(f"{j}|{mode}|{s}|{bench}") for s in arms]
                if not any(vals):
                    continue
                cells, sub = [], []
                for s, a in zip(arms, vals):
                    if not a:
                        cells.append("--"); sub.append("")
                        continue
                    t = M.get(f"{j}|{mode}|{s}|{bench}")
                    cells.append(f"{a['agreement']:.3f}" + ("$^{*}$" if t and t["p"] < 0.05 else ""))
                    sub.append(rf"{{\scriptsize {a['kappa']:.2f}\,/\,{a['tie_rate']:.2f}}}")
                L.append(f"{bn} & {LABEL[j]} & {MODE[mode]} & " + " & ".join(cells) + r" \\")
                L.append(" & & & " + " & ".join(sub) + r" \\[1pt]")
        if bench == "mt_bench":
            L.append(r"\midrule")
    L += [r"\bottomrule", r"\end{tabular}\end{adjustbox}", r"\end{table*}"]
    return "\n".join(L)


def tab_h2(N):
    L = [r"\begin{table}[t]", r"\centering\small",
         r"\caption{H2: thinking vs.\ non-thinking, each at its vendor-recommended sampling settings (B0, seeds 0--2), "
         r"so temperature and top-$p$ also differ. "
         r"$d = b_{\text{nothink}} - b_{\text{think}}$; two-sided sign-flip test, Holm over sizes; "
         r"equivalence by TOST with margin $\pm 0.10$ (90\% CI).}",
         r"\label{tab:h2}", r"\begin{adjustbox}{max width=\linewidth}\begin{tabular}{lccccccc}", r"\toprule",
         r"Judge & $b_{\text{nothink}}$ & $b_{\text{think}}$ & $d$ [95\% CI] & 90\% CI & $p$ & $p_{\text{Holm}}$ & TOST \\",
         r"\midrule"]
    for j, r in (N.get("H2") or {}).items():
        L.append(f"{LABEL[j]} & {s2(r['b_nothink'])} & {s2(r['b_think'])} & {s2(r['mean_d'])} "
                 f"[{s2(r['ci'][0])},{s2(r['ci'][1])}] & [{s3(r['ci90'][0])},{s3(r['ci90'][1])}] & {pv(r['p'])} & {pv(r['p_holm'])} & "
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
         r"\caption{Run health. Cells with distinct requests (240; the 18 registered seed-0 thinking style-subset cells "
         r"repeat requests of the seed-0 full-set cells and are not counted again). Requests = judge requests "
         r"(S1 and S8 send two per row); 57,248 of the 69,975 are distinct, the rest are answered from the cache. "
         r"Parse failures follow the original rule (scored as tie); truncated = requests that hit \texttt{max\_tokens}.}",
         r"\label{tab:health}",
         r"\begin{adjustbox}{max width=\linewidth}\begin{tabular}{llrrrrrrr}", r"\toprule",
         r"Judge & Mode & Cells & Rows & Requests & Errors & Parse-fail rows & Truncated & Out tok/req. \\", r"\midrule"]
    for j in judges(N):
        for mode in MODE:
            a = agg.get((j, mode))
            if not a:
                continue
            t = wmean(a["tok"])
            L.append(f"{LABEL[j]} & {MODE[mode]} & {a['cells']} & {a['rows']:,} & {a['calls']:,} & {a['errors']} & {a['pf']} & "
                     f"{a['trunc']} & {'--' if t is None else f'{t:,.0f}'}" + r" \\")
    L += [r"\bottomrule", r"\end{tabular}\end{adjustbox}", r"\end{table}"]
    return "\n".join(L)


def main(numbers, outdir, extras=None):
    N = json.loads(Path(numbers).read_text(encoding="utf-8"))
    X = json.loads(Path(extras).read_text(encoding="utf-8")) if extras else {}
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    tabs = {
        "tab_mtbench": tab_agreement(N, "mt_bench", r"MT-Bench agreement with the human expert labels ($n{=}400$; "
                                     r"95\% bootstrap CI). $^{*}$McNemar vs.\ B0, $p<.05$; $^{\dagger}$survives Holm "
                                     r"over all Part~A comparisons. Bold: best strategy per judge.", "tab:mtbench"),
        "tab_llmbar": tab_agreement(N, "llmbar", r"LLMBar agreement ($n{=}200$). Markers as in "
                                    r"Table~\ref{tab:mtbench}.", "tab:llmbar"),
        "tab_bias": tab_bias(N), "tab_style": tab_style(N), "tab_hyp": tab_hyp(N, X), "tab_h2": tab_h2(N),
        "tab_h1acc": tab_h1acc(N), "tab_decomp": tab_decomp(X), "tab_extra_agree": tab_extra_agree(X),
        "tab_health": tab_health(N),
    }
    for name, tex in tabs.items():
        (out / f"{name}.tex").write_text(tex + "\n", encoding="utf-8")
        print("ok", name)


if __name__ == "__main__":
    main(*sys.argv[1:4])
