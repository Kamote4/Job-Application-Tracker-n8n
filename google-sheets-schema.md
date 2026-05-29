# Google Sheets Schema

The current state of both tabs after the schema overhaul (2026-05-29).

> Single source of truth: see `DEVLOG.md` for the workflow architecture that
> writes to these tabs. n8n column mappings match the header names exactly,
> so headers must be spelled (and cased) exactly as below.

---

## Tab 1 — Applications (20 columns, A → T)

Tracks one row per unique job application (one Gmail conversation = one row).
Multi-email threads (confirmation → interview → rejection) collapse into one row
that walks forward through statuses.

| Col | Header | Type | Notes |
|-----|--------|------|-------|
| A | Application ID | Text | Generated — format `APP-YYYYMMDD-XXXX`. Stable identity. |
| B | Application Email Date | Date | Date of the *first* email for this application (YYYY-MM-DD). Preserved on update. |
| C | Platform | Text | LinkedIn, Indeed, Greenhouse, Lever, Workday, Direct, Unknown, … |
| D | Email | Text | **NEW.** Just the sender's email address (regex-extracted from `Name <addr>`). |
| E | Company | Text | Hiring company. Preserved on update. |
| F | Role | Text | Job title. Preserved on update. |
| G | Job Link | URL | Direct link to the job posting if extracted. |
| H | Status | Text | **RENAMED from `Current Status`.** Latest known status (see vocabulary below). Updated each new email in the same thread. |
| I | Subject | Text | **RENAMED from `Latest Email Subject`.** Subject of the most recent email. Updated each new email. |
| J | Body | Text | **NEW.** Cleaned body of the most recent email (≤2000 chars). Updated each new email. |
| K | Latest Email Date | Date | Date of the most recent email in this thread. Updated each new email. |
| L | Latest Email Type | Text | `email_category` of the most recent email. Updated each new email. |
| M | Priority | Text | `high`, `medium`, `low`. Updated each new email. |
| N | Next Action | Text | What you should do next. Updated each new email. |
| O | Needs Review | Boolean (`TRUE`/`FALSE`) | Flagged if LLM confidence was low or fields were missing. Updated each new email. |
| P | Notes | Text | Manual notes — never overwritten by the workflow. |
| Q | Deadline / Interview Date | Date | Updated each new email. |
| R | Gmail Thread Link | URL | `https://mail.google.com/mail/u/0/#inbox/THREAD_ID`. Preserved on update. |
| S | Last Updated | DateTime | ISO timestamp of the last automated update. |
| T | Gmail Thread ID | Text | The Gmail thread ID — **this is the join key for matching new emails to existing applications**. Preserved on update. |

### Status vocabulary (column H)

The LLM is told to map categories to these exact values:

| Category | Status |
|---|---|
| application_confirmation | Applied |
| application_viewed | Application Viewed |
| assessment_invitation | Assessment Sent |
| interview_invitation | Interview Scheduled |
| interview_confirmation | Interview Scheduled |
| rejection | Rejected |
| offer | Offer Received |
| follow_up | No Response |
| job_alert / advertisement / unknown | Unknown |

Other manually-set statuses (valid but never set by the workflow): `Acknowledged`, `Assessment Completed`, `Interview Completed`, `Offer Accepted`, `Offer Declined`, `Withdrawn`.

### Identity vs volatile columns

`Update Application Row` (in the workflow) updates only the **volatile** columns and preserves the **identity** columns:

- **Volatile (updated on every new email in the thread):** H Status, I Subject, J Body, K Latest Email Date, L Latest Email Type, M Priority, N Next Action, O Needs Review, Q Deadline / Interview Date, S Last Updated
- **Identity (set once at first email, never overwritten):** A Application ID, B Application Email Date, C Platform, D Email, E Company, F Role, G Job Link, P Notes, R Gmail Thread Link, T Gmail Thread ID

---

## Tab 2 — Email Log (23 columns, A → W)

Tracks every processed email. Multiple Email Log rows can link to the same Application ID (one per email in the thread). This tab also serves as the **cross-run dedup source** via `Gmail Message ID`.

| Col | Header | Type | Notes |
|-----|--------|------|-------|
| A | Email ID | Text | Generated — `EMAIL-YYYYMMDD-XXXX` |
| B | Gmail Thread ID | Text | Gmail thread id |
| C | Received Date | DateTime | When the email arrived (PHT-formatted by Clean Email) |
| D | Sender | Text | Sender display name + email address |
| E | Subject | Text | Subject line |
| F | Platform | Text | Platform detected by Ollama |
| G | Detected Company | Text | Company extracted by Ollama |
| H | Detected Role | Text | Role extracted by Ollama |
| I | Email Category | Text | Category from Ollama (see vocabulary below) |
| J | Extracted Status | Text | Status value derived from this specific email |
| K | Priority Signal | Text | `high`, `medium`, `low` |
| L | Deadline / Interview Date | Date | If mentioned |
| M | Job Link Found | URL | URL extracted by the LLM |
| N | Gmail Link | URL | Direct link to this email/thread |
| O | Snippet | Text | First ~300 chars of cleaned body |
| P | Linked Application ID | Text | Application ID this email was generated for |
| Q | Processed At | DateTime | When n8n processed it |
| R | Ignore Reason | Text | Why this email was *not* linked to an application (if `should_create=false`) |
| S | should_create_or_update_application | Boolean | Carries the boolean from Parse Ollama Response through the Sheets node (needed by the downstream IF) |
| T | Gmail Message ID | Text | **The cross-run dedup key.** `Filter Already Processed` builds a Set of these to skip already-seen emails. |
| U | Job Link | URL | Duplicate of `Job Link Found` (added later for naming consistency with Applications tab) |
| V | Next Action | Text | What to do next (mirrored from the Applications-tab field for visibility) |
| W | Body | Text | Cleaned body (≤2000 chars) — for spot-checking what Ollama saw |

### Email Category vocabulary (column I)

The LLM returns one of these (and only these) values:

| Category | Meaning |
|---|---|
| `application_confirmation` | "We received your application", "Thanks for applying" |
| `application_viewed` | **NEW.** "X viewed your application", passive view event |
| `assessment_invitation` | Online test / coding challenge invite |
| `interview_invitation` | Interview asked for, no fixed time yet |
| `interview_confirmation` | Specific interview time confirmed (calendar invite) |
| `rejection` | Application declined |
| `offer` | Job offer extended |
| `follow_up` | Candidate-initiated check-in or recruiter status-check |
| `job_alert` | Automated digest of multiple postings |
| `advertisement` | Marketing / promo / partnership ads |
| `unknown` | Genuinely not job-related (NOT a "not sure" fallback) |

---

## Setup checklist

- [ ] Sheet has exactly two tabs named `Applications` and `Email Log`
- [ ] Row 1 of **Applications** has all 20 headers in columns A → T
- [ ] Row 1 of **Email Log** has all 23 headers in columns A → W
- [ ] Headers are spelled exactly as listed above (n8n column mapping is by name)
- [ ] Spreadsheet ID matches the one in `DEVLOG.md` and the workflow nodes
- [ ] If you add/remove columns later, **append to the end** rather than inserting in the middle — n8n's Sheets node caches column positions and refuses to run if positions changed since the node's last setup

---

## How to clean / reset

- **Clear everything**: delete all rows below row 1 in each tab. The next workflow run starts fresh — `Filter Already Processed` will see empty Email Log → process every fetched email; `Find Matching Application` will see empty Applications → every real-app email creates a new row.
- **Clear Email Log only**: forces a full re-classification of every email Gmail returns, but preserves your historical Applications rows. Useful when testing prompt changes.
- **Clear Applications only**: rare. Email Log will skip already-seen emails (no re-processing), so Applications stays empty. Probably not what you want.
