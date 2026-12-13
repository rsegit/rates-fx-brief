"""Turn the ECB data in DuckDB into a small daily snapshot (JSON).

The snapshot holds, per series, the latest value and the change versus the
previous observation and versus one week earlier. It also adds the 2s10s
slope of the yield curve. This file is the input for the morning brief.
"""

import json
import os
from datetime import datetime, timezone

import duckdb

DB_PATH = "data/ecb.duckdb"
OUT_PATH = "output/snapshot.json"

# Readable names for the ECB series keys, and the unit of each series.
NAMES = {
    "EST.B.EU000A2X2A25.WT": ("ESTR", "rate"),
    "EXR.D.USD.EUR.SP00.A": ("EURUSD", "fx"),
    "EXR.D.GBP.EUR.SP00.A": ("EURGBP", "fx"),
    "EXR.D.JPY.EUR.SP00.A": ("EURJPY", "fx"),
    "EXR.D.CHF.EUR.SP00.A": ("EURCHF", "fx"),
    "YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_1Y": ("EUR_AAA_1Y", "rate"),
    "YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_2Y": ("EUR_AAA_2Y", "rate"),
    "YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_5Y": ("EUR_AAA_5Y", "rate"),
    "YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y": ("EUR_AAA_10Y", "rate"),
    "YC.B.U2.EUR.4F.G_N_A.SV_C_YM.SR_30Y": ("EUR_AAA_30Y", "rate"),
}


def change(latest: float, earlier: float | None, unit: str) -> float | None:
    """Rates change in basis points, FX in percent."""
    if earlier is None:
        return None
    if unit == "rate":
        return round((latest - earlier) * 100, 1)
    return round((latest / earlier - 1) * 100, 2)


def main() -> None:
    con = duckdb.connect(DB_PATH, read_only=True)

    # For every series: the last observation, the one before it,
    # and the last observation at least 7 days before the latest date.
    rows = con.execute(
        """
        WITH ranked AS (
            SELECT series_key, date, value,
                   row_number() OVER (PARTITION BY series_key ORDER BY date DESC) AS rn,
                   max(date) OVER (PARTITION BY series_key) AS latest_date
            FROM observations
        )
        SELECT
            series_key,
            max(date)  FILTER (WHERE rn = 1) AS latest_date,
            max(value) FILTER (WHERE rn = 1) AS latest,
            max(value) FILTER (WHERE rn = 2) AS previous,
            arg_max(value, date) FILTER (WHERE date <= latest_date - INTERVAL 7 DAY) AS week_ago
        FROM ranked
        GROUP BY series_key
        ORDER BY series_key
        """
    ).fetchall()
    con.close()

    series = {}
    for key, latest_date, latest, previous, week_ago in rows:
        if key not in NAMES:
            continue
        name, unit = NAMES[key]
        series[name] = {
            "date": latest_date.isoformat(),
            "value": round(latest, 4),
            "unit": "percent" if unit == "rate" else "foreign currency per EUR",
            "change_1d": change(latest, previous, unit),
            "change_1w": change(latest, week_ago, unit),
            "change_unit": "bp" if unit == "rate" else "percent",
            "source": "ECB, as published",
        }

    # Derived figure: slope of the curve. Marked as calculated, not quoted.
    derived = {}
    if "EUR_AAA_2Y" in series and "EUR_AAA_10Y" in series:
        ten, two = series["EUR_AAA_10Y"], series["EUR_AAA_2Y"]

        def slope_change(field: str) -> float | None:
            if ten[field] is None or two[field] is None:
                return None
            return round(ten[field] - two[field], 1)

        derived["EUR_AAA_2s10s_bp"] = {
            "value": round((ten["value"] - two["value"]) * 100, 1),
            "change_1d": slope_change("change_1d"),
            "change_1w": slope_change("change_1w"),
            "change_unit": "bp",
            "source": "calculated: 10Y minus 2Y",
        }

    snapshot = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "series": series,
        "derived": derived,
    }

    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2)
    print(json.dumps(snapshot, indent=2))


if __name__ == "__main__":
    main()
