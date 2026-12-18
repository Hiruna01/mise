"""Clean train.csv into sales_weekly and load it with COPY.

Reuses the steps from aggregate_sales.py (S1 pre-opening, S3 Monday weeks and
edge weeks). Dry run is the default: nothing is written unless you pass --load.

Usage:
    uv run python data/clean_sales.py            # counts and checks only
    uv run python data/clean_sales.py --load     # truncate sales_weekly and reload

Needs DATABASE_URL in .env. Never print the URL.

S2 (25 Dec missing) needs no step here: a missing day adds 0 to a weekly sum,
exactly like a filled zero. It would matter for daily lags, not for this table.
"""

import argparse
import math
import os

import pandas as pd
import psycopg
from dotenv import load_dotenv

import aggregate_sales as agg  # data/ is on sys.path when you run this file

# DECISION (yours): a store that opens mid-week has one partial first week after
# S1, so its sum is low. False = keep it (and print how many). True = drop it.
DROP_PARTIAL_OPENING_WEEK = False

SALES_COLS = ["store_nbr", "family", "week_start", "sales", "onpromotion"]


def partial_opening_weeks(df: pd.DataFrame) -> pd.DataFrame:
    """(store_nbr, week_start) pairs where the store's first sale day is not a
    Monday, so its first kept week has fewer than 7 selling days. Call this on
    the DAILY data, before S1 removes the information."""
    store_day = df.groupby(["store_nbr", "date"])["sales"].sum().reset_index()
    first_sale = store_day[store_day["sales"] > 0].groupby("store_nbr")["date"].min()
    partial = first_sale[first_sale.dt.day_of_week != 0]
    week_start = partial - pd.to_timedelta(partial.dt.day_of_week, unit="D")
    return pd.DataFrame({"store_nbr": partial.index, "week_start": week_start.values})


def drop_pairs(weekly: pd.DataFrame, pairs: pd.DataFrame) -> pd.DataFrame:
    merged = weekly.merge(pairs, on=["store_nbr", "week_start"], how="left", indicator=True)
    return merged[merged["_merge"] == "left_only"].drop(columns="_merge")


def validate(weekly: pd.DataFrame, daily_total: float) -> None:
    """Fail loudly before anything is written. These mirror the table's checks."""
    assert agg.GROUP_KEYS == ["week_start", "store_nbr", "family"], (
        "sales_weekly is store x family x week; set GROUP_KEYS in aggregate_sales.py"
    )
    assert not weekly.duplicated(["store_nbr", "family", "week_start"]).any(), "duplicate keys"
    assert (weekly["week_start"].dt.day_of_week == 0).all(), "week_start must be a Monday"
    assert weekly["store_nbr"].between(1, 54).all(), "store_nbr out of range"
    assert (weekly["sales"] >= 0).all(), "negative sales"
    assert (weekly["onpromotion"] >= 0).all(), "negative promotions"
    # Weekly totals must equal the daily total (before any partial-week drop).
    assert math.isclose(weekly["sales"].sum(), daily_total, rel_tol=1e-9), (
        "weekly total differs from daily total"
    )


def copy_df(cur, table: str, df: pd.DataFrame, cols: list[str]) -> None:
    """Bulk-load with COPY. Table and column names are constants, not user input."""
    data = df[cols].astype(object).where(df[cols].notna(), None)
    with cur.copy(f"COPY {table} ({', '.join(cols)}) FROM STDIN") as copy:
        for row in data.itertuples(index=False, name=None):
            copy.write_row(row)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--load", action="store_true", help="write to the database")
    parser.add_argument("--train", default=str(agg.TRAIN), help="path to train.csv")
    args = parser.parse_args()

    agg.TRAIN = type(agg.TRAIN)(args.train)

    # PREDICT before running: the same counts you got from aggregate_sales.py.
    df = agg.step("daily rows", agg.load_train())
    opening = partial_opening_weeks(df)

    df = agg.step("S1 drop pre-opening", agg.drop_pre_opening(df))
    df = agg.step("S3 add week_start", agg.add_week_start(df))
    df = agg.step("S3 drop edge weeks", agg.drop_partial_edge_weeks(df))
    daily_total = float(df["sales"].sum())
    weekly = agg.step("weekly rows", agg.aggregate_weekly(df))

    validate(weekly, daily_total)

    # Opening weeks inside the kept range. Stores whose first sale falls in the
    # dropped first week of the data do not count: that week is gone anyway.
    kept_weeks = weekly[["store_nbr", "week_start"]].drop_duplicates()
    n_partial = len(kept_weeks.merge(opening, on=["store_nbr", "week_start"]))
    print(f"partial opening store-weeks kept: {n_partial}")

    if DROP_PARTIAL_OPENING_WEEK:
        weekly = agg.step("drop partial opening", drop_pairs(weekly, opening))

    weekly["store_nbr"] = weekly["store_nbr"].astype(int)
    weekly["onpromotion"] = weekly["onpromotion"].astype(int)
    weekly["week_start"] = weekly["week_start"].dt.date  # Postgres date column

    if not args.load:
        print("dry run: nothing written (use --load)")
        return

    load_dotenv()
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn, conn.cursor() as cur:
        cur.execute("TRUNCATE sales_weekly")
        copy_df(cur, "sales_weekly", weekly, SALES_COLS)
        # Commits here, or rolls back if COPY failed.
    print(f"loaded {len(weekly)} rows into sales_weekly")


if __name__ == "__main__":
    main()
