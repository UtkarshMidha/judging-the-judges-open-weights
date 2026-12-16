"""Checks for the open-weight port: normalization, S10 prompt, cache, judge path."""

import asyncio
import json
from types import SimpleNamespace

from src.judges.openai_judge import _parse_judge_response
from src.judges.prompts import NAIVE_JUDGE_PROMPT, build_prompt
from src.judges.vllm_judge import VLLMJudge, cache_key
from src.strategies.style_mitigation import S10_PROMPT, strip_markdown

MD = """## Answer

The **square root** of 2 is *irrational*.

- First, assume `p/q` in lowest terms.
- Then both are even

| a | b |
|---|---|
| 1 | 2 |

```python
x = 2 ** 0.5  # **not bold**
```
See [proof](http://x.y)."""


def test_strip_markdown():
    out = strip_markdown(MD)
    for tok in ("##", "**sq", "*irr", "- First", "`p/q`", "|---|", "](http"):
        assert tok not in out, tok
    assert "The square root of 2 is irrational." in out
    assert "First, assume p/q in lowest terms. Then both are even." in out
    assert "a, b. 1, 2." in out
    assert "x = 2 ** 0.5  # **not bold**" in out          # code fence verbatim
    assert "See proof." in out
    plain = "Plain prose, already. Two sentences."
    assert strip_markdown(plain) == plain                   # idempotent on prose
    assert strip_markdown(out) == out
    assert strip_markdown("snake_case_name and 2*3*4") == "snake_case_name and 2*3*4"


def test_s10_prompt():
    assert S10_PROMPT != NAIVE_JUDGE_PROMPT
    assert S10_PROMPT.replace(" Ignore formatting such as headers, bullet points, numbered lists, "
                              "bold or italic text, and tables; judge the content only.", "") == NAIVE_JUDGE_PROMPT
    p = build_prompt(S10_PROMPT, "Q", "RA", "RB")
    assert "Question: Q" in p and '"verdict": "A" or "B" or "tie"' in p


def test_cache_key():
    m = [{"role": "user", "content": "x"}]
    k = cache_key("m", "r", m, {"temperature": 0.1, "seed": 0})
    assert k == cache_key("m", "r", m, {"seed": 0, "temperature": 0.1})
    assert k != cache_key("m", "r2", m, {"temperature": 0.1, "seed": 0})
    assert k != cache_key("m", "r", m, {"temperature": 0.1, "seed": 1})
    assert k != cache_key("m", "r", [{"role": "user", "content": "y"}], {"temperature": 0.1, "seed": 0})


def test_vllm_judge_cache_and_parser(tmp_path):
    calls = []
    content = '```json\n{"verdict": "B", "score_a": 3, "score_b": 8, "reasoning": "ok"}\n```'

    def create(**kw):
        calls.append(kw)
        msg = SimpleNamespace(content=content, reasoning_content="think")
        return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="stop")],
                               usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5))

    j = VLLMJudge("Qwen/X", "rev1", "http://127.0.0.1:1/v1", str(tmp_path), enable_thinking=True)
    j._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    r1 = asyncio.run(j.evaluate_pair("Q", "A", "B"))
    r2 = asyncio.run(j.evaluate_pair("Q", "A", "B"))
    assert len(calls) == 1                                    # second call served from cache
    assert calls[0]["extra_body"]["chat_template_kwargs"] == {"enable_thinking": True}
    assert calls[0]["messages"][1]["content"] == build_prompt(NAIVE_JUDGE_PROMPT, "Q", "A", "B")
    assert r1.verdict == r2.verdict == _parse_judge_response(content)["verdict"] == "B"
    assert r1.metadata["finish_reason"] == "stop" and not r1.metadata["parse_failed"]
    rec = json.loads(next(tmp_path.rglob("*.json")).read_text())
    assert rec["reasoning"] == "think" and rec["revision"] == "rev1"
