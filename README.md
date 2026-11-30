# SOUL AI · Smart Library Assistant

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24677869.svg)](https://doi.org/10.5281/zenodo.24677869) [![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)

**An open-source, bilingual (English/Hindi), voice-enabled AI assistant and live OPAC for libraries that run
SOUL 3.0** — built and run at the Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur (India).

Readers ask in their own words — typed or spoken, English or Hindi — and get answers from three sources:
the library's own knowledge base (hours, membership, services, e-resources), a **live** search of the SOUL
catalogue (title, author, subject, accession number, shelf location, availability), and, for members who
sign in, their own account: books on loan, due dates, fines, membership expiry, and new arrivals in their
subject, read aloud on request. A single portal page fronts the assistant and the library's other digital
services; an accessibility mode gives hands-free, screen-reader-friendly use for persons with disabilities.

| | |
| --- | --- |
| Licence | GNU AGPL-3.0-or-later (see `LICENSE`) |
| Platform | Windows 10/11 or Windows Server 2016+; Python 3.12; reads SOUL 3.0 (SQL Server) read-only through ODBC |
| Front end | plain HTML/JS, no framework; works on phones; Web Speech API for voice; https for microphone access |
| Status | In production at CSJMU since 2025 |

## What it does

- **Ask the assistant** — natural-language questions, typed or by voice, in English or Hindi; answers from the knowledge base (`knowledge/library.yaml`) and the live catalogue, with small talk and a web-search option.
- **Live OPAC** — search by title, author, subject or accession number; results show copies, availability and shelf location (hall / almirah / rack) straight from SOUL.
- **My Library** — members sign in with an e-mail one-time code (or date of birth on the campus network) and see loans, dues, fines, membership and a spoken personal welcome.
- **Staff and admin** — staff accounts with e-mail codes; admin page to reload the knowledge base, see unanswered questions and manage staff.
- **Hands-free** — say "hello library" to wake the assistant, "stop" to silence it; choice of Indian English/Hindi voices; keyboard and screen-reader support.
- **Portal** — one page linking the assistant, My Library and other services (e.g. the Nitya Soochna news-clipping service), with live status.

## Install (about 15 minutes)

1. Download the latest release zip from *Releases* and extract it into a permanent folder, e.g. `C:\SOUL_AI_Assistant`.
2. Create a **read-only SQL login** for the assistant on your SOUL database (grants in `docs/TECHNICAL_GUIDE.md`, "SQL login").
3. Right-click `Install.bat` → *Run as administrator*. It installs Python and the SQL Server ODBC driver if missing, asks for the SOUL server, database and login, the library mailbox (Google App Password) for sign-in codes, a one-time setup password, makes an HTTPS certificate for the server's address, opens the firewall (8000/8443) and registers a hidden background service that starts with Windows.
4. Open `http://localhost:8000/admin`, enter the setup password and create the first admin account. Edit `knowledge/library.yaml` with your library's information and reload it from the admin page.
5. Edit the *Library information* section of `static/portal.html` (it ships with CSJMU's hours, forms and links) and the logos in `static/`.
6. Give readers `https://<server>:8443/` (the assistant) or `/portal`.

Details: `docs/SERVER_INSTALL.txt` (installer), `docs/TECHNICAL_GUIDE.md` (configuration, API, knowledge base, catalogue export, accessibility).

## Privacy and ethics

The assistant reads SOUL with a read-only login and never writes to it. Member data is shown only to the
signed-in member (e-mail code or campus-network date-of-birth check, rate-limited and logged) and is not
stored by the assistant beyond the session. No cloud AI service is used by default (`LLM_PROVIDER=none`); if
you enable one, member data is never sent to it. See `ETHICAL_USE.md`.

## Repository layout

```
app/          Starlette application: routes, engine (router), knowledge base, OPAC, auth, member welcome
static/       pages and scripts: index (assistant), portal, member (My Library), admin, accessibility, voice
knowledge/    library.yaml (your library's information), subjects.yaml (department → subject mapping)
data/         catalogue.sample.csv (offline fallback; replace with your own export as catalogue.csv)
tools/        make_cert.py (HTTPS certificate), accessibility checks
scripts/      installer and service scripts (PowerShell)
tests/        pytest suite
```

## Citation

> Srivastava, A. K. (2026). *SOUL AI: Smart Library Assistant — an open-source bilingual AI assistant and live OPAC for SOUL libraries* (Version 1.0.0) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.24677869

Source code: https://github.com/ashishsrivastava-csjmu/soul-ai-library-assistant

See `CITATION.cff`. A paper describing the design and its evaluation is in preparation.

## Acknowledgements

Developed by Ashish Kumar Srivastava, University Librarian, CSJM University, Kanpur, with the encouragement
of Prof. Vinay Kumar Pathak, Vice-Chancellor, and the help of students of the University. SOUL 3.0 is the
library management software of INFLIBNET Centre, Gandhinagar; this assistant is an independent add-on and
is not affiliated with INFLIBNET.

## Licence

Copyright (C) 2025–2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur.
Free software under the GNU Affero General Public License v3.0 or later; distributed WITHOUT ANY WARRANTY. See `LICENSE`.
