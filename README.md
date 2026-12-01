    # StewardPro

Church stewardship, member management and financial tracking built on the [Frappe](https://frappeframework.com) framework (v16+).

---

## Modules

StewardPro ships two focused workspaces that appear on the Frappe Apps screen:

| Workspace | Role | Purpose |
|---|---|---|
| **Church Secretary** | Church Secretary | Membership records, departments, attendance, member reports |
| **Church Treasurer** | Church Treasurer | Collections, remittances, expense requests, financial reports |

---

## Church Secretary

### Doctypes

| Doctype | Description |
|---|---|
| **Church Member** | Full membership record — name, status (Active / Inactive / Transferred Out / Deceased / Removed), baptism date, household, mobile, occupation. Auto-numbered `MBR-#####`. |
| **Church Department** | Ministry department (e.g. Youth, ACS, Sabbath School) with an annual budget, cost centre, and a child table of members and their roles. |
| **Church Department Member** | Child table row — links a Church Member to a department with a role (Member / Leader / Secretary / Treasurer …). |
| **Service Type** | Configurable list of service types (Sabbath Service, Prayer Meeting, Campmeeting …). Adding or removing a record automatically rewrites the `service_type` options on Collection Batch. |
| **Church Settings** | Single-record settings shared by both modules: church name, conference name, currency, conference offering split %, SMS credentials, and remittance cut-off day. |

### Reports (Church Secretary module)

| Report | What it shows |
|---|---|
| Membership Summary | Total active, inactive, baptised and transferred counts |
| Member Directory Roster | Full contact list, filterable by department or status |
| Department Roster | Members per department with their assigned roles |
| Baptisms, Transfers and Changes | Date-ranged log of status changes (baptisms, transfers in/out, removals) |
| Inactive Members | Members who have not attended or given for a configurable period |
| Member Giving Statement | Per-member tithe and offering history for a date range (accessible to Treasurer and to the member themselves via Church Member User role) |
| Giving Participation | Percentage of active members who gave in each service period |
| Collection Audit Trail | Side-by-side of counted cash vs. system totals per batch, flagging discrepancies |

---

## Church Treasurer

### Collection flow

```
Service Type selected
       │
       ▼
  Collection Batch  ──(child rows)──▶  Collection Contribution
  (one per service)                    (one row per member)
       │                               tithe_amount + offering_amount
       │  submit (validates two
       │  counters + counted cash)
       │
       ▼
  Remittance  ──(child rows)──▶  Remittance Batch
  (groups batches               (one row per Collection Batch)
   into a single
   conference payment)
       │
       │  submit
       ▼
  Journal Entry (ERPNext)
```

**Tithe / Offering split (Sabbath Service only)**
- Member contribution → `tithe_amount` and `offering_amount` columns
- `offering_amount` is automatically split: `conference_offering_percent` % (default 58 %) goes to the conference; the remainder stays local
- Other service types: entire contribution counts as local offering

**Two-counter validation**
When *Require Two Counters* is enabled in Church Settings, a Collection Batch cannot be submitted unless both `counter_1` and `counter_2` are set and `counted_cash == total_amount`.

### Expense Request flow

```
Department Manager creates Expense Request (Draft)
       │
       │  Submit for Approval
       ▼
  within budget?──No──▶  Pending Board Approval
       │                       │ board_decision()
       │ Yes                   ▼
       │             Pending Treasurer Approval
       └────────────────────────┘
                    │ treasurer_decision()
                    ▼
               Approved ──▶ [Create ERPNext Transactions] ──▶ Completed
                    │
                    └──▶ Rejected (at either stage)
```

- Budget guardrail: each department has an `annual_budget`; requests that would exceed it require Board approval before Treasurer can approve
- Financial summary on the form shows budget spent, pending commitments, and remaining funds in real time

### Doctypes (Church Treasurer)

| Doctype | Description |
|---|---|
| **Collection Batch** | Records all contributions from a single service. Submittable. Validates counter staff and cash count before submission. Auto-numbered `COL-YYYY-#####`. |
| **Collection Contribution** | Child table row — member, tithe amount, offering amount, computed conference/local split. |
| **Remittance** | Groups submitted Collection Batches into a conference remittance package. Submittable. Auto-numbered `REM-YYYY-#####`. |
| **Remittance Batch** | Child table row — links a Collection Batch into a Remittance. |
| **Expense Request** | Department-level purchase/spend request with a two-stage approval workflow (Board → Treasurer). Auto-numbered `EXP-REQ-YYYY-#####`. |
| **Expense Request Item** | Child table row — item, qty, rate, amount, expense account, cost centre. |

### Reports (Church Treasurer module)

| Report | What it shows |
|---|---|
| Income and Expense Report | Period totals of tithe, conference offering and local offering |
| Member Contribution Report | Per-member giving totals for a date range |
| Remittance Report | Conference remittances submitted, with breakdown by batch |
| Financial Health Summary | High-level snapshot: income, expenses, remitted vs. unremitted liabilities |
| Collection Batch Summary | Batch-by-batch table of amounts and counter staff |
| Unremitted Liabilities | Submitted batches not yet included in a Remittance |
| Budget vs Actual | Department budget targets vs. completed Expense Requests for the year |
| Cash and Bank Position | Running bank balance based on journal entries from Remittances |
| Department Budget vs Actual | Same as above but filtered to a single department (visible to Department Manager) |
| Department Expenses and Projects | Expense Requests per department with their approval status |
| Project Cost and Materials Usage | ERPNext project-linked cost breakdown from Expense Requests |

---

## Roles

| Role | Typical user | Access |
|---|---|---|
| Church Secretary | Church clerk/secretary | Church Secretary workspace, membership reports |
| Church Treasurer | Financial officer | Church Treasurer workspace, all financial reports |
| Church Board | Board members | Approve/reject Expense Requests at first stage |
| Church Department Manager | Head of a ministry department | Create Expense Requests for their own department |
| Church Pastor | Senior pastor | Read access to secretary and treasurer reports |
| Church Auditor | External or internal auditor | Read-only access to all financial reports |
| Church Member User | Ordinary member | View their own Member Giving Statement |

---

## SMS Integration (ROD SMS)

When SMS is enabled in **Church Settings**:

- A tithe receipt is sent to each contributing member on Collection Batch submission
- Template variables: `{church}`, `{member}`, `{currency}`, `{tithe}`, `{offering}`, `{date}`, `{total}`
- Capped at 160 characters (1 credit)
- Use the **Send Test SMS** button on Church Settings to verify credentials before going live

Provider: [ROD SMS](https://www.rodsms.com) — set the API key and Sender ID in Church Settings.

---

## Installation

```bash
# From the bench directory
bench get-app https://github.com/iphenelist/StewardPro.git
bench --site <your-site> install-app stewardpro
bench --site <your-site> migrate
```

`after_install` / `after_migrate` automatically creates:
- All 7 roles
- 13 default SDA ministry departments
- 7 default service types (Sabbath Service, Sabbath School, Prayer Meeting …)
- Church Secretary and Church Treasurer workspaces
- Conference Remittance print format

---

## Requirements

- Frappe Framework **≥ 16.0.0**
- ERPNext **≥ 16.0.0** (for Journal Entry, Cost Centre, Account, Project, Stock Entry, Purchase Invoice)
- Python **≥ 3.14**

---

## License

MIT — see [license.txt](license.txt)
