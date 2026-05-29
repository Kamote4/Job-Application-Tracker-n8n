# Test Emails — Sample Inputs and Expected Ollama JSON Output

Use these to manually test the Ollama classifier before wiring up Gmail. You can paste the email body into a test HTTP Request in n8n or call Ollama directly from the terminal.

---

## 1 — Application Submitted (via LinkedIn)

**Subject:** Application submitted — Software Engineer at Acme Corp  
**Sender:** jobs-noreply@linkedin.com  
**Body:**
```
Hi Erick,

Your application has been submitted to Acme Corp for the Software Engineer position.

Good luck! The Acme Corp team will be in touch if they'd like to move forward.

View your application: https://www.linkedin.com/jobs/view/123456789

The LinkedIn Team
```

**Expected JSON:**
```json
{
  "is_job_related": true,
  "should_create_or_update_application": true,
  "email_category": "application_confirmation",
  "platform": "LinkedIn",
  "company": "Acme Corp",
  "role": "Software Engineer",
  "current_status": "Applied",
  "priority": "low",
  "next_action": null,
  "deadline_or_interview_date": null,
  "job_link": "https://www.linkedin.com/jobs/view/123456789",
  "confidence": 0.95,
  "needs_review": false,
  "reason": "Email confirms a LinkedIn application submission to Acme Corp for Software Engineer."
}
```

---

## 2 — Thanks for Applying (Direct from Company)

**Subject:** Thanks for applying to Globex Corporation  
**Sender:** careers@globexcorp.com  
**Body:**
```
Dear Erick,

Thank you for applying for the Backend Developer role at Globex Corporation.

We have received your application and our team will review it carefully. Due to the high volume of applications, we are unable to respond to every applicant individually.

We will contact you if your qualifications match our current needs.

Best regards,
Globex Talent Acquisition
```

**Expected JSON:**
```json
{
  "is_job_related": true,
  "should_create_or_update_application": true,
  "email_category": "application_confirmation",
  "platform": "Company Site",
  "company": "Globex Corporation",
  "role": "Backend Developer",
  "current_status": "Acknowledged",
  "priority": "low",
  "next_action": null,
  "deadline_or_interview_date": null,
  "job_link": null,
  "confidence": 0.92,
  "needs_review": false,
  "reason": "Standard application acknowledgement from the company's careers email."
}
```

---

## 3 — Application Status Update

**Subject:** Update on your application at Initech  
**Sender:** no-reply@greenhouse.io  
**Body:**
```
Hi Erick,

We wanted to let you know that your application for the Data Engineer position at Initech is still under review.

Our team is working through applications and we expect to have an update for you within the next two weeks.

Thanks for your patience.

Initech Recruiting
```

**Expected JSON:**
```json
{
  "is_job_related": true,
  "should_create_or_update_application": true,
  "email_category": "follow_up",
  "platform": "Greenhouse",
  "company": "Initech",
  "role": "Data Engineer",
  "current_status": "Acknowledged",
  "priority": "low",
  "next_action": null,
  "deadline_or_interview_date": null,
  "job_link": null,
  "confidence": 0.85,
  "needs_review": false,
  "reason": "Status update indicating application is still under review, no action needed."
}
```

---

## 4 — Interview Invitation

**Subject:** Interview Invitation — DevOps Engineer at Umbrella Corp  
**Sender:** recruiting@umbrellacorp.com  
**Body:**
```
Hi Erick,

We were impressed with your application for the DevOps Engineer position and would like to invite you to a video interview with our engineering team.

Please use the link below to select a time that works for you:
https://calendly.com/umbrella-recruiting/devops-interview

Slots are available through June 3, 2026. Please book your slot by May 30, 2026.

We look forward to speaking with you.

Sarah Johnson
Talent Acquisition, Umbrella Corp
```

**Expected JSON:**
```json
{
  "is_job_related": true,
  "should_create_or_update_application": true,
  "email_category": "interview_invitation",
  "platform": "Company Site",
  "company": "Umbrella Corp",
  "role": "DevOps Engineer",
  "current_status": "Interview Scheduled",
  "priority": "high",
  "next_action": "Book an interview slot via the Calendly link before May 30, 2026.",
  "deadline_or_interview_date": "2026-05-30",
  "job_link": "https://calendly.com/umbrella-recruiting/devops-interview",
  "confidence": 0.97,
  "needs_review": false,
  "reason": "Clear interview invitation with a booking deadline of May 30, 2026."
}
```

---

## 5 — Assessment Invitation

**Subject:** Complete your online assessment — Frontend Developer at Massive Dynamic  
**Sender:** assessments@codility.com  
**Body:**
```
Hi Erick,

Massive Dynamic has invited you to complete an online coding assessment for the Frontend Developer position.

Your test link: https://app.codility.com/test/abc123xyz

You have 72 hours to start and 90 minutes to complete the test once started.
The link expires on June 1, 2026.

Good luck!
Codility on behalf of Massive Dynamic
```

**Expected JSON:**
```json
{
  "is_job_related": true,
  "should_create_or_update_application": true,
  "email_category": "assessment_invitation",
  "platform": "Company Site",
  "company": "Massive Dynamic",
  "role": "Frontend Developer",
  "current_status": "Assessment Sent",
  "priority": "high",
  "next_action": "Complete the Codility coding assessment before June 1, 2026.",
  "deadline_or_interview_date": "2026-06-01",
  "job_link": "https://app.codility.com/test/abc123xyz",
  "confidence": 0.96,
  "needs_review": false,
  "reason": "Codility assessment invitation with an explicit expiry date on behalf of Massive Dynamic."
}
```

---

## 6 — Rejection

**Subject:** Your application to Soylent Corp  
**Sender:** no-reply@lever.co  
**Body:**
```
Hi Erick,

Thank you for your interest in the Machine Learning Engineer position at Soylent Corp and for taking the time to apply.

After careful consideration, we have decided to move forward with other candidates whose experience more closely matches our current needs.

We appreciate your interest in Soylent Corp and wish you the best in your search.

Soylent Corp Recruiting Team
```

**Expected JSON:**
```json
{
  "is_job_related": true,
  "should_create_or_update_application": true,
  "email_category": "rejection",
  "platform": "Lever",
  "company": "Soylent Corp",
  "role": "Machine Learning Engineer",
  "current_status": "Rejected",
  "priority": "low",
  "next_action": null,
  "deadline_or_interview_date": null,
  "job_link": null,
  "confidence": 0.98,
  "needs_review": false,
  "reason": "Standard rejection email from Lever ATS on behalf of Soylent Corp."
}
```

---

## 7 — Job Alert (Not a Direct Application)

**Subject:** 12 new jobs matching "Software Engineer" in Austin, TX  
**Sender:** jobalerts-noreply@indeed.com  
**Body:**
```
Hi Erick,

Based on your search for "Software Engineer" in Austin, TX, here are today's top matches:

- Software Engineer at Vandelay Industries — $120K-$150K
  https://www.indeed.com/viewjob?jk=abc111

- Junior Software Engineer at Sterling Cooper — $90K-$110K
  https://www.indeed.com/viewjob?jk=abc222

- Staff Engineer at Dunder Mifflin Tech — $160K+
  https://www.indeed.com/viewjob?jk=abc333

View all results: https://www.indeed.com/jobs?q=software+engineer&l=Austin%2C+TX

Unsubscribe from job alerts
```

**Expected JSON:**
```json
{
  "is_job_related": true,
  "should_create_or_update_application": false,
  "email_category": "job_alert",
  "platform": "Indeed",
  "company": "Unknown",
  "role": "Software Engineer",
  "current_status": "Unknown",
  "priority": "low",
  "next_action": null,
  "deadline_or_interview_date": null,
  "job_link": "https://www.indeed.com/viewjob?jk=abc111",
  "confidence": 0.93,
  "needs_review": false,
  "reason": "Indeed job alert digest — not a response to a specific application."
}
```

---

## 8 — Advertisement / Irrelevant Email

**Subject:** Upgrade your LinkedIn Premium to find jobs faster!  
**Sender:** premium@linkedin.com  
**Body:**
```
Hi Erick,

Stand out from the crowd! LinkedIn Premium members get:
- InMail credits to contact recruiters directly
- See who viewed your profile
- Salary insights

Try Premium free for 1 month: https://www.linkedin.com/premium/upgrade

The LinkedIn Team
```

**Expected JSON:**
```json
{
  "is_job_related": false,
  "should_create_or_update_application": false,
  "email_category": "advertisement",
  "platform": "LinkedIn",
  "company": "Unknown",
  "role": "Unknown",
  "current_status": "Unknown",
  "priority": "low",
  "next_action": null,
  "deadline_or_interview_date": null,
  "job_link": null,
  "confidence": 0.97,
  "needs_review": false,
  "reason": "LinkedIn Premium upsell advertisement — not related to a job application."
}
```

---

## Terminal Test Command

You can test the classifier directly from WSL before building the n8n workflow:

```bash
curl -s http://localhost:11434/api/generate \
  -H "Content-Type: application/json" \
  -d '{
    "model": "mistral",
    "prompt": "From: jobs-noreply@linkedin.com\nSubject: Application submitted — Software Engineer at Acme Corp\n\nYour application has been submitted to Acme Corp for the Software Engineer position.",
    "system": "You are an email classifier. Return JSON only. No explanation.",
    "stream": false,
    "format": "json",
    "options": { "temperature": 0.1 }
  }' | jq '.response | fromjson'
```

> Requires `jq` (`sudo apt install jq`). If `jq` is not installed, pipe to `python3 -m json.tool` instead.
