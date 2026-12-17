# Data

## Open Food Facts products

- **Source:** https://world.openfoodfacts.org/data
- **Downloaded on:** 2026-12-17
- **How:** `uv run python data/fetch_off.py`, using the `/api/v2/search` API
- **Country filter:** `united-states` for every category
- **Stored in:** the `raw_off_products` staging table (3,252 products)

### License

The Open Food Facts database is available under the
[Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/),
which requires attribution.

Attribution: data from [Open Food Facts](https://world.openfoodfacts.org),
made available under the ODbL 1.0.

### Categories used

| Sales family | Open Food Facts category | Products stored |
|---|---|---|
| LIQUOR,WINE,BEER | `alcoholic-beverages` | 250 |
| EGGS | `eggs` | 250 |
| POULTRY | `poultry` | 250 |
| SEAFOOD | `seafood` | 250 |
| PRODUCE | `fresh-fruits` | 122 |
| PRODUCE | `fresh-vegetables` | 125 |
| BREAD/BAKERY | `breads` | 250 |
| MEATS | `meats` | 250 |
| DAIRY | `dairies` | 250 |
| FROZEN FOODS | `frozen-foods` | 250 |
| PREPARED FOODS | `meals` | 250 |
| GROCERY I | `pasta` | 85 |
| GROCERY I | `canned-foods` | 85 |
| GROCERY I | `sauces` | 85 |
| GROCERY II | `snacks` | 125 |
| GROCERY II | `biscuits-and-cakes` | 125 |
| BEVERAGES | `beverages` | 250 |

PRODUCE uses two categories because `fruits-and-vegetables` had only 5 products
worldwide.

A product can belong to several categories but is stored once, under the first
family in the table above that found it.
