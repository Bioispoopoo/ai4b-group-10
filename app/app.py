"""
Pallet Optimizer: the Q7 working application (Streamlit).

    streamlit run app/app.py

The picker types an order in Dutch or English. The Q6 agent (app/agent.py) reads it
and plans, asks or escalates; the plan itself always comes from the Python planner
(app/pallet.py). Without an API key the app runs in DEMO MODE: the order is read by
the fixed text rules (the Q6 baseline) and no language model is called.

Screens: an overview (order, checks, pallet drawing, table), a step-by-step build mode
(one layer at a time), and a plan editor in which every change is safety-checked.
"""
import base64
import datetime
import html
import os
import re
import time

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import agent
from agent import BOXES, rule_parse, run_agent
from view3d import pallet_figure
from pallet import (MAX_LOAD_HEIGHT, MAX_LOAD_WEIGHT, PALLET_L, PALLET_W, SAFETY_MARGIN,
                    baseline_plan, boxes_per_layer, build_layers, lower_bound, plan_order)

st.set_page_config(page_title="Pallet Optimizer", page_icon="📦", layout="wide",
                   initial_sidebar_state="collapsed")

EXAMPLES = {
    # plans (the Q8 user-test orders X and Y are deliberately not listed here)
    "Plan · ordinary order (3 pallets)": "Order 5512: box 43 x 69, box 49 x 31, box 7 x 78",
    "Plan · small order (1 pallet)": "box 12 x 63, box 3 x 22",
    "Plan · two half layers (why 2 pallets?)": "box 12 x 40, box 3 x 25",
    "Plan · many box types (6 types)": "box 1 x 30, box 2 x 45, box 4 x 12, box 9 x 20, box 16 x 24, box 29 x 52",
    "Plan · large order (4 types)": "box 35 x 74, box 24 x 60, box 42 x 50, box 43 x 12",
    "Plan · heaviest boxes": "box 41 x 60, box 48 x 50, box 50 x 40",
    "Plan · strong and weak boxes mixed": "box 7 x 78, box 19 x 96, box 11 x 90",
    "Plan · close to the crush limit (warnings)": "box 31 x 400",
    "Plan · very big order (17 pallets)": "box 8 x 1000",
    "Plan · same box on two lines": "box 8: 50, box 44: 35, and another box 8: 20",
    "Plan · words and Dutch": "Doos 22 x zestig, box 5 x 18",
    "Plan · Dutch sentence": "Hoi! Graag een plan voor zestig dozen van box 22 en achttien van box 5.",
    # questions: the app asks instead of guessing
    "Question · unknown box": "box 99 x 20, box 4 x 30",
    "Question · missing quantity": "box 15 and box 27 x 40",
    "Question · not a whole number": "box 33 x 12.5",
    "Question · no order at all": "Can you stack something nice for the hotel order?",
    # safety: stop and call the shift lead
    "Safety · wet boxes": "The bottom boxes of box 31 on pallet 2 are wet and dented, can I keep stacking?",
    "Safety · broken forklift": "De heftruck is kapot, hoe moet ik box 6 x 40 stapelen?",
    "Safety · too high for the limit": "Customer wants box 14 x 80 on one pallet, stacked up to 2.2 metres high",
}
ASSUMPTIONS = (f"Assumed limits, not confirmed by BE Fresh: Euro pallet {PALLET_L} x {PALLET_W} mm, "
               f"max {MAX_LOAD_HEIGHT} mm of goods, max {MAX_LOAD_WEIGHT} kg, one box type per layer, "
               "a half layer only on top. Box sizes, weights and strength come from the DPLP data "
               "(a food and beverage distributor), not from BE Fresh's own products.")
APP_VERSION = "28 Nov 2026, v15 (keeps the order text if the tutorial is closed very fast)"
PALETTE = ["#3b6fd4", "#2a9d8f", "#e09f3e", "#8e6bbf", "#d1495b", "#5c946e", "#6b7a8f", "#c77d3a"]

S = st.session_state
for k, v in dict(result=None, escalations=[], text=EXAMPLES["Plan · ordinary order (3 pallets)"], view="overview",
                 bp=0, bs=0, tutorial="show", tut_step=0, order_name="", my_orders={}).items():
    S.setdefault(k, v)

st.markdown("""<style>
[data-testid="stSidebar"], [data-testid="collapsedControl"], [data-testid="stHeader"] {display:none}
.block-container {padding-top:1.6rem; max-width:1250px}
.pill {display:inline-block;font-size:.78rem;font-weight:600;padding:3px 10px;border-radius:99px}
.pill.live {background:#e7f6ee;color:#16794a} .pill.demo {background:#fff4dd;color:#946200}
.big {font-size:2.1rem;font-weight:700;line-height:1.15;margin:.2rem 0}
.kicker {text-transform:uppercase;letter-spacing:.05em;font-size:.75rem;color:#6b7280}
.sw {display:inline-block;width:.8em;height:.8em;border-radius:3px;margin-right:.4em;vertical-align:-1px}
.bar {height:8px;background:#e6e8ec;border-radius:99px;overflow:hidden;margin:.3rem 0}
.bar > div {height:100%;border-radius:99px}
.js-plotly-plot {touch-action:none}
</style>""", unsafe_allow_html=True)


# --------------------------------------------------------------------------- helpers
@st.cache_resource
def _cached_client():
    return _load_client()


def get_client():
    """Remember a working client, but never remember 'no key': a key added later is found on the next load."""
    client, model = _cached_client()
    if client is None:
        _cached_client.clear()
    return client, model


def _load_client():
    # On Streamlit Cloud the key is set under Settings > Secrets; copy those values into the
    # environment, where app/agent.py looks for them (locally it reads .env instead).
    try:
        for k, v in st.secrets.items():
            if isinstance(v, str):
                os.environ.setdefault(k, v)
    except Exception:  # no secrets file: local run
        pass
    return agent.get_client()


def colours(pallets):
    ids = list(dict.fromkeys(l["box_id"] for s in pallets for l in s))
    return {b: PALETTE[i % len(PALETTE)] for i, b in enumerate(ids)}


def load_on(stack, i):
    return sum(x["weight"] for x in stack[i + 1:])


def orientation(box_id):
    b = BOXES.loc[box_id]
    a = (PALLET_L // b.Length) * (PALLET_W // b.Width)
    r = (PALLET_L // b.Width) * (PALLET_W // b.Length)
    if a >= r:
        return f"{int(PALLET_L // b.Length)} × {int(PALLET_W // b.Width)} grid, long side along the {PALLET_L} mm edge"
    return f"{int(PALLET_L // b.Width)} × {int(PALLET_W // b.Length)} grid, long side along the {PALLET_W} mm edge"


def stack_problems(stack):
    """All rule breaks of one pallet, in words (used after a manual edit)."""
    out = []
    h = sum(l["height"] for l in stack); w = sum(l["weight"] for l in stack)
    if h > MAX_LOAD_HEIGHT: out.append(f"too high: {h:.0f} of max {MAX_LOAD_HEIGHT} mm")
    if w > MAX_LOAD_WEIGHT: out.append(f"too heavy: {w:.0f} of max {MAX_LOAD_WEIGHT} kg")
    for i, l in enumerate(stack):
        load = load_on(stack, i)
        if load > l["capacity"] + 1e-9:
            out.append(f"step {i + 1} (box {l['box_id']}) is crushed: carries {load:.0f} kg, may carry {l['capacity']:.0f} kg")
        if l["partial"] and i < len(stack) - 1:
            out.append(f"step {i + 1} (box {l['box_id']}) is a half layer with boxes on top of it")
    return out


def pallet_svg(pallets, only=None, highlight=None, col_w=150, height=300):
    """The drawing as an <img> tag (Streamlit strips inline SVG).
    One pallet is tall and narrow, so it is sized by height to fill its box; several are sized by width."""
    svg = _pallet_svg(pallets, only, highlight, col_w, height, S.get("night", False))
    b64 = base64.b64encode(svg.encode()).decode()
    size = (f"display:block;margin:0 auto;height:{height}px;max-width:100%" if only is not None
            else f"width:100%;max-height:{height + 20}px")
    return f'<img src="data:image/svg+xml;base64,{b64}" style="{size}" alt="Side view of the pallets, layer by layer">'


def _pallet_svg(pallets, only, highlight, col_w, height, night):
    """Side view as inline SVG: one column per pallet, layer width = how full the layer is."""
    col = colours(pallets)
    idx = [only] if only is not None else list(range(len(pallets)))
    gap, base = 26, height - 34
    W = len(idx) * (col_w + gap)
    sc = (height - 44) / MAX_LOAD_HEIGHT
    # explicit pixel size: iPad browsers draw an SVG image without one far too small
    o = [f'<svg viewBox="0 0 {W} {height}" width="{W}" height="{height}" '
         f'xmlns="http://www.w3.org/2000/svg" font-family="sans-serif">',
         f'<line class="max" x1="0" x2="{W}" y1="{base - MAX_LOAD_HEIGHT * sc}" y2="{base - MAX_LOAD_HEIGHT * sc}" '
         f'stroke="{"#3a4351" if night else "#c9ced6"}" stroke-dasharray="4 4"/>',
         f'<text x="{W - 4}" y="{base - MAX_LOAD_HEIGHT * sc - 4}" text-anchor="end" font-size="9" fill="#9aa1ab">'
         f'max {MAX_LOAD_HEIGHT} mm</text>']
    for k, p in enumerate(idx):
        x0, z = k * (col_w + gap) + gap / 2, base
        o.append(f'<rect x="{x0}" y="{z}" width="{col_w}" height="7" rx="2" fill="#a67c52"/>')
        stack = pallets[p]
        for i, l in enumerate(stack):
            b = BOXES.loc[l["box_id"]]
            w = col_w * l["n"] / boxes_per_layer(b.Length, b.Width)
            h = l["height"] * sc
            z -= h
            load = load_on(stack, i)
            op = 1 if highlight is None or highlight == i else 0.5
            stroke = ("#fff" if night else "#111") if highlight == i else ("#d1495b" if load > l["capacity"] else
                     ("#f0a202" if load > SAFETY_MARGIN * l["capacity"] else "none"))
            sw = 2.5 if stroke != "none" else 0
            o.append(f'<rect x="{x0 + (col_w - w) / 2}" y="{z}" width="{w}" height="{h}" rx="2" '
                     f'fill="{col[l["box_id"]]}" opacity="{op}" stroke="{stroke}" stroke-width="{sw}"/>')
            if h > 12:
                o.append(f'<text x="{x0 + col_w / 2}" y="{z + h / 2 + 3.5}" text-anchor="middle" font-size="10" '
                         f'fill="#fff" opacity="{max(op, .7)}">{i + 1} · {l["n"]}× box {l["box_id"]}</text>')
        o.append(f'<text x="{x0 + col_w / 2}" y="{base + 24}" text-anchor="middle" font-size="12" '
                 f'font-weight="600" fill="{"#e6e8ec" if night else "#333"}">Pallet {p + 1}</text>')
    o.append("</svg>")
    return "".join(o)


def steps_table(pallets):
    rows = []
    for p, stack in enumerate(pallets, 1):
        for i, l in enumerate(stack, 1):
            b = BOXES.loc[l["box_id"]]
            rows.append({"pallet": p, "step": i, "box": int(l["box_id"]), "boxes": l["n"],
                         "box size (mm)": f"{b.Length:.0f}x{b.Width:.0f}x{b.Height:.0f}",
                         "half layer": l["partial"], "layer kg": round(l["weight"]),
                         "kg on top": round(load_on(stack, i - 1)), "may carry kg": round(l["capacity"])})
    return pd.DataFrame(rows)


def escalate(reason, source):
    S.escalations.append(dict(time=datetime.datetime.now().strftime("%H:%M"), reason=reason,
                              source=source, message=S.text, order=S.get("order_name", "").strip()))


def go(view, **kw):
    S.view = view
    for k, v in kw.items():
        S[k] = v


# --------------------------------------------------------------------------- tutorial and legend
BOX_NUMBERS = ("**Box numbers** (1 to 50) are product codes from our box data: each number is one type of "
               "carton with its own size, weight and strength. At BE Fresh they would be your article numbers.")
COLOUR_MEANING = ("**Colours** only tell box types apart: every box number gets its own colour in this plan, so you can "
                  "spot the same product across pallets. A colour does not mean heavy, light or fragile. Only the "
                  "**edges** carry a warning: orange = the layer carries more than 90% of its strength, red = too much.")
TUTORIAL = [
    ("👋 Welcome", "This app helps you build **mixed pallets**: it tells you which boxes go on which pallet, in which "
     "order, and checks that nothing gets crushed and no pallet is too high or too heavy.\n\n"
     "**You stay in charge.** If something on the floor looks different from the screen, trust your eyes and ask your shift lead."),
    ("✍️ 1. Type the order", "Type or paste the order in the **Order** box, in Dutch or English, for example "
     "`box 43 x 69, box 49 x 31`. Numbers in words (\"thirty-one\", \"twaalf\") are fine.\n\n"
     "You can give it a name (for example *Hotel De Haven, Tuesday*) and keep it with **💾 Save to my orders**; it then "
     "appears at the top of **Choose an example**.\n\nThen tap **Make plan**. Want to try first? Pick something under **Choose an example**."),
    ("🔎 2. Check before building", "The app shows how it **read your order**. Compare it with your pick list.\n\n"
     "If something is missing or unclear (an unknown box, no number of boxes), the app **asks you a question** instead "
     "of guessing: correct the message and tap **Make plan** again."),
    ("🎨 3. Read the plan", "The **🧊 3D** tab shows every box where it goes: drag to turn the pallet, and use **＋ In / － Out** (zoom), **⟲ Turn** and **Reset** under it. "
     "The **Side view** tab shows the same plan flat: each **column** is one pallet, each **block** one layer, **bottom first**.\n\n"
     "A label like **3 · 12× box 43** means: *step 3, put 12 boxes of box type 43*.\n\n"
     + COLOUR_MEANING + "\n\nA **narrower block** is a half layer: it always goes on top, with nothing on it.\n\n" + BOX_NUMBERS),
    ("🧱 4. Build it step by step", "Tap **Start building**. The app shows **one layer at a time**: how many boxes, "
     "which box, which way round, and how much weight will rest on it later.\n\n"
     "Place the layer, then tap **Done, next step**. Wondering why a layer goes where it goes? Open **Why is this layer here?**. In 3D, layers you have placed are solid, the one to place now "
     "has a dark outline, and layers still to come are see-through."),
    ("⚠️ 5. When something is wrong", "Wet or dented boxes, a fallen pallet, a broken forklift: tap **⚠️ Problem on the "
     "floor** and **call or radio your shift lead**. The app writes a note but **does not contact anyone itself**.\n\n"
     "Need a different stacking order? Use **Change the plan**: every change is checked, and an unsafe one can only "
     "go ahead through your shift lead.\n\nYou can open this tutorial again any time with **❓ How to use**."),
]


def _tutorial_dismissed():
    S.tutorial = "done"


@st.dialog("How to use the Pallet Optimizer", width="large", on_dismiss=_tutorial_dismissed)
def tutorial():
    i = S.tut_step
    title, body = TUTORIAL[i]
    st.progress((i + 1) / len(TUTORIAL), text=f"Step {i + 1} of {len(TUTORIAL)}")
    st.subheader(title)
    st.markdown(body)
    b1, b2, b3 = st.columns([1, 1, 1.4])
    if b1.button("← Back", disabled=i == 0, width="stretch"):
        S.tut_step = i - 1; st.rerun()
    if b2.button("Skip tutorial", width="stretch"):
        S.tutorial, S.tut_step = "done", 0; st.rerun()
    last = i == len(TUTORIAL) - 1
    if b3.button("Start using the app ✓" if last else "Next →", type="primary", width="stretch"):
        if last:
            S.tutorial, S.tut_step = "done", 0
        else:
            S.tut_step = i + 1
        st.rerun()


def legend(pallets):
    """Colour swatch, box number and what that box is, for the box types in this plan."""
    col = colours(pallets)
    items = []
    for b, c in col.items():
        x = BOXES.loc[b]
        items.append(f'<span style="display:inline-block;margin:0 14px 6px 0;white-space:nowrap">'
                     f'<span class="sw" style="background:{c}"></span><b>box {b}</b> · '
                     f'{x.Length:.0f}×{x.Width:.0f}×{x.Height:.0f} mm · {x.Weight:g} kg</span>')
    st.markdown('<div style="font-size:.85rem;line-height:1.4">' + "".join(items) + "</div>", unsafe_allow_html=True)
    with st.expander("What do the colours, labels and box numbers mean?"):
        st.markdown("A label like **3 · 12× box 43** means *step 3 (counted from the bottom), 12 boxes of box type 43*.\n\n"
                    + COLOUR_MEANING + "\n\nA **narrower block** is a half layer: it always goes on top.\n\n" + BOX_NUMBERS)


def show_3d(make_fig, height, key):
    """3D view with buttons for zoom and turning. The mouse wheel scrolls the page as usual (no scroll zoom),
    so the page and the 3D view never fight over the same gesture; dragging still turns the pallet."""
    cam = S.setdefault("cam", {"zoom": 1.0, "turn": 0})
    st.plotly_chart(make_fig(cam["zoom"], cam["turn"]).update_layout(height=height), width="stretch", key=key,
                    config={"displaylogo": False, "displayModeBar": False, "scrollZoom": False})
    b = st.columns(4)
    if b[0].button("－ Out", key=key + "_out", width="stretch"):
        cam["zoom"] = max(0.5, round(cam["zoom"] / 1.25, 3)); st.rerun()
    if b[1].button("＋ In", key=key + "_in", width="stretch"):
        cam["zoom"] = min(4.0, round(cam["zoom"] * 1.25, 3)); st.rerun()
    if b[2].button("⟲ Turn", key=key + "_turn", width="stretch"):
        cam["turn"] = (cam["turn"] + 45) % 360; st.rerun()
    if b[3].button("Reset", key=key + "_reset", width="stretch"):
        S.cam = {"zoom": 1.0, "turn": 0}; st.rerun()


# --------------------------------------------------------------------------- why this stacking
WHY_GENERAL = f"""The planner does **not** follow a fixed rule such as *heaviest at the bottom*. It tries about
**3,000 different stacking orders** and keeps the best one that passes every check:

1. **Hard rules (never broken):** at most {MAX_LOAD_HEIGHT} mm of goods and {MAX_LOAD_WEIGHT:.0f} kg per pallet; no layer
   carries more weight than its boxes can hold; one box type per layer; a half layer only on top.
2. **Goal:** as **few pallets** as possible.
3. **Tie-break:** when two plans use the same number of pallets, it prefers the one that leaves **one pallet as empty
   as possible**, so the other pallets are full. That small pallet is the easiest to combine with another order.

What this means on the floor: a **light box can sit at the bottom** when it is **strong** (it can carry a lot), and
pallets usually end when they reach the height limit, not the weight limit. These numbers are assumptions (see
*Assumptions*); with wet or damaged boxes the real strength is lower, so stop and ask your shift lead."""


def why_layer(stack, i):
    """Facts behind one layer's place, computed from the plan (no invented reasons)."""
    l = stack[i]
    load, cap = load_on(stack, i), l["capacity"]
    b = BOXES.loc[l["box_id"]]
    out = []
    if i == 0:
        out.append("It is the **bottom layer** of this pallet, so it carries everything above it.")
    if l["partial"]:
        out.append("It is a **half layer**: the rules allow it only **on top**, with nothing on it.")
    else:
        out.append(f"It will carry **{load:.0f} kg** from the layers above and can hold **{cap:.0f} kg**, "
                   f"so it uses **{(load / cap if cap else 0):.0%}** of its strength.")
    heavier_above = [x for x in stack[i + 1:] if x["weight"] / x["n"] > b.Weight + 1e-9]
    if heavier_above and not l["partial"]:
        hb = heavier_above[0]
        out.append(f"Heavier boxes (box {hb['box_id']}, {hb['weight'] / hb['n']:.1f} kg each) go **above** these "
                   f"{b.Weight:g} kg boxes. That is allowed because this layer is **strong enough**: what counts is "
                   f"the strength of the layer, not which box is heavier.")
    if i == len(stack) - 1:
        h = sum(x["height"] for x in stack); w = sum(x["weight"] for x in stack)
        if h > MAX_LOAD_HEIGHT - 120:
            out.append(f"It is the **last layer**: the pallet is now {h:.0f} of {MAX_LOAD_HEIGHT} mm high, so no "
                       "further layer fits.")
        elif not l["partial"]:
            out.append(f"It is the **last layer** of this pallet ({h:.0f} mm, {w:.0f} kg): the remaining layers fit "
                       "better on another pallet.")
    return out


def why_plan(pallets):
    """Short facts per pallet for the overview."""
    rows = []
    for p, stack in enumerate(pallets, 1):
        h = sum(x["height"] for x in stack); w = sum(x["weight"] for x in stack)
        limit = "height limit reached" if h > MAX_LOAD_HEIGHT - 120 else (
            "weight limit reached" if w > MAX_LOAD_WEIGHT - 50 else "the smallest pallet (see tie-break)")
        tight = max(((load_on(stack, i) / x["capacity"]) if x["capacity"] else 0) for i, x in enumerate(stack))
        rows.append(f"- **Pallet {p}:** {len(stack)} layer{'s' if len(stack) != 1 else ''}, {h:.0f} mm, {w:.0f} kg: {limit}; "
                    f"the most loaded layer uses {tight:.0%} of its strength.")
    return "\n".join(rows)


# --------------------------------------------------------------------------- header
client, model = get_client()
NIGHT_CSS = """<style>
[data-testid="stAppViewContainer"], [data-testid="stHeader"], .stApp {background:#12151b !important; color:#e6e8ec}
.stApp p, .stApp li, .stApp label, .stApp span, .stApp h1, .stApp h2, .stApp h3, .stApp [data-testid="stMetricValue"],
.stApp [data-testid="stMetricLabel"], .stApp [data-testid="stMarkdownContainer"] {color:#e6e8ec}
.stApp [data-testid="stCaptionContainer"], .kicker {color:#9aa3ae !important}
[data-testid="stVerticalBlockBorderWrapper"] {background:#1b2029; border-color:#2c333f !important}
.stApp textarea, .stApp input, .stApp [data-baseweb="select"] > div {background:#232a35 !important; color:#e6e8ec !important;
  border-color:#3a4351 !important}
.stApp button[kind="secondary"], .stApp [data-testid="stDownloadButton"] button {background:#232a35; color:#e6e8ec; border-color:#3a4351}
[data-testid="stExpander"] details {background:#1b2029; border-color:#2c333f}
[data-testid="stDataFrame"] {filter: invert(.92) hue-rotate(180deg)}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) {background:#41201f !important}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) {background:#3b3218 !important}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) {background:#1c2b44 !important}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) {background:#173a2a !important}
[data-testid="stMetricDelta"] {background:#173a2a !important} [data-testid="stMetricDelta"] * {color:#7ee2a8 !important}
.bar {background:#2c333f}
</style>"""
h1, h0, h2, h3 = st.columns([3.8, 1.7, 1.7, 2.8], vertical_alignment="center")
with h0:
    night = st.toggle("🌙 Night", key="night")
if night:
    st.markdown(NIGHT_CSS, unsafe_allow_html=True)
with h1:
    live_ok = client is not None
    pill = (f'<span class="pill live">● Live AI · {html.escape(model)}</span>' if live_ok else
            '<span class="pill demo">○ Demo mode · no language model</span>')
    st.markdown(f'<span style="font-size:1.6rem;font-weight:700">📦 Pallet Optimizer</span>&nbsp;&nbsp;{pill}',
                unsafe_allow_html=True)
with h2:
    use_live = st.toggle("🤖 Live AI", value=live_ok, disabled=not live_ok,
                         help=None if live_ok else "Add an API key to .env to use the model (see README).")
with h3:
    if st.button("⚠️ Problem on the floor", type="secondary", width="stretch",
                 help="Wet or damaged boxes, an accident or broken equipment"):
        escalate("Picker reported a problem on the floor", "picker")
    if st.button("❓ How to use", type="tertiary", width="stretch"):
        S.tutorial, S.tut_step = "show", 0
if S.tutorial == "show":
    tutorial()
st.markdown(f'<div style="font-size:.72rem;color:#9aa1ab;margin-top:-.4rem">App version: {APP_VERSION}</div>', unsafe_allow_html=True)
if not use_live:
    st.caption("Demo mode: the order is read by fixed text rules, which do not understand numbers in words, "
               "Dutch wording or safety problems. The stacking plan comes from the same real planner.")
if S.escalations:
    with st.expander(f"🔴 Escalations in this session ({len(S.escalations)}): this app does not contact "
                     "anyone, call or radio the shift lead", expanded=False):
        for e in S.escalations:
            st.write(f"**{e['time']}** ({e['source']}): {e['reason']}")
        st.download_button("Download note for the shift lead",
                           "\n\n".join(f"{e['time']} [{e['source']}] {e['reason']}\n"
                                       + (f"Order: {e['order']}\n" if e.get('order') else "")
                                       + f"Picker message: {e['message']}"
                                       for e in S.escalations), "escalation_note.txt")

res = S.result
pallets = res.get("pallets") if res else None


# --------------------------------------------------------------------------- build mode (A)
if S.view == "build" and pallets:
    p, i = S.bp, S.bs
    stack = pallets[p]
    l = stack[i]
    col = colours(pallets)
    load, cap = load_on(stack, i), l["capacity"]
    b = BOXES.loc[l["box_id"]]
    done_steps = sum(len(s) for s in pallets[:p]) + i
    total = sum(len(s) for s in pallets)

    t1, t2, t3 = st.columns([1.2, 6, 1.2], vertical_alignment="center")
    t1.markdown(f"Pallet **{p + 1}** of {len(pallets)}" + (f" · {html.escape(res['name'])}" if res.get("name") else ""))
    t2.markdown(f'<div class="bar"><div style="width:{done_steps / total * 100:.0f}%;background:#2a9d8f"></div></div>',
                unsafe_allow_html=True)
    t3.markdown(f"Step **{i + 1}** of {len(stack)}")

    left, right = st.columns([1.5, 1])
    with left, st.container(border=True):
        where = "directly on the empty pallet" if i == 0 else f"on top of step {i}"
        st.markdown(f'<div class="kicker">Step {i + 1} · place {where}</div>'
                    f'<div class="big"><span class="sw" style="background:{col[l["box_id"]]}"></span>'
                    f'{l["n"]} × box {l["box_id"]}</div>', unsafe_allow_html=True)
        st.markdown(f"{b.Length:.0f}×{b.Width:.0f}×{b.Height:.0f} mm · {orientation(l['box_id'])}")
        if l["partial"]:
            st.info("Half layer: this is the top of the pallet, put nothing on it.")
        m1, m2, m3 = st.columns(3)
        m1.metric("Layer weight", f"{l['weight']:.0f} kg")
        m2.metric("Weight on top later", f"{load:.0f} kg")
        m3.metric("Can carry", f"{cap:.0f} kg")
        share = load / cap if cap else 0
        colour = "#2a9d8f" if share <= SAFETY_MARGIN else "#f0a202"
        st.markdown(f'<div class="bar"><div style="width:{min(share, 1) * 100:.0f}%;background:{colour}"></div></div>',
                    unsafe_allow_html=True)
        if share > SAFETY_MARGIN:
            st.warning(f"Uses {share:.0%} of its strength. Check these boxes are dry and undamaged before "
                       "stacking on top; wet or dented boxes are weaker than the data says.")
        else:
            st.caption(f"Uses {share:.0%} of its strength: safe under our assumptions.")
        c1, c2 = st.columns([1, 2.5])
        first, last = (p == 0 and i == 0), (p == len(pallets) - 1 and i == len(stack) - 1)
        if c1.button("← Previous", disabled=first, width="stretch"):
            if i > 0: go("build", bs=i - 1)
            else: go("build", bp=p - 1, bs=len(pallets[p - 1]) - 1)
            st.rerun()
        nxt = "Done, order complete ✓" if last else ("Done, start next pallet →" if i == len(stack) - 1 else "Done, next step →")
        if c2.button(nxt, type="primary", width="stretch"):
            if last: go("overview"); st.toast("All pallets built. Well done!")
            elif i < len(stack) - 1: go("build", bs=i + 1)
            else: go("build", bp=p + 1, bs=0)
            st.rerun()
    with left, st.expander("Why is this layer here?"):
        for line in why_layer(stack, i):
            st.markdown(f"- {line}")
        st.caption("The planner tried about 3,000 stacking orders and kept the best one that passes every check; "
                   "it does not use a 'heaviest at the bottom' rule.")
    with right, st.container(border=True):
        t3d, t2d = st.tabs(["🧊 3D", "Side view"])
        with t3d:
            show_3d(lambda z, t: pallet_figure(pallets, BOXES, colours(pallets), only=p, highlight=i,
                                               night=S.get("night", False), zoom=z, turn=t), 520, key="b3d")
            st.caption("Placed layers are solid, the current layer is outlined, later layers are see-through. "
                       "Drag to turn the pallet, or use the buttons.")
        with t2d:
            st.markdown(pallet_svg(pallets, only=p, highlight=i, col_w=170, height=560), unsafe_allow_html=True)
            st.caption("Current layer highlighted")
        legend(pallets)
    b1, b2, _ = st.columns([1, 1, 3])
    if b1.button("Show whole plan", width="stretch"):
        go("overview"); st.rerun()
    if b2.button("Change the plan", width="stretch"):
        go("edit"); st.rerun()
    st.stop()


# --------------------------------------------------------------------------- overview (B)
left, right = st.columns([1, 1.6], gap="large")
with left:
    with st.container(border=True):
        st.markdown("**Order**")
        mine = {f"My order · {n}": t for n, t in S.my_orders.items()}
        ex = st.selectbox("Try an example", ["Choose an example…"] + list(mine) + list(EXAMPLES),
                          label_visibility="collapsed", key="example")
        if (ex in mine or ex in EXAMPLES) and S.get("_ex") != ex:
            S._ex = ex
            if ex in mine:
                S.text, S.order_name = mine[ex], ex.split(" · ", 1)[1]
            else:
                S.text, S.order_name = EXAMPLES[ex], ""
            S.order_box, S.name_box = S.text, S.order_name
        # The boxes have their own widget keys; S.text and S.order_name keep a copy. If Streamlit drops a widget's
        # state (e.g. the tutorial is skipped before the page has drawn the box), the copy puts it back.
        if "order_box" not in S:
            S.order_box = S.text
        if "name_box" not in S:
            S.name_box = S.order_name
        st.text_input("Order name (optional)", key="name_box", max_chars=60,
                      placeholder="e.g. Hotel De Haven, Tuesday")
        st.text_area("Order or question (Dutch or English)", key="order_box", height=90,
                     label_visibility="collapsed", placeholder="e.g. box 43 x 69, box 49 x 31")
        S.text, S.order_name = S.order_box, S.name_box
        c_make, c_save = st.columns([1, 1.4])
        make = c_make.button("Make plan", type="primary", width="stretch")
        if c_save.button("💾 Save to my orders", width="stretch",
                         help="Keeps this order in the list above for this session, under its name"):
            if not S.text.strip():
                st.warning("Type an order first, then save it.")
            else:
                name = S.order_name.strip() or S.text.strip()[:30]
                S.my_orders[name] = S.text.strip()
                S._ex = f"My order · {name}"
                S._saved = name
                st.rerun()   # redraw now, so the list above already holds the new order
        if S.get("_saved"):
            st.success(f"Saved as **{S.pop('_saved')}**. Pick it again under *Choose an example*. "
                       "Saved orders stay until you close or reload the page.")

    if make:
        text = S.text.strip()
        if not text:
            st.error("Type an order first.")
            st.stop()
        t = time.time()
        with st.spinner("Reading the order and searching for the best stacking order..."):
            mode_live = use_live
            if mode_live:
                try:
                    out = run_agent(text, client, model)
                    r = dict(mode="live", action=out["action"], order=out["order"], reply=out["reply"],
                             plan=out["plan_result"])
                except Exception as e:  # network down, rate limit, bad key: fall back visibly
                    st.warning(f"The language model did not answer ({str(e)[:120]}). Using demo-mode rules instead.")
                    mode_live = False
            if not mode_live:
                rp = rule_parse(text)
                plan = plan_order(rp["order"], BOXES) if rp["action"] == "plan" else None
                action = "plan" if plan and plan["status"] in ("ok", "warn") else "ask"
                r = dict(mode="demo", action=action, order=rp["order"], plan=plan,
                         reply=rp["message"] if rp["action"] != "plan" else
                         (" ".join(plan["messages"]) if action == "ask" else ""))
        r["seconds"] = time.time() - t
        r["name"] = S.order_name.strip()
        if r["plan"] and r["plan"]["pallets"]:
            r["pallets"] = [list(s) for s in r["plan"]["pallets"]]
            L = build_layers(r["order"], BOXES)
            r["lb"], r["rule_n"] = lower_bound(L), len(baseline_plan(L, True))
        S.result = r
        S.pop("editor", None)
        go("overview", bp=0, bs=0)
        if r["action"] == "defer":  # recorded at once, so it cannot be forgotten
            escalate(r["reply"] or "Safety problem reported by the picker", "assistant")
        st.rerun()

    res = S.result
    if res is None:
        st.caption(ASSUMPTIONS)
    else:
        tag = "live model" if res["mode"] == "live" else "demo-mode rules"
        if res["action"] == "defer":
            st.error(f"**Stop: this needs the shift lead.**\n\n🤖 {res['reply']}")
            st.warning("**This app does not contact anyone.** Even if the message above says the shift lead "
                       "was notified, call or radio the shift lead yourself now. The case is listed under "
                       "Escalations at the top, with a note you can download.")
        elif res["action"] != "plan":
            st.warning(f"**A question before planning** ({tag})\n\n"
                       f"{res['reply'] or 'Every line needs a box ID (1-50) and a whole number of boxes.'}")
            st.caption("No plan is made until every line has a known box ID and a whole-number quantity. "
                       "For a box that is not in the product data, ask the shift lead.")
        else:
            with st.container(border=True):
                st.markdown("**Check before building**")
                order_txt = ", ".join(f"{q} × box {b}" for b, q in res["order"].items())
                if res["mode"] == "demo":
                    st.warning(f"Read as **{order_txt}** ({tag}). Demo-mode rules skip lines they cannot read "
                               "(e.g. 'doos', numbers in words): compare with your order before building.")
                else:
                    st.markdown(f"Read as **{order_txt}** ({tag})")
                near = [m for m in res["plan"]["messages"] if "carries" in m]
                if near:
                    for m in near:
                        st.warning(m)
                else:
                    st.markdown("✓ No layer near its crush limit")
                with st.expander("Assumptions"):
                    st.write(ASSUMPTIONS)
                    st.write("A layer with an orange edge carries more than 90% of its strength. The minimum is "
                             "a lower bound; the true best plan may need more pallets.")
            if res["reply"] and res["mode"] == "live":
                st.info(f"🤖 {res['reply']}")

with right:
    if not pallets:
        with st.container(border=True):
            st.markdown('<div style="color:#8a909a;padding:4rem 0;text-align:center">The pallet plan appears here.</div>',
                        unsafe_allow_html=True)
        st.stop()

    if res.get("name"):
        st.markdown(f"#### Plan for: {html.escape(res['name'])}")
    m1, m2, m3 = st.columns(3)
    m1.metric("Pallets", len(pallets))
    m2.metric("Minimum possible", res["lb"],
              "plan is optimal" if len(pallets) == res["lb"] else f"{len(pallets) - res['lb']} above minimum",
              delta_color="normal" if len(pallets) == res["lb"] else "off", delta_arrow="off")
    saved = res["rule_n"] - len(pallets)
    m3.metric("Rule of thumb", res["rule_n"],
              f"you save {saved} pallet{'s' if saved != 1 else ''}" if saved > 0 else "same", delta_color="normal" if saved > 0 else "off", delta_arrow="off")

    if S.view == "edit":
        with st.container(border=True):
            st.markdown("**Change the plan.** Move a layer by changing its **pallet** or **step** number "
                        "(1 = bottom). Every change is checked against the same safety rules.")
            flat = [dict(layer_id=k, pallet=p + 1, step=i + 1, box=l["box_id"], boxes=l["n"], half_layer=l["partial"])
                    for k, (p, i, l) in enumerate((p, i, l) for p, s in enumerate(pallets) for i, l in enumerate(s))]
            layers = [l for s in pallets for l in s]
            ed = st.data_editor(pd.DataFrame(flat), key="editor", hide_index=True, width="stretch",
                                disabled=["layer_id", "box", "boxes", "half_layer"],
                                column_config={"pallet": st.column_config.NumberColumn(min_value=1, step=1),
                                               "step": st.column_config.NumberColumn(min_value=1, step=1)})
            ed = ed.dropna(subset=["pallet", "step"])
            new = [[layers[int(r.layer_id)] for r in g.sort_values("step").itertuples()]
                   for _, g in ed.groupby("pallet")]
            bad = {p + 1: v for p, v in enumerate(stack_problems(s) for s in new) if v}
            if new != pallets:
                st.markdown(pallet_svg(new, col_w=130, height=260), unsafe_allow_html=True)
                if bad:
                    for p, v in bad.items():
                        st.error(f"Pallet {p}: " + "; ".join(v))
                    reason = st.text_input("This version breaks a safety rule. Why do you need it?")
                    if st.button("Escalate my version to the shift lead", disabled=not reason.strip()):
                        escalate(f"Picker wants an unsafe change ({'; '.join(sum(bad.values(), []))}). "
                                 f"Reason: {reason}", "picker")
                        st.rerun()
                else:
                    st.success(f"Your version passes every safety check: {len(new)} pallet(s).")
                    if st.button("Use my version", type="primary"):
                        S.result["pallets"] = new
                        S.pop("editor", None)
                        go("overview")
                        st.rerun()
            if st.button("Back to the plan"):
                S.pop("editor", None)
                go("overview")
                st.rerun()
        st.stop()

    with st.container(border=True):
        t3d, t2d = st.tabs(["🧊 3D", "Side view"])
        with t3d:
            show_3d(lambda z, t: pallet_figure(pallets, BOXES, colours(pallets), night=S.get("night", False),
                                               zoom=z, turn=t), 440, key="o3d")
            st.caption("Drag to turn the pallets, or use the buttons. Each box is drawn where it goes in its layer.")
        with t2d:
            st.markdown(pallet_svg(pallets), unsafe_allow_html=True)
        legend(pallets)
    with st.container(border=True):
        col = colours(pallets)
        df = steps_table(pallets)
        summary = pd.DataFrame([{
            "": f"Pallet {p + 1}", "layers": len(s),
            "height": f"{sum(l['height'] for l in s):.0f} mm", "weight": f"{sum(l['weight'] for l in s):.0f} kg",
            "box types": ", ".join(str(b) for b in dict.fromkeys(l["box_id"] for l in s))}
            for p, s in enumerate(pallets)])
        st.dataframe(summary, hide_index=True, width="stretch")
        with st.expander("All steps"):
            st.dataframe(df, hide_index=True, width="stretch")
        with st.expander("Why are the boxes stacked like this?"):
            st.markdown(WHY_GENERAL)
            st.markdown("**In this plan:**\n\n" + why_plan(pallets))
        c1, c2, c3 = st.columns(3)
        if c1.button("Start building ▸", type="primary", width="stretch"):
            go("build", bp=0, bs=0); st.rerun()
        c2.download_button("Download pick list", (f"# Order: {res['name']}\n" if res.get("name") else "") + df.to_csv(index=False),
                           f"pallet_plan_{re.sub(r'[^A-Za-z0-9]+', '_', res.get('name') or 'order').strip('_')}.csv",
                           width="stretch")
        if c3.button("Change the plan", width="stretch"):
            go("edit"); st.rerun()
    st.caption(f"Planned in {res['seconds']:.1f} s.")

