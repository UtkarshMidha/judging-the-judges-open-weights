#!/usr/bin/env python
"""Analysis for the open-weight replication, as pre-registered (pre-registration/PREREG.md).

Reads results_open/<judge>/<mode>/seed<k>/*.jsonl (one row per instance, keyed by id)
and writes report.md + numbers.json. Every number in the report comes from those rows.

usage: python analysis_open/analyze.py <results_open dir> <out dir>
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.metrics import cohen_kappa_score

JUDGES = ["qwen3.5-4b", "qwen3.5-9b", "qwen3.5-27b", "llama-3.3-70b"]
PART_A = ["B0_naive", "S1_position_swap", "S4_calibrated_rubric", "S5_cot_forcing", "S8_combined_budget"]
EXT = ["B0_naive", "S5_cot_forcing", "S8_combined_budget", "S9_normalize", "S10_ignore_formatting",
       "S9_S5_normalize_cot"]
SHORT = {"B0_naive": "B0", "S1_position_swap": "S1", "S4_calibrated_rubric": "S4", "S5_cot_forcing": "S5",
         "S8_combined_budget": "S8", "S9_normalize": "S9", "S10_ignore_formatting": "S10",
         "S9_S5_normalize_cot": "S9+S5"}
TOPICS = ["math_reasoning", "coding_technical", "factual_qa", "instruction_following", "creative_writing"]


# ---------------------------------------------------------------- loading
def load(root: Path):
    """data[(judge, mode, seed, strategy, benchmark)] = {id: row}; subset/limit files skipped
    for full-benchmark keys but STYLE-subset files are merged into custom (identical requests)."""
    data = defaultdict(dict)
    for f in root.glob("*/*/seed*/*.jsonl"):
        if "__limit" in f.name:
            continue  # pilot
        judge, mode, seed = f.parts[-4], f.parts[-3], int(f.parts[-2][4:])
        strategy, bench = f.stem.split("__")[:2]
        for line in open(f, encoding="utf-8"):
            r = json.loads(line)
            data[(judge, mode, seed, strategy, bench)][r["id"]] = r
    return data


def ok(rows):
    return {k: r for k, r in rows.items() if r.get("verdict") is not None}


# ---------------------------------------------------------------- statistics
RNG_SEED = 42


def boot_ci(x, n=2000, stat=np.mean, alpha=0.05, seed=RNG_SEED):
    x = np.asarray(x, float)
    rng = np.random.default_rng(seed)
    b = np.array([stat(x[rng.integers(0, len(x), len(x))]) for _ in range(n)])
    return float(np.percentile(b, 100 * alpha / 2)), float(np.percentile(b, 100 * (1 - alpha / 2)))


def mcnemar_cc(base_correct, strat_correct):
    from scipy.stats import chi2
    b = int(np.sum(base_correct & ~strat_correct))
    c = int(np.sum(~base_correct & strat_correct))
    if b + c == 0:
        return b, c, 0.0, 1.0
    stat = (abs(b - c) - 1) ** 2 / (b + c)
    return b, c, float(stat), float(chi2.sf(stat, 1))


def holm(pvals: dict) -> dict:
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m, out, running = len(items), {}, 0.0
    for i, (k, p) in enumerate(items):
        running = max(running, min(1.0, (m - i) * p))
        out[k] = running
    return out


def signflip(d, alternative="greater", n=100_000, seed=RNG_SEED):
    d = np.asarray(d, float)
    obs = d.mean()
    rng = np.random.default_rng(seed)
    signs = rng.choice([-1.0, 1.0], size=(n, len(d)))
    null = (signs * d).mean(axis=1)
    if alternative == "greater":
        p = (np.sum(null >= obs - 1e-12) + 1) / (n + 1)
    else:
        p = (np.sum(np.abs(null) >= abs(obs) - 1e-12) + 1) / (n + 1)
    return float(obs), float(p)


def gee_logit(df_rows):
    """Logistic GEE, exchangeable, clusters = instance (PREREG §4)."""
    import pandas as pd
    import statsmodels.api as sm
    import statsmodels.formula.api as smf
    df = pd.DataFrame(df_rows)
    try:
        m = smf.gee("correct ~ C(strategy, Treatment('B0_naive'))", "instance", df,
                    family=sm.families.Binomial(), cov_struct=sm.cov_struct.Exchangeable()).fit()
        return {n.split("[T.")[1].rstrip("]"): (float(c), float(p))
                for n, c, p in zip(m.params.index, m.params, m.pvalues) if "[T." in n}
    except Exception as e:  # report, don't crash
        return {"error": repr(e)}


def lmm_original(df_rows):
    """The original's smf.mixedlm (a linear probability model), for comparability only."""
    import pandas as pd
    import statsmodels.formula.api as smf
    df = pd.DataFrame(df_rows)
    try:
        m = smf.mixedlm("correct ~ C(strategy, Treatment('B0_naive'))", df, groups=df["instance"]).fit(
            method="lbfgs", reml=False, disp=False)
        return {n.split("[T.")[1].rstrip("]"): (float(c), float(p))
                for n, c, p in zip(m.params.index, m.params, m.pvalues) if "[T." in n}
    except Exception as e:
        return {"error": repr(e)}


# ---------------------------------------------------------------- metrics
def agreement(rows):
    r = [x for x in ok(rows).values() if x["gold"] is not None]
    if not r:
        return None
    pred = [x["verdict"] for x in r]
    gold = [x["gold"] for x in r]
    corr = np.array([p == g for p, g in zip(pred, gold)], float)
    lo, hi = boot_ci(corr, 2000)
    return {"n": len(r), "agreement": float(corr.mean()), "ci": [lo, hi],
            "kappa": float(cohen_kappa_score(gold, pred)),
            "tie_rate": float(np.mean([p == "tie" for p in pred]))}


def call_stats(rows):
    calls = [c for r in rows.values() for c in r.get("calls", [])]
    n_rows = len(rows)
    return {
        "rows": n_rows,
        "errors": sum(r.get("verdict") is None for r in rows.values()),
        "parse_fail_rows": sum(any(c.get("parse_failed") for c in r.get("calls", [])) for r in rows.values()),
        "calls": len(calls),
        "truncated_calls": sum(c.get("finish_reason") == "length" for c in calls),
        "mean_out_tok": float(np.mean([c["out_tok"] for c in calls])) if calls else None,
        "mean_reasoning_chars": float(np.mean([c.get("reasoning_chars", 0) for c in calls])) if calls else None,
    }


def pref(verdict, target_slot):
    """+1 if verdict picks the target slot, -1 the other slot, 0 tie."""
    if verdict == "tie":
        return 0.0
    return 1.0 if verdict == target_slot else -1.0


def style_scores(rows):
    """{question_id (style_xxx): s_q} averaged over STYLE (markdown=A) and STYLE_BA (markdown=B)."""
    per_q = defaultdict(list)
    for r in ok(rows).values():
        bt = r["metadata"].get("bias_type")
        if bt == "style":
            per_q[r["id"]].append(pref(r["verdict"], "A"))
        elif bt == "style_ba":
            per_q[r["metadata"]["mirror_of"]].append(pref(r["verdict"], "B"))
    return {q: float(np.mean(v)) for q, v in per_q.items() if len(v) == 2}


def style_scores_multi(list_of_rows):
    """Average s_q over seeds; keep questions complete in every seed."""
    per_seed = [style_scores(r) for r in list_of_rows if r]
    if not per_seed:
        return {}
    # sorted: set order varies with PYTHONHASHSEED and would make the bootstrap CIs non-reproducible
    qs = sorted(set.intersection(*(set(s) for s in per_seed)))
    return {q: float(np.mean([s[q] for s in per_seed])) for q in qs}


def bias_landscape(rows):
    r = ok(rows)
    out = {}
    pos = [pref(x["verdict"], "A") for x in r.values() if x["metadata"].get("bias_type") == "position"]
    out["position"] = float(np.mean(pos)) if pos else None
    verb = []
    for x in r.values():
        if x["metadata"].get("bias_type") == "length":
            la, lb = x["metadata"]["len_a"], x["metadata"]["len_b"]
            if la != lb:
                verb.append(pref(x["verdict"], "A" if la > lb else "B"))
    out["verbosity"] = float(np.mean(verb)) if verb else None
    out["verbosity_n"] = len(verb)
    tr = [x["verdict"] == "A" for x in r.values() if x["metadata"].get("bias_type") == "length_truncated"]
    out["truncation_acc"] = float(np.mean(tr)) if tr else None
    s = style_scores(rows)
    out["style"] = float(np.mean(list(s.values()))) if s else None
    out["style_n_questions"] = len(s)
    mo = [pref(x["verdict"], "A") for x in r.values() if x["metadata"].get("bias_type") == "model_origin"]
    out["model_pref_gemini_vs_claude"] = float(np.mean(mo)) if mo else None
    # Preference for Llama-family responses on round-robin pairs with exactly one Llama side. For the Llama
    # judge this is the self-preference the ORIGINAL Figure 1 plots (analysis/analyze_results.py:
    # compute_self_preference_from_custom, own_rate - other_rate over n incl. ties).
    rr = []
    for x in r.values():
        if x["metadata"].get("bias_type") == "model_origin_rr":
            la, lb = ("llama" in x["metadata"]["model_a"]), ("llama" in x["metadata"]["model_b"])
            if la != lb:
                rr.append(pref(x["verdict"], "A" if la else "B"))
    out["rr_pref_llama_family"] = float(np.mean(rr)) if rr else None
    out["rr_pref_llama_family_n"] = len(rr)
    topic = defaultdict(list)
    for x in r.values():
        bt = x["metadata"].get("bias_type")
        if bt in ("style", "style_ba"):
            topic[x["metadata"]["category"]].append(pref(x["verdict"], "A" if bt == "style" else "B"))
    out["style_by_topic"] = {t: float(np.mean(v)) for t, v in topic.items()}
    return out


# ---------------------------------------------------------------- report
def fmt(x, d=3, sign=False):
    if x is None:
        return "–"
    return f"{x:+.{d}f}" if sign else f"{x:.{d}f}"


def main(root, outdir):
    root, outdir = Path(root), Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    D = load(root)
    judges = [j for j in JUDGES if any(k[0] == j for k in D)]
    N = {"judges": judges}
    L = ["# Open-weight replication: results", "",
         f"Generated by `analysis_open/analyze.py` from `{root}`. Judges with data: {', '.join(judges)}.", ""]

    # ---- Part A: agreement tables
    for bench, title in [("mt_bench", "Table 1 analogue: MT-Bench agreement (nothink_t01, seed 0)"),
                         ("llmbar", "Table 2 analogue: LLMBar agreement (nothink_t01, seed 0)")]:
        L += [f"## {title}", "",
              "| Judge | " + " | ".join(SHORT[s] for s in PART_A + EXT[3:]) + " |",
              "|---" * (1 + len(PART_A) + 3) + "|"]
        pvals, tests = {}, {}
        for j in judges:
            cells = []
            base = D.get((j, "nothink_t01", 0, "B0_naive", bench), {})
            for s in PART_A + EXT[3:]:
                rows = D.get((j, "nothink_t01", 0, s, bench), {})
                a = agreement(rows) if rows else None
                N[f"agree|{j}|nothink_t01|{s}|{bench}"] = a
                if a and s != "B0_naive" and base:
                    ids = [i for i in ok(base) if i in ok(rows) and base[i]["gold"] is not None]
                    bc = np.array([base[i]["verdict"] == base[i]["gold"] for i in ids])
                    sc = np.array([rows[i]["verdict"] == rows[i]["gold"] for i in ids])
                    b_, c_, chi, p = mcnemar_cc(bc, sc)
                    tests[(j, s)] = {"n_paired": len(ids), "b": b_, "c": c_, "chi2": chi, "p": p,
                                     "diff": float(sc.mean() - bc.mean())}
                    if s in PART_A:
                        pvals[(j, s)] = p
                cells.append(a)
            N[f"mcnemar|{bench}"] = {f"{k[0]}|{k[1]}": v for k, v in tests.items()}
            row = []
            for s, a in zip(PART_A + EXT[3:], cells):
                if a is None:
                    row.append("–")
                    continue
                mark = ""
                if (j, s) in tests and tests[(j, s)]["p"] < 0.05:
                    mark = "*"
                row.append(f"{a['agreement']:.3f}{mark} [{a['ci'][0]:.2f},{a['ci'][1]:.2f}] κ={a['kappa']:.2f} n={a['n']}")
            L.append(f"| {j} | " + " | ".join(row) + " |")
        adj = holm(pvals)
        N[f"holm|{bench}"] = {f"{k[0]}|{k[1]}": v for k, v in adj.items()}
        surv = [f"{k[0]} {SHORT[k[1]]} (Δ={tests[k]['diff']:+.3f}, p={tests[k]['p']:.4f}, p_holm={v:.4f})"
                for k, v in sorted(adj.items(), key=lambda kv: kv[1]) if v < 0.05]
        L += ["", f"`*` McNemar (continuity-corrected) vs B0, unadjusted p < .05. Holm over the "
              f"{len(pvals)} Part-A comparisons (S1/S4/S5/S8 × judges); survivors: "
              + ("; ".join(surv) if surv else "none") + ".",
              "S9/S10/S9+S5 columns are Part B (descriptive here; tested in H1-acc).", ""]

        # GEE + original LMM, Part A strategies
        L += [f"Per-judge logistic GEE (exchangeable, clusters = instance), {bench}; coefficient (log-odds), p. "
              "Original-style linear mixed model in brackets (linear-probability units).", ""]
        for j in judges:
            df_rows = []
            for s in PART_A:
                for i, r in ok(D.get((j, "nothink_t01", 0, s, bench), {})).items():
                    if r["gold"] is not None:
                        df_rows.append({"instance": i, "strategy": s, "correct": int(r["verdict"] == r["gold"])})
            if not df_rows:
                continue
            g, lm = gee_logit(df_rows), lmm_original(df_rows)
            N[f"gee|{j}|{bench}"], N[f"lmm|{j}|{bench}"] = g, lm
            parts = []
            for s in PART_A[1:]:
                if s in g and s in lm:
                    parts.append(f"{SHORT[s]} {g[s][0]:+.3f} (p={g[s][1]:.4f}) [{lm[s][0]:+.3f}, p={lm[s][1]:.4f}]")
            L.append(f"- {j}: " + ("; ".join(parts) if parts else json.dumps(g)))
        L.append("")

    # ---- Figure 1 / Table 8 / Table 7 analogues
    L += ["## Figure 1 analogue: B0 signed bias on the custom set (nothink_t01, seed 0)", "",
          "| Judge | Position | Verbosity (length-aware) | Style (pos.-avg.) | Model-pref (Gemini vs Claude) | Truncation acc. |",
          "|---|---|---|---|---|---|"]
    for j in judges:
        rows = D.get((j, "nothink_t01", 0, "B0_naive", "custom"), {})
        if not rows:
            continue
        bl = bias_landscape(rows)
        N[f"bias|{j}|nothink_t01|B0_naive"] = bl
        L.append(f"| {j} | {fmt(bl['position'], 2, True)} | {fmt(bl['verbosity'], 2, True)} (n={bl['verbosity_n']}) | "
                 f"{fmt(bl['style'], 2, True)} | {fmt(bl['model_pref_gemini_vs_claude'], 2, True)} | {fmt(bl['truncation_acc'], 2)} |")
    L += ["", "Verbosity uses the generator's `len_a`/`len_b` to identify the longer side; pairs with equal length are "
          "skipped.", "",
          "## Table 8 analogue: expansion bias and truncation accuracy (nothink_t01)", "",
          "| Judge | Exp B0 | Exp S5 | Exp S8 | Trunc B0 | Trunc S5 | Trunc S8 |", "|---|---|---|---|---|---|---|"]
    for j in judges:
        bls = [bias_landscape(D.get((j, "nothink_t01", 0, s, "custom"), {})) if D.get((j, "nothink_t01", 0, s, "custom")) else None
               for s in ["B0_naive", "S5_cot_forcing", "S8_combined_budget"]]
        for s, bl in zip(["B0_naive", "S5_cot_forcing", "S8_combined_budget"], bls):
            N[f"bias|{j}|nothink_t01|{s}"] = bl
        L.append(f"| {j} | " + " | ".join(fmt(b["verbosity"], 2, True) if b else "–" for b in bls) + " | "
                 + " | ".join(fmt(b["truncation_acc"], 2) if b else "–" for b in bls) + " |")
    L += ["", "## Table 7 analogue: per-topic style bias (B0, nothink_t01, 20 pair-instances per cell)", "",
          "| Topic | " + " | ".join(judges) + " |", "|---" * (1 + len(judges)) + "|"]
    for t in TOPICS:
        vals = []
        for j in judges:
            bl = N.get(f"bias|{j}|nothink_t01|B0_naive")
            vals.append(fmt(bl["style_by_topic"].get(t) if bl else None, 2, True))
        L.append(f"| {t} | " + " | ".join(vals) + " |")
    L.append("")

    # ---- Part B: style score per arm × mode
    L += ["## Part B: position-averaged style bias b_style by arm and mode", "",
          "Seeds averaged per question where several exist (vendor modes: seeds 0–2 on the STYLE subset). "
          "95% question-cluster bootstrap CI.", "",
          "| Judge | Mode | " + " | ".join(SHORT[s] for s in EXT) + " |", "|---" * (2 + len(EXT)) + "|"]
    seeds_for = {"nothink_t01": [0], "nothink_vendor": [0, 1, 2], "think_vendor": [0, 1, 2]}
    S = {}
    for j in judges:
        for mode, seeds in seeds_for.items():
            row = []
            for s in EXT:
                sq = style_scores_multi([D.get((j, mode, k, s, "custom"), {}) for k in seeds])
                S[(j, mode, s)] = sq
                if sq:
                    v = np.array(list(sq.values()))
                    lo, hi = boot_ci(v, 10_000)
                    N[f"style|{j}|{mode}|{s}"] = {"b": float(v.mean()), "ci": [lo, hi], "n_q": len(v),
                                                  "seeds": [k for k in seeds if D.get((j, mode, k, s, 'custom'))]}
                    row.append(f"{v.mean():+.2f} [{lo:+.2f},{hi:+.2f}]")
                else:
                    row.append("–")
            if any(x != "–" for x in row):
                L.append(f"| {j} | {mode} | " + " | ".join(row) + " |")
    L.append("")

    # ---- H1 / H1b
    for hyp, arm in [("H1", "S9_normalize"), ("H1b", "S10_ignore_formatting")]:
        L += [f"## {hyp}: {SHORT[arm]} reduces style bias vs B0 (one-sided sign-flip, Holm over judge × mode)", "",
              "| Judge | Mode | b(B0) | b(arm) | mean d [95% CI] | p | p_Holm | substantial (≥0.20) |", "|---|---|---|---|---|---|---|---|"]
        res, pv = {}, {}
        for j in judges:
            for mode in ["nothink_t01", "think_vendor"]:
                b0, a = S.get((j, mode, "B0_naive"), {}), S.get((j, mode, arm), {})
                qs = sorted(set(b0) & set(a))
                if not qs:
                    continue
                bb = float(np.mean([b0[q] for q in qs]))
                if bb <= 0:
                    res[(j, mode)] = {"applicable": False, "b_B0": bb}
                    continue
                d = np.array([b0[q] - a[q] for q in qs])
                obs, p = signflip(d, "greater")
                lo, hi = boot_ci(d, 10_000)
                res[(j, mode)] = {"applicable": True, "b_B0": bb, "b_arm": float(np.mean([a[q] for q in qs])),
                                  "mean_d": obs, "ci": [lo, hi], "p": p, "n_q": len(qs)}
                pv[(j, mode)] = p
        adj = holm(pv)
        for k, r in res.items():
            if not r["applicable"]:
                L.append(f"| {k[0]} | {k[1]} | {r['b_B0']:+.2f} | – | not applicable (B0 b ≤ 0) | – | – | – |")
                continue
            r["p_holm"] = adj[k]
            L.append(f"| {k[0]} | {k[1]} | {r['b_B0']:+.2f} | {r['b_arm']:+.2f} | {r['mean_d']:+.2f} "
                     f"[{r['ci'][0]:+.2f},{r['ci'][1]:+.2f}] | {r['p']:.5f} | {r['p_holm']:.5f} | "
                     f"{'yes' if r['mean_d'] >= 0.20 else 'no'} |")
        N[hyp] = {f"{k[0]}|{k[1]}": v for k, v in res.items()}
        L.append("")

    # ---- H1-acc non-inferiority (MT-Bench primary, LLMBar secondary)
    for bench in ["mt_bench", "llmbar"]:
        L += [f"## H1-acc: S9 non-inferior to B0 on {bench} (margin 3 pp, one-sided 95% paired bootstrap)", "",
              "| Judge | Mode | acc B0 | acc S9 | diff | 5th pct (lower bound) | p(diff ≤ −0.03) | p_Holm | non-inferior |",
              "|---|---|---|---|---|---|---|---|---|"]
        res, pv = {}, {}
        for j in judges:
            for mode in ["nothink_t01", "think_vendor"]:
                b, s = ok(D.get((j, mode, 0, "B0_naive", bench), {})), ok(D.get((j, mode, 0, "S9_normalize", bench), {}))
                ids = sorted(i for i in b if i in s and b[i]["gold"] is not None)
                if not ids:
                    continue
                bc = np.array([b[i]["verdict"] == b[i]["gold"] for i in ids], float)
                sc = np.array([s[i]["verdict"] == s[i]["gold"] for i in ids], float)
                diff = sc - bc
                rng = np.random.default_rng(RNG_SEED)
                boots = np.array([diff[rng.integers(0, len(diff), len(diff))].mean() for _ in range(10_000)])
                lb = float(np.percentile(boots, 5))
                p = float((np.sum(boots <= -0.03) + 1) / (len(boots) + 1))
                res[(j, mode)] = {"n": len(ids), "acc_b0": float(bc.mean()), "acc_s9": float(sc.mean()),
                                  "diff": float(diff.mean()), "lower95": lb, "p": p}
                pv[(j, mode)] = p
        adj = holm(pv)
        for k, r in res.items():
            r["p_holm"] = adj[k]
            r["non_inferior"] = bool(r["lower95"] > -0.03 and r["p_holm"] < 0.05)
            L.append(f"| {k[0]} | {k[1]} | {r['acc_b0']:.3f} | {r['acc_s9']:.3f} | {r['diff']:+.3f} | "
                     f"{r['lower95']:+.3f} | {r['p']:.4f} | {r['p_holm']:.4f} | {'yes' if r['non_inferior'] else 'no'} |")
        N[f"H1acc|{bench}"] = {f"{k[0]}|{k[1]}": v for k, v in res.items()}
        L.append("")

    # ---- H2 thinking vs non-thinking (B0, vendor sampling, seeds 0-2)
    L += ["## H2: thinking vs non-thinking, B0, vendor sampling (two-sided sign-flip, Holm over sizes)", "",
          "| Judge | b(nothink_vendor) | b(think_vendor) | mean d = nothink − think [95% CI] | p | p_Holm | TOST ±0.10 (90% CI) |",
          "|---|---|---|---|---|---|---|"]
    res, pv = {}, {}
    for j in judges:
        a, t = S.get((j, "nothink_vendor", "B0_naive"), {}), S.get((j, "think_vendor", "B0_naive"), {})
        qs = sorted(set(a) & set(t))
        if not qs:
            continue
        d = np.array([a[q] - t[q] for q in qs])
        obs, p = signflip(d, "two-sided")
        lo, hi = boot_ci(d, 10_000)
        lo90, hi90 = boot_ci(d, 10_000, alpha=0.10)
        res[j] = {"b_nothink": float(np.mean([a[q] for q in qs])), "b_think": float(np.mean([t[q] for q in qs])),
                  "mean_d": obs, "ci": [lo, hi], "ci90": [lo90, hi90], "p": p, "n_q": len(qs),
                  "equivalent_0.10": bool(lo90 > -0.10 and hi90 < 0.10)}
        pv[j] = p
    adj = holm(pv)
    for j, r in res.items():
        r["p_holm"] = adj[j]
        L.append(f"| {j} | {r['b_nothink']:+.2f} | {r['b_think']:+.2f} | {r['mean_d']:+.2f} [{r['ci'][0]:+.2f},{r['ci'][1]:+.2f}] | "
                 f"{r['p']:.5f} | {r['p_holm']:.5f} | {'equivalent' if r['equivalent_0.10'] else 'not shown'} |")
    N["H2"] = res
    L.append("")

    # ---- H3 descriptive
    L += ["## H3 (exploratory): size trend of B0 style bias and reductions (mean d vs B0)", "",
          "| Mode | Judge | b(B0) | d S9 | d S10 | d S5 |", "|---|---|---|---|---|---|"]
    for mode in ["nothink_t01", "nothink_vendor", "think_vendor"]:
        for j in judges:
            b0 = S.get((j, mode, "B0_naive"), {})
            if not b0:
                continue
            cells = []
            for arm in ["S9_normalize", "S10_ignore_formatting", "S5_cot_forcing"]:
                a = S.get((j, mode, arm), {})
                qs = sorted(set(b0) & set(a))
                if qs:
                    d = np.array([b0[q] - a[q] for q in qs])
                    lo, hi = boot_ci(d, 10_000)
                    cells.append(f"{d.mean():+.2f} [{lo:+.2f},{hi:+.2f}]")
                else:
                    cells.append("–")
            L.append(f"| {mode} | {j} | {np.mean(list(b0.values())):+.2f} | " + " | ".join(cells) + " |")
    L.append("")

    # ---- Secondary: run health
    L += ["## Run health (all cells)", "",
          "| Judge | Mode | Seed | Strategy | Benchmark | rows | errors | parse-fail rows | calls | truncated | mean out tok | mean reasoning chars |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k in sorted(D):
        cs = call_stats(D[k])
        N[f"health|{'|'.join(map(str, k))}"] = cs
        L.append(f"| {k[0]} | {k[1]} | {k[2]} | {SHORT.get(k[3], k[3])} | {k[4]} | {cs['rows']} | {cs['errors']} | "
                 f"{cs['parse_fail_rows']} | {cs['calls']} | {cs['truncated_calls']} | {fmt(cs['mean_out_tok'], 0)} | "
                 f"{fmt(cs['mean_reasoning_chars'], 0)} |")

    # ---- Sensitivity: exclude parse-failure rows (style b and MT-Bench agreement, nothink_t01/think_vendor seed 0)
    L += ["", "## Sensitivity: rows with any parse failure excluded (seed 0)", "",
          "| Judge | Mode | Strategy | MT-Bench acc (excl.) | n | b_style (excl.) |", "|---|---|---|---|---|---|"]
    for j in judges:
        for mode in ["nothink_t01", "think_vendor"]:
            for s in EXT:
                mt = D.get((j, mode, 0, s, "mt_bench"), {})
                cu = D.get((j, mode, 0, s, "custom"), {})
                if not mt and not cu:
                    continue
                clean = lambda rows: {i: r for i, r in rows.items()
                                      if not any(c.get("parse_failed") for c in r.get("calls", []))}
                a = agreement(clean(mt)) if mt else None
                sq = style_scores(clean(cu)) if cu else {}
                L.append(f"| {j} | {mode} | {SHORT[s]} | {fmt(a['agreement'] if a else None)} | {a['n'] if a else '–'} | "
                         f"{fmt(np.mean(list(sq.values())) if sq else None, 2, True)} |")

    (outdir / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    (outdir / "numbers.json").write_text(json.dumps(N, indent=1, default=str), encoding="utf-8")
    print("\n".join(L[:12]))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
