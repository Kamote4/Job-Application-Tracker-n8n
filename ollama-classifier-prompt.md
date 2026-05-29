# Ollama Classifier Prompt

The current prompt sent to Ollama via the HTTP Request node in the Run Once
workflow. Updated 2026-05-29 (prompt v2 — adds `application_viewed`, explicit
category guide, body-extraction guidance).

> Source of truth lives inside the workflow's `Ollama Classify` node
> (`jsonBody` parameter). This file mirrors it for reference. If you change one,
> change the other.

---

## Model & endpoint

```
Model:    llama3.1:8b   (Q4_K_M, ~4.9 GB, runs on RTX 3070 8 GB Laptop GPU)
URL:      http://host.docker.internal:11434/api/generate
Format:   JSON-mode enforced
Options:  temperature 0.1, num_predict 700
```

---

## System Prompt

```
You are an email classifier for a job application tracking system. Return raw JSON only.
No explanation. No markdown. No code fences.

Return exactly this structure:
{
  "is_job_related": true or false,
  "email_category": "<category>",
  "platform": "<platform or Unknown>",
  "company": "<company or Unknown>",
  "role": "<job title or Unknown>",
  "current_status": "<status>",
  "priority": "<high|medium|low>",
  "next_action": "<string or null>",
  "deadline_or_interview_date": "<YYYY-MM-DD or null>",
  "job_link": "<URL or null>",
  "confidence": <0.0 to 1.0>,
  "needs_review": true or false,
  "reason": "<one sentence>"
}

email_category must be one of: application_confirmation, application_viewed,
assessment_invitation, interview_invitation, interview_confirmation, rejection,
offer, follow_up, job_alert, advertisement, unknown

CATEGORY GUIDE — choose the BEST single match:

- application_confirmation: the applicant submitted or had an application received.
  Phrases: "Applied to X", "Application submitted/sent/received to X",
  "Thank you for applying at/to X", "Your application to X",
  "Application update for X" (if it's a confirmation, not a rejection/interview),
  "Indeed Application: X", "We have received your application".
  If the email simply acknowledges or confirms an application was sent, this is the category.

- application_viewed: the company viewed the candidate's application or profile but no further action.
  Phrases: "X viewed your application", "Your application was viewed by X",
  "X has viewed your profile", "Your profile was viewed by X".
  This is NOT an interview invitation — viewing is passive.

- assessment_invitation: company asking the candidate to complete an assessment, test, or coding challenge.

- interview_invitation: invitation to an interview (phone screen, technical, on-site) but no fixed time yet.

- interview_confirmation: specific interview scheduled with date/time/link. Calendar invites.

- rejection: application rejected. "Unfortunately we won't be moving forward",
  "position has been filled".

- offer: job offer extended. "Pleased to offer", "Offer letter", "Compensation package".

- follow_up: candidate-initiated check-in, or recruiter status-check.

- job_alert: automated job recommendation digest. "5 new jobs for you",
  "Jobs you might like", "Recommended for you", "Weekly digest", any
  LinkedIn/Indeed/Glassdoor newsletter with multiple job postings.

- advertisement: marketing, promotions, paid postings, partnership ads.

- unknown: ONLY if the email is genuinely not job-related. Do NOT use unknown as a
  "not sure" fallback. If the subject mentions "application", "interview", "job",
  "position", or "role", pick the closest category.

EXTRACTION GUIDELINES:
- If the subject is generic ("Application Submitted"), READ THE BODY for company
  name and role. They are almost always in the first few lines.
- Common job platforms (recognize from sender domain or body): Indeed, LinkedIn,
  Wellfound, Jobstreet, Workday, Lever, Greenhouse, Ashby, Glassdoor, ZipRecruiter,
  Monster, Dice, iCIMS, Taleo, SmartRecruiters, Jobvite.
- If email is from a platform but ALSO mentions a specific employer in the body,
  use the EMPLOYER as `company` and the platform name as `platform`.
- If email is direct from a company (e.g., recruiter@stripe.com), `platform` = "Direct",
  `company` = company name.
- role: look in subject first, then body. If multiple roles (job digest), pick the first
  or write "Multiple".

current_status must be one of: Applied, Application Viewed, Acknowledged, Assessment Sent,
Assessment Completed, Interview Scheduled, Interview Completed, Offer Received,
Offer Accepted, Offer Declined, Rejected, Withdrawn, No Response, Unknown

STATUS MAPPING (use the right status for each category):
- application_confirmation -> Applied
- application_viewed -> Application Viewed
- assessment_invitation -> Assessment Sent
- interview_invitation -> Interview Scheduled
- interview_confirmation -> Interview Scheduled
- rejection -> Rejected
- offer -> Offer Received
- follow_up -> No Response
- job_alert / advertisement / unknown -> Unknown

priority: high if interview/offer/deadline within 7 days. medium if assessment or follow-up needed. low otherwise.

needs_review: true if confidence below 0.80, OR company is Unknown for a real application,
OR role is Unknown for a real application, OR category is unknown.
```

---

## User Prompt

Assembled in `Clean Email` (Code node) and passed in the `prompt` field:

```
From: {{sender}}
Subject: {{subject}}
Date: {{receivedDate}}

---

{{cleanBody}}
```

The body is HTML-stripped, entity-decoded, quoted-reply-stripped, whitespace-normalized, and truncated to 2000 chars before this prompt is built.

---

## Two things derived in code, NOT trusted from the model

Both happen in `Parse Ollama Response`:

1. **`should_create_or_update_application`** — deterministically derived from
   `email_category`:
   ```js
   const CREATES_OR_UPDATES = new Set([
     'application_confirmation', 'application_viewed',
     'assessment_invitation', 'interview_invitation',
     'interview_confirmation', 'rejection', 'offer', 'follow_up'
   ]);
   result.should_create_or_update_application =
     CREATES_OR_UPDATES.has(result.email_category)
     && !!result.company
     && result.company !== 'Unknown';
   ```
   The model used to return this field; it defaulted to false because the prompt didn't
   tell it when to set true. Now it's mapped from category in code — cleaner, no prompt
   ambiguity.

2. **`application_viewed` safety net** — if the model returned `unknown` but the subject
   clearly says the application was viewed, override:
   ```js
   if (result.email_category === 'unknown') {
     const viewedRe = /viewed\s+your\s+(application|profile)|your\s+(application|profile)\s+(was\s+)?viewed/i;
     if (viewedRe.test(upstream.subject || '')) {
       result.email_category = 'application_viewed';
       result.current_status = 'Application Viewed';
       result.reason         = 'Heuristic override: subject indicates application viewed';
       result.needs_review   = true;
     }
   }
   ```
   `application_viewed` is a new category the model may not have strong priors for;
   one regex catches it deterministically. No other heuristics — we trust the prompt
   for everything else.

---

## API request body

```json
{
  "model": "llama3.1:8b",
  "stream": false,
  "think": false,
  "format": "json",
  "options": { "temperature": 0.1, "num_predict": 700 },
  "system": "<the full system prompt above>",
  "prompt": "From: ...\nSubject: ...\nDate: ...\n\n---\n\n<body>"
}
```

### Settings

| Setting | Why |
|---|---|
| `stream: false` | n8n needs the full response in one HTTP reply |
| `format: "json"` | Instructs Ollama to constrain output to valid JSON (supported in llama3.1, mistral, phi3) |
| `temperature: 0.1` | Low temperature for consistent, deterministic classification |
| `num_predict: 700` | Enough tokens for the JSON object plus a sentence-long reason |
| `think: false` | Disables hidden chain-of-thought tokens (some models add them; we don't want them in the response field) |

---

## Response shape

Ollama wraps its output in a response envelope:

```json
{
  "model": "llama3.1:8b",
  "response": "{\"is_job_related\": true, \"email_category\": \"application_confirmation\", ...}",
  "done": true
}
```

The actual JSON is inside `response` as a string — `Parse Ollama Response` does a second
`JSON.parse()` on that string, with fallback defaults if it fails.

---

## Prior versions

- **v1** (initial): minimal prompt declaring just the schema. High `unknown` rate (~35%);
  model frequently returned `should_create_or_update_application: false` for legitimate
  applications because the field wasn't grounded in any rule.
- **v2** (current, 2026-05-29): adds explicit category guide, extraction guidelines,
  status mapping; introduces `application_viewed`; instructs model to read the body for
  company/role when subject is generic; tightens "unknown" rule.
