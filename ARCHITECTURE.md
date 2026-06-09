# ARCHITECTURE — LEDs One Stock & Remap (OSPM)

> Component interactions and data relationships. The canonical schema, sync table,
> and API list live in **[README.md](README.md)** — this file does not repeat them;
> it shows how the pieces fit together. Evidence: [`docs/evidence/`](docs/evidence/).

---

## Component interaction

```
                    ┌─────────────────────────────────────────┐
   remote MySQL     │  centralizer / listing_management /      │
   149.28.134.54    │  order_management   (READ-ONLY source)   │
        :3307       └───────────────────┬─────────────────────┘
                                        │  reads MySQL — ONLY component allowed to
                                        ▼
                            ┌───────────────────────┐
                            │  db_sync.py  (ETL)     │  every 20 min · OpenClaw cron
                            │  ~10 tables, sequenced │
                            └───────────┬───────────┘
                                        │  writes
                                        ▼
                    ┌───────────────────────────────────────────┐
   local PostgreSQL │  stock_level  (serving store)             │
                    │  dashboard_cache · ebay_products · …       │
                    └───────┬───────────────┬───────────────────┘
                            │ reads (PG-only)│
              ┌─────────────┘                └──────────────┐
              ▼                                              ▼
   ┌────────────────────┐  imports        ┌──────────────────────────┐
   │ dashboard_server.py│◄────────────────│ remap_server.py          │
   │  /  + /api/*       │  on demand      │ /remap + remap/detail API│
   │  proxy routes      │────────────────►│ REMAP_QUERY (multi-CTE)  │
   └─────────┬──────────┘                 └────────────┬─────────────┘
             │ proxy                                    │ imports
             ▼                                          ▼
        ┌─────────────────────────────────────────────────────┐
        │ product_detail_card.py   /product-detail-card        │
        └─────────────────────────────────────────────────────┘
                            │
                  Cloudflare tunnel → browser (vanilla JS + sessionStorage)
```

`stock_dashboard_writer.py` is an optional side-path: PostgreSQL → Google Sheets export
(invoked by `deploy/run_dashboard.sh`).

## Architectural invariants

- **One reader of MySQL.** Only `db_sync.py` touches MySQL. Every web read is
  PostgreSQL-only (D03 DECISION-01).
- **Dashboard is the source of truth for status.** `remap_server.py` consumes
  `dashboard_status` / `days_remaining`; it never re-derives classification (D04).
- **`effective_sku` everywhere.** `mapped_sku` if present, else `sku` — applied across
  sync functions (D07/D08). All joins key on it.
- **Counts come from the master table.** `ebay_products` is never filtered by site;
  `ebay_product_titles` is a display-only `LEFT JOIN` (D05).

## Dashboard architecture
Reads pre-computed `dashboard_cache` (status + `sort_order`). Owns the PG connection
pool, gzip responses, `compute_status()` velocity waterfall, and proxy routes. See
README §Status Classification Logic and §Database Architecture.

## Remap architecture
`REMAP_QUERY` is a multi-CTE pipeline: `loc_stock → av_deduped → oos → siblings → P1/P2/P3 → COALESCE`.
Same-holder JOIN is a hard constraint; parts-count priority orders sibling selection.
See README §Remap Sibling Matching and BUSINESS_RULES §Remap.

## Sync architecture
10 sequential steps; `dashboard_cache` lands at ~66s so the dashboard/remap pages are
fresh before the slower product-detail syncs (bullets, sub-images) finish. Full table
in README §Sync Architecture.

## Database relationships (join keys)

```
ebay_products.mapped_sku (effective_sku)
   ├── ph_mapping.mapped_sku            → holder_name
   ├── location_wise_inv_stock.sku      → stock per location
   ├── dashboard_cache.sku              → status / days / sort_order
   ├── amazon_variants.mapped_sku       → parent_sku (family) for remap siblings
   ├── ebay_product_titles.mapped_sku   → per-site (UK/US/Germany) titles
   ├── product_bullet_points.mapped_sku → detail page
   └── product_sub_images.mapped_sku    → detail page
ebay_products.id = bullet_points.product_id = sub_images.product_id   (MySQL link, D03)
order_item_info.oii_item_sku → velocity windows (7/14/30 day)
```
