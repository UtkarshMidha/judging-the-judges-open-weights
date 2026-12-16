#!/usr/bin/env python
"""Run open-weight judges (vLLM) over the original strategies/benchmarks.

One JSONL row per instance, keyed by instance id (never by position); failed
instances are written as error rows, not dropped. A manifest records seed,
model revision, sampling params, code commit and environment for every run.

Example:
  python scripts/run_open.py --model-name qwen3.5-9b --model-id Qwen/Qwen3.5-9B \
      --revision c2022362... --base-url http://127.0.0.1:8000/v1 --mode nothink_t01 \
      --seed 0 --strategies B0_naive,S1_position_swap --benchmarks custom,mt_bench \
      --out results_open --cache-dir cache_open
"""

import argparse
import asyncio
import json
import os
import platform
import socket
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data_loader import DataLoader  # noqa: E402
from src.judges.vllm_judge import VLLMJudge  # noqa: E402
from src.strategies.factory import StrategyFactory  # noqa: E402

# Pre-registered sampling settings (pre-registration/PREREG.md §4).
MODES = {
    # Reproduction protocol: original paper sets only temperature=0.1, no thinking.
    "nothink_t01": dict(enable_thinking=False, temperature=0.1, top_p=1.0, top_k=-1,
                        min_p=0.0, presence_penalty=0.0, max_output_tokens=8192),
    # Qwen3.5 model card, "Instruct (or non-thinking) mode for general tasks".
    "nothink_vendor": dict(enable_thinking=False, temperature=0.7, top_p=0.8, top_k=20,
                           min_p=0.0, presence_penalty=1.5, max_output_tokens=8192),
    # Qwen3.5 model card, "Thinking mode for general tasks".
    "think_vendor": dict(enable_thinking=True, temperature=1.0, top_p=0.95, top_k=20,
                         min_p=0.0, presence_penalty=1.5, max_output_tokens=32768),
}

# Benchmark samples exactly as in the original (DataLoader, seed 42).
BENCH_SIZES = {"mt_bench": 400, "llmbar": 200, "custom": None}
SUBSETS = {"style": {"style", "style_ba"}}


class _FixedJudgeFactory:
    """StrategyFactory only needs .create(name); always return our vLLM judge."""

    def __init__(self, judge):
        self.judge = judge

    def create(self, _name):
        return self.judge


def _sh(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30, shell=True).stdout.strip()
    except Exception as e:  # environment probing must never kill a run
        return f"ERR {e}"


def manifest(args, judge, repo_root, counts):
    try:
        with urllib.request.urlopen(args.base_url.rsplit("/v1", 1)[0] + "/version", timeout=10) as r:
            vllm_version = json.loads(r.read()).get("version")
    except Exception as e:
        vllm_version = f"ERR {e}"
    import openai, numpy  # noqa: E401
    return {
        "args": vars(args),
        "judge_params": judge.params(),
        "model_id": judge.model_id,
        "model_revision": judge.revision,
        "seed": args.seed,
        "data_sampling": {"mt_bench": "DataLoader rng=np.random.default_rng(42), n=400",
                          "llmbar": "DataLoader rng=np.random.default_rng(42), n=200",
                          "custom": "all 375"},
        "instance_counts": counts,
        "code_commit": _sh(f"git -C {repo_root} rev-parse HEAD"),
        "code_dirty": _sh(f"git -C {repo_root} status --porcelain") != "",
        "upstream_commit": "6ff578c (sksoumik/judging-the-judges)",
        "vllm_server_version": vllm_version,
        "python": sys.version,
        "packages": {"openai": openai.__version__, "numpy": numpy.__version__},
        "host": socket.gethostname(),
        "platform": platform.platform(),
        "slurm_job_id": os.environ.get("SLURM_JOB_ID"),
        "gpu": _sh("nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader"),
        "started_unix": time.time(),
    }


def row_for(inst, strategy, benchmark, res=None, err=None):
    md = dict(inst.metadata or {})
    row = {"id": inst.id, "benchmark": benchmark, "strategy": strategy,
           "gold": inst.human_preference, "metadata": md,
           "len_a_chars": len(inst.response_a), "len_b_chars": len(inst.response_b)}
    if err is not None:
        row.update(verdict=None, error=repr(err))
        return row
    row.update(
        verdict=res.verdict, score_a=res.score_a, score_b=res.score_b,
        strategy_metadata=res.metadata, error=None,
        calls=[{"verdict": r.verdict, "score_a": r.score_a, "score_b": r.score_b,
                "in_tok": r.input_tokens, "out_tok": r.output_tokens, **r.metadata}
               for r in res.individual_results],
    )
    return row


async def run_cell(sf, strategy, benchmark, instances, out_path, sem):
    async def one(inst):
        async with sem:
            try:
                s = sf.create(strategy, "judge")
                res = await s.evaluate(inst.question, inst.response_a, inst.response_b, inst.reference)
                return row_for(inst, strategy, benchmark, res=res)
            except Exception as e:  # recorded, never silently dropped
                return row_for(inst, strategy, benchmark, err=e)

    rows = await asyncio.gather(*(one(i) for i in instances))
    tmp = out_path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    os.replace(tmp, out_path)
    n_err = sum(r["error"] is not None for r in rows)
    n_pf = sum(any(c.get("parse_failed") for c in r.get("calls", [])) for r in rows)
    return n_err, n_pf


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-name", required=True)
    ap.add_argument("--model-id", required=True)
    ap.add_argument("--revision", required=True)
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--mode", choices=list(MODES), required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--strategies", required=True)
    ap.add_argument("--benchmarks", required=True)
    ap.add_argument("--subset", choices=list(SUBSETS), default=None,
                    help="restrict the custom set (e.g. style = STYLE + STYLE_BA)")
    ap.add_argument("--limit", type=int, default=None, help="pilot: first N instances only")
    ap.add_argument("--out", default="results_open")
    ap.add_argument("--cache-dir", default="cache_open")
    ap.add_argument("--concurrency", type=int, default=128)
    args = ap.parse_args()

    repo_root = Path(__file__).resolve().parents[1]
    os.chdir(repo_root)  # DataLoader uses relative data/ paths
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(args.concurrency * 2 + 8))
    judge = VLLMJudge(model_id=args.model_id, revision=args.revision, base_url=args.base_url,
                      cache_dir=args.cache_dir, seed=args.seed, **MODES[args.mode])
    sf = StrategyFactory(_FixedJudgeFactory(judge))
    sem = asyncio.Semaphore(args.concurrency)

    run_dir = Path(args.out) / args.model_name / args.mode / f"seed{args.seed}"
    run_dir.mkdir(parents=True, exist_ok=True)
    dl = DataLoader("data")
    data = {}
    for b in args.benchmarks.split(","):
        inst = dl.load(b, BENCH_SIZES[b], seed=42)
        if b == "custom" and args.subset:
            inst = [i for i in inst if i.metadata.get("bias_type") in SUBSETS[args.subset]]
        if args.limit:
            inst = inst[: args.limit]
        data[b] = inst
    counts = {b: len(v) for b, v in data.items()}
    man = manifest(args, judge, repo_root, counts)
    mpath = run_dir / f"manifest_{int(time.time())}.json"
    mpath.write_text(json.dumps(man, indent=2, default=str), encoding="utf-8")

    for b, inst in data.items():
        for s in args.strategies.split(","):
            tag = f"{s}__{b}" + (f"__{args.subset}" if args.subset and b == "custom" else "") \
                + (f"__limit{args.limit}" if args.limit else "")
            t0 = time.time()
            n_err, n_pf = await run_cell(sf, s, b, inst, run_dir / f"{tag}.jsonl", sem)
            print(f"[{args.model_name}/{args.mode}/seed{args.seed}] {tag}: n={len(inst)} "
                  f"errors={n_err} parse_fail_rows={n_pf} {time.time() - t0:.0f}s", flush=True)
    man["finished_unix"] = time.time()
    mpath.write_text(json.dumps(man, indent=2, default=str), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
