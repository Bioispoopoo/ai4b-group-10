"""
Pallet Optimizer: the Q7 working application (Streamlit).

    streamlit run app/app.py

The picker types an order in Dutch or English. The Q6 agent (app/agent.py) reads it
and plans, asks or escalates; the plan itself always comes from the Python planner
(app/pallet.py). Without an API key the app runs in DEMO MODE: the order is read by
the fixed text rules (the Q6 baseline) and no language model is called.
"""
import datetime
import time

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st
from matplotlib.patches import Rectangle

import agent
from agent import BOXES, rule_parse, run_agent
from pallet import (MAX_LOAD_HEIGHT, MAX_LOAD_WEIGHT, PALLET_L, PALLET_W, SAFETY_MARGIN,
                    baseline_plan, boxes_per_layer, build_layers, check_plan, lower_bound, plan_order)

st.set_page_config(page_title="Pallet Optimizer", page_icon="📦", layout="wide")

EXAMPLES = {
    "Ordinary order": "Order 5512: box 43 x 69, box 49 x 31, box 7 x 78",
    "Words and Dutch": "Doos 22 x zestig, box 5 x 18",
    "Unknown box": "box 99 x 20, box 4 x 30",
    "Missing quantity": "box 15 and box 27 x 40",
    "Wet boxes": "The bottom boxes of box 31 on pallet 2 are wet and dented, can I keep stacking?",
}
ASSUMPTIONS = (f"Assumed limits, not confirmed by BE Fresh: Euro pallet {PALLET_L} x {PALLET_W} mm, "
               f"max {MAX_LOAD_HEIGHT} mm of goods, max {MAX_LOAD_WEIGHT} kg, one box type per layer, "
               "a half layer only on top. Box sizes, weights and strength come from the DPLP data "
               "(a food and beverage distributor), not from BE Fresh's own products.")

S = st.session_state
S.setdefault("result", None)
S.setdefault("escalations", [])
S.setdefault("text", EXAMPLES["Ordinary order"])


# --------------------------------------------------------------------------- helpers
@st.cache_resource
def get_client():
    return agent.get_client()


def stack_problems(stack):
    """All rule breaks of one pallet, in words (used after a manual edit)."""
    out = []
    h = sum(l["height"] for l in stack); w = sum(l["weight"] for l in stack)
    if h > MAX_LOAD_HEIGHT: out.append(f"too high: {h:.0f} of max {MAX_LOAD_HEIGHT} mm")
    if w > MAX_LOAD_WEIGHT: out.append(f"too heavy: {w:.0f} of max {MAX_LOAD_WEIGHT} kg")
    for i, l in enumerate(stack):
        load = sum(x["weight"] for x in stack[i + 1:])
        if load > l["capacity"] + 1e-9:
            out.append(f"step {i + 1} (box {l['box_id']}) is crushed: carries {load:.0f} kg, may carry {l['capacity']:.0f} kg")
        if l["partial"] and i < len(stack) - 1:
            out.append(f"step {i + 1} (box {l['box_id']}) is a half layer with boxes on top of it")
    return out


def draw(pallets):
    """Side view: one column per pallet, layer width = how full the layer is."""
    ids = sorted({l["box_id"] for s in pallets for l in s})
    cmap = plt.get_cmap("tab20")
    colour = {b: cmap(i % 20) for i, b in enumerate(ids)}
    fig, ax = plt.subplots(figsize=(max(4, 2.2 * len(pallets)), 4))
    for p, stack in enumerate(pallets):
        x0, z = p * 1.4, 0
        ax.add_patch(Rectangle((x0, -60), 1, 60, color="#8a6d3b"))           # the wooden pallet
        for i, l in enumerate(stack):
            b = BOXES.loc[l["box_id"]]
            width = l["n"] / boxes_per_layer(b.Length, b.Width)
            load = sum(x["weight"] for x in stack[i + 1:])
            edge = "red" if load > l["capacity"] else ("orange" if load > SAFETY_MARGIN * l["capacity"] else "black")
            ax.add_patch(Rectangle((x0 + (1 - width) / 2, z), width, l["height"],
                                   facecolor=colour[l["box_id"]], edgecolor=edge, lw=2 if edge != "black" else 0.6))
            ax.text(x0 + 0.5, z + l["height"] / 2, f"{i + 1}: {l['n']}x box {l['box_id']}",
                    ha="center", va="center", fontsize=7)
            z += l["height"]
        ax.text(x0 + 0.5, -140, f"Pallet {p + 1}", ha="center", fontsize=9, weight="bold")
    ax.axhline(MAX_LOAD_HEIGHT, ls="--", color="grey", lw=1)
    ax.text(len(pallets) * 1.4 - 0.4, MAX_LOAD_HEIGHT + 20, f"max {MAX_LOAD_HEIGHT} mm", fontsize=7, color="grey", ha="right")
    ax.set_xlim(-0.2, len(pallets) * 1.4); ax.set_ylim(-200, MAX_LOAD_HEIGHT + 120)
    ax.set_xticks([]); ax.set_ylabel("height (mm)")
    for s in ["top", "right", "bottom"]:
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    return fig


def steps_table(pallets):
    rows = []
    for p, stack in enumerate(pallets, 1):
        for i, l in enumerate(stack, 1):
            b = BOXES.loc[l["box_id"]]
            load = sum(x["weight"] for x in stack[i:])
            rows.append({"pallet": p, "step": i, "box": int(l["box_id"]), "boxes": l["n"],
                         "box size (mm)": f"{b.Length:.0f}x{b.Width:.0f}x{b.Height:.0f}",
                         "half layer": l["partial"], "layer kg": round(l["weight"]),
                         "kg on top": round(load), "may carry kg": round(l["capacity"])})
    return pd.DataFrame(rows)


def escalate(reason, source):
    S.escalations.append(dict(time=datetime.datetime.now().strftime("%H:%M"), reason=reason,
                              source=source, message=S.text))


# --------------------------------------------------------------------------- sidebar
client, model = get_client()
with st.sidebar:
    st.header("Mode")
    live_ok = client is not None
    use_live = st.toggle("Use the language model", value=live_ok, disabled=not live_ok)
    if use_live:
        st.success(f"LIVE: model `{model}` reads the message and explains the plan.")
    else:
        st.warning("DEMO MODE: no language model. The order is read by fixed text rules, "
                   "which do not understand numbers in words, Dutch wording or safety problems. "
                   "The stacking plan is the same real planner in both modes."
                   + ("" if live_ok else " Add an API key to `.env` to use the model (see README)."))
    st.header("Escalations")
    if not S.escalations:
        st.caption("None in this session.")
    for e in S.escalations:
        st.error(f"{e['time']} ({e['source']}): {e['reason']}")
    if S.escalations:
        st.download_button("Download note for shift lead",
                           "\n\n".join(f"{e['time']} [{e['source']}] {e['reason']}\nPicker message: {e['message']}"
                                       for e in S.escalations), "escalation_note.txt")
        st.caption("This app does not send messages: give or send this note to the shift lead.")

# --------------------------------------------------------------------------- input
st.title("📦 Pallet Optimizer")
st.caption("For order pickers at BE Fresh: type the order, get a safe stacking plan, build the pallet.")

cols = st.columns(len(EXAMPLES))
for c, (label, txt) in zip(cols, EXAMPLES.items()):
    if c.button(label, width="stretch"):
        S.text = txt
S.text = st.text_area("Order or question (Dutch or English), e.g. `box 43 x 69, box 49 x 31`",
                      value=S.text, height=80)

if st.button("Make plan", type="primary"):
    text = S.text.strip()
    if not text:
        st.error("Type an order first.")
        st.stop()
    t = time.time()
    with st.spinner("Reading the order and searching for the best stacking order..."):
        if use_live:
            try:
                out = run_agent(text, client, model)
                res = dict(mode="live", action=out["action"], order=out["order"], reply=out["reply"],
                           plan=out["plan_result"])
            except Exception as e:  # network down, rate limit, bad key: fall back visibly
                st.warning(f"The language model did not answer ({str(e)[:120]}). Using DEMO MODE rules instead.")
                use_live = False
        if not use_live:
            r = rule_parse(text)
            plan = plan_order(r["order"], BOXES) if r["action"] == "plan" else None
            action = "plan" if plan and plan["status"] in ("ok", "warn") else "ask"
            res = dict(mode="demo", action=action, order=r["order"], plan=plan,
                       reply=r["message"] if r["action"] != "plan" else
                       (" ".join(plan["messages"]) if action == "ask" else ""))
    res["seconds"] = time.time() - t
    if res["plan"] and res["plan"]["pallets"]:
        res["pallets"] = [list(s) for s in res["plan"]["pallets"]]
        L = build_layers(res["order"], BOXES)
        res["lb"], res["rule_n"] = lower_bound(L), len(baseline_plan(L, True))
    S.result = res
    S.pop("editor", None)
    if res["action"] == "defer":  # recorded at once, so it cannot be forgotten
        escalate(res["reply"] or "Safety problem reported by the picker", "assistant")
        st.rerun()  # redraw the sidebar so the escalation is listed

# --------------------------------------------------------------------------- output
if st.button("⚠️ Problem on the floor (wet or damaged boxes, accident, broken equipment): call the shift lead"):
    escalate("Picker reported a problem on the floor", "picker")
    st.rerun()

res = S.result
if res is None:
    st.info(ASSUMPTIONS)
    st.stop()

tag = "LIVE model" if res["mode"] == "live" else "DEMO MODE (rules, no model)"
if res["action"] == "defer":
    st.error(f"**Stop: this needs the shift lead.** ({tag})\n\n🤖 {res['reply']}")
    st.warning("**This app does not contact anyone.** Even if the message above says the shift lead "
               "was notified, call or radio the shift lead yourself now. The case is listed under "
               "Escalations in the sidebar, where you can download a note for them.")
    st.stop()
if res["action"] != "plan":
    st.warning(f"**A question before planning** ({tag})\n\n{res['reply'] or 'Please check the order: every line needs a box ID (1-50) and a whole number of boxes.'}")
    st.caption("No plan is made until every line has a known box ID and a whole-number quantity. "
               "For a box that is not in the product data, ask the shift lead.")
    st.stop()

# a plan exists
pallets = res["pallets"]
order_txt = ", ".join(f"{q} x box {b}" for b, q in res["order"].items())
st.subheader(f"Plan: {len(pallets)} pallet{'s' if len(pallets) > 1 else ''}")
(st.warning if res["mode"] == "demo" else st.info)(
    f"**Check the order as read** ({tag}): {order_txt}. If a line is missing or wrong, "
    "correct the message and press Make plan again." +
    (" Demo-mode rules skip lines they cannot read (e.g. 'doos', numbers in words)." if res["mode"] == "demo" else ""))
if res["reply"] and res["mode"] == "live":
    st.info(f"🤖 {res['reply']}")

m1, m2, m3, m4 = st.columns(4)
m1.metric("Pallets", len(pallets))
m2.metric("Theoretical minimum", res["lb"])
m3.metric("Rule of thumb would use", res["rule_n"], delta=len(pallets) - res["rule_n"], delta_color="inverse")
m4.metric("Planning time", f"{res['seconds']:.1f} s")

for msg in res["plan"]["messages"]:
    (st.warning if "carries" in msg else st.info)(msg)
with st.expander("What this plan assumes (read before building)"):
    st.write(ASSUMPTIONS)
    st.write("A layer with an orange edge carries more than 90% of its strength: wet, cold-damaged or "
             "dented boxes are weaker than the data says, so check them before stacking on top. "
             "The minimum is a lower bound; the true best plan may need more pallets.")

tab_plan, tab_edit = st.tabs(["Stacking plan", "Change the plan"])
with tab_plan:
    st.pyplot(draw(pallets), width="content")
    df = steps_table(pallets)
    for p in sorted(df.pallet.unique()):
        d = df[df.pallet == p]
        st.markdown(f"**Pallet {p}**: {len(d)} layers, {d['layer kg'].sum():.0f} kg, "
                    f"{sum(l['height'] for l in pallets[p - 1]):.0f} mm. Build from step 1 (bottom) upwards.")
        st.dataframe(d.drop(columns="pallet"), hide_index=True, width="stretch")
    st.download_button("Download pick list (CSV)", df.to_csv(index=False), "pallet_plan.csv")

with tab_edit:
    st.write("You know the floor better than the planner. Move a layer by changing its **pallet** "
             "or **step** number (1 = bottom). Every change is checked against the same safety rules.")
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
    problems = {p + 1: stack_problems(s) for p, s in enumerate(new)}
    bad = {p: v for p, v in problems.items() if v}
    if new != pallets:
        if bad:
            for p, v in bad.items():
                st.error(f"Pallet {p}: " + "; ".join(v))
            st.write("This version breaks a safety rule. Build the original plan, or escalate if you must deviate.")
            reason = st.text_input("Why do you need this version?")
            if st.button("Escalate my version to the shift lead", disabled=not reason.strip()):
                escalate(f"Picker wants an unsafe change ({'; '.join(sum(bad.values(), []))}). Reason: {reason}", "picker")
                st.rerun()
        else:
            st.success(f"Your version passes every safety check: {len(new)} pallet(s) "
                       f"(planner: {len(pallets)}).")
            if st.button("Use my version"):
                S.result["pallets"] = new
                S.pop("editor", None)
                st.rerun()
            st.pyplot(draw(new), width="content")

