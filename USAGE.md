# Usage — day-to-day operations

How to run, monitor, inspect, debug, reset, and modify the workflow once it's set up.

> First time here? See [`SETUP.md`](./SETUP.md) to bootstrap the system.
> Want to understand *why* things work the way they do? See [`DEVLOG.md`](./DEVLOG.md).

---

## Running the workflow

The active workflow is **Job Application Tracker (Run Once)** (id `ZVbgNvh0hX60OMG8`).
It has a Manual Trigger — clicking **Execute Workflow** in the n8n UI is the only way to start it.

**Typical lifecycle:**

1. Open the workflow in the n8n UI
2. Click **Execute Workflow** (top right)
3. Watch the canvas — nodes light up as they fire
4. When the loop is running, you'll see Split In Batches' counter advance
5. When it finishes, inspect results (see below)

**Expected runtime** (with `category:primary newer_than:6m`):

| Inbox size (Primary, 6mo) | Runtime |
|---|---|
| 100 emails | ~10–15 min |
| 500 emails | ~50–80 min |
| 1,500 emails | ~3–3.5 hours |

Dominant cost: Ollama classification (~1–2 s/email on RTX 3070) + Sheets writes
(~1 s/email). With the cache architecture, Sheets reads happen only twice per
run regardless of email count.

**Resumability:** if the workflow errors mid-run, just click Execute again.
`Filter Already Processed` reads Email Log → builds a Set of every message
already logged → skips those on the next run. You only re-process what didn't
finish.

---

## Monitoring progress while it runs

**In the n8n UI:**
- Open the workflow during execution
- Each node shows a spinner while running, a check when complete
- Click any completed node to see its output in the right panel
- Switch the output panel to **Table view** for a spreadsheet-style preview

**From the shell** (useful for long runs you've backgrounded):
```bash
# Tail n8n's container logs
docker logs -f n8n | tail -100

# Watch GPU usage while Ollama is hammering it
nvidia-smi -l 2

# Count rows currently in Email Log (rough progress indicator)
# Easiest: just open the sheet in your browser and watch rows appear
```

---

## Inspecting results

### a) `Show Classification Results` — best for spot-checking

Inline diagnostic Code node. After a run:
1. Click `Show Classification Results` in the canvas
2. Switch the right-panel output to **Table view**
3. Sort by any column (Email Category, Company, should_create_or_update_application, etc.)

Shows one row per email with: subject, sender, company, role, email_category,
is_job_related, should_create_or_update_application, confidence, needs_review,
reason.

### b) IF node branch counts — quickest pass/fail check

Click `Is Real Job Application?` after a run. The output dropdown shows:
- "Output 0 — N items" → true branch (real applications)
- "Output 1 — M items" → false branch (skipped)

The counts alone tell you the split.

### c) Inspect the cache — what apps did Build Application Cache load?

Add a one-off Code node to a throwaway workflow:
```js
return [{ json: $getWorkflowStaticData('global') }];
```
Click run → see the JSON object including `appsByThread`. (This works only
during a workflow that runs after `Build Application Cache` mutates staticData.)

### d) Pull execution data via API

```bash
KEY="<api-key-from-push_workflow.py>"
BASE="http://localhost:5678/api/v1"

# List recent executions
curl -s -H "X-N8N-API-KEY: $KEY" \
  "$BASE/executions?workflowId=ZVbgNvh0hX60OMG8&limit=5" | python3 -m json.tool

# Full data dump including each node's runtime input/output
curl -s -H "X-N8N-API-KEY: $KEY" \
  "$BASE/executions/<id>?includeData=true" | python3 -m json.tool
```

### e) Inspect the n8n SQLite DB directly

```bash
docker cp n8n:/home/node/.n8n/database.sqlite /tmp/n8n.db
python3 -c "
import sqlite3
con = sqlite3.connect('/tmp/n8n.db')
for r in con.execute(\"SELECT id, name, length(coalesce(staticData,'')) FROM workflow_entity\"):
    print(r)
"
```

---

## Reading the Applications dashboard

Each row = one job application = one Gmail conversation.

Key columns for at-a-glance triage (see [`google-sheets-schema.md`](./google-sheets-schema.md) for full reference):

| Column | What it tells you |
|---|---|
| **H Status** | Current state — sort/filter by this for "what needs my attention" |
| **L Latest Email Type** | Most recent category of activity (e.g., `interview_invitation`) |
| **M Priority** | LLM's priority guess (`high` if interview/offer within 7 days) |
| **K Latest Email Date** | When you last heard from them |
| **N Next Action** | What you should do next (LLM-suggested) |
| **O Needs Review** | TRUE = the LLM was uncertain; double-check this row |
| **R Gmail Thread Link** | Click to jump to the conversation in Gmail |

**Useful sorts/filters:**
- Sort by `Latest Email Date` desc → most recently active applications first
- Filter `Status = "Interview Scheduled"` → upcoming interviews
- Filter `Needs Review = TRUE` → cleanup queue
- Filter `Status = "Offer Received"` → live offers

The identity columns (Application ID, Application Email Date, Platform, Email,
Company, Role, Job Link, Notes, Gmail Thread Link, Gmail Thread ID) are
**never** overwritten by the workflow after the first email — they're set once
when the application is first created.

---

## Reading the Email Log

Each row = one email = the raw audit trail.

Multiple Email Log rows can map to the same `Linked Application ID` (one per
email in the thread). The `Email Category` column tells you what kind of email
it was.

**Most useful uses:**
- Filter `Linked Application ID = APP-...` to see the email history for one application
- Filter `Email Category = unknown` to find emails the LLM gave up on — useful for prompt-tuning insight
- Filter `should_create_or_update_application = FALSE` to see what was skipped
- The `Body` column (W) shows what the LLM actually read

The `Gmail Message ID` column (T) is the **dedup key**. If a row exists with a
given Gmail Message ID, that email won't be reprocessed on the next run.

---

## Resetting state

### Soft reset — re-classify everything from scratch
1. In Google Sheets, delete all rows below row 1 in **Email Log** (keep headers)
2. Optionally also delete data rows from **Applications** for a totally clean run
3. Click Execute Workflow

Result: every email Gmail returns gets fetched and re-classified through Ollama.
Useful when testing prompt changes or model upgrades.

### Hard reset — reprocess only emails since the last run
Don't touch the sheets. Just click Execute again.

Result: `Filter Already Processed` sees the existing Gmail Message IDs in
Email Log → only NEW emails get processed. Fast (often seconds).

### Nuclear reset — wipe everything including n8n state
```bash
docker compose down
docker volume rm n8n_n8n_data       # destroys all workflows, executions, credentials
docker compose up -d
```
Then redo SETUP.md from step 5 onward.

---

## Modifying the workflow

### In the n8n UI (best for one-offs)
Open the workflow, edit nodes, save. n8n persists the change to its SQLite DB.

### Via the JSON file + API (best for reproducible / version-controlled changes)

The repo ships `workflow-run-once.json` — a live export of the workflow.

**Export (re-pull latest state from n8n):**
```bash
python3 - <<'PY'
import json, urllib.request
KEY = "<api-key>"
BASE = "http://localhost:5678/api/v1"
WORKFLOW_ID = "ZVbgNvh0hX60OMG8"

with urllib.request.urlopen(urllib.request.Request(
        f"{BASE}/workflows/{WORKFLOW_ID}",
        headers={"X-N8N-API-KEY": KEY})) as r:
    wf = json.load(r)

export = {k: wf.get(k) for k in ["name","nodes","connections","settings","staticData","pinData"]}
with open("workflow-run-once.json", "w") as f:
    json.dump(export, f, indent=2)
PY
```

**Edit** `workflow-run-once.json` in your editor.

**Push (replace the live workflow with your edits):**
```bash
python3 - <<'PY'
import json, urllib.request
KEY = "<api-key>"
BASE = "http://localhost:5678/api/v1"
WORKFLOW_ID = "ZVbgNvh0hX60OMG8"

with open("workflow-run-once.json") as f:
    wf = json.load(f)

clean = {k: wf[k] for k in ["name","nodes","connections","settings","staticData"]}
payload = json.dumps(clean).encode()
req = urllib.request.Request(f"{BASE}/workflows/{WORKFLOW_ID}",
        data=payload, method="PUT",
        headers={"X-N8N-API-KEY": KEY, "Content-Type": "application/json"})
with urllib.request.urlopen(req) as r:
    out = json.load(r)
print(f"pushed -> {len(out['nodes'])} nodes")
PY
```

> When pushing, send only `name, nodes, connections, settings, staticData`.
> Read-only fields (`id`, `active`, `createdAt`, `updatedAt`) will 400.

The API key is hardcoded in `push_workflow.py` — extract it from there or generate a new one in n8n: **Settings → n8n API → Create API key**.

---

## Updating the prompt

The classifier prompt lives inside the workflow, in the `Ollama Classify` node's
`jsonBody` parameter (the `system` field). To change it:

1. Either edit it in the n8n UI (Ollama Classify node → Body)
2. Or edit `workflow-run-once.json` and push via API
3. Either way, also update [`ollama-classifier-prompt.md`](./ollama-classifier-prompt.md) so the doc reflects reality

After a prompt change, do a soft reset (clear Email Log) and re-run to see the
new prompt's effect on past emails.

---

## Swapping the Ollama model

To use a different model (e.g. mistral, llama3.3, qwen):

1. `ollama pull <model-name>` on the host
2. Edit the `Ollama Classify` node's body — change `"model": "llama3.1:8b"` to your model
3. Save and run a smoke test

Tips:
- Bigger model = slower but more accurate
- The model must support `format: "json"` reliably (llama3.x, mistral, qwen2.5+, phi3 all do)
- Watch GPU memory: 4–5 GB quantized models fit comfortably on an 8 GB card

---

## Troubleshooting

### "Connection closed unexpectedly" mid-run on `Get a message`
Transient Gmail API hiccup. The current workflow doesn't have retry logic, so
the run errors out. The completed iterations are safe (Email Log has them).
Click Execute again to resume — dedup picks up where you stopped.

### "Quota exceeded for Read requests per minute"
You're hitting Google's 60-reads/min Sheets quota. The cache architecture
should keep you well under this. If you still hit it:
1. Confirm `Read Email Log Rows` and `Get Application Rows` have `executeOnce: true`
2. Re-add a `Wait` node (1.5 s) inside the loop as a throttle
3. Reduce the time window (e.g. `newer_than:1m`) for a smaller per-run burst

### IF node routes everything to FALSE even though Ollama returned correctly
Almost certainly the **Sheets-strips-fields gotcha**. The Sheets node's output
replaces input keys with sheet-column names. If the IF condition reads
`$json.should_create_or_update_application` but that field isn't a column in
Email Log, it'll be `undefined` after the Sheets node.

Fix: either add the field as a column in Email Log (current approach), or
change the IF condition to read upstream:
`{{ $('Parse Ollama Response').first().json.should_create_or_update_application }}`

### Column-name shift errors after editing a sheet
"Column names were updated after the node's setup. Updated columns: X → Y, ..."

You inserted a column in the middle of the sheet, shifting everything right by
one. Either:
1. Move the new column to the END of the sheet, or
2. Re-save the Sheets node so n8n caches the new schema, or
3. Update the node's `schema` array via API to match the new order

### staticData not persisting across runs
**Manual executions don't persist staticData** (n8n source confirms this in
`execution-lifecycle-hooks.js:252`). This is by design. If you need cross-run
state, write it to a Sheet instead of staticData. The current workflow uses
Email Log for cross-run dedup precisely for this reason.

### Everything tagged as `unknown` / model giving up
Three possible causes:
1. **Ollama unreachable**: from container's perspective use
   `http://host.docker.internal:11434`. Confirm `ollama list` shows your model.
2. **Wrong model loaded**: smaller models (qwen3.5:2b) often fail to produce
   valid JSON for this prompt. Use `llama3.1:8b` or larger.
3. **Truly unknown emails**: the new prompt deliberately uses `unknown` only
   for genuinely non-job-related emails. If your Primary tab has lots of
   personal/transactional/newsletter content, expect a chunk of `unknown` rows
   — this is correct behavior.

---

## Pulling a run summary

Quick script to print the latest execution's stats:

```bash
python3 - <<'PY'
import json, urllib.request, datetime as dt
from collections import Counter

KEY = "<api-key>"
BASE = "http://localhost:5678/api/v1"
WORKFLOW_ID = "ZVbgNvh0hX60OMG8"

with urllib.request.urlopen(urllib.request.Request(
        f"{BASE}/executions?workflowId={WORKFLOW_ID}&limit=1",
        headers={"X-N8N-API-KEY": KEY})) as r:
    eid = json.load(r)['data'][0]['id']

with urllib.request.urlopen(urllib.request.Request(
        f"{BASE}/executions/{eid}?includeData=true",
        headers={"X-N8N-API-KEY": KEY})) as r:
    ex = json.load(r)

runs = ex['data']['resultData']['runData'].get('Parse Ollama Response', [])
cat, sc = Counter(), Counter()
for r in runs:
    if r.get('error'): continue
    for it in r.get('data',{}).get('main',[[]])[0] or []:
        j = it['json']
        cat[j.get('email_category')] += 1
        sc[j.get('should_create_or_update_application')] += 1

print(f"Execution {eid}")
print(f"Classified: {sum(cat.values())} emails")
print("Categories:", dict(cat.most_common()))
print("should_create:", dict(sc))
PY
```

---

## When something looks weird, check in this order

1. **Refresh the n8n UI tab** — n8n caches the workflow canvas; if you pushed via API recently, you might be looking at stale node configs
2. **Open the failing node** → look at its actual input data in the right panel → see what fields are present (this is how you catch the Sheets-strips-fields gotcha)
3. **Pull the execution data via API** (above) → walk through node-by-node
4. **Check** [`DEVLOG.md`](./DEVLOG.md) **→ "Gotchas worth remembering"** — most weird behavior we've already hit and documented there
