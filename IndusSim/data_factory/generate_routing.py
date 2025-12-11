"""
1、产线可视化生成器 (Routing Visualization Generator) V10.0

2、功能描述:
    读取包含设备路由信息的 JSON 文件，解析其中的节点连接关系，并生成一个交互式的 HTML 文件。
    生成的 HTML 包含：
    1. 左侧控制面板：支持选择设备和线路，支持多选过滤列表，且 UI 经过美化（标签化显示）。
    2. 右侧绘图区域：集成 Mermaid.js，根据用户的选择动态渲染路由流程图。
    3. 交互逻辑：支持单选/多选/反选/删除操作，支持自动去重和 ID 安全映射。

3、使用方法:
    1. 确保 JSON_PATH 指向正确的 device_info.json 文件。
    2. 直接运行此脚本：python generate_routing.py
    3. 脚本会在当前目录下生成 'routing_flowchart_v10_ui.html'。
    4. 用浏览器打开该 HTML 文件即可使用。

4、依赖库:
    - json (标准库)
    - pathlib (标准库)
    - time (标准库)
    - typing (标准库)

Author: yao
Date: 2025-12-11 (Updated)
"""

import json
import time
from pathlib import Path
from typing import Dict, List, Tuple, Any

# ================== 配置区域 ==================

BASE_DIR = Path(__file__).resolve().parent
# 请确保这个路径是你电脑上真实存在的路径
JSON_PATH = Path(r"C:\Users\msr\Desktop\working\pulper_sim_new\IndusSim\input\device_info.json")
OUTPUT_HTML = BASE_DIR / "routing_flowchart_v10_ui.html"


# ================== 数据解析 ==================

def load_routing_presets(json_path: Path) -> Dict[str, Any]:
    """
    读取 JSON 文件并提取 'routing_presets' 字段。

    Args:
        json_path (Path): JSON 文件的路径对象。

    Returns:
        Dict[str, Any]: 包含路由预设信息的字典。
    """
    with json_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("routing_presets", {})


def build_routing_data(json_path: Path) -> Dict[str, Any]:
    """
    核心解析逻辑：将原始 JSON 数据转换为前端易于使用的结构化数据。

    主要工作：
    1. 遍历每个设备 (device_id) 和其下的每个方案 (plan)。
    2. 解析边 (edges) 列表，将 'A_to_B' 格式拆解为元组 (A, B)。
    3. 计算每个方案的起点 (roots) 和终点 (leaves)，用于前端绘图时上色。

    Args:
        json_path (Path): JSON 文件路径。

    Returns:
        Dict: 结构化后的数据字典，格式如下：
        {
            "DeviceID": {
                "PlanName": {
                    "edges": [("NodeA", "NodeB"), ...],
                    "roots": ["NodeA"],
                    "leaves": ["NodeC"]
                }
            }
        }
    """
    raw = load_routing_presets(json_path)
    result = {}

    for device_id, plans in raw.items():
        # 跳过非字典项 (如 "all": [...])
        if isinstance(plans, list) or not isinstance(plans, dict):
            continue

        device_plans = {}
        for plan_name, edge_list in plans.items():
            if not isinstance(edge_list, list):
                continue

            clean_edges = []
            srcs = set()
            dsts = set()
            nodes = set()

            for edge in edge_list:
                edge_str = str(edge)
                if "_to_" in edge_str:
                    s, d = edge_str.split("_to_", 1)
                    s, d = s.strip(), d.strip()
                    clean_edges.append((s, d))
                    srcs.add(s);
                    dsts.add(d)
                    nodes.add(s);
                    nodes.add(d)

            # 计算起点：在源集合但不在目标集合中的点
            roots = list(srcs - dsts)
            # 计算终点：在目标集合但不在源集合中的点
            leaves = list(dsts - srcs)

            # 兜底：如果是环路或单点，默认 device_id 为起点
            if not roots and str(device_id) in nodes:
                roots = [str(device_id)]

            device_plans[plan_name] = {
                "edges": clean_edges,
                "roots": roots,
                "leaves": leaves
            }

        if device_plans:
            result[str(device_id)] = device_plans

    return result


# ================== HTML 模板 (V10.0 UI美化版) ==================

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate" />
<title>路由交互 V10.0 (UI美化)</title>
<script src="https://cdn.jsdelivr.net/npm/mermaid/dist/mermaid.min.js"></script>

<style>
    /* ... (CSS 样式部分保持不变，已省略以节省篇幅，实际运行时请保留完整 CSS) ... */
    /* 此处使用了 Flex 布局实现左侧列表与右侧图表的分栏 */
    /* 使用了 ::-webkit-scrollbar 美化滚动条 */
    /* .list-item 实现了胶囊标签样式的列表项 */

    /* 全局重置 */
    * { box-sizing: border-box; }
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; background: #f8fafc; margin: 0; padding: 20px; height: 100vh; color: #334155; }

    .main-layout { display: flex; gap: 24px; height: calc(100vh - 40px); }

    /* === 左侧边栏 === */
    .sidebar { 
        flex: 0 0 360px; 
        background: white; 
        padding: 24px; 
        border-radius: 16px; 
        box-shadow: 0 10px 15px -3px rgba(0, 0, 0, 0.05), 0 4px 6px -2px rgba(0, 0, 0, 0.025);
        display: flex; 
        flex-direction: column; 
        border: 1px solid #e2e8f0;
    }

    .chart-area { 
        flex: 1; 
        background: white; 
        border-radius: 16px; 
        box-shadow: 0 10px 15px -3px rgba(0, 0, 0, 0.05), 0 4px 6px -2px rgba(0, 0, 0, 0.025);
        display: flex; 
        flex-direction: column; 
        overflow: hidden;
        position: relative;
        border: 1px solid #e2e8f0;
    }

    h3 { margin-top: 0; color: #0f172a; font-size: 1.25rem; font-weight: 700; margin-bottom: 4px; }
    .sub-title { color: #94a3b8; font-size: 0.8rem; margin-bottom: 20px; }

    /* 表单区域 */
    .form-group { margin-bottom: 16px; }
    label { display: block; margin-bottom: 6px; font-weight: 600; font-size: 0.85rem; color: #475569; }
    select { 
        width: 100%; padding: 10px 12px; border: 1px solid #cbd5e1; border-radius: 8px; 
        background: #fff; color: #1e293b; outline: none; transition: border-color 0.2s; 
    }
    select:focus { border-color: #3b82f6; ring: 2px solid #bfdbfe; }

    .btn-group { display: flex; gap: 12px; margin-top: 8px; margin-bottom: 24px; }
    button { 
        flex: 1; padding: 10px; border: none; border-radius: 8px; cursor: pointer; 
        font-weight: 600; font-size: 0.9rem; transition: all 0.2s; 
        display: flex; align-items: center; justify-content: center; gap: 6px;
    }
    .btn-add { background: #3b82f6; color: white; box-shadow: 0 4px 6px -1px rgba(59, 130, 246, 0.2); }
    .btn-add:hover { background: #2563eb; transform: translateY(-1px); }
    .btn-clear { background: #fee2e2; color: #ef4444; }
    .btn-clear:hover { background: #fecaca; }

    /* === 列表控制栏 === */
    .list-header {
        display: flex; justify-content: space-between; align-items: center;
        padding-bottom: 8px; border-bottom: 1px solid #e2e8f0; margin-bottom: 8px;
    }
    .list-title { font-size: 0.85rem; font-weight: 700; color: #334155; }
    .list-actions span { 
        font-size: 0.75rem; color: #64748b; cursor: pointer; margin-left: 8px; padding: 2px 6px; border-radius: 4px; 
    }
    .list-actions span:hover { background: #f1f5f9; color: #3b82f6; }

    /* === ★ V10 列表项核心美化 === */
    #activeList { flex: 1; overflow-y: auto; padding-right: 4px; }

    .list-item { 
        background: white; 
        border: 1px solid #e2e8f0; 
        border-radius: 8px; 
        margin-bottom: 8px; 
        padding: 10px 12px;
        display: flex; 
        align-items: center; 
        gap: 10px;
        cursor: pointer;
        transition: all 0.2s;
        position: relative;
    }

    .list-item:hover { border-color: #cbd5e1; box-shadow: 0 2px 4px rgba(0,0,0,0.02); }

    /* 选中状态 */
    .list-item.selected {
        background-color: #eff6ff; 
        border-color: #60a5fa;     
        box-shadow: 0 0 0 1px #60a5fa;
    }

    /* 勾选框 */
    .checkbox {
        width: 18px; height: 18px; border-radius: 50%; border: 2px solid #cbd5e1;
        display: flex; align-items: center; justify-content: center; flex-shrink: 0;
        transition: all 0.2s;
    }
    .list-item.selected .checkbox {
        border-color: #3b82f6; background: #3b82f6;
    }
    .checkbox::after {
        content: '✓'; color: white; font-size: 10px; font-weight: bold; display: none;
    }
    .list-item.selected .checkbox::after { display: block; }

    /* 信息区域 */
    .item-info { flex: 1; display: flex; flex-direction: column; overflow: hidden; justify-content: center; }

    /* 第一行：设备标签 */
    .info-header { display: flex; align-items: center; margin-bottom: 2px; }
    .dev-tag {
        font-size: 0.75rem; font-weight: 700; color: #0f172a;
        background: #f1f5f9; padding: 2px 8px; border-radius: 4px;
        white-space: nowrap;
    }
    .list-item.selected .dev-tag { background: #dbeafe; color: #1e40af; }

    /* 第二行：线路名称 */
    .plan-name {
        font-size: 0.8rem; color: #64748b; 
        white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
        display: flex; align-items: center; gap: 4px;
    }
    .arrow-icon { font-size: 10px; color: #94a3b8; }

    /* 删除按钮 */
    .btn-del { 
        width: 24px; height: 24px; border-radius: 4px; border: none; background: transparent;
        color: #94a3b8; font-size: 16px; cursor: pointer; display: flex; align-items: center; justify-content: center;
        transition: all 0.2s; flex-shrink: 0;
    }
    .btn-del:hover { background: #fee2e2; color: #ef4444; }

    /* 图表区 */
    #mermaidChart { flex: 1; display: flex; justify-content: center; align-items: center; overflow: auto; padding: 20px; }

    /* 状态浮层 */
    #statusInfo { 
        position: absolute; top: 16px; right: 16px; font-size: 0.75rem; 
        background: rgba(255,255,255,0.9); padding: 6px 12px; border-radius: 20px; 
        border: 1px solid #e2e8f0; color: #64748b; pointer-events: none;
        box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05); backdrop-filter: blur(4px);
    }

    /* 滚动条美化 */
    ::-webkit-scrollbar { width: 6px; height: 6px; }
    ::-webkit-scrollbar-track { background: transparent; }
    ::-webkit-scrollbar-thumb { background: #cbd5e1; border-radius: 3px; }
    ::-webkit-scrollbar-thumb:hover { background: #94a3b8; }
</style>
</head>

<body>
<div class="main-layout">
    <div class="sidebar">
        <h3>🚀 路由拼装器</h3>
        <div class="sub-title">最后更新: __TIMESTAMP__</div>

        <div class="form-group">
            <label>1. 选择设备 (Device)</label> 
            <select id="devSel"></select>
        </div>
        <div class="form-group">
            <label>2. 选择线路 (Plan)</label> 
            <select id="planSel"></select>
        </div>

        <div class="btn-group">
            <button class="btn-add" onclick="addItem()"><span>+</span> 添加组合</button>
            <button class="btn-clear" onclick="clearAll()">清空</button>
        </div>

        <div class="list-header">
            <span class="list-title">已选列表</span>
            <div class="list-actions">
                <span onclick="selectAll()">全选</span>
                <span onclick="selectNone()">全不选</span>
            </div>
        </div>

        <div id="activeList">
            <div style="text-align:center; color:#cbd5e1; padding-top:40px; font-size:0.9rem;">
                暂无数据<br><span style="font-size:0.75rem; opacity:0.7">请在上方添加线路</span>
            </div>
        </div>
    </div>

    <div class="chart-area">
        <div id="statusInfo">当前模式: 默认全显</div>
        <div id="mermaidChart"><div style="color:#cbd5e1; font-size:1.2em; font-weight:300;">请添加路线以生成图表</div></div>
    </div>
</div>

<script>
    const DATA = __ROUTING_DATA__;

    // selectedItems: 存储用户添加的所有线路（源数据）
    let selectedItems = [];
    let uidCounter = 0;

    // activeIds: 存储用户在列表中“勾选”了的线路ID（用于过滤显示）
    // 如果此集合为空，逻辑上视为显示全部
    let activeIds = new Set(); 

    // 初始化 Mermaid 库
    mermaid.initialize({ startOnLoad: false, theme: 'base', flowchart: { curve: 'basis' }, securityLevel: 'loose' });

    const devSel = document.getElementById('devSel');
    const planSel = document.getElementById('planSel');
    const listDiv = document.getElementById('activeList');
    const chartDiv = document.getElementById('mermaidChart');
    const statusInfo = document.getElementById('statusInfo');

    function init() {
        // 填充设备下拉框
        const devs = Object.keys(DATA).sort();
        devs.forEach(d => devSel.add(new Option(d, d)));
        updatePlans();
    }

    // 联动更新 Plan 列表
    devSel.onchange = updatePlans;
    function updatePlans() {
        planSel.innerHTML = '';
        const d = devSel.value;
        if(DATA[d]) Object.keys(DATA[d]).forEach(p => planSel.add(new Option(p, p)));
    }

    // 添加新的路由组合
    function addItem() {
        const d = devSel.value;
        const p = planSel.value;
        if(!d || !p) return;

        // 防重复检查
        if(selectedItems.some(x => x.dev === d && x.plan === p)) return alert("该组合已存在列表，请勿重复添加");

        selectedItems.push({ id: uidCounter++, dev: d, plan: p });
        render();
    }

    // 移除单个路由
    function removeItem(id, event) {
        if(event) event.stopPropagation(); // 防止触发点击选中事件
        selectedItems = selectedItems.filter(x => x.id !== id);
        if(activeIds.has(id)) activeIds.delete(id);
        render();
    }

    // 清空所有
    function clearAll() { 
        selectedItems = []; 
        activeIds.clear();
        render(); 
    }

    // 全选与反选
    function selectAll() {
        selectedItems.forEach(item => activeIds.add(item.id));
        render();
    }
    function selectNone() {
        activeIds.clear();
        render();
    }

    // 切换单个项的选中状态
    function toggleSelect(id) {
        if(activeIds.has(id)) activeIds.delete(id);
        else activeIds.add(id);
        render();
    }

    // === ID 映射工具 (用于解决 Mermaid 不支持特殊字符 ID 的问题) ===
    let nodeMap = new Map();
    let nodeIndex = 0;
    function getSafeId(rawName) {
        if (!nodeMap.has(rawName)) nodeMap.set(rawName, `n${nodeIndex++}`);
        return nodeMap.get(rawName);
    }
    // 标签清洗：将双引号替换为单引号
    function cleanLabel(rawName) { return rawName.replace(/"/g, "'"); }

    // === 核心渲染函数 ===
    async function render() {
        // 1. 更新 HTML 列表
        updateListUI();

        if (selectedItems.length === 0) {
            chartDiv.innerHTML = '<div style="color:#cbd5e1; font-size:1.2em; font-weight:300;">请添加路线以生成图表</div>';
            statusInfo.style.display = 'none';
            return;
        }
        statusInfo.style.display = 'block';

        // 2. 决定要显示哪些数据
        let itemsToRender = [];
        if (activeIds.size === 0) {
            itemsToRender = selectedItems;
            statusInfo.innerHTML = "模式: <span style='color:#64748b'>默认全显</span>";
        } else {
            itemsToRender = selectedItems.filter(x => activeIds.has(x.id));
            statusInfo.innerHTML = `模式: <span style='color:#3b82f6; font-weight:bold'>多选过滤 (${itemsToRender.length}条)</span>`;
        }

        if (activeIds.size > 0 && itemsToRender.length === 0) {
             chartDiv.innerHTML = '<div style="color:#cbd5e1">无匹配数据</div>';
             return;
        }

        // 3. 构建 Mermaid 语法字符串
        nodeMap = new Map();
        nodeIndex = 0;

        let g = 'graph LR\\n';
        // 定义样式类
        g += 'classDef nodeStart fill:#22c55e,color:#fff,stroke:none;\\n';
        g += 'classDef nodeEnd fill:#3b82f6,color:#fff,stroke:none;\\n';
        g += 'classDef nodeNorm fill:#475569,color:#fff,stroke:none;\\n';
        g += 'linkStyle default stroke:#cbd5e1,stroke-width:2px;\\n';

        let edgeSet = new Set();
        let rootSet = new Set();
        let leafSet = new Set();
        let allNodes = new Set();

        itemsToRender.forEach(item => {
            const info = DATA[item.dev][item.plan];
            info.edges.forEach(edgeTuple => {
                const src = edgeTuple[0];
                const dst = edgeTuple[1];
                const sId = getSafeId(src);
                const dId = getSafeId(dst);

                // 拼接连接语法: A["Label"] --> B["Label"]
                edgeSet.add(`${sId}["${cleanLabel(src)}"] --> ${dId}["${cleanLabel(dst)}"]`);
                allNodes.add(src);
                allNodes.add(dst);
            });
            info.roots.forEach(r => rootSet.add(r));
            info.leaves.forEach(l => leafSet.add(l));
        });

        edgeSet.forEach(e => g += e + '\\n');

        // 应用节点样式
        allNodes.forEach(raw => {
            const nid = getSafeId(raw);
            if (rootSet.has(raw)) g += `class ${nid} nodeStart\\n`;
            else if (leafSet.has(raw)) g += `class ${nid} nodeEnd\\n`;
            else g += `class ${nid} nodeNorm\\n`;
        });

        // 4. 调用 Mermaid API 进行渲染
        chartDiv.removeAttribute('data-processed');
        chartDiv.innerHTML = g;

        try {
            await mermaid.run({ nodes: [chartDiv] });
        } catch(e) {
            console.error(e);
            chartDiv.innerHTML = '<div style="color:red">渲染错误</div>';
        }
    }

    // === 更新左侧列表 UI ===
    function updateListUI() {
        listDiv.innerHTML = '';
        if(selectedItems.length === 0) {
            listDiv.innerHTML = '<div style="text-align:center; color:#cbd5e1; padding-top:40px; font-size:0.9rem;">暂无数据<br><span style="font-size:0.75rem; opacity:0.7">请在上方添加线路</span></div>';
            return; 
        }

        selectedItems.forEach(item => {
            const div = document.createElement('div');
            const isSelected = activeIds.has(item.id);

            div.className = `list-item ${isSelected ? 'selected' : ''}`;
            div.onclick = () => toggleSelect(item.id);
            div.title = "点击切换过滤状态";

            // 使用 Flex 布局构造内部结构
            div.innerHTML = `
                <div class="checkbox"></div>

                <div class="item-info">
                    <div class="info-header">
                        <span class="dev-tag">${item.dev}</span>
                    </div>
                    <div class="plan-name">
                        <span class="arrow-icon">↳</span>
                        ${item.plan}
                    </div>
                </div>

                <button class="btn-del" onclick="removeItem(${item.id}, event)" title="删除">×</button>
            `;
            listDiv.appendChild(div);
        });
    }

    init();
</script>
</body>
</html>
"""


# ================== 主程序入口 ==================

def main():
    """
    主执行函数：检查文件是否存在，解析数据，生成 HTML。
    """
    if not JSON_PATH.exists():
        print(f"❌ 错误：找不到文件 {JSON_PATH}")
        return

    print("正在生成 V10.0 UI美化版...")
    routing_data = build_routing_data(JSON_PATH)

    # 注入当前时间戳和数据到 HTML 模板
    ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    html_content = HTML_TEMPLATE.replace("__ROUTING_DATA__", json.dumps(routing_data, ensure_ascii=False))
    html_content = html_content.replace("__TIMESTAMP__", ts)

    OUTPUT_HTML.write_text(html_content, encoding="utf-8")

    print(f"✔ 文件已生成: {OUTPUT_HTML.resolve()}")


if __name__ == "__main__":
    main()