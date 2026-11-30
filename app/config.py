# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""Central configuration. All values come from environment variables / .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# --- SOUL (library software) SQL Server ------------------------------------
SOUL_DB_HOST = os.getenv("SOUL_DB_HOST", "")
SOUL_DB_NAME = os.getenv("SOUL_DB_NAME", "SOUL30")
SOUL_DB_USER = os.getenv("SOUL_DB_USER", "")
SOUL_DB_PASS = os.getenv("SOUL_DB_PASS", "")
SOUL_DB_DRIVER = os.getenv("SOUL_DB_DRIVER", "ODBC Driver 17 for SQL Server")
SOUL_DB_TIMEOUT = int(os.getenv("SOUL_DB_TIMEOUT", "8"))
SOUL_MOCK = os.getenv("SOUL_MOCK", "false").lower() == "true"   # fake DB for development only

# Offline copy of the catalogue, used when the live database is unreachable.
CATALOGUE_CSV = BASE_DIR / "data" / "catalogue.csv"          # your library's export (see README); data/catalogue.sample.csv is used until it exists
if not CATALOGUE_CSV.exists() and (BASE_DIR / "data" / "catalogue.sample.csv").exists():
    CATALOGUE_CSV = BASE_DIR / "data" / "catalogue.sample.csv"

# --- Knowledge base ----------------------------------------------------------
KNOWLEDGE_FILE = BASE_DIR / "knowledge" / "library.yaml"
LIBRARY_WEBSITE = "https://csjmu.ac.in/centrallibrary"
NITYA_URL = os.getenv("NITYA_URL", "http://localhost:3000").rstrip("/")   # Nitya Soochna (news clipping service) address shown on the portal

# --- Optional LLM (for natural-language phrasing; always grounded) ------------
# LLM_PROVIDER: none | openai | anthropic | ollama
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "none").lower()
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "")  # e.g. http://localhost:11434 for Ollama

# --- Web search (only when the user explicitly asks) -------------------------
WEB_SEARCH_ENABLED = os.getenv("WEB_SEARCH_ENABLED", "true").lower() == "true"

# --- Server ------------------------------------------------------------------
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")
STAFF_PASSWORD = os.getenv("STAFF_PASSWORD", "")
SESSION_MINUTES = int(os.getenv("SESSION_MINUTES", "30"))
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

# --- Member login (v3.3) ----------------------------------------------------
# Members identify themselves by mobile number, member ID or e-mail and verify with a one-time
# code sent to their registered e-mail. Date of birth is accepted only from the campus LAN and
# only when it is a genuine value (not a dummy shared by many members).
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")              # e.g. library@csjmu.ac.in
SMTP_PASS = os.getenv("SMTP_PASS", "")              # the Google App Password (16 letters)
SMTP_FROM = os.getenv("SMTP_FROM", "") or SMTP_USER
SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", "Central Library, CSJMU Kanpur")
OTP_MINUTES = int(os.getenv("OTP_MINUTES", "10"))
OTP_LENGTH = 6
LOGIN_MAX_ATTEMPTS = int(os.getenv("LOGIN_MAX_ATTEMPTS", "5"))      # wrong codes/DOBs per account before lock
LOGIN_LOCK_MINUTES = int(os.getenv("LOGIN_LOCK_MINUTES", "15"))
OTP_PER_HOUR = int(os.getenv("OTP_PER_HOUR", "20"))                 # codes one account may request per hour (0 = no limit)
OTP_MIN_GAP_SECONDS = int(os.getenv("OTP_MIN_GAP_SECONDS", "60"))   # wait between two codes for the same account
# Networks treated as "campus" (DOB login and staff login allowed). Comma-separated CIDRs.
CAMPUS_NETWORKS = [x.strip() for x in os.getenv("CAMPUS_NETWORKS", "172.22.0.0/16,10.0.0.0/8,192.168.0.0/16,127.0.0.0/8,::1/128").split(",") if x.strip()]
DOB_LOGIN_ON_LAN = os.getenv("DOB_LOGIN_ON_LAN", "true").lower() == "true"
STAFF_LOGIN_LAN_ONLY = os.getenv("STAFF_LOGIN_LAN_ONLY", "true").lower() == "true"
DOB_DUMMY_THRESHOLD = int(os.getenv("DOB_DUMMY_THRESHOLD", "20"))   # a DOB shared by more current members than this is treated as dummy
# Reverse proxy / tunnel: trust X-Forwarded-For from these addresses only (Cloudflare tunnel runs on localhost).
TRUSTED_PROXIES = [x.strip() for x in os.getenv("TRUSTED_PROXIES", "127.0.0.1,::1").split(",") if x.strip()]
