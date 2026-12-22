"""Self-contained login page served at /login (inline CSS + JS, no bundle needed)."""

LOGIN_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<meta name="theme-color" content="#2A2139" />
<link rel="manifest" href="/manifest.webmanifest" />
<link rel="icon" href="/icon.svg" type="image/svg+xml" />
<link rel="apple-touch-icon" href="/apple-touch-icon.png" />
<meta name="apple-mobile-web-app-capable" content="yes" />
<meta name="mobile-web-app-capable" content="yes" />
<meta name="apple-mobile-web-app-title" content="Comms" />
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
<title>CustomComms</title>
<style>
  :root {
    --bg: #241b2f; --panel: #2a2139; --panel2: #34294f;
    --text: #f6f2ff; --muted: #b9a7d6; --accent: #f92aad; --line: #3b2f57;
  }
  * { box-sizing: border-box; }
  html, body { height: 100%; margin: 0; }
  body {
    background:
      radial-gradient(1200px 600px at 50% -10%, #34294f 0%, transparent 60%),
      var(--bg);
    color: var(--text);
    font: 16px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    display: flex; align-items: center; justify-content: center;
    padding: 24px;
  }
  .card {
    width: 100%; max-width: 380px; background: var(--panel);
    border: 1px solid var(--line); border-radius: 18px; padding: 28px 24px;
    box-shadow: 0 20px 60px rgba(0,0,0,.45);
  }
  h1 { margin: 0 0 4px; font-size: 22px; letter-spacing: .3px; }
  .sub { color: var(--muted); font-size: 14px; margin: 0 0 22px; }
  button {
    width: 100%; border: 0; border-radius: 12px; padding: 14px 16px;
    font-size: 16px; font-weight: 600; cursor: pointer; color: #fff;
    background: linear-gradient(135deg, var(--accent), #b3179f);
    box-shadow: 0 6px 20px rgba(249,42,173,.35);
    transition: transform .08s ease, opacity .2s;
  }
  button:active { transform: translateY(1px); }
  button:disabled { opacity: .5; cursor: default; }
  .ghost {
    background: transparent; color: var(--muted); box-shadow: none;
    border: 1px solid var(--line); font-weight: 500; margin-top: 10px;
  }
  .setup { margin-top: 20px; border-top: 1px solid var(--line); padding-top: 16px; }
  .setup[hidden] { display: none; }
  label { display: block; font-size: 13px; color: var(--muted); margin: 0 0 6px; }
  input {
    width: 100%; padding: 12px 14px; border-radius: 10px; border: 1px solid var(--line);
    background: var(--panel2); color: var(--text); font-size: 15px; margin-bottom: 12px;
  }
  .msg { min-height: 18px; font-size: 13px; margin: 14px 0 0; text-align: center; }
  .err { color: #ff8ad0; }
  .ok { color: #8affc1; }
  a.link { color: var(--accent); text-decoration: none; font-size: 13px; cursor: pointer; }
  .center { text-align: center; margin-top: 14px; }
</style>
</head>
<body>
  <div class="card">
    <h1>CustomComms</h1>
    <p class="sub">Sign in with your passkey.</p>

    <button id="login">Sign in with passkey</button>

    <div class="center"><a class="link" id="toggle-setup">Set up a new passkey</a></div>

    <div class="setup" id="setup" hidden>
      <label for="token">Setup code</label>
      <input id="token" type="password" autocomplete="off" placeholder="One-time setup code" />
      <label for="label">Name this passkey (optional)</label>
      <input id="label" type="text" autocomplete="off" placeholder="e.g. iPhone" />
      <button id="register" class="ghost">Create passkey</button>
    </div>

    <p class="msg" id="msg"></p>
  </div>

<script>
const $ = (id) => document.getElementById(id);
const msg = $("msg");
function say(text, cls) { msg.textContent = text; msg.className = "msg" + (cls ? " " + cls : ""); }

function b64urlToBuf(s) {
  s = s.replace(/-/g, "+").replace(/_/g, "/");
  const pad = "=".repeat((4 - (s.length % 4)) % 4);
  const bin = atob(s + pad);
  const buf = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
  return buf.buffer;
}
function bufToB64url(buf) {
  const bytes = new Uint8Array(buf);
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function serializeRegistration(cred) {
  const r = cred.response;
  const out = {
    id: cred.id,
    rawId: bufToB64url(cred.rawId),
    type: cred.type,
    clientExtensionResults: cred.getClientExtensionResults ? cred.getClientExtensionResults() : {},
    response: {
      clientDataJSON: bufToB64url(r.clientDataJSON),
      attestationObject: bufToB64url(r.attestationObject),
    },
  };
  if (r.getTransports) { try { out.response.transports = r.getTransports(); } catch (e) {} }
  if (cred.authenticatorAttachment) out.authenticatorAttachment = cred.authenticatorAttachment;
  return out;
}
function serializeAuthentication(cred) {
  const r = cred.response;
  return {
    id: cred.id,
    rawId: bufToB64url(cred.rawId),
    type: cred.type,
    clientExtensionResults: cred.getClientExtensionResults ? cred.getClientExtensionResults() : {},
    response: {
      clientDataJSON: bufToB64url(r.clientDataJSON),
      authenticatorData: bufToB64url(r.authenticatorData),
      signature: bufToB64url(r.signature),
      userHandle: r.userHandle ? bufToB64url(r.userHandle) : null,
    },
  };
}

async function doLogin() {
  if (!window.PublicKeyCredential) { say("This browser does not support passkeys.", "err"); return; }
  $("login").disabled = true;
  say("Starting…");
  try {
    const optsRes = await fetch("/auth/login/options", { method: "POST" });
    if (!optsRes.ok) throw new Error((await optsRes.json().catch(() => ({}))).detail || "No passkeys registered yet.");
    const opts = await optsRes.json();
    const publicKey = {
      ...opts,
      challenge: b64urlToBuf(opts.challenge),
      allowCredentials: (opts.allowCredentials || []).map((c) => ({ ...c, id: b64urlToBuf(c.id) })),
    };
    say("Waiting for your passkey…");
    const cred = await navigator.credentials.get({ publicKey });
    const verifyRes = await fetch("/auth/login/verify", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(serializeAuthentication(cred)),
    });
    if (!verifyRes.ok) throw new Error((await verifyRes.json().catch(() => ({}))).detail || "Sign-in failed.");
    say("Welcome back.", "ok");
    window.location.href = "/";
  } catch (e) {
    say(e.message || "Sign-in cancelled.", "err");
    $("login").disabled = false;
  }
}

async function doRegister() {
  if (!window.PublicKeyCredential) { say("This browser does not support passkeys.", "err"); return; }
  const token = $("token").value.trim();
  if (!token) { say("Enter your setup code.", "err"); return; }
  const label = $("label").value.trim() || "passkey";
  $("register").disabled = true;
  say("Starting…");
  try {
    const optsRes = await fetch("/auth/register/options", {
      method: "POST", headers: { "X-Setup-Token": token },
    });
    if (!optsRes.ok) throw new Error((await optsRes.json().catch(() => ({}))).detail || "Setup code rejected.");
    const opts = await optsRes.json();
    const publicKey = {
      ...opts,
      challenge: b64urlToBuf(opts.challenge),
      user: { ...opts.user, id: b64urlToBuf(opts.user.id) },
      excludeCredentials: (opts.excludeCredentials || []).map((c) => ({ ...c, id: b64urlToBuf(c.id) })),
    };
    say("Follow your device's prompt…");
    const cred = await navigator.credentials.create({ publicKey });
    const payload = serializeRegistration(cred);
    payload.label = label;
    const verifyRes = await fetch("/auth/register/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Setup-Token": token },
      body: JSON.stringify(payload),
    });
    if (!verifyRes.ok) throw new Error((await verifyRes.json().catch(() => ({}))).detail || "Could not save passkey.");
    say("Passkey created. Signing you in…", "ok");
    window.location.href = "/";
  } catch (e) {
    say(e.message || "Setup cancelled.", "err");
    $("register").disabled = false;
  }
}

$("login").addEventListener("click", doLogin);
$("register").addEventListener("click", doRegister);
$("toggle-setup").addEventListener("click", () => {
  const s = $("setup");
  s.hidden = !s.hidden;
  if (!s.hidden) $("token").focus();
});

(async () => {
  try {
    const st = await (await fetch("/auth/status")).json();
    if (st.authenticated) { window.location.href = "/"; return; }
    if (!st.has_credentials) {
      // No passkey yet: lead with setup.
      $("login").disabled = true;
      $("setup").hidden = false;
      say("No passkey yet — create one with your setup code.");
    }
  } catch (e) {}
})();
</script>
</body>
</html>
"""
