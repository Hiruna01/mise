"""Tests for the sales rules in data/aggregate_sales.py and data/clean_sales.py.

For each test: PREDICT the result, run it, then break the function on purpose
and watch the test fail.
"""

import pandas as pd
import pytest

import aggregate_sales as agg
import clean_sales as cs


def daily(rows):
    """rows: (date, store_nbr, family, sales, onpromotion)."""
    df = pd.DataFrame(rows, columns=["date", "store_nbr", "family", "sales", "onpromotion"])
    df["date"] = pd.to_datetime(df["date"])
    return df


# --------------------------------------------------------------------------
# S3 Monday-start weeks
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "date, week_start",
    [
        ("2013-01-01", "2012-12-31"),  # Tuesday
        ("2013-01-06", "2012-12-31"),  # Sunday belongs to the week that started Monday
        ("2013-01-07", "2013-01-07"),  # Monday starts its own week
    ],
)
def test_add_week_start(date, week_start):
    out = agg.add_week_start(daily([(date, 1, "A", 1, 0)]))
    assert out.loc[0, "week_start"] == pd.Timestamp(week_start)


def test_drop_partial_edge_weeks_keeps_only_full_weeks():
    # Tue 2013-01-01 to Tue 2013-01-29: weeks starting Dec 31 and Jan 28 are partial.
    dates = pd.date_range("2013-01-01", "2013-01-29")
    df = agg.add_week_start(daily([(d, 1, "A", 1, 0) for d in dates]))
    out = agg.drop_partial_edge_weeks(df)
    assert out["week_start"].min() == pd.Timestamp("2013-01-07")
    assert out["week_start"].max() == pd.Timestamp("2013-01-21")


# --------------------------------------------------------------------------
# S1 pre-opening zeros
# --------------------------------------------------------------------------
def test_drop_pre_opening_uses_the_store_first_sale_day():
    rows = [
        # store 2 sells nothing on Jan 1 and 2, opens Jan 3
        ("2013-01-01", 2, "A", 0, 0), ("2013-01-01", 2, "B", 0, 0),
        ("2013-01-02", 2, "A", 0, 0), ("2013-01-02", 2, "B", 0, 0),
        # on opening day family A sells, family B has 0: that zero is real
        ("2013-01-03", 2, "A", 5, 0), ("2013-01-03", 2, "B", 0, 0),
        # store 1 is open all along
        ("2013-01-01", 1, "A", 3, 0),
    ]
    out = agg.drop_pre_opening(daily(rows))
    kept = out[out["store_nbr"] == 2]
    assert set(kept["date"]) == {pd.Timestamp("2013-01-03")}
    assert len(kept) == 2  # both families kept on the opening day
    assert (out["store_nbr"] == 1).sum() == 1


# --------------------------------------------------------------------------
# Aggregation
# --------------------------------------------------------------------------
def test_aggregate_weekly_sums_and_keeps_the_total():
    dates = pd.date_range("2013-01-07", "2013-01-20")  # two full weeks
    df = agg.add_week_start(daily([(d, 1, "A", 2.5, 1) for d in dates]))
    weekly = agg.aggregate_weekly(df)
    assert len(weekly) == 2
    assert (weekly["sales"] == 17.5).all()  # 7 days x 2.5
    assert (weekly["onpromotion"] == 7).all()
    assert weekly["sales"].sum() == df["sales"].sum()


# --------------------------------------------------------------------------
# Partial opening weeks (your open decision)
# --------------------------------------------------------------------------
def test_partial_opening_weeks_flags_non_monday_openings():
    rows = [
        ("2013-01-10", 1, "A", 5, 0),  # Thursday: week of Jan 7 is partial
        ("2013-01-14", 2, "A", 5, 0),  # Monday: full week
    ]
    out = cs.partial_opening_weeks(daily(rows))
    assert out.to_dict("records") == [
        {"store_nbr": 1, "week_start": pd.Timestamp("2013-01-07")}
    ]


def test_drop_pairs_removes_only_the_listed_store_weeks():
    weekly = pd.DataFrame(
        {
            "store_nbr": [1, 1, 2],
            "week_start": pd.to_datetime(["2013-01-07", "2013-01-14", "2013-01-07"]),
            "sales": [1.0, 2.0, 3.0],
        }
    )
    pairs = pd.DataFrame({"store_nbr": [1], "week_start": pd.to_datetime(["2013-01-07"])})
    out = cs.drop_pairs(weekly, pairs)
    assert sorted(out["sales"]) == [2.0, 3.0]


# --------------------------------------------------------------------------
# validate(): fail before anything is written
# --------------------------------------------------------------------------
def good_weekly():
    return pd.DataFrame(
        {
            "store_nbr": [1, 1],
            "family": ["A", "A"],
            "week_start": pd.to_datetime(["2013-01-07", "2013-01-14"]),
            "sales": [10.0, 20.0],
            "onpromotion": [0, 1],
        }
    )


def test_validate_accepts_good_data():
    cs.validate(good_weekly(), daily_total=30.0)


def test_validate_rejects_duplicate_keys():
    bad = pd.concat([good_weekly(), good_weekly()], ignore_index=True)
    with pytest.raises(AssertionError):
        cs.validate(bad, daily_total=60.0)


def test_validate_rejects_non_monday_week_start():
    bad = good_weekly()
    bad.loc[0, "week_start"] = pd.Timestamp("2013-01-08")  # a Tuesday
    with pytest.raises(AssertionError):
        cs.validate(bad, daily_total=30.0)


def test_validate_rejects_total_mismatch():
    with pytest.raises(AssertionError):
        cs.validate(good_weekly(), daily_total=31.0)


def test_validate_rejects_negative_sales():
    bad = good_weekly()
    bad.loc[0, "sales"] = -1.0
    with pytest.raises(AssertionError):
        cs.validate(bad, daily_total=19.0)
