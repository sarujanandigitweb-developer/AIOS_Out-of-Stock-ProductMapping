-- =============================================================================
-- dashboard_queries.sql
-- Reproduces the Stock Dashboard data pipeline against the company PostgreSQL
-- (database: order_management_copy, schema: public).
--
-- This is the SAME business logic as the original db_sync.py + dashboard_server.py:
--   * stock          <- location_wise_inv_stock            (as in db_sync.sync_location_wise_inv_stock)
--   * sales velocity <- order_transaction (sales, 30d)     (as in db_sync.sync_order_item_info + velocity CTE)
--   * product/title  <- listing_data WHERE amazon          (as in db_sync.sync_ebay_products / _titles)
--   * portfolio holder <- order_transaction.user_name      (the category owner; = db_sync ph_mapping)
--   * inclusion rule : stock  ∩  holder  ∩  amazon listing (db_sync.py:1023 all_skus intersection)
--
-- The query below returns ONE row per SKU with the raw components. The Python
-- refresher (refresh_stock_dashboard.py) then reproduces db_sync.sync_dashboard_cache()
-- exactly to derive, PER (sku, location=UK/US/Germany/ALL):
--     Product Table   : sku, product_name, platform, stock, avg_per_day, days_remaining, status, holder
--     Summary Cards    : COUNT per status  (CRITICAL/LOW/HEALTHY/OVERSTOCKED/NO DATA/TOTAL)
--     Marketplace Summary : the same status counts, per location card
--     Portfolio Holders: COUNT + critical-count per holder
--     Status Counts    : same as Summary Cards
-- (identical to dashboard_server.api_all_summary()'s GROUP BYs over dashboard_cache).
--
-- Parsed by the refresher via the "-- @query: <name>" tags below.
-- =============================================================================


-- @query: base_product_dataset
-- One row per effective SKU that has stock (UK/US/Germany) AND a portfolio holder
-- AND an active Amazon listing. Columns feed every dashboard dataset above.
WITH
-- ---- Stock: warehouse inventory per location (Product Table: Stock column) ----
stock AS (
    SELECT trim(sku) AS sku,
           COALESCE(SUM(stock) FILTER (WHERE location = 'UK'),      0)::int AS uk,
           COALESCE(SUM(stock) FILTER (WHERE location = 'US'),      0)::int AS us,
           COALESCE(SUM(stock) FILTER (WHERE location = 'Germany'), 0)::int AS de,
           COALESCE(SUM(stock),                                     0)::int AS total
    FROM   location_wise_inv_stock
    WHERE  location IN ('UK','US','Germany')
    GROUP  BY trim(sku)
),
-- ---- Sales velocity: units sold in last 7/14/30 days (drives Avg/Day + Status) ----
vel AS (
    SELECT trim(sku) AS sku,
           COALESCE(SUM(quantity) FILTER (WHERE order_date >= CURRENT_DATE - INTERVAL '7 days'),  0)::int AS s7,
           COALESCE(SUM(quantity) FILTER (WHERE order_date >= CURRENT_DATE - INTERVAL '14 days'), 0)::int AS s14,
           COALESCE(SUM(quantity) FILTER (WHERE order_date >= CURRENT_DATE - INTERVAL '30 days'), 0)::int AS s30
    FROM   order_transaction
    WHERE  order_date >= CURRENT_DATE - INTERVAL '30 days'
    GROUP  BY trim(sku)
),
-- ---- Portfolio holder: the category owner per SKU (Portfolio Holders + Holder column) ----
--      Excludes NULL/empty owners  ->  guarantees NO "Unassigned PH" reaches the dashboard.
holder AS (
    SELECT sku, user_name FROM (
        SELECT trim(sku) AS sku, user_name,
               row_number() OVER (PARTITION BY trim(sku) ORDER BY count(*) DESC, user_name) AS rn
        FROM   order_transaction
        WHERE  user_name IS NOT NULL AND trim(user_name) <> ''
        GROUP  BY trim(sku), user_name
    ) z WHERE rn = 1
),
-- ---- Product listing: AMAZON ONLY (Product Name, Platform, ASIN) ----
--      lower(which_channel_name)='amazon'  ->  eBay / Shopify / b&q are excluded.
prod AS (
    SELECT effective_sku, which_channel_name AS platform, ref_id AS item_id, title AS gtitle FROM (
        SELECT COALESCE(NULLIF(TRIM(mapped_sku),''), TRIM(sku)) AS effective_sku,
               lower(which_channel_name) AS which_channel_name, ref_id, title,
               row_number() OVER (
                   PARTITION BY COALESCE(NULLIF(TRIM(mapped_sku),''), TRIM(sku))
                   ORDER BY (title IS NULL), (title = ''), length(title) DESC
               ) AS rn
        FROM   listing_data
        WHERE  lower(which_channel_name) = 'amazon'
          AND  COALESCE(NULLIF(TRIM(mapped_sku),''), TRIM(sku)) <> ''
    ) z WHERE rn = 1
),
-- ---- Per-site titles: language-correct product name per marketplace ----
titles AS (
    SELECT effective_sku,
           MAX(title) FILTER (WHERE market_place = 'UK')      AS uk_title,
           MAX(title) FILTER (WHERE market_place = 'US')      AS us_title,
           MAX(title) FILTER (WHERE market_place = 'Germany') AS de_title
    FROM (
        SELECT COALESCE(NULLIF(TRIM(mapped_sku),''), TRIM(sku)) AS effective_sku, market_place, title,
               row_number() OVER (
                   PARTITION BY COALESCE(NULLIF(TRIM(mapped_sku),''), TRIM(sku)), market_place
                   ORDER BY (title IS NULL), (title = ''), length(title) DESC
               ) AS rn
        FROM   listing_data
        WHERE  lower(which_channel_name) = 'amazon' AND market_place IN ('UK','US','Germany')
          AND  title IS NOT NULL AND TRIM(title) <> ''
    ) z WHERE rn = 1
    GROUP BY effective_sku
)
-- ---- Final base dataset (the dashboard_cache equivalent, pre-computation) ----
SELECT s.sku, s.uk, s.us, s.de, s.total,
       COALESCE(v.s7,0)  AS s7,
       COALESCE(v.s14,0) AS s14,
       COALESCE(v.s30,0) AS s30,
       p.platform, p.item_id, p.gtitle,
       t.uk_title, t.us_title, t.de_title,
       h.user_name AS holder_raw
FROM       stock  s
JOIN       holder h ON h.sku = s.sku            -- inclusion: must have a holder
JOIN       prod   p ON p.effective_sku = s.sku  -- inclusion: must have an Amazon listing
LEFT JOIN  vel    v ON v.sku = s.sku
LEFT JOIN  titles t ON t.effective_sku = s.sku;


-- @query: updated_at
-- Data freshness timestamp shown in the dashboard header ("Updated HH:MM").
SELECT to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS updated_at;
