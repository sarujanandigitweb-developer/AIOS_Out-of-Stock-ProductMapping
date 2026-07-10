# Daily Requirement Document

---

# 1. Metadata Block

| Field | Value |
|-------|-------|
| daily_requirement_submitted_date | 2026-07-06 |
| expected_deadline_date | 2026-07-06 |
| end_user | PH Team |
| expected_roi | Automate PH-specific dashboard generation, upload, and validation to eliminate manual effort and improve delivery accuracy |
| developer | Sarujanan |
| project | Portfolio Stock Level Dashboard |
| project_code | PSLD |
| phase | Phase-01 – PH Individual Dashboard Automation |
| requirement_id | REQ-01 |
| deliverable_id | REQ-01-D02 |
| blos_keys | Preserve existing dashboard business logic while generating individual PH dashboards automatically |
| domain | Inventory – Amazon – Portfolio Stock Dashboard |
| planned_benefits | Automatically generate individual HTML dashboards for each Portfolio Holder. Automatically upload generated dashboards to the PostgreSQL database. Automatically validate generated dashboards before delivery. Reduce manual dashboard generation and validation effort. |

---

# 2. Today Requirement Block

## 2.1 Today Requirement

### Task Name

Portfolio Holder Individual Dashboard Automation

---

### Business Purpose

Develop an automated workflow to generate a separate HTML dashboard for each Portfolio Holder (PH), upload the generated dashboard to a PostgreSQL table, and automatically validate the generated output before delivering it to the PH Team.

---

### Source Information

**Source System**

* Company PostgreSQL Database
* Portfolio Stock Level Dashboard

**Source Components**

* stock_dashboard.html
* refresh_stock_dashboard.py
* dashboard_queries.sql

---

### Filter Conditions

* Portfolio Holder (PH)
* Amazon Marketplace
* Active Product Records
* Existing Dashboard Business Rules
* Valid Dashboard Data Only

---

### Required Data Output

| Field | Purpose |
|-------|---------|
| Portfolio Holder | Generate individual dashboard |
| SKU | Product identification |
| Product Name | Display information |
| Current Stock | Inventory monitoring |
| Days Remaining | Stock forecasting |
| Dashboard Status | Inventory status |
| Recommendation | Suggested business action |
| Last Updated | Dashboard refresh timestamp |

---

# 3. Business Logic Block

## Purpose

Maintain the existing Stock Dashboard business logic while automatically generating an individual dashboard for every Portfolio Holder.

## Business Rules

* Generate one HTML dashboard per Portfolio Holder.
* Preserve existing dashboard layout and styling.
* Preserve all calculations and status logic.
* Preserve summary card calculations.
* Filter data only for the respective Portfolio Holder.
* Automatically upload the generated dashboard into the PostgreSQL table.
* Automatically validate the uploaded dashboard against the generated HTML.
* Report validation status before delivery.
* Do not modify existing dashboard business rules.

---

# 4. Data Enrichment Block

## Purpose

Collect all required Portfolio Holder dashboard data and prepare it for automated HTML generation and PostgreSQL storage.

## Source

Company PostgreSQL Database

| Field | Reason |
|-------|--------|
| Portfolio Holder | Dashboard ownership |
| SKU | Product identification |
| Product Name | Display information |
| Marketplace | Marketplace grouping |
| Current Stock | Inventory status |
| Days Remaining | Stock forecast |
| Dashboard Status | Business rule output |
| Recommendation | Suggested action |
| Summary Statistics | Dashboard summary cards |
| Last Updated | Dashboard refresh time |
| Generated HTML | Individual PH dashboard |
| Validation Result | Dashboard verification status |

---

# 5. Expected Deliverables

* Generate an individual HTML dashboard for each Portfolio Holder.
* Automatically create dashboards using the existing Stock Dashboard template.
* Upload generated HTML dashboards into the PostgreSQL table.
* Validate uploaded dashboards against the generated HTML.
* Produce a validation report confirming successful generation and upload.
* Ensure all generated dashboards preserve the existing business logic and appearance.

---

# 6. Validation Criteria

* One HTML dashboard generated for every Portfolio Holder.
* Dashboard layout remains unchanged.
* Business logic remains unchanged.
* Summary cards display correct values.
* Portfolio Holder data is correctly filtered.
* Generated dashboard successfully uploaded to PostgreSQL.
* Validation confirms uploaded dashboard matches the generated HTML.
* No duplicate Portfolio Holder dashboards are created.
* All automation steps complete successfully.
