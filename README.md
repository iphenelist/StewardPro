<div align="center">
  <img src="https://raw.githubusercontent.com/iphenelist/StewardPro/develop/stewardpro/public/images/logo_lockup.svg" height="72" alt="StewardPro">
  <p><em>Church stewardship, member management and financial tracking — built on Frappe.</em></p>

  [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](license.txt)
  [![Frappe v16](https://img.shields.io/badge/Frappe-v16-2B6CA8)](https://frappeframework.com)
  [![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue)](https://www.python.org)
  [![CI](https://github.com/iphenelist/StewardPro/actions/workflows/linter.yml/badge.svg)](https://github.com/iphenelist/StewardPro/actions)
  [![Tests](https://github.com/iphenelist/StewardPro/actions/workflows/tests.yml/badge.svg)](https://github.com/iphenelist/StewardPro/actions)
</div>

---

No ERPNext required — runs on Frappe alone.

---

## What StewardPro does

StewardPro helps a local SDA church manage its two core administrative functions:

1. **Membership** — keep an accurate register of church members, track status changes (baptism, transfer, removal), manage ministry departments and their budgets.
2. **Finance** — record every Sabbath/midweek collection, remit conference portions to the union, control local spending through an elder-approved expense workflow, and produce financial reports for the treasurer and auditor.

---

## Modules

| Workspace | Primary role | Purpose |
|---|---|---|
| **Church Secretary** | Church Secretary | Membership records, departments, attendance, member reports |
| **Church Treasurer** | Church Treasurer | Collections, remittances, expense requests, financial reports |

---

## Church Secretary

### Doctypes

| Doctype | Description |
|---|---|
| **Church Member** | Full membership record — name, status (Active / Inactive / Transferred Out / Deceased / Removed), baptism date, household, mobile, occupation. Auto-numbered `MBR-#####`. |
| **Church Department** | Ministry department (e.g. Youth, ACS, Sabbath School) with an annual budget and a child table of members and their roles. Each department has a manager (Church Board member) who is automatically granted a User Permission scoped to that department. |

### Reports (Church Secretary)

| Report | What it shows |
|---|---|
| Membership Summary | Total active, inactive, baptised and transferred counts for a period |
| Member Directory Roster | Full contact list, filterable by department or status |
| Baptisms, Transfers and Changes | Date-ranged log of status changes (baptisms, transfers in/out, removals) |
| Inactive Members | Members with no contribution records in the selected period |
| Giving Participation | Percentage of active members who gave in each service period |
| Collection Audit Trail | Side-by-side of counted cash vs. system totals per batch, flagging discrepancies |

---

## Church Treasurer

### Collection flow

```
Service conducted
       │
       ▼
  Collection Batch  ──(child rows)──▶  Collection Contribution
  (one per service)                    (one row per contributing member)
  COL-YYYY-#####                       tithe_amount + offering_amount
       │
       │  submit (validates two counters + counted cash total)
       │
       ▼
  Remittance  ──(child rows)──▶  Remittance Batch
  REM-YYYY-#####                 (one row per Collection Batch)
  Groups batches into a
  single conference payment
       │
       │  submit
       ▼
  Conference receives tithe + conference offering portion
```

**Tithe / Offering split (Sabbath Service)**
- Member contribution is recorded as `tithe_amount` and `offering_amount`
- Offering is split automatically: `conference_offering_percent` % (default 58 %) goes to the conference; the remainder stays local
- Other service types: entire contribution counts as local offering

**Two-counter validation**
When *Require Two Counters* is enabled in Church Settings, a Collection Batch cannot be submitted unless both `counter_1` and `counter_2` are set and `counted_cash == total_amount`.

### Expense Request flow

```
Church Board member creates Expense Request (Draft)
       │
       │  Workflow: "Submit for Approval"
       ▼
  Pending Elder Approval
       │
       │  Church Elder: Approve or Reject
       ▼
  Approved ─────────────────────────────────▶ Completed
  (Church Treasurer marks complete            (Church Treasurer)
   after payment is made)
       │
       └──▶ Rejected
```

- Each department has an `annual_budget`; the form shows real-time budget spent, pending commitments, and remaining funds
- Only the Church Elder can approve or reject; only the Church Treasurer can mark as completed
- The request is locked for editing once it leaves Draft status

### Doctypes (Church Treasurer)

| Doctype | Description |
|---|---|
| **Church Settings** | Single-record settings: church name, conference name, currency, conference offering split %, SMS credentials, remittance cut-off day, two-counter requirement. |
| **Collection Batch** | Records all contributions from a single service. Submittable. Auto-numbered `COL-YYYY-#####`. |
| **Collection Contribution** | Child table row — member, tithe amount, offering amount, computed conference/local split. |
| **Remittance** | Groups submitted Collection Batches into a conference remittance. Submittable. Auto-numbered `REM-YYYY-#####`. |
| **Remittance Batch** | Child table row — links a Collection Batch into a Remittance. |
| **Expense Request** | Department spend request with an elder-approval workflow. Auto-numbered `EXP-REQ-YYYY-#####`. |
| **Expense Request Item** | Child table row — description, qty, rate, amount. |

### Reports (Church Treasurer)

| Report | What it shows |
|---|---|
| Income and Expense Report | Period totals of income (by service type) vs. expenses (by department) with net summary |
| Member Contribution Report | Per-member tithe and offering totals for a date range |
| Remittance Report | Conference remittances submitted with breakdown by batch |
| Financial Health Summary | High-level snapshot: income, expenses, remitted vs. unremitted liabilities |
| Collection Batch Summary | Batch-by-batch table of amounts and counter staff |
| Budget vs Actual | Department budget targets vs. completed Expense Requests for the year |
| Cash and Bank Position | Monthly running balance (collections − remittances − local expenses) |
| Department Expenses and Projects | Expense Requests per department with approval status |

---

## Roles

| Role | Who holds it | What they can do |
|---|---|---|
| **Church Secretary** | Church clerk / secretary | Church Secretary workspace — manage members, departments, run membership reports |
| **Church Treasurer** | Financial officer | Church Treasurer workspace — manage collections, remittances, expense requests, all financial reports |
| **Church Board** | Board members | Create and edit Expense Requests for their department; view financial reports |
| **Church Elder** | Presiding elder | Approve or reject Expense Requests; read-only on all reports |
| **Church Auditor** | Internal / external auditor | Read-only access to all financial reports |
| **System Manager** | Administrator | Full access to all doctypes and configuration |

---

## SMS Integration

When SMS is enabled in **Church Settings**, a tithe receipt is sent to each contributing member on Collection Batch submission.

- Template variables: `{church}`, `{member}`, `{currency}`, `{tithe}`, `{offering}`, `{date}`, `{total}`
- Capped at 160 characters (1 credit)
- Use the **Send Test SMS** button on Church Settings to verify credentials before going live

Configure the SMS API key and Sender ID in Church Settings.

---

## Installation

```bash
# From the bench directory
bench get-app https://github.com/iphenelist/StewardPro.git
bench --site <your-site> install-app stewardpro
bench --site <your-site> migrate
```

`after_install` / `after_migrate` automatically creates:
- 5 app roles (Church Secretary, Treasurer, Board, Elder, Auditor)
- 14 default SDA ministry departments (ACS, Children's Ministries, Youth Ministries …)
- Church Secretary and Church Treasurer workspaces

---

## Requirements

- Frappe Framework **≥ 16.0.0**
- Python **≥ 3.10**
- No ERPNext dependency

---

## Demo

![StewardPro demo](docs/screenshots/demo.gif)

## Screenshots

| Church Secretary workspace | Church Treasurer workspace |
|---|---|
| ![Church Secretary](docs/screenshots/02-church-secretary-workspace.png) | ![Church Treasurer](docs/screenshots/03-church-treasurer-workspace.png) |

| Collection Batch list | Financial Health Summary |
|---|---|
| ![Collection Batch](docs/screenshots/04-collection-batch-list.png) | ![Financial Health](docs/screenshots/05-financial-health-summary-report.png) |

---

## Contributing

Pull requests are welcome. Please follow the [Conventional Commits](https://www.conventionalcommits.org) spec for commit messages (enforced by CI). Run `pre-commit install` after cloning to activate local checks.

---

## License

MIT — see [license.txt](license.txt)

---

<div align="center">
  <sub>Built with ❤ for local SDA churches · Powered by <a href="https://frappeframework.com">Frappe Framework</a></sub>
</div>
