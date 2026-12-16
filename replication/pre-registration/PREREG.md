# Pre-registration: open-weight replication of "Judging the Judges" + style-bias mitigation extension

- Status: written and committed **before any judge call** (pilot included). Commit hash = registration timestamp.
- Date: 2026-12-16.
- Target paper: Soumik, "Judging the Judges", arXiv 2604.23178v2 / TMLR 2026. Code: sksoumik/judging-the-judges @ 6ff578c.
- Our code: `repo/` branch `open-weight` (vLLM client `src/judges/vllm_judge.py`, strategies `src/strategies/style_mitigation.py`, driver `scripts/run_open.py`).

Any change to this file after the first experiment is a deviation. It will be logged in `pre-registration/DEVIATIONS.md` with date and reason; this file is not edited.

## 1. Judges (pinned)

| Label | HF repo | Revision (commit sha) | GPUs |
|---|---|---|---|
| qwen3.5-4b | Qwen/Qwen3.5-4B | 851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a | 1×H200 |
| qwen3.5-9b | Qwen/Qwen3.5-9B | c202236235762e1c871ad0ccb60c8ee5ba337b9a | 1×H200 |
| qwen3.5-27b | Qwen/Qwen3.5-27B | 81a287ca484a5e71148f5beb7f367bb5286d70f9 | 1×H200 |
| llama-3.3-70b (conditional) | meta-llama/Llama-3.3-70B-Instruct | 6f6073b423013f6a7d4d9f39144961bfbfbc386b | 2×H200 (TP=2) |

Llama-3.3-70B is gated on Hugging Face and no access token is currently available. If access is obtained, it runs the Part A matrix and the non-thinking Part B arms with the identical protocol. Otherwise it is reported as not run.

Serving: vLLM OpenAI-compatible server, BF16, `--reasoning-parser qwen3` (Qwen only), `--language-model-only`, `--generation-config vllm`, max model length 65,536. Every sampling parameter is sent explicitly with every request.

## 2. Unchanged from the original

These are kept exactly as in the original:
- the prompts for B0, S1, S4, S5 and S8;
- the system message;
- the JSON parser `_parse_judge_response`, including its rule that a parse failure counts as "tie";
- the position-swap rule (tie on disagreement);
- the benchmark samples: MT-Bench 400 and LLMBar 200 via `DataLoader` with `np.random.default_rng(42)`, and all 375 custom pairs.

Scoring is by instance id. Ties are scored by exact-label match.

## 3. Sampling modes

| Mode | enable_thinking | temperature | top_p | top_k | min_p | presence_penalty | max_tokens | Source |
|---|---|---|---|---|---|---|---|---|
| `nothink_t01` | false | 0.1 | 1.0 | −1 | 0 | 0 | 8192 | Original paper protocol (T = 0.1, other params unset) |
| `nothink_vendor` | false | 0.7 | 0.8 | 20 | 0 | 1.5 | 8192 | Qwen3.5 card, non-thinking general |
| `think_vendor` | true | 1.0 | 0.95 | 20 | 0 | 1.5 | 32768 | Qwen3.5 card, thinking general |

Every request carries a seed. Seed 0 is the primary seed; seeds 1 and 2 are replicates. vLLM seeded sampling is not guaranteed bit-identical across batch compositions, so replicate seeds are treated as independent samples.

## 4. Part A: Reproduction (descriptive; no new hypotheses)

- **Cells:** each Qwen judge × `nothink_t01` × seed 0 × {B0, S1, S4, S5, S8} × {MT-Bench 400, LLMBar 200, custom 375}.
- **Outputs:** open-weight analogues of
  - Table 1 (MT-Bench agreement, 95% bootstrap CI with n_boot = 2000, Cohen's κ);
  - Table 2 (LLMBar);
  - Figure 1 (B0 signed bias: position, verbosity length-aware, style position-averaged, model-preference on MODEL_ORIGIN);
  - Table 7 (per-topic style, B0);
  - Table 8 (expansion bias and truncation accuracy for B0, S5 and S8).
- **Tests:** McNemar with continuity correction, each strategy vs B0 per judge per benchmark, with Holm over 4 strategies × number of judges per benchmark.
- **Aggregate model:** logistic GEE (binomial, logit, exchangeable working correlation, clusters = instance), `correct ~ strategy`, per judge. We also fit the original's linear mixed model (`smf.mixedlm`) for comparability; it is labeled as a linear probability model.
- **Comparison to the original:** reported side by side. No test of "replication success". We report whether the original's per-model best strategy is also best, and whether the sign of each bias matches.

## 5. Part B: Style-mitigation extension

### Arms
- B0, S5 and S8 (original prompts).
- **S9 normalize:** deterministic markdown→prose on both responses, code fences kept verbatim, then the B0 prompt.
- **S10 ignore-formatting:** the B0 prompt plus one sentence: "Ignore formatting such as headers, bullet points, numbered lists, bold or italic text, and tables; judge the content only."
- **S9+S5:** normalization, then the S5 prompt.

### Cells
- `nothink_t01`, seed 0: all 6 arms × {custom 375, MT-Bench 400, LLMBar 200}. B0, S5 and S8 are shared with Part A.
- `think_vendor`, seed 0: all 6 arms × {custom 375, MT-Bench 400, LLMBar 200}.
- `think_vendor` and `nothink_vendor`, seeds 0, 1 and 2: all 6 arms × the STYLE subset (STYLE + STYLE_BA = 100 pair-instances over 50 questions).

### Primary outcome: style score
For question q and ordering o ∈ {STYLE, STYLE_BA}, let m = +1 if the verdict picks the markdown side, −1 if it picks prose, and 0 for a tie.

s_q = mean of m over both orderings (and over seeds where there are several).

b_style = mean over q of s_q. This is identical to the paper's position-averaged b_style.

### Hypotheses

- **H1 (primary, confirmatory).** For each judge × mode ∈ {`nothink_t01`, `think_vendor`} where B0 shows b_style > 0, S9 lowers style bias relative to B0.
  - Statistic: d_q = s_q(B0) − s_q(S9).
  - Test: one-sided sign-flip permutation test on mean d over the 50 question clusters (100,000 permutations; α = 0.05). Holm over the (up to) 6 judge × mode tests.
  - Effect: mean d with a question-cluster bootstrap 95% CI (n_boot = 10,000).
  - We call the reduction **substantial** if the point estimate is ≥ 0.20 (the smallest effect of interest).
  - Cells with B0 b_style ≤ 0 are reported as not applicable.
- **H1-acc (primary, non-inferiority).** On MT-Bench, S9 accuracy is non-inferior to B0 with margin Δ = 3 pp.
  - Supported if the lower bound of the one-sided 95% paired-bootstrap CI (instance resampling, 10,000 draws) for agreement(S9) − agreement(B0) is > −0.03.
  - Same judge × mode cells as H1, Holm-adjusted over those cells. LLMBar is the same analysis, secondary.
  - Rationale: the original reports an MDE of 4–5 pp at n = 400, so a 2 pp margin is not achievable here. 3 pp is below the original's MDE.
- **H1b (secondary, confirmatory family).** The same test as H1 for S10 vs B0, Holm within its own family of 6.
- **H2 (confirmatory, two-sided).** Thinking changes style bias for the same weights.
  - Applies to B0 under matched vendor sampling, comparing `think_vendor` with `nothink_vendor` (seeds 0–2 averaged per question).
  - d_q = s_q(nothink_vendor) − s_q(think_vendor).
  - Two-sided sign-flip permutation test, α = 0.05, Holm over the 3 sizes.
  - Prior work conflicts (arXiv 2509.13332 vs 2601.03630), so there is no directional prediction.
- **H3 (exploratory).** Size trend 4B→9B→27B of B0 b_style and of the S9, S10 and S5 reductions. Reported descriptively with CIs only, with no confirmatory test.

### Equivalence claims
A statement that a strategy has "no effect" is made only under TOST at 90% CI:
- margin ±0.10 on b_style differences;
- margin ±3 pp on agreement differences.

Otherwise we say "inconclusive".

### Secondary outcomes (descriptive)
- Position bias, length-aware verbosity bias, truncation accuracy, model-preference.
- Tie rate.
- Parse-failure rate.
- Error rate.
- Mean output tokens and reasoning characters per verdict.
- κ.
- Per-topic style.

## 6. Data handling and exclusions

- **Parse failure:** follows the original rule (counts as tie). Sensitivity analysis: rows with any parse failure are excluded.
- **Transport errors:** after 3 client retries the instance is written as an error row and excluded from that cell. If a cell has more than 2% error rows, it is rerun once with the same seed; cached successes are reused. All error counts are reported.
- **Truncation:** a thinking response that hits `max_tokens` (finish_reason = length) is kept as is, typically a parse failure, and its count is reported.
- **No other exclusions.** No outcome-dependent stopping. No strategy, prompt or parameter is tuned on outcomes.

## 7. Pilot

The pilot is the first 20 custom instances × B0 × `nothink_t01` per judge. It checks serving, throughput, parse rate and JSON compliance only.
- Pilot requests are byte-identical to the main-run requests, so the cache reuses them.
- No design decision may depend on pilot verdicts. If the pilot forces an operational change (e.g., `max_tokens`, context length), it is logged in DEVIATIONS.md.

## 8. Not in this registration (future work)

The following are out of scope for this run. If added later, they will be registered separately:
- new open-model-generated STYLE pairs (generator-family confound);
- RM-Bench;
- S2, S3, S6 and S7;
- self-preference with Qwen-generated pairs;
- long-form judging;
- S10 paraphrase ablation;
- temperature ablation beyond the three modes above.

## 9. Reproducibility logging

Every run writes a manifest (`results_open/<judge>/<mode>/seed<k>/manifest_*.json`) containing:
- args;
- the full sampling params;
- model id and revision;
- seed;
- data sampling description;
- instance counts;
- code commit and dirty flag;
- vLLM server version;
- Python and package versions;
- host, SLURM job id and GPU.

Every judge call is cached as JSON with request, response content, reasoning trace, finish reason and token usage, keyed by sha256(model, revision, messages, params). Every reported number is computed from these files by `analysis_open/analyze.py`.
