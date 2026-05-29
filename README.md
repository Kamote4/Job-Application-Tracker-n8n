# 📬 Job Application Tracker

> Automatically classify every job-related email in your Gmail with a **local LLM**, and turn it into a **live spreadsheet dashboard** — no third-party AI service, no data sent off your machine.

Built with [n8n](https://n8n.io) + [Ollama](https://ollama.com) (`llama3.1:8b`) + Gmail API + Google Sheets.

![Workflow canvas in n8n](docs/images/workflow-canvas.png)

*The full workflow: Gmail → sort → dedup → classify with local LLM → log + decide → update or append to the Applications dashboard.*

---

## What you get

A Google Sheets dashboard with two tabs:

- **Applications** — one row per unique application. Status walks forward as new emails arrive in the same Gmail thread: *Applied → Assessment Sent → Interview Scheduled → Rejected / Offer Received*.
- **Email Log** — one row per email. Full audit trail of what was processed, what the LLM thought, and why.

### Real numbers from a 6-month backfill on a real inbox

| Metric | Value |
|---|---|
| Emails scanned | **1,358** |
| Real job applications detected | **310** (22.8%) |
| Unique applications tracked | **51** |
| Errors | **0** |
| Runtime | ~3.5 hrs on RTX 3070 Laptop |
| API cost | **$0** (Ollama runs locally) |

Full results and comparison vs. v1 prompt: see [`DEVLOG.md`](./DEVLOG.md).

---

## How it works

```
Gmail Primary tab
   │
   ▼
n8n workflow (manual or scheduled)
   │
   ├─ Sort oldest-first
   ├─ Read Email Log → dedup against Gmail Message IDs already processed
   ├─ Read Applications → cache thread-id → app-id map in memory
   │
   └─ For each new email:
         │
         ├─ Fetch full body from Gmail
         ├─ Clean (HTML strip, normalize, truncate to 2000 chars)
         ├─ Classify with Ollama llama3.1:8b (JSON mode)
         ├─ Append to Email Log sheet
         │
         └─ If real application event:
               ├─ Lookup in cache by Gmail Thread ID
               ├─ Match found → UPDATE existing Applications row
               └─ No match    → APPEND new Applications row
```

**Why this design?**

- **All Sheets reads happen once at the start of the run** (cache architecture). Inside the loop, lookups hit in-memory data — no Sheets API calls per email. Lets you process 1,000+ emails without hitting the 60-reads/min quota.
- **Cross-run dedup via Email Log**, not n8n's `staticData` — `staticData` doesn't persist on manual executions (an n8n quirk we hit and worked around).
- **Match by Gmail Thread ID, not Company+Role** — thread ID is stable and unique; LLM-extracted role text isn't.

Full architectural rationale and the gotchas we hit: [`DEVLOG.md`](./DEVLOG.md).

---

## Quick start

> Tested on Ubuntu in WSL2 + Docker Desktop. Should work on macOS and native Linux.
> Full step-by-step guide: [`SETUP.md`](./SETUP.md).

```bash
# 1. Install Ollama + the model
curl -fsSL https://ollama.com/install.sh | sh
ollama pull llama3.1:8b

# 2. Set up your env
cp .env.example .env
echo "N8N_ENCRYPTION_KEY=$(openssl rand -hex 32)" >> .env

# 3. Start n8n
docker compose up -d

# 4. Open n8n at http://localhost:5678
#    - Create account
#    - Connect Gmail OAuth2 and Google Sheets OAuth2 credentials
#      (see SETUP.md step 4 for Google Cloud setup)

# 5. Create a Google Sheet with two tabs (Applications, Email Log)
#    using the schemas in google-sheets-schema.md

# 6. Import the workflow
#    n8n → Workflows → Import from File → workflow-run-once.json
#    Open each node, reconnect your credentials + spreadsheet id

# 7. Click Execute Workflow → watch the dashboard fill up
```

For day-to-day usage (running, inspecting, resetting, debugging): [`USAGE.md`](./USAGE.md).

---

## Features

- 🤖 **Local LLM** — `llama3.1:8b` runs on your machine via Ollama. Zero external AI cost. Email content never leaves your network.
- 📦 **Self-contained** — n8n in Docker + Ollama on host. No cloud services to manage.
- 🔁 **Resumable** — kill it mid-run, click execute again, picks up where it stopped (Email Log is the source of truth).
- 🧩 **Smart matching** — multi-email threads (confirmation → interview → rejection) collapse into one Applications row that updates over time.
- 🎯 **11 email categories** — application confirmation, viewed, assessment, interview invite, interview confirmation, rejection, offer, follow-up, job alert, advertisement, unknown.
- 🛡️ **Quota-safe** — single Sheets read at start of run, then everything in memory. No per-email Sheets calls.
- 📝 **Auditable** — every email is logged with the model's reasoning, so you can spot-check classifications and tune the prompt.

---

## Tech stack

| Component | Role | Where it runs |
|---|---|---|
| **n8n** (Docker) | Workflow orchestration | Container, port 5678 |
| **Ollama** + `llama3.1:8b` | LLM classifier (JSON-mode) | Host, port 11434 |
| **Gmail API** | Email source | Google (OAuth2) |
| **Google Sheets** | Dashboard + audit + dedup | Google (OAuth2) |
| Python 3 (optional) | Edit workflow via n8n API | Host |

Hardware tested on: Windows 11 + WSL2, NVIDIA RTX 3070 Laptop (8 GB VRAM), 16 GB RAM.

---

## Documentation

| File | What's in it |
|---|---|
| [`SETUP.md`](./SETUP.md) | Step-by-step bootstrap from a fresh machine |
| [`USAGE.md`](./USAGE.md) | Day-to-day: running, inspecting, resetting, editing |
| [`DEVLOG.md`](./DEVLOG.md) | Architecture decisions, run history, gotchas |
| [`google-sheets-schema.md`](./google-sheets-schema.md) | Sheet column reference |
| [`ollama-classifier-prompt.md`](./ollama-classifier-prompt.md) | The LLM prompt and how it's built |
| [`workflow-run-once.json`](./workflow-run-once.json) | The shareable workflow — import into n8n |

---

## Customizing

**Try a different model:**
```bash
ollama pull mistral
# Then edit Ollama Classify node in n8n → change "model": "mistral"
```

**Add or change email categories** — edit the system prompt in `Ollama Classify` (and update [`ollama-classifier-prompt.md`](./ollama-classifier-prompt.md) so they stay in sync).

**Change matching logic** — `Find Matching Application` is a Code node, currently matches by Gmail Thread ID. You can match by anything (subject prefix, sender domain, custom rules).

**Run on a schedule** — replace the Manual Trigger with a Schedule Trigger or Gmail Trigger to run automatically. Note: `staticData` only persists for trigger-based runs, so cross-run dedup *also* works without Email Log lookups if you switch.

---

## Caveats & limitations

- **Manual runs in n8n don't persist `staticData`** — we use Email Log for cross-run dedup instead. Don't be surprised if you read about staticData elsewhere and find it empty after manual runs.
- **Sheets has a 60-reads/min quota per user** — the cache architecture stays well under, but if you fork the workflow and add per-iteration Sheets reads back, you'll hit it.
- **First Ollama request is slow** (~10–20 s while the model loads into VRAM). Subsequent ones are ~1–2 s.
- **`unknown` is a real bucket** — about 35% of typical Primary inbox content (personal mail, transactional, newsletters that snuck past the filter) genuinely isn't job-related. This is correct behavior, not a bug.

---

## License

Add your preferred license (e.g. MIT). No license is included by default.

---

## Acknowledgements

- [n8n](https://n8n.io) — fair-code workflow automation
- [Ollama](https://ollama.com) — local LLM serving
- [Meta Llama 3.1](https://llama.meta.com/) — the classifier model
