# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""Personal welcome for a member who has just logged in to My Library.

Builds, from the dashboard data already loaded, a short spoken/written greeting:
name · days since the last library visit (footfall log) · overdue books and estimated fine ·
dues on record · next due date · membership expiry · new books added for the member's subject.
"""
from __future__ import annotations

import logging
from datetime import date, datetime

from . import db, subjects

log = logging.getLogger("libbot.welcome")

ACC_DATE_COLS = ("AccDate", "acc_dt", "EntryDate", "DateOfEntry", "Date_Of_Entry")
MAX_ITEMS = 5


def _fmt(d: str) -> str:
    try:
        return datetime.strptime(d[:10], "%Y-%m-%d").strftime("%d %b %Y")
    except Exception:
        return d or ""


def _first_name(name: str) -> str:
    parts = [p for p in (name or "").replace(".", " ").split() if p and p.lower() not in ("mr", "mrs", "ms", "dr", "prof", "shri", "smt")]
    return parts[0].title() if parts else (name or "")


def new_arrivals(profile: dict, subjects_borrowed: list[dict], since_days: int) -> dict:
    """Books added in the last `since_days` days whose subject matches the member's department/program."""
    terms = [t for t in (profile.get("department"), profile.get("program"), profile.get("branch")) if t]
    terms += [s.get("subject") for s in (subjects_borrowed or [])[:2] if s.get("subject")]
    for term in terms:
        sub = subjects.prepare(term)
        if not sub.known and not sub.learned_classes:
            continue
        flt, fp = subjects.recid_filter(sub, "a.RecID")
        for col in ACC_DATE_COLS:
            try:
                rows = db.query(f"""SELECT TOP 200 a.RecID, a.p852 AS AccNo, c.FValue AS Title, d.FValue AS Author, CONVERT(date, a.{col}) AS Added
                    FROM dbo.Location a JOIN dbo.Biblidetails c ON a.RecID = c.RecID AND c.Tag = 245 AND c.SbFld = 'a'
                    LEFT JOIN dbo.Biblidetails d ON a.RecID = d.RecID AND d.Tag = 245 AND d.SbFld = 'c'
                    WHERE a.{col} >= DATEADD(day, -?, GETDATE()) {flt} ORDER BY a.{col} DESC""", [since_days] + fp)
            except Exception:
                continue
            seen, items = set(), []
            for r in rows:
                key = r.get("RecID") or r.get("Title")
                if key in seen:
                    continue
                seen.add(key)
                items.append({"accno": str(r.get("AccNo") or ""), "title": str(r.get("Title") or "").strip(" /"),
                              "author": str(r.get("Author") or "").strip(" /."), "added": str(r.get("Added") or "")[:10]})
            return {"subject": sub.name.title(), "term": term, "since_days": since_days, "count": len(items), "items": items[:MAX_ITEMS], "available": True}
    # no mapped subject for this member, or no accession-date column in this SOUL version
    return {"subject": "", "term": "", "since_days": since_days, "count": 0, "items": [], "available": False}


def build(data: dict, lang: str = "en", today: date | None = None) -> dict:
    today = today or date.today()
    p, s = data["profile"], data["summary"]
    hi = str(lang or "en").lower().startswith("hi")
    name = _first_name(p.get("name", ""))

    # ---- visits (footfall) ---------------------------------------------------
    visits = [v for v in data.get("visits", []) if v.get("date")]
    today_s = today.isoformat()
    in_library_now = any(v["date"] == today_s for v in visits)
    previous = [v for v in visits if v["date"] < today_s]
    last_visit = previous[0]["date"] if previous else ""
    days_since = (today - date.fromisoformat(last_visit)).days if last_visit else None

    # ---- new arrivals for the member's subject -----------------------------------
    window = min(90, max(30, days_since or 30))
    try:
        arrivals = new_arrivals(p, data.get("subjects", []), window)
    except Exception:
        log.exception("new arrivals failed")
        arrivals = {"subject": "", "count": 0, "items": [], "since_days": window, "available": False}

    # ---- compose --------------------------------------------------------------
    lines: list[str] = []
    hour = datetime.now().hour
    if hi:
        sal = "सुप्रभात" if hour < 12 else "नमस्ते"
        lines.append(f"{sal} {name} जी, केंद्रीय पुस्तकालय में आपका स्वागत है।")
        if days_since is None:
            lines.append("यह आपका पहला दर्ज आगमन है।" if not in_library_now else "पुस्तकालय में आपका पहला दर्ज आगमन है, स्वागत है।")
        elif days_since == 1:
            lines.append("आप कल भी पुस्तकालय आए थे।")
        elif days_since <= 7:
            lines.append(f"आप {days_since} दिन बाद पुस्तकालय आए हैं।")
        else:
            lines.append(f"आप {days_since} दिन बाद पुस्तकालय आए हैं, आपका फिर से स्वागत है। आपका पिछला आगमन {_fmt(last_visit)} को था।")
        if s.get("overdue_now"):
            lines.append(f"आपकी {s['overdue_now']} पुस्तकें देय तिथि के बाद भी आपके पास हैं; अनुमानित विलंब शुल्क {int(s.get('est_overdue_fine') or 0):,} रुपये है। कृपया उन्हें परिचालन काउंटर पर लौटाएँ।")
        else:
            lines.append("आपकी कोई पुस्तक देर से नहीं है।")
        if s.get("dues_total"):
            lines.append(f"आपके खाते में {int(s['dues_total']):,} रुपये का बकाया दर्ज है।")
        if s.get("next_due"):
            lines.append(f"आपकी अगली पुस्तक {_fmt(s['next_due'])} तक लौटानी है।")
        left = p.get("valid_days_left")
        if left is not None and left < 0:
            lines.append("आपकी सदस्यता समाप्त हो चुकी है, कृपया नवीनीकरण कराएँ।")
        elif left is not None and left < 30:
            lines.append(f"आपकी सदस्यता {left} दिन में समाप्त हो रही है।")
        if arrivals["count"]:
            lines.append(f"आपके विषय {arrivals['subject']} में पिछले {arrivals['since_days']} दिनों में {arrivals['count']} नई पुस्तकें आई हैं, जैसे:")
            for it in arrivals["items"]:
                lines.append(f"{it['title']}" + (f", लेखक {it['author']}" if it["author"] else "") + "।")
        elif arrivals.get("available"):
            lines.append("आपके विषय में हाल में कोई नई पुस्तक दर्ज नहीं हुई है।")
        lines.append("पुस्तकालय में आपका समय सुखद हो।")
    else:
        sal = "Good morning" if hour < 12 else "Good afternoon" if hour < 17 else "Good evening"
        lines.append(f"{sal} {name}, welcome to the Central Library.")
        if days_since is None:
            lines.append("This is your first recorded visit — welcome.")
        elif days_since == 1:
            lines.append("You were here yesterday too.")
        elif days_since <= 7:
            lines.append(f"You are back after {days_since} days.")
        else:
            lines.append(f"Welcome back — it has been {days_since} days since your last visit on {_fmt(last_visit)}.")
        if s.get("overdue_now"):
            n = s["overdue_now"]
            lines.append(f"{n} book{'s are' if n > 1 else ' is'} overdue with an estimated fine of {int(s.get('est_overdue_fine') or 0):,} rupees. Please return {'them' if n > 1 else 'it'} at the circulation counter.")
        else:
            lines.append("You have no overdue books.")
        if s.get("dues_total"):
            lines.append(f"Dues of {int(s['dues_total']):,} rupees are recorded on your account.")
        if s.get("next_due"):
            lines.append(f"Your next book is due on {_fmt(s['next_due'])}.")
        left = p.get("valid_days_left")
        if left is not None and left < 0:
            lines.append("Your membership has expired; please renew it at the counter.")
        elif left is not None and left < 30:
            lines.append(f"Your membership expires in {left} days.")
        if arrivals["count"]:
            lines.append(f"{arrivals['count']} new book{'s' if arrivals['count'] > 1 else ''} in {arrivals['subject']} arrived in the last {arrivals['since_days']} days, for example:")
            for it in arrivals["items"]:
                lines.append(f"{it['title']}" + (f", by {it['author']}" if it["author"] else "") + ".")
        elif arrivals.get("available"):
            lines.append("No new books in your subject have been added recently.")
        lines.append("Enjoy your time in the library.")

    return {
        "name": name, "lang": "hi" if hi else "en", "in_library_now": in_library_now,
        "last_visit": last_visit, "days_since_last_visit": days_since,
        "overdue": s.get("overdue_now", 0), "est_fine": s.get("est_overdue_fine", 0), "dues": s.get("dues_total", 0),
        "next_due": s.get("next_due", ""), "arrivals": arrivals, "text": " ".join(lines), "lines": lines,
    }
