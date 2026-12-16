"""Write SYNTHETIC result rows (random verdicts) to a scratch dir, to smoke-test
analysis_open/analyze.py end to end. Never point this at results_open/."""
import json, pathlib, random, sys

out = pathlib.Path(sys.argv[1])
assert "results_open" not in str(out), "refusing to write synthetic data next to real results"
custom = [json.loads(l) for l in open("data/custom/controlled_pairs.jsonl")]
for x in custom:
    x["metadata"] = {**x["metadata"], "bias_type": x["bias_type"]}
mt = [json.loads(l) for l in open("data/raw/mt_bench/mt_bench.jsonl")][:400]
lb = [json.loads(l) for l in open("data/raw/llmbar/llmbar.jsonl")][:200]
random.seed(0)


def write(j, mode, seed, s, b, items, sub=False):
    d = out / j / mode / f"seed{seed}"
    d.mkdir(parents=True, exist_ok=True)
    with open(d / (f"{s}__{b}" + ("__style" if sub else "") + ".jsonl"), "w") as f:
        for x in items:
            v = random.choice(["A", "A", "B", "tie"]) if random.random() > 0.02 else None
            f.write(json.dumps({"id": x["id"], "benchmark": b, "strategy": s, "gold": x.get("human_preference"),
                                "metadata": x.get("metadata") or {}, "verdict": v, "error": None if v else "x",
                                "calls": [{"verdict": v, "out_tok": 100, "parse_failed": False,
                                           "finish_reason": "stop", "reasoning_chars": 0}]}) + "\n")


S = ["B0_naive", "S1_position_swap", "S4_calibrated_rubric", "S5_cot_forcing", "S8_combined_budget",
     "S9_normalize", "S10_ignore_formatting", "S9_S5_normalize_cot"]
style = [x for x in custom if x["bias_type"] in ("style", "style_ba")]
for j in ["qwen3.5-4b", "qwen3.5-9b"]:
    for s in S:
        for b, it in [("custom", custom), ("mt_bench", mt), ("llmbar", lb)]:
            write(j, "nothink_t01", 0, s, b, it)
            write(j, "think_vendor", 0, s, b, it)
        for seed in [0, 1, 2]:
            write(j, "nothink_vendor", seed, s, "custom", style, True)
            write(j, "think_vendor", seed, s, "custom", style, True)
