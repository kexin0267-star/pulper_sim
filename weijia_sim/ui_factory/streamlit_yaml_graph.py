import os
from pathlib import Path
from typing import Any, List, Tuple
import streamlit as st
import yaml
from weijia_sim.common.paths import WEIJIA_BASE_DIR


# ===================== constants =====================
DEVICE_TYPES = [
    "outer_rack",
    "inner_rack",
    "rotating_rack",
    "storage_rack",
    "conveyor",
    "folder_machine",
    "batchputgetdevice",
]

DEVICE_PARAM_TEMPLATES = {
    "outer_rack": {
        "total_slots": 10,
        "init_upper": 4,
        "upper_cap": 8,
        "upper_min": 1,
    },
    "inner_rack": {
        "total_slots": 19,
        "rotate_interval": 1.0,
        "roll_length_slots": 5,
    },
    "rotating_rack": {
        "total_slots": 6,
        "rotate_interval": 1.0,
    },
    "storage_rack": {
        "total_slots": 10,
        "init_upper": 3,
        "upper_cap": 8,
        "upper_min": 1,
        "batch_size": 3,
    },
    "conveyor": {
        "n_slots": 10,
        "interval": 1.0,
        "init_filled_slots": [],
    },
    "folder_machine": {
        "process_time": 2.0,
        "buffer_size": 3,
    },
    "batchputgetdevice": {
        "capacity": 3,
    },
}

FROM_PORT = "drop"
TO_PORT = "upstream"
HIDE_TYPES = {"end_device", "enddevice"}


# ===================== utils =====================
def _as_dict(x: Any) -> dict:
    return x if isinstance(x, dict) else {}


def _as_list(x: Any) -> list:
    return x if isinstance(x, list) else []


def _safe_yaml_filename(name: str) -> str:
    name = (name or "").strip().replace(" ", "_")
    for ch in ["/", "\\", ":", "*", "?", '"', "<", ">", "|"]:
        name = name.replace(ch, "_")
    if not name.endswith(".yaml"):
        name += ".yaml"
    return name


def _dot_escape(s: Any) -> str:
    s = "" if s is None else str(s)
    return (
        s.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "")
    )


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
    d = _as_dict(d)
    if not d:
        return ""
    return "\n".join(f"{k}: {d[k]}" for k in sorted(d.keys(), key=lambda x: str(x)))


def _parse_dict_or_error(text: str, *, title: str) -> dict | None:
    """
    Parse YAML/JSON into dict. If invalid, show Streamlit error and return None.
    """
    try:
        obj = yaml.safe_load(text) if (text or "").strip() else {}
        if obj is None:
            obj = {}
        if not isinstance(obj, dict):
            raise TypeError(f"must be a dict, got {type(obj)}")
        return obj
    except Exception as e:
        st.error(
            f"{title} 必须是 YAML/JSON 的 dict。\n\n"
            "✅ YAML 示例：\n"
            "a: 1\nb: 2\n\n"
            "✅ JSON 示例：\n"
            '{ "a": 1, "b": 2 }\n\n'
            f"Error: {e}"
        )
        return None


# ===================== graphviz =====================
def yaml_to_dot_text(yaml_text: str) -> tuple[str, dict, dict]:
    """
    - Graph purely from links
    - Hide end_device nodes
    - Node tooltip shows device params
    - Edge tooltip shows link params
    """
    root = yaml.safe_load(yaml_text) or {}
    devices = _as_dict(root.get("devices"))
    links = _as_list(root.get("links"))

    edges: List[Tuple[str, str, dict]] = []
    for lk in links:
        lk = _as_dict(lk)
        fr = str(lk.get("from", lk.get("from_id", ""))).strip()
        to = str(lk.get("to", lk.get("to_id", ""))).strip()
        if fr and to:
            edges.append((fr, to, lk))

    lines: List[str] = []
    lines += [
        "digraph G {",
        "  rankdir=LR;",
        '  splines=true; nodesep=0.35; ranksep=0.55;',
        '  node [fontname="Helvetica"]; edge [fontname="Helvetica"];',
    ]

    def node_style(dev_id: str) -> str:
        t = str(_as_dict(devices.get(dev_id)).get("type", ""))
        if t in ("outer_rack", "storage_rack"):
            return 'shape=box, style="rounded,filled", fillcolor=lightblue'
        if t in ("inner_rack", "rotating_rack"):
            return 'shape=box, style="rounded,filled", fillcolor=lightcyan'
        if t == "conveyor":
            return 'shape=box, style="rounded,filled", fillcolor=lightgray'
        if t == "batchputgetdevice":
            return 'shape=box, style="rounded,filled", fillcolor=khaki'
        if t == "sink":
            return 'shape=oval, style="filled", fillcolor=palegreen'
        return 'shape=box'

    # nodes
    for dev_id, spec in devices.items():
        spec = _as_dict(spec)
        t = str(spec.get("type", ""))
        if t in HIDE_TYPES:
            continue

        tip = [f"id: {dev_id}", f"type: {t}"]
        params = _as_dict(spec.get("params"))
        if params:
            tip += ["", "params:", _pretty_kv_block(params)]

        lines.append(
            f'  "{_dot_escape(dev_id)}" '
            f'[{node_style(dev_id)}, tooltip="{_dot_escape("\\n".join(tip))}"];'
        )

    # edges
    for fr, to, lk in edges:
        lk = _as_dict(lk)
        params = _as_dict(lk.get("params"))
        label = _short_params(params)

        tip = [f"{fr} -> {to}", f"ports: {FROM_PORT} -> {TO_PORT}"]
        if params:
            tip += ["", "params:", _pretty_kv_block(params)]

        attr = f'tooltip="{_dot_escape("\\n".join(tip))}"'
        if label:
            attr = f'label="{_dot_escape(label)}", ' + attr

        lines.append(f'  "{_dot_escape(fr)}" -> "{_dot_escape(to)}" [{attr}];')

    lines.append("}")
    return "\n".join(lines), root, devices


# ===================== builder =====================
def _ensure_builder_state():
    st.session_state.setdefault("builder_devices", {})  # id -> {type, params}
    st.session_state.setdefault("builder_links", [])    # list[dict]
    st.session_state.setdefault("builder_params_text", "{}")
    st.session_state.setdefault("builder_last_type", None)

    # ✅ 关键：让 text_area 的 key 也有初始值，且我们后面会直接更新它来刷新显示
    st.session_state.setdefault("builder_params_editor", "{}")


def _builder_yaml_obj() -> dict:
    return {"devices": st.session_state.builder_devices, "links": st.session_state.builder_links}


# ===================== UI =====================
st.set_page_config(page_title="Scenario YAML Graph Builder", layout="wide")

input_dir = Path(WEIJIA_BASE_DIR) / "input"
input_dir.mkdir(exist_ok=True)
yaml_files = sorted(input_dir.glob("*.yaml"))

tab_view, tab_build = st.tabs(["Viewer", "Builder"])


# ---------- Viewer ----------
with tab_view:
    st.sidebar.header("Scenario YAML (Viewer)")
    if not yaml_files:
        st.info(f"No YAML found in {input_dir}. Go to Builder to create one.")
    else:
        picked = st.sidebar.selectbox(
            "Pick YAML",
            options=yaml_files,
            format_func=lambda p: p.name,
            key="viewer_pick_yaml",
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

            all_types = sorted({str(_as_dict(v).get("type", "")) for v in devices.values()})
            all_types = [t for t in all_types if t and t not in HIDE_TYPES]
            picked_type = st.selectbox(
                "Filter by type",
                options=["(all)"] + all_types,
                key="viewer_filter_type",
            )

            dev_ids = [
                dev_id for dev_id, spec in devices.items()
                if str(_as_dict(spec).get("type", "")) not in HIDE_TYPES
            ]
            dev_ids = sorted(dev_ids)

            if picked_type != "(all)":
                dev_ids = [
                    dev_id for dev_id in dev_ids
                    if str(_as_dict(devices.get(dev_id)).get("type", "")) == picked_type
                ]

            if not dev_ids:
                st.info("No devices under current filter.")
            else:
                picked_dev = st.selectbox(
                    "Device",
                    options=dev_ids,
                    key="viewer_pick_device",
                )
                spec = _as_dict(devices.get(picked_dev))
                st.markdown(f"**id:** `{picked_dev}`")
                st.markdown(f"**type:** `{spec.get('type')}`")
                st.markdown("**params:**")
                st.json(_as_dict(spec.get("params")))

            st.divider()
            st.subheader("Raw YAML")
            st.code(yaml_text, language="yaml")


# ---------- Builder ----------
with tab_build:
    _ensure_builder_state()

    st.sidebar.header("Builder Actions")
    if st.sidebar.button("Reset builder (clear devices/links)", type="secondary"):
        st.session_state.builder_devices = {}
        st.session_state.builder_links = []
        st.session_state.builder_params_text = "{}"
        st.session_state.builder_params_editor = "{}"  # ✅ 重置 editor 的显示值
        st.session_state.builder_last_type = None
        st.rerun()

    colA, colB = st.columns([0.50, 0.50], gap="large")

    # ---- Devices ----
    with colA:
        st.subheader("1) Devices")

        # ✅ dev_type 放 form 外
        dev_type = st.selectbox("Device type", DEVICE_TYPES, key="builder_dev_type")

        # ✅ 切换设备类型时：直接更新 builder_params_editor（text_area 的 key），才能立刻显示模板
        if st.session_state.builder_last_type != dev_type:
            template = DEVICE_PARAM_TEMPLATES.get(dev_type, {})
            new_text = yaml.safe_dump(
                template,
                sort_keys=False,
                allow_unicode=True,
            )
            st.session_state.builder_params_text = new_text
            st.session_state.builder_params_editor = new_text  # ✅ 关键
            st.session_state.builder_last_type = dev_type

        # ✅ 不要依赖 value= 去刷新；让 widget 自己用 key 绑定 session_state
        params_text = st.text_area(
            "params (YAML/JSON dict only)",
            height=150,
            help=(
                "YAML 示例（推荐）：\n"
                "total_slots: 10\ninit_upper: 4\nupper_cap: 8\nupper_min: 1\n\n"
                "JSON 示例：\n"
                '{ "total_slots": 10, "init_upper": 4 }'
            ),
            key="builder_params_editor",
        )

        # 只把 dev_id + submit 放进 form
        with st.form("add_device_form", clear_on_submit=False):
            dev_id = st.text_input("Device id", placeholder="e.g. out1 / inner_1 / conv_1")
            submitted = st.form_submit_button("Add / Update device", type="primary")

        if submitted:
            dev_id2 = (dev_id or "").strip()
            if not dev_id2:
                st.error("Device id cannot be empty.")
            else:
                params_obj = _parse_dict_or_error(params_text, title="Device params")
                if params_obj is not None:
                    st.session_state.builder_devices[dev_id2] = {
                        "type": dev_type,
                        "params": params_obj,
                    }
                    st.success(f"Saved device: {dev_id2}")

        st.divider()
        st.markdown("### Current devices")
        if not st.session_state.builder_devices:
            st.info("No devices yet.")
        else:
            st.json(st.session_state.builder_devices)

            del_id = st.selectbox(
                "Delete a device",
                options=["(none)"] + sorted(st.session_state.builder_devices.keys()),
                key="builder_del_dev",
            )
            if del_id != "(none)":
                if st.button(f"Delete device '{del_id}'", type="secondary"):
                    st.session_state.builder_devices.pop(del_id, None)
                    st.session_state.builder_links = [
                        lk for lk in st.session_state.builder_links
                        if lk.get("from") != del_id and lk.get("to") != del_id
                    ]
                    st.rerun()

    # ---- Links ----
    with colB:
        st.subheader("2) Links")

        dev_ids = sorted(st.session_state.builder_devices.keys())
        if len(dev_ids) < 2:
            st.info("Create at least two devices first.")
        else:
            from_id = st.selectbox("From (upstream)", dev_ids, key="builder_from")
            to_id = st.selectbox("To (downstream)", dev_ids, key="builder_to")

            st.markdown("**Ports (fixed protocol)**")
            st.code(f"from_port: {FROM_PORT}\nto_port: {TO_PORT}", language="yaml")

            link_params_text = st.text_area(
                "link params (optional YAML/JSON dict)",
                value="{}",
                height=150,
                help="例如：pickup_position: 4 或 conv_start_slot: 0",
                key="builder_link_params",
            )

            if st.button("Add link", type="primary"):
                if from_id == to_id:
                    st.error("from and to must differ.")
                else:
                    lp = _parse_dict_or_error(link_params_text, title="Link params")
                    if lp is not None:
                        st.session_state.builder_links.append(
                            {
                                "from": from_id,
                                "to": to_id,
                                "from_port": FROM_PORT,
                                "to_port": TO_PORT,
                                "params": lp,
                            }
                        )
                        st.success(f"Added link: {from_id}.{FROM_PORT} -> {to_id}.{TO_PORT}")

        st.divider()
        st.markdown("### Current links")
        if not st.session_state.builder_links:
            st.info("No links yet.")
        else:
            st.json(st.session_state.builder_links)

            idx = st.number_input(
                "Delete link index",
                min_value=0,
                max_value=max(0, len(st.session_state.builder_links) - 1),
                value=0,
                step=1,
                key="builder_del_link_idx",
            )
            if st.button("Delete selected link", type="secondary"):
                i = int(idx)
                if 0 <= i < len(st.session_state.builder_links):
                    st.session_state.builder_links.pop(i)
                    st.rerun()

    st.divider()

    # ---- Preview / Save ----
    st.subheader("3) Preview & Save")
    obj = _builder_yaml_obj()
    yaml_out = yaml.safe_dump(obj, sort_keys=False, allow_unicode=True)

    colP, colG = st.columns([0.45, 0.55], gap="large")
    with colP:
        st.markdown("### YAML Preview")
        st.code(yaml_out, language="yaml")

        fname = _safe_yaml_filename(st.text_input("Save as", "scenario_new.yaml", key="builder_fname"))
        if st.button("Save to input/", type="primary"):
            path = input_dir / fname
            if path.exists():
                st.warning(f"File exists: {path.name} (will overwrite)")
            path.write_text(yaml_out, encoding="utf-8")
            st.success(f"Saved: {path}")
            st.info("Go to Viewer tab and pick the new file.")

    with colG:
        st.markdown("### Graph Preview (hover nodes/edges)")
        dot, _, _ = yaml_to_dot_text(yaml_out)
        st.graphviz_chart(dot, use_container_width=True)
