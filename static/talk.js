// SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
// Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, either version 3
// of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
// see the LICENSE file for details.
/* Talk mode for My Library: a short two-way voice conversation after login.
   speak -> listen -> understand a few fixed intents (books, dues, new arrivals, visits, renew, search ...) ->
   answer from the dashboard data, or ask the assistant engine for anything else -> "Anything else?" -> ...
   Stops on "stop/no", two silences, the Stop button or Esc. Hindi or English by interface language. */
window.Talk = (function () {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const T = {
    en: {
      prompt: "What would you like? Say: my books, new arrivals, my dues, my visits, or search followed by a topic. To end, say goodbye.",
      short: "Say my books, new arrivals, dues, visits, or search a topic. To end, say goodbye.",
      more: "Anything else?", listening: "Listening…", speaking: "Speaking…", idle: "Talk mode off",
      silent: "I didn't hear anything.", unclear: "Sorry, I didn't catch that.",
      bye: "Thank you. Enjoy your time in the library. Goodbye.",
      readTitles: "Shall I read out the titles?", noBooks: "You have no books issued at the moment.",
      books: (n, o) => `You have ${n} book${n === 1 ? "" : "s"} with you` + (o ? `, ${o} of them overdue.` : ", none overdue."),
      book: (i, b) => `${i}. ${b.title}, due ${b.due}` + (b.overdue_days > 0 ? `, ${b.overdue_days} days overdue.` : b.days_left != null ? `, ${b.days_left} days left.` : "."),
      dues: (f, d, p) => (f ? `Your estimated fine on overdue books is ${f} rupees. ` : "") + (d ? `Dues of ${d} rupees are recorded on your account. ` : "") + (!f && !d ? "You have no dues. " : "Please pay at the circulation counter. ") + (p ? `You have paid ${p} rupees in fines till date.` : ""),
      newNone: "No new books in your subject have been recorded recently.",
      newSome: (n, s) => `${n} new book${n === 1 ? "" : "s"} in ${s} arrived recently:`,
      visits: (w) => (w.days_since_last_visit == null ? "This is your first recorded visit. " : `Your last visit was ${w.days_since_last_visit} day${w.days_since_last_visit === 1 ? "" : "s"} ago, on ${w.last_visit}. `),
      visits2: (s) => `You have visited ${s.visits_this_month} time${s.visits_this_month === 1 ? "" : "s"} this month and ${s.visits_total} times in all` + (s.avg_visit_minutes ? `, about ${s.avg_visit_minutes} minutes per visit.` : "."),
      found: (n, t) => `I found ${n} title${n === 1 ? "" : "s"} for ${t}. ` , none: "I could not find anything for that.",
      mic: "Voice conversation needs the microphone. Please allow it when the browser asks.", nosr: "Voice conversation is not supported in this browser; please use Chrome or Edge.",
      btnStart: "🎙 Talk to me", btnStop: "⏹ Stop talking", btnStandby: "⏹ Stop listening", you: "You", me: "Assistant",
      standby: "Standby — say \"hello library\" to talk", handsfree: "Hands-free", wake: "Yes, I am listening.", stopped: "Okay.",
    },
    hi: {
      prompt: "बताइए, क्या जानना चाहेंगे? कहिए: मेरी किताबें, नई किताबें, बकाया, मेरे आगमन, या किसी विषय के साथ खोजें। समाप्त करने के लिए कहिए अलविदा।",
      short: "कहिए मेरी किताबें, नई किताबें, बकाया, आगमन, या खोजें। समाप्त करने के लिए कहिए अलविदा।",
      more: "और कुछ?", listening: "सुन रहा हूँ…", speaking: "बोल रहा हूँ…", idle: "वार्तालाप बंद",
      silent: "मुझे कुछ सुनाई नहीं दिया।", unclear: "माफ़ कीजिए, मैं समझ नहीं पाया।",
      bye: "धन्यवाद। पुस्तकालय में आपका समय सुखद हो। नमस्ते।",
      readTitles: "क्या मैं किताबों के नाम पढ़ूँ?", noBooks: "अभी आपके पास कोई किताब नहीं है।",
      books: (n, o) => `आपके पास ${n} किताबें हैं` + (o ? `, जिनमें ${o} देय तिथि के बाद हैं।` : ", कोई देर से नहीं है।"),
      book: (i, b) => `${i}. ${b.title}, देय तिथि ${b.due}` + (b.overdue_days > 0 ? `, ${b.overdue_days} दिन देर।` : b.days_left != null ? `, ${b.days_left} दिन शेष।` : "।"),
      dues: (f, d, p) => (f ? `देर से लौटाने का अनुमानित जुर्माना ${f} रुपये है। ` : "") + (d ? `आपके खाते में ${d} रुपये बकाया दर्ज है। ` : "") + (!f && !d ? "आपका कोई बकाया नहीं है। " : "कृपया परिचालन काउंटर पर भुगतान करें। ") + (p ? `अब तक आपने ${p} रुपये जुर्माना दिया है।` : ""),
      newNone: "आपके विषय में हाल में कोई नई किताब दर्ज नहीं हुई है।",
      newSome: (n, s) => `${s} में ${n} नई किताबें आई हैं:`,
      visits: (w) => (w.days_since_last_visit == null ? "यह आपका पहला दर्ज आगमन है। " : `आपका पिछला आगमन ${w.days_since_last_visit} दिन पहले, ${w.last_visit} को था। `),
      visits2: (s) => `इस माह आप ${s.visits_this_month} बार और कुल ${s.visits_total} बार पुस्तकालय आए` + (s.avg_visit_minutes ? `, प्रति आगमन लगभग ${s.avg_visit_minutes} मिनट।` : "।"),
      found: (n, t) => `${t} पर ${n} किताबें मिलीं। `, none: "इस पर मुझे कुछ नहीं मिला।",
      mic: "बातचीत के लिए माइक्रोफ़ोन चाहिए। ब्राउज़र पूछे तो अनुमति दें।", nosr: "इस ब्राउज़र में आवाज़ से बातचीत संभव नहीं है; कृपया Chrome या Edge उपयोग करें।",
      btnStart: "🎙 मुझसे बात करें", btnStop: "⏹ बातचीत रोकें", btnStandby: "⏹ सुनना बंद करें", you: "आप", me: "सहायक",
      standby: "प्रतीक्षा में — बात करने के लिए कहिए \"नमस्ते\"", handsfree: "बिना क्लिक (हैंड्स-फ़्री)", wake: "जी, सुन रहा हूँ।", stopped: "ठीक है।",
    },
  };
  const RX = {
    stop: /\b(stop|bye|goodbye|exit|quit|finish|that'?s all|nothing|no thanks?|no)\b|रुको|रोक|बंद|बस|नहीं|अलविदा|समाप्त/i,
    yes: /\b(yes|yeah|yep|ok|okay|sure|please|read)\b|हाँ|हां|जी|ठीक|पढ़/i,
    search: /^(?:please\s+)?(?:search|find|look\s+for|books?\s+(?:on|about|by)|खोज\w*|ढूँढ\w*|ढूंढ\w*|तलाश\w*)\s+(.+)$/i,
    topicBooks: /^(.+?)\s+(?:books?|पर\s+किताब\w*|की\s+किताब\w*|पर\s+पुस्तक\w*)$/i,
    mine: /\b(my|mine|issued|borrowed|overdue|due|return|with\s+me)\b|मेरी|मेरे|मेरा|देय|लौटा|पास/i,
    dues: /\b(dues?|fines?|fees?|charges?|payable|penalty)\b|बकाया|जुर्माना|शुल्क|फाइन/i,
    books: /\b(books?|issued|borrowed|overdue|loans?|returns?)\b|किताब|पुस्तक|बुक|देय|लौटा/i,
    arrivals: /\b(new|arrivals?|recent|latest|added)\b|नई|नया|नए|नवीन|आई/i,
    visits: /\b(visits?|visited|footfall|attendance|last\s+time|came)\b|आगमन|विज़िट|विजिट|कब\s+आया|आया\s+था/i,
    renew: /\b(renew\w*|extend\w*)\b|नवीनी|रिन्यू|बढ़ा/i,
    help: /\b(help|options|what\s+can|menu)\b|मदद|सहायता|विकल्प/i,
    barge: /(?:^|\s)(stop|quiet|silence|enough|स्टॉप|स्टाप|स्टोप|रुको|रुकिए|रुकें|रुक|बस|चुप)(?=\s|$|[।.!,?])/i,   // interrupt while speaking (never spoken by the assistant itself)
    wake: /\b(hello|hi|hey|namaste|namaskar|library|assistant|excuse\s+me)\b|नमस्ते|नमस्कार|सुनो|सुनिए|सहायक|पुस्तकालय|लाइब्रेरी/i,
  };

  let ctx = null, state = "idle", rec = null, barge = null, silence = 0, panel = null, logEl = null, statusEl = null, btn = null, hfBox = null, running = false, standingBy = false, standbyOff = false;
  const handsfree = () => !standbyOff && ((ctx && ctx.kiosk) || localStorage.getItem("lib_talk_handsfree") === "1");
  const lang = () => (ctx && ctx.lang) || ((localStorage.getItem("lib_lang") || "en").startsWith("hi") ? "hi" : "en");
  const t = (k) => T[lang()][k] || T.en[k];
  const secure = () => window.isSecureContext || ["localhost", "127.0.0.1"].includes(location.hostname);

  function ui(status) {
    state = status;
    if (statusEl) statusEl.textContent = status === "listening" ? "🎙 " + t("listening") : status === "speaking" ? "💬 " + t("speaking") : status === "standby" ? "👂 " + t("standby") : t("idle");
    if (panel) panel.dataset.state = status;
    if (btn) btn.textContent = running ? t("btnStop") : standingBy ? t("btnStandby") : t("btnStart");
  }
  function log(who, text) {
    if (!logEl) return;
    const d = document.createElement("div"); d.className = "talk-line " + who;
    d.innerHTML = `<b>${who === "you" ? t("you") : t("me")}:</b> ${String(text).replace(/[<>]/g, "")}`;
    logEl.appendChild(d); while (logEl.children.length > 8) logEl.removeChild(logEl.firstChild);
    logEl.scrollTop = logEl.scrollHeight;
  }
  function say(text) {
    return new Promise((resolve) => {
      if (!running) return resolve();
      log("me", text); ui("speaking");
      if (!window.speechSynthesis) return resolve();
      speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text); u.lang = lang() === "hi" ? "hi-IN" : "en-IN"; u.rate = 0.95;
      const voices = speechSynthesis.getVoices();
      const v = (window.A11y && A11y.pickVoice && A11y.pickVoice(lang())) || voices.find((x) => x.lang && x.lang.toLowerCase().startsWith(u.lang.toLowerCase())) || voices.find((x) => x.lang && x.lang.toLowerCase().startsWith(lang()));
      if (v) u.voice = v;
      let done = false; const fin = () => { if (done) return; done = true; killBarge(); resolve(); };
      u.onend = u.onerror = fin; speechSynthesis.speak(u);
      setTimeout(fin, 1500 + text.length * 90);      // safety: some browsers never fire onend
      startBarge(() => { speechSynthesis.cancel(); interrupted = true; fin(); });   // "stop" while speaking cuts it off
    });
  }
  let interrupted = false;
  function killBarge() { bargeWanted = false; try { barge && barge.abort(); } catch (e) { /* ignore */ } barge = null; }
  function startBarge(onStop) {
    if (!SR || barge) return;
    if (!bargeWanted) bargeRestarts = 0;
    bargeWanted = true;
    try {
      barge = new SR(); barge.lang = lang() === "hi" ? "hi-IN" : "en-IN"; barge.continuous = true; barge.interimResults = true;
      barge.onresult = (e) => { for (let i = e.resultIndex; i < e.results.length; i++) { const tx = (e.results[i][0].transcript || "").trim(); if (RX.barge.test(tx) && tx.split(/\s+/).length <= 6) { log("you", tx); bargeWanted = false; killBarge(); onStop(); return; } } };
      barge.onerror = (e) => { barge = null; if (e.error === "not-allowed" || e.error === "service-not-allowed") bargeWanted = false; };
      barge.onend = () => { barge = null; if (bargeWanted && bargeRestarts++ < 30) setTimeout(() => startBarge(onStop), 250); };   // Chrome closes the mic after a few silent seconds: reopen while still speaking
      barge.start();
    } catch (e) { barge = null; }
  }
  let bargeWanted = false, bargeRestarts = 0;
  function listen(ms = 7000) {
    return new Promise((resolve) => {
      if (!running || !SR) return resolve(null);
      killBarge(); ui("listening");
      rec = new SR(); rec.lang = lang() === "hi" ? "hi-IN" : "en-IN"; rec.interimResults = false; rec.maxAlternatives = 3;
      let heard = null, ended = false;
      const fin = (v) => { if (ended) return; ended = true; rec = null; resolve(v); };
      rec.onresult = (e) => { heard = e.results[0] && e.results[0][0] ? e.results[0][0].transcript.trim() : null; };
      rec.onend = () => fin(heard);
      rec.onerror = (e) => { if (e.error === "not-allowed" || e.error === "service-not-allowed") { alert(t("mic")); stop(); } fin(heard); };
      try { rec.start(); } catch (e) { fin(null); }
      setTimeout(() => { try { rec && rec.stop(); } catch (e) { /* ignore */ } setTimeout(() => fin(heard), 800); }, ms);
    });
  }
  const clean = (s) => String(s || "").replace(/\*\*/g, "").replace(/`/g, "").replace(/\[(.*?)\]\(.*?\)/g, "$1").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
  async function askEngine(message) {
    try {
      const res = await fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json", "X-Member-Token": ctx.token || "" },
        body: JSON.stringify({ message, lang: lang(), session_id: "talk-" + (ctx.memId || "x") }) });
      const r = await res.json();
      let text = clean(r.reply);
      if (Array.isArray(r.books) && r.books.length) {
        text += " " + r.books.slice(0, 3).map((b, i) => `${i + 1}. ${clean(b.title)}${b.author ? (lang() === "hi" ? ", लेखक " : ", by ") + clean(b.author) : ""}${b.status ? " — " + clean(b.status) : ""}.`).join(" ");
        if (r.books.length > 3) text += lang() === "hi" ? ` और ${r.books.length - 3} और स्क्रीन पर हैं।` : ` ${r.books.length - 3} more are on screen.`;
      }
      return text || t("none");
    } catch (e) { return t("none"); }
  }

  async function handle(heard) {
    const h = heard.toLowerCase(), d = ctx.data, s = d.summary, w = ctx.welcome;
    let m;
    if (RX.help.test(h)) return say(t("prompt"));
    if ((m = h.match(RX.search))) { const term = (m[1] || "").trim(); if (term) return say(await askEngine((lang() === "hi" ? "" : "books on ") + term)); }
    if (RX.dues.test(h) && !/overdue|ओवरड्यू/.test(h)) return say(t("dues")(Math.round(s.est_overdue_fine || 0), Math.round(s.dues_total || 0), Math.round(s.fines_paid || 0)));
    if (RX.arrivals.test(h)) {
      const a = w && w.arrivals; if (!a || !a.count) return say(t("newNone"));
      return say(t("newSome")(a.count, a.subject) + " " + a.items.map((it, i) => `${i + 1}. ${it.title}${it.author ? (lang() === "hi" ? ", लेखक " : ", by ") + it.author : ""}.`).join(" "));
    }
    if (RX.visits.test(h)) return say(t("visits")(w || {}) + t("visits2")(s));
    if (RX.renew.test(h)) return say(await askEngine(lang() === "hi" ? "किताब का नवीनीकरण कैसे करें" : "how to renew a book"));
    if (RX.books.test(h) && (RX.mine.test(h) || /^(?:the\s+)?(?:books?|किताब\w*|पुस्तक\w*)$/i.test(h.trim()))) {
      if (!d.current.length) return say(t("noBooks"));
      await say(t("books")(d.current.length, s.overdue_now || 0) + " " + t("readTitles"));
      const ans = await listen(5000); if (ans) log("you", ans);
      if (ans && RX.yes.test(ans) && !RX.stop.test(ans)) return say(d.current.map((b, i) => t("book")(i + 1, { ...b, due: fmtDate(b.due) })).join(" "));
      return;
    }
    if ((m = h.match(RX.topicBooks)) && m[1].trim() && !RX.mine.test(m[1])) return say(await askEngine((lang() === "hi" ? "" : "books on ") + m[1].trim()));
    return say(await askEngine(heard));
  }
  const fmtDate = (d) => { try { return new Date(d).toLocaleDateString(lang() === "hi" ? "hi-IN" : "en-IN", { day: "numeric", month: "long", year: "numeric" }); } catch (e) { return d; } };

  async function loop(first) {
    silence = 0;
    if (first) await say(ctx.greeting ? ctx.greeting + " " + t("short") : t("prompt"));
    while (running) {
      if (interrupted) { interrupted = false; await say(t("stopped")); }
      const heard = await listen();
      if (!running) break;
      if (!heard) {
        silence += 1;
        if (silence >= 2) { await say(t("bye")); break; }
        await say(t("silent") + " " + t("short")); continue;
      }
      silence = 0; log("you", heard);
      if (RX.stop.test(heard) && !RX.search.test(heard) && !RX.books.test(heard)) { await say(t("bye")); break; }
      await handle(heard);
      if (!running) break;
      await say(t("more"));
    }
    stop();
  }

  function start(withGreeting) {
    if (!SR) { alert(t("nosr")); return; }
    if (!secure()) { alert(window.A11y ? A11y.t("insecure") : t("mic")); return; }
    if (running) return;
    if (window.A11y && A11y.stop) A11y.stop();   // silence any read-aloud (and its own stop-word listener) first
    standingBy = false; interrupted = false; running = true; ui("speaking");
    sessionStorage.setItem("lib_talk_started", "1");
    loop(!!withGreeting);
  }
  function stop() {
    running = false; killBarge();
    try { rec && rec.abort(); } catch (e) { /* ignore */ }
    rec = null; window.speechSynthesis && speechSynthesis.cancel(); ui("idle");
    if (handsfree() && SR && secure()) standby();
  }
  /** Hands-free: keep the mic open quietly and restart the conversation on a wake word. */
  async function standby() {
    if (standingBy) return;
    standingBy = true; ui("standby");
    while (standingBy && !running) {
      if (document.hidden) { await new Promise((r) => setTimeout(r, 1500)); continue; }
      const heard = await new Promise((resolve) => {
        let got = null, ended = false; const fin = () => { if (!ended) { ended = true; rec = null; resolve(got); } };
        try {
          rec = new SR(); rec.lang = lang() === "hi" ? "hi-IN" : "en-IN"; rec.interimResults = false; rec.maxAlternatives = 3;
          rec.onresult = (e) => { got = e.results[0] && e.results[0][0] ? e.results[0][0].transcript.trim() : null; };
          rec.onend = fin; rec.onerror = (e) => { if (e.error === "not-allowed" || e.error === "service-not-allowed") { standingBy = false; standbyOff = true; } fin(); };
          rec.start();
        } catch (e) { fin(); }
        setTimeout(() => { try { rec && rec.stop(); } catch (e) { /* ignore */ } setTimeout(fin, 800); }, 8000);
      });
      if (!standingBy || running) break;
      if (heard && RX.wake.test(heard)) { log("you", heard); standingBy = false; running = true; ui("speaking"); await say(t("wake")); loop(false); return; }
      if (!heard) await new Promise((r) => setTimeout(r, 300));
    }
    standingBy = false; if (!running) ui("idle");
  }
  function leaveStandby() { standbyOff = true; standingBy = false; try { rec && rec.abort(); } catch (e) { /* ignore */ } rec = null; ui("idle"); }
  /** Mount the talk panel inside `host`. ctx = {data, welcome, greeting, lang, token, memId, kiosk} */
  function mount(host, c) {
    ctx = c; stop();
    panel = document.createElement("div"); panel.className = "talk"; panel.setAttribute("role", "region"); panel.setAttribute("aria-label", "Voice conversation");
    panel.innerHTML = `<div class="talk-head"><span class="talk-dot" aria-hidden="true"></span><span class="talk-status"></span></div><div class="talk-log" aria-live="polite"></div>`;
    btn = document.createElement("button"); btn.type = "button"; btn.className = "btn talk-btn";
    btn.onclick = () => (running ? (standbyOff = true, stop()) : standingBy ? leaveStandby() : (standbyOff = false, start(false)));
    const hf = document.createElement("label"); hf.className = "talk-hf";
    hfBox = document.createElement("input"); hfBox.type = "checkbox"; hfBox.checked = handsfree();
    hfBox.onchange = () => { localStorage.setItem("lib_talk_handsfree", hfBox.checked ? "1" : "0"); standbyOff = !hfBox.checked; if (hfBox.checked && !running && !standingBy && SR && secure()) standby(); if (!hfBox.checked && standingBy) leaveStandby(); };
    hf.appendChild(hfBox); hf.appendChild(document.createTextNode(" " + t("handsfree")));
    panel.querySelector(".talk-head").appendChild(hf);
    panel.querySelector(".talk-head").appendChild(btn);
    statusEl = panel.querySelector(".talk-status"); logEl = panel.querySelector(".talk-log");
    host.appendChild(panel); ui("idle");
    document.addEventListener("keydown", (e) => { if (e.key !== "Escape") return; if (running) { standbyOff = true; stop(); } else if (standingBy) leaveStandby(); });
    if (c.kiosk && SR && secure()) setTimeout(() => start(true), 300);
    else if (handsfree() && SR && secure()) setTimeout(standby, 300);
    return { start, stop };
  }
  return { mount, start, stop, isRunning: () => running };
})();
