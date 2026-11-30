# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""
The conversation engine: decides what a message is asking for and answers it
from an AUTHORISED source only.

Order of resolution
  1. explicit web search (user asked for it)      -> open web, labelled
  2. greetings / small talk                        -> fixed bilingual replies
  3. catalogue query (title/author/subject/accno)  -> live SOUL OPAC (CSV fallback)
  4. "my books / my dues"                          -> member account (after login)
  5. library information                           -> knowledge/library.yaml (from csjmu.ac.in/centrallibrary)
  6. nothing matched                               -> honest fallback + topic suggestions + web-search offer
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime

from . import analytics, config, db, llm, websearch
from .answers import format_answer
from .knowledge import KnowledgeBase, detect_lang, normalise
from .member import MemberService
from .opac import Opac

log = logging.getLogger("engine")

KB_STRONG = 0.58   # answer directly
KB_WEAK = 0.45     # answer best match but also offer alternatives

SMALL_TALK = {
    "greeting": (
        ["hi", "hello", "hey", "hii", "hiii", "good morning", "good afternoon", "good evening", "namaste", "namaskar", "नमस्ते", "नमस्कार", "हेलो", "हाय"],
        "Namaste! 🙏 I am the official assistant of the Central Library, CSJMU Kanpur. Ask me about library timings, membership, rules, e-resources, or search the catalogue for a book.",
        "नमस्ते! 🙏 मैं केंद्रीय पुस्तकालय, सीएसजेएमयू कानपुर का आधिकारिक सहायक हूँ। पुस्तकालय का समय, सदस्यता, नियम, ई-संसाधन पूछें या कैटलॉग में कोई किताब खोजें।",
        ["timings", "borrow_limits", "eresources", "opac_help"],
    ),
    "thanks": (
        ["thanks", "thank you", "thanku", "thx", "dhanyavad", "dhanyawad", "shukriya", "धन्यवाद", "शुक्रिया"],
        "You're welcome! Anything else about the library?",
        "स्वागत है! पुस्तकालय के बारे में कुछ और पूछना चाहेंगे?",
        ["timings", "my_account"],
    ),
    "bye": (
        ["bye", "goodbye", "see you", "alvida", "अलविदा", "bye bye"],
        "Goodbye! Happy reading. 📚",
        "अलविदा! पढ़ते रहिए। 📚",
        [],
    ),
    "howru": (
        ["how are you", "how r u", "how are u", "hows it going", "how do you do", "how are you doing", "kaise ho", "kaise hain aap", "aap kaise hain", "kya haal hai", "kya hal hai",
         "कैसे हो", "कैसे हैं", "आप कैसे हैं", "क्या हाल है", "क्या हाल हैं", "सब ठीक", "हाउ आर यू", "हाउ आर यु", "what s up", "whats up", "wassup", "all good"],
        "I'm doing well, thank you! 😊 Ready to help with anything about the Central Library — timings, membership, e-resources, or finding a book.",
        "मैं ठीक हूँ, धन्यवाद! 😊 केंद्रीय पुस्तकालय के बारे में कुछ भी पूछिए — समय, सदस्यता, ई-संसाधन या कोई किताब खोजनी हो।",
        ["timings", "opac_help", "eresources"],
    ),
    "nice": (
        ["ok", "okay", "good", "nice", "great", "cool", "wow", "superb", "excellent", "very good", "well done", "theek hai", "thik hai", "acha", "accha", "badhiya", "bahut acha",
         "ठीक है", "अच्छा", "बढ़िया", "बहुत अच्छा", "शाबाश", "good job", "nice work"],
        "Glad to hear that! 😊 Anything else about the library?",
        "सुनकर अच्छा लगा! 😊 पुस्तकालय के बारे में कुछ और?",
        ["timings", "my_account"],
    ),
    "who": (
        ["who are you", "who made you", "who created you", "what can you do", "help", "tum kaun ho", "तुम कौन हो", "आप कौन हैं", "मदद", "what is your name", "your name", "tumhara naam", "तुम्हारा नाम", "आपका नाम"],
        "I am the Central Library's AI assistant. I answer only from the library's official website and its live library system (SOUL). I can:\n- tell you timings, rules, membership, fines, e-resources, services and contacts\n- search the live catalogue (title, author, subject, accession number) and show availability\n- show your issued books and dues after member login\n- search the open web only if you ask me to.",
        "मैं केंद्रीय पुस्तकालय का एआई सहायक हूँ। मैं केवल पुस्तकालय की आधिकारिक वेबसाइट और लाइव पुस्तकालय प्रणाली (SOUL) से उत्तर देता हूँ। मैं:\n- समय, नियम, सदस्यता, जुर्माना, ई-संसाधन, सेवाएँ व संपर्क बता सकता हूँ\n- लाइव कैटलॉग (शीर्षक, लेखक, विषय, परिग्रहण संख्या) खोजकर उपलब्धता दिखा सकता हूँ\n- सदस्य लॉगिन के बाद आपकी इश्यू पुस्तकें व बकाया दिखा सकता हूँ\n- आपके कहने पर ही वेब पर खोज सकता हूँ।",
        ["timings", "opac_help", "my_account", "eresources"],
    ),
}

WEB_TRIGGERS = re.compile(
    r"^(web|internet|google)\s*[:\-]\s*(?P<q>.+)$|^(search|find)\s+(the\s+)?(web|internet|online|google)\s+(for\s+)?(?P<q2>.+)$|"
    r"^(?P<q3>.+?)\s+(इंटरनेट|वेब|गूगल)\s*(पर|में)\s*(खोज|सर्च)\S*$|^(इंटरनेट|वेब|गूगल)\s*(पर|में)\s*(खोज|सर्च)\S*\s*[:\-]?\s*(?P<q4>.+)$",
    re.I,
)

ACC_RE = re.compile(r"\b(?:acc(?:ession)?|acc\.?\s*no\.?|परिग्रहण)\s*(?:no\.?|number|संख्या)?\s*[:#]?\s*([A-Za-z]{0,2}\d{3,8})\b", re.I)
BARE_ACC_RE = re.compile(r"^\s*([A-Za-z]{0,2}\d{4,8})\s*$")

AUTHOR_RES = [
    re.compile(r"\b(?:books?|titles?|kitab(?:en|e)?|किताब(?:ें)?|पुस्तक(?:ें)?)\s+(?:by|written by|of author|authored by|द्वारा)\s+(?P<t>.+)$", re.I),
    re.compile(r"^(?:author|writer|लेखक)\s*[:\-]?\s*(?P<t>.+)$", re.I),
    re.compile(r"^(?P<t>.+?)\s+(?:ki|ke|की|के)\s+(?:kitab(?:en|e)?|books?|किताब(?:ें)?|पुस्तक(?:ें)?)\s*(?:dikhao|batao|chahiye|hai|हैं|दिखाओ|बताओ|चाहिए)?\s*$", re.I),
]
SUBJECT_RES = [
    re.compile(r"\b(?:books?|titles?|material|kitab(?:en|e)?|किताब(?:ें)?|पुस्तक(?:ें)?)\s+(?:on|about|related to|regarding|for|of)\s+(?P<t>.+)$", re.I),
    re.compile(r"^(?P<t>.+?)\s+(?:par|pe|पर|से संबंधित|se related)\s+(?:kitab(?:en|e)?|books?|किताब(?:ें)?|पुस्तक(?:ें)?)\s*(?:dikhao|batao|chahiye|hai|हैं|दिखाओ|बताओ|चाहिए|hain)?\s*$", re.I),
    re.compile(r"^(?:subject|topic|विषय)\s*[:\-]?\s*(?P<t>.+)$", re.I),
]
WHERE_RES = [
    # "where is <book> / where can I find <book> / <book> kahan hai / <book> का स्थान" -> title search; the reply always states the shelf location
    re.compile(r"^(?:where\s+(?:is|are|can i (?:find|get))|location of|shelf (?:of|for)|rack (?:of|for)|कहाँ (?:है|मिलेगी|रखी है))\s+(?:the\s+)?(?:book\s+)?(?P<t>.+?)\s*(?:kept|located|shelved|rakhi hai|rakha hai|hai|है|रखी है|\?)*\s*$", re.I),
    re.compile(r"^(?P<t>.+?)\s+(?:kahan|kaha|कहाँ|कहां)\s+(?:hai|rakhi hai|rakha hai|milegi|है|रखी है|मिलेगी)\s*\??$", re.I),
    re.compile(r"^(?P<t>.+?)\s+(?:ka|ki|का|की)\s+(?:location|sthan|स्थान|rack|shelf|almirah|रैक|अलमारी)\s*(?:batao|बताओ|kya hai|क्या है)?\s*\??$", re.I),
]
TITLE_RES = [
    re.compile(r"^(?:search|find|look up|locate|opac|catalog(?:ue)?|title|book|खोजो|खोजें|ढूँढो|dhundho|dhundo)\s*[:\-]?\s*(?:for\s+|the\s+book\s+|book\s+)?(?P<t>.+)$", re.I),
    re.compile(r"^(?:is|do you have|does the library have|have you got|kya)\s+(?P<t>.+?)\s*(?:available|in (?:the )?library|hai|है|मिलेगी|milegi)?\s*\??$", re.I),
    re.compile(r"^(?P<t>.+?)\s+(?:available|milegi|मिलेगी|hai kya|है क्या|उपलब्ध है)\s*\??$", re.I),
]
BOOKISH = re.compile(r"\b(book|books|kitab|title|author|novel|textbook|किताब|पुस्तक|लेखक)\b", re.I)

MEMBER_RE = re.compile(
    r"\b(my|mere|meri|mera|मेरी|मेरे|मेरा)\b.*\b(book|books|issue|issued|due|dues|fine|fines|account|loan|kitab|किताब|पुस्तक|बकाया|जुर्माना|खाता)\b|"
    r"\b(books? issued (to|on) me|due date|pending fine|मुझ पर)\b",
    re.I,
)

HI_SUBJECTS = {
    "मशीन लर्निंग": "machine learning", "कृत्रिम बुद्धिमत्ता": "artificial intelligence", "गणित": "mathematics",
    "भौतिकी": "physics", "भौतिक विज्ञान": "physics", "रसायन": "chemistry", "रसायन विज्ञान": "chemistry",
    "जीव विज्ञान": "biology", "वनस्पति": "botany", "प्राणी विज्ञान": "zoology", "इतिहास": "history",
    "भूगोल": "geography", "अर्थशास्त्र": "economics", "राजनीति": "political science", "राजनीति विज्ञान": "political science",
    "समाजशास्त्र": "sociology", "मनोविज्ञान": "psychology", "शिक्षा": "education", "दर्शन": "philosophy",
    "हिंदी साहित्य": "hindi literature", "हिन्दी साहित्य": "hindi literature", "हिंदी": "hindi", "हिन्दी": "hindi",
    "अंग्रेजी": "english", "अंग्रेज़ी": "english", "संस्कृत": "sanskrit", "उर्दू": "urdu",
    "कंप्यूटर": "computer", "कम्प्यूटर": "computer", "प्रोग्रामिंग": "programming", "पाइथन": "python",
    "विधि": "law", "कानून": "law", "प्रबंधन": "management", "वाणिज्य": "commerce", "लेखांकन": "accounting",
    "पत्रकारिता": "journalism", "जनसंचार": "mass communication", "पुस्तकालय विज्ञान": "library science",
    "फार्मेसी": "pharmacy", "फार्मेसी विज्ञान": "pharmaceutical", "जैव प्रौद्योगिकी": "biotechnology",
    "पर्यावरण": "environment", "सांख्यिकी": "statistics", "भारतीय संविधान": "indian constitution", "संविधान": "constitution",
    "उपन्यास": "novel", "कविता": "poetry", "प्रेमचंद": "premchand", "गांधी": "gandhi",
}

# Questions about the University that the LIBRARY site does not answer
OUT_OF_SCOPE = re.compile(r"\b(hostel|admission|admissions|exam|exams|result|results|syllabus|scholarship|fee structure|semester fee|tuition|placement|cut ?off|counselling|entrance|time ?table|datesheet|date sheet|marksheet|degree certificate|छात्रावास|प्रवेश|परीक्षा|परिणाम|पाठ्यक्रम|छात्रवृत्ति|अंकपत्र)\b", re.I)

GENERIC_WORDS = {"book", "books", "a", "the", "please", "some", "any", "me", "kitab", "किताब", "पुस्तक", "chahiye", "चाहिए"}


class Engine:
    def __init__(self):
        self.kb = KnowledgeBase()
        self.opac = Opac()
        self.members = MemberService()
        self._unanswered = config.LOG_DIR / "unanswered.jsonl"
        self._memory: dict[str, analytics.Memory] = {}

    def memory(self, session_id: str | None) -> analytics.Memory:
        key = session_id or "anon"
        if len(self._memory) > 2000:
            self._memory.clear()
        return self._memory.setdefault(key, analytics.Memory())

    # ------------------------------------------------------------------
    def reply(self, message: str, lang_pref: str | None = None, session_token: str | None = None, mode: str | None = None,
              session_id: str | None = None) -> dict:
        message = (message or "").strip()
        lang = lang_pref if lang_pref in ("en", "hi") else detect_lang(message)
        mem = self.memory(session_id)
        who = self.members.session(session_token)   # {"role": "member"|"staff", ...} or None
        if not message:
            return self._pack(lang, "empty", "Please type a question." if lang == "en" else "कृपया अपना प्रश्न लिखें।")

        # 1. explicit web search ------------------------------------------
        q = self._web_query(message) if mode != "web" else message
        if q:
            return self._web(q, lang)

        # 2. small talk -----------------------------------------------------
        intent = self._small_talk(message)
        if intent:
            pats, en, hi, follow = SMALL_TALK[intent]
            return self._pack(lang, intent, hi if lang == "hi" else en, suggestions=self._chips(follow, lang))

        # 3. analytics / account questions (live SOUL data with logic) -------
        plan = analytics.understand(message, mem)
        if plan:
            return self._analytics(plan, message, lang, who, mem)

        # 4. catalogue ------------------------------------------------------
        kind, term = self._catalogue_query(message)
        if kind and re.search(r"\b(how many|total|number of|kitn[ei])\b.*\b(e-?books?|e-?journals?|databases?|e-?resources?|thes[ie]s)\b", message, re.I):
            kind = None                      # "how many e-books" -> library facts, not a catalogue search
        if kind:
            r = self._books(kind, term, lang, message)
            self._remember_books(mem, kind, term, r)
            return r

        # 5. knowledge base -------------------------------------------------
        hits = self.kb.search(message, k=3)
        if OUT_OF_SCOPE.search(message) and not (hits and hits[0][1] >= 0.9):
            return self._out_of_scope(message, lang)
        if hits and hits[0][1] >= KB_STRONG:
            return self._kb_answer(message, hits, lang, strong=True)
        if hits and hits[0][1] >= KB_WEAK:
            # weak match: a short phrase may really be a book/subject -> check the catalogue first
            if BOOKISH.search(message) or len(message.split()) <= 3:
                term = self._strip_generic(message)
                if term and len(term) >= 3 and self._probe(term):
                    r = self._books("any", term, lang, message); self._remember_books(mem, "any", term, r); return r
            return self._kb_answer(message, hits, lang, strong=False)

        # 6. bookish free text -> try OPAC with the whole phrase -----------
        if BOOKISH.search(message) or len(message.split()) <= 4:
            term = self._strip_generic(message)
            if term and len(term) >= 3 and self._probe(term):
                r = self._books("any", term, lang, message); self._remember_books(mem, "any", term, r); return r

        # 7. fallback -------------------------------------------------------
        self._log_unanswered(message, lang)
        if who and who.get("role") == "staff":
            return self._staff_fallback(lang)
        return self._fallback(message, lang, hits)

    # ------------------------------------------------------------------
    def _web_query(self, message: str) -> str | None:
        m = WEB_TRIGGERS.match(message.strip())
        if not m:
            return None
        for g in ("q", "q2", "q3", "q4"):
            if m.groupdict().get(g):
                return m.group(g).strip()
        return None

    def _web(self, query: str, lang: str) -> dict:
        results = websearch.search(query)
        if not results:
            txt = ("I could not reach the web right now. Please try again later or ask the library at library@csjmu.ac.in."
                   if lang == "en" else "अभी वेब तक पहुँच नहीं हो पाई। कृपया बाद में प्रयास करें या library@csjmu.ac.in पर पुस्तकालय से पूछें।")
            return self._pack(lang, "web", txt, web=[])
        txt = (f"Here are web results for **{query}**. ⚠️ These come from the open internet and are **not verified by the library**."
               if lang == "en" else f"**{query}** के लिए वेब परिणाम। ⚠️ ये खुले इंटरनेट से हैं और **पुस्तकालय द्वारा सत्यापित नहीं** हैं।")
        return self._pack(lang, "web", txt, web=results, source_label="Open web (unverified)")

    # ------------------------------------------------------------------
    _ST_FILLER = r"(?:hi|hello|hey|hii+|namaste|namaskar|नमस्ते|नमस्कार|हेलो|dear|ji|जी|sir|madam|bhai|dost|friend|assistant|library|robot|bot|please|and|aur|और|you|aap|आप|tum|तुम|bhi|भी|today|aaj|आज)"

    def _small_talk(self, message: str) -> str | None:
        """Greeting / how-are-you / thanks / bye, allowing filler around the phrase ("hello how are you?", "thank you ji")."""
        n = normalise(message).replace("'", " ").replace("?", " ").strip(" !.,")
        n = re.sub(r"\s+", " ", n)
        if not n or len(n.split()) > 7:
            return None
        for intent, (pats, *_rest) in SMALL_TALK.items():
            if n in pats:
                return intent
        for intent, (pats, *_rest) in SMALL_TALK.items():
            for pat in pats:
                if len(pat) < 3:
                    continue
                if re.fullmatch(rf"(?:{self._ST_FILLER}[ ,]*)*{re.escape(pat)}(?:[ ,]*{self._ST_FILLER})*", n):
                    return intent
        # "hello … how are you" style: a greeting word plus a how-are-you phrase anywhere
        if re.search(r"\b(how are you|how r u|kaise ho|kaise hain|kya haal)\b|कैसे ह[ोै]|क्या हाल|हाउ आर य", n):
            return "howru"
        return None

    def _catalogue_query(self, message: str) -> tuple[str | None, str]:
        m = ACC_RE.search(message) or BARE_ACC_RE.match(message)
        if m:
            return "accno", m.group(1).upper()
        msg = message.strip()
        for rx in AUTHOR_RES:
            m = rx.search(msg) if rx.pattern.startswith("\\b") else rx.match(msg)   # "\b…" patterns may sit mid-sentence: "good books by Kotler"
            if m:
                t = self._strip_generic(m.group("t"))
                if t: return "author", t
        for rx in SUBJECT_RES:
            m = rx.search(msg) if rx.pattern.startswith("\\b") else rx.match(msg)
            if m:
                t = self._strip_generic(m.group("t"))
                if t: return "subject", t
        for rx in TITLE_RES:
            m = rx.match(message.strip())
            if m:
                t = self._strip_generic(m.group("t"))
                if t and len(t) >= 3: return "title", t
        for rx in WHERE_RES:                 # "where is X": only a catalogue question if X really is a book here
            m = rx.match(message.strip())
            if m:
                t = self._strip_generic(m.group("t"))
                if t and len(t) >= 3 and self._probe(t): return "title", t
        return None, ""

    def _probe(self, term: str) -> bool:
        """True only if the catalogue has a title/author/subject that really contains the words."""
        t = self._hindi_to_catalogue(term).lower()
        stop = {"is", "the", "a", "an", "of", "in", "on", "for", "to", "and", "hai", "ka", "ki", "ke"}
        words = [w for w in re.findall(r"[a-z0-9]+", t) if w not in stop]
        if not words or sum(len(w) for w in words) < 5:
            return False
        res, _, _ = self.opac.search("any", t, 8)
        for r in res:
            hay = f"{r['title']} {r['author']} {r['subject']}".lower()
            if all(w in hay for w in words):
                return True
        return False

    def _out_of_scope(self, message: str, lang: str) -> dict:
        txt = ("This question is about the University rather than the Central Library, so it is outside my authorised information. "
               "Please see the University website https://csjmu.ac.in or the concerned department/office. For library matters I am happy to help."
               if lang == "en" else
               "यह प्रश्न केंद्रीय पुस्तकालय का नहीं, विश्वविद्यालय का है, इसलिए मेरी अधिकृत जानकारी से बाहर है। "
               "कृपया विश्वविद्यालय की वेबसाइट https://csjmu.ac.in या संबंधित विभाग/कार्यालय देखें। पुस्तकालय से जुड़े प्रश्नों में मैं सहायता कर सकता हूँ।")
        self._log_unanswered(message, lang, kind="out_of_scope")
        return self._pack(lang, "out_of_scope", txt, offer_web=True, web_query=message + " CSJMU",
                          suggestions=self._chips(["timings", "membership", "eresources"], lang))

    @staticmethod
    def _strip_generic(t: str) -> str:
        t = re.sub(r"[?!।]+$", "", t or "").strip()
        words = [w for w in t.split() if w.lower() not in GENERIC_WORDS]
        return " ".join(words).strip(" .,:;-\"'")

    @staticmethod
    def _hindi_to_catalogue(term: str) -> str:
        """The SOUL catalogue is in Roman script; map common Hindi subject words to English."""
        t = term
        for hi, en in sorted(HI_SUBJECTS.items(), key=lambda x: -len(x[0])):
            t = t.replace(hi, en)
        return t.strip()

    def _books(self, kind: str, term: str, lang: str, original: str) -> dict:
        shown_term = term
        if re.search(r"[\u0900-\u097F]", term):
            term = self._hindi_to_catalogue(term)
        results, live, note = self.opac.search(kind, term, 10)
        if not results and term != shown_term:
            # Hindi term could not be mapped
            txt = (f"पुस्तकालय कैटलॉग अंग्रेज़ी (रोमन) लिपि में है। कृपया विषय/शीर्षक अंग्रेज़ी में लिखें, जैसे *books on {term}*।")
            return self._pack(lang, "opac", txt, books=[], live=live, suggestions=self._chips(["opac_help"], lang))
        term = shown_term if results and term == shown_term else term
        label = {"accno": "accession number", "author": "author", "subject": "subject", "title": "title"}.get(kind, "catalogue")
        if not results:
            txt = (f"I could not find any book in the library catalogue for **{term}** ({label}). Try another spelling, a broader subject, or the author's surname."
                   if lang == "en" else f"पुस्तकालय कैटलॉग में **{term}** ({label}) के लिए कोई पुस्तक नहीं मिली। दूसरी वर्तनी, व्यापक विषय या लेखक का उपनाम आज़माएँ।")
            self._log_unanswered(original, lang, kind="opac")
            return self._pack(lang, "opac", txt, books=[], live=live, offer_web=True, web_query=term,
                              suggestions=self._chips(["opac_help", "edds", "delnet"], lang))
        n = len(results)
        avail = sum(r["available"] or 0 for r in results) if live else None
        if lang == "hi":
            txt = f"**{term}** के लिए कैटलॉग में {n} शीर्षक मिले" + (f"; इस समय {avail} प्रति उपलब्ध।" if live else "।")
            if not live:
                txt += "\n_(लाइव पुस्तकालय प्रणाली अभी उपलब्ध नहीं है; यह ऑफ़लाइन कैटलॉग से है, इसलिए उपलब्धता नहीं दिखाई जा सकती।)_"
        else:
            txt = f"Found {n} title(s) in the catalogue for **{term}**" + (f"; {avail} cop{'y is' if avail == 1 else 'ies are'} available right now." if live else ".")
            if not live:
                txt += "\n_(The live library system is not reachable at the moment; results are from the offline catalogue, so availability cannot be shown.)_"
        # shelf location (from SOUL's RFID location map) — spoken out for up to 3 titles, otherwise shown on the cards
        if live and n <= 3:
            for r in results:
                loc = r.get("location_text")
                if loc and lang == "hi":
                    loc = re.sub(r"\bHall\b", "हॉल", loc); loc = re.sub(r"\bAlmirah\b", "अलमारी", loc); loc = re.sub(r"\bRack\b", "रैक", loc); loc = re.sub(r"\bShelf\b", "शेल्फ", loc)
                if loc:
                    txt += (f"\n📍 **{r['title']}** — {'उपलब्ध प्रति' if r.get('location_available') else 'प्रति'}: {loc}।" if lang == "hi"
                            else f"\n📍 **{r['title']}** — {'available copy at' if r.get('location_available') else 'shelved at'} {loc}.")
                else:
                    txt += (f"\n📍 **{r['title']}** — शेल्फ स्थान दर्ज नहीं है; कृपया काउंटर पर पूछें।" if lang == "hi"
                            else f"\n📍 **{r['title']}** — shelf location not recorded yet; please ask at the counter.")
        return self._pack(lang, "opac", txt, books=results, live=live,
                          source_label="Live library catalogue (SOUL)" if live else "Offline catalogue copy",
                          suggestions=self._chips(["borrow_limits", "circulation_timings", "my_account"], lang))

    # ------------------------------------------------------------------
    def _remember_books(self, mem: analytics.Memory, kind: str, term: str, r: dict):
        if r.get("books"):
            b = r["books"][0]
            if kind == "accno":
                mem.accno = term; mem.title = b["title"]
            else:
                mem.title = b["title"] if len(r["books"]) == 1 else None
                mem.subject = term
                mem.accno = b["accnos"][0] if len(r["books"]) == 1 and b.get("accnos") else None
            mem.metric = None

    def _analytics(self, plan: analytics.Plan, message: str, lang: str, who: dict | None, mem: analytics.Memory) -> dict:
        staff = bool(who and who.get("role") == "staff")
        staff_role = (who or {}).get("staff_role") or ("admin" if staff else None)
        member = who.get("mem_cd") if who and who.get("role") == "member" else None
        if not db.healthy():
            err = db.last_error()
            txt = ("लाइव पुस्तकालय प्रणाली (SOUL) से संपर्क नहीं हो पा रहा है, इसलिए यह गणना अभी संभव नहीं है। कृपया बाद में प्रयास करें या स्टाफ से कहें।"
                   if lang == "hi" else "The live library system (SOUL) is not reachable, so I cannot compute this right now. Please try again later or inform the library staff.")
            if staff and err:
                txt += f"\n\n`{err}`"
            return self._pack(lang, "analytics:" + plan.metric, txt, live=False)
        try:
            res = analytics.run(plan, message, member, staff)
            if staff and staff_role == "circulation" and plan.metric in analytics.REPORTS_ROLE_ONLY:
                res = {"kind": "role_denied"}
        except Exception as e:  # pragma: no cover - depends on real schema
            log.exception("analytics failed: %s", e)
            self._log_unanswered(message, lang, kind="analytics_error:" + str(e)[:200])
            txt = ("क्षमा करें, यह प्रश्न चलाते समय डेटाबेस त्रुटि हुई। स्टाफ को सूचित कर दिया गया है।" if lang == "hi"
                   else "Sorry, a database error occurred while answering that. It has been logged for the library staff.")
            if staff:
                txt += f"\n\n`{str(e)[:300]}`"
            return self._pack(lang, "analytics:" + plan.metric, txt, live=True)
        text, tbl, follow = format_answer(res, plan, lang)
        if res.get("kind") in ("need_login",):
            return self._pack(lang, "member_login", text, need_login=True, live=True)
        # remember context for follow-ups
        mem.metric = plan.metric
        if plan.accno: mem.accno = plan.accno; mem.title = res.get("title") or mem.title
        if plan.title: mem.title = plan.title
        if plan.subject: mem.subject = plan.subject
        if plan.department: mem.department = plan.department
        if plan.dates.set: mem.dates = plan.dates
        mem.hours = plan.hours
        if plan.member: mem.member = plan.member
        if tbl:
            mem.last_columns, mem.last_rows, mem.last_title = tbl["columns"], tbl["rows"], f"{plan.metric}"
        chips = [{"label": f, "text": f} for f in follow][:4]
        if res.get("kind") == "staff_only" and not member:
            chips.append({"label": "Staff login" if lang == "en" else "स्टाफ लॉगिन", "text": "__staff_login__"})
        elif res.get("kind") == "staff_only":
            chips = [{"label": l, "text": q} for l, q in [("My issued books", "my issued books"), ("My fines", "my fines"), ("My visits", "how many times have I visited")]]
        intent = "role_denied" if res.get("kind") == "role_denied" else ("staff_only" if res.get("kind") == "staff_only" else "analytics:" + plan.metric)
        return self._pack(lang, intent, text, table=tbl, live=True, exportable=bool(tbl),
                          source_label="Live library system (SOUL)", suggestions=chips)

    # ------------------------------------------------------------------
    def _kb_answer(self, message: str, hits, lang: str, strong: bool) -> dict:
        entry, score = hits[0]
        answer = self.kb.answer(entry, lang)
        # optional LLM phrasing, grounded on the top entries only
        ctx = [f"[{e['topic']}] (source: {e['source']})\n{self.kb.answer(e, lang)}" for e, _ in hits]
        phrased = llm.grounded_answer(message, ctx, lang) if strong else None
        text = phrased or answer
        follow = list(entry.get("followups", []))
        if not strong:
            alt = [e["id"] for e, _ in hits[1:] if e["id"] != entry["id"]]
            follow = alt + follow
            text += ("\n\n_If this is not what you meant, pick a topic below or ask differently._"
                     if lang == "en" else "\n\n_यदि आपका प्रश्न यह नहीं था, तो नीचे से विषय चुनें या अलग तरह से पूछें।_")
        return self._pack(lang, "kb:" + entry["id"], text, sources=[entry["source"]],
                          source_label="Central Library website", suggestions=self._chips(follow, lang), confidence=round(score, 2))

    def _fallback(self, message: str, lang: str, hits) -> dict:
        txt = ("I answer only from the Central Library's official information, and I could not find this there. "
               "You can pick a topic below, search the catalogue (e.g. *books on physics*), e-mail library@csjmu.ac.in, "
               "or press **Search the web** to look it up on the internet (not verified by the library)."
               if lang == "en" else
               "मैं केवल केंद्रीय पुस्तकालय की आधिकारिक जानकारी से उत्तर देता हूँ, और यह उसमें नहीं मिला। "
               "नीचे से कोई विषय चुनें, कैटलॉग खोजें (जैसे *भौतिकी पर किताबें*), library@csjmu.ac.in पर ईमेल करें, "
               "या **वेब पर खोजें** दबाएँ (पुस्तकालय द्वारा सत्यापित नहीं)।")
        ids = [e["id"] for e, _ in hits][:2] + ["timings", "membership", "eresources", "opac_help"]
        return self._pack(lang, "fallback", txt, suggestions=self._chips(ids, lang), offer_web=True, web_query=message)

    STAFF_EXAMPLES = [("Top 10 readers this year", "top 10 readers this year"),
                      ("Most issued books this year", "most issued books this year"),
                      ("Books on computer science", "how many books on computer science"),
                      ("Issues last month", "how many books were issued last month"),
                      ("Department-wise issues", "department wise issues this year"),
                      ("Overdue list", "overdue list"),
                      ("Visits last 7 days", "library visits last 7 days"),
                      ("Members with dummy DOB", "members with dummy date of birth"),
                      ("Members without e-mail", "members without email")]

    def _staff_fallback(self, lang: str) -> dict:
        txt = ("I could not work out which report you need. Library statistics questions I understand look like:\n"
               "- *top 10 readers this year* / *top 5 students last month*\n"
               "- *most issued books in chemistry this year* / *which book was issued most times*\n"
               "- *how many books on library science* / *total books of computer science*\n"
               "- *how many books were issued today / last month / in session 2024-25*\n"
               "- *how many times was accession 163824 issued* / *who has 163824*\n"
               "- *department wise issues this year*, *overdue list*, *visits last 7 days*, *report no dues*\n"
               "Please rephrase using one of these, or pick a chip below."
               if lang == "en" else
               "मैं समझ नहीं पाया कि कौन-सी रिपोर्ट चाहिए। ऐसे पूछें:\n"
               "- *इस वर्ष के टॉप 10 पाठक* (top 10 readers this year)\n"
               "- *इस वर्ष सबसे ज़्यादा इश्यू हुई किताबें*\n"
               "- *library science पर कितनी किताबें हैं*\n"
               "- *पिछले महीने कितनी किताबें इश्यू हुईं*\n"
               "- *overdue list*, *department wise issues*, *report no dues*")
        return self._pack(lang, "staff_help", txt, suggestions=[{"label": a, "text": b} for a, b in self.STAFF_EXAMPLES])

    # ------------------------------------------------------------------
    def _chips(self, ids: list[str], lang: str) -> list[dict]:
        out, seen = [], set()
        for i in ids:
            e = self.kb.get(i)
            if not e or i in seen:
                continue
            seen.add(i)
            qs = e.get("questions", [])
            hi_q = next((q for q in qs if detect_lang(q) == "hi"), None)
            text = (hi_q if lang == "hi" and hi_q else (qs[0] if qs else e.get("topic", i)))
            out.append({"label": (e.get("topic_hi") if lang == "hi" else None) or e.get("topic", i), "text": text})
        return out[:5]

    def _pack(self, lang, intent, text, **extra) -> dict:
        d = {"reply": text, "lang": lang, "intent": intent, "books": [], "web": [], "suggestions": [], "sources": [],
             "live": None, "offer_web": False, "need_login": False, "source_label": "", "ts": datetime.now().isoformat(timespec="seconds")}
        d.update(extra)
        return d

    def _log_unanswered(self, message: str, lang: str, kind: str = "kb"):
        try:
            with open(self._unanswered, "a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind, "lang": lang, "q": message}, ensure_ascii=False) + "\n")
        except Exception:  # pragma: no cover
            pass
