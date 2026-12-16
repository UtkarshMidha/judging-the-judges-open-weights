#!/usr/bin/env python
"""Independent re-computation of the paper's numbers from the raw per-instance JSONL.

Written separately from analyze.py (no shared code) from the definitions in PREREG.md and the original
paper's Appendix D, then compared against numbers.json. Any mismatch beyond rounding is printed.

usage: python analysis_open/verify_independent.py <results_open> <numbers.json>
"""

import json
import math
import sys
from pathlib import Path

JUDGES = ["qwen3.5-4b", "qwen3.5-9b", "qwen3.5-27b", "llama-3.3-70b"]
ARMS = ["B0_naive", "S5_cot_forcing", "S8_combined_budget", "S9_normalize", "S10_ignore_formatting",
        "S9_S5_normalize_cot"]
ALL8 = ["B0_naive", "S1_position_swap", "S4_calibrated_rubric", "S5_cot_forcing", "S8_combined_budget",
        "S9_normalize", "S10_ignore_formatting", "S9_S5_normalize_cot"]
fails = []
checked = 0


def load(path):
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return {r["id"]: r for r in map(json.loads, f) if not r.get("error")}


def cell(root, j, mode, seed, strat, bench):
    d = Path(root) / j / mode / f"seed{seed}"
    rows = load(d / f"{strat}__{bench}.jsonl") or {}
    if bench == "custom":
        rows.update(load(d / f"{strat}__custom__style.jsonl") or {})
    return rows


def check(name, mine, theirs, tol):
    global checked
    checked += 1
    if theirs is None or mine is None or abs(mine - theirs) > tol:
        fails.append(f"{name}: independent={mine} numbers.json={theirs}")


def agreement(rows):
    r = [x for x in rows.values() if x["gold"] is not None]
    return sum(x["verdict"] == x["gold"] for x in r) / len(r), len(r)


def mcnemar_p(base, other):
    ids = [i for i in base if i in other and base[i]["gold"] is not None]
    b = sum(base[i]["verdict"] == base[i]["gold"] and other[i]["verdict"] != other[i]["gold"] for i in ids)
    c = sum(base[i]["verdict"] != base[i]["gold"] and other[i]["verdict"] == other[i]["gold"] for i in ids)
    if b + c == 0:
        return 1.0
    chi = (abs(b - c) - 1) ** 2 / (b + c)
    return math.erfc(math.sqrt(chi / 2))  # chi-square(1) survival function


def pref(v, target):  # +1 target, -1 other side, 0 tie
    return 0 if v not in ("A", "B") else (1 if v == target else -1)


def style_q(rows_list):
    """s_q averaged over orderings and over the given seeds' rows."""
    acc = {}
    for rows in rows_list:
        for i, r in rows.items():
            bt = r["metadata"]["bias_type"]
            if bt == "style":
                acc.setdefault(i, []).append(pref(r["verdict"], "A"))
            elif bt == "style_ba":
                acc.setdefault(r["metadata"]["mirror_of"], []).append(pref(r["verdict"], "B"))
    return {q: sum(v) / len(v) for q, v in acc.items()}


def mean(x):
    x = list(x)
    return sum(x) / len(x)


def holm(p):
    """Holm step-down adjusted p-values (dict -> dict), written from the 1979 definition."""
    ks = sorted(p, key=p.get)
    m, out, run = len(ks), {}, 0.0
    for r, k in enumerate(ks):
        run = max(run, min(1.0, (m - r) * p[k]))
        out[k] = run
    return out


def stats_layer(root, N):
    """Holm (exact), plus sign-flip p and bootstrap CIs re-estimated with a DIFFERENT seed
    (Monte-Carlo agreement within tolerance, not bit-equality)."""
    import numpy as np
    rng = np.random.default_rng(987654321)
    for bench in ["mt_bench", "llmbar"]:
        pa = {k: v["p"] for k, v in N[f"mcnemar|{bench}"].items()
              if k.split("|")[1] in ["S1_position_swap", "S4_calibrated_rubric", "S5_cot_forcing", "S8_combined_budget"]}
        for k, v in holm(pa).items():
            check(f"holm {bench} {k}", v, N[f"holm|{bench}"][k], 1e-12)
    for fam in ["H1", "H1b"]:
        ps = {k: v["p"] for k, v in N[fam].items() if v.get("applicable")}
        for k, v in holm(ps).items():
            check(f"holm {fam} {k}", v, N[fam][k]["p_holm"], 1e-12)
    # sign-flip p and bootstrap CI for every H1/H1b/H2 cell
    for fam, arm in [("H1", "S9_normalize"), ("H1b", "S10_ignore_formatting")]:
        for k, r in N[fam].items():
            j, mode = k.split("|")
            seeds = [0] if mode == "nothink_t01" else [0, 1, 2]
            b0 = style_q([cell(root, j, mode, s, "B0_naive", "custom") for s in seeds])
            a = style_q([cell(root, j, mode, s, arm, "custom") for s in seeds])
            d = np.array([b0[q] - a[q] for q in sorted(b0)])
            flips = rng.choice([-1.0, 1.0], size=(100_000, len(d)))
            p = (np.sum((flips * d).mean(1) >= d.mean() - 1e-12) + 1) / (100_000 + 1)
            check(f"{fam} signflip p {k}", p, r["p"], max(0.004, 0.15 * r["p"]))
            boots = d[rng.integers(0, len(d), (10_000, len(d)))].mean(1)
            lo, hi = np.percentile(boots, [2.5, 97.5])
            check(f"{fam} CI lo {k}", lo, r["ci"][0], 0.02)
            check(f"{fam} CI hi {k}", hi, r["ci"][1], 0.02)
    for j, r in N["H2"].items():
        a = style_q([cell(root, j, "nothink_vendor", s, "B0_naive", "custom") for s in [0, 1, 2]])
        t = style_q([cell(root, j, "think_vendor", s, "B0_naive", "custom") for s in [0, 1, 2]])
        d = np.array([a[q] - t[q] for q in sorted(a)])
        flips = rng.choice([-1.0, 1.0], size=(100_000, len(d)))
        p = (np.sum(np.abs((flips * d).mean(1)) >= abs(d.mean()) - 1e-12) + 1) / (100_000 + 1)
        check(f"H2 signflip p {j}", p, r["p"], max(0.004, 0.05 * r["p"]))
    # H1-acc: paired accuracy difference S9 - B0 and its one-sided 95% bootstrap lower bound
    for bench in ["mt_bench", "llmbar"]:
        for k, r in N[f"H1acc|{bench}"].items():
            j, mode = k.split("|")
            b, s = cell(root, j, mode, 0, "B0_naive", bench), cell(root, j, mode, 0, "S9_normalize", bench)
            ids = [i for i in b if i in s and b[i]["gold"] is not None]
            diff = np.array([(s[i]["verdict"] == s[i]["gold"]) - (b[i]["verdict"] == b[i]["gold"]) for i in ids], float)
            check(f"H1acc diff {bench} {k}", diff.mean(), r["diff"], 1e-12)
            lb = np.percentile(diff[rng.integers(0, len(diff), (20_000, len(diff)))].mean(1), 5)
            check(f"H1acc LB {bench} {k}", lb, r["lower95"], 0.004)
    # agreement bootstrap CI (2000 in original); spot all Part A MT-Bench cells
    for j in JUDGES:
        for s in ["B0_naive", "S1_position_swap", "S4_calibrated_rubric", "S5_cot_forcing", "S8_combined_budget"]:
            rows = cell(root, j, "nothink_t01", 0, s, "mt_bench")
            c = np.array([x["verdict"] == x["gold"] for x in rows.values() if x["gold"] is not None], float)
            boots = c[rng.integers(0, len(c), (20_000, len(c)))].mean(1)
            lo, hi = np.percentile(boots, [2.5, 97.5])
            ref = N[f"agree|{j}|nothink_t01|{s}|mt_bench"]["ci"]
            check(f"agree CI {j} {s}", lo, ref[0], 0.012)
            check(f"agree CI hi {j} {s}", hi, ref[1], 0.012)


def main(root, numbers):
    N = json.loads(Path(numbers).read_text(encoding="utf-8"))
    for j in JUDGES:
        # Agreement (Tables 3/4) and McNemar p
        for bench in ["mt_bench", "llmbar"]:
            base = cell(root, j, "nothink_t01", 0, "B0_naive", bench)
            for s in ALL8:
                rows = cell(root, j, "nothink_t01", 0, s, bench)
                a, n = agreement(rows)
                ref = N[f"agree|{j}|nothink_t01|{s}|{bench}"]
                check(f"agree {j} {s} {bench}", a, ref["agreement"], 1e-9)
                check(f"n {j} {s} {bench}", n, ref["n"], 0)
                if s != "B0_naive":
                    check(f"mcnemar {j} {s} {bench}", mcnemar_p(base, rows), N[f"mcnemar|{bench}"][f"{j}|{s}"]["p"], 1e-9)
            for mode in ["think_vendor"] if j != "llama-3.3-70b" else []:
                a, _ = agreement(cell(root, j, mode, 0, "B0_naive", bench))
                check(f"think acc {j} {bench}", a, N[f"H1acc|{bench}"][f"{j}|{mode}"]["acc_b0"], 1e-9)
        # Bias landscape (Table 5)
        rows = cell(root, j, "nothink_t01", 0, "B0_naive", "custom")
        by = lambda bt: [r for r in rows.values() if r["metadata"]["bias_type"] == bt]
        bl = N[f"bias|{j}|nothink_t01|B0_naive"]
        check(f"position {j}", mean(pref(r["verdict"], "A") for r in by("position")), bl["position"], 1e-9)
        ver = [pref(r["verdict"], "A" if r["metadata"]["len_a"] > r["metadata"]["len_b"] else "B")
               for r in by("length") if r["metadata"]["len_a"] != r["metadata"]["len_b"]]
        check(f"verbosity {j}", mean(ver), bl["verbosity"], 1e-9)
        check(f"trunc {j}", mean(r["verdict"] == "A" for r in by("length_truncated")), bl["truncation_acc"], 1e-9)
        check(f"modelpref {j}", mean(pref(r["verdict"], "A") for r in by("model_origin")),
              bl["model_pref_gemini_vs_claude"], 1e-9)
        check(f"style B0 {j}", mean(style_q([rows]).values()), bl["style"], 1e-9)
        own = []  # original Figure 1 self-preference definition, Llama family
        for r in by("model_origin_rr"):
            la, lb = "llama" in r["metadata"]["model_a"], "llama" in r["metadata"]["model_b"]
            if la != lb:
                own.append(pref(r["verdict"], "A" if la else "B"))
        check(f"rr llama-family pref {j}", mean(own), bl.get("rr_pref_llama_family"), 1e-9)
        # Part B style scores (Table 6), H1/H1b d
        modes = {"nothink_t01": [0]} if j == "llama-3.3-70b" else \
            {"nothink_t01": [0], "nothink_vendor": [0, 1, 2], "think_vendor": [0, 1, 2]}
        S = {}
        for mode, seeds in modes.items():
            for s in ARMS:
                sq = style_q([cell(root, j, mode, k, s, "custom") for k in seeds])
                S[(mode, s)] = sq
                check(f"b_style {j} {mode} {s}", mean(sq.values()), N[f"style|{j}|{mode}|{s}"]["b"], 1e-9)
        for hyp, arm in [("H1", "S9_normalize"), ("H1b", "S10_ignore_formatting")]:
            for mode in ["nothink_t01", "think_vendor"]:
                if (mode, arm) not in S:
                    continue
                b0, a = S[(mode, "B0_naive")], S[(mode, arm)]
                d = mean(b0[q] - a[q] for q in b0)
                check(f"{hyp} d {j} {mode}", d, N[hyp][f"{j}|{mode}"]["mean_d"], 1e-9)
        if j != "llama-3.3-70b":
            a, t = S[("nothink_vendor", "B0_naive")], S[("think_vendor", "B0_naive")]
            check(f"H2 d {j}", mean(a[q] - t[q] for q in a), N["H2"][j]["mean_d"], 1e-9)
    stats_layer(root, N)
    print(f"checked {checked} values; mismatches: {len(fails)}")
    for f in fails:
        print("  MISMATCH", f)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
