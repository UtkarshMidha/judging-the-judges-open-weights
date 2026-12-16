#!/bin/bash
# One judge per job: start a vLLM server on 1 GPU, run the pre-registered matrix
# (pre-registration/PREREG.md), stop the server. Everything stays in $T.
#SBATCH -p iai
#SBATCH -w gpux3
#SBATCH --gres=gpu:hopper:1
#SBATCH -c 16
#SBATCH --mem=128G
#SBATCH -t 23:00:00
#SBATCH -o $WORKDIR/logs/%x-%j.out
# usage: sbatch -J <label> run_judge.sbatch <label> <hf_repo> <revision> [phase]
#   phase: pilot | main (default main; main also runs the pilot first)
set -uo pipefail
LABEL=$1; MODEL=$2; REV=$3; PHASE=${4:-main}
T=$WORKDIR
export HF_HOME=$T/hf HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
export VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1 VLLM_CACHE_ROOT=$T/vllm_cache
export XDG_CACHE_HOME=$T/xdg_cache TRITON_CACHE_DIR=$T/triton_cache TORCHINDUCTOR_CACHE_DIR=$T/inductor_cache
PORT=$((20000 + SLURM_JOB_ID % 10000))
URL=http://127.0.0.1:$PORT/v1
VLLM=$HOME/vllm-env/bin/vllm
PY=$T/venv/bin/python
cd $T/repo

echo "job=$SLURM_JOB_ID label=$LABEL model=$MODEL rev=$REV port=$PORT start=$(date -Is)"
nvidia-smi --query-gpu=index,name,memory.total,driver_version --format=csv
EXTRA=""
case "$MODEL" in Qwen/*) EXTRA="--reasoning-parser qwen3 --language-model-only";; esac
$VLLM serve "$MODEL" --revision "$REV" --served-model-name "$MODEL" --port $PORT \
  --dtype bfloat16 --max-model-len 65536 --gpu-memory-utilization 0.90 \
  --max-num-seqs 256 --generation-config vllm --seed 0 $EXTRA \
  > $T/logs/vllm-$LABEL-$SLURM_JOB_ID.log 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null; wait $SERVER 2>/dev/null' EXIT
for i in $(seq 1 180); do
  curl -sf http://127.0.0.1:$PORT/health >/dev/null && break
  kill -0 $SERVER 2>/dev/null || { echo "vLLM died"; tail -50 $T/logs/vllm-$LABEL-$SLURM_JOB_ID.log; exit 1; }
  sleep 10
done
curl -sf http://127.0.0.1:$PORT/version; echo
run() { $PY scripts/run_open.py --model-name $LABEL --model-id "$MODEL" --revision $REV \
          --base-url $URL --out $T/results_open --cache-dir $T/cache_open --concurrency 256 "$@"; }

# Pilot (PREREG §7): first 20 custom instances, B0, nothink_t01.
run --mode nothink_t01 --seed 0 --strategies B0_naive --benchmarks custom --limit 20 || exit 1
[ "$PHASE" = pilot ] && exit 0

ALL8=B0_naive,S1_position_swap,S4_calibrated_rubric,S5_cot_forcing,S8_combined_budget,S9_normalize,S10_ignore_formatting,S9_S5_normalize_cot
EXT6=B0_naive,S5_cot_forcing,S8_combined_budget,S9_normalize,S10_ignore_formatting,S9_S5_normalize_cot
# Part A + Part B (nothink_t01, seed 0)
run --mode nothink_t01 --seed 0 --strategies $ALL8 --benchmarks custom,mt_bench,llmbar
# Part B: H2 replicate seeds on STYLE subset, both vendor modes
for S in 0 1 2; do
  run --mode nothink_vendor --seed $S --strategies $EXT6 --benchmarks custom --subset style
done
for S in 0 1 2; do
  run --mode think_vendor --seed $S --strategies $EXT6 --benchmarks custom --subset style
done
# Part B: thinking mode, seed 0, full benchmarks
run --mode think_vendor --seed 0 --strategies $EXT6 --benchmarks custom,mt_bench,llmbar
echo "done $(date -Is)"
