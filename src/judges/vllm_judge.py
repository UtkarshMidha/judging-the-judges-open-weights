"""Open-weight judge served by vLLM's OpenAI-compatible server.

Reuses OpenAIJudge's message layout and `_parse_judge_response` unchanged, so
prompts and parsing match the original GPT-4o path. Adds:
  - `base_url` (local vLLM), explicit sampling params, `enable_thinking`;
  - a disk cache keyed by sha256(model, revision, messages, params);
  - the raw response (content, reasoning, finish_reason, usage) on every result.
"""

import asyncio
import hashlib
import json
import os
import time
from pathlib import Path

from openai import OpenAI

from src.judges.base import JudgeBase, JudgeResult
from src.judges.openai_judge import OpenAIJudge, _parse_judge_response
from src.judges.prompts import NAIVE_JUDGE_PROMPT, build_prompt

# Same system message as OpenAIJudge._call_model (kept verbatim for comparability).
SYSTEM_MESSAGE = (
    "You are an expert evaluator. Always respond with valid JSON only. "
    "No markdown fences, no extra text."
)


def cache_key(model: str, revision: str, messages: list[dict], params: dict) -> str:
    blob = json.dumps(
        {"model": model, "revision": revision, "messages": messages, "params": params},
        sort_keys=True, ensure_ascii=False,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class VLLMJudge(OpenAIJudge):
    """OpenAIJudge pointed at a local vLLM server; evaluate_pair/parsing inherited."""

    def __init__(
        self,
        model_id: str,
        revision: str,
        base_url: str,
        cache_dir: str,
        enable_thinking: bool = False,
        temperature: float = 0.1,
        top_p: float = 1.0,
        top_k: int = -1,
        min_p: float = 0.0,
        presence_penalty: float = 0.0,
        seed: int = 0,
        max_output_tokens: int = 8192,
        timeout: float = 3600.0,
    ):
        # Skip OpenAIJudge.__init__ (it builds a client for api.openai.com).
        JudgeBase.__init__(
            self, model_id=model_id, temperature=temperature,
            max_output_tokens=max_output_tokens,
        )
        self.revision = revision
        self.enable_thinking = enable_thinking
        self.top_p, self.top_k, self.min_p = top_p, top_k, min_p
        self.presence_penalty = presence_penalty
        self.seed = seed
        self.cache_dir = Path(cache_dir)
        self._client = OpenAI(base_url=base_url, api_key="EMPTY", timeout=timeout, max_retries=3)

    def params(self) -> dict:
        # Every sampling param is sent explicitly, so server defaults never leak in.
        return {
            "temperature": self.temperature,
            "top_p": self.top_p,
            "top_k": self.top_k,
            "min_p": self.min_p,
            "presence_penalty": self.presence_penalty,
            "seed": self.seed,
            "max_tokens": self.max_output_tokens,
            "enable_thinking": self.enable_thinking,
        }

    def _call_model(self, prompt: str) -> tuple[str, int, int]:
        rec = self._call_record(prompt)
        return rec["content"], rec["prompt_tokens"], rec["completion_tokens"]

    def _call_record(self, prompt: str) -> dict:
        messages = [
            {"role": "system", "content": SYSTEM_MESSAGE},
            {"role": "user", "content": prompt},
        ]
        params = self.params()  # read once: S2 mutates self.temperature concurrently
        key = cache_key(self.model_id, self.revision, messages, params)
        path = self.cache_dir / key[:2] / f"{key}.json"
        if path.exists():
            rec = json.loads(path.read_text(encoding="utf-8"))
        else:
            t0 = time.time()
            resp = self._client.chat.completions.create(
                model=self.model_id,
                messages=messages,
                temperature=params["temperature"],
                top_p=params["top_p"],
                presence_penalty=params["presence_penalty"],
                seed=params["seed"],
                max_tokens=params["max_tokens"],
                extra_body={
                    "top_k": params["top_k"],
                    "min_p": params["min_p"],
                    "chat_template_kwargs": {"enable_thinking": params["enable_thinking"]},
                },
            )
            msg = resp.choices[0].message
            rec = {
                "key": key,
                "model": self.model_id,
                "revision": self.revision,
                "params": params,
                "messages": messages,
                "content": msg.content or "",
                "reasoning": getattr(msg, "reasoning_content", None) or getattr(msg, "reasoning", None),
                "finish_reason": resp.choices[0].finish_reason,
                "prompt_tokens": resp.usage.prompt_tokens,
                "completion_tokens": resp.usage.completion_tokens,
                "latency_s": time.time() - t0,
                "created": t0,
            }
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".tmp{os.getpid()}_{id(rec)}")
            tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)  # atomic: a killed job never leaves a half-written entry
        return rec

    async def evaluate_pair(
        self,
        question: str,
        response_a: str,
        response_b: str,
        system_prompt: str | None = None,
        rubric: str | None = None,
        reference: str | None = None,
    ) -> JudgeResult:
        # Same prompt construction and parser as OpenAIJudge.evaluate_pair.
        template = system_prompt or NAIVE_JUDGE_PROMPT
        prompt = build_prompt(template, question, response_a, response_b, reference)
        rec = await asyncio.to_thread(self._call_record, prompt)
        parsed = _parse_judge_response(rec["content"])
        return JudgeResult(
            verdict=parsed["verdict"],
            score_a=parsed["score_a"],
            score_b=parsed["score_b"],
            reasoning=parsed["reasoning"] if isinstance(parsed["reasoning"], str) else json.dumps(parsed["reasoning"]),
            input_tokens=rec["prompt_tokens"],
            output_tokens=rec["completion_tokens"],
            latency_ms=rec.get("latency_s", 0.0) * 1000,
            model_id=self.model_id,
            raw_response=rec["content"],
            metadata={
                "cache_key": rec["key"],
                "finish_reason": rec["finish_reason"],
                "parse_failed": parsed["reasoning"].startswith("Failed to parse response")
                if isinstance(parsed["reasoning"], str) else False,
                "reasoning_chars": len(rec["reasoning"] or ""),
            },
        )
