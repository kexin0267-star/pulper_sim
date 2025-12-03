import os

output_dir = os.path.join(os.path.dirname(__file__), 'output')
latest_tank_file = None
if os.path.isdir(output_dir):

    # 新命名规则：tank_record_{setting.scenario_name}_...
    scenario_prefix = f"tank_recorder_"

    candidate_files = []
    for fname in os.listdir(output_dir):
        if fname.startswith(scenario_prefix) and fname.endswith(".csv"):
            full_path = os.path.join(output_dir, fname)
            mtime = os.path.getmtime(full_path)
            candidate_files.append((mtime, full_path))

    if candidate_files:
        # 取最后修改时间最新的文件
        latest_tank_file = max(candidate_files, key=lambda x: x[0])[1]
