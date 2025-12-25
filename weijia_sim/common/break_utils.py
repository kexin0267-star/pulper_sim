from weijia_sim.common.data_config import BreakWindow, PlannedBreakWindow, RunBreakWindow

def merge_break_windows(
    planned: list[PlannedBreakWindow],
    run: list[RunBreakWindow],
) -> list[BreakWindow]:
    # 1) concat
    eff: list[BreakWindow] = list(planned or []) + list(run or [])

    eff.sort(key=lambda w: (w["start"], w["end"]))

    merged: list[BreakWindow] = []
    for w in eff:
        if not merged:
            merged.append({"start": w["start"], "end": w["end"]})
            continue
        last = merged[-1]
        if w["start"] <= last["end"]:
            last["end"] = max(last["end"], w["end"])
        else:
            merged.append({"start": w["start"], "end": w["end"]})
    return merged
