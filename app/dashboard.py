# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""
"My Library" member dashboard: everything about one member at a glance.

The SQL is taken from the library's working Library_WEBOPAC/app.py (member page)
and extended with summary figures and reading insights. Read-only.
"""
from __future__ import annotations

import base64
import logging
import re
from datetime import date, datetime, timedelta

from . import db

log = logging.getLogger("dashboard")

PROFILE_SQL = """
SELECT TOP 1 m.mem_cd, m.mem_id, m.mem_firstnm, m.mem_midnm, m.mem_lstnm, m.mem_email, m.mem_tmpphone,
       m.mem_year, m.mem_effctupto, mp.member_photo,
       c.ctgry_desc AS course_type, f.Fclty_dept_dscr AS department, fd.Fclty_dept_dscr AS program, b.Branch_name AS branch
FROM dbo.m_member m
LEFT JOIN dbo.mem_photo mp ON m.mem_cd = mp.mem_cd
LEFT JOIN dbo.m_ctgry c ON m.mem_ctgry = c.ctgry_cd
LEFT JOIN dbo.m_fcltydept f ON m.mem_inst = f.Fclty_dept_cd
LEFT JOIN dbo.m_fcltydept fd ON m.mem_dept = fd.Fclty_dept_cd
LEFT JOIN dbo.m_branchmaster b ON m.mem_degree = b.branch_cd
WHERE m.mem_cd = ?
"""

CURRENT_SQL = """
WITH latest_issue AS (
  SELECT acc_no, MAX(iss_dt) AS last_iss_dt FROM t_issue WHERE mem_cd = ? GROUP BY acc_no
),
last_recv AS (
  SELECT accn_no, MAX(recv_dt) AS last_recv_dt FROM t_receive WHERE mem_cd = ? AND recv_dt IS NOT NULL GROUP BY accn_no
)
SELECT li.acc_no,
       COALESCE((SELECT TOP 1 v.FValue FROM VCmpltIssueDetails v WHERE v.acc_no = li.acc_no ORDER BY v.iss_dt DESC), '') AS title,
       li.last_iss_dt AS iss_dt,
       (SELECT TOP 1 v.due_dt FROM VCmpltIssueDetails v WHERE v.acc_no = li.acc_no ORDER BY v.iss_dt DESC) AS due_dt
FROM latest_issue li
LEFT JOIN last_recv lr ON lr.accn_no = li.acc_no
WHERE lr.last_recv_dt IS NULL OR lr.last_recv_dt < li.last_iss_dt
ORDER BY li.last_iss_dt DESC
"""

HISTORY_SQL = """
SELECT DISTINCT v.acc_no, v.FValue AS title, v.iss_dt, v.due_dt,
       COALESCE(tr.recv_dt, tmf.ret_dt) AS ret_dt,
       ISNULL(tmf.fine_amt, 0) AS fine_amt, tmf.slip_no AS fine_slip_no
FROM VCmpltIssueDetails v
LEFT JOIN (SELECT accn_no, MAX(recv_dt) AS recv_dt FROM t_receive WHERE mem_cd = ? GROUP BY accn_no) tr ON tr.accn_no = v.acc_no
LEFT JOIN (SELECT accn_no, MAX(ret_dt) AS ret_dt, SUM(ISNULL(fine_amt,0)) AS fine_amt, MAX(slip_no) AS slip_no
           FROM t_memfine WHERE mem_cd = ? GROUP BY accn_no) tmf ON tmf.accn_no = v.acc_no
WHERE v.mem_cd = ?
ORDER BY v.iss_dt DESC
"""

DUES_SQL = "SELECT slip_no, slip_dt, ISNULL(due_amt,0) AS due_amt FROM t_memdue WHERE mem_cd = ? ORDER BY slip_dt DESC"
FINES_TOTAL_SQL = "SELECT ISNULL(SUM(ISNULL(fine_amt,0)),0) FROM t_memfine WHERE mem_cd = ?"

VISITS_SQL = """
SELECT TOP 500 visit, CAST(DateTime AS date) AS vdate,
       MIN(CASE WHEN Status = 'IN' THEN DateTime END) AS in_time,
       MAX(CASE WHEN Status = 'OUT' THEN DateTime END) AS out_time
FROM visitorLog WHERE mem_cd = ?
GROUP BY visit, CAST(DateTime AS date)
ORDER BY MIN(DateTime) DESC
"""
# NOTE: visitorLog.visit is NOT unique - the number repeats on different days,
# so a visit is (visit, date). Grouping by visit alone paired an IN of one day
# with an OUT of another day (seen as "3504h 5m").

SUBJECTS_SQL = """
SELECT TOP 8 s.FValue AS subject, COUNT(*) AS n
FROM VCmpltIssueDetails v
JOIN dbo.VAccnTitle t ON t.p852 = v.acc_no
JOIN dbo.Biblidetails s ON s.RecID = t.RecID AND s.Tag = 650 AND s.SbFld = 'a'
WHERE v.mem_cd = ?
GROUP BY s.FValue ORDER BY n DESC
"""

SEARCH_SQL = """
SELECT TOP 60 m.mem_cd, m.mem_id, m.mem_firstnm, m.mem_midnm, m.mem_lstnm,
       fd.Fclty_dept_dscr AS program, b.Branch_name AS branch, c.ctgry_desc AS course_type
FROM dbo.m_member m
LEFT JOIN dbo.m_fcltydept fd ON m.mem_dept = fd.Fclty_dept_cd
LEFT JOIN dbo.m_branchmaster b ON m.mem_degree = b.branch_cd
LEFT JOIN dbo.m_ctgry c ON m.mem_ctgry = c.ctgry_cd
WHERE m.mem_cd = ? OR m.mem_id = ?
   OR (ISNULL(m.mem_firstnm,'') + ' ' + ISNULL(m.mem_midnm,'') + ' ' + ISNULL(m.mem_lstnm,'')) LIKE ?
   OR (ISNULL(m.mem_firstnm,'') + ' ' + ISNULL(m.mem_lstnm,'')) LIKE ?
ORDER BY m.mem_firstnm, m.mem_lstnm
"""


# ---------------------------------------------------------------------------
def _dt(v) -> datetime | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day)
    try:
        return datetime.fromisoformat(str(v).split(".")[0])
    except Exception:
        return None


def _d(v) -> date | None:
    x = _dt(v)
    return x.date() if x else None


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _clean_title(t) -> str:
    return re.sub(r"\s+", " ", _s(t)).rstrip(" /:;,.")


def phones(raw) -> list[str]:
    """'8415802396,9336277237' -> ['8415802396', '9336277237'] (digits only, last 10)."""
    out = []
    for part in re.split(r"[,;/|\s]+", _s(raw)):
        d = re.sub(r"\D", "", part)
        if len(d) >= 10:
            out.append(d[-10:])
        elif len(d) >= 6:
            out.append(d)
    return out


def mask_phone(p: str) -> str:
    return ("•" * max(0, len(p) - 4)) + p[-4:] if p else ""


def mask_email(e: str) -> str:
    e = _s(e)
    if "@" not in e:
        return e
    user, dom = e.split("@", 1)
    return (user[:2] + "•" * max(1, len(user) - 2)) + "@" + dom


def category_kind(course_type: str) -> str:
    c = (course_type or "").lower()
    if any(k in c for k in ("faculty", "teacher", "professor", "lecturer")):
        return "faculty"
    if "officer" in c:
        return "officer"
    if any(k in c for k in ("staff", "employee", "non teaching", "non-teaching")):
        return "staff"
    return "student"


def overdue_fine(due: date | None, kind: str, today: date | None = None) -> tuple[int, float]:
    """Days overdue and estimated fine as per the library rules page:
    students Rs 1/day (first 30 days), Rs 2/day (next 30), Rs 5/day (after 60); others Rs 1/day."""
    today = today or date.today()
    if not due or due >= today:
        return 0, 0.0
    days = (today - due).days
    if kind == "student":
        p1 = min(days, 30); p2 = min(max(days - 30, 0), 30); p3 = max(days - 60, 0)
        return days, float(p1 * 1 + p2 * 2 + p3 * 5)
    return days, float(days)


# ---------------------------------------------------------------------------
def search_members(q: str) -> list[dict]:
    q = (q or "").strip()
    if len(q) < 2:
        return []
    rows = db.query(SEARCH_SQL, [q, q, f"%{q}%", f"%{q}%"], 60)
    out = []
    for r in rows:
        name = " ".join(x for x in [_s(r.get("mem_firstnm")), _s(r.get("mem_midnm")), _s(r.get("mem_lstnm"))] if x)
        out.append({"mem_cd": _s(r.get("mem_cd")), "mem_id": _s(r.get("mem_id")), "name": name,
                    "program": _s(r.get("program")), "branch": _s(r.get("branch")), "category": _s(r.get("course_type"))})
    return out


def build(mem_cd: str, staff: bool = False, today: date | None = None) -> dict | None:
    today = today or date.today()
    prof = db.query(PROFILE_SQL, [mem_cd], 1)
    if not prof:
        return None
    p = prof[0]
    kind = category_kind(_s(p.get("course_type")))
    photo = None
    raw = p.get("member_photo")
    if raw:
        try:
            raw = raw.tobytes() if isinstance(raw, memoryview) else raw
            if isinstance(raw, (bytes, bytearray)) and len(raw) > 100:
                mime = "image/png" if raw[:4] == b"\x89PNG" else "image/jpeg"
                photo = f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")
        except Exception:
            log.exception("photo encode failed for %s", mem_cd)
    ph = phones(p.get("mem_tmpphone"))
    expiry = _d(p.get("mem_effctupto"))
    profile = {
        "mem_cd": _s(p.get("mem_cd")), "mem_id": _s(p.get("mem_id")),
        "name": " ".join(x for x in [_s(p.get("mem_firstnm")), _s(p.get("mem_midnm")), _s(p.get("mem_lstnm"))] if x),
        "email": _s(p.get("mem_email")) if staff else mask_email(p.get("mem_email")),
        "mobile": ", ".join(ph) if staff else ", ".join(mask_phone(x) for x in ph),
        "registered": str(_d(p.get("mem_year")) or ""), "valid_upto": str(expiry or ""),
        "valid_days_left": (expiry - today).days if expiry else None,
        "course_type": _s(p.get("course_type")), "department": _s(p.get("department")),
        "program": _s(p.get("program")), "branch": _s(p.get("branch")), "category_kind": kind, "photo": photo,
    }

    # ---- currently issued -------------------------------------------------
    current = []
    for r in db.query(CURRENT_SQL, [mem_cd, mem_cd], 200):
        due = _d(r.get("due_dt")); iss = _d(r.get("iss_dt"))
        days, fine = overdue_fine(due, kind, today)
        current.append({"accno": _s(r.get("acc_no")), "title": _clean_title(r.get("title")),
                        "issued": str(iss or ""), "due": str(due or ""),
                        "days_left": (due - today).days if due and due >= today else None,
                        "overdue_days": days, "est_fine": fine})
    current.sort(key=lambda b: (b["overdue_days"] == 0, b["due"] or "9999"))

    # ---- history, fines, dues ------------------------------------------------
    history = []
    for r in db.query(HISTORY_SQL, [mem_cd, mem_cd, mem_cd], 2000):
        history.append({"accno": _s(r.get("acc_no")), "title": _clean_title(r.get("title")),
                        "issued": str(_d(r.get("iss_dt")) or ""), "due": str(_d(r.get("due_dt")) or ""),
                        "returned": str(_d(r.get("ret_dt")) or ""), "fine": float(r.get("fine_amt") or 0),
                        "slip": _s(r.get("fine_slip_no"))})
    fined = [h for h in history if h["fine"] > 0]
    dues = [{"slip": _s(r.get("slip_no")), "date": str(_d(r.get("slip_dt")) or ""), "amount": float(r.get("due_amt") or 0)}
            for r in db.query(DUES_SQL, [mem_cd], 200)]
    fines_paid = float(db.scalar(FINES_TOTAL_SQL, [mem_cd]) or 0)

    # ---- visits ----------------------------------------------------------------
    visits = []
    for r in db.query(VISITS_SQL, [mem_cd], 500):
        tin, tout = _dt(r.get("in_time")), _dt(r.get("out_time"))
        mins = int((tout - tin).total_seconds() // 60) if tin and tout and tout > tin else None
        if mins is not None and mins > 14 * 60:      # library is open max 14 h a day; anything longer is a missed OUT scan
            mins, tout = None, None
        visits.append({"id": _s(r.get("visit")), "date": str(_d(r.get("vdate")) or ""),
                       "in": tin.strftime("%H:%M") if tin else "", "out": tout.strftime("%H:%M") if tout else "",
                       "minutes": mins})
    month_start = today.replace(day=1).isoformat()
    durations = [v["minutes"] for v in visits if v["minutes"] is not None]

    # ---- insights -------------------------------------------------------------------
    per_year: dict[str, int] = {}
    for h in history:
        y = h["issued"][:4]
        if y:
            per_year[y] = per_year.get(y, 0) + 1
    try:
        subjects = [{"subject": _clean_title(r.get("subject")), "count": int(r.get("n") or 0)} for r in db.query(SUBJECTS_SQL, [mem_cd], 8)]
    except Exception:
        log.exception("subjects failed for %s", mem_cd); subjects = []
    returned = [h for h in history if h["returned"] and h["due"]]
    on_time = sum(1 for h in returned if h["returned"] <= h["due"])

    next_due = min((b["due"] for b in current if b["due"] and b["overdue_days"] == 0), default="")
    summary = {
        "issued_now": len(current),
        "overdue_now": sum(1 for b in current if b["overdue_days"] > 0),
        "est_overdue_fine": sum(b["est_fine"] for b in current),
        "next_due": next_due,
        "dues_total": sum(d["amount"] for d in dues),
        "fines_paid": fines_paid,
        "total_borrowed": len(history),
        "visits_total": len(visits),
        "visits_this_month": sum(1 for v in visits if v["date"] >= month_start),
        "visits_today": sum(1 for v in visits if v["date"] == today.isoformat()),
        "last_visit": visits[0]["date"] if visits else "",
        "avg_visit_minutes": round(sum(durations) / len(durations)) if durations else None,
        "on_time_rate": round(100 * on_time / len(returned)) if returned else None,
    }
    return {"profile": profile, "summary": summary, "current": current, "fined": fined, "dues": dues,
            "history": history, "visits": visits, "per_year": dict(sorted(per_year.items())), "subjects": subjects,
            "as_of": datetime.now().strftime("%d-%m-%Y %H:%M"), "staff_view": staff,
            "fine_rule": "Students: Rs 1/day (days 1-30), Rs 2/day (31-60), Rs 5/day (after 60). Faculty, officers, staff: Rs 1/day."}
