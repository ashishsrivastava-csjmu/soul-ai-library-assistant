# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""
Analytics engine ("option A"): understands library questions in English / Hindi /
Hinglish, extracts WHAT is asked (metric), ABOUT WHAT (book, member, subject,
department, status), and WHEN (date range), remembers the conversation, and
answers with read-only SQL on the SOUL database.

Tables / views used (all confirmed in the library's existing code or SSMS):
  dbo.Location(p852 AccNo, k852 ClassNo, RecID, Department, Status)
  dbo.Biblidetails(RecID, Tag, SbFld, FValue)      MARC: 245a title, 245c author, 650a subject
  dbo.locationRfid(p852, LocationId) + dbo.Mapped_Location(Id, Location)
  dbo.VCmpltIssue(mem_cd, acc_no, iss_dt, due_dt, user_cd)         issue transactions
  dbo.VCmpltIssueDetails(... + FValue title, f852, mem names, mem_ctgry, mem_inst, mem_dept, mem_degree)
  dbo.VAccnTitle(RecID, p852, FValue, f852)
  dbo.t_issue(mem_cd, acc_no, iss_dt)  dbo.t_receive(mem_cd, accn_no, recv_dt)
  dbo.t_memfine(mem_cd, accn_no, ret_dt, fine_amt, slip_no)  dbo.t_memdue(mem_cd, slip_no, slip_dt, due_amt)
  dbo.m_member, dbo.m_ctgry, dbo.m_fcltydept, dbo.m_branchmaster, dbo.visitorLog(mem_cd, visit, DateTime)
  Staff report views: issue_department_wise, OverdueRem, OverdueRemindermail, nodueslist, Counttable,
  CounttableUserwise, KisokIssue, DropBoxReturn, ALMReturn
"""
from __future__ import annotations

import calendar
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from . import db, subjects

log = logging.getLogger("analytics")

# ---------------------------------------------------------------------------
# 1. Question understanding
# ---------------------------------------------------------------------------
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
MONTHS.update({"जनवरी": 1, "फरवरी": 2, "मार्च": 3, "अप्रैल": 4, "मई": 5, "जून": 6, "जुलाई": 7, "अगस्त": 8,
               "सितंबर": 9, "सितम्बर": 9, "अक्टूबर": 10, "नवंबर": 11, "नवम्बर": 11, "दिसंबर": 12, "दिसम्बर": 12})

@dataclass
class DateRange:
    start: date | None = None
    end: date | None = None      # inclusive
    label: str = ""

    @property
    def set(self) -> bool:
        return self.start is not None

    def sql(self, col: str) -> tuple[str, list]:
        if not self.set:
            return "", []
        return f" AND {col} >= ? AND {col} < ? ", [self.start, self.end + timedelta(days=1)]


@dataclass
class TimeWindow:
    """Time of day filter, in minutes after midnight: 'after 6 pm' -> start 1080."""
    start: int | None = None
    end: int | None = None         # exclusive
    label: str = ""

    @property
    def set(self) -> bool:
        return self.start is not None or self.end is not None

    def sql(self, col: str) -> tuple[str, list]:
        """Integer comparison (works with every ODBC driver, unlike TIME parameters)."""
        if not self.set:
            return "", []
        expr = f"(DATEPART(hour, {col}) * 60 + DATEPART(minute, {col}))"
        out, params = "", []
        if self.start is not None:
            out += f" AND {expr} >= ? "; params.append(self.start)
        if self.end is not None:
            out += f" AND {expr} < ? "; params.append(self.end)
        return out, params


_T = r"(\d{1,2})(?:\s*[:.]\s*(\d{2}))?\s*(a\.?m\.?|p\.?m\.?|baje|hrs?|hours|o'?clock)?"
_TIME_TOKEN = re.compile(r"^" + _T + r"$", re.I)
TIME_BETWEEN_RE = re.compile(r"\bbetween\s+(" + _T + r")\s+(?:and|to|-)\s+(" + _T + r")|\b(?:from\s+)?(" + _T + r")\s*(?:to|-|se)\s*(" + _T + r")(?=\s|$|\?|,)", re.I)
TIME_AFTER_RE = re.compile(r"\b(?:after|post|since|from|later than|beyond)\s+(" + _T + r")|(" + _T + r")\s+(?:ke baad|ke bad|baad|bad|onwards|के बाद|बाद)", re.I)
TIME_BEFORE_RE = re.compile(r"\b(?:before|till|until|upto|up to|earlier than)\s+(" + _T + r")|(" + _T + r")\s+(?:se pehle|se pahle|pehle|से पहले|पहले)", re.I)
_EVENING = re.compile(r"\b(?:shaam|sham|evening)\b|शाम", re.I)


def _mins(tok: str, hint_pm: bool = False) -> int | None:
    """'6 pm' -> 1080, '18:00' -> 1080, '6:30pm' -> 1110. Needs am/pm, a colon, 'baje' or 'hrs' to count as a time."""
    m = _TIME_TOKEN.match((tok or "").strip())
    if not m:
        return None
    h, mi, suf = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower().replace(".", "")
    if not suf and m.group(2) is None:
        return None                           # a bare number is a day count, not a time
    if h > 24 or mi > 59:
        return None
    if suf.startswith("p") or (hint_pm and suf in ("", "baje") and h < 12):
        if h < 12: h += 12
    elif suf.startswith("a") and h == 12:
        h = 0
    return min(h * 60 + mi, 24 * 60)


def _fmt_mins(x: int) -> str:
    h, m = divmod(x, 60)
    return f"{(h % 12) or 12}:{m:02d} {'AM' if h < 12 or h == 24 else 'PM'}"


def parse_time_window(text: str) -> TimeWindow:
    t = re.sub(r"\b(ist|i\.s\.t\.?)\b", "", text, flags=re.I)
    pm = bool(_EVENING.search(t))
    m = TIME_BETWEEN_RE.search(t)
    if m:
        a_tok, b_tok = (m.group(1), m.group(5)) if m.group(1) else (m.group(9), m.group(13))
        a, b = _mins(a_tok, pm), _mins(b_tok, pm)
        if a is None and b is not None and re.fullmatch(r"\s*\d{1,2}\s*", a_tok or ""):
            suf = re.search(r"(a\.?m|p\.?m)", b_tok, re.I)
            a = _mins(a_tok.strip() + (" " + suf.group(1) if suf else ":00"), pm)    # "between 6 and 9 pm"
        if a is not None and b is not None and b > a:
            return TimeWindow(a, b, f"between {_fmt_mins(a)} and {_fmt_mins(b)}")
    m = TIME_AFTER_RE.search(t)
    if m:
        a = _mins(m.group(1) or m.group(5), pm)
        if a is not None:
            return TimeWindow(a, None, f"after {_fmt_mins(a)}")
    m = TIME_BEFORE_RE.search(t)
    if m:
        b = _mins(m.group(1) or m.group(5), pm)
        if b is not None:
            return TimeWindow(None, b, f"before {_fmt_mins(b)}")
    return TimeWindow()



def parse_dates(text: str, today: date | None = None) -> DateRange:
    t = (today or date.today())
    s = text.lower()
    # explicit dd-mm-yyyy ... dd-mm-yyyy
    ds = re.findall(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", s)
    if len(ds) >= 2:
        a = date(int(ds[0][2]), int(ds[0][1]), int(ds[0][0])); b = date(int(ds[1][2]), int(ds[1][1]), int(ds[1][0]))
        return DateRange(min(a, b), max(a, b), f"{min(a,b):%d-%m-%Y} to {max(a,b):%d-%m-%Y}")
    if len(ds) == 1:
        a = date(int(ds[0][2]), int(ds[0][1]), int(ds[0][0]))
        if re.search(r"\b(since|from|after|se|के बाद|से)\b", s):
            return DateRange(a, t, f"since {a:%d-%m-%Y}")
        return DateRange(a, a, f"{a:%d-%m-%Y}")
    m = re.search(r"\b(last|past|pichle|pichhle|पिछले)\s+(\d{1,3})\s*(days?|din|दिन|weeks?|hafte|सप्ताह|months?|mahine|महीन\S*|years?|saal|sal|साल|वर्ष)", s)
    if m:
        n = int(m.group(2)); u = m.group(3)
        days = n * (7 if u.startswith(("week", "haft", "सप्ताह")) else 30 if u.startswith(("month", "mahin", "महीन")) else 365 if u.startswith(("year", "saal", "sal", "साल", "वर्ष")) else 1)
        return DateRange(t - timedelta(days=days), t, f"last {n} {u}")
    if re.search(r"\b(today|aaj|आज)\b", s):
        return DateRange(t, t, "today")
    if re.search(r"\b(yesterday|kal|कल)\b", s):
        return DateRange(t - timedelta(days=1), t - timedelta(days=1), "yesterday")
    if re.search(r"\b(this|is|इस)\s+(week|hafte|सप्ताह)", s):
        st = t - timedelta(days=t.weekday()); return DateRange(st, t, "this week")
    if re.search(r"\b(last|pichle|pichhle|पिछले)\s+(week|hafte|सप्ताह)", s):
        st = t - timedelta(days=t.weekday() + 7); return DateRange(st, st + timedelta(days=6), "last week")
    if re.search(r"\b(this|is|इस)\s+(month|mahine|महीने|माह)", s):
        return DateRange(t.replace(day=1), t, "this month")
    if re.search(r"\b(last|pichle|pichhle|पिछले)\s+(month|mahine|महीने|माह)", s):
        first = t.replace(day=1); last_end = first - timedelta(days=1)
        return DateRange(last_end.replace(day=1), last_end, "last month")
    if re.search(r"\b(this|current|is|इस)\s+(year|saal|sal|साल|वर्ष)", s):
        return DateRange(date(t.year, 1, 1), t, f"{t.year}")
    if re.search(r"\b(last|previous|pichle|pichhle|पिछले)\s+(year|saal|sal|साल|वर्ष)", s):
        return DateRange(date(t.year - 1, 1, 1), date(t.year - 1, 12, 31), f"{t.year-1}")
    # month name + optional year
    for name, num in sorted(MONTHS.items(), key=lambda x: -len(x[0])):
        m = re.search(rf"\b{re.escape(name)}\b\s*,?\s*(\d{{4}})?", s)
        if m and len(name) >= 3:
            y = int(m.group(1)) if m.group(1) else (t.year if num <= t.month else t.year - 1)
            last = calendar.monthrange(y, num)[1]
            return DateRange(date(y, num, 1), date(y, num, last), f"{calendar.month_name[num]} {y}")
    # academic / fiscal "2024-25"
    m = re.search(r"\b(20\d{2})\s*[-–]\s*(\d{2,4})\b", s)
    if m:
        y1 = int(m.group(1)); y2 = int(m.group(2)); y2 = y2 if y2 > 100 else 2000 + y2
        return DateRange(date(y1, 7, 1), date(y2, 6, 30), f"session {y1}-{str(y2)[-2:]}")
    # bare year
    m = re.search(r"\b(20[0-4]\d)\b", s)
    if m:
        y = int(m.group(1)); return DateRange(date(y, 1, 1), date(y, 12, 31), str(y))
    return DateRange()


METRIC_PATTERNS = [
    ("report", r"(^|\b)(report|list|show|generate|download|export|prepare|print|members?|students?)\b.*\b(overdue|no ?dues?|department ?wise|kiosk|drop ?box|alm|count ?table|reminder|dummy|date of birth|dob|without e-?mail|no e-?mail|missing e-?mail|without mobile|no mobile)\b|\b(dummy|missing|wrong|fake) (dob|date of birth|e-?mail|mobile)"),
    ("visits", r"(\bvisit|visits|visited|footfall|gate entr|entries|walk[- ]?ins?|attendance|kitni baar (aaya|gaya|aaye|gaye)|कितनी बार (आया|आए|गया|गए)|आगमन|पुस्तकालय (आया|आए|गया))"),
    ("frequency", r"(how many times?\b|how much time(s)? (is|was|has|have|this|that|the|it)|no\.? of times|number of times|kitni (baar|bar)|kitne (baar|bar)|kai baar|kitni dafa|कितनी बार|frequency|times issued|issue count of|issued how many|baar issue|बार इश्यू|circulation of|how often)"),
    ("top_books", r"(most issued|most popular|most borrowed|most read|top\s*\d*\s*(books?|titles?)|sabse (zyada|jyada|adhik)\s*(issue|padhi|popular)|सबसे (ज़्यादा|ज्यादा|अधिक)\s*(इश्यू|पढ़ी|लोकप्रिय)|best ?sellers?|highest issued|trending|(issued|read|borrowed|circulated|taken|lent)\s+(the\s+)?(many|most|maximum|max|highest|more|several)\s*(number of\s+)?(times|often)?|(many|most|maximum|max|highest)\s+(times|number of times)\s+(issued|read|borrowed)|(most|maximum|highest)\s+(issues|circulation|demand)|in (high|most) demand|popular (books?|titles?)|(zyada|jyada|adhik) (baar|bar) (issue|padhi)|(ज़्यादा|ज्यादा|अधिक) बार (इश्यू|पढ़ी))"),
    ("top_readers", r"(top\s*\d*\s*(readers?|borrowers?|members?|students?|users?)|best\s*\d*\s*readers?|(readers?|members?|students?) (who|with) (the )?(most|maximum|highest) (issues?|books?)|(most|maximum) books (issued|borrowed|read) by|most active (readers?|members?|students?|borrowers?)|who (reads|borrows|issues) (the )?most|sabse (zyada|jyada|adhik) (padhne|kitabe?n? lene)|सबसे (ज़्यादा|ज्यादा) (पढ़ने|किताबें))"),
    ("dept_issues", r"((department|dept|vibhag|विभाग)[- ]?wise|by department|per department|each department|which department|kis (department|vibhag)|किस विभाग|department (stats|statistics|report))"),
    ("overdue", r"(overdue|over due|defaulters?|late returns?|not returned|pending return|due passed|samay par (nahi|nahin) (lautai|jama)|ओवरड्यू|बकाया किताब|देर से|विलंबित)"),
    ("who_has", r"(who has|who have|whom .* issued|with whom|kiske paas|kisne (issue|liya)|किसके पास|किसने (इश्यू|लिया)|currently (issued|borrowed) to|current borrower|who (took|borrowed|issued))"),
    ("member_history", r"(history|previously (issued|borrowed)|past issues|pehle (li|issue)|पहले (ली|इश्यू)|all books (issued|borrowed)|borrowing record|issue record|itihas|इतिहास)"),
    ("member_books", r"(issued to me|my (issued |current )?books|books (i|which i) (have|borrowed|issued)|meri (kitabe?n?|books)|mere (paas|naam)|मेरी (किताबें|पुस्तकें)|मेरे (पास|नाम)|books issued to (member|student|user|id)?|issued books of|(member|student|user) (id|code|no)\.?\s*\w+|books on (member|id)|currently issued)"),
    ("fines", r"((my|mera|meri|mere|मेरा|मेरी|मेरे|do i (have|owe)|i owe|pending|outstanding|balance|member \S+|student \S+).*(\bfine|dues?\b|penalt|jurmana|जुर्माना|बकाया))|((\bfine|dues?\b|jurmana|जुर्माना|बकाया).*(\bmy\b|mera|meri|mere|मेरा|मेरी|मेरे|pending|outstanding|on me|mujh ?par|मुझ पर|member \S+))"),
    ("new_additions", r"(new (additions?|arrivals?|books)|recently added|newly added|latest (books|additions)|nayi (kitabe?n?|books)|नई (किताबें|पुस्तकें))"),
    ("issue_count", r"(how many (books )?(were |are |got |have been )?(issued|returned|borrowed|circulated)|total (issues?|returns?|circulation|transactions)|issue (statistics|stats|report)|number of (issues?|returns?)|kitni (kitabe?n?|books) (issue|jama|return)|कितनी (किताबें|पुस्तकें) (इश्यू|जमा|वापस)|circulation (count|statistics)|^(issues?|circulation|book issues?)\s+(by|of|from|in|for|during)\b|\b(issues?|circulation) (by|of) (the )?\w+ (students?|department|dept|members?|scholars?)|kitne issue|कितने इश्यू)"),
    ("status_count", r"(how many (books|copies) (are )?(available|issued|missing|lost)|status (wise|count|summary)|available copies|kitni (kitabe?n?|copies) (available|uplabdh)|कितनी (प्रतियाँ|किताबें) उपलब्ध)"),
    ("subject_count", r"((how many|total|totals?\s+numbers?\s+of|total\s+no\.?\s+of|numbers?\s+of|no\.?\s+of|count\s+of|kitni|कितनी)\s+(\w+\s+){0,2}?(books?|titles?|copies|volumes|kitabe?n?|किताबें|पुस्तकें)\s+((are|is|do we have|we have|have|available|there|exist|in the library|in library|you have)\s+){0,3}(on|about|related to|relating to|regarding|of|in|for|under|par|पर)\s+)|(\b[\w ]{3,40}\s+(ki|की)\s+(kitni|कितनी)\s+(kitabe?n?|books|किताबें|पुस्तकें))"),
]
METRIC_RES = [(k, re.compile(p, re.I)) for k, p in METRIC_PATTERNS]

ACC_RE = re.compile(r"\b(?:acc(?:ession)?\.?\s*(?:no\.?|number|num)?|book\s*(?:no|id)|परिग्रहण(?:\s*संख्या)?)\s*[:#-]?\s*([A-Za-z]{0,3}\d{3,8})\b", re.I)
BARE_NUM_RE = re.compile(r"\b(\d{4,8})\b")
MEMBER_RE = re.compile(r"\b(?:member|mem|student|user|reader|scholar|id|code|roll|सदस्य)\s*(?:id|code|no\.?|number|कोड|संख्या)?\s*[:#-]?\s*([A-Za-z]{0,4}[-/]?\d{2,10}(?:[-/]\d{1,6})?)\b", re.I)
DEPT_RE = re.compile(r"(?:\b(?:department|dept|vibhag|विभाग)\s+(?:of\s+)?([A-Za-z&. ]{3,40}?)(?=\s+(?:in|for|during|since|last|this|from|between|\d)\b|\s*[?,.]|$))|(?:\b([A-Za-z&.]{3,30}(?: [A-Za-z&.]{3,30})?)\s+(?:department|dept|students?|vibhag|विभाग)\b)", re.I)
SUBJECT_RE = re.compile(r"\b(?:on|about|related to|regarding|of|in|par|पर)\s+([A-Za-zऀ-ॿ][\wऀ-ॿ &.-]{2,50}?)(?:\s+(?:subject|topic|विषय|books?|titles?|kitabe?n?|किताबें|पुस्तकें|issued|in|during|for|from|since|between|this|last|\d)|\?|$)", re.I)
TOPN_RE = re.compile(r"\btop\s*(\d{1,3})|(\d{1,3})\s*(?:most|sabse|सबसे)", re.I)
TITLE_QUOTE_RE = re.compile(r"[\"“'‘]([^\"”'’]{3,120})[\"”'’]")

STOP_SUBJECT = {"library", "the library", "member", "members", "students", "this", "that", "it", "me", "my", "us",
                "department", "all", "total", "books", "book", "library science subject"}


SUBJ_AFTER_BOOKS = re.compile(r"\b(?:books?|titles?|copies|volumes|kitabe?n?|किताबें|पुस्तकें)\s+(?:(?:are|is|do we have|we have|have|available|there|in the library)\s+){0,3}"
                              r"(?:on|about|related to|relating to|regarding|of|in|for|under|par|पर)\s+(?:the\s+)?(?:subject\s+(?:of\s+)?)?([A-Za-zऀ-ॿ][\wऀ-ॿ &.-]{1,50})", re.I)
SUBJ_BAD = re.compile(r"\b(that|which|has|have|been|was|were|is|are|many|most|times|issued|read|borrowed|me|my|this|last|year|month|week|today|kitni|kitne|kitna|hai|hain|kya)\b", re.I)
SUBJ_TAIL = re.compile(r"\s+(?:subject|topic|books?|titles?|please|pls|plz|in the library|in library|available|issued|during|since|from|between|in \d{4}|\d.*|(?:this|last|current|previous|past|today|yesterday)\b.*)$", re.I)


_FILLER = re.compile(r"\.\.|[,;!?]|\s+(?:please|pls|plz|kindly|with|along|including|provide|give|show|tell|send|and also|also|"
                     r"details?|author|authors|accession|acc\.?|title and|list|in detail|batao|bataiye|dikhao)\b", re.I)


def _subject(t: str) -> str | None:
    """'total numbers of books of computer science' -> 'computer science'; 'how many books are related to library science' -> 'library science'."""
    cands = [m.group(1) for m in SUBJ_AFTER_BOOKS.finditer(t)] or [m.group(1) for m in SUBJECT_RE.finditer(t)]
    for c in cands:
        c = _FILLER.split(c, maxsplit=1)[0]
        c = c.strip(" .?!,")
        c = re.sub(r"^(?:(?:how )?many\s+)?(?:times?|time)\s+(?:the\s+|of\s+)?", "", c, flags=re.I)   # "time library science" -> "library science"
        for _ in range(3):
            c = SUBJ_TAIL.sub("", c).strip(" .?!,")
        c = re.split(r"\s+(?:in|during|for|from|since|between|by)\s+|\s+(?:are|is|was|were|do|does|have|has|available|issued)\b", c, maxsplit=1)[0].strip()
        if len(c) < 2 or c.lower() in STOP_SUBJECT or SUBJ_BAD.search(c) or parse_dates(c).set or ACC_RE.search(c):
            continue
        return c
    return None



@dataclass
class Plan:
    metric: str
    accno: str | None = None
    title: str | None = None
    member: str | None = None
    subject: str | None = None
    department: str | None = None
    author: str | None = None
    dates: DateRange = field(default_factory=DateRange)
    hours: TimeWindow = field(default_factory=TimeWindow)
    top_n: int = 10
    used_context: list[str] = field(default_factory=list)


@dataclass
class Memory:
    """Per-conversation memory for follow-ups ('that book', 'same for 2025')."""
    accno: str | None = None
    title: str | None = None
    member: str | None = None
    subject: str | None = None
    department: str | None = None
    dates: DateRange = field(default_factory=DateRange)
    hours: TimeWindow = field(default_factory=TimeWindow)
    metric: str | None = None
    last_rows: list[dict] = field(default_factory=list)
    last_columns: list[str] = field(default_factory=list)
    last_title: str = ""


# ---------------------------------------------------------------------------
# 1b. Second pass: infer the question type from its ingredients.
#     The phrase rules above catch common wordings; this catches the rest
#     ("name the student who spend more time in the library", "total
#     computer science books please", "total title and copy in the library").
# ---------------------------------------------------------------------------
_F = {
    "qty":    r"\b(how many|how much|total|totals|count|number|numbers|no\.? of|kitne|kitni|kitna)\b|कितन",
    "rank":   r"\b(top|most|maximum|max|highest|more|best|longest|leading|frequent|regular|sabse|zyada|jyada|adhik)\b|सबसे|ज़्यादा|ज्यादा|अधिक",
    "person": r"\b(students?|readers?|members?|users?|who|whom|person|people|persons|scholars?|faculty|teachers?|name the|names of|naam|kaun|kisne|kis ne)\b|कौन|किसने|छात्र|पाठक|सदस्य",
    "book":   r"\b(books?|titles?|copy|copies|volumes?|kitabe?n?|collection|holdings?)\b|किताब|पुस्तक|प्रति",
    "time":   r"\b(time|hours?|spend|spends|spent|spending|stay|stays|stayed|sits?|sat|duration|samay|ghante)\b|समय|घंटे",
    "visit":  r"\b(visits?|visited|visiting|came|come|comes|footfall|entry|entries|attendance|walk[- ]?ins?|aaya|aate)\b|आए|आते|आगमन",
    "issue":  r"\b(issues?|issued|borrow|borrowed|borrows|read|reads|lend|lent|circulat\w*|taken|took)\b|इश्यू|पढ़",
    "rule":   r"\b(can i|can a|can we|can one|may i|allowed|limit|rules?|policy|how to|how do i|procedure|kaise|fee|fees|charges?|timings?|open|close|when|kab|e-?books?|e-?journals?|databases?|thes[ie]s|journals?|magazines?|newspapers?|le sakte|le sakta|le sakti|sakte|milti|milegi)\b|सकते|सकता|सकती",
}
_FR = {k: re.compile(v, re.I) for k, v in _F.items()}
SUBJ_BEFORE_BOOKS = re.compile(r"\b(?:total|how many|count of|number of|numbers of|no\.? of|kitni)\s+(?:no\.?\s+of\s+|number of\s+|numbers of\s+)?"
                               r"([a-z][a-z &.-]{2,40}?)\s+(?:books?|titles?|copies|volumes)\b", re.I)
_NOT_SUBJ = {"the", "all", "the total", "number", "numbers", "no of", "number of", "total", "available", "issued", "library", "our", "your", "these", "those"}


AUTHOR_RE = re.compile(r"\b(?:by|of|from)\s+(?:the\s+)?(?:author|writer|lekhak)\s*[:-]?\s*(?P<a>[^?]+)"
                       r"|\b(?:author|writer|lekhak|लेखक)\s*(?:name|named|is|:|-)?\s+(?P<b>[^?]+)"
                       r"|\bwritten\s+by\s+(?P<c>[^?]+)"
                       r"|\b(?:books?|titles?|copies)\s+by\s+(?P<d>[^?]+)"
                       r"|^(?P<e>[A-Za-z][A-Za-z .]{2,40}?)\s+(?:ki|की)\s+(?:likhi\s+|लिखी\s+)?(?:(?:kitni|कितनी)\s+)?(?:kitabe?n?|books|किताबें|पुस्तकें)", re.I)
_AUTHOR_END = re.compile(r"\s+(?:in|from|during|this|last|since|between|please|pls|with|and|issued|available|are|is|were|was|"
                         r"which|that|kitni|kitne|ki|ke|in the library|library)\b.*$|[,;!?].*$|\.$", re.I)


def _author(t: str) -> str | None:
    m = AUTHOR_RE.search(t)
    if not m:
        return None
    a = next(g for g in m.groups() if g)
    a = re.sub(r"^(?:the\s+)?(?:author|writer|lekhak)\s*[:-]?\s*", "", a.strip(), flags=re.I)
    a = _AUTHOR_END.sub("", " " + a).strip(" .'\"")
    words = a.split()
    if not words or len(words) > 5 or a.lower() in ("the", "author", "authors", "this", "me", "him", "her"):
        return None
    if m.group("e") and subjects.resolve(a).layer != "unmapped":
        return None                       # "library science ki kitni kitabe" is a subject, not an author
    return a



def infer_metric(low: str) -> str | None:
    f = {k: bool(rx.search(low)) for k, rx in _FR.items()}
    if f["rule"] and not (f["rank"] and f["person"]):
        return None                      # rules / e-resources / timings -> knowledge base
    if f["rank"] and f["person"] and (f["time"] or f["visit"]):
        return "top_visitors"
    if f["rank"] and f["person"]:
        return "top_readers"
    if f["rank"] and f["book"]:
        return "top_books"
    if f["qty"] and f["visit"]:
        return "visits"
    if f["qty"] and f["book"] and f["issue"]:
        return "issue_count"
    if f["qty"] and f["book"]:
        return "subject_count"           # becomes status_count when no subject is named
    return None


_HI_SUBJ = re.compile(r"^(?P<s>[\wऀ-ॿ][\wऀ-ॿ .&-]{1,50}?)\s+(?:ki|की|ke|के|par|पर)\s+(?:(?:kitni|कितनी|kitne|कितने)\s+)?(?:kitabe?n?|books?|किताबें|पुस्तकें)", re.I)


def _subject_any(t: str) -> str | None:
    s = _subject(t)
    if s:
        return s
    m = _HI_SUBJ.search(t.strip())
    if m and m.group("s").lower() not in _NOT_SUBJ:
        return m.group("s").strip()
    m = SUBJ_BEFORE_BOOKS.search(t)
    if m:
        c = re.sub(r"^(?:times?)\s+(?:the\s+|of\s+)?", "", _FILLER.split(m.group(1), maxsplit=1)[0].strip(), flags=re.I)
        if c.lower() not in _NOT_SUBJ and not SUBJ_BAD.search(c):
            return c
    return None



def detect_metric(text: str) -> str | None:
    for k, rx in METRIC_RES:
        if rx.search(text):
            return k
    return None


def understand(text: str, mem: Memory) -> Plan | None:
    """Return a Plan if the text is an analytics question, else None."""
    t = text.strip()
    low = t.lower()
    metric = detect_metric(low) or infer_metric(low)
    _this_book = re.search(r"\b(this|that|the same|same|above|ye|yeh|is|us|wahi)\s+(book|title|kitab|kitaab|copy|accession)\b|\bit\b|इस किताब|उस किताब|यह किताब", low)
    if metric in ("issue_count", "subject_count", "status_count", "top_books") and (ACC_RE.search(t) or (_this_book and (mem.accno or mem.title))) \
            and re.search(r"\b(issued?|borrowed|circulated|read|times?|baar|bar)\b|इश्यू|बार", low):
        metric = "frequency"                     # "how many time this book is issued", "... accession no 73877 is issued this year"
    if metric == "top_books" and re.search(r"\b(who|kisne|kis ne|kaun|which (students?|members?|readers?))\b|किसने|कौन", low):
        metric = "top_readers"                   # "sabse zyada kitabe kisne padhi"
    if metric == "issue_count" and re.search(r"\b(right now|currently|at present|presently|now|abhi|available)\b|अभी|उपलब्ध", low) \
            and not parse_dates(t).set and not re.search(r"\b(today|aaj)\b|आज", low):
        metric = "subject_count" if _subject_any(t) else "status_count"   # "how many books are issued right now"; "...on physics are available"
    if metric in ("visits", "top_readers") and _FR["rank"].search(low) and _FR["person"].search(low) and (_FR["visit"].search(low) or _FR["time"].search(low)) \
            and not re.search(r"\b(my|i|me|mera|meri)\b", low):
        metric = "top_visitors"                  # "which member visited the library most this month"
    if metric == "overdue" and re.search(r"\b(fine|fines|charge|charged|penalty|rules?|kitna|how much)\b|जुर्माना", low) \
            and not re.search(r"\b(list|who|whom|members?|students?|report|show|names?)\b", low):
        return None                              # "what is the fine for late return" -> rules (knowledge base)
    if metric and metric not in ("member_books", "fines", "member_history") and _FR["rule"].search(low) and re.search(r"\b(can i|can we|le sakte|sakte|may i)\b|सकते", low) \
            and not (_FR["rank"].search(low) and _FR["person"].search(low)):
        return None                              # "how many books can I issue", "kitni kitabe le sakte hai"
    plan = Plan(metric=metric or "")

    m = ACC_RE.search(t)
    if m:
        plan.accno = m.group(1).upper()
    elif metric in ("frequency", "who_has"):
        m = BARE_NUM_RE.search(t)
        if m:
            plan.accno = m.group(1)
    m = MEMBER_RE.search(t)
    if m and not (plan.accno and m.group(1).upper() == plan.accno):
        plan.member = m.group(1).upper()
    m = TITLE_QUOTE_RE.search(t)
    if m:
        plan.title = m.group(1).strip()
    m = TOPN_RE.search(t)
    if m:
        plan.top_n = int(m.group(1) or m.group(2))
    plan.dates = parse_dates(t)
    if (metric is None or metric in ("status_count",)) and re.search(r"\b(list|show|give|display|catalogue|catalog)\b.*\b(books?|titles?)\b.*\b(related to|relating to|on|about|of|in|regarding)\b", low) \
            and _subject_any(t) and not _author(t):
        metric = "subject_count"; plan.metric = metric       # "list of books related to library science"
    au = _author(t)
    if au:
        qty = _FR["qty"].search(low) or re.search(r"\b(list|count|kitni|kitne)\b", low)
        if metric in (None, "status_count", "subject_count") and qty:
            metric = "author_count"; plan.metric = metric
        elif metric == "frequency" and not ACC_RE.search(t):
            metric = "issue_count"; plan.metric = metric        # "how many times were Kotler's books issued"
        if metric in ("author_count", "top_books", "issue_count"):
            plan.author = au
    plan.hours = parse_time_window(t)
    if plan.hours.set and metric in (None, "issue_count") and re.search(r"\b(visit\w*|entered|enter|entry|entries|came|come|footfall|users?|visitors?|students?|members?|people|log|aaye|aaya|aate)\b|आए|लोग", low):
        metric = "visits"; plan.metric = metric                     # "how many users entered after 6 pm"
    if metric in ("dept_issues", "overdue", "top_readers", "issue_count", "top_books"):
        m = DEPT_RE.search(t)
        if m:
            cand = (m.group(1) or m.group(2) or "").strip()
            if (len(cand) > 2 and cand.lower() not in STOP_SUBJECT | {"last", "this", "the", "all", "wise", "each", "which", "per"}
                    and not parse_dates(cand).set and not re.search(r"\b(wise|many|much|total|kitne|kitni)\b", cand, re.I)):
                plan.department = cand
    if metric == "frequency" and not plan.accno and not plan.title and re.search(r"\b(department|dept|vibhag|विभाग|students?)\b", low):
        metric = "issue_count"; plan.metric = metric
        m = DEPT_RE.search(t)
        if m:
            cand = (m.group(1) or m.group(2) or "").strip()
            if cand and not parse_dates(cand).set:
                plan.department = cand
    if metric in ("subject_count", "top_books", "issue_count", "new_additions", "status_count", "frequency") and not plan.author:
        plan.subject = _subject_any(t) or plan.subject
    if metric == "subject_count" and not plan.subject and not plan.title:
        metric = "status_count"; plan.metric = metric          # "total titles and copies in the library"
    if metric == "top_visitors":
        plan.subject = "visits" if (re.search(r"\b(visit\w*|came|come|comes|times|often)\b", low) and not _FR["time"].search(low.replace("times", ""))) else "time"

    if plan.department and plan.subject and plan.department.lower() in plan.subject.lower():
        plan.subject = None

    # -------- follow-ups: "that book", "same for 2025", "and for MBA department" ----------
    followup = bool(re.search(r"\b(that|same|this|it|us|uska|usi|isi|wahi|उस|उसी|इसी|वही|फिर से|again|and (for|in)|also|aur)\b", low)) or len(low.split()) <= 4
    if not metric and followup and mem.metric and (plan.dates.set or plan.hours.set or plan.department or plan.subject or plan.member or plan.accno):
        metric = mem.metric; plan.metric = metric; plan.used_context.append("question")
        if plan.hours.set and not plan.dates.set and mem.dates.set:
            plan.dates = mem.dates; plan.used_context.append("period")          # "after 18:00" keeps "last month"
    if not metric and plan.accno and not plan.member and mem.metric in ("frequency", "who_has") and followup:
        metric = mem.metric; plan.metric = metric; plan.used_context.append("question")
    if not metric and plan.member and mem.metric in ("member_books", "member_history", "fines", "visits") and followup:
        metric = mem.metric; plan.metric = metric; plan.used_context.append("question")
    if not metric:
        return None
    if metric in ("frequency", "who_has") and not plan.accno and not plan.title and not plan.subject:
        if mem.accno:
            plan.accno = mem.accno; plan.used_context.append("book")
        elif mem.title:
            plan.title = mem.title; plan.used_context.append("book")
    if metric in ("member_books", "member_history", "fines", "visits") and not plan.member and mem.member and re.search(r"\b(that|same|this|his|her|their|us|उस|उसके|उनके|uske|unke)\b", low):
        plan.member = mem.member; plan.used_context.append("member")
    if not plan.dates.set and followup and mem.dates.set and re.search(r"\b(same|that|us|usi|उसी|same period|is period)\b", low):
        plan.dates = mem.dates; plan.used_context.append("period")
    if metric in ("dept_issues", "top_books", "issue_count", "overdue") and not plan.department and mem.department and re.search(r"\b(same|that|us|usi|उसी) (department|dept|vibhag|विभाग)", low):
        plan.department = mem.department; plan.used_context.append("department")
    return plan


# ---------------------------------------------------------------------------
# 2. SQL skills  (each returns (columns, rows, summary dict))
# ---------------------------------------------------------------------------
BOOK_TITLE_SQL = """
SELECT TOP 1 c.FValue AS Title, d.FValue AS Author
FROM dbo.Location a
JOIN dbo.Biblidetails c ON a.RecID = c.RecID AND c.Tag = 245 AND c.SbFld = 'a'
LEFT JOIN dbo.Biblidetails d ON a.RecID = d.RecID AND d.Tag = 245 AND d.SbFld = 'c'
WHERE a.p852 = ?"""

DEPT_JOIN = "LEFT JOIN dbo.m_fcltydept fd ON v.mem_dept = fd.Fclty_dept_cd"


def _dept_filter(dept: str | None) -> tuple[str, list]:
    if not dept:
        return "", []
    return " AND (fd.Fclty_dept_dscr LIKE ? OR v.mem_dept LIKE ?) ", [f"%{dept}%", f"%{dept}%"]


# Location.Status codes seen in SOUL. Withdrawn and lost copies are not part of the current collection.
STATUS_LABEL = {"AV": "Available", "IS": "Issued", "WI": "Withdrawn", "LO": "Lost", "MI": "Missing", "MS": "Missing",
                "BI": "At binding", "BD": "At binding", "RE": "Reference (not for issue)", "RS": "Reserved", "DA": "Damaged",
                "TR": "In transit", "OR": "On order", "": "(no status)"}
INACTIVE = ("WI", "LO")
ACTIVE_SQL = " ISNULL(LTRIM(RTRIM({c})), '') NOT IN ('WI', 'LO') "


def _clean(v) -> str:
    v = "" if v is None else str(v).strip()
    if v.upper() == "NULL":
        return ""
    return re.sub(r"\s*[/:;,.=]+\s*$", "", re.sub(r"\s+", " ", v))



AUTHOR_TAGS = "((b.Tag IN (100, 110, 700, 710) AND b.SbFld = 'a') OR (b.Tag = 245 AND b.SbFld = 'c'))"


def _author_recids(author: str) -> tuple[str, list]:
    """RecIDs whose author fields (100/110/700/710 a, 245 c) contain every word of the name:
    'Philip Kotler' matches 'Kotler, Philip' and 'Philip Kotler, Kevin Lane Keller'."""
    words = [w for w in re.split(r"[\s,]+", author.replace(".", ". ")) if len(w.strip(".")) >= 2] or [author]
    conds = " AND ".join("b.FValue LIKE ?" for _ in words)
    return f"SELECT b.RecID FROM dbo.Biblidetails b WHERE {AUTHOR_TAGS} AND {conds}", [f"%{w.strip('.')}%" for w in words]


def _book_details(ids: list) -> dict:
    """Title / author / edition / year and current accession numbers for a few RecIDs."""
    if not ids:
        return {}
    ph = ",".join("?" for _ in ids)
    out = {i: {"Title": "", "Sub": "", "Author": "", "Main": "", "Edition": "", "Year": "", "acc": []} for i in ids}
    for r in db.query(f"""SELECT b.RecID, b.Tag, b.SbFld, b.FValue FROM dbo.Biblidetails b WHERE b.RecID IN ({ph})
            AND ((b.Tag = 245 AND b.SbFld IN ('a','b','c')) OR (b.Tag = 100 AND b.SbFld = 'a') OR (b.Tag = 250 AND b.SbFld = 'a')
                 OR (b.Tag IN (260, 264) AND b.SbFld = 'c'))""", list(ids), 5000):
        d = out.get(r.get("RecID"))
        if d is None:
            continue
        tag, sf, v = int(r.get("Tag") or 0), str(r.get("SbFld") or ""), _clean(r.get("FValue"))
        key = {(245, "a"): "Title", (245, "b"): "Sub", (245, "c"): "Author", (100, "a"): "Main", (250, "a"): "Edition"}.get((tag, sf))
        if key and not d[key]:
            d[key] = v
        elif tag in (260, 264) and not d["Year"]:
            m = re.search(r"(1[5-9]\d\d|20\d\d)", v); d["Year"] = m.group(1) if m else v
    for r in db.query(f"SELECT a.RecID, LTRIM(RTRIM(a.p852)) AS Acc, a.Status FROM dbo.Location a WHERE a.RecID IN ({ph}) AND {ACTIVE_SQL.format(c='a.Status')} ORDER BY a.p852",
                      list(ids), 5000):
        d = out.get(r.get("RecID"))
        if d is not None:
            d["acc"].append(str(r.get("Acc") or "").strip())
    return out


def _acc_list(acc: list[str], n: int = 6) -> str:
    return ", ".join(acc[:n]) + (f" (+{len(acc) - n} more)" if len(acc) > n else "")



class Skills:
    """All SQL lives here. `staff` unlocks person-level data."""

    # -- book issue frequency -------------------------------------------------
    def frequency(self, p: Plan) -> dict:
        if p.accno:
            rng, rp = p.dates.sql("v.iss_dt")
            total = db.scalar(f"SELECT COUNT(*) FROM dbo.VCmpltIssue v WHERE v.acc_no = ? {rng}", [p.accno] + rp) or 0
            book = db.query(BOOK_TITLE_SQL, [p.accno])
            last = db.query(f"SELECT TOP 1 v.iss_dt, v.due_dt FROM dbo.VCmpltIssue v WHERE v.acc_no = ? {rng} ORDER BY v.iss_dt DESC", [p.accno] + rp)
            years = db.query(f"SELECT YEAR(v.iss_dt) AS Year, COUNT(*) AS Issues FROM dbo.VCmpltIssue v WHERE v.acc_no = ? {rng} GROUP BY YEAR(v.iss_dt) ORDER BY Year DESC", [p.accno] + rp)
            return {"kind": "frequency", "accno": p.accno, "title": (book[0].Title if book else ""), "author": (book[0].Author if book else ""),
                    "total": total, "last_issued": str(last[0].iss_dt)[:10] if last else "", "rows": years, "columns": ["Year", "Issues"]}
        term = p.title or p.subject
        rng, rp = p.dates.sql("v.iss_dt")
        rows = db.query(f"""SELECT TOP 15 t.FValue AS Title, COUNT(*) AS Issues, COUNT(DISTINCT v.acc_no) AS Copies_Used
            FROM dbo.VCmpltIssue v JOIN dbo.VAccnTitle t ON v.acc_no = t.p852
            WHERE t.FValue LIKE ? {rng} GROUP BY t.FValue ORDER BY Issues DESC""", [f"%{term}%"] + rp)
        return {"kind": "frequency_title", "term": term, "rows": rows, "columns": ["Title", "Issues", "Copies_Used"],
                "total": sum(r.Issues for r in rows)}

    # -- most issued books ------------------------------------------------------
    def top_books(self, p: Plan) -> dict:
        """Most issued books, one row per catalogue record, with author, edition, year and accession numbers."""
        rng, rp = p.dates.sql("v.iss_dt")
        sub = subjects.prepare(p.subject) if p.subject else None
        subj, sp = subjects.accno_filter(sub, "v.acc_no") if sub else ("", [])
        if p.author:
            aq, ap = _author_recids(p.author)
            subj += f" AND t.RecID IN ({aq}) "; sp += ap
        dept, dp = _dept_filter(p.department)
        src = "dbo.VCmpltIssueDetails v" if p.department else "dbo.VCmpltIssue v"
        top = db.query(f"""SELECT TOP {int(p.top_n)} t.RecID, COUNT(*) AS Issues, COUNT(DISTINCT v.mem_cd) AS Readers, COUNT(DISTINCT v.acc_no) AS CopiesUsed
            FROM {src} JOIN dbo.VAccnTitle t ON v.acc_no = t.p852
            {DEPT_JOIN if p.department else ''}
            WHERE 1=1 {rng} {subj} {dept} GROUP BY t.RecID ORDER BY Issues DESC""", rp + sp + dp)
        det = _book_details([r.get("RecID") for r in top])
        rows = []
        for r in top:
            d = det.get(r.get("RecID"), {})
            title = d.get("Title", "") + (f": {d['Sub']}" if d.get("Sub") else "")
            rows.append(db.Row(Title=title or "(title not catalogued)", Author=d.get("Author") or d.get("Main", ""),
                               Edition=d.get("Edition", ""), Year=d.get("Year", ""), Issues=r.get("Issues"), Readers=r.get("Readers"),
                               **{"Copies": len(d.get("acc", [])), "Accession nos.": _acc_list(d.get("acc", []))}))
        return {"kind": "top_books", "rows": rows, "subject_name": sub.name if sub else None, "author": p.author,
                "columns": ["Title", "Author", "Edition", "Year", "Issues", "Readers", "Copies", "Accession nos."]}

    # -- books by an author ---------------------------------------------------------
    def author_count(self, p: Plan) -> dict:
        aq, ap = _author_recids(p.author or "")
        act = ACTIVE_SQL.format(c="a.Status")
        tot = db.query(f"""SELECT COUNT(DISTINCT a.RecID) AS Titles, COUNT(DISTINCT a.p852) AS Copies,
                COUNT(DISTINCT CASE WHEN a.Status = 'AV' THEN a.p852 END) AS Available,
                COUNT(DISTINCT CASE WHEN a.Status = 'IS' THEN a.p852 END) AS Issued
            FROM dbo.Location a WHERE a.RecID IN ({aq}) AND {act}""", ap)
        t = tot[0] if tot else {}
        ids = [r.get("RecID") for r in db.query(f"""SELECT TOP 500 a.RecID, COUNT(DISTINCT a.p852) AS C FROM dbo.Location a
            WHERE a.RecID IN ({aq}) AND {act} GROUP BY a.RecID ORDER BY C DESC""", ap, 500)]
        det = {}
        for k in range(0, len(ids), 200):
            det.update(_book_details(ids[k:k + 200]))
        cls = {r.get("RecID"): _clean(r.get("C")) for r in (db.query(
            f"SELECT a.RecID, MIN(LTRIM(a.k852)) AS C FROM dbo.Location a WHERE a.RecID IN ({aq}) AND {act} GROUP BY a.RecID", ap, 500) if ids else [])}
        rows = []
        for i in ids:
            d = det.get(i, {})
            rows.append(db.Row(Title=d.get("Title", "") + (f": {d['Sub']}" if d.get("Sub") else ""), Author=d.get("Author") or d.get("Main", ""),
                               Edition=d.get("Edition", ""), Year=d.get("Year", ""), **{"Class No": cls.get(i, ""), "Copies": len(d.get("acc", [])),
                               "Accession nos.": _acc_list(d.get("acc", []))}))
        rows.sort(key=lambda r: (r["Title"].lower(), r["Year"]))
        return {"kind": "author_count", "author": p.author, "titles": int(t.get("Titles") or 0), "copies": int(t.get("Copies") or 0),
                "available": int(t.get("Available") or 0), "issued": int(t.get("Issued") or 0), "rows": rows,
                "columns": ["Title", "Author", "Edition", "Year", "Class No", "Copies", "Accession nos."]}

    # -- top readers (staff) ----------------------------------------------------
    def top_readers(self, p: Plan) -> dict:
        rng, rp = p.dates.sql("v.iss_dt")
        dept, dp = _dept_filter(p.department)
        rows = db.query(f"""SELECT TOP {int(p.top_n)} v.mem_cd AS Member, MAX(v.mem_firstnm + ' ' + ISNULL(v.mem_lstnm,'')) AS Name,
            MAX(fd.Fclty_dept_dscr) AS Department, COUNT(*) AS Issues
            FROM dbo.VCmpltIssueDetails v {DEPT_JOIN} WHERE 1=1 {rng} {dept}
            GROUP BY v.mem_cd ORDER BY Issues DESC""", rp + dp)
        return {"kind": "top_readers", "rows": rows, "columns": ["Member", "Name", "Department", "Issues"]}

    # -- members who spend the most time / visit most (staff) -----------------
    def top_visitors(self, p: Plan) -> dict:
        rng, rp = p.dates.sql("l.DateTime")
        order = "Visits DESC, Minutes DESC" if p.subject == "visits" else "Minutes DESC, Visits DESC"
        hrs, hp = p.hours.sql("v.tin")
        rows = db.query(f"""WITH v AS (
                SELECT l.mem_cd, l.visit, CAST(l.DateTime AS date) AS d,
                       MIN(CASE WHEN l.Status = 'IN' THEN l.DateTime END) AS tin,
                       MAX(CASE WHEN l.Status = 'OUT' THEN l.DateTime END) AS tout
                FROM dbo.visitorLog l WHERE 1=1 {rng}
                GROUP BY l.mem_cd, l.visit, CAST(l.DateTime AS date))
            SELECT TOP {int(p.top_n)} v.mem_cd AS Member,
                   MAX(LTRIM(ISNULL(m.mem_firstnm,'') + ' ' + ISNULL(m.mem_lstnm,''))) AS Name,
                   MAX(fd.Fclty_dept_dscr) AS Department,
                   COUNT(*) AS Visits, COUNT(DISTINCT v.d) AS Days,
                   SUM(CASE WHEN v.tout > v.tin AND DATEDIFF(minute, v.tin, v.tout) <= 840 THEN DATEDIFF(minute, v.tin, v.tout) ELSE 0 END) AS Minutes
            FROM v LEFT JOIN dbo.m_member m ON m.mem_cd = v.mem_cd
                   LEFT JOIN dbo.m_fcltydept fd ON m.mem_dept = fd.Fclty_dept_cd
            WHERE 1=1 {hrs}
            GROUP BY v.mem_cd ORDER BY {order}""", rp + hp)
        out = []
        for r in rows:
            mins = int(r.get("Minutes") or 0); visits = int(r.get("Visits") or 0)
            out.append(db.Row(Member=str(r.get("Member") or "").strip(), Name=r.get("Name"), Department=r.get("Department"),
                              Visits=visits, Days=r.get("Days"), **{"Time in library": f"{mins // 60}h {mins % 60:02d}m",
                              "Avg per visit": f"{(mins // visits) if visits else 0} min"}))
        return {"kind": "top_visitors", "by": p.subject or "time", "rows": out,
                "columns": ["Member", "Name", "Department", "Visits", "Days", "Time in library", "Avg per visit"]}


    # -- department-wise issues -------------------------------------------------
    def dept_issues(self, p: Plan) -> dict:
        rng, rp = p.dates.sql("v.iss_dt")
        rows = db.query(f"""SELECT ISNULL(fd.Fclty_dept_dscr, v.mem_dept) AS Department, COUNT(*) AS Issues, COUNT(DISTINCT v.mem_cd) AS Members
            FROM dbo.VCmpltIssueDetails v {DEPT_JOIN} WHERE 1=1 {rng}
            GROUP BY ISNULL(fd.Fclty_dept_dscr, v.mem_dept) ORDER BY Issues DESC""", rp, max_rows=200)
        return {"kind": "dept_issues", "rows": rows, "columns": ["Department", "Issues", "Members"]}

    # -- issue / return counts --------------------------------------------------
    def issue_count(self, p: Plan) -> dict:
        rng, rp = p.dates.sql("v.iss_dt")
        dept, dp = _dept_filter(p.department)
        subj, sp = subjects.accno_filter(subjects.prepare(p.subject), "v.acc_no") if p.subject else ("", [])
        if p.author:
            aq, ap = _author_recids(p.author)
            subj += f" AND v.acc_no IN (SELECT x.p852 FROM dbo.Location x WHERE x.RecID IN ({aq})) "; sp += ap
        src = "dbo.VCmpltIssueDetails v" if (p.department) else "dbo.VCmpltIssue v"
        issues = db.scalar(f"""SELECT COUNT(*) FROM {src}
            {DEPT_JOIN if p.department else ''} WHERE 1=1 {rng} {dept} {subj}""", rp + dp + sp) or 0
        rrng, rrp = p.dates.sql("r.recv_dt")
        returns = db.scalar(f"SELECT COUNT(*) FROM dbo.t_receive r WHERE r.recv_dt IS NOT NULL {rrng}", rrp) if not (p.department or p.subject or p.author) else None
        members = db.scalar(f"SELECT COUNT(DISTINCT v.mem_cd) FROM {src} {DEPT_JOIN if p.department else ''} WHERE 1=1 {rng} {dept} {subj}", rp + dp + sp) or 0
        monthly = db.query(f"""SELECT TOP 24 YEAR(v.iss_dt) AS Year, MONTH(v.iss_dt) AS Month, COUNT(*) AS Issues
            FROM {src} {DEPT_JOIN if p.department else ''} WHERE 1=1 {rng} {dept} {subj}
            GROUP BY YEAR(v.iss_dt), MONTH(v.iss_dt) ORDER BY Year DESC, Month DESC""", rp + dp + sp)
        return {"kind": "issue_count", "issues": issues, "returns": returns, "members": members, "rows": monthly, "columns": ["Year", "Month", "Issues"]}

    # -- overdue (staff) --------------------------------------------------------
    def overdue(self, p: Plan) -> dict:
        dept, dp = _dept_filter(p.department)
        rows = db.query(f"""WITH cur AS (
              SELECT i.mem_cd, i.acc_no, MAX(i.iss_dt) AS iss_dt FROM dbo.t_issue i GROUP BY i.mem_cd, i.acc_no),
            rec AS (SELECT r.mem_cd, r.accn_no, MAX(r.recv_dt) AS recv_dt FROM dbo.t_receive r WHERE r.recv_dt IS NOT NULL GROUP BY r.mem_cd, r.accn_no)
            SELECT TOP 500 cur.mem_cd AS Member, MAX(v.mem_firstnm + ' ' + ISNULL(v.mem_lstnm,'')) AS Name, MAX(fd.Fclty_dept_dscr) AS Department,
                   cur.acc_no AS AccNo, MAX(v.FValue) AS Title, CONVERT(date, cur.iss_dt) AS Issued, CONVERT(date, MAX(v.due_dt)) AS Due,
                   DATEDIFF(day, MAX(v.due_dt), GETDATE()) AS Days_Overdue
            FROM cur LEFT JOIN rec ON rec.mem_cd = cur.mem_cd AND rec.accn_no = cur.acc_no
            JOIN dbo.VCmpltIssueDetails v ON v.mem_cd = cur.mem_cd AND v.acc_no = cur.acc_no AND v.iss_dt = cur.iss_dt
            {DEPT_JOIN}
            WHERE (rec.recv_dt IS NULL OR rec.recv_dt < cur.iss_dt) AND v.due_dt < GETDATE() {dept}
            GROUP BY cur.mem_cd, cur.acc_no, cur.iss_dt ORDER BY Days_Overdue DESC""", dp, max_rows=500)
        return {"kind": "overdue", "rows": rows, "columns": ["Member", "Name", "Department", "AccNo", "Title", "Issued", "Due", "Days_Overdue"]}

    # -- who currently has a book (staff) ---------------------------------------
    def who_has(self, p: Plan) -> dict:
        if not p.accno:
            return {"kind": "need_accno"}
        rows = db.query("""SELECT TOP 1 i.mem_cd AS Member, v.mem_firstnm + ' ' + ISNULL(v.mem_lstnm,'') AS Name, fd.Fclty_dept_dscr AS Department,
                CONVERT(date, i.iss_dt) AS Issued, CONVERT(date, v.due_dt) AS Due
            FROM dbo.t_issue i JOIN dbo.VCmpltIssueDetails v ON v.mem_cd = i.mem_cd AND v.acc_no = i.acc_no AND v.iss_dt = i.iss_dt
            LEFT JOIN dbo.m_fcltydept fd ON v.mem_dept = fd.Fclty_dept_cd
            WHERE i.acc_no = ? AND NOT EXISTS (SELECT 1 FROM dbo.t_receive r WHERE r.accn_no = i.acc_no AND r.mem_cd = i.mem_cd AND r.recv_dt >= i.iss_dt)
            ORDER BY i.iss_dt DESC""", [p.accno])
        status = db.query("SELECT Status FROM dbo.Location WHERE p852 = ?", [p.accno])
        book = db.query(BOOK_TITLE_SQL, [p.accno])
        return {"kind": "who_has", "accno": p.accno, "title": book[0].Title if book else "", "status": status[0].Status if status else "",
                "rows": rows, "columns": ["Member", "Name", "Department", "Issued", "Due"]}

    # -- member: current books, history, fines, visits --------------------------
    def member_books(self, mem_cd: str) -> dict:
        rows = db.query("""WITH li AS (SELECT acc_no, MAX(iss_dt) AS iss_dt FROM dbo.t_issue WHERE mem_cd = ? GROUP BY acc_no),
              lr AS (SELECT accn_no, MAX(recv_dt) AS recv_dt FROM dbo.t_receive WHERE mem_cd = ? AND recv_dt IS NOT NULL GROUP BY accn_no)
            SELECT li.acc_no AS AccNo,
                   (SELECT TOP 1 t.FValue FROM dbo.VAccnTitle t WHERE t.p852 = li.acc_no) AS Title,
                   CONVERT(date, li.iss_dt) AS Issued,
                   CONVERT(date, (SELECT TOP 1 v.due_dt FROM dbo.VCmpltIssue v WHERE v.acc_no = li.acc_no AND v.mem_cd = ? ORDER BY v.iss_dt DESC)) AS Due
            FROM li LEFT JOIN lr ON lr.accn_no = li.acc_no
            WHERE lr.recv_dt IS NULL OR lr.recv_dt < li.iss_dt ORDER BY li.iss_dt DESC""", [mem_cd, mem_cd, mem_cd])
        today = date.today()
        for r in rows:
            d = r.get("Due"); r["Days_Overdue"] = (today - d).days if d and d < today else 0
        return {"kind": "member_books", "member": mem_cd, "rows": rows, "columns": ["AccNo", "Title", "Issued", "Due", "Days_Overdue"]}

    def member_history(self, mem_cd: str, dates: DateRange) -> dict:
        rng, rp = dates.sql("v.iss_dt")
        rows = db.query(f"""SELECT TOP 200 v.acc_no AS AccNo, v.FValue AS Title, CONVERT(date, v.iss_dt) AS Issued, CONVERT(date, v.due_dt) AS Due,
                CONVERT(date, (SELECT MAX(r.recv_dt) FROM dbo.t_receive r WHERE r.mem_cd = v.mem_cd AND r.accn_no = v.acc_no AND r.recv_dt >= v.iss_dt)) AS Returned
            FROM dbo.VCmpltIssueDetails v WHERE v.mem_cd = ? {rng} ORDER BY v.iss_dt DESC""", [mem_cd] + rp)
        return {"kind": "member_history", "member": mem_cd, "rows": rows, "columns": ["AccNo", "Title", "Issued", "Due", "Returned"], "total": len(rows)}

    def member_fines(self, mem_cd: str) -> dict:
        paid = db.scalar("SELECT ISNULL(SUM(ISNULL(fine_amt,0)),0) FROM dbo.t_memfine WHERE mem_cd = ?", [mem_cd]) or 0
        dues = db.query("SELECT slip_no AS Slip, CONVERT(date, slip_dt) AS Date, ISNULL(due_amt,0) AS Amount FROM dbo.t_memdue WHERE mem_cd = ? ORDER BY slip_dt DESC", [mem_cd])
        return {"kind": "member_fines", "member": mem_cd, "fines_total": float(paid), "rows": dues, "columns": ["Slip", "Date", "Amount"],
                "dues_total": float(sum(float(r.Amount or 0) for r in dues))}

    def visits(self, p: Plan, mem_cd: str | None) -> dict:
        rng, rp = p.dates.sql("l.DateTime")
        hrs, hp = p.hours.sql("l.DateTime")
        if mem_cd:
            total = db.scalar(f"SELECT COUNT(DISTINCT CONVERT(date, l.DateTime)) FROM dbo.visitorLog l WHERE l.mem_cd = ? AND l.Status = 'IN' {rng} {hrs}", [mem_cd] + rp + hp) or 0
            rows = db.query(f"SELECT TOP 30 CONVERT(date, l.DateTime) AS Date, COUNT(*) AS Entries FROM dbo.visitorLog l WHERE l.mem_cd = ? AND l.Status = 'IN' {rng} {hrs} GROUP BY CONVERT(date, l.DateTime) ORDER BY Date DESC", [mem_cd] + rp + hp)
            return {"kind": "visits", "member": mem_cd, "total": total, "rows": rows, "columns": ["Date", "Entries"]}
        # Entries = IN scans only (an OUT scan is not a new visit). With a time filter, the IN scan time is checked.
        rows = db.query(f"""SELECT TOP 62 CONVERT(date, l.DateTime) AS Date, COUNT(*) AS Entries, COUNT(DISTINCT l.mem_cd) AS Visitors
            FROM dbo.visitorLog l WHERE l.Status = 'IN' {rng} {hrs} GROUP BY CONVERT(date, l.DateTime) ORDER BY Date DESC""", rp + hp)
        agg = db.query(f"""SELECT COUNT(*) AS Entries, COUNT(DISTINCT l.mem_cd) AS Visitors, COUNT(DISTINCT CONVERT(date, l.DateTime)) AS Days
            FROM dbo.visitorLog l WHERE l.Status = 'IN' {rng} {hrs}""", rp + hp)
        a = agg[0] if agg else {}
        return {"kind": "visits", "member": None, "total": int(a.get("Entries") or 0), "visitors": int(a.get("Visitors") or 0),
                "days": int(a.get("Days") or 0), "rows": rows, "columns": ["Date", "Entries", "Visitors"]}

    # -- collection -------------------------------------------------------------
    def subject_count(self, p: Plan) -> dict:
        """Books on a subject = shelf class range + subject headings + specific title/keyword phrases.
        Each book (RecID) once; withdrawn and lost copies are left out."""
        term = p.subject or p.title or ""
        sub = subjects.prepare(term)
        active = ACTIVE_SQL.format(c="h.Status")
        found: dict[str, dict] = {}                 # route -> {RecID: matched value}
        terms = {"heading": (sub.keywords, "begins"), "keyword": (sub.strong, "contains"), "title": (sub.strong, "contains")}
        for name, (sq, sp) in subjects.parts(sub, detail=True).items():
            rows = db.query(f"SELECT z.RecID, z.Val FROM ({sq}) z WHERE z.RecID IN (SELECT h.RecID FROM dbo.Location h WHERE {active})", sp, 500000)
            got: dict = {}
            for r in rows:
                rid, val = r.get("RecID"), _clean(r.get("Val"))
                if name == "class":
                    got.setdefault(rid, set()).add(val)
                else:
                    t = subjects.matched_term(val, *terms[name]) if sub.known else None
                    got.setdefault(rid, val if name == "heading" else (t or val))
            found[name] = got
        allids = set().union(*[set(v) for v in found.values()]) if found else set()
        others = set().union(*[set(v) for k, v in found.items() if k != "class"]) if found else set()
        only_class = len(set(found.get("class", {})) - others)
        if allids and len(allids) <= 20000 and all(isinstance(i, int) or str(i).isdigit() for i in allids):
            where, up = f" a.RecID IN ({','.join(str(int(i)) for i in sorted(allids, key=lambda x: int(x)))}) ", []
        elif allids:
            u, up = subjects.union_sql(sub); where = f" a.RecID IN ({u}) "
        else:
            where, up = " 1 = 0 ", []
        st = db.query(f"""SELECT ISNULL(LTRIM(RTRIM(a.Status)), '') AS Status, COUNT(DISTINCT a.p852) AS Copies, COUNT(DISTINCT a.RecID) AS Titles
            FROM dbo.Location a WHERE {where} GROUP BY ISNULL(LTRIM(RTRIM(a.Status)), '')""", up)
        by_status = {str(r.get("Status") or "").upper(): int(r.get("Copies") or 0) for r in st}
        tot = db.query(f"""SELECT COUNT(DISTINCT a.RecID) AS Titles, COUNT(DISTINCT a.p852) AS Copies
            FROM dbo.Location a WHERE {where} AND {ACTIVE_SQL.format(c="a.Status")}""", up)
        t = tot[0] if tot else {}
        listing = db.query(f"""SELECT TOP 3000 a.RecID, MAX(ti.FValue) AS Title, MAX(au.FValue) AS Author,
                MIN(LTRIM(a.k852)) AS ClassMin, MAX(LTRIM(a.k852)) AS ClassMax,
                COUNT(DISTINCT a.p852) AS Copies, COUNT(DISTINCT CASE WHEN a.Status = 'AV' THEN a.p852 END) AS Available
            FROM dbo.Location a
            LEFT JOIN dbo.Biblidetails ti ON ti.RecID = a.RecID AND ti.Tag = 245 AND ti.SbFld = 'a'
            LEFT JOIN dbo.Biblidetails au ON au.RecID = a.RecID AND au.Tag = 245 AND au.SbFld = 'c'
            WHERE {where} AND {ACTIVE_SQL.format(c="a.Status")}
            GROUP BY a.RecID ORDER BY MIN(LTRIM(a.k852)), MAX(ti.FValue)""", up, 3000)
        rows = []
        for r in listing:
            rid = r.get("RecID")
            how = []
            if rid in found.get("class", {}):
                how.append("Class " + ", ".join(sorted(x for x in found["class"][rid] if x))[:40])
            if rid in found.get("heading", {}):
                how.append(f"Heading: {found['heading'][rid][:45]}")
            if rid in found.get("keyword", {}):
                how.append(f"Keyword: {found['keyword'][rid][:35]}")
            if rid in found.get("title", {}):
                how.append(f"Title: “{found['title'][rid]}”" if sub.known else "Title")
            cmin, cmax = _clean(r.get("ClassMin")), _clean(r.get("ClassMax"))
            rows.append(db.Row(Title=_clean(r.get("Title")), Author=_clean(r.get("Author")),
                               **{"Class No": cmin if cmin == cmax else f"{cmin} / {cmax}", "Copies": r.get("Copies"),
                                  "Available": r.get("Available"), "Found by": " · ".join(how)}))
        return {"kind": "subject_count", "term": sub.name, "known": sub.known, "layer": sub.layer, "includes": sub.includes,
                "classes": sub.classes + sub.learned_classes, "learned": sub.learned_classes,
                "titles": int(t.get("Titles") or 0), "copies": int(t.get("Copies") or 0),
                "available": by_status.get("AV", 0), "issued": by_status.get("IS", 0),
                "withdrawn": by_status.get("WI", 0), "lost": by_status.get("LO", 0),
                "other_status": {STATUS_LABEL.get(k, k): v for k, v in by_status.items() if k not in ("AV", "IS", "WI", "LO") and v},
                "by": {k: len(v) for k, v in found.items()}, "only_class": only_class,
                "rows": rows, "columns": ["Title", "Author", "Class No", "Copies", "Available", "Found by"]}

    def status_count(self, p: Plan) -> dict:
        rows = db.query("""SELECT ISNULL(LTRIM(RTRIM(Status)), '') AS Code, COUNT(*) AS Copies, COUNT(DISTINCT RecID) AS Titles
            FROM dbo.Location GROUP BY ISNULL(LTRIM(RTRIM(Status)), '') ORDER BY Copies DESC""")
        act = db.query(f"SELECT COUNT(DISTINCT RecID) AS Titles, COUNT(*) AS Copies FROM dbo.Location h WHERE {ACTIVE_SQL.format(c='h.Status')}")
        a = act[0] if act else {}
        out = [db.Row(Status=STATUS_LABEL.get(str(r.get("Code") or "").upper(), str(r.get("Code"))), Code=r.get("Code") or "",
                      Copies=r.get("Copies"), Titles=r.get("Titles"),
                      **{"In current collection": "No" if str(r.get("Code") or "").upper() in INACTIVE else "Yes"}) for r in rows]
        by = {str(r.get("Code") or "").upper(): int(r.get("Copies") or 0) for r in rows}
        return {"kind": "status_count", "rows": out, "columns": ["Status", "Code", "Copies", "Titles", "In current collection"],
                "titles": int(a.get("Titles") or 0), "copies": int(a.get("Copies") or 0),
                "all_copies": sum(by.values()), "withdrawn": by.get("WI", 0), "lost": by.get("LO", 0),
                "available": by.get("AV", 0), "issued": by.get("IS", 0)}

    def new_additions(self, p: Plan) -> dict:
        # SOUL stores the accession date in Location; the column name varies by version, so try the common ones.
        for col in ("AccDate", "acc_dt", "EntryDate", "DateOfEntry", "Date_Of_Entry", "d852"):
            try:
                rng, rp = p.dates.sql(f"a.{col}") if p.dates.set else (" AND a.%s >= DATEADD(day,-30,GETDATE()) " % col, [])
                rows = db.query(f"""SELECT TOP 50 a.p852 AS AccNo, c.FValue AS Title, d.FValue AS Author, CONVERT(date, a.{col}) AS Added
                    FROM dbo.Location a JOIN dbo.Biblidetails c ON a.RecID = c.RecID AND c.Tag = 245 AND c.SbFld = 'a'
                    LEFT JOIN dbo.Biblidetails d ON a.RecID = d.RecID AND d.Tag = 245 AND d.SbFld = 'c'
                    WHERE 1=1 {rng} ORDER BY a.{col} DESC""", rp)
                return {"kind": "new_additions", "rows": rows, "columns": ["AccNo", "Title", "Author", "Added"], "column_used": col}
            except Exception:
                continue
        # fallback: highest accession numbers
        rows = db.query("""SELECT TOP 50 a.p852 AS AccNo, c.FValue AS Title, d.FValue AS Author FROM dbo.Location a
            JOIN dbo.Biblidetails c ON a.RecID = c.RecID AND c.Tag = 245 AND c.SbFld = 'a'
            LEFT JOIN dbo.Biblidetails d ON a.RecID = d.RecID AND d.Tag = 245 AND d.SbFld = 'c'
            ORDER BY a.RecID DESC""")
        return {"kind": "new_additions", "rows": rows, "columns": ["AccNo", "Title", "Author"], "column_used": None}

    # -- staff report views -----------------------------------------------------
    REPORT_VIEWS = {
        "overdue reminder": "OverdueRem", "overdue reminder mail": "OverdueRemindermail", "overdue": "OverdueRem",
        "no dues": "nodueslist", "nodues": "nodueslist", "department wise": "issue_department_wise",
        "department": "issue_department_wise", "count table": "Counttable", "counttable": "Counttable",
        "count table userwise": "CounttableUserwise", "userwise": "CounttableUserwise", "kiosk": "KisokIssue",
        "drop box": "DropBoxReturn", "dropbox": "DropBoxReturn", "alm": "ALMReturn", "alm return": "ALMReturn",
    }

    # -- data-quality reports (help the counter staff clean member records) ---------------
    DQ_BASE = """
        SELECT LTRIM(RTRIM(m.mem_id)) AS [Member ID], LTRIM(RTRIM(m.mem_cd)) AS [Code],
               LTRIM(ISNULL(m.mem_firstnm,'') + ' ' + ISNULL(m.mem_lstnm,'')) AS [Name], c.ctgry_desc AS [Category],
               fd.Fclty_dept_dscr AS [Program], m.mem_tmpphone AS [Mobile], m.mem_email AS [E-mail],
               CONVERT(varchar(10), m.date_of_birth, 105) AS [DOB on record], CONVERT(varchar(10), m.mem_effctupto, 105) AS [Valid till]
        FROM dbo.m_member m
        LEFT JOIN dbo.m_ctgry c ON m.mem_ctgry = c.ctgry_cd
        LEFT JOIN dbo.m_fcltydept fd ON m.mem_dept = fd.Fclty_dept_cd
        WHERE m.mem_effctupto >= GETDATE() """

    def dq_report(self, which: str) -> dict:
        """which = 'dob' (dummy / missing / impossible DOB) | 'email' (no e-mail) | 'mobile' (no mobile)."""
        from . import config
        if which == "dob":
            sql = self.DQ_BASE + f"""
              AND (TRY_CONVERT(date, m.date_of_birth) IS NULL
                   OR TRY_CONVERT(date, m.date_of_birth) < '1930-01-01'
                   OR TRY_CONVERT(date, m.date_of_birth) >= TRY_CONVERT(date, m.mem_year)
                   OR TRY_CONVERT(date, m.date_of_birth) IN (SELECT TRY_CONVERT(date, x.date_of_birth) FROM dbo.m_member x
                        WHERE x.mem_effctupto >= GETDATE() GROUP BY TRY_CONVERT(date, x.date_of_birth) HAVING COUNT(*) > {int(config.DOB_DUMMY_THRESHOLD)}))
              ORDER BY m.date_of_birth, m.mem_firstnm"""
            title = "Current members whose date of birth is missing, a dummy value or impossible"
        elif which == "email":
            sql = self.DQ_BASE + " AND (m.mem_email IS NULL OR m.mem_email NOT LIKE '%@%.%') ORDER BY fd.Fclty_dept_dscr, m.mem_firstnm"
            title = "Current members with no e-mail address (cannot receive a login code)"
        else:
            sql = self.DQ_BASE + " AND (m.mem_tmpphone IS NULL OR LEN(m.mem_tmpphone) < 10) ORDER BY fd.Fclty_dept_dscr, m.mem_firstnm"
            title = "Current members with no mobile number"
        rows = db.query(sql, max_rows=5000)
        cols = list(rows[0].keys()) if rows else ["Member ID", "Code", "Name", "Category", "Program", "Mobile", "E-mail", "DOB on record", "Valid till"]
        return {"kind": "report", "view": title, "rows": rows, "columns": cols, "dq": which}

    def report(self, text: str) -> dict:
        low = text.lower()
        if re.search(r"(dummy|fake|wrong|missing|invalid|incorrect|bad|galat|no)\s+(date of birth|dob|birth)|\b(dob|date of birth|birth date)\b.*\b(missing|dummy|fake|wrong|clean|cleanup|invalid|check|verify)", low):
            return self.dq_report("dob")
        if re.search(r"(no|without|missing|blank|not registered)\s+(e-?mail|email)|\be-?mail\b.*\b(missing|not registered|blank|cleanup|clean)", low):
            return self.dq_report("email")
        if re.search(r"(no|without|missing|blank)\s+(mobile|phone)|\b(mobile|phone)\b.*\b(missing|blank|cleanup|clean)", low):
            return self.dq_report("mobile")
        view = None
        for k in sorted(self.REPORT_VIEWS, key=len, reverse=True):
            if k in low:
                view = self.REPORT_VIEWS[k]; break
        if not view:
            return {"kind": "report_list", "views": sorted(set(self.REPORT_VIEWS.values()))}
        rows = db.query(f"SELECT TOP 1000 * FROM dbo.[{view}]", max_rows=1000)
        cols = list(rows[0].keys()) if rows else []
        return {"kind": "report", "view": view, "rows": rows, "columns": cols}


skills = Skills()

STAFF_ONLY = {"top_readers", "top_visitors", "overdue", "who_has", "report"}
# circulation-counter staff may use lookup-type skills but not library-wide statistics
REPORTS_ROLE_ONLY = {"top_readers", "top_visitors", "top_books", "dept_issues", "issue_count", "visits", "subject_count", "status_count", "author_count", "frequency", "new_additions"}


def run(plan: Plan, text: str, member: str | None, staff: bool) -> dict:
    """Execute a plan. `member` = logged-in member code (or None). Raises on DB error."""
    m = plan.metric
    if m in STAFF_ONLY and not staff:
        return {"kind": "staff_only"}
    if m in ("member_books", "member_history", "fines", "visits") and plan.member and not staff:
        # a logged-in member may look up only their own account
        if not member or plan.member.upper() != member.upper():
            return {"kind": "not_your_account"} if member else {"kind": "need_login"}
    if m == "frequency":
        if not (plan.accno or plan.title or plan.subject):
            return {"kind": "need_book"}
        return skills.frequency(plan)
    if m == "top_books": return skills.top_books(plan)
    if m == "author_count":
        return skills.author_count(plan) if plan.author else {"kind": "unknown"}
    if m == "top_readers": return skills.top_readers(plan)
    if m == "top_visitors": return skills.top_visitors(plan)
    if m == "dept_issues": return skills.dept_issues(plan)
    if m == "issue_count": return skills.issue_count(plan)
    if m == "overdue": return skills.overdue(plan)
    if m == "who_has": return skills.who_has(plan)
    if m == "status_count": return skills.status_count(plan)
    if m == "subject_count":
        if not (plan.subject or plan.title):
            return {"kind": "need_subject"}
        return skills.subject_count(plan)
    if m == "new_additions": return skills.new_additions(plan)
    if m == "report": return skills.report(text)
    if m in ("member_books", "member_history", "fines"):
        code = plan.member or member
        if not code:
            return {"kind": "need_login"}
        if m == "member_books": return skills.member_books(code)
        if m == "member_history": return skills.member_history(code, plan.dates)
        return skills.member_fines(code)
    if m == "visits":
        code = plan.member or (member if re.search(r"\b(my|mer[ei]|मेर[ीे]|i |have i)\b", text.lower()) else None)
        if not code and not staff:
            # a logged-in member asking a library-wide question -> staff only; anonymous -> staff only too
            return {"kind": "staff_only"}
        return skills.visits(plan, code)
    return {"kind": "unknown"}
