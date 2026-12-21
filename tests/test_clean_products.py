"""Tests for the product cleaning rules in data/clean_products.py.

Workflow for each test: read the docstring, PREDICT the result, run, then break
the function on purpose and watch the test fail. A test you have never seen
fail proves nothing.
"""

import pandas as pd
import pytest

import clean_products as cp


def make_df(rows: list[dict]) -> pd.DataFrame:
    """Build a raw-shaped frame. Each row overrides the defaults below."""
    base = {
        "code": "1",
        "category_tag": "beverages",
        "name": "Name",
        "brands": "Brand",
        "categories_tags": [],
        "allergens_tags": [],
        "ingredients_text": "water",
        "lang": "en",
    }
    return pd.DataFrame([{**base, **r} for r in rows])


# --------------------------------------------------------------------------
# O13 names
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "raw, expected",
    [
        ("A\tB  c", "A B c"),  # tab and double space become one space
        ("  x  ", "x"),
        ("", None),
        ("   ", None),
        (None, None),
        (float("nan"), None),  # pandas gives NaN for missing text
    ],
)
def test_collapse_whitespace(raw, expected):
    assert cp.collapse_whitespace(raw) == expected


def test_clean_names_keeps_case_and_adds_display_name():
    df = cp.clean_names(make_df([{"name": "pure protein\tBAR"}]))
    assert df.loc[0, "name"] == "pure protein BAR"
    assert df.loc[0, "display_name"] == "Pure Protein Bar"


# --------------------------------------------------------------------------
# O14 brands
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Aldi, Baker's Corner", "Aldi"),
        ("Willowdale Enterprises, Inc.", "Willowdale Enterprises, Inc."),  # suffix stays
        ("Imagine, The Hain Celestial Group  Inc.", "Imagine"),
        ("Foo, LLC, Bar", "Foo, LLC"),
        ("Eggland's Best", "Eggland's Best"),
        (None, None),
        ("  ", None),
    ],
)
def test_first_brand(raw, expected):
    assert cp.first_brand(raw) == expected


def test_brand_key_merges_spelling_variants():
    keys = {cp.brand_key(b) for b in ["Egglands best", "Egg-Land's Best", "Eggland's Best"]}
    assert keys == {"egglandsbest"}


def test_brand_key_does_not_merge_and_with_ampersand():
    # The doc says: don't try to merge "and" vs "&".
    assert cp.brand_key("Pete and Gerry") != cp.brand_key("Pete & Gerry's")


def test_brand_key_of_missing_is_empty_string():
    assert cp.brand_key(None) == ""


# --------------------------------------------------------------------------
# O5 language
# --------------------------------------------------------------------------
def test_keep_english_drops_other_languages_and_missing():
    df = make_df(
        [
            {"code": "1", "lang": "en"},
            {"code": "2", "lang": "fr"},
            {"code": "3", "lang": None},
        ]
    )
    assert list(cp.keep_english(df)["code"]) == ["1"]


# --------------------------------------------------------------------------
# O15 poultry, O12 alcohol
# --------------------------------------------------------------------------
def test_relabel_poultry_changes_only_tagged_meats():
    df = make_df(
        [
            {"code": "1", "category_tag": "meats", "categories_tags": ["en:poultries"]},
            {"code": "2", "category_tag": "meats", "categories_tags": []},
            {"code": "3", "category_tag": "meals", "categories_tags": ["en:poultries"]},
        ]
    )
    out = cp.relabel_poultry(df).set_index("code")["category_tag"].to_dict()
    # PREDICT: what happens to code 3? The script only relabels 'meats'.
    assert out == {"1": "poultry", "2": "meats", "3": "meals"}


def test_filter_alcohol_keeps_specific_tags_only():
    df = make_df(
        [
            {"code": "1", "category_tag": "alcoholic-beverages", "categories_tags": ["en:beers"]},
            {"code": "2", "category_tag": "alcoholic-beverages", "categories_tags": ["en:vodka"]},
            {"code": "3", "category_tag": "alcoholic-beverages", "categories_tags": ["en:ciders"]},
            {"code": "4", "category_tag": "alcoholic-beverages", "categories_tags": []},
            {"code": "5", "category_tag": "beverages", "categories_tags": []},
        ]
    )
    # Cider is left out on purpose (O12). Other families are never filtered.
    assert sorted(cp.filter_alcohol(df)["code"]) == ["1", "2", "5"]


# --------------------------------------------------------------------------
# O3 duplicates
# --------------------------------------------------------------------------
def _prepared(rows):
    return cp.clean_brands(cp.clean_names(make_df(rows)))


def test_dedupe_removes_true_duplicates_only():
    df = _prepared(
        [
            {"code": "1", "name": "Egg Noodles", "brands": "Acme",
             "ingredients_text": "Egg, flour", "allergens_tags": ["en:eggs"]},
            # same product, ingredients differ only in punctuation and case
            {"code": "2", "name": "egg noodles", "brands": "ACME",
             "ingredients_text": "egg flour", "allergens_tags": ["en:eggs"]},
            # different brand: keep
            {"code": "3", "name": "Egg Noodles", "brands": "Other",
             "ingredients_text": "Egg, flour", "allergens_tags": ["en:eggs"]},
            # different allergens: keep
            {"code": "4", "name": "Egg Noodles", "brands": "Acme",
             "ingredients_text": "Egg, flour", "allergens_tags": ["en:milk"]},
        ]
    )
    out = cp.drop_true_duplicates(df)
    codes = set(out["code"])
    assert len(out) == 3
    assert {"3", "4"} <= codes
    assert len(codes & {"1", "2"}) == 1


def test_dedupe_uses_full_brand_string():
    # "Aldi" and "Aldi, Baker's Corner" share a first brand but are not the same.
    df = _prepared(
        [
            {"code": "1", "name": "Flour", "brands": "Aldi"},
            {"code": "2", "name": "Flour", "brands": "Aldi, Baker's Corner"},
        ]
    )
    assert len(cp.drop_true_duplicates(df)) == 2


# --------------------------------------------------------------------------
# O1 / O2 allergens
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "tags, known",
    [
        ([], False),  # empty means unknown, never "allergen-free"
        (["en:none"], True),  # explicit statement of no allergens
        (["en:milk"], True),
        (["en:milk", "en:beef"], True),  # beef is on the ignore list
        (["en:lait"], False),  # unrecognized tag: we cannot tell
        (["en:milk", "en:lait"], False),  # one unrecognized tag is enough
        (["en:Milk"], True),  # case does not matter
        (["en:coconut"], False),  # left off the ignore list on purpose
    ],
)
def test_set_allergens_known(tags, known):
    df = cp.set_allergens_known(make_df([{"allergens_tags": tags}]))
    assert bool(df.loc[0, "allergens_known"]) is known


def test_build_product_allergens_turns_tags_into_rows():
    df = make_df(
        [
            {"code": "1", "allergens_tags": ["en:milk", "en:gluten"]},
            {"code": "2", "allergens_tags": []},  # empty: no rows
            {"code": "3", "allergens_tags": ["en:beef", "en:Gluten"]},  # beef dropped, case folded
            {"code": "4", "allergens_tags": ["en:milk", "en:milk"]},  # duplicate collapses
        ]
    )
    rows = set(map(tuple, cp.build_product_allergens(df).to_numpy()))
    assert rows == {
        ("1", "en:milk"),
        ("1", "en:gluten"),
        ("3", "en:gluten"),
        ("4", "en:milk"),
    }


def test_every_built_tag_is_in_the_allergens_table():
    # This is the foreign key rule: product_allergens.tag must exist in allergens.
    df = make_df([{"allergens_tags": ["en:milk", "en:beef", "en:lait", "en:none"]}])
    tags = set(cp.build_product_allergens(df)["tag"])
    assert tags <= set(cp.ALLERGEN_WHITELIST)


# --------------------------------------------------------------------------
# Malformed allergen input (issue #6)
# Rule: a malformed value must never make a product look known or allergen-free.
# A non-list value is treated as unknown (no rows). A blank or non-string item
# inside a list is an unrecognized tag, so the product is unknown.
# PREDICT before running: which of these crash, and which pass silently?
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "value",
    [None, "", "en:milk", "en:milk,en:gluten", 5, ["en:milk", ""], ["en:milk", None]],
)
def test_malformed_allergens_are_unknown(value):
    df = cp.set_allergens_known(make_df([{"allergens_tags": value}]))
    assert bool(df.loc[0, "allergens_known"]) is False


@pytest.mark.parametrize("value", [None, "", "en:milk", "en:milk,en:gluten", 5])
def test_malformed_allergens_give_no_rows(value):
    out = cp.build_product_allergens(make_df([{"allergens_tags": value}]))
    assert len(out) == 0


def test_blank_item_in_list_keeps_the_valid_tags():
    out = cp.build_product_allergens(make_df([{"code": "7", "allergens_tags": ["en:milk", ""]}]))
    assert set(map(tuple, out.to_numpy())) == {("7", "en:milk")}


def test_malformed_allergens_do_not_crash_dedupe_or_report():
    df = _prepared([{"code": "1", "allergens_tags": None}, {"code": "2", "allergens_tags": "x"}])
    out = cp.set_allergens_known(cp.drop_true_duplicates(df))
    cp.report_unrecognized_tags(out)  # must not raise
    assert not out["allergens_known"].any()