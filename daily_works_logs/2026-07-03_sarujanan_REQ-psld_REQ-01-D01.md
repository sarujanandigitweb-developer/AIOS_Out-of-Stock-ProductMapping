# Daily Requirement Document

---

# 1. Metadata Block

| Field | Value |
|-------|-------|
| daily_requirement_submitted_date | 2026-07-03 |
| expected_deadline_date | 2026-07-03 |
| end_user | PH Team |
| expected_roi | Portable standalone dashboard with embedded company PostgreSQL data, reducing manual preparation time and simplifying dashboard sharing |
| developer | Sarujanan |
| project | Portfolio Stock Level Dashboard |
| project_code | PSLD |
| phase | Phase-01 – MCP Embedded Dashboard Generation |
| requirement_id | REQ-01 |
| deliverable_id | REQ-01-D01 |
| blos_keys | Preserve existing business logic, calculations, and dashboard functionality exactly |
| domain | Inventory – Amazon – Portfolio Stock Dashboard |
| planned_daily_benefits | Create a standalone HTML dashboard with embedded data generated through Claude MCP |
| user | PH Team |
| document_date | 2026-07-03 |

---

# 2. Today Requirement

### Task Name

Generate Standalone Portfolio Stock Dashboard with Embedded Company PostgreSQL Data

---

### Business Purpose

Create a standalone Stock Dashboard by replacing the existing local PostgreSQL data source with company PostgreSQL data retrieved through Claude MCP. The dashboard must preserve the current layout, business logic, calculations, and user experience while embedding all required data directly into a single HTML file for the PH Team.

---

### Source Information

**Existing Source**

* dashboard_server.py
* db_sync.py
* Local PostgreSQL Database

**New Source**

* Company PostgreSQL Database
* Claude MCP

**Files to Analyze**

* dashboard_server.py
* db_sync.py
* dashboard.html

---

### Today's Scope

* Understand the complete dashboard data flow.
* Analyze dashboard_server.py to identify all required dashboard datasets.
* Analyze db_sync.py to understand the existing data synchronization logic.
* Identify required PostgreSQL tables, SQL queries, filters, and business rules.
* Retrieve the required dashboard data through Claude MCP from the company PostgreSQL database.
* Generate embedded JavaScript data from the retrieved dataset.
* Create a new standalone file named stock_dashboard.html.
* Embed HTML, CSS, JavaScript, and dashboard data into a single HTML file.
* Remove the AI Chat section.
* Replace the AI Chat section with a Light Mode / Dark Mode toggle.
* Change the dashboard header background colour to #232F3E.
* Verify that the new dashboard produces the same output as the existing implementation.

---

### Required Data Output

| Field | Purpose |
|-------|---------|
| Summary Cards | Dashboard overview |
| Marketplace Statistics | Marketplace monitoring |
| Portfolio Holder Summary | PH performance overview |
| Product Table | Display stock information |
| Status Counts | Inventory status summary |
| Product Details | Product information |
| Filters | Dashboard filtering |
| Update Timestamp | Latest data refresh time |
| Recommendation Values | Stock action recommendations |

---

# 3. Business Logic

### Purpose

Maintain the existing dashboard behaviour without modifying any business rules.

### Business Rules

* Preserve all SQL logic.
* Preserve all calculations.
* Preserve all filtering.
* Preserve all sorting.
* Preserve all status calculations.
* Preserve all marketplace calculations.
* Preserve all Portfolio Holder calculations.
* Preserve all summary card calculations.
* Only replace the data source.
* Use Claude MCP to retrieve data from the company PostgreSQL database.
* Embed the generated data directly inside the HTML file.

---

# 4. Data Enrichment

**Source**

Company PostgreSQL Database (via Claude MCP)

| Field | Reason |
|-------|--------|
| SKU | Product identification |
| ASIN | Product mapping |
| Product Name | Display information |
| Portfolio Holder | Ownership |
| Marketplace | Marketplace grouping |
| Current Stock | Inventory level |
| Days Remaining | Stock forecast |
| Stock Status | Status display |
| Recommendation | Suggested action |
| Last Updated | Dashboard refresh information |
| Summary Statistics | Summary cards |
| Portfolio Statistics | PH summary |
| Marketplace Statistics | Marketplace summary |

---

# 5. Expected Deliverables

* Complete analysis of the existing dashboard implementation.
* Dashboard data dependency mapping.
* Data retrieved from the company PostgreSQL database using Claude MCP.
* Embedded dashboard dataset.
* New standalone stock_dashboard.html.
* Light Mode / Dark Mode toggle.
* Header colour updated to #232F3E.
* Validation confirming that business logic and output remain unchanged.

---

# 6. Validation Criteria

* Dashboard layout remains unchanged.
* Business logic remains unchanged.
* Calculations remain unchanged.
* Dashboard output matches the existing implementation.
* No Flask dependency.
* No direct database connection from the browser.
* No external JavaScript or CSS files.
* Dashboard works as a standalone HTML file.

---

## Date

2026-07-03

---

## Planned Daily Benefits

* Create a portable single-file dashboard for the PH Team.
* Replace the local PostgreSQL dependency with embedded company PostgreSQL data generated through Claude MCP.
* Preserve existing dashboard functionality while simplifying sharing and review.
* Improve portability without affecting business logic.

---

## User

PH Team
