from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Callable

import pandas as pd
import simpy
from weijia_sim.common.data_config import SimMonitorConfig
from abc import ABC, abstractmethod
import os
import pandas as pd
from sqlalchemy import create_engine, text, URL, inspect
from weijia_sim.common.paths import WEIJIA_BASE_DIR

class BaseFillRatioDB(ABC):
    @abstractmethod
    def write_fill_ratio(self, target: str, df: pd.DataFrame) -> None:
        raise NotImplementedError

    @abstractmethod
    def read_fill_ratio(self, target: str) -> pd.DataFrame:
        raise NotImplementedError

    def clear(self) -> None:
        pass

class SQLiteFillRatioDB(BaseFillRatioDB):
    def __init__(self):

        db_path = os.path.join(WEIJIA_BASE_DIR, "output", "monitor.db")

        os.makedirs(os.path.dirname(db_path), exist_ok=True)

        self.db_path = db_path
        self.engine = create_engine(f"sqlite:///{db_path}")

    def write_fill_ratio(self, target: str, df: pd.DataFrame) -> None:
        if df is None or df.empty:
            return

        table_name = f"fill_ratio__{target}"
        df.to_sql(table_name, con=self.engine, if_exists="append", index=False)

    def read_fill_ratio(self, target: str) -> pd.DataFrame:
        table_name = f"fill_ratio__{target}"
        try:
            return pd.read_sql(f'SELECT * FROM "{table_name}"', con=self.engine)
        except Exception:
            return pd.DataFrame()



class PostgresFillRatioDB(BaseFillRatioDB):
    def __init__(
        self,
        username: str = 'sim_user',
        password: str = '12345678',
        host: str = "localhost",
        port: int = 5432,
        database: str = "monitor_db",
        schema: str = "public",
    ):
        self.schema = schema

        url = URL.create(
            drivername="postgresql+psycopg2",
            username=username,
            password=password,
            host=host,
            port=port,
            database=database,
        )
        self.engine = create_engine(url)

    def write_fill_ratio(self, target: str, df: pd.DataFrame) -> None:
        if df is None or df.empty:
            return

        if "run_id" in df.columns and df["run_id"].nunique() > 1:
            raise ValueError(f"{target}: multiple run_id values found in one batch")

        if "scenario_name" in df.columns and df["scenario_name"].nunique() > 1:
            raise ValueError(f"{target}: multiple scenario_name values found in one batch")

        table_name = f"fill_ratio__{target}"

        run_id = df["run_id"].iloc[0] if "run_id" in df.columns else None
        scenario_name = df["scenario_name"].iloc[0] if "scenario_name" in df.columns else None

        with self.engine.begin() as conn:
            inspector = inspect(conn)
            table_exists = inspector.has_table(table_name, schema=self.schema)

            if table_exists:
                if run_id is not None and scenario_name is not None:
                    conn.execute(
                        text(f'''
                                   DELETE FROM "{self.schema}"."{table_name}"
                                   WHERE run_id = :run_id
                                     AND scenario_name = :scenario_name
                               '''),
                        {
                            "run_id": run_id,
                            "scenario_name": scenario_name,
                        },
                    )
                elif run_id is not None:
                    conn.execute(
                        text(f'''
                                   DELETE FROM "{self.schema}"."{table_name}"
                                   WHERE run_id = :run_id
                               '''),
                        {"run_id": run_id},
                    )
            df.to_sql(
                table_name,
                con=conn,
                schema=self.schema,
                if_exists="append",
                index=False,
            )
    def read_fill_ratio(self, target: str) -> pd.DataFrame:
        table_name = f"fill_ratio__{target}"
        try:
            sql = f'SELECT * FROM "{self.schema}"."{table_name}"'
            return pd.read_sql(sql, con=self.engine)
        except Exception:
            return pd.DataFrame()

    def clear(self) -> None:
        with self.engine.begin() as conn:
            sql = text("""
                SELECT tablename
                FROM pg_tables
                WHERE schemaname = :schema
                  AND tablename LIKE 'fill_ratio__%'
            """)
            rows = conn.execute(sql, {"schema": self.schema}).fetchall()

            for row in rows:
                table_name = row[0]
                conn.execute(text(f'DROP TABLE IF EXISTS "{self.schema}"."{table_name}"'))
class Snapshotable(Protocol):
    def snapshot(self) -> Dict[str, Any]: ...


@dataclass
class SimMonitor:
    env: simpy.Environment
    cfg: SimMonitorConfig
    log_fn: Callable[[str], None] = print


    targets: Dict[str, Snapshotable] = field(default_factory=dict)

    # ✅ 每个 target 单独存一份 records
    records_by_target: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)

    proc: Optional[simpy.Process] = None
    _running: bool = True
    convert_batch_to_con_v1: bool = True
    fill_ratio_db_writer: Optional[BaseFillRatioDB] =  PostgresFillRatioDB()


    # ----------------------------

    def _clear_output_dir(self, out_dir: str) -> None:
        """Delete all files/subdirs under out_dir to avoid stale monitor outputs."""
        if not os.path.exists(out_dir):
            return
        for name in os.listdir(out_dir):
            path = os.path.join(out_dir, name)
            try:
                if os.path.isfile(path) or os.path.islink(path):
                    os.remove(path)
                elif os.path.isdir(path):
                    shutil.rmtree(path, ignore_errors=True)
            except OSError:
                # Best-effort cleanup; keep going even if a file is locked
                continue

    def add_target(self, name: str, obj: Snapshotable) -> None:
        self.targets[name] = obj
        # ✅ 确保 bucket 存在
        self.records_by_target.setdefault(name, [])

    def start(self) -> None:
        if self.proc is None:
            self.proc = self.env.process(self._run())

    def stop(self) -> None:
        self._running = False

    # ----------------------------
    # Data export
    # ----------------------------
    def to_df(self, target: Optional[str] = None) -> pd.DataFrame:
        """
        - target=None: 返回“拼在一起”的 df（不推荐用于展示列干净性）
        - target='outer_rack': 只返回该 target 的 df（列一定干净）
        """
        if target is None:
            # 拼接（列会 union），仅用于需要全局查看时
            all_rows: List[Dict[str, Any]] = []
            for rows in self.records_by_target.values():
                all_rows.extend(rows)
            return pd.DataFrame(all_rows) if all_rows else pd.DataFrame()

        rows = self.records_by_target.get(target, [])
        return pd.DataFrame(rows) if rows else pd.DataFrame()

    def to_csv(self, filename: Optional[str] = None, *, target: Optional[str] = None):
        """
        ✅ 默认：每个 target 输出一个 CSV（保证列不混）
        - target=None: 输出多个文件，返回 {target: filepath}
        - target='outer_rack': 只输出单个文件，返回 filepath
        - 兼容：如果你显式传 filename + target != None，会用 filename
        """
        out_dir = os.path.join(WEIJIA_BASE_DIR, "output")
        os.makedirs(out_dir, exist_ok=True)
        self._clear_output_dir(out_dir)

        # 单 target 输出
        if target is not None:
            df = self.to_df(target=target)
            if df.empty:
                return ""

            if filename is None:
                filename = f"{self.cfg.name}__{target}_monitor.csv"
            filepath = os.path.join(out_dir, filename)
            df.to_csv(filepath, index=False)
            return str(filepath)

        # 多 target 输出（默认）
        paths: Dict[str, str] = {}
        for t in sorted(self.records_by_target.keys()):
            df_t = self.to_df(target=t)
            if df_t.empty:
                continue
            fname = f"{self.cfg.name}__{t}_monitor.csv"
            fpath = os.path.join(out_dir, fname)
            df_t.to_csv(fpath, index=False)
            paths[t] = str(fpath)

        return paths

    # --- sim_monitor.py ---

    def save_info_to(self, out_dir: str, *, clear_first: bool = True, output_others = False):
        """
        Save all monitor outputs into a specified folder.

        Args:
            out_dir: target folder
            clear_first: whether to clear existing files under out_dir
        """
        os.makedirs(out_dir, exist_ok=True)
        if clear_first:
            self._clear_output_dir(out_dir)

        self.save_fill_ratio(out_dir)
        if self.cfg.write_to_database:
            self.save_fill_ratio_to_db()

        if output_others:
            self.save_csv_per_target(out_dir)

            self.save_rate_change(out_dir)
            self.save_made_records(out_dir)

    def save_info(self, output_others=False):
        """
        Backward-compatible default behavior: save to WEIJIA_BASE_DIR/output (and clear it first).
        """
        out_dir = os.path.join(WEIJIA_BASE_DIR, "output")
        self.save_info_to(out_dir, clear_first=True, output_others=output_others)

    def save_csv_per_target(self, out_dir) -> dict[str, str]:
        """
        Loop over targets and save one CSV per target.
        Each CSV only contains that target's own columns.
        """
        import os
        import pandas as pd


        paths: dict[str, str] = {}

        for target, records in self.records_by_target.items():
            if not records:
                continue

            df = pd.DataFrame(records)

            filename = f"{self.cfg.name}_{target}.csv"
            path = os.path.join(out_dir, filename)

            df.to_csv(path, index=False)
            paths[target] = path

        return paths

    # ----------------------------
    # Monitor loop
    # ----------------------------
    def _run(self):
        yield self.env.timeout(self.cfg.offset)

        while self._running:
            ts = float(self.env.now)

            for name, obj in self.targets.items():
                if not hasattr(obj, "snapshot"):
                    # 可选：你可以选择跳过、log 或 raise
                    # 这里我们安全跳过，并给一条 debug log
                    if self.cfg.enable_log:
                        self.log_fn(
                            f"[{ts:6.1f}] WARNING: target '{name}' has no snapshot() -- skipped"
                        )
                    continue
                snap = obj.snapshot()

                bucket = self.records_by_target.setdefault(name, [])

                # snapshot 可能是 list[dict]（比如 inner rack slots 展开）
                if isinstance(snap, list):
                    for row in snap:
                        rec = {"sim_time": ts, "target": name, **row}
                        bucket.append(rec)
                else:
                    rec = {"sim_time": ts, "target": name, **snap}
                    bucket.append(rec)

                if self.cfg.enable_log and False:
                    self.log_fn(f"[{ts:6.1f}] {self.cfg.name} {name}: {snap}")

            yield self.env.timeout(self.cfg.interval)

    def save_fill_ratio_to_db(self) -> None:
        """
        Save fill-ratio history of each target to DB via fill_ratio_db_writer.
        """
        if self.fill_ratio_db_writer is None:
            return

        run_id = getattr(self.cfg, "run_id", None)
        scenario_name = getattr(self.cfg, "scenario_name", None)

        for name, obj in self.targets.items():
            hist = getattr(obj, "fill_ratio_history", None)
            if not hist:
                continue

            try:
                df = pd.DataFrame(hist)
            except Exception:
                continue

            if df.empty:
                continue

            df = df.copy()

            insert_idx = 0
            if run_id is not None:
                df.insert(insert_idx, "run_id", run_id)
                insert_idx += 1

            if scenario_name is not None:
                df.insert(insert_idx, "scenario_name", scenario_name)

            self.fill_ratio_db_writer.write_fill_ratio(name, df)

    def save_fill_ratio(self, out_dir) -> dict[str, str]:
        """
        Save fill-ratio history of each OuterRack-like target to output/.

        Returns:
            { target_name: csv_path }
        """

        paths: dict[str, str] = {}

        for name, obj in self.targets.items():
            hist = getattr(obj, "fill_ratio_history", None)
            if not hist:
                continue

            try:
                df = pd.DataFrame(hist)
            except Exception:
                continue

            if df.empty:
                continue


            filename = f"{self.cfg.name}__{name}_fill_ratio.csv"
            path = os.path.join(out_dir, filename)

            df.to_csv(path, index=False)
            paths[name] = path

        return paths

    def save_rate_change(self, out_dir: str) -> dict[str, str]:
        """
        Save interval / rate change records for targets that have
        `interval_change_records`.

        Returns:
            { target_name: csv_path }
        """
        import pandas as pd
        import os

        paths: dict[str, str] = {}

        for name, obj in self.targets.items():
            records = getattr(obj, "interval_change_records", None)
            if not records:
                continue

            try:
                df = pd.DataFrame(records)
            except Exception:
                continue

            if df.empty:
                continue

            filename = f"{self.cfg.name}_{name}_rate_change.csv"
            path = os.path.join(out_dir, filename)
            df.to_csv(path, index=False)

            paths[name] = path

        return paths

    def save_made_records(self, out_dir: str) -> dict[str, str]:
        """
        Save production / made records for targets that have `made_history`
        (e.g. FolderMachine).

        Returns:
            { target_name: csv_path }
        """
        import pandas as pd
        import os

        paths: dict[str, str] = {}

        for name, obj in self.targets.items():
            records = getattr(obj, "made_history", None)
            if not records:
                continue

            try:
                df = pd.DataFrame(records)
            except Exception:
                continue

            if df.empty:
                continue

            filename = f"{self.cfg.name}__{name}_made.csv"
            path = os.path.join(out_dir, filename)
            df.to_csv(path, index=False)

            paths[name] = path

        return paths
