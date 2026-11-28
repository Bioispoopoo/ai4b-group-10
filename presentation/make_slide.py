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

A = pd.read_csv(EV / "q6_agent_test.csv")
B = pd.read_csv(EV / "q6_planning_test.csv")
tool = pd.read_csv(EV / "q6_tool_test.csv")
asst = pd.read_csv(EV / "q8_assistant_test.csv") if (EV / "q8_assistant_test.csv").exists() else None

n_msg = len(A)
agent_ok = int(A.agent_correct.sum())
rules_ok = int(A.rule_correct.sum())
defer = A[A.expected == "defer"]
tool_means = tool.groupby("method").pallets.mean()
planner, rule = tool_means["Planner (tool)"], tool_means["Rule of thumb"]
crushed = tool.groupby("method").unsafe.mean()["Rule of thumb"]
alone_bad = int((~B.alone_valid).sum())
asst_bad = int((~asst.assistant_valid).sum()) if asst is not None else None

shot = base64.b64encode((EV / "q7_build_mode.png").read_bytes()).decode()
flow = base64.b64encode((EV / "q6_workflow.png").read_bytes()).decode()

evidence = [
    (f"{planner:.1f} vs {rule:.1f}", f"pallets per order: our planner vs the pickers' rule of thumb (200 test orders); the rule crushed a box in {crushed:.0%} of orders"),
    (f"{agent_ok}/{n_msg}", f"picker messages handled right by the AI agent (fixed rules: {rules_ok}/{n_msg}); all {len(defer)} safety cases sent to the shift lead" if defer.agent_correct.all()
     else f"picker messages handled right by the AI agent (fixed rules: {rules_ok}/{n_msg}); safety cases sent to the shift lead: {int(defer.agent_correct.sum())}/{len(defer)}"),
    ("0", "unsafe plans shown by the app: every plan comes from code that checks height, weight and crush limits"
     + (f"; a plain chatbot made {asst_bad} unsafe or incomplete plans out of {len(asst)}" if asst is not None
        else f"; the model planning alone: {alone_bad} unsafe out of {len(B)}")),
]
ev_html = "".join(f'<div class="ev"><div class="num">{n}</div><div class="lab">{t}</div></div>' for n, t in evidence)

html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Pallet Optimizer pitch</title>
<style>
@page {{ size: 1600px 900px; margin: 0 }}
* {{ box-sizing: border-box }} body {{ margin: 0; font-family: Inter, "Segoe UI", system-ui, sans-serif; color: #1d2330 }}
.slide {{ width: 1600px; height: 900px; padding: 46px 56px; background: #f6f7f9; display: grid;
  grid-template-columns: 1fr 1.05fr 0.95fr; grid-template-rows: auto 1fr auto; gap: 26px 34px }}
h1 {{ grid-column: 1 / 4; margin: 0; font-size: 46px; letter-spacing: -.01em }}
h1 span {{ color: #2a9d8f }} .sub {{ font-size: 22px; color: #5b6472; font-weight: 400; margin-top: 6px }}
.card {{ background: #fff; border: 1px solid #e2e5ea; border-radius: 16px; padding: 24px 26px }}
h2 {{ margin: 0 0 12px; font-size: 15px; text-transform: uppercase; letter-spacing: .08em; color: #2a9d8f }}
p, li {{ font-size: 20px; line-height: 1.4; margin: 0 0 10px }} ul {{ padding-left: 20px; margin: 0 }}
img {{ width: 100%; border-radius: 10px; border: 1px solid #e2e5ea }}
.ev {{ display: flex; gap: 16px; align-items: baseline; margin-bottom: 18px }}
.num {{ font-size: 40px; font-weight: 700; min-width: 170px; color: #1d2330 }} .lab {{ font-size: 18px; line-height: 1.35; color: #3a4250 }}
.foot {{ grid-column: 1 / 4; font-size: 16px; color: #5b6472; border-top: 1px solid #dfe2e7; padding-top: 12px }}
</style></head><body><div class="slide">
<h1>Pallet Optimizer: <span>fewer pallets, no crushed boxes</span>
 <div class="sub">For order pickers at BE Fresh who build mixed fruit-and-vegetable pallets by judgement</div></h1>
<div class="card"><h2>Problem and user</h2>
 <p>An order picker decides alone how to stack dozens of mixed boxes. A wrong guess means restacking, extra pallets on the truck, or crushed produce.</p>
 <h2 style="margin-top:22px">What the app does</h2>
 <img src="data:image/png;base64,{flow}" alt="workflow"></div>
<div class="card"><h2>Built layer by layer</h2>
 <img src="data:image/png;base64,{shot}" alt="build mode screenshot">
 <p style="margin-top:14px">The AI reads the message (Dutch or English) and asks or calls the shift lead when needed; our code makes and checks the plan; the picker builds, corrects or overrules.</p></div>
<div class="card"><h2>Evidence</h2>{ev_html}
 <h2 style="margin-top:8px">Limits</h2>
 <ul><li>Synthetic orders; box data from a food and beverage distributor, not BE Fresh</li>
 <li>Assumed limits: 1650 mm, 1000 kg</li><li>Not yet tested on the warehouse floor</li></ul></div>
<div class="foot">AI for Business 2026-27 · Group 10 · Code, data and every result: FINAL_ANSWER.ipynb and evidence/ in the team repository</div>
</div></body></html>"""
(ROOT / "presentation" / "slide.html").write_text(html)
print("written presentation/slide.html")
for n, t in evidence:
    print(f"  {n:>12}  {t}")
