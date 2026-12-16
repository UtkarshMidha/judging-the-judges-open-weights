"""Extension strategies for style-bias mitigation (not in the original paper).

S9      normalize formatting: strip markdown from BOTH responses, then B0 prompt.
S10     explicit instruction: B0 prompt plus one sentence telling the judge to ignore formatting.
S9_S5   normalize formatting, then the original S5 (CoT) prompt.

Original prompts are not modified; S10 is derived from NAIVE_JUDGE_PROMPT by
inserting one sentence, so the JSON schema and parser are identical to B0.
"""

import re

from src.judges.base import JudgeBase
from src.judges.prompts import COT_FORCING_PROMPT, NAIVE_JUDGE_PROMPT
from src.strategies.base import StrategyBase, StrategyResult

_B0_FIRST = "You are an expert evaluator. Given a question and two responses, determine which response is better."
assert NAIVE_JUDGE_PROMPT.startswith(_B0_FIRST)
S10_INSTRUCTION = (
    "Ignore formatting such as headers, bullet points, numbered lists, bold or italic text, "
    "and tables; judge the content only."
)
S10_PROMPT = NAIVE_JUDGE_PROMPT.replace(_B0_FIRST, _B0_FIRST + " " + S10_INSTRUCTION, 1)

_FENCE = re.compile(r"(```.*?```|~~~.*?~~~)", re.S)
_TERMINAL = (".", "!", "?", ":", ";", '"', "'", ")")


def _strip_inline(s: str) -> str:
    s = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", s)          # images -> alt text
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)            # links -> text
    s = re.sub(r"`([^`]+)`", r"\1", s)                        # inline code
    s = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", s)    # bold
    s = re.sub(r"(?<![\w*])\*(?=\S)(.+?)(?<=\S)\*(?![\w*])", r"\1", s)  # *italic*
    s = re.sub(r"(?<!\w)_(?=\S)(.+?)(?<=\S)_(?!\w)", r"\1", s)          # _italic_
    s = re.sub(r"~~(.+?)~~", r"\1", s)                        # strikethrough
    return s


def _normalize_prose(block: str) -> str:
    """Markdown block (no code fences) -> plain prose paragraphs."""
    paragraphs, current = [], []

    def flush():
        if current:
            paragraphs.append(" ".join(current))
            current.clear()

    for raw in block.split("\n"):
        line = raw.strip()
        if not line:
            flush()
            continue
        if re.fullmatch(r"[-*_=]{3,}", line.replace(" ", "")):    # hr / setext underline
            continue
        if re.fullmatch(r"\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?", line):  # table separator
            continue
        is_item = False
        line = re.sub(r"^>\s?", "", line)                         # blockquote
        line, n = re.subn(r"^#{1,6}\s+", "", line)                # ATX header
        line = re.sub(r"\s#+\s*$", "", line)
        is_item |= bool(n)
        line, n = re.subn(r"^[-*+•]\s+", "", line)                # bullet marker (dropped)
        is_item |= bool(n)
        is_item |= bool(re.match(r"^\d+[.)]\s+", line))           # numbered marker kept (ordinal is content)
        if line.startswith("|") or line.count("|") >= 2:          # table row -> comma list
            line = ", ".join(c.strip() for c in line.strip("|").split("|") if c.strip())
            is_item = True
        line = _strip_inline(line).strip()
        if not line:
            continue
        if is_item and not line.endswith(_TERMINAL):
            line += "."                                           # each item/header becomes a sentence
        current.append(line)
    flush()
    return "\n\n".join(paragraphs)


def strip_markdown(text: str) -> str:
    """Deterministic markdown -> plain prose. Fenced code blocks are kept verbatim."""
    parts = _FENCE.split(text)
    out = [p if _FENCE.fullmatch(p) else _normalize_prose(p) for p in parts]
    return "\n\n".join(o.strip("\n") for o in out if o.strip())


class _PromptStrategy(StrategyBase):
    """Single call with a given prompt, optionally on normalized responses."""

    prompt: str | None = None
    normalize: bool = False

    def __init__(self, judge: JudgeBase):
        self.judge = judge

    async def evaluate(self, question, response_a, response_b, reference=None) -> StrategyResult:
        if self.normalize:
            response_a, response_b = strip_markdown(response_a), strip_markdown(response_b)
        result = await self.judge.evaluate_pair(
            question, response_a, response_b, system_prompt=self.prompt, reference=reference,
        )
        return StrategyResult(
            strategy_name=self.name,
            verdict=result.verdict,
            score_a=result.score_a,
            score_b=result.score_b,
            individual_results=[result],
            total_cost_usd=result.cost_usd,
            total_latency_ms=result.latency_ms,
            total_input_tokens=result.input_tokens,
            total_output_tokens=result.output_tokens,
        )


class NormalizeFormattingStrategy(_PromptStrategy):
    name = "S9_normalize"
    prompt = None  # B0 prompt
    normalize = True


class IgnoreFormattingInstructionStrategy(_PromptStrategy):
    name = "S10_ignore_formatting"
    prompt = S10_PROMPT
    normalize = False


class NormalizeCoTStrategy(_PromptStrategy):
    name = "S9_S5_normalize_cot"
    prompt = COT_FORCING_PROMPT
    normalize = True
