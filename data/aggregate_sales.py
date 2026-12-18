"""Aggregate Store Sales from daily to weekly (Day 3, step 2). No database needed.

Usage:
    uv run python data/aggregate_sales.py

Reads data/store-sales-time-series-forecasting/train.csv (never committed).
Prints a row count after every step. Predict each one before you run.
"""

from pathlib import Path

import pandas as pd

TRAIN = Path("data/store-sales-time-series-forecasting/train.csv")

# DECISION 1 (yours): the grain of sales_weekly.
#   ["week_start", "store_nbr", "family"]  -> store x family x week
#   ["week_start", "family"]               -> family x week
GROUP_KEYS = ["week_start", "store_nbr", "family"]


def load_train() -> pd.DataFrame:
    return pd.read_csv(
        TRAIN,
        usecols=["date", "store_nbr", "family", "sales", "onpromotion"],
        parse_dates=["date"],
    )


def drop_pre_opening(df: pd.DataFrame) -> pd.DataFrame:
    """S1: drop rows before each store's first sale date.

    First sale date = first day the STORE had any sales (summed over families).
    Why per store and not per store+family? Think about a family that sells
    nothing for months in an open store: is that a real zero?
    """
    store_day = df.groupby(["store_nbr", "date"])["sales"].sum().reset_index()
    first_sale = (
        store_day[store_day["sales"] > 0].groupby("store_nbr")["date"].min()
    ).rename("first_sale")
    df = df.join(first_sale, on="store_nbr")
    return df[df["date"] >= df["first_sale"]].drop(columns="first_sale")


def add_week_start(df: pd.DataFrame) -> pd.DataFrame:
    """S3: Monday-start weeks. W-SUN means weeks end on Sunday."""
    df = df.copy()
    df["week_start"] = df["date"].dt.to_period("W-SUN").dt.start_time
    return df


def drop_partial_edge_weeks(df: pd.DataFrame) -> pd.DataFrame:
    """S3: data starts on a Tuesday and ends on a Tuesday, so the first and
    last weeks have fewer than 7 days. Drop them.

    PREDICT: what are the first and last week_start values that remain?
    """
    first_full = df["week_start"].min() + pd.Timedelta(days=7)
    last_full = df["week_start"].max() - pd.Timedelta(days=7)
    return df[(df["week_start"] >= first_full) & (df["week_start"] <= last_full)]


def aggregate_weekly(df: pd.DataFrame) -> pd.DataFrame:
    return (
        df.groupby(GROUP_KEYS, as_index=False)
        .agg(sales=("sales", "sum"), onpromotion=("onpromotion", "sum"))
    )


def step(label: str, df: pd.DataFrame) -> pd.DataFrame:
    print(f"{label:<28} {len(df):>9} rows")
    return df


def main() -> None:
    # PREDICT before running: stores x families x full weeks, minus S1 removals.
    # Work the number of full Monday-start weeks out by hand from the dates.
    df = step("daily rows", load_train())  # doc says 3,000,888
    df = step("S1 drop pre-opening", drop_pre_opening(df))
    df = step("S3 add week_start", add_week_start(df))
    df = step("S3 drop edge weeks", drop_partial_edge_weeks(df))
    weekly = step("weekly rows", aggregate_weekly(df))

    # CHECKS (write your own prediction for each):
    print("weeks:", weekly["week_start"].nunique())
    print("min/max week_start:", weekly["week_start"].min(), weekly["week_start"].max())
    print("duplicate keys:", weekly.duplicated(GROUP_KEYS).sum())  # must be 0
    print("sales total (daily after S1/S3):", round(df["sales"].sum(), 1))
    print("sales total (weekly):", round(weekly["sales"].sum(), 1))  # must match
    print("max weekly sales:", weekly["sales"].max())

    # QUESTIONS for you, answer in data_problems.md:
    # 1. S2 (25 Dec missing): does reindexing change any WEEKLY sum? Why or why not?
    # 2. A store that opened mid-week has a partial first week after S1. Keep it,
    #    drop it, or flag it? Count how many store-weeks this affects.
    # 3. Is the memory use of this file OK on your laptop? Check weekly.memory_usage().


if __name__ == "__main__":
    main()