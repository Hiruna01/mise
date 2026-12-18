-- 001_init.sql: tables for Mise (products, allergens, category map, weekly sales).
-- Structure only: no data, no cleaning. Loading is done by data/clean_products.py
-- and data/clean_sales.py. raw_off_products already exists and is never edited.
--
-- Plain CREATE TABLE on purpose: running this twice fails loudly instead of
-- silently skipping or wiping data. To reset in development, drop the tables by
-- hand in reverse order (sales_weekly, product_allergens, products,
-- category_family_map, allergens).
--
-- Parents come before children so the foreign keys work.

-- Main allergens (the whitelist, O2). Foreign keys reject any other tag.
CREATE TABLE allergens (
    tag text PRIMARY KEY                     -- 'en:gluten', 'en:milk', ...
);

-- category_tag -> sales family (hand-written, O9). A family can appear for
-- several categories (PRODUCE: fresh-fruits, fresh-vegetables), so family is
-- not unique here.
CREATE TABLE category_family_map (
    category_tag text PRIMARY KEY,
    family       text NOT NULL
);

CREATE TABLE products (
    code             text PRIMARY KEY,       -- text, keeps leading zeros (O10)
    name             text NOT NULL,          -- original case, whitespace collapsed (O13)
    display_name     text NOT NULL,          -- title-cased name (O13)
    brand            text,                   -- first brand; 91 rows have none (O4)
    category_tag     text NOT NULL REFERENCES category_family_map (category_tag),
    ingredients_text text,
    allergens_known  boolean NOT NULL,       -- false = unknown, never "allergen-free" (O1)
    CONSTRAINT products_code_digits CHECK (code ~ '^[0-9]+$')
);

-- One row per (product, allergen). A product with no rows is NOT allergen-free
-- unless products.allergens_known is true.
CREATE TABLE product_allergens (
    code text NOT NULL REFERENCES products (code),
    tag  text NOT NULL REFERENCES allergens (tag),
    PRIMARY KEY (code, tag)
);

-- Weekly sales per store and family, Monday-start weeks (S3).
-- No stores table: store_nbr is a plain smallint (54 stores).
-- No foreign key on family: it is not unique in category_family_map.
CREATE TABLE sales_weekly (
    store_nbr   smallint         NOT NULL,
    family      text             NOT NULL,
    week_start  date             NOT NULL,
    sales       double precision NOT NULL,   -- MEATS has fractional units (S7)
    onpromotion integer          NOT NULL DEFAULT 0,  -- weekly sum; feature or leakage is decided in Week 2 (S8)
    PRIMARY KEY (store_nbr, family, week_start),
    CONSTRAINT sales_weekly_store_range CHECK (store_nbr BETWEEN 1 AND 54),
    CONSTRAINT sales_weekly_monday CHECK (EXTRACT(ISODOW FROM week_start) = 1),
    CONSTRAINT sales_weekly_sales_nonneg CHECK (sales >= 0),
    CONSTRAINT sales_weekly_promo_nonneg CHECK (onpromotion >= 0)
);

-- The primary key covers lookups that start with code or store_nbr. These
-- cover the other access paths.
CREATE INDEX products_category_idx       ON products (category_tag);
CREATE INDEX product_allergens_tag_idx   ON product_allergens (tag);   -- "which products contain X"
CREATE INDEX sales_weekly_family_week_idx ON sales_weekly (family, week_start);