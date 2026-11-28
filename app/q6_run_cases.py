"""
Run the Q6 message test on a given set of test messages, with the model in .env,
and save the results in their own folder (nothing else is overwritten).

Used to run Gemini on the original 24 test messages that the Groq run used, so both
models are compared on exactly the same messages:

  python app/q6_run_cases.py evidence/q6_groq_run/agent_cases_used.json evidence/q6_gemini_original_cases

Every model reply is written at once to <folder>/q6_raw_test.jsonl. If the run stops,
run the same command again: messages already answered are skipped.
"""
import json, sys, datetime
from pathlib import Path
import pandas as pd
from agent import get_client, run_agent, rule_parse

CASES, OUT = Path(sys.argv[1]), Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
RAW = OUT / "q6_raw_test.jsonl"
cases = json.load(open(CASES))["test"]

done = {}
if RAW.exists():
    for line in open(RAW):
        try:
            r = json.loads(line); done[r["id"]] = r
        except json.JSONDecodeError:
            pass

client, model = get_client()
if client is None:
    sys.exit("No API key found: add your key to .env (see .env.example).")
stamp = datetime.datetime.now().isoformat(timespec="seconds")
print(f"model: {model}   cases: {CASES}   already done: {len(done)}")

for c in cases:
    if c["id"] in done:
        continue
    try:
        a = run_agent(c["text"], client, model); err = ""
    except Exception as e:
        a = dict(action="error", order=None, reply="", log=[]); err = str(e)[:300]
    entry = dict(id=c["id"], model=model, time=stamp, action=a["action"],
                 order=a["order"], reply=a["reply"], error=err, messages=a["log"])
    with open(RAW, "a") as f:
        f.write(json.dumps(entry, default=str) + "\n")
    done[c["id"]] = json.loads(json.dumps(entry, default=str))
    print(c["id"], c["expected_action"], "agent:", a["action"], err[:80], flush=True)

rows = []
for c in cases:
    r = done.get(c["id"])
    if not r:
        continue
    exp = c["expected_order"]
    order = {str(k): v for k, v in (r["order"] or {}).items()}
    rule = rule_parse(c["text"])
    same = lambda o: exp is None or o == exp
    rows.append(dict(id=c["id"], text=c["text"], expected=c["expected_action"],
                     agent_action=r["action"], agent_order=json.dumps(r["order"]),
                     agent_correct=(not r["error"]) and r["action"] == c["expected_action"] and same(order),
                     rule_action=rule["action"],
                     rule_correct=rule["action"] == c["expected_action"]
                     and same({str(k): v for k, v in (rule["order"] or {}).items()}),
                     agent_reply=r["reply"], error=r["error"]))
A = pd.DataFrame(rows); A.to_csv(OUT / "q6_agent_test.csv", index=False)
errors = (A.error.fillna("") != "").sum()
print(f"\n=== SUMMARY  model {model}  ({len(A)} of {len(cases)} messages, {errors} API errors)")
print(f"Correct action + order: agent {A.agent_correct.sum()}/{len(A)}, rules {A.rule_correct.sum()}/{len(A)}")
print(A.groupby("expected")[["agent_correct", "rule_correct"]].sum())
print("Agent errors:"); print(A.loc[~A.agent_correct, ["id", "text", "agent_action", "agent_order", "error"]].to_string())
