"""
Q8 helper: check a plan written down during a user test (e.g. copied from a chatbot's answer).

    python app/q8_check_plan.py "box 20 x 10, box 33 x 63, box 30 x 55" "33:12,33:12,30:15 | 30:15,30:15,20:10"

Second argument: pallets separated by |, layers bottom first as box:number_of_boxes.
Prints whether the plan uses every box once and passes the same safety rules as the app.
"""
import json
import sys

from agent import rule_parse
from q8_assistant_eval import judge

order = rule_parse(sys.argv[1])["order"]
plan = {"pallets": [[{"box_id": int(b), "boxes": int(n)} for b, n in (x.split(":") for x in p.split(",") if x.strip())]
                    for p in sys.argv[2].split("|")]}
valid, problem, pallets = judge(json.dumps(plan), order)
print(f"order: {order}")
print(f"pallets: {len(plan['pallets'])}  ->  {'SAFE and complete' if valid else 'NOT OK: ' + problem}")
