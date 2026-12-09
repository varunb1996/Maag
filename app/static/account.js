// Sign-in, sign-out and the owner's shed settings.
// Uses helpers from app.js: $, el, store, num, state, openTalk, resetTalk, render.
"use strict";

const DEMO_CODE = "100001";
const SCREENS = ["start", "weaver-signin", "owner-signin", "settings", "talk", "dashboard",
                 "payslip", "summaries"];
const BACK_SCREENS = ["weaver-signin", "owner-signin", "settings", "dashboard", "payslip",
                      "summaries"];
const SIGNED_OUT_SCREENS = ["start", "weaver-signin", "owner-signin"];

const MSG = {
  noShed: "हा कोड सापडला नाही · No shed with this code",
  wrongPin: "चुकीचा पिन · Wrong PIN",
  locked: "खूप चुकीचे प्रयत्न. ५ मिनिटांनी पुन्हा करा. · Too many tries; wait 5 minutes.",
  wrongLogin: "चुकीचा नंबर किंवा पासवर्ड · Wrong number or password",
  phoneTaken: "या नंबरवर आधीच शेड आहे · This number already has a shed",
  checkForm: "माहिती तपासा: मोबाइल १० अंकी, पासवर्ड किमान ६ अक्षरे. · Check: 10-digit mobile, password of 6+ characters.",
  offline: "सर्व्हरशी संपर्क झाला नाही · Could not reach the server",
  saved: "जतन केले ✓ · Saved",
  nameTaken: "हे नाव आधीच आहे · A weaver with this name exists",
  pinFormat: "पिन ४ अंकी हवा · The PIN must be 4 digits",
  noWeavers: "अजून विणकर नाहीत. खाली जोडा. · No weavers yet. Add one below.",
};

const account = { code: "", weaver: null, pin: "" };

// --- small helpers ------------------------------------------------------

async function call(method, path, body) {
  try {
    const res = await fetch(path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    let data = null;
    try { data = await res.json(); } catch (_) { /* empty body */ }
    return { ok: res.ok, status: res.status, data };
  } catch (_) {
    return { ok: false, status: 0, data: null };
  }
}

function showScreen(id) {
  SCREENS.forEach((s) => { $(s).hidden = s !== id; });
  $("back").hidden = !BACK_SCREENS.includes(id);
  $("logout").hidden = SIGNED_OUT_SCREENS.includes(id);
  window.scrollTo(0, 0);
}

function card(name, sub, onclick, extra = "") {
  return el("button", { type: "button", className: `card ${extra}`.trim(), onclick },
    el("span", { className: "card-name", textContent: name }),
    ...(sub ? [el("span", { className: "card-sub", textContent: sub })] : []));
}

// A digits-only pad: 1-9, delete, 0, OK. Labels follow the 123 / १२३ choice.
function buildDigitPad(container, onKey) {
  const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "del", "0", "ok"];
  container.replaceChildren(...keys.map((k) => el("button", {
    type: "button",
    className: `pad-key${k === "ok" ? " pad-ok" : ""}${k === "del" ? " pad-del" : ""}`,
    textContent: k === "del" ? "⌫" : k === "ok" ? "✓" : num(k),
    ariaLabel: k === "del" ? "खोडा (Delete)" : k === "ok" ? "ठीक (OK)" : k,
    onclick: () => onKey(k),
  })));
}

function formData(form) {
  return Object.fromEntries(new FormData(form).entries());
}

// --- session ------------------------------------------------------------

async function boot() {
  const r = await call("GET", "/api/me");
  if (r.ok) openTalk(r.data);
  else showStart();
}

function signedIn(me) {
  account.pin = "";
  openTalk(me);
}

// The server said the session is gone (expired or signed out elsewhere).
function signedOut() {
  resetTalk();
  showStart();
}

async function logout() {
  await call("POST", "/api/auth/logout");
  signedOut();
}

// --- start screen and the demo -------------------------------------------

async function showStart() {
  resetTalk();
  showScreen("start");
  const r = await call("GET", `/api/sheds/${DEMO_CODE}/weavers`);
  $("demo-weavers").replaceChildren(...(r.ok ? r.data : []).map((w) =>
    card(w.display_name, "", () => demo({ role: "weaver", weaver: w.display_name }))));
  $("demo-owner").hidden = !r.ok;
}

async function demo(body) {
  const r = await call("POST", "/api/auth/demo", body);
  if (r.ok) signedIn(r.data);
}

// --- weaver sign-in: shed code -> name -> PIN ------------------------------

function startWeaverSignin() {
  showScreen("weaver-signin");
  const saved = store("shedCode");
  if (saved) loadNames(saved);
  else showCodeStep();
}

function showStep(id) {
  ["code-step", "name-step", "pin-step"].forEach((s) => { $(s).hidden = s !== id; });
}

function showCodeStep(error = "") {
  account.code = "";
  $("code-error").textContent = error;
  renderCode();
  showStep("code-step");
}

function renderCode() {
  $("code-value").textContent = num(account.code) || " ";
}

function codeKey(k) {
  if (k === "del") account.code = account.code.slice(0, -1);
  else if (k === "ok") { if (account.code.length === 6) loadNames(account.code); return; }
  else if (account.code.length < 6) account.code += k;
  renderCode();
  if (account.code.length === 6) loadNames(account.code);
}

async function loadNames(code) {
  const r = await call("GET", `/api/sheds/${code}/weavers`);
  if (!r.ok) {
    try { localStorage.removeItem("maag.shedCode"); } catch (_) {}
    return showCodeStep(r.status === 404 ? MSG.noShed : MSG.offline);
  }
  store("shedCode", code);   // this phone remembers its shed
  account.code = code;
  $("signin-names").replaceChildren(...r.data.map((w) => card(w.display_name, "", () => showPin(w))));
  showStep("name-step");
}

function showPin(weaver) {
  account.weaver = weaver;
  account.pin = "";
  $("pin-name").textContent = weaver.display_name;
  $("pin-error").textContent = "";
  renderPin();
  showStep("pin-step");
}

function renderPin() {
  $("pin-value").textContent = "●".repeat(account.pin.length) || " ";
}

async function pinKey(k) {
  if (k === "del") account.pin = account.pin.slice(0, -1);
  else if (k !== "ok" && account.pin.length < 4) account.pin += k;
  renderPin();
  if (account.pin.length < 4 || (k !== "ok" && k === "del")) return;
  const r = await call("POST", "/api/auth/weaver", {
    shed_code: account.code, weaver_id: account.weaver.id, pin: account.pin,
  });
  if (r.ok) return signedIn(r.data);
  account.pin = "";
  renderPin();
  $("pin-error").textContent = r.status === 429 ? MSG.locked
    : r.status === 401 ? MSG.wrongPin : MSG.offline;
}

// --- owner sign-in and registration ----------------------------------------

function startOwnerSignin(register = false) {
  showScreen("owner-signin");
  $("login-form").hidden = register;
  $("register-form").hidden = !register;
  document.querySelectorAll("#owner-signin .form-error").forEach((p) => { p.textContent = ""; });
}

async function submitLogin(e) {
  e.preventDefault();
  const form = e.target;
  const r = await call("POST", "/api/auth/owner", formData(form));
  if (r.ok) { form.reset(); return signedIn(r.data); }
  form.querySelector(".form-error").textContent = r.status === 429 ? MSG.locked
    : r.status === 401 ? MSG.wrongLogin : MSG.offline;
}

async function submitRegister(e) {
  e.preventDefault();
  const form = e.target;
  const body = formData(form);
  body.loom_count = Number(body.loom_count);
  body.piece_rate_per_metre = Number(body.piece_rate_per_metre);
  const r = await call("POST", "/api/auth/register", body);
  if (r.ok) { form.reset(); return signedIn(r.data); }
  form.querySelector(".form-error").textContent = r.status === 409 ? MSG.phoneTaken
    : r.status === 422 ? MSG.checkForm : MSG.offline;
}

// --- owner settings ------------------------------------------------------

async function openSettings() {
  showScreen("settings");
  $("settings-form").querySelector(".form-msg").textContent = "";
  await loadSettings();
}

async function loadSettings() {
  const [s, ws] = await Promise.all([call("GET", "/api/owner/settings"),
                                     call("GET", "/api/owner/weavers")]);
  if (s.status === 401 || ws.status === 401) return signedOut();
  if (!s.ok || !ws.ok) return;
  const form = $("settings-form");
  ["name", "piece_rate_per_metre", "loom_count", "max_metres_per_entry"].forEach((k) => {
    form.elements[k].value = s.data[k];
  });
  $("set-code").textContent = num(s.data.code);
  renderWeavers(ws.data);
  renderLooms(s.data.looms, ws.data);
}

function renderWeavers(weavers) {
  if (!weavers.length) {
    $("weaver-list").replaceChildren(el("p", { className: "hint", textContent: MSG.noWeavers }));
    return;
  }
  $("weaver-list").replaceChildren(...weavers.map((w) => {
    const pin = el("input", { inputMode: "numeric", maxLength: 4, placeholder: "नवीन पिन · new PIN",
                              ariaLabel: `${w.display_name}: नवीन पिन (new PIN)` });
    const msg = el("span", { className: "row-msg" });
    return el("div", { className: `weaver-row${w.active ? "" : " is-inactive"}` },
      el("div", { className: "weaver-name" },
        el("strong", { textContent: w.display_name }),
        el("span", { className: "hint", textContent: [w.name !== w.display_name ? w.name : "",
          w.looms.length ? `माग ${w.looms.map(num).join(", ")}` : ""].filter(Boolean).join(" · ") })),
      el("div", { className: "weaver-actions" },
        pin,
        el("button", { type: "button", className: "btn-small", textContent: "पिन बदला · Set PIN",
          onclick: async () => {
            if (!/^\d{4}$/.test(pin.value)) { msg.textContent = MSG.pinFormat; return; }
            const r = await call("PATCH", `/api/owner/weavers/${w.id}`, { pin: pin.value });
            pin.value = "";
            msg.textContent = r.ok ? MSG.saved : MSG.offline;
          } }),
        el("button", { type: "button", className: "btn-small",
          textContent: w.active ? "बंद करा · Deactivate" : "चालू करा · Reactivate",
          onclick: async () => {
            await call("PATCH", `/api/owner/weavers/${w.id}`, { active: !w.active });
            loadSettings();
          } }),
        msg));
  }));
}

function renderLooms(looms, weavers) {
  const active = weavers.filter((w) => w.active);
  $("loom-list").replaceChildren(...looms.map((l) => {
    const select = el("select", { ariaLabel: `माग ${l.number}` },
      el("option", { value: "", textContent: "—" }),
      ...active.map((w) => el("option", {
        value: String(w.id), textContent: w.display_name, selected: w.id === l.weaver_id })));
    select.addEventListener("change", async () => {
      await call("PUT", `/api/owner/looms/${l.number}`,
                 { weaver_id: select.value ? Number(select.value) : null });
      loadSettings();
    });
    return el("label", { className: "loom-cell" },
      el("span", { textContent: `माग ${num(l.number)}` }), select);
  }));
}

async function saveSettings(e) {
  e.preventDefault();
  const form = e.target;
  const body = formData(form);
  ["piece_rate_per_metre", "loom_count", "max_metres_per_entry"].forEach((k) => {
    body[k] = Number(body[k]);
  });
  const r = await call("PUT", "/api/owner/settings", body);
  form.querySelector(".form-msg").textContent = r.ok ? MSG.saved : MSG.checkForm;
  if (r.ok) loadSettings();
}

async function addWeaver(e) {
  e.preventDefault();
  const form = e.target;
  const body = formData(form);
  if (!body.name) delete body.name;
  const err = form.querySelector(".form-error");
  if (!/^\d{4}$/.test(body.pin)) { err.textContent = MSG.pinFormat; return; }
  const r = await call("POST", "/api/owner/weavers", body);
  if (r.ok) { form.reset(); err.textContent = ""; return loadSettings(); }
  err.textContent = r.status === 409 ? MSG.nameTaken : r.status === 422 ? MSG.pinFormat : MSG.offline;
}

// Back from settings: refresh who we are (the rate or shed name may have changed).
async function backToTalk() {
  const r = await call("GET", "/api/me");
  if (r.ok) openTalk(r.data);
  else signedOut();
}

// --- wiring ---------------------------------------------------------------

function wireAccount() {
  $("go-weaver").addEventListener("click", startWeaverSignin);
  $("go-owner").addEventListener("click", () => startOwnerSignin(false));
  $("go-register").addEventListener("click", () => startOwnerSignin(true));
  $("go-login").addEventListener("click", () => startOwnerSignin(false));
  $("demo-owner").addEventListener("click", () => demo({ role: "owner" }));
  $("change-code").addEventListener("click", () => {
    try { localStorage.removeItem("maag.shedCode"); } catch (_) {}
    showCodeStep();
  });
  $("logout").addEventListener("click", logout);
  $("back").addEventListener("click", () => {
    if (!$("payslip").hidden) return showScreen("dashboard");
    if (!$("settings").hidden || !$("dashboard").hidden || !$("summaries").hidden) return backToTalk();
    if (!$("weaver-signin").hidden && !$("pin-step").hidden) return showStep("name-step");
    showStart();
  });
  $("open-settings").addEventListener("click", openSettings);
  $("login-form").addEventListener("submit", submitLogin);
  $("register-form").addEventListener("submit", submitRegister);
  $("settings-form").addEventListener("submit", saveSettings);
  $("add-weaver-form").addEventListener("submit", addWeaver);
  buildDigitPad($("code-pad"), codeKey);
  buildDigitPad($("pin-pad"), pinKey);
}

wireAccount();
boot();
