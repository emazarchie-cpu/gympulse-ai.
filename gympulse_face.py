"""Face at the door, scanned from the member app.

The member agrees (gympulse_door.render_member_consent), then scans their face in the app: a round camera
view with a ring of ticks that fill as they move their head, like setting up Face ID on a phone. The phone
camera can't use the iPhone's own Face ID sensor (Apple keeps that to itself), so this takes a clear,
front-facing photo instead, which is what the Hikvision terminal needs.

The photo is saved as one face_enrolments job (sql/phase82_face_enrol.sql). The gym's door bridge collects
it within seconds, writes it to every Hikvision terminal, and reports back; GymPulse AI deletes the photo
either way. If the gym switched on "Check each face first", the job waits for the gym's approval.
Withdrawing consent queues a removal, and the bridge deletes the face from the terminals.
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone

import streamlit as st

import gympulse_workspaces as gw

MAX_BYTES = 400_000
OPEN = ("waiting", "queued", "sending")

SCAN_HTML = """
<div class="fs">
  <div class="ring">
    <svg class="ticks" viewBox="0 0 300 300" aria-hidden="true"></svg>
    <div class="lens"><video playsinline muted autoplay></video>
      <svg class="tick" viewBox="0 0 48 48" aria-hidden="true"><path d="M13 25l7 7 15-16"/></svg>
    </div>
  </div>
  <p class="msg" role="status">Hold your phone at eye level, then tap start.</p>
  <button class="go" type="button">Start face scan</button>
  <canvas class="cap" width="480" height="480" hidden></canvas>
  <canvas class="small" width="48" height="48" hidden></canvas>
</div>
"""

SCAN_CSS = """
.fs { display:flex; flex-direction:column; align-items:center; gap:14px; padding:6px 0 4px;
      font-family:'Instrument Sans', -apple-system, system-ui, sans-serif; color:#E8ECF4; }
.ring { position:relative; width:min(78vw, 280px); aspect-ratio:1; }
.ticks { position:absolute; inset:0; width:100%; height:100%; }
.ticks line { stroke:#283041; stroke-width:3.2; stroke-linecap:round; transition:stroke .25s; }
.ticks line.on { stroke:#B7F34A; }
.lens { position:absolute; inset:11%; border-radius:50%; overflow:hidden; background:#05070D; }
.lens video { width:100%; height:100%; object-fit:cover; transform:scaleX(-1); display:block; }
.tick { position:absolute; inset:0; margin:auto; width:46%; height:46%; opacity:0; transition:opacity .3s; }
.tick path { fill:none; stroke:#B7F34A; stroke-width:4; stroke-linecap:round; stroke-linejoin:round; }
.fs.done .tick { opacity:1; }
.fs.done video { opacity:.25; }
.msg { margin:0; min-height:44px; max-width:300px; text-align:center; font-size:16px; line-height:1.4; color:#C9D1DE; }
.go { min-height:48px; padding:0 22px; border-radius:14px; border:0; background:#B7F34A; color:#0A0F1C;
      font:600 16px 'Instrument Sans', -apple-system, system-ui, sans-serif; cursor:pointer; }
.go[hidden] { display:none; }
@media (prefers-reduced-motion: reduce) { .ticks line, .tick { transition:none; } }
"""

SCAN_JS = """
export default function(component) {
  const { parentElement, setTriggerValue } = component;
  const root = parentElement.querySelector('.fs');
  if (!root || root.dataset.wired) return;
  root.dataset.wired = '1';
  const N = 72, svg = root.querySelector('.ticks'), ticks = [];
  for (let i = 0; i < N; i++) {
    const a = (i / N) * Math.PI * 2 - Math.PI / 2, c = Math.cos(a), s = Math.sin(a);
    const l = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    l.setAttribute('x1', 150 + c * 131); l.setAttribute('y1', 150 + s * 131);
    l.setAttribute('x2', 150 + c * 146); l.setAttribute('y2', 150 + s * 146);
    svg.appendChild(l); ticks.push(l);
  }
  const video = root.querySelector('video'), msg = root.querySelector('.msg'), go = root.querySelector('.go');
  const cap = root.querySelector('.cap'), small = root.querySelector('.small');
  const sx = small.getContext('2d', { willReadFrequently: true }), cx = cap.getContext('2d');
  let stream = null, phase = 'idle', best = null, bestScore = -1, prev = null, lookStart = 0, moveStart = 0;
  const lit = new Array(N).fill(false);
  const say = (t) => { msg.textContent = t; };
  const stop = () => { if (stream) { stream.getTracks().forEach(t => t.stop()); stream = null; } };

  function square() {
    const w = video.videoWidth, h = video.videoHeight, d = Math.min(w, h);
    return [(w - d) / 2, (h - d) / 2, d];
  }
  function sample() {
    const [x, y, d] = square();
    sx.drawImage(video, x, y, d, d, 0, 0, 48, 48);
    const px = sx.getImageData(0, 0, 48, 48).data, g = new Float32Array(48 * 48);
    let sum = 0;
    for (let i = 0; i < g.length; i++) { g[i] = px[i*4] * .299 + px[i*4+1] * .587 + px[i*4+2] * .114; sum += g[i]; }
    let sharp = 0;
    for (let yy = 12; yy < 36; yy++) for (let xx = 12; xx < 36; xx++) {
      const i = yy * 48 + xx; sharp += Math.abs(4 * g[i] - g[i-1] - g[i+1] - g[i-48] - g[i+48]);
    }
    return { g, light: sum / g.length, sharp };
  }
  function grab() {
    const [x, y, d] = square();
    cx.drawImage(video, x, y, d, d, 0, 0, 480, 480);
    return cap.toDataURL('image/jpeg', 0.86);
  }
  function light(angle) {
    const k = Math.round(((angle + Math.PI / 2 + Math.PI * 4) % (Math.PI * 2)) / (Math.PI * 2) * N) % N;
    for (let j = -4; j <= 4; j++) { const i = (k + j + N) % N; lit[i] = true; ticks[i].classList.add('on'); }
  }
  function finish() {
    phase = 'done'; stop();
    ticks.forEach(t => t.classList.add('on'));
    root.classList.add('done');
    say('Scan complete. Sending your face to the door.');
    setTriggerValue('photo', best);
  }
  function loop(now) {
    if (phase === 'done' || phase === 'idle') return;
    if (video.readyState >= 2) {
      const f = sample();
      if (f.light < 45) {
        say('Too dark. Face a window or a light, then hold still.');
        lookStart = 0; prev = f.g;
      } else if (phase === 'look') {
        let still = 0;
        if (prev) { for (let i = 0; i < f.g.length; i++) still += Math.abs(f.g[i] - prev[i]); still /= f.g.length; }
        if (!lookStart) lookStart = now;
        say('Look straight at the camera and hold still.');
        if (still < 9 && f.sharp > bestScore) { bestScore = f.sharp; best = grab(); }
        if (now - lookStart > 1600 && best) { phase = 'move'; moveStart = now; }
        prev = f.g;
      } else if (phase === 'move') {
        say('Now move your head slowly in a circle.');
        let mx = 0, my = 0, tot = 0;
        for (let yy = 0; yy < 48; yy++) for (let xx = 0; xx < 48; xx++) {
          const i = yy * 48 + xx, d = Math.abs(f.g[i] - prev[i]);
          if (d > 14) { mx += (47 - xx - 23.5) * d; my += (yy - 23.5) * d; tot += d; }
        }
        if (tot > 1500) light(Math.atan2(my, mx));
        prev = f.g;
        const done = lit.filter(Boolean).length / N;
        if (done > 0.85 || (now - moveStart > 9000 && done > 0.5)) { finish(); return; }
      }
    }
    setTimeout(() => requestAnimationFrame(loop), 66);
  }
  go.onclick = async () => {
    go.hidden = true; say('Opening the camera…');
    try {
      stream = await navigator.mediaDevices.getUserMedia(
        { video: { facingMode: 'user', width: { ideal: 720 }, height: { ideal: 720 } }, audio: false });
    } catch (e) {
      go.hidden = false; go.textContent = 'Try again';
      say('The camera didn\\'t open. Allow camera access for this page in your browser settings, then try again.');
      return;
    }
    video.srcObject = stream;
    try { await video.play(); } catch (e) {}
    phase = 'look';
    requestAnimationFrame(loop);
  };
  return () => stop();
}
"""

_scanner = None


def scanner(key):
    """Mount the Face ID-style scanner. Returns the JPEG data URL once a scan finishes, else None."""
    global _scanner
    if _scanner is None:
        _scanner = st.components.v2.component("gympulse_face_scan", html=SCAN_HTML, css=SCAN_CSS, js=SCAN_JS)
    result = _scanner(key=key, on_photo_change=lambda: None)
    return getattr(result, "photo", None)


def _iso():
    return datetime.now(timezone.utc).isoformat()


def photo_bytes(data_url):
    """The JPEG bytes from the scanner's data URL, or None if it isn't a usable photo."""
    try:
        head, b64 = str(data_url).split(",", 1)
        if "image/jpeg" not in head:
            return None
        raw = base64.b64decode(b64, validate=True)
    except Exception:
        return None
    if not raw.startswith(b"\xff\xd8") or not 5_000 < len(raw) <= MAX_BYTES:
        return None
    return raw


def door_ready(client, gym_id, now=None):
    """True when the gym's door bridge has checked in within a day, so a scan has somewhere to go."""
    try:
        rows = client.table("door_config").select("bridge_seen_at").eq("gym_id", gym_id).limit(1).execute().data or []
        seen = datetime.fromisoformat(str(rows[0]["bridge_seen_at"]).replace("Z", "+00:00"))
    except Exception:
        return False
    return (now or datetime.now(timezone.utc)) - seen < timedelta(days=1)


def purge_stale(client, gym_id, now=None):
    """Delete photos that never reached the door: 1 day for sending, 7 days waiting for the gym."""
    now = now or datetime.now(timezone.utc)
    stamp = now.isoformat()
    for statuses, age in ((["queued", "sending"], timedelta(days=1)), (["waiting"], timedelta(days=7))):
        try:
            (client.table("face_enrolments")
             .update({"status": "cancelled", "photo": None, "note": "Not sent in time, photo deleted",
                      "updated_at": stamp})
             .eq("gym_id", gym_id).eq("kind", "add").in_("status", statuses)
             .lt("created_at", (now - age).isoformat()).execute())
        except Exception:
            pass


def latest(client, member_id):
    rows = (client.table("face_enrolments").select("id, kind, status, note, created_at, done_at")
            .eq("member_id", member_id).order("created_at", desc=True).limit(1).execute().data or [])
    return rows[0] if rows else None


def needs_approval(client, gym_id):
    try:
        rows = client.table("door_config").select("face_approval").eq("gym_id", gym_id).limit(1).execute().data or []
        return bool(rows and rows[0].get("face_approval"))
    except Exception:
        return False


def save_scan(client, gym_id, member_id, raw):
    """Replace any unsent scan with this one. Returns the new status ('waiting' or 'queued')."""
    purge_stale(client, gym_id)
    stamp = _iso()
    (client.table("face_enrolments").update({"status": "cancelled", "photo": None, "updated_at": stamp})
     .eq("member_id", member_id).eq("kind", "add").in_("status", ["waiting", "queued", "failed"]).execute())
    status = "waiting" if needs_approval(client, gym_id) else "queued"
    client.table("face_enrolments").insert({
        "gym_id": gym_id, "member_id": member_id, "kind": "add", "status": status,
        "photo": base64.b64encode(raw).decode("ascii")}).execute()
    return status


def queue_removal(client, gym_id, member_id):
    """Consent withdrawn: drop any unsent scan and have the bridge delete the face from the terminals."""
    stamp = _iso()
    (client.table("face_enrolments").update({"status": "cancelled", "photo": None, "updated_at": stamp})
     .eq("member_id", member_id).eq("kind", "add").in_("status", list(OPEN) + ["failed"]).execute())
    client.table("face_enrolments").insert({"gym_id": gym_id, "member_id": member_id, "kind": "remove",
                                            "status": "queued"}).execute()


def _day(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(gw.APP_TZ).strftime("%-d %b")
    except Exception:
        return ""


def member_line(job):
    """(text, tone, can_scan) for the member's latest scan."""
    if not job or job.get("kind") == "remove" or job.get("status") == "cancelled":
        return None, None, True
    s = job.get("status")
    if s == "on_door":
        return f"Your face opens the door. Scanned {_day(job.get('done_at') or job.get('created_at'))}.", "ok", True
    if s == "waiting":
        return "The gym will check your scan, then it goes to the door.", "wait", False
    if s in ("queued", "sending"):
        return "Sending your face to the door. This usually takes under a minute.", "wait", False
    if s == "rejected":
        return "The gym asked you to scan again. Face the camera in good light.", "bad", True
    return ("The door couldn't read your face from that scan. Scan again facing the camera in good light."
            + (f" ({job['note']})" if job.get("note") else "")), "bad", True


def render_member(sc, m):
    """Under "Face or fingerprint at the door", once the member has agreed."""
    try:
        job = latest(sc, m["id"])
    except Exception:
        st.caption("Face scanning isn't switched on for your gym yet. Ask the front desk.")
        return
    text, tone, can_scan = member_line(job)
    if can_scan and not door_ready(sc, m["gym_id"]):
        st.caption("Face scanning from the app isn't ready at your gym yet. Ask the front desk to add your face.")
        return
    flash = st.session_state.pop("face_flash", None)
    if flash:
        st.success(flash)
    elif text:
        (st.success if tone == "ok" else st.info if tone == "wait" else st.warning)(text)
    if not can_scan:
        if st.button("Check again", key="face_refresh", use_container_width=True):
            st.rerun()
        return
    label = "Scan my face again" if job and job.get("status") == "on_door" else "Scan my face"
    if not st.toggle(label, key=f"face_open_{st.session_state.get('face_round', 0)}"):
        return
    photo = scanner(key="face_scan")
    if photo:
        raw = photo_bytes(photo)
        if not raw:
            st.warning("That scan didn't work. Try again in good light.")
            return
        status = save_scan(sc, m["gym_id"], m["id"], raw)
        st.session_state["face_round"] = st.session_state.get("face_round", 0) + 1   # closes the scanner
        st.session_state["face_flash"] = ("Scan saved. The gym will check it, then it goes to the door."
                                          if status == "waiting" else
                                          "Scan saved. Your face will open the door within a minute or two.")
        st.rerun()


# ------------------------------------------------------------------ the gym's side (Door access page)
STATUS = {"waiting": "Waiting for you", "queued": "Sending", "sending": "Sending", "on_door": "On the door",
          "failed": "Scan again", "rejected": "Rejected", "removed": "Removed", "cancelled": "Replaced"}


def render_gym(supabase, gym_id):
    st.markdown("#### Faces from the member app")
    st.caption("Members who agreed can scan their face in the member app. It goes straight to your door terminal, "
               "and GymPulse AI deletes the photo as soon as the terminal has it. Needs the latest bridge "
               "program on the gym computer.")
    try:
        rows = (supabase.table("face_enrolments").select("id, member_id, kind, status, note, created_at, photo")
                .eq("gym_id", gym_id).order("created_at", desc=True).limit(60).execute().data or [])
        cfg = (supabase.table("door_config").select("face_approval").eq("gym_id", gym_id)
               .limit(1).execute().data or [{}])[0]
    except Exception:
        st.info("Face scanning needs one database update (sql/phase82_face_enrol.sql).")
        return
    purge_stale(supabase, gym_id)
    approve = st.toggle("Check each face before it goes to the door", value=bool(cfg.get("face_approval")),
                        key="face_approval",
                        help="Stops a member scanning someone else's face to share their membership. You see "
                             "each scan once and approve it.")
    if approve != bool(cfg.get("face_approval")):
        supabase.table("door_config").upsert({"gym_id": gym_id, "face_approval": approve},
                                             on_conflict="gym_id").execute()
        st.rerun()
    ids = list({r["member_id"] for r in rows})
    names = {}
    if ids:
        for r in supabase.table("members").select("id, full_name").in_("id", ids).execute().data or []:
            names[r["id"]] = gw._text(r.get("full_name"), "Member")
    waiting = [r for r in rows if r["status"] == "waiting" and r.get("photo")]
    for r in waiting:
        with st.container(border=True):
            a, b = st.columns([1, 2])
            a.image(base64.b64decode(r["photo"]), width=140)
            b.markdown(f"**{names.get(r['member_id'], 'Member')}** scanned their face on {_day(r['created_at'])}.")
            b.caption("Approve only if this is the member.")
            c1, c2 = b.columns(2)
            if c1.button("Approve", key=f"face_ok_{r['id']}", type="primary", use_container_width=True):
                supabase.table("face_enrolments").update({"status": "queued", "updated_at": _iso()}) \
                    .eq("id", r["id"]).eq("gym_id", gym_id).execute()
                st.rerun()
            if c2.button("Reject", key=f"face_no_{r['id']}", use_container_width=True):
                supabase.table("face_enrolments").update({"status": "rejected", "photo": None, "updated_at": _iso()}) \
                    .eq("id", r["id"]).eq("gym_id", gym_id).execute()
                st.rerun()
    shown = [r for r in rows if r["status"] != "cancelled"][:20]
    if shown:
        gw.table([{"Member": names.get(r["member_id"], "Member"),
                   "What": "Remove face" if r["kind"] == "remove" else "Add face",
                   "Status": STATUS.get(r["status"], r["status"]),
                   "When": _day(r["created_at"]), "Note": r.get("note") or ""} for r in shown],
                 pills={"Status": {"On the door": "lime", "Removed": "grey", "Sending": "cyan",
                                   "Waiting for you": "amber", "Scan again": "red", "Rejected": "red"}},
                 wide=("Note",))
    else:
        st.caption("No face scans yet.")
