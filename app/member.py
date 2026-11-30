# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""
Logins.

* Member: library member ID/code + registered mobile number (full number or its
  last 4 digits), checked against dbo.m_member.mem_tmpphone. Registered e-mail
  is accepted too. A member may see only their own account.
* Staff: the STAFF_PASSWORD from .env. Staff see person-level analytics and reports.

Sessions are short-lived tokens kept in memory.
"""
from __future__ import annotations

import logging
import secrets
import time
from datetime import date, datetime

from . import config, db

log = logging.getLogger("member")

PROFILE_SQL = """
SELECT TOP 1 m.mem_cd, m.mem_id, m.mem_firstnm, m.mem_midnm, m.mem_lstnm, m.mem_email, m.mem_tmpphone, m.mem_effctupto,
       c.ctgry_desc, fd.Fclty_dept_dscr AS program_name, f.Fclty_dept_dscr AS faculty_dept
FROM dbo.m_member m
LEFT JOIN dbo.m_ctgry c ON m.mem_ctgry = c.ctgry_cd
LEFT JOIN dbo.m_fcltydept f ON m.mem_inst = f.Fclty_dept_cd
LEFT JOIN dbo.m_fcltydept fd ON m.mem_dept = fd.Fclty_dept_cd
WHERE LTRIM(RTRIM(m.mem_cd)) = ? OR LTRIM(RTRIM(m.mem_id)) = ?
"""


def _d(v):
    if isinstance(v, datetime):
        return v.date()
    return v if isinstance(v, date) else None


class MemberService:
    def __init__(self):
        self._sessions: dict[str, dict] = {}

    # -- sessions -----------------------------------------------------------
    def _new(self, profile: dict) -> str:
        tok = secrets.token_urlsafe(24)
        self._sessions[tok] = {"p": profile, "exp": time.time() + config.SESSION_MINUTES * 60}
        return tok

    def session(self, token: str | None) -> dict | None:
        if not token:
            return None
        s = self._sessions.get(token)
        if not s or s["exp"] < time.time():
            self._sessions.pop(token, None)
            return None
        s["exp"] = time.time() + config.SESSION_MINUTES * 60
        return s["p"]

    def logout(self, token: str | None):
        self._sessions.pop(token or "", None)

    # -- member login ---------------------------------------------------------
    def verify_member(self, member_code: str, secret: str) -> tuple[str | None, str]:
        if not db.healthy():
            return None, "db_down"
        member_code = (member_code or "").strip()
        secret = (secret or "").strip().lower()
        if not member_code or not secret:
            return None, "missing"
        rows = db.query(PROFILE_SQL, [member_code, member_code], 1)
        if not rows:
            return None, "not_found"
        r = rows[0]
        from .dashboard import phones
        nums = phones(r.get("mem_tmpphone"))            # a member may have 2+ numbers: "8415802396,9336277237"
        email = str(r.get("mem_email") or "").strip().lower()
        digits = "".join(ch for ch in secret if ch.isdigit())
        ok = False
        if digits and len(digits) >= 4 and nums:
            ok = any((n.endswith(digits[-10:]) if len(digits) >= 10 else n.endswith(digits[-4:])) for n in nums)
        if not ok and "@" in secret and email:
            ok = email == secret
        if not ok:
            log.info("member login mismatch for %s", member_code)
            return None, "mismatch"
        name = " ".join(x for x in [r.get("mem_firstnm"), r.get("mem_midnm"), r.get("mem_lstnm")] if x).strip()
        profile = {"role": "member", "mem_cd": str(r.get("mem_cd") or "").strip(), "mem_id": str(r.get("mem_id") or "").strip(), "name": name,
                   "category": r.get("ctgry_desc") or "", "department": r.get("program_name") or r.get("faculty_dept") or "",
                   "valid_upto": str(_d(r.get("mem_effctupto")) or "")}
        log.info("member login ok: %s", profile["mem_cd"])
        return self._new(profile), "ok"

    # -- staff login ----------------------------------------------------------
    def verify_staff(self, password: str) -> tuple[str | None, str]:
        if not config.STAFF_PASSWORD:
            return None, "staff_disabled"
        if not secrets.compare_digest((password or "").strip(), config.STAFF_PASSWORD):
            return None, "mismatch"
        return self._new({"role": "staff", "name": "Library Staff", "mem_cd": None}), "ok"
