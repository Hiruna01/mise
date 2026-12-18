# Data problems

Raw tables are never edited. Cleaning happens in scripts (`data/clean_products.py`: `raw_off_products` -> `products`, `allergens`, `product_allergens`, `category_family_map`; `data/clean_sales.py`: `train.csv` -> `sales_weekly`), and each rule has a test.
Status: `todo` / `done`

## Store Sales (Kaggle Favorita)

| #  | Problem | Evidence | Handling | Status |
| -- | ------- | -------- | -------- | ------ |
| S1 | Zeros before a store opens look like real zero demand | 8 stores have a first sale date after 2013-01-02 (36, 53, 20, 29, 21, 42, 22, 52) | Drop rows before each store's first sale date. First sale date is store-level (first day with any sales across all families), so a real zero for one family in an open store stays. Removed 222,057 daily rows (3,000,888 -> 2,778,831) and 946 whole store-weeks | done |
| S2 | 25 Dec is missing every year | 1,684 days present vs 1,688 in the range (2013 to 2016) | No reindex step in the weekly pipeline: a missing day adds 0 to a weekly sum, exactly like a filled zero. It would matter for daily lags, not for `sales_weekly` | done |
| S3 | First and last weeks are partial | Data runs Tue 2013-01-01 to Tue 2017-08-15 | Monday-start weeks (`W-SUN` periods). Dropped the partial first and last week (11,187 daily rows). 240 full weeks remain, 2013-01-07 to 2017-08-07 | done |
| S4 | Extreme values cluster in late April 2016 | Max 124,717 (GROCERY I, store 2, 2016-05-02). 3 of the top 5 rows fall on 18 to 26 Apr 2016 | Keep them as a likely real event (check `holidays_events.csv`). Use `log1p` or a relative-error metric, and don't delete | todo |
| S5 | Many zeros in non-food families | 31.3% of rows are 0. BOOKS 97%, BABY CARE 94% | Non-food stays out of the catalog but stays in `sales_weekly`. Decide in Week 2 whether to exclude it from forecast evaluation | todo |
| S6 | Sales are concentrated in a few families | Top 5 families are about 79% of volume | Report errors per family, or use relative error. A single global RMSE would hide small families | todo |
| S7 | Mixed units | Fractional sales in MEATS (e.g. 89,576.36) | Stored as `double precision`. Units are mixed (items and weight) and documented here | done |
| S8 | `onpromotion` may not be known at forecast time | 80% of rows are 0, max 741 | Stored as a weekly sum in `sales_weekly.onpromotion`. Decide in Week 2 whether it is a feature. If future promos are unknown, it's leakage | todo |
| S9 | Strong weekday pattern | Sat and Sun are about 35 to 45% above the Mon to Fri average | Not a cleaning issue. Weekly sums remove it. Note it | done |
| S10 | Family totals jump when a late store opens | 8 stores open after the data starts. Summing a family across stores adds a store each time one opens | Not a cleaning issue. Keep store grain so the table can be filtered or normalized per store. Keep in mind when reading family-level baseline errors (Day 5) | todo |
| S11 | A store that opens mid-week has a partial first week | 8 store-weeks (about 0.07% of 12,014 store-weeks) in the kept range. Their sums are lower than a full week | Currently kept (`DROP_PARTIAL_OPENING_WEEK = False` in `clean_sales.py`, which prints the count). Decision pending: keep, drop or flag | todo |

No action needed: missing values, negative sales, duplicate rows (all zero).

## Open Food Facts (3,252 products, 13 families)

| #   | Problem | Evidence | Handling | Status |
| --- | ------- | -------- | -------- | ------ |
| O1  | Empty `allergens_tags` does not mean "no allergens" | 37% are empty. Products with an empty list whose ingredients mention milk (34), egg (50), wheat (9), soy (8), peanut (2). The same product line has inconsistent lists (Silk almondmilk `[milk, nuts]` vs `[nuts]`; Kirkland bacon with pork has `[]` on one entry and `[pork]` on another) | Treat empty as unknown. `products.allergens_known` is true only if the list is non-empty AND every tag is recognized (whitelisted, on the ignore list, or `en:none`). `en:none` counts as known with no allergens. Any unrecognized tag makes the product unknown. Result: 1,919 known, 1,060 unknown (1,041 empty + 19 unrecognized). The agent says "no allergens listed", never "allergen-free". The keyword check is an upper bound ("coconut milk", "eggplant") | done |
| O2  | Allergen tags are user-entered and not a standard list | 45 distinct tags, including `en:beef`, `en:apple`, `en:pork` | Whitelist of the 14 main allergens in Open Food Facts spelling. It is the `allergens` table, so the foreign key rejects any other tag. 13 of the 14 appear in the data (`en:lupin` never does). Clear non-allergen tags (beef, pork, chicken, gelatin, pectin, xanthan gum, corn, some fruits) are on an ignore list: no row, product stays known. `product_allergens` has 3,169 rows | done |
| O3  | Many products share a name | 939 rows share a name. 416 rows (182 groups) share name + brand, but only 10 groups have identical raw ingredient text. After normalizing text, 110 rows are true duplicates (same name, brand, ingredients, allergens), so 62 would be removed | Dedupe on name (lowercase, whitespace collapsed) + full brand string (normalized) + normalized ingredients + sorted allergens, keeping the most complete row. Keep the other same-name variants. The script removes 65 after the English and alcohol filters; the gap to 62 is not explained yet (see open decisions). The agent shows brand and asks a clarifying question when a name is ambiguous | done |
| O4  | Brands are inconsistent | `Egg Land's Best` / `EGG-LAND'S BEST` / `Egglands best`, `L'oven Fresh` vs `L'Oven Fresh`, multi-brand values (`Aldi, Baker's Corner`), blank and NaN brands (91 empty) | See O14 | done |
| O5  | Non-English products | 74 rows (2.3%): fr 36, es 16, la 8, de 5, others. `lang` is the product's main language, so a few foreign names can still pass (e.g. "Patate douce congele" in PRODUCE) | Filter `lang == "en"` (English embedding model) and accept a few leftovers. 3,252 -> 3,178 | done |
| O6  | Searched category tag differs from the stored tag | 335 rows failed the strict check. Cause: `poultry` is stored as `en:poultries` and `pasta` as `en:pastas`. All other categories match 100% | Resolved: the products are fine. Use the mapping `{"poultry": "poultries", "pasta": "pastas"}` when checking tags | done |
| O7  | Mostly-empty columns | `traces_tags` 94% empty, `ecoscore_tags` 91% empty (not requested) | Dropped from the clean tables. No `product_traces` table. Limitation: the guard does not check "may contain" traces. Raw payload keeps them | done |
| O8  | Fetch filter hides real sparsity | `product_name` and `ingredients_text` are 0% empty because only usable products were kept | Document it. Don't claim these rates for Open Food Facts overall | todo |
| O9  | Catalog and sales do not match | All 3,252 products are US listings. Sales are Ecuadorian | Document as a known limitation. Link only through the hand-written `category_family_map` | todo |
| O10 | Barcodes have leading zeros and mixed length (8 and 13 digits) | e.g. `07199840`, `0786150000052` | `code` is `text`, with a `CHECK` that it is digits only | done |
| O11 | Short ingredient text | 504 rows under 20 characters (e.g. "Egg") | Not an error. Keep | done |
| O12 | Tag matches but the product doesn't belong in the family | Spot-check of 8 per family: LIQUOR,WINE,BEER has about half non-alcohol (mojito mixer, bloody caesar mix, grenadine syrup, shrub, apple cider). PRODUCE has a frozen item. PREPARED FOODS has plain rice and broth. BEVERAGES has a protein powder. Hellmann's light mayonnaise is in BEVERAGES. Pirate's Booty "aged white cheddar" (a snack) is in DAIRY | The family tag is noisy, not ground truth. In `alcoholic-beverages` keep only rows with a specific alcohol tag: beers, wines, distilled-beverages, hard-liquors, eaux-de-vie, whisky, vodka, hard-seltzers, premixed-alcoholic-beverages. `en:ciders` is left out on purpose: it mixes hard cider with non-alcoholic apple cider, so the hard ciders are lost. Kept 116 of 250 alcohol rows (3,178 -> 3,044). Other families are not filtered. Don't hand-fix 3,000 rows | done |
| O13 | Messy product names | Tabs inside names (`Handsome Brook Farm\tOrganic Pasture Raised...`, `Pure Protein\tProtein Bar...`), mixed case (ALL CAPS, all lowercase), typos (`BUTTER SALETED`) | Replace tabs and collapse whitespace, then trim. `name` keeps the original case; `display_name` is title-cased. Don't try to fix typos | done |
| O14 | Brand matching needs more than casefold | `Egglands best`, `Egg-Land's Best`, `Eggland's Best`; `Pete and Gerry` vs `Pete & Gerry's`; company suffixes like `Willowdale Enterprises  Inc.` and `Imagine, The Hain Celestial Group  Inc.` break a comma split | `brand` is the first brand, for display. A comma followed by Inc or Llc is part of the name, not a separator. For matching only (dedupe): lowercase the full brand string and remove all non-alphanumeric characters (`egglandsbest`); not stored. `and` and `&` are not merged | done |
| O15 | MEATS and POULTRY overlap, and plant-based items sit in MEATS | 9 same-name groups span families (MEATS/POULTRY: Aidells, Oscar Mayer, Wellsley Farms, Jimmy Dean. Others: almondmilk DAIRY/BEVERAGES, ramen PREPARED/GROCERY I, Morningstar chik'n MEATS/FROZEN, Hellmann's mayo GROCERY I/BEVERAGES). Poultry products also carry `en:meats`. `LightLife` plant-based sausage and bacon are in MEATS | Rows in `meats` whose `categories_tags` contain `en:poultries` get `category_tag = 'poultry'`. Only `category_tag` changes; family comes from `category_family_map`, so there is no `family` column on `products`. Plant-based flag: not checked yet (see open decisions). `family` is a join key to the sales data, not a precise product type | todo |
| O16 | Allergen tags in other languages or free text | `en:lait`, `en:ble`, `es:TRIGO Y SOYA`, `fr:avoine`, `en:Contains: Wheat`, `en:wheat gluten`, `en:cultured nonfat milk`, `en:Milkfat`, `en:SWEET CREAM`, `en:PINE NUT`, `en:Tree Nuts (Coconuts)` | Not mapped. A product with any unrecognized tag is unknown (see O1), so the guard never calls it allergen-free. 19 products are unknown for this reason | done |
| O17 | Coconut tags | `en:Coconut`, `en:COCONUT`, `fr:Coconut`, `en:coconut`, `en:Coconut Sugar`, `en:Organic Coconut Oil` (9 products) | Left off the ignore list on purpose, because coconut is a tree nut under some rules. These products are unknown | done |

## Schema decisions (001_init.sql)

- Allergens are a join table (`product_allergens`) with a foreign key to `allergens`, not an array column: 1NF, and the foreign key rejects bad tags. `categories_tags` is not stored.
- `products` has no `family` column. `category_tag` references `category_family_map`, so family depends on the category only (3NF).
- `allergens_known` is a column on `products`, because a product with no allergen rows could mean "none" or "unknown".
- `sales_weekly` is store x family x week, primary key `(store_nbr, family, week_start)`, plus an index on `(family, week_start)` for family-level forecasts. Weeks start on a Monday (a `CHECK`).
- No `stores` table, and no foreign key on `family`: the map repeats a family (PRODUCE appears for fresh-fruits and fresh-vegetables), so it is not unique there.
- `sales` is `double precision`, `onpromotion` is an integer weekly sum.
- Traces are not stored (O7). Embeddings and policy text come in `002` in Week 2.
- A plain `CREATE TABLE`, so running the migration twice fails loudly.

## Load results

| Table | Rows |
| ----- | ---- |
| `allergens` | 14 |
| `category_family_map` | 17 |
| `products` | 2,979 (3,252 - 74 non-English - 134 alcohol filter - 65 duplicates) |
| `product_allergens` | 3,169 |
| `sales_weekly` | 396,462 (54 stores x 33 families x 240 weeks = 427,680, minus 946 store-weeks before store openings x 33 families) |

Size: `sales_weekly` is 49 MB, the whole database 64 MB, against the 500 MB limit.

## Decisions still open

- O3: why 65 duplicates removed and not 62. Likely cause: the script normalizes name and brand more than the first count did. Compare the two keys and list the extra codes.
- O12: do `ca:cervesa-ipa`, `en:ales`, `en:pale-ales` and `en:sparkling-wines` rows also carry `en:beers` or `en:wines`? If not, real beer and wine are dropped.
- O15: is there a usable plant-based tag? Check the `categories_tags` of LightLife and MorningStar products. Also confirm relabelling only `meats` (not every category) is what you want.
- S11: keep, drop or flag the 8 partial opening store-weeks.
- S5, S8: decide in Week 2.
