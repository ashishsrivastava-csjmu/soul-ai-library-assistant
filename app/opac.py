# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""
Live OPAC search against the SOUL 3.0 SQL Server database, with an offline
CSV fallback so the assistant keeps answering if the database is down.

The SQL is adapted from the library's existing Library_WEBOPAC code
(dbo.Location + dbo.Biblidetails MARC tags 245/650 + RFID location mapping).
All queries are read-only and parameterised.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass, field, asdict
from typing import Optional

from . import config, db

log = logging.getLogger("opac")

STATUS_NAMES = {
    "AV": "Available",
    "IS": "Issued",
    "MS": "Missing",
    "BD": "Binding",
    "LS": "Lost",
    "WD": "Withdrawn",
    "RF": "Reference only",
}


_LOC_PART = re.compile(r"([A-Za-z]+)\s*-?\s*(\d+)")


def pretty_location(raw: str) -> str:
    """'Library-Hall1-Almirah101-Rack2' -> 'Hall 1, Almirah 101, Rack 2'. Unknown formats are returned unchanged."""
    raw = (raw or "").strip()
    if not raw:
        return ""
    parts = [p for p in re.split(r"[-/>]", raw) if p and p.strip().lower() not in ("library", "lib", "central library")]
    out = []
    for p in parts:
        m = _LOC_PART.fullmatch(p.strip())
        out.append(f"{m.group(1).title()} {m.group(2)}" if m else p.strip())
    return ", ".join(out)


@dataclass
class Copy:
    accno: str
    status: str = ""
    location: str = ""
    classno: str = ""

    @property
    def status_name(self) -> str:
        return STATUS_NAMES.get((self.status or "").upper(), self.status or "Unknown")

    @property
    def available(self) -> bool:
        return (self.status or "").upper() == "AV"


@dataclass
class Title:
    title: str
    author: str = ""
    subject: str = ""
    classno: str = ""
    copies: list[Copy] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.copies)

    @property
    def available(self) -> int:
        return sum(1 for c in self.copies if c.available)

    def to_dict(self, live: bool) -> dict:
        locs = sorted({pretty_location(c.location) for c in self.copies if c.location})
        avail_locs = sorted({pretty_location(c.location) for c in self.copies if c.location and c.available})
        return {
            "location_text": ", ".join(avail_locs or locs),
            "location_available": bool(avail_locs),
            "title": self.title,
            "author": self.author,
            "subject": self.subject,
            "classno": self.classno or next((c.classno for c in self.copies if c.classno), ""),
            "copies": self.total,
            "available": self.available if live else None,
            "locations": locs,
            "accnos": [c.accno for c in self.copies][:12],
            "copy_status": [
                {"accno": c.accno, "status": c.status_name, "location": pretty_location(c.location)}
                for c in self.copies[:12]
            ] if live else [],
        }


# ---------------------------------------------------------------------------
# Live SQL Server backend
# ---------------------------------------------------------------------------
BASE_SQL = """
WITH CTE_BookDetails AS (
    SELECT
        a.p852 AS AccNo,
        a.k852 AS ClassNo,
        c.FValue AS Title,
        d.FValue AS Author,
        (SELECT TOP 1 s.FValue FROM dbo.Biblidetails s
          WHERE s.RecID = a.RecID AND s.Tag = 650 AND s.SbFld = 'a') AS Subject,
        M.Location AS Location,
        a.Status AS Status,
        a.RecID AS RecID
    FROM dbo.Location a
    INNER JOIN dbo.Biblidetails c
        ON a.RecID = c.RecID AND c.Tag = 245 AND c.SbFld = 'a'
    LEFT JOIN dbo.Biblidetails d
        ON a.RecID = d.RecID AND d.Tag = 245 AND d.SbFld = 'c'
    LEFT JOIN dbo.locationRfid lr ON lr.p852 = a.p852
    LEFT JOIN dbo.Mapped_Location M ON lr.LocationId = M.Id
)
SELECT TOP (?) AccNo, ClassNo, Title, Author, Subject, Location, Status, RecID
FROM CTE_BookDetails
"""


class LiveOpac:
    """Live catalogue queries through the shared read-only gateway (app.db)."""

    def configured(self) -> bool:
        return db.backend().configured() if hasattr(db.backend(), "configured") else True

    def healthy(self) -> bool:
        return db.healthy()

    def _run(self, where: str, params: list, limit: int = 400) -> list[Title]:
        sql = BASE_SQL + where + " ORDER BY Title"
        rows = db.query(sql, [limit] + params, max_rows=limit)
        return _group_rows(rows)

    def search(self, kind: str, term: str, limit_titles: int = 10) -> list[Title]:
        term = term.strip()
        if kind == "accno":
            titles = self._run(" WHERE AccNo = ?", [term])
        elif kind == "author":
            titles = self._run(" WHERE Author LIKE ?", [f"%{term}%"])
        elif kind == "subject":
            titles = self._run(" WHERE Subject LIKE ? OR Title LIKE ?", [f"%{term}%", f"%{term}%"])
        else:  # title / any
            titles = self._run(
                " WHERE Title LIKE ? OR Author LIKE ? OR Subject LIKE ?",
                [f"%{term}%", f"%{term}%", f"%{term}%"],
            )
        return _rank(titles, term)[:limit_titles]

    def summary(self) -> dict:
        copies = db.scalar("SELECT COUNT(*) FROM dbo.Location")
        titles = db.scalar("SELECT COUNT(DISTINCT RecID) FROM dbo.Location")
        status = {STATUS_NAMES.get(r.Status, r.Status): r.Total
                  for r in db.query("SELECT Status, COUNT(*) AS Total FROM dbo.Location GROUP BY Status")}
        return {"copies": copies, "titles": titles, "status": status}


def _group_rows(rows) -> list[Title]:
    by_rec: dict = {}
    for r in rows:
        key = r.RecID
        t = by_rec.get(key)
        if not t:
            t = Title(
                title=_clean(r.Title),
                author=_clean(r.Author),
                subject=_clean(r.Subject),
                classno=_clean(r.ClassNo),
            )
            by_rec[key] = t
        t.copies.append(
            Copy(accno=_clean(r.AccNo), status=_clean(r.Status), location=_clean(r.Location), classno=_clean(r.ClassNo))
        )
    return list(by_rec.values())


# ---------------------------------------------------------------------------
# Offline CSV backend (exported from SOUL; data/catalogue.csv)
# ---------------------------------------------------------------------------
class CsvOpac:
    def __init__(self, path):
        self.path = path
        self.titles: list[Title] = []
        self._vec = None
        self._X = None
        self._lock = threading.Lock()
        self._loaded = False

    def load(self):
        import csv
        csv.field_size_limit(10**8)
        titles = []
        if not self.path.exists():
            log.warning("catalogue.csv not found at %s", self.path)
            self._loaded = True
            return
        with open(self.path, encoding="utf-8-sig", errors="ignore", newline="") as f:
            for row in csv.DictReader(f):
                accs = [a.strip() for a in (row.get("Acc_no") or "").split(",") if a.strip()]
                t = Title(
                    title=_clean(row.get("Title")),
                    author=_clean(row.get("Author")),
                    subject=_clean(row.get("Subject")),
                    classno=_clean(row.get("Class_no")),
                    copies=[Copy(accno=a, classno=_clean(row.get("Class_no"))) for a in accs] or [Copy(accno="")],
                )
                titles.append(t)
        self.titles = titles
        self._build_index()
        self._loaded = True
        log.info("Offline catalogue loaded: %d titles", len(titles))

    def _build_index(self):
        from sklearn.feature_extraction.text import TfidfVectorizer
        docs = [f"{t.title} {t.author} {t.subject}" for t in self.titles]
        self._vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=1, sublinear_tf=True)
        self._X = self._vec.fit_transform([d.lower() for d in docs])

    def ensure(self):
        with self._lock:
            if not self._loaded:
                self.load()

    def search(self, kind: str, term: str, limit_titles: int = 10) -> list[Title]:
        self.ensure()
        if not self.titles:
            return []
        term_l = term.lower().strip()
        if kind == "accno":
            return [t for t in self.titles if any(c.accno == term_l.upper() or c.accno == term for c in t.copies)][:limit_titles]
        # exact substring hits first
        if kind == "author":
            hits = [t for t in self.titles if term_l in t.author.lower()]
        elif kind == "subject":
            hits = [t for t in self.titles if term_l in t.subject.lower() or term_l in t.title.lower()]
        else:
            hits = [t for t in self.titles if term_l in t.title.lower() or term_l in t.author.lower() or term_l in t.subject.lower()]
        if len(hits) >= 3:
            return _rank(hits, term)[:limit_titles]
        # fuzzy (typos, Hinglish spellings)
        from sklearn.metrics.pairwise import cosine_similarity
        import numpy as np
        sims = cosine_similarity(self._vec.transform([term_l]), self._X)[0]
        idx = np.argsort(-sims)[:limit_titles * 3]
        fuzzy = [self.titles[i] for i in idx if sims[i] > 0.25]
        seen, out = set(), []
        for t in hits + fuzzy:
            if id(t) not in seen:
                seen.add(id(t)); out.append(t)
        return out[:limit_titles]

    def summary(self) -> dict:
        self.ensure()
        return {"titles": len(self.titles), "copies": sum(t.total for t in self.titles), "status": {}}


# ---------------------------------------------------------------------------
def _clean(v) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    s = re.sub(r"\s+", " ", s)
    return s.rstrip(" /:;,.")


def _rank(titles: list[Title], term: str) -> list[Title]:
    t = term.lower()
    def score(x: Title):
        s = 0
        tl = x.title.lower()
        if tl == t: s += 100
        if tl.startswith(t): s += 50
        if t in tl: s += 20
        if t in x.author.lower(): s += 10
        if t in x.subject.lower(): s += 8
        s += min(x.total, 5)
        return -s
    return sorted(titles, key=score)


# ---------------------------------------------------------------------------
# Facade used by the engine
# ---------------------------------------------------------------------------
class Opac:
    def __init__(self):
        self.live = LiveOpac()
        self.offline = CsvOpac(config.CATALOGUE_CSV)
        # build the offline index in the background so the first search is fast
        threading.Thread(target=self.offline.ensure, daemon=True, name="catalogue-index").start()

    def search(self, kind: str, term: str, limit: int = 10) -> tuple[list[dict], bool, str]:
        """Returns (results, is_live, note)."""
        if self.live.healthy():
            try:
                res = self.live.search(kind, term, limit)
                return [t.to_dict(True) for t in res], True, ""
            except Exception as e:  # pragma: no cover
                log.exception("live search failed: %s", e)
        res = self.offline.search(kind, term, limit)
        note = "offline"
        return [t.to_dict(False) for t in res], False, note

    def summary(self) -> tuple[dict, bool]:
        if self.live.healthy():
            try:
                return self.live.summary(), True
            except Exception:  # pragma: no cover
                pass
        return self.offline.summary(), False
