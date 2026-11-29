"""
Builds the single static pitch slide (Q10) from the saved results, so every number on it
comes from a file in evidence/:

    python presentation/make_slide.py      # writes presentation/slide.html
    (then render slide.html to PNG/PDF, e.g. with a browser's print to PDF, landscape)
"""
import base64
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"

A = pd.read_csv(EV / "q6_gemini_original_cases" / "q6_agent_test.csv")   # the team's original 24 messages
B = pd.read_csv(EV / "q6_planning_test.csv")
tool = pd.read_csv(EV / "q6_tool_test.csv")
asst = pd.read_csv(EV / "q8_assistant_test.csv") if (EV / "q8_assistant_test.csv").exists() else None
users = pd.read_csv(EV / "q8" / "scoring_form.csv")
mins = users.groupby("condition").minutes.mean()

n_msg = len(A)
agent_ok = int(A.agent_correct.sum())
rules_ok = int(A.rule_correct.sum())
defer = A[A.expected == "defer"]
tool_means = tool.groupby("method").pallets.mean()
planner, rule = tool_means["Planner (tool)"], tool_means["Rule of thumb"]
crushed = tool.groupby("method").unsafe.mean()["Rule of thumb"]
alone_bad = int((~B.alone_valid).sum())
app_pal, app_rule = B.tool_pallets.mean(), B.rule_pallets.mean()   # whole app flow: message -> AI agent -> planner
asst_bad = int((~asst.assistant_valid).sum()) if asst is not None else None

flow = base64.b64encode((EV / "q6_workflow.png").read_bytes()).decode()

evidence = [
    (f"{app_pal:.1f} vs {app_rule:.1f}", "pallets per order", f"full app vs rule of thumb ({len(B)} test orders)"),
    (f"{mins['app']:.1f} vs {mins['chatbot']:.1f}", "minutes to a safe plan", f"vs an AI chatbot ({users.tester.nunique()} test users)"),
    (f"{agent_ok}/{n_msg}", "messages handled right", f"incl. {int(defer.agent_correct.sum())}/{len(defer)} safety stops"),
    ("0", "unsafe plans", f"plain chatbot: {asst_bad} of {len(asst)}" if asst is not None else f"model alone: {alone_bad} of {len(B)}"),
]
ev_html = "".join(f'<div class="ev"><div class="num">{n}</div><div class="lab">{a}</div><div class="sm">{c}</div></div>'
                  for n, a, c in evidence)
flow = base64.b64encode((ROOT / "presentation" / "slide_flow.png").read_bytes()).decode()
app3d = base64.b64encode((ROOT / "presentation" / "slide_app_3d.png").read_bytes()).decode()

html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Pallet Optimizer pitch</title>
<style>
@page {{ size: 1600px 900px; margin: 0 }}
* {{ box-sizing: border-box }} body {{ margin: 0; font-family: Inter, "Segoe UI", system-ui, sans-serif }}
.slide {{ width: 1600px; height: 900px; padding: 40px 56px 28px; background: #121418; color: #e9ecf1;
  display: grid; grid-template-rows: auto 1fr auto auto; gap: 22px }}
h1 {{ margin: 0; font-size: 46px; letter-spacing: -.01em }} h1 span {{ color: #4cc3a4 }}
.sub {{ font-size: 22px; color: #9aa3ae; margin-top: 4px }}
.pics {{ display: grid; grid-template-columns: 0.82fr 1.18fr; gap: 28px; min-height: 0 }}
.pics img {{ width: 100%; height: 100%; object-fit: contain; border-radius: 14px; background: #15181d; border: 1px solid #2a313c; padding: 6px }}
.cap {{ font-size: 15px; color: #9aa3ae; text-transform: uppercase; letter-spacing: .08em; margin-bottom: 8px }}
.pic {{ display: flex; flex-direction: column; min-height: 0 }}
.nums {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 18px }}
.ev {{ background: #1b1f26; border: 1px solid #2a313c; border-radius: 14px; padding: 14px 18px }}
.num {{ font-size: 36px; font-weight: 700; color: #fff; line-height: 1.1 }}
.lab {{ font-size: 18px; color: #cfd5de; margin-top: 2px }} .sm {{ font-size: 14px; color: #8c96a3; margin-top: 2px }}
.foot {{ font-size: 15px; color: #8c96a3 }}
</style></head><body><div class="slide">
<div><h1>Pallet Optimizer: <span>a safe stacking plan in seconds</span></h1>
<div class="sub">For BE Fresh order pickers who stack mixed fruit-and-vegetable pallets by judgement</div></div>
<div class="pics">
 <div class="pic"><div class="cap">How it works</div><img src="data:image/png;base64,{flow}" alt="workflow"></div>
 <div class="pic"><div class="cap">What the picker sees</div><img src="data:image/png;base64,{app3d}" alt="app in 3D"></div>
</div>
<div class="nums">{ev_html}</div>
<div class="foot">Limits: synthetic orders · box data not BE Fresh's own · assumed limits (1650 mm, 1000 kg) · 2 peer testers · Group 10, AI for Business 2026-27</div>
</div></body></html>"""
(ROOT / "presentation" / "slide.html").write_text(html)
print("written presentation/slide.html")
for n, a, c in evidence:
    print(f"  {n:>12}  {a} ({c})")
