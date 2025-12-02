import os
import pandas as pd
tank_recorder_path = os.path.join(os.path.dirname(__file__), 'output', 'tank_recorder.csv')
df_tank = pd.read_csv(tank_recorder_path)
df_tank['timestamp'] = pd.to_datetime(df_tank['timestamp'])
print(df_tank)
