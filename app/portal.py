# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""Status for the single front page (/portal): SOUL collection counts, footfall today, Nitya Soochna run status."""
from __future__ import annotations

import json
import logging
import time
import urllib.request
from datetime import date

from . import config, db
from .analytics import ACTIVE_SQL

log = logging.getLogger("libbot.portal")
_cache: dict = {"t": 0.0, "v": None}
TTL = 60


def _soul() -> dict:
    out = {"connected": db.healthy(), "titles": None, "copies_available": None, "inside_now": None, "footfall_today": None}
    if not out["connected"]:
        return out
    try:
        r = db.query(f"SELECT COUNT(DISTINCT RecID) AS Titles, COUNT(*) AS Copies FROM dbo.Location h WHERE {ACTIVE_SQL.format(c='h.Status')}")
        if r:
            out["titles"], out["copies_available"] = int(r[0].get("Titles") or 0), int(r[0].get("Copies") or 0)
    except Exception as e:
        log.warning("collection count failed: %s", e)
    try:
        rows = db.query("""SELECT COUNT(DISTINCT mem_cd) AS Visitors,
              SUM(CASE WHEN last_status = 'IN' THEN 1 ELSE 0 END) AS Inside
            FROM (SELECT l.mem_cd, (SELECT TOP 1 x.Status FROM dbo.visitorLog x WHERE x.mem_cd = l.mem_cd AND CONVERT(date, x.DateTime) = CONVERT(date, GETDATE()) ORDER BY x.DateTime DESC) AS last_status
                  FROM dbo.visitorLog l WHERE CONVERT(date, l.DateTime) = CONVERT(date, GETDATE()) AND l.Status = 'IN' GROUP BY l.mem_cd) v""")
        if rows:
            out["footfall_today"] = int(rows[0].get("Visitors") or 0)
            out["inside_now"] = int(rows[0].get("Inside") or 0)
    except Exception as e:
        log.warning("footfall failed: %s", e)
    return out


def _nitya() -> dict:
    out = {"url": config.NITYA_URL, "reachable": False, "today": date.today().isoformat(), "ready": False, "running": False,
           "papers": None, "clippings": None, "pdf": None, "schedule_time": None}
    try:
        with urllib.request.urlopen(config.NITYA_URL + "/api/scheduler/status", timeout=4) as r:
            st = json.loads(r.read().decode("utf-8"))
        out["reachable"] = True
        out["running"] = bool(st.get("running"))
        out["schedule_time"] = st.get("schedule_time")
        today = st.get("today") or {}
        if today:
            out["ready"] = (today.get("status") or "").lower() in ("ok", "success", "done", "completed", "complete")
            out["clippings"] = today.get("total_articles") or today.get("articles") or today.get("clippings")
            out["papers"] = today.get("papers_ok") or today.get("papers")
        with urllib.request.urlopen(config.NITYA_URL + "/api/reports/history?limit=1", timeout=4) as r:
            hist = json.loads(r.read().decode("utf-8"))
        if hist:
            h = hist[0]
            if h.get("report_date") == out["today"]:
                out["ready"] = True
                out["clippings"] = out["clippings"] or h.get("total_articles")
                out["pdf"] = "/api/portal/nitya-pdf?date=" + h["report_date"]   # served through this (https) app: Chrome blocks http downloads from an https page
            out["last_report"] = h.get("report_date")
    except Exception as e:
        log.info("nitya status unavailable: %s", e)
    return out


def status() -> dict:
    now = time.time()
    if _cache["v"] and now - _cache["t"] < TTL:
        return _cache["v"]
    v = {"soul": _soul(), "nitya": _nitya(), "generated": now}
    _cache.update(t=now, v=v)
    return v


def fetch_pdf(date_ymd: str) -> tuple[bytes, str] | None:
    """Download the day's Nitya Soochna PDF from the Nitya server (plain http on the LAN) so it can be served over https."""
    import re
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_ymd or ""):
        return None
    try:
        with urllib.request.urlopen(config.NITYA_URL + "/api/reports/download?date=" + date_ymd, timeout=30) as r:
            if r.status != 200:
                return None
            cd = r.headers.get("Content-Disposition") or ""
            m = re.search(r'filename="?([^";]+)"?', cd)
            return r.read(), (m.group(1) if m else f"Nitya_Soochna_{date_ymd}.pdf")
    except Exception as e:
        log.warning("nitya pdf fetch failed: %s", e)
        return None
