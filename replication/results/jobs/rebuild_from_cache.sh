#!/bin/bash
# Cache-only rebuild of every registered cell (no GPU, no model calls).
# Why: helper jobs ran some cells concurrently with the main job, so two responses can exist for one
# request and a cell file may come from either. Re-running each cell against a closed port makes
# every row equal to the single response now in the cache (one file per request key). Any cache miss
# cannot reach a model and surfaces as an error row, which the run-health table then reports.
set -uo pipefail
# usage: rebuild_from_cache.sh [all|qwen]
T=$WORKDIR
DEAD=http://127.0.0.1:9/v1   # nothing listens here
ALL8=B0_naive,S1_position_swap,S4_calibrated_rubric,S5_cot_forcing,S8_combined_budget,S9_normalize,S10_ignore_formatting,S9_S5_normalize_cot
EXT6=B0_naive,S5_cot_forcing,S8_combined_budget,S9_normalize,S10_ignore_formatting,S9_S5_normalize_cot
cd $T/repo
run() { nice -n 10 $T/venv/bin/python scripts/run_open.py --model-name $1 --model-id "$2" --revision $3 \
          --base-url $DEAD --out $T/results_open --cache-dir $T/cache_open --concurrency 16 "${@:4}"; }
qwen() {  # label hf_repo revision: identical cell list to jobs/run_judge.sbatch
  run "$@" --mode nothink_t01 --seed 0 --strategies $ALL8 --benchmarks custom,mt_bench,llmbar
  for S in 0 1 2; do
    run "$@" --mode nothink_vendor --seed $S --strategies $EXT6 --benchmarks custom --subset style
    run "$@" --mode think_vendor --seed $S --strategies $EXT6 --benchmarks custom --subset style
  done
  run "$@" --mode think_vendor --seed 0 --strategies $EXT6 --benchmarks custom,mt_bench,llmbar
}
qwen qwen3.5-4b Qwen/Qwen3.5-4B 851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a
qwen qwen3.5-9b Qwen/Qwen3.5-9B c202236235762e1c871ad0ccb60c8ee5ba337b9a
qwen qwen3.5-27b Qwen/Qwen3.5-27B 81a287ca484a5e71148f5beb7f367bb5286d70f9
[ "${1:-all}" = qwen ] || run llama-3.3-70b meta-llama/Llama-3.3-70B-Instruct 6f6073b423013f6a7d4d9f39144961bfbfbc386b \
  --mode nothink_t01 --seed 0 --strategies $ALL8 --benchmarks custom,mt_bench,llmbar
echo "rebuild done $(date -Is)"
