-- Staging table: holds the raw Open Food Facts products exactly as downloaded.
-- The real schema will be designed separately and filled from this table.
create table if not exists raw_off_products (
    code         text primary key,                    -- product barcode
    family       text not null,                       -- sales family, e.g. 'DAIRY'
    category_tag text not null,                       -- Open Food Facts category used
    payload      jsonb not null,                      -- the product's JSON
    fetched_at   timestamptz not null default now()   -- when the row was inserted
);
