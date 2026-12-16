#!/bin/bash
# Llama-3.3-70B (PREREG §1, conditional judge): Part A matrix + non-thinking Part B arms,
# protocol identical to the Qwen judges' nothink_t01 cells. 2×H200, tensor parallel 2.
#SBATCH -p iai
#SBATCH -w gpux3
#SBATCH --gres=gpu:hopper:2
#SBATCH -c 16
#SBATCH --mem=192G
#SBATCH -t 23:00:00
#SBATCH -o $WORKDIR/logs/%x-%j.out
# usage: sbatch run_llama.sbatch [benchmarks, default custom,mt_bench,llmbar]
#   (cells may be split across two 2-GPU jobs; the shared cache keeps them consistent)
set -uo pipefail
BENCH=${1:-custom,mt_bench,llmbar}
LABEL=llama-3.3-70b; MODEL=meta-llama/Llama-3.3-70B-Instruct; REV=6f6073b423013f6a7d4d9f39144961bfbfbc386b
T=$WORKDIR
export HF_HOME=$T/hf HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
export VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1 VLLM_CACHE_ROOT=$T/vllm_cache
export XDG_CACHE_HOME=$T/xdg_cache TRITON_CACHE_DIR=$T/triton_cache TORCHINDUCTOR_CACHE_DIR=$T/inductor_cache
PORT=$((20000 + SLURM_JOB_ID % 10000))
URL=http://127.0.0.1:$PORT/v1
cd $T/repo
echo "job=$SLURM_JOB_ID bench=$BENCH tp=2 label=$LABEL model=$MODEL rev=$REV port=$PORT start=$(date -Is)"
nvidia-smi --query-gpu=index,uuid,name,memory.total,driver_version --format=csv
$HOME/vllm-env/bin/vllm serve "$MODEL" --revision "$REV" --served-model-name "$MODEL" --port $PORT \
  --dtype bfloat16 --tensor-parallel-size 2 --max-model-len 65536 --gpu-memory-utilization 0.90 \
  --max-num-seqs 256 --generation-config vllm --seed 0 \
  > $T/logs/vllm-$LABEL-$SLURM_JOB_ID.log 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null; wait $SERVER 2>/dev/null' EXIT
for i in $(seq 1 240); do
  curl -sf http://127.0.0.1:$PORT/health >/dev/null && break
  kill -0 $SERVER 2>/dev/null || { echo "vLLM died"; tail -50 $T/logs/vllm-$LABEL-$SLURM_JOB_ID.log; exit 1; }
  sleep 10
done
curl -sf http://127.0.0.1:$PORT/version; echo
run() { $T/venv/bin/python scripts/run_open.py --model-name $LABEL --model-id "$MODEL" --revision $REV \
          --base-url $URL --out $T/results_open --cache-dir $T/cache_open --concurrency 256 "$@"; }
run --mode nothink_t01 --seed 0 --strategies B0_naive --benchmarks custom --limit 20 || exit 1   # pilot
ALL8=B0_naive,S1_position_swap,S4_calibrated_rubric,S5_cot_forcing,S8_combined_budget,S9_normalize,S10_ignore_formatting,S9_S5_normalize_cot
run --mode nothink_t01 --seed 0 --strategies $ALL8 --benchmarks $BENCH
echo "done $(date -Is)"
