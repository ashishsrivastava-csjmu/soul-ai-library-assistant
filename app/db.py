# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""
Single read-only gateway to the SOUL SQL Server.

* Finds an installed ODBC driver automatically (17, 18, 13, 11, "SQL Server") when
  SOUL_DB_DRIVER is empty or not installed.
* Every query goes through `query()` which enforces: SELECT/WITH only, a statement
  timeout, and a row cap. Nothing in this project ever writes to SOUL.
* `set_backend()` lets tests plug in a fake database.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any

from . import config

log = logging.getLogger("db")

try:
    import pyodbc  # type: ignore
    pyodbc.pooling = False
except Exception:  # pragma: no cover
    pyodbc = None

PREFERRED_DRIVERS = [
    "ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server", "ODBC Driver 13 for SQL Server",
    "ODBC Driver 11 for SQL Server", "SQL Server Native Client 11.0", "SQL Server",
]
_READ_ONLY = re.compile(r"^\s*(select|with)\b", re.I)
_FORBIDDEN = re.compile(r"\b(insert|update|delete|merge|drop|alter|create|truncate|exec|execute|grant|revoke|xp_|sp_)\b", re.I)


class Row(dict):
    """dict with attribute access: row.Title or row['Title']."""
    def __getattr__(self, k):
        try:
            return self[k]
        except KeyError:
            raise AttributeError(k)


class SqlServerBackend:
    def __init__(self):
        self.driver = None
        self._last_fail = 0.0
        self._lock = threading.Lock()
        self.last_error = ""

    # -- driver selection -------------------------------------------------
    def pick_driver(self) -> str | None:
        if not pyodbc:
            self.last_error = "pyodbc is not installed"
            return None
        installed = [d for d in pyodbc.drivers()]
        want = (config.SOUL_DB_DRIVER or "").strip()
        if want and want in installed:
            return want
        for d in PREFERRED_DRIVERS:
            if d in installed:
                if want:
                    log.warning("Driver '%s' not installed; using '%s' instead", want, d)
                return d
        self.last_error = f"No SQL Server ODBC driver installed. Found: {installed}"
        return None

    def conn_str(self) -> str | None:
        if not self.driver:
            self.driver = self.pick_driver()
        if not self.driver:
            return None
        extra = "TrustServerCertificate=yes;Encrypt=no;" if "18" in self.driver or "17" in self.driver else ""
        return (f"DRIVER={{{self.driver}}};SERVER={config.SOUL_DB_HOST};DATABASE={config.SOUL_DB_NAME};"
                f"UID={config.SOUL_DB_USER};PWD={config.SOUL_DB_PASS};{extra}")

    def configured(self) -> bool:
        return bool(pyodbc and config.SOUL_DB_HOST and config.SOUL_DB_USER)

    def connect(self):
        cs = self.conn_str()
        if not cs:
            raise RuntimeError(self.last_error or "no driver")
        return pyodbc.connect(cs, timeout=config.SOUL_DB_TIMEOUT)

    # -- health -------------------------------------------------------------
    def healthy(self) -> bool:
        if not self.configured():
            self.last_error = self.last_error or "SOUL_DB_HOST / SOUL_DB_USER not set in .env"
            return False
        if time.time() - self._last_fail < 20:
            return False
        try:
            with self.connect() as c:
                c.cursor().execute("SELECT 1").fetchone()
            self.last_error = ""
            return True
        except Exception as e:  # pragma: no cover
            self.last_error = str(e)[:300]
            log.warning("SOUL DB not reachable: %s", self.last_error)
            self._last_fail = time.time()
            return False

    # -- query --------------------------------------------------------------
    def query(self, sql: str, params: list | tuple = (), max_rows: int = 1000) -> list[Row]:
        if not _READ_ONLY.match(sql) or _FORBIDDEN.search(sql):
            raise ValueError("only read-only SELECT queries are allowed")
        with self.connect() as conn:
            cur = conn.cursor()
            try:
                cur.timeout = max(config.SOUL_DB_TIMEOUT, 15)
            except Exception:
                pass
            cur.execute(sql, list(params))
            cols = [c[0] for c in cur.description] if cur.description else []
            out = []
            for r in cur.fetchmany(max_rows):
                out.append(Row(zip(cols, r)))
            return out


_backend: Any = SqlServerBackend()
if config.SOUL_MOCK:  # development only
    from .mockdb import MockBackend
    _backend = MockBackend()
    log.warning("SOUL_MOCK=true: using the FAKE database. Never use this in production.")


def set_backend(b) -> None:
    global _backend
    _backend = b


def backend():
    return _backend


def healthy() -> bool:
    return _backend.healthy()


def last_error() -> str:
    return getattr(_backend, "last_error", "")


def query(sql: str, params=(), max_rows: int = 1000) -> list[Row]:
    if not _READ_ONLY.match(sql) or _FORBIDDEN.search(sql):
        raise ValueError("only read-only SELECT queries are allowed")
    return _backend.query(sql, params, max_rows)


def scalar(sql: str, params=()):
    rows = query(sql, params, 1)
    if not rows:
        return None
    return next(iter(rows[0].values()))

# ---------------------------------------------------------------------------
# The ONE permitted write: contact details of a member, for the admin page.
# Everything else in this module is read-only, and the SQL login 'libbot' is granted
# UPDATE on exactly these three columns (see README, "App database login").
# ---------------------------------------------------------------------------
EDITABLE_MEMBER_COLUMNS = ("mem_email", "mem_tmpphone", "date_of_birth")
MEMBER_UPDATE_SQL = "UPDATE dbo.m_member SET {sets} WHERE LTRIM(RTRIM(mem_cd)) = ?"


def update_member_contact(mem_cd: str, changes: dict) -> int:
    """Update only mem_email / mem_tmpphone / date_of_birth of one member. Returns rows affected (must be 1)."""
    bad = [k for k in changes if k not in EDITABLE_MEMBER_COLUMNS]
    if bad:
        raise ValueError(f"column not editable: {bad}")
    if not changes or not mem_cd:
        return 0
    sets = ", ".join(f"{k} = ?" for k in changes)
    sql = MEMBER_UPDATE_SQL.format(sets=sets)
    params = list(changes.values()) + [str(mem_cd).strip()]
    b = _backend
    if hasattr(b, "execute_member_update"):            # mock
        return b.execute_member_update(sql, params)
    with b.connect() as conn:
        cur = conn.cursor()
        cur.execute(sql, params)
        n = cur.rowcount
        if n != 1:
            conn.rollback()
            raise RuntimeError(f"expected to update 1 member, got {n}; rolled back")
        conn.commit()
        return n
