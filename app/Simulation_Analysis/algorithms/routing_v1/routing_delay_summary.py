# -*- coding: utf-8 -*-
"""汇总上次选路结果中各飞行终端的平均总时延和最大总时延。

直接运行：
    python Simulation_Analysis/algorithms/routing_v1/routing_delay_summary.py

输入（相对于项目根目录，与启动脚本时的工作目录无关）：
    Output_Files/Route_Results/ui_route_detail.csv
    Output_Files/Route_Results/batch_flying_terminals/Flying_Terminal_*.csv
输出：
    Output_Files/Route_Results/flying_terminal_delay_summary.csv

每个成功选路的 time_index 等权参与平均（现有结果每秒一行），不将失败时刻
按零时延计算。没有成功样本的终端仍输出一行，两个统计值留空。
主表中的飞行终端优先于同名批量表；若主表两端均为飞行终端，两端各占一行，
统计值均来自这条端到端路径。脚本仅使用已有 CSV，不重新选路或读取当前场景配置。
兼容 Python 3.8，无第三方依赖。
"""

from __future__ import annotations

import csv
import math
import re
from pathlib import Path
from statistics import mean
from typing import Dict, List, Optional, Set


PROJECT_ROOT = Path(__file__).resolve().parents[3]
ROUTE_RESULTS_DIR = PROJECT_ROOT / "Output_Files" / "Route_Results"
OUTPUT_FILENAME = "flying_terminal_delay_summary.csv"
OUTPUT_FIELDS = (
    "flying_terminal_id",
    "average_total_delay_ms",
    "max_total_delay_ms",
)


def read_rows(path: Path, batch: bool = False) -> List[Dict[str, str]]:
    required = {"time_index", "source_node_id", "target_node_id", "total_path", "total_delay_ms"}
    if batch:
        required.add("status")
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = required.difference(reader.fieldnames or ())
        if missing:
            raise ValueError("{} 缺少字段：{}".format(path, ", ".join(sorted(missing))))
        return list(reader)


def flying_terminal_ids(row: Dict[str, str]) -> Set[str]:
    return {
        node_id
        for field in ("source_node_id", "target_node_id")
        for node_id in [(row.get(field) or "").strip()]
        if node_id.startswith("Flying_Terminal_")
    }


def valid_delay(row: Dict[str, str], batch: bool) -> Optional[float]:
    if batch and (row.get("status") or "").strip() != "candidate_found":
        return None
    if not (row.get("total_path") or "").strip():
        return None
    try:
        delay = float(row.get("total_delay_ms") or "")
    except (TypeError, ValueError):
        return None
    return delay if math.isfinite(delay) and delay >= 0 else None


def add_samples(
    rows: List[Dict[str, str]],
    samples: Dict[str, Dict[float, float]],
    path: Path,
    terminal_id: Optional[str] = None,
) -> None:
    """按终端、时间步收集成功样本；批量表只统计文件所属的目标终端。"""
    for line_number, row in enumerate(rows, start=2):
        if terminal_id is not None:
            if (row.get("target_node_id") or "").strip() != terminal_id:
                raise ValueError("{} 第 {} 行的目标终端与文件名不一致".format(path, line_number))
            terminal_ids = {terminal_id}
        else:
            terminal_ids = flying_terminal_ids(row)
        for node_id in terminal_ids:
            samples.setdefault(node_id, {})
        if not terminal_ids:
            continue
        delay = valid_delay(row, batch=terminal_id is not None)
        if delay is None:
            continue
        try:
            time_index = float(row.get("time_index") or "")
        except (TypeError, ValueError):
            raise ValueError("{} 第 {} 行的 time_index 无效".format(path, line_number))
        if not math.isfinite(time_index) or time_index < 0:
            raise ValueError("{} 第 {} 行的 time_index 无效".format(path, line_number))
        for node_id in terminal_ids:
            if time_index in samples[node_id]:
                raise ValueError("{} 的 {} 在时刻 {} 有重复成功记录".format(path, node_id, time_index))
            samples[node_id][time_index] = delay


def terminal_sort_key(terminal_id: str) -> tuple:
    match = re.fullmatch(r"Flying_Terminal_(\d+)", terminal_id)
    return (0, int(match.group(1))) if match else (1, terminal_id)


def summarize_route_delays(route_results_dir: Path = ROUTE_RESULTS_DIR) -> Path:
    """读取一个已有选路结果目录，写出唯一的汇总表并返回其路径。"""
    route_results_dir = Path(route_results_dir)
    samples: Dict[str, Dict[float, float]] = {}
    main_csv = route_results_dir / "ui_route_detail.csv"
    if main_csv.is_file():
        add_samples(read_rows(main_csv), samples, main_csv)
    main_terminal_ids = set(samples)

    batch_paths = sorted((route_results_dir / "batch_flying_terminals").glob("Flying_Terminal_*.csv"))
    for path in batch_paths:
        terminal_id = path.stem
        if terminal_id in main_terminal_ids:
            print("[时延汇总] {} 使用主表，跳过同名批量表".format(terminal_id))
            continue
        samples.setdefault(terminal_id, {})
        add_samples(read_rows(path, batch=True), samples, path, terminal_id=terminal_id)

    if not samples:
        raise ValueError("{} 中没有可汇总的飞行终端选路记录".format(route_results_dir))

    output_path = route_results_dir / OUTPUT_FILENAME
    with output_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        for terminal_id in sorted(samples, key=terminal_sort_key):
            delays = list(samples[terminal_id].values())
            writer.writerow({
                "flying_terminal_id": terminal_id,
                "average_total_delay_ms": mean(delays) if delays else "",
                "max_total_delay_ms": max(delays) if delays else "",
            })
            print("[时延汇总] {}：{} 个成功时刻{}".format(
                terminal_id, len(delays), "" if delays else "（无有效时延，统计值留空）",
            ))
    return output_path


def main() -> int:
    try:
        output_path = summarize_route_delays()
    except (OSError, ValueError, csv.Error) as exc:
        print("[时延汇总] 失败：{}".format(exc))
        return 1
    print("[时延汇总] 已生成：{}".format(output_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
