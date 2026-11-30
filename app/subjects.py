# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""
Subject search that combines class number + subject headings + keywords + title words,
and counts every book (RecID) only once.

    sub = subjects.resolve("library science")
    where, params = subjects.recid_filter(sub, "a.RecID")    # " AND a.RecID IN (... UNION ...) "

knowledge/subjects.yaml maps common subjects to DDC class ranges and synonyms. A subject
that is not in the file is searched by its words in headings/keywords/titles, and the class
numbers most used by books carrying that subject heading are learned from the catalogue.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import db

log = logging.getLogger("subjects")
FILE = Path(__file__).resolve().parent.parent / "knowledge" / "subjects.yaml"

HEADING_TAGS = "600,610,611,630,650,651,690"     # subject headings (topical, personal, corporate, geographic, local)
KEYWORD_TAGS = "653"                             # uncontrolled index terms / keywords
TITLE_TAGS = "245,246"                           # title, subtitle, variant title


@dataclass
class Subject:
    name: str
    keywords: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)
    known: bool = True                 # found in subjects.yaml
    learned_classes: list[str] = field(default_factory=list)
    layer: str = "subject"             # subject | school | ddc | unmapped
    includes: list[str] = field(default_factory=list)
    strong: list[str] = field(default_factory=list)   # phrases accepted in titles / 653 keywords


_SUBJ: dict[str, dict] = {}            # name -> {name, classes, keywords}
_SCHOOL: dict[str, dict] = {}          # name -> {name, include}
_DDC: dict[str, dict] = {}             # name -> {name, classes, keywords}
_ALIAS: dict[str, tuple[str, str]] = {}  # alias -> (layer, name)
_GENERIC = {"science", "sciences", "technology", "arts", "art", "language", "languages", "history", "literature", "literatures",
            "religion", "other", "general", "related", "systems", "knowledge", "of", "the", "and", "in", "to", "ca", "books",
            "facts", "other areas", "philosophy", "management", "law", "education", "economics", "music", "chemistry", "physics",
            "mathematics", "medicine", "health", "engineering", "agriculture", "statistics", "psychology"}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s+.&ऀ-ॿ-]", " ", (s or "").lower())).strip()


def _ddc_range(code: str) -> str:
    c = int(code)
    return f"{c:03d}-{c + 99:03d}" if c % 100 == 0 else f"{c:03d}-{c + 9:03d}"


def _ddc_parts(name: str) -> list[str]:
    n = re.sub(r"\(.*?\)", lambda m: "," + m.group(0)[1:-1], name)
    return [p for p in (_norm(x) for x in re.split(r",|&|\band\b", n)) if p]


def reload():
    global _SUBJ, _SCHOOL, _DDC, _ALIAS
    try:
        data = yaml.safe_load(FILE.read_text(encoding="utf-8")) or {}
    except Exception:
        log.exception("could not read %s", FILE); data = {}
    if "subjects" not in data:                       # old flat format
        data = {"subjects": data}
    _SUBJ, _SCHOOL, _DDC, _ALIAS = {}, {}, {}, {}
    names: dict[str, tuple[str, str]] = {}
    aliases: list[tuple[str, str, str]] = []
    for name, d in (data.get("subjects") or {}).items():
        d = d or {}; k = _norm(name)
        al = [_norm(str(a)) for a in d.get("aliases") or []]
        tw = d.get("title_words")
        strong = [str(x).lower() for x in tw] if tw else [k] + [a for a in al if " " in a and not a.startswith(("department", "school", "b.", "m.")) or re.search(r"[ऀ-ॿ]", a)]
        _SUBJ[k] = {"name": name, "classes": [str(c) for c in d.get("classes") or []], "keywords": [str(x).lower() for x in d.get("keywords") or []],
                    "strong": list(dict.fromkeys(strong))}
        names[k] = ("subject", k); aliases += [("subject", k, _norm(str(a))) for a in d.get("aliases") or []]
    for name, d in (data.get("schools") or {}).items():
        d = d or {}; k = _norm(name)
        _SCHOOL[k] = {"name": name, "include": [_norm(x) for x in d.get("include") or []]}
        names.setdefault(k, ("school", k)); aliases += [("school", k, _norm(str(a))) for a in d.get("aliases") or []]
    for code, name in (data.get("ddc") or {}).items():
        code = f"{int(str(code)):03d}"; k = _norm(name)
        parts = _ddc_parts(name)
        kws = [p for p in parts if len(p) >= 6 and p not in _GENERIC]
        _DDC[k] = {"name": f"{name} (DDC {code})", "classes": [_ddc_range(code)], "keywords": [p for p in parts if len(p) >= 4],
                   "strong": [p for p in kws if " " in p or len(p) >= 8]}
        names.setdefault(k, ("ddc", k)); aliases += [("ddc", k, p) for p in parts]
    # precedence: own names first; then aliases subject > school > ddc (an alias never overrides a real name)
    _ALIAS = dict(names)
    rank = {"subject": 0, "school": 1, "ddc": 2}
    for layer, k, a in sorted(aliases, key=lambda x: rank[x[0]]):
        if a and a not in _ALIAS:
            _ALIAS[a] = (layer, k)
    log.info("subject map: %d subjects, %d schools, %d DDC divisions, %d names", len(_SUBJ), len(_SCHOOL), len(_DDC), len(_ALIAS))


reload()


def _build(layer: str, k: str) -> Subject:
    if layer == "subject":
        d = _SUBJ[k]
        return Subject(d["name"], list(dict.fromkeys([k] + d["keywords"])), d["classes"], True, layer="subject", strong=d["strong"])
    if layer == "school":
        d = _SCHOOL[k]; kws: list[str] = []; cls: list[str] = []; strong: list[str] = []
        for inc in d["include"]:
            if inc in _SUBJ:
                kws += [inc] + _SUBJ[inc]["keywords"]; cls += _SUBJ[inc]["classes"]; strong += _SUBJ[inc]["strong"]
        return Subject(d["name"], list(dict.fromkeys(kws)), list(dict.fromkeys(cls)), True, layer="school",
                       includes=[_SUBJ[i]["name"] for i in d["include"] if i in _SUBJ], strong=list(dict.fromkeys(strong)))
    d = _DDC[k]
    return Subject(d["name"], d["keywords"], d["classes"], True, layer="ddc", strong=d["strong"])


_PREFIX = re.compile(r"^(?:the\s+)?(?:department|dept\.?|deptt\.?|centre|center|faculty|subject|programme|program|course)\s+(?:of|for)\s+", re.I)
_SUFFIX = re.compile(r"\s+(?:books?|subject|department|dept|titles?|section|wing|course|programme|program)$", re.I)


def resolve(term: str) -> Subject:
    n = _norm(term)
    cands = [n, _SUFFIX.sub("", n), _PREFIX.sub("", _SUFFIX.sub("", n))]
    cands += [c.rstrip("s") for c in cands if c.endswith("s") and len(c) > 4]
    for c in cands:
        if c in _ALIAS:
            return _build(*_ALIAS[c])
    # a known name inside a longer phrase: "b.sc physics", "m.a. economics books"
    core = cands[2]
    best = None
    for a, target in _ALIAS.items():
        if len(a) >= 4 and re.search(r"(^|\s)" + re.escape(a) + r"($|\s)", core):
            if best is None or len(a) > len(best[0]) or (len(a) == len(best[0]) and target[0] < best[1][0]):
                best = (a, target)
    if best:
        return _build(*best[1])
    return Subject(core or n, [core or n], [], False, layer="unmapped", strong=[core or n])


# ---------------------------------------------------------------------------
def _short(kw: str) -> bool:
    return len(re.sub(r"[^a-z]", "", kw)) <= 4 and bool(re.fullmatch(r"[a-z+.#]+", kw))


def _like_clauses(col: str, kw: str, mode: str = "contains") -> tuple[str, list]:
    """mode 'contains': the phrase anywhere (titles, 653 keywords).
    mode 'begins'  : the field starts with the term (subject headings: 'Library science', 'Cataloging--India'),
                     so 'Geographic information science' is NOT a match for 'information science'.
    Words of 4 letters or less match as whole words only ('law' never matches 'laws' or 'lawn')."""
    kw = kw.strip().lower()
    k = kw.replace("[", "[[]")
    if mode == "begins":
        pats = [k, f"{k}[^a-z]%"] if _short(kw) else [f"{k}%"]
    elif _short(kw):
        pats = [k, f"{k}[^a-z]%", f"%[^a-z]{k}", f"%[^a-z]{k}[^a-z]%"]
    else:
        pats = [f"%{k}%"]
    return "(" + " OR ".join(f"{col} LIKE ?" for _ in pats) + ")", pats


def _kw_condition(col: str, keywords: list[str], all_words: bool = False, mode: str = "contains") -> tuple[str, list]:
    parts, params = [], []
    if all_words and keywords and mode == "contains":
        # unknown multi-word subject: every word must be present ("information retrieval" -> both words)
        words = [w for w in keywords[0].split() if len(w) > 2]
        if len(words) > 1:
            conds = []
            for w in words:
                c, p = _like_clauses(col, w); conds.append(c); params += p
            return "(" + " AND ".join(conds) + ")", params
    for k in keywords:
        c, p = _like_clauses(col, k, mode); parts.append(c); params += p
    return "(" + " OR ".join(parts) + ")" if parts else "(1=0)", params


def matched_term(value: str, terms: list[str], mode: str = "contains") -> str | None:
    """Which term made this field match (shown in the 'Found by' column)."""
    v = (value or "").strip().lower()
    for t in terms:
        if mode == "begins":
            ok = v == t or (v.startswith(t) and (not _short(t) or not v[len(t):len(t) + 1].isalpha()))
        elif _short(t):
            ok = re.search(r"(^|[^a-z])" + re.escape(t) + r"($|[^a-z])", v) is not None
        else:
            ok = t in v
        if ok:
            return t
    return None


def _class_condition(col: str, classes: list[str]) -> tuple[str, list]:
    """'020-029' -> first three digits between 020 and 029; '658.8' -> starts with 658.8."""
    c = f"LTRIM({col})"
    parts, params = [], []
    for spec in classes:
        spec = spec.strip()
        m = re.fullmatch(r"(\d{3})-(\d{3})", spec)
        if m:
            parts.append(f"({c} LIKE '[0-9][0-9][0-9]%' AND LEFT({c}, 3) BETWEEN ? AND ?)"); params += [m.group(1), m.group(2)]
            continue
        m = re.fullmatch(r"(\d{3}\.\d+)-(\d{3}\.\d+)", spec)
        if m:
            parts.append(f"({c} >= ? AND {c} < ?)"); params += [m.group(1), m.group(2) + "￿"]
            continue
        if re.fullmatch(r"\d{3}(\.\d+)?", spec):
            parts.append(f"{c} LIKE ?"); params.append(spec + "%")
    return ("(" + " OR ".join(parts) + ")" if parts else "(1=0)"), params


def learn_classes(sub: Subject) -> list[str]:
    """For a subject not in the map: which 3-digit class numbers do books with this subject heading use?
    A class is accepted when it holds at least 40% (and at least 5) of those books."""
    cond, p = _kw_condition("b.FValue", sub.keywords, all_words=True)
    try:
        rows = db.query(f"""SELECT TOP 5 LEFT(LTRIM(a.k852), 3) AS Cls, COUNT(DISTINCT a.RecID) AS N
            FROM dbo.Location a
            WHERE LTRIM(a.k852) LIKE '[0-9][0-9][0-9]%'
              AND a.RecID IN (SELECT b.RecID FROM dbo.Biblidetails b WHERE b.Tag IN ({HEADING_TAGS}) AND {cond})
            GROUP BY LEFT(LTRIM(a.k852), 3) ORDER BY N DESC""", p)
    except Exception:
        log.exception("learn_classes failed"); return []
    total = sum(int(r.get("N") or 0) for r in rows)
    out = [str(r.get("Cls")) for r in rows if int(r.get("N") or 0) >= 5 and total and int(r.get("N") or 0) / total >= 0.4]
    return out


def parts(sub: Subject, detail: bool = False) -> dict[str, tuple[str, list]]:
    """The four RecID sets as SQL sub-selects (detail=True also returns the matching value as Val).
       class   : shelf class number (Location.k852) in the subject's ranges
       heading : a subject heading (6xx) that BEGINS with one of the subject terms
       keyword : a 653 keyword containing one of the subject's specific phrases
       title   : title / subtitle (245 a,b / 246) containing one of the subject's specific phrases"""
    unknown = not sub.known
    hc, hp = _kw_condition("b.FValue", sub.keywords, mode="begins")
    tc, tp = _kw_condition("b.FValue", sub.strong or sub.keywords[:1], all_words=unknown)
    v = ", b.FValue AS Val" if detail else ""
    out = {
        "heading": (f"SELECT b.RecID{v} FROM dbo.Biblidetails b WHERE b.Tag IN ({HEADING_TAGS}) AND {hc}", hp),
        "keyword": (f"SELECT b.RecID{v} FROM dbo.Biblidetails b WHERE b.Tag IN ({KEYWORD_TAGS}) AND {tc}", tp),
        "title": (f"SELECT b.RecID{v} FROM dbo.Biblidetails b WHERE b.Tag IN ({TITLE_TAGS}) AND b.SbFld IN ('a','b') AND {tc}", tp),
    }
    classes = sub.classes + sub.learned_classes
    if classes:
        cc, cp = _class_condition("l.k852", classes)
        out["class"] = (f"SELECT l.RecID{', l.k852 AS Val' if detail else ''} FROM dbo.Location l WHERE {cc}", cp)
    return out


def union_sql(sub: Subject) -> tuple[str, list]:
    """One sub-select returning each matching RecID once (UNION removes duplicates)."""
    sqls, params = [], []
    for s, p in parts(sub).values():
        sqls.append(s); params += p
    return " UNION ".join(sqls), params


def recid_filter(sub: Subject, col: str) -> tuple[str, list]:
    u, p = union_sql(sub)
    return f" AND {col} IN ({u}) ", p


def accno_filter(sub: Subject, col: str) -> tuple[str, list]:
    """For issue tables (acc_no): the copies of matching titles."""
    u, p = union_sql(sub)
    return f" AND {col} IN (SELECT x.p852 FROM dbo.Location x WHERE x.RecID IN ({u})) ", p


def prepare(term: str) -> Subject:
    sub = resolve(term)
    if not sub.known:
        sub.learned_classes = learn_classes(sub)
    return sub
