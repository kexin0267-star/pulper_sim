import os
import datetime
import json
from decimal import Decimal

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



class ConfigLoader:
    def __init__(self, config_path: str, file_name:str):
        self.config_path = config_path
        self.file_name = file_name
        base_dir = os.path.dirname(__file__)
        self.config_path = os.path.join(base_dir, self.config_path, self.file_name)

    def load(self) -> dict:
        try:
            with open(self.config_path, 'r', encoding='utf-8') as file:

                data = json.load(file, parse_float=Decimal)
                return data

        except (FileNotFoundError, json.JSONDecodeError) as e:
            raise RuntimeError(f"Error loading config {self.config_path}: {str(e)}")