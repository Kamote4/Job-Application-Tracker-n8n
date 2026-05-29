# n8n Workflow Plan — Job Application Tracker

> ⚠️ **HISTORICAL — original design only.** This document describes the *first*
> version of the workflow (12 nodes, Company+Role matching, mistral model,
> minimal prompt, per-iteration Sheets reads). It has been substantially
> superseded by the architecture in `DEVLOG.md` and the live workflow
> `workflow-run-once.json`.
>
> Current architecture has 17 nodes, uses Gmail Thread ID matching, `llama3.1:8b`,
> a much longer prompt with `application_viewed` category, in-memory caching of
> Application rows, and Sheets-based cross-run dedup via Email Log.
>
> Read this file for *historical context* — read `DEVLOG.md` for *current* state.

---

## Original design (preserved below for reference)

Build this workflow manually in the n8n canvas, or use it as a reference when a JSON import is available.

---

## Workflow Overview

```
[1] Gmail Trigger
      ↓
[2] Gmail: Get Message (full body)
      ↓
[3] Code: Clean Email Text
      ↓
[4] HTTP Request: Ollama Classify
      ↓
[5] Code: Parse Ollama Response
      ↓
[6] Google Sheets: Append Email Log Row
      ↓
[7] IF: should_create_or_update_application?
      ├── FALSE → [8] Stop (no app update needed)
      └── TRUE  ↓
[9] Google Sheets: Lookup Existing Application
      ↓
[10] IF: Application row found?
      ├── TRUE  → [11] Google Sheets: Update Application Row
      └── FALSE → [12] Google Sheets: Append New Application Row
```

---

## Node-by-Node Specification

---

### Node 1 — Gmail Trigger

**Type:** Gmail Trigger  
**Purpose:** Fires the workflow whenever a new email arrives in your inbox.

**Settings:**
- Credential: *(your Gmail OAuth2 credential)*
- Trigger on: `New email`
- Filters:
  - Label: `INBOX` (or create a Gmail filter/label like `job-tracking` for narrower scope)
  - Mark as read: `false` (let the workflow decide)
- Poll time: Every 1 minute *(or use Push if you configure Gmail webhook)*

**Output fields used downstream:**
- `id` — Gmail message ID
- `threadId` — Gmail thread ID
- `snippet` — short preview text
- `internalDate` — Unix timestamp of receipt
- `payload.headers` — contains From, Subject, Date

---

### Node 2 — Gmail: Get Message

**Type:** Gmail → Get Message  
**Purpose:** Fetch the full email body (the trigger only provides a snippet).

**Settings:**
- Credential: *(same Gmail OAuth2 credential)*
- Message ID: `{{ $json.id }}` *(from Node 1)*
- Format: `simple` (returns decoded text/plain body)
- Include attachments: `false`

**Output fields used downstream:**
- `text` — plain text body
- `subject` — subject line
- `from` — sender
- `date` — email date header

---

### Node 3 — Code: Clean Email Text

**Type:** Code (JavaScript)  
**Purpose:** Strip HTML, excessive whitespace, quoted reply chains, and limit body length before sending to Ollama.

See `code-node-examples.md` → **Section A: Clean Email Text**

**Input:** Node 2 output  
**Output fields:**
- `cleanBody` — sanitized plain text, max 2000 chars
- `subject` — subject line (passed through)
- `sender` — from field (passed through)
- `receivedDate` — ISO date string
- `threadId` — Gmail thread ID
- `messageId` — Gmail message ID
- `gmailLink` — `https://mail.google.com/mail/u/0/#inbox/{{threadId}}`

---

### Node 4 — HTTP Request: Ollama Classify

**Type:** HTTP Request  
**Purpose:** POST the cleaned email to Ollama and receive a classification JSON.

**Settings:**
- Method: `POST`
- URL: `http://host.docker.internal:11434/api/generate`
- Authentication: None
- Body type: JSON
- Body:
```json
{
  "model": "mistral",
  "prompt": "From: {{$json.sender}}\nSubject: {{$json.subject}}\nDate: {{$json.receivedDate}}\n\n---\n\n{{$json.cleanBody}}",
  "system": "<paste full system prompt from ollama-classifier-prompt.md>",
  "stream": false,
  "format": "json",
  "options": {
    "temperature": 0.1,
    "num_predict": 512
  }
}
```
- Timeout: 60 seconds *(Ollama can be slow on first inference)*
- On error: Continue (so the workflow logs failures rather than crashing)

---

### Node 5 — Code: Parse Ollama Response

**Type:** Code (JavaScript)  
**Purpose:** Extract and validate the JSON from Ollama's response envelope. Apply fallback values if fields are missing.

See `code-node-examples.md` → **Section B: Parse Ollama Response**

**Input:** Node 4 output (`response` field inside Ollama envelope)  
**Output:** Flat object with all 14 classification fields plus passthrough fields from Node 3.

---

### Node 6 — Google Sheets: Append Email Log Row

**Type:** Google Sheets → Append Row  
**Purpose:** Always log every processed email, regardless of whether it creates/updates an application.

**Settings:**
- Credential: *(your Google Sheets OAuth2 credential)*
- Spreadsheet ID: *(your sheet's ID)*
- Sheet name: `Email Log`
- Mapping mode: `Map Each Column Manually`

**Column mapping** (left = sheet header, right = n8n expression):

| Sheet Column | n8n Value |
|---|---|
| Email ID | `{{ $json.emailId }}` |
| Gmail Thread ID | `{{ $json.threadId }}` |
| Received Date | `{{ $json.receivedDate }}` |
| Sender | `{{ $json.sender }}` |
| Subject | `{{ $json.subject }}` |
| Platform | `{{ $json.platform }}` |
| Detected Company | `{{ $json.company }}` |
| Detected Role | `{{ $json.role }}` |
| Email Category | `{{ $json.email_category }}` |
| Extracted Status | `{{ $json.current_status }}` |
| Priority Signal | `{{ $json.priority }}` |
| Deadline / Interview Date | `{{ $json.deadline_or_interview_date }}` |
| Job Link Found | `{{ $json.job_link }}` |
| Gmail Link | `{{ $json.gmailLink }}` |
| Snippet | `{{ $json.snippet }}` |
| Linked Application ID | *(leave blank — filled in by Node 11 or 12 via a separate update, or set in Node 12)* |
| Processed At | `{{ $now.toISO() }}` |
| Ignore Reason | `{{ $json.should_create_or_update_application ? '' : $json.reason }}` |

---

### Node 7 — IF: Should Create or Update Application?

**Type:** IF  
**Purpose:** Gate — only proceed to application logic if Ollama flagged this email as application-relevant.

**Condition:**
- Value 1: `{{ $json.should_create_or_update_application }}`
- Operation: `is equal to`
- Value 2: `true`

**TRUE branch** → Node 9  
**FALSE branch** → Node 8

---

### Node 8 — Stop (No Application Update)

**Type:** No Operation (or a Set node that sets a `skipped = true` flag)  
**Purpose:** End of workflow for non-application emails (job alerts, ads, etc.).

---

### Node 9 — Google Sheets: Lookup Existing Application

**Type:** Google Sheets → Lookup  
**Purpose:** Search the Applications tab to see if a row already exists for this company + role.

**Settings:**
- Credential: *(Google Sheets OAuth2)*
- Spreadsheet ID: *(your sheet's ID)*
- Sheet name: `Applications`
- Lookup column: `Company`
- Lookup value: `{{ $json.company }}`
- Return all matches: `false` (first match only)

> **Note:** After this node, add a second filter in a Code node or use a second Lookup for Role if needed, since multiple companies could share the same name. A combined Company+Role match is safer — see `code-node-examples.md` Section C.

---

### Node 10 — IF: Application Row Found?

**Type:** IF  
**Purpose:** Check whether Node 9 returned a matching row.

**Condition:**
- Value 1: `{{ $json["Application ID"] }}`
- Operation: `is not empty`

**TRUE branch** → Node 11 (update)  
**FALSE branch** → Node 12 (create)

---

### Node 11 — Google Sheets: Update Application Row

**Type:** Google Sheets → Update Row  
**Purpose:** Update the existing application row with the latest email's data.

**Settings:**
- Credential: *(Google Sheets OAuth2)*
- Spreadsheet ID: *(your sheet's ID)*
- Sheet name: `Applications`
- Match column: `Application ID`
- Match value: `{{ $json["Application ID"] }}`

**Columns to update:**

| Column | Value |
|---|---|
| Current Status | `{{ $json.current_status }}` |
| Latest Email Date | `{{ $json.receivedDate }}` |
| Latest Email Subject | `{{ $json.subject }}` |
| Latest Email Type | `{{ $json.email_category }}` |
| Priority | `{{ $json.priority }}` |
| Next Action | `{{ $json.next_action }}` |
| Deadline / Interview Date | `{{ $json.deadline_or_interview_date }}` |
| Needs Review | `{{ $json.needs_review }}` |
| Last Updated | `{{ $now.toISO() }}` |

---

### Node 12 — Google Sheets: Append New Application Row

**Type:** Google Sheets → Append Row  
**Purpose:** Create a new application row when no existing match is found.

**Settings:**
- Same credential and spreadsheet as above
- Sheet name: `Applications`

**Column mapping:**

| Column | Value |
|---|---|
| Application ID | `{{ $json.applicationId }}` *(generated in Node 5)* |
| Application Email Date | `{{ $json.receivedDate }}` |
| Platform | `{{ $json.platform }}` |
| Company | `{{ $json.company }}` |
| Role | `{{ $json.role }}` |
| Job Link | `{{ $json.job_link }}` |
| Current Status | `{{ $json.current_status }}` |
| Latest Email Date | `{{ $json.receivedDate }}` |
| Latest Email Subject | `{{ $json.subject }}` |
| Latest Email Type | `{{ $json.email_category }}` |
| Priority | `{{ $json.priority }}` |
| Next Action | `{{ $json.next_action }}` |
| Deadline / Interview Date | `{{ $json.deadline_or_interview_date }}` |
| Gmail Thread Link | `{{ $json.gmailLink }}` |
| Needs Review | `{{ $json.needs_review }}` |
| Notes | `` |
| Last Updated | `{{ $now.toISO() }}` |

---

## Error Handling Notes

- Set Node 4 (HTTP Request) to "Continue on Fail" so a slow or offline Ollama does not break the workflow — the parse node will detect the empty response and set `needs_review: true`.
- All sheets append operations should be "Continue on Fail" so a Sheets API quota error doesn't lose the email — add a Slack/email alert node after failure if desired.
- The workflow is **idempotent on the lookup**: if the same email fires twice (e.g. during testing), a duplicate Email Log row will be written but the Application row will be updated rather than duplicated.
