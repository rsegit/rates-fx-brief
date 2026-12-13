# Rates & FX Morning Brief

A daily pipeline that collects ECB interest-rate and FX data and turns it into a
structured morning brief, with an LLM layer for the narrative.

**Status:** in progress (started December 2026)

## Why
Treasury and trading teams start the day with a view on rates, funding and FX.
This project explores how far a small, reliable pipeline plus an LLM can automate
that briefing, and where LLMs fall short (for example, inventing numbers).

## Plan
- [x] Fetch daily ECB rates (€STR, yield curve) and FX reference rates via the ECB Data API
- [x] Store history in DuckDB
- [x] Schedule daily runs with GitHub Actions
- [ ] Generate a structured brief (JSON schema) with an LLM, validated in Python
- [ ] Flag quoted vs. interpolated figures in the output

## What the LLM got wrong
First run: the model derived 2s10s changes itself. The arithmetic was right, but the figures were not in the source data. The validation step caught it. Fix: compute derived figures in Python and forbid the model from calculating.

## Stack
Python, pandas, DuckDB, GitHub Actions, LLM API
