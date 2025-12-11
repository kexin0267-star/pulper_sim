import json
from collections import defaultdict
from dataclasses import dataclass
from typing import List, Dict, Optional, Tuple
from datetime import datetime, timedelta
from pathlib import Path

# ================== 配置区域 ==================

# 脚本所在的目录：.../IndusSim/data_factory
BASE_DIR = Path(__file__).resolve().parent

# JSON 和 HTML 都放在同一目录
JSON_PATH = BASE_DIR / "merged_events.json"
OUTPUT_HTML = BASE_DIR / "device_gantt_interactive.html"

# 1 步代表多少秒（你现在是 10 秒）
STEP_SECONDS = 10

# 仿真起始时间，对应 time = 0 的真实时间
BASE_DATETIME = "2025-10-10 00:00:00"  # 字符串格式：YYYY-MM-DD HH:MM:SS


# ================== 数据结构与解析逻辑 ==================

@dataclass
class RunInterval:
    device_id: str
    start_time: int  # step index
    end_time: int    # step index
    duration: int    # steps


def load_events(path: Path):
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def split_events_by_device(raw_events):
    """
    将原始事件按设备拆分：
    返回: { deviceID: [ {time, event_type, status}, ... ] }
    """
    device_events = defaultdict(list)
    for entry in raw_events:
        t = entry.get("time")
        for ev in entry.get("events", []):
            dev = ev.get("deviceID")
            etype = ev.get("event_type")
            status = ev.get("params", {}).get("status", None)
            if etype in ("start", "end") and status is not None:
                device_events[dev].append({
                    "time": t,
                    "event_type": etype,
                    "status": bool(status),
                })
    # 按时间排序
    for dev in device_events:
        device_events[dev].sort(key=lambda x: x["time"])
    return device_events


def build_run_intervals_for_device(
    device_id: str,
    events,
    final_time: Optional[int] = None
) -> List[RunInterval]:
    """
    根据单个设备的事件序列，生成运行区间列表：
    - start(True) 开机
    - end(False)  停机
    - 没有匹配的 end：如果有 final_time，则截断到 final_time
    """
    runs: List[RunInterval] = []
    current_start: Optional[int] = None

    for ev in events:
        t = ev["time"]
        etype = ev["event_type"]
        status = ev["status"]

        if etype == "start" and status:
            # 如果上一次 start 没有 end，就先按当前时间截断
            if current_start is not None and t > current_start:
                runs.append(RunInterval(device_id, current_start, t, t - current_start))
            current_start = t

        elif etype == "end" and not status:
            if current_start is not None and t >= current_start:
                runs.append(RunInterval(device_id, current_start, t, t - current_start))
                current_start = None
            else:
                # end 没有匹配的 start，忽略
                pass

    # 最后还在运行的，用 final_time 截断
    if current_start is not None and final_time is not None and final_time > current_start:
        runs.append(RunInterval(device_id, current_start, final_time, final_time - current_start))

    # 只保留 duration > 0 的区间
    return [r for r in runs if r.duration > 0]


def sec_to_hms(sec: int) -> str:
    """秒数转 HH:MM:SS 字符串"""
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


def build_device_runs(json_path: Path) -> Tuple[Dict[str, List[Dict]], datetime]:
    """
    读取 JSON，构建设备 -> 运行记录 列表
    每条运行记录包含 step + 真实时间信息，供前端 JS 使用。
    额外增加字段：
      - downtime_sec_before: 上一次停机到本次开机间隔（秒，第一条为 None）
    """
    raw_events = load_events(json_path)
    if not raw_events:
        raise ValueError("事件列表为空，请检查 JSON 文件。")

    final_time = max(entry["time"] for entry in raw_events)
    device_events = split_events_by_device(raw_events)

    base_dt = datetime.strptime(BASE_DATETIME, "%Y-%m-%d %H:%M:%S")

    device_runs: Dict[str, List[Dict]] = {}

    for dev, events in device_events.items():
        runs = build_run_intervals_for_device(dev, events, final_time=final_time)
        if not runs:
            continue

        run_list = []
        prev_end_sec: Optional[int] = None

        for r in runs:
            start_sec = r.start_time * STEP_SECONDS
            end_sec = r.end_time * STEP_SECONDS
            dur_sec = r.duration * STEP_SECONDS
            start_dt = base_dt + timedelta(seconds=start_sec)
            end_dt = base_dt + timedelta(seconds=end_sec)

            # 上次停机后到本次开机的间隔（秒）
            if prev_end_sec is None:
                downtime_sec_before: Optional[int] = None
            else:
                dt_down = start_sec - prev_end_sec
                downtime_sec_before = dt_down if dt_down >= 0 else 0

            prev_end_sec = end_sec

            run_list.append({
                "device_id": dev,
                "start_step": r.start_time,
                "end_step": r.end_time,
                "start_sec": start_sec,
                "end_sec": end_sec,
                "duration_sec": dur_sec,
                "downtime_sec_before": downtime_sec_before,
                "start_iso": start_dt.isoformat(sep=" "),
                "end_iso": end_dt.isoformat(sep=" "),
                "start_label": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "end_label": end_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "duration_label": sec_to_hms(dur_sec),
            })
        device_runs[dev] = run_list

    return device_runs, base_dt


# ================== HTML 模板 ==================

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <title>设备运行甘特图交互分析</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
           margin: 0; padding: 0; background: #f3f4f6; color: #111827; }
    header { padding: 16px 24px; background: #111827; color: #f9fafb; }
    header h1 { margin: 0; font-size: 20px; }
    header p { margin: 4px 0 0; font-size: 12px; color: #9ca3af; }

    .container {
      max-width: 1280px;
      margin: 0 auto;
      padding: 16px 20px 24px;
      box-sizing: border-box;

      display: flex;
      flex-direction: column;  /* 上下排布 */
      gap: 16px;
    }

    .card {
      background: #ffffff;
      border-radius: 10px;
      box-shadow: 0 8px 20px rgba(0,0,0,0.06);
      padding: 14px 16px;
      box-sizing: border-box;
    }

    .card h2 { margin: 0 0 8px; font-size: 16px; }
    .card small { color: #6b7280; }

    .device-list-container { max-height: 540px; overflow-y: auto; padding-right: 4px; }

    .legend { font-size: 11px; color: #6b7280; margin-bottom: 8px; display: flex; justify-content: space-between; align-items: center; }
    .legend span { display: inline-flex; align-items: center; gap: 4px; }
    .legend-box { width: 14px; height: 8px; border-radius: 3px; background: linear-gradient(90deg, #60a5fa, #3b82f6); }

    .time-axis-labels { display: flex; justify-content: space-between; font-size: 10px; color: #9ca3af; margin: 2px 4px 6px 120px; }

    .device-row { display: flex; align-items: center; margin: 3px 0; padding: 2px 4px; border-radius: 6px; cursor: pointer; transition: background 0.15s ease; }
    .device-row:hover { background: #f3f4ff; }
    .device-row.active { background: #e0ecff; }

    .device-label { width: 110px; flex-shrink: 0; font-size: 11px; font-weight: 600; color: #374151; }

    .device-bar { flex: 1; position: relative; height: 20px; background: #f9fafb;
                  border-radius: 999px; overflow: hidden; border: 1px solid #e5e7eb; }

    .run-segment { position: absolute; top: 2px; bottom: 2px;
                   border-radius: 999px;
                   background: linear-gradient(90deg, #60a5fa, #3b82f6);
                   box-shadow: 0 1px 3px rgba(37,99,235,0.4); }

    .run-segment::after {
      content: attr(data-index);
      position: absolute;
      left: 50%;
      top: 50%;
      transform: translate(-50%, -50%);
      font-size: 9px;
      color: #eff6ff;
      font-weight: 600;
      pointer-events: none;
    }

    .details-header { display: flex; justify-content: space-between; align-items: baseline; gap: 4px; }
    .details-header h2 { margin-bottom: 2px; }

    .device-name-tag { display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px;
                       border-radius: 999px; background: #eff6ff; color: #1d4ed8;
                       font-size: 11px; font-weight: 600; }

    .summary-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px 10px; margin-top: 10px; }

    .summary-item { font-size: 11px; color: #4b5563; }
    .summary-item span { display: block; font-size: 11px; color: #9ca3af; }

    .filter-panel { margin-top: 10px; padding: 8px 10px; border-radius: 8px; background: #f9fafb; border: 1px solid #e5e7eb; }
    .filter-panel label { font-size: 11px; color: #4b5563; }
    .filter-row { display: flex; align-items: center; gap: 8px; margin-top: 6px; }
    .filter-row input { padding: 3px 4px; font-size: 11px; border-radius: 6px;
                        border: 1px solid #d1d5db; outline: none; }
    .filter-row input:focus { border-color: #3b82f6; box-shadow: 0 0 0 1px rgba(59,130,246,0.3); }

    .device-filter-input { width: 180px; }

    .runs-table { margin-top: 10px; max-height: 260px; overflow-y: auto; border-radius: 8px; border: 1px solid #e5e7eb; background: #ffffff; }
    table { width: 100%; border-collapse: collapse; font-size: 11px; }
    thead { position: sticky; top: 0; background: #f3f4f6; z-index: 1; }
    th, td { padding: 4px 6px; text-align: left; border-bottom: 1px solid #f3f4f6; }
    th { font-weight: 600; color: #4b5563; }
    tbody tr:nth-child(even) { background: #fafafa; }
    tbody tr:hover { background: #eff6ff; }

    .pill { display: inline-flex; align-items: center; padding: 1px 6px; border-radius: 999px;
            font-size: 10px; }
    .pill-blue { background: #eff6ff; color: #1d4ed8; }
    .pill-amber { background: #fffbeb; color: #b45309; }

    .muted { color: #9ca3af; font-size: 11px; margin-top: 4px; }

    /* 柱状图 / 直方图区域样式 */
    .chart-card { margin-top: 12px; padding-top: 8px; border-top: 1px solid #e5e7eb; }
    .chart-title {
      display:flex;
      justify-content:space-between;
      align-items:center;
      font-size:11px;
      color:#4b5563;
      margin-bottom:4px;
    }
    .chart-subtitle { font-size:10px; color:#9ca3af; }
    .chart-bars {
      display:flex;
      align-items:flex-end;
      gap:4px;
      height:120px;
      padding:4px 2px 0;
      box-sizing:border-box;
    }
    .chart-bar {
      flex:1;
      min-width:4px;
      background:linear-gradient(180deg,#60a5fa,#3b82f6);
      border-radius:4px 4px 0 0;
      position:relative;
    }
    .chart-bar.downtime { background:linear-gradient(180deg,#f97316,#ea580c); }
    .chart-bar.hist { background:linear-gradient(180deg,#22c55e,#16a34a); }
    .chart-bar.hist-downtime { background:linear-gradient(180deg,#eab308,#ca8a04); }
    .chart-bar-index {
      position:absolute;
      top:-12px;
      left:50%;
      transform:translateX(-50%);
      font-size:9px;
      color:#6b7280;
    }
    .chart-xlabels {
      display:flex;
      justify-content:space-between;
      gap:4px;
      margin-top:4px;
      font-size:9px;
      color:#9ca3af;
    }
    .chart-xlabels div {
      flex:1;
      text-align:center;
      white-space:nowrap;
      overflow:hidden;
      text-overflow:ellipsis;
    }

    /* 新增：图表主体 + 纵轴布局 */
    .chart-body {
      display: flex;
      align-items: flex-end;
      gap: 6px;
      margin-top: 4px;
    }

    .chart-yaxis {
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      align-items: flex-end;
      height: 120px;            /* 要和 .chart-bars 的 height 对齐 */
      padding: 0 4px 16px 0;
      box-sizing: border-box;
      font-size: 9px;
      color: #9ca3af;
    }

    .chart-yaxis span {
      white-space: nowrap;
    }

    .chart-right {
      flex: 1;
      display: flex;
      flex-direction: column;
    }
  </style>
</head>
<body>
  <header>
    <h1>设备运行甘特图 · 交互分析</h1>
    <p>__TIME_RANGE_TEXT__</p>
  </header>

  <div class="container">
    <section class="card">
      <h2>总体甘特图</h2>
      <div class="legend">
        <span><span class="legend-box"></span> 运行区间</span>
        <span>横轴：24 小时；纵轴：设备；数字为第几次运行</span>
      </div>

      <div class="filter-row">
        <span>设备筛选：</span>
        <input type="text" id="deviceFilterInput" class="device-filter-input" placeholder="输入设备名称或关键字">
      </div>

      <div class="time-axis-labels">
        <span>00:00</span>
        <span>06:00</span>
        <span>12:00</span>
        <span>18:00</span>
        <span>24:00</span>
      </div>
      <div class="device-list-container" id="deviceList"></div>
      <p class="muted">提示：点击任意设备行，可在下方查看该设备在选定时间段内的运行次数、运行时长分布，以及关机后到下次开机的间隔统计。</p>
    </section>

    <section class="card">
      <div class="details-header">
        <h2>设备详细信息</h2>
        <div id="deviceTag" class="device-name-tag" style="display:none;"></div>
      </div>
      <small>下方区域根据选中的设备动态更新统计信息、柱状图 / 直方图 和运行明细。</small>

      <div class="summary-grid" id="summaryGrid">
      </div>

      <div class="filter-panel">
        <label>筛选时间段（按小时）：</label>
        <div class="filter-row">
          <span>从</span>
          <input type="number" id="startHour" min="0" max="24" value="0">
          <span>到</span>
          <input type="number" id="endHour" min="0" max="24" value="24">
          <span>（0–24 之间，支持小数）</span>
        </div>
      </div>

      <!-- 柱状图 + 直方图区域 -->
      <div id="chartsContainer">
        <div id="durationChart" class="chart-card"></div>
        <div id="downtimeChart" class="chart-card"></div>
        <div id="durationHist" class="chart-card"></div>
        <div id="downtimeHist" class="chart-card"></div>
      </div>

      <div class="runs-table">
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th>开始时间</th>
              <th>结束时间</th>
              <th>运行时长</th>
              <th>上次停机后间隔</th>
              <th>是否在筛选范围内</th>
            </tr>
          </thead>
          <tbody id="runsTableBody">
          </tbody>
        </table>
      </div>
    </section>
  </div>

  <script>
    const DEVICE_RUNS = __DATA_PLACEHOLDER__;
    const DAY_SECONDS = 24 * 3600;

    let DEVICE_FILTER_KEYWORD = '';
    let ACTIVE_DEVICE_ID = null;

    function secToHMS(sec) {
      const h = Math.floor(sec / 3600);
      const m = Math.floor((sec % 3600) / 60);
      const s = Math.floor(sec % 60);
      return `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`;
    }

    function formatMinutes(sec) {
      const m = sec / 60;
      if (m < 1) return m.toFixed(1) + ' min';
      if (m < 10) return m.toFixed(1) + ' min';
      return Math.round(m) + ' min';
    }

    function calcStats(array) {
      if (!array || array.length === 0) return null;
      const arr = array.slice().sort((a, b) => a - b);
      const n = arr.length;
      const min = arr[0];
      const max = arr[n - 1];
      const sum = arr.reduce((acc, v) => acc + v, 0);
      const avg = sum / n;
      let median;
      if (n % 2 === 1) {
        median = arr[(n - 1) / 2];
      } else {
        median = 0.5 * (arr[n / 2 - 1] + arr[n / 2]);
      }
      return { min, max, avg, median, count: n };
    }

    function buildHistogram(values, binCount) {
      if (!values || values.length === 0) return null;
      const n = values.length;
      if (n === 1) {
        return [{ start: values[0], end: values[0], count: 1 }];
      }
      const min = Math.min(...values);
      const max = Math.max(...values);
      if (max === min) {
        return [{ start: min, end: max, count: n }];
      }
      const binsN = binCount || 8;
      const width = (max - min) / binsN;
      const bins = [];
      for (let i = 0; i < binsN; i++) {
        const start = min + i * width;
        const end = (i === binsN - 1) ? max : (min + (i + 1) * width);
        bins.push({ start, end, count: 0 });
      }
      values.forEach(v => {
        let idx = Math.floor((v - min) / width);
        if (idx < 0) idx = 0;
        if (idx >= binsN) idx = binsN - 1;
        bins[idx].count += 1;
      });
      return bins;
    }

    // 生成纵轴刻度文本
    function createYAxisTicks(maxVal, formatter) {
      const ticks = [];
      const steps = 4; // 分成 4 段，对应 5 条刻度

      if (!maxVal || maxVal <= 0) {
        ticks.push(formatter ? formatter(0) : '0');
        return ticks;
      }

      for (let i = steps; i >= 0; i--) {
        const v = (maxVal * i) / steps;
        ticks.push(formatter ? formatter(v) : v.toFixed(0));
      }
      return ticks;
    }

    function computeSummary(runs, filteredRuns) {
      const totalCount = runs.length;
      const filteredCount = filteredRuns.length;

      const totalSeconds = runs.reduce((acc, r) => acc + r.duration_sec, 0);
      const filteredSeconds = filteredRuns.reduce((acc, r) => acc + r.duration_sec, 0);

      const durationSecs = runs.map(r => r.duration_sec);
      const downtimeSecs = runs
        .map(r => r.downtime_sec_before)
        .filter(v => v !== null && v !== undefined && !Number.isNaN(v));

      const durationStats = calcStats(durationSecs);
      const downtimeStats = calcStats(downtimeSecs);

      const avgSeconds = totalCount > 0 ? totalSeconds / totalCount : 0;

      return {
        totalCount,
        filteredCount,
        totalSeconds,
        filteredSeconds,
        avgSeconds,
        durationStats,
        downtimeStats,
      };
    }

    function overlapsWindow(run, startSec, endSec) {
      return run.end_sec > startSec && run.start_sec < endSec;
    }

    function renderDeviceList() {
      const container = document.getElementById('deviceList');
      container.innerHTML = '';

      const allDevices = Object.keys(DEVICE_RUNS).sort();
      const keyword = DEVICE_FILTER_KEYWORD.trim().toLowerCase();

      const filteredDevices = [];

      allDevices.forEach((dev) => {
        const runs = DEVICE_RUNS[dev];
        if (!runs || runs.length === 0) return;

        if (keyword && !dev.toLowerCase().includes(keyword)) {
          return;
        }

        filteredDevices.push(dev);

        const row = document.createElement('div');
        row.className = 'device-row';
        row.dataset.device = dev;

        const label = document.createElement('div');
        label.className = 'device-label';
        label.textContent = dev;

        const bar = document.createElement('div');
        bar.className = 'device-bar';

        runs.forEach((run, idx) => {
          const seg = document.createElement('div');
          seg.className = 'run-segment';
          const left = (run.start_sec / DAY_SECONDS) * 100;
          const width = ((run.end_sec - run.start_sec) / DAY_SECONDS) * 100;
          seg.style.left = left + '%';
          seg.style.width = Math.max(width, 0.3) + '%';
          seg.title = `第 ${idx + 1} 次运行\\n${run.start_label}  →  ${run.end_label}\\n时长：${run.duration_label}`;
          seg.dataset.index = idx + 1;
          bar.appendChild(seg);
        });

        if (dev === ACTIVE_DEVICE_ID) {
          row.classList.add('active');
        }

        row.appendChild(label);
        row.appendChild(bar);
        row.addEventListener('click', () => selectDevice(dev));

        container.appendChild(row);
      });

      // 如果当前选中设备不在过滤结果里，则自动选中第一个
      if (filteredDevices.length > 0) {
        if (!ACTIVE_DEVICE_ID || !filteredDevices.includes(ACTIVE_DEVICE_ID)) {
          selectDevice(filteredDevices[0]);
        } else {
          selectDevice(ACTIVE_DEVICE_ID);
        }
      } else {
        // 没有匹配设备，清空详情
        ACTIVE_DEVICE_ID = null;
        const tag = document.getElementById('deviceTag');
        tag.style.display = 'none';
        tag.textContent = '';
        document.getElementById('summaryGrid').innerHTML = '';
        document.getElementById('runsTableBody').innerHTML = '';
        document.getElementById('durationChart').innerHTML = '<div class="muted">无匹配设备。</div>';
        document.getElementById('downtimeChart').innerHTML = '';
        document.getElementById('durationHist').innerHTML = '';
        document.getElementById('downtimeHist').innerHTML = '';
      }
    }

    function selectDevice(deviceId) {
      const devices = Object.keys(DEVICE_RUNS);
      if (!devices.includes(deviceId)) return;

      ACTIVE_DEVICE_ID = deviceId;

      document.querySelectorAll('.device-row').forEach(row => {
        if (row.dataset.device === deviceId) row.classList.add('active');
        else row.classList.remove('active');
      });

      const tag = document.getElementById('deviceTag');
      tag.style.display = 'inline-flex';
      tag.textContent = deviceId;

      updateDetails(deviceId);
    }

    // 单次运行时长柱状图
    function renderDurationChart(runs) {
      const container = document.getElementById('durationChart');
      container.innerHTML = '';
      if (!runs || runs.length === 0) {
        container.innerHTML = '<div class="muted">暂无运行数据。</div>';
        return;
      }
      const maxDur = runs.reduce((m, r) => Math.max(m, r.duration_sec), 0);

      const wrapper = document.createElement('div');

      const title = document.createElement('div');
      title.className = 'chart-title';
      const left = document.createElement('span');
      left.textContent = '单次运行时长（按时间顺序）';
      const right = document.createElement('span');
      right.className = 'chart-subtitle';
      right.textContent = '横轴：开机时间；纵轴：运行时长';
      title.appendChild(left);
      title.appendChild(right);
      wrapper.appendChild(title);

      const body = document.createElement('div');
      body.className = 'chart-body';

      // 左侧纵轴刻度（分钟）
      const yaxis = document.createElement('div');
      yaxis.className = 'chart-yaxis';
      const yTicks = createYAxisTicks(maxDur, v => formatMinutes(v));
      yTicks.forEach(txt => {
        const span = document.createElement('span');
        span.textContent = txt;
        yaxis.appendChild(span);
      });

      // 右侧柱状图 + 横轴标签
      const rightBlock = document.createElement('div');
      rightBlock.className = 'chart-right';

      const bars = document.createElement('div');
      bars.className = 'chart-bars';

      runs.forEach((r, idx) => {
        const bar = document.createElement('div');
        bar.className = 'chart-bar';
        const h = maxDur > 0 ? (r.duration_sec / maxDur) * 100 : 0;
        bar.style.height = (Math.max(h, 2)) + '%';
        bar.title = `第 ${idx + 1} 次运行\\n开始：${r.start_label}\\n时长：${r.duration_label}`;

        const index = document.createElement('div');
        index.className = 'chart-bar-index';
        index.textContent = idx + 1;
        bar.appendChild(index);

        bars.appendChild(bar);
      });

      const xlabels = document.createElement('div');
      xlabels.className = 'chart-xlabels';
      runs.forEach((r) => {
        const lbl = document.createElement('div');
        lbl.textContent = r.start_label.slice(11, 16); // HH:MM
        xlabels.appendChild(lbl);
      });

      rightBlock.appendChild(bars);
      rightBlock.appendChild(xlabels);

      body.appendChild(yaxis);
      body.appendChild(rightBlock);

      wrapper.appendChild(body);
      container.appendChild(wrapper);
    }

    // 停机→下次开机间隔柱状图
    function renderDowntimeChart(runs) {
      const container = document.getElementById('downtimeChart');
      container.innerHTML = '';
      if (!runs || runs.length === 0) {
        container.innerHTML = '<div class="muted">暂无停机间隔数据。</div>';
        return;
      }
      const valid = runs
        .map((r, idx) => ({ ...r, idx: idx + 1 }))
        .filter(r => r.downtime_sec_before !== null && r.downtime_sec_before !== undefined && !Number.isNaN(r.downtime_sec_before));
      if (valid.length === 0) {
        container.innerHTML = '<div class="muted">只有一次运行，无法计算关机到下次开机间隔。</div>';
        return;
      }
      const maxDt = valid.reduce((m, r) => Math.max(m, r.downtime_sec_before), 0);

      const wrapper = document.createElement('div');
      const title = document.createElement('div');
      title.className = 'chart-title';
      const left = document.createElement('span');
      left.textContent = '关机→下次开机间隔（按时间顺序）';
      const right = document.createElement('span');
      right.className = 'chart-subtitle';
      right.textContent = '横轴：本次开机时间；纵轴：间隔时长';
      title.appendChild(left);
      title.appendChild(right);
      wrapper.appendChild(title);

      const body = document.createElement('div');
      body.className = 'chart-body';

      // 左侧纵轴刻度（分钟）
      const yaxis = document.createElement('div');
      yaxis.className = 'chart-yaxis';
      const yTicks = createYAxisTicks(maxDt, v => formatMinutes(v));
      yTicks.forEach(txt => {
        const span = document.createElement('span');
        span.textContent = txt;
        yaxis.appendChild(span);
      });

      const rightBlock = document.createElement('div');
      rightBlock.className = 'chart-right';

      const bars = document.createElement('div');
      bars.className = 'chart-bars';

      valid.forEach((r) => {
        const bar = document.createElement('div');
        bar.className = 'chart-bar downtime';
        const h = maxDt > 0 ? (r.downtime_sec_before / maxDt) * 100 : 0;
        bar.style.height = (Math.max(h, 2)) + '%';
        bar.title = `第 ${r.idx} 次开机前停机：${secToHMS(r.downtime_sec_before)}\\n本次开始：${r.start_label}`;

        const index = document.createElement('div');
        index.className = 'chart-bar-index';
        index.textContent = r.idx;
        bar.appendChild(index);

        bars.appendChild(bar);
      });

      const xlabels = document.createElement('div');
      xlabels.className = 'chart-xlabels';
      valid.forEach((r) => {
        const lbl = document.createElement('div');
        lbl.textContent = r.start_label.slice(11, 16);
        xlabels.appendChild(lbl);
      });

      rightBlock.appendChild(bars);
      rightBlock.appendChild(xlabels);

      body.appendChild(yaxis);
      body.appendChild(rightBlock);

      wrapper.appendChild(body);
      container.appendChild(wrapper);
    }

    // 运行时长直方图
    function renderDurationHist(runs) {
      const container = document.getElementById('durationHist');
      container.innerHTML = '';
      if (!runs || runs.length === 0) {
        container.innerHTML = '<div class="muted">暂无运行数据构建直方图。</div>';
        return;
      }
      const values = runs.map(r => r.duration_sec);
      const bins = buildHistogram(values, 8);
      if (!bins || bins.length === 0) {
        container.innerHTML = '<div class="muted">无法构建运行时长直方图。</div>';
        return;
      }
      const maxCount = bins.reduce((m, b) => Math.max(m, b.count), 0);
      const wrapper = document.createElement('div');

      const title = document.createElement('div');
      title.className = 'chart-title';
      const left = document.createElement('span');
      left.textContent = '运行时长直方图';
      const right = document.createElement('span');
      right.className = 'chart-subtitle';
      right.textContent = '横轴：运行时长区间（分钟）；纵轴：次数';
      title.appendChild(left);
      title.appendChild(right);
      wrapper.appendChild(title);

      const body = document.createElement('div');
      body.className = 'chart-body';

      // 左侧纵轴刻度（次数）
      const yaxis = document.createElement('div');
      yaxis.className = 'chart-yaxis';
      const yTicks = createYAxisTicks(maxCount, v => String(Math.round(v)));
      yTicks.forEach(txt => {
        const span = document.createElement('span');
        span.textContent = txt;
        yaxis.appendChild(span);
      });

      const rightBlock = document.createElement('div');
      rightBlock.className = 'chart-right';

      const bars = document.createElement('div');
      bars.className = 'chart-bars';

      bins.forEach((b) => {
        const bar = document.createElement('div');
        bar.className = 'chart-bar hist';
        const h = maxCount > 0 ? (b.count / maxCount) * 100 : 0;
        bar.style.height = (Math.max(h, 2)) + '%';
        bar.title = `区间：${formatMinutes(b.start)} ~ ${formatMinutes(b.end)}\\n次数：${b.count}`;
        const index = document.createElement('div');
        index.className = 'chart-bar-index';
        index.textContent = b.count;
        bar.appendChild(index);
        bars.appendChild(bar);
      });

      const xlabels = document.createElement('div');
      xlabels.className = 'chart-xlabels';
      bins.forEach((b) => {
        const lbl = document.createElement('div');
        lbl.textContent = `${formatMinutes(b.start)}~${formatMinutes(b.end)}`;
        xlabels.appendChild(lbl);
      });

      rightBlock.appendChild(bars);
      rightBlock.appendChild(xlabels);

      body.appendChild(yaxis);
      body.appendChild(rightBlock);

      wrapper.appendChild(body);
      container.appendChild(wrapper);
    }

    // 停机间隔直方图
    function renderDowntimeHist(runs) {
      const container = document.getElementById('downtimeHist');
      container.innerHTML = '';
      if (!runs || runs.length === 0) {
        container.innerHTML = '<div class="muted">暂无停机间隔数据构建直方图。</div>';
        return;
      }
      const values = runs
        .map(r => r.downtime_sec_before)
        .filter(v => v !== null && v !== undefined && !Number.isNaN(v));
      if (!values || values.length === 0) {
        container.innerHTML = '<div class="muted">只有一次运行，无法构建停机间隔直方图。</div>';
        return;
      }
      const bins = buildHistogram(values, 8);
      if (!bins || bins.length === 0) {
        container.innerHTML = '<div class="muted">无法构建停机间隔直方图。</div>';
        return;
      }
      const maxCount = bins.reduce((m, b) => Math.max(m, b.count), 0);
      const wrapper = document.createElement('div');

      const title = document.createElement('div');
      title.className = 'chart-title';
      const left = document.createElement('span');
      left.textContent = '关机→下次开机间隔直方图';
      const right = document.createElement('span');
      right.className = 'chart-subtitle';
      right.textContent = '横轴：间隔时长区间（分钟）；纵轴：次数';
      title.appendChild(left);
      title.appendChild(right);
      wrapper.appendChild(title);

      const body = document.createElement('div');
      body.className = 'chart-body';

      // 左侧纵轴刻度（次数）
      const yaxis = document.createElement('div');
      yaxis.className = 'chart-yaxis';
      const yTicks = createYAxisTicks(maxCount, v => String(Math.round(v)));
      yTicks.forEach(txt => {
        const span = document.createElement('span');
        span.textContent = txt;
        yaxis.appendChild(span);
      });

      const rightBlock = document.createElement('div');
      rightBlock.className = 'chart-right';

      const bars = document.createElement('div');
      bars.className = 'chart-bars';

      bins.forEach((b) => {
        const bar = document.createElement('div');
        bar.className = 'chart-bar hist-downtime';
        const h = maxCount > 0 ? (b.count / maxCount) * 100 : 0;
        bar.style.height = (Math.max(h, 2)) + '%';
        bar.title = `区间：${formatMinutes(b.start)} ~ ${formatMinutes(b.end)}\\n次数：${b.count}`;
        const index = document.createElement('div');
        index.className = 'chart-bar-index';
        index.textContent = b.count;
        bar.appendChild(index);
        bars.appendChild(bar);
      });

      const xlabels = document.createElement('div');
      xlabels.className = 'chart-xlabels';
      bins.forEach((b) => {
        const lbl = document.createElement('div');
        lbl.textContent = `${formatMinutes(b.start)}~${formatMinutes(b.end)}`;
        xlabels.appendChild(lbl);
      });

      rightBlock.appendChild(bars);
      rightBlock.appendChild(xlabels);

      body.appendChild(yaxis);
      body.appendChild(rightBlock);

      wrapper.appendChild(body);
      container.appendChild(wrapper);
    }

    function renderCharts(runs) {
      renderDurationChart(runs);
      renderDowntimeChart(runs);
      renderDurationHist(runs);
      renderDowntimeHist(runs);
    }

    function updateDetails(deviceId) {
      const runs = DEVICE_RUNS[deviceId] || [];
      const startHourInput = document.getElementById('startHour');
      const endHourInput = document.getElementById('endHour');

      let startHour = parseFloat(startHourInput.value);
      let endHour = parseFloat(endHourInput.value);

      if (isNaN(startHour)) startHour = 0;
      if (isNaN(endHour)) endHour = 24;
      if (startHour < 0) startHour = 0;
      if (endHour > 24) endHour = 24;
      if (endHour < startHour) endHour = startHour;

      startHourInput.value = startHour;
      endHourInput.value = endHour;

      const startSec = startHour * 3600;
      const endSec = endHour * 3600;

      const filteredRuns = runs.filter(r => overlapsWindow(r, startSec, endSec));
      const summary = computeSummary(runs, filteredRuns);

      const summaryGrid = document.getElementById('summaryGrid');
      summaryGrid.innerHTML = '';

      const items = [
        { label: '全天运行次数', value: summary.totalCount.toString() },
        { label: '筛选时间段内运行次数', value: summary.filteredCount.toString() },
        { label: '全天总运行时长', value: secToHMS(summary.totalSeconds) },
        { label: '筛选时间段总运行时长', value: secToHMS(summary.filteredSeconds) },
        { label: '平均单次运行时长（全天）', value: secToHMS(Math.round(summary.avgSeconds)) },
      ];

      if (summary.durationStats) {
        items.push(
          { label: '运行时长最短', value: secToHMS(Math.round(summary.durationStats.min)) },
          { label: '运行时长最长', value: secToHMS(Math.round(summary.durationStats.max)) },
          { label: '运行时长中位数', value: secToHMS(Math.round(summary.durationStats.median)) },
        );
      }

      if (summary.downtimeStats) {
        items.push(
          { label: '关机到下次开机最短间隔', value: secToHMS(Math.round(summary.downtimeStats.min)) },
          { label: '关机到下次开机最长间隔', value: secToHMS(Math.round(summary.downtimeStats.max)) },
          { label: '关机到下次开机平均间隔', value: secToHMS(Math.round(summary.downtimeStats.avg)) },
        );
      } else {
        items.push(
          { label: '关机到下次开机间隔统计', value: '无可用数据（只有一次运行）' }
        );
      }

      items.forEach(it => {
        const div = document.createElement('div');
        div.className = 'summary-item';
        const span = document.createElement('span');
        span.textContent = it.label;
        div.appendChild(span);
        div.appendChild(document.createTextNode(it.value));
        summaryGrid.appendChild(div);
      });

      // 更新图表（基于该设备全天所有运行）
      renderCharts(runs);

      // 更新明细表
      const tbody = document.getElementById('runsTableBody');
      tbody.innerHTML = '';

      runs
        .map((r, idx) => ({...r, index: idx + 1}))
        .sort((a, b) => a.start_sec - b.start_sec)
        .forEach(run => {
          const tr = document.createElement('tr');
          const inWindow = overlapsWindow(run, startSec, endSec);

          const downtimeLabel =
            run.downtime_sec_before === null || run.downtime_sec_before === undefined || Number.isNaN(run.downtime_sec_before)
              ? '—'
              : secToHMS(run.downtime_sec_before);

          const cols = [
            run.index,
            run.start_label,
            run.end_label,
            run.duration_label,
            downtimeLabel,
          ];

          cols.forEach((c) => {
            const td = document.createElement('td');
            td.textContent = c;
            tr.appendChild(td);
          });

          const tdFlag = document.createElement('td');
          const pill = document.createElement('span');
          pill.className = 'pill ' + (inWindow ? 'pill-blue' : 'pill-amber');
          pill.textContent = inWindow ? '在范围内' : '不在范围内';
          tdFlag.appendChild(pill);
          tr.appendChild(tdFlag);

          tbody.appendChild(tr);
        });
    }

    function init() {
      renderDeviceList();

      const devices = Object.keys(DEVICE_RUNS).sort();
      if (devices.length > 0 && !ACTIVE_DEVICE_ID) {
        ACTIVE_DEVICE_ID = devices[0];
        selectDevice(ACTIVE_DEVICE_ID);
      }

      document.getElementById('startHour').addEventListener('change', () => {
        if (ACTIVE_DEVICE_ID) updateDetails(ACTIVE_DEVICE_ID);
      });
      document.getElementById('endHour').addEventListener('change', () => {
        if (ACTIVE_DEVICE_ID) updateDetails(ACTIVE_DEVICE_ID);
      });

      const deviceFilterInput = document.getElementById('deviceFilterInput');
      deviceFilterInput.addEventListener('input', (e) => {
        DEVICE_FILTER_KEYWORD = e.target.value.toLowerCase();
        renderDeviceList();
      });
    }

    document.addEventListener('DOMContentLoaded', init);
  </script>
</body>
</html>
"""


# ==================   主逻辑 ==============================

def main():
    json_path = JSON_PATH
    if not json_path.exists():
        raise FileNotFoundError(f"找不到 JSON 文件: {json_path}")

    device_runs, base_dt = build_device_runs(json_path)

    # 生成时间范围文字
    end_dt = base_dt + timedelta(seconds=24 * 3600)
    time_range_text = (
        f"时间范围：{base_dt.strftime('%Y-%m-%d %H:%M:%S')} 至 "
        f"{end_dt.strftime('%Y-%m-%d %H:%M:%S')}（1 步 = {STEP_SECONDS} 秒）"
    )

    html_content = HTML_TEMPLATE
    html_content = html_content.replace(
        "__DATA_PLACEHOLDER__",
        json.dumps(device_runs, ensure_ascii=False)
    )
    html_content = html_content.replace(
        "__TIME_RANGE_TEXT__",
        time_range_text
    )

    out_path = Path(OUTPUT_HTML)
    out_path.write_text(html_content, encoding="utf-8")
    print(f"✅ 已生成交互甘特图 HTML: {out_path.resolve()}")


if __name__ == "__main__":
    main()
