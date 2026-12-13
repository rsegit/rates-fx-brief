"""Turn output/snapshot.json into a short morning brief with Claude.

The model returns the brief in a fixed structure (JSON schema). For every
number it writes, it also states which series and which field the number
comes from. Python then checks that:
  1. every number in the text is listed in those figures, and
  2. each listed figure matches the value of that exact series and field.
So a made-up number, or a real number attached to the wrong series, is caught
and flagged instead of published.
"""

import json
import re
import sys
from typing import Literal

import anthropic
from pydantic import BaseModel

SNAPSHOT_PATH = "output/snapshot.json"
BRIEF_JSON_PATH = "output/brief.json"
BRIEF_MD_PATH = "output/brief.md"
MODEL = "claude-opus-5-5"

SYSTEM_PROMPT = """You write a short morning brief on euro rates and FX for a treasury team.
Use only the figures in the snapshot you are given. Do not add market context,
news or causes that are not in the data, and do not guess why something moved.

Length and focus:
- This is a brief, not a table. Do not list every series.
- headline: one sentence.
- rates: at most 3 sentences. Mention only the moves that matter most.
- fx: at most 2 sentences.
- watch: at most 3 points.
- Do not calculate new figures yourself. Every number you write must appear
  in the snapshot (rounding to fewer decimals is fine).

Style:
- Plain, factual sentences. No hype.
- Rates and curve changes in basis points (bp), FX changes in percent.
- Write tenors as 1Y, 2Y, 5Y, 10Y, 30Y and the slope as 2s10s.
- Do not write dates in the text.
- Round levels as they appear in the snapshot or to fewer decimals, never more.
- Be precise about sources, once each: FX levels are ECB reference rates (a daily
  fixing, not live quotes), AAA yields come from a curve the ECB fits with a model,
  and 2s10s is calculated in this pipeline.

Figures:
- In "figures", list every number you wrote in the text: the number exactly as
  written (without % or bp), the series it belongs to, and the field
  (value, change_1d or change_1w). For 2s10s use series EUR_AAA_2s10s_bp.
"""


SeriesName = Literal[
    "ESTR", "EURUSD", "EURGBP", "EURJPY", "EURCHF",
    "EUR_AAA_1Y", "EUR_AAA_2Y", "EUR_AAA_5Y", "EUR_AAA_10Y", "EUR_AAA_30Y",
    "EUR_AAA_2s10s_bp",
]


class Figure(BaseModel):
    written: str  # the number exactly as it appears in the text, e.g. "3.20"
    series: SeriesName
    field: Literal["value", "change_1d", "change_1w"]


class Brief(BaseModel):
    headline: str  # one sentence: the main thing to know today
    rates: str  # at most 3 sentences on EUR STR and the AAA curve
    fx: str  # at most 2 sentences on EUR against USD, GBP, JPY, CHF
    watch: list[str]  # up to 3 short points worth keeping an eye on
    figures: list[Figure]  # every number used in the text, with its source


def lookup(snapshot: dict, series: str, field: str) -> float | None:
    """The value of one field of one series in the snapshot, if it exists."""
    entry = snapshot["series"].get(series) or snapshot["derived"].get(series)
    if entry is None or entry.get(field) is None:
        return None
    return float(entry[field])


def numbers_in_text(text: str) -> list[str]:
    """Numbers in the text, ignoring tenors (10Y) and the 2s10s label."""
    text = re.sub(r"\b\d+s\d+s\b", " ", text)  # 2s10s
    text = re.sub(r"\b\d+\s?[YyMm]\b", " ", text)  # 10Y, 3M
    return re.findall(r"\d+(?:[.,]\d+)?", text)


def matches(written: str, actual: float) -> bool:
    """True if the written number equals the actual value after rounding.

    Signs are ignored, because the text says "fell 0.32%" for a change of -0.32.
    """
    value = float(written.replace(",", "."))
    decimals = len(written.split(".")[1]) if "." in written else 0
    tolerance = 0.5 * 10**-decimals + 1e-9
    return abs(value - abs(actual)) <= tolerance


def validate(brief: Brief, snapshot: dict) -> list[str]:
    """Return a list of problems; an empty list means the brief passed."""
    problems = []

    # 1. Every listed figure must match its own series and field.
    for f in brief.figures:
        actual = lookup(snapshot, f.series, f.field)
        if actual is None:
            problems.append(f"{f.written}: {f.series}.{f.field} is not in the data")
        elif not matches(f.written, actual):
            problems.append(f"{f.written}: {f.series}.{f.field} is {actual}")

    # 2. Every number in the text must be listed as a figure.
    listed = {f.written for f in brief.figures}
    text = " ".join([brief.headline, brief.rates, brief.fx, *brief.watch])
    for n in numbers_in_text(text):
        if n not in listed:
            problems.append(f"{n}: in the text but not linked to a series")

    if len(brief.watch) > 3:
        problems.append(f"{len(brief.watch)} watch points (max 3)")
    return problems


def to_markdown(brief: Brief, snapshot: dict, problems: list[str]) -> str:
    lines = ["# Rates & FX morning brief", "", f"**{brief.headline}**", ""]
    lines += ["## Rates", brief.rates, "", "## FX", brief.fx, ""]
    if brief.watch:
        lines += ["## Watch"] + [f"- {w}" for w in brief.watch] + [""]
    if problems:
        lines += [
            "> **Check failed:** " + "; ".join(problems),
            "",
        ]
    lines += [
        f"_Generated {snapshot['generated_at']} by {MODEL} from ECB data. "
        "Every number was checked against the source data._"
        if not problems
        else f"_Generated {snapshot['generated_at']} by {MODEL} from ECB data._",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    with open(SNAPSHOT_PATH, encoding="utf-8") as f:
        snapshot = json.load(f)

    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    response = client.beta.messages.parse(
        model=MODEL,
        max_tokens=16000,
        system=SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": "Snapshot:\n" + json.dumps(snapshot, indent=2),
            }
        ],
        output_format=Brief,
        output_config={"effort": "medium"},
        # If the model declines, the API retries on a suitable fallback model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )

    if response.stop_reason == "refusal" or response.parsed_output is None:
        print(f"No brief: stop_reason={response.stop_reason}", file=sys.stderr)
        return 1

    brief = response.parsed_output
    problems = validate(brief, snapshot)

    result = {
        "brief": brief.model_dump(),
        "model": response.model,
        "snapshot_generated_at": snapshot["generated_at"],
        "check": {"passed": not problems, "problems": problems},
    }
    with open(BRIEF_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    with open(BRIEF_MD_PATH, "w", encoding="utf-8") as f:
        f.write(to_markdown(brief, snapshot, problems))

    print(to_markdown(brief, snapshot, problems))
    if problems:
        print(f"Check failed: {problems}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
