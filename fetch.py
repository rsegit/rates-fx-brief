"""Fetch ECB interest-rate and FX data and store it in a local DuckDB database.

Series:
- estr:        euro short-term rate (€STR), daily
- fx:          ECB euro reference rates for USD, GBP, JPY and CHF, daily
- yield_curve: euro area AAA government yield curve, spot rates 1Y-30Y, daily
"""

import io
import os
from datetime import date, timedelta

import duckdb
import pandas as pd
import requests

API = "https://data-api.ecb.europa.eu/service/data"
DB_PATH = "data/ecb.duckdb"
LOOKBACK_DAYS = 365

SERIES = {
    "estr": "EST/B.EU000A2X2A25.WT",
    "fx": "EXR/D.USD+GBP+JPY+CHF.EUR.SP00.A",
    "yield_curve": "YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_1Y+SR_2Y+SR_5Y+SR_10Y+SR_30Y",
}


def fetch(series: str, start: str) -> pd.DataFrame:
    """Download one ECB series (or set of series) as a tidy table."""
    response = requests.get(
        f"{API}/{series}",
        params={"format": "csvdata", "startPeriod": start},
        timeout=30,
    )
    if response.status_code == 404:  # ECB returns 404 when there is no data
        return pd.DataFrame(columns=["series_key", "date", "value"])
    response.raise_for_status()

    raw = pd.read_csv(io.StringIO(response.text))
    df = raw[["KEY", "TIME_PERIOD", "OBS_VALUE"]].rename(
        columns={"KEY": "series_key", "TIME_PERIOD": "date", "OBS_VALUE": "value"}
    )
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df.dropna(subset=["value"])


def main() -> None:
    os.makedirs("data", exist_ok=True)
    start = (date.today() - timedelta(days=LOOKBACK_DAYS)).isoformat()

    con = duckdb.connect(DB_PATH)
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS observations (
            series_key VARCHAR,
            date DATE,
            value DOUBLE,
            PRIMARY KEY (series_key, date)
        )
        """
    )

    for name, series in SERIES.items():
        df = fetch(series, start)
        con.register("new_rows", df)
        con.execute(
            "INSERT OR REPLACE INTO observations "
            "SELECT series_key, date, value FROM new_rows"
        )
        con.unregister("new_rows")
        print(f"{name}: {len(df)} rows fetched")

    summary = con.execute(
        """
        SELECT series_key, max(date) AS latest, count(*) AS n_obs
        FROM observations
        GROUP BY series_key
        ORDER BY series_key
        """
    ).df()
    print(summary.to_string(index=False))
    con.close()


if __name__ == "__main__":
    main()
