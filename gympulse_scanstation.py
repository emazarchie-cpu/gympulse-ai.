"""GymPulse AI · Connected QR Door Station: an optional door-access reader, not a manual attendance kiosk.

The owner opens Settings → Door access devices → Connected QR Door Station on the tablet once. Its front camera
reads the member's live code and sends it through the same door-access decision as the Hikvision terminals.
Membership expiry, balances, door rules and branch access are enforced before the door opens. The visit is
recorded as part of the access event. The live code is a hardware-connected door credential, not a standalone
attendance check-in method.

The gym's door link key reaches the tablet in the page address after '#' (never sent to the server) and is kept in
the tablet's browser storage, like the key in a door terminal.
"""
import json
import os

import streamlit as st

import gympulse_workspaces as gw

_JS = None


def _jsqr():
    global _JS
    if _JS is None:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "js", "jsQR.js"),
                      encoding="utf-8") as f:
                _JS = f.read()
        except OSError:
            _JS = ""
    return _JS


def endpoint():
    url = os.environ.get("SUPABASE_URL", "") or str(st.secrets.get("SUPABASE_URL", "") if hasattr(st, "secrets") else "")
    return url.rstrip("/") + "/functions/v1/door-access"


def station_link(device_key):
    return f"{gw.APP_URL}/?scan=1#k={device_key}"


def render():
    """The full-screen station (?scan=1)."""
    import streamlit.components.v1 as components
    st.markdown("<style>header,footer,[data-testid='stSidebar'],[data-testid='stToolbar']{display:none!important}"
                ".block-container{padding:0!important;max-width:100%!important}</style>", unsafe_allow_html=True)
    cfg = json.dumps({"url": endpoint()})
    html = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:#0B1020;color:#F4F7FB;font-family:'Instrument Sans',system-ui,sans-serif}
.wrap{display:grid;grid-template-rows:auto 1fr auto;height:100vh;padding:18px;box-sizing:border-box;gap:14px}
h1{margin:0;font-size:22px;font-weight:600} p{margin:4px 0 0;color:#93A1B8;font-size:15px}
.cam{position:relative;border-radius:20px;overflow:hidden;background:#000}
video{width:100%;height:100%;object-fit:cover;transform:scaleX(-1)}
.frame{position:absolute;inset:18%;border:3px solid rgba(183,243,74,.9);border-radius:18px}
.res{border-radius:18px;padding:22px;text-align:center;font-size:30px;font-weight:600;min-height:44px;background:#141D33}
.res.ok{background:#B7F34A;color:#0A0F1E} .res.no{background:#E5484D;color:#fff} .res small{display:block;font-size:17px;font-weight:500;margin-top:6px}
.pop{position:fixed;inset:0;display:none;flex-direction:column;align-items:center;justify-content:center;text-align:center;
  padding:30px;z-index:5;gap:14px} .pop.show{display:flex}
.pop.ok{background:#B7F34A;color:#0A0F1E} .pop.no{background:#E5484D;color:#fff}
.pop svg{width:120px;height:120px} .pop .n{font-size:44px;font-weight:600;line-height:1.1}
.pop .m{font-size:22px;font-weight:500;max-width:90%} .pop .t{font-size:18px;opacity:.75}
.setup{padding:30px;text-align:center} input{font-size:18px;padding:12px;border-radius:12px;border:1px solid #333;width:80%;background:#10172A;color:#fff}
button{font-size:18px;padding:12px 20px;border-radius:12px;border:0;background:#B7F34A;color:#0A0F1E;font-weight:600;margin-top:12px}
</style></head><body><div class="wrap" id="app"></div>
<script>__GP_JSQR__</script><script>
const C = __GP_CFG__, app = document.getElementById('app');
let key = null;
try { const h = window.parent.location.hash.match(/k=([A-Za-z0-9_-]+)/); if (h) { localStorage.setItem('gp_scan_key', h[1]);
      window.parent.history.replaceState(null, '', window.parent.location.pathname + window.parent.location.search); } } catch (e) {}
try { key = localStorage.getItem('gp_scan_key'); } catch (e) {}
if (!key) {
  app.innerHTML = '<div class="setup"><h1>Set up this Scan Station</h1><p>Open it from GymPulse AI: Settings, Door access devices, Connected QR Door Station, on this tablet.</p></div>';
} else {
  app.innerHTML = '<div><h1>Check in here</h1><p>Open your member app and hold the live QR code up to the camera.</p></div>' +
    '<div class="cam"><video id="v" playsinline muted></video><div class="frame"></div></div><div class="res" id="r">Ready</div>';
  const pop = document.createElement('div'); pop.className = 'pop'; document.body.appendChild(pop);
  const TICK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M7.5 12.5l3 3 6-6.5"/></svg>';
  const CROSS = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><circle cx="12" cy="12" r="10"/><path d="M9 9l6 6M15 9l-6 6"/></svg>';
  function popup(ok, big, msg) {
    const t = new Date().toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'});
    pop.className = 'pop show ' + (ok ? 'ok' : 'no');
    pop.innerHTML = (ok ? TICK : CROSS) + '<div class="n">' + big + '</div><div class="m">' + msg + '</div><div class="t">' + t + '</div>';
    try { navigator.vibrate && navigator.vibrate(ok ? 120 : [80, 60, 80]); } catch (e) {}
    setTimeout(() => { pop.className = 'pop'; }, 3200);
  }
  const v = document.getElementById('v'), r = document.getElementById('r');
  const cv = document.createElement('canvas'), cx = cv.getContext('2d', {willReadFrequently: true});
  let busy = false, last = '', lastAt = 0;
  function show(cls, big, small) { r.className = 'res ' + cls; r.innerHTML = big + (small ? '<small>' + small + '</small>' : ''); }
  // ---- offline: a copy of the member list (code, name, paid-until with the door rules applied), every 5 minutes
  const enc = new TextEncoder();
  async function hmacHex(k, msg) {
    const ck = await crypto.subtle.importKey('raw', enc.encode(k), {name: 'HMAC', hash: 'SHA-256'}, false, ['sign']);
    const sig = await crypto.subtle.sign('HMAC', ck, enc.encode(msg));
    return Array.from(new Uint8Array(sig)).map(b => b.toString(16).padStart(2, '0')).join('');
  }
  async function syncRoster() {
    try {
      const j = await (await fetch(C.url + '?key=' + encodeURIComponent(key) + '&action=roster', {signal: AbortSignal.timeout(15000)})).json();
      if (j && j.ok && j.members) {
        const map = {}; j.members.forEach(x => { map[x.code] = [x.name, x.until, x.reason]; });
        localStorage.setItem('gp_roster', JSON.stringify({at: Date.now(), m: map}));
      }
    } catch (e) {}
  }
  function lagosToday() { return new Date(Date.now() + 3600e3).toISOString().slice(0, 10); }
  async function offlineCheck(raw) {
    const c = String(raw).toUpperCase().replace(/[^A-Z0-9]/g, '');
    if (!(c.length === 23 && 'LP'.includes(c[0]) && /^[0-9]{8}$/.test(c.slice(9, 17))))
      return {allow: false, reason: 'Use the live code in your member app'};
    const mem = c.slice(1, 9), win = c.slice(9, 17);
    if (Math.abs(parseInt(win, 10) - Math.floor(Date.now() / 30000)) > 2)
      return {allow: false, reason: 'Old or copied code: open the member app for a fresh one'};
    const k = c[0] === 'P' ? await hmacHex(key, 'P' + mem) : key;
    if ((await hmacHex(k, mem + win)).slice(0, 6).toUpperCase() !== c.slice(17))
      return {allow: false, reason: 'Old or copied code: open the member app for a fresh one'};
    let ro = null; try { ro = JSON.parse(localStorage.getItem('gp_roster') || 'null'); } catch (e) {}
    const row = ro && ro.m && ro.m[mem];
    if (!row) return {allow: false, reason: 'Not on the member list on this tablet'};
    if (!row[1] || row[1] < lagosToday()) return {allow: false, reason: row[2] || 'No active membership', name: row[0]};
    queue({code: mem, door: 'Scan Station', allowed: true, at: new Date().toISOString()});
    return {allow: true, name: row[0], reason: 'Offline: will sync when the internet is back'};
  }
  function queue(ev) {
    let q = []; try { q = JSON.parse(localStorage.getItem('gp_queue') || '[]'); } catch (e) {}
    q.push(ev); localStorage.setItem('gp_queue', JSON.stringify(q.slice(-5000)));
  }
  async function flush() {
    let q = []; try { q = JSON.parse(localStorage.getItem('gp_queue') || '[]'); } catch (e) {}
    if (!q.length) return;
    try {
      const r = await fetch(C.url + '?key=' + encodeURIComponent(key) + '&action=record', {method: 'POST',
        headers: {'content-type': 'application/json'}, body: JSON.stringify({events: q}), signal: AbortSignal.timeout(15000)});
      if (r.ok) localStorage.setItem('gp_queue', '[]');
    } catch (e) {}
  }
  syncRoster(); setInterval(syncRoster, 300000); setInterval(flush, 30000);

  async function check(code) {
    busy = true; show('', 'Checking…');
    try {
      const u = C.url + '?key=' + encodeURIComponent(key) + '&code=' + encodeURIComponent(code) + '&door=' + encodeURIComponent('Scan Station');
      let j;
      try { j = await (await fetch(u, {signal: AbortSignal.timeout(5000)})).json(); }
      catch (netErr) { j = await offlineCheck(code); }      // no internet: decide on the tablet
      const first = j.name ? String(j.name).split(' ')[0] : '';
      if (j.allow) {
        const msg = (j.opened ? 'Door open. ' : j.bridge ? 'Door opening. ' : '') + 'You\\'re checked in.' + (j.reason && j.reason !== 'Membership active' ? ' ' + j.reason : '');
        show('ok', 'Welcome' + (first ? ', ' + first : '') + '!', msg); popup(true, 'Welcome' + (first ? ', ' + first : '') + '!', msg);
      } else {
        const why = j.reason || j.error || 'Not recognised';
        show('no', 'Please see the front desk', why); popup(false, 'Please see the front desk', why);
      }
    } catch (e) { show('no', 'No connection', 'Please check in at the front desk.'); }
    setTimeout(() => { busy = false; show('', 'Ready'); }, 3500);
  }
  function tick() {
    if (!busy && v.readyState === v.HAVE_ENOUGH_DATA) {
      cv.width = v.videoWidth; cv.height = v.videoHeight; cx.drawImage(v, 0, 0);
      const d = cx.getImageData(0, 0, cv.width, cv.height), q = jsQR(d.data, d.width, d.height, {inversionAttempts: 'attemptBoth'});
      if (q && q.data && (q.data !== last || Date.now() - lastAt > 8000)) { last = q.data; lastAt = Date.now(); check(q.data); }
    }
    requestAnimationFrame(tick);
  }
  navigator.mediaDevices.getUserMedia({video: {facingMode: 'user', width: {ideal: 1280}}, audio: false})
    .then(s => { v.srcObject = s; v.play(); requestAnimationFrame(tick); })
    .catch(() => show('no', 'Camera blocked', 'Allow the camera for this page in the browser settings.'));
}
</script></body></html>""".replace("__GP_CFG__", cfg).replace("__GP_JSQR__", _jsqr())
    components.html(html, height=900, scrolling=False)


def render_setup(supabase, gym_id):
    """Settings → Door access devices: configure an optional QR-based door reader."""
    st.markdown("**Connected QR Door Station (optional)**")
    st.caption("For gyms that want a QR-based door reader as an additional access method, place a tablet or spare phone on a stand at the entrance. "
               "Members hold up the live door credential in their member app (it changes every 30 seconds, so saved "
               "pictures and screenshots are refused). The same membership, balance, plan and branch-access rules "
               "as the other door readers apply; authorised entry is recorded.")
    st.caption("When connected to the Hikvision door bridge, the station follows the same door rules and opens the lock within about 2 "
               "seconds of a green scan, alongside face, fingerprint and card. Without one, add a smart relay's link as "
               "the Door opener link below.")
    st.caption("No internet? With the door bridge, an Android tablet on the gym's Wi-Fi can use the bridge's own "
               "Scan Station page. It follows the same rules offline and opens the door. See Door access, Hikvision.")
    if st.session_state.get("role") == "staff":
        st.caption("Ask the owner to set it up: the link contains your gym's door key.")
        return
    try:
        key = (supabase.table("gyms").select("device_key").eq("id", gym_id).limit(1).execute().data or [{}])[0].get("device_key")
    except Exception:
        key = None
    if not key:
        st.caption("Switch on door access first (Door access, below), then come back here.")
        return
    with st.popover("Open the Scan Station link", icon=":material/qr_code_scanner:"):
        st.caption("Open this link on the tablet itself, once, and allow the camera. Keep it private: it lets a device "
                   "request door access and record entries for your gym.")
        st.code(station_link(key), language=None)
