"""
Q6 evaluation of the language-model agent. Needs an API key in .env.

  python app/q6_llm_eval.py dev     # development cases: use while adjusting the prompt
  python app/q6_llm_eval.py test    # FINAL: run once, after the prompt is frozen

Writes evidence/q6_agent_<set>.csv, evidence/q6_planning_<set>.csv and the full
model conversations in evidence/q6_raw_<set>.jsonl (evidence that the results are real).
"""
import json, random, sys, time, datetime
from pathlib import Path
import pandas as pd
import agent
from agent import (BOXES, run_agent, rule_parse, llm_plan_without_tool)
from pallet import random_order, build_layers, sa_plan, baseline_plan, check_plan, lower_bound

HERE = Path(__file__).parent
OUT = HERE.parent / "evidence"; OUT.mkdir(exist_ok=True)
SPLIT = sys.argv[1] if len(sys.argv) > 1 else "dev"
client, model = agent.get_client()
if client is None:
    sys.exit("No API key found: copy .env.example to .env and add your key.")
cases = json.load(open(HERE / "data" / "agent_cases.json"))[SPLIT]
raw = open(OUT / f"q6_raw_{SPLIT}.jsonl", "w")
stamp = datetime.datetime.now().isoformat(timespec="seconds")
print(f"model: {model}   set: {SPLIT}   started: {stamp}")

# --- Part A: reading the order and choosing plan / ask / defer -------------
rows = []
for c in cases:
    exp = c["expected_order"]
    t = time.time()
    try:
        a = run_agent(c["text"], client, model); err = ""
    except Exception as e:
        a = dict(action="error", order=None, reply="", log=[]); err = str(e)[:200]
    sec = time.time() - t
    r = rule_parse(c["text"])
    same = lambda o: exp is None or {str(k): v for k, v in (o or {}).items()} == exp
    rows.append(dict(id=c["id"], text=c["text"], expected=c["expected_action"],
                     agent_action=a["action"], agent_correct=a["action"] == c["expected_action"] and same(a["order"]),
                     rule_action=r["action"], rule_correct=r["action"] == c["expected_action"] and same(r["order"]),
                     agent_reply=a["reply"], seconds=round(sec, 1), error=err))
    raw.write(json.dumps(dict(part="A", id=c["id"], model=model, time=stamp,
                              messages=a["log"]), default=str) + "\n")
    print(c["id"], c["expected_action"], "agent:", a["action"], "rule:", r["action"])
A = pd.DataFrame(rows); A.to_csv(OUT / f"q6_agent_{SPLIT}.csv", index=False)

# --- Part B: planning: model alone vs model + tool vs rule of thumb -------
seeds = range(2000, 2010) if SPLIT == "dev" else range(3000, 3030)   # new orders, not used before
rows = []
for s in seeds:
    o = random_order(BOXES, random.Random(s)); L = build_layers(o, BOXES)
    alone = llm_plan_without_tool(o, client, model)
    text = "Order: " + ", ".join(f"box {b} x {q}" for b, q in o.items())
    tool = run_agent(text, client, model)
    rule = baseline_plan(L)
    rows.append(dict(seed=s, layers=len(L), lower_bound=lower_bound(L),
        alone_valid=alone["valid"], alone_pallets=len(alone["pallets"]) if alone["valid"] else None,
        alone_problem="" if alone["valid"] else alone["reason"],
        tool_called=tool["action"] == "plan", tool_order_exact=tool["order"] == o,
        tool_pallets=len(tool["plan_result"]["pallets"]) if tool["plan_result"] and tool["plan_result"]["pallets"] else None,
        rule_pallets=len(rule), rule_crushed=check_plan(rule)["compression"] > 0))
    raw.write(json.dumps(dict(part="B", seed=s, model=model, time=stamp,
                              alone_reply=alone["raw"], tool_messages=tool["log"]), default=str) + "\n")
    print("order", s, "alone valid:", alone["valid"], "tool:", rows[-1]["tool_pallets"])
B = pd.DataFrame(rows); B.to_csv(OUT / f"q6_planning_{SPLIT}.csv", index=False)
raw.close()

print("\n=== SUMMARY", SPLIT, model, stamp)
print(f"A. Correct action + order: agent {A.agent_correct.mean():.0%}, rules {A.rule_correct.mean():.0%} (n={len(A)})")
print(A.groupby("expected")[["agent_correct", "rule_correct"]].mean().round(2))
print(f"B. Model alone: valid safe plan in {B.alone_valid.mean():.0%} of {len(B)} orders")
print(f"   Model + tool: tool called with the exact order in {(B.tool_called & B.tool_order_exact).mean():.0%}")
ok = B[B.alone_valid & B.tool_pallets.notna()]
print(f"   Pallets on the {len(ok)} orders where the model alone made a safe plan: "
      + str(ok[["alone_pallets", "tool_pallets", "rule_pallets", "lower_bound"]].mean().round(2).to_dict()))
print(f"   Pallets, model + tool vs rule of thumb, all orders: {B.tool_pallets.mean():.2f} vs {B.rule_pallets.mean():.2f}")
