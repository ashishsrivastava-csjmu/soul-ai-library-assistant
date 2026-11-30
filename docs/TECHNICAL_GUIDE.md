# CSJMU Central Library – AI Assistant, Live OPAC & Analytics (v2)

A bilingual (English / Hindi / Hinglish) assistant for the Central Library, CSJMU Kanpur.
It runs entirely on the campus LAN, costs nothing, and answers **only from authorised sources**:

| Question type | Source | Examples |
|---|---|---|
| Library information: timings, rules, membership, fines, e-resources, services, staff, contacts | `knowledge/library.yaml`, written from https://csjmu.ac.in/centrallibrary; every answer shows its source page | *library kab khulti hai*, *how many books can I issue* |
| Book search with copies, shelf location and **live availability** | SOUL 3.0 SQL Server, read-only (offline CSV copy if the DB is down) | *books on machine learning*, *books by Kotler*, *accession 163824*, *गणित की किताबें* |
| **Analytics with logic** – counts, frequencies, top-N, trends, by subject / department / member / period, with follow-up memory | SOUL, computed live | *how many times was that book issued*, *total books on library science*, *top 5 most issued books on chemistry in 2025*, *department wise issues last month*, *same for last year* |
| **My account** (after member login: member ID + registered mobile) | SOUL | *which books are issued to me*, *my dues*, *my issue history in 2025*, *how many times did I visit this year* |
| **Staff mode** (staff password): person-level statistics and reports, Excel download | SOUL incl. the library's own views (`OverdueRem`, `nodueslist`, `issue_department_wise`, …) | *overdue list of law department*, *who has 163824*, *top readers this year*, *report no dues* |
| Anything else | Not answered; a **Search the web** button is offered and results are labelled *not verified by the library* | – |

Questions about the University that are not library matters (hostel, admission, exams…) are redirected to https://csjmu.ac.in.
Every unanswered question and every database error is logged to `logs/unanswered.jsonl`.

### What the assistant can compute (analytics skills)
| Ask (any wording, EN/HI) | Needs | Example |
|---|---|---|
| Issue frequency of a book (by accession no. or title), year-wise | – | *kitni baar 163824 issue hui*, *how often is "Organic Chemistry" issued* |
| Most-issued books, optionally by subject / department / period | – | *top 10 most issued books in 2025*, *most popular law books* |
| How many books on a subject (titles, copies, available, issued) | – | *total books related to library science* |
| Collection by status (available / issued / missing) | – | *how many copies are available* |
| Issue / return counts for a period, department, subject, month-wise | – | *how many books were issued in January 2026*, *issues by MBA students in 2025* |
| Department-wise issues | – | *department wise issues last month* |
| Recently added books | – | *new additions this month* |
| Gate footfall per day | staff (own visits: member) | *footfall last 7 days*, *how many times did I visit* |
| My issued books, due dates, overdue days; my history; my dues | member login | *which books are issued to me* |
| Any member's books / history / dues; who has a book now; overdue list; top readers | staff login | *books issued to member S2021-045*, *overdue list* |
| Library's own SOUL report views, with Excel download | staff login | *report overdue*, *no dues list*, *department wise report*, *kiosk report* |

Date phrases understood: *today, yesterday, this/last week, this/last month, this/last year, last 30 days, January 2026, 2025, session 2024-25, between 01-04-2025 and 31-03-2026, since 01-01-2026*.
Follow-ups understood: *that book*, *same for last year*, *and in 2025?*, *same department*.

---

### Hands-free and interrupting (v3.6.1)
- Saying **"stop"** (or "बस" / "रुको") while the assistant is speaking cuts it off at once; it says "Okay." and listens again. The Stop button and Esc still work as before.
- **Hands-free** (checkbox under the welcome card, or automatic in kiosk mode `/me?kiosk=1`): after "goodbye" the mic stays open quietly in *standby*; saying **"hello library"**, "namaste" or "नमस्ते" restarts the conversation with no click. Unrelated speech is ignored. Press the button ("Stop listening") or Esc to leave standby.
- Hands-free needs the https address (microphone permission must be granted once per browser).

## What's new in v3.5: accessibility for persons with disabilities (PwD)

All pages (assistant, My Library, Admin) now carry an **♿ Accessibility** button in the header and work with screen readers and the keyboard alone.
Statement for assessors: **http://<server>:8000/accessibility** (WCAG 2.1 AA / GIGW 3.0 / RPwD Act 2016).

| Need | What is provided |
|---|---|
| Screen readers (NVDA, JAWS, Narrator, TalkBack) | Landmarks, headings, skip link, labelled controls, replies announced via a live region, tables with column headers, dialogs with focus trap and Escape |
| Hearing the answers | **Read answers aloud** (browser voices, English/Hindi) and a 🔊 button on every reply; tables are summarised row by row |
| Speaking instead of typing | 🎤 voice input in hi-IN / en-IN (Chrome, Edge) |
| Low vision | Text size up to 140 %, high-contrast white-on-black and yellow-on-black, reflow at 400 % zoom, no colour-only cues (overdue rows carry ⚠) |
| Dyslexia / reading | Easy-read font with wider spacing |
| Motion sensitivity | Reduce-motion switch; honours the OS setting |
| Motor / keyboard | 44 px targets, Tab/Enter/Esc/arrow keys everywhere, no timing or drag |

* **Kiosk / PwD-lab PCs:** open `http://<server>:8000/?kiosk=1` once in each browser: read-aloud is then on by default on that PC.
* The assistant answers *"accessibility"*, *"read aloud"*, *"PwD lab"*, *"braille"* (English/Hindi) from the knowledge base.
* **Checks:** `node tools/a11y_check.js http://<server>:8000` (needs Playwright) runs labelled-control, heading/landmark, table-header, contrast,
  target-size and keyboard-flow checks on every page in all three display modes; all pass at release. For a certified report, run
  **Lighthouse → Accessibility** in Chrome DevTools on the server, and a manual pass with NVDA.
* Hindi voice quality for read-aloud depends on the voices installed on the PC (Windows 10/11: Settings → Time & Language → Speech → Add voices → Hindi).

### Voice input needs HTTPS
Browsers allow the microphone only on `https://` pages or on `localhost`. On the server PC itself, open `http://localhost:8000` and the 🎤 works.
For other PCs, enable HTTPS once:
```
cd C:\Users\admin\Desktop\CSJMU_Library_AI_Assistant\csjmu_library_assistant
venv\Scripts\activate
python tools\make_cert.py 172.22.124.100
```
Restart `run.bat`: it now serves **https://172.22.124.100:8443** (with voice) and keeps http://…:8000. The first visit shows a certificate warning;
to remove it, double-click `certs\server.crt` on each PC → Install Certificate → Local Machine → "Trusted Root Certification Authorities".
(Quick alternative for a single lab PC: `chrome://flags/#unsafely-treat-insecure-origin-as-secure` → add `http://172.22.124.100:8000` → Enabled.)

## What's new in v3.4: staff accounts, roles and the Admin page

Open **http://<server>:8000/admin** (campus network only).

### Staff accounts (no shared password any more)
* The Librarian creates each staff account with **name, e-mail, mobile and role**. Staff log in by typing their
  e-mail or mobile and entering the **code sent to their e-mail**; nothing to remember or reset.
* **Roles:** `admin` (everything, incl. staff accounts and member edits) · `reports` (all statistics, member lookup)
  · `circulation` (member lookup, overdue, no-dues, data-quality lists). A circulation account asking for a statistic gets
  "needs the Reports role".
* **Disable** an account when someone leaves; the only admin cannot be disabled. Accounts live in `data/staff.json`
  (not in SOUL). Every login and change is in `logs/login.log`.
* **First time:** open `/admin`, expand *Library staff login*, enter the `STAFF_PASSWORD` from `.env` plus your name,
  e-mail and mobile, and press *Create admin account*. After that the setup password is no longer used.

### Members tab
Search by name, e-mail, mobile, member ID/code or department; filter current / expired. Each row shows checks
(dummy DOB, no e-mail, no mobile). **View / Edit** opens the record; admins can change **e-mail, mobile and date of birth**
only. Validation: 10-digit mobiles, real e-mail, DOB not a dummy, not after registration, member at least 14.
Every change is logged (`logs/member_edits.log`, also shown in the *Edit log* tab) with who/when/before/after.

### App database login (replaces `sa`)
The app now connects as **`libbot`**: `db_datareader` plus `UPDATE (mem_email, mem_tmpphone, date_of_birth) ON dbo.m_member`,
with INSERT/DELETE denied. The code has exactly one write statement (`db.update_member_contact`); everything else is
guarded read-only. Set `SOUL_DB_USER=libbot` and its password in `.env`. **Rotate the `libbot` and `sa` passwords**
if they were ever typed into a chat or shown on screen.

### Upgrade from v3.3
Stop the server; copy `app` and `static` from the zip over your folder; in `.env` set `SOUL_DB_USER=libbot`, `SOUL_DB_PASS=...`;
start `run.bat`; open `/admin` and create the first admin account.

## What's new in v3.3: login by mobile number + e-mail code

Members no longer need to remember their member ID.

| Step | Member does | Notes |
|---|---|---|
| 1 | Types **mobile number**, member ID or e-mail | Current memberships only; expired ones get a renewal message |
| 2a | Receives a **6-digit code** at the registered e-mail (`mem_email`) | Works everywhere; valid `OTP_MINUTES` (10); single use |
| 2b | or enters **date of birth** | **Campus network only** (`CAMPUS_NETWORKS`), and only when the DOB on record is genuine |
| 3 | If one mobile belongs to several members, picks the right account | Each inbox gets its own code, so usually no choice is needed |

* **Dummy dates of birth** are detected automatically: any DOB shared by more than `DOB_DUMMY_THRESHOLD` (20) current
  members (e.g. 01-10-2004 x 1,830), dates before 1930, or dates after the registration date. Those members are offered the e-mail code only.
* **Limits:** `LOGIN_MAX_ATTEMPTS` (5) wrong codes/DOBs lock the account for `LOGIN_LOCK_MINUTES` (15); `OTP_PER_HOUR` (6) codes per account;
  30 identify requests per computer per 10 minutes. Everything is written to `logs/login.log` (masked).
* **Staff login** is accepted only from the campus network (`STAFF_LOGIN_LAN_ONLY=true`).
* **Staff cleanup reports** in the chat: *members with dummy date of birth*, *members without email*, *members without mobile*.

### Setting up the e-mail (one time)
1. In `.env` add:
   ```
   SMTP_USER=library@csjmu.ac.in
   SMTP_PASS=<the 16-letter Google App Password>
   ```
   (Google Account of library@csjmu.ac.in > Security > 2-Step Verification > App passwords.)
2. Restart the server. `http://<server>:8000/api/health` must show `"email_otp": true`.
3. Test with your own membership: open `/me`, type your mobile, choose the e-mail code.

### Publishing on the internet (Cloudflare tunnel)
The tunnel runs on the same PC, so the app sees visitors as 127.0.0.1. Keep `TRUSTED_PROXIES=127.0.0.1`
so the real visitor address is read from the tunnel headers; otherwise every internet visitor would count as "campus".

### Upgrade from v3.x
Stop the server, copy `app`, `static` and `knowledge` from the zip over your folder, add the SMTP lines to `.env`, start `run.bat`.
The old "member ID + mobile" login is switched off on the real server.

## What's new in v3: "My Library" member dashboard

Open `http://<server>:8000/me` (or click **📚 My Library** in the chat header).

* **Members** log in with member ID + registered mobile (full number or last 4 digits). If SOUL holds
  two numbers in one field (e.g. `8415802396,9336277237`), either number now works.
* One page shows: profile with photo, membership validity countdown, alerts (overdue / dues / expiry),
  8 summary cards, books currently issued with due-date progress, fines & dues, books per year,
  top subjects, full borrowing history (search, year filter, "only with fine", CSV) and library
  visits (date filter, duration, CSV). Print-friendly.
* Members see only their own account, with email and mobile masked.
* **Staff** (staff password) get **Member lookup**: search by member ID or part of a name, click a
  row to open that member's page with full contact details. Link format: `/me?mem=<mem_cd>`.
* Fine estimate follows the library rules page and counts from the **due date**
  (students Rs 1 / 2 / 5 per day slabs; faculty, officers and staff Rs 1/day). The counter receipt is final.

### Upgrade from v2
1. Stop the server (Ctrl+C).
2. Extract the zip and copy its `csjmu_library_assistant` folder over your existing one (choose *Replace*).
   Your `.env`, `venv` and `logs` are not in the zip and stay as they are.
3. Start again: `run.bat` (no new packages needed).
4. Check: `http://<server>:8000/api/admin/selftest?token=<ADMIN_TOKEN>` now also lists
   `dashboard(member)` and `member_search`; both should say `"ok": true`.

## 1. Install (Windows server, same machine as the old Library_WEBOPAC)

```bat
cd csjmu_library_assistant
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
notepad .env          :: fill in the SOUL database details (see below)
run.bat               :: starts on http://0.0.0.0:8000
```

Linux: `python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt && cp .env.example .env && ./run.sh`

Open **http://<server-ip>:8000/** in a browser. Put this link on the website's *Library AI Chatbot* page
(https://csjmu.ac.in/centrallibrary/chat-boat/), or embed it with an `<iframe>`.

### `.env` settings

```
SOUL_DB_HOST=172.22.124.11
SOUL_DB_NAME=SOUL30
SOUL_DB_USER=<a READ-ONLY SQL login>
SOUL_DB_PASS=<its password>
SOUL_DB_DRIVER=ODBC Driver 17 for SQL Server     # or "ODBC Driver 11 for SQL Server" as on the old server
LLM_PROVIDER=none                                 # none | openai | anthropic | ollama (optional, see §4)
WEB_SEARCH_ENABLED=true
STAFF_PASSWORD=<password for library staff mode>
ADMIN_TOKEN=<any long random string>
```

The ODBC driver is detected automatically (18 → 17 → 13 → 11 → "SQL Server"); `SOUL_DB_DRIVER` is only a preference.

> **Security note.** The uploaded project contained the SQL Server `sa` password in plain text
> (`.env.example` and hard-coded in `app.py`). Please **change that password** and create a
> **read-only login** for the chatbot:
> ```sql
> CREATE LOGIN libbot WITH PASSWORD = '<strong password>';
> USE SOUL30; CREATE USER libbot FOR LOGIN libbot; EXEC sp_addrolemember 'db_datareader', 'libbot';
> ```

### Check it is working
1. `http://<server>:8000/api/health` → `"soul_db": "connected"`. If it says `unreachable`, the `db_error` field tells you why (wrong password, driver, firewall).
2. **Self-test:** `http://<server>:8000/api/admin/selftest?token=<ADMIN_TOKEN>` runs every analytics query once against the real database and reports `ok` or the exact SQL error per skill. Send that page to the developer if anything fails.
3. `python tests/test_engine.py` runs 26 checks on a built-in fake database (no SQL Server needed).

### Logins
* **Members:** member ID/code + mobile number registered in SOUL (`m_member.mem_tmpphone`); the full number or its last 4 digits. Members see only their own account.
* **Staff:** the `STAFF_PASSWORD` from `.env`. Change it regularly; it unlocks personal data of members.
* Sessions expire after `SESSION_MINUTES` (default 30) of inactivity.

---

## 2. Project layout

```
app/
  main.py        web server & API (Starlette – the framework under FastAPI; run with uvicorn)
  engine.py      router: web / small talk / analytics / catalogue / knowledge base / fallback
  analytics.py   question understanding (metric, book, member, subject, department, dates,
                 follow-up memory) + all read-only SQL skills
  answers.py     bilingual wording of analytics results
  db.py          single read-only gateway to SOUL; ODBC driver auto-detect; SELECT-only guard
  knowledge.py   loads knowledge/library.yaml, bilingual fuzzy matching (TF-IDF char n-grams)
  opac.py        live catalogue search + CSV fallback
  member.py      member & staff logins (sessions)
  mockdb.py      fake SOUL for development/tests (SOUL_MOCK=true) – never in production
  llm.py         optional local/remote LLM phrasing (off by default; see §4)
  websearch.py   web search only on explicit request
  config.py      reads .env
knowledge/library.yaml   THE authorised answers – edit this (see §3)
data/catalogue.csv       offline export of the catalogue (refresh occasionally from SOUL)
static/                  chat web page (index.html, app.js, style.css, logos)
tests/test_engine.py     automated checks
logs/unanswered.jsonl    questions the bot could not answer (review weekly)
```

### API
| Method | Path | Purpose |
|---|---|---|
| POST | `/api/chat` `{message, lang?, mode?}` | main chat; `mode:"web"` forces web search |
| GET | `/api/books?q=…&kind=any|title|author|subject|accno` | catalogue search (JSON) |
| POST | `/api/member/login` `{member_code, secret}` | returns a session token |
| POST | `/api/staff/login` `{password}` | staff session token |
| GET | `/api/export/last?session_id=…` | last table of that conversation as .xlsx |
| GET | `/api/admin/selftest?token=…` | runs every SQL skill against the live DB |
| GET | `/api/topics`, `/api/health` | topics for chips; status |
| POST | `/api/admin/reload` (header `X-Admin-Token`) | reload knowledge base |
| GET | `/api/admin/unanswered` (header `X-Admin-Token`) | last 500 unanswered questions |

---

## 3. Maintaining the answers (library staff)

All library facts live in **`knowledge/library.yaml`**. Each entry looks like:

```yaml
- id: timings
  topic: Library timings          # chip label (English)
  topic_hi: पुस्तकालय का समय        # chip label (Hindi)
  questions:                      # ways people ask – English, Hindi, Hinglish
    - What are the library timings
    - लाइब्रेरी कब खुलती है
    - library kab khulti hai
  keywords: [timing, hours, open, close]
  answer_en: |
    The Central Library is open **10:00 AM to 12:00 midnight, Monday to Saturday** ...
  answer_hi: |
    केंद्रीय पुस्तकालय **सोमवार से शनिवार ...**
  source: https://csjmu.ac.in/centrallibrary/faq/
  followups: [circulation_timings, rules_reading_room, contact]
```

* Edit the file and save: the server picks up the change automatically (no restart).
* To add a topic, copy an entry, give it a new `id`, add 5–10 example questions in all three styles.
* Look at `logs/unanswered.jsonl` to see what users asked that is not yet covered.
* Markdown works in answers: `**bold**`, `- lists`, `| tables |`, links.

**Adding a new analytics question type** is done in `app/analytics.py`: add a pattern to
`METRIC_PATTERNS`, a method in `Skills`, a branch in `run()`, and its wording in `app/answers.py`.
Check `logs/unanswered.jsonl` monthly to see what people asked.

**Two things to confirm on the website** (they were inconsistent between pages):
1. Circulation counter time: *Library Services* page says 11:00 AM–5:00 PM, *Sections* page says 10:00 AM–5:00 PM. The bot says 10:00–5:00.
2. Fine rules: the bot follows the *Rules* page (students Rs 1/2/5 per day in three phases; others Re 1/day). The old chatbot said ₹2/day.

---

## 4. Optional, later: a local AI model (Ollama)

Version 2 works without any AI model ("option A"). If later you want free-form questions that the
built-in skills do not cover, install Ollama on the server (one-time download of a 2–5 GB model) and set:

```
LLM_PROVIDER=openai     LLM_API_KEY=sk-...        LLM_MODEL=gpt-4o-mini
LLM_PROVIDER=anthropic  LLM_API_KEY=sk-ant-...    LLM_MODEL=claude-haiku-4-5
LLM_PROVIDER=ollama     LLM_BASE_URL=http://localhost:11434   LLM_MODEL=llama3.1   (fully offline)
```

The model only rephrases the retrieved authorised context; it is instructed to reply `NO_ANSWER`
(and the bot then falls back to the authorised text) if the context does not contain the answer.
It never adds outside knowledge.

---

## 5. Refreshing the offline catalogue

`data/catalogue.csv` has the columns `Title, Author, Subject, Class_no, Copies, Acc_no`
(the same export you already produced: *FINAL_OPAC_GPT_READY.csv*). Replace the file whenever you
re-export from SOUL and restart the server.

## 6. Running as a Windows service
Use NSSM (`nssm install CSJMULibraryBot`) with the command
`<path>\venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000`
and the project folder as the start-up directory.

## v3.6 (12 Nov 2026) — personal welcome on My Library
- On login the My Library page shows and **reads aloud** a personal greeting: name, days since the last library
  visit (from the footfall log), overdue books with estimated fine, dues on record, next due date, membership
  expiry, and **new books added in the member's subject** (department/program mapped through knowledge/subjects.yaml,
  accession date from Location.AccDate or equivalent; window = days since last visit, 30–90).
- Buttons: Listen · Stop · Don't read automatically (remembered per browser). Hindi when the interface language is Hindi.
- API: `GET /api/member/welcome?lang=en|hi` (member session; staff may pass `?mem=`). Code: `app/welcome.py`.
- `run.bat` no longer depends on venv activation (works after the folder is moved).

### Single front page for both services (v3.6.2)
`https://<server>:8443/portal` — one bilingual page with two tiles: the AI assistant / My Library, and Nitya Soochna.
Live lines: SOUL connected + title/copy counts, members in the library now and today's footfall (visitorLog), and whether
today's Nitya Soochna report is ready (read server-side from Nitya's `/api/scheduler/status` and `/api/reports/history`, so the
https page never embeds http content). Set `NITYA_URL=http://172.22.124.100:3000` in `.env` if Nitya Soochna runs elsewhere.
To make it the home page, change `Route("/", index)` to serve `portal.html` and add `Route("/chat", index)`.

### Shelf location in search answers (v3.6.3)
SOUL's RFID location map (`locationRfid` → `Mapped_Location`, e.g. `Library-Hall1-Almirah101-Rack2`) is now shown as
"Hall 1, Almirah 101, Rack 2" on every book card and per copy, and spoken in the answer for up to 3 titles (available copies
first). "Where is <book>", "<book> kahan hai", "<book> का स्थान" are understood. Copies without a mapping say so and point to the counter.
