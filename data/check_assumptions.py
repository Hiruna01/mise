"""Check the three guesses in clean_products.py against the real data.

Read-only: it only runs SELECTs on raw_off_products.

Usage (from the repo root):
    uv run python data/check_assumptions.py

Needs DATABASE_URL in .env. Never print the URL.
"""

import os

import pandas as pd
import psycopg
from dotenv import load_dotenv

from clean_products import (  # data/ is on sys.path when you run this file
    ALCOHOL_TAGS,
    ALLERGEN_WHITELIST,
    CATEGORY_FAMILY,
    load_raw,
)

pd.set_option("display.max_rows", 200)
pd.set_option("display.width", 140)
pd.set_option("display.max_colwidth", 60)


def check_alcohol(raw: pd.DataFrame) -> None:
    print("\n=== 1. ALCOHOL_TAGS ===")
    alc = raw[raw["category_tag"] == "alcoholic-beverages"]
    print(f"rows in alcoholic-beverages: {len(alc)}")

    # PREDICT: which tags appear on almost every row? Which are specific
    # (beer, wine, spirits) and which are generic (beverages)?
    tag_counts = alc["categories_tags"].explode().value_counts()
    print("\ncategories_tags in this family (top 40):")
    print(tag_counts.head(40).to_string())

    kept_mask = alc["categories_tags"].map(lambda t: bool(ALCOHOL_TAGS & set(t)))
    print(f"\nwith ALCOHOL_TAGS = {sorted(ALCOHOL_TAGS)}")
    print(f"  kept:    {kept_mask.sum()}")
    print(f"  dropped: {(~kept_mask).sum()}")
    if kept_mask.sum() == 0:
        print("  WARNING: nothing kept. The placeholder tags do not exist in the data.")

    # Eyeball both sides. Are the dropped rows really non-alcohol?
    print("\nsample KEPT names:")
    print(alc[kept_mask]["name"].head(15).to_string(index=False))
    print("\nsample DROPPED names:")
    print(alc[~kept_mask]["name"].head(25).to_string(index=False))


def check_allergens(raw: pd.DataFrame) -> None:
    print("\n=== 2. ALLERGEN_WHITELIST ===")
    counts = raw["allergens_tags"].explode().dropna().value_counts()
    print(f"distinct allergen tags in raw data: {len(counts)}")  # doc says 45

    whitelist = set(ALLERGEN_WHITELIST)
    kept = counts[counts.index.isin(whitelist)]
    dropped = counts[~counts.index.isin(whitelist)]

    print("\nIN the whitelist (kept):")
    print(kept.to_string())
    print("\nNOT in the whitelist (dropped). Is any of these a real allergen?")
    print(dropped.to_string())
    print("\nwhitelist tags that never appear in the data:")
    print(sorted(whitelist - set(counts.index)) or "  (none)")
    # If a tag you expect (e.g. soy, eggs, nuts) is "never appears", the
    # spelling differs: look for it in the dropped list above.


def check_category_map(conn) -> None:
    print("\n=== 3. CATEGORY_FAMILY ===")
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT category_tag, family, count(*)
            FROM raw_off_products
            GROUP BY category_tag, family
            ORDER BY family, category_tag
            """
        )
        rows = cur.fetchall()
    actual = pd.DataFrame(rows, columns=["category_tag", "family", "n"])
    print(actual.to_string(index=False))

    problems = 0
    for _, r in actual.iterrows():
        expected = CATEGORY_FAMILY.get(r["category_tag"])
        if expected is None:
            print(f"MISSING in map: {r['category_tag']!r} (family {r['family']!r})")
            problems += 1
        elif expected != r["family"]:
            print(
                f"MISMATCH: {r['category_tag']!r} map says {expected!r}, "
                f"raw says {r['family']!r}"
            )
            problems += 1
    unused = set(CATEGORY_FAMILY) - set(actual["category_tag"])
    for tag in sorted(unused):
        print(f"UNUSED in map: {tag!r} (no raw rows)")
        problems += 1

    # A category_tag mapping to two families would break category_family_map.
    multi = actual.groupby("category_tag")["family"].nunique()
    for tag in multi[multi > 1].index:
        print(f"AMBIGUOUS: {tag!r} appears under more than one family")
        problems += 1

    print("\nmap matches the data" if problems == 0 else f"\n{problems} problem(s) found")


def main() -> None:
    load_dotenv()
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        raw = load_raw(conn)
        check_alcohol(raw)
        check_allergens(raw)
        check_category_map(conn)


if __name__ == "__main__":
    main()