import os
import datetime
import json
def time_loader(config_folder="config", filename="duration.json"):

    base_dir = os.path.dirname(__file__)
    config_path = os.path.join(base_dir, config_folder, filename)
    with open(config_path) as f:
        duration_conf = json.load(f)
    sim_start_str = duration_conf.get("start_time")
    sim_end_str = duration_conf.get("end_time")
    sim_start = datetime.datetime.fromisoformat(sim_start_str)
    sim_end = datetime.datetime.fromisoformat(sim_end_str)
    return sim_start, sim_end