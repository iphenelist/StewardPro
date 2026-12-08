# Frappe Marketplace Listing — StewardPro

Use this file when submitting StewardPro to the Frappe Marketplace
(frappe.io/marketplace → "Submit your app").

---

## App Details

| Field | Value |
|---|---|
| **App title** | StewardPro |
| **Tagline** | Church stewardship, member management and financial tracking |
| **Category** | Non-profit / Other |
| **GitHub URL** | https://github.com/iphenelist/StewardPro |
| **Supported Frappe versions** | v16 |
| **ERPNext required** | No |
| **License** | MIT |
| **Publisher name** | Innocent P M |
| **Publisher email** | innocentphenelist@gmail.com |

---

## Short Description (≤ 160 characters)

> Manage your SDA church's membership register, weekly collections, conference remittances and expense approvals — no ERPNext needed.

---

## Long Description (Markdown)

StewardPro is a purpose-built Frappe app for local Seventh-day Adventist (SDA) churches. It replaces spreadsheets and paper registers with a structured system that two people — the Church Secretary and the Church Treasurer — can use daily without any accounting background.

### Who it is for

- **Local SDA churches** that need to track members, record weekly offerings, and remit to their union conference
- **Church treasurers** who currently manage collections and remittances in spreadsheets
- **Church secretaries** who maintain the membership roll and produce statutory reports for the conference

### What it does

**Church Secretary module**
- Membership register with status tracking (Active, Inactive, Transferred Out, Baptised, Deceased)
- Ministry department management with annual budgets and member roles
- 6 membership and giving reports: Membership Summary, Directory Roster, Baptisms & Transfers, Inactive Members, Giving Participation, Collection Audit Trail

**Church Treasurer module**
- Sabbath and midweek collection recording with per-member tithe and offering split
- Automatic conference/local offering split (configurable %, default 58/42 for Sabbath offerings)
- Two-counter cash verification before submission
- Conference remittance grouping and printing
- Expense request workflow: Board → Elder approval → Treasurer completion
- 8 financial reports: Income & Expense, Member Contributions, Remittance, Financial Health, Budget vs Actual, Cash & Bank Position, Collection Batch Summary, Department Expenses
- 8 dashboard charts and 8 KPI number cards across two workspaces

### Key highlights

- **No ERPNext** — runs on plain Frappe v16
- **Role-based access**: 5 roles (Secretary, Treasurer, Board, Elder, Auditor) with no overlap
- **Workflow-enforced approvals**: Expense Requests cannot be paid without Elder sign-off
- **SMS receipts**: optional tithe/offering receipt sent to contributing members on batch submission
- **Auto-setup**: roles, default SDA departments, workspaces and reports created on install
- **Frappe-native**: works with the standard Frappe desk, no custom frontend

---

## Screenshots

| # | File | Shows |
|---|---|---|
| 1 | `docs/screenshots/01-landing-page.png` | Public landing page at `/stewardpro` |
| 2 | `docs/screenshots/02-church-secretary-workspace.png` | Church Secretary workspace with member KPIs |
| 3 | `docs/screenshots/03-church-treasurer-workspace.png` | Church Treasurer workspace with financial KPIs |
| 4 | `docs/screenshots/04-collection-batch-list.png` | Collection Batch list view |
| 5 | `docs/screenshots/05-financial-health-summary-report.png` | Financial Health Summary report |

---

## Submission checklist

- [x] Public GitHub repository
- [x] `README.md` with features, install instructions and requirements
- [x] Logo image (SVG at 128×128) — `stewardpro/public/images/logo.svg`
- [x] 5 screenshots in `docs/screenshots/`
- [ ] Semantic version tag pushed (`git tag v1.0.0 && git push origin v1.0.0`)
- [ ] Frappe Marketplace account at frappe.io
- [ ] Submission form filled at frappe.io/marketplace
