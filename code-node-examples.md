# n8n Code Node Examples

> ⚠️ **HISTORICAL — snippets reflect the original workflow design.** The live
> workflow has evolved significantly: `Find Matching Application` now matches on
> Gmail Thread ID (not Company+Role), `Parse Ollama Response` derives
> `should_create_or_update_application` deterministically from category and adds
> an `application_viewed` heuristic, `Clean Email` uses PHT timezone, and new
> Code nodes exist (`Sort Oldest First`, `Build Application Cache`, `Update Cache`,
> `Filter Already Processed`, `Show Classification Results`).
>
> For the *current* code, inspect the corresponding node in
> `workflow-run-once.json` or via the n8n UI. This file is kept for historical
> context and as a tutorial for the original simpler design.

---

## Original snippets (preserved below for reference)

All snippets are written for n8n's JavaScript Code node (Node.js environment).
Each section maps to a specific node in the workflow plan.

---

## A — Clean Email Text (Node 3)

Strips HTML tags, collapses whitespace, removes quoted reply chains, and caps body length.

```javascript
const item = $input.first().json;

// Pull fields from Gmail Get Message output
const rawBody   = item.text || item.snippet || '';
const subject   = item.subject || '(no subject)';
const sender    = item.from   || '(unknown sender)';
const threadId  = item.threadId || item.id || '';
const messageId = item.id || '';

// Received date — internalDate is Unix ms from Gmail trigger
const receivedDate = item.internalDate
  ? new Date(parseInt(item.internalDate)).toISOString()
  : new Date().toISOString();

function cleanBody(text) {
  // Strip HTML tags
  let out = text.replace(/<[^>]+>/g, ' ');

  // Decode common HTML entities
  out = out
    .replace(/&nbsp;/g,  ' ')
    .replace(/&amp;/g,   '&')
    .replace(/&lt;/g,    '<')
    .replace(/&gt;/g,    '>')
    .replace(/&quot;/g,  '"')
    .replace(/&#39;/g,   "'");

  // Remove quoted reply blocks (lines starting with > or On ... wrote:)
  out = out
    .split('\n')
    .filter(line => !line.trim().startsWith('>'))
    .join('\n');

  // Collapse multiple blank lines and excessive whitespace
  out = out
    .replace(/[ \t]+/g, ' ')
    .replace(/\n{3,}/g, '\n\n')
    .trim();

  // Cap at 2000 characters to keep Ollama prompt manageable
  if (out.length > 2000) {
    out = out.slice(0, 2000) + '\n[... truncated ...]';
  }

  return out;
}

const cleanedBody = cleanBody(rawBody);
const gmailLink   = `https://mail.google.com/mail/u/0/#inbox/${threadId}`;

// Short snippet for the Email Log sheet (first 300 chars of cleaned body)
const snippet = cleanedBody.slice(0, 300).replace(/\n/g, ' ');

return [{
  json: {
    cleanBody:    cleanedBody,
    subject,
    sender,
    receivedDate,
    threadId,
    messageId,
    gmailLink,
    snippet,
  }
}];
```

---

## B — Parse Ollama Response (Node 5)

Safely extracts the JSON from Ollama's response envelope and applies fallbacks for every field.

```javascript
const item = $input.first().json;

// Ollama wraps its output in { "response": "...", "done": true }
// The inner value is a JSON string that needs a second parse
let classification = {};

try {
  const raw = item.response || '';

  // Sometimes Ollama wraps JSON in markdown code fences despite format:json — strip them
  const cleaned = raw
    .replace(/^```json\s*/i, '')
    .replace(/^```\s*/i, '')
    .replace(/```\s*$/i, '')
    .trim();

  classification = JSON.parse(cleaned);
} catch (e) {
  // Parsing failed — flag for human review
  classification = {
    is_job_related: false,
    should_create_or_update_application: false,
    email_category: 'unknown',
    platform: 'Unknown',
    company: 'Unknown',
    role: 'Unknown',
    current_status: 'Unknown',
    priority: 'low',
    next_action: null,
    deadline_or_interview_date: null,
    job_link: null,
    confidence: 0,
    needs_review: true,
    reason: `Ollama response could not be parsed: ${e.message}`,
  };
}

// Apply safe defaults for any missing fields
const defaults = {
  is_job_related:                       false,
  should_create_or_update_application:  false,
  email_category:                       'unknown',
  platform:                             'Unknown',
  company:                              'Unknown',
  role:                                 'Unknown',
  current_status:                       'Unknown',
  priority:                             'low',
  next_action:                          null,
  deadline_or_interview_date:           null,
  job_link:                             null,
  confidence:                           0.5,
  needs_review:                         false,
  reason:                               '',
};

const result = { ...defaults, ...classification };

// Force needs_review = true if confidence is low or key fields are missing
if (
  result.confidence < 0.7 ||
  (result.should_create_or_update_application && (result.company === 'Unknown' || result.role === 'Unknown'))
) {
  result.needs_review = true;
}

// Pass through fields from the upstream clean node
const upstream = {
  cleanBody:    item.cleanBody    || '',
  subject:      item.subject      || '',
  sender:       item.sender       || '',
  receivedDate: item.receivedDate || new Date().toISOString(),
  threadId:     item.threadId     || '',
  messageId:    item.messageId    || '',
  gmailLink:    item.gmailLink    || '',
  snippet:      item.snippet      || '',
};

// Generate IDs here so they are available to both the Email Log and Application nodes
const dateTag  = new Date().toISOString().slice(0, 10).replace(/-/g, '');
const randTag  = Math.random().toString(36).slice(2, 6).toUpperCase();

const emailId       = `EMAIL-${dateTag}-${randTag}`;
const applicationId = `APP-${dateTag}-${randTag}`;

return [{
  json: {
    ...upstream,
    ...result,
    emailId,
    applicationId,
  }
}];
```

---

## C — Lookup Application by Company + Role

Use this as a helper inside a Code node placed after the Google Sheets Lookup (Node 9), to filter the result set to the exact Company + Role pair.

```javascript
// $input contains all rows returned by the Sheets Lookup node
const items    = $input.all();
const company  = items[0]?.json?.company  || '';
const role     = items[0]?.json?.role     || '';

// The Sheets lookup returns sheet rows in json — find the one that matches both
// (Node 9 looked up by Company; this filters further by Role)
const allRows = items.map(i => i.json);

// Sheets rows come back with the header names as keys
const match = allRows.find(row =>
  (row['Company'] || '').toLowerCase().trim() === company.toLowerCase().trim() &&
  (row['Role']    || '').toLowerCase().trim() === role.toLowerCase().trim()
);

if (match) {
  return [{ json: { ...items[0].json, ...match, _found: true } }];
} else {
  return [{ json: { ...items[0].json, _found: false } }];
}
```

Then use `{{ $json._found }}` as the IF condition in Node 10.

---

## D — Determine Needs Review

Standalone Code node version if you prefer to calculate `needs_review` as a separate step.

```javascript
const item = $input.first().json;

const needsReview =
  item.confidence < 0.7 ||
  item.email_category === 'unknown' ||
  (item.should_create_or_update_application === true &&
    (item.company === 'Unknown' || item.role === 'Unknown'));

return [{ json: { ...item, needs_review: needsReview } }];
```

---

## E — Prepare Google Sheets Row Data

Normalizes all fields into the exact column order expected by the Applications sheet before the Append/Update node runs.

```javascript
const item = $input.first().json;

// Normalize boolean to string "TRUE"/"FALSE" for Google Sheets checkbox columns
const toSheetBool = (val) => val ? 'TRUE' : 'FALSE';

// Normalize null/undefined to empty string for Sheets (avoids "null" appearing in cells)
const clean = (val) => (val === null || val === undefined) ? '' : String(val);

const applicationRow = {
  'Application ID':          clean(item.applicationId),
  'Application Email Date':  clean(item.receivedDate?.slice(0, 10)),
  'Platform':                clean(item.platform),
  'Company':                 clean(item.company),
  'Role':                    clean(item.role),
  'Job Link':                clean(item.job_link),
  'Current Status':          clean(item.current_status),
  'Latest Email Date':       clean(item.receivedDate?.slice(0, 10)),
  'Latest Email Subject':    clean(item.subject),
  'Latest Email Type':       clean(item.email_category),
  'Priority':                clean(item.priority),
  'Next Action':             clean(item.next_action),
  'Deadline / Interview Date': clean(item.deadline_or_interview_date),
  'Gmail Thread Link':       clean(item.gmailLink),
  'Needs Review':            toSheetBool(item.needs_review),
  'Notes':                   '',
  'Last Updated':            new Date().toISOString(),
};

const emailLogRow = {
  'Email ID':                clean(item.emailId),
  'Gmail Thread ID':         clean(item.threadId),
  'Received Date':           clean(item.receivedDate),
  'Sender':                  clean(item.sender),
  'Subject':                 clean(item.subject),
  'Platform':                clean(item.platform),
  'Detected Company':        clean(item.company),
  'Detected Role':           clean(item.role),
  'Email Category':          clean(item.email_category),
  'Extracted Status':        clean(item.current_status),
  'Priority Signal':         clean(item.priority),
  'Deadline / Interview Date': clean(item.deadline_or_interview_date),
  'Job Link Found':          clean(item.job_link),
  'Gmail Link':              clean(item.gmailLink),
  'Snippet':                 clean(item.snippet),
  'Linked Application ID':   clean(item.applicationId),
  'Processed At':            new Date().toISOString(),
  'Ignore Reason':           item.should_create_or_update_application ? '' : clean(item.reason),
};

return [{
  json: {
    ...item,
    applicationRow,
    emailLogRow,
  }
}];
```

After this node, use `{{ $json.applicationRow['Company'] }}` etc. in downstream Sheets nodes.
