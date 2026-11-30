# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
"""
A fake SOUL database for development and tests (SOUL_MOCK=true in .env).
It recognises the SQL each skill sends and returns realistic sample rows, so the
whole assistant can be exercised on a machine without SQL Server.
NEVER enable this on the production server.
"""
from __future__ import annotations

import random
import re
from datetime import date, timedelta

from .db import Row

random.seed(7)
TITLES = ["Mathematical Physics And Newtonian Mechanics", "Principles Of Marketing", "Data Structures And Algorithms",
          "Organic Chemistry", "Library And Information Science: An Introduction", "Indian Constitution", "Machine Learning",
          "Microbiology", "Financial Accounting", "Research Methodology"]
DEPTS = ["Chemistry", "Physics", "Management", "Law", "Computer Science", "Library Science", "Life Sciences", "Commerce"]
MEMBERS = [("S2021-045", "Rahul Verma", "Management"), ("S2022-118", "Priya Singh", "Chemistry"), ("F0021", "Dr. A. Mishra", "Physics"),
           ("S2023-007", "Aman Gupta", "Law"), ("R2020-003", "Neha Tiwari", "Library Science")]
TODAY = date.today()


def _d(n):
    return TODAY - timedelta(days=n)


class MockBackend:
    driver = "MOCK"
    last_error = ""

    def execute_member_update(self, sql, params):
        """Apply the one permitted UPDATE to the in-memory people (admin page tests)."""
        people = getattr(self, "_people", {})
        mc = str(params[-1]).strip()
        if mc not in people:
            return 0
        cols = [c.split("=")[0].strip() for c in sql.split("SET", 1)[1].split("WHERE")[0].split(",")]
        for c, v in zip(cols, params[:-1]):
            key = {"mem_email": "email", "mem_tmpphone": "phone", "date_of_birth": "dob"}[c]
            people[mc][key] = (v.date() if hasattr(v, "date") else v) if v is not None else ("" if key != "dob" else None)
        return 1

    def configured(self): return True
    def healthy(self): return True

    def query(self, sql: str, params=(), max_rows: int = 1000):
        s = re.sub(r"\s+", " ", sql).strip()
        low = s.lower()
        params = list(params)

        if low == "select 1": return [Row(a=1)]
        # ---- v3.2: subject detail, status labels, author counts, top books by record ----
        if low.startswith("select z.recid, z.val from ("):
            if "from dbo.location l where" in low:
                return [Row(RecID=i, Val=f"02{i % 10}.{i} RAN") for i in range(1, 401)] + [Row(RecID=900, Val="LIB001")]
            if "b.tag in (600" in low:
                return [Row(RecID=i, Val="Library science--India") for i in range(300, 420)]
            if "b.tag in (653)" in low:
                return [Row(RecID=i, Val="Digital libraries") for i in range(410, 415)]
            return [Row(RecID=i, Val="Introduction to library science") for i in range(380, 440)]
        if "as status, count(distinct a.p852) as copies, count(distinct a.recid) as titles" in low:
            return [Row(Status="AV", Copies=1210, Titles=420), Row(Status="IS", Copies=150, Titles=120), Row(Status="WI", Copies=88, Titles=60),
                    Row(Status="LO", Copies=4, Titles=4), Row(Status="MI", Copies=2, Titles=2)]
        if "as code, count(*) as copies, count(distinct recid) as titles" in low:
            return [Row(Code="AV", Copies=150232, Titles=70000), Row(Code="WI", Copies=15839, Titles=9000), Row(Code="IS", Copies=3572, Titles=3000),
                    Row(Code="LO", Copies=108, Titles=100), Row(Code="MI", Copies=7, Titles=7), Row(Code="", Copies=2, Titles=2)]
        if "select count(distinct recid) as titles, count(*) as copies from dbo.location h where" in low:
            return [Row(Titles=73420, Copies=153813)]
        if "group by t.recid order by issues desc" in low:
            return [Row(RecID=10 + i, Issues=973 - i * 40, Readers=420 - i * 10, CopiesUsed=12 - i) for i in range(5)]
        if low.startswith("select b.recid, b.tag, b.sbfld, b.fvalue from dbo.biblidetails b where b.recid in"):
            out = []
            for i in params:
                out += [Row(RecID=i, Tag=245, SbFld="a", FValue=f"Practical pharmaceutical chemistry {i} /"), Row(RecID=i, Tag=245, SbFld="c", FValue="A. H. Beckett and J. B. Stenlake"),
                        Row(RecID=i, Tag=250, SbFld="a", FValue="4th ed."), Row(RecID=i, Tag=260, SbFld="c", FValue="c2004.")]
            return out
        if "as acc, a.status from dbo.location a where a.recid in" in low:
            return [Row(RecID=i, Acc=str(70000 + i * 10 + k), Status="AV") for i in params for k in range(8)]
        if "select top 500 a.recid, count(distinct a.p852) as c" in low:
            return [Row(RecID=20 + i, C=5 - i) for i in range(4)]
        if "select a.recid, min(ltrim(a.k852)) as c" in low:
            return [Row(RecID=20 + i, C="658.8 KOT") for i in range(4)]
        if "count(distinct case when a.status = 'is' then a.p852 end) as issued" in low and "b.tag in (100, 110, 700, 710)" in low:
            return [Row(Titles=4, Copies=36, Available=30, Issued=5)]
        # ---- subject engine (app/subjects.py) ----
        if "select top 5 left(ltrim(a.k852), 3) as cls" in low:
            return [Row(Cls="338", N=40), Row(Cls="910", N=12)]
        if "as titles, count(distinct a.p852) as copies" in low:
            return [Row(Titles=612, Copies=1874, Available=1590, Issued=231)]
        if low.startswith("select distinct z.recid from ("):
            if "from dbo.location l where" in low: ids = range(1, 501)              # class 020-029
            elif "b.tag in (600" in low: ids = list(range(300, 560))               # subject headings
            elif "b.tag in (653)" in low: ids = range(540, 560)
            else: ids = list(range(450, 590))                                      # title words
            return [Row(RecID=i) for i in ids]
        if "select top 3000 a.recid" in low:
            return [Row(RecID=1, Title="Reference service /", Author="S. R. Ranganathan", ClassMin="025.52 RAN", ClassMax="025.52 RAN", Copies=6, Available=5),
                    Row(RecID=320, Title="Five laws of library science /", Author="S. R. Ranganathan", ClassMin="020.1 RAN", ClassMax="020.1 RAN", Copies=5, Available=5),
                    Row(RecID=560, Title="Library science today :", Author="P. N. Kaula", ClassMin="LIB001", ClassMax="LIB001", Copies=2, Available=1)]
        # ---- top visitors ----
        if "as days from dbo.visitorlog" in low: return [Row(Entries=9120, Visitors=2410, Days=27)]
        if "with v as ( select l.mem_cd, l.visit" in low:
            return [Row(Member=mc + "  ", Name=n, Department=d, Visits=40 - i * 5, Days=35 - i * 5, Minutes=5200 - i * 700)
                    for i, (mc, n, d) in enumerate(MEMBERS)]
        # ---- member dashboard (app/dashboard.py) ----
        if "left join dbo.mem_photo mp" in low:
            code = str(params[0]).strip().upper()
            for mc, name, dept in MEMBERS:
                if mc == code:
                    f, *l = name.split()
                    staff_like = mc.startswith("F")
                    return [Row(mem_cd=mc + "    ", mem_id=mc, mem_firstnm=f, mem_midnm=None, mem_lstnm=" ".join(l),
                                mem_email=f"{f.lower()}@csjmu.ac.in", mem_tmpphone="8415802396,9876543210", mem_year=_d(900),
                                mem_effctupto=_d(-240), member_photo=None, course_type="Faculty" if staff_like else "Student",
                                department="Faculty of " + dept, program="M.Sc. " + dept if not staff_like else dept, branch=dept)]
            return []
        if "with latest_issue as" in low:
            return [Row(acc_no="163824    ", title=TITLES[0] + " /", iss_dt=_d(48), due_dt=_d(18)),
                    Row(acc_no="130146    ", title=TITLES[2], iss_dt=_d(10), due_dt=_d(-20)),
                    Row(acc_no="171002    ", title=TITLES[6], iss_dt=_d(3), due_dt=_d(-27))]
        if "coalesce(tr.recv_dt, tmf.ret_dt)" in low:
            out = []
            for i in range(14):
                iss = _d(60 + i * 45); due = iss + timedelta(days=30); ret = due + timedelta(days=(6 if i % 4 == 0 else -5))
                out.append(Row(acc_no=str(150000 + i * 37), title=TITLES[i % len(TITLES)], iss_dt=iss, due_dt=due, ret_dt=ret,
                               fine_amt=6 if i % 4 == 0 else 0, fine_slip_no=f"F{900 + i}" if i % 4 == 0 else None))
            return out
        if "from t_memdue where mem_cd" in low: return [Row(slip_no="D1021", slip_dt=_d(5), due_amt=30)]
        if "from t_memfine where mem_cd" in low and "sum(" in low: return [Row(n=24)]
        if "from visitorlog where mem_cd" in low:
            from datetime import datetime as _dtm
            out = []
            for i in range(22):
                d = _d(i * 3); tin = _dtm(d.year, d.month, d.day, 10 + i % 5, 15); tout = tin + timedelta(minutes=45 + (i * 17) % 120)
                out.append(Row(visit=str(1 + i % 2), in_time=tin, out_time=tout if i else None, vdate=d))
            return out
        if "select top 8 s.fvalue as subject" in low:
            return [Row(subject=x, n=n) for x, n in [("Physics", 6), ("Computer science", 4), ("Marketing", 2), ("Chemistry, Organic", 2)]]
        if "select top 60 m.mem_cd" in low:
            q = str(params[2]).strip("%").lower()
            return [Row(mem_cd=mc, mem_id=mc, mem_firstnm=n.split()[0], mem_midnm=None, mem_lstnm=" ".join(n.split()[1:]),
                        program=d, branch=d, course_type="Student") for mc, n, d in MEMBERS if q in n.lower() or q == mc.lower()]
        if "as [dob on record]" in low:
            return [Row(**{"Member ID": "S2022-118", "Code": "S2022-118", "Name": "Priya Singh", "Category": "Student", "Program": "Chemistry",
                           "Mobile": "9876543210", "E-mail": "priya@csjmu.ac.in", "DOB on record": "01-10-2004", "Valid till": "19-05-2027"})]
        # ---- v3.4 admin: member search / get (staff.SEARCH_SQL) + edits ----
        if "m.mem_prmntphone, m.date_of_birth" in low:
            people = getattr(self, "_people", None)
            if people is None:
                self._people = people = {
                    "S2021-045": dict(name="Rahul Verma", email="rahul@csjmu.ac.in", phone="8415802396,9876543210", dob=date(2003, 5, 14), cat="Student", prog="M.Sc. Management", off=-300),
                    "S2022-118": dict(name="Priya Singh", email="priya@csjmu.ac.in", phone="9876543210", dob=date(2004, 10, 1), cat="Student", prog="M.Sc. Chemistry", off=-200),
                    "F0021": dict(name="Dr. A. Mishra", email="amishra@csjmu.ac.in", phone="9999900001", dob=date(1975, 2, 2), cat="Faculty", prog="Physics", off=-900),
                    "S2023-007": dict(name="Aman Gupta", email="", phone="9999900002", dob=date(2005, 1, 20), cat="Student", prog="LL.B.", off=-100),
                    "R2020-003": dict(name="Neha Tiwari", email="neha@csjmu.ac.in", phone="9999900003", dob=date(1998, 8, 8), cat="Research Scholar", prog="Library Science", off=40),
                }
            q = [str(x).strip("%").lower() for x in params]
            out = []
            for mc, d in people.items():
                blob = " ".join([mc, d["name"], d["email"], d["phone"], d["prog"]]).lower()
                if any(x and x in blob for x in q):
                    out.append(Row(mem_cd=mc, mem_id=mc, name=d["name"], mem_email=d["email"], mem_tmpphone=d["phone"], mem_prmntphone="0512-2222",
                                   date_of_birth=d["dob"], mem_year=_d(800), mem_entry_dt=_d(800), mem_effctupto=_d(d["off"]), mem_gender="",
                                   category=d["cat"], program=d["prog"], department="Faculty of " + d["prog"].split()[-1], branch=d["prog"].split()[-1]))
            return out
        # ---- v3.3 login: members by mobile / id / email, dummy-DOB scan ----
        if "group by try_convert(date, date_of_birth) having count(*) > ?" in low:
            return [Row(dob=date(2004, 10, 1), n=1830), Row(dob=date(2025, 7, 26), n=466)]
        if "m.date_of_birth" in low and "from dbo.m_member m" in low:
            people = [  # mem_cd, name, dept, email, phone, dob, expiry-offset-days(-ve = future)
                ("S2021-045", "Rahul Verma", "Management", "rahul@csjmu.ac.in", "8415802396,9876543210", date(2003, 5, 14), -300),
                ("S2022-118", "Priya Singh", "Chemistry", "priya@csjmu.ac.in", "9876543210", date(2004, 10, 1), -200),   # dummy DOB, shares mobile
                ("F0021", "Dr. A. Mishra", "Physics", "amishra@csjmu.ac.in", "9999900001", date(1975, 2, 2), -900),
                ("S2023-007", "Aman Gupta", "Law", "", "9999900002", date(2005, 1, 20), -100),                              # no email
                ("R2020-003", "Neha Tiwari", "Library Science", "neha@csjmu.ac.in", "9999900003", date(1998, 8, 8), 40),  # expired
            ]
            q = str(params[0]).lower()
            out = []
            for mc, name, dept, email, phone, dob, off in people:
                digits = q.strip("%")
                hit = (("=" in low and "mem_email" in low and email.lower() == q) or
                       ("mem_tmpphone" in low and digits and digits in phone.replace(",", "")) or
                       ("mem_cd" in low and "=" in low and q.upper() == mc.lower().upper()))
                if hit:
                    f, *l = name.split()
                    out.append(Row(mem_cd=mc + "  ", mem_id=mc, mem_firstnm=f, mem_midnm=None, mem_lstnm=" ".join(l), mem_email=email,
                                   mem_tmpphone=phone, mem_effctupto=_d(off), mem_year=_d(800), date_of_birth=dob,
                                   ctgry_desc="Faculty" if mc.startswith("F") else "Student", program_name=dept, faculty_dept=dept))
            return out
        # member profile (login)
        if "from dbo.m_member m" in low and "mem_tmpphone" in low:
            code = str(params[0]).upper()
            for mc, name, dept in MEMBERS:
                if mc == code:
                    f, *l = name.split()
                    return [Row(mem_cd=mc, mem_id=mc, mem_firstnm=f, mem_midnm=None, mem_lstnm=" ".join(l), mem_email=f"{f.lower()}@csjmu.ac.in",
                                mem_tmpphone="8415802396,9876543210", mem_effctupto=_d(-300), ctgry_desc="Student", program_name=dept, faculty_dept=dept)]
            return []
        # book title by accno
        if "select top 1 c.fvalue as title, d.fvalue as author" in low:
            return [Row(Title=TITLES[int(str(params[0])[-1]) % len(TITLES)], Author="K, DWIVEDI P. R")] if str(params[0]).isdigit() else []
        if "select status from dbo.location where p852" in low: return [Row(Status="IS")]
        # overdue
        if "days_overdue" in low and "with cur as" in low:
            return [Row(Member=m, Name=n, Department=d, AccNo=str(163800 + i), Title=TITLES[i], Issued=_d(80 + i * 10), Due=_d(50 + i * 10), Days_Overdue=50 + i * 10)
                    for i, (m, n, d) in enumerate(MEMBERS)]
        # frequency by accno
        if "select count(*) from dbo.vcmpltissue v where v.acc_no" in low: return [Row(n=23)]
        if "select top 1 v.iss_dt, v.due_dt from dbo.vcmpltissue" in low: return [Row(iss_dt=_d(12), due_dt=_d(-18))]
        if "year(v.iss_dt) as year, count(*) as issues from dbo.vcmpltissue v where v.acc_no" in low:
            return [Row(Year=2026, Issues=6), Row(Year=2025, Issues=9), Row(Year=2024, Issues=8)]
        # frequency by title
        if "count(distinct v.acc_no) as copies_used" in low:
            return [Row(Title=t, Issues=random.randint(5, 90), Copies_Used=random.randint(1, 6)) for t in TITLES[:5]]
        # top books
        if "count(distinct v.mem_cd) as readers" in low:
            n = int(re.search(r"select top (\d+)", low).group(1))
            return [Row(Title=t, Issues=120 - i * 9, Readers=80 - i * 5) for i, t in enumerate(TITLES[:n])]
        # top readers
        if "group by v.mem_cd order by issues desc" in low:
            return [Row(Member=m, Name=n, Department=d, Issues=40 - i * 4) for i, (m, n, d) in enumerate(MEMBERS)]
        # dept issues
        if "group by isnull(fd.fclty_dept_dscr, v.mem_dept)" in low:
            return [Row(Department=d, Issues=900 - i * 70, Members=120 - i * 9) for i, d in enumerate(DEPTS)]
        # issue_count pieces
        if low.startswith("select count(*) from dbo.vcmpltissue") or low.startswith("select count(*) from dbo.vcmpltissuedetails"): return [Row(n=4312)]
        if "from dbo.t_receive r where r.recv_dt is not null" in low: return [Row(n=4107)]
        if "select count(distinct v.mem_cd)" in low: return [Row(n=1290)]
        if "group by year(v.iss_dt), month(v.iss_dt)" in low:
            return [Row(Year=2026, Month=m, Issues=random.randint(250, 600)) for m in range(10, 0, -1)]
        # who has
        if "from dbo.t_issue i join dbo.vcmpltissuedetails v" in low:
            return [Row(Member="S2021-045", Name="Rahul Verma", Department="Management", Issued=_d(12), Due=_d(-18))]
        # member books
        if "with li as (select acc_no, max(iss_dt)" in low:
            return [Row(AccNo="163824", Title=TITLES[0], Issued=_d(45), Due=_d(15)), Row(AccNo="150806", Title="10 Judgements That Changed India", Issued=_d(10), Due=_d(-20))]
        if "from dbo.vcmpltissuedetails v where v.mem_cd = ?" in low and "returned" in low:
            return [Row(AccNo=str(163800 + i), Title=TITLES[i], Issued=_d(30 * i + 20), Due=_d(30 * i - 10), Returned=_d(30 * i - 12) if i else None) for i in range(6)]
        if "from dbo.t_memfine where mem_cd" in low: return [Row(n=40)]
        if "from dbo.t_memdue where mem_cd" in low: return [Row(Slip="D1021", Date=_d(5), Amount=30)]
        # visits
        if "count(distinct convert(date, l.datetime))" in low: return [Row(n=37)]
        if "from dbo.visitorlog l where l.mem_cd" in low: return [Row(Date=_d(i), Entries=1) for i in range(5)]
        if "count(distinct l.mem_cd) as visitors" in low: return [Row(Date=_d(i), Entries=600 + i * 7, Visitors=540 + i * 5) for i in range(7)]
        if low.startswith("select count(*) from dbo.visitorlog"): return [Row(n=4830)]
        # subject count
        if "sum(case when a.status = 'av'" in low: return [Row(Copies=1864, Titles=412, Available=1590, Issued=251)]
        if "group by c.fvalue order by copies desc" in low: return [Row(Title=t, Copies=30 - i * 3) for i, t in enumerate(TITLES[:6])]
        if "select status, count(*) as copies from dbo.location" in low:
            return [Row(Status="AV", Copies=141200), Row(Status="IS", Copies=19800), Row(Status="MS", Copies=2314)]
        if "count(distinct recid) from dbo.location" in low: return [Row(n=67156)]
        if low.startswith("select count(*) from dbo.location"): return [Row(n=163314)]
        if "status, count(*) as total from dbo.location" in low: return [Row(Status="AV", Total=141200), Row(Status="IS", Total=19800)]
        # new additions: pretend AccDate exists
        if "from dbo.visitorlog l where convert(date, l.datetime)" in low:
            return [Row(Visitors=611, Inside=142)]
        if "as added" in low:
            if "a.accdate" in low and "a.recid in (" in low:   # welcome: new arrivals for the member's subject
                return [Row(RecID=700 + i, AccNo=str(165100 + i), Title=TITLES[i % 10], Author="Sharma, R K", Added=_d(i * 3)) for i in range(6)]
            if "a.accdate" in low:
                return [Row(AccNo=str(165000 + i), Title=TITLES[i % 10], Author="Various", Added=_d(i * 2)) for i in range(8)]
            raise Exception("Invalid column name")
        # reports
        if low.startswith("select top 1000 * from dbo.["):
            return [Row(mem_cd=m, name=n, department=d, acc_no=str(163800 + i), due_dt=_d(20 + i)) for i, (m, n, d) in enumerate(MEMBERS)]
        # opac base query
        if "cte_bookdetails" in low:
            term = str(params[1]).strip("%").lower() if len(params) > 1 else ""
            out = []
            for i, t in enumerate(TITLES):
                if term in t.lower() or (params[1:] and str(params[1]).strip("%") in ("163824", "150806")):
                    for c in range(3):
                        out.append(Row(AccNo=str(163820 + i * 3 + c), ClassNo="530.15", Title=t, Author="K, DWIVEDI P. R", Subject="Physics",
                                       Location="Library-Hall1-Almirah101-Rack2", Status="AV" if c else "IS", RecID=i))
            return out
        # selftest helpers
        if "select top 1 acc_no from dbo.vcmpltissue" in low: return [Row(acc_no="163824")]
        if "select top 1 mem_cd from dbo.vcmpltissue" in low: return [Row(mem_cd="S2021-045")]
        return []
