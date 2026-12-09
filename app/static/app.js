// Maag front end, talk screen: hold- or tap-to-talk, read-back, yes/no, number pad, owner table.
// Sign-in and shed settings are in account.js.
// Plain JS, no build step. All understanding happens on the server (/api/*).
"use strict";

const $ = (id) => document.getElementById(id);

// Everything the page itself shows or says, in Marathi and Hindi. Shown in
// the बोली language; spoken in the voice's language (see said()), so a
// Hindi voice never reads a Marathi sentence.
const STRINGS = {
  mr: {
    hold: "दाबा आणि बोला",
    holdAnswer: "दाबा आणि उत्तर सांगा",
    holdYesNo: "हो / नाही बोला, किंवा बटण दाबा",
    holdOwner: "दाबा आणि प्रश्न विचारा",
    listening: "ऐकतोय…",
    listenHold: "बोला… झाल्यावर बटण सोडा",
    listenTap: "बोला… थांबल्यावर आपोआप पाठवेल",
    heardNothing: "काहीच ऐकू आले नाही. पुन्हा बोला.",
    notUnderstood: "समजले नाही.",
    offline: "सर्व्हरशी संपर्क झाला नाही. पुन्हा प्रयत्न करा.",
    "audio-capture": "मायक्रोफोन सापडला नाही. मायक्रोफोन जोडा, किंवा खाली लिहा.",
    "network": "आवाज ओळखण्यासाठी इंटरनेट लागते. इंटरनेट तपासा, किंवा खाली लिहा.",
    "language-not-supported": "या ब्राउझरमध्ये ही भाषा ओळखता येत नाही. हिंदी निवडा, किंवा खाली लिहा.",
    padLoom: "माग नंबर · Loom",
    padMetres: "मीटर · Metres",
    tileLoom: "माग", tileMetres: "मीटर", tileReason: "कारण", tileStatus: "स्थिती", running: "चालू",
    owner: "मालक",
    yes: "हो", no: "नाही", cancel: "रद्द करा · Cancel",
    summaryTitle: "या आठवड्याचा हिशोब", colWeaver: "विणकर", colMetres: "मीटर", colRupees: "रुपये",
    total: "एकूण", rate: "दर ₹{rate} प्रति मीटर",
    placeholder: "उदा. सात नंबरवर आज 42 मीटर",
    placeholderOwner: "उदा. गणेशचे या आठवड्याचे किती पैसे?",
    sample: "माग सात, बेचाळीस मीटर. बरोबर?",
    reasons: { warp_break: "ताणा तुटला", weft_break: "बाणा तुटला", beam_change: "बीम बदल",
               power_cut: "लाईट गेली", mechanical: "मशीन बिघाड", yarn_shortage: "धागा संपला",
               other: "बंद" },
    examples: ["आजचा हिशोब?", "गणेशचे या आठवड्याचे किती पैसे?",
               "आज सगळ्यात कमी कोणत्या मागावर?", "आज किती वेळ बंद होते?"],
  },
  hi: {
    hold: "दबाइए और बोलिए",
    holdAnswer: "दबाइए और जवाब बोलिए",
    holdYesNo: "हां / नहीं बोलिए, या बटन दबाइए",
    holdOwner: "दबाइए और सवाल पूछिए",
    listening: "सुन रहा हूँ…",
    listenHold: "बोलिए… फिर बटन छोड़िए",
    listenTap: "बोलिए… रुकने पर अपने आप भेजेगा",
    heardNothing: "कुछ सुनाई नहीं दिया. फिर से बोलिए.",
    notUnderstood: "समझ नहीं आया.",
    offline: "सर्वर से संपर्क नहीं हुआ. फिर से कोशिश कीजिए.",
    "audio-capture": "माइक्रोफ़ोन नहीं मिला. माइक जोड़िए, या नीचे लिखिए.",
    "network": "आवाज़ पहचानने के लिए इंटरनेट चाहिए. इंटरनेट देखिए, या नीचे लिखिए.",
    "language-not-supported": "इस ब्राउज़र में यह भाषा नहीं पहचानी जाती. मराठी चुनिए, या नीचे लिखिए.",
    padLoom: "मशीन नंबर · Loom",
    padMetres: "मीटर · Metres",
    tileLoom: "मशीन", tileMetres: "मीटर", tileReason: "कारण", tileStatus: "स्थिति", running: "चालू",
    owner: "मालिक",
    yes: "हां", no: "नहीं", cancel: "रद्द करें · Cancel",
    summaryTitle: "इस हफ़्ते का हिसाब", colWeaver: "बुनकर", colMetres: "मीटर", colRupees: "रुपये",
    total: "कुल", rate: "रेट ₹{rate} प्रति मीटर",
    placeholder: "जैसे: सात नंबर पर 42 मीटर",
    placeholderOwner: "जैसे: गणेश के इस हफ़्ते कितने पैसे?",
    sample: "मशीन सात, बयालीस मीटर. सही है?",
    reasons: { warp_break: "ताना टूटा", weft_break: "बाना टूटा", beam_change: "बीम बदलना",
               power_cut: "बिजली गई", mechanical: "मशीन खराब", yarn_shortage: "धागा खत्म",
               other: "बंद" },
    examples: ["आज का हिसाब?", "गणेश के इस हफ़्ते कितने पैसे?", "आज सबसे कम किस मशीन पर?",
               "आज मशीनें कितनी देर बंद रहीं?"],
  },
};
// Recogniser errors that are not "you said nothing" (keys into STRINGS).
const SR_ERRORS = ["audio-capture", "network", "language-not-supported"];

const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const params = new URLSearchParams(location.search);

const state = {
  me: null,            // /api/me: {role, user, shed}; the server decides who this is
  lang: store("lang") || "mr-IN",
  entry: null,         // last /api/parse or /api/confirm reply for a pending entry
  fails: 0,            // consecutive failed tries
  padOn: false,        // number pad shown (after 2 failed tries)
  pad: { value: "", loom: null },
  textOn: !SR || params.has("text"),
  digits: store("digits") === "deva" ? "deva" : "latin",  // number script on screen
  lastCard: null,      // last showCard() arguments, to redraw when the script changes
  live: { text: "", listening: false },
  summary: null,       // last /api/owner/summary reply
  lastSpoken: "",
  busy: false,
};

// --- small helpers -----------------------------------------------------

const DEVANAGARI_DIGITS = "०१२३४५६७८९";

// Show numbers in the chosen script: 42 or ४२. Only the screen changes;
// what is sent to the server and what is spoken stay the same.
function num(value) {
  const s = value === null || value === undefined ? "" : String(value);
  return state.digits === "deva" ? s.replace(/[0-9]/g, (d) => DEVANAGARI_DIGITS[d]) : s;
}

function store(key, value) {
  try {
    if (value === undefined) return localStorage.getItem("maag." + key);
    localStorage.setItem("maag." + key, value);
  } catch (_) { return null; }
}

async function api(path, body) {
  const opts = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  const res = await fetch(path, opts);
  if (!res.ok) {
    const err = new Error(`${path}: ${res.status}`);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

// The signed-in person (from /api/me), set by account.js.
function isOwner() { return !!state.me && state.me.role === "owner"; }

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

// --- text to speech ----------------------------------------------------

// Voice order: Marathi -> Hindi -> an Indian-English voice -> the browser's
// default. Something is always spoken if any voice exists. A Marathi or Hindi
// voice gets the sentence in its own language (the server sends `speech` in
// `speech_lang`); any other voice reads the screen language.

let voices = [];
let voicesLogged = false;
let userActivated = false;  // browsers block audio until the first tap or key press
let speakToken = 0;         // a newer speak() cancels an older one still waiting
const VOICE_WAIT_MS = 2000;
const MAX_CHUNK = 150;      // Chrome cuts off long utterances (~15 s) and can get stuck
const VOICE_TEST = "माग 7, 42 मीटर. बरोबर?";

function voiceLang(v) { return v.lang.replace("_", "-").toLowerCase(); }
function isIndic(v) { return /^(mr|hi)/.test(voiceLang(v)); }

// "mr" or "hi": what the screen shows (the बोली toggle).
function displayLang() { return state.lang.startsWith("hi") ? "hi" : "mr"; }
// "mr" or "hi": what the server should write the spoken sentence in.
function speechLang() {
  const voice = pickVoice();
  if (voice && voiceLang(voice).startsWith("hi")) return "hi";
  if (voice && voiceLang(voice).startsWith("mr")) return "mr";
  return displayLang();   // non-Indian voice: it reads what is on screen
}
function ui() { return STRINGS[displayLang()]; }   // page text to show
function said() { return STRINGS[speechLang()]; }  // page text to speak

// Marathi first, then Hindi; within each, natural/online voices first
// (Edge "Aarohi", "Manohar", "Swara"; Chrome "Google हिन्दी").
function indianVoices() {
  const score = (v) => {
    const lang = voiceLang(v);
    const base = lang.startsWith("mr") ? 200 : lang.startsWith("hi") ? 100 : 0;
    return base && base + (/natural|online|google/i.test(v.name) ? 10 : 0);
  };
  return voices.map((v) => [score(v), v]).filter(([s]) => s > 0)
    .sort((a, b) => b[0] - a[0]).map(([, v]) => v);
}

// The voice to use:
//   1. the one picked under आवाज for this बोली, if it is still there;
//   2. a voice in the बोली's language (so हिंदी gets a Hindi voice);
//   3. Marathi -> Hindi -> "India" / en-IN -> the browser default -> any voice.
function pickVoice() {
  if (!voices.length) return null;
  const want = displayLang();
  const chosen = store("voice." + want);
  const indic = indianVoices();
  return voices.find((v) => v.voiceURI === chosen)
    || indic.find((v) => voiceLang(v).startsWith(want))
    || indic[0]
    || voices.find((v) => /india/i.test(v.name) || voiceLang(v) === "en-in")
    || voices.find((v) => v.default)
    || voices[0];
}

function loadVoices() {
  voices = window.speechSynthesis ? speechSynthesis.getVoices() : [];
  if (voices.length && !voicesLogged) {
    voicesLogged = true;
    console.info(`Maag: ${voices.length} voices offered by this browser`);
    console.table(voices.map((v) => ({ name: v.name, lang: v.lang, default: v.default })));
    const v = pickVoice();
    console.info("Maag: picked voice:", v ? `${v.name} (${v.lang})` : "none");
  }
  renderVoices();
}
if (window.speechSynthesis) {
  speechSynthesis.addEventListener("voiceschanged", loadVoices);
}

// Voices load asynchronously: if the list is empty, wait for "voiceschanged"
// (at most VOICE_WAIT_MS) before concluding there are none. Called on every
// speak(), not only at page load.
function waitForVoices() {
  if (!window.speechSynthesis) return Promise.resolve([]);
  voices = speechSynthesis.getVoices();
  if (voices.length) return Promise.resolve(voices);
  return new Promise((resolve) => {
    const done = () => {
      speechSynthesis.removeEventListener("voiceschanged", done);
      clearTimeout(timer);
      loadVoices();
      resolve(voices);
    };
    const timer = setTimeout(done, VOICE_WAIT_MS);
    speechSynthesis.addEventListener("voiceschanged", done);
  });
}

function renderVoices() {
  const list = indianVoices();
  const current = pickVoice();
  $("voice").replaceChildren(...list.map((v) => el("option", {
    value: v.voiceURI, textContent: `${v.name} (${v.lang})`, selected: v === current,
  })));
  $("voice-seg").hidden = list.length === 0;
  renderVoiceNote();
}

// Small grey line at the bottom of the talk screen, only when there is no
// Marathi or Hindi voice. (It sits on the talk screen, never on the sign-in screens.)
function renderVoiceNote() {
  const note = $("voice-note");
  if (!window.speechSynthesis || indianVoices().length) { note.hidden = true; return; }
  const voice = pickVoice();
  let language = voice ? voice.lang : "";
  try { language = new Intl.DisplayNames(["en"], { type: "language" }).of(voice.lang); } catch (_) {}
  $("voice-note-text").textContent = voice
    ? `आवाज: ${voice.name} · Marathi voice not available, using ${language}`
    : "आवाज नाही · No voice on this device: answers are shown on screen only";
  $("voice-test").hidden = !voice;
  note.hidden = false;
}

// Split at sentence ends (then commas, then spaces) into pieces of at most
// MAX_CHUNK characters.
function speechChunks(text) {
  if (text.length <= MAX_CHUNK) return [text];
  const chunks = [];
  let current = "";
  const push = (piece) => {
    if ((current + " " + piece).trim().length <= MAX_CHUNK) {
      current = (current + " " + piece).trim();
      return;
    }
    if (current) chunks.push(current);
    current = "";
    if (piece.length <= MAX_CHUNK) { current = piece; return; }
    const words = piece.split(/\s+/);
    if (words.length === 1) { chunks.push(piece); return; }   // one huge word: send as is
    words.forEach(push);
  };
  text.split(/(?<=[.?!।])\s+/).forEach(push);
  if (current) chunks.push(current);
  return chunks;
}

// `text` is the server's `speech` (in the voice's language, numbers spelled
// out: बेचाळीस / बयालीस) or a said() string from this page.
async function speak(text) {
  state.lastSpoken = text;
  if (!window.speechSynthesis || !text) return;
  if (!userActivated) return;   // no audio before the first tap or key press
  const token = ++speakToken;
  speechSynthesis.cancel();     // a stuck or long earlier utterance must not block this one
  await waitForVoices();
  if (token !== speakToken) return;   // something newer was asked for meanwhile
  const voice = pickVoice();
  try {
    for (const chunk of speechChunks(text)) {
      const u = new SpeechSynthesisUtterance(chunk);
      if (voice) { u.voice = voice; u.lang = voice.lang; } else { u.lang = state.lang; }
      u.rate = 0.9;
      speechSynthesis.speak(u);
    }
  } catch (err) {
    console.warn("speech failed; the text is on screen", err);  // never block the flow
  }
}

// --- speech recognition: hold or tap to talk ---------------------------
// Hold: listens while pressed, sends on release.
// Tap (released within TAP_MS): keeps listening and sends after a pause in
// speech, or on a second tap. Before this, a click stopped listening before
// a single word was heard ("काहीच ऐकू आले नाही").

const TAP_MS = 400;        // shorter press than this = a tap
const PAUSE_MS = 1000;     // tap mode: silence after a finished phrase ends the turn
const QUIET_MS = 7000;     // tap mode: nothing heard at all -> stop
const TAP_MAX_MS = 15000;  // tap mode: never listen longer than this

let session = null;  // one object per turn, so late events from an old turn are ignored

function pressMic() {
  if (!session) return startListening();
  if (session.mode === "tap") finishListening();   // second tap: send now
}

function releaseMic() {
  if (!session || session.mode !== "hold") return;
  if (Date.now() - session.pressedAt < TAP_MS) {
    session.mode = "tap";                           // it was a click: keep listening
    session.timers.push(setTimeout(finishListening, TAP_MAX_MS));
    session.timers.push(setTimeout(() => { if (!session?.results) finishListening(); }, QUIET_MS));
    render();
  } else {
    finishListening();                              // end of a hold: send
  }
}

function startListening() {
  if (!SR || session || state.busy) return;
  if (window.speechSynthesis) speechSynthesis.cancel();
  const rec = new SR();
  rec.lang = state.lang;
  rec.interimResults = true;
  rec.continuous = true;      // keep listening until we decide the turn is over
  rec.maxAlternatives = 5;
  const me = { rec, mode: "hold", pressedAt: Date.now(), results: null, error: null,
               timers: [], pauseTimer: null, stopping: false };
  session = me;

  rec.onresult = (e) => {
    me.results = Array.from(e.results);
    showLive(me.results.map((r) => r[0].transcript).join(" "), true);
    if (me.mode === "tap") {
      clearTimeout(me.pauseTimer);
      if (me.results[me.results.length - 1].isFinal) {
        me.pauseTimer = setTimeout(finishListening, PAUSE_MS);
      }
    }
  };
  rec.onerror = (e) => { me.error = e.error; };
  rec.onend = () => {
    if (session !== me) return;
    me.timers.forEach(clearTimeout);
    clearTimeout(me.pauseTimer);
    session = null;
    setListening(false);
    render();
    if (me.error === "not-allowed" || me.error === "service-not-allowed") return micBlocked();
    if (SR_ERRORS.includes(me.error)) return systemError(me.error);
    const alts = alternatives(me.results);
    if (!alts.length) return fail(ui().heardNothing, said().heardNothing);
    submit(alts);
  };

  try { rec.start(); } catch (_) { session = null; return; }
  setListening(true);
  showLive(ui().listening, true);
  render();
}

function finishListening() {
  if (!session || session.stopping) return;
  session.stopping = true;
  session.rec.stop();
}

// Build up to 5 whole-utterance alternatives from the recogniser's segments.
function alternatives(results) {
  if (!results || !results.length) return [];
  const n = Math.max(...results.map((r) => r.length));
  const out = [];
  for (let i = 0; i < n; i++) {
    const text = results.map((r) => (r[i] || r[0]).transcript.trim()).join(" ").trim();
    if (text && !out.includes(text)) out.push(text);
  }
  return out;
}

function setListening(on) {
  $("mic").classList.toggle("is-listening", on);
  $("mic").setAttribute("aria-pressed", String(on));
}

function micBlocked() {
  $("mic-blocked").hidden = false;
  state.textOn = true;
  render();
}

// The device or network failed, not the speaker: explain, offer the text
// box, and do not count it as a failed try.
function systemError(key) {
  showLive("", false);
  showCard({ kind: "error", text: ui()[key] });
  speak(said()[key]);
  state.textOn = true;
  render();
}

// --- talking to the server ---------------------------------------------

// Every request says which language to show (`lang`) and which language the
// voice speaks (`speech_lang`); the server answers with both.
function langs() { return { lang: displayLang(), speech_lang: speechLang() }; }

async function submit(alts) {
  if (state.busy) return;
  state.busy = true;
  showLive(alts[0], false);
  try {
    if (isOwner()) {
      const res = await api("/api/ask", {
        transcript: alts[0], alternatives: alts.slice(1), ...langs(),
      });
      onAnswer(res);
      loadSummary();
    } else if (state.entry) {
      await confirmWith(alts);
    } else {
      const res = await api("/api/parse", {
        transcript: alts[0], alternatives: alts.slice(1),
        language: state.lang, ...langs(),
      });
      onParse(res);
    }
  } catch (err) {
    if (err.status === 401) { state.busy = false; return signedOut(); }  // session ended
    console.error(err);
    showCard({ kind: "error", text: ui().offline });
    speak(said().offline);
  } finally {
    state.busy = false;
  }
}

// An answer the server did not understand changes nothing, so it is safe to
// try each alternative in turn until one is understood.
async function confirmWith(alts) {
  let res;
  for (const answer of alts) {
    res = await api("/api/confirm", { entry_id: state.entry.entry_id, answer, ...langs() });
    if (res.understood) break;
  }
  onConfirm(res);
}

function onParse(res) {
  if (res.kind === "entry") return onEntry(res);
  if (res.kind === "answer") return onAnswer(res);
  fail(res.text, res.speech);
}

function onConfirm(res) {
  if (!res.understood) {
    return fail(`${ui().notUnderstood} ${res.text}`, `${said().notUnderstood} ${res.speech}`);
  }
  if (res.done) {
    state.entry = null;
    state.fails = 0;
    state.padOn = false;
    resetPad();
    const saved = res.entry.status === "confirmed";
    showCard({ kind: saved ? "done" : "cancel", text: res.text, entry: saved ? res.entry : null });
    speak(res.speech);
    render();
    return;
  }
  onEntry(res);
}

function onEntry(res) {
  state.entry = res;
  state.fails = 0;
  resetPad();
  showCard({ kind: res.ask_field ? "ask" : "confirm", text: res.text, entry: res.entry, askField: res.ask_field });
  speak(res.speech);
  render();
}

function onAnswer(res) {
  state.fails = 0;
  showCard({ kind: res.data && res.data.error ? "error" : "answer", text: res.text });
  speak(res.speech);
  render();
}

function fail(text, speech = text) {
  state.fails += 1;
  if (state.fails >= 2) state.padOn = true;
  // Keep showing the entry being confirmed; just say we did not get it.
  const entry = state.entry;
  showCard({
    kind: "error", text,
    entry: entry ? entry.entry : null,
    askField: entry ? entry.ask_field : null,
    yesno: entry && !entry.ask_field,
  });
  speak(speech);
  render();
}

// --- rendering ---------------------------------------------------------

function showLive(text, listening) {
  state.live = { text: text || "", listening: !!listening };
  $("live").textContent = num(state.live.text);
  $("live").classList.toggle("is-listening", state.live.listening);
}

function tile(label, value, { asked = false, wide = false } = {}) {
  return el("div", { className: `tile${asked ? " is-asked" : ""}${wide ? " tile-wide" : ""}` },
    el("span", { className: "tile-label", textContent: label }),
    el("span", { className: "tile-value", textContent: value === null || value === undefined ? "?" : num(value) }));
}

function showCard(args) {
  state.lastCard = args;
  const { kind, text, entry = null, askField = null, yesno } = args;
  const card = $("card");
  card.hidden = false;
  card.className = `result is-${kind}`;
  const tiles = $("tiles");
  tiles.replaceChildren();
  if (entry) {
    const s = ui();
    tiles.append(tile(s.tileLoom, entry.loom, { asked: askField === "loom" }));
    if (entry.type === "output") {
      tiles.append(tile(s.tileMetres, entry.metres, { asked: askField === "metres" }));
    } else if (entry.type === "start") {
      tiles.append(tile(s.tileStatus, s.running, { wide: true }));
    } else {
      tiles.append(tile(s.tileReason, s.reasons[entry.reason] || s.reasons.other, { wide: true }));
    }
  }
  $("card-text").textContent = num(text);
  const showYesNo = yesno ?? (kind === "confirm");
  $("yesno").hidden = !showYesNo;
  $("cancel").hidden = !(state.entry && state.entry.ask_field && kind !== "done");
}

function render() {
  const owner = isOwner();
  const entry = state.entry;
  $("mic-wrap").hidden = !SR;
  $("no-voice").hidden = !!SR;
  $("text-form").hidden = !state.textOn;
  const s = ui();
  $("text-input").placeholder = owner ? s.placeholderOwner : num(s.placeholder);
  $("text-toggle").hidden = !SR || state.textOn;
  $("examples").hidden = !owner;
  $("summary").hidden = !owner;
  $("mic-hint").textContent = session ? (session.mode === "tap" ? s.listenTap : s.listenHold)
    : owner ? s.holdOwner
    : !entry ? s.hold : entry.ask_field ? s.holdAnswer : s.holdYesNo;
  if (state.me) {
    $("who").textContent = owner ? `${s.owner} · ${state.me.user.display_name}`
      : state.me.user.display_name;
    $("shed-line").textContent = state.me.shed.name
      + (state.me.shed.is_demo ? " · डेमो · Demo" : "");
  }
  $("open-settings").hidden = !owner;
  $("open-dashboard").hidden = !owner;
  $("yes").replaceChildren(s.yes, " ", el("span", { className: "en", textContent: "Yes" }));
  $("no").replaceChildren(s.no, " ", el("span", { className: "en", textContent: "No" }));
  $("cancel").textContent = s.cancel;

  // Number pad: after two failed tries, whenever a number is what we need.
  const needNumber = !owner && (!entry || entry.ask_field);
  $("keypad").hidden = !(state.padOn && needNumber);
  if (!$("keypad").hidden) {
    const field = entry ? entry.ask_field : state.pad.loom === null ? "loom" : "metres";
    $("pad-label").textContent = field === "loom" ? s.padLoom : s.padMetres;
    $("pad-value").textContent = num(state.pad.value) || " ";
  }
  document.querySelectorAll(".lang-btn").forEach((b) =>
    b.setAttribute("aria-pressed", String(b.dataset.lang === state.lang)));
  document.querySelectorAll(".digit-btn").forEach((b) =>
    b.setAttribute("aria-pressed", String(b.dataset.digits === state.digits)));
}

// Redraw every number on screen in the newly chosen script.
function setDigits(script) {
  state.digits = script;
  store("digits", script);
  if (state.lastCard && !$("card").hidden) showCard(state.lastCard);
  showLive(state.live.text, state.live.listening);
  renderSummary();
  buildPad();
  render();
}

// --- number pad --------------------------------------------------------

function buildPad() {
  const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "del", "0", "ok"];
  $("pad-grid").replaceChildren(...keys.map((k) => el("button", {
    type: "button",
    className: `pad-key${k === "ok" ? " pad-ok" : ""}${k === "del" ? " pad-del" : ""}`,
    textContent: k === "del" ? "⌫" : k === "ok" ? "✓" : num(k),
    ariaLabel: k === "del" ? "खोडा (Delete)" : k === "ok" ? "ठीक (OK)" : k,
    onclick: () => padKey(k),
  })));
}

function resetPad() { state.pad = { value: "", loom: null }; }

function padKey(k) {
  const pad = state.pad;
  if (k === "del") pad.value = pad.value.slice(0, -1);
  else if (k === "ok") return padSubmit();
  else if (pad.value.length < 3) pad.value += k;
  render();
}

function padSubmit() {
  const pad = state.pad;
  if (!pad.value) return;
  const n = String(parseInt(pad.value, 10));
  if (state.entry) {           // answering "which loom?" / "how many metres?"
    pad.value = "";
    return submit([n]);
  }
  if (pad.loom === null) {     // new entry, step 1: loom
    pad.loom = n;
    pad.value = "";
    return render();
  }
  const loom = pad.loom;       // step 2: metres
  resetPad();
  submit([`माग ${loom} वर ${n} मीटर`]);
}

// --- owner table -------------------------------------------------------

function rupees(n) { return Number.isInteger(n) ? String(n) : n.toFixed(2); }

async function loadSummary() {
  try {
    state.summary = await api("/api/owner/summary");
    renderSummary();
  } catch (err) {
    console.error(err);
  }
}

function renderSummary() {
  const s = state.summary;
  const words = ui();
  $("summary-title").replaceChildren(words.summaryTitle, " ",
    el("span", { className: "en", textContent: "Last 7 days" }));
  $("col-weaver").textContent = words.colWeaver;
  $("col-metres").textContent = words.colMetres;
  $("col-rupees").textContent = words.colRupees;
  if (!s) return;
  $("summary-body").replaceChildren(...s.weavers.map((w) => el("tr", {},
    el("td", { textContent: w.display_name }),
    el("td", { textContent: num(w.metres) }),
    el("td", { textContent: `₹${num(w.pay_text)}` }))));
  $("summary-foot").replaceChildren(el("tr", {},
    el("td", { textContent: words.total }),
    el("td", { textContent: num(s.total_metres) }),
    el("td", { textContent: `₹${num(rupees(s.total_pay))}` })));
  $("summary-rate").textContent =
    `${words.rate.replace("{rate}", num(rupees(s.rate)))} · Rate per metre`;
}

function renderExamples() {
  $("examples").replaceChildren(...ui().examples.map((q) =>
    el("button", { type: "button", className: "chip", textContent: q, onclick: () => submit([q]) })));
}

// Switch the बोली: recognition, screen text and (if there is one) a voice in
// that language all follow.
function setLang(lang) {
  state.lang = lang;
  store("lang", lang);
  renderVoices();
  renderSummary();
  renderExamples();
  if (state.lastCard && !$("card").hidden) showCard(state.lastCard);
  render();
}

// --- screens -----------------------------------------------------------

// Forget everything about the last person (on sign-out or switching users).
function resetTalk() {
  state.me = null; state.entry = null; state.summary = null;
  state.fails = 0; state.padOn = false; resetPad();
  if (session) { session.rec.abort?.(); session = null; setListening(false); }
  if (window.speechSynthesis) speechSynthesis.cancel();
  $("card").hidden = true;
  $("who").textContent = "";
  showLive("", false);
}

// Open the talk screen for a signed-in person (`me` from /api/me).
function openTalk(me) {
  resetTalk();
  state.me = me;
  showScreen("talk");   // account.js
  $("day-summary").hidden = true;
  if (isOwner()) {
    loadSummary();
    if (typeof loadLatestDaySummary === "function") loadLatestDaySummary();   // dashboard.js
  }
  render();
}

// --- wiring ------------------------------------------------------------

function wire() {
  // Any tap or key press counts as the user gesture that allows audio.
  const activate = () => { userActivated = true; };
  document.addEventListener("pointerdown", activate, { capture: true });
  document.addEventListener("keydown", activate, { capture: true });
  $("voice-test").addEventListener("click", () => speak(VOICE_TEST));

  const mic = $("mic");
  mic.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    try { mic.setPointerCapture(e.pointerId); } catch (_) { /* not every pointer can be captured */ }
    pressMic();
  });
  ["pointerup", "pointercancel"].forEach((t) => mic.addEventListener(t, releaseMic));
  mic.addEventListener("contextmenu", (e) => e.preventDefault());
  mic.addEventListener("keydown", (e) => {
    if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); pressMic(); }
  });
  mic.addEventListener("keyup", (e) => {
    if (e.key === " " || e.key === "Enter") { e.preventDefault(); releaseMic(); }
  });

  $("yes").addEventListener("click", () => submit([ui().yes]));
  $("no").addEventListener("click", () => submit([ui().no]));
  $("cancel").addEventListener("click", () => submit([ui().no]));
  $("replay").addEventListener("click", () => speak(state.lastSpoken));
  $("text-toggle").addEventListener("click", () => { state.textOn = true; render(); $("text-input").focus(); });

  $("text-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const text = $("text-input").value.trim();
    if (!text) return;
    $("text-input").value = "";
    submit([text]);
  });

  document.querySelectorAll(".lang-btn").forEach((b) =>
    b.addEventListener("click", () => setLang(b.dataset.lang)));
  document.querySelectorAll(".digit-btn").forEach((b) =>
    b.addEventListener("click", () => setDigits(b.dataset.digits)));
  $("voice").addEventListener("change", () => {
    store("voice." + displayLang(), $("voice").value);   // remembered per बोली
    speak(said().sample);   // a sample in the picked voice's own language
  });

  renderExamples();
  renderSummary();
  buildPad();
}

wire();
loadVoices();
// account.js (loaded next) checks the session and opens the right screen.
