// SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
// Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// This program is free software: you can redistribute it and/or modify it under the terms of the
// GNU Affero General Public License as published by the Free Software Foundation, either version 3
// of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
// see the LICENSE file for details.
/* Accessibility layer shared by all pages (chat, My Library, Admin).
   - Toolbar: text size, high contrast (dark / yellow-on-black), dyslexia-friendly font, reduced motion, read-aloud on/off
   - Read-aloud (speechSynthesis) with table summarising; voice input (webkitSpeechRecognition) in hi-IN / en-IN
   - Keyboard helpers: skip link, Escape closes dialogs, roving focus on chips, focus ring
   - Settings persist per browser (localStorage). ?kiosk=1 turns read-aloud on by default (PwD lab PCs). */
window.A11y = (() => {
  const KEY = "lib_a11y";
  const defaults = { size: 0, contrast: "none", font: "default", motion: "normal", speak: false, gender: "female", voiceEn: "", voiceHi: "" };
  let s = Object.assign({}, defaults);
  try { Object.assign(s, JSON.parse(localStorage.getItem(KEY) || "{}")); } catch (e) {}
  if (new URLSearchParams(location.search).get("kiosk") === "1") s.speak = true;
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(s)); } catch (e) {} };
  const lang = () => (localStorage.getItem("lib_lang") || document.documentElement.lang || "en").startsWith("hi") ? "hi" : "en";
  const T = {
    en: { tools: "Accessibility options", size: "Text size", smaller: "Smaller text", normal: "Normal text", larger: "Larger text", largest: "Largest text",
          contrast: "Contrast", cNone: "Normal colours", cDark: "High contrast (white on black)", cYellow: "High contrast (yellow on black)",
          font: "Easy-read font", motion: "Reduce motion", speak: "Read answers aloud", speakOn: "Read-aloud is on", speakOff: "Read-aloud is off",
          reset: "Reset", skip: "Skip to main content", listen: "Speak your question", listening: "Listening… speak now", noMic: "Voice input is not supported in this browser. Please use Chrome or Edge.",
          readThis: "Read this answer aloud", stop: "Stop reading", voice: "Voice", female: "Female", male: "Male", voiceEn: "English voice", voiceHi: "Hindi voice", auto: "Automatic (best Indian voice)", preview: "▶ Preview", previewText: "Namaste! I am the Central Library assistant. This is how I sound.", voiceTip: "Natural Indian voices (Neerja, Prabhat, Swara, Madhur) are available in Microsoft Edge.", handsfree: "Hands-free (say \"hello library\")", hfOn: "Hands-free is on. Say hello library to ask a question.", hfOff: "Hands-free is off", standby: "Standby — say \"hello library\"", wake: "Yes, I am listening.", hfStop: "Stop listening", rows: "rows", of: "of", table: "Table with", columns: "columns", and: "and", book: "Book", title: "Title",
          insecure: "Voice input needs a secure (https) connection or 'localhost'. Please open this page using the https address, or on the server PC use http://localhost:8000. You can still type your question.",
          micDenied: "Microphone access was blocked. Click the lock/camera icon in the address bar, allow the microphone for this site, and try again.",
          micNone: "No microphone was found on this computer. Please connect a microphone or type your question.",
          micNet: "The browser's speech service could not be reached (internet needed for speech recognition). Please type your question.", },
    hi: { tools: "सुगम्यता विकल्प", size: "अक्षर आकार", smaller: "छोटे अक्षर", normal: "सामान्य अक्षर", larger: "बड़े अक्षर", largest: "सबसे बड़े अक्षर",
          contrast: "कंट्रास्ट", cNone: "सामान्य रंग", cDark: "उच्च कंट्रास्ट (काले पर सफ़ेद)", cYellow: "उच्च कंट्रास्ट (काले पर पीला)",
          font: "सरल पठन फ़ॉन्ट", motion: "गति कम करें", speak: "उत्तर पढ़कर सुनाएँ", speakOn: "पढ़कर सुनाना चालू है", speakOff: "पढ़कर सुनाना बंद है",
          reset: "रीसेट", skip: "मुख्य सामग्री पर जाएँ", listen: "अपना प्रश्न बोलें", listening: "सुन रहा हूँ… अब बोलें", noMic: "इस ब्राउज़र में आवाज़ से इनपुट उपलब्ध नहीं है। कृपया Chrome या Edge का उपयोग करें।",
          readThis: "यह उत्तर पढ़कर सुनाएँ", stop: "पढ़ना रोकें", voice: "आवाज़", female: "महिला", male: "पुरुष", voiceEn: "अंग्रेज़ी आवाज़", voiceHi: "हिंदी आवाज़", auto: "स्वचालित (सर्वोत्तम भारतीय आवाज़)", preview: "▶ सुनें", previewText: "नमस्ते! मैं केंद्रीय पुस्तकालय का सहायक हूँ। मेरी आवाज़ ऐसी है।", voiceTip: "प्राकृतिक भारतीय आवाज़ें (नीरजा, प्रभात, स्वरा, मधुर) Microsoft Edge में उपलब्ध हैं।", handsfree: "हैंड्स-फ़्री (कहिए \"नमस्ते\")", hfOn: "हैंड्स-फ़्री चालू है। प्रश्न पूछने के लिए कहिए नमस्ते।", hfOff: "हैंड्स-फ़्री बंद है", standby: "प्रतीक्षा में — कहिए \"नमस्ते\"", wake: "जी, सुन रहा हूँ।", hfStop: "सुनना बंद करें", rows: "पंक्तियाँ", of: "में से", table: "तालिका,", columns: "कॉलम", and: "और", book: "पुस्तक", title: "शीर्षक",
          insecure: "आवाज़ से इनपुट के लिए सुरक्षित (https) कनेक्शन या 'localhost' ज़रूरी है। कृपया यह पेज https पते से खोलें, या सर्वर PC पर http://localhost:8000 उपयोग करें। आप प्रश्न टाइप कर सकते हैं।",
          micDenied: "माइक्रोफ़ोन की अनुमति नहीं मिली। पता बार में लॉक/कैमरा आइकन पर क्लिक कर इस साइट के लिए माइक्रोफ़ोन की अनुमति दें और फिर प्रयास करें।",
          micNone: "इस कंप्यूटर पर माइक्रोफ़ोन नहीं मिला। कृपया माइक्रोफ़ोन जोड़ें या प्रश्न टाइप करें।",
          micNet: "ब्राउज़र की वाक् सेवा उपलब्ध नहीं है (वाक् पहचान के लिए इंटरनेट चाहिए)। कृपया प्रश्न टाइप करें।", },
  };
  const t = (k) => T[lang()][k] || T.en[k];

  // ---------- apply settings to <html> ----------
  function apply() {
    const h = document.documentElement;
    h.setAttribute("data-size", String(s.size));
    h.setAttribute("data-contrast", s.contrast);
    h.setAttribute("data-font", s.font);
    h.setAttribute("data-motion", s.motion);
    h.setAttribute("data-speak", s.speak ? "on" : "off");
    const sp = document.getElementById("a11y-speak"); if (sp) { sp.setAttribute("aria-pressed", String(s.speak)); sp.title = s.speak ? t("speakOn") : t("speakOff"); }
    const sz = document.getElementById("a11y-size"); if (sz) sz.value = String(s.size);
    const ct = document.getElementById("a11y-contrast"); if (ct) ct.value = s.contrast;
    const ft = document.getElementById("a11y-font"); if (ft) ft.checked = s.font === "dyslexic";
    const mo = document.getElementById("a11y-motion"); if (mo) mo.checked = s.motion === "reduce";
  }

  // ---------- speech synthesis ----------
  let voices = [];
  const loadVoices = () => { voices = window.speechSynthesis ? speechSynthesis.getVoices() : []; };
  if (window.speechSynthesis) { loadVoices(); speechSynthesis.onvoiceschanged = loadVoices; }
  // Known Windows / Edge / Chrome / Android voices for India, by gender. Anything unknown is guessed from the name.
  const FEMALE = /neerja|heera|kalpana|swara|aarti|ananya|priya|veena|lekha|female|woman|zira|susan|hazel|samantha|karen|moira|tessa|fiona|google हिन्दी|google uk english female|google us english/i;
  const MALE = /prabhat|ravi|hemant|madhur|arjun|rehaan|kunal|male|man\b|david|mark|george|james|daniel|alex|rishi|google uk english male/i;
  const NATURAL = /natural|online|neural|premium|enhanced|google/i;
  const gender = (v) => (FEMALE.test(v.name) ? "female" : MALE.test(v.name) ? "male" : "");
  function voicesFor(code) {
    const want = code === "hi" ? ["hi-in", "hi"] : ["en-in", "en-gb", "en-us", "en"];
    const out = [];
    for (const w of want) for (const v of voices) if (v.lang && v.lang.toLowerCase().replace("_", "-").startsWith(w) && !out.includes(v)) out.push(v);
    return out;
  }
  function pickVoice(code) {
    const chosen = code === "hi" ? s.voiceHi : s.voiceEn;
    if (chosen) { const v = voices.find((x) => x.name === chosen); if (v) return v; }
    const list = voicesFor(code);
    if (!list.length) return null;
    const score = (v) => (gender(v) === s.gender ? 4 : gender(v) === "" ? 1 : 0) + (NATURAL.test(v.name) ? 2 : 0) + ((v.lang || "").toLowerCase().replace("_", "-") === (code === "hi" ? "hi-in" : "en-in") ? 1 : 0);
    return list.slice().sort((a, b) => score(b) - score(a))[0];
  }
  function speak(text, code) {
    if (!window.speechSynthesis || !text) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    code = code || (/[ऀ-ॿ]/.test(text) ? "hi" : lang());
    u.lang = code === "hi" ? "hi-IN" : "en-IN"; const v = pickVoice(code); if (v) { try { u.voice = v; } catch (e) { /* ignore */ } }
    u.rate = 0.95; speechSynthesis.speak(u);
    document.dispatchEvent(new CustomEvent("a11y:speaking", { detail: true }));
    u.onend = u.onerror = () => { killBarge(); document.dispatchEvent(new CustomEvent("a11y:speaking", { detail: false })); };
    if (!noBarge) { hfPause(); setTimeout(startBarge, 120); }   // one recogniser at a time: release the hands-free standby mic, then open the "stop" listener
  }
  // Voice interruption: while the assistant is reading aloud, keep a recogniser open and stop on "stop" / "बस" / "रुको".
  // The assistant never says these words itself, so its own voice cannot trigger it.
  const STOPWORDS = /(?:^|\s)(stop|quiet|silence|enough|स्टॉप|स्टाप|स्टोप|रुको|रुकिए|रुकें|रुक|बस|चुप)(?=\s|$|[।.!,?])/i;
  let barge = null, noBarge = false, bargeWanted = false, bargeRestarts = 0;
  function killBarge() { bargeWanted = false; try { barge && barge.abort(); } catch (e) { /* ignore */ } barge = null; }
  function startBarge() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    const secure = window.isSecureContext || ["localhost", "127.0.0.1"].includes(location.hostname);
    if (!SR || !secure || barge || (micBtn && micBtn.isListening && micBtn.isListening()) || window.Talk && Talk.isRunning && Talk.isRunning()) return;
    if (hfRec) { hfPause(); setTimeout(startBarge, 150); return; }
    if (!bargeWanted) bargeRestarts = 0;
    bargeWanted = true;
    try {
      barge = new SR(); barge.lang = lang() === "hi" ? "hi-IN" : "en-IN"; barge.continuous = true; barge.interimResults = true;
      barge.onresult = (e) => { for (let i = e.resultIndex; i < e.results.length; i++) { const tx = (e.results[i][0].transcript || "").trim(); if (STOPWORDS.test(tx) && tx.split(/\s+/).length <= 6) { stop(); live(lang() === "hi" ? "ठीक है, रुक गया।" : "Okay, stopped."); return; } } };
      barge.onerror = (e) => { barge = null; if (e.error === "not-allowed" || e.error === "service-not-allowed") { noBarge = true; bargeWanted = false; } };
      barge.onend = () => { barge = null; if (bargeWanted && speechSynthesis.speaking && bargeRestarts++ < 30) setTimeout(startBarge, 250); };
      barge.start();
    } catch (e) { barge = null; if (bargeWanted && speechSynthesis.speaking && bargeRestarts++ < 30) setTimeout(startBarge, 300); }
  }
  const stop = () => { killBarge(); window.speechSynthesis && speechSynthesis.cancel(); document.dispatchEvent(new CustomEvent("a11y:speaking", { detail: false })); };

  // ---------- visible stop control: floating bar while reading, Esc key, read-button toggle ----------
  let current = null, bar = null;
  function stopBar(on) {
    if (!bar) {
      bar = document.createElement("div"); bar.className = "a11y-stopbar"; bar.hidden = true; bar.setAttribute("role", "status");
      const sb = document.createElement("button"); sb.type = "button"; sb.className = "btn"; sb.textContent = "⏹ " + t("stop"); sb.onclick = stop;
      const tx = document.createElement("span"); tx.className = "a11y-stopbar-text";
      bar.appendChild(tx); bar.appendChild(sb); document.body.appendChild(bar);
      document.addEventListener("keydown", (e) => { if (e.key === "Escape" && window.speechSynthesis && (speechSynthesis.speaking || speechSynthesis.pending)) stop(); });
    }
    bar.querySelector(".a11y-stopbar-text").textContent = lang() === "hi" ? "🔊 पढ़कर सुना रहा हूँ… रोकने के लिए कहिए “रुको” या Esc दबाएँ" : "🔊 Reading aloud… say “stop” or press Esc";
    bar.querySelector("button").textContent = "⏹ " + t("stop");
    bar.hidden = !on;
    document.querySelectorAll(".a11y-read.on").forEach((x) => { x.classList.remove("on"); x.textContent = "🔊"; x.title = t("readThis"); x.setAttribute("aria-label", t("readThis")); });
    if (on && current) { current.classList.add("on"); current.textContent = "⏹"; current.title = t("stop"); current.setAttribute("aria-label", t("stop")); }
    if (!on) current = null;
  }
  document.addEventListener("a11y:speaking", (e) => stopBar(!!e.detail));

  /** Turn a rendered reply element into a spoken sentence stream (tables summarised, links/emojis dropped). */
  function textFor(el) {
    const clone = el.cloneNode(true);
    clone.querySelectorAll(".src, .exp, .a11y-read, details, .webres small").forEach((n) => n.remove());
    const parts = [];
    clone.querySelectorAll("table").forEach((tb) => {
      const heads = Array.from(tb.querySelectorAll("th")).map((x) => x.textContent.trim());
      const rows = Array.from(tb.querySelectorAll("tbody tr, tr")).filter((r) => r.querySelector("td"));
      const n = rows.length, lim = Math.min(n, 8);
      let out = `${t("table")} ${n} ${t("rows")}. `;
      rows.slice(0, lim).forEach((r, i) => {
        const cells = Array.from(r.querySelectorAll("td")).map((x) => x.textContent.trim());
        const pairs = cells.map((c, k) => (heads[k] && c ? `${heads[k]}: ${c}` : c)).filter(Boolean);
        out += `${i + 1} ${t("of")} ${n}: ${pairs.join(", ")}. `;
      });
      if (n > lim) out += lang() === "hi" ? `शेष ${n - lim} पंक्तियाँ स्क्रीन पर हैं। ` : `${n - lim} more rows are on screen. `;
      const p = document.createElement("p"); p.textContent = out; tb.replaceWith(p);
    });
    clone.querySelectorAll(".book").forEach((b) => {
      const title = b.querySelector(".t")?.textContent.trim(), author = b.querySelector(".a")?.textContent.trim(), pill = b.querySelector(".pill")?.textContent.replace(/[✔✖]/g, "").trim();
      const p = document.createElement("p"); p.textContent = `${t("book")}: ${title}${author ? ", " + author : ""}${pill ? ". " + pill : ""}.`; b.replaceWith(p);
    });
    parts.push(clone.textContent);
    return parts.join(" ").replace(/[📍🔢🏷➤⬇🙏⚠️✔✖•]/g, " ").replace(/https?:\/\/\S+/g, "").replace(/\s+/g, " ").trim();
  }

  /** Add a "read aloud" button to a reply and speak it if auto-read is on. */
  function announce(el) {
    if (!window.speechSynthesis) return;
    const b = document.createElement("button"); b.className = "a11y-read"; b.type = "button"; b.textContent = "🔊"; b.setAttribute("aria-label", t("readThis")); b.title = t("readThis");
    // toggle: click while this answer is being read -> stop; otherwise read it
    b.onclick = () => { if (b.classList.contains("on")) stop(); else { current = b; speak(textFor(el)); } };
    el.appendChild(b);
    if (s.speak) setTimeout(() => { current = b; speak(textFor(el)); }, 150);
  }

  // ---------- speech recognition ----------
  function micButton(onText) {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    const b = document.createElement("button"); b.type = "button"; b.className = "btn a11y-mic"; b.textContent = "🎤"; b.setAttribute("aria-label", t("listen")); b.title = t("listen");
    const secure = window.isSecureContext || ["localhost", "127.0.0.1"].includes(location.hostname);
    if (!SR) { b.onclick = () => { live(t("noMic")); alert(t("noMic")); }; return b; }
    if (!secure) { b.classList.add("off"); b.title = t("insecure"); b.onclick = () => { live(t("insecure")); alert(t("insecure")); }; return b; }
    let rec = null;
    micBtn = b; b.isListening = () => !!rec;
    b.onclick = () => {
      if (rec) { rec.stop(); return; }
      stop();   // mic button: silence the read-aloud (and its stop-word listener) before listening
      hfPause();   // and the hands-free wake listener
      rec = new SR(); rec.lang = lang() === "hi" ? "hi-IN" : "en-IN"; rec.interimResults = true; rec.maxAlternatives = 1;
      b.classList.add("on"); b.setAttribute("aria-label", t("listening")); live(t("listening"));
      let final = "";
      rec.onresult = (e) => { let s2 = ""; for (const r of e.results) s2 += r[0].transcript; onText(s2, false); if (e.results[e.results.length - 1].isFinal) final = s2; };
      rec.onend = () => { b.classList.remove("on"); b.setAttribute("aria-label", t("listen")); rec = null; if (final.trim()) onText(final.trim(), true); };
      rec.onerror = (e) => {
        b.classList.remove("on"); rec = null;
        const msg = e.error === "not-allowed" || e.error === "service-not-allowed" ? t("micDenied") : e.error === "audio-capture" ? t("micNone") : e.error === "network" ? t("micNet") : (t("noMic") + " (" + e.error + ")");
        live(msg); if (e.error !== "no-speech" && e.error !== "aborted") alert(msg);
      };
      rec.start();
    };
    return b;
  }

  // ---------- polite live region for status messages ----------
  let liveEl = null;
  function live(msg) {
    if (!liveEl) { liveEl = document.createElement("div"); liveEl.id = "a11y-live"; liveEl.className = "sr-only"; liveEl.setAttribute("aria-live", "polite"); liveEl.setAttribute("role", "status"); document.body.appendChild(liveEl); }
    liveEl.textContent = ""; setTimeout(() => (liveEl.textContent = msg), 50);
  }

  // ---------- hands-free wake word on the chat page ----------
  // Keeps a quiet listener open whenever nothing else is using the mic or speaker; "hello library" / "नमस्ते" opens the mic for a question.
  const WAKE = /\b(hello|hi|hey|namaste|namaskar|library|assistant|excuse\s+me)\b|नमस्ते|नमस्कार|सुनो|सुनिए|सहायक|पुस्तकालय|लाइब्रेरी|हेलो|हैलो/i;
  let micBtn = null, hfRec = null, hfTimer = null, hfPill = null, hfBackoff = 0;
  const hfOn = () => localStorage.getItem("lib_talk_handsfree") === "1";
  const hfBusy = () => (window.speechSynthesis && (speechSynthesis.speaking || speechSynthesis.pending)) || barge || (micBtn && micBtn.isListening && micBtn.isListening()) || (window.Talk && Talk.isRunning && Talk.isRunning()) || document.hidden;
  function hfPause() { try { hfRec && hfRec.abort(); } catch (e) { /* ignore */ } hfRec = null; }
  function hfPillShow(on) {
    if (!hfPill) { hfPill = document.createElement("div"); hfPill.className = "a11y-standby"; hfPill.hidden = true; const sp = document.createElement("span"); const bt = document.createElement("button"); bt.type = "button"; bt.className = "a11y-link"; bt.onclick = () => setHandsfree(false); hfPill.appendChild(sp); hfPill.appendChild(bt); document.body.appendChild(hfPill); }
    hfPill.querySelector("span").textContent = "👂 " + t("standby") + (hfErr ? "  ⚠ " + hfErr : ""); hfPill.querySelector("button").textContent = t("hfStop"); hfPill.hidden = !on;
  }
  let hfErr = "";
  const HF_ERR = { network: { en: "no internet — speech recognition needs it", hi: "इंटरनेट नहीं — वाक् पहचान के लिए ज़रूरी" }, "not-allowed": { en: "microphone blocked for this site", hi: "इस साइट के लिए माइक्रोफ़ोन अवरुद्ध" },
    "service-not-allowed": { en: "speech service blocked", hi: "वाक् सेवा अवरुद्ध" }, "audio-capture": { en: "no microphone found", hi: "माइक्रोफ़ोन नहीं मिला" } };
  function hfSetErr(code) { const m = HF_ERR[code]; hfErr = m ? m[lang() === "hi" ? "hi" : "en"] : (code && code !== "no-speech" && code !== "aborted" ? code : ""); }
  function hfLoop() {
    clearTimeout(hfTimer); hfTimer = null;
    if (!hfOn() || window.Talk) { hfPillShow(false); return; }     // the My Library page has its own talk-mode standby
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    const secure = window.isSecureContext || ["localhost", "127.0.0.1"].includes(location.hostname);
    if (!SR || !secure || !micBtn) { hfPillShow(false); return; }
    hfPillShow(true);
    if (hfBusy() || hfRec) { hfTimer = setTimeout(hfLoop, 700); return; }
    try {
      hfRec = new SR(); hfRec.lang = lang() === "hi" ? "hi-IN" : "en-IN"; hfRec.interimResults = false; hfRec.maxAlternatives = 3;
      let heard = "";
      hfRec.onresult = (e) => { hfErr = ""; hfBackoff = 0; for (const r of e.results) for (const a of r) if (WAKE.test(a.transcript || "")) heard = a.transcript; };
      hfRec.onerror = (e) => { hfRec = null; hfSetErr(e.error); if (e.error === "not-allowed" || e.error === "service-not-allowed") { setHandsfree(false); live(t("micDenied")); } else if (e.error === "network" || e.error === "audio-capture") { hfPillShow(true); hfBackoff = Math.min((hfBackoff || 1000) * 2, 30000); } };
      hfRec.onend = () => {
        hfRec = null;
        if (!hfOn()) return;
        if (heard) {
          // wake: short confirmation, then open the mic (the normal mic button flow sends the question)
          noBarge = true; speak(t("wake")); noBarge = false;
          const go = () => { if (speechSynthesis.speaking) return setTimeout(go, 150); if (micBtn && !micBtn.isListening()) micBtn.click(); hfTimer = setTimeout(hfLoop, 1500); };
          setTimeout(go, 400);
        } else hfTimer = setTimeout(hfLoop, hfBackoff || 300);   // after a network / no-mic error, retry slower (up to 30 s) instead of hammering
      };
      hfRec.start();
      setTimeout(() => { try { hfRec && hfRec.stop(); } catch (e) { /* ignore */ } }, 8000);
    } catch (e) { hfRec = null; hfTimer = setTimeout(hfLoop, 2000); }
  }
  function setHandsfree(on) {
    localStorage.setItem("lib_talk_handsfree", on ? "1" : "0");
    const b = document.getElementById("a11y-hf"); if (b) b.setAttribute("aria-pressed", String(on));
    if (on) { if (!s.speak) { s.speak = true; save(); apply(); } live(t("hfOn")); noBarge = true; speak(t("hfOn")); noBarge = false; hfLoop(); }   // hands-free implies answers are read aloud else { hfPause(); hfPillShow(false); live(t("hfOff")); }
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && hfOn() && !hfRec && !hfTimer) hfLoop(); });

  // ---------- toolbar ----------
  function toolbar(container) {
    const d = document.createElement("div"); d.className = "a11y-bar"; d.setAttribute("role", "group"); d.setAttribute("aria-label", t("tools"));
    d.innerHTML = `
      <button type="button" class="a11y-toggle" id="a11y-open" aria-expanded="false" aria-controls="a11y-panel" title="${t("tools")}">♿ <span>${lang() === "hi" ? "सुगम्यता" : "Accessibility"}</span></button>
      <div id="a11y-panel" class="a11y-panel" hidden>
        <label>${t("size")}
          <select id="a11y-size"><option value="-1">${t("smaller")}</option><option value="0">${t("normal")}</option><option value="1">${t("larger")}</option><option value="2">${t("largest")}</option></select></label>
        <label>${t("contrast")}
          <select id="a11y-contrast"><option value="none">${t("cNone")}</option><option value="dark">${t("cDark")}</option><option value="yellow">${t("cYellow")}</option></select></label>
        <label class="a11y-chk"><input type="checkbox" id="a11y-font"> ${t("font")}</label>
        <label class="a11y-chk"><input type="checkbox" id="a11y-motion"> ${t("motion")}</label>
        <button type="button" id="a11y-speak" class="a11y-chkbtn" aria-pressed="false">🔊 ${t("speak")}</button>
        <fieldset class="a11y-voice"><legend>🗣 ${t("voice")}</legend>
          <label class="a11y-chk"><input type="radio" name="a11y-gender" value="female"> ${t("female")}</label>
          <label class="a11y-chk"><input type="radio" name="a11y-gender" value="male"> ${t("male")}</label>
          <label>${t("voiceEn")} <select id="a11y-voice-en"><option value="">${t("auto")}</option></select></label>
          <label>${t("voiceHi")} <select id="a11y-voice-hi"><option value="">${t("auto")}</option></select></label>
          <button type="button" id="a11y-preview" class="a11y-chkbtn">${t("preview")}</button>
          <small class="a11y-tip">${t("voiceTip")}</small>
        </fieldset>
        <button type="button" id="a11y-hf" class="a11y-chkbtn" aria-pressed="${hfOn()}">👂 ${t("handsfree")}</button>
        <button type="button" id="a11y-reset" class="a11y-link">${t("reset")}</button>
      </div>`;
    container.appendChild(d);
    const panel = d.querySelector("#a11y-panel"), open = d.querySelector("#a11y-open");
    open.onclick = () => { const on = panel.hidden; panel.hidden = !on; open.setAttribute("aria-expanded", String(on)); if (on) panel.querySelector("select").focus(); };
    d.querySelector("#a11y-size").onchange = (e) => { s.size = +e.target.value; save(); apply(); };
    const fillVoices = () => {
      for (const [code, id] of [["en", "#a11y-voice-en"], ["hi", "#a11y-voice-hi"]]) {
        const sel = d.querySelector(id); const cur = code === "hi" ? s.voiceHi : s.voiceEn;
        sel.innerHTML = `<option value="">${t("auto")}</option>` + voicesFor(code).map((v) => `<option value="${v.name.replace(/"/g, "&quot;")}"${v.name === cur ? " selected" : ""}>${v.name.replace("Microsoft ", "").replace(" - English (India)", "").replace(" - Hindi (India)", "")}${gender(v) ? " (" + t(gender(v)) + ")" : ""}${NATURAL.test(v.name) ? " ★" : ""}</option>`).join("");
      }
      d.querySelectorAll("input[name=a11y-gender]").forEach((r) => { r.checked = r.value === s.gender; });
    };
    fillVoices(); if (window.speechSynthesis) speechSynthesis.addEventListener("voiceschanged", () => { loadVoices(); fillVoices(); });
    d.querySelectorAll("input[name=a11y-gender]").forEach((r) => { r.onchange = () => { s.gender = r.value; s.voiceEn = ""; s.voiceHi = ""; save(); fillVoices(); noBarge = true; speak(t("previewText")); noBarge = false; }; });
    d.querySelector("#a11y-voice-en").onchange = (e) => { s.voiceEn = e.target.value; save(); noBarge = true; speak(t("previewText"), "en"); noBarge = false; };
    d.querySelector("#a11y-voice-hi").onchange = (e) => { s.voiceHi = e.target.value; save(); noBarge = true; speak(t("previewText"), "hi"); noBarge = false; };
    d.querySelector("#a11y-preview").onclick = () => { noBarge = true; speak(t("previewText")); noBarge = false; };
    d.querySelector("#a11y-contrast").onchange = (e) => { s.contrast = e.target.value; save(); apply(); };
    d.querySelector("#a11y-font").onchange = (e) => { s.font = e.target.checked ? "dyslexic" : "default"; save(); apply(); };
    d.querySelector("#a11y-motion").onchange = (e) => { s.motion = e.target.checked ? "reduce" : "normal"; save(); apply(); };
    d.querySelector("#a11y-speak").onclick = () => { s.speak = !s.speak; save(); apply(); live(s.speak ? t("speakOn") : t("speakOff")); if (!s.speak) stop(); else speak(t("speakOn")); };
    d.querySelector("#a11y-hf").onclick = () => { setHandsfree(!hfOn()); setTimeout(() => close(false), 150); };
    d.querySelector("#a11y-reset").onclick = () => { s = Object.assign({}, defaults); save(); apply(); stop(); setHandsfree(false); };
    if (new URLSearchParams(location.search).get("handsfree") === "1" && !hfOn()) setTimeout(() => setHandsfree(true), 800);
    else if (hfOn()) setTimeout(hfLoop, 1500);
    const close = (refocus) => { if (!panel.hidden) { panel.hidden = true; open.setAttribute("aria-expanded", "false"); if (refocus) open.focus(); } };
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(true); });
    document.addEventListener("click", (e) => { if (!d.contains(e.target)) close(false); });
    panel.querySelectorAll("select, input, #a11y-speak").forEach((el) => el.addEventListener("change", () => setTimeout(() => close(false), 150)));
    d.querySelector("#a11y-speak").addEventListener("click", () => setTimeout(() => close(false), 150));
    apply();
  }

  // ---------- generic keyboard helpers ----------
  function skipLink(targetId) {
    const a = document.createElement("a"); a.href = "#" + targetId; a.className = "skip"; a.textContent = t("skip");
    a.onclick = (e) => { e.preventDefault(); const el = document.getElementById(targetId); if (el) { el.setAttribute("tabindex", "-1"); el.focus(); } };
    document.body.insertBefore(a, document.body.firstChild);
  }
  /** Arrow keys move between chips; Home/End jump. */
  function roving(container) {
    container.addEventListener("keydown", (e) => {
      const items = Array.from(container.querySelectorAll("button")); if (!items.length) return;
      const i = items.indexOf(document.activeElement); if (i < 0) return;
      let j = null;
      if (e.key === "ArrowRight" || e.key === "ArrowDown") j = (i + 1) % items.length;
      if (e.key === "ArrowLeft" || e.key === "ArrowUp") j = (i - 1 + items.length) % items.length;
      if (e.key === "Home") j = 0; if (e.key === "End") j = items.length - 1;
      if (j !== null) { e.preventDefault(); items[j].focus(); }
    });
  }
  /** Escape closes a [hidden]-toggled modal and returns focus. */
  function modalKeys(modal, closeFn) {
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !modal.hidden) closeFn(); });
    modal.addEventListener("keydown", (e) => {           // keep Tab inside the dialog
      if (e.key !== "Tab") return;
      const f = Array.from(modal.querySelectorAll("button, input, select, a[href], [tabindex]:not([tabindex='-1'])")).filter((x) => !x.disabled && x.offsetParent !== null);
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    });
  }

  apply();
  return { toolbar, speak, stop, announce, textFor, micButton, live, skipLink, roving, modalKeys, settings: () => s, t, pickVoice };
})();
