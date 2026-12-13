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
   It also computes the 2s10s slope. Every figure is labelled with its source:
   `"ECB, as published"` or `"calculated: 10Y minus 2Y"`.
3. **`brief.py`** sends the snapshot to Claude and gets the brief back in a fixed
   schema (headline, rates, FX, up to three watch points), validated with Pydantic.
   Python then extracts every number from the text and checks it against the
   snapshot. Anything that doesn't match is flagged in the brief as
   "Check failed" instead of being published silently.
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

- **The check verifies that a number exists, not that it belongs to the right series.**
  "EURUSD fell 0.29%" would pass, because 0.29 is in the snapshot (as EURCHF).
  Next step: have the model return, per figure, the series it refers to, and check
  that pairing in Python.
- **"As published" is not the same as "quoted".** The ECB AAA curve is itself a
  fitted model (Svensson), not traded quotes, and the ECB reference rates are a
  daily fixing, not a live market price. The brief labels sources, but a production
  version should distinguish quoted, fitted and derived figures explicitly.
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
- [ ] Check that each figure is attached to the right series
- [ ] Distinguish quoted, fitted and derived figures

## Stack
Python, pandas, DuckDB (SQL), Pydantic, GitHub Actions, Anthropic API (Claude).
I built this with Claude as a coding assistant, and set up, ran, debugged and
reviewed every step myself.
