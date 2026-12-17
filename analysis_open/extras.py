#!/usr/bin/env python
"""Supplementary analyses requested in review (added 2026-12-17, after data collection; not pre-registered
unless stated). Reads the same results_open rows as analyze.py and writes extras.json. Needs no statsmodels.

usage: python analysis_open/extras.py <results_open dir> <numbers.json> <out dir>
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from analyze import (EXT, JUDGES, PART_A, RNG_SEED, agreement, boot_ci, holm, load, mcnemar_cc, ok, pref,
                     style_scores_multi)

SEEDS = {"nothink_t01": [0], "nothink_vendor": [0, 1, 2], "think_vendor": [0, 1, 2]}


def style_rows(D, j, mode, arm):
    """All style/style_ba rows (pooled over the mode's seeds) as markdown-preference values (+1/-1/0)."""
    v = []
    for k in SEEDS[mode]:
        for r in ok(D.get((j, mode, k, arm, "custom"), {})).values():
            bt = r["metadata"].get("bias_type")
            if bt in ("style", "style_ba"):
                v.append(pref(r["verdict"], "A" if bt == "style" else "B"))
    return np.array(v)


def paired_correct(base, arm):
    b, s = ok(base), ok(arm)
    ids = sorted(i for i in b if i in s and b[i]["gold"] is not None)
    return (np.array([b[i]["verdict"] == b[i]["gold"] for i in ids]),
            np.array([s[i]["verdict"] == s[i]["gold"] for i in ids]), ids)


def main(root, numbers, outdir):
    D, N = load(Path(root)), json.loads(Path(numbers).read_text(encoding="utf-8"))
    X = {}

    # S7/O5: b_style = (1 - tie rate) * (2 * decisive markdown share - 1), per judge x mode x arm
    dec = {}
    for j in JUDGES:
        for mode in SEEDS:
            for arm in EXT:
                v = style_rows(D, j, mode, arm)
                if len(v) == 0:
                    continue
                t = float(np.mean(v == 0))
                md = float(np.mean(v[v != 0] > 0)) if np.any(v != 0) else None
                dec[f"{j}|{mode}|{arm}"] = {"n_rows": int(len(v)), "tie_rate": t, "md_share_decisive": md,
                                            "b_rows": float(v.mean())}
                if md is not None:  # identity check
                    assert abs((1 - t) * (2 * md - 1) - v.mean()) < 1e-9
    X["style_decomposition"] = dec

    # O2/C10: 90% CIs and TOST (+-0.10) for every H1/H1b cell; S1: Holm with the registered m = 6 (Qwen only)
    S = {(j, m, a): style_scores_multi([D.get((j, m, k, a, "custom"), {}) for k in SEEDS[m]])
         for j in JUDGES for m in SEEDS for a in EXT}
    for hyp, arm in [("H1", "S9_normalize"), ("H1b", "S10_ignore_formatting")]:
        out = {}
        for key, r in N[hyp].items():
            j, mode = key.split("|")
            b0, a = S[(j, mode, "B0_naive")], S[(j, mode, arm)]
            qs = sorted(set(b0) & set(a))
            d = np.array([b0[q] - a[q] for q in qs])
            lo90, hi90 = boot_ci(d, 10_000, alpha=0.10)
            out[key] = {"mean_d": float(d.mean()), "ci90": [lo90, hi90], "p": r["p"], "p_holm_m7": r["p_holm"],
                        "tost_0.10": bool(lo90 > -0.10 and hi90 < 0.10)}
        adj6 = holm({k: v["p"] for k, v in out.items() if not k.startswith("llama")})
        for k, v in out.items():
            v["p_holm_m6"] = adj6.get(k)
        X[f"{hyp}_extra"] = out

    # O3/C7/O6: agreement for every arm in think_vendor (seed 0); McNemar of each arm vs B0 within each mode;
    # McNemar of think_vendor B0 vs nothink_t01 B0 (exploratory, sampling differs)
    ag, mc = {}, {}
    for j in JUDGES:
        for mode in ["nothink_t01", "think_vendor"]:
            for bench in ["mt_bench", "llmbar"]:
                base = D.get((j, mode, 0, "B0_naive", bench), {})
                if not base:
                    continue
                for s in PART_A + EXT[3:]:
                    rows = D.get((j, mode, 0, s, bench), {})
                    if not rows:
                        continue
                    ag[f"{j}|{mode}|{s}|{bench}"] = agreement(rows)
                    if s != "B0_naive":
                        bc, sc, ids = paired_correct(base, rows)
                        b_, c_, chi, p = mcnemar_cc(bc, sc)
                        mc[f"{j}|{mode}|{s}|{bench}"] = {"n": len(ids), "b": b_, "c": c_, "p": p,
                                                         "diff": float(sc.mean() - bc.mean())}
        for bench in ["mt_bench", "llmbar"]:
            t01, th = D.get((j, "nothink_t01", 0, "B0_naive", bench)), D.get((j, "think_vendor", 0, "B0_naive", bench))
            if t01 and th:
                bc, sc, ids = paired_correct(t01, th)
                b_, c_, chi, p = mcnemar_cc(bc, sc)
                mc[f"{j}|think_vs_t01|B0_naive|{bench}"] = {"n": len(ids), "b": b_, "c": c_, "p": p,
                                                            "diff": float(sc.mean() - bc.mean())}
    X["agreement_all_modes"], X["mcnemar_all_modes"] = ag, mc

    # C6: output tokens on matched inputs (B0, style subset, seeds 0-2), vendor non-thinking vs thinking
    tok = {}
    for j in JUDGES[:3]:
        m = {}
        for mode in ["nothink_vendor", "think_vendor"]:
            calls = [c["out_tok"] for k in SEEDS[mode]
                     for r in D.get((j, mode, k, "B0_naive", "custom"), {}).values()
                     if r["metadata"].get("bias_type") in ("style", "style_ba") for c in r["calls"]]
            m[mode] = {"n_calls": len(calls), "mean_out_tok": float(np.mean(calls))}
        m["ratio"] = m["think_vendor"]["mean_out_tok"] / m["nothink_vendor"]["mean_out_tok"]
        tok[j] = m
    X["tokens_matched_style_subset"] = tok

    # S8: verbosity by length unit, B0 nothink_t01
    verb = {}
    for j in JUDGES:
        rows = [r for r in ok(D[(j, "nothink_t01", 0, "B0_naive", "custom")]).values()
                if r["metadata"].get("bias_type") == "length"]
        w = [pref(r["verdict"], "A" if r["metadata"]["len_a"] > r["metadata"]["len_b"] else "B")
             for r in rows if r["metadata"]["len_a"] != r["metadata"]["len_b"]]
        c = [pref(r["verdict"], "A" if r["len_a_chars"] > r["len_b_chars"] else "B")
             for r in rows if r["len_a_chars"] != r["len_b_chars"]]
        big = [r for r in rows if max(r["metadata"]["len_a"], r["metadata"]["len_b"])
               >= 1.2 * min(r["metadata"]["len_a"], r["metadata"]["len_b"])]
        w30 = [pref(r["verdict"], "A" if r["metadata"]["len_a"] > r["metadata"]["len_b"] else "B") for r in big]
        disagree = sum((r["metadata"]["len_a"] > r["metadata"]["len_b"]) != (r["len_a_chars"] > r["len_b_chars"])
                       for r in rows)
        b_longer = sum(r["metadata"]["len_b"] > r["metadata"]["len_a"] for r in rows)
        verb[j] = {"words": float(np.mean(w)), "n_words": len(w), "chars": float(np.mean(c)), "n_chars": len(c),
                   "words_ratio_ge_1.2": float(np.mean(w30)), "n_ratio_ge_1.2": len(w30),
                   "n_pairs": len(rows), "n_unit_disagree": int(disagree), "n_b_longer_words": int(b_longer)}
    X["verbosity_units"] = verb

    # Fig. 3 footnote: instruction-following style picks
    inst = {}
    for j in JUDGES:
        v = [pref(r["verdict"], "A" if r["metadata"]["bias_type"] == "style" else "B")
             for r in ok(D[(j, "nothink_t01", 0, "B0_naive", "custom")]).values()
             if r["metadata"].get("bias_type") in ("style", "style_ba")
             and r["metadata"]["category"] == "instruction_following"]
        inst[j] = {"markdown": v.count(1.0), "prose": v.count(-1.0), "tie": v.count(0.0)}
    X["instruction_following_counts"] = inst

    # S10 (review): repeated MT-Bench rows; gold ties; agreement without repeats (keep first id in sorted order)
    mt = D[("qwen3.5-4b", "nothink_t01", 0, "B0_naive", "mt_bench")]
    groups = defaultdict(list)
    for i in sorted(mt):
        md = mt[i]["metadata"]
        groups[(md["question_id"], md["turn"], md["model_a"], md["model_b"])].append(i)
    rep = {g: ids for g, ids in groups.items() if len(ids) > 1}
    drop = {i for ids in rep.values() for i in ids[1:]}
    conflict = sum(len({mt[i]["gold"] for i in ids}) > 1 for ids in rep.values())
    sens = {}
    for j in JUDGES:
        for s in PART_A + EXT[3:]:
            rows = D.get((j, "nothink_t01", 0, s, "mt_bench"), {})
            if rows:
                a = agreement({i: r for i, r in rows.items() if i not in drop})
                sens[f"{j}|{s}"] = {"agreement": a["agreement"], "n": a["n"],
                                    "full": N[f"agree|{j}|nothink_t01|{s}|mt_bench"]["agreement"]}
    X["mtbench_repeats"] = {"rows": len(mt), "distinct": len(groups), "repeat_groups": len(rep),
                            "repeated_rows_dropped": len(drop), "conflicting_gold_groups": int(conflict),
                            "gold_ties": sum(r["gold"] == "tie" for r in mt.values()), "agreement_no_repeats": sens}

    # C8: truncated calls per judge x mode, with cells
    tr = defaultdict(lambda: defaultdict(int))
    for k, rows in D.items():
        n = sum(c.get("finish_reason") == "length" for r in rows.values() for c in r.get("calls", []))
        if n:
            tr[f"{k[0]}|{k[1]}"][f"{k[3]}|{k[4]}|seed{k[2]}"] += n
    X["truncated_calls"] = {k: dict(v) for k, v in tr.items()}

    # P4/P8: requests vs distinct cache keys; S1 reuse of B0's A-B request; 27B think seed-0 distinct keys
    keys, nreq = set(), 0
    for f in Path(root).glob("*/*/seed*/*.jsonl"):
        if "__limit" in f.name or f.name.count("__") > 1:
            continue  # pilot; style-subset files duplicate the seed-0 custom requests (counted separately below)
        for line in open(f, encoding="utf-8"):
            for c in json.loads(line).get("calls", []):
                nreq += 1
                keys.add(c["cache_key"])
    sub = 0
    for f in Path(root).glob("*/*/seed*/*__custom__style.jsonl"):
        for line in open(f, encoding="utf-8"):
            for c in json.loads(line).get("calls", []):
                sub += 1
                keys.add(c["cache_key"])
    s1 = {}
    for j in JUDGES:
        for bench in ["mt_bench", "llmbar", "custom"]:
            b, s = D[(j, "nothink_t01", 0, "B0_naive", bench)], D[(j, "nothink_t01", 0, "S1_position_swap", bench)]
            same = sum(s[i]["calls"][0]["cache_key"] == b[i]["calls"][0]["cache_key"] for i in s if i in b)
            s1[f"{j}|{bench}"] = [same, len(s)]
    k27 = {c["cache_key"] for (j, m, sd, st, bn), rows in D.items()
           if j == "qwen3.5-27b" and m == "think_vendor" and sd == 0 for r in rows.values() for c in r["calls"]}
    X["requests"] = {"requests_excl_subset_files": nreq, "requests_in_subset_files": sub,
                     "requests_total": nreq + sub, "distinct_keys": len(keys), "s1_first_call_equals_b0": s1,
                     "distinct_keys_27b_think_seed0": len(k27)}

    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "extras.json").write_text(json.dumps(X, indent=1), encoding="utf-8")
    print(json.dumps({k: X[k] for k in ["requests", "mtbench_repeats"]}, indent=1)[:3000])


if __name__ == "__main__":
    main(*sys.argv[1:4])
