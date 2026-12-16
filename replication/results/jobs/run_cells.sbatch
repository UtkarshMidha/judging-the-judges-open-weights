#!/bin/bash
# Helper: serve one model on 1 GPU and run the run_open.py argument lines listed in a
# cells file (one invocation per line). Used to parallelize already-registered cells
# across idle GPUs; results share the same per-call cache (keyed by request), so no
# cell's protocol changes. A cache-only rebuild pass afterwards makes every result
# row match its cached response.
#SBATCH -p iai
#SBATCH -w gpux3
#SBATCH --gres=gpu:hopper:1
#SBATCH -c 16
#SBATCH --mem=128G
#SBATCH -t 23:00:00
#SBATCH -o $WORKDIR/logs/%x-%j.out
# usage: sbatch -J <name> run_cells.sbatch <label> <hf_repo> <revision> <cells_file>
set -uo pipefail
LABEL=$1; MODEL=$2; REV=$3; CELLS=$4
T=$WORKDIR
export HF_HOME=$T/hf HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
export VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1 VLLM_CACHE_ROOT=$T/vllm_cache
export XDG_CACHE_HOME=$T/xdg_cache TRITON_CACHE_DIR=$T/triton_cache TORCHINDUCTOR_CACHE_DIR=$T/inductor_cache
PORT=$((20000 + SLURM_JOB_ID % 10000))
cd $T/repo
echo "job=$SLURM_JOB_ID label=$LABEL model=$MODEL rev=$REV cells=$CELLS start=$(date -Is)"
nvidia-smi --query-gpu=index,uuid,name --format=csv
EXTRA=""
case "$MODEL" in Qwen/*) EXTRA="--reasoning-parser qwen3 --language-model-only";; esac
$HOME/vllm-env/bin/vllm serve "$MODEL" --revision "$REV" --served-model-name "$MODEL" --port $PORT \
  --dtype bfloat16 --max-model-len 65536 --gpu-memory-utilization 0.90 \
  --max-num-seqs 256 --generation-config vllm --seed 0 $EXTRA \
  > $T/logs/vllm-$LABEL-$SLURM_JOB_ID.log 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null; wait $SERVER 2>/dev/null' EXIT
for i in $(seq 1 180); do
  curl -sf http://127.0.0.1:$PORT/health >/dev/null && break
  kill -0 $SERVER 2>/dev/null || { echo "vLLM died"; exit 1; }
  sleep 10
done
while read -r line; do
  [ -z "$line" ] && continue
  $T/venv/bin/python scripts/run_open.py --model-name $LABEL --model-id "$MODEL" --revision $REV \
    --base-url http://127.0.0.1:$PORT/v1 --out $T/results_open --cache-dir $T/cache_open --concurrency 256 $line
done < "$CELLS"
echo "done $(date -Is)"
