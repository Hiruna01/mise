"""Download food products from Open Food Facts and load them into Postgres.

The script has two stages:

1. FETCH: ask the API for pages of products and save each raw response to disk.
2. LOAD:  insert the usable products into the staging table raw_off_products.

Saving to disk first means that if something fails later, we do not have to
download everything again. It is safe to run the script many times: pages already
on disk are not downloaded again, and products already in the table are skipped.

Run it from anywhere inside the project with:

    uv run python data/fetch_off.py
"""

import json
import os
import sys
import time
from pathlib import Path

import psycopg
import requests
from dotenv import load_dotenv
from psycopg.types.json import Jsonb

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

# Build paths from this file's location, so the script works from any folder.
DATA_DIR = Path(__file__).resolve().parent
RAW_DIR = DATA_DIR / "raw" / "off"
STAGING_SQL = DATA_DIR / "raw" / "staging.sql"
ENV_FILE = DATA_DIR.parent / ".env"

API_URL = "https://world.openfoodfacts.org/api/v2/search"
COUNTRY = "united-states"  # keeps product names mostly English
PAGE_SIZE = 100
MAX_PAGES = 8  # never fetch more than this many pages for one category

# Only ask for the fields we need. This keeps the responses small.
FIELDS = (
    "code,product_name,brands,categories_tags,allergens_tags,"
    "traces_tags,ingredients_text,countries_tags,lang"
)

# Open Food Facts asks every client to say who it is.
HEADERS = {"User-Agent": "Mise-learning-project/1.0 (https://github.com/Hiruna01/mise)"}

SECONDS_BETWEEN_REQUESTS = 7  # stays under about 10 requests per minute
REQUEST_TIMEOUT = 90  # seconds to wait for an answer before giving up
MAX_RETRIES = 5
FIRST_RETRY_WAIT = 10  # seconds; doubles after each failed attempt

# Each sales family maps to a list of (category slug, products wanted).
#
# The ORDER MATTERS. A product can be in several categories: a beer is both an
# "alcoholic-beverage" and a "beverage". Its code can only be stored once, so the
# first family that finds it keeps it. Narrow families therefore come before
# broad ones; otherwise BEVERAGES would take the beers and MEATS the chicken.
FAMILIES = {
    "LIQUOR,WINE,BEER": [("alcoholic-beverages", 250)],
    "EGGS": [("eggs", 250)],
    "POULTRY": [("poultry", 250)],
    "SEAFOOD": [("seafood", 250)],
    # The slug "fruits-and-vegetables" is almost empty, so we use two others.
    "PRODUCE": [("fresh-fruits", 125), ("fresh-vegetables", 125)],
    "BREAD/BAKERY": [("breads", 250)],
    "MEATS": [("meats", 250)],
    "DAIRY": [("dairies", 250)],
    "FROZEN FOODS": [("frozen-foods", 250)],
    "PREPARED FOODS": [("meals", 250)],
    "GROCERY I": [("pasta", 85), ("canned-foods", 85), ("sauces", 85)],
    "GROCERY II": [("snacks", 125), ("biscuits-and-cakes", 125)],
    "BEVERAGES": [("beverages", 250)],
}


# ---------------------------------------------------------------------------
# Stage 1: fetch
# ---------------------------------------------------------------------------

# Remembers when the last request finished (a list so functions can update it).
_last_request = [0.0]


def wait_for_turn():
    """Sleep until at least SECONDS_BETWEEN_REQUESTS since the last request."""
    elapsed = time.monotonic() - _last_request[0]
    if _last_request[0] and elapsed < SECONDS_BETWEEN_REQUESTS:
        time.sleep(SECONDS_BETWEEN_REQUESTS - elapsed)


def request_page(category, page):
    """Download one page of results and return it as a Python dictionary.

    Temporary problems (HTTP 429 "too many requests", HTTP 5xx server errors and
    network errors) are retried up to MAX_RETRIES times. The wait doubles each
    time (10s, 20s, 40s, ...) to give a busy server room to recover. This is
    called exponential backoff.
    """
    params = {
        "categories_tags_en": category,
        "countries_tags_en": COUNTRY,
        "page": page,
        "page_size": PAGE_SIZE,
        "fields": FIELDS,
    }

    for attempt in range(MAX_RETRIES + 1):  # the first try + MAX_RETRIES retries
        wait_for_turn()
        try:
            response = requests.get(
                API_URL, params=params, headers=HEADERS, timeout=REQUEST_TIMEOUT
            )
            if response.status_code == 429 or response.status_code >= 500:
                problem = f"HTTP {response.status_code}"
            else:
                # Other errors (such as 404) mean our request is wrong. Trying
                # again will not help, so raise_for_status() stops here instead.
                response.raise_for_status()
                body = response.json()
                if "products" in body:
                    return body
                problem = "response has no 'products' list"
        except (requests.ConnectionError, requests.Timeout, ValueError) as error:
            # ValueError covers a response body that is not valid JSON.
            problem = type(error).__name__
        finally:
            _last_request[0] = time.monotonic()

        if attempt < MAX_RETRIES:
            wait = FIRST_RETRY_WAIT * 2**attempt
            print(f"    {problem}; retry {attempt + 1}/{MAX_RETRIES} in {wait}s")
            time.sleep(wait)

    raise RuntimeError(f"{category} page {page} failed: {problem}")


def get_page(family, category, page):
    """Return one page, from disk if we already have it, otherwise from the API."""
    # "/" separates folders in a path, so BREAD/BAKERY becomes BREAD_BAKERY.
    folder = RAW_DIR / family.replace("/", "_")
    path = folder / f"{category}_page_{page}.json"

    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))

    body = request_page(category, page)

    # Write to a temporary file and then rename it. If the script is stopped
    # halfway, we never leave a half-written page that looks complete.
    folder.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    temporary.rename(path)
    return body


def is_usable(product):
    """A product is usable if it has a code, a name and an ingredients list."""
    # "or ''" is needed because a field can be missing or explicitly null.
    return all(
        (product.get(field) or "").strip()
        for field in ("code", "product_name", "ingredients_text")
    )


def collect_category(family, category, wanted, seen_codes):
    """Fetch pages until we have `wanted` usable products that are new.

    `seen_codes` holds every code chosen so far, in any family. We skip those, so
    each product is counted once and a family is not short after inserting.
    """
    chosen = []
    for page in range(1, MAX_PAGES + 1):
        body = get_page(family, category, page)

        for product in body["products"]:
            if len(chosen) == wanted:
                break
            if is_usable(product) and product["code"] not in seen_codes:
                seen_codes.add(product["code"])
                chosen.append(product)

        print(f"  {category} page {page}: {len(chosen)}/{wanted} usable", flush=True)

        # Stop when we have enough, or when this was the API's last page.
        is_last_page = page * PAGE_SIZE >= body["count"]
        if len(chosen) == wanted or is_last_page:
            break
    return chosen


# ---------------------------------------------------------------------------
# Stage 2: load
# ---------------------------------------------------------------------------


def load_products(rows):
    """Create the staging table if needed and insert the rows into it."""
    load_dotenv(ENV_FILE)  # reads .env and puts DATABASE_URL in os.environ

    # "with" commits if the block succeeds and rolls back if it fails, so we never
    # end up with half of the data. prepare_threshold=None turns off prepared
    # statements, which Supabase's connection pooler may not support.
    with psycopg.connect(
        os.environ["DATABASE_URL"], prepare_threshold=None
    ) as connection:
        connection.execute(STAGING_SQL.read_text(encoding="utf-8"))

        with connection.cursor() as cursor:
            # The %s placeholders are filled in by psycopg. Never build SQL by
            # joining strings: a quote in a product name could break the query,
            # or even run as SQL (an "SQL injection").
            cursor.executemany(
                """
                insert into raw_off_products (code, family, category_tag, payload)
                values (%s, %s, %s, %s)
                on conflict (code) do nothing
                """,
                rows,
            )
            # rowcount is the number of rows really inserted, without conflicts.
            return cursor.rowcount


# ---------------------------------------------------------------------------
# Run both stages
# ---------------------------------------------------------------------------


def main():
    seen_codes = set()
    rows = []
    failures = []

    for family, categories in FAMILIES.items():
        print(family, flush=True)
        for category, wanted in categories:
            try:
                products = collect_category(family, category, wanted, seen_codes)
            except (RuntimeError, requests.RequestException) as error:
                # Keep going: the other categories may still work.
                print(f"  FAILED: {error}", flush=True)
                failures.append(category)
                continue
            # Jsonb() tells psycopg to store the dictionary as a jsonb value.
            rows += [(p["code"], family, category, Jsonb(p)) for p in products]

    # Load only when every category worked. Otherwise a product could be saved
    # under the wrong family, because the family that should own it is missing.
    if failures:
        sys.exit(f"Not loaded. Run again to retry: {', '.join(failures)}")

    inserted = load_products(rows)
    print(f"Usable products: {len(rows)}. New rows inserted: {inserted}.")


if __name__ == "__main__":
    main()
