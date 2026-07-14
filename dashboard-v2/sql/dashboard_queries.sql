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


-- =============================================================================
-- DASHBOARD V2 — REMAP INTEGRATION
-- Faithful reproduction of scripts/remap_server.py REMAP_QUERY and the
-- /api/product-detail query, adapted to order_management_copy (public schema).
-- Legacy source  ->  company-DB source:
--   location_wise_inv_stock            -> same table
--   order_item_info + orders (velocity)-> order_transaction (as in V1 base query)
--   ph_mapping (holder)                -> order_transaction.user_name (as in V1)
--   ebay_products (title/asin/image)   -> listing_data (amazon)
--   ebay_product_titles (per-site)     -> listing_data rows per market_place
--   amazon_variants (parent_sku/color) -> variation_product JOIN listing_data(id=child_id)
--   dashboard_cache (status/stock)     -> computed inline (same thresholds as V1/db_sync)
-- Thresholds are IDENTICAL to the legacy: OUT_OF_STOCK<=5, MIN_ALT_STOCK>10,
-- status days CRITICAL<=7 / LOW<=21 / HEALTHY<=90, velocity waterfall 7/14/30>=7.
-- Parameters (psycopg2): %(location)s, %(oos)s (=5), %(min_alt)s (=10).
-- =============================================================================

-- @query: t_av_build
-- Amazon variant hierarchy = the amazon_variants table of db_sync.py, rebuilt from
-- public.listing_data (which now carries parent_sku + selected_variations + listing_url).
--
-- This reproduces db_sync.sync_amazon_variants() EXACTLY, including its deduplication,
-- because a SKU can legitimately sit under SEVERAL parent_sku families (10,683 SKUs do;
-- one sits under 44). Picking the wrong family would pull siblings from the wrong product.
--
--   source filter : which_channel_name='amazon' AND is_deleted=0 AND is_ended=0
--                   AND parent_sku <> '' AND mapped_sku <> ''      (db_sync:350-351, 617-629)
--   colour        : selected_variations JSON -> the element whose name='color'  (db_sync:696-706)
--   ONE row per mapped_sku, lowest score wins  (db_sync:709-727):
--       score = (site_rank, -same_parts_siblings, has_color)
--       site_rank            : UK=0, US=1, Germany=2, Ireland=9, other=5   (db_sync:656)
--       same_parts_siblings  : # of UK single-unit members of (parent_sku, parts),
--                              multipacks (\d+PK) excluded so bundle families cannot beat
--                              the correct single-unit family              (db_sync:662-679)
--       has_color            : 0 if a colour was parsed, else 1 (tiebreak) (db_sync:714)
CREATE TEMP TABLE t_av ON COMMIT DROP AS
WITH amz AS (
    SELECT COALESCE(NULLIF(TRIM(mapped_sku),''), TRIM(sku)) AS mapped_sku,
           TRIM(parent_sku)                                 AS parent_sku,
           COALESCE(ref_id,'')                              AS asin,
           market_place,
           -- colour from the selected_variations JSON: [{"name":"color","value":"..."}]
           COALESCE((
             SELECT TRIM(e->>'value')
             FROM jsonb_array_elements(
                    CASE WHEN selected_variations ~ '^\s*\[' THEN selected_variations::jsonb ELSE '[]'::jsonb END
                  ) AS e
             WHERE lower(e->>'name') = 'color' AND NULLIF(TRIM(e->>'value'),'') IS NOT NULL
             LIMIT 1), '')                                  AS color
    FROM listing_data
    WHERE lower(which_channel_name) = 'amazon'
      AND is_deleted = 0 AND is_ended = 0
      AND parent_sku IS NOT NULL AND TRIM(parent_sku) <> ''
      AND COALESCE(NULLIF(TRIM(mapped_sku),''), TRIM(sku)) <> ''
),
scored AS (
    SELECT mapped_sku, parent_sku, asin, color, market_place,
           CASE market_place WHEN 'UK' THEN 0 WHEN 'US' THEN 1
                             WHEN 'Germany' THEN 2 WHEN 'Ireland' THEN 9 ELSE 5 END AS site_rank,
           array_length(string_to_array(mapped_sku,'+'),1)                          AS parts,
           CASE WHEN color <> '' THEN 0 ELSE 1 END                                  AS has_color
    FROM amz
),
-- UK single-unit members per (parent_sku, parts) — multipacks excluded (db_sync:662-679)
family_parts_count AS (
    SELECT parent_sku, parts, count(DISTINCT mapped_sku) AS n
    FROM scored
    WHERE site_rank = 0 AND upper(mapped_sku) !~ '\d+PK'
    GROUP BY parent_sku, parts
)
SELECT mapped_sku, parent_sku, asin, color FROM (
    SELECT s.mapped_sku, s.parent_sku, s.asin, s.color,
           row_number() OVER (
             PARTITION BY s.mapped_sku
             ORDER BY s.site_rank ASC,                       -- 1. UK beats Ireland/other
                      COALESCE(f.n,0) DESC,                  -- 2. most same-parts siblings
                      s.has_color ASC,                       -- 3. has colour
                      s.parent_sku                           -- deterministic tiebreak
           ) AS rn
    FROM scored s
    LEFT JOIN family_parts_count f
           ON f.parent_sku = s.parent_sku AND f.parts = s.parts
) z WHERE rn = 1;
CREATE INDEX ON t_av (mapped_sku);
CREATE INDEX ON t_av (parent_sku);


-- @query: remap_dataset
WITH
-- t_base (the already-loaded base dataset, staged by refresh_stock_dashboard.py) and
-- t_av (amazon variant hierarchy) are TEMP tables built ONCE per run — so this query
-- does NOT re-scan order_transaction / location_wise_inv_stock per location. Same logic
-- and thresholds as the legacy REMAP_QUERY; only the (already-computed) source is reused.
loc_stock AS (
    SELECT sku, (CASE %(location)s WHEN 'UK' THEN uk WHEN 'US' THEN us ELSE de END)::int AS total_stock
    FROM t_base
),
sku_dash AS (
    SELECT b.sku, ls.total_stock,
           CASE WHEN b.s7>=7 THEN round(b.s7/7.0,2)
                WHEN b.s14>=7 THEN round(b.s14/14.0,2)
                WHEN b.s30>=7 THEN round(b.s30/30.0,2) ELSE 0 END AS avg_per_day,
           b.holder_raw AS holder_name, b.item_id,
           b.gtitle, b.uk_title, b.us_title, b.de_title
    FROM t_base b JOIN loc_stock ls ON ls.sku=b.sku
),
sku_st AS (
    SELECT sku, total_stock, avg_per_day, holder_name, item_id,
           gtitle, uk_title, us_title, de_title,
           CASE WHEN avg_per_day=0 THEN 'NO DATA'
                WHEN floor(total_stock/avg_per_day)<=7  THEN 'CRITICAL'
                WHEN floor(total_stock/avg_per_day)<=21 THEN 'LOW'
                WHEN floor(total_stock/avg_per_day)<=90 THEN 'HEALTHY'
                ELSE 'OVERSTOCKED' END AS dash_status
    FROM sku_dash
),
-- per-SKU colour signature for the P0 "Sir's method": strip trailing 2-char uppercase
-- colour code from each '+'-delimited component; siblings share base_sig + parts.
sku_sig AS (
    SELECT sku, count(*) AS parts, string_agg(base,'+' ORDER BY ord) AS base_sig, bool_or(is_color) AS has_color
    FROM (SELECT b.sku, comp.ord,
               CASE WHEN length(comp.part)>=3 AND right(comp.part,2) ~ '^[A-Z]{2}$'
                    THEN left(comp.part,length(comp.part)-2) ELSE comp.part END AS base,
               (length(comp.part)>=3 AND right(comp.part,2) ~ '^[A-Z]{2}$') AS is_color
          FROM t_base b, LATERAL unnest(string_to_array(b.sku,'+')) WITH ORDINALITY AS comp(part,ord)) x
    GROUP BY sku
),
oos AS (
    -- product_name: location-aware title, identical chain to db_sync.get_title() and the
    -- COALESCE(ept_loc, ept_uk, ept_us, ep.title) in remap_server.py. Never "longest title".
    --   UK/ALL  -> uk -> us -> de -> global
    --   US      -> us -> uk -> de -> global
    --   Germany -> de -> uk -> us -> global
    SELECT d.sku, d.total_stock, d.avg_per_day, d.dash_status, d.holder_name,
           av.parent_sku, av.asin AS current_asin, av.color AS current_color,
           CASE %(location)s
             WHEN 'US'      THEN COALESCE(NULLIF(TRIM(d.us_title),''),NULLIF(TRIM(d.uk_title),''),NULLIF(TRIM(d.de_title),''),NULLIF(TRIM(d.gtitle),''))
             WHEN 'Germany' THEN COALESCE(NULLIF(TRIM(d.de_title),''),NULLIF(TRIM(d.uk_title),''),NULLIF(TRIM(d.us_title),''),NULLIF(TRIM(d.gtitle),''))
             ELSE                COALESCE(NULLIF(TRIM(d.uk_title),''),NULLIF(TRIM(d.us_title),''),NULLIF(TRIM(d.de_title),''),NULLIF(TRIM(d.gtitle),''))
           END AS product_name
    FROM sku_st d
    LEFT JOIN t_av av ON av.mapped_sku=d.sku
    WHERE d.holder_name IS NOT NULL AND d.holder_name <> '' AND d.holder_name <> 'UNASSIGNED'
      AND ( d.dash_status='CRITICAL' OR (d.dash_status='NO DATA' AND d.total_stock <= %(oos)s) )
),
-- P0 colour-variant sibling (primary path; no parent_sku needed)
p0 AS (
    SELECT o.sku AS oos_sku, csig.sku AS variant_sku, cs.total_stock AS variant_stock,
           cav.color AS variant_color, cav.asin AS variant_asin,
           CASE %(location)s
             WHEN 'US'      THEN COALESCE(NULLIF(TRIM(cb.us_title),''),NULLIF(TRIM(cb.uk_title),''),NULLIF(TRIM(cb.de_title),''),NULLIF(TRIM(cb.gtitle),''))
             WHEN 'Germany' THEN COALESCE(NULLIF(TRIM(cb.de_title),''),NULLIF(TRIM(cb.uk_title),''),NULLIF(TRIM(cb.us_title),''),NULLIF(TRIM(cb.gtitle),''))
             ELSE                COALESCE(NULLIF(TRIM(cb.uk_title),''),NULLIF(TRIM(cb.us_title),''),NULLIF(TRIM(cb.de_title),''),NULLIF(TRIM(cb.gtitle),''))
           END AS variant_name,
           row_number() OVER (PARTITION BY o.sku ORDER BY cs.total_stock DESC, csig.sku) AS rn
    FROM oos o
    JOIN sku_sig osig ON osig.sku=o.sku AND osig.has_color
    JOIN sku_sig csig ON csig.base_sig=osig.base_sig AND csig.parts=osig.parts AND csig.sku<>o.sku
    JOIN loc_stock cs ON cs.sku=csig.sku AND cs.total_stock > %(min_alt)s
    JOIN t_base cb ON cb.sku=csig.sku AND cb.holder_raw=o.holder_name
    LEFT JOIN t_av cav ON cav.mapped_sku=csig.sku
),
best_color AS (SELECT * FROM p0 WHERE rn=1),
-- P1/P2/P3 parent_sku siblings (same holder, in stock)
siblings AS (
    SELECT o.sku AS oos_sku, o.parent_sku, sav.mapped_sku AS sibling_sku, ls2.total_stock AS sibling_stock,
           sav.color AS sibling_color, sav.asin AS sibling_asin,
           CASE %(location)s
             WHEN 'US'      THEN COALESCE(NULLIF(TRIM(sb.us_title),''),NULLIF(TRIM(sb.uk_title),''),NULLIF(TRIM(sb.de_title),''),NULLIF(TRIM(sb.gtitle),''))
             WHEN 'Germany' THEN COALESCE(NULLIF(TRIM(sb.de_title),''),NULLIF(TRIM(sb.uk_title),''),NULLIF(TRIM(sb.us_title),''),NULLIF(TRIM(sb.gtitle),''))
             ELSE                COALESCE(NULLIF(TRIM(sb.uk_title),''),NULLIF(TRIM(sb.us_title),''),NULLIF(TRIM(sb.de_title),''),NULLIF(TRIM(sb.gtitle),''))
           END AS sibling_name,
           split_part(sav.mapped_sku,'+',1) AS sibling_base,
           array_length(string_to_array(sav.mapped_sku,'+'),1) AS sibling_parts
    FROM oos o
    JOIN t_av sav ON sav.parent_sku=o.parent_sku AND sav.mapped_sku<>o.sku
    JOIN loc_stock ls2 ON ls2.sku=sav.mapped_sku AND ls2.total_stock > %(min_alt)s
    JOIN t_base sb ON sb.sku=sav.mapped_sku AND sb.holder_raw=o.holder_name
    WHERE o.parent_sku IS NOT NULL
),
oos_sig AS (SELECT o.sku, split_part(o.sku,'+',1) AS base, array_length(string_to_array(o.sku,'+'),1) AS parts FROM oos o),
p1 AS (SELECT DISTINCT ON (s.oos_sku) s.* FROM siblings s JOIN oos_sig os ON os.sku=s.oos_sku
        AND s.sibling_base=os.base AND s.sibling_parts=os.parts ORDER BY s.oos_sku, s.sibling_stock DESC),
p2 AS (SELECT DISTINCT ON (s.oos_sku) s.* FROM siblings s JOIN oos_sig os ON os.sku=s.oos_sku
        AND s.sibling_parts=os.parts ORDER BY s.oos_sku, s.sibling_stock DESC),
p3 AS (SELECT DISTINCT ON (oos_sku) * FROM siblings ORDER BY oos_sku, sibling_stock DESC)
SELECT o.sku AS out_of_stock_sku, o.total_stock AS current_stock, o.avg_per_day,
       o.dash_status AS dashboard_status, o.product_name,
       o.current_asin, o.current_color, o.holder_name, o.parent_sku,
       COALESCE(bc.variant_sku,   p1.sibling_sku,   p2.sibling_sku,   p3.sibling_sku)   AS suggested_sku,
       COALESCE(bc.variant_stock, p1.sibling_stock, p2.sibling_stock, p3.sibling_stock) AS suggested_stock,
       COALESCE(bc.variant_color, p1.sibling_color, p2.sibling_color, p3.sibling_color) AS suggested_color,
       COALESCE(bc.variant_asin,  p1.sibling_asin,  p2.sibling_asin,  p3.sibling_asin)  AS suggested_asin,
       COALESCE(bc.variant_name,  p1.sibling_name,  p2.sibling_name,  p3.sibling_name)  AS suggested_name,
       CASE WHEN COALESCE(bc.variant_sku,p1.sibling_sku,p2.sibling_sku,p3.sibling_sku) IS NULL
            THEN 'NO_ALTERNATIVE' ELSE 'REMAP_AVAILABLE' END AS remap_status
FROM oos o
LEFT JOIN best_color bc ON bc.oos_sku=o.sku
LEFT JOIN p1 ON p1.oos_sku=o.sku
LEFT JOIN p2 ON p2.oos_sku=o.sku
LEFT JOIN p3 ON p3.oos_sku=o.sku
ORDER BY (CASE WHEN o.dash_status='CRITICAL' THEN 0 ELSE 1 END), o.total_stock ASC, o.holder_name ASC;


-- @query: product_detail_dataset
-- Product Detail popup data (reproduces product_detail_card.py / api/product-detail),
-- restricted to the SKUs that appear in the remap tables (passed as %(skus)s = text[]).
--   image/title/asin/price/status/desc -> listing_data (amazon, best per market)
--   bullet points                      -> bullet_points (product_id = listing_data.id)
--   stock by location + velocity + holder as in the dashboard.
--
-- IMPORTANT: a SKU has one Amazon listing_data row PER MARKETPLACE, and the fields are
-- NOT all populated on the same row (e.g. PCSN230FG: the Poland row has the longest title
-- but no description/bullets; only the UK row carries them). So each field is picked from
-- the row that ACTUALLY HAS IT via its own ranking (rn_title / rn_img / rn_desc / rn_bp),
-- never from a single "best" row. Ranks put non-empty values first, then the longest.
SELECT ld.effective_sku AS sku,
       -- Titles: the SAME four columns the stock dashboard uses (t_base / base_product_dataset).
       -- The location-aware pick (loc -> UK -> US -> DE -> global) happens at render time,
       -- because one Product-Detail record serves every marketplace. No MAX(title)/longest-title.
       b.gtitle, b.uk_title, b.us_title, b.de_title,
       ld.asin, ld.main_image_url AS image_url, ld.price, ld.currency,
       ld.status, ld.product_description AS description, ld.which_channel_name AS channel,
       ld.uk_asin, ld.us_asin, ld.de_asin,
       ld.uk_listing_url, ld.us_listing_url, ld.de_listing_url, ld.listing_url,
       ld.variations, ld.sub_images,
       COALESCE(b.uk,0) AS uk_stock, COALESCE(b.us,0) AS us_stock,
       COALESCE(b.de,0) AS de_stock, COALESCE(b.total,0) AS total_stock,
       COALESCE(b.s7,0) AS sold_7d, COALESCE(b.s30,0) AS sold_30d,
       b.holder_raw AS holder,
       bp.points AS bullet_points
FROM (
    SELECT effective_sku,
           MAX(ref_id)         FILTER (WHERE rn=1)  AS asin,
           MAX(main_image_url) FILTER (WHERE rn_img=1) AS main_image_url,
           MAX(price)          FILTER (WHERE rn_price=1) AS price,
           MAX(currency)       FILTER (WHERE rn_price=1) AS currency,
           MAX(status)         FILTER (WHERE rn=1)  AS status,
           MAX(product_description) FILTER (WHERE rn_desc=1) AS product_description,
           MAX(which_channel_name)  FILTER (WHERE rn=1) AS which_channel_name,
           MAX(ref_id) FILTER (WHERE market_place='UK')      AS uk_asin,
           MAX(ref_id) FILTER (WHERE market_place='US')      AS us_asin,
           MAX(ref_id) FILTER (WHERE market_place='Germany') AS de_asin,
           -- listing_url is now a real column: keep the per-site URL, as
           -- product_detail_card.py does with COALESCE(ept_loc, ept_uk, ept_us, ep.listing_url)
           MAX(listing_url) FILTER (WHERE market_place='UK')      AS uk_listing_url,
           MAX(listing_url) FILTER (WHERE market_place='US')      AS us_listing_url,
           MAX(listing_url) FILTER (WHERE market_place='Germany') AS de_listing_url,
           MAX(listing_url) FILTER (WHERE rn=1)                   AS listing_url,
           -- colour / variations for the card's variation chips (selected_variations JSON)
           MAX(variations)  FILTER (WHERE rn_var=1)               AS variations,
           -- image gallery: the SKU's other distinct product images (no product_sub_images
           -- table exists and image_id/image_pos/img_type/alt_text are entirely NULL, so the
           -- gallery is built from the distinct main_image_url of the SKU's other listings)
           (ARRAY_REMOVE(ARRAY_AGG(DISTINCT main_image_url) FILTER (
                WHERE main_image_url IS NOT NULL AND main_image_url <> ''), NULL)) AS sub_images,
           MIN(id)     FILTER (WHERE rn_bp=1)       AS listing_id
    FROM (
        SELECT COALESCE(NULLIF(TRIM(l.mapped_sku),''),TRIM(l.sku)) AS effective_sku,
               l.id, l.ref_id, l.title, l.main_image_url, l.price, l.currency, l.status,
               l.product_description, l.which_channel_name, l.market_place, l.listing_url,
               NULLIF(TRIM(l.selected_variations),'') AS variations,
               row_number() OVER (PARTITION BY COALESCE(NULLIF(TRIM(l.mapped_sku),''),TRIM(l.sku))
                                  ORDER BY (l.selected_variations IS NULL),
                                           (TRIM(COALESCE(l.selected_variations,'')) IN ('','[]','""')),
                                           CASE l.market_place WHEN 'UK' THEN 0 WHEN 'US' THEN 1
                                                               WHEN 'Germany' THEN 2 ELSE 3 END, l.id) AS rn_var,
               -- title/asin/status/channel: prefer the UK -> US -> Germany listing (as
               -- product_detail_card.py does with COALESCE(ept_loc, ept_uk, ept_us, ep)),
               -- otherwise the longest title. Without this a foreign-market row (e.g. Poland)
               -- wins on title length and the card shows a non-English title.
               row_number() OVER (PARTITION BY COALESCE(NULLIF(TRIM(l.mapped_sku),''),TRIM(l.sku))
                                  ORDER BY CASE l.market_place WHEN 'UK' THEN 0 WHEN 'US' THEN 1
                                                               WHEN 'Germany' THEN 2 ELSE 3 END,
                                           (l.title IS NULL),(l.title=''),length(l.title) DESC, l.id) AS rn,
               row_number() OVER (PARTITION BY COALESCE(NULLIF(TRIM(l.mapped_sku),''),TRIM(l.sku))
                                  ORDER BY (l.main_image_url IS NULL),(l.main_image_url=''),length(l.main_image_url) DESC, l.id) AS rn_img,
               -- description: take it from a row that actually HAS one (longest wins)
               row_number() OVER (PARTITION BY COALESCE(NULLIF(TRIM(l.mapped_sku),''),TRIM(l.sku))
                                  ORDER BY (l.product_description IS NULL),(l.product_description=''),
                                           length(l.product_description) DESC, l.id) AS rn_desc,
               -- price/currency: take them from a row that actually HAS a price
               row_number() OVER (PARTITION BY COALESCE(NULLIF(TRIM(l.mapped_sku),''),TRIM(l.sku))
                                  ORDER BY (l.price IS NULL),(l.price<=0), l.id) AS rn_price,
               -- bullet points: take them from the listing row that actually HAS bullets
               row_number() OVER (PARTITION BY COALESCE(NULLIF(TRIM(l.mapped_sku),''),TRIM(l.sku))
                                  ORDER BY COALESCE(bpc.n,0) DESC, l.id) AS rn_bp
        FROM listing_data l
        LEFT JOIN (SELECT product_id, count(*) AS n FROM bullet_points
                   WHERE lower(which_channel)='amazon' GROUP BY product_id) bpc ON bpc.product_id = l.id
        WHERE lower(l.which_channel_name)='amazon'
          AND COALESCE(NULLIF(TRIM(l.mapped_sku),''),TRIM(l.sku)) = ANY(%(skus)s)
    ) z GROUP BY effective_sku
) ld
LEFT JOIN t_base b ON b.sku=ld.effective_sku
LEFT JOIN (
    SELECT product_id, string_agg(points, '|~|' ORDER BY view_order) AS points
    FROM bullet_points WHERE lower(which_channel)='amazon' GROUP BY product_id) bp ON bp.product_id=ld.listing_id;
