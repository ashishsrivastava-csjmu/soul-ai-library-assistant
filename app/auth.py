# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""
Member login (v3.3).

  Step 1  identify : mobile number, member ID / code, or e-mail  -> matching current member(s)
  Step 2  verify   : (a) one-time code e-mailed to the registered address      (anywhere)
                     (b) date of birth                                          (campus LAN only, genuine DOBs only)
  Step 3  session  : if the identifier matched several members (a family sharing one mobile), the
                     verified person picks their own account; a DOB check already narrows it down.

Safety:  codes expire (OTP_MINUTES), are single-use and hashed in memory; LOGIN_MAX_ATTEMPTS wrong
         answers lock the account for LOGIN_LOCK_MINUTES; OTP_PER_HOUR limits code requests;
         every attempt is written to logs/login.log; the member's e-mail is shown masked.
Nothing here writes to SOUL.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import re
import secrets
import smtplib
import threading
import time
from datetime import date, datetime
from email.message import EmailMessage
from email.utils import formataddr

from . import config, db
from .dashboard import mask_email, mask_phone, phones

log = logging.getLogger("auth")
audit = logging.getLogger("login_audit")
if not audit.handlers:
    _h = logging.FileHandler(config.LOG_DIR / "login.log", encoding="utf-8")
    _h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    audit.addHandler(_h); audit.propagate = False

MEMBER_SQL = """
SELECT m.mem_cd, m.mem_id, m.mem_firstnm, m.mem_midnm, m.mem_lstnm, m.mem_email, m.mem_tmpphone,
       m.mem_effctupto, m.mem_year, m.date_of_birth,
       c.ctgry_desc, fd.Fclty_dept_dscr AS program_name, f.Fclty_dept_dscr AS faculty_dept
FROM dbo.m_member m
LEFT JOIN dbo.m_ctgry c ON m.mem_ctgry = c.ctgry_cd
LEFT JOIN dbo.m_fcltydept f ON m.mem_inst = f.Fclty_dept_cd
LEFT JOIN dbo.m_fcltydept fd ON m.mem_dept = fd.Fclty_dept_cd
WHERE {where}
ORDER BY CASE WHEN m.mem_effctupto >= GETDATE() THEN 0 ELSE 1 END, m.mem_effctupto DESC
"""
# dummy DOB detection: values shared by many *current* members (01-10-2004 x1830 in this library)
DUMMY_SQL = """
SELECT TOP 50 TRY_CONVERT(date, date_of_birth) AS dob, COUNT(*) AS n
FROM dbo.m_member WHERE mem_effctupto >= GETDATE() AND TRY_CONVERT(date, date_of_birth) IS NOT NULL
GROUP BY TRY_CONVERT(date, date_of_birth) HAVING COUNT(*) > ? ORDER BY n DESC
"""

_IDENT_MOBILE = re.compile(r"^\+?\d[\d\s-]{8,14}$")


def _d(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return datetime.fromisoformat(str(v)[:10]).date() if v else None
    except Exception:
        return None


def parse_dob(text: str) -> date | None:
    """Accepts 15-08-2004, 15/08/2004, 2004-08-15, 15082004."""
    t = (text or "").strip()
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%d.%m.%Y", "%d%m%Y", "%d-%m-%y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    return None


def _first_name(name: str) -> str:
    parts = [w for w in (name or "").split() if not re.fullmatch(r"(dr|prof|mr|mrs|ms|shri|smt|km|er|sri)\.?", w, re.I)]
    return parts[0] if parts else ""


def client_ip(request) -> str:
    """Real visitor address, honouring X-Forwarded-For only from a trusted local proxy (Cloudflare tunnel)."""
    peer = request.client.host if request.client else ""
    if peer in config.TRUSTED_PROXIES:
        fwd = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return peer


def on_campus(ip: str) -> bool:
    try:
        a = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return False
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:      # "::ffff:172.22.124.139" (Windows dual-stack)
        a = a.ipv4_mapped
    if a.is_loopback:                                                  # the server PC itself is always campus
        return True
    for net in config.CAMPUS_NETWORKS:
        try:
            if a in ipaddress.ip_network(net, strict=False):
                return True
        except ValueError:
            continue
    return False


# ---------------------------------------------------------------------------
class _Limiter:
    """In-memory counters: wrong attempts per account, codes per hour per account, requests per IP."""
    def __init__(self):
        self.lock = threading.Lock()
        self.fails: dict[str, list[float]] = {}
        self.locked: dict[str, float] = {}
        self.sent: dict[str, list[float]] = {}
        self.ip: dict[str, list[float]] = {}

    def _prune(self, bucket: dict, key: str, window: float):
        now = time.time()
        bucket[key] = [t for t in bucket.get(key, []) if now - t < window]
        return bucket[key]

    def locked_for(self, key: str) -> int:
        until = self.locked.get(key, 0)
        return max(0, int(until - time.time()))

    def fail(self, key: str) -> int:
        with self.lock:
            f = self._prune(self.fails, key, config.LOGIN_LOCK_MINUTES * 60); f.append(time.time())
            if len(f) >= config.LOGIN_MAX_ATTEMPTS:
                self.locked[key] = time.time() + config.LOGIN_LOCK_MINUTES * 60; self.fails[key] = []
            return max(0, config.LOGIN_MAX_ATTEMPTS - len(f))

    def clear(self, key: str):
        with self.lock:
            self.fails.pop(key, None); self.locked.pop(key, None)

    def may_send(self, key: str) -> int:
        """0 = may send now; otherwise the number of seconds to wait."""
        with self.lock:
            s = self._prune(self.sent, key, 3600)
            now = time.time()
            if s and now - s[-1] < config.OTP_MIN_GAP_SECONDS:
                return int(config.OTP_MIN_GAP_SECONDS - (now - s[-1])) + 1
            if config.OTP_PER_HOUR and len(s) >= config.OTP_PER_HOUR:
                return int(3600 - (now - s[0])) + 1
            s.append(now); return 0

    def ip_ok(self, ip: str, limit: int = 30) -> bool:
        with self.lock:
            s = self._prune(self.ip, ip, 600)
            if len(s) >= limit:
                return False
            s.append(time.time()); return True


limiter = _Limiter()


# ---------------------------------------------------------------------------
class Mailer:
    def __init__(self):
        self.sent_for_tests: list[dict] = []        # filled only when SMTP is not configured (tests)

    @property
    def configured(self) -> bool:
        return bool(config.SMTP_USER and config.SMTP_PASS)

    def send_code(self, to: str, name: str, code: str, minutes: int) -> bool:
        subject = f"{code} is your Central Library login code"
        body = (f"Namaste {name or 'member'},\n\n"
                f"Your one-time code for the Central Library, CSJMU Kanpur is:\n\n    {code}\n\n"
                f"It is valid for {minutes} minutes and can be used once. If you did not request it, ignore this e-mail.\n\n"
                f"आपका एक बार का लॉगिन कोड {code} है, जो {minutes} मिनट तक मान्य है।\n\n"
                f"Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur\nhttps://csjmu.ac.in/centrallibrary")
        if not self.configured:
            self.sent_for_tests.append({"to": to, "code": code}); log.warning("SMTP not configured; code for %s not e-mailed", mask_email(to)); return False
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = formataddr((config.SMTP_FROM_NAME, config.SMTP_FROM))
        msg["To"] = to
        msg.set_content(body)
        try:
            if config.SMTP_PORT == 465:
                with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as s:
                    s.login(config.SMTP_USER, config.SMTP_PASS); s.send_message(msg)
            else:
                with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as s:
                    s.ehlo(); s.starttls(); s.ehlo(); s.login(config.SMTP_USER, config.SMTP_PASS); s.send_message(msg)
            return True
        except Exception as e:
            log.error("e-mail send failed to %s: %s", mask_email(to), e)
            return False


mailer = Mailer()


# ---------------------------------------------------------------------------
class Auth:
    """Stateful login flow. `sessions` is the MemberService (issues tokens)."""

    def __init__(self, sessions):
        self.sessions = sessions
        self.pending: dict[str, dict] = {}            # challenge id -> {members, code_hash, exp, ip, ...}
        self._dummy: tuple[float, set] = (0.0, set())
        self.lock = threading.Lock()

    # -- helpers --------------------------------------------------------------
    def dummy_dobs(self) -> set:
        ts, cache = self._dummy
        if time.time() - ts < 3600:
            return cache
        try:
            rows = db.query(DUMMY_SQL, [config.DOB_DUMMY_THRESHOLD], 50)
            cache = {_d(r.get("dob")) for r in rows if _d(r.get("dob"))}
        except Exception as e:
            log.warning("dummy DOB scan failed: %s", e); cache = set()
        self._dummy = (time.time(), cache)
        return cache

    def _row_to_member(self, r) -> dict:
        name = " ".join(x for x in [r.get("mem_firstnm"), r.get("mem_midnm"), r.get("mem_lstnm")] if x).strip()
        dob = _d(r.get("date_of_birth")); reg = _d(r.get("mem_year")); exp = _d(r.get("mem_effctupto"))
        genuine = bool(dob) and dob not in self.dummy_dobs() and dob.year >= 1930 and (not reg or dob < reg) and dob < date.today()
        email = str(r.get("mem_email") or "").strip().lower()
        return {"mem_cd": str(r.get("mem_cd") or "").strip(), "mem_id": str(r.get("mem_id") or "").strip(), "name": name,
                "email": email if "@" in email else "", "phones": phones(r.get("mem_tmpphone")),
                "dob": dob, "dob_genuine": genuine, "valid_upto": str(exp or ""), "active": bool(exp and exp >= date.today()),
                "category": r.get("ctgry_desc") or "", "department": r.get("program_name") or r.get("faculty_dept") or ""}

    def find_members(self, ident: str) -> list[dict]:
        ident = (ident or "").strip()
        if not ident:
            return []
        if "@" in ident:
            rows = db.query(MEMBER_SQL.format(where="LOWER(LTRIM(RTRIM(m.mem_email))) = ?"), [ident.lower()], 20)
        elif _IDENT_MOBILE.match(ident):
            digits = re.sub(r"\D", "", ident)[-10:]
            # exact / prefix forms first (index-friendly), then the slower "anywhere" form for "+91-..." or "a,b" fields
            rows = db.query(MEMBER_SQL.format(where="(LTRIM(RTRIM(m.mem_tmpphone)) = ? OR m.mem_tmpphone LIKE ?)"), [digits, digits + "%"], 50)
            if not rows:
                rows = db.query(MEMBER_SQL.format(where="m.mem_tmpphone LIKE ?"), [f"%{digits}%"], 50)
            rows = [r for r in rows if digits in phones(r.get("mem_tmpphone"))]
        else:
            rows = db.query(MEMBER_SQL.format(where="LTRIM(RTRIM(m.mem_cd)) = ? OR LTRIM(RTRIM(m.mem_id)) = ?"), [ident, ident], 20)
        members = [self._row_to_member(r) for r in rows]
        active = [m for m in members if m["active"]]
        return active or members[:1]          # prefer current memberships; else the latest expired one (so we can say "expired")

    @staticmethod
    def _public(m: dict) -> dict:
        return {"mem_cd": m["mem_cd"], "mem_id": m["mem_id"], "name": m["name"], "category": m["category"],
                "department": m["department"], "email_masked": mask_email(m["email"]) if m["email"] else "",
                "valid_upto": m["valid_upto"], "active": m["active"]}

    # -- step 1: identify ------------------------------------------------------
    def start(self, ident: str, ip: str) -> dict:
        if not limiter.ip_ok(ip):
            return {"ok": False, "error": "Too many attempts from this computer. Please wait 10 minutes."}
        if not db.healthy():
            return {"ok": False, "error": "The library system is not reachable right now. Please try later."}
        members = self.find_members(ident)
        audit.info("identify ip=%s ident=%s matches=%d", ip, mask_phone(re.sub(r"\D", "", ident)) if _IDENT_MOBILE.match(ident or "") else (mask_email(ident) if "@" in ident else ident), len(members))
        if not members:
            return {"ok": False, "error": "No library member found with that mobile number / ID / e-mail. Please check, or contact the circulation counter."}
        if not any(m["active"] for m in members):
            return {"ok": False, "error": f"This membership expired on {members[0]['valid_upto']}. Please renew it at the library."}
        members = [m for m in members if m["active"]]
        campus = on_campus(ip)
        with_email = [m for m in members if m["email"]]
        dob_ok = campus and config.DOB_LOGIN_ON_LAN and any(m["dob_genuine"] for m in members)
        cid = secrets.token_urlsafe(18)
        with self.lock:
            self.pending[cid] = {"members": members, "ip": ip, "exp": time.time() + 15 * 60, "code_hash": None,
                                 "code_exp": 0, "verified": False, "method": None}
        emails = sorted({m["email"] for m in with_email})
        methods = []
        if with_email:
            methods.append({"id": "otp", "label": "Send a code to " + ", ".join(mask_email(e) for e in emails[:2])})
        if dob_ok:
            methods.append({"id": "dob", "label": "Enter my date of birth"})
        if not methods:
            hint = ("No e-mail address is registered for this membership" + ("" if campus else ", and date-of-birth login works only inside the campus")
                    + ". Please get your e-mail registered at the circulation counter.")
            audit.info("no-method ip=%s mem=%s", ip, ",".join(m["mem_cd"] for m in members))
            return {"ok": False, "error": hint}
        return {"ok": True, "challenge": cid, "methods": methods, "campus": campus,
                "accounts": len(members), "name_hint": _first_name(members[0]["name"]) if len(members) == 1 else ""}

    # -- step 2a: send code -----------------------------------------------------
    def send_otp(self, cid: str, ip: str) -> dict:
        ch = self._get(cid)
        if not ch:
            return {"ok": False, "error": "This login attempt has expired. Please start again."}
        emails = sorted({m["email"] for m in ch["members"] if m["email"]})
        if not emails:
            return {"ok": False, "error": "No registered e-mail for this membership."}
        key = "otp:" + ch["members"][0]["mem_cd"]
        wait = limiter.may_send(key)
        if wait:
            when = f"{wait} seconds" if wait < 120 else f"{wait // 60} minutes"
            return {"ok": False, "error": f"A code was sent a moment ago. Please check your e-mail (and spam), or try again in {when}."}
        # one code per distinct e-mail: whoever enters the code is the owner of that inbox
        ch["codes"] = {}
        ch["code_exp"] = time.time() + config.OTP_MINUTES * 60
        ch["method"] = "otp"
        sent_any = False
        for e in emails:
            code = f"{secrets.randbelow(10 ** config.OTP_LENGTH):0{config.OTP_LENGTH}d}"
            ch["codes"][hashlib.sha256((cid + code).encode()).hexdigest()] = e
            name = next((m["name"] for m in ch["members"] if m["email"] == e), "")
            sent_any = mailer.send_code(e, name, code, config.OTP_MINUTES) or sent_any
        ch["code_hash"] = bool(ch["codes"])
        audit.info("otp-sent ip=%s mem=%s to=%s ok=%s", ip, ",".join(m["mem_cd"] for m in ch["members"]), ",".join(mask_email(e) for e in emails), sent_any or not mailer.configured)
        if not sent_any and mailer.configured:
            return {"ok": False, "error": "The code could not be e-mailed right now. Please try again in a minute or contact the library."}
        return {"ok": True, "sent_to": [mask_email(e) for e in emails], "minutes": config.OTP_MINUTES,
                "note": None if mailer.configured else "E-mail is not configured on this server (SMTP_USER/SMTP_PASS)."}

    # -- step 2b: verify code or DOB ---------------------------------------------
    def verify(self, cid: str, code: str | None, dob: str | None, ip: str, pick: str | None = None) -> dict:
        ch = self._get(cid)
        if not ch:
            return {"ok": False, "error": "This login attempt has expired. Please start again."}
        key = "fail:" + ch["members"][0]["mem_cd"]
        wait = limiter.locked_for(key)
        if wait:
            return {"ok": False, "error": f"Too many wrong attempts. Please try again in {wait // 60 + 1} minutes."}
        matched: list[dict] = []
        if not ch["verified"]:
            if code:
                if not ch.get("codes") or time.time() > ch["code_exp"]:
                    return {"ok": False, "error": "The code has expired. Please request a new one."}
                h = hashlib.sha256((cid + re.sub(r"\D", "", code)).encode()).hexdigest()
                hit = next((e for k, e in ch["codes"].items() if hmac.compare_digest(k, h)), None)
                if hit:
                    matched = [m for m in ch["members"] if m["email"] == hit]; ch["codes"] = {}
                else:
                    left = limiter.fail(key); audit.info("otp-wrong ip=%s mem=%s left=%d", ip, ch["members"][0]["mem_cd"], left)
                    return {"ok": False, "error": f"Wrong code. {left} attempt{'s' if left != 1 else ''} left." if left else f"Too many wrong attempts. Locked for {config.LOGIN_LOCK_MINUTES} minutes."}
            elif dob:
                if not (on_campus(ch["ip"]) and config.DOB_LOGIN_ON_LAN):
                    return {"ok": False, "error": "Date-of-birth login works only inside the campus. Please use the e-mail code."}
                d = parse_dob(dob)
                if not d:
                    return {"ok": False, "error": "Please enter the date as DD-MM-YYYY."}
                matched = [m for m in ch["members"] if m["dob_genuine"] and m["dob"] == d]
                if not matched:
                    left = limiter.fail(key); audit.info("dob-wrong ip=%s mem=%s left=%d", ip, ch["members"][0]["mem_cd"], left)
                    return {"ok": False, "error": (f"Date of birth does not match our record. {left} attempt{'s' if left != 1 else ''} left. "
                                                   "If the library has the wrong date, use the e-mail code and get it corrected at the counter.") if left
                            else f"Too many wrong attempts. Locked for {config.LOGIN_LOCK_MINUTES} minutes."}
                ch["method"] = "dob"
            else:
                return {"ok": False, "error": "Enter the code or your date of birth."}
            ch["verified"] = True; ch["members"] = matched; limiter.clear(key)
        # step 3: several accounts behind one identifier -> choose
        members = ch["members"]
        if len(members) > 1:
            if pick:
                members = [m for m in members if m["mem_cd"] == pick]
            if len(members) != 1:
                return {"ok": True, "choose": [self._public(m) for m in ch["members"]], "challenge": cid}
        m = members[0]
        with self.lock:
            self.pending.pop(cid, None)
        profile = {"role": "member", "mem_cd": m["mem_cd"], "mem_id": m["mem_id"], "name": m["name"], "category": m["category"],
                   "department": m["department"], "valid_upto": m["valid_upto"], "login_method": ch["method"], "campus": on_campus(ip)}
        token = self.sessions._new(profile)
        audit.info("login-ok ip=%s mem=%s method=%s", ip, m["mem_cd"], ch["method"])
        return {"ok": True, "token": token, "profile": profile}

    def _get(self, cid: str) -> dict | None:
        with self.lock:
            for k in [k for k, v in self.pending.items() if v["exp"] < time.time()]:
                self.pending.pop(k, None)
            return self.pending.get(cid or "")
