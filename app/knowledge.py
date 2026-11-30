# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""
Authorised knowledge base: loads knowledge/library.yaml and retrieves the
best-matching entries for a question (English, Hindi or Hinglish).

Matching = TF-IDF on character n-grams over the example questions + keywords
(robust to typos and transliteration) combined with a keyword overlap bonus.
The file is re-read automatically when it changes on disk.
"""
from __future__ import annotations

import logging
import os
import re
import threading

import numpy as np
import yaml
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from . import config

log = logging.getLogger("knowledge")

DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def detect_lang(text: str) -> str:
    """'hi' if the message contains Devanagari, else 'en' (Hinglish answered in English+Hindi hint)."""
    return "hi" if DEVANAGARI.search(text or "") else "en"


def normalise(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"[^\w\sऀ-ॿ@.-]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


# Phrases that appear in almost every question and must not decide the match
# ("What is the timing of Central Library?" must land on timings, not on the "about the library" entry).
_GENERIC_RX = re.compile(
    r"\b(?:what is|what are|what s|tell me|please|kindly|can you|could you|i want to know|i would like to know|about the|of the|of|in the|at the|"
    r"the|a|an|csjmu|csjm university|university|central library|library|पुस्तकालय का|पुस्तकालय की|पुस्तकालय के|केंद्रीय पुस्तकालय|पुस्तकालय|लाइब्रेरी|"
    r"kya hai|batao|bataiye|bataye|library ka|library ki|library ke|ka|ki|ke)\b", re.I)
_GENERIC_WORDS = {"library", "central", "central library", "csjmu", "university", "पुस्तकालय", "लाइब्रेरी"}


def core(q: str) -> str:
    """The question with generic library/filler words removed; empty if nothing specific remains."""
    return re.sub(r"\s+", " ", _GENERIC_RX.sub(" ", q)).strip()


class KnowledgeBase:
    def __init__(self, path=config.KNOWLEDGE_FILE):
        self.path = path
        self.meta: dict = {}
        self.entries: list[dict] = []
        self.by_id: dict[str, dict] = {}
        self._vec = None
        self._X = None
        self._rows: list[tuple[int, str]] = []  # (entry index, text)
        self._mtime = 0.0
        self._lock = threading.Lock()
        self.reload()

    # ------------------------------------------------------------------
    def reload(self):
        with open(self.path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        entries = data.pop("entries", []) or []
        rows, texts = [], []
        for i, e in enumerate(entries):
            e.setdefault("keywords", [])
            e.setdefault("followups", [])
            for q in e.get("questions", []):
                rows.append((i, normalise(q)))
            if e["keywords"]:
                rows.append((i, normalise(" ".join(e["keywords"]))))
            rows.append((i, normalise(e.get("topic", ""))))
        texts = [t for _, t in rows]
        vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)
        X = vec.fit_transform(texts) if texts else None
        with self._lock:
            self.meta = data
            self.entries = entries
            self.by_id = {e["id"]: e for e in entries}
            self._vec, self._X, self._rows = vec, X, rows
            self._mtime = os.path.getmtime(self.path)
        log.info("Knowledge base loaded: %d entries", len(entries))

    def maybe_reload(self):
        try:
            if os.path.getmtime(self.path) > self._mtime:
                self.reload()
        except Exception as e:  # pragma: no cover
            log.warning("reload failed: %s", e)

    # ------------------------------------------------------------------
    def search(self, question: str, k: int = 3) -> list[tuple[dict, float]]:
        self.maybe_reload()
        q = normalise(question)
        if not q or self._X is None:
            return []
        qc = core(q)
        specific = len(qc) >= 3           # "about the library" alone stays generic and may match the overview entry
        qs = qc if specific else q
        with self._lock:
            sims = cosine_similarity(self._vec.transform([qs]), self._X)[0]
            best: dict[int, float] = {}
            for (idx, text), s in zip(self._rows, sims):
                # keyword overlap bonus
                bonus = 0.0
                words = set(qs.split())
                for kw in self.entries[idx].get("keywords", []):
                    kw_n = normalise(kw)
                    if not kw_n or (specific and kw_n in _GENERIC_WORDS):
                        continue
                    if kw_n == qs:           # the whole question is exactly a keyword ("fine", "wifi")
                        bonus += 0.6
                    elif kw_n in qs or kw_n in words:
                        bonus += 0.12
                score = float(s) + min(bonus, 0.72)
                if score > best.get(idx, 0):
                    best[idx] = score
            ranked = sorted(best.items(), key=lambda x: -x[1])[:k]
            return [(self.entries[i], s) for i, s in ranked]

    def get(self, entry_id: str) -> dict | None:
        return self.by_id.get(entry_id)

    def answer(self, entry: dict, lang: str) -> str:
        return (entry.get("answer_hi") if lang == "hi" else entry.get("answer_en")) or entry.get("answer_en", "")

    def topics(self) -> list[dict]:
        return [{"id": e["id"], "topic": e.get("topic", e["id"]), "topic_hi": e.get("topic_hi", e.get("topic", e["id"]))} for e in self.entries]
