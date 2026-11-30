# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""
CSJMU Central Library - AI Assistant, live OPAC & analytics
Run:  uvicorn app.main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import io
import logging
from datetime import date, datetime
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import analytics, auth, config, dashboard, db, portal, staff, subjects, welcome
from . import staff as staff_mod
from .engine import Engine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("main")

BASE = Path(__file__).resolve().parent.parent
STATIC = BASE / "static"

engine = Engine()
login = auth.Auth(engine.members)
staff_login = staff.StaffLogin(engine.members)


def _who(request: Request):
    return engine.members.session(request.headers.get("x-member-token"))


def _versioned(name: str) -> Response:
    """Serve an HTML page with ?v=<mtime> on our own css/js links, so browsers never keep an old app.js after an upgrade."""
    html = (STATIC / name).read_text(encoding="utf-8")
    def ver(m):
        f = STATIC / m.group(2)
        v = int(f.stat().st_mtime) if f.exists() else 0
        return f'{m.group(1)}/static/{m.group(2)}?v={v}"'
    import re as _re
    html = _re.sub(r'((?:src|href)=")/static/([\w.-]+\.(?:js|css))"', ver, html)
    return Response(html, media_type="text/html", headers={"Cache-Control": "no-cache"})


async def index(_: Request):
    return _versioned("index.html")


async def chat(request: Request):
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid json"}, status_code=400)
    msg = str(body.get("message", ""))[:500]
    token = request.headers.get("x-member-token") or body.get("token")
    sid = str(body.get("session_id") or (request.client.host if request.client else "anon"))[:64]
    log.info("chat %s: %r", sid, msg)
    return JSONResponse(engine.reply(msg, lang_pref=body.get("lang"), session_token=token, mode=body.get("mode"), session_id=sid))


async def search_books(request: Request):
    kind = request.query_params.get("kind", "any")
    term = request.query_params.get("q", "").strip()
    if not term:
        return JSONResponse({"error": "q required"}, status_code=400)
    results, live, _ = engine.opac.search(kind, term, int(request.query_params.get("limit", "10")))
    return JSONResponse({"query": term, "kind": kind, "live": live, "count": len(results), "results": results})


LOGIN_MSGS = {
    "db_down": "The live library system is not reachable right now. Please try later.",
    "not_found": "No member found with that ID. Check your library member ID / code.",
    "mismatch": "The mobile number does not match the one registered in the library.",
    "missing": "Please enter your member ID and registered mobile number.",
    "staff_disabled": "Staff login is not configured (set STAFF_PASSWORD in .env).",
}


async def member_login(request: Request):
    """Legacy login (member ID + mobile). Kept for the mock/test setup only; real logins use /api/login/*."""
    if not config.SOUL_MOCK:
        return JSONResponse({"ok": False, "error": "Please use the new login (mobile number + e-mail code)."}, status_code=410)
    body = await request.json()
    token, status = engine.members.verify_member(body.get("member_code", ""), body.get("secret", ""))
    if status == "ok":
        return JSONResponse({"ok": True, "token": token, "profile": engine.members.session(token)})
    return JSONResponse({"ok": False, "error": LOGIN_MSGS.get(status, status)}, status_code=503 if status == "db_down" else 401)


async def login_start(request: Request):
    body = await request.json()
    r = login.start(str(body.get("identifier", ""))[:80], auth.client_ip(request))
    return JSONResponse(r, status_code=200 if r.get("ok") else 400)


async def login_send_code(request: Request):
    body = await request.json()
    r = login.send_otp(str(body.get("challenge", "")), auth.client_ip(request))
    return JSONResponse(r, status_code=200 if r.get("ok") else 400)


async def login_verify(request: Request):
    body = await request.json()
    r = login.verify(str(body.get("challenge", "")), body.get("code"), body.get("dob"), auth.client_ip(request), body.get("pick"))
    return JSONResponse(r, status_code=200 if r.get("ok") else 401)


async def login_info(request: Request):
    ip = auth.client_ip(request)
    return JSONResponse({"campus": auth.on_campus(ip), "dob_on_lan": config.DOB_LOGIN_ON_LAN, "email_configured": auth.mailer.configured,
                         "staff_login_here": auth.on_campus(ip) or not config.STAFF_LOGIN_LAN_ONLY,
                         "staff_setup_needed": not staff.store.has_admin and bool(config.STAFF_PASSWORD)})


async def staff_login_legacy(request: Request):
    """Old shared-password staff login. Kept only for the mock/test setup; real staff use /api/staff/login/start."""
    body = await request.json()
    ip = auth.client_ip(request)
    if not config.SOUL_MOCK:
        return JSONResponse({"ok": False, "error": "Staff now log in with their e-mail / mobile and a code (ask the Librarian for an account)."}, status_code=410)
    if config.STAFF_LOGIN_LAN_ONLY and not auth.on_campus(ip):
        return JSONResponse({"ok": False, "error": "Staff login is allowed only from the campus network."}, status_code=403)
    token, status = engine.members.verify_staff(body.get("password", ""))
    if status == "ok":
        engine.members.session(token)["staff_role"] = "admin"; engine.members.session(token)["legacy"] = True
        return JSONResponse({"ok": True, "token": token, "profile": engine.members.session(token)})
    return JSONResponse({"ok": False, "error": LOGIN_MSGS.get(status, "Wrong staff password.")}, status_code=401)


async def staff_start(request: Request):
    body = await request.json()
    r = staff_login.start(str(body.get("identifier", ""))[:80], auth.client_ip(request))
    return JSONResponse(r, status_code=200 if r.get("ok") else 400)


async def staff_verify(request: Request):
    body = await request.json()
    r = staff_login.verify(str(body.get("challenge", "")), str(body.get("code", "")), auth.client_ip(request))
    return JSONResponse(r, status_code=200 if r.get("ok") else 401)


async def staff_bootstrap(request: Request):
    body = await request.json()
    r = staff_login.bootstrap(body.get("password", ""), body.get("name", ""), body.get("email", ""), body.get("mobile", ""), auth.client_ip(request))
    return JSONResponse(r, status_code=200 if r.get("ok") else 400)


def _staff(request: Request, action: str):
    who = _who(request)
    if not staff.can(who, action):
        return None, JSONResponse({"error": "not allowed for your role" if who else "login required"}, status_code=403 if who else 401)
    if config.STAFF_LOGIN_LAN_ONLY and not auth.on_campus(auth.client_ip(request)):
        return None, JSONResponse({"error": "staff functions are available only on the campus network"}, status_code=403)
    return who, None


# ---- admin page: staff accounts ----
async def portal_page(_: Request):
    return _versioned("portal.html")


async def portal_status(_: Request):
    return JSONResponse(portal.status())


async def portal_nitya_pdf(request: Request):
    got = portal.fetch_pdf(request.query_params.get("date", ""))
    if not got:
        return JSONResponse({"error": "report not available"}, status_code=404)
    data, name = got
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"'})


async def admin_page(_: Request):
    return _versioned("admin.html")


async def admin_staff_list(request: Request):
    who, err = _staff(request, "manage_staff")
    if err: return err
    return JSONResponse({"staff": staff.store.all(), "roles": [{"id": r, "label": staff.ROLE_LABEL[r]} for r in staff.ROLES], "me": who.get("staff_id")})


async def admin_staff_add(request: Request):
    who, err = _staff(request, "manage_staff")
    if err: return err
    b = await request.json()
    s, msg = staff.store.add(b.get("name"), b.get("email"), b.get("mobile", ""), b.get("role", "circulation"), by=who.get("staff_id") or who.get("name"), member_code=b.get("member_code", ""))
    return JSONResponse({"ok": bool(s), "staff": s, "error": None if s else msg}, status_code=200 if s else 400)


async def admin_staff_update(request: Request):
    who, err = _staff(request, "manage_staff")
    if err: return err
    b = await request.json()
    fields = {k: b[k] for k in ("name", "email", "mobile", "role", "active", "member_code") if k in b}
    s, msg = staff.store.update(str(b.get("id", "")), fields, by=who.get("staff_id") or who.get("name"))
    return JSONResponse({"ok": bool(s), "staff": s, "error": None if s else msg}, status_code=200 if s else 400)


# ---- admin page: members ----
async def admin_member_search(request: Request):
    who, err = _staff(request, "lookup")
    if err: return err
    q = request.query_params
    try:
        rows = staff.search_members(q.get("q", ""), q.get("field", "any"), q.get("status", "all"), login.dummy_dobs())
    except Exception as e:
        log.exception("member search"); return JSONResponse({"error": str(e)[:200]}, status_code=500)
    return JSONResponse({"results": rows, "can_edit": staff.can(who, "edit_member")})


async def admin_member_get(request: Request):
    who, err = _staff(request, "lookup")
    if err: return err
    m = staff.get_member(request.path_params["mem_cd"], login.dummy_dobs())
    return JSONResponse({"member": m, "can_edit": staff.can(who, "edit_member")} if m else {"error": "not found"}, status_code=200 if m else 404)


async def admin_member_edit(request: Request):
    who, err = _staff(request, "edit_member")
    if err: return err
    b = await request.json()
    r = staff.apply_edit(who, request.path_params["mem_cd"], {k: b.get(k) for k in ("email", "mobile", "dob") if k in b}, login.dummy_dobs(), auth.client_ip(request))
    return JSONResponse(r, status_code=200 if r.get("ok") else 400)


async def admin_dq(request: Request):
    who, err = _staff(request, "lookup")
    if err: return err
    which = request.query_params.get("which", "dob")
    try:
        r = analytics.skills.dq_report(which if which in ("dob", "email", "mobile") else "dob")
    except Exception as e:
        log.exception("dq"); return JSONResponse({"error": str(e)[:200]}, status_code=500)
    return JSONResponse({"title": r["view"], "columns": r["columns"], "rows": [[("" if v is None else v) for v in row.values()] for row in r["rows"]], "can_edit": staff.can(who, "edit_member")})


async def admin_edits(request: Request):
    who, err = _staff(request, "manage_staff")
    if err: return err
    return JSONResponse({"lines": staff.recent_edits()})


async def logout(request: Request):
    engine.members.logout(request.headers.get("x-member-token"))
    return JSONResponse({"ok": True})


async def whoami(request: Request):
    return JSONResponse({"profile": _who(request)})


async def export_last(request: Request):
    """Download the last table shown in this conversation as Excel."""
    sid = request.query_params.get("session_id", "anon")[:64]
    mem = engine.memory(sid)
    if not mem.last_rows:
        return JSONResponse({"error": "nothing to export"}, status_code=404)
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook(); ws = wb.active; ws.title = (mem.last_title or "report")[:28]
    ws.append(["Central Library, CSJMU Kanpur - " + (mem.last_title or "report"), "", f"generated {datetime.now():%d-%m-%Y %H:%M}"])
    ws["A1"].font = Font(bold=True)
    ws.append(mem.last_columns)
    for c in ws[2]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="0A2540")
    for r in mem.last_rows:
        ws.append([("" if v is None else v) for v in r])
    for col in ws.columns:
        width = max(10, min(60, max(len(str(c.value or "")) for c in col) + 2))
        ws.column_dimensions[col[0].column_letter].width = width
    buf = io.BytesIO(); wb.save(buf)
    name = f"{(mem.last_title or 'report').replace(' ', '_')}_{date.today():%Y%m%d}.xlsx"
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


async def accessibility_page(_: Request):
    return _versioned("accessibility.html")


async def member_page(_: Request):
    return _versioned("member.html")


async def member_welcome(request: Request):
    """Member: personal greeting for the My Library page (own account only; staff may pass ?mem=)."""
    who = _who(request)
    if not who:
        return JSONResponse({"error": "login required"}, status_code=401)
    staff = who.get("role") == "staff"
    code = (request.query_params.get("mem") or "").strip() if staff else who.get("mem_cd")
    if not code or not db.healthy():
        return JSONResponse({"error": "not available"}, status_code=503)
    try:
        data = dashboard.build(code, staff=staff)
        if not data:
            return JSONResponse({"error": "Member not found."}, status_code=404)
        return JSONResponse(welcome.build(data, request.query_params.get("lang", "en")))
    except Exception as e:
        log.exception("welcome failed for %s", code)
        return JSONResponse({"error": f"welcome failed: {e}"}, status_code=500)


async def member_dashboard(request: Request):
    """Member: own dashboard. Staff: any member via ?mem=<code>."""
    who = _who(request)
    if not who:
        return JSONResponse({"error": "login required"}, status_code=401)
    staff = who.get("role") == "staff"
    if staff and request.query_params.get("mem") and not staff_mod.can(who, "lookup"):
        return JSONResponse({"error": "not allowed for your role"}, status_code=403)
    code = (request.query_params.get("mem") or "").strip() if staff else who.get("mem_cd")
    if not code:
        return JSONResponse({"error": "member code required"}, status_code=400)
    if not db.healthy():
        return JSONResponse({"error": "The live library system is not reachable right now."}, status_code=503)
    try:
        data = dashboard.build(code, staff=staff)
    except Exception as e:
        log.exception("dashboard failed for %s", code)
        return JSONResponse({"error": "Could not load the account." + (f" ({e})" if staff else "")}, status_code=500)
    if not data:
        return JSONResponse({"error": "Member not found."}, status_code=404)
    log.info("dashboard viewed: %s by %s", code, "staff" if staff else "member")
    return JSONResponse(data)


async def staff_member_search(request: Request):
    who, err = _staff(request, "lookup")
    if err: return err
    try:
        return JSONResponse({"results": dashboard.search_members(request.query_params.get("q", ""))})
    except Exception as e:
        log.exception("member search failed")
        return JSONResponse({"error": str(e)[:200]}, status_code=500)


async def testcodes(_: Request):
    """Mock mode only: the latest code generated per e-mail (used by the browser tests; never available on the real server)."""
    if not config.SOUL_MOCK:
        return JSONResponse({"error": "not available"}, status_code=404)
    out = {}
    for x in auth.mailer.sent_for_tests:
        out[x["to"]] = x["code"]
    return JSONResponse(out)


async def topics(_: Request):
    return JSONResponse({"topics": engine.kb.topics(), "library": dict(engine.kb.meta)})


async def health(_: Request):
    live = db.healthy()
    b = db.backend()
    return JSONResponse({"status": "ok", "soul_db": "connected" if live else "unreachable", "db_error": None if live else db.last_error(),
                         "odbc_driver": getattr(b, "driver", None), "offline_catalogue": engine.opac.offline.path.exists(),
                         "staff_login": bool(config.STAFF_PASSWORD), "email_otp": auth.mailer.configured, "knowledge_entries": len(engine.kb.entries)})


def _admin(request: Request) -> bool:
    return bool(config.ADMIN_TOKEN) and request.headers.get("x-admin-token") == config.ADMIN_TOKEN


async def reload_kb(request: Request):
    if not _admin(request):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    engine.kb.reload(); subjects.reload()
    return JSONResponse({"ok": True, "entries": len(engine.kb.entries)})


async def unanswered(request: Request):
    if not _admin(request):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    p = config.LOG_DIR / "unanswered.jsonl"
    lines = p.read_text(encoding="utf-8").splitlines()[-500:] if p.exists() else []
    return JSONResponse({"count": len(lines), "items": lines})


async def selftest(request: Request):
    """Runs every SQL skill once against the live database and reports OK / error per skill.
    Open http://<server>:8000/api/admin/selftest?token=<ADMIN_TOKEN> after installing."""
    tok = request.query_params.get("token") or request.headers.get("x-admin-token")
    if not config.ADMIN_TOKEN or tok != config.ADMIN_TOKEN:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    if not db.healthy():
        return JSONResponse({"soul_db": "unreachable", "error": db.last_error()})
    acc = db.scalar("SELECT TOP 1 acc_no FROM dbo.VCmpltIssue ORDER BY iss_dt DESC")
    memc = db.scalar("SELECT TOP 1 mem_cd FROM dbo.VCmpltIssue ORDER BY iss_dt DESC")
    P = analytics.Plan
    year = analytics.parse_dates("this year")
    checks = {
        "frequency(accno)": lambda: analytics.skills.frequency(P("frequency", accno=str(acc))),
        "frequency(title)": lambda: analytics.skills.frequency(P("frequency", title="management")),
        "top_books": lambda: analytics.skills.top_books(P("top_books", dates=year)),
        "top_books(subject)": lambda: analytics.skills.top_books(P("top_books", subject="chemistry")),
        "top_readers": lambda: analytics.skills.top_readers(P("top_readers", dates=year)),
        "top_visitors(time)": lambda: analytics.skills.top_visitors(P("top_visitors", dates=year, subject="time")),
        "dept_issues": lambda: analytics.skills.dept_issues(P("dept_issues", dates=year)),
        "issue_count": lambda: analytics.skills.issue_count(P("issue_count", dates=year)),
        "issue_count(dept)": lambda: analytics.skills.issue_count(P("issue_count", department="law")),
        "overdue": lambda: analytics.skills.overdue(P("overdue")),
        "who_has": lambda: analytics.skills.who_has(P("who_has", accno=str(acc))),
        "member_books": lambda: analytics.skills.member_books(str(memc)),
        "member_history": lambda: analytics.skills.member_history(str(memc), year),
        "member_fines": lambda: analytics.skills.member_fines(str(memc)),
        "visits(all)": lambda: analytics.skills.visits(P("visits", dates=analytics.parse_dates("last 7 days")), None),
        "visits(member)": lambda: analytics.skills.visits(P("visits"), str(memc)),
        "subject_count": lambda: analytics.skills.subject_count(P("subject_count", subject="library science")),
        "subject_count(unmapped)": lambda: analytics.skills.subject_count(P("subject_count", subject="numismatics")),
        "dq_report(dob)": lambda: analytics.skills.dq_report("dob"),
        "dq_report(email)": lambda: analytics.skills.dq_report("email"),
        "login.dummy_dobs": lambda: {"rows": sorted(str(d) for d in login.dummy_dobs())},
        "login.find(member)": lambda: {"rows": [m["mem_cd"] for m in login.find_members(str(memc).strip())]},
        "author_count(kotler)": lambda: analytics.skills.author_count(P("author_count", author="Kotler")),
        "top_books(library science)": lambda: analytics.skills.top_books(P("top_books", subject="library science")),
        "status_count": lambda: analytics.skills.status_count(P("status_count")),
        "new_additions": lambda: analytics.skills.new_additions(P("new_additions")),
        "report(OverdueRem)": lambda: analytics.skills.report("report overdue"),
        "report(nodueslist)": lambda: analytics.skills.report("no dues list"),
        "report(issue_department_wise)": lambda: analytics.skills.report("department wise report"),
        "opac.search": lambda: {"rows": engine.opac.live.search("title", "management", 3)},
        "dashboard(member)": lambda: {"rows": (dashboard.build(str(memc).strip(), staff=True) or {}).get("history")},
        "member_search": lambda: {"rows": dashboard.search_members("kumar")},
    }
    out = {}
    for name, fn in checks.items():
        try:
            r = fn(); rows = r.get("rows") if isinstance(r, dict) else None
            out[name] = {"ok": True, "rows": len(rows) if rows is not None else None, "note": r.get("column_used") if isinstance(r, dict) else None}
        except Exception as e:
            out[name] = {"ok": False, "error": str(e)[:400]}
    return JSONResponse({"soul_db": "connected", "sample_accno": acc, "results": out})


routes = [
    Route("/", index),
    Route("/api/chat", chat, methods=["POST"]),
    Route("/api/books", search_books),
    Route("/api/member/login", member_login, methods=["POST"]),
    Route("/api/login/start", login_start, methods=["POST"]),
    Route("/api/login/send-code", login_send_code, methods=["POST"]),
    Route("/api/login/verify", login_verify, methods=["POST"]),
    Route("/api/login/info", login_info),
    Route("/api/staff/login", staff_login_legacy, methods=["POST"]),
    Route("/api/staff/login/start", staff_start, methods=["POST"]),
    Route("/api/staff/login/verify", staff_verify, methods=["POST"]),
    Route("/api/staff/bootstrap", staff_bootstrap, methods=["POST"]),
    Route("/admin", admin_page),
    Route("/portal", portal_page),
    Route("/api/portal/status", portal_status),
    Route("/api/portal/nitya-pdf", portal_nitya_pdf),
    Route("/api/admin/staff", admin_staff_list),
    Route("/api/admin/staff", admin_staff_add, methods=["POST"]),
    Route("/api/admin/staff/update", admin_staff_update, methods=["POST"]),
    Route("/api/admin/members", admin_member_search),
    Route("/api/admin/members/{mem_cd}", admin_member_get),
    Route("/api/admin/members/{mem_cd}", admin_member_edit, methods=["POST"]),
    Route("/api/admin/dq", admin_dq),
    Route("/api/admin/edits", admin_edits),
    Route("/api/logout", logout, methods=["POST"]),
    Route("/api/member/logout", logout, methods=["POST"]),
    Route("/api/whoami", whoami),
    Route("/me", member_page),
    Route("/accessibility", accessibility_page),
    Route("/api/member/dashboard", member_dashboard),
    Route("/api/member/welcome", member_welcome),
    Route("/api/staff/members", staff_member_search),
    Route("/api/export/last", export_last),
    Route("/api/topics", topics),
    Route("/api/admin/testcodes", testcodes),
    Route("/api/health", health),
    Route("/api/admin/reload", reload_kb, methods=["POST"]),
    Route("/api/admin/unanswered", unanswered),
    Route("/api/admin/selftest", selftest),
    Mount("/static", StaticFiles(directory=str(STATIC)), name="static"),
]

app = Starlette(routes=routes, middleware=[Middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])])
