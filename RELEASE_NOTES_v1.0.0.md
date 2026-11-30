# SOUL AI · Smart Library Assistant v1.0.0 — first public release

First open-source release of the assistant that has served readers of the Central Library, CSJM University,
Kanpur since 2025 (internal builds 1.x–3.6 preceded it; this release corresponds to internal build 3.7).

## Highlights
- Bilingual (English/Hindi) assistant: typed or spoken questions, answers from the library knowledge base and the live SOUL catalogue; shelf location and availability in results.
- **My Library**: member sign-in by e-mail one-time code (or date of birth on campus), loans, dues, fines, membership, new arrivals in the member's subject, spoken personal welcome.
- **Hands-free**: "hello library" wake word, "stop" to silence, Indian English/Hindi voice choice, screen-reader and keyboard support; accessibility page.
- **Portal** page fronting the assistant and other digital services with live status.
- Staff/admin accounts with e-mail codes; admin page for knowledge reload and unanswered questions.
- **Self-installing Windows service**: `Install.bat` installs Python and the SQL ODBC driver if missing, imports an earlier installation, makes the HTTPS certificate, opens the firewall and registers a hidden service (http 8000 / https 8443, configurable).
- No cloud AI by default; optional LLM provider for general questions only.

## Requirements
Windows, SOUL 3.0 on SQL Server reachable from the server, a read-only SQL login, a mailbox with an App Password for sign-in codes.

## Known limitations
- Windows only; SOUL 3.0 only (other ILS readers welcome — see CONTRIBUTING.md).
- Voice input needs https and a Chromium-based browser or Safari.
- The offline catalogue fallback ships as a 1,000-row sample; export your own as `data/catalogue.csv`.

Licence: GNU AGPL-3.0-or-later. Please read `ETHICAL_USE.md`.
