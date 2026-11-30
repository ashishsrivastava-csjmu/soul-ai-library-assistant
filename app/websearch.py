# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""
Web search, used ONLY when the user explicitly chooses it (button or
"search the web for ..."). Results are clearly labelled as coming from the
open web and not verified by the library. No API key needed (DuckDuckGo HTML).
"""
from __future__ import annotations

import html
import logging
import re
from urllib.parse import unquote, urlparse, parse_qs

import requests

from . import config

log = logging.getLogger("websearch")

_RESULT = re.compile(
    r'<a[^>]+class="result__a"[^>]+href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>.*?'
    r'(?:<a[^>]+class="result__snippet"[^>]*>(?P<snip>.*?)</a>)?',
    re.S,
)


def _strip(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def _real_url(href: str) -> str:
    # DuckDuckGo wraps links as /l/?uddg=<encoded url>
    if "uddg=" in href:
        q = parse_qs(urlparse(href).query)
        if q.get("uddg"):
            return unquote(q["uddg"][0])
    if href.startswith("//"):
        return "https:" + href
    return href


def search(query: str, max_results: int = 5) -> list[dict]:
    if not config.WEB_SEARCH_ENABLED:
        return []
    try:
        r = requests.post(
            "https://html.duckduckgo.com/html/",
            data={"q": query},
            headers={"User-Agent": "Mozilla/5.0 (CSJMU Library Assistant)"},
            timeout=12,
        )
        r.raise_for_status()
    except Exception as e:  # pragma: no cover - no internet on server
        log.warning("web search failed: %s", e)
        return []
    out = []
    for m in _RESULT.finditer(r.text):
        url = _real_url(m.group("href"))
        if "duckduckgo.com" in url:
            continue
        out.append({"title": _strip(m.group("title")), "url": url, "snippet": _strip(m.group("snip"))})
        if len(out) >= max_results:
            break
    return out
