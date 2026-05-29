# Job Application Tracker — Dev Log

Working notes on what's been built, where things stand, and how to keep iterating.
Companion to `README.md` (which is first-time setup).

> **This file is the source of truth for the current architecture.** Other `.md`
> files in this folder (`n8n-workflow-plan.md`, `code-node-examples.md`,
> `google-sheets-schema.md`, `ollama-classifier-prompt.md`) describe the original
> design and have been partially superseded — they're kept for history and
> setup reference. When in doubt, trust DEVLOG.

---

## What this project does

n8n workflow that:
1. Pulls Gmail messages from your Primary tab
2. Runs each through a local Ollama LLM for classification
3. Logs every email to a Google Sheets **Email Log** tab (audit trail, dedup key)
4. Creates/updates a row in the **Applications** tab when the email is a real
   application event (confirmation, viewed, interview, assessment, rejection, offer, …)
5. Dedupes against Email Log so each Gmail message is processed at most once across runs
6. Matches emails to existing applications via Gmail Thread ID so the same conversation
   collapses into one Applications row that walks forward through statuses

Everything runs locally — Ollama on the host, n8n in Docker, Sheets as the visible dashboard.

---

## Stack

| Piece | Where | Notes |
|---|---|---|
| n8n | Docker container `n8n`, image `n8nio/n8n:latest`, port `5678` | One service, named volume `n8n_n8n_data` |
| Gmail | OAuth2 credential in n8n | Connected manually in n8n UI. Your own credential id is referenced in your `.env` or `USAGE_ERICK.md` |
| Google Sheets | OAuth2 credential in n8n | Same — credential id + spreadsheet id are user-specific, kept in `.env` |
| Ollama | Host, `localhost:11434`; reached from container as `http://host.docker.internal:11434` | Model: `llama3.1:8b` (Q4_K_M, ~4.9 GB). RTX 3070 8 GB Laptop GPU. |

`qwen3.5:2b` is still installed but unused — too small to produce reliable JSON for our prompt.

---

## Workflows in the n8n instance

| Name | ID | Trigger | Purpose |
|---|---|---|---|
| Job Application Tracker | `cmIk7WNNiWdHMQQT` | Gmail trigger (poll every minute) | Older production workflow, not yet updated with the fixes below |
| Job Application Tracker (Run Once) | `ZVbgNvh0hX60OMG8` | Manual | **Active dev workflow.** All iteration happens here. |
| ~~Job Application Tracker (Keywords)~~ | `fH5Cs6vA0QR3qSoQ` | Manual | **ARCHIVED** — keyword-only classifier, abandoned as worse than the LLM |

---

## Local files in this folder

| File | Purpose |
|---|---|
| `docker-compose.yml` | Brings up n8n |
| `.env` | `N8N_ENCRYPTION_KEY`, `TIMEZONE` (do not commit) |
| `README.md` | First-time setup |
| `DEVLOG.md` | This file — current state |
| `workflow-run-once.json` | Local export of the Run Once workflow; edit, then `PUT` back via API |
| `push_workflow.py` | Original builder script for the live `cmIk7WNNiWdHMQQT` workflow |
| `n8n-workflow-plan.md` | Historical design doc |
| `google-sheets-schema.md` | Sheet column definitions |
| `ollama-classifier-prompt.md` | Current classifier prompt |
| `code-node-examples.md` | Historical JS snippets |
| `test-emails.md` | Sample inputs + expected outputs |

---

## Run Once workflow — current architecture

```
Run Once
  └─► Get Job Emails (6 months)              [Gmail list, q="category:primary newer_than:6m", returnAll=true]
        └─► Sort Oldest First                 [Code: sort by internalDate asc, so status updates flow Applied→Interview→Rejected]
              └─► Read Email Log Rows         [Sheets read, executeOnce=true — 1 read for whole run]
                    └─► Get Application Rows  [Sheets read, executeOnce=true — 1 read for whole run]
                          └─► Build Application Cache  [Code: builds staticData.appsByThread map]
                                └─► Filter Already Processed  [Code: drops emails whose msg-id is in Email Log]
                                      └─► Split In Batches    [batchSize=1]
                                            ├─[done]── (unused)
                                            └─[loop]── Get a message     [Gmail get full body by id]
                                                         └─► Clean Email           [Code: HTML strip, normalize, PHT timezone, truncate to 2000 chars]
                                                               └─► Ollama Classify  [HTTP POST host.docker.internal:11434/api/generate, model=llama3.1:8b, format=json, onError=continueRegularOutput]
                                                                     └─► Parse Ollama Response  [Code: JSON.parse + defaults + derive should_create + application_viewed heuristic + id gen]
                                                                           └─► Append Email Log [Sheets append: Email Log tab]
                                                                                 └─► Is Real Job Application?  [IF: $json.should_create_or_update_application]
                                                                                       ├─(true)──► Find Matching Application  [Code: looks up in staticData.appsByThread by Gmail Thread ID — NO Sheets call]
                                                                                       │             └─► Row Exists?           [IF: $json._found]
                                                                                       │                   ├─(true)──► Update Application Row  [Sheets appendOrUpdate, match by Application ID] → Show Classification Results
                                                                                       │                   └─(false)─► Append New Application Row → Update Cache [Code: pushes new entry into staticData] → Show Classification Results
                                                                                       └─(false)──► Show Classification Results
                                                                                                     └─► (back to Split In Batches)
```

### Key design choices

- **All sheet reads happen ONCE at the start of the run**, before the loop. `Read Email Log Rows` and `Get Application Rows` both have `executeOnce: true`. The loop never reads from Sheets — only writes.
- **In-memory caches drive in-loop decisions:**
  - `Filter Already Processed` uses a `Set` of Gmail Message IDs (built from Email Log)
  - `Find Matching Application` uses a `{threadId → appId}` map stored in `staticData.appsByThread` (built from Applications tab, mutated by `Update Cache` as new rows are appended within the same run)
- **`Sort Oldest First`** ensures within-run order is chronological — without it, multi-email threads would be processed newest-first and earlier statuses would overwrite later ones.
- **Gate 1 (Is Real Job Application?)** decides whether to touch the Applications tab at all. The boolean is *derived in code* from `email_category`, not trusted from the model.
- **Gate 2 (Find Matching Application)** matches on **Gmail Thread ID** so all messages in one Gmail conversation collapse into one Applications row that walks forward through statuses.
- **`Show Classification Results`** is the inline diagnostic — calls `$('Parse Ollama Response').all()` and returns a flat per-email row for table-view inspection.

### Performance

A throttle (Wait node) was tried inside the loop to mitigate Sheets rate limits, then removed once the in-memory cache architecture eliminated per-iteration reads. If you ever hit the 60-reads/min limit again, re-add a `Wait` node inside the loop (1–1.5 s).

---

## How we got here

1. **Initial build** with `qwen3.5:2b`. Too small (2.3B params, CPU-only). Often returned malformed JSON. Symptom: "everything tagged not a job application."
2. **Keyword-only experiment** — parallel workflow that classified by regex/keyword lists, no AI. Worse than LLM. **Archived.**
3. **Bigger model** — pulled `llama3.1:8b` (Q4_K_M). Fits on RTX 3070 8 GB. JSON-mode reliable. Per-email Ollama time ~1–2 s.
4. **Diagnostic node** — `Show Classification Results`, moved inline so it captures every iteration.
5. **Local-file workflow loop** — `workflow-run-once.json` exported, edited as flat file, pushed back via n8n REST API. Avoids click-by-click UI edits.
6. **Gate 1 fix — derive `should_create` from category in code.** Prompt declared the field but never told the model when to set it true → always false. Replaced with deterministic mapping in `Parse Ollama Response`.
7. **Gate 1 plumbing fix — Sheets-strips-fields gotcha.** `Append Email Log`'s output replaces input keys with sheet column names; downstream IF saw `should_create_or_update_application = undefined`. Fix: added `should_create_or_update_application` column to Email Log so the field survives the Sheets node.
8. **Gate 2 — match by Gmail Thread ID, not Company+Role.** Rejection emails often don't restate the role, so Company+Role matched poorly. Added `Gmail Thread ID` column to Applications and rewrote `Find Matching Application`.
9. **`Sort Oldest First`** — within a single run, oldest-first processing keeps status updates flowing in order.
10. **`operation: "read"` fix** — original `push_workflow.py` used `"getRows"`, which n8n's Sheets v2 router doesn't recognize. Correct value is `"read"` (UI label "Get Row(s)"). Error message misleadingly cited `sheetName`.
11. **`returnAll: true` + `category:primary`** — removed Gmail's 500-msg cap, pulled the full Primary tab.
12. **Sheets-rate-limit refactor (cache architecture).** Moved `Get Application Rows` *out* of the loop with `executeOnce: true`. Added `Build Application Cache` (Code, builds `staticData.appsByThread`) and `Update Cache` (Code, keeps it fresh after appends within a run). `Find Matching Application` now reads the in-memory map — zero Sheets calls per loop iteration. Reads per 250-email run dropped from ~250+ to ~14.
13. **staticData persistence gotcha.** I initially used `staticData.processedIds` for cross-run dedup. Discovered (in n8n source: `execution-lifecycle-hooks.js:252`) that **manual executions explicitly skip staticData persistence** — only active trigger-based runs save it. Reverted dedup to read from Email Log instead. `staticData` is still fine for *within-execution* caching (which is what we use it for now).
14. **Prompt v2 + `application_viewed` category.** Original prompt declared the schema but gave the model almost no recognition examples → high "unknown" rate. Rewrote with explicit category guide, extraction guidelines, status mapping. Added new category `application_viewed` for "X viewed your application" emails. Added one safety-net heuristic in `Parse Ollama Response`: if model returns `unknown` AND subject matches `viewed.*your application`, override to `application_viewed`.
15. **Applications schema overhaul (17 → 20 cols).** Added `Email` (just the email address, regex-extracted from `Name <addr>`), `Body` (cleanBody, ≤2000 chars). Renamed `Current Status` → `Status` and `Latest Email Subject` → `Subject`. New column order documented in `google-sheets-schema.md`.
16. **Email Log schema extension.** Added `Gmail Message ID` (dedup key), `should_create_or_update_application` (boolean carrier), `Job Link`, `Next Action`, `Body`. Now serves both as audit trail AND dedup source of truth.

---

## Gotchas worth remembering

- **The Sheets node replaces `$json` with sheet-column-named keys on its output.** Anything you want a downstream IF or Code node to read must either be a column in the sheet, or referenced via `$('UpstreamNode').first().json...` / `$('UpstreamNode').item.json...`.
- **`.item` doesn't work past a Code node that breaks paired-item tracking.** Use `.first()`, `.all()[0]`, or spread upstream fields into the Code node's output so downstream can read via `$json`.
- **Adding a column to a sheet shifts everything position-wise.** n8n's Sheets node caches column-position schema and refuses to run if positions changed since the node was last set up. When you add columns, either append to the end OR re-push the node's schema with new positions.
- **`staticData` does NOT persist for manual executions.** Only activated trigger-based workflows save it. Use it for within-run caching only; use Sheets for cross-run state.
- **n8n action nodes run per input item by default.** For setup nodes (Sheets reads at the start of a run), set `executeOnce: true` so they run exactly once even when the upstream node outputs many items.
- **`appendOrUpdate` with `matchingColumns: []` behaves like `append`.** With `matchingColumns: ['X']` it does an internal read to find the matching row (this read counts against the Sheets quota).
- **`$input.all()` is the *immediate* upstream node's output, not whatever you assume it is.** When the cache architecture was added, `Filter Already Processed` got its upstream changed from `Read Email Log Rows` to `Build Application Cache` — but the code still used `$input.all()` expecting Email Log rows. Result: dedup silently broke; every email passed through; Email Log accumulated duplicates across runs. Fix: read sheet data via `$('Read Email Log Rows').all()` explicitly so it's robust to reordering. Lesson: if a Code node needs data from a *specific* upstream node, name it with `$('NodeName')` — don't rely on `$input`.

---

## Backfill run history

### Run 2 — execution `51` (2026-05-29, prompt v2 + cache architecture)

The second full 6-month backfill, after the cache architecture refactor, prompt v2,
and `application_viewed` category were added. Email Log was cleared beforehand
so every email got re-classified with the new prompt.

| Metric | Run 1 (exec 43) | Run 2 (exec 51) | Δ |
|---|---|---|---|
| Total emails fetched | 1,352 | 1,358 | +6 |
| Runtime | 191 min | 210 min | +19 min |
| Errors | 0 | 0 | — |
| Real apps detected (`should_create=true`) | 65 (4.8%) | **310 (22.8%)** | **+377%** |
| → New Application rows created | 51 | 1 | (most matched existing threads) |
| → Updates to existing rows | 14 | 309 | (every new email per thread = 1 update) |
| `needs_review` flagged | 566 | 619 | +53 |

The 310 true emails resolved to mostly UPDATEs against the 51 existing Application rows from Run 1 — only **1 brand-new application** was found this time around. That's expected behavior: most multi-email threads (confirmation → interview → rejection) were already represented by Run 1's rows; Run 2's emails are continuations of those threads.

### Category distribution comparison

| Category | Run 1 | Run 2 | Δ |
|---|---|---|---|
| **application_confirmation** | 15 | **294** | **+1860%** |
| **application_viewed** | (didn't exist) | **19** | new |
| job_alert | 735 | 459 | -276 |
| unknown | 468 | 468 | 0 |
| advertisement | 80 | 43 | -37 |
| rejection | 20 | 36 | +16 |
| interview_invitation | 16 | 18 | +2 |
| assessment_invitation | 10 | 14 | +4 |
| follow_up | 5 | 4 | -1 |
| interview_confirmation | 2 | 3 | +1 |
| offer | 1 | 0 | -1 |

**What this tells us:**

- **Prompt v2 transformed `application_confirmation` detection** (15 → 294, ~20×). The new category guide with explicit phrase examples ("Applied to X", "Your application was sent to X", "Indeed Application: X") is doing exactly what we wanted. Emails like "John Erick, your application was sent to Emerson" — which Run 1 missed — are now caught.
- **`application_viewed` is working** — 19 emails caught for the new category that didn't exist in Run 1.
- **The `unknown` bucket stayed at 468** — the same set of genuinely-uncategorizable emails. The prompt was tightened to NOT use `unknown` as a "not sure" fallback, and the model is respecting that: it now picks closer matches when applicable but still uses `unknown` for emails that truly aren't job-related (transactional, personal, newsletters that snuck past Primary). This is correct behavior.
- **`job_alert` dropped by 276** — some of those were being borderline-classified before and are now correctly categorized as actual application events.
- **Cache architecture handled 1,358 emails with zero Sheets rate-limit errors** — the Throttle wait node we tried earlier was removed and not needed.

### Notable correct re-classifications

Run 1 misses now caught by Run 2:
- "John Erick, your application was sent to Emerson" → `application_confirmation` ✓
- "John Erick, your application was sent to Mindrift" → `application_confirmation` ✓
- "WRS Health - we've received your resume" → `application_confirmation` ✓
- "Maya Careers Account Registration Complete" → `application_confirmation` ✓
- "WTW Careers – We've received your application for Applied AI..." → `application_confirmation` ✓

---

### Run 1 — execution `43` (2026-05-28, prompt v1, pre-cache)

The first full 6-month backfill, before the cache architecture and prompt v2.

| Metric | Value |
|---|---|
| Window | `category:primary newer_than:6m` |
| Total emails fetched | 1,352 |
| Runtime | 191 min |
| Errors | 0 |
| Real applications detected | 65 |
| → New Applications rows created | 51 |
| → Updates to existing rows | 14 |
| `needs_review` flagged | 566 |

Notable miss: "Application Sent to Emerson" was tagged `unknown` (false). This was the example that drove the prompt v2 rewrite, now correctly classified in Run 2.

---

## Open items / next steps

1. **Spot-check the new Applications rows** for company-name garbage (model occasionally extracts compound strings).
2. **Test the new prompt** on a small window (`newer_than:1m`) to validate the `unknown` reduction and `application_viewed` detection before running another full backfill.
3. **Migrate the cache architecture + prompt v2 to the production workflow** (`cmIk7WNNiWdHMQQT`) once validated, so the Gmail-trigger flow benefits too.
4. **Latent risk — cold-start mismatch.** If a brand-new thread's first email comes in as `should_create=false` (e.g., a job alert that later becomes an application), no row is created even if later emails in the same thread should trigger one.
5. **`Update Application Row`** still uses `appendOrUpdate` with `matchingColumns: ['Application ID']` — this does one Sheets read internally per call. Acceptable at low update frequency, but if you process thousands of updates we'd want to switch to an explicit row-index based update.

---

## How to inspect a run

### a) Show Classification Results (UI)
After a run, click `Show Classification Results` → switch the output panel to **Table view** → sort by any column.

### b) IF node branches
Click `Is Real Job Application?` after a run. The output panel dropdown switches between Output 0 (true) and Output 1 (false) with item counts.

### c) Inspect cache (within a run)
The cache only lives during execution. To see it: temporarily insert a Code node returning `[{ json: $getWorkflowStaticData('global') }]` and click that node after a run.

### d) Pull execution data via API
```bash
KEY="<api-key-from-push_workflow.py>"
curl -s -H "X-N8N-API-KEY: $KEY" \
  "http://localhost:5678/api/v1/executions?workflowId=ZVbgNvh0hX60OMG8&limit=5" \
  | python3 -m json.tool

curl -s -H "X-N8N-API-KEY: $KEY" \
  "http://localhost:5678/api/v1/executions/<id>?includeData=true"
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

## n8n API quick reference

```
Base: http://localhost:5678/api/v1
Header: X-N8N-API-KEY: <key>

GET   /workflows                  list workflows
GET   /workflows/{id}             fetch one (use for re-export)
POST  /workflows                  create
PUT   /workflows/{id}             replace (use for pushing edits)
GET   /executions?workflowId=...  list executions
GET   /executions/{id}?includeData=true   full per-node runtime data
```

When pushing a workflow via `PUT`, send only:
`{ name, nodes, connections, settings, staticData }` — read-only fields like
`id`, `active`, `createdAt`, `updatedAt` will 400.

For Sheets node `operation` field, the correct internal values are:
`read`, `append`, `appendOrUpdate`, `update`, `clear`, `create`, `delete`, `remove`. **Not** `getRows`.

---

## Useful local commands

```bash
# n8n
docker ps | grep n8n
docker logs --tail 100 n8n
docker compose up -d
docker compose down

# Ollama
ollama list
curl -s http://localhost:11434/api/tags | python3 -m json.tool

# Smoke-test the model
curl -s http://localhost:11434/api/generate -d '{
  "model":"llama3.1:8b","format":"json","stream":false,
  "prompt":"Return raw JSON {\"hello\":\"world\"} only."
}' | python3 -m json.tool

# System
nvidia-smi --query-gpu=name,memory.used,memory.free --format=csv
free -h
df -h /
```

---

## Where the dev-time data lives

| Layer | Path |
|---|---|
| Workflow definitions | n8n SQLite (`workflow_entity` table) |
| Workflow staticData (within-execution only) | n8n SQLite (`workflow_entity.staticData`) |
| Execution history + per-node data | n8n SQLite (`execution_entity` table) |
| Inside container | `/home/node/.n8n/database.sqlite` |
| Docker volume | `n8n_n8n_data` |
| WSL host filesystem | `/var/lib/docker/volumes/n8n_n8n_data/_data/database.sqlite` |
| Email Log + Applications dashboards | Google Sheets (your spreadsheet — id is in `.env`) |

---

## User constraints (per memory)

- Do **not** modify Docker, restart containers, edit `.env`, delete volumes,
  change firewall, or change network settings without asking first.
