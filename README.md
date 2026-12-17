# Markdown Still Wins

A pre-registered open-weight replication of bias mitigation in LLM-as-a-Judge.

Code, data and pre-registration for an open-weight, pre-registered replication of
*Judging the Judges: A Systematic Evaluation of Bias Mitigation Strategies in LLM-as-a-Judge Pipelines*
(Soumik, TMLR 2026; [paper](https://openreview.net/forum?id=QF4lAmG4zc),
[original code](https://github.com/sksoumik/judging-the-judges)).

We re-run the original prompts, parser and data samples with open-weight judges pinned to model commits,
and test two style-bias mitigations the original recommends but does not test: markdown normalization (S9)
and an instruction to ignore formatting (S10), plus the effect of thinking mode.

| Judge | Hugging Face revision |
|---|---|
| Qwen/Qwen3.5-4B | `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a` |
| Qwen/Qwen3.5-9B | `c202236235762e1c871ad0ccb60c8ee5ba337b9a` |
| Qwen/Qwen3.5-27B | `81a287ca484a5e71148f5beb7f367bb5286d70f9` |
| meta-llama/Llama-3.3-70B-Instruct | `6f6073b423013f6a7d4d9f39144961bfbfbc386b` |

## Layout

| Path | Contents |
|---|---|
| `replication/pre-registration/PREREG.md` | Hypotheses, tests and margins, committed before the first judge call |
| `replication/pre-registration/DEVIATIONS.md` | Every deviation, dated |
| `replication/results/results_open/` | Per-instance verdicts and run manifests for all 258 registered cells (240 with distinct requests; the 18 seed-0 thinking style-subset cells repeat requests of the seed-0 full-set cells) |
| `replication/results/analysis_final/` | `report.md`, `numbers.json`, `extras.json` (analyses added after data collection), figures and LaTeX tables used in the paper |
| `replication/results/logs/` | SLURM and vLLM server logs |
| `replication/jobs/` | SLURM job scripts and cell lists |
| `replication/COMMIT_MAP.md` | Maps the code commits recorded in run manifests to this repository's history |
| `scripts/run_open.py` | Driver for open-weight judges served by vLLM |
| `src/judges/vllm_judge.py`, `src/strategies/style_mitigation.py` | vLLM client and the S9/S10 strategies |
| `analysis_open/` | Analysis, figures, tables, S9 checks and an independent re-computation |
| everything else | The original study's code at upstream commit `6ff578c` (see `README_UPSTREAM.md`) |

The results comprise 69,975 judge requests, of which 57,248 are distinct model calls (the rest repeat an
identical earlier request, e.g. S1's first call is B0's request). The full cache of these 57,248 calls
(request, response, reasoning trace, finish reason, token counts)
is attached to the GitHub release as `cache_open.tar.gz`.

## Reproduce the numbers (no GPU needed)

```bash
python analysis_open/analyze.py replication/results/results_open out
python analysis_open/figures.py out/numbers.json out/figures
python analysis_open/extras.py replication/results/results_open out/numbers.json out
python analysis_open/tables.py  out/numbers.json out/tables out/extras.json
python analysis_open/verify_independent.py replication/results/results_open out/numbers.json
```

`analyze.py` is deterministic: `out/numbers.json` is byte-identical to `replication/results/analysis_final/numbers.json`,
and `report.md` differs only in the line that names the input folder. `verify_independent.py` re-computes 450
reported values from the raw results with separate code and should report 0 mismatches.

## Re-run a judge

Serve a pinned model with vLLM's OpenAI-compatible server, then:

```bash
python scripts/run_open.py --model-name qwen3.5-9b --model-id Qwen/Qwen3.5-9B \
    --revision c202236235762e1c871ad0ccb60c8ee5ba337b9a --base-url http://127.0.0.1:8000/v1 \
    --mode nothink_t01 --seed 0 --strategies B0_naive,S9_normalize --benchmarks custom,mt_bench \
    --out results_open --cache-dir cache_open
```

With the released cache extracted to `cache_open/`, every registered request is answered from the cache.
The job scripts in `replication/jobs/` give the exact cells and server options used. Paths in them were
replaced by `$WORKDIR`, `$HOME` and `$VLLM_ENV`.

## License

Code: MIT (`LICENSE`). Data: CC BY 4.0, with source licenses and the Llama 3.3 notice in `LICENSE-DATA.md`.
