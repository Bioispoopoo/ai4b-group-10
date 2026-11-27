"""
Pallet Optimizer for BE Fresh: core logic (Q6).

Pipeline:  order (box_id -> quantity)
        -> look up box data (DPLP dataset)
        -> build layers (fixed rule)
        -> arrange layers on pallets (baseline rule OR AI search)
        -> check every constraint (fixed rule)
        -> step-by-step stacking plan for the order picker

Nothing here is learned from data; the AI method is a search (simulated
annealing) that tries many stacking orders and keeps the best feasible one.
"""
import math
import random
import time
import pandas as pd

# ---------------------------------------------------------------------------
# Pallet assumptions (ASSUMPTIONS, not BE Fresh data: to be checked with BE Fresh)
# ---------------------------------------------------------------------------
PALLET_L = 1200      # mm, Euro pallet
PALLET_W = 800       # mm
MAX_LOAD_HEIGHT = 1650   # mm of goods on top of the pallet
MAX_LOAD_WEIGHT = 1000   # kg of goods per pallet


def load_boxes(path):
    df = pd.read_csv(path)
    return df.set_index("Box_ID")


# ---------------------------------------------------------------------------
# Step 1: turn an order into layers (fixed rule)
# ---------------------------------------------------------------------------
def boxes_per_layer(l, w):
    """Max boxes of one type that fit in one layer, trying both orientations."""
    a = (PALLET_L // l) * (PALLET_W // w)
    b = (PALLET_L // w) * (PALLET_W // l)
    return int(max(a, b))


def build_layers(order, boxes):
    """order: dict box_id -> quantity. Returns list of layer dicts."""
    layers = []
    for box_id, qty in order.items():
        b = boxes.loc[box_id]
        per = boxes_per_layer(b.Length, b.Width)
        full, rest = divmod(int(qty), per)
        for n, partial in [(per, False)] * full + ([(rest, True)] if rest else []):
            layers.append(dict(
                box_id=int(box_id), n=n, partial=partial,
                height=float(b.Height),
                weight=float(n * b.Weight),
                # max kg this layer may carry = compression index x area of the layer
                capacity=float(b.Compression * n * b.Length * b.Width),
                volume=float(n * b.Length * b.Width * b.Height),
            ))
    return layers


# ---------------------------------------------------------------------------
# Step 2: constraint checks (fixed rule)
# ---------------------------------------------------------------------------
def can_add_on_top(stack, layer):
    """Can `layer` be placed on top of `stack` (list of layers, bottom first)?"""
    if stack and stack[-1]["partial"]:
        return False                                  # nothing on a half-full layer
    if sum(l["height"] for l in stack) + layer["height"] > MAX_LOAD_HEIGHT:
        return False
    if sum(l["weight"] for l in stack) + layer["weight"] > MAX_LOAD_WEIGHT:
        return False
    above = layer["weight"]                           # every layer below gets this extra
    for l in reversed(stack):
        # weight already on top of l + the new layer must stay under l's capacity
        if load_on(stack, l) + above > l["capacity"]:
            return False
    return True


def load_on(stack, layer):
    i = next(k for k, l in enumerate(stack) if l is layer)
    return sum(l["weight"] for l in stack[i + 1:])


def check_plan(pallets):
    """Count violations in a finished plan (used to audit ANY method)."""
    v = dict(height=0, weight=0, compression=0, on_partial=0)
    for stack in pallets:
        if sum(l["height"] for l in stack) > MAX_LOAD_HEIGHT: v["height"] += 1
        if sum(l["weight"] for l in stack) > MAX_LOAD_WEIGHT: v["weight"] += 1
        for i, l in enumerate(stack):
            if sum(x["weight"] for x in stack[i + 1:]) > l["capacity"] + 1e-9:
                v["compression"] += 1
            if l["partial"] and i < len(stack) - 1:
                v["on_partial"] += 1
    return v


# ---------------------------------------------------------------------------
# Step 3a: BASELINE: the order picker's rule of thumb
# "heaviest boxes at the bottom", new pallet when it is too high or too heavy.
# It does NOT know the compression index (pickers don't have this number).
# ---------------------------------------------------------------------------
def baseline_plan(layers, check_compression=False):
    order = sorted(layers, key=lambda l: (l["partial"], -l["weight"] / l["n"]))
    pallets = []
    for layer in order:
        placed = False
        for stack in pallets:
            ok = (not stack[-1]["partial"]
                  and sum(l["height"] for l in stack) + layer["height"] <= MAX_LOAD_HEIGHT
                  and sum(l["weight"] for l in stack) + layer["weight"] <= MAX_LOAD_WEIGHT)
            if check_compression:
                ok = can_add_on_top(stack, layer)
            if ok:
                stack.append(layer); placed = True; break
        if not placed:
            pallets.append([layer])
    return pallets


# ---------------------------------------------------------------------------
# Step 3b: AI METHOD: simulated annealing over the stacking sequence
# A sequence of layers is "decoded" into pallets by putting each layer on the
# first pallet where all constraints still hold. The search changes the
# sequence (swap / move one layer) and keeps changes that reduce pallets,
# sometimes accepting worse ones early on to escape dead ends.
# ---------------------------------------------------------------------------
def decode(seq):
    pallets = []
    for layer in seq:
        for stack in pallets:
            if can_add_on_top(stack, layer):
                stack.append(layer); break
        else:
            pallets.append([layer])
    return pallets


def score(pallets):
    """Fewer pallets first; then prefer one nearly empty pallet (easier to remove)."""
    fill = [sum(l["height"] for l in s) / MAX_LOAD_HEIGHT for s in pallets]
    return len(pallets) + 0.5 * min(fill)


def sa_plan(layers, iters=3000, t0=0.5, t_end=0.01, seed=0):
    rng = random.Random(seed)
    # start from a sensible order: full, strong layers first
    cur = sorted(layers, key=lambda l: (l["partial"], -l["capacity"]))
    cur_p = decode(cur); cur_s = score(cur_p)
    best, best_p, best_s = cur[:], cur_p, cur_s
    n = len(cur)
    if n < 2:
        return best_p
    for k in range(iters):
        t = t0 * (t_end / t0) ** (k / iters)          # cooling schedule
        cand = cur[:]
        i, j = rng.randrange(n), rng.randrange(n)
        if rng.random() < 0.5:
            cand[i], cand[j] = cand[j], cand[i]        # swap two layers
        else:
            cand.insert(j, cand.pop(i))                # move one layer
        p = decode(cand); s = score(p)
        if s <= cur_s or rng.random() < math.exp((cur_s - s) / t):
            cur, cur_s = cand, s
            if s < best_s:
                best, best_p, best_s = cand[:], p, s
    return best_p


# ---------------------------------------------------------------------------
# Evaluation helpers
# ---------------------------------------------------------------------------
def lower_bound(layers):
    h = sum(l["height"] for l in layers) / MAX_LOAD_HEIGHT
    w = sum(l["weight"] for l in layers) / MAX_LOAD_WEIGHT
    return max(1, math.ceil(h - 1e-9), math.ceil(w - 1e-9))


def utilisation(pallets):
    vol = sum(l["volume"] for s in pallets for l in s)
    return vol / (len(pallets) * PALLET_L * PALLET_W * MAX_LOAD_HEIGHT)


def random_order(boxes, rng):
    """Synthetic mixed-pallet order: 3-8 box types, 10-120 boxes each."""
    k = rng.randint(3, 8)
    ids = rng.sample(list(boxes.index), k)
    return {i: rng.randint(10, 120) for i in ids}


def instructions(pallets, boxes):
    """Human-readable stacking plan, bottom to top."""
    lines = []
    for p, stack in enumerate(pallets, 1):
        h = sum(l["height"] for l in stack); w = sum(l["weight"] for l in stack)
        lines.append(f"PALLET {p}  ({len(stack)} layers, {h:.0f} mm high, {w:.0f} kg)")
        for i, l in enumerate(stack, 1):
            b = boxes.loc[l["box_id"]]
            tag = "  <- top, half layer" if l["partial"] else ""
            lines.append(f"  step {i}: {l['n']:>3} x box {l['box_id']:<2} "
                         f"({b.Length:.0f}x{b.Width:.0f}x{b.Height:.0f} mm, "
                         f"{l['weight']:.0f} kg, may carry {l['capacity']:.0f} kg){tag}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Entry point used by the app: validate input, plan, and decide when to defer
# ---------------------------------------------------------------------------
SAFETY_MARGIN = 0.90   # warn when a layer carries > 90% of its capacity


def plan_order(order, boxes, iters=3000, seed=0):
    """Returns dict(status, pallets, messages). status: ok | ask | warn."""
    msgs = []
    unknown = [b for b in order if b not in boxes.index]
    bad_qty = [b for b, q in order.items() if not isinstance(q, int) or q <= 0]
    if unknown:
        return dict(status="ask", pallets=None, messages=[
            f"Box {b} is not in the product data. Enter its length, width, height, "
            f"weight and compression index, or ask the shift lead." for b in unknown])
    if bad_qty:
        return dict(status="ask", pallets=None, messages=[
            f"Quantity for box {b} must be a whole number above 0." for b in bad_qty])
    layers = build_layers(order, boxes)
    pallets = sa_plan(layers, iters=iters, seed=seed)
    v = check_plan(pallets)
    if sum(v.values()):
        return dict(status="ask", pallets=pallets, messages=[
            f"No safe plan found ({v}). Do not build; ask the shift lead."])
    for p, s in enumerate(pallets, 1):
        for i, l in enumerate(s):
            load = sum(x["weight"] for x in s[i + 1:])
            if load > SAFETY_MARGIN * l["capacity"]:
                msgs.append(f"Pallet {p}, step {i+1}: box {l['box_id']} carries "
                            f"{load:.0f} of max {l['capacity']:.0f} kg. Check the boxes "
                            f"are dry and undamaged before stacking on top.")
    lb = lower_bound(layers)
    if len(pallets) > lb:
        msgs.append(f"Plan uses {len(pallets)} pallets; the theoretical minimum is {lb}.")
    return dict(status="warn" if any("carries" in m for m in msgs) else "ok",
                pallets=pallets, messages=msgs)


def plan_to_dict(pallets, boxes):
    """Compact, model-readable version of a plan (what the tool sends back)."""
    out = []
    for p, stack in enumerate(pallets, 1):
        out.append(dict(
            pallet=p,
            height_mm=round(sum(l["height"] for l in stack)),
            weight_kg=round(sum(l["weight"] for l in stack)),
            steps=[dict(step=i, boxes=l["n"], box_id=l["box_id"],
                        half_layer=l["partial"]) for i, l in enumerate(stack, 1)]))
    return out


def layer_table(layers):
    """Layers as a numbered table, for the 'language model without tool' test."""
    return [dict(layer=i, box_id=l["box_id"], boxes=l["n"], half_layer=l["partial"],
                 height_mm=round(l["height"]), weight_kg=round(l["weight"], 1),
                 may_carry_kg=round(l["capacity"])) for i, l in enumerate(layers)]
