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


def _short_params(params: dict, max_k: int = 3) -> str:
    params = _as_dict(params)
    if not params:
        return ""
    items = list(params.items())[:max_k]
    s = ", ".join(f"{k}={v}" for k, v in items)
    if len(params) > max_k:
        s += ", ..."
    return s


def fold_end_devices(
    links: List[dict],
    devices: dict,
) -> Tuple[List[Tuple[str, str, dict]], Dict[str, Dict[str, List[dict]]]]:
    end_ids = {k for k, v in devices.items() if _as_dict(v).get("type") in ("end_device", "enddevice")}
    preds: Dict[str, List[dict]] = {eid: [] for eid in end_ids}
    succs: Dict[str, List[dict]] = {eid: [] for eid in end_ids}

    normal_edges: List[Tuple[str, str, dict]] = []

    for lk in links:
        lk = _as_dict(lk)
        if not lk:
            continue
        fr = str(lk.get("from", lk.get("from_id", ""))).strip()
        to = str(lk.get("to", lk.get("to_id", ""))).strip()
        if not fr or not to:
            continue

        if to in end_ids:
            preds[to].append({"from": fr, "link": lk})
            continue
        if fr in end_ids:
            succs[fr].append({"to": to, "link": lk})
            continue

        normal_edges.append((fr, to, lk))

    folded_edges: List[Tuple[str, str, dict]] = list(normal_edges)
    seen = set()

    for eid in end_ids:
        for p in preds[eid]:
            for s in succs[eid]:
                fr = p["from"]
                to = s["to"]

                newlk = {}
                if "params" in _as_dict(s["link"]):
                    newlk["params"] = _as_dict(s["link"].get("params"))
                if "break_windows" in _as_dict(s["link"]):
                    newlk["break_windows"] = _as_list(s["link"].get("break_windows"))

                key = (fr, to, str(newlk.get("params", {})), str(newlk.get("break_windows", [])))
                if key in seen:
                    continue
                seen.add(key)
                folded_edges.append((fr, to, newlk))

    meta = {eid: {"preds": preds[eid], "succs": succs[eid]} for eid in end_ids}
    return folded_edges, meta


def yaml_to_dot_text(yaml_text: str) -> tuple[str, dict, dict, dict]:
    root = yaml.safe_load(yaml_text) or {}
    devices = _as_dict(root.get("devices"))
    links = _as_list(root.get("links"))
    edges, meta = fold_end_devices(links, devices)

    # build DOT
    lines: List[str] = []
    lines.append("digraph G {")
    lines.append("  rankdir=LR;")
    lines.append('  splines=true; nodesep=0.35; ranksep=0.55;')
    lines.append('  node [fontname="Helvetica"]; edge [fontname="Helvetica"];')

    # node style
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
        if t in ("end_device", "enddevice"):
            # end_device 折叠后不会在 edges 里出现，但节点仍可显示（可选）
            return 'shape=diamond, style="filled", fillcolor=mistyrose'
        return 'shape=box'

    for dev_id in devices.keys():
        lines.append(f'  "{dev_id}" [{node_style(dev_id)}];')

    for fr, to, lk in edges:
        lp = _short_params(_as_dict(lk.get("params")))
        if lp:
            lines.append(f'  "{fr}" -> "{to}" [label="{lp}"];')
        else:
            lines.append(f'  "{fr}" -> "{to}";')

    lines.append("}")
    return "\n".join(lines), root, devices, meta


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

dot, root, devices, meta = yaml_to_dot_text(yaml_text)

colL, colR = st.columns([0.62, 0.38], gap="large")

with colL:
    st.subheader("Flow (Graphviz)")
    st.graphviz_chart(dot, use_container_width=True)

    with st.expander("DOT (copy/debug)"):
        st.code(dot, language="dot")

with colR:
    st.subheader("Inspector")

    # device filter
    types = sorted({str(_as_dict(v).get("type", "")) for v in devices.values()})
    picked_type = st.selectbox("Filter by type", options=["(all)"] + types)

    dev_ids = list(devices.keys())
    if picked_type != "(all)":
        dev_ids = [d for d in dev_ids if str(_as_dict(devices[d]).get("type", "")) == picked_type]

    picked_dev = st.selectbox("Device", options=dev_ids)

    spec = _as_dict(devices.get(picked_dev))
    st.markdown(f"**id:** `{picked_dev}`")
    st.markdown(f"**type:** `{spec.get('type')}`")
    st.markdown("**params:**")
    st.json(_as_dict(spec.get("params")))

    if str(spec.get("type")) in ("end_device", "enddevice"):
        st.markdown("**EndDevice folding info:**")
        st.json(meta.get(picked_dev, {}))

    st.divider()
    st.subheader("Raw YAML")
    st.code(yaml_text, language="yaml")
