import os
from pathlib import Path
from typing import Any, Dict, List, Tuple

import streamlit as st
import yaml

from weijia_sim.common.paths import WEIJIA_BASE_DIR


def _as_dict(x: Any) -> dict:
    return x if isinstance(x, dict) else {}


def _as_list(x: Any) -> list:
    return x if isinstance(x, list) else []


def _dot_escape(s: Any) -> str:
    """
    Escape string for DOT attribute values inside double quotes.
    """
    s = "" if s is None else str(s)
    s = s.replace("\\", "\\\\")
    s = s.replace('"', '\\"')
    s = s.replace("\n", "\\n")
    s = s.replace("\r", "")
    return s


def _short_params(params: dict, max_k: int = 3) -> str:
    params = _as_dict(params)
    if not params:
        return ""
    items = list(params.items())[:max_k]
    s = ", ".join(f"{k}={v}" for k, v in items)
    if len(params) > max_k:
        s += ", ..."
    return s


def _pretty_kv_block(d: dict) -> str:
    """
    Render dict to multi-line 'k: v' blocks for tooltip.
    """
    d = _as_dict(d)
    if not d:
        return ""
    lines = []
    for k in sorted(d.keys(), key=lambda x: str(x)):
        lines.append(f"{k}: {d[k]}")
    return "\n".join(lines)


def _pretty_windows(windows: Any) -> str:
    """
    windows: list of {start,end}
    """
    ws = _as_list(windows)
    if not ws:
        return ""
    out = []
    for w in ws:
        w = _as_dict(w)
        if not w:
            continue
        out.append(f"[{w.get('start')}, {w.get('end')})")
    return "\n".join(out)


def yaml_to_dot_text(yaml_text: str) -> tuple[str, dict, dict]:
    """
    No EndDevice folding:
    - Graph is built purely from links (already predecessor -> successor).
    - EndDevice nodes are hidden entirely.
    - Hover tooltip on nodes and edges shows full params.
    """
    root = yaml.safe_load(yaml_text) or {}
    devices = _as_dict(root.get("devices"))
    links = _as_list(root.get("links"))

    # edges directly from raw links
    edges: List[Tuple[str, str, dict]] = []
    for lk in links:
        lk = _as_dict(lk)
        if not lk:
            continue
        fr = str(lk.get("from", lk.get("from_id", ""))).strip()
        to = str(lk.get("to", lk.get("to_id", ""))).strip()
        if not fr or not to:
            continue
        edges.append((fr, to, lk))

    # build DOT
    lines: List[str] = []
    lines.append("digraph G {")
    lines.append("  rankdir=LR;")
    lines.append('  splines=true; nodesep=0.35; ranksep=0.55;')
    lines.append('  node [fontname="Helvetica"]; edge [fontname="Helvetica"];')

    def node_style(dev_id: str) -> str:
        t = str(_as_dict(devices.get(dev_id, {})).get("type", ""))
        if t in ("outer_rack", "storage_rack"):
            return 'shape=box, style="rounded,filled", fillcolor=lightblue'
        if t in ("rotating_rack", "inner_rack"):
            return 'shape=box, style="rounded,filled", fillcolor=lightcyan'
        if t == "conveyor":
            return 'shape=box, style="rounded,filled", fillcolor=lightgray'
        if t in ("batch", "batchputgetdevice"):
            return 'shape=box, style="rounded,filled", fillcolor=khaki'
        if t == "sink":
            return 'shape=oval, style="filled", fillcolor=palegreen'
        return 'shape=box'

    # nodes: skip end_device entirely; add tooltip for device params
    for dev_id, spec in devices.items():
        spec = _as_dict(spec)
        t = str(spec.get("type", ""))
        if t in ("end_device", "enddevice"):
            continue

        params = _as_dict(spec.get("params"))
        tip_lines = [f"id: {dev_id}", f"type: {t}"]
        if params:
            tip_lines.append("")
            tip_lines.append("params:")
            tip_lines.append(_pretty_kv_block(params))

        tooltip = _dot_escape("\n".join(tip_lines))
        lines.append(f'  "{_dot_escape(dev_id)}" [{node_style(dev_id)}, tooltip="{tooltip}"];')

    # edges: short label + full tooltip
    for fr, to, lk in edges:
        lk = _as_dict(lk)
        params = _as_dict(lk.get("params"))
        bw = lk.get("break_windows")

        # label (short)
        label = _short_params(params)

        # tooltip (full)
        from_port = lk.get("from_port", lk.get("fromPort", lk.get("from_port_name", "")))
        to_port = lk.get("to_port", lk.get("toPort", lk.get("to_port_name", "")))

        # Your YAML currently uses from/to, but if you also carry ports, we show them.
        tip_lines = [f"{fr} -> {to}"]
        if from_port or to_port:
            tip_lines.append(f"ports: {from_port or ''} -> {to_port or ''}".strip())

        if params:
            tip_lines.append("")
            tip_lines.append("params:")
            tip_lines.append(_pretty_kv_block(params))

        bw_text = _pretty_windows(bw)
        if bw_text:
            tip_lines.append("")
            tip_lines.append("break_windows:")
            tip_lines.append(bw_text)

        tooltip = _dot_escape("\n".join(tip_lines))

        if label:
            lines.append(
                f'  "{_dot_escape(fr)}" -> "{_dot_escape(to)}" '
                f'[label="{_dot_escape(label)}", tooltip="{tooltip}"];'
            )
        else:
            lines.append(
                f'  "{_dot_escape(fr)}" -> "{_dot_escape(to)}" '
                f'[tooltip="{tooltip}"];'
            )

    lines.append("}")
    return "\n".join(lines), root, devices


# ---------------- Streamlit UI ----------------
st.set_page_config(page_title="Scenario YAML Graph Viewer", layout="wide")

input_dir = Path(os.path.join(WEIJIA_BASE_DIR, "input"))
yaml_files = sorted(input_dir.glob("*.yaml"))

st.sidebar.header("Scenario YAML")
if not yaml_files:
    st.sidebar.error(f"No .yaml found in {input_dir}")
    st.stop()

picked = st.sidebar.selectbox(
    "Pick a YAML",
    options=yaml_files,
    format_func=lambda p: p.name,
)

yaml_text = picked.read_text(encoding="utf-8")

dot, root, devices = yaml_to_dot_text(yaml_text)

colL, colR = st.columns([0.62, 0.38], gap="large")

with colL:
    st.subheader("Flow (Graphviz)")
    st.graphviz_chart(dot, use_container_width=True)

    with st.expander("DOT (copy/debug)"):
        st.code(dot, language="dot")

with colR:
    st.subheader("Inspector")

    # device filter: hide end_device types
    types = sorted({str(_as_dict(v).get("type", "")) for v in devices.values()})
    types = [t for t in types if t not in ("end_device", "enddevice")]

    picked_type = st.selectbox("Filter by type", options=["(all)"] + types)

    # device list: also hide end_device devices
    dev_ids_all = [
        d for d, spec in devices.items()
        if str(_as_dict(spec).get("type", "")) not in ("end_device", "enddevice")
    ]

    dev_ids = list(dev_ids_all)
    if picked_type != "(all)":
        dev_ids = [d for d in dev_ids if str(_as_dict(devices[d]).get("type", "")) == picked_type]

    if not dev_ids:
        st.info("No devices under current filter.")
    else:
        picked_dev = st.selectbox("Device", options=dev_ids)
        spec = _as_dict(devices.get(picked_dev))
        st.markdown(f"**id:** `{picked_dev}`")
        st.markdown(f"**type:** `{spec.get('type')}`")
        st.markdown("**params:**")
        st.json(_as_dict(spec.get("params")))

    st.divider()
    st.subheader("Raw YAML")
    st.code(yaml_text, language="yaml")
