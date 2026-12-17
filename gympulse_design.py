"""GYMPULSE AI design system v2.

One extra style layer that sits on top of the existing styles in app.py and
gympulse_workspaces.py, plus the public landing page. The palette stays the
same (deep navy, lime, cyan); surfaces, type and spacing are modernised.
"""
import streamlit as st
import html
import json

LIME, CYAN, NAVY = "#B7F34A", "#35D6ED", "#0B1020"

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700&family=Inter:wght@400;500;600;700;800&display=swap');

:root {
    --gp-bg: #0A0F1E; --gp-s1: #10172A; --gp-s2: #141D33; --gp-s3: #1A2540;
    --gp-line: rgba(255,255,255,0.08); --gp-line-2: rgba(255,255,255,0.16);
    --gp-text: #F4F7FB; --gp-muted: #93A1B8; --gp-dim: #6B7A93;
    --gp-lime: #B7F34A; --gp-cyan: #35D6ED; --gp-red: #FF6B6B; --gp-amber: #FFC44D;
    --gp-grad: linear-gradient(100deg, #B7F34A 0%, #35D6ED 100%);
    --gp-display: 'Space Grotesk', 'Inter', sans-serif;
    --gp-r: 18px;
}

/* ---------- canvas ---------- */
html body .stApp {
    background:
      radial-gradient(1100px 520px at 12% -8%, rgba(183,243,74,0.07), transparent 60%),
      radial-gradient(900px 480px at 95% 0%, rgba(53,214,237,0.07), transparent 60%),
      var(--gp-bg) !important;
}
html body .block-container { max-width: 1280px; }

/* ---------- type ---------- */
html body .pg-title, html body .lx-h1, html body .lx-h2, html body .cc-hello,
html body .kpi-value, html body .cc-kpi-value, html body .archie-name {
    font-family: var(--gp-display) !important;
}
html body .pg-title { font-size: 30px; letter-spacing: -0.8px; }
html body .pg-eyebrow { color: var(--gp-lime); letter-spacing: 1.6px; font-weight: 700; }
html body .section-label {
    display: flex; align-items: center; gap: 10px;
    color: var(--gp-muted); font-weight: 700; letter-spacing: 1.4px;
}
html body .section-label::before {
    content: ""; width: 14px; height: 3px; border-radius: 3px; background: var(--gp-grad);
}

/* ---------- surfaces ---------- */
html body .kpi {
    background: linear-gradient(180deg, rgba(255,255,255,0.035), rgba(255,255,255,0.01)), var(--gp-s1);
    border: 1px solid var(--gp-line); border-radius: var(--gp-r);
    padding: 18px 18px 16px 18px; box-shadow: 0 1px 0 rgba(255,255,255,0.04) inset;
}
html body .kpi::before {
    width: auto; height: 2px; left: 18px; right: 18px; top: 0; bottom: auto;
    border-radius: 0 0 3px 3px; opacity: .9;
}
html body .kpi-label { color: var(--gp-muted); text-transform: uppercase; letter-spacing: 1px; }
html body .kpi-value { font-size: 28px; font-weight: 700; color: var(--gp-text); }

html body [data-testid="stVerticalBlock"]:is([class*="st-key-card_"], [class*="st-key-cc_"]) {
    background: linear-gradient(180deg, rgba(255,255,255,0.03), rgba(255,255,255,0.008)), var(--gp-s1) !important;
    border: 1px solid var(--gp-line) !important; border-radius: var(--gp-r) !important;
}
html body [data-testid="stExpander"] details {
    border-radius: 14px !important; border-color: var(--gp-line) !important;
    background: var(--gp-s1) !important;
}

/* ---------- buttons ---------- */
html body button[kind="primary"], html body button[kind="primaryFormSubmit"] {
    background: var(--gp-grad) !important; color: #0A0F1E !important; border: 0 !important;
    font-weight: 700 !important; border-radius: 12px !important;
    box-shadow: 0 6px 22px -12px rgba(183,243,74,0.8) !important;
}
html body button[kind="primary"] *, html body button[kind="primaryFormSubmit"] * {
    color: #0A0F1E !important; font-weight: 700 !important;
}
html body button[kind="primary"]:hover, html body button[kind="primaryFormSubmit"]:hover {
    filter: brightness(1.07); transform: translateY(-1px);
}
html body button[kind="secondary"] { border-radius: 12px !important; }
/* secondary buttons: a soft lime tint when hovered or tapped (iPhone keeps the tapped look), never a solid
   lime block with white text on it */
html body .stApp :is(button[kind="secondary"], button[kind="secondaryFormSubmit"]):is(:hover, :focus-visible, :active) {
    background: rgba(183,243,74,0.10) !important; border-color: rgba(183,243,74,0.55) !important;
}
html body .stApp :is(button[kind="secondary"], button[kind="secondaryFormSubmit"]):is(:hover, :focus-visible, :active) * {
    color: var(--gp-text, #F4F7FB) !important;
}

/* ---------- inputs ---------- */
html body [data-baseweb="input"], html body [data-baseweb="select"] > div,
html body [data-baseweb="textarea"], html body [data-testid="stTextInputRootElement"],
html body [data-testid="stTextAreaRootElement"], html body [data-testid="stNumberInputContainer"],
html body [data-testid="stDateInputField"] {
    border-radius: 12px !important; background: #0C1324 !important;
    border: 1px solid var(--gp-line-2) !important;
}
html body [data-baseweb="input"] input, html body [data-baseweb="textarea"] textarea {
    background: transparent !important; color: var(--gp-text) !important;
}
html body [data-baseweb="input"]:focus-within, html body [data-baseweb="textarea"]:focus-within,
html body [data-testid="stTextInputRootElement"]:focus-within, html body [data-testid="stTextAreaRootElement"]:focus-within,
html body [data-testid="stNumberInputContainer"]:focus-within {
    border-color: rgba(183,243,74,0.6) !important; box-shadow: 0 0 0 3px rgba(183,243,74,0.15) !important;
}
.lx-card p, .lx-card h4 { margin-bottom: 0 !important; }

/* ---------- top bar ---------- */
html body .st-key-top_nav { border-bottom: 1px solid var(--gp-line) !important; }
html body .st-key-top_nav [data-testid="stRadioOption"] > div > div:first-child:not([data-testid]) { display: none !important; }
html body .st-key-top_nav div[role="radiogroup"] { gap: 2px !important; flex-wrap: nowrap !important; }
html body .st-key-top_nav div[role="radiogroup"] label { padding: 7px 12px !important; border-radius: 10px !important; }
html body .st-key-top_nav [data-testid="stRadioOption"][data-selected="true"] {
    background: rgba(183,243,74,0.12) !important; box-shadow: inset 0 0 0 1px rgba(183,243,74,0.35);
}
html body .st-key-top_nav div[role="radiogroup"] label p { font-weight: 600 !important; font-size: 13.5px !important; white-space: nowrap; }
html body .nav-tagline { display: none !important; }

/* ---------- member rows: name reads like a link, left aligned ---------- */
html body [class*="st-key-mrow_"] button, html body [class*="st-key-cc_w_"] button {
    justify-content: flex-start !important; text-align: left !important; padding-left: 0 !important;
    background: transparent !important; border: 0 !important; box-shadow: none !important; min-height: 30px !important;
}
html body [class*="st-key-mrow_"] button p, html body [class*="st-key-cc_w_"] button p {
    font-weight: 700 !important; font-size: 15px !important; color: var(--gp-text) !important; text-align: left !important;
}
html body [class*="st-key-mrow_"] button:hover p, html body [class*="st-key-cc_w_"] button:hover p { color: var(--gp-lime) !important; }
html body [class*="st-key-mrow_"] button > div, html body [class*="st-key-mrow_"] button span,
html body [class*="st-key-cc_w_"] button > div { justify-content: flex-start !important; width: 100%; }
html body [class*="st-key-mrow_"] [data-testid="stMarkdownContainer"] { text-align: left !important; width: 100%; }
html body .why { text-align: left !important; }

/* ---------- chips ---------- */
html body .chip { border-radius: 999px; }
.gp-tag { display: inline-flex; align-items: center; gap: 5px; font-size: 10.5px; font-weight: 700;
    letter-spacing: .6px; text-transform: uppercase; padding: 3px 8px; border-radius: 999px;
    border: 1px solid var(--gp-line-2); color: var(--gp-muted); white-space: nowrap; }
.gp-tag.ok { color: var(--gp-lime); border-color: rgba(183,243,74,0.35); background: rgba(183,243,74,0.08); }
.gp-tag.est { color: var(--gp-amber); border-color: rgba(255,196,77,0.35); background: rgba(255,196,77,0.07); }
.gp-tag.live::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: var(--gp-lime);
    box-shadow: 0 0 0 3px rgba(183,243,74,0.2); }

/* =====================================================================
   Retention command centre (dashboard)
   ===================================================================== */
.cc-hero { position: relative; overflow: hidden; border-radius: 22px; padding: 26px 28px;
    border: 1px solid var(--gp-line);
    background: radial-gradient(600px 220px at 85% 0%, rgba(53,214,237,0.14), transparent 70%),
                radial-gradient(500px 240px at 0% 100%, rgba(183,243,74,0.12), transparent 70%), var(--gp-s1);
    margin-bottom: 18px; }
.cc-hero-top { display: flex; justify-content: space-between; gap: 16px; flex-wrap: wrap; align-items: flex-start; }
.cc-eyebrow { color: var(--gp-lime); font-size: 11px; font-weight: 700; letter-spacing: 1.6px; text-transform: uppercase; }
.cc-hello { font-size: 30px; font-weight: 700; letter-spacing: -0.8px; color: var(--gp-text); margin: 6px 0 4px; line-height: 1.15; }
.cc-sub { color: var(--gp-muted); font-size: 14.5px; line-height: 1.6; max-width: 640px; }
.cc-sub b { color: var(--gp-text); }
.cc-meta { display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }
.cc-pulse { position: absolute; left: 0; right: 0; bottom: -2px; height: 46px; opacity: .35; pointer-events: none; }

.cc-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 0 0 6px; }
.cc-kpi { position: relative; border-radius: var(--gp-r); padding: 16px 18px; border: 1px solid var(--gp-line);
    background: linear-gradient(180deg, rgba(255,255,255,0.035), rgba(255,255,255,0.01)), var(--gp-s1); min-width: 0; }
.cc-kpi::before { content: ""; position: absolute; left: 18px; right: 18px; top: 0; height: 2px;
    background: var(--tone); border-radius: 0 0 3px 3px; }
.cc-kpi-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.cc-kpi-label { font-size: 11px; font-weight: 700; letter-spacing: 1px; text-transform: uppercase; color: var(--gp-muted); }
.cc-kpi-value { font-size: 28px; font-weight: 700; letter-spacing: -0.8px; color: var(--gp-text); margin: 8px 0 2px; line-height: 1.1; }
.cc-kpi-value small { font-size: 14px; color: var(--gp-muted); font-weight: 600; margin-left: 4px; letter-spacing: 0; }
.cc-kpi-hint { font-size: 12.5px; color: var(--gp-muted); line-height: 1.45; }

.cc-loop { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0; border-radius: var(--gp-r);
    border: 1px solid var(--gp-line); background: var(--gp-s1); overflow: hidden; }
.cc-step { padding: 16px 18px; position: relative; min-width: 0; }
.cc-step + .cc-step { border-left: 1px solid var(--gp-line); }
.cc-step-n { font-size: 11px; font-weight: 700; letter-spacing: 1.2px; color: var(--gp-dim); text-transform: uppercase; }
.cc-step-v { font-family: var(--gp-display); font-size: 26px; font-weight: 700; color: var(--gp-text); margin: 6px 0 2px; }
.cc-step-l { font-size: 12.5px; color: var(--gp-muted); line-height: 1.4; }
.cc-step-bar { height: 4px; border-radius: 4px; background: rgba(255,255,255,0.06); margin-top: 10px; overflow: hidden; }
.cc-step-bar span { display: block; height: 100%; background: var(--gp-grad); border-radius: 4px; }

.cc-pri-name { font-weight: 700; color: var(--gp-text); font-size: 15px; }
.cc-story { display: grid; grid-template-columns: 64px minmax(0, 1fr); gap: 3px 10px; font-size: 13px; line-height: 1.5; margin-top: 6px; }
.cc-story dt { color: var(--gp-dim); font-weight: 700; font-size: 10.5px; letter-spacing: .8px; text-transform: uppercase; padding-top: 2px; }
.cc-story dd { margin: 0 !important; color: #C9D3E3; font-size: 13.5px !important; line-height: 1.5 !important; }
.cc-story dd b { color: var(--gp-lime); font-weight: 700; }
.cc-chips { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 2px; }

.cc-brief { border-radius: var(--gp-r); padding: 18px 18px 14px; border: 1px solid rgba(183,243,74,0.25);
    background: radial-gradient(380px 160px at 100% 0%, rgba(53,214,237,0.16), transparent 70%),
                linear-gradient(180deg, rgba(183,243,74,0.08), rgba(183,243,74,0.02)), var(--gp-s1); }
.cc-brief-head { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
.cc-brief-orb { width: 34px; height: 34px; border-radius: 50%; flex-shrink: 0;
    background: radial-gradient(circle at 35% 30%, #F4FFD6, #B7F34A 40%, #1E9E55); box-shadow: 0 0 0 4px rgba(183,243,74,0.14); }
.cc-brief-title { font-weight: 700; color: var(--gp-text); font-size: 15px; }
.cc-brief-sub { font-size: 11.5px; color: var(--gp-muted); }
.cc-brief ul { margin: 0; padding-left: 18px; }
.cc-brief li { color: #D5DEEC; font-size: 13.5px; line-height: 1.55; margin-bottom: 6px; }
.cc-brief li b { color: var(--gp-text); }
.cc-brief-foot { font-size: 11px; color: var(--gp-dim); margin-top: 8px; }

.cc-play { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(0, 2fr) 64px; gap: 10px; align-items: center;
    padding: 9px 0; border-bottom: 1px dashed var(--gp-line); font-size: 13px; }
.cc-play:last-child { border-bottom: 0; }
.cc-play-name { color: var(--gp-text); font-weight: 600; }
.cc-play-bar { height: 8px; border-radius: 8px; background: rgba(255,255,255,0.06); overflow: hidden; }
.cc-play-bar span { display: block; height: 100%; background: var(--gp-grad); }
.cc-play-rate { text-align: right; color: var(--gp-muted); font-weight: 600; font-variant-numeric: tabular-nums; }
.cc-empty { color: var(--gp-muted); font-size: 13.5px; line-height: 1.6; padding: 6px 0; }

@media (max-width: 900px) {
    .cc-kpis, .cc-loop { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .cc-step:nth-child(3) { border-left: 0; }
    .cc-step:nth-child(n+3) { border-top: 1px solid var(--gp-line); }
    .cc-hello { font-size: 24px; }
    .cc-hero { padding: 20px; }
    .cc-meta { justify-content: flex-start; }
}

/* =====================================================================
   Landing page
   ===================================================================== */
.lx-nav { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 6px 0 8px; }
.lx-nav img { height: 44px; width: auto; display: block; }
.lx-nav-links { display: flex; gap: 22px; color: var(--gp-muted); font-size: 13.5px; font-weight: 600; }
.lx-hero { position: relative; isolation: isolate; }
.lx-hero::before { content: ""; position: absolute; inset: 0 -60px -10px; z-index: -1; border-radius: 32px;
    background: linear-gradient(90deg, rgba(10,15,30,0.97) 30%, rgba(10,15,30,0.78) 65%, rgba(10,15,30,0.92)),
                url('/app/static/landing/hero.jpg') center / cover no-repeat; opacity: .95; }
@media (max-width: 860px) { .lx-hero::before { inset: 0 -16px -10px; border-radius: 22px;
    background: linear-gradient(180deg, rgba(10,15,30,0.9), rgba(10,15,30,0.97) 60%),
                url('/app/static/landing/hero.jpg') center top / cover no-repeat; } }
.lx-hero { display: grid; grid-template-columns: minmax(0, 1.05fr) minmax(0, 0.95fr); gap: 40px; align-items: center;
    padding: 34px 0 26px; }
.lx-pill { display: inline-flex; align-items: center; gap: 8px; padding: 6px 12px 6px 8px; border-radius: 999px;
    border: 1px solid rgba(183,243,74,0.3); background: rgba(183,243,74,0.07); color: #D9F7A6; font-size: 12.5px; font-weight: 600; }
.lx-pill i { font-style: normal; background: var(--gp-lime); color: #0A0F1E; border-radius: 999px; padding: 2px 8px; font-size: 11px; font-weight: 800; }
.lx-h1 { font-size: 58px; line-height: 1.02; letter-spacing: -2.2px; font-weight: 700; color: var(--gp-text); margin: 18px 0 16px; }
.lx-grad { background: var(--gp-grad); -webkit-background-clip: text; background-clip: text; color: transparent; }
.lx-lead { color: var(--gp-muted); font-size: 17px; line-height: 1.65; max-width: 560px; }
.lx-lead b { color: var(--gp-text); font-weight: 600; }
.lx-trust { display: flex; gap: 18px; flex-wrap: wrap; margin-top: 22px; color: var(--gp-muted); font-size: 13px; }
.lx-trust span { display: inline-flex; align-items: center; gap: 6px; }
.lx-trust svg { color: var(--gp-lime); }

.lx-app { position: relative; border-radius: 22px; padding: 16px; border: 1px solid var(--gp-line-2);
    background: linear-gradient(180deg, rgba(255,255,255,0.05), rgba(255,255,255,0.01)), #0E1528;
    box-shadow: 0 40px 80px -30px rgba(0,0,0,0.7), 0 0 0 1px rgba(255,255,255,0.02) inset; }
.lx-app::before { content: ""; position: absolute; inset: -1px; border-radius: 22px; padding: 1px;
    background: linear-gradient(140deg, rgba(183,243,74,0.6), transparent 40%, transparent 60%, rgba(53,214,237,0.6));
    -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0); -webkit-mask-composite: xor; mask-composite: exclude; pointer-events: none; }
.lx-app-bar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.lx-dots { display: flex; gap: 6px; } .lx-dots i { width: 9px; height: 9px; border-radius: 50%; background: rgba(255,255,255,0.14); }
.lx-mini-kpis { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-bottom: 10px; }
.lx-mk { border-radius: 12px; padding: 10px 12px; background: rgba(255,255,255,0.03); border: 1px solid var(--gp-line); min-width: 0; }
.lx-mk span { display: block; font-size: 9.5px; font-weight: 700; letter-spacing: .9px; text-transform: uppercase; color: var(--gp-dim); }
.lx-mk b { font-family: var(--gp-display); font-size: 19px; color: var(--gp-text); }
.lx-mk em { font-style: normal; font-size: 11px; color: var(--gp-lime); margin-left: 4px; }
.lx-row { display: grid; grid-template-columns: 34px minmax(0, 1fr) auto; gap: 10px; align-items: center;
    padding: 10px; border-radius: 12px; background: rgba(255,255,255,0.025); margin-top: 6px; border: 1px solid transparent; }
.lx-row.hot { border-color: rgba(255,107,107,0.28); background: rgba(255,107,107,0.05); }
.lx-av { width: 34px; height: 34px; border-radius: 50%; display: grid; place-items: center; font-size: 12px; font-weight: 800; color: #0A0F1E; }
.lx-row-n { font-size: 13px; font-weight: 700; color: var(--gp-text); }
.lx-row-s { font-size: 11.5px; color: var(--gp-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.lx-play { font-size: 10.5px; font-weight: 700; padding: 5px 9px; border-radius: 8px; background: var(--gp-grad); color: #0A0F1E; white-space: nowrap; }
.lx-bubble { margin-top: 10px; display: flex; gap: 10px; align-items: flex-start; padding: 11px 12px; border-radius: 14px;
    background: rgba(183,243,74,0.07); border: 1px solid rgba(183,243,74,0.22); font-size: 12.5px; color: #D5DEEC; line-height: 1.5; }
.lx-bubble .cc-brief-orb { width: 24px; height: 24px; }
.lx-note { font-size: 10px; letter-spacing: 1px; color: var(--gp-dim); text-align: center; margin-top: 10px; text-transform: uppercase; }

.lx-strip { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); border: 1px solid var(--gp-line);
    border-radius: 18px; background: var(--gp-s1); margin: 8px 0 8px; overflow: hidden; }
.lx-strip div { padding: 18px 20px; min-width: 0; } .lx-strip div + div { border-left: 1px solid var(--gp-line); }
.lx-strip b { display: block; font-family: var(--gp-display); font-size: 22px; color: var(--gp-text); }
.lx-strip span { font-size: 12.5px; color: var(--gp-muted); }

.lx-demo { padding: 42px 0 30px; text-align: center; }
.lx-video { position: relative; max-width: 1040px; margin: 4px auto 0; border-radius: 22px; overflow: hidden;
    aspect-ratio: 16 / 9; background: #05070D; border: 1px solid var(--gp-line-2);
    box-shadow: 0 40px 90px -36px rgba(0,0,0,0.8), 0 0 80px -30px rgba(183,243,74,0.35); }
.lx-video video { width: 100%; height: 100%; display: block; object-fit: cover; }
.lx-demo-note { color: var(--gp-dim); font-size: 12.5px; margin-top: 10px; }
.lx-demo-cta { display: flex; gap: 12px; justify-content: center; flex-wrap: wrap; margin-top: 18px; }
.lx-btn { display: inline-flex; align-items: center; justify-content: center; min-height: 46px; padding: 0 24px;
    border-radius: 12px; font-weight: 700; font-size: 15px; text-decoration: none !important;
    color: var(--gp-text) !important; border: 1px solid var(--gp-line-2); background: rgba(255,255,255,0.04); }
.lx-btn:hover { border-color: rgba(183,243,74,0.6); background: rgba(183,243,74,0.08); }
.lx-btn-primary { background: #B7F34A; color: #0A0F1E !important; border: 0; box-shadow: none; }
.lx-btn-primary:hover { background: #C6F76A; border: 0; }
.lx-sec { padding: 64px 0 8px; }
.lx-kicker { color: var(--gp-lime); font-size: 12px; font-weight: 700; letter-spacing: 1.8px; text-transform: uppercase; text-align: center; }
.lx-h2 { font-size: 40px; line-height: 1.1; letter-spacing: -1.4px; font-weight: 700; color: var(--gp-text); text-align: center; margin: 10px auto 12px; max-width: 760px; }
.lx-sub { color: var(--gp-muted); font-size: 16px; line-height: 1.65; text-align: center; max-width: 640px; margin: 0 auto 30px; }

.lx-loop { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.lx-card { position: relative; border-radius: 18px; padding: 22px 20px; border: 1px solid var(--gp-line);
    background: linear-gradient(180deg, rgba(255,255,255,0.04), rgba(255,255,255,0.01)), var(--gp-s1); min-width: 0; transition: transform .2s, border-color .2s; }
.lx-card:hover { transform: translateY(-3px); border-color: rgba(183,243,74,0.4); }
.lx-num { font-family: var(--gp-display); font-size: 12px; font-weight: 700; color: var(--gp-dim); letter-spacing: 1px; }
.lx-ic { width: 40px; height: 40px; border-radius: 12px; display: grid; place-items: center; margin: 12px 0 14px;
    background: rgba(183,243,74,0.1); color: var(--gp-lime); border: 1px solid rgba(183,243,74,0.25); }
.lx-card h4 { margin: 0 0 6px; font-size: 16.5px; color: var(--gp-text); font-weight: 700; }
.lx-card p { margin: 0; color: var(--gp-muted); font-size: 13.5px; line-height: 1.6; }
.lx-card .lx-out { margin-top: 14px; font-size: 11.5px; font-weight: 700; color: var(--gp-cyan); letter-spacing: .3px; }

.lx-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 12px; }

/* ---------- polish ---------- */
/* toasts: at the bottom on phones, so they never cover the logo and menu */
@media (max-width: 1000px) {
  html body [data-testid="stToastContainer"] { top: auto !important; bottom: 18px !important; left: 12px !important;
      right: 12px !important; align-items: stretch !important; }
}
/* horizontal radio choices: even spacing, no tall empty rows */
html body .stMain [role="radiogroup"]:not(.st-key-top_nav *) { gap: 4px 18px !important; }
html body .stMain [data-testid="stRadioOption"]:not(.st-key-top_nav *) { min-height: 34px !important; }
/* tab and segmented rows that scroll sideways fade at the right edge, so it's clear there's more */
@media (max-width: 1000px) {
  html body .stApp :is([data-baseweb="tab-list"], [data-testid="stButtonGroup"] [role="radiogroup"]) {
      -webkit-mask-image: linear-gradient(90deg, #000 85%, transparent);
              mask-image: linear-gradient(90deg, #000 85%, transparent); padding-right: 28px !important; }
  html body .stApp [class*="st-key-dm_time_"] [role="radiogroup"] { -webkit-mask-image: none; mask-image: none; padding-right: 0 !important; }
}
/* ---------- full-screen menu (every screen): fades in over the page, rows drift in ---------- */
@keyframes gpMenuIn { from { opacity: 0; } to { opacity: 1; } }
@keyframes gpRowIn { from { opacity: 0; transform: translateY(-8px); } to { opacity: 1; transform: none; } }
@media all {
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) {
      position: fixed !important; inset: 72px 0 0 0 !important; transform: none !important; will-change: auto !important;
      filter: none !important; backdrop-filter: none !important;
      width: 100vw !important; max-width: none !important; height: calc(100dvh - 72px) !important; max-height: none !important;
      margin: 0 !important; border: 0 !important; border-radius: 0 !important; box-shadow: none !important;
      padding: 6px 22px 28px !important; overflow-y: auto !important; z-index: 1000000 !important;
      background: var(--gp-bg, #0A0F1E) !important; animation: gpMenuIn .22s ease-out; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) [data-testid="stVerticalBlock"] { gap: 0 !important; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stButton { animation: gpRowIn .32s ease-out both; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stButton button {
      justify-content: space-between !important; text-align: left !important; width: 100% !important;
      min-height: 60px !important; padding: 0 4px !important; background: transparent !important;
      border: 0 !important; border-radius: 0 !important; box-shadow: none !important; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stButton button p {
      font-size: 21px !important; font-weight: 600 !important; color: var(--gp-text, #F4F7FB) !important; }

  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stButton button:is(:hover, :active, :focus-visible) {
      background: rgba(183,243,74,0.06) !important; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stButton button:is(:hover, :active) p { color: var(--gp-lime, #B7F34A) !important; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) :is(.st-key-pop_more, .st-key-pop_acct) {
      margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--gp-line, rgba(255,255,255,0.08)); }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) :is(.st-key-pop_more) .stButton button p { font-size: 17px !important;
      color: var(--gp-muted, #93A1B8) !important; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .st-key-pop_acct .stButton button { justify-content: flex-start !important; gap: 14px; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .st-key-pop_acct .stButton button p { font-size: 18px !important; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .st-key-pop_acct [data-testid="stIconMaterial"] {
      font-size: 26px !important; color: var(--gp-text, #F4F7FB) !important; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stButton button > div {
      width: 100% !important; justify-content: flex-start !important; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stButton button :is(p, [data-testid="stMarkdownContainer"]) {
      text-align: left !important; width: auto !important; }
  html body:has([data-testid="stPopoverBody"] :is(.st-key-pop_main, .st-key-pop_sub)) :is([data-testid="stToastContainer"], [data-testid="stToast"]) { display: none !important; }
  /* the ☰ menu holds the account too, so there's no separate profile button */
  html body .st-key-top_profile { display: none !important; }
  /* a solid bar under the ✕, so rows scroll beneath it */
  /* the strip above the menu: page colour, with the ✕ on it */
  html body:has([data-testid="stPopoverBody"] :is(.st-key-pop_main, .st-key-pop_sub))::before {
      content: ""; position: fixed; top: 0; left: 0; right: 0; height: 72px; z-index: 999990;
      background: var(--gp-bg, #0A0F1E); border-bottom: 1px solid var(--gp-line, rgba(255,255,255,0.08));
      animation: gpMenuIn .22s ease-out; }
  html body:has([data-testid="stPopoverBody"] :is(.st-key-pop_main, .st-key-pop_sub)) :is(.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"], .stMainBlockContainer, header) {
      z-index: auto !important; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .st-key-pop_acct .pm-id {
      display: flex; gap: 12px; align-items: center; padding: 6px 4px 12px; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stButton button:focus:not(:hover) { background: transparent !important; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stButton button:focus:not(:hover) p { color: var(--gp-text, #F4F7FB) !important; }
  /* Profile ›: a hidden checkbox switches between the list and the Profile page, instantly, in the browser */
  html body .gp-prof-cb { position: absolute; opacity: 0; pointer-events: none; width: 0; height: 0; }
  html body [data-testid="stPopoverBody"] [data-testid="stElementContainer"]:has(.gp-prof-cb) { height: 0 !important; margin: 0 !important; }
  html body [data-testid="stPopoverBody"] .st-key-pop_sub { display: none !important; }
  html body [data-testid="stPopoverBody"]:has(.gp-prof-cb:checked) .st-key-pop_sub { display: flex !important; }
  html body [data-testid="stPopoverBody"]:has(.gp-prof-cb:checked) :is(.st-key-pop_main, .st-key-pop_more, .st-key-pop_acct) {
      display: none !important; }
  html body .gp-prof-row { display: flex; align-items: center; gap: 14px; min-height: 60px; padding: 0 4px; cursor: pointer;
      font-size: 21px; font-weight: 600; color: var(--gp-text, #F4F7FB); -webkit-tap-highlight-color: transparent; }
  html body .gp-prof-row i, html body .gp-prof-back i { font-style: normal; font-size: 30px; line-height: 1; color: var(--gp-muted, #93A1B8); }
  html body .gp-prof-row i { margin-left: auto; }
  html body .gp-prof-row:active { color: var(--gp-lime, #B7F34A); }
  html body .gp-prof-ic { display: grid; place-items: center; }
  html body .gp-prof-back { display: flex; align-items: center; gap: 14px; min-height: 52px; padding: 0 4px 6px; cursor: pointer;
      font-size: 19px; font-weight: 700; color: var(--gp-text, #F4F7FB); -webkit-tap-highlight-color: transparent; }
  /* Profile sub-page: slides in from the right, ‹ Profile header like a back link */
  @keyframes gpSubIn { from { opacity: 0; transform: translateX(28px); } to { opacity: 1; transform: none; } }
  html body .st-key-pop_sub { animation: gpSubIn .26s ease-out both; }
  html body .st-key-pop_sub .st-key-mob_sub_back { margin: -8px 0 10px; }
  html body .st-key-pop_sub .st-key-mob_sub_back button { min-height: 48px !important; justify-content: center !important; }
  html body .st-key-pop_sub .st-key-mob_sub_back button > div { justify-content: center !important; }
  html body .st-key-pop_sub .st-key-mob_sub_back button [data-testid="stIconMaterial"] {
      position: absolute; left: 4px; font-size: 30px !important; }
  html body .st-key-pop_sub .st-key-mob_sub_back button p { font-size: 18px !important; font-weight: 700 !important; }
  html body .st-key-pop_sub .pm-id { display: flex; gap: 14px; align-items: center; padding: 4px 4px 16px;
      margin-bottom: 6px; border-bottom: 1px solid var(--gp-line, rgba(255,255,255,0.08)); }
  html body .st-key-pop_sub .stButton button { justify-content: flex-start !important; gap: 14px; }
  html body .st-key-pop_sub .stButton button p { font-size: 19px !important; }
  html body .st-key-pop_sub [data-testid="stIconMaterial"] { font-size: 26px !important; color: var(--gp-text, #F4F7FB) !important; }
  /* the menu button turns into a close ✕ above the open menu */
  html body .st-key-top_menu [data-testid="stPopoverButton"][aria-expanded="true"] {
      position: fixed !important; top: 14px !important; right: 14px !important; z-index: 1000001 !important;
      width: 48px !important; height: 48px !important; min-height: 48px !important; border-radius: 50% !important;
      background: transparent !important; background-color: transparent !important; border: 0 !important;
      box-shadow: none !important; outline: none !important; }
  html body .st-key-top_menu [data-testid="stPopoverButton"][aria-expanded="true"] * { font-size: 0 !important; }
  html body .stApp .st-key-top_menu [data-testid="stPopoverButton"][aria-expanded="true"]:is(:hover, :focus, :active, :focus-visible) {
      background: transparent !important; background-color: transparent !important; box-shadow: none !important; }
  html body .st-key-top_menu [data-testid="stPopoverButton"][aria-expanded="true"]::after {
      content: "✕"; font-size: 24px; font-weight: 500; color: var(--gp-text, #F4F7FB); }
}
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(1) .stButton { animation-delay: 0.03s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(2) .stButton { animation-delay: 0.06s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(3) .stButton { animation-delay: 0.09s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(4) .stButton { animation-delay: 0.12s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(5) .stButton { animation-delay: 0.15s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(6) .stButton { animation-delay: 0.18s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(7) .stButton { animation-delay: 0.21s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(8) .stButton { animation-delay: 0.24s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(9) .stButton { animation-delay: 0.27s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(10) .stButton { animation-delay: 0.30s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(11) .stButton { animation-delay: 0.33s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(12) .stButton { animation-delay: 0.36s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(13) .stButton { animation-delay: 0.39s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(14) .stButton { animation-delay: 0.42s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(15) .stButton { animation-delay: 0.45s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(16) .stButton { animation-delay: 0.48s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(17) .stButton { animation-delay: 0.51s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(18) .stButton { animation-delay: 0.54s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(19) .stButton { animation-delay: 0.57s; } }
@media all { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(20) .stButton { animation-delay: 0.60s; } }
/* laptops: the same menu, its rows in a readable column instead of stretching across the screen */
@media (min-width: 1001px) {
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) {
      padding: 18px max(28px, calc((100vw - 640px) / 2)) 40px !important; }
  html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stButton button { padding: 0 14px !important; border-radius: 12px !important; }
  html body .gp-prof-row, html body .gp-prof-back { padding-left: 14px !important; }
  html body .st-key-top_menu [data-testid="stPopoverButton"][aria-expanded="true"] { top: 12px !important; right: 24px !important; }
}
@media (max-width: 1000px) { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(21) .stButton { animation-delay: 0.63s; } }
@media (max-width: 1000px) { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(22) .stButton { animation-delay: 0.66s; } }
@media (max-width: 1000px) { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(23) .stButton { animation-delay: 0.69s; } }
@media (max-width: 1000px) { html body [data-testid="stPopoverBody"]:has(:is(.st-key-pop_main, .st-key-pop_sub)) .stElementContainer:nth-child(24) .stButton { animation-delay: 0.72s; } }
/* ---------- photo mosaic and feature showcase (2026 landing) ---------- */
.lx-mosaic { display: grid; grid-template-columns: 1.4fr 1fr 1fr; grid-template-rows: 190px 190px; gap: 12px; margin: 26px 0 6px; }
.lx-mosaic .ph { border-radius: 20px; background-size: cover; background-position: center; position: relative; overflow: hidden;
    border: 1px solid var(--gp-line); }
.lx-mosaic .ph::after { content: ""; position: absolute; inset: 0; background: linear-gradient(180deg, transparent 45%, rgba(10,15,30,0.85)); }
.lx-mosaic .ph span { position: absolute; left: 16px; bottom: 14px; z-index: 1; font-weight: 700; font-size: 14px; color: #fff; }
.lx-mosaic .ph span em { display: block; font-style: normal; font-weight: 500; font-size: 12px; color: #C9D3E3; }
.lx-mosaic .big { grid-row: span 2; }
.lx-mosaic .ph-vid video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.lx-mosaic .ph-vid .ph-play b { font-weight: 700; }
.lx-mosaic .ph-vid .ph-play { position: absolute; top: 12px; left: 12px; z-index: 1; font-style: normal; font-size: 11.5px;
    font-weight: 700; padding: 5px 10px; border-radius: 999px; background: rgba(10,15,30,0.78); color: var(--gp-lime);
    border: 1px solid rgba(183,243,74,0.4); backdrop-filter: blur(6px); }
.lx-show { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.05fr); gap: 34px; align-items: center; margin: 54px 0 0; }
.lx-show.flip .lx-show-ph { order: 2; }
.lx-show-ph { position: relative; border-radius: 26px; min-height: 380px; background-size: cover; background-position: center;
    border: 1px solid var(--gp-line-2); box-shadow: 0 40px 80px -40px rgba(0,0,0,0.8); overflow: hidden; }
.lx-show-ph::after { content: ""; position: absolute; inset: 0;
    background: linear-gradient(160deg, rgba(183,243,74,0.16), transparent 35%, rgba(10,15,30,0.55)); }
.lx-show-ph .tag { position: absolute; left: 16px; bottom: 16px; z-index: 1; padding: 8px 12px; border-radius: 12px;
    background: rgba(10,15,30,0.78); backdrop-filter: blur(8px); border: 1px solid var(--gp-line-2);
    font-size: 12.5px; color: #E6ECF5; }
.lx-show-ph .tag b { color: var(--gp-lime); }
.lx-show .lx-kicker, .lx-show .lx-h2 { text-align: left; margin-left: 0; }
.lx-show .lx-h2 { font-size: 32px; }
.lx-show-sub { color: var(--gp-muted); font-size: 15px; line-height: 1.65; margin: 0 0 18px; }
.lx-feat { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.lx-f { display: grid; grid-template-columns: 34px minmax(0, 1fr); gap: 10px; padding: 12px; border-radius: 14px;
    background: rgba(255,255,255,0.03); border: 1px solid var(--gp-line); transition: border-color .2s, transform .2s; }
.lx-f:hover { border-color: rgba(183,243,74,0.45); transform: translateY(-2px); }
.lx-f .i { width: 34px; height: 34px; border-radius: 10px; display: grid; place-items: center;
    background: rgba(183,243,74,0.1); color: var(--gp-lime); border: 1px solid rgba(183,243,74,0.25); }
.lx-f b { display: block; font-size: 14px; color: var(--gp-text); margin-bottom: 2px; }
.lx-f span { display: block; font-size: 12.5px; color: var(--gp-muted); line-height: 1.45 !important; }
.lx-f b { line-height: 1.3 !important; }
.lx-count { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-top: 46px; }
.lx-count div { border-radius: 18px; padding: 20px; text-align: center; border: 1px solid var(--gp-line);
    background: linear-gradient(180deg, rgba(183,243,74,0.06), rgba(255,255,255,0.01)), var(--gp-s1); }
.lx-count b { display: block; font-family: var(--gp-display); font-size: 34px; background: var(--gp-grad);
    -webkit-background-clip: text; background-clip: text; color: transparent; }
.lx-count span { font-size: 12.5px; color: var(--gp-muted); }
.lx-credit { text-align: center; font-size: 11px; color: var(--gp-dim); margin-top: 18px; }
@media (max-width: 860px) {
    .lx-mosaic { grid-template-columns: 1fr 1fr; grid-template-rows: 170px 130px 130px; }
    .lx-mosaic .big { grid-column: span 2; grid-row: auto; }
    .lx-mosaic .ph-vid .ph-play { font-size: 10.5px; padding: 4px 8px; top: 8px; left: 8px; }
    .lx-mosaic .ph-vid .ph-play b { display: none; }
    .lx-show { grid-template-columns: 1fr; gap: 18px; margin-top: 40px; }
    .lx-show.flip .lx-show-ph { order: 0; }
    .lx-show-ph { min-height: 230px; }
    .lx-show .lx-h2 { font-size: 26px; }
    .lx-feat { grid-template-columns: 1fr; }
    .lx-count { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .lx-count b { font-size: 28px; }
}
.lx-grid .lx-card.w3 { grid-column: span 3; } .lx-grid .lx-card.w2 { grid-column: span 2; }
.lx-story { margin-top: 14px; border-radius: 12px; padding: 12px 14px; background: rgba(255,255,255,0.03); border: 1px solid var(--gp-line);
    font-size: 12.5px; color: #C9D3E3; line-height: 1.6; }
.lx-story b { color: var(--gp-lime); }

.lx-archie { display: grid; grid-template-columns: minmax(0, 0.9fr) minmax(0, 1.1fr); gap: 28px; align-items: center;
    border-radius: 24px; padding: 30px; border: 1px solid var(--gp-line);
    background: radial-gradient(500px 260px at 0% 0%, rgba(183,243,74,0.12), transparent 70%), var(--gp-s1); }
.lx-archie .archie-bot { width: 100%; max-width: 230px; display: block; margin: 0 auto; }
.lx-q { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0 0; }
.lx-q span { font-size: 12.5px; padding: 7px 12px; border-radius: 999px; border: 1px solid var(--gp-line-2); color: #D5DEEC; }
.lx-msg { border-radius: 16px; padding: 12px 14px; font-size: 13.5px; line-height: 1.6; margin-bottom: 10px; }
.lx-msg.me { background: rgba(183,243,74,0.1); border: 1px solid rgba(183,243,74,0.25); color: var(--gp-text); margin-left: 18%; }
.lx-msg.ai { background: rgba(255,255,255,0.04); border: 1px solid var(--gp-line); color: #D5DEEC; margin-right: 6%; }
.lx-msg.ai b { color: var(--gp-text); }
.lx-src { font-size: 11px; color: var(--gp-dim); margin-top: 6px; }

.lx-principles { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.lx-cta { margin: 64px 0 18px; text-align: center; border-radius: 26px; padding: 48px 24px; border: 1px solid rgba(183,243,74,0.25);
    background: radial-gradient(600px 240px at 50% 0%, rgba(183,243,74,0.16), transparent 70%), var(--gp-s1); }
.lx-cta h3 { font-family: var(--gp-display); font-size: 38px; letter-spacing: -1.2px; margin: 0 0 10px; color: var(--gp-text); line-height: 1.1; }
.lx-cta p { color: var(--gp-muted); margin: 0; font-size: 15px; }
.lx-foot a, .lx-card p a { color: #B6F23A !important; text-decoration: none; border-bottom: 1px solid rgba(182,242,58,.35); }
.lx-foot a:hover, .lx-card p a:hover { border-bottom-color: #B6F23A; }
.lx-foot { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; color: var(--gp-dim); font-size: 12.5px;
    border-top: 1px solid var(--gp-line); padding: 18px 0 8px; margin-top: 18px; }

.lx-auth-head { text-align: center; margin: 46px 0 14px; }
html body .st-key-auth_card { border-radius: 22px !important; border: 1px solid var(--gp-line-2) !important;
    background: linear-gradient(180deg, rgba(255,255,255,0.04), rgba(255,255,255,0.01)), var(--gp-s1) !important;
    box-shadow: 0 30px 60px -30px rgba(0,0,0,0.7); }

.lx-nav-links a { color: var(--gp-lime) !important; text-decoration: none !important; }
.lx-tiers { display: grid; grid-template-columns: repeat(var(--n, 3), minmax(0, 1fr)); gap: 12px; }
.lx-tier { position: relative; border-radius: 16px; padding: 20px; border: 1px solid var(--gp-line);
    background: var(--gp-s1); min-width: 0; border-top: 3px solid rgba(255,255,255,0.12); }
.lx-tier.rec { border-top-color: var(--gp-lime); background: radial-gradient(420px 160px at 50% 0%, rgba(183,243,74,0.10), transparent 70%), var(--gp-s1); }
.lx-tier-rec { position: absolute; top: 16px; right: 16px; font-size: 11px; font-weight: 700; color: var(--gp-lime);
    border: 1px solid rgba(183,243,74,0.4); border-radius: 6px; padding: 2px 8px; }
.lx-tier-name { font-size: 13px; font-weight: 800; letter-spacing: 1.6px; text-transform: uppercase; color: var(--gp-text); }
.lx-tier-who { color: var(--gp-cyan); font-size: 13px; font-weight: 600; margin-top: 4px; }
.lx-tier-line { color: var(--gp-muted); font-size: 13px; line-height: 1.5; margin-top: 10px; }
.lx-tier-prices { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 16px; }
.lx-tier-prices > div { border-radius: 10px; padding: 10px 12px; background: rgba(255,255,255,0.03); border: 1px solid var(--gp-line); }
.lx-tier-prices b { display: block; font-family: var(--gp-display); font-size: 21px; color: var(--gp-text); letter-spacing: -.5px; }
.lx-tier-prices span { display: block; font-size: 11.5px; color: var(--gp-dim); margin-top: 2px; }
.lx-compare { margin-top: 14px; border-radius: 16px; border: 1px solid var(--gp-line); background: var(--gp-s1); overflow-x: auto; }
.lx-compare table { width: 100%; border-collapse: collapse; font-size: 13.5px; }
.lx-compare th { padding: 14px 12px; color: var(--gp-text); font-weight: 700; text-align: center; white-space: nowrap; }
.lx-compare th:first-child { text-align: left; color: var(--gp-muted); font-weight: 600; }
.lx-compare td { padding: 11px 12px; border-top: 1px solid var(--gp-line); color: #C9D3E3; text-align: center; }
.lx-compare td:first-child { text-align: left; }
.lx-compare td svg { color: var(--gp-lime); vertical-align: middle; }
.lx-compare td i { color: var(--gp-dim); font-style: normal; }
.lx-plan-foot { text-align: center; color: var(--gp-dim); font-size: 12.5px; margin-top: 16px; }
@media (max-width: 900px) { .lx-tiers { grid-template-columns: minmax(0, 1fr); }
    .lx-compare table { font-size: 12.5px; } .lx-compare th, .lx-compare td { padding: 9px 6px; } }
@media (max-width: 900px) {
    .lx-hero, .lx-archie { grid-template-columns: minmax(0, 1fr); gap: 26px; }
    .lx-h1 { font-size: 40px; letter-spacing: -1.4px; }
    .lx-h2 { font-size: 30px; }
    .lx-loop, .lx-strip, .lx-principles { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .lx-strip div:nth-child(3) { border-left: 0; }
    .lx-strip div:nth-child(n+3) { border-top: 1px solid var(--gp-line); }
    .lx-grid { grid-template-columns: minmax(0, 1fr); }
    .lx-grid .lx-card.w3, .lx-grid .lx-card.w2 { grid-column: auto; }
    .lx-nav-links { display: none; }
    .lx-sec { padding-top: 46px; }
    .lx-cta h3 { font-size: 28px; }
}
@media (max-width: 520px) {
    .lx-loop, .lx-principles { grid-template-columns: minmax(0, 1fr); }
    .lx-h1 { font-size: 34px; }
    .lx-mini-kpis { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; }
    .lx-mk b { font-size: 15px; }
}

/* ---- tool header cards ---- */
html body [class*="st-key-intro_"] { border: 1px solid var(--gp-line); border-radius: 18px; padding: 16px 22px 14px;
    margin: 2px 0 10px; gap: 4px !important;
    background: radial-gradient(520px 150px at 0% 0%, rgba(183,243,74,0.10), transparent 70%), var(--gp-s1); }
html body [class*="st-key-intro_"] p strong { font-size: 18px; font-weight: 700; color: var(--gp-text); }
html body [class*="st-key-intro_"] [data-testid="stIconMaterial"] { color: var(--gp-lime); font-size: 22px !important; vertical-align: -4px; margin-right: 4px; }
html body [class*="st-key-intro_"] [data-testid="stMarkdownContainer"] p { margin-bottom: 0 !important; }
.gm-sum { border: 1px solid rgba(183,243,74,0.35); border-radius: 16px; padding: 14px 20px; margin: 6px 0 12px;
    background: linear-gradient(90deg, rgba(183,243,74,0.10), transparent 80%), var(--gp-s1); }
.gm-sum-k { color: var(--gp-muted); font-size: 12px; letter-spacing: .06em; text-transform: uppercase; margin-bottom: 4px; }
.gm-sum-v { color: var(--gp-text); font-size: 18px; line-height: 1.5; }
.gm-sum-v b { color: var(--gp-lime); font-weight: 700; }
.gp-intro-s { color: var(--gp-muted); font-size: 13.5px; line-height: 1.6; max-width: 900px; margin-top: 6px; }
.gp-intro-t { font-weight: 700; font-size: 18px; color: var(--gp-text); }
/* Grow: group switcher above the tool tabs */
html body .st-key-grow_groups [data-testid="stButtonGroup"] button { font-weight: 700; }
/* ---- tables: one clean style everywhere ---- */
.gp-tbl-wrap { border: 1px solid var(--gp-line); border-radius: 16px; overflow: auto; background: var(--gp-s1);
    margin: 4px 0 10px; -webkit-overflow-scrolling: touch; }
html body .gp-tbl { width: 100% !important; border-collapse: separate !important; border-spacing: 0 !important; font-size: 13.5px; display: table !important; }
.gp-tbl thead th { position: sticky; top: 0; z-index: 1; background: var(--gp-s2); color: var(--gp-muted);
    font-size: 11px; font-weight: 700; letter-spacing: .9px; text-transform: uppercase; text-align: left;
    padding: 12px 16px; white-space: nowrap; border-bottom: 1px solid var(--gp-line); }
.gp-tbl tbody td { padding: 12px 16px; border-bottom: 1px solid var(--gp-line); color: var(--gp-text);
    vertical-align: middle; white-space: nowrap; }
.gp-tbl tbody td.wide { white-space: normal; min-width: 220px; max-width: 420px; line-height: 1.5; }
.gp-tbl tbody tr:last-child td { border-bottom: 0; }
html body .gp-tbl th, html body .gp-tbl td { border-left: 0 !important; border-right: 0 !important; border-top: 0 !important; }
html body .gp-tbl { margin: 0 !important; border: 0 !important; }
.gp-tbl tbody tr:hover td { background: rgba(127,127,127,0.06); }
.gp-tbl td.first { font-weight: 600; }
.gp-tbl .num { text-align: right; font-variant-numeric: tabular-nums; }
.gp-pill { display: inline-flex; align-items: center; gap: 6px; padding: 3px 10px 3px 8px; border-radius: 999px;
    font-size: 12px; font-weight: 600; line-height: 1.4; border: 1px solid transparent; }
.gp-pill::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.gp-pill-lime { color: #B7F34A; background: rgba(183,243,74,0.10); border-color: rgba(183,243,74,0.25); }
.gp-pill-cyan { color: #35D6ED; background: rgba(53,214,237,0.10); border-color: rgba(53,214,237,0.25); }
.gp-pill-amber { color: #FFC44D; background: rgba(255,196,77,0.10); border-color: rgba(255,196,77,0.25); }
.gp-pill-red { color: #FF6B6B; background: rgba(255,107,107,0.10); border-color: rgba(255,107,107,0.25); }
.gp-pill-grey { color: var(--gp-muted); background: rgba(127,127,127,0.10); border-color: rgba(127,127,127,0.22); }
.gp-tbl-empty { border: 1px dashed var(--gp-line-2); border-radius: 14px; padding: 18px; text-align: center;
    color: var(--gp-muted); font-size: 13.5px; }
/* Streamlit's own grids (data editors): match the tables */
html body [data-testid="stDataFrame"], html body [data-testid="stDataEditor"] { border-radius: 14px; overflow: hidden;
    border: 1px solid var(--gp-line); }

/* ===================== 2026 controls: tabs and option rows (all pages) =====================
   One look everywhere: a soft rounded track, the chosen item is a raised pill. No underline, never wraps:
   extra items scroll sideways. */
html body .stApp [data-testid="stTabs"] [role="tablist"] {
    display: flex !important; gap: 4px !important; padding: 4px !important; border: 0 !important;
    background: rgba(255,255,255,0.05) !important; border-radius: 16px !important;
    overflow-x: auto !important; scrollbar-width: none !important; box-shadow: none !important; }
html body .stApp [data-testid="stTabs"] [role="tablist"]::-webkit-scrollbar { display: none !important; }
html body .stApp [data-testid="stTabs"] [role="tablist"]::after,
html body .stApp [data-testid="stTabs"] [role="tablist"]::before { display: none !important; }
html body .stApp [data-testid="stTabs"] [role="tab"] {
    flex: 1 0 auto !important; justify-content: center !important; min-height: 38px !important;
    padding: 7px 14px !important; margin: 0 !important; border: 0 !important; border-radius: 12px !important;
    background: transparent !important; white-space: nowrap !important; transition: background .15s ease; }
html body .stApp [data-testid="stTabs"] [role="tab"] > div:not([data-testid]),
html body .stApp [data-testid="stTabs"] [role="tab"]::after,
html body .stApp [data-testid="stTabs"] [role="tab"]::before,
html body .stApp [data-baseweb="tab-highlight"], html body .stApp [data-baseweb="tab-border"] {
    display: none !important; }
html body .stApp [data-testid="stTabs"] [role="tab"] p {
    font-weight: 700 !important; font-size: 14.5px !important; color: #93A0B4 !important; }
html body .stApp [data-testid="stTabs"] [role="tab"][aria-selected="true"] {
    background: #26324A !important; box-shadow: 0 1px 3px rgba(0,0,0,0.35), inset 0 0 0 1px rgba(255,255,255,0.06) !important; }
html body .stApp [data-testid="stTabs"] [role="tab"][aria-selected="true"] p { color: #F4F7FB !important; }
html body .stApp [data-testid="stTabs"] [role="tab"]:hover:not([aria-selected="true"]) {
    background: rgba(255,255,255,0.05) !important; }
html body .stApp [data-testid^="stTabsScroll"],
html body .stApp [data-testid="stTabs"] > div > button { display: none !important; }   /* the › scroll arrows */

html body .stApp [data-testid="stButtonGroup"] [role="radiogroup"] {
    display: flex !important; flex-wrap: nowrap !important; gap: 4px !important; padding: 4px !important;
    background: rgba(255,255,255,0.05) !important; border-radius: 16px !important; width: 100% !important;
    overflow-x: auto !important; scrollbar-width: none !important; }
html body .stApp [data-testid="stButtonGroup"] [role="radiogroup"]::-webkit-scrollbar { display: none !important; }
html body .stApp.stApp button[data-variant="segmented_control"] {
    flex: 1 0 auto !important; min-height: 38px !important; padding: 7px 14px !important; margin: 0 !important;
    border: 0 !important; border-radius: 12px !important; background: transparent !important;
    box-shadow: none !important; white-space: nowrap !important; }
html body .stApp.stApp button[data-variant="segmented_control"] p {
    font-weight: 700 !important; font-size: 14.5px !important; color: #93A0B4 !important; }
html body .stApp.stApp.stApp button[data-variant="segmented_control"][aria-checked="true"] {
    background: #26324A !important; border: 0 !important;
    box-shadow: 0 1px 3px rgba(0,0,0,0.35), inset 0 0 0 1px rgba(255,255,255,0.06) !important; }
html body .stApp.stApp.stApp button[data-variant="segmented_control"][aria-checked="true"] p { color: #F4F7FB !important; }
html body .stApp.stApp button[data-variant="segmented_control"]:hover:not([aria-checked="true"]) {
    background: rgba(255,255,255,0.05) !important; }
@media (max-width: 640px) {
    html body .stApp.stApp.stApp button[data-variant="segmented_control"],
    html body .stApp [data-testid="stTabs"] [role="tab"] { padding: 7px 8px !important; min-height: 36px !important; }
    html body .stApp.stApp.stApp button[data-variant="segmented_control"] p,
    html body .stApp [data-testid="stTabs"] [role="tab"] p { font-size: 13.5px !important; }
    html body .stApp [data-testid="stButtonGroup"] [role="radiogroup"],
    html body .stApp [data-testid="stTabs"] [role="tablist"] { gap: 2px !important; padding: 3px !important; }
}
/* Mobile dashboard: stack the retention workspace and give each section room to breathe. */
@media (max-width: 760px) {
  html body .stApp [data-testid="stHorizontalBlock"]:has(.cc-brief) {
    flex-wrap: wrap !important;
    gap: 22px !important;
  }
  html body .stApp [data-testid="stHorizontalBlock"]:has(.cc-brief) > [data-testid="column"] {
    flex: 1 1 100% !important;
    width: 100% !important;
    min-width: 100% !important;
  }

  /* Today's priorities: wider-feeling cards, clearer separation and more room for the member story. */
  html body .stApp .st-key-cc_priorities {
    padding: 14px !important;
    gap: 14px !important;
  }
  html body .stApp [class*="st-key-card_cc_m_"] {
    padding: 16px !important;
    margin-bottom: 12px !important;
  }
  html body .stApp .cc-story {
    display: grid !important;
    grid-template-columns: 48px minmax(0, 1fr) !important;
    gap: 5px 10px !important;
    margin: 14px 0 4px !important;
    line-height: 1.6 !important;
  }
  html body .stApp .cc-story dd {
    margin: 0 !important;
    overflow-wrap: anywhere !important;
  }

  /* Archie’s brief: keep the full context readable instead of compressing it. */
  html body .stApp .cc-brief {
    min-height: 240px !important;
    padding: 26px 22px 22px !important;
  }
  html body .stApp .cc-brief ul {
    margin-top: 18px !important;
    padding-left: 22px !important;
  }
  html body .stApp .cc-brief li {
    font-size: 15.5px !important;
    line-height: 1.75 !important;
    margin-bottom: 14px !important;
  }
  html body .stApp .cc-brief-sub,
  html body .stApp .cc-brief-foot {
    line-height: 1.6 !important;
  }

  /* Renewal watch stays a full-width 30-day panel with comfortable row spacing. */
  html body .stApp .st-key-cc_watch {
    padding: 18px !important;
  }
  html body .stApp .st-key-cc_watch [data-testid="stHorizontalBlock"] {
    align-items: center !important;
    gap: 10px !important;
    padding: 7px 0 !important;
  }
}

"""


# Final layer: the UI rules in docs/DESIGN.md (one accent, no gradients on controls, 44px tap targets,
# 16px inputs so iPhone doesn't zoom, flat surfaces that rise by getting lighter, tabular numbers).
POLISH_CSS = """
/* canvas: one flat dark grey-navy, no glowing colour blobs behind the content */
html body .stApp.stApp { background: var(--gp-bg) !important; }

/* one accent colour for actions: solid lime, no gradient, no glow */
html body .stApp.stApp :is(button[kind="primary"], button[kind="primaryFormSubmit"]) {
    background: var(--gp-lime) !important; box-shadow: none !important; filter: none !important;
}
html body .stApp.stApp :is(button[kind="primary"], button[kind="primaryFormSubmit"]):hover {
    background: #C6F76A !important; transform: none !important;
}

/* KPI cards: neutral surfaces; colour lives only in what it means (the risk chips, red for at-risk money) */
html body .stApp.stApp .kpi::before { display: none !important; }
html body .stApp.stApp .kpi { background: var(--gp-s1) !important; box-shadow: none !important; }
html body .stApp.stApp .kpi-value { font-variant-numeric: tabular-nums; letter-spacing: -0.5px; }

/* section labels: no decorative gradient dash */
html body .stApp.stApp .section-label::before { display: none !important; }

/* avatars: a calm neutral circle with lime initials, not a gradient blob */
html body .stApp.stApp .avatar:not([style*="background-image"]) {
    background: var(--gp-s3) !important; color: var(--gp-lime) !important; font-weight: 700;
    box-shadow: inset 0 0 0 1px var(--gp-line-2) !important;
}

/* elevation: raise surfaces with a lighter grey, not drop shadows (shadows vanish on dark) */
html body .stApp.stApp [data-testid="stVerticalBlockBorderWrapper"],
html body .stApp.stApp [data-testid="stVerticalBlock"][class*="st-key-card_"] { box-shadow: none !important; }

/* numbers line up in tables and stats */
html body .stApp.stApp :is(.gp-table td, .gp-table th, [data-testid="stMetricValue"], .money) {
    font-variant-numeric: tabular-nums;
}

/* body copy: comfortable line height and line length */
html body .stApp.stApp [data-testid="stMarkdownContainer"] p { line-height: 1.55; }
html body .stApp.stApp .pg-sub { max-width: 68ch; }

/* links: colour and an underline, so they don't depend on colour alone */
html body .stApp.stApp [data-testid="stMarkdownContainer"] a:not(.lx-btn) { color: var(--gp-cyan) !important;
    text-decoration: underline !important; text-underline-offset: 2px; }

/* phones: 44px tap targets, and 16px text in inputs so iPhone doesn't zoom in when you tap a field */
@media (max-width: 768px) {
  html body .stApp.stApp :is(button[kind="primary"], button[kind="secondary"], button[kind="primaryFormSubmit"],
      button[kind="secondaryFormSubmit"], button[kind="tertiary"], [data-testid="stPopoverButton"],
      button[data-variant="segmented_control"], [role="tab"], [data-testid="stBaseLinkButton-secondary"],
      [data-testid="stBaseLinkButton-primary"]) { min-height: 44px !important; }
  html body .stApp.stApp.stApp.stApp.stApp button[data-variant="segmented_control"] { min-height: 44px !important; }
  html body .stApp.stApp :is(input, textarea, select, [data-baseweb="select"] *) { font-size: 16px !important; }
  html body .stApp.stApp :is([data-baseweb="input"], [data-testid="stTextInputRootElement"],
      [data-testid="stNumberInputContainer"], [data-baseweb="select"] > div) { min-height: 44px !important; }
}

/* link buttons styled as primary: navy text on lime, like every other primary button */
html body .stApp [data-testid="stBaseLinkButton-primary"], html body .stApp [data-testid="stBaseLinkButton-primary"] * {
    color: #0B1220 !important; font-weight: 700 !important; }
"""


# Signed-in app only (never the public website): removes the patterns that make an interface read
# as AI-generated (see docs/DESIGN.md). Layout, pages and names stay exactly the same.
APP_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,700&family=Instrument+Sans:wght@400;500;600;700&display=swap');
:root { --gp-grad: #B7F34A; --gp-display: 'Bricolage Grotesque', 'Inter', sans-serif; }

/* type: a characterful display face for headings and numbers, a calm sans for everything else */
html body .stApp.stApp :is(p, li, label, button, input, textarea, td, th, a, small, div[data-testid="stMarkdownContainer"],
    div[data-testid="stCaptionContainer"], [data-baseweb="select"] div, [role="tab"] p) {
    font-family: 'Instrument Sans', 'Source Sans Pro', sans-serif; }
html body .stApp.stApp :is(h1, h2, h3, .pg-title, .cc-hello, .kpi-value, .cc-kpi-value, .archie-name, .section-label,
    .cc-step-v, .bl-name, .profile-name) { font-family: var(--gp-display) !important; }

/* labels in sentence case, not tracked-out capitals */
html body .stApp.stApp :is(.kpi-label, .cc-eyebrow, .cc-kpi-label, .cc-step-n, .cc-story dt, .gm-sum-k, .pg-eyebrow,
    .gp-table th, thead th, .th, .pm-label, .gp-tag, .chip, .kb-head, .section-label) {
    text-transform: none !important; letter-spacing: 0 !important; }
html body .stApp.stApp .section-label { font-size: 17px !important; font-weight: 700 !important;
    color: var(--gp-text) !important; margin-top: 20px !important; margin-bottom: 10px !important; }
html body .stApp.stApp :is(.kpi-label, .cc-kpi-label) { font-size: 13px !important; font-weight: 600 !important; }
html body .stApp.stApp :is(.pg-eyebrow, .cc-eyebrow) { font-size: 13px !important; font-weight: 600 !important; }
html body .stApp.stApp :is(thead th, .th) { font-size: 12.5px !important; font-weight: 600 !important; color: var(--gp-muted) !important; }

/* no decorative motion: cards don't float or lift on hover */
html body .stApp.stApp :is(.kpi, .cc-kpi, .panel, .pillar, [class*="st-key-card_"], [class*="st-key-mm_tile_"]):hover {
    transform: none !important; }

/* ---- stage 2 (approved mockup, 20 Nov 2026): Dashboard and Risk Radar, calm and page-like ---- */
/* the visit strip: 30 dots, one per day, lime on days the member came */
html body .stApp.stApp .vstrip { display: grid; grid-template-columns: repeat(30, minmax(0, 1fr)); gap: 3px;
    max-width: 330px; margin: 10px 0 8px; }
html body .stApp.stApp .vstrip i { display: block; aspect-ratio: 1; border-radius: 50%;
    border: 1.5px solid rgba(255,255,255,0.18); }
html body .stApp.stApp .vstrip i.v { background: #B7F34A; border-color: #B7F34A; }
/* Dashboard hero: no card, a quiet date line and the headline in the serif */
html body .stApp.stApp .cc-hero.cc-hero-calm { background: transparent !important; border: 0 !important;
    box-shadow: none !important; padding: 8px 0 18px !important; border-radius: 0 !important; overflow: visible; }
html body .stApp.stApp .cc-hero.cc-hero-calm::before, html body .stApp.stApp .cc-hero.cc-hero-calm::after { display: none !important; }
html body .stApp.stApp .cc-hero-calm .cc-eyebrow { color: var(--gp-muted) !important; font-size: 15px !important; font-weight: 500 !important; }
html body .stApp.stApp .cc-hero-calm .cc-hello { font-family: 'Instrument Sans', 'Inter', sans-serif !important; font-weight: 500 !important;
    font-size: clamp(38px, 4.6vw, 56px) !important; line-height: 1.02 !important; letter-spacing: -0.035em !important;
    margin: 8px 0 10px !important; }
html body .stApp.stApp .cc-hero-calm .cc-sub { color: var(--gp-muted) !important; font-size: 16px !important; }
/* first-run setup steps: four ruled columns, real step numbers */
html body .stApp.stApp .cc-setup { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
    border-top: 1px solid rgba(255,255,255,0.08); margin: 6px 0 18px; }
html body .stApp.stApp .cc-setup > div { padding: 18px 20px 6px 0; }
html body .stApp.stApp .cc-setup > div + div { padding-left: 20px; border-left: 1px solid rgba(255,255,255,0.08); }
html body .stApp.stApp .cc-setup span { display: block; color: #B7F34A; font-size: 28px; font-weight: 500;
    letter-spacing: -0.03em; margin-bottom: 10px; }
html body .stApp.stApp .cc-setup b { display: block; font-size: 17px; font-weight: 600; margin-bottom: 4px; }
html body .stApp.stApp .cc-setup p { color: var(--gp-muted); font-size: 15px; line-height: 1.5; margin: 0; }
@media (max-width: 760px) {
  html body .stApp.stApp .cc-setup { grid-template-columns: 1fr; }
  html body .stApp.stApp .cc-setup > div, html body .stApp.stApp .cc-setup > div + div { padding: 16px 0 6px;
      border-left: 0; border-top: 1px solid rgba(255,255,255,0.08); }
  html body .stApp.stApp .cc-setup > div:first-child { border-top: 0; }
}
/* Dashboard numbers: one ruled row instead of four boxes */
html body .stApp.stApp .cc-kpis { gap: 0 !important; border-top: 1px dashed rgba(255,255,255,0.16);
    border-bottom: 1px dashed rgba(255,255,255,0.16); }
html body .stApp.stApp .cc-kpi { background: transparent !important; border: 0 !important; border-radius: 0 !important;
    box-shadow: none !important; padding: 16px 18px 16px 0 !important; }
html body .stApp.stApp .cc-kpi + .cc-kpi { border-left: 1px dashed rgba(255,255,255,0.16) !important; padding-left: 18px !important; }
html body .stApp.stApp .cc-kpi::before, html body .stApp.stApp .cc-kpi::after { display: none !important; }
@media (max-width: 760px) {
  html body .stApp.stApp .cc-kpi:nth-child(odd) { border-left: 0 !important; padding-left: 0 !important; }
  html body .stApp.stApp .cc-kpi:nth-child(-n+2) { border-bottom: 1px dashed rgba(255,255,255,0.16) !important; }
}
/* Risk Radar: serif page title and a ruled number row, like the Dashboard */
html body .stApp.stApp:has(.st-key-card_priority) .pg-title, html body .stApp.stApp:has([class*="st-key-card_m_prio_"]) .pg-title {
    font-family: 'Instrument Sans', 'Inter', sans-serif !important; font-weight: 500 !important;
    font-size: clamp(38px, 4.6vw, 56px) !important; line-height: 1.02 !important; letter-spacing: -0.035em !important; }
html body .stApp.stApp:has(.st-key-card_priority) .kpi, html body .stApp.stApp:has([class*="st-key-card_m_prio_"]) .kpi {
    background: transparent !important; border: 0 !important; border-top: 1px dashed rgba(255,255,255,0.16) !important;
    border-radius: 0 !important; box-shadow: none !important; padding-left: 0 !important; }
html body .stApp.stApp:has(.st-key-card_priority) .kpi::before { display: none !important; }

/* ---- stage 3: the same calm look on every workspace (style only; layout, pages and buttons unchanged) ---- */
/* page titles in the serif, quiet eyebrow and date */
html body .stApp.stApp .pg-title { font-family: 'Instrument Sans', 'Inter', sans-serif !important; font-weight: 500 !important;
    font-size: clamp(36px, 4.4vw, 54px) !important; line-height: 1.04 !important; letter-spacing: -0.035em !important; }
html body .stApp.stApp .pg-eyebrow { color: var(--gp-muted) !important; font-size: 14px !important; font-weight: 500 !important; }
html body .stApp.stApp .pg-date { color: var(--gp-dim) !important; }
/* number tiles become one ruled row */
html body .stApp.stApp .kpi { background: transparent !important; border: 0 !important; box-shadow: none !important;
    border-top: 1px dashed rgba(255,255,255,0.16) !important; border-radius: 0 !important; padding-left: 0 !important; }
html body .stApp.stApp .kpi::before, html body .stApp.stApp .kpi::after { display: none !important; }
/* cards: one quiet surface with a hairline, no shadow, no coloured top bars; no box inside a box */
html body .stApp.stApp [class*="st-key-card_"] { background: rgba(255,255,255,0.025) !important; box-shadow: none !important;
    border: 1px solid rgba(255,255,255,0.08) !important; border-radius: 12px !important; }
html body .stApp.stApp [class*="st-key-card_"] [class*="st-key-card_"] { background: transparent !important; border: 0 !important; }
html body .stApp.stApp :is(.panel, .pillar, .cc-play, .cc-step) { box-shadow: none !important; background-image: none !important; }
html body .stApp.stApp :is(.panel, .pillar)::before { display: none !important; }
/* Action Centre column heads: a plain label and a count, no coloured bar */
html body .stApp.stApp .kb-head { background: transparent !important; border-top: 0 !important; border-radius: 0 !important;
    border-bottom: 1px solid rgba(255,255,255,0.08) !important; padding: 8px 0 !important; }
html body .stApp.stApp .kb-head b { background: rgba(255,255,255,0.08) !important; color: var(--gp-text) !important; }
/* secondary buttons and menus are quiet outlines, never bright white blocks */
html body .stApp.stApp :is([data-testid="stPopover"] button, [data-testid="stPopoverButton"], button[kind="secondary"]):not(.st-key-top_nav *) {
    background: transparent !important; color: var(--gp-text) !important; border: 1px solid rgba(255,255,255,0.18) !important;
    box-shadow: none !important; background-image: none !important; }
html body .stApp.stApp :is([data-testid="stPopover"] button, button[kind="secondary"]):not(.st-key-top_nav *):hover { border-color: rgba(255,255,255,0.34) !important; }
html body .stApp.stApp :is([data-testid="stPopover"] button, [data-testid="stPopoverButton"]) p { color: var(--gp-text) !important; }
/* member names read as plain text links: no outline box, not even on hover */
html body .stApp.stApp.stApp.stApp :is([class*="st-key-mrow_"], [class*="st-key-cc_w_"]) button,
html body .stApp.stApp.stApp.stApp :is([class*="st-key-mrow_"], [class*="st-key-cc_w_"]) button:hover,
html body .stApp.stApp.stApp.stApp :is([class*="st-key-mrow_"], [class*="st-key-cc_w_"]) button:active,
html body .stApp.stApp.stApp.stApp :is([class*="st-key-mrow_"], [class*="st-key-cc_w_"]) button:focus:not(:focus-visible) {
    border: 0 !important; box-shadow: none !important; outline: none !important; background: transparent !important; }
html body .stApp.stApp :is(button[kind="primary"], button[kind="primaryFormSubmit"]) { background: #B7F34A !important;
    background-image: none !important; color: #0A0F1E !important; border: 0 !important; box-shadow: none !important; }
/* cyan has no job: neutral chips instead */
html body .stApp.stApp .chip-cyan { color: #C9D3E3 !important; background: rgba(255,255,255,0.06) !important; }
/* tabs: a thin lime underline on the open tab */
html body .stApp.stApp [data-baseweb="tab-list"] { border-bottom: 1px solid rgba(255,255,255,0.08) !important; }
html body .stApp.stApp [data-baseweb="tab-highlight"] { background: #B7F34A !important; height: 2px !important; }
/* faded tool tiles on Members read clearly */
html body .stApp.stApp [class*="st-key-mm_tile_"] :is(p, span, small) { opacity: 1 !important; color: var(--gp-muted) !important; }

/* Archie chat: the "AI assistant" tag in sentence case */
html body .stApp.stApp .chat-tag { text-transform: none !important; letter-spacing: 0 !important; }
/* Top bar on laptops: tighter page tabs so the last one ("Smart Comms") isn't cut off */
@media (min-width: 1101px) and (max-width: 1600px) {
  html body .stApp.stApp .st-key-top_nav div[role="radiogroup"] label { padding: 6px 7px !important; }
}
/* Dashboard: priorities and Archie's brief stack on narrow screens the phone check missed */
@media (max-width: 760px) {
  html body .stApp.stApp .st-key-cc_split [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; }
  html body .stApp.stApp .st-key-cc_split [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
    width: 100% !important; flex: 1 1 100% !important; min-width: 100% !important; }
}
"""


def apply_app():
    """After sign-in only: the app's final style layer."""
    st.markdown("<style>" + APP_CSS + "</style>", unsafe_allow_html=True)


def apply():
    from gympulse_reports import DOWNLOAD_CSS
    # the empty marker tells the loading screen these styles are on the page (hide_streamlit_chrome)
    st.markdown("<style>" + CSS + DOWNLOAD_CSS + POLISH_CSS + "</style><span class=\"gp-css-ready\"></span>",
                unsafe_allow_html=True)


PULSE_SVG = ('<svg class="cc-pulse" viewBox="0 0 1200 46" preserveAspectRatio="none">'
             '<path d="M0 30 H470 L500 30 L520 6 L548 44 L572 14 L590 30 H1200" fill="none" '
             'stroke="url(#ccg)" stroke-width="2"/><defs><linearGradient id="ccg" x1="0" x2="1">'
             '<stop offset="0" stop-color="#B7F34A"/><stop offset="1" stop-color="#35D6ED"/>'
             '</linearGradient></defs></svg>')


def landing_top(lockup_uri, icon):
    """Navigation, hero and live product preview."""
    return f"""
    <div class="lx-nav">
      <img src="{lockup_uri}" alt="GYMPULSE AI">
      <div class="lx-nav-links"><a href="#demo">How it works</a><a href="#connect">Works with your software</a><a href="#calculator">Calculator</a><a href="#pricing">Pricing</a></div>
    </div>
    <div class="lx-hero">
      <div>
        <div class="lx-pill"><i>NEW</i> Intelligent member retention for gyms</div>
        <div class="lx-h1">Know who's drifting.<br>Know why.<br><span class="lx-grad">Keep the revenue.</span></div>
        <div class="lx-lead">GYMPULSE AI reads <b>check-ins, renewals and payments</b>,
          spots members who are fading before they cancel, tells you the right play to run,
          and shows you the revenue those actions actually kept.</div>
        <div class="lx-trust">
          <span>{icon('check', 15)} 30-day free trial</span>
          <span>{icon('check', 15)} No card needed</span>
          <span>{icon('check', 15)} Standalone gym operating management platform</span>
          <span>{icon('check', 15)} You choose what gets sent</span>
        </div>
      </div>
      <div class="lx-app">
        <div class="lx-app-bar"><div class="lx-dots"><i></i><i></i><i></i></div>
          <span class="gp-tag live">Today's priorities</span></div>
        <div class="lx-mini-kpis">
          <div class="lx-mk"><span>Revenue at risk</span><b>₦186k</b></div>
          <div class="lx-mk"><span>Retained · 30d</span><b>₦75k</b><em>verified</em></div>
          <div class="lx-mk"><span>Follow-ups due</span><b>4</b></div>
        </div>
        <div class="lx-row hot"><div class="lx-av" style="background:#FF8A5B">AO</div>
          <div><div class="lx-row-n">Member A · High risk</div>
          <div class="lx-row-s">12 → 3 visits a month · 14 days away · renews in 10 days</div></div>
          <div class="lx-play">Trainer check-in</div></div>
        <div class="lx-row"><div class="lx-av" style="background:#FFC44D">KB</div>
          <div><div class="lx-row-n">Member B · Medium risk</div>
          <div class="lx-row-s">Usually trains every 3 days, now 9 away</div></div>
          <div class="lx-play">Class invite</div></div>
        <div class="lx-row"><div class="lx-av" style="background:#B7F34A">CE</div>
          <div><div class="lx-row-n">Member C · Payment overdue</div>
          <div class="lx-row-s">Still visiting · renewal lapsed 3 days ago</div></div>
          <div class="lx-play">Renewal reminder</div></div>
        <div class="lx-bubble"><div class="cc-brief-orb"></div>
          <div><b>Archie:</b> 7 of your 18 fading members renew in the next 30 days.
          Start with them: that is ₦175k of monthly fees.</div></div>
        <div class="lx-note">Illustrative example · not real member data</div>
      </div>
    </div>
    <div class="lx-demo" id="demo">
      <div class="lx-kicker">See it in action</div>
      <div class="lx-h2">Every feature, in under a minute.</div>
      <div class="lx-video">
        <video src="/app/static/gympulse-demo.mp4?v=6" poster="/app/static/gympulse-demo-poster.jpg?v=6"
               autoplay muted loop playsinline controls preload="metadata"
               aria-label="GYMPULSE AI product demo"></video>
      </div>
      <div class="lx-demo-note">Plays muted. Tap the video for sound.</div>
      <div class="lx-demo-cta">
        <a class="lx-btn lx-btn-primary" href="?start=1" target="_self">Book a demo</a>
      </div>
    </div>
    <div class="lx-strip">
      <div><b>Check-in → Radar</b><span>Attendance feeds risk automatically</span></div>
      <div><b>Who · Why · Next</b><span>Every flag explains itself</span></div>
      <div><b>One board</b><span>Plays, follow-ups and outcomes together</span></div>
      <div><b>Verified ₦</b><span>Only confirmed renewals count as saved</span></div>
    </div>
    """


SHOWCASE = [
    ("retain", "Keep members", "Know who's about to leave, and do something about it today",
     "Every member is scored every day from their real check-ins, plan and renewal date. You see who is drifting, "
     "why, and the one thing to do next.", "<b>88%</b> risk · visits down 12 → 3 a month", [
        ("pulse", "Risk Radar", "Every member scored daily, with the reason behind each flag."),
        ("target", "Action Centre", "One board of plays: call, WhatsApp, renewal offer, trainer intro."),
        ("chat", "Follow-up calls", "No reply to a message? A call with a script is set up for your staff."),
        ("gauge", "Prediction check", "Saves every score monthly and shows how many leavers it caught."),
        ("calendar", "Renewal watch", "Who renews in 30 days and is attending less, before it's too late."),
        ("check", "Verified revenue", "Only confirmed renewals count as money saved. No made-up numbers."),
    ]),
    ("grow", "Grow", "Bring more people in, and bring the quiet ones back",
     "Automatic messages, referrals and campaigns that sound like you, sent in your gym's name.",
     "<b>12</b> friends invited this month", [
        ("chat", "Email & WhatsApp reminders", "Renewal reminders, missed-visit check-ins, welcome-backs, birthdays. By email now; WhatsApp is switching on this month."),
        ("users", "Bring-a-friend referrals", "Every member gets an invite link; rewards are tracked for you."),
        ("shield", "HMO & corporate members", "Track covered members, visit history and cover end dates alongside door-access rules."),
        ("sliders", "Campaigns", "Branded emails with your logo for promos, classes and challenges."),
        ("target", "Loyalty & rewards", "Points for visits and renewals, rewards members actually want."),
        ("pulse", "Archie, your AI analyst", "Ask anything about your gym and get answers with the figures."),
    ]),
    ("run", "What GYMPULSE AI reads", "Members, check-ins and payments, managed in one platform",
     "Manage members, check-ins, payments and renewals directly in GYMPULSE AI, with predictive retention intelligence built in.",
     "<b>Live</b> check-ins in GYMPULSE AI", [
        ("users", "Your member list", "Name, phone, plan, fee and expiry date, imported once from any software."),
        ("pulse", "Every door entry", "Recorded automatically through connected facial, fingerprint, card and door-reader hardware."),
        ("download", "Payments and renewals", "Who paid and when, so a missed renewal is caught the same day."),
        ("upload", "Import in minutes", "Import existing member records, visit history and photos from CSV or Excel."),
        ("shield", "Staff logins", "Front desk and trainers see their follow-ups. Revenue stays with you."),
        ("check", "One operating platform", "Manage everyday gym operations and member retention from one place."),
    ]),
    ("trainer", "Keep members coming back", "Give members reasons to stay, and trainers a reason to check in",
     "Members who train with a plan, see their progress and know the gym is quiet stay longer. Members get their "
     "own app with no download, and trainers see which of their clients are going quiet.",
     "<b>Today</b> · 4 sessions · 07:00 leg day", [
        ("pulse", "Member app", "Membership, renewals, visits, rewards, classes and messages; live door credential for connected QR stations."),
        ("target", "Train tab", "Log sets, personal records, progress charts and today's workout."),
        ("gauge", "Gym now", "How busy the gym is right now, and the quietest times today."),
        ("user", "Trainer workspace", "Today's sessions, timetable, availability and their clients."),
        ("calendar", "Weekly trainer reports", "Numbers fill in automatically; trainers add notes for you."),
        ("check", "Machine guides", "A QR code on each machine opens a how-to video and tips."),
    ]),
]


def landing_showcase(icon):
    """Photo-led feature sections for the landing page."""
    rows = []
    for i, (img, kicker, title, sub, tag, feats) in enumerate(SHOWCASE):
        items = "".join(f'<div class="lx-f"><div class="i">{icon(ic, 18)}</div><div><b>{t}</b><span>{d}</span>'
                        f'</div></div>' for ic, t, d in feats)
        rows.append(f'''<div class="lx-show{' flip' if i % 2 else ''}">
          <div class="lx-show-ph" style="background-image:url('PH{img}.jpg')"><div class="tag">{tag}</div></div>
          <div><div class="lx-kicker">{kicker}</div><div class="lx-h2">{title}</div>
          <div class="lx-show-sub">{sub}</div><div class="lx-feat">{items}</div></div></div>''')
    return f'''<div class="lx-sec" id="features">
      <div class="lx-kicker">Everything you need to keep members</div>
      <div class="lx-h2">One operating platform. Every feature on every plan.</div>
      <div class="lx-sub">Manage daily gym operations and member retention in one place. You only pay by the size of your gym.</div>
      <div class="lx-mosaic">
        <div class="ph big" style="background-image:url('PHhero.jpg')"><span>Your gym floor<em>every member scored daily</em></span></div>
        <div class="ph" style="background-image:url('PHlift.jpg')"><span>Strength<em>personal records</em></span></div>
        <div class="ph" style="background-image:url('PHmembers.jpg')"><span>Classes<em>bookings & invites</em></span></div>
        <div class="ph" style="background-image:url('PHropes.jpg')"><span>Challenges<em>visit streaks</em></span></div>
        <div class="ph ph-vid"><video src="PHmachine-guide.mp4?v=1" poster="PHmachine-guide.jpg?v=1" autoplay muted loop
          playsinline preload="metadata" aria-label="A member using a seated cable row machine"></video>
          <i class="ph-play">▶ How to use<b>: seated cable row</b></i><span>Machine guides<em>scan the QR, watch how it works</em></span></div>
      </div>
      {"".join(rows)}
      <div class="lx-count">
        <div><b>24+</b><span>features, all included</span></div>
        <div><b>30 days</b><span>free trial</span></div>
        <div><b>1 min</b><span>to sign up</span></div>
        <div><b>₦</b><span>priced in naira, by gym size</span></div>
      </div>
      <div class="lx-credit">Photos: Pexels</div>
    </div>'''.replace("PH", "/app/static/landing/")


def CONNECT_HTML(icon):
    """Works with what you already use: the three ways member data comes in."""
    return f'''<div class="lx-sec" id="connect">
      <div class="lx-kicker">Your gym, managed in one place</div>
      <div class="lx-h2">Run your gym operations and member retention from one platform.</div>
      <div class="lx-sub">GYMPULSE AI manages member records, check-ins, payments, renewals and staff workflows, with predictive retention intelligence built in.</div>
      <div class="lx-principles">
        <div class="lx-card"><div class="lx-num">MEMBERS</div><div class="lx-ic">{icon('users')}</div>
          <h4>One member database</h4><p>Manage member profiles, plans, expiry dates and attendance in one place. Import your existing records when you start.</p>
          <div class="lx-out">CSV and Excel import</div></div>
        <div class="lx-card"><div class="lx-num">OPERATIONS</div><div class="lx-ic">{icon('pulse')}</div>
          <h4>Daily gym management</h4><p>Manage members, payments and renewals, connect door-access hardware and organise staff workflows.</p>
          <div class="lx-out">Your primary gym system</div></div>
        <div class="lx-card"><div class="lx-num">RETENTION</div><div class="lx-ic">{icon('check')}</div>
          <h4>Predictive retention</h4><p>Spot members whose attendance is slipping, understand the warning signs and take action before they cancel.</p>
          <div class="lx-out">Built into daily operations</div></div>
      </div>
    </div>'''


def landing_sections(icon, bot_svg):
    """Everything below the sign-in card."""
    return CONNECT_HTML(icon) + landing_showcase(icon) + f"""
    <div class="lx-sec">
      <div class="lx-kicker">The retention loop</div>
      <div class="lx-h2">One connected system, from first warning sign to money kept</div>
      <div class="lx-sub">Other systems record what members do. GYMPULSE AI explains what that
        behaviour means, recommends what to do next, and measures whether it worked.</div>
      <div class="lx-loop">
        <div class="lx-card"><div class="lx-num">01 · DATA</div><div class="lx-ic">{icon('users')}</div>
          <h4>Connect your data</h4><p>Members, renewal dates and check-ins managed directly in GYMPULSE AI.</p>
          <div class="lx-out">Members · Payments · Check-ins</div></div>
        <div class="lx-card"><div class="lx-num">02 · DETECT</div><div class="lx-ic">{icon('pulse')}</div>
          <h4>Spot the drift early</h4><p>Each member is compared with their own habits, so a daily lifter who goes quiet is flagged fast.</p>
          <div class="lx-out">Risk Radar · Drop-off alerts</div></div>
        <div class="lx-card"><div class="lx-num">03 · ACT</div><div class="lx-ic">{icon('target')}</div>
          <h4>Run the right play</h4><p>Trainer check-ins, class invites, renewal offers. A ready message in your voice, sent when you approve it.</p>
          <div class="lx-out">Action Centre · Follow-ups</div></div>
        <div class="lx-card"><div class="lx-num">04 · MEASURE</div><div class="lx-ic">{icon('gauge')}</div>
          <h4>Prove the revenue</h4><p>Track renewals, recovered payments and which plays work, kept separate from estimates.</p>
          <div class="lx-out">Payments · Business Insights</div></div>
      </div>
    </div>

    <div class="lx-sec">
      <div class="lx-kicker">Built for owners</div>
      <div class="lx-h2">Answers, not another dashboard to babysit</div>
      <div class="lx-sub">Open GYMPULSE AI and you see who needs you today, why, and what to do about it.</div>
      <div class="lx-grid">
        <div class="lx-card w3"><div class="lx-ic">{icon('target')}</div>
          <h4>Risk that explains itself</h4><p>Every flag answers who, why, when it started and what to do next.</p>
          <div class="lx-story"><b>Why:</b> visits fell from 12 to 3 a month, no check-in for 14 days.<br>
            <b>When:</b> the slide started about 3 weeks ago.<br>
            <b>Next:</b> personal check-in from their trainer before the renewal in 10 days.</div></div>
        <div class="lx-card w3"><div class="lx-ic">{icon('calendar')}</div>
          <h4>Renewals with context</h4><p>A fading member with a renewal due gets a different play from a loyal member whose plan is ending.</p>
          <div class="lx-story"><b>Renewal watch:</b> 7 members renew in 30 days and are attending less.
            Together they pay ₦175k a month.</div></div>
        <div class="lx-card w2"><div class="lx-ic">{icon('check')}</div>
          <h4>Smart door access</h4><p>Verify members with facial recognition, fingerprint and card backup. Expired or restricted memberships are denied at the door.</p></div>
        <div class="lx-card w2"><div class="lx-ic">{icon('chat')}</div>
          <h4>Follow-ups that close</h4><p>Recommended, in progress, done, each with an outcome. One board, no lost tasks.</p></div>
        <div class="lx-card w2"><div class="lx-ic">{icon('shield')}</div>
          <h4>You stay in control</h4><p>Automatic messages go out only for the types you switch on, and you can see who they will reach first. Everything else waits for you to press send. Offers follow your own prices.</p></div>
      </div>
    </div>

    <div class="lx-sec" id="new">
      <div class="lx-kicker">Built for how Nigerian gyms run</div>
      <div class="lx-h2">Branches, signed agreements, HMOs and naira payments</div>
      <div class="lx-sub">The parts of running a gym in Nigeria that generic software leaves out, all included on every plan.</div>
      <div class="lx-grid">
        <div class="lx-card w3"><div class="lx-ic">{icon('users')}</div>
          <h4>Every branch, one login</h4><p>Switch branch at the top of any page, compare branches side by side, and add a new one in seconds. Branch managers only see their own branch.</p>
          <div class="lx-story"><b>Chains save:</b> 10% off each branch with 2 to 4 on a paid plan, 15% with 5 to 9, 20% with 10 or more.</div></div>
        <div class="lx-card w3"><div class="lx-ic">{icon('check')}</div>
          <h4>Membership agreements, signed on a phone</h4><p>Every new member signs your Membership Agreement and Waiver, with a health check and emergency contact, at the front desk or through a WhatsApp link.</p>
          <div class="lx-story"><b>Kept for you:</b> the exact text signed, the signature, the date and a downloadable PDF.</div></div>
        <div class="lx-card w2"><div class="lx-ic">{icon('shield')}</div>
          <h4>HMO members and claims</h4><p>Check-in by HMO ID, weekly visit limits, visit codes, and each month's claim worked out per HMO, with what is still owed.</p></div>
        <div class="lx-card w2"><div class="lx-ic">{icon('calendar')}</div>
          <h4>Corporate plans</h4><p>Staff on a company plan never get payment reminders; the company's HR contact gets one before each renewal.</p></div>
        <div class="lx-card w2"><div class="lx-ic">{icon('download')}</div>
          <h4>Pay in naira</h4><p>Card, bank transfer or USSD through Paystack. Your plan switches on the moment payment is confirmed, with a receipt.</p></div>
      </div>
    </div>

    <div class="lx-sec">
      <div class="lx-kicker">Meet Archie</div>
      <div class="lx-h2">An AI retention analyst that shows its working</div>
      <div class="lx-sub">Archie reads your live gym data, gives you the figures behind every answer,
        and keeps recorded results separate from estimates.</div>
      <div class="lx-archie">
        <div>{bot_svg}
          <div class="lx-q"><span>Who should I call first today?</span><span>Which plays are working?</span>
            <span>Which renewals are at risk?</span><span>What should my staff do today?</span></div></div>
        <div>
          <div class="lx-msg me">What should my staff prioritise today?</div>
          <div class="lx-msg ai">You have <b>18 members with falling attendance</b>. <b>7 of them renew
            within 30 days</b>, worth ₦175,000 a month. Start with those seven: a personal renewal call
            from their trainer. Two follow-ups are also overdue.
            <div class="lx-src">Based on check-ins from the last 60 days · revenue is an estimate</div></div>
        </div>
      </div>
    </div>

    <div class="lx-sec" id="research">
      <div class="lx-kicker">What the research says</div>
      <div class="lx-h2">Members don't quit suddenly. They fade, and the signs show early.</div>
      <div class="lx-sub">GYMPULSE AI is built on what studies and gym data say about why members leave.
        <a href="/why-gym-members-leave-research.html" target="_self" style="color:var(--gp-lime)">Read the full summary, with sources</a>.</div>
      <div class="lx-loop">
        <div class="lx-card"><div class="lx-num">THE FIRST WEEKS</div><div class="lx-ic">{icon('calendar')}</div>
          <h4>Most quit early</h4><p>The riskiest time is the first 45 to 90 days, before training becomes a habit. New habits take about two months on average to stick.</p>
          <div class="lx-out">New-member check-ins</div></div>
        <div class="lx-card"><div class="lx-num">THE STRONGEST SIGN</div><div class="lx-ic">{icon('pulse')}</div>
          <h4>Days without a visit</h4><p>A study of 5,209 fitness-centre members found days away from the gym were among the best predictors of who would leave.</p>
          <div class="lx-out">Daily risk scores</div></div>
        <div class="lx-card"><div class="lx-num">WHAT KEEPS THEM</div><div class="lx-ic">{icon('chat')}</div>
          <h4>Personal contact</h4><p>Industry studies link regular, genuine check-ins from staff, a good start and group classes to more visits and fewer cancellations.</p>
          <div class="lx-out">Action Centre · Follow-ups</div></div>
        <div class="lx-card"><div class="lx-num">IN NIGERIA</div><div class="lx-ic">{icon('gauge')}</div>
          <h4>Every month counts</h4><p>Nigerians spent about ₦32.8 billion on gym subscriptions in 2025, and monthly plans are becoming the norm, so a member can leave at any renewal.</p>
          <div class="lx-out">Renewal watch</div></div>
      </div>
    </div>

    <div class="lx-sec">
      <div class="lx-kicker">Proof, not promises</div>
      <div class="lx-h2">How we count the money you keep</div>
      <div class="lx-sub">A message sent is not a member saved. GYMPULSE AI only counts money kept when it can
        point to the renewal. Risk scores come from a model that is still learning from Nigerian gyms, so we label
        them as estimates wherever they appear.</div>
      <div class="lx-loop">
        <div class="lx-card"><div class="lx-num">01 · FLAGGED</div><div class="lx-ic">{icon('pulse')}</div>
          <h4>The risk is recorded</h4><p>The day a member is flagged, their score, reason and monthly fee are saved.</p></div>
        <div class="lx-card"><div class="lx-num">02 · CONTACTED</div><div class="lx-ic">{icon('chat')}</div>
          <h4>The action is logged</h4><p>Who reached out, how (call, WhatsApp, offer) and when.</p></div>
        <div class="lx-card"><div class="lx-num">03 · RENEWED</div><div class="lx-ic">{icon('check')}</div>
          <h4>Only a payment counts</h4><p>Money is counted as kept only when that member renews or pays after being contacted.</p></div>
        <div class="lx-card"><div class="lx-num">04 · CHECKED</div><div class="lx-ic">{icon('gauge')}</div>
          <h4>The model is marked</h4><p>Every month we check how many of the members who left were flagged in time.</p></div>
      </div>
      <div class="lx-plan-foot">Results from our first pilot gyms will be shared here, with their permission, once they
        have a full month of data.</div>
    </div>

    <div class="lx-sec">
      <div class="lx-kicker">Who's behind it</div>
      <div class="lx-h2">Built in Nigeria, for Nigerian gyms</div>
      <div class="lx-sub">GYMPULSE AI is built by Emmanuel Archibong, a gym member who watched members disappear without
        anyone noticing. You deal with a real person, not a call centre.</div>
      <div class="lx-principles">
        <div class="lx-card"><div class="lx-ic">{icon('chat')}</div><h4>Help when you need it</h4>
          <p>Email <a href="mailto:hello@usegympulseai.com"><b>hello@usegympulseai.com</b></a> or
          <a href="mailto:emmanuel@usegympulseai.com"><b>emmanuel@usegympulseai.com</b></a> for help.</p></div>
        <div class="lx-card"><div class="lx-ic">{icon('shield')}</div><h4>Your members' data stays yours</h4>
          <p>Each gym sees only its own members, protected under Nigeria's Data Protection Act 2023. We use the data
          only to run your account, and members can stop messages at any time. See our Privacy Policy and Data
          Processing Agreement.</p></div>
        <div class="lx-card"><div class="lx-ic">{icon('check')}</div><h4>No check-in system? Fine</h4>
          <p>Your front desk taps each member in on a phone, or you upload your list from Excel. No scanners
          or new hardware needed.</p></div>
      </div>
    </div>

    <div class="lx-cta">
      <h3>Keep more members.<br><span class="lx-grad">Keep more revenue.</span></h3>
      <p>Try every feature free for 30 days. Setting up takes about a minute.</p>
      <div class="lx-demo-cta">
        <a class="lx-btn lx-btn-primary" href="#get-started">Start your free trial</a>
        <a class="lx-btn" href="?demo=book" target="_self">Book a 15-minute demo</a>
      </div>
    </div>
    <div class="lx-foot"><span><a href="/gym-management-software-nigeria.html" target="_self">Member retention platform</a> · <a href="/gym-member-retention.html" target="_self">Keep members from cancelling</a> · <a href="/why-gym-members-leave-research.html" target="_self">Why members leave: the research</a> · <a href="/gym-whatsapp-renewal-reminders.html" target="_self">WhatsApp reminders</a> · <a href="/switch-from-gymmaster-or-excel.html" target="_self">Move to GYMPULSE AI</a> · <a href="/gym-hmo-members.html" target="_self">HMO members</a></span></div>
    <div class="lx-foot"><span>© 2026 GYMPULSE AI LTD · RC 9996401 · Registered in Nigeria</span><span>Calabar, Cross River State · <a href="mailto:hello@usegympulseai.com">hello@usegympulseai.com</a> · <a href="mailto:emmanuel@usegympulseai.com">emmanuel@usegympulseai.com</a></span></div>
    """


# =====================================================================
# Light mode: a real light palette (not an inverted dark theme).
# Applied after every other style layer when the owner picks light mode.
# =====================================================================
LIGHT_CSS = """
html body .stApp.stApp .gp-pill-lime { color: #3F6212; background: #EEF7DC; border-color: #D3E9A8; }
html body .stApp.stApp .gp-pill-cyan { color: #0E7490; background: #E3F6FA; border-color: #B8E6F0; }
html body .stApp.stApp .gp-pill-amber { color: #92400E; background: #FEF3D6; border-color: #F8DE9C; }
html body .stApp.stApp .gp-pill-red { color: #B42318; background: #FDE8E7; border-color: #F6C2BE; }
html body .stApp.stApp .gp-tbl tbody td { color: #0F172A; }
html body .stApp.stApp .gp-tbl thead th { background: #F6F8FB; color: #5B6678; }
html body .stApp.stApp .gp-tbl-wrap { background: #FFFFFF; }

:root, html body {
    --gp-bg: #F4F6FA; --gp-s1: #FFFFFF; --gp-s2: #F1F4F8; --gp-s3: #E9EEF5;
    --gp-line: rgba(15,23,42,0.09); --gp-line-2: rgba(15,23,42,0.16);
    --gp-text: #0F172A; --gp-muted: #5B6678; --gp-dim: #7A8699;
    --gp-lime: #4D7C0F; --gp-cyan: #0E7490;
    --background: #F4F6FA; --surface: #FFFFFF; --surface-light: #F1F4F8; --white: #0F172A;
    --muted: #5B6678; --border: rgba(15,23,42,0.09);
    --surface-1: #FFFFFF; --surface-2: #F1F4F8; --line: rgba(15,23,42,0.09);
    --line-strong: rgba(15,23,42,0.22); --text: #0F172A; --text-muted: #5B6678; --accent: #4D7C0F;
    color-scheme: light;
}
html body .stApp {
    background:
      radial-gradient(1000px 480px at 10% -10%, rgba(183,243,74,0.16), transparent 60%),
      radial-gradient(900px 460px at 95% 0%, rgba(53,214,237,0.12), transparent 60%),
      #F4F6FA !important;
    color: #0F172A !important;
}
/* every piece of text: dark ink first, then the exceptions below */
html body .stApp.stApp.stApp :is(p, span, label, li, h1, h2, h3, h4, h5, h6, b, strong, td, th, dd, dt,
    small, em, div, a:not(.gp-dl):not(.lx-btn)) { color: #0F172A; }
html body .stApp.stApp.stApp :is(input, textarea) {
    color: #0F172A !important; -webkit-text-fill-color: #0F172A !important; caret-color: #0F172A; }
html body .stApp.stApp.stApp :is(input, textarea)::placeholder { color: #94A0B2 !important;
    -webkit-text-fill-color: #94A0B2 !important; }

/* secondary text */
html body .stApp.stApp.stApp :is(.pg-sub, .pg-date, .kpi-hint, .kpi-label, .why, .why *, .cc-sub, .cc-kpi-hint,
    .cc-kpi-label, .cc-step-l, .cc-step-n, .cc-brief-sub, .cc-brief-foot, .cc-story dt, .cc-empty, .section-label,
    .bk-sub, .bk-small, .lx-sub, .lx-demo-note, .pm-gym, .pm-label, .chat-who, .archie-role, .sb-sub,
    .gp-table th, .gp-table .sub, .gp-table-foot, .kb-empty, .bp-sub, .pn, .pillar p, .money,
    [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] *,
    [data-testid="stWidgetLabel"] small, .cc-play-rate) { color: #5B6678 !important; }
html body .stApp.stApp.stApp :is(.cc-sub b, .cc-story dd, .cc-brief li, .cc-brief li *) { color: #1E293B !important; }
/* accent text, deeper so it reads on white */
html body .stApp.stApp.stApp :is(.pg-eyebrow, .cc-eyebrow, .lx-kicker, .cc-story dd b, .archie-status,
    .kicker) { color: #4D7C0F !important; }
html body .stApp.stApp.stApp a:not(.gp-dl):not(.lx-btn):not([data-testid^="stBaseLinkButton"]) { color: #0E7490; }

/* surfaces */
html body .stApp.stApp :is(.kpi, .cc-kpi, .cc-loop, .panel, .pillar, .board-progress, .kb-head, .gp-table-wrap,
    .status-big, .profile-hero, .lx-card, .lx-strip, .bk-done) {
    background: #FFFFFF !important; border: 1px solid rgba(15,23,42,0.08) !important;
    box-shadow: 0 1px 2px rgba(15,23,42,0.04), 0 8px 24px -16px rgba(15,23,42,0.18) !important; }
html body .stApp.stApp .kpi::after { display: none; }
html body .stApp.stApp :is(.cc-hero, .archie-hero) {
    background: radial-gradient(600px 220px at 85% 0%, rgba(53,214,237,0.18), transparent 70%),
                radial-gradient(500px 240px at 0% 100%, rgba(183,243,74,0.22), transparent 70%), #FFFFFF !important;
    border: 1px solid rgba(15,23,42,0.08) !important; box-shadow: 0 10px 30px -18px rgba(15,23,42,0.25) !important; }
html body .stApp.stApp .cc-brief {
    background: radial-gradient(380px 160px at 100% 0%, rgba(53,214,237,0.14), transparent 70%),
                linear-gradient(180deg, rgba(183,243,74,0.14), rgba(183,243,74,0.04)), #FFFFFF !important;
    border: 1px solid rgba(77,124,15,0.25) !important; }
html body .stApp.stApp .cc-step + .cc-step { border-left-color: rgba(15,23,42,0.08) !important; }
html body .stApp.stApp :is(.cc-step-bar, .cc-play-bar, .pbar) { background: #E9EEF5 !important; }
html body .stApp.stApp .gp-table th { background: #F6F8FB !important; }
html body .stApp.stApp .gp-table td { border-bottom-color: rgba(15,23,42,0.06) !important; }
html body .stApp.stApp [data-testid="stVerticalBlock"]:is([class*="st-key-card_"], [class*="st-key-cc_"], .st-key-auth_card) {
    background: #FFFFFF !important; border: 1px solid rgba(15,23,42,0.08) !important;
    box-shadow: 0 1px 2px rgba(15,23,42,0.04), 0 10px 28px -18px rgba(15,23,42,0.2) !important; }
html body .stApp.stApp [data-testid="stExpander"] details { background: #FFFFFF !important;
    border-color: rgba(15,23,42,0.1) !important; }
html body .stApp.stApp [data-testid="stExpander"] summary { background: #FFFFFF !important; color: #0F172A !important; }
html body .stApp.stApp [data-testid="stExpander"] summary:hover { background: #F6F8FB !important; }
html body .stApp.stApp [data-testid="stChatMessage"] { background: #FFFFFF !important;
    border: 1px solid rgba(15,23,42,0.08) !important; }
html body .stApp.stApp [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
    background: #F3F9E6 !important; border-color: rgba(77,124,15,0.25) !important; }
html body .stApp.stApp [data-testid="stChatInput"] { background: #FFFFFF !important; border-color: rgba(15,23,42,0.16) !important; }
html body .stApp.stApp [data-testid="stChatInput"] textarea { background: transparent !important; }
html body .stApp.stApp.stApp [data-testid="stChatInput"],
html body .stApp.stApp.stApp [data-testid="stChatInput"] > div,
html body .stApp.stApp.stApp [data-testid="stChatInput"] [data-baseweb] { background: #FFFFFF !important; }
html body .stApp.stApp.stApp [data-testid="stChatInput"] div:not(:has(button)) { background-color: transparent !important; }

/* inputs, selects, uploads */
html body .stApp.stApp :is([data-testid="stTextInputRootElement"], [data-testid="stTextAreaRootElement"],
    [data-testid="stNumberInputContainer"], [data-testid="stDateInputField"], [data-baseweb="select"] > div,
    [data-baseweb="input"], [data-baseweb="textarea"]) {
    background: #FFFFFF !important; border: 1px solid #D5DCE6 !important; }
html body .stApp.stApp [data-testid="stNumberInputContainer"] button { background: #F1F4F8 !important; }
html body .stApp.stApp :is([data-testid="stSelectbox"], [data-testid="stMultiSelect"], [data-testid="stDateInput"],
    [data-testid="stTimeInput"]) [role="group"] { background: #FFFFFF !important; border: 1px solid #D5DCE6 !important; }
html body .stApp.stApp [data-testid="stRadioOption"]:not([data-selected="true"]) > div > div:first-child:not([data-testid]) {
    background: #FFFFFF !important; border: 1px solid #B8C2D0 !important; }
html body .stApp.stApp [data-testid="stBottom"] > div { background: #F4F6FA !important; }
html, html body { background: #F4F6FA !important; }
html body .stApp.stApp [data-testid="stFileUploaderDropzone"] { background: #FFFFFF !important;
    border: 1px dashed #C7D0DC !important; }
html body [data-baseweb="popover"] :is(ul, [role="listbox"], [data-baseweb="menu"]) {
    background: #FFFFFF !important; border: 1px solid #E3E8EF !important; }
html body [data-baseweb="popover"] :is(li, [role="option"]) , html body [data-baseweb="popover"] :is(li, [role="option"]) * {
    color: #0F172A !important; }
html body [data-baseweb="popover"] [role="option"]:hover, html body [data-baseweb="popover"] [aria-selected="true"] {
    background: #F1F6E8 !important; }
html body [data-testid="stPopoverBody"] { background: #FFFFFF !important; border: 1px solid #E3E8EF !important;
    box-shadow: 0 20px 50px -20px rgba(15,23,42,0.35) !important; }
html body [data-testid="stPopoverBody"] * { color: #0F172A; }
html body [data-testid="stPopoverBody"][data-testid="stPopoverBody"][data-testid="stPopoverBody"] .stButton button,
html body [data-testid="stPopoverBody"][data-testid="stPopoverBody"][data-testid="stPopoverBody"] .stButton button :is(p, span, div) { color: #1F2937 !important; }
html body [data-testid="stPopoverBody"][data-testid="stPopoverBody"][data-testid="stPopoverBody"] .stButton button[data-testid^="stBaseButton-secondary"] {
    background-color: #F4F6FA !important; border: 1px solid #E3E8EF !important; }
html body [data-testid="stPopoverBody"][data-testid="stPopoverBody"][data-testid="stPopoverBody"] .stButton button:hover { background-color: #EEF4E2 !important; }
html body [data-testid="stPopoverBody"][data-testid="stPopoverBody"][data-testid="stPopoverBody"] .stButton button:hover :is(p, span, div) { color: #3F6212 !important; }
html body [data-testid="stPopoverBody"][data-testid="stPopoverBody"][data-testid="stPopoverBody"] .st-key-logout_button_main .stButton button :is(p, span, div) { color: #B42318 !important; }
html body [data-testid="stPopoverBody"][data-testid="stPopoverBody"][data-testid="stPopoverBody"] hr { border-color: #E3E8EF !important; }
html body .stApp.stApp [data-baseweb="tab-list"] { border-bottom-color: rgba(15,23,42,0.1) !important; }
html body .stApp.stApp [data-testid="stAlert"] > div { background: #FFFFFF !important;
    border: 1px solid rgba(15,23,42,0.1) !important; }
html body [data-testid="stToast"] { background: #FFFFFF !important; color: #0F172A !important; }

/* buttons */
html body .stApp.stApp :is(button[kind="secondary"], button[kind="secondaryFormSubmit"],
    [data-testid="stBaseLinkButton-secondary"], [data-testid="stPopover"] > div > button,
    button[data-variant="segmented_control"]) {
    background-color: #FFFFFF !important; border: 1px solid #D5DCE6 !important; color: #0F172A !important;
    box-shadow: 0 1px 2px rgba(15,23,42,0.05) !important; }
html body .stApp.stApp.stApp.stApp :is(button[kind="secondary"], button[kind="secondaryFormSubmit"],
    [data-testid="stBaseLinkButton-secondary"], button[data-variant="segmented_control"]) :is(p, span, div) {
    color: #0F172A !important; }
html body .stApp.stApp button[data-variant="segmented_control"][aria-checked="true"] {
    background-color: #EEF7DC !important; border-color: rgba(77,124,15,0.45) !important; }
html body .stApp.stApp.stApp.stApp button[data-variant="segmented_control"][aria-checked="true"] * { color: #3F6212 !important; }
html body .stApp.stApp.stApp .st-key-brand_home button { background-color: transparent !important;
    border: 0 !important; box-shadow: none !important; }
html body .stApp.stApp :is(button[kind="secondary"], [data-testid="stBaseLinkButton-secondary"]):hover {
    border-color: #8DB33A !important; background: #F7FBEF !important; }
html body .stApp.stApp :is(button[kind="primary"], button[kind="primaryFormSubmit"]) * { color: #0A0F1E !important; }
html body .stApp.stApp button[kind="tertiary"] * { color: #0E7490 !important; }
html body .stApp.stApp .gp-dl { background: #FFFFFF !important; border-color: #D5DCE6 !important; color: #0F172A !important; }
html body .stApp.stApp .gp-dl-primary { background: linear-gradient(100deg, #B7F34A, #35D6ED) !important; border: 0 !important; color: #0A0F1E !important; }

/* top bar */
html body .stApp.stApp .st-key-top_nav { background: rgba(255,255,255,0.75) !important;
    border-bottom: 1px solid rgba(15,23,42,0.08) !important; }
html body .stApp.stApp.stApp .st-key-top_nav div[role="radiogroup"] label p { color: #334155 !important; }
html body .stApp.stApp .st-key-top_nav [data-testid="stRadioOption"][data-selected="true"] {
    background: #EEF7DC !important; box-shadow: inset 0 0 0 1px rgba(77,124,15,0.35) !important; }
html body .stApp.stApp.stApp .st-key-top_nav [data-testid="stRadioOption"][data-selected="true"] p { color: #3F6212 !important; }
html body .stApp.stApp :is(.st-key-top_msg, .st-key-top_menu) button { background: #FFFFFF !important;
    border: 1px solid #D5DCE6 !important; }

/* chips: same tones, readable on white */
html body .stApp.stApp.stApp .chip { background: #F1F4F8 !important; color: #334155 !important; }
html body .stApp.stApp.stApp .chip-lime { background: #EEF7DC !important; color: #3F6212 !important; }
html body .stApp.stApp.stApp .chip-cyan { background: #E3F6FA !important; color: #0E7490 !important; }
html body .stApp.stApp.stApp .chip-amber { background: #FEF3DC !important; color: #B45309 !important; }
html body .stApp.stApp.stApp .chip-red { background: #FDE8E8 !important; color: #B91C1C !important; }
html body .stApp.stApp.stApp .gp-tag { border-color: rgba(15,23,42,0.16) !important; color: #475569 !important; }
html body .stApp.stApp.stApp .gp-tag.ok { color: #3F6212 !important; background: #EEF7DC !important; border-color: rgba(77,124,15,0.3) !important; }
html body .stApp.stApp.stApp .gp-tag.est { color: #B45309 !important; background: #FEF3DC !important; border-color: rgba(180,83,9,0.3) !important; }

/* misc */
html body .stApp.stApp hr, html body .stApp.stApp [data-testid="stDivider"] { border-color: rgba(15,23,42,0.1) !important; }
html body .stApp.stApp .cc-pulse { opacity: .55; }
html body ::selection { background: rgba(183,243,74,0.45); color: #0F172A; }

/* 2026 controls, light mode */
html body .stApp.stApp [data-testid="stTabs"] [role="tablist"],
html body .stApp.stApp [data-testid="stButtonGroup"] [role="radiogroup"] { background: #E6EBF1 !important; }
html body .stApp.stApp.stApp.stApp button[data-variant="segmented_control"]:not([aria-checked="true"]) {
    background: transparent !important; background-color: transparent !important; border: 0 !important;
    box-shadow: none !important; }
html body .stApp.stApp [data-testid="stTabs"] [role="tab"] p,
html body .stApp.stApp.stApp.stApp button[data-variant="segmented_control"] p { color: #64748B !important; }
html body .stApp.stApp.stApp [data-testid="stTabs"] [role="tab"][aria-selected="true"],
html body .stApp.stApp.stApp.stApp.stApp button[data-variant="segmented_control"][aria-checked="true"] {
    background: #FFFFFF !important; border: 0 !important; box-shadow: 0 1px 3px rgba(15,23,42,0.12) !important; }
html body .stApp.stApp.stApp [data-testid="stTabs"] [role="tab"][aria-selected="true"] p,
html body .stApp.stApp.stApp.stApp.stApp button[data-variant="segmented_control"][aria-checked="true"] p {
    color: #0F172A !important; }
"""


def apply_light():
    st.markdown("<style>" + LIGHT_CSS + "</style>", unsafe_allow_html=True)


# =====================================================================================================
# Landing page v3 (approved mockup, 20 Nov 2026): calm, page-like, one idea per section.
# Signature: the visit strip, 30 dots for 30 days, lime when the member came, hollow when they didn't.
# Navy and lime stay; headlines in Instrument Sans Medium with tight tracking, the same face for everything else.
# LANDING3_CSS is added on the landing page only (app.py), so the signed-in app is untouched.
# =====================================================================================================
LANDING3_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500;600;700&display=swap');
html body .stApp.stApp { background: #0A0F1E !important; }
html body .stApp.stApp :is(p, li, label, button, input, a, span, div[data-testid="stMarkdownContainer"]) {
    font-family: 'Instrument Sans', 'Inter', sans-serif; }
html body .stApp.stApp [data-testid="stIconMaterial"] { font-family: 'Material Symbols Rounded' !important; }
.l3 { --l3-text:#F4F7FB; --l3-muted:#93A1B8; --l3-dim:#66748C; --l3-line:rgba(255,255,255,.08); --l3-lime:#B7F34A;
      --l3-red:#FF8A80; --l3-amber:#FFC96B; color: var(--l3-text); max-width: 1120px; margin: 0 auto; }
.l3-serif, html body .stApp.stApp .l3-serif { font-family: 'Instrument Sans', 'Inter', sans-serif !important; font-weight: 500 !important;
      letter-spacing: -0.01em; }
.l3-nav { display: flex; justify-content: space-between; align-items: center; padding: 14px 0 6px; gap: 16px; }
.l3-brand { display:block; flex:0 0 auto; }
.l3-links { align-items:center; gap:18px; }
.l3-menu { position:relative; }
.l3-menu summary { list-style:none; cursor:pointer; color:var(--l3-muted); font-size:14px; padding:10px 2px; white-space:nowrap; }
.l3-menu summary::-webkit-details-marker { display:none; }
.l3-menu summary:after { content:"⌄"; color:var(--l3-dim); margin-left:6px; }
.l3-menu[open] summary,.l3-menu summary:hover { color:var(--l3-text); }
.l3-menu-panel { position:absolute; z-index:30; top:100%; left:-14px; min-width:230px; display:grid; gap:2px;
  padding:10px; border:1px solid rgba(255,255,255,.12); border-radius:12px; background:#111827;
  box-shadow:0 18px 44px rgba(0,0,0,.35); }
html body .stApp.stApp [data-testid="stMarkdownContainer"] .l3-menu-panel a { display:block; padding:9px 10px;
  border-radius:7px; color:var(--l3-muted)!important; font-size:13px!important; white-space:normal; }
html body .stApp.stApp [data-testid="stMarkdownContainer"] .l3-menu-panel a:hover { background:rgba(255,255,255,.06); color:var(--l3-text)!important; }
html body .stApp.stApp [data-testid="stMarkdownContainer"] a.l3-nav-cta,
html body .stApp.stApp [data-testid="stMarkdownContainer"] a.l3-nav-signin { color:var(--l3-text)!important; font-size:14px!important; text-decoration:none!important; white-space:nowrap; }
html body .stApp.stApp [data-testid="stMarkdownContainer"] a.l3-nav-cta { background:var(--l3-lime); color:#0A0F1E!important; padding:9px 13px; border-radius:7px; font-weight:600; }

.l3-nav img { height: 34px; width: auto; }
.l3-links { display: flex; gap: 26px; flex-wrap: wrap; }
html body .stApp.stApp [data-testid="stMarkdownContainer"] .l3-links a { color: var(--l3-muted) !important;
      text-decoration: none !important; font-size: 15px; }
html body .stApp.stApp [data-testid="stMarkdownContainer"] .l3-links a:hover { color: var(--l3-text) !important; }
.l3-hero { padding: 64px 0 24px; max-width: 760px; }
.l3-k { color: var(--l3-muted); font-size: 15px; margin: 0 0 18px; }
.l3-h1 { font-size: clamp(44px, 6.8vw, 84px); line-height: 1.0; margin: 0 0 30px; color: var(--l3-text); }
.l3-h1 em { font-style: normal; color: var(--l3-muted); }
.l3-lead { color: var(--l3-muted); font-size: clamp(17px, 1.6vw, 20px); line-height: 1.55; max-width: 34ch; margin: 0 0 30px; }
.l3-cta { display: flex; align-items: center; gap: 22px; flex-wrap: wrap; }
html body .stApp.stApp [data-testid="stMarkdownContainer"] a.l3-btn { display: inline-block; background: var(--l3-lime);
      color: #0A0F1E !important; text-decoration: none !important; font-weight: 600; font-size: 16px; padding: 13px 22px;
      border-radius: 8px; }
html body .stApp.stApp [data-testid="stMarkdownContainer"] a.l3-btn:hover { background: #C6F76A; }
html body .stApp.stApp [data-testid="stMarkdownContainer"] a.l3-link { color: var(--l3-text) !important; font-size: 16px;
      text-decoration: none !important; border-bottom: 1px solid rgba(255,255,255,.22); padding-bottom: 2px; }
.l3-strip { display: grid; grid-template-columns: repeat(30, minmax(0, 1fr)); gap: 5px; max-width: 760px; }
.l3-strip i { display: block; aspect-ratio: 1; border-radius: 50%; border: 1.5px solid rgba(255,255,255,.18); }
.l3-strip i.v { background: var(--l3-lime); border-color: var(--l3-lime); }
.l3-demo { margin: 6px 0 34px; max-width: 760px; }
.l3-axis { display: flex; justify-content: space-between; font-size: 13px; color: var(--l3-dim); margin-top: 10px; }
.l3-works { border-top: 1px solid var(--l3-line); margin-top: 56px; padding-top: 18px; display: flex; flex-wrap: wrap;
      gap: 8px 26px; align-items: baseline; }
.l3-works small { color: var(--l3-dim); font-size: 13px; width: 100%; }
.l3-works span { color: var(--l3-text); font-size: 15px; }
.l3-sec { padding: 88px 0 8px; }
.l3-n { color: var(--l3-lime); font-size: 15px; margin: 0 0 12px; }
.l3-h2 { font-size: clamp(38px, 5vw, 60px); line-height: 1.02; margin: 0 0 16px; max-width: 18ch; color: var(--l3-text); }
.l3-sub { color: var(--l3-muted); font-size: 18px; line-height: 1.55; max-width: 46ch; margin: 0 0 36px; }
.l3-mem { padding: 20px 0; border-top: 1px solid var(--l3-line); max-width: 760px; }
.l3-mt { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; margin-bottom: 12px; }
.l3-mt b { font-size: 17px; font-weight: 600; }
.l3-mt small { color: var(--l3-muted); font-size: 14px; }
.l3-why { color: var(--l3-muted); font-size: 15px; margin: 12px 0 0 !important; }
.l3-why b { color: var(--l3-text); font-weight: 600; }
.l3-pill { font-size: 13px; font-weight: 600; padding: 4px 10px; border-radius: 999px; white-space: nowrap; }
.l3-red { color: var(--l3-red); background: rgba(255,138,128,.12); }
.l3-amber { color: var(--l3-amber); background: rgba(255,201,107,.12); }
.l3-note { color: var(--l3-dim); font-size: 13px; margin: 14px 0 0; }
.l3-steps { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0; border-top: 1px solid var(--l3-line); }
.l3-steps > div { padding: 24px 28px 8px 0; }
.l3-steps > div + div { padding-left: 28px; border-left: 1px solid var(--l3-line); }
.l3-steps .l3-serif { font-size: 44px; line-height: 1; color: var(--l3-lime); display: block; margin-bottom: 14px; }
.l3-steps b { display: block; font-size: 18px; font-weight: 600; margin-bottom: 6px; }
.l3-steps p { color: var(--l3-muted); font-size: 15px; line-height: 1.55; margin: 0; }
.l3-video { max-width: 1040px; aspect-ratio: 16 / 9; border-radius: 12px; overflow: hidden; border: 1px solid var(--l3-line);
      background: #05070D; }
.l3-video video { width: 100%; height: 100%; display: block; object-fit: cover; }
.l3-end { padding: 96px 0 40px; }
.l3-foot { border-top: 1px solid var(--l3-line); margin-top: 72px; padding: 22px 0 8px; display: flex; flex-wrap: wrap;
      gap: 10px 22px; font-size: 14px; color: var(--l3-dim); }
html body .stApp.stApp [data-testid="stMarkdownContainer"] .l3-foot a { color: var(--l3-muted) !important; text-decoration: none !important; }
.l3-legal { font-size: 13px; color: var(--l3-dim); padding: 6px 0 40px; }
.l3-footer { border-top:1px solid var(--l3-line); margin-top:72px; padding:30px 0 8px; }
.l3-footer-main { display:grid; grid-template-columns:1.45fr repeat(5,minmax(0,1fr)); gap:24px; }
.l3-footer-brand img { width:180px; height:auto; display:block; margin-bottom:12px; }
.l3-footer-brand p { color:var(--l3-muted); font-size:13px; line-height:1.6; max-width:230px; }
html body .stApp.stApp [data-testid="stMarkdownContainer"] .l3-footer-brand a,
html body .stApp.stApp [data-testid="stMarkdownContainer"] .l3-footer-col a,
html body .stApp.stApp [data-testid="stMarkdownContainer"] .l3-footer-bottom a { color:var(--l3-muted)!important; text-decoration:none!important; }
.l3-footer-col { display:flex; flex-direction:column; align-items:flex-start; gap:11px; }
.l3-footer-col b { color:var(--l3-text); font-size:13px; margin-bottom:4px; }
html body .stApp.stApp [data-testid="stMarkdownContainer"] .l3-footer-col a { font-size:12.5px; line-height:1.45; }
.l3-footer-col a:hover,.l3-footer-bottom a:hover { color:var(--l3-lime)!important; }
.l3-footer-bottom { border-top:1px solid var(--l3-line); margin-top:30px; padding:18px 0 30px; display:flex;
  justify-content:space-between; gap:20px; color:var(--l3-dim); font-size:12px; line-height:1.5; }
@media (max-width:980px) { .l3-footer-main { grid-template-columns:repeat(3,minmax(0,1fr)); } }


.l3-cap-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:0 28px; border-top:1px solid var(--l3-line); }
.l3-cap { padding:22px 0 24px; border-bottom:1px solid var(--l3-line); }
.l3-cap b { display:block; font-size:18px; font-weight:600; margin-bottom:8px; color:var(--l3-text); }
.l3-cap p { color:var(--l3-muted); font-size:15px; line-height:1.6; margin:0; }
.l3-proof-note { border-left:2px solid var(--l3-lime); padding:2px 0 2px 16px; color:var(--l3-muted); font-size:14px; max-width:70ch; }
.l3-proof-image { display:block; width:100%; max-width:760px; height:auto; border:1px solid var(--l3-line); border-radius:12px; margin:18px 0; }

.l3-proof-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:18px; margin-top:22px; }
.l3-proof-item { margin:0; border:1px solid var(--l3-line); border-radius:12px; overflow:hidden; background:rgba(255,255,255,.025); }
.l3-proof-item img,.l3-proof-item video { display:block; width:100%; height:auto; max-height:420px; object-fit:contain; background:#05070D; }
.l3-proof-item figcaption { padding:13px 15px 15px; }
.l3-proof-item b { display:block; color:var(--l3-text); font-size:15px; margin-bottom:4px; }
.l3-proof-item span { color:var(--l3-muted); font-size:13px; line-height:1.5; }



/* landing, Dec 2026: nav actions, real screens, short rows */
.l3-nav { flex-direction: row !important; align-items: center !important; }
.l3-nav .l3-links { display:flex; align-items:center; gap:22px; flex-wrap:nowrap; width:auto !important; }
html body .stApp.stApp [data-testid="stMarkdownContainer"] .l3-links a.l3-nav-cta { color:#0A0F1E !important; }
.l3-shot { margin: 0; border: 1px solid var(--l3-line); border-radius: 14px; overflow: hidden; background: #0D1324; }
.l3-shot img { display: block; width: 100%; height: auto; }
.l3-shot picture { display: block; }
.l3-shot-hero { margin-top: 64px; }
.l3-shot figcaption { color: var(--l3-dim); font-size: 13px; padding: 10px 16px; border-top: 1px solid var(--l3-line); }
.l3-list { list-style: none; padding: 0; margin: 8px 0 0; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
  column-gap: 28px; border-top: 1px solid var(--l3-line); }
.l3-list li { margin: 0; padding: 18px 0; border-bottom: 1px solid var(--l3-line); font-size: 18px; color: var(--l3-text); }
.l3-video { margin-top: 8px; }
/* landing layout, Dec 2026: centred heads, feature cards with small drawn pieces of the app, FAQ */
.l3-center { text-align: center; margin-left: auto; margin-right: auto; }
.l3-nav { display: flex; justify-content: space-between; align-items: center; gap: 24px; }
.l3-nav .l3-links { flex: 1; justify-content: center; gap: 28px; }
.l3-nav-end { display: flex; align-items: center; gap: 18px; }
.l3-burger { display: none; position: relative; }
.l3-burger summary { list-style: none; cursor: pointer; width: 44px; height: 44px; display: flex; flex-direction: column;
  justify-content: center; align-items: center; gap: 5px; border: 1px solid rgba(255,255,255,.14); border-radius: 10px; }
.l3-burger summary::-webkit-details-marker { display: none; }
.l3-burger summary i { display: block; width: 18px; height: 2px; background: var(--l3-text); border-radius: 2px; }
.l3-burger-panel { position: absolute; right: 0; top: 52px; z-index: 40; width: min(86vw, 320px); display: grid;
  padding: 8px; border: 1px solid rgba(255,255,255,.12); border-radius: 14px; background: #111A2E; }
html body .stApp.stApp [data-testid="stMarkdownContainer"] .l3-burger-panel a { color: var(--l3-text) !important;
  text-decoration: none !important; font-size: 17px; padding: 13px 12px; border-bottom: 1px solid var(--l3-line); }
html body .stApp.stApp [data-testid="stMarkdownContainer"] .l3-burger-panel a:last-child { border-bottom: 0; }
.l3-hero.l3-center { max-width: 880px; padding-top: 88px; }
.l3-hero.l3-center .l3-h1 { font-size: clamp(44px, 7vw, 88px); }
.l3-hero.l3-center .l3-lead { max-width: 40ch; margin-left: auto; margin-right: auto; }
.l3-hero.l3-center .l3-cta { justify-content: center; }
.l3-hero.l3-center .l3-demo { margin: 48px auto 0; }
.l3-head { text-align: center; max-width: 760px; margin: 0 auto 40px; }
.l3-head .l3-h2 { max-width: none; margin-left: auto; margin-right: auto; }
.l3-head .l3-sub { margin: 0 auto; }
.l3-cards { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px; }
.l3-card { background: #0F1628; border: 1px solid var(--l3-line); border-radius: 20px; padding: 32px; min-width: 0; }
.l3-card-wide { grid-column: 1 / -1; }
.l3-card-t { display: block; font-size: 22px; font-weight: 600; letter-spacing: -0.02em; color: var(--l3-text); margin-bottom: 8px; }
.l3-card-p { color: var(--l3-muted); font-size: 16px; line-height: 1.5; margin: 0 0 24px; max-width: 46ch; }
.l3-ui { background: #0A0F1E; border: 1px solid var(--l3-line); border-radius: 14px; padding: 6px 18px; }
.l3-ui .l3-mem:first-child { border-top: 0; }
.l3-ui .l3-strip { gap: 3px; }
.l3-ui-head { color: var(--l3-dim); font-size: 13px; padding: 12px 0 4px; }
.l3-ui-row { display: flex; align-items: center; gap: 12px; padding: 13px 0; border-top: 1px solid var(--l3-line); }
.l3-ui-head + .l3-ui-row, .l3-ui > .l3-ui-row:first-child { border-top: 0; }
.l3-ui-av { flex: 0 0 36px; height: 36px; border-radius: 50%; display: grid; place-items: center; font-size: 13px;
  font-weight: 600; color: var(--l3-text); border: 1px solid rgba(255,255,255,.18); }
.l3-ui-main { flex: 1; min-width: 0; }
.l3-ui-main b { display: block; font-size: 15px; font-weight: 600; color: var(--l3-text); }
.l3-ui-main small { display: block; font-size: 13px; color: var(--l3-muted); line-height: 1.4; }
.l3-ui-pill { flex: 0 0 auto; font-size: 13px; font-weight: 600; padding: 4px 10px; border-radius: 999px; }
.l3-ui-ok { color: var(--l3-lime); background: rgba(183,243,74,.12); }
.l3-ui-bad { color: var(--l3-red); background: rgba(255,138,128,.12); }
.l3-ui-warn { color: var(--l3-amber); background: rgba(255,201,107,.12); }
.l3-ui-info { color: #CFD8E6; background: rgba(255,255,255,.08); }
.l3-card-split { display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr); gap: 40px; align-items: center; }
.l3-wa { margin: 0; border-radius: 16px; overflow: hidden; border: 1px solid var(--l3-line); max-width: 340px; justify-self: center; }
.l3-wa img { display: block; width: 100%; height: auto; }
.l3-chat { padding: 18px; }
.l3-q { margin: 0 0 12px auto !important; max-width: 80%; width: fit-content; background: rgba(183,243,74,.14);
  color: var(--l3-text); padding: 10px 14px; border-radius: 14px 14px 4px 14px; font-size: 15px; }
.l3-a { margin: 0 !important; max-width: 92%; background: #151E33; color: #D5DDEA; padding: 12px 14px;
  border-radius: 14px 14px 14px 4px; font-size: 15px; line-height: 1.5; }
.l3-a b { color: var(--l3-text); }
.l3-steps3 { list-style: none; padding: 0; margin: 0; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 20px; }
.l3-steps3 li { margin: 0; background: #0F1628; border: 1px solid var(--l3-line); border-radius: 20px; padding: 28px; }
.l3-steps3 span { display: inline-grid; place-items: center; width: 36px; height: 36px; border-radius: 50%;
  background: var(--l3-lime); color: #0A0F1E; font-weight: 700; margin-bottom: 18px; }
.l3-steps3 b { display: block; font-size: 19px; font-weight: 600; color: var(--l3-text); margin-bottom: 6px; }
.l3-steps3 p { color: var(--l3-muted); font-size: 15px; line-height: 1.55; margin: 0; }
.l3-list { max-width: 900px; margin-left: auto !important; margin-right: auto !important; }
.l3-faq { max-width: 760px; margin: 0 auto; border-top: 1px solid var(--l3-line); }
.l3-faq-i { border-bottom: 1px solid var(--l3-line); }
.l3-faq-i summary { list-style: none; cursor: pointer; display: flex; justify-content: space-between; gap: 16px;
  padding: 22px 0; font-size: 18px; font-weight: 500; color: var(--l3-text); }
.l3-faq-i summary::-webkit-details-marker { display: none; }
.l3-faq-i summary::after { content: "+"; color: var(--l3-muted); font-size: 24px; line-height: 1; }
.l3-faq-i[open] summary::after { content: "–"; }
.l3-faq-i p { color: var(--l3-muted); font-size: 16px; line-height: 1.6; margin: 0 0 22px !important; max-width: 62ch; }
.l3-band { margin-top: 96px; text-align: center; background: #0F1628; border: 1px solid var(--l3-line); border-radius: 24px; padding: 64px 24px; }
.l3-band .l3-h2 { margin-left: auto; margin-right: auto; }
.l3-band .l3-sub { margin: 0 auto 28px; }
.l3-band .l3-cta { justify-content: center; }
html body .stApp.stApp :is(.lx-sec) :is(.lx-kicker, .lx-h2, .lx-sub) { text-align: center !important; margin-left: auto !important; margin-right: auto !important; }
@media (max-width: 900px) {
  .l3-hide-s { display: none !important; }
  .l3-burger { display: block; }
  .l3-nav-end { gap: 10px; }
}
@media (max-width: 760px) {
  .l3-hero.l3-center { padding-top: 48px; }
  .l3-head { margin-bottom: 28px; }
  .l3-cards, .l3-steps3 { grid-template-columns: 1fr; gap: 14px; }
  .l3-card { padding: 22px 18px; border-radius: 16px; }
  .l3-card-split { grid-template-columns: 1fr; gap: 24px; }
  .l3-ui { padding: 4px 14px; }
  .l3-steps3 li { padding: 22px; }
  .l3-faq-i summary { font-size: 17px; padding: 18px 0; }
  .l3-band { padding: 44px 18px; margin-top: 64px; border-radius: 18px; }
}
/* the Streamlit-built blocks line up with the rest of the page */
html body .stApp.stApp :is(.lx-sec, .lx-auth-head, .lx-tiers, .lx-compare, .lx-demo-cta, .lx-plan-foot) {
  max-width: 1120px !important; margin-left: auto !important; margin-right: auto !important; }
html body .stApp.stApp .lx-demo-cta { justify-content: flex-start !important; }
html body .stApp.stApp .lx-plan-foot { text-align: left !important; }
/* sign-in: the Gym owner / Member choice shows both options in full; legal links wrap instead of cutting off */
html body .stApp.stApp :is(.st-key-who_login, .st-key-calc_save) [data-testid="stButtonGroup"] > div { overflow: visible !important; max-width: none !important;
  -webkit-mask-image: none !important; mask-image: none !important; }
html body .stApp.stApp .st-key-who_login button { flex: 0 0 auto !important; }
html body .stApp.stApp :is(.st-key-open_terms, .st-key-open_privacy, .st-key-open_dpa) button p {
  white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }
/* plan cards: name, size and price only; the table below has the detail */
html body .stApp.stApp .lx-tier .lx-tier-line { display: none !important; }
html body .stApp.stApp .lx-tier .lx-tier-prices { margin-top: 18px; }
html body .stApp.stApp .st-key-lx_calc { max-width: 1120px !important; background: #111A2E !important; }
html body .stApp.stApp .lx-calc-big.keep b { background: none !important; color: #B7F34A !important; -webkit-text-fill-color: #B7F34A !important; }
@media (max-width: 760px) {
  .l3-hide-s { display: none !important; }
  .l3-nav .l3-links { gap: 14px; }
  html body .stApp.stApp [data-testid="stMarkdownContainer"] .l3-links a.l3-nav-cta { padding: 9px 12px; }
  .l3-nav img { height: 28px; }
  .l3-shot-hero { margin-top: 40px; }
  .l3-list { grid-template-columns: 1fr; }
  .l3-list li { font-size: 17px; padding: 15px 0; }
  .l3-footer-main { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  /* calculator: one column on phones, so the numbers and the "1 in 3" choice fit */
  html body .stApp.stApp .st-key-lx_calc [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; gap: 18px !important; }
  html body .stApp.stApp .st-key-lx_calc [data-testid="stColumn"] { width: 100% !important; flex: 1 1 100% !important; min-width: 100% !important; }
  html body .stApp.stApp .st-key-lx_calc { padding: 18px 16px !important; }
  /* plan table: the first column stays put while the plans scroll sideways */
  html body .stApp.stApp .lx-compare th:first-child, html body .stApp.stApp .lx-compare td:first-child {
    position: sticky; left: 0; z-index: 1; background: #111A2E; min-width: 132px; }
}

/* the older landing blocks that stay (calculator, sign-in, pricing): same calm voice */
html body .stApp.stApp :is(.lx-kicker) { text-transform: none !important; letter-spacing: 0 !important; color: #B7F34A !important;
      font-size: 15px !important; font-weight: 500 !important; text-align: left !important; }
html body .stApp.stApp :is(.lx-h2) { font-family: 'Instrument Sans', 'Inter', sans-serif !important; font-weight: 500 !important;
      font-size: clamp(38px, 5vw, 60px) !important; line-height: 1.02 !important; letter-spacing: -0.035em !important;
      text-align: left !important; max-width: 18ch; margin-left: 0 !important; }
html body .stApp.stApp :is(.lx-sub) { text-align: left !important; margin-left: 0 !important; font-size: 18px !important; }
html body .stApp.stApp :is(.lx-sec, .lx-auth-head) { text-align: left !important; padding-top: 88px !important; }
html body .stApp.stApp :is(.lx-tier, .lx-calc-big, .lx-compare) { box-shadow: none !important; background-image: none !important; }
html body .stApp.stApp :is(.lx-tier-name, .lx-tier-who) { text-transform: none !important; letter-spacing: 0 !important; }
html body .stApp.stApp .lx-btn-primary { background: #B7F34A !important; box-shadow: none !important; }
html body .stApp.stApp .lx-auth-head .lx-h2 { max-width: none !important; }
html body .stApp.stApp :is(.lx-tier, .lx-tier.rec, .lx-calc, .lx-calc-big, [class*="st-key-calc"]) {
    box-shadow: none !important; background-image: none !important; }
html body .stApp.stApp .lx-tier.rec::before, html body .stApp.stApp .lx-tier::after { display: none !important; }
html body .stApp.stApp .lx-tier-who { color: #93A1B8 !important; }
html body .stApp.stApp .lx-tier-rec { background: transparent !important; color: #B7F34A !important; border: 1px solid rgba(183,243,74,.4) !important; }

@media (max-width: 760px) {
  .l3-proof-grid { grid-template-columns:1fr; }
  .l3-cap-grid { grid-template-columns:1fr; }
  .l3-nav { align-items:flex-start; flex-direction:column; gap:10px; }
  .l3-nav .l3-links { display:flex; flex-wrap:wrap; gap:8px 14px; width:100%; }
  .l3-menu summary { font-size:13px; padding:8px 0; }
  .l3-menu-panel { position:static; min-width:0; width:min(86vw,340px); margin:2px 0 8px; }
  .l3-nav-cta,.l3-nav-signin { padding:8px 0; }
  .l3-footer-main { grid-template-columns:repeat(2,minmax(0,1fr)); gap:26px 18px; }
  .l3-footer-brand { grid-column:1/-1; }
  .l3-footer-bottom { flex-direction:column; gap:10px; }

  .l3-hero { padding-top: 34px; }
  .l3-strip { gap: 3px; }
  .l3-steps { grid-template-columns: 1fr; }
  .l3-steps > div, .l3-steps > div + div { padding: 22px 0 6px; border-left: 0; border-top: 1px solid var(--l3-line); }
  .l3-steps > div:first-child { border-top: 0; }
  .l3-sec { padding-top: 64px; }
  html body .stApp.stApp :is(.lx-sec, .lx-auth-head) { padding-top: 64px !important; }
}
/* Owner dashboard: deliberate mobile-first reading order and touch targets. */
@media (max-width: 760px) {
  html body .stApp .cc-pri-name { font-size: 19px !important; line-height: 1.25 !important; letter-spacing: -.2px; }
  html body .stApp .cc-story { display: grid !important; grid-template-columns: 1fr !important; gap: 2px !important; margin-top: 13px !important; padding-top: 12px !important; border-top: 1px solid rgba(255,255,255,.09); }
  html body .stApp .cc-story dt { font-size: 10px !important; color: var(--gp-lime) !important; padding-top: 8px !important; }
  html body .stApp .cc-story dd { font-size: 15px !important; line-height: 1.55 !important; color: #E2E9F3 !important; }
  html body .stApp .cc-brief { padding: 20px 18px !important; margin: 8px 0 16px !important; }
  html body .stApp .cc-brief-title { font-size: 18px !important; }
  html body .stApp .cc-brief-sub { font-size: 12px !important; line-height: 1.45 !important; }
  html body .stApp .cc-brief li { font-size: 15px !important; line-height: 1.65 !important; margin: 0 0 11px !important; }
  html body .stApp .cc-watch-due { padding: 0 0 10px 10px; }
  html body .stApp [class*="st-key-cc_watch_m_"] { padding: 8px 10px 2px !important; margin: 8px 0 !important; border-bottom: 1px solid rgba(255,255,255,.08) !important; }
  html body .stApp [class*="st-key-cc_watch_m_"] button { justify-content: flex-start !important; text-align: left !important; min-height: 44px !important; padding: 4px 0 !important; background: transparent !important; border: 0 !important; box-shadow: none !important; }
  html body .stApp [class*="st-key-cc_watch_m_"] button p { font-size: 16px !important; font-weight: 700 !important; color: var(--gp-text) !important; white-space: normal !important; text-align: left !important; }
  html body .stApp [class*="st-key-card_cc_m_"] { padding: 16px !important; margin: 10px 0 !important; }
  html body .stApp [class*="st-key-card_cc_m_"] button { min-height: 46px !important; }
  html body .stApp .cc-kpi-hint { font-size: 12px !important; }
}

"""


def _l3_strip(pattern):
    return '<div class="l3-strip" aria-hidden="true">' + "".join(
        f'<i class="{"v" if c == "1" else ""}"></i>' for c in pattern) + "</div>"


def landing3_top(lockup_uri):
    """Navigation, a centred hero with one member's visit strip, and a real screen from the app."""
    links = ('<a href="#features" target="_self">Features</a><a href="#how" target="_self">How it works</a>'
             '<a href="#pricing" target="_self">Pricing</a><a href="#faq" target="_self">Questions</a>')
    return f"""
    <div class="l3">
      <div class="l3-nav"><a class="l3-brand" href="/" target="_self"><img src="{lockup_uri}" alt="GYMPULSE AI"></a>
        <nav class="l3-links l3-hide-s" aria-label="Main navigation">{links}</nav>
        <div class="l3-nav-end">
          <a class="l3-nav-signin l3-hide-s" href="#get-started" target="_self">Sign in</a>
          <a class="l3-nav-cta" href="?start=1" target="_self">Start free trial</a>
          <details class="l3-burger"><summary aria-label="Menu"><i></i><i></i><i></i></summary>
            <div class="l3-burger-panel">{links}<a href="#get-started" target="_self">Sign in</a></div></details>
        </div>
      </div>
      <div class="l3-hero l3-center">
        <p class="l3-k">Gym management and member retention, built for Nigerian gyms</p>
        <div class="l3-h1 l3-serif" role="heading" aria-level="1">Members don't cancel. <em>They stop coming.</em></div>
        <p class="l3-lead">Members, the door, payments and renewals in one place, and a list of who to call before they leave.</p>
        <div class="l3-cta"><a class="l3-btn" href="?start=1" target="_self">Start your free trial</a>
          <a class="l3-link" href="?demo=book" target="_self">Book a demo</a></div>
        <div class="l3-demo">{_l3_strip("110101101101101011000000000000")}
          <div class="l3-axis"><span>1 Oct</span><span>Last visit 18 Oct</span><span>Today</span></div></div>
      </div>
      <figure class="l3-shot l3-shot-hero"><picture><source media="(max-width: 760px)" srcset="/app/static/landing/app/dashboard-m.jpg?v=1"><img src="/app/static/landing/app/dashboard.jpg?v=1" width="1600" height="904"
        alt="The GYMPULSE AI Dashboard: today's priorities, renewals due and members drifting away" loading="eager"></picture>
        <figcaption>The Dashboard, with demo data</figcaption></figure>
    </div>
    """


def _landing_proof_gallery(supabase):
    """Render founder-published proof media from the public email-assets bucket."""
    if supabase is None:
        return ""
    try:
        raw = supabase.storage.from_("email-assets").download("website-proof/manifest.json")
        if hasattr(raw, "read"):
            raw = raw.read()
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        items = json.loads(raw or "{}").get("items", [])
    except Exception:
        return ""
    cards = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or not item.get("active"):
            continue
        url = str(item.get("url") or "")
        if not url.startswith("https://") or "/storage/v1/object/public/email-assets/website-proof/" not in url:
            continue
        title = html.escape(str(item.get("title") or "GYMPULSE AI product proof"))
        caption = html.escape(str(item.get("caption") or ""))
        if item.get("type") == "video":
            media = f'<video src="{html.escape(url, quote=True)}" controls playsinline preload="metadata" aria-label="{title}"></video>'
        else:
            media = f'<img src="{html.escape(url, quote=True)}" alt="{title}" loading="lazy">'
        cards.append(f'<figure class="l3-proof-item">{media}<figcaption><b>{title}</b><span>{caption}</span></figcaption></figure>')
    return '<div class="l3-proof-grid">' + "".join(cards) + '</div>' if cards else ""


def _ui_row(initials, name, sub, pill, tone):
    return (f'<div class="l3-ui-row"><span class="l3-ui-av">{initials}</span><div class="l3-ui-main"><b>{name}</b>'
            f'<small>{sub}</small></div><span class="l3-ui-pill l3-ui-{tone}">{pill}</span></div>')


def landing3_story(supabase=None):
    """Feature cards with small, crisp pieces of the app, how it works, and the walkthrough video."""
    proof_gallery = _landing_proof_gallery(supabase)
    a = _l3_strip("101101011010110100000000000000")
    b = _l3_strip("110110110101101101000001000000")
    c = _l3_strip("011011011011010110110110110110")
    proof = (f"""<div class="l3-sec" id="proof"><div class="l3-head">
        <p class="l3-n">From the founder</p>
        <div class="l3-h2 l3-serif" role="heading" aria-level="2">Screens and stories from real gyms.</div></div>
        {proof_gallery}</div>""" if proof_gallery else "")
    door = (_ui_row("AA", "Aisha Adebayo", "Face, 06:42", "Let in", "ok")
            + _ui_row("UN", "Uche Nwosu", "Fingerprint, 06:58. Membership ended 2 Dec", "Stopped", "bad")
            + _ui_row("FE", "Funke Ekwueme", "Face, 07:15", "Let in", "ok"))
    renew = (_ui_row("VO", "Victoria Okafor", "Reminder sent on WhatsApp", "Sent", "info")
             + _ui_row("VO", "Paid ₦25,000", "Card, through Paystack", "Paid", "ok")
             + _ui_row("VO", "Renewed to 20 Jan 2027", "Saved for you. No receipt to check", "Renewed", "ok"))
    action = (_ui_row("AA", "Call Aisha Adebayo", "Renewal offer. Trains every 2 days, now 46 away", "Today", "bad")
              + _ui_row("ID", "Message Ifeoma Danjuma", "Visits fell from 3 to 0 a month", "This week", "warn")
              + _ui_row("FA", "Fatima Afolabi came back", "Checked in after your call", "Kept", "ok"))
    return f"""
    <div class="l3" id="features">
      <div class="l3-sec">
        <div class="l3-head">
          <p class="l3-n">What it does</p>
          <div class="l3-h2 l3-serif" role="heading" aria-level="2">Run the gym. Keep the members.</div>
          <p class="l3-sub">Every plan includes every feature.</p>
        </div>
        <div class="l3-cards">
          <article class="l3-card" id="retention">
            <b class="l3-card-t">Risk Radar</b>
            <p class="l3-card-p">Each member is compared with their own habit, so you see who is drifting.</p>
            <div class="l3-ui">
              <div class="l3-mem"><div class="l3-mt"><b>Aisha Adebayo</b><span class="l3-pill l3-red">Call today</span></div>{a}</div>
              <div class="l3-mem"><div class="l3-mt"><b>Kelechi Ibrahim</b><span class="l3-pill l3-amber">This week</span></div>{b}</div>
              <div class="l3-mem"><div class="l3-mt"><b>Funke Ekwueme</b><small>Training well</small></div>{c}</div>
            </div>
          </article>
          <article class="l3-card" id="door">
            <b class="l3-card-t">Door access</b>
            <p class="l3-card-p">Face or fingerprint on Hikvision terminals. Expired members are stopped. The exit always opens.</p>
            <div class="l3-ui"><div class="l3-ui-head">Today at the door</div>{door}</div>
          </article>
          <article class="l3-card l3-card-wide" id="renewals">
            <div class="l3-card-split">
              <div>
                <b class="l3-card-t">Renewals that happen on their own</b>
                <p class="l3-card-p">A reminder goes out with the member's own pay link. They pay through Paystack and the
                  membership is extended for them. With auto-renew, the card is charged on the due date.</p>
                <div class="l3-ui">{renew}</div>
              </div>
              <figure class="l3-wa"><img src="/app/static/landing/app/renew-whatsapp.jpg?v=2" width="704" height="1013"
                alt="A renewal reminder on WhatsApp with the member's own pay link" loading="lazy"></figure>
            </div>
          </article>
          <article class="l3-card" id="action">
            <b class="l3-card-t">Action Centre</b>
            <p class="l3-card-p">One list for your team: who to contact, why, and what to offer.</p>
            <div class="l3-ui"><div class="l3-ui-head">Suggested today</div>{action}</div>
          </article>
          <article class="l3-card" id="archie">
            <b class="l3-card-t">Archie</b>
            <p class="l3-card-p">Ask about your gym in plain English. Answers come from your own records.</p>
            <div class="l3-ui l3-chat">
              <p class="l3-q">Which renewals are at risk this month?</p>
              <p class="l3-a"><b>23 members</b> renew in the next 30 days and are coming less than last month.
                Start with <b>Aisha Adebayo</b>: she usually trains every 2 days and renews today.</p>
            </div>
          </article>
        </div>
        <p class="l3-note l3-center">Names and figures are from the GYMPULSE AI demo gym.</p>
      </div>

      <div class="l3-sec" id="how">
        <div class="l3-head">
          <p class="l3-n">How it works</p>
          <div class="l3-h2 l3-serif" role="heading" aria-level="2">Three steps to get started.</div>
        </div>
        <ol class="l3-steps3">
          <li><span>1</span><b>Bring your members in</b><p>Import from CSV or Excel, or add them one by one.</p></li>
          <li><span>2</span><b>Connect your door</b><p>Optional. Link Hikvision face or fingerprint terminals, and check-ins record themselves.</p></li>
          <li><span>3</span><b>Let renewals run</b><p>Reminders, payments and renewals happen in the background. You get a list of who to call.</p></li>
        </ol>
      </div>

      <div class="l3-sec" id="gym-operations">
        <div class="l3-head">
          <p class="l3-n">Also included</p>
          <div class="l3-h2 l3-serif" role="heading" aria-level="2">Everything else your gym runs on.</div>
        </div>
        <ul class="l3-list">
          <li>Member portal</li>
          <li>Trainers and PT sessions</li>
          <li id="smart-communications">Smart Communications</li>
          <li>Loyalty and referrals</li>
          <li>Payment health checks</li>
          <li>Staff roles and access</li>
          <li>Branches</li>
          <li>Monthly owner reports</li>
          <li>Digital waivers</li>
        </ul>
      </div>

      <div class="l3-sec" id="demo">
        <div class="l3-head">
          <p class="l3-n">Walkthrough</p>
          <div class="l3-h2 l3-serif" role="heading" aria-level="2">See it running.</div>
        </div>
        <div class="l3-video"><video src="/app/static/gympulse-demo.mp4?v=8" poster="/app/static/gympulse-demo-poster.jpg?v=8"
          muted loop playsinline controls preload="none" aria-label="GYMPULSE AI product walkthrough"></video></div>
        <p class="l3-note l3-center">Recorded in the demo gym. Names and figures are demo data.</p>
      </div>
      {proof}
    </div>
    """


_FAQ = [
    ("Does GYMPULSE AI replace my gym software?",
     "Yes. It runs members, check-ins, payments, renewals and staff work in one place. You can bring your existing "
     "member records in from CSV or Excel."),
    ("Which door terminals work with it?",
     "Hikvision face and fingerprint terminals. The terminals are bought and installed separately, and the setup is "
     "tested with you. Exit doors always open, even when the internet is down."),
    ("How do members pay?",
     "By card, bank transfer or USSD through Paystack. The money goes to your gym, and the renewal is recorded "
     "automatically. Members can choose to renew automatically with a saved card."),
    ("Does it send WhatsApp messages?",
     "Yes, from your gym's WhatsApp with a tap. Fully automatic WhatsApp messages start once Meta approves your "
     "message templates. Email works from day one."),
    ("How does Risk Radar know who is drifting?",
     "It compares each member with their own visit habit and tells you the reason in plain words. The model was "
     "trained on synthetic data, so treat its scores as a guide and check the visit history it shows."),
    ("Where is my data kept?",
     "In Supabase's data centre in Frankfurt, Germany. When you ask Archie a question, member names and visit "
     "details are shared with its AI service to answer; phone numbers and emails are not."),
    ("Can I try it first?",
     "Yes. Every feature is free for 30 days, with no card needed."),
]


def landing3_end(lockup_uri=""):
    """Questions, the closing call to action and the footer."""
    logo = f'<img src="{lockup_uri}" alt="GYMPULSE AI">' if lockup_uri else '<b>GYMPULSE AI</b>'
    faq = "".join(f'<details class="l3-faq-i"><summary>{html.escape(q)}</summary><p>{html.escape(a)}</p></details>'
                  for q, a in _FAQ)
    return f"""
    <div class="l3">
      <div class="l3-sec" id="faq">
        <div class="l3-head">
          <p class="l3-n">Questions</p>
          <div class="l3-h2 l3-serif" role="heading" aria-level="2">What gym owners ask us.</div>
        </div>
        <div class="l3-faq">{faq}</div>
      </div>
      <div class="l3-band">
        <div class="l3-h2 l3-serif" role="heading" aria-level="2">Call them while one call is still enough.</div>
        <p class="l3-sub">Every feature free for 30 days.</p>
        <div class="l3-cta"><a class="l3-btn" href="?start=1" target="_self">Start your free trial</a>
          <a class="l3-link" href="?demo=book" target="_self">Book a demo</a></div>
      </div>
      <footer class="l3-footer">
        <div class="l3-footer-main">
          <div class="l3-footer-brand">{logo}
            <p>Gym management and member retention software.</p>
            <a href="mailto:hello@usegympulseai.com">hello@usegympulseai.com</a>
          </div>
          <div class="l3-footer-col"><b>Product</b>
            <a href="#retention" target="_self">Risk Radar</a>
            <a href="#door" target="_self">Door access</a>
            <a href="#renewals" target="_self">Renewals</a>
            <a href="#action" target="_self">Action Centre</a>
            <a href="#archie" target="_self">Archie</a>
          </div>
          <div class="l3-footer-col"><b>Compare</b>
            <a href="/switch-from-gymmaster-or-excel.html" target="_self">Switch to GYMPULSE AI</a>
            <a href="/gym-management-software-nigeria.html" target="_self">Gym management software</a>
          </div>
          <div class="l3-footer-col"><b>Resources</b>
            <a href="/why-gym-members-leave-research.html" target="_self">Retention research</a>
            <a href="/gym-whatsapp-renewal-reminders.html" target="_self">WhatsApp reminders</a>
            <a href="/case-study.html" target="_self">Case study</a>
            <a href="#faq" target="_self">Questions</a>
          </div>
          <div class="l3-footer-col"><b>Company</b>
            <a href="?demo=book" target="_self">Book a demo</a>
            <a href="#pricing" target="_self">Pricing</a>
            <a href="mailto:hello@usegympulseai.com">Support</a>
            <a href="mailto:emmanuel@usegympulseai.com">Company enquiries</a>
          </div>
        </div>
        <div class="l3-footer-bottom">
          <span>© 2026 GYMPULSE AI LTD, RC 9996401. Registered in Nigeria, Calabar, Cross River State.</span>
        </div>
      </footer>
    </div>
    """
