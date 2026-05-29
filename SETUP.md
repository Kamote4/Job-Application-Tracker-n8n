# Setup — from a fresh machine

Step-by-step guide to bootstrap the entire system. Allow ~30–60 minutes if you
hit no snags. Most of the time is Google OAuth setup and the first Ollama model
pull.

> Already running and want to use/debug it? Read [`USAGE.md`](./USAGE.md) instead.
> Want to understand *why* things work the way they do? See [`DEVLOG.md`](./DEVLOG.md).

---

## 0. Prerequisites

Hardware:
- Linux/macOS/WSL2 host
- 16 GB RAM (8 GB will work but tight with `llama3.1:8b`)
- An NVIDIA GPU with 6+ GB VRAM (CPU-only also works but each email takes ~30 s instead of ~1 s)

Accounts:
- A Google account with Gmail and Google Sheets access
- Permission to create OAuth credentials in a Google Cloud project (free tier is fine)

Software (installed below):
- Docker Desktop with WSL2 integration (Windows) or Docker Engine (Linux)
- Ollama
- Python 3 (only needed if you'll edit the workflow via API)

---

## 1. Install Docker

**Windows + WSL2:**
1. Install Docker Desktop from https://www.docker.com/products/docker-desktop
2. Settings → Resources → WSL Integration → enable for your distro
3. Restart your WSL session

**Linux:**
```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER   # re-login after this
```

Verify:
```bash
docker --version          # should print a version
docker compose version    # should print a version
```

---

## 2. Install Ollama and pull the model

```bash
# Install (Linux/WSL)
curl -fsSL https://ollama.com/install.sh | sh

# Verify the daemon is up
curl -s http://localhost:11434/api/tags

# Pull the model used by the classifier (~4.9 GB download)
ollama pull llama3.1:8b
```

Verify the model is loaded and queryable:
```bash
ollama list                                        # llama3.1:8b should be listed
curl -s http://localhost:11434/api/generate -d '{
  "model":"llama3.1:8b", "format":"json", "stream":false,
  "prompt":"Return raw JSON {\"hello\":\"world\"} only."
}' | python3 -m json.tool
```

The first request takes ~10–20 s while the model loads into VRAM. Subsequent ones are ~1–2 s.

---

## 3. Start n8n in Docker

From this folder:

```bash
# Create your .env from the template
cp .env.example .env

# Edit .env and set N8N_ENCRYPTION_KEY to a random 64-char hex string:
openssl rand -hex 32                 # paste the output into N8N_ENCRYPTION_KEY=
# Also set TIMEZONE if you want non-default (defaults to America/Chicago)

# Start n8n
docker compose up -d

# Verify
docker ps | grep n8n                 # status: Up
curl -o /dev/null -w "%{http_code}\n" http://localhost:5678   # should print 200
```

Open n8n: http://localhost:5678 — create your owner account on first launch.

---

## 4. Set up Google OAuth (one-time)

This gives n8n the keys to read Gmail and write Sheets on your behalf.

**Create a Google Cloud project + OAuth client:**

1. Go to https://console.cloud.google.com/
2. Create a new project (or pick an existing one)
3. Enable the **Gmail API** and **Google Sheets API**
   - Navigate: APIs & Services → Library → search and Enable each one
4. APIs & Services → OAuth consent screen
   - User type: External (unless you have Workspace)
   - App name, support email — anything
   - Add yourself as a Test User (under Audience/Test users)
5. APIs & Services → Credentials → Create Credentials → OAuth client ID
   - Application type: **Web application**
   - Authorized redirect URI: `http://localhost:5678/rest/oauth2-credential/callback`
   - Save and download the Client ID and Client Secret

---

## 5. Connect Gmail in n8n

1. In n8n: **Credentials → Create New Credential**
2. Search for **Gmail OAuth2 API**
3. Paste Client ID and Client Secret from step 4
4. Click **Sign in with Google** — authorize your account in the popup
5. Save (n8n stores it encrypted using your `N8N_ENCRYPTION_KEY`)

---

## 6. Connect Google Sheets in n8n

1. In n8n: **Credentials → Create New Credential**
2. Search for **Google Sheets OAuth2 API**
3. Reuse the **same Client ID and Client Secret** from step 4 (same Google Cloud project covers both APIs)
4. Click **Sign in with Google** and authorize
5. Save

---

## 7. Create the Google Sheets dashboard

Create a new Google Sheet and rename two tabs to exactly:

- `Applications`
- `Email Log`

Then add headers per [`google-sheets-schema.md`](./google-sheets-schema.md):

- Applications: 20 columns in row 1, columns A → T (Application ID through Gmail Thread ID)
- Email Log: 23 columns in row 1, columns A → W (Email ID through Body)

**Important:** column names must match exactly (case + spelling). n8n's Sheets node maps by header name.

Note the **Spreadsheet ID** — it's the long string in the sheet's URL between `/d/` and `/edit`. You'll paste it into the workflow nodes in the next step.

---

## 8. Import the workflow

The repo ships `workflow-run-once.json` — a complete sanitized export of the production-tested workflow. Sensitive identifiers (credential ids, spreadsheet id) have been replaced with placeholder strings that you'll fill in below.

In n8n:

1. Workflows → **Import from File** → select `workflow-run-once.json`
2. n8n imports the workflow with ~21 nodes. The Manual Trigger means it stays Inactive — you run it by clicking **Execute Workflow**.
3. **Reconnect credentials** (the imported workflow references `__YOUR_GMAIL_CREDENTIAL_ID__` and `__YOUR_GOOGLE_SHEETS_CREDENTIAL_ID__` — n8n will flag them as "missing"):
   - Open `Get Job Emails (6 months)` → Credential dropdown → select your Gmail credential
   - Open `Get a message` → same Gmail credential
   - Open every Sheets node (`Read Email Log Rows`, `Get Application Rows`, `Append Email Log`, `Append New Application Row`, `Update Application Row`) → set each to your Google Sheets credential
4. **Replace the spreadsheet placeholder** in every Sheets node:
   - The imported workflow has `__YOUR_SPREADSHEET_ID__` in the Document field
   - Open each Sheets node → Document → switch to "By ID" or "From List" → paste/select your Spreadsheet ID
   - Set the Sheet field to either `Applications` or `Email Log` as appropriate
5. **Save** the workflow

### Two-second visual check

Open `Append Email Log` and the column headers in the right-side mapping should
match your sheet exactly. If you see warnings about column name mismatches,
your sheet headers don't match what the node expects — fix the sheet to match
[`google-sheets-schema.md`](./google-sheets-schema.md) before continuing.

> Prefer editing the JSON file directly and pushing it via the n8n API?
> See [`USAGE.md`](./USAGE.md) → "Editing the workflow via API". You'll need to
> swap the placeholder strings for your real credential ids and spreadsheet id
> before pushing, OR connect those values in the UI after pushing.

---

## 9. Smoke test

1. Make sure your inbox has at least a few job-related emails in Primary
2. In the workflow, click **Execute Workflow** (top right)
3. Watch the canvas — nodes light up as they run; per-iteration time is dominated by Ollama (~1–2 s) and Sheets writes (~1 s each)
4. When it finishes:
   - Click `Show Classification Results` → switch to **Table view** → scan the classifications
   - Check Email Log in Google Sheets — should have one row per email processed
   - Check Applications — should have one row per unique application thread

If something errors, see [`USAGE.md`](./USAGE.md) → "Troubleshooting".

---

## 10. (Optional) Scope the first run

The workflow as-shipped fetches `category:primary newer_than:6m` with no message limit (`returnAll: true`). On a large inbox that's hundreds of emails.

For a quick smoke test, edit the `Get Job Emails (6 months)` node:
- Change query to `category:primary newer_than:1m` for one month
- Or set `Return All` to false and a `Limit` of e.g. 20 messages

Switch back to 6 months once you've validated the pipeline.

---

## Common setup issues

| Problem | Fix |
|---|---|
| `docker compose` fails with permission denied | You're not in the `docker` group, or Docker Desktop's WSL integration isn't enabled. Log out and back in after `usermod -aG docker $USER`. |
| n8n unreachable at :5678 | `docker ps` — is the container Up? `docker logs n8n` for errors. |
| Ollama 404 / not reachable from container | Use `http://host.docker.internal:11434`, not `http://localhost:11434`. The `extra_hosts: host.docker.internal:host-gateway` line in `docker-compose.yml` enables this. |
| Gmail OAuth fails with "redirect_uri_mismatch" | The URI in Google Cloud Console must be EXACTLY `http://localhost:5678/rest/oauth2-credential/callback` (no trailing slash, no `https`). |
| Sheets node errors: "Could not get parameter sheetName" | The Sheets node's `sheetName` field is empty. Open the node and set it explicitly (don't rely on defaults). |
| Sheets node errors: "Column names were updated after the node's setup" | You inserted a column in the middle of the sheet, shifting positions. Either move the new column to the END of the sheet, or save the node again to refresh its cached schema. |
| Workflow runs but every email is tagged `unknown` | Either Ollama is unreachable from the container (check `http://host.docker.internal:11434`) or the model isn't pulled (`ollama list`). |

For more debugging tactics, see [`USAGE.md`](./USAGE.md) → "Troubleshooting" and [`DEVLOG.md`](./DEVLOG.md) → "Gotchas worth remembering".
