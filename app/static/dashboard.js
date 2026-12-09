// Owner dashboard: pay, looms, stoppages and corrections for any period; payslips.
// Uses app.js ($, el, num, ui, displayLang, langs, speak) and account.js (call,
// showScreen, signedOut).
"use strict";

const DASH = {
  mr: {
    months: "जानेवारी फेब्रुवारी मार्च एप्रिल मे जून जुलै ऑगस्ट सप्टेंबर ऑक्टोबर नोव्हेंबर डिसेंबर".split(" "),
    weekdays: "रवि सोम मंगळ बुध गुरु शुक्र शनि".split(" "),
    metres: "मीटर", pay: "पगार", pending: "बाकी नोंदी", lost: "बंद वेळ", stops: "वेळा बंद",
    slip: "पावती", behind: "मागे", total: "एकूण", rate: "दर", edited: "दुरुस्त",
    rejected: "नाकारले", pendingBadge: "बाकी", running: "चालू", stopped: "बंद", all: "सर्व",
    loom: "माग", note: "कारण / टीप", save: "जतन करा", reject: "नाकारा", restore: "परत आणा",
    confirm: "मंजूर करा", history: "बदल", noEntries: "या काळात नोंदी नाहीत.",
    noStops: "या काळात एकही माग बंद झाला नाही.", hours: "तास", minutes: "मि.",
    badValue: "हे शक्य नाही: माग, मीटर किंवा विणकर तपासा.", noWeaver: "—",
    reasonLabel: "कारण", weaverLabel: "विणकर", saved: "जतन केले ✓", status: "स्थिती",
    statuses: { pending: "बाकी", confirmed: "मंजूर", rejected: "नाकारले" },
  },
  hi: {
    months: "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split(" "),
    weekdays: "रवि सोम मंगल बुध गुरु शुक्र शनि".split(" "),
    metres: "मीटर", pay: "पगार", pending: "बाकी एंट्री", lost: "बंद समय", stops: "बार बंद",
    slip: "पर्ची", behind: "पीछे", total: "कुल", rate: "रेट", edited: "सुधारा",
    rejected: "रद्द", pendingBadge: "बाकी", running: "चालू", stopped: "बंद", all: "सब",
    loom: "मशीन", note: "कारण / नोट", save: "सेव करें", reject: "रद्द करें", restore: "वापस लाएँ",
    confirm: "मंज़ूर करें", history: "बदलाव", noEntries: "इस समय में कोई एंट्री नहीं.",
    noStops: "इस समय में कोई मशीन बंद नहीं हुई.", hours: "घंटे", minutes: "मि.",
    badValue: "यह मुमकिन नहीं: मशीन, मीटर या बुनकर देखें.", noWeaver: "—",
    reasonLabel: "कारण", weaverLabel: "बुनकर", saved: "सेव हो गया ✓", status: "स्थिति",
    statuses: { pending: "बाकी", confirmed: "मंज़ूर", rejected: "रद्द" },
  },
};

const dash = { kind: "last7", offset: 0, tab: "pay", report: null, open: null, slip: null };

function D() { return DASH[displayLang()]; }

// --- dates: the phone's own calendar (the shed's local time) ---------------

function iso(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
function addDays(d, n) { const x = new Date(d); x.setDate(x.getDate() + n); return x; }
function today() { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), d.getDate()); }
function parseDay(s) { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); }

function currentPeriod() {
  const t = today();
  if (dash.kind === "week") {               // Monday to Sunday
    const monday = addDays(t, -((t.getDay() + 6) % 7) + 7 * dash.offset);
    return [monday, addDays(monday, 6)];
  }
  if (dash.kind === "month") {
    const first = new Date(t.getFullYear(), t.getMonth() + dash.offset, 1);
    return [first, new Date(first.getFullYear(), first.getMonth() + 1, 0)];
  }
  const end = addDays(t, 7 * dash.offset);  // the last 7 days, like "this week" when spoken
  return [addDays(end, -6), end];
}

function periodLabel([a, b]) {
  const m = D().months;
  if (a.getMonth() === b.getMonth() && a.getFullYear() === b.getFullYear()) {
    return `${num(a.getDate())} – ${num(b.getDate())} ${m[b.getMonth()]} ${num(b.getFullYear())}`;
  }
  return `${num(a.getDate())} ${m[a.getMonth()]} – ${num(b.getDate())} ${m[b.getMonth()]} ${num(b.getFullYear())}`;
}

function dayLabel(isoDay) {
  const d = parseDay(isoDay);
  return `${D().weekdays[d.getDay()]} ${num(d.getDate())} ${D().months[d.getMonth()]}`;
}

function periodQuery() {
  const [a, b] = currentPeriod();
  return `start=${iso(a)}&end=${iso(b)}`;
}

function minutesText(min) {
  const h = Math.floor(min / 60), m = min % 60;
  return h ? `${num(h)} ${D().hours} ${num(m)} ${D().minutes}` : `${num(m)} ${D().minutes}`;
}

function rupees(text) { return `₹${num(text)}`; }

// --- loading and the period controls --------------------------------------

async function openDashboard() {
  showScreen("dashboard");
  await loadReport();
}

async function loadReport() {
  const range = currentPeriod();
  $("period-label").textContent = periodLabel(range);
  $("period-next").disabled = dash.offset >= 0;
  document.querySelectorAll(".period-kind button").forEach((b) =>
    b.setAttribute("aria-pressed", String(b.dataset.kind === dash.kind)));
  const r = await call("GET", `/api/owner/report?${periodQuery()}`);
  if (r.status === 401) return signedOut();
  if (!r.ok) return;
  dash.report = r.data;
  renderPay();
  renderLooms();
  renderStops();
  fillEntryFilters();
  if (dash.tab === "entries") loadEntries();
}

function showTab(tab) {
  dash.tab = tab;
  ["pay", "looms", "stops", "entries"].forEach((t) => { $(`tab-${t}`).hidden = t !== tab; });
  document.querySelectorAll(".dash-tabs button").forEach((b) =>
    b.setAttribute("aria-selected", String(b.dataset.tab === tab)));
  if (tab === "entries") loadEntries();
}

function statTile(label, value, extra = "") {
  return el("div", { className: `stat ${extra}`.trim() },
    el("span", { className: "stat-label", textContent: label }),
    el("span", { className: "stat-value", textContent: value }));
}

// --- pay -------------------------------------------------------------------

function renderPay() {
  const r = dash.report;
  const tiles = [statTile(D().metres, num(r.totals.metres)), statTile(D().pay, rupees(r.totals.pay_text))];
  if (r.pending) tiles.push(statTile(D().pending, num(r.pending), "stat-warn"));
  $("pay-tiles").replaceChildren(...tiles);
  $("pay-body").replaceChildren(...r.weavers.map((w) => el("tr", { className: w.active ? "" : "is-inactive" },
    el("td", { textContent: w.display_name }),
    el("td", { textContent: num(w.metres) }),
    el("td", { textContent: rupees(w.pay_text) }),
    el("td", {}, el("button", { type: "button", className: "btn-small", textContent: `🧾 ${D().slip}`,
                                onclick: () => openPayslip(w.id) })))));
}

// --- bars (looms, stoppages): one hue; the value is always written next to the bar ----

function bar(label, sub, value, valueText, max, { behind = false, details = null } = {}) {
  const width = max ? Math.max(2, Math.round((value / max) * 100)) : 0;
  const summary = el("summary", { className: "bar-row" },
    el("span", { className: "bar-label" }, label, sub ? el("small", { textContent: ` ${sub}` }) : ""),
    el("span", { className: "bar-track", ariaHidden: "true" },
      el("span", { className: "bar-fill", style: `width:${width}%` })),
    el("span", { className: "bar-value", textContent: valueText }),
    behind ? el("span", { className: "status-warn", textContent: `⚠ ${D().behind}` }) : "");
  const node = el("details", { className: "bar-item" }, summary);
  if (details) node.append(details);
  else node.classList.add("no-details");
  return node;
}

function renderLooms() {
  const looms = dash.report.looms;
  const max = Math.max(0, ...looms.map((l) => l.metres));
  $("loom-bars").replaceChildren(...looms.map((l) => {
    const days = el("div", { className: "bar-days" }, ...dash.report.days.map((d) =>
      el("span", { textContent: `${dayLabel(d)}: ${num(l.days[d] || 0)}` })));
    return bar(`${D().loom} ${num(l.number)}`, l.weaver || D().noWeaver, l.metres,
               `${num(l.metres)} ${D().metres}`, max, { behind: l.behind, details: days });
  }));
}

function renderStops() {
  const s = dash.report.stoppages;
  const count = s.by_reason.reduce((n, r) => n + r.count, 0);
  $("stop-tiles").replaceChildren(statTile(D().lost, minutesText(s.minutes)),
                                  statTile(D().stops, num(count)));
  if (!count) {
    $("stop-reasons").replaceChildren(el("p", { className: "hint", textContent: D().noStops }));
    $("stop-looms").replaceChildren();
    return;
  }
  const max = Math.max(...s.by_reason.map((r) => r.minutes), ...s.by_loom.map((r) => r.minutes));
  $("stop-reasons").replaceChildren(...s.by_reason.map((r) =>
    bar(ui().reasons[r.reason] || r.reason, `× ${num(r.count)}`, r.minutes, minutesText(r.minutes), max)));
  $("stop-looms").replaceChildren(...s.by_loom.map((r) =>
    bar(`${D().loom} ${num(r.loom)}`, `× ${num(r.count)}`, r.minutes, minutesText(r.minutes), max)));
}

// --- entries and corrections ---------------------------------------------------

function fillEntryFilters() {
  const r = dash.report;
  const keepW = $("filter-weaver").value, keepL = $("filter-loom").value;
  $("filter-weaver").replaceChildren(el("option", { value: "", textContent: D().all }),
    ...r.weavers.map((w) => el("option", { value: String(w.id), textContent: w.display_name })));
  $("filter-loom").replaceChildren(el("option", { value: "", textContent: D().all }),
    ...r.looms.map((l) => el("option", { value: String(l.number), textContent: `${D().loom} ${num(l.number)}` })));
  $("filter-weaver").value = keepW;
  $("filter-loom").value = keepL;
}

async function loadEntries() {
  const params = [periodQuery()];
  for (const [key, id] of [["weaver_id", "filter-weaver"], ["loom", "filter-loom"], ["type", "filter-type"]]) {
    if ($(id).value) params.push(`${key}=${encodeURIComponent($(id).value)}`);
  }
  const r = await call("GET", `/api/owner/entries?${params.join("&")}`);
  if (r.status === 401) return signedOut();
  if (!r.ok) return;
  if (!r.data.length) {
    $("entry-list").replaceChildren(el("p", { className: "hint", textContent: D().noEntries }));
    return;
  }
  $("entry-list").replaceChildren(...r.data.map(entryRow));
}

function entryWhat(e) {
  const loom = `${D().loom} ${num(e.loom ?? "?")}`;
  if (e.type === "output") return `${loom} · ${num(e.metres ?? "?")} ${D().metres}`;
  if (e.type === "start") return `${loom} ${D().running}`;
  const reason = ui().reasons[e.reason];
  return `${loom} ${D().stopped}${reason && e.reason !== "other" ? ` · ${reason}` : ""}`;
}

function entryRow(e) {
  const when = `${dayLabel(e.created_at.slice(0, 10))} ${num(e.created_at.slice(11, 16))}`;
  const badges = [];
  if (e.status === "pending") badges.push(el("span", { className: "badge badge-warn", textContent: D().pendingBadge }));
  if (e.status === "rejected") badges.push(el("span", { className: "badge", textContent: D().rejected }));
  if (e.edited) badges.push(el("span", { className: "badge badge-info", textContent: `✎ ${D().edited}` }));
  const row = el("div", { className: `entry-row${e.status === "rejected" ? " is-inactive" : ""}` });
  const head = el("button", { type: "button", className: "entry-head", ariaExpanded: "false",
                              onclick: () => toggleEditor(e, row, head) },
    el("span", { className: "entry-when", textContent: when }),
    el("strong", { className: "entry-what", textContent: entryWhat(e) }),
    el("span", { className: "entry-who", textContent: e.weaver || D().noWeaver }),
    ...badges);
  row.append(head);
  return row;
}

async function toggleEditor(e, row, head) {
  const open = row.querySelector(".entry-editor");
  if (open) { open.remove(); head.setAttribute("aria-expanded", "false"); return; }
  const r = await call("GET", `/api/owner/entries/${e.id}`);
  if (!r.ok) return;
  head.setAttribute("aria-expanded", "true");
  row.append(entryEditor(r.data));
}

function field(label, input) {
  return el("label", {}, label, input);
}

function entryEditor(e) {
  const form = el("form", { className: "form entry-editor" });
  const loom = el("input", { name: "loom", type: "number", min: 1, value: e.loom ?? "" });
  const fields = [field(D().loom, loom)];
  let metres = null, reason = null;
  if (e.type === "output") {
    metres = el("input", { name: "metres", type: "number", min: 1, value: e.metres ?? "" });
    fields.push(field(D().metres, metres));
  }
  if (e.type === "stop") {
    reason = el("select", { name: "reason" }, ...Object.entries(ui().reasons).map(([k, v]) =>
      el("option", { value: k, textContent: v, selected: k === (e.reason || "other") })));
    fields.push(field(D().reasonLabel, reason));
  }
  const weaver = el("select", { name: "weaver_id" },
    el("option", { value: "", textContent: D().noWeaver }),
    ...dash.report.weavers.map((w) => el("option", { value: String(w.id), textContent: w.display_name,
                                                      selected: w.id === e.weaver_id })));
  fields.push(field(D().weaverLabel, weaver));
  const note = el("input", { name: "note", maxLength: 200 });
  const msg = el("p", { className: "form-error", role: "alert" });

  const send = async (extra = {}) => {
    const body = { note: note.value.trim(), ...extra };
    if (loom.value && Number(loom.value) !== e.loom) body.loom = Number(loom.value);
    if (metres && metres.value && Number(metres.value) !== e.metres) body.metres = Number(metres.value);
    if (reason && reason.value !== (e.reason || "other")) body.reason = reason.value;
    if (weaver.value && Number(weaver.value) !== e.weaver_id) body.weaver_id = Number(weaver.value);
    const r = await call("PATCH", `/api/owner/entries/${e.id}`, body);
    if (r.status === 401) return signedOut();
    if (!r.ok) { msg.textContent = D().badValue; return; }
    await loadReport();
    loadEntries();
  };

  const buttons = [el("button", { type: "submit", className: "btn btn-primary", textContent: `✓ ${D().save}` })];
  if (e.status === "pending") buttons.push(el("button", { type: "button", className: "btn-small",
    textContent: D().confirm, onclick: () => send({ status: "confirmed" }) }));
  if (e.status !== "rejected") buttons.push(el("button", { type: "button", className: "btn-small btn-danger",
    textContent: D().reject, onclick: () => send({ status: "rejected" }) }));
  else buttons.push(el("button", { type: "button", className: "btn-small",
    textContent: D().restore, onclick: () => send({ status: "confirmed" }) }));

  form.addEventListener("submit", (ev) => { ev.preventDefault(); send(); });
  form.append(el("div", { className: "form-row" }, ...fields), field(D().note, note), msg,
              el("div", { className: "editor-actions" }, ...buttons));
  if (e.changes.length) {
    form.append(el("div", { className: "history" },
      el("strong", { textContent: `${D().history}:` }),
      ...e.changes.map((c) => el("p", { textContent:
        `${dayLabel(c.at.slice(0, 10))} ${num(c.at.slice(11, 16))} · ${c.by}: `
        + Object.keys(c.after).map((k) => `${fieldName(k)} ${fieldValue(k, c.before[k])} → ${fieldValue(k, c.after[k])}`).join(", ")
        + (c.note ? ` · “${c.note}”` : "") }))));
  }
  return form;
}

// History in words: "मीटर 46 → 50", "विणकर गणेश → सुरेश", "स्थिती मंजूर → नाकारले".
function fieldName(key) {
  return { loom: D().loom, metres: D().metres, weaver_id: D().weaverLabel, reason: D().reasonLabel,
           status: D().status, rate: D().rate }[key] || key;
}

function fieldValue(key, value) {
  if (value === null || value === undefined) return "—";
  if (key === "weaver_id") {
    const w = dash.report.weavers.find((x) => x.id === value);
    return w ? w.display_name : "—";
  }
  if (key === "status") return D().statuses[value] || value;
  if (key === "reason") return ui().reasons[value] || value;
  if (key === "rate") return `₹${num(Number(value).toFixed(2))}`;
  return num(value);
}

// --- payslip -------------------------------------------------------------------

async function openPayslip(weaverId) {
  const q = new URLSearchParams({ ...Object.fromEntries(new URLSearchParams(periodQuery())), ...langs() });
  const r = await call("GET", `/api/owner/payslip/${weaverId}?${q}`);
  if (r.status === 401) return signedOut();
  if (!r.ok) return;
  dash.slip = r.data;
  const s = r.data;
  $("slip-shed").textContent = s.shed;
  $("slip-name").textContent = s.weaver.display_name;
  $("slip-period").textContent = periodLabel([parseDay(s.start), parseDay(s.end)]);
  $("slip-body").replaceChildren(...s.days.map((d) => el("tr", { className: d.metres ? "" : "is-zero" },
    el("td", { textContent: dayLabel(d.date) }),
    el("td", { textContent: num(d.metres) }),
    el("td", { textContent: rupees(Number.isInteger(d.pay) ? String(d.pay) : d.pay.toFixed(2)) }))));
  $("slip-foot").replaceChildren(el("tr", {},
    el("td", { textContent: D().total }), el("td", { textContent: num(s.metres) }),
    el("td", { textContent: rupees(s.pay_text) })));
  $("slip-rate").textContent = s.rates.length
    ? `${D().rate}: ${s.rates.map((x) => `₹${num(x.toFixed(2))}`).join(", ")} / ${D().metres}` : "";
  showScreen("payslip");
}

// --- the 8 pm summary -------------------------------------------------------------

const SUMMARY_WORDS = {
  mr: { listen: "🔊 ऐका", share: "WhatsApp वर पाठवा", none: "अजून रोजचा हिशोब नाही. तो रोज रात्री ८ वाजता तयार होतो." },
  hi: { listen: "🔊 सुनें", share: "WhatsApp पर भेजें", none: "अभी कोई रोज़ का हिसाब नहीं. यह रोज़ रात 8 बजे बनता है." },
};
let latestSummary = null;

function whatsappLink(text) {
  // WhatsApp's ordinary share link: free, no API. The owner picks who to send it to.
  return `https://wa.me/?text=${encodeURIComponent(text)}`;
}

async function fetchSummaries(limit) {
  const q = new URLSearchParams({ limit: String(limit), ...langs() });
  const r = await call("GET", `/api/owner/summaries?${q}`);
  if (r.status === 401) { signedOut(); return null; }
  return r.ok ? r.data : null;
}

// On the owner's screen: the newest summary, if it's from today or yesterday.
async function loadLatestDaySummary() {
  const list = await fetchSummaries(1);
  const s = list && list[0];
  const recent = s && (s.day === iso(today()) || s.day === iso(addDays(today(), -1)));
  if (!recent || !isOwner()) { $("day-summary").hidden = true; return; }
  latestSummary = s;
  $("day-summary-day").textContent = dayLabel(s.day);
  $("day-summary-text").textContent = num(s.text);
  $("day-summary-share").href = whatsappLink(s.text);
  $("day-summary-share").textContent = SUMMARY_WORDS[displayLang()].share;
  $("day-summary-speak").textContent = SUMMARY_WORDS[displayLang()].listen;
  $("day-summary").hidden = false;
}

async function openSummaries() {
  showScreen("summaries");
  const list = await fetchSummaries(30);
  if (!list) return;
  if (!list.length) {
    $("summary-list").replaceChildren(el("p", { className: "hint", textContent: SUMMARY_WORDS[displayLang()].none }));
    return;
  }
  const w = SUMMARY_WORDS[displayLang()];
  $("summary-list").replaceChildren(...list.map((s) => el("article", { className: "summary-card" },
    el("h2", { className: "summary-title", textContent: `🌙 ${dayLabel(s.day)}` }),
    el("p", { className: "summary-text", textContent: num(s.text) }),
    el("div", { className: "summary-actions" },
      el("button", { type: "button", className: "btn-small", textContent: w.listen, onclick: () => speak(s.speech) }),
      el("a", { className: "btn-small btn-share", href: whatsappLink(s.text), target: "_blank",
                rel: "noopener", textContent: w.share })))));
}

// --- wiring -----------------------------------------------------------------------

function wireDashboard() {
  $("open-dashboard").addEventListener("click", openDashboard);
  document.querySelectorAll(".period-kind button").forEach((b) => b.addEventListener("click", () => {
    dash.kind = b.dataset.kind;
    dash.offset = 0;
    loadReport();
  }));
  $("period-prev").addEventListener("click", () => { dash.offset -= 1; loadReport(); });
  $("period-next").addEventListener("click", () => { if (dash.offset < 0) { dash.offset += 1; loadReport(); } });
  document.querySelectorAll(".dash-tabs button").forEach((b) =>
    b.addEventListener("click", () => showTab(b.dataset.tab)));
  ["filter-weaver", "filter-loom", "filter-type"].forEach((id) =>
    $(id).addEventListener("change", loadEntries));
  $("slip-speak").addEventListener("click", () => { if (dash.slip) speak(dash.slip.speech); });
  $("slip-print").addEventListener("click", () => window.print());
  $("day-summary-speak").addEventListener("click", () => { if (latestSummary) speak(latestSummary.speech); });
  $("day-summary-all").addEventListener("click", openSummaries);
  showTab("pay");
}

wireDashboard();
