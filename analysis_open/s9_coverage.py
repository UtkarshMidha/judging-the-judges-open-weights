#!/usr/bin/env python
"""How often does S9 normalization actually change the judge's input?
An instance is 'unchanged' when its S9 request key equals its B0 request key (same messages and params),
i.e. strip_markdown left both responses as they were. Keys are model-independent in their input part,
so one judge (Qwen3.5-4B, nothink_t01, seed 0) suffices; the check below confirms this for all judges.

usage: python analysis_open/s9_coverage.py <results_open dir> <out json>
"""

import json
import sys
from collections import Counter
from pathlib import Path


def rows(p):
    with open(p, encoding="utf-8") as f:
        return {r["id"]: r for r in map(json.loads, f)}


def coverage(root, judge):
    out = {}
    for bench in ["custom", "mt_bench", "llmbar"]:
        d = Path(root) / judge / "nothink_t01" / "seed0"
        b0, s9 = rows(d / f"B0_naive__{bench}.jsonl"), rows(d / f"S9_normalize__{bench}.jsonl")
        tot, same = Counter(), Counter()
        for i, r in b0.items():
            g = r["metadata"].get("bias_type", bench) if bench == "custom" else bench
            tot[g] += 1
            same[g] += r["calls"][0]["cache_key"] == s9[i]["calls"][0]["cache_key"]
        out[bench] = {g: {"n": tot[g], "unchanged": same[g], "changed_frac": 1 - same[g] / tot[g]} for g in tot}
    return out


def main(root, out_json):
    res = {j: coverage(root, j) for j in ["qwen3.5-4b", "qwen3.5-9b", "qwen3.5-27b", "llama-3.3-70b"]}
    unchanged = lambda c: {b: {g: v["unchanged"] for g, v in gs.items()} for b, gs in c.items()}
    assert all(unchanged(c) == unchanged(res["qwen3.5-4b"]) for c in res.values()), "coverage differs by judge"
    Path(out_json).write_text(json.dumps(res["qwen3.5-4b"], indent=1), encoding="utf-8")
    for b, gs in res["qwen3.5-4b"].items():
        for g, v in gs.items():
            print(f"{b:9s} {g:18s} n={v['n']:4d} changed={v['changed_frac']:.1%}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
