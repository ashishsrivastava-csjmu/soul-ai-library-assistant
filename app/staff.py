# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""
Staff accounts and the admin page's member tools (v3.4).

Staff accounts live in data/staff.json on the server (not in SOUL). The admin creates them with
name, e-mail, mobile and role; a staff member logs in by typing their e-mail or mobile and entering
the one-time code sent to their e-mail (same flow as members: nothing to forget).

Roles
  admin        everything below + manage staff accounts + edit member contact details
  reports      all statistics / reports / member lookup (read-only)
  circulation  member lookup, overdue, no-dues, dummy-DOB / no-e-mail lists (read-only)

Member edits are limited to e-mail, mobile and date of birth (db.update_member_contact), validated,
and written before/after to logs/member_edits.log.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
import threading
import time
from datetime import date, datetime

from . import config, db
from .auth import audit, limiter, mailer, mask_email, on_campus, parse_dob, phones

log = logging.getLogger("staff")
edits_log = logging.getLogger("member_edits")
if not edits_log.handlers:
    _h = logging.FileHandler(config.LOG_DIR / "member_edits.log", encoding="utf-8")
    _h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    edits_log.addHandler(_h); edits_log.propagate = False

STAFF_FILE = config.BASE_DIR / "data" / "staff.json"
ROLES = ("admin", "reports", "circulation")
ROLE_LABEL = {"admin": "Admin (Librarian)", "reports": "Reports & statistics", "circulation": "Circulation counter"}


class StaffStore:
    def __init__(self, path=STAFF_FILE):
        self.path = path
        self.lock = threading.Lock()
        self._load()

    def _load(self):
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {"staff": []}
        except Exception:
            log.exception("staff.json unreadable; starting empty"); self.data = {"staff": []}

    def _save(self):
        self.path.parent.mkdir(exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    # -- queries -------------------------------------------------------------
    def all(self) -> list[dict]:
        return [self._public(s) for s in self.data["staff"]]

    def _public(self, s: dict) -> dict:
        return {k: s.get(k) for k in ("id", "name", "email", "mobile", "role", "active", "created", "created_by", "last_login", "member_code")}

    def get(self, sid: str) -> dict | None:
        return next((s for s in self.data["staff"] if s["id"] == sid), None)

    def find(self, ident: str) -> dict | None:
        """By e-mail or mobile (active accounts only)."""
        ident = (ident or "").strip().lower()
        if not ident:
            return None
        digits = re.sub(r"\D", "", ident)[-10:] if re.fullmatch(r"\+?[\d\s-]{8,15}", ident) else None
        for s in self.data["staff"]:
            if not s.get("active", True):
                continue
            if "@" in ident and s["email"].lower() == ident:
                return s
            if digits and digits in phones(s.get("mobile", "")):
                return s
        return None

    @property
    def has_admin(self) -> bool:
        return any(s["role"] == "admin" and s.get("active", True) for s in self.data["staff"])

    # -- changes ---------------------------------------------------------------
    def add(self, name: str, email: str, mobile: str, role: str, by: str, member_code: str = "") -> tuple[dict | None, str]:
        name, email = (name or "").strip(), (email or "").strip().lower()
        if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", email):
            return None, "Name and a valid e-mail are required."
        if role not in ROLES:
            return None, "Unknown role."
        mob = phones(mobile)
        if mobile and not mob:
            return None, "Mobile number must have 10 digits."
        with self.lock:
            if any(s["email"].lower() == email for s in self.data["staff"]):
                return None, "A staff account with this e-mail already exists."
            s = {"id": secrets.token_hex(6), "name": name, "email": email, "mobile": ", ".join(mob), "role": role, "active": True,
                 "created": datetime.now().strftime("%Y-%m-%d %H:%M"), "created_by": by, "last_login": None, "member_code": (member_code or "").strip()}
            self.data["staff"].append(s); self._save()
        audit.info("staff-add by=%s id=%s email=%s role=%s", by, s["id"], mask_email(email), role)
        return self._public(s), "ok"

    def update(self, sid: str, fields: dict, by: str) -> tuple[dict | None, str]:
        with self.lock:
            s = self.get(sid)
            if not s:
                return None, "Not found."
            if "role" in fields and fields["role"] not in ROLES:
                return None, "Unknown role."
            if "email" in fields:
                e = str(fields["email"]).strip().lower()
                if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", e):
                    return None, "Invalid e-mail."
                if any(x["email"].lower() == e and x["id"] != sid for x in self.data["staff"]):
                    return None, "Another account already uses this e-mail."
                fields["email"] = e
            if "mobile" in fields:
                mob = phones(fields["mobile"])
                if fields["mobile"] and not mob:
                    return None, "Mobile number must have 10 digits."
                fields["mobile"] = ", ".join(mob)
            if fields.get("active") is False and s["role"] == "admin" and sum(1 for x in self.data["staff"] if x["role"] == "admin" and x.get("active", True)) <= 1:
                return None, "You cannot disable the only admin account."
            if fields.get("role") and fields["role"] != "admin" and s["role"] == "admin" and sum(1 for x in self.data["staff"] if x["role"] == "admin" and x.get("active", True)) <= 1:
                return None, "You cannot change the role of the only admin account."
            for k in ("name", "email", "mobile", "role", "active", "member_code"):
                if k in fields:
                    s[k] = fields[k]
            self._save()
        audit.info("staff-update by=%s id=%s fields=%s", by, sid, ",".join(fields))
        return self._public(s), "ok"

    def touch_login(self, sid: str):
        with self.lock:
            s = self.get(sid)
            if s:
                s["last_login"] = datetime.now().strftime("%Y-%m-%d %H:%M"); self._save()


store = StaffStore()


# ---------------------------------------------------------------------------
# Staff login: e-mail / mobile -> code to e-mail. Campus-only by default (STAFF_LOGIN_LAN_ONLY).
# ---------------------------------------------------------------------------
class StaffLogin:
    def __init__(self, sessions):
        self.sessions = sessions
        self.pending: dict[str, dict] = {}
        self.lock = threading.Lock()

    def start(self, ident: str, ip: str) -> dict:
        if config.STAFF_LOGIN_LAN_ONLY and not on_campus(ip):
            audit.info("staff-start-offcampus ip=%s", ip)
            return {"ok": False, "error": "Staff login is allowed only from the campus network."}
        if not limiter.ip_ok("staff:" + ip, 20):
            return {"ok": False, "error": "Too many attempts from this computer. Please wait 10 minutes."}
        s = store.find(ident)
        if not s:
            audit.info("staff-start-unknown ip=%s ident=%s", ip, mask_email(ident) if "@" in (ident or "") else "***")
            return {"ok": False, "error": "No active staff account with that e-mail / mobile. Ask the Librarian to create one."}
        wait = limiter.may_send("staff-otp:" + s["id"])
        if wait:
            return {"ok": False, "error": f"A code was sent a moment ago. Check your e-mail, or try again in {wait} seconds."}
        code = f"{secrets.randbelow(10 ** config.OTP_LENGTH):0{config.OTP_LENGTH}d}"
        cid = secrets.token_urlsafe(18)
        import hashlib
        with self.lock:
            self.pending[cid] = {"sid": s["id"], "hash": hashlib.sha256((cid + code).encode()).hexdigest(),
                                 "exp": time.time() + config.OTP_MINUTES * 60, "ip": ip}
        sent = mailer.send_code(s["email"], s["name"], code, config.OTP_MINUTES)
        audit.info("staff-otp-sent ip=%s id=%s ok=%s", ip, s["id"], sent or not mailer.configured)
        if not sent and mailer.configured:
            return {"ok": False, "error": "The code could not be e-mailed right now. Please try again shortly."}
        return {"ok": True, "challenge": cid, "sent_to": mask_email(s["email"]), "minutes": config.OTP_MINUTES,
                "note": None if mailer.configured else "E-mail is not configured on this server (SMTP_USER/SMTP_PASS)."}

    def verify(self, cid: str, code: str, ip: str) -> dict:
        import hashlib, hmac
        with self.lock:
            for k in [k for k, v in self.pending.items() if v["exp"] < time.time()]:
                self.pending.pop(k, None)
            ch = self.pending.get(cid or "")
        if not ch:
            return {"ok": False, "error": "This login attempt has expired. Please start again."}
        key = "staff-fail:" + ch["sid"]
        wait = limiter.locked_for(key)
        if wait:
            return {"ok": False, "error": f"Too many wrong attempts. Please try again in {wait // 60 + 1} minutes."}
        if not hmac.compare_digest(ch["hash"], hashlib.sha256((cid + re.sub(r"\D", "", code or "")).encode()).hexdigest()):
            left = limiter.fail(key); audit.info("staff-otp-wrong ip=%s id=%s left=%d", ip, ch["sid"], left)
            return {"ok": False, "error": f"Wrong code. {left} attempt{'s' if left != 1 else ''} left." if left else f"Too many wrong attempts. Locked for {config.LOGIN_LOCK_MINUTES} minutes."}
        with self.lock:
            self.pending.pop(cid, None)
        s = store.get(ch["sid"])
        if not s or not s.get("active", True):
            return {"ok": False, "error": "This staff account is disabled."}
        limiter.clear(key); store.touch_login(s["id"])
        profile = {"role": "staff", "staff_role": s["role"], "staff_id": s["id"], "name": s["name"], "email": s["email"],
                   "mem_cd": s.get("member_code") or None, "campus": on_campus(ip)}
        token = self.sessions._new(profile)
        audit.info("staff-login-ok ip=%s id=%s role=%s", ip, s["id"], s["role"])
        return {"ok": True, "token": token, "profile": profile}

    # -- first admin: created once with the STAFF_PASSWORD from .env, then that password is no longer needed
    def bootstrap(self, password: str, name: str, email: str, mobile: str, ip: str) -> dict:
        if store.has_admin:
            return {"ok": False, "error": "An admin account already exists. Log in with it and add staff from the Admin page."}
        if not config.STAFF_PASSWORD or not secrets.compare_digest((password or "").strip(), config.STAFF_PASSWORD):
            audit.info("bootstrap-wrong ip=%s", ip)
            return {"ok": False, "error": "Wrong setup password (STAFF_PASSWORD in .env)."}
        if not on_campus(ip):
            return {"ok": False, "error": "First-time setup must be done from the campus network."}
        s, msg = store.add(name, email, mobile, "admin", by="setup")
        if not s:
            return {"ok": False, "error": msg}
        audit.info("bootstrap-admin-created ip=%s id=%s", ip, s["id"])
        return {"ok": True, "staff": s}


def can(profile: dict | None, action: str) -> bool:
    """Permission check used by the API. action: reports | lookup | edit_member | manage_staff."""
    if not profile or profile.get("role") != "staff":
        return False
    r = profile.get("staff_role") or ("admin" if profile.get("legacy") else "reports")
    if action == "manage_staff" or action == "edit_member":
        return r == "admin"
    if action == "reports":
        return r in ("admin", "reports")
    if action == "lookup":
        return r in ("admin", "reports", "circulation")
    return False


# ---------------------------------------------------------------------------
# Admin page: member search / view / edit
# ---------------------------------------------------------------------------
SEARCH_SQL = """
SELECT TOP 100 LTRIM(RTRIM(m.mem_cd)) AS mem_cd, LTRIM(RTRIM(m.mem_id)) AS mem_id,
       LTRIM(ISNULL(m.mem_firstnm,'') + ' ' + ISNULL(m.mem_midnm,'') + ' ' + ISNULL(m.mem_lstnm,'')) AS name,
       m.mem_email, m.mem_tmpphone, m.mem_prmntphone, m.date_of_birth, m.mem_year, m.mem_entry_dt, m.mem_effctupto, m.mem_gender,
       c.ctgry_desc AS category, fd.Fclty_dept_dscr AS program, f.Fclty_dept_dscr AS department, b.Branch_name AS branch
FROM dbo.m_member m
LEFT JOIN dbo.m_ctgry c ON m.mem_ctgry = c.ctgry_cd
LEFT JOIN dbo.m_fcltydept fd ON m.mem_dept = fd.Fclty_dept_cd
LEFT JOIN dbo.m_fcltydept f ON m.mem_inst = f.Fclty_dept_cd
LEFT JOIN dbo.m_branchmaster b ON m.mem_degree = b.branch_cd
WHERE {where}
ORDER BY CASE WHEN m.mem_effctupto >= GETDATE() THEN 0 ELSE 1 END, m.mem_firstnm, m.mem_lstnm
"""


def _d(v):
    if isinstance(v, datetime):
        return v.date()
    return v if isinstance(v, date) else None


def _row(r: dict, dummy: set) -> dict:
    dob, reg, exp = _d(r.get("date_of_birth")), _d(r.get("mem_year")) or _d(r.get("mem_entry_dt")), _d(r.get("mem_effctupto"))
    problems = []
    if not dob: problems.append("DOB missing")
    elif dob in dummy: problems.append("DOB is a dummy value")
    elif reg and dob >= reg: problems.append("DOB after registration")
    elif dob.year < 1930: problems.append("DOB impossible")
    if "@" not in str(r.get("mem_email") or ""): problems.append("no e-mail")
    if not phones(r.get("mem_tmpphone")): problems.append("no mobile")
    return {"mem_cd": r.get("mem_cd"), "mem_id": r.get("mem_id"), "name": re.sub(r"\s+", " ", str(r.get("name") or "")).strip(),
            "email": str(r.get("mem_email") or "").strip(), "mobile": str(r.get("mem_tmpphone") or "").strip(),
            "phone2": str(r.get("mem_prmntphone") or "").strip(), "dob": str(dob or ""), "registered": str(reg or ""),
            "valid_upto": str(exp or ""), "active": bool(exp and exp >= date.today()), "gender": r.get("mem_gender") or "",
            "category": r.get("category") or "", "program": r.get("program") or "", "department": r.get("department") or "",
            "branch": r.get("branch") or "", "problems": problems}


def search_members(q: str, field: str, status: str, dummy: set) -> list[dict]:
    q = (q or "").strip()
    if len(q) < 2:
        return []
    like = f"%{q}%"
    if field == "email":
        where, params = "m.mem_email LIKE ?", [like]
    elif field == "mobile":
        d = re.sub(r"\D", "", q); where, params = "(m.mem_tmpphone LIKE ? OR m.mem_prmntphone LIKE ?)", [f"%{d}%", f"%{d}%"]
    elif field == "id":
        where, params = "(LTRIM(RTRIM(m.mem_cd)) = ? OR LTRIM(RTRIM(m.mem_id)) = ? OR m.mem_id LIKE ?)", [q, q, like]
    elif field == "department":
        where, params = "(fd.Fclty_dept_dscr LIKE ? OR f.Fclty_dept_dscr LIKE ?)", [like, like]
    else:  # any / name
        d = re.sub(r"\D", "", q)
        where = "((ISNULL(m.mem_firstnm,'') + ' ' + ISNULL(m.mem_midnm,'') + ' ' + ISNULL(m.mem_lstnm,'')) LIKE ? OR (ISNULL(m.mem_firstnm,'') + ' ' + ISNULL(m.mem_lstnm,'')) LIKE ? OR m.mem_email LIKE ? OR LTRIM(RTRIM(m.mem_cd)) = ? OR LTRIM(RTRIM(m.mem_id)) = ?"
        params = [like, like, like, q, q]
        if len(d) >= 6:
            where += " OR m.mem_tmpphone LIKE ?"; params.append(f"%{d}%")
        where += ")"
    if status == "active":
        where += " AND m.mem_effctupto >= GETDATE()"
    elif status == "expired":
        where += " AND m.mem_effctupto < GETDATE()"
    rows = db.query(SEARCH_SQL.format(where=where), params, 100)
    return [_row(r, dummy) for r in rows]


def get_member(mem_cd: str, dummy: set) -> dict | None:
    rows = db.query(SEARCH_SQL.format(where="LTRIM(RTRIM(m.mem_cd)) = ?"), [mem_cd.strip()], 1)
    return _row(rows[0], dummy) if rows else None


def validate_edit(current: dict, new: dict, dummy: set) -> tuple[dict, list[str]]:
    """Returns (changes to apply, errors)."""
    changes, errors = {}, []
    if "email" in new:
        e = (new["email"] or "").strip().lower()
        if e and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", e):
            errors.append("E-mail address is not valid.")
        elif e != (current["email"] or "").strip().lower():
            changes["mem_email"] = e or None
    if "mobile" in new:
        raw = (new["mobile"] or "").strip()
        nums = phones(raw)
        if raw and (not nums or any(len(n) != 10 for n in nums)):
            errors.append("Mobile must be a 10-digit number (two numbers may be separated by a comma).")
        else:
            val = ",".join(nums)
            if val != ",".join(phones(current["mobile"])):
                changes["mem_tmpphone"] = val or None
    if "dob" in new:
        raw = (new["dob"] or "").strip()
        if raw:
            d = parse_dob(raw)
            if not d:
                errors.append("Date of birth must be DD-MM-YYYY.")
            else:
                reg = datetime.fromisoformat(current["registered"]).date() if current.get("registered") else None
                if d in dummy:
                    errors.append(f"{d:%d-%m-%Y} is a dummy date used for many members; please enter the real date of birth.")
                elif d.year < 1930 or d >= date.today():
                    errors.append("Date of birth is not plausible.")
                elif reg and d >= reg:
                    errors.append(f"Date of birth cannot be on/after the registration date ({reg:%d-%m-%Y}).")
                elif (date.today() - d).days < 365 * 14:
                    errors.append("Member would be under 14; please check the date.")
                elif str(d) != current["dob"]:
                    changes["date_of_birth"] = datetime(d.year, d.month, d.day)
        elif current["dob"]:
            changes["date_of_birth"] = None
    return changes, errors


def apply_edit(profile: dict, mem_cd: str, new: dict, dummy: set, ip: str) -> dict:
    cur = get_member(mem_cd, dummy)
    if not cur:
        return {"ok": False, "error": "Member not found."}
    changes, errors = validate_edit(cur, new, dummy)
    if errors:
        return {"ok": False, "error": " ".join(errors)}
    if not changes:
        return {"ok": True, "member": cur, "changed": [], "note": "Nothing changed."}
    try:
        n = db.update_member_contact(cur["mem_cd"], changes)
    except Exception as e:
        log.exception("member update failed")
        edits_log.info("FAILED by=%s(%s) ip=%s mem=%s changes=%s error=%s", profile.get("name"), profile.get("staff_id"), ip, cur["mem_cd"], changes, e)
        return {"ok": False, "error": f"Update failed: {str(e)[:200]}"}
    before = {"mem_email": cur["email"], "mem_tmpphone": cur["mobile"], "date_of_birth": cur["dob"]}
    edits_log.info("EDIT by=%s(%s) ip=%s mem=%s %s", profile.get("name"), profile.get("staff_id"), ip, cur["mem_cd"],
                   "; ".join(f"{k}: {before.get(k)!r} -> {str(v)[:10] if isinstance(v, datetime) else v!r}" for k, v in changes.items()))
    audit.info("member-edit by=%s mem=%s fields=%s", profile.get("staff_id"), cur["mem_cd"], ",".join(changes))
    after = get_member(mem_cd, dummy) or cur
    return {"ok": True, "member": after, "changed": list(changes), "rows": n}


def recent_edits(limit: int = 200) -> list[str]:
    p = config.LOG_DIR / "member_edits.log"
    if not p.exists():
        return []
    return p.read_text(encoding="utf-8").splitlines()[-limit:][::-1]
