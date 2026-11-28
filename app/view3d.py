"""
Interactive 3D view of pallet plans (plotly). Display only: it draws the plan that
app/pallet.py made and checked, and changes nothing in it.

Each layer is drawn as its real grid of boxes on a 1200 x 800 mm Euro pallet, turned the
way pallet.boxes_per_layer counts them. A half layer fills the grid row by row.
In build mode, placed layers are solid, the current layer is outlined, later layers are ghosts.
"""
import math

import plotly.graph_objects as go

from pallet import PALLET_L, PALLET_W

GAP = 450          # mm between pallets in the overview
PALLET_H = 144     # mm, height of the wooden pallet itself


def _grid(box):
    """(nx, ny, dx, dy): boxes along the 1200 edge, along the 800 edge, and their footprint."""
    a = (PALLET_L // box.Length) * (PALLET_W // box.Width)
    b = (PALLET_L // box.Width) * (PALLET_W // box.Length)
    if a >= b:
        return int(PALLET_L // box.Length), int(PALLET_W // box.Width), box.Length, box.Width
    return int(PALLET_L // box.Width), int(PALLET_W // box.Length), box.Width, box.Length


def _cuboids(xs, ys, z0, dx, dy, dz):
    """Vertices and triangle indices for a set of boxes of the same size (one mesh)."""
    X, Y, Z, I, J, K = [], [], [], [], [], []
    faces = [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
             (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    for x, y in zip(xs, ys):
        b = len(X)
        for zz in (z0, z0 + dz):
            X += [x, x + dx, x + dx, x]
            Y += [y, y, y + dy, y + dy]
            Z += [zz] * 4
        for f in faces:
            I.append(b + f[0]); J.append(b + f[1]); K.append(b + f[2])
    return X, Y, Z, I, J, K


def _edges(xs, ys, z0, dx, dy, dz):
    """Outline of each box as one line trace (None separates the boxes)."""
    ex, ey, ez = [], [], []
    for x, y in zip(xs, ys):
        c = [(x, y), (x + dx, y), (x + dx, y + dy), (x, y + dy), (x, y)]
        for zz in (z0, z0 + dz):
            for p in c:
                ex.append(p[0]); ey.append(p[1]); ez.append(zz)
            ex.append(None); ey.append(None); ez.append(None)
        for p in c[:4]:
            ex += [p[0], p[0], None]; ey += [p[1], p[1], None]; ez += [z0, z0 + dz, None]
    return ex, ey, ez


def pallet_figure(pallets, boxes, colours, only=None, highlight=None, night=False, height=520, zoom=1.0, turn=0):
    """Plotly figure of all pallets (only=None) or one pallet with layer `highlight` as the current step."""
    idx = [only] if only is not None else list(range(len(pallets)))
    fig = go.Figure()
    line = "#e6e8ec" if night else "#ffffff"
    for k, p in enumerate(idx):
        ox = k * (PALLET_L + GAP)
        # the wooden pallet
        X, Y, Z, I, J, K = _cuboids([ox], [0], -PALLET_H, PALLET_L, PALLET_W, PALLET_H)
        fig.add_trace(go.Mesh3d(x=X, y=Y, z=Z, i=I, j=J, k=K, color="#a67c52", flatshading=True,
                                hoverinfo="skip", showlegend=False))
        z = 0
        for s, l in enumerate(pallets[p]):
            box = boxes.loc[l["box_id"]]
            nx, ny, dx, dy = _grid(box)
            x0 = ox + (PALLET_L - nx * dx) / 2
            y0 = (PALLET_W - ny * dy) / 2
            cells = [(x0 + i * dx, y0 + j * dy) for j in range(ny) for i in range(nx)][: l["n"]]
            xs, ys = [c[0] for c in cells], [c[1] for c in cells]
            h = float(box.Height)
            if highlight is None or s <= highlight:
                op = 1.0
            else:
                op = 0.12                                  # still to come: ghost
            X, Y, Z, I, J, K = _cuboids(xs, ys, z, dx, dy, h)
            fig.add_trace(go.Mesh3d(
                x=X, y=Y, z=Z, i=I, j=J, k=K, color=colours[l["box_id"]], opacity=op, flatshading=True,
                name=f"Pallet {p + 1}, step {s + 1}", hovertemplate=(
                    f"Pallet {p + 1} · step {s + 1}<br>{l['n']} × box {l['box_id']}"
                    f"{' (half layer)' if l['partial'] else ''}<extra></extra>"), showlegend=False))
            ex, ey, ez = _edges(xs, ys, z, dx, dy, h)
            current = highlight is not None and s == highlight
            fig.add_trace(go.Scatter3d(
                x=ex, y=ey, z=ez, mode="lines", hoverinfo="skip", showlegend=False,
                line=dict(color=("#111111" if not night else "#ffffff") if current else line,
                          width=6 if current else 1.5),
                opacity=1.0 if op == 1.0 or current else 0.25))
            z += h
        fig.add_trace(go.Scatter3d(x=[ox + PALLET_L / 2], y=[-420], z=[-PALLET_H], mode="text",
                                   text=[f"<b>Pallet {p + 1}</b>"], hoverinfo="skip", showlegend=False,
                                   textfont=dict(size=14, color="#e6e8ec" if night else "#333333")))
    axis = dict(visible=False, showbackground=False)
    fig.update_layout(
        height=height, margin=dict(l=0, r=0, t=0, b=0), paper_bgcolor="rgba(0,0,0,0)",
        scene=dict(xaxis=axis, yaxis=axis, zaxis=axis, aspectmode="data",
                   camera=dict(eye=_eye(only is not None, zoom, turn))),
        dragmode="turntable", uirevision=f"{zoom}-{turn}-{only}")   # buttons change the view; a drag keeps it
    return fig


def _eye(single, zoom, turn):
    """Camera position: the default view, turned `turn` degrees around the pallet and moved closer by `zoom`."""
    x, y, z = (1.55, -1.9, 1.05) if single else (0.75, -2.6, 1.25)
    a = math.radians(turn)
    x, y = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
    return dict(x=x / zoom, y=y / zoom, z=z / zoom)

