# Contributing

- **Bugs and questions**: open a GitHub issue with the page, the question asked, the language, the browser
  and the relevant lines of `logs/` (never `.env`, tokens or member data).
- **Knowledge base**: most improvements need no code — edit `knowledge/library.yaml` (one entry per
  question/answer pair, English and Hindi) and reload from `/admin`.
- **Code**: Python 3.12, Starlette, type hints; run `python -m pytest tests` before a pull request (101
  tests). Front-end is plain HTML/JS in `static/` — no build step.
- **Other library systems**: the catalogue layer lives in `app/opac.py` and `app/db.py`; a reader for Koha
  or another ILS should implement the same small interface. Open an issue first to discuss.
- **Licence**: contributions are accepted under AGPL-3.0-or-later; add the SPDX header to new files.
