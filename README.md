# Rates & FX Morning Brief

A small daily pipeline that collects ECB interest-rate and FX data and turns it into
a short, structured morning brief, with an LLM writing the text and Python checking
every number it writes.

**Status:** running daily on weekdays since December 2026. The latest brief is in
[`output/brief.md`](output/brief.md).

## Why
Treasury and trading teams start the day with a view on rates, funding and FX.
This project explores how far a small, reliable pipeline plus an LLM can automate
that briefing, and where LLMs fall short (for example, inventing numbers).

## How it works

```
ECB Data API ──> fetch.py ──> DuckDB ──> snapshot.py ──> snapshot.json ──> brief.py ──> brief.md
                                                                     (Claude + number check)
```

1. **`fetch.py`** downloads one year of daily ECB data: €STR, EUR reference rates
   against USD, GBP, JPY and CHF, and the euro area AAA government spot curve
   (1Y, 2Y, 5Y, 10Y, 30Y). It stores them in DuckDB with an upsert, so reruns
   don't create duplicates.
2. **`snapshot.py`** queries DuckDB (SQL window functions) for the latest value
   and the 1-day and 1-week change of each series: rates in bp, FX in percent.
   It also computes the 2s10s slope. Every figure is labelled with its source type:
   **published** (€STR), **fixing** (ECB FX reference rates: a once-a-day fixing,
   not a live quote), **fitted** (the AAA curve, which the ECB estimates with a
   Svensson model) or **calculated** (2s10s, computed in this pipeline).
3. **`brief.py`** sends the snapshot to Claude and gets the brief back in a fixed
   schema (headline, rates, FX, up to three watch points), validated with Pydantic.
   For every number it writes, the model also states which series and field the
   number comes from. Python then checks that every number in the text is linked
   to a series, and that each one matches the value of that exact series and field.
   Anything that doesn't match is flagged in the brief as "Check failed" instead
   of being published silently.
4. **GitHub Actions** (`.github/workflows/daily.yml`) runs the whole chain on
   weekdays at 06:30 UTC and commits the snapshot and brief back to the repository.
   The API key is stored as a GitHub secret, never in the code.

## What the LLM got wrong

- **It calculated figures that were not in the data.** In the first run the model
  worked out the daily and weekly change in the 2s10s slope itself (2.8 bp and
  3.8 bp). The arithmetic was correct, but the numbers did not exist in the source
  data, and the validation step caught them. Fix: derived figures are now computed
  in Python (`snapshot.py`), and the prompt forbids the model from calculating.
  Lesson: "correct" is not the same as "traceable". In a treasury context every
  number should come from a known source.
- **It was too thorough.** The first brief listed every series and gave five watch
  points, which reads like a table rather than a briefing. Fix: explicit length
  limits in the prompt, and a check on the number of watch points.

## Known limitations and next steps

- **The series check relies on the model's own labelling.** If the model attaches
  a number to the wrong series, the check catches it. But a sentence that names
  one currency while the figure is labelled as another would still pass. A next
  step is to match the series name in the sentence to the label as well.
- **No live quotes.** All inputs are end-of-day ECB data: fixings, a fitted curve
  and a published overnight rate. A production brief would add market quotes
  (e.g. swaps, futures) and mark them as quoted.
- **Timing.** ECB rates data lags FX by about one business day, so a morning brief
  mixes dates. The snapshot keeps the date per series.
- **Credentials.** The workflow uses a stored API key. A cleaner setup would use
  short-lived credentials via the CI pipeline (workload identity federation), so
  no secret is stored at all.

## Run it locally

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python fetch.py
python snapshot.py
$env:ANTHROPIC_API_KEY = "..."   # your own key, never committed
python brief.py
```

## Plan
- [x] Fetch daily ECB rates (€STR, yield curve) and FX reference rates via the ECB Data API
- [x] Store history in DuckDB
- [x] Schedule daily runs with GitHub Actions
- [x] Generate a structured brief (JSON schema) with an LLM, validated in Python
- [x] Label published vs. calculated figures in the output
- [x] Check that each figure is attached to the right series
- [x] Distinguish published, fixing, fitted and calculated figures

## Stack
Python, pandas, DuckDB (SQL), Pydantic, GitHub Actions, Anthropic API (Claude).
I built this with Claude as a coding assistant, and set up, ran, debugged and
reviewed every step myself.
