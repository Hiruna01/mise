"""Clean raw_off_products into the products tables.

Raw tables are never edited. This script reads raw_off_products, applies one
function per rule in docs/data_problems.md (the problem id is in each name or
comment), prints a row count after every step, and bulk-loads with COPY.

Usage:
    uv run python data/clean_products.py --dry-run   # print counts, load nothing
    uv run python data/clean_products.py             # truncate and reload

Needs DATABASE_URL in .env (change the name below if check_db.py uses another).
Never print the URL.
"""

import argparse
import os
import re

import pandas as pd
import psycopg
from dotenv import load_dotenv

# --------------------------------------------------------------------------
# Decisions (record each one in docs/data_problems.md)
# --------------------------------------------------------------------------

# category_tag (the tag you searched) -> sales family. Hand-written (O9).
# Verified against SELECT DISTINCT category_tag, family FROM raw_off_products.
CATEGORY_FAMILY = {
    "beverages": "BEVERAGES",
    "alcoholic-beverages": "LIQUOR,WINE,BEER",
    "breads": "BREAD/BAKERY",
    "dairies": "DAIRY",
    "eggs": "EGGS",
    "frozen-foods": "FROZEN FOODS",
    "meats": "MEATS",
    "poultry": "POULTRY",
    "seafood": "SEAFOOD",
    "fresh-fruits": "PRODUCE",
    "fresh-vegetables": "PRODUCE",
    "meals": "PREPARED FOODS",
    "pasta": "GROCERY I",
    "canned-foods": "GROCERY I",
    "sauces": "GROCERY I",
    "snacks": "GROCERY II",
    "biscuits-and-cakes": "GROCERY II",
}

# O2: main allergens. This is also the allergens table, so the foreign key
# rejects anything else. en:lupin never appears in the data; harmless.
ALLERGEN_WHITELIST = [
    "en:milk",
    "en:gluten",
    "en:eggs",
    "en:soybeans",
    "en:peanuts",
    "en:nuts",
    "en:fish",
    "en:crustaceans",
    "en:molluscs",
    "en:celery",
    "en:mustard",
    "en:sesame-seeds",
    "en:sulphur-dioxide-and-sulphites",
    "en:lupin",
]

# O1/O2: tags that are clearly not allergens (foods and additives). A product
# whose tags are all whitelisted or ignored is "known". Any other tag, such as
# en:lait or en:ble or en:Lactic, makes the product UNKNOWN, because we cannot
# tell if it is a real allergen. Review this list; keep it conservative.
# Coconut and lactic are left out on purpose: coconut is a tree nut in some
# rules, and "lactic" could point to milk.
IGNORED_TAGS = {
    "en:beef",
    "en:pork",
    "en:chicken",
    "en:gelatin",
    "en:apple",
    "en:orange",
    "en:peach",
    "en:kiwi",
    "en:banana",
    "en:lemon",
    "en:pectin",
    "en:xanthan gum",
    "en:corn",
}

# "en:none" is an explicit statement of no allergens, so it counts as known.
NONE_TAG = "en:none"

# O12: keep only these in the alcohol family. en:ciders is left out on purpose:
# it mixes hard cider with non-alcoholic apple cider. The hard ciders are lost.
# Not checked yet: ca:cervesa-ipa, en:ales, en:pale-ales, en:sparkling-wines.
# Do those rows also carry en:beers or en:wines? If not, add them.
ALCOHOL_TAGS = {
    "en:beers",
    "en:wines",
    "en:distilled-beverages",
    "en:hard-liquors",
    "en:eaux-de-vie",
    "en:whisky",
    "en:vodka",
    "en:hard-seltzers",
    "en:premixed-alcoholic-beverages",
}


# --------------------------------------------------------------------------
# Read
# --------------------------------------------------------------------------
def load_raw(conn) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute("SELECT code, category_tag, payload FROM raw_off_products")
        rows = cur.fetchall()
    records = []
    for code, category_tag, p in rows:
        records.append(
            {
                "code": code,  # text, keeps leading zeros (O10)
                "category_tag": category_tag,
                "name": p.get("product_name"),
                "brands": p.get("brands"),
                "categories_tags": p.get("categories_tags") or [],
                "allergens_tags": p.get("allergens_tags") or [],
                "ingredients_text": p.get("ingredients_text"),
                "lang": p.get("lang"),
            }
        )
    return pd.DataFrame(records)


# --------------------------------------------------------------------------
# One function per rule
# --------------------------------------------------------------------------
def keep_english(df: pd.DataFrame) -> pd.DataFrame:
    """O5: keep lang == 'en'."""
    return df[df["lang"] == "en"].copy()


def collapse_whitespace(s):
    """O13: tabs and runs of spaces become one space, then trim."""
    if not isinstance(s, str):
        return None
    return re.sub(r"\s+", " ", s).strip() or None


def clean_names(df: pd.DataFrame) -> pd.DataFrame:
    """O13: name keeps the original case. display_name is title-cased."""
    df = df.copy()
    df["name"] = df["name"].map(collapse_whitespace)
    df["display_name"] = df["name"].map(lambda s: s.title() if s else None)
    return df


# A comma followed by Inc/Llc is part of the company name, not a separator (O14).
_BRAND_SPLIT = re.compile(r",(?!\s*(?:inc|llc)\b)\s*", flags=re.IGNORECASE)


def first_brand(s):
    """O14: first brand for display. Returns None for blank or missing."""
    s = collapse_whitespace(s)
    if not s:
        return None
    return _BRAND_SPLIT.split(s)[0].strip() or None


def brand_key(s):
    """O14: for matching only. Lowercase, remove every non-alphanumeric."""
    if not isinstance(s, str):
        return ""
    return re.sub(r"[^a-z0-9]", "", s.lower())


def clean_brands(df: pd.DataFrame) -> pd.DataFrame:
    """brand is the first brand (display). _brand_key uses the FULL brand string,
    so 'Aldi, Baker's Corner' and 'Aldi' do not count as the same brand (O3)."""
    df = df.copy()
    df["brand"] = df["brands"].map(first_brand)
    df["_brand_key"] = df["brands"].map(brand_key)  # temporary, not stored
    return df


def relabel_poultry(df: pd.DataFrame) -> pd.DataFrame:
    """O15: MEATS rows tagged en:poultries get category_tag 'poultry'.

    Only category_tag changes. family still comes from category_family_map.
    Only 'meats' rows are relabeled. Predict how many rows change.
    """
    df = df.copy()
    is_meat = df["category_tag"] == "meats"
    has_poultry_tag = df["categories_tags"].map(lambda t: "en:poultries" in t)
    df.loc[is_meat & has_poultry_tag, "category_tag"] = "poultry"
    return df


def filter_alcohol(df: pd.DataFrame) -> pd.DataFrame:
    """O12: in alcoholic-beverages keep only rows with a specific alcohol tag."""
    is_alcohol_family = df["category_tag"] == "alcoholic-beverages"
    has_alcohol_tag = df["categories_tags"].map(
        lambda t: bool(ALCOHOL_TAGS.intersection(t))
    )
    return df[~is_alcohol_family | has_alcohol_tag].copy()


def _norm_text(s) -> str:
    if not isinstance(s, str):
        return ""
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def drop_true_duplicates(df: pd.DataFrame) -> pd.DataFrame:
    """O3: same name, full brand, normalized ingredients and allergens. Keep the
    most complete row. Other same-name variants stay.

    Needs clean_names and clean_brands to have run first. Why can this step
    not come before them? The doc says 62 rows; the count here can be lower
    because the English and alcohol filters ran first. Predict it.
    """
    df = df.copy()
    df["_name_key"] = df["name"].fillna("").str.lower()
    df["_ing_key"] = df["ingredients_text"].map(_norm_text)
    df["_all_key"] = df["allergens_tags"].map(lambda t: tuple(sorted(clean_tags(t))))
    df["_score"] = (
        df["name"].notna().astype(int)
        + df["brand"].notna().astype(int)
        + (df["_ing_key"] != "").astype(int)
        + df["allergens_tags"].map(lambda t: len(clean_tags(t))).gt(0).astype(int)
    )
    df = df.sort_values("_score", ascending=False, kind="stable")
    df = df.drop_duplicates(subset=["_name_key", "_brand_key", "_ing_key", "_all_key"])
    return df


def clean_tags(value) -> list[str]:
    """Turn a raw allergens_tags value into a list of strings.

    Rule (issue #6): a malformed value must never make a product look known or
    allergen-free. A value that is not a list (None, NaN, "", a string, a
    number) becomes [], so the product is unknown. A non-string item inside a
    list becomes "", which is an unrecognized tag, so the product is unknown.
    A comma-separated string is NOT parsed: the real data is a JSON list.
    """
    if not isinstance(value, list):
        return []
    return [t if isinstance(t, str) else "" for t in value]


def _tag_key(tag: str) -> str:
    """Compare tags case-insensitively and ignore surrounding spaces."""
    return tag.strip().lower()


def is_recognized(tag: str) -> bool:
    key = _tag_key(tag)
    return key in ALLERGEN_WHITELIST or key in IGNORED_TAGS or key == NONE_TAG


def set_allergens_known(df: pd.DataFrame) -> pd.DataFrame:
    """O1: allergens_known is True only if the list is non-empty AND every tag
    is recognized (whitelisted, ignored, or en:none). Empty list means unknown.
    A single unrecognized tag (en:lait, en:ble, en:Lactic) makes it unknown, so
    the guard never calls such a product allergen-free."""
    df = df.copy()
    df["allergens_known"] = df["allergens_tags"].map(
        lambda tags: len(clean_tags(tags)) > 0
        and all(is_recognized(t) for t in clean_tags(tags))
    )
    return df


def build_product_allergens(df: pd.DataFrame) -> pd.DataFrame:
    """O2: one row per (code, tag), whitelisted tags only. en:none and ignored
    tags produce no rows."""
    rows = [
        (code, _tag_key(tag))
        for code, tags in zip(df["code"], df["allergens_tags"])
        for tag in clean_tags(tags)
        if _tag_key(tag) in ALLERGEN_WHITELIST
    ]
    return pd.DataFrame(rows, columns=["code", "tag"]).drop_duplicates()


def report_unrecognized_tags(df: pd.DataFrame) -> None:
    """Show tags that are neither whitelisted nor ignored, and how many
    products they made unknown."""
    all_tags = pd.Series(
        [t for tags in df["allergens_tags"] for t in clean_tags(tags)], dtype=object
    )
    unrecognized = all_tags[~all_tags.map(is_recognized)].value_counts()
    print("unrecognized tags (these products become unknown):")
    print(unrecognized.to_string() if len(unrecognized) else "  (none)")
    nonempty = df["allergens_tags"].map(lambda t: len(clean_tags(t))) > 0
    made_unknown = nonempty & ~df["allergens_known"]
    print(f"products unknown because of an unrecognized tag: {made_unknown.sum()}")
    print(f"products unknown because the list is empty: {(~nonempty).sum()}")
    print(f"products known: {df['allergens_known'].sum()}")


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------
def copy_df(cur, table: str, df: pd.DataFrame, cols: list[str]) -> None:
    """Bulk-load with COPY. Table and column names are constants, not user input."""
    data = df[cols].astype(object).where(df[cols].notna(), None)
    with cur.copy(f"COPY {table} ({', '.join(cols)}) FROM STDIN") as copy:
        for row in data.itertuples(index=False, name=None):
            copy.write_row(row)


def step(label: str, df: pd.DataFrame) -> pd.DataFrame:
    print(f"{label:<28} {len(df):>6} rows")
    return df


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    load_dotenv()
    url = os.environ["DATABASE_URL"]

    with psycopg.connect(url) as conn:
        raw = load_raw(conn)

    # PREDICT the count after every step before you run this.
    df = step("raw", raw)
    df = step("O5 english only", keep_english(df))
    df = step("O13 names", clean_names(df))
    df = step("O14 brands", clean_brands(df))
    df = step("O15 poultry relabel", relabel_poultry(df))
    df = step("O12 alcohol filter", filter_alcohol(df))
    df = step("O3 dedupe", drop_true_duplicates(df))
    df = step("O1 allergens_known", set_allergens_known(df))

    report_unrecognized_tags(df)
    product_allergens = build_product_allergens(df)
    allergens = pd.DataFrame({"tag": ALLERGEN_WHITELIST})
    category_map = pd.DataFrame(
        list(CATEGORY_FAMILY.items()), columns=["category_tag", "family"]
    )

    # Every product's category must exist in the map, or the FK will fail.
    missing = set(df["category_tag"]) - set(CATEGORY_FAMILY)
    assert not missing, f"category_tag missing from category_family_map: {missing}"

    print(f"product_allergens rows: {len(product_allergens)}")
    if args.dry_run:
        return

    product_cols = [
        "code",
        "name",
        "display_name",
        "brand",
        "category_tag",
        "ingredients_text",
        "allergens_known",
    ]
    with psycopg.connect(url) as conn, conn.cursor() as cur:
        cur.execute(
            "TRUNCATE product_allergens, products, category_family_map, allergens"
        )
        # FK order: parents first.
        copy_df(cur, "allergens", allergens, ["tag"])
        copy_df(cur, "category_family_map", category_map, ["category_tag", "family"])
        copy_df(cur, "products", df, product_cols)
        copy_df(cur, "product_allergens", product_allergens, ["code", "tag"])
        # The connection context manager commits here, or rolls back on error.
    print("loaded")


if __name__ == "__main__":
    main()