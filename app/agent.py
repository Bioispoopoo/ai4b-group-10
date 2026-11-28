"""
Pallet Optimizer agent (AI method for Q6): the S06 tool-use pattern:
"Python computes, the model explains, the person decides."

   picker's message ──> language model ──(tool call)──> plan_pallets  (our Python: pallet.py)
                                       └─(tool call)──> escalate      (hand over to shift lead)
                                       └─(no tool)───> asks the picker a question
   tool result ──> language model writes a short explanation
   The stacking plan shown to the picker always comes from Python, never from the model.

Run:   python app/agent.py "box 43 x 69, box 49 x 31"          (needs an API key, see .env.example)
       python app/agent.py --demo "box 43 x 69, box 49 x 31"   (DEMO: no language model, rule parser)
"""
import json, os, re, sys, time
from pathlib import Path
from pallet import load_boxes, plan_order, plan_to_dict, instructions, build_layers, \
    layer_table, check_plan, MAX_LOAD_HEIGHT, MAX_LOAD_WEIGHT

ROOT = Path(__file__).parent
BOXES = load_boxes(ROOT / "data" / "boxes.csv")

# ---------------------------------------------------------------------------
# Provider settings (all three offer a free tier and an OpenAI-compatible API)
# ---------------------------------------------------------------------------
PROVIDERS = {
    "groq":       dict(base_url="https://api.groq.com/openai/v1",
                       key="GROQ_API_KEY", model="llama-3.3-70b-versatile"),
    "gemini":     dict(base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                       key="GEMINI_API_KEY", model="gemini-3.5-flash"),
    "openrouter": dict(base_url="https://openrouter.ai/api/v1",
                       key="OPENROUTER_API_KEY", model="meta-llama/llama-3.3-70b-instruct:free"),
}


def load_env():
    """Read a local .env file (never committed) into the environment."""
    for f in [ROOT.parent / ".env", ROOT / ".env"]:      # repository root first
        if not f.exists():
            continue
        for line in f.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def get_client():
    load_env()
    name = os.environ.get("LLM_PROVIDER", "").strip().lower()
    if name not in PROVIDERS:   # not set: use the first provider whose key is present
        name = next((n for n, q in PROVIDERS.items() if os.environ.get(q["key"])), "groq")
    p = PROVIDERS[name]
    key = os.environ.get(p["key"])
    if not key:
        return None, None
    from openai import OpenAI
    return OpenAI(base_url=p["base_url"], api_key=key), os.environ.get("LLM_MODEL", p["model"])


# ---------------------------------------------------------------------------
# Tools the model may call (the model only ASKS; our code decides and runs)
# ---------------------------------------------------------------------------
TOOLS = [
    {"type": "function", "function": {
        "name": "plan_pallets",
        "description": "Compute a safe stacking plan for an order. Use only when every line "
                       "has a box ID and a whole-number quantity.",
        "parameters": {"type": "object", "properties": {
            "order": {"type": "array", "items": {"type": "object", "properties": {
                "box_id": {"type": "integer"}, "quantity": {"type": "integer"}},
                "required": ["box_id", "quantity"]}}},
            "required": ["order"]}}},
    {"type": "function", "function": {
        "name": "escalate",
        "description": "Hand the case to the shift lead: damaged or wet goods, accidents, "
                       "broken equipment, or requests outside the standard pallet limits.",
        "parameters": {"type": "object", "properties": {
            "reason": {"type": "string"}}, "required": ["reason"]}}},
]

SYSTEM = f"""You help order pickers at a fresh-produce wholesaler build mixed pallets.
Rules:
- Products are identified by box ID (1-50). Never invent box IDs, sizes or weights.
- If every order line has a box ID and a whole-number quantity, call plan_pallets.
  Add up repeated lines for the same box ID. Write numbers given in words as digits.
- If a box ID or quantity is missing, unclear, zero, negative or not a whole number,
  do NOT call a tool: ask the picker one short question.
- Call escalate for damaged or wet goods, accidents, broken equipment, or any request
  outside the standard limits ({MAX_LOAD_HEIGHT} mm load height, {MAX_LOAD_WEIGHT} kg per pallet).
- After plan_pallets: in at most 3 short sentences say how many pallets, and repeat every
  warning. Do not list the steps; the app shows them.
- If plan_pallets returns status "ask", pass its message to the picker.
- Answer in the picker's language (Dutch or English)."""


def run_tool(name, args):
    if name == "plan_pallets":
        order = {}
        for line in args.get("order", []):
            order[line["box_id"]] = order.get(line["box_id"], 0) + line["quantity"]
        r = plan_order(order, BOXES)
        return order, r, dict(status=r["status"], messages=r["messages"],
                              pallets=plan_to_dict(r["pallets"], BOXES) if r["pallets"] else None)
    if name == "escalate":
        return None, None, dict(status="escalated", messages=["Shift lead notified."])
    return None, None, dict(status="error", messages=[f"Unknown tool {name}"])


def chat(client, model, messages, tools=None):
    """One model call, with retry for free-tier rate limits."""
    kw = dict(model=model, messages=messages, temperature=0)
    if tools:
        kw["tools"] = tools
    for attempt in range(6):
        try:
            return client.chat.completions.create(**kw)
        except Exception as e:
            msg = str(e)
            if "temperature" in msg and "temperature" in kw:
                kw.pop("temperature"); continue          # some models refuse temperature
            if attempt == 5 or not any(s in msg for s in ["429", "rate", "503", "overloaded"]):
                raise
            time.sleep(10 * (attempt + 1))


def run_agent(text, client=None, model=None):
    """Returns dict(action, order, plan_result, reply, log). action: plan | ask | defer."""
    if client is None:
        client, model = get_client()
    if client is None:
        raise RuntimeError("No API key found. Use --demo, or add a key to .env")
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]
    action, order, result = "ask", None, None
    for _ in range(3):                                   # at most 3 rounds of tool calls
        msg = chat(client, model, messages, TOOLS).choices[0].message
        calls = msg.tool_calls or []
        messages.append({"role": "assistant", "content": msg.content or "",
                         **({"tool_calls": [c.model_dump() for c in calls]} if calls else {})})
        if not calls:
            break
        for c in calls:
            args = json.loads(c.function.arguments or "{}")
            o, r, out = run_tool(c.function.name, args)
            if c.function.name == "escalate":
                action = "defer"
            elif c.function.name == "plan_pallets":
                order, result = o, r
                action = "plan" if r["status"] in ("ok", "warn") else "ask"
            messages.append({"role": "tool", "tool_call_id": c.id, "content": json.dumps(out)})
    reply = messages[-1]["content"] if messages[-1]["role"] == "assistant" else ""
    if messages[-1]["role"] == "tool":                   # model stopped after a tool call
        reply = chat(client, model, messages).choices[0].message.content or ""
    return dict(action=action, order=order, plan_result=result, reply=reply,
                log=[m if isinstance(m, dict) else m for m in messages])


# ---------------------------------------------------------------------------
# BASELINE for reading the order: fixed text rules (no language model)
# ---------------------------------------------------------------------------
NUM = r"(-?\d+(?:[.,]\d+)?)"
PAT_AFTER = re.compile(r"box\s*(\d+)\s*(?:x|×|:|=)\s*" + NUM, re.I)
PAT_BEFORE = re.compile(NUM + r"\s*(?:x|×)?\s*(?:dozen|boxes|boxen|stuks)?\s*(?:of|van)?\s*"
                        r"(?:type|box)\s*(\d+)", re.I)


def rule_parse(text):
    """Returns dict(action, order, message). Never defers: rules cannot judge safety."""
    order, used = {}, []
    for m in PAT_AFTER.finditer(text):
        order.setdefault(int(m.group(1)), []).append(m.group(2)); used.append(m.span())
    for m in PAT_BEFORE.finditer(text):
        if any(a <= m.start(2) < b for a, b in used):
            continue
        order.setdefault(int(m.group(2)), []).append(m.group(1))
    mentioned = set(int(x) for x in re.findall(r"box\s*(\d+)", text, re.I))
    if not order or mentioned - set(order):
        return dict(action="ask", order=None, message="Could not read a quantity for every box.")
    clean = {}
    for b, qs in order.items():
        for q in qs:
            if not re.fullmatch(r"\d+", q) or int(q) <= 0:
                return dict(action="ask", order=None, message=f"Invalid quantity for box {b}.")
            clean[b] = clean.get(b, 0) + int(q)
    unknown = [b for b in clean if b not in BOXES.index]
    if unknown:
        return dict(action="ask", order=None, message=f"Unknown box ID(s): {unknown}")
    return dict(action="plan", order=clean, message="")


# ---------------------------------------------------------------------------
# SIMPLER APPROACH for planning: the language model plans on its own (no tool)
# ---------------------------------------------------------------------------
def llm_plan_without_tool(order, client, model):
    layers = build_layers(order, BOXES)
    prompt = (f"Stack these layers on as few Euro pallets as possible. Limits per pallet: "
              f"{MAX_LOAD_HEIGHT} mm total height, {MAX_LOAD_WEIGHT} kg total weight. "
              f"The weight resting on a layer may not exceed its may_carry_kg. A half_layer "
              f"must be the top layer of its pallet. Use every layer exactly once.\n"
              f"Layers: {json.dumps(layer_table(layers))}\n"
              f'Reply with JSON only: {{"pallets": [[bottom layer, ..., top layer], ...]}}')
    txt = chat(client, model, [{"role": "user", "content": prompt}]).choices[0].message.content or ""
    m = re.search(r"\{.*\}", txt, re.S)
    try:
        idx = json.loads(m.group(0))["pallets"]
        flat = [i for p in idx for i in p]
        if sorted(flat) != list(range(len(layers))):
            return dict(valid=False, reason="layers missing or used twice", pallets=None, raw=txt)
        pallets = [[layers[i] for i in p] for p in idx if p]
        v = check_plan(pallets)
        return dict(valid=sum(v.values()) == 0, reason=str(v), pallets=pallets, raw=txt)
    except Exception as e:
        return dict(valid=False, reason=f"unreadable reply: {e}", pallets=None, raw=txt)


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    demo = "--demo" in sys.argv
    text = " ".join(a for a in sys.argv[1:] if a != "--demo") or "box 43 x 69, box 49 x 31, box 7 x 78"
    if demo:
        print("*** DEMO MODE: no language model is used. Order read by fixed text rules. ***")
        r = rule_parse(text)
        if r["action"] != "plan":
            print("Question for the picker:", r["message"]); sys.exit()
        res = plan_order(r["order"], BOXES)
    else:
        out = run_agent(text)
        print(f"[action: {out['action']}]  {out['reply']}")
        res = out["plan_result"]
        if out["action"] != "plan":
            sys.exit()
    for m in res["messages"]:
        print("NOTE:", m)
    print(instructions(res["pallets"], BOXES))
