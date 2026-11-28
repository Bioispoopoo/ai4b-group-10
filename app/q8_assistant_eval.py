"""
Q8: a fair attempt with an ORDINARY AI ASSISTANT (the same language model as a plain
chatbot, without our tool), on the same 30 held-out orders as Q6 (seeds 3000-3029).

The assistant gets what a picker could paste into a chatbot: the order, the rows of the
box table for the boxes in the order, and the pallet rules in plain words. It must form
the layers AND stack them itself. Our code then checks every plan with the same rules
as the planner (pallet.check_plan) and counts pallets.

    python app/q8_assistant_eval.py          # needs an API key (see README)

Writes evidence/q8_assistant_test.csv and evidence/q8_assistant_raw.jsonl.
"""
import datetime
import json
import random
import re
import sys
from pathlib import Path

import pandas as pd

import agent
from agent import BOXES, chat
from pallet import (MAX_LOAD_HEIGHT, MAX_LOAD_WEIGHT, PALLET_L, PALLET_W, baseline_plan,
                    boxes_per_layer, build_layers, check_plan, lower_bound, random_order, sa_plan)

OUT = Path(__file__).parent.parent / "evidence"

PROMPT = """I build mixed pallets in a fresh-produce warehouse. Please make a stacking plan for this order.

Order: {order}

Box data (one row per box type in the order; mm and kg). "compression" times the floor area
of a layer (mm2) is the maximum weight in kg that layer can carry on top of it:
{table}

Rules:
- Euro pallet {L} x {W} mm. Each layer holds only one box type, all boxes turned the same way
  (you may turn the boxes 90 degrees). A full layer is as many boxes as fit on the pallet floor.
- Use every box in the order exactly once. Leftover boxes of a type may form one part-full
  layer, which must be the top layer of its pallet.
- Per pallet: at most {H} mm of goods high and at most {KG} kg.
- The weight resting on any layer may not exceed what that layer can carry.
- Use as few pallets as possible.

Reply with JSON only, bottom layer first:
{{"pallets": [[{{"box_id": 7, "boxes": 12}}, {{"box_id": 43, "boxes": 12}}], [...]]}}"""


def layer(box_id, n):
    b = BOXES.loc[box_id]
    per = boxes_per_layer(b.Length, b.Width)
    return dict(box_id=int(box_id), n=int(n), partial=n < per, height=float(b.Height),
                weight=float(n * b.Weight), capacity=float(b.Compression * n * b.Length * b.Width),
                volume=float(n * b.Length * b.Width * b.Height), too_many=n > per)


def judge(reply, order):
    """Turn the assistant's JSON into layers and check it. Returns (valid, problem, pallets)."""
    m = re.search(r"\{.*\}", reply or "", re.S)
    try:
        raw = json.loads(m.group(0))["pallets"]
        pallets = [[layer(int(x["box_id"]), int(x["boxes"])) for x in p] for p in raw if p]
    except Exception as e:
        return False, f"unreadable reply: {type(e).__name__}", None
    used = {}
    for p in pallets:
        for l in p:
            used[l["box_id"]] = used.get(l["box_id"], 0) + l["n"]
    if used != {int(k): v for k, v in order.items()}:
        return False, "boxes missing or counted twice", pallets
    if any(l["too_many"] or l["n"] <= 0 for p in pallets for l in p):
        return False, "a layer holds more boxes than fit on the pallet", pallets
    v = check_plan(pallets)
    bad = {k: n for k, n in v.items() if n}
    return (not bad), ("" if not bad else "breaks rules: " + ", ".join(bad)), pallets


def main():
    client, model = agent.get_client()
    if client is None:
        sys.exit("No API key found: copy .env.example to .env and add your key.")
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    rows, raw = [], open(OUT / "q8_assistant_raw.jsonl", "w")
    print(f"model: {model}   started: {stamp}")
    for s in range(3000, 3030):                       # the same held-out orders as Q6 part B
        o = random_order(BOXES, random.Random(s))
        tbl = BOXES.loc[list(o)].reset_index()[["Box_ID", "Length", "Width", "Height", "Weight", "Compression"]]
        prompt = PROMPT.format(order=", ".join(f"box {b} x {q}" for b, q in o.items()),
                               table=tbl.to_string(index=False), L=PALLET_L, W=PALLET_W,
                               H=MAX_LOAD_HEIGHT, KG=MAX_LOAD_WEIGHT)
        try:
            reply = chat(client, model, [{"role": "user", "content": prompt}]).choices[0].message.content or ""
            err = ""
        except Exception as e:
            reply, err = "", str(e)[:200]
        valid, problem, pallets = judge(reply, o) if not err else (False, "API error", None)
        L = build_layers(o, BOXES)
        rows.append(dict(seed=s, lower_bound=lower_bound(L), assistant_valid=valid, assistant_problem=problem,
                         assistant_pallets=len(pallets) if valid else None,
                         our_app_pallets=len(sa_plan(L, iters=3000)), rule_pallets=len(baseline_plan(L)), error=err))
        raw.write(json.dumps(dict(seed=s, model=model, time=stamp, prompt=prompt, reply=reply)) + "\n")
        print(s, "valid" if valid else f"INVALID ({problem})", rows[-1]["assistant_pallets"])
    raw.close()
    R = pd.DataFrame(rows)
    R.to_csv(OUT / "q8_assistant_test.csv", index=False)
    print(f"\n=== SUMMARY {model} {stamp}")
    print(f"Ordinary assistant: safe, complete plan in {R.assistant_valid.sum()} of {len(R)} orders; API errors: {(R.error != '').sum()}")
    print("Problems:", R.loc[~R.assistant_valid, "assistant_problem"].value_counts().to_dict())
    ok = R[R.assistant_valid]
    print(f"On the {len(ok)} valid orders, pallets: assistant {ok.assistant_pallets.mean():.2f}, "
          f"our app {ok.our_app_pallets.mean():.2f}, rule of thumb {ok.rule_pallets.mean():.2f}, minimum {ok.lower_bound.mean():.2f}")


if __name__ == "__main__":
    main()
