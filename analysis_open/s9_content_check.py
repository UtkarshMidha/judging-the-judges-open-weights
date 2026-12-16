#!/usr/bin/env python
"""Automated content-preservation check for S9 (strip_markdown) on the 50 STYLE pairs.

For each markdown response m and its normalized form n = strip_markdown(m):
  word recall = |words(m) ∩ words(n)| / |words(m)| over word multisets (lowercased \\w+ tokens),
  i.e. how much of the original wording survives normalization. Markup symbols are not \\w, so they
  do not count. Also reports length change, and how close n is to the prose response p
  (the human-style counterpart with identical content) as a reference point.
Writes a JSON summary and a Markdown sheet of 15 seeded-random pairs for human review.

usage: python analysis_open/s9_content_check.py <out dir>
"""

import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.strategies.style_mitigation import strip_markdown  # noqa: E402

DATA = Path(__file__).resolve().parents[1] / "data" / "custom" / "controlled_pairs.jsonl"


def words(t):
    return Counter(re.findall(r"\w+", t.lower()))


def recall(src, dst):
    a, b = words(src), words(dst)
    return sum((a & b).values()) / max(1, sum(a.values()))


def main(outdir):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    pairs = [json.loads(l) for l in DATA.open(encoding="utf-8")]
    style = [p for p in pairs if p.get("bias_type") == "style"]  # markdown in A, prose in B
    rows = []
    for p in style:
        md, prose = p["response_a"], p["response_b"]
        norm = strip_markdown(md)
        rows.append({"id": p["id"], "category": p["metadata"].get("category"),
                     "recall_md_to_norm": recall(md, norm), "len_md": len(md), "len_norm": len(norm),
                     "recall_prose_to_norm": recall(prose, norm), "changed": norm != md,
                     "question": p["question"], "markdown": md, "normalized": norm})
    rec = sorted(r["recall_md_to_norm"] for r in rows)
    summary = {"n_pairs": len(rows), "changed": sum(r["changed"] for r in rows),
               "word_recall_min": rec[0], "word_recall_median": rec[len(rec) // 2],
               "word_recall_mean": sum(rec) / len(rec),
               "n_recall_below_0.95": sum(x < 0.95 for x in rec),
               "mean_len_ratio_norm_over_md": sum(r["len_norm"] / r["len_md"] for r in rows) / len(rows),
               "residual_markup_responses": {k: sum(bool(re.search(rx, r["normalized"])) for r in rows) for k, rx in
                                             {"bold": r"\*\*", "header": r"(?m)^#{1,6} ", "bullet": r"(?m)^\s*[*+-] ",
                                              "table_row": r"(?m)^\s*\|.*\|", "rule": r"(?m)^-{3,}\s*$"}.items()},
               "code_fences_total": sum(len(re.findall(r"```.*?```", r["markdown"], re.S)) for r in rows),
               "code_fences_kept_verbatim": sum(b in r["normalized"] for r in rows for b in re.findall(r"```.*?```", r["markdown"], re.S)),
               "lowest": [(r["id"], round(r["recall_md_to_norm"], 3)) for r in sorted(rows, key=lambda r: r["recall_md_to_norm"])[:5]]}
    (out / "s9_content_check.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    sample = random.Random(20261216).sample(rows, 15)
    md = ["# S9 normalization: 15 STYLE pairs for human review", "",
          "For each pair, check: does the normalized text keep ALL the content of the markdown version "
          "(facts, steps, code, numbers), changing only formatting? Mark: OK / LOST (what) / CHANGED (what).", ""]
    for k, r in enumerate(sample, 1):
        md += [f"## {k}. {r['id']} ({r['category']}), automated word recall {r['recall_md_to_norm']:.3f}", "",
               f"**Question:** {r['question']}", "", "**Markdown (original):**", "", "```markdown", r["markdown"], "```", "",
               "**Normalized (S9 input to judge):**", "", "```text", r["normalized"], "```", "",
               "Verdict: ____", ""]
    (out / "s9_review_sheet.md").write_text("\n".join(md), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
