# REQ-01 — Out-of-Stock Product Mapping Workflow

> Requirement specification for the LEDs One Operations Stock & Performance
> Monitor (OSPM). Source: *Out-of-Stock Product Mapping Workflow — Automation
> Implementation Guide* (e-commerce portfolio inventory optimisation).
> Implemented across deliverables D01–D09 (see [`../evidence/`](../evidence/)).

| | |
|---|---|
| **Requirement ID** | REQ-01 |
| **Project** | Amazon marketplace inventory management & SKU-mapping automation |
| **Duration** | 3 weeks (continuous weekly monitoring) |
| **Audience** | Automation team (technical implementation) |

---

## 1. Objective

Automatically identify out-of-stock ASINs and remap them to available variant SKUs
(colour variations) to prevent sales loss and maintain listing performance.

Goals:
- Avoid traffic loss due to stock-outs.
- Maintain ranking & conversion continuity.
- Enable quick SKU replacement using the same product variants.

## 2. Critical requirements

- Product catalog database access.
- LEDSone dashboard (stock data source).
- SKU mapping logic (variant-based).
- Listing update capability (images + content).
- Historical tracking of SKU mapping changes.

## 3. Prerequisite data sources

| # | Source | Purpose / required fields |
|---|---|---|
| 2.1 | PH ASIN Catalogue (Google Sheet → [`data/PH_ID_2026.xlsx`](../../data/PH_ID_2026.xlsx)) | Master list of PH ASINs and SKU-mapping structure |
| 2.2 | LEDSone Dashboard (internal) | ASIN, SKU, stock quantity, variant (colour); last 30 days |
| 2.3 | Internal product mapping sheet | ASIN, variant SKUs (colour), product similarity grouping |
| 2.4 | Amazon Seller Central API | ASIN, SKU, images, title, bullet points |

## 4. Workflow execution steps

1. **Validate PH ASIN stock data** — match all PH ASINs with stock data; validate
   SKU-level availability → full ASIN+SKU stock-status dataset.
2. **Identify out-of-stock ASINs** — stock ≤ 5 units = out-of-stock risk; flag
   out-of-stock vs low-stock → OOS ASIN list.
3. **Identify alternative SKU mapping** — same product group (colour variation only);
   alternative must have stock > 10 and same design/specs → SKU replacement list.
   *Example:* OOS `PLADBM` (Black) → `PLADBS` (Silver) / `PLADBC` (Copper) / `PLADRR` (Red).
4. **Execute SKU mapping & listing updates** — replace OOS SKU; update images, title
   (if colour mentioned), bullet points → updated ASIN with active in-stock listing.

## 5. Post-update validation
24–48 h after update: verify listing active, stock reflected, image accuracy, monitor
sales recovery → mapping validation report.

## 6. Conditional logic & edge cases

| Case | Condition | Action |
|---|---|---|
| No alternative SKU | No variant available | Flag for manual review |
| Multiple variants | Several colours | Prioritise highest-stock SKU |
| Content mismatch | Colour affects title/images | Mandatory content update |
| Low-stock alternative | Alternative SKU ≤ 5 | Skip and flag |
| High-traffic ASIN | Top performer | Priority mapping |

## 7. Deliverables

- **Daily:** OOS ASIN list, SKU-mapping recommendations, mapping execution log.
- **Weekly:** stock-recovery report, sales-recovery impact, SKU-mapping performance.
- **Monthly:** prevented stock-out losses, SKU-efficiency report, optimisation insights.

---

## 8. How this requirement was implemented

The thresholds in this spec (OOS ≤ 5, alternative > 10) and the variant-mapping
logic are realised in code and recorded authoritatively in
[`../../BUSINESS_RULES.md`](../../BUSINESS_RULES.md). Notable refinements added
during implementation (beyond the original spec):

- **Same-holder constraint** — replacements never cross portfolio-holder boundaries (D09).
- **Parts-count matching** — like-for-like product structure (parts=1/2/3) before stock (D09).
- **Velocity waterfall** — CRITICAL/LOW/HEALTHY/OVERSTOCKED/NO DATA status, not just ≤5 (D01–D02).
- **Per-location remap** — UK/US/Germany evaluated independently (D02).

See [`../../CHANGELOG.md`](../../CHANGELOG.md) for the D01→D09 milestone trail.
