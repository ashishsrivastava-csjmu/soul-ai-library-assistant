# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""Turns analytics results into short bilingual answers + a table the UI renders."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from .analytics import Plan


def _j(v):
    if isinstance(v, (datetime, date)):
        return str(v)[:10]
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (bytes, bytearray, memoryview)):
        return ""
    return v


def table(res: dict) -> dict | None:
    rows = res.get("rows")
    if not rows:
        return None
    cols = res.get("columns") or list(rows[0].keys())
    return {"columns": cols, "rows": [[_j(r.get(c)) for c in cols] for r in rows]}


def period(p: Plan, hi: bool) -> str:
    if not p.dates.set:
        return ""
    return (f" ({p.dates.label} में)" if hi else f" in {p.dates.label}")


def _ctx(p: Plan, hi: bool) -> str:
    if not p.used_context:
        return ""
    return ("\n_(पिछले प्रश्न के संदर्भ का उपयोग किया गया)_" if hi else "\n_(using the context of your previous question)_")


def format_answer(res: dict, p: Plan, lang: str) -> tuple[str, dict | None, list[str]]:
    """Returns (markdown text, table or None, suggested follow-ups as texts)."""
    hi = lang == "hi"
    k = res.get("kind")
    tbl = table(res)
    per = period(p, hi)
    follow: list[str] = []

    if k == "frequency":
        if not res.get("title") and res.get("total", 0) == 0:
            txt = (f"परिग्रहण संख्या **{res['accno']}** की कोई पुस्तक कैटलॉग में नहीं मिली।" if hi else f"No book with accession number **{res['accno']}** was found in the catalogue.")
            return txt, None, []
        t = res.get("title") or res["accno"]
        if hi:
            txt = f"**{t}** (परि. सं. {res['accno']}) अब तक **{res['total']} बार** इश्यू हुई है{per}।"
            if res.get("last_issued"): txt += f" अंतिम बार इश्यू: {res['last_issued']}।"
            if tbl: txt += "\nवर्ष-वार विवरण नीचे है।"
        else:
            txt = f"**{t}** (acc. no. {res['accno']}) has been issued **{res['total']} time{'s' if res['total'] != 1 else ''}**{per}."
            if res.get("last_issued"): txt += f" Last issued on {res['last_issued']}."
            if tbl: txt += "\nYear-wise breakdown below."
        follow = ["who has this book now", "most issued books this year"]
    elif k == "frequency_title":
        if not tbl:
            txt = (f"**{res['term']}** से मिलती किसी पुस्तक का इश्यू रिकॉर्ड नहीं मिला{per}।" if hi else f"No issue records found for titles matching **{res['term']}**{per}.")
        else:
            txt = (f"**{res['term']}** से मिलते शीर्षक कुल **{res['total']} बार** इश्यू हुए{per}। शीर्षक-वार विवरण:" if hi else f"Titles matching **{res['term']}** were issued **{res['total']} times** in total{per}. Title-wise:")
    elif k == "top_books":
        nm = res.get("subject_name") or p.subject
        if hi:
            scope = (f" ({nm} पर)" if nm else "") + (f" (लेखक: {res['author']})" if res.get("author") else "") + (f" ({p.department} विभाग)" if p.department else "")
            txt = f"सबसे ज़्यादा इश्यू होने वाली {p.top_n} पुस्तकें{scope}{per}:" if tbl else "इस अवधि/विषय के लिए कोई इश्यू रिकॉर्ड नहीं मिला।"
        else:
            scope = (f" on {nm}" if nm else "") + (f" by {res['author']}" if res.get("author") else "") + (f" read by {p.department} department" if p.department else "")
            txt = f"Top {p.top_n} most-issued books{scope}{per} (one row per catalogue record; accession numbers of the current copies):" if tbl else \
                  "No issue records found for that period/subject."
        follow = ["department wise issues", "how many books were issued this year"]
    elif k == "author_count":
        a = res["author"]
        if not res["titles"]:
            txt = (f"लेखक **{a}** की कोई पुस्तक वर्तमान संग्रह में नहीं मिली। नाम की वर्तनी जाँचें (जैसे केवल उपनाम: *Kotler*)।" if hi
                   else f"No books by **{a}** were found in the current collection. Check the spelling, or try the surname only (e.g. *Kotler*).")
            return txt, None, []
        if hi:
            txt = (f"लेखक **{a}**: वर्तमान संग्रह में **{res['titles']:,} शीर्षक** और **{res['copies']:,} प्रतियाँ**; इस समय {res['available']:,} उपलब्ध, {res['issued']:,} इश्यू।\n"
                   "_लेखक फ़ील्ड 100/700 (मुख्य/सह-लेखक) और 245c में खोजा गया; withdrawn/lost प्रतियाँ शामिल नहीं।_")
        else:
            txt = (f"Books by **{a}**: the current collection has **{res['titles']:,} titles** and **{res['copies']:,} copies**; "
                   f"{res['available']:,} are available now and {res['issued']:,} are issued.\n"
                   "_Searched the main author, co-author/editor (100/700) and statement of responsibility (245c); withdrawn and lost copies are not counted._")
        follow = [f"most issued books by author {a}", f"books by {a}"]
    elif k == "top_readers":
        txt = (f"सबसे सक्रिय {p.top_n} पाठक{per}:" if hi else f"Top {p.top_n} readers{per}:") if tbl else ("कोई रिकॉर्ड नहीं मिला।" if hi else "No records found.")
    elif k == "top_visitors":
        what = ("सबसे ज़्यादा बार आने वाले" if res.get("by") == "visits" else "पुस्तकालय में सबसे अधिक समय बिताने वाले") if hi else \
               ("who visited the library most often" if res.get("by") == "visits" else "who spent the most time in the library")
        hl = (" " + p.hours.label) if p.hours.set else ""
        txt = ((f"{what} {p.top_n} सदस्य{per}{hl}:" if hi else f"Top {p.top_n} members {what}{hl}{per}:") if tbl else ("कोई रिकॉर्ड नहीं मिला।" if hi else "No visit records found for that period."))
        if tbl:
            txt += ("\n_(समय = गेट पर IN से OUT तक; जिन विज़िट में OUT स्कैन नहीं है वे समय में नहीं जोड़ी गईं।)_" if hi
                    else "\n_(Time = gate IN to OUT scan; visits with no OUT scan are counted as visits but add no time.)_")
        follow = ["top 10 readers this year", "library visits last 7 days"]
    elif k == "dept_issues":
        total = sum(int(r[1] or 0) for r in tbl["rows"]) if tbl else 0
        txt = (f"विभाग-वार इश्यू{per}: कुल {total:,} इश्यू, {len(tbl['rows']) if tbl else 0} विभाग।" if hi else f"Department-wise issues{per}: {total:,} issues across {len(tbl['rows']) if tbl else 0} departments.")
        follow = ["top readers this year", "overdue list"]
    elif k == "issue_count":
        scope = (f" {p.department} विभाग के" if p.department else "") if hi else (f" by {p.department} department" if p.department else "")
        subj = (f" ({p.subject} पर)" if p.subject else "") if hi else (f" on {p.subject}" if p.subject else "")
        if p.author:
            subj += (f" (लेखक {p.author} की पुस्तकें)" if hi else f" of books by {p.author}")
        if hi:
            txt = f"{scope} **{res['issues']:,} इश्यू**{subj}{per}, {res['members']:,} सदस्यों द्वारा।"
            if res.get("returns") is not None: txt += f" इसी अवधि में **{res['returns']:,} वापसी**।"
        else:
            txt = f"**{res['issues']:,} issues**{subj}{scope}{per} by {res['members']:,} members."
            if res.get("returns") is not None: txt += f" **{res['returns']:,} returns** in the same period."
        if tbl: txt += ("\nमाह-वार:" if hi else "\nMonth-wise:")
        follow = ["most issued books in the same period", "department wise issues in the same period"]
    elif k == "overdue":
        n = len(tbl["rows"]) if tbl else 0
        txt = (f"इस समय **{n}** पुस्तकें नियत तिथि के बाद भी वापस नहीं हुई हैं{(' (' + p.department + ')') if p.department else ''}। सबसे अधिक विलंब पहले।" if hi
               else f"**{n}** books are currently overdue{(' in ' + p.department) if p.department else ''}, longest overdue first.") if n else \
              ("कोई ओवरड्यू पुस्तक नहीं।" if hi else "No overdue books right now.")
    elif k == "who_has":
        t = res.get("title") or res["accno"]
        if tbl:
            r = tbl["rows"][0]
            txt = (f"**{t}** ({res['accno']}) इस समय **{r[1]} ({r[0]})**, {r[2] or ''} के पास है; इश्यू {r[3]}, नियत तिथि {r[4]}।" if hi
                   else f"**{t}** ({res['accno']}) is currently with **{r[1]} ({r[0]})**, {r[2] or ''}; issued {r[3]}, due {r[4]}.")
        else:
            st = res.get("status") or ""
            txt = (f"**{t}** ({res['accno']}) इस समय किसी को इश्यू नहीं है (स्थिति: {st or 'उपलब्ध'})।" if hi else f"**{t}** ({res['accno']}) is not issued to anyone at the moment (status: {st or 'available'}).")
        tbl = None
    elif k == "member_books":
        n = len(tbl["rows"]) if tbl else 0
        late = sum(1 for r in (tbl["rows"] if tbl else []) if r[4] and r[4] > 0)
        if hi:
            txt = f"सदस्य **{res['member']}** के नाम इस समय **{n}** पुस्तक(ें) इश्यू हैं।" + (f" इनमें **{late}** नियत तिथि के बाद हैं, कृपया शीघ्र लौटाएँ।" if late else "")
        else:
            txt = f"Member **{res['member']}** currently has **{n}** book(s) issued." + (f" **{late}** of them are past the due date; please return them soon." if late else "")
        follow = ["my dues", "my issue history", "how many times did I visit the library this year"]
    elif k == "member_history":
        txt = (f"सदस्य **{res['member']}** का इश्यू इतिहास{per}: {res['total']} रिकॉर्ड।" if hi else f"Issue history of member **{res['member']}**{per}: {res['total']} records.")
    elif k == "member_fines":
        if hi:
            txt = f"सदस्य **{res['member']}**: दर्ज बकाया पर्चियाँ कुल **₹{res['dues_total']:.0f}**; अब तक जमा जुर्माना ₹{res['fines_total']:.0f}।"
        else:
            txt = f"Member **{res['member']}**: recorded due slips total **₹{res['dues_total']:.0f}**; fines paid so far ₹{res['fines_total']:.0f}."
        if not tbl: tbl = None
    elif k == "visits":
        if res.get("member"):
            txt = (f"सदस्य **{res['member']}** ने पुस्तकालय में **{res['total']} दिन** प्रवेश किया{per}।" if hi else f"Member **{res['member']}** visited the library on **{res['total']} day(s)**{per}.")
        else:
            hl = p.hours.label if p.hours.set else ""
            hl_hi = hl.replace("after", "").replace("before", "").replace("between", "").strip()
            hl_hi = (f" {hl_hi} के बाद" if hl.startswith("after") else f" {hl_hi} से पहले" if hl.startswith("before") else f" {hl_hi} के बीच") if hl else ""
            v, d = res.get("visitors"), res.get("days")
            if not res.get("total"):
                txt = (f"इस अवधि{hl_hi} पुस्तकालय में किसी प्रवेश का रिकॉर्ड नहीं मिला{per}।" if hi
                       else f"No gate entries were recorded{(' ' + hl) if hl else ''}{per}.")
                return txt, None, []
            if hi:
                txt = f"{per.strip(' ()') or 'कुल'}{hl_hi} **{v:,} उपयोगकर्ता** (अलग-अलग सदस्य) पुस्तकालय में आए; कुल **{res['total']:,} प्रवेश**, {d} दिनों में। दिन-वार:"
            else:
                txt = (f"**{v:,} users** (distinct members) entered the library{(' ' + hl) if hl else ''}{per}, "
                       f"with **{res['total']:,} entries** over {d} day{'s' if d != 1 else ''}. Day-wise:")
            if hl:
                txt += ("\n_(केवल वे प्रवेश गिने गए जिनका IN स्कैन इस समय में है।)_" if hi else "\n_(Counted by the time of the IN scan at the gate.)_")
    elif k == "subject_count":
        b, term = res.get("by", {}), res["term"]
        term_t = term[:1].upper() + term[1:]
        cl = res.get("classes") or []
        cls = ", ".join(cl[:6]) + (f" and {len(cl) - 6} more" if len(cl) > 6 else "")
        if not res["titles"]:
            txt = (f"**{term_t}** से जुड़ी कोई पुस्तक वर्तमान संग्रह में नहीं मिली।" if hi else f"No books on **{term_t}** were found in the current collection.")
            return txt, None, []
        oth = res.get("other_status") or {}
        oth_en = "; ".join(f"{v:,} {k.lower()}" for k, v in oth.items())
        gone = []
        if res.get("withdrawn"): gone.append(f"{res['withdrawn']:,} withdrawn")
        if res.get("lost"): gone.append(f"{res['lost']:,} lost")
        if hi:
            txt = (f"**{term_t}**: वर्तमान संग्रह में **{res['titles']:,} शीर्षक** और **{res['copies']:,} प्रतियाँ** (हर पुस्तक एक बार गिनी गई)। "
                   f"इस समय {res['available']:,} उपलब्ध, {res['issued']:,} इश्यू" + (f", {oth_en}" if oth_en else "") + "।"
                   + (f" ({', '.join(gone)} प्रतियाँ नहीं गिनी गईं।)" if gone else "") + "\n"
                   f"**कैसे खोजा:** " + (f"वर्गांक {cls}: {b.get('class', 0):,} · " if cls else "") +
                   f"विषय शीर्षक: {b.get('heading', 0):,} · कीवर्ड (653): {b.get('keyword', 0):,} · शीर्षक: {b.get('title', 0):,}।")
            if res.get("only_class"): txt += f" **{res['only_class']:,} पुस्तकें केवल वर्गांक से** मिलीं।"
            txt += "\n_'Found by' कॉलम में दिखता है कि हर पुस्तक किस वर्गांक / शीर्षक / शब्द से मिली।_"
        else:
            txt = (f"**{term_t}**: the current collection has **{res['titles']:,} titles** and **{res['copies']:,} copies** (each book counted once). "
                   f"{res['available']:,} are available now, {res['issued']:,} issued" + (f", {oth_en}" if oth_en else "") + "."
                   + (f" ({' and '.join(gone)} copies are not counted.)" if gone else "") + "\n"
                   f"**How they were found:** " + (f"shelf class {cls}: {b.get('class', 0):,} · " if cls else "") +
                   f"subject heading: {b.get('heading', 0):,} · keyword (653): {b.get('keyword', 0):,} · title phrase: {b.get('title', 0):,} titles. "
                   f"A book found in more than one way is counted once.")
            if res.get("only_class"): txt += f" **{res['only_class']:,} books were found only by class number** (their titles do not name the subject)."
            txt += "\n_The **Found by** column shows the exact class number, subject heading or title phrase that matched, so any entry can be checked._"
        if res.get("layer") == "school" and res.get("includes"):
            inc = ", ".join(x[:1].upper() + x[1:] for x in res["includes"])
            txt += (f"\n_{term_t} = {inc} (सभी विभाग मिलाकर)।_" if hi else f"\n_{term_t} = {inc} combined._")
        elif res.get("layer") == "ddc":
            txt += ("\n_यह नाम किसी विभाग से नहीं मिला, इसलिए DDC वर्ग का पूरा रेंज लिया गया।_" if hi else "\n_No CSJMU department has this name, so the whole DDC division was used._")
        if not res.get("known"):
            txt += ((f"\n_वर्गांक {', '.join(res['learned'])} कैटलॉग से सीखे गए।_" if res.get("learned") else "\n_यह विषय subject map में नहीं है, इसलिए वर्गांक नहीं जोड़े गए।_") if hi else
                    (f"\n_Class no. {', '.join(res['learned'])} was learned from the catalogue (most books with this subject heading are shelved there)._" if res.get("learned")
                     else "\n_This subject is not in the subject map (knowledge/subjects.yaml), so no class number range was used. Add it there for a complete count._"))
        follow = [f"most issued books on {term}", f"how many {term} books were issued this year"]
    elif k == "status_count":
        gone = []
        if res.get("withdrawn"): gone.append(f"{res['withdrawn']:,} withdrawn")
        if res.get("lost"): gone.append(f"{res['lost']:,} lost")
        if hi:
            txt = (f"वर्तमान संग्रह में **{res['titles']:,} शीर्षक** और **{res['copies']:,} प्रतियाँ** हैं; इस समय {res['available']:,} उपलब्ध और {res['issued']:,} इश्यू।"
                   + (f" ({', '.join(gone)} प्रतियाँ इसमें शामिल नहीं; कुल परिग्रहीत {res['all_copies']:,}।)" if gone else "") + " स्थिति-वार:")
        else:
            txt = (f"The current collection has **{res['titles']:,} titles** and **{res['copies']:,} copies**; {res['available']:,} are available now and {res['issued']:,} are issued."
                   + (f" ({' and '.join(gone)} copies are not included; {res['all_copies']:,} copies have been accessioned in all.)" if gone else "") + " By status:")
    elif k == "new_additions":
        txt = (f"हाल में जोड़ी गई पुस्तकें{per}:" if hi else f"Recently added books{per}:") if tbl else ("कोई नई प्रविष्टि नहीं मिली।" if hi else "No new additions found.")
        if res.get("column_used") is None:
            txt += ("\n_(परिग्रहण तिथि का कॉलम नहीं मिला; नवीनतम रिकॉर्ड दिखाए गए हैं।)_" if hi else "\n_(No accession-date column found; showing the latest catalogue records instead.)_")
    elif k == "report" and res.get("dq"):
        n = len(tbl["rows"]) if tbl else 0
        why = {"dob": ("These members cannot use date-of-birth login; they get the e-mail code instead. A DOB shared by many members (e.g. 01-10-2004) is treated as a dummy. "
                       "Please correct the date in SOUL when the member visits the counter."),
               "email": "These members cannot receive a login code. Please add their e-mail in SOUL (Membership > Edit) when they visit.",
               "mobile": "These members cannot log in with a mobile number; they can still use member ID + e-mail code."}[res["dq"]]
        txt = f"**{res['view']}**: **{n:,}** members." + (" " + why if n else " Nothing to clean up.") + ("\nDownload Excel below for the counter staff." if n else "")
    elif k == "report":
        txt = (f"रिपोर्ट **{res['view']}**: {len(tbl['rows']) if tbl else 0} पंक्तियाँ (अधिकतम 1000)। Excel डाउनलोड के लिए नीचे बटन दबाएँ।" if hi
               else f"Report **{res['view']}**: {len(tbl['rows']) if tbl else 0} rows (max 1000). Use the button below to download Excel.")
    elif k == "report_list":
        v = ", ".join(res["views"])
        txt = (f"उपलब्ध रिपोर्ट: {v}। उदाहरण: *report overdue*, *no dues list*, *department wise report*।" if hi else f"Available reports: {v}. For example: *report overdue*, *no dues list*, *department wise report*.")
    elif k == "staff_only":
        txt = ("यह पुस्तकालय-व्यापी आँकड़ा केवल स्टाफ के लिए है। सदस्य के रूप में आप अपनी किताबें, इतिहास, बकाया और विज़िट पूछ सकते हैं, जैसे *मेरी इश्यू किताबें*, *मेरा जुर्माना*, *मैं कितनी बार आया*।" if hi
               else "Library-wide statistics are available to library staff only. As a member you can ask about your own account, e.g. *my issued books*, *my fines*, *how many times have I visited*.")
    elif k == "role_denied":
        txt = ("यह रिपोर्ट 'Reports' या 'Admin' भूमिका वाले स्टाफ के लिए है। आपका खाता परिसंचरण काउंटर के लिए है (सदस्य खोज, overdue, no-dues)।" if hi
               else "This statistic needs the *Reports* or *Admin* staff role. Your account is for the circulation counter (member lookup, overdue list, no-dues, data-quality lists).")
    elif k == "need_login":
        txt = ("अपनी इश्यू पुस्तकें/बकाया देखने के लिए कृपया **लॉगिन** करें (मोबाइल नंबर या सदस्य आईडी, फिर ई-मेल पर आया कोड)।" if hi else "To see your issued books or dues, please **log in** with your mobile number or member ID; a code is sent to your registered e-mail.")
    elif k == "not_your_account":
        txt = ("आप केवल अपना खाता देख सकते हैं। अन्य सदस्यों का विवरण स्टाफ ही देख सकते हैं।" if hi else "You can view only your own account. Other members' details are available to staff only.")
    elif k == "need_book":
        txt = ("किस पुस्तक के लिए? कृपया परिग्रहण संख्या (जैसे *accession 163824*) या शीर्षक उद्धरण में दें।" if hi else "Which book? Please give the accession number (e.g. *accession 163824*) or the title in quotes.")
    elif k == "need_subject":
        txt = ("किस विषय पर? जैसे *how many books on library science*।" if hi else "On which subject? For example *how many books on library science*.")
    elif k == "need_accno":
        txt = ("कृपया पुस्तक की परिग्रहण संख्या दें।" if hi else "Please give the book's accession number.")
    else:
        txt = ("क्षमा करें, यह गणना अभी नहीं कर सका।" if hi else "Sorry, I could not compute that yet.")
    return txt, tbl, follow
