# Deviations and implementation notes (append-only)

Each entry says when it was logged and whether it changes any pre-registered analysis.

## 2026-12-16: implementation notes (no analysis change)

1. **Llama-3.3-70B not run (so far).**
   - Cause: the model is gated on Hugging Face and no access token exists on the server.
   - PREREG §1 already makes this judge conditional.
   - Status: not run unless a token with granted access is provided.
2. **Client environment.**
   - The venv (`temporary_p1/venv`, Python 3.13.2) was built with pip from the version ranges in the original `pyproject.toml`, not from `uv.lock`, because `uv` is not installed on the server.
   - The exact versions are frozen in `temporary_p1/logs/venv_freeze.txt`.
   - The client does no numerical work beyond HTTP and JSON parsing, so this does not affect verdicts.
3. **vLLM.**
   - The server binary is the pre-existing 0.34.0 install in `$VLLM_ENV`, used read-only.
   - All caches are redirected into `temporary_p1`.
   - The version is recorded in every manifest.
4. **Pilot** (job 43586): Qwen3.5-4B, 20/20 instances, 0 errors, 0 parse failures. No operational change was needed.
5. **Observation, not a deviation.**
   - In `nothink_t01` (T = 0.1, as in the original), Qwen3.5-9B occasionally loops inside the JSON `reasoning` string until it hits `max_tokens` = 8192.
   - The original parser scores these as "tie", per PREREG §6.
   - They are counted in the run-health table (`truncated` column) and covered by the pre-registered sensitivity analysis.

## 2026-12-16 (later): Llama-3.3-70B access obtained (no analysis change)

- The user provided a Hugging Face token. Access to the pinned revision 6f6073b4… was verified.
- The token was passed to the server only through stdin, as the environment of the download process. It was not written to disk.
- The download excluded `original/*` (a duplicate consolidated checkpoint); vLLM loads the safetensors.
- Llama runs per PREREG §1: the Part A matrix plus the non-thinking Part B arms (S9, S10, S9+S5), all in `nothink_t01`, seed 0. The job is `jobs/run_llama.sbatch` (2×H200, tensor parallel 2).
- The thinking and vendor modes are Qwen-specific and do not apply, so H2 is Qwen-only, as registered.
- The client still sends `chat_template_kwargs.enable_thinking=false`. Llama's template ignores the unknown variable, so the prompt text is unchanged. The value is recorded in the params for completeness.
- Llama's default chat template adds a knowledge-cutoff/date header to the system turn. The template was used as shipped.
