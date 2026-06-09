---
date: 2026-06-08
developer: sarujanan
project: LEDs One Operations Stock and Performance Monitor
project_code: ospm
phase: Phase 9 — Remap Engine Logic Fixes + Parent SKU Selection + UI Polish
requirement_id: REQ-01
deliverable_id: D09
status: COMPLETE
evidence_location: /opt/openclaw/stock_level/scripts/
blos_keys_used:
  - REMAP.SIBLING.SAME_HOLDER_ONLY
  - REMAP.SIBLING.PARTS_COUNT_PRIORITY
  - REMAP.SIBLING.BASE_SKU_P1_MATCH
  - REMAP.PARENT_SKU.SITE_PRIORITY_UK_FIRST
  - REMAP.PARENT_SKU.SAME_PARTS_FAMILY_SIZE
  - REMAP.PARENT_SKU.MULTIPACK_EXCLUDED_FROM_COUNT
  - REMAP.PARENT_SKU.NULL_PARENT_PREFERRED_NONULL
  - REMAP.UI.PRODUCT_NAME_TOOLTIP
  - REMAP.UI.METRICS_CARD_STYLE
  - SYNC.AMAZON_VARIANTS.SITE_DEDUP_PRIORITY
  - SYNC.AMAZON_VARIANTS.FAMILY_SIZE_SCORE
hardcoded_thresholds: YES
  - MIN_ALT_STOCK = 10 (sibling must have stock > 10 to be suggested)
  - OUT_OF_STOCK_THRESHOLD = 5 (stock <= 5 qualifies as OOS)
  - SITE_PRIORITY = UK=0, US=1, Germany=2, Ireland=9, other=5
  - MULTIPACK_PATTERN = regex \d+PK (2PK, 3PK, 5PK excluded from family count)
  - PARTS_P1 = same base_sku + same parts count
  - PARTS_P2 = different base_sku + same parts count
  - PARTS_P3 = any sibling (last resort fallback)
three_am_standard: PASS
llm_queryable: YES
company_knowledge_candidate: YES
domain: remap, sku-mapping, product-variants, sync-performance, ui
---

# 08-06-2026 · sarujanan · ospm · REQ-01-D09
# Remap Engine Logic Fixes + Parent SKU Selection + UI Polish

---

## 1. SYSTEM STATE

Before today's work:

- Remap engine suggesting wrong product types — `PLTEBC` (simple lamp, parts=1) getting `PLTERR+WCWYRR+ICST64E27` (combo with bulb, parts=3)
- Remap suggesting cross-holder products — Paulroshan's OOS SKU getting Renuha's sibling (13 cross-holder suggestions confirmed)
- Parent SKU selection non-deterministic — Ireland listings contaminating UK parent_sku groupings
- Multi-pack families (2PK/3PK) winning over correct single-unit families in family size count
- Same base_sku siblings landing in different families because dedup picked wrong row
- Product name truncated at 60 chars — tooltip not showing full name on hover
- Metrics strip cards had minimal styling (2px line only)
- 5,732 SKUs in dashboard_cache across 4 locations
- README.md missing from repository

---

## 2. WHAT CHANGED TODAY

### Change 1 — Same-holder filter in siblings CTE (remap_server.py)

The most critical fix. Remap was suggesting other holders' products to portfolio holders. Business rule: each holder is responsible only for their own SKUs. A holder's OOS product must be remapped to a sibling that belongs to the same holder.

```sql
-- BEFORE: siblings could be ANY holder's product
FROM av_deduped av
JOIN loc_stock ls ON ls.sku = av.mapped_sku
WHERE ls.total_stock > 10

-- AFTER: siblings must belong to SAME holder as OOS product
FROM av_deduped av
JOIN loc_stock ls ON ls.sku = av.mapped_sku
JOIN ph_mapping pm_sib ON pm_sib.mapped_sku = av.mapped_sku
JOIN oos o_ref ON o_ref.parent_sku = av.parent_sku
              AND pm_sib.holder_name = o_ref.holder_name
WHERE ls.total_stock > 10
```

Impact: 13 cross-holder suggestions eliminated. 4 of those now correctly show REMAP_AVAILABLE (same-holder sibling exists). 9 correctly show NO_ALTERNATIVE.

Cross-holder cases confirmed fixed:

| OOS SKU | Holder | Before | After |
|---|---|---|---|
| LSWD360RR+RPR44WH | Utharsika | Renuha's product | LSOL180BM+RPR44WH (Utharsika) |
| LSTL260BI+RPR44WH | Utharsika | Renuha's product | LSDM220GS+RPR44WH (Utharsika) |
| WCLBHE | Paulroshan | Renuha's product | WCRTBR (Paulroshan, stock=193) |
| WCCLWH | Paulroshan | Renuha's product | WCRTBR (Paulroshan, stock=193) |
| PSOS2RROCO | Jubista | Abinayaa's product | NO_ALTERNATIVE |
| PSOS2RGYCH | Jubista | Abinayaa's product | NO_ALTERNATIVE |

### Change 2 — 3-level parts priority in best_sibling CTE (remap_server.py)

Previous logic: ONE best sibling per parent_sku — highest stock wins. This ignored product type entirely. A simple lamp (parts=1) was getting a combo-with-bulb suggestion (parts=3).

New logic: three priority CTEs replacing single best_sibling CTE.

```
P1: same base_sku + same parts count
    e.g. PLTEBC (base=PLTEBC, parts=1) → another PLTEBC parts=1
    Most specific match — same shape, same bundle type

P2: different base_sku + same parts count
    e.g. PLTEBC (parts=1) → PLTERR (parts=1, same lamp type different color)
    Cross-color but same product structure

P3: any sibling with stock > 10 (last resort)
    e.g. PLWEFBC (parts=1, no same-type sibling) → best available in family
```

Final SELECT uses COALESCE(P1 → P2 → P3) for each field. If P1 sibling is the OOS SKU itself, falls to P2 etc.

Result for family DR-S5DS-9I2E after fix:

| OOS SKU | Parts | Before | After |
|---|---|---|---|
| PLTEBC+WCWYBM | 2 | PLTERR+WCWYRR+ICST64E27 (parts=3) | PLTEBS+WCWYBB (parts=2, stock=36) |
| PLTEBC+WCWYBM+ICST64E27 | 3 | PLTERR+WCWYRR+ICST64E27 (parts=3) | PLTERR+WCWYRR+ICST64E27 (parts=3) ✅ |
| PLTEBM+WCWYBM+ICST64E27 | 3 | PLTERR+WCWYRR+ICST64E27 (parts=3) | PLTERR+WCWYRR+ICST64E27 (parts=3) ✅ |

### Change 3 — Product name full text + hover tooltip (remap_server.py)

Product names were truncated at 60 chars in both API response and display. Users had no way to see the full name without clicking Details.

Two sub-fixes:
- API: removed 60-char truncation from `product_name` and `suggested_name` fields
- CSS: added `::after` tooltip using `attr(title)` on `.pc-name` element

```css
.pc-name[title]:hover::after {
  content: attr(title);       /* reads full name from HTML title attribute */
  position: absolute;
  top: calc(100% + 6px);
  background: #1e2d45;
  border: 1px solid var(--line2);
  max-width: 420px;
  white-space: normal;        /* wraps long names */
  z-index: 999;
}
```

### Change 4 — Metrics card improved style (remap_server.py)

Metrics strip cards had only a 2px bottom line. Added left accent bar on active state, larger number size, and better spacing.

```css
/* Added left accent bar */
.metric::before {
  content: "";
  position: absolute;
  top: 0; left: 0; bottom: 0;
  width: 3px;
  background: transparent;
}
.metric.m-crit.active::before  { background: var(--red); }
.metric.m-avail.active::before { background: var(--emerald); }

/* Number size: 1.6rem → 1.75rem with letter-spacing */
.m-val { font-size: 1.75rem; letter-spacing: -0.02em; }

/* Padding: 12px → 14px */
```

### Change 5 — Site priority in amazon_variants dedup (db_sync.py)

Ireland listings were contaminating UK parent_sku groupings. Same physical product had different parent_sku in UK listing vs Ireland listing. Ireland row was sometimes picked by dedup, giving wrong family.

```python
SITE_PRIORITY = {'UK': 0, 'US': 1, 'Germany': 2, 'Ireland': 9}
# Score tuple: (site_rank, -same_parts_siblings, has_color)
# Lower = better → UK always wins over Ireland
```

Confirmed fix:

| SKU | Before | After |
|---|---|---|
| PLHSBM | DT-R9VK-6M7S (Ireland) | OE-9L20-13RT (UK) |
| PLTSBC+ICST64E27 | DT-R9VK-6M7S (Ireland) | DT-R9VK-6M7S (Ireland only) |
| PLTSBM+ICST64E27 | DT-R9VK-6M7S (Ireland) | 3J-IVOI-JL27 (UK) |

### Change 6 — Prefer family with most same-parts single-unit siblings (db_sync.py)

When a product appears in multiple UK families, pick the family that has the most same-parts color variants. This selects the correct product family over accidental groupings.

```python
# Count UK single-unit (non-multipack) members per (family, parts)
family_parts_count[(parent_sku, parts)] += 1

# Score: (site_rank, -same_parts_siblings, has_color)
# More same-parts siblings = lower score = better
```

Example PLTEBC appears in 5 UK families:
```
3J-IVOI-JL27 → 5 parts=1 members → WINS
DR-S5DS-9I2E → 3 parts=1 members
BK-YA9W-69GG → 4 parts=1 members
ME-DB3B-SQY6 → 3 parts=1 members
UR-0P26-3HI0 → 4 parts=1 members
```

### Change 7 — Exclude multi-pack SKUs from family size count (db_sync.py)

Multi-pack families (QF-QQUZ-AKDK) were winning over single-unit families (PH-8N0H-LTM8) because they had more members due to 2PK, 3PK, 5PK variants.

```python
import re as _re
def is_multipack(sku):
    return bool(_re.search(r'\d+PK', sku.upper())) if sku else False

# Skip multi-packs when counting family size
if is_multipack(sku_key):
    continue
```

Result: `LSWD360BM+RPR44WH`, `LSWD360BC+RPR44WH`, `LSWD360BS+RPR44WH` all correctly land in `PH-8N0H-LTM8` alongside `LSWD360RR+RPR44WH`. P1 match works correctly.

### Change 8 — Prefer non-NULL parent_sku in dedup (db_sync.py)

Some products had UK Amazon rows with both NULL and non-NULL parent_sku. Dedup was sometimes picking the NULL row, leaving the product without a family.

```python
# has_parent included in score: 0=has parent (better), 1=no parent
score = (site_rank, -same_parts_siblings, has_parent, has_color)
```

### Change 9 — README.md created

Full project documentation covering architecture, database schema, sync order, API endpoints, remap logic, installation, and manual operations.

---

## 3. POSTGRESQL / DATABASE FINDINGS

### Cross-holder remap count confirmed
```
Before fix: 13 OOS SKUs had cross-holder suggestions, 5 holders affected
After fix: 0 cross-holder suggestions (after sync + restart)

Holders that had cross-holder issues:
  Utharsika (4), Paulroshan (3), Renuha (3), Jubista (2), Shimee (1)
```

### Parent SKU data quality issue identified
Family `PH-8N0H-LTM8` contains multiple product shapes grouped under same parent_sku in MySQL:
```
LSWD360 (Wide Dome 36cm)
LSOL180 (Oval 18cm)
LSCY210 (Cylinder 21cm)
LSDO210 (Dome 21cm)
LSUL220 (Umbrella 22cm)
```
These are different products, not color variants. MySQL source data has incorrect parent_sku grouping. Our P1 (same base_sku match) correctly mitigates this — `LSWD360RR` suggests `LSWD360BM` not `LSOL180BM`.

### SKU dedup score tuple (final)
```python
score = (site_rank, -same_parts_single_unit_count, has_color)
# site_rank:  UK=0, US=1, Germany=2, Ireland=9, other=5
# count:      negated so more siblings = lower score = better
# has_color:  0=has color, 1=no color
```

---

## 4. GAP FOUND

**GAP-01: Location-specific parent_sku not implemented**
Currently amazon_variants stores ONE parent_sku per SKU globally (UK wins). For accurate US and Germany remap, each location should use its own parent_sku.
```
PLTERR UK listing   → parent_sku = DR-S5DS-9I2E → UK siblings correct
PLTERR US listing   → parent_sku = different    → US siblings may be wrong
PLTERR Germany      → parent_sku = FU-K3E2-2F2T → Germany siblings may be wrong
```
Fix: add `location` column to `amazon_variants` — store per-location parent_sku.

**GAP-02: MySQL parent_sku data quality**
Multiple products appear in wrong families in MySQL source data. Ireland listings have different parent_sku than UK listings for same physical product. Our code mitigates this but cannot fully fix source data errors.

**GAP-03: Parts count matching fails for products with no same-type siblings**
`PLWEFBC` (parts=1) has no parts=1 siblings with stock>10 → falls to P3 (any sibling) → suggests `PLWEBS+PHNW1RBS+LDMST64E274` (parts=3, different product type). Correct behaviour given data — no same-type alternative exists.

**GAP-04: Scroll position not restored on back navigation**
Remap page restores state (filters, holder, rows) when navigating back from product detail, but scroll position resets to top.

---

## 5. VALIDATION RULES ADDED OR CHANGED

### Rule 1 — Same-holder remap only
```
FOR EVERY sibling suggestion in remap:
  sibling.holder_name MUST EQUAL oos.holder_name
  If no same-holder sibling with stock > 10 → NO_ALTERNATIVE
  Never suggest another holder's product
```

### Rule 2 — Parts count priority for sibling selection
```
FOR EACH OOS SKU with parent_sku:
  P1: find sibling where base_sku matches AND parts count matches
  P2: find sibling where parts count matches (any base_sku)
  P3: find any sibling with stock > 10 (last resort)
  
  base_sku  = SPLIT_PART(sku, '+', 1)
  parts     = ARRAY_LENGTH(STRING_TO_ARRAY(sku, '+'), 1)
```

### Rule 3 — Parent SKU dedup priority
```
FOR EACH product appearing in multiple families:
  Score = (site_rank, -same_parts_single_unit_count, has_color)
  
  site_rank:
    UK=0 (highest), US=1, Germany=2, Ireland=9 (lowest)
  
  same_parts_single_unit_count:
    Count of UK family members with same parts count
    EXCLUDE multi-pack SKUs (2PK, 3PK, 5PK)
    More same-type members = better family
  
  has_color:
    Row with color data wins over row without
```

### Rule 4 — Multi-pack exclusion
```
Multi-pack SKUs are excluded from family size scoring.
Detection: re.search(r'\d+PK', sku.upper())
Reason: LSWD360BM2PK counts as different product from LSWD360BM
        Bundle families win unfairly if 2PK/3PK variants are counted
```

---

## 6. FAILURE MODES AND EDGE CASES

**FAILURE-01: P1 match returns OOS SKU itself**
If family has only one parts=1 member (the OOS SKU) → P1 finds itself → CASE WHEN p1.sibling_sku != o.sku excludes it → falls to P2.

**FAILURE-02: Same-holder filter produces NO_ALTERNATIVE for products that have cross-family siblings**
`PSOS2RROCO` (Jubista) family `OC-SDJ1-OBR0` has `PHSF2GDTYB` (Abinayaa) as sibling. No Jubista siblings exist in any family with stock>10. Correct: NO_ALTERNATIVE.

**FAILURE-03: Multi-pack detection misses variant SKUs with numbers**
Pattern `\d+PK` catches `2PK`, `3PK`, `5PK`. If a SKU contains a number followed by PK for a different reason, it would be incorrectly excluded. Low risk — naming convention is consistent.

**FAILURE-04: Family size score ties**
If two families have same site_rank and same same-parts count, color tiebreaker decides. If both have color, first row processed wins. Acceptable — both families are equally valid.

**FAILURE-05: siblings CTE JOIN on oos CTE causes cross-join risk**
`JOIN oos o_ref ON o_ref.parent_sku = av.parent_sku` — if one sibling appears in multiple OOS families (shared parent_sku), it may appear multiple times in siblings. `DISTINCT ON (av.mapped_sku)` deduplicates correctly.

---

## 7. DECISIONS MADE TODAY

**DECISION-01: Same-holder is a hard rule, not a preference**
Remapping to another holder's product is operationally wrong. Each holder manages their own portfolio. A holder cannot be told to redirect to a product they do not manage. Hard JOIN enforced in SQL — not a soft filter.

**DECISION-02: Parts count beats stock in sibling selection**
A lower-stock same-type sibling is preferred over a higher-stock wrong-type sibling.
`PLTEBC+WCWYBM` (parts=2) → `PLTEBS+WCWYBB` (parts=2, stock=36) preferred over `PLTERR+WCWYRR+ICST64E27` (parts=3, stock=55).

**DECISION-03: Multi-pack family size excluded but multi-pack siblings can still be suggested**
Multi-packs excluded from family SIZE SCORING only. If a multi-pack is the best same-parts sibling with stock>10 for a holder, it can still be suggested. Exclusion only affects which family wins during parent_sku assignment.

**DECISION-04: Location-specific parent_sku deferred**
US and Germany remap may use UK parent_sku for products with no US/Germany listing. This is accepted for now. Full per-location implementation requires schema change to amazon_variants (add location column). Documented as GAP-01.

---

## 8. COMPANY KNOWLEDGE EXTRACT

### Same-Holder Remap Rule
```
RULE: Remap suggestions must never cross portfolio holder boundaries.
Each holder manages a defined set of SKUs.
Suggesting a sibling from another holder's portfolio is operationally incorrect.

Implementation:
  JOIN ph_mapping pm_sib ON pm_sib.mapped_sku = sibling.mapped_sku
  JOIN oos ON oos.holder_name = pm_sib.holder_name
  This filters siblings to same-holder only at SQL level.

If no same-holder sibling with stock > 10 exists → NO_ALTERNATIVE is correct.
Do not fall back to cross-holder suggestions.
```

### Parts Count Matching for Product Variants
```
SKU structure in LEDs One:
  parts=1: base product         PLTEBC (lamp only)
  parts=2: base + accessory     PLTEBC+WCWYBM (lamp + cage)
  parts=3: base + accessory + bulb  PLTEBC+WCWYBM+ICST64E27

RULE: Always match OOS parts count when finding remap sibling.
  parts=1 OOS → suggest parts=1 sibling first
  parts=2 OOS → suggest parts=2 sibling first
  etc.

base_sku = SPLIT_PART(mapped_sku, '+', 1)
parts    = ARRAY_LENGTH(STRING_TO_ARRAY(mapped_sku, '+'), 1)
```

### Parent SKU Family Selection for Multi-Site Products
```
PROBLEM: Same product has different parent_sku in different country listings.
Ireland listings have different (often wrong) parent_sku vs UK listings.
Multi-pack families (2PK, 3PK) inflate member count, winning over correct families.

RULE for selecting correct parent_sku:
  Score = (site_rank, -same_parts_single_unit_count, has_color)
  
  1. UK listing beats Ireland listing (site_rank)
  2. Family with most same-parts color variants wins (family size)
     — count only single-unit SKUs, exclude 2PK/3PK/5PK
  3. Row with color data wins as tiebreaker
```

---

## 9. LLM STANDARD CHECK

| Check | Status | Note |
|---|---|---|
| Terminology consistent | PASS | parts count, base_sku, same-holder, effective_sku used consistently |
| Business rules explained | PASS | Same-holder rule, parts priority, parent_sku selection all documented |
| Assumptions documented | PASS | Ireland contamination, multi-pack pattern, cross-join risk |
| Edge cases included | PASS | 5 failure modes with impact |
| Evidence referenced | PASS | 13 cross-holder SKUs verified, family data confirmed in PostgreSQL |
| Three-AM standard | PASS | Any developer can continue from this document |
| LLM queryable | PASS | Structured metadata, canonical vocabulary, code patterns |
| Hidden thresholds | NONE | All listed in hardcoded_thresholds |
| Credentials in file | NONE | No credentials |
| BLOS governance flags | YES | GAP-01 through GAP-04 documented |
| Post-change verification | PASS | All remap changes verified with PostgreSQL + MySQL queries |

---

Prepared by: G. Sarujanan
Date: 08 June 2026
File: 08-06-2026__sarujanan__ospm__REQ-01-D09.md
