# Original builder for the production workflow (`cmIk7WNNiWdHMQQT`).
# Kept for historical reference. The current active workflow is
# `workflow-run-once.json` (import via n8n UI: Workflows -> Import from File).
#
# To run this script you need an n8n API key + your own Gmail/Sheets credential ids.
# All inputs are read from environment variables (typically loaded from .env).
# See `.env.example` for the full list.

import json
import os
import sys
import urllib.request


def _require(name: str) -> str:
    val = os.environ.get(name)
    if not val:
        sys.exit(
            f"Missing env var: {name}\n"
            f"Set it in your .env file (see .env.example) or export it before running."
        )
    return val


API_KEY        = _require("N8N_API_KEY")
WORKFLOW_ID    = _require("N8N_WORKFLOW_ID")
BASE_URL       = os.environ.get("N8N_BASE_URL", "http://localhost:5678/api/v1")
GMAIL_CRED     = {"id": _require("GMAIL_CREDENTIAL_ID"),         "name": "Gmail account"}
SHEETS_CRED    = {"id": _require("GOOGLE_SHEETS_CREDENTIAL_ID"), "name": "Google Sheets account"}
SPREADSHEET_ID = _require("GOOGLE_SHEETS_ID")
EMAIL_LOG_GID  = int(_require("EMAIL_LOG_GID"))

DOC_ID = {"__rl": True, "value": SPREADSHEET_ID, "mode": "id"}

def sheet(name):
    return {"__rl": True, "value": name, "mode": "name"}

def schema_col(col_id):
    return {
        "id": col_id, "displayName": col_id,
        "required": False, "defaultMatch": False,
        "display": True, "type": "string", "canBeUsedToMatch": True
    }

APP_COLS = [
    "Application ID", "Application Email Date", "Platform", "Company", "Role",
    "Job Link", "Current Status", "Latest Email Date", "Latest Email Subject",
    "Latest Email Type", "Priority", "Next Action", "Deadline / Interview Date",
    "Gmail Thread Link", "Needs Review", "Notes", "Last Updated"
]
APP_SCHEMA = [schema_col(c) for c in APP_COLS]

EMAIL_LOG_COLS = [
    "Email ID", "Gmail Thread ID", "Received Date", "Sender", "Subject",
    "Platform", "Detected Company", "Detected Role", "Email Category",
    "Extracted Status", "Priority Signal", "Deadline / Interview Date",
    "Job Link Found", "Gmail Link", "Snippet", "Linked Application ID",
    "Processed At", "Ignore Reason"
]
EMAIL_LOG_SCHEMA = [schema_col(c) for c in EMAIL_LOG_COLS]

CLEAN_EMAIL_CODE = r"""const item = $input.first().json;

const rawBody   = item.text || item.snippet || '';
const subject   = item.subject || '(no subject)';
const sender    = item.from   || '(unknown sender)';
const threadId  = item.threadId || '';
const messageId = item.id || '';

const receivedDate = item.internalDate
  ? new Date(parseInt(item.internalDate)).toISOString()
  : new Date().toISOString();

function cleanBody(text) {
  let out = text.replace(/<[^>]+>/g, ' ');
  out = out
    .replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<').replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"').replace(/&#39;/g, "'");
  out = out.split('\n').filter(l => !l.trim().startsWith('>')).join('\n');
  out = out.replace(/[ \t]+/g, ' ').replace(/\n{3,}/g, '\n\n').trim();
  if (out.length > 2000) out = out.slice(0, 2000) + '\n[... truncated ...]';
  return out;
}

const cleanedBody = cleanBody(rawBody);
const gmailLink   = `https://mail.google.com/mail/u/0/#inbox/${threadId}`;
const snippet     = cleanedBody.slice(0, 300).replace(/\n/g, ' ');

return [{
  json: { cleanBody: cleanedBody, subject, sender, receivedDate, threadId, messageId, gmailLink, snippet }
}];"""

PARSE_OLLAMA_CODE = r"""const item = $input.first().json;

let classification = {};

try {
  const raw = item.response || '';
  const cleaned = raw
    .replace(/^```json\s*/i, '').replace(/^```\s*/i, '').replace(/```\s*$/i, '').trim();
  classification = JSON.parse(cleaned);
} catch (e) {
  classification = {
    is_job_related: false, should_create_or_update_application: false,
    email_category: 'unknown', platform: 'Unknown', company: 'Unknown',
    role: 'Unknown', current_status: 'Unknown', priority: 'low',
    next_action: null, deadline_or_interview_date: null, job_link: null,
    confidence: 0, needs_review: true, reason: `Ollama parse failed: ${e.message}`,
  };
}

const defaults = {
  is_job_related: false, should_create_or_update_application: false,
  email_category: 'unknown', platform: 'Unknown', company: 'Unknown',
  role: 'Unknown', current_status: 'Unknown', priority: 'low',
  next_action: null, deadline_or_interview_date: null, job_link: null,
  confidence: 0.5, needs_review: false, reason: '',
};

const result = { ...defaults, ...classification };

if (
  result.confidence < 0.80 ||
  result.email_category === 'unknown' ||
  (result.should_create_or_update_application && result.company === 'Unknown') ||
  (result.should_create_or_update_application && result.role === 'Unknown')
) {
  result.needs_review = true;
}

const dateTag = new Date().toISOString().slice(0, 10).replace(/-/g, '');
const randTag = Math.random().toString(36).slice(2, 6).toUpperCase();
const emailId       = `EMAIL-${dateTag}-${randTag}`;
const applicationId = `APP-${dateTag}-${randTag}`;

return [{
  json: {
    cleanBody:    item.cleanBody    || '',
    subject:      item.subject      || '',
    sender:       item.sender       || '',
    receivedDate: item.receivedDate || new Date().toISOString(),
    threadId:     item.threadId     || '',
    messageId:    item.messageId    || '',
    gmailLink:    item.gmailLink    || '',
    snippet:      item.snippet      || '',
    ...result,
    emailId,
    applicationId,
  }
}];"""

FIND_APP_CODE = r"""const sheetItems = $input.all();
const data = $('Parse Ollama Response').first().json;

const targetCompany = (data.company || '').toLowerCase().trim();
const targetRole    = (data.role    || '').toLowerCase().trim();

const rows = sheetItems
  .map(i => i.json)
  .filter(r => r['Application ID']);

const match = rows.find(r =>
  (r['Company'] || '').toLowerCase().trim() === targetCompany &&
  (r['Role']    || '').toLowerCase().trim() === targetRole
);

if (match) {
  return [{ json: { ...data, _found: true,  _existingAppId: match['Application ID'] } }];
} else {
  return [{ json: { ...data, _found: false, _existingAppId: '' } }];
}"""

OLLAMA_BODY = (
    '={\n'
    '  "model": "qwen3.5:2b",\n'
    '  "stream": false,\n'
    '  "format": "json",\n'
    '  "options": { "temperature": 0.1, "num_predict": 512 },\n'
    '  "system": "You are an email classifier for a job application tracking system. '
    'Return raw JSON only. No explanation. No markdown. No code fences.\\n\\n'
    'Return exactly this structure:\\n'
    '{\\n'
    '  \\"is_job_related\\": true or false,\\n'
    '  \\"should_create_or_update_application\\": true or false,\\n'
    '  \\"email_category\\": \\"<category>\\",\\n'
    '  \\"platform\\": \\"<platform or Unknown>\\",\\n'
    '  \\"company\\": \\"<company or Unknown>\\",\\n'
    '  \\"role\\": \\"<job title or Unknown>\\",\\n'
    '  \\"current_status\\": \\"<status>\\",\\n'
    '  \\"priority\\": \\"<high|medium|low>\\",\\n'
    '  \\"next_action\\": \\"<string or null>\\",\\n'
    '  \\"deadline_or_interview_date\\": \\"<YYYY-MM-DD or null>\\",\\n'
    '  \\"job_link\\": \\"<URL or null>\\",\\n'
    '  \\"confidence\\": <0.0 to 1.0>,\\n'
    '  \\"needs_review\\": true or false,\\n'
    '  \\"reason\\": \\"<one sentence>\\"\\n'
    '}\\n\\n'
    'email_category must be one of: application_confirmation, assessment_invitation, interview_invitation, interview_confirmation, rejection, offer, follow_up, job_alert, advertisement, unknown\\n\\n'
    'current_status must be one of: Applied, Acknowledged, Assessment Sent, Assessment Completed, Interview Scheduled, Interview Completed, Offer Received, Offer Accepted, Offer Declined, Rejected, Withdrawn, No Response, Unknown\\n\\n'
    'priority: high if interview/offer/deadline within 7 days. medium if assessment or follow-up needed. low otherwise.\\n\\n'
    'needs_review: true if confidence below 0.80, or company is Unknown, or role is Unknown, or category is unknown.",\n'
    '  "prompt": "={{ \'From: \' + $json.sender + \'\\\\nSubject: \' + $json.subject + \'\\\\nDate: \' + $json.receivedDate + \'\\\\n\\\\n---\\\\n\\\\n\' + $json.cleanBody }}"\n'
    '}'
)

def bool_equals_condition(cond_id, left_expr, right_val=True):
    return {
        "id": cond_id,
        "leftValue": left_expr,
        "rightValue": right_val,
        "operator": {"type": "boolean", "operation": "equals"}
    }

IF_OPTIONS = {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2}

nodes = [
    {
        "parameters": {
            "pollTimes": {"item": [{"mode": "everyMinute"}]},
            "filters": {}
        },
        "type": "n8n-nodes-base.gmailTrigger",
        "typeVersion": 1.3,
        "position": [0, 0],
        "id": "567d7fcc-e147-44fb-9c01-216a1d245d18",
        "name": "Gmail Trigger",
        "credentials": {"gmailOAuth2": GMAIL_CRED}
    },
    {
        "parameters": {
            "operation": "get",
            "messageId": "={{ $json.id }}",
            "options": {"dataPropertyAttachmentsPrefixName": ""}
        },
        "type": "n8n-nodes-base.gmail",
        "typeVersion": 2.1,
        "position": [220, 0],
        "id": "e6d26613-3654-4cb3-a4cc-b5af3457b40c",
        "name": "Get a message",
        "webhookId": "95753dce-93b8-417e-a775-76c0591e3bc5",
        "credentials": {"gmailOAuth2": GMAIL_CRED}
    },
    {
        "parameters": {"jsCode": CLEAN_EMAIL_CODE},
        "type": "n8n-nodes-base.code",
        "typeVersion": 2,
        "position": [440, 0],
        "id": "b0a76a43-a1a9-4a39-8ad7-a2c3c002ff98",
        "name": "Clean Email"
    },
    {
        "parameters": {
            "method": "POST",
            "url": "http://host.docker.internal:11434/api/generate",
            "sendBody": True,
            "specifyBody": "json",
            "jsonBody": OLLAMA_BODY,
            "options": {"timeout": 60000}
        },
        "type": "n8n-nodes-base.httpRequest",
        "typeVersion": 4.3,
        "position": [660, 0],
        "id": "f49fbc65-9b8f-4084-b5b4-1ef3aa709df5",
        "name": "Ollama Classify",
        "onError": "continueRegularOutput"
    },
    {
        "parameters": {"jsCode": PARSE_OLLAMA_CODE},
        "type": "n8n-nodes-base.code",
        "typeVersion": 2,
        "position": [880, 0],
        "id": "eb17d4bb-de15-461b-a8d4-938e8f43a8ef",
        "name": "Parse Ollama Response"
    },
    {
        "parameters": {
            "operation": "appendOrUpdate",
            "documentId": DOC_ID,
            "sheetName": {"__rl": True, "value": EMAIL_LOG_GID, "mode": "list",
                          "cachedResultName": "Email Log",
                          "cachedResultUrl": f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}/edit#gid={EMAIL_LOG_GID}"},
            "columns": {
                "mappingMode": "defineBelow",
                "value": {
                    "Email ID":                  "={{ $json.emailId }}",
                    "Gmail Thread ID":           "={{ $json.threadId }}",
                    "Received Date":             "={{ $json.receivedDate }}",
                    "Sender":                    "={{ $json.sender }}",
                    "Subject":                   "={{ $json.subject }}",
                    "Platform":                  "={{ $json.platform }}",
                    "Detected Company":          "={{ $json.company }}",
                    "Detected Role":             "={{ $json.role }}",
                    "Email Category":            "={{ $json.email_category }}",
                    "Extracted Status":          "={{ $json.current_status }}",
                    "Priority Signal":           "={{ $json.priority }}",
                    "Deadline / Interview Date": "={{ $json.deadline_or_interview_date ?? '' }}",
                    "Job Link Found":            "={{ $json.job_link ?? '' }}",
                    "Gmail Link":               "={{ $json.gmailLink }}",
                    "Snippet":                   "={{ $json.snippet }}",
                    "Linked Application ID":     "={{ $json.applicationId }}",
                    "Processed At":              "={{ $now.toISO() }}",
                    "Ignore Reason":             "={{ $json.should_create_or_update_application ? '' : $json.reason }}"
                },
                "matchingColumns": [],
                "schema": EMAIL_LOG_SCHEMA,
                "attemptToConvertTypes": False,
                "convertFieldsToString": False
            },
            "options": {}
        },
        "type": "n8n-nodes-base.googleSheets",
        "typeVersion": 4.7,
        "position": [1100, 0],
        "id": "a04dd09f-5cc7-4ba8-b5ff-789458e50c5f",
        "name": "Append Email Log",
        "credentials": {"googleSheetsOAuth2Api": SHEETS_CRED}
    },
    {
        "parameters": {
            "conditions": {
                "options": IF_OPTIONS,
                "conditions": [
                    bool_equals_condition("if-real-app", "={{ $json.should_create_or_update_application }}")
                ],
                "combinator": "and"
            },
            "options": {}
        },
        "type": "n8n-nodes-base.if",
        "typeVersion": 2.2,
        "position": [1320, 0],
        "id": "ec45fba5-5cf2-4d65-856e-9e2e2bb5facb",
        "name": "Is Real Job Application?"
    },
    {
        "parameters": {
            "operation": "getRows",
            "documentId": DOC_ID,
            "sheetName": sheet("Applications"),
            "options": {}
        },
        "type": "n8n-nodes-base.googleSheets",
        "typeVersion": 4.7,
        "position": [1540, -140],
        "id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
        "name": "Get Application Rows",
        "alwaysOutputData": True,
        "credentials": {"googleSheetsOAuth2Api": SHEETS_CRED}
    },
    {
        "parameters": {"jsCode": FIND_APP_CODE},
        "type": "n8n-nodes-base.code",
        "typeVersion": 2,
        "position": [1760, -140],
        "id": "b2c3d4e5-f6a7-8901-bcde-f12345678901",
        "name": "Find Matching Application"
    },
    {
        "parameters": {
            "conditions": {
                "options": IF_OPTIONS,
                "conditions": [
                    bool_equals_condition("if-row-found", "={{ $json._found }}")
                ],
                "combinator": "and"
            },
            "options": {}
        },
        "type": "n8n-nodes-base.if",
        "typeVersion": 2.2,
        "position": [1980, -140],
        "id": "c3d4e5f6-a7b8-9012-cdef-123456789012",
        "name": "Row Exists?"
    },
    {
        "parameters": {
            "operation": "appendOrUpdate",
            "documentId": DOC_ID,
            "sheetName": sheet("Applications"),
            "columns": {
                "mappingMode": "defineBelow",
                "value": {
                    "Application ID":            "={{ $json._existingAppId }}",
                    "Current Status":            "={{ $json.current_status }}",
                    "Latest Email Date":         "={{ $json.receivedDate.slice(0,10) }}",
                    "Latest Email Subject":      "={{ $json.subject }}",
                    "Latest Email Type":         "={{ $json.email_category }}",
                    "Priority":                  "={{ $json.priority }}",
                    "Next Action":               "={{ $json.next_action ?? '' }}",
                    "Deadline / Interview Date": "={{ $json.deadline_or_interview_date ?? '' }}",
                    "Needs Review":              "={{ $json.needs_review ? 'TRUE' : 'FALSE' }}",
                    "Last Updated":              "={{ $now.toISO() }}"
                },
                "matchingColumns": ["Application ID"],
                "schema": APP_SCHEMA,
                "attemptToConvertTypes": False,
                "convertFieldsToString": False
            },
            "options": {}
        },
        "type": "n8n-nodes-base.googleSheets",
        "typeVersion": 4.7,
        "position": [2200, -260],
        "id": "d4e5f6a7-b8c9-0123-defa-234567890123",
        "name": "Update Application Row",
        "credentials": {"googleSheetsOAuth2Api": SHEETS_CRED}
    },
    {
        "parameters": {
            "operation": "append",
            "documentId": DOC_ID,
            "sheetName": sheet("Applications"),
            "columns": {
                "mappingMode": "defineBelow",
                "value": {
                    "Application ID":            "={{ $json.applicationId }}",
                    "Application Email Date":    "={{ $json.receivedDate.slice(0,10) }}",
                    "Platform":                  "={{ $json.platform }}",
                    "Company":                   "={{ $json.company }}",
                    "Role":                      "={{ $json.role }}",
                    "Job Link":                  "={{ $json.job_link ?? '' }}",
                    "Current Status":            "={{ $json.current_status }}",
                    "Latest Email Date":         "={{ $json.receivedDate.slice(0,10) }}",
                    "Latest Email Subject":      "={{ $json.subject }}",
                    "Latest Email Type":         "={{ $json.email_category }}",
                    "Priority":                  "={{ $json.priority }}",
                    "Next Action":               "={{ $json.next_action ?? '' }}",
                    "Deadline / Interview Date": "={{ $json.deadline_or_interview_date ?? '' }}",
                    "Gmail Thread Link":         "={{ $json.gmailLink }}",
                    "Needs Review":              "={{ $json.needs_review ? 'TRUE' : 'FALSE' }}",
                    "Notes":                     "",
                    "Last Updated":              "={{ $now.toISO() }}"
                },
                "matchingColumns": [],
                "schema": APP_SCHEMA,
                "attemptToConvertTypes": False,
                "convertFieldsToString": False
            },
            "options": {}
        },
        "type": "n8n-nodes-base.googleSheets",
        "typeVersion": 4.7,
        "position": [2200, -20],
        "id": "e5f6a7b8-c9d0-1234-efab-345678901234",
        "name": "Append New Application Row",
        "credentials": {"googleSheetsOAuth2Api": SHEETS_CRED}
    }
]

connections = {
    "Gmail Trigger": {"main": [[{"node": "Get a message", "type": "main", "index": 0}]]},
    "Get a message": {"main": [[{"node": "Clean Email", "type": "main", "index": 0}]]},
    "Clean Email": {"main": [[{"node": "Ollama Classify", "type": "main", "index": 0}]]},
    "Ollama Classify": {"main": [[{"node": "Parse Ollama Response", "type": "main", "index": 0}]]},
    "Parse Ollama Response": {"main": [[{"node": "Append Email Log", "type": "main", "index": 0}]]},
    "Append Email Log": {"main": [[{"node": "Is Real Job Application?", "type": "main", "index": 0}]]},
    "Is Real Job Application?": {
        "main": [
            [{"node": "Get Application Rows", "type": "main", "index": 0}],
            []
        ]
    },
    "Get Application Rows": {"main": [[{"node": "Find Matching Application", "type": "main", "index": 0}]]},
    "Find Matching Application": {"main": [[{"node": "Row Exists?", "type": "main", "index": 0}]]},
    "Row Exists?": {
        "main": [
            [{"node": "Update Application Row", "type": "main", "index": 0}],
            [{"node": "Append New Application Row", "type": "main", "index": 0}]
        ]
    }
}

workflow = {
    "name": "Job Application Tracker",
    "nodes": nodes,
    "connections": connections,
    "settings": {"executionOrder": "v1"},
    "staticData": None
}

payload = json.dumps(workflow).encode()
req = urllib.request.Request(
    f"{BASE_URL}/workflows/{WORKFLOW_ID}",
    data=payload,
    method="PUT",
    headers={
        "X-N8N-API-KEY": API_KEY,
        "Content-Type": "application/json"
    }
)

try:
    with urllib.request.urlopen(req) as resp:
        body = resp.read().decode()
        data = json.loads(body)
        print(f"OK — workflow updated. Node count: {len(data.get('nodes', []))}")
        print("Nodes:", [n['name'] for n in data.get('nodes', [])])
except urllib.error.HTTPError as e:
    body = e.read().decode()
    print(f"HTTP {e.code}: {body[:800]}")
