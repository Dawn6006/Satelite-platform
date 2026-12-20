# -*- coding: utf-8 -*-
"""
statistics.py
=============

当前版本定位：
    本文件集中保存性能评估入口脚本使用的统计、计算、数据整理和导出函数。

代码分区：
    1. 传输时延评估辅助函数；
    2. 天线方向图评估脚本辅助函数；
    3. 链路质量评估脚本辅助函数。

入口脚本只负责编排仿真流程和调用本文件中的函数，不在入口中重复定义业务函数。

Python 版本：
    Python 3.8
"""

import csv
import json
import math
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

algorithms_dir = Path(__file__).resolve().parents[1] / "Simulation_Analysis" / "algorithms"
if str(algorithms_dir) not in sys.path:
    sys.path.insert(0, str(algorithms_dir))


from Performance_Analysis.link_demodulation_reader import (
    lookup_ber_from_demodulation_cache,
)
from Simulation_Analysis.algorithms import bandwidth_allocation
from Simulation_Analysis.core.scenario_helper import ScenarioHelper
from Simulation_Analysis.models.channel import (
    BOLTZMANN_CONSTANT_J_K,
    # todo start: stk - 链路质量单程传播时延
    LIGHT_SPEED_M_S,
    # todo end: stk - 链路质量单程传播时延
    SYSTEM_NOISE_TEMPERATURE_K,
    _get_satellite_tx_beam_reference_peak_gain_db,
    _resolve_satellite_gain_calculation_mode,
    calc_beam_tx_gain_db,
    calc_effective_eirp_dbw,
    calc_free_space_path_loss_db,
)
from Simulation_Analysis.models.phased_array_gain import calc_terminal_lcs_angle
from Simulation_Analysis.utils.tool import calc_distance_m


# =============================================================================
# 传输时延评估辅助函数
# =============================================================================


def clear_previous_time_delay_csv_outputs(project_root: Any) -> None:
    """
    清理上一轮传输时延分析生成的 CSV 结果文件。

    本函数只删除 Output_Files/Time_Delay 目录下的 .csv 文件，不删除目录本身。
    """
    time_delay_output_dir = Path(project_root) / "Output_Files" / "Time_Delay"
    if not time_delay_output_dir.is_dir():
        return

    for root_dir, _, file_names in os.walk(time_delay_output_dir):
        for file_name in file_names:
            if file_name.lower().endswith(".csv"):
                os.remove(Path(root_dir) / file_name)


def calculate_route_distance_m(
    helper: ScenarioHelper,
    satellite_id_path: List[str],
    receiver_terminal: Any,
) -> Tuple[float, float, List[Dict[str, Any]]]:
    """
    根据真实卫星 ID 路径逐段计算传输路径距离，并生成逐跳链路记录。

    输入参数：
        helper
            - 数据类型：
                  ScenarioHelper
            - 含义：
                  场景辅助对象，用于根据卫星 ID 获取卫星对象。
            - 本函数使用的接口：
                  helper.get_satellite_by_id(satellite_id)

        satellite_id_path
            - 数据类型：
                  list[str]
            - 含义：
                  真实卫星 ID 路径，表示从发送卫星到接收终端服务卫星的星间路径。
            - 示例：
                  [
                      "LEO_Tilted_0_0",
                      "LEO_Tilted_0_8",
                      "LEO_Tilted_0_7",
                      "LEO_Tilted_3_2",
                  ]
            - 约定：
                  本列表按传输顺序排列，且至少包含 1 颗卫星；列表中的最后一颗卫星
                  按调用约定为接收终端对应路径上的最后一颗卫星。

        receiver_terminal
            - 数据类型：
                  终端对象
            - 含义：
                  接收端终端对象，用于读取接收终端位置和终端 ID。
            - 本函数使用的接口：
                  receiver_terminal.get_position()
                  receiver_terminal.get_terminal_id()

    输出参数：
        无。本函数不直接修改输入对象属性，也不直接写入文件。

    返回值：
        inter_satellite_distance_m
            - 数据类型：
                  float
            - 含义：
                  星间链路总距离，单位为 m。

        satellite_to_terminal_distance_m
            - 数据类型：
                  float
            - 含义：
                  最后一颗卫星到接收终端之间的距离，单位为 m。

        route_records
            - 数据类型：
                  list[dict[str, object]]
            - 含义：
                  逐跳链路记录列表，每个元素表示一段实际传输链路。

    功能说明：
        1. 按顺序遍历 satellite_id_path 中相邻的两个卫星 ID；
        2. 逐段计算相邻卫星之间的星间距离，并累计得到 inter_satellite_distance_m；
        3. 为每一段星间链路生成一条 route_records 记录；
        4. 计算路径中最后一颗卫星到接收终端之间的距离；
        5. 为最后一段“卫星到终端”链路生成一条 route_records 记录；
        6. 返回星间总距离、星地距离和逐跳链路记录列表。

    相关数据结构说明：
        route_records
            - 数据类型：
                  list[dict[str, object]]
            - 完整格式：
                  [
                      {
                          "From": "LEO_Tilted_0_0",
                          "To": "LEO_Tilted_0_8",
                          "Distance_m": 4123456.7,
                          "Segment_Type": "inter_satellite",
                      },
                      {
                          "From": "LEO_Tilted_3_2",
                          "To": "Flying_Terminal_17",
                          "Distance_m": 1524009.6,
                          "Segment_Type": "satellite_to_terminal",
                      },
                  ]
            - 字段含义：
                  "From" 表示当前链路段的发送节点 ID；
                  "To" 表示当前链路段的接收节点 ID；
                  "Distance_m" 表示当前链路段距离，单位为 m；
                  "Segment_Type" 表示链路段类型，当前实现包括
                  "inter_satellite" 和 "satellite_to_terminal"。
            - 统计用途：
                  route_records 的长度可作为端到端传输跳数统计的基础。
    """
    inter_satellite_distance_m = 0.0
    route_records = []

    for index in range(len(satellite_id_path) - 1):
        from_id = satellite_id_path[index]
        to_id = satellite_id_path[index + 1]
        from_satellite = helper.get_satellite_by_id(from_id)
        to_satellite = helper.get_satellite_by_id(to_id)
        distance_m = calc_distance_m(
            from_satellite.get_position(),
            to_satellite.get_position(),
        )
        inter_satellite_distance_m += distance_m

        route_records.append(
            {
                "From": from_id,
                "To": to_id,
                "Distance_m": distance_m,
                "Segment_Type": "inter_satellite",
            }
        )

    last_satellite_id = satellite_id_path[-1]
    last_satellite = helper.get_satellite_by_id(last_satellite_id)
    satellite_to_terminal_distance_m = calc_distance_m(
        last_satellite.get_position(),
        receiver_terminal.get_position(),
    )
    route_records.append(
        {
            "From": last_satellite_id,
            "To": receiver_terminal.get_terminal_id(),
            "Distance_m": satellite_to_terminal_distance_m,
            "Segment_Type": "satellite_to_terminal",
        }
    )

    return inter_satellite_distance_m, satellite_to_terminal_distance_m, route_records


def build_empty_time_delay_result(
    helper: ScenarioHelper,
    route_source_satellite: Any,
    receiver_terminal: Any,
    processing_delay_per_hop_s: float,
    sender_type: str = "satellite",
    sender_id: Any = None,
    receiver_type: str = "terminal",
    receiver_id: Any = None,
    sender_to_route_source_satellite_distance_m: Any = None,
) -> Dict[str, Any]:
    """
    构造当前时刻无法计算传输时延时的空结果。

    输入参数：
        helper
            场景辅助对象，用于读取当前仿真时间。

        route_source_satellite
            发送端卫星对象。

        receiver_terminal
            接收端终端对象。

        processing_delay_per_hop_s
            每跳处理时延，单位为秒。

    返回值：
        dict[str, object]
            字段与 calculate_time_delay_from_route_source_satellite_to_terminal(...)
            的正常结果保持一致。
            当前时刻无法计算的路径、距离、跳数和时延字段均为 None。
    """
    route_source_satellite_id = None
    if route_source_satellite is not None:
        route_source_satellite_id = route_source_satellite.satellite_id
    if receiver_id is None:
        receiver_id = receiver_terminal.get_terminal_id()

    return {
        "Time": helper.current_time,
        "Sender_Type": sender_type,
        "Sender_ID": sender_id,
        "Receiver_Type": receiver_type,
        "Receiver_ID": receiver_id,
        "Route_Source_Satellite_ID": route_source_satellite_id,
        "Receiver_Serving_Satellite_ID": None,
        "Source_Route_ID": None,
        "Target_Route_ID": None,
        "Route_Path": None,
        "Route_Satellite_ID_Path": None,
        "Inter_Satellite_Route_Weight": None,
        "Transmission_Hop_Count": None,
        "Sender_To_Route_Source_Satellite_Distance_m": (
            sender_to_route_source_satellite_distance_m
        ),
        "Inter_Satellite_Distance_m": None,
        "Satellite_To_Terminal_Distance_m": None,
        "Total_Distance_m": None,
        "Processing_Delay_Per_Hop_s": processing_delay_per_hop_s,
        "Propagation_Delay_s": None,
        "Processing_Delay_s": None,
        "Time_Delay_s": None,
        "Route_Records": [],
    }


def resolve_sender_to_route_source_satellite(
    helper: ScenarioHelper,
    sender_type: str,
    sender_id: str,
) -> Dict[str, Any]:
    """将真实发送端解析为实际进入星间路由的起点卫星。"""
    if sender_type == "satellite":
        if sender_id not in helper.leo_satellite_map:
            raise ValueError("TIME_DELAY_SENDER_ID '{}' does not exist.".format(sender_id))
        return {
            "route_source_satellite": helper.leo_satellite_map[sender_id],
            "sender_to_route_source_satellite_distance_m": 0.0,
            "sender_extra_hop_count": 0,
        }

    if sender_type == "terminal":
        sender_terminal = helper.get_terminal_by_id(sender_id)
        if sender_terminal is None:
            raise ValueError("TIME_DELAY_SENDER_ID '{}' does not exist.".format(sender_id))

        serving_satellite_id = sender_terminal.get_serving_satellite_id()
        if serving_satellite_id is None:
            return {
                "route_source_satellite": None,
                "sender_to_route_source_satellite_distance_m": None,
                "sender_extra_hop_count": 0,
            }

        route_source_satellite = helper.get_satellite_by_id(serving_satellite_id)
        sender_to_route_source_satellite_distance_m = calc_distance_m(
            sender_terminal.get_position(),
            route_source_satellite.get_position(),
        )
        return {
            "route_source_satellite": route_source_satellite,
            "sender_to_route_source_satellite_distance_m": (
                sender_to_route_source_satellite_distance_m
            ),
            "sender_extra_hop_count": 1,
        }

    if sender_type == "ground_station":
        if sender_id not in helper.ground_station_map:
            raise ValueError("TIME_DELAY_SENDER_ID '{}' does not exist.".format(sender_id))

        sender_ground_station = helper.ground_station_map[sender_id]
        serving_satellite_id = sender_ground_station.get_serving_satellite_id()
        if serving_satellite_id is None:
            return {
                "route_source_satellite": None,
                "sender_to_route_source_satellite_distance_m": None,
                "sender_extra_hop_count": 0,
            }

        route_source_satellite = helper.get_satellite_by_id(serving_satellite_id)
        sender_to_route_source_satellite_distance_m = calc_distance_m(
            sender_ground_station.get_position(),
            route_source_satellite.get_position(),
        )
        return {
            "route_source_satellite": route_source_satellite,
            "sender_to_route_source_satellite_distance_m": (
                sender_to_route_source_satellite_distance_m
            ),
            "sender_extra_hop_count": 1,
        }

    raise NotImplementedError("Unsupported time-delay sender type: {}".format(sender_type))


def calculate_time_delay_from_route_source_satellite_to_terminal(
    helper: ScenarioHelper,
    route_source_satellite: Any,
    receiver_terminal: Any,
    light_speed_m_s: float,
    processing_delay_per_hop_s: float,
    sender_type: str = "satellite",
    sender_id: Any = None,
    receiver_type: str = "terminal",
    receiver_id: Any = None,
    sender_to_route_source_satellite_distance_m: float = 0.0,
) -> Dict[str, Any]:
    """
    计算单个仿真时刻下从发送卫星到接收终端的端到端传输时延。

    输入参数：
        helper
            - 数据类型：
                  ScenarioHelper
            - 含义：
                  场景辅助对象，用于访问当前仿真时间、卫星集合、地面站集合和终端对象。
            - 本函数使用的属性或接口：
                  helper.current_time
                  helper.ground_station_map
                  helper.leo_satellite_map
                  helper.get_satellite_by_id(satellite_id)

        source_satellite
            - 数据类型：
                  卫星对象
            - 含义：
                  发送卫星对象。当前版本要求其为 LEO 卫星。
            - 本函数使用的属性：
                  route_source_satellite.satellite_id
                  route_source_satellite.leo_subtype

        receiver_terminal
            - 数据类型：
                  终端对象
            - 含义：
                  接收端终端对象，要求当前时刻已经接入某颗服务卫星。
            - 本函数使用的接口：
                  receiver_terminal.get_terminal_id()
                  receiver_terminal.get_serving_satellite_id()

        light_speed_m_s
            - 数据类型：
                  float
            - 含义：
                  光速，单位为 m/s，用于计算传播时延。
            - 示例：
                  299792458.0

        processing_delay_per_hop_s
            - 数据类型：
                  float
            - 含义：
                  每跳处理时延，单位为 s。
            - 示例：
                  1.0

    输出参数：
        无。本函数不直接写文件，而是返回当前时刻的传输时延结果字典。

    返回值：
        time_delay_result
            - 数据类型：
                  dict[str, object]
            - 含义：
                  当前仿真时刻的传输时延分析结果，包含路径、距离、跳数和时延等字段。

    功能说明：
        1. 读取接收终端当前服务卫星 ID，并获取目标服务卫星对象；
        2. 判断发送卫星与目标服务卫星是否属于同一 LEO 子星座；
        3. 若不属于同一子星座，则直接抛出异常，不继续执行后续计算；
        4. 将发送卫星和目标服务卫星转换为原路由算法使用的数字编号；
        5. 调用星间路由函数计算从发送卫星到目标服务卫星的数字路径；
        6. 将数字路径反查为真实卫星 ID 路径；
        7. 调用 calculate_route_distance_m() 计算星间距离、星地距离和逐跳链路记录；
        8. 根据总传播距离计算传播时延；
        9. 根据传输跳数和每跳处理时延计算处理时延；
        10. 将传播时延和处理时延相加，得到总传输时延；
        11. 将当前时刻的路径、距离、跳数和时延等信息组织为结果字典返回。

    相关数据结构说明：
        time_delay_result
            - 数据类型：
                  dict[str, object]
            - 完整格式：
                  {
                      "Time": helper.current_time,
                      "Sender_Type": sender_type,
                      "Sender_ID": sender_id,
                      "Receiver_Type": receiver_type,
                      "Receiver_ID": receiver_terminal.get_terminal_id(),
                      "Route_Source_Satellite_ID": route_source_satellite.satellite_id,
                      "Receiver_Serving_Satellite_ID": target_satellite.satellite_id,
                      "Source_Route_ID": source_route_id,
                      "Target_Route_ID": target_route_id,
                      "Route_Path": route_path,
                      "Route_Satellite_ID_Path": satellite_id_path,
                      "Inter_Satellite_Route_Weight": shortest_path,
                      "Transmission_Hop_Count": transmission_hop_count,
                      "Sender_To_Route_Source_Satellite_Distance_m": (
                          sender_to_route_source_satellite_distance_m
                      ),
                      "Inter_Satellite_Distance_m": inter_satellite_distance_m,
                      "Satellite_To_Terminal_Distance_m": satellite_to_terminal_distance_m,
                      "Total_Distance_m": total_distance_m,
                      "Processing_Delay_Per_Hop_s": processing_delay_per_hop_s,
                      "Propagation_Delay_s": propagation_delay_s,
                      "Processing_Delay_s": processing_delay_s,
                      "Time_Delay_s": time_delay_s,
                      "Route_Records": route_records,
                  }
            - 关键字段说明：
                  "Transmission_Hop_Count" 取值为 len(route_records)，表示端到端总跳数；
                  该跳数既包含全部星间链路段，也包含最后一段“卫星到终端”链路段；
                  "Route_Records" 用于保留逐跳链路明细，仅在内存中保存，不直接导出到 CSV。

    当前版本约定：
        1. 当前仅支持“同一 LEO 子星座内部”的卫星发送端到终端接收端传输时延计算；
        2. 当前支持的 LEO 子星座类型为 "Polar" 和 "Tilted"；
        3. 若接收终端当前没有服务卫星，则抛出 RuntimeError；
        4. 若发送卫星与目标服务卫星不属于同一子星座，或子星座类型不受支持，
           则抛出 NotImplementedError。
    """
    serving_satellite_id = receiver_terminal.get_serving_satellite_id()
    if serving_satellite_id is None:
        raise RuntimeError(
            "Receiver terminal '{}' has no serving satellite at time {}.".format(
                receiver_terminal.get_terminal_id(),
                helper.current_time,
            )
        )

    target_satellite = helper.get_satellite_by_id(serving_satellite_id)
    route_source_subtype = getattr(route_source_satellite, "leo_subtype", None)
    target_subtype = getattr(target_satellite, "leo_subtype", None)

    if route_source_subtype != target_subtype:
        raise NotImplementedError(
            "Cross-constellation time-delay calculation is not supported in v1: "
            "{} -> {}".format(
                route_source_satellite.satellite_id,
                target_satellite.satellite_id,
            )
        )
    if route_source_subtype not in ("Polar", "Tilted"):
        raise NotImplementedError(
            "Unsupported LEO subtype: {}".format(route_source_subtype)
        )

    source_route_id = get_satellite_id(route_source_satellite)
    target_route_id = get_satellite_id(target_satellite)

    route_path, shortest_path = CalcSatelliteRoutePath(
        route_source_satellite,
        target_satellite,
        helper.ground_station_map,
        helper.leo_satellite_map,
    )

    route_id_to_satellite_id = {}
    for satellite in helper.leo_satellite_map.values():
        if satellite.leo_subtype == route_source_subtype:
            route_id = get_satellite_id(satellite)
            route_id_to_satellite_id[route_id] = satellite.satellite_id

    satellite_id_path = []
    for node_id in route_path:
        route_node_id = int(node_id)
        satellite_id = route_id_to_satellite_id[route_node_id]
        satellite_id_path.append(satellite_id)

    route_distance_result = calculate_route_distance_m(
        helper=helper,
        satellite_id_path=satellite_id_path,
        receiver_terminal=receiver_terminal,
    )
    inter_satellite_distance_m = route_distance_result[0]
    satellite_to_terminal_distance_m = route_distance_result[1]
    route_records = route_distance_result[2]

    total_distance_m = inter_satellite_distance_m + satellite_to_terminal_distance_m
    transmission_hop_count = len(route_records)
    propagation_delay_s = total_distance_m / light_speed_m_s
    processing_delay_s = transmission_hop_count * processing_delay_per_hop_s
    time_delay_s = propagation_delay_s + processing_delay_s

    if receiver_id is None:
        receiver_id = receiver_terminal.get_terminal_id()

    return {
        "Time": helper.current_time,
        "Sender_Type": sender_type,
        "Sender_ID": sender_id,
        "Receiver_Type": receiver_type,
        "Receiver_ID": receiver_id,
        "Route_Source_Satellite_ID": route_source_satellite.satellite_id,
        "Receiver_Serving_Satellite_ID": target_satellite.satellite_id,
        "Source_Route_ID": source_route_id,
        "Target_Route_ID": target_route_id,
        "Route_Path": route_path,
        "Route_Satellite_ID_Path": satellite_id_path,
        "Inter_Satellite_Route_Weight": shortest_path,
        "Transmission_Hop_Count": transmission_hop_count,
        "Sender_To_Route_Source_Satellite_Distance_m": (
            sender_to_route_source_satellite_distance_m
        ),
        "Inter_Satellite_Distance_m": inter_satellite_distance_m,
        "Satellite_To_Terminal_Distance_m": satellite_to_terminal_distance_m,
        "Total_Distance_m": total_distance_m,
        "Processing_Delay_Per_Hop_s": processing_delay_per_hop_s,
        "Propagation_Delay_s": propagation_delay_s,
        "Processing_Delay_s": processing_delay_s,
        "Time_Delay_s": time_delay_s,
        "Route_Records": route_records,
    }


def write_time_delay_records_to_csv(
    time_delay_records: List[Dict[str, Any]],
    csv_path: str,
) -> str:
    """
    将累计的传输时延结果写入 CSV 文件，并在目标文件被占用时自动输出备用文件。

    输入参数：
        time_delay_records
            - 数据类型：
                  list[dict[str, object]]
            - 含义：
                  全部仿真时刻累计得到的传输时延结果列表。
            - 列表元素说明：
                  每个元素对应一个仿真时刻的 time_delay_result。

        csv_path
            - 数据类型：
                  str
            - 含义：
                  目标 CSV 文件输出路径。
            - 示例：
                  "C:/Users/Administrator/Desktop/000/.../time_delay_records.csv"

    输出参数：
        无。本函数直接向磁盘写入 CSV 文件。

    返回值：
        written_csv_path
            - 数据类型：
                  str
            - 含义：
                  实际写出的 CSV 文件路径。
            - 返回规则：
                  若目标路径可正常写入，则返回原 csv_path；
                  若目标路径被占用，则返回自动生成的带时间戳备用路径。

    功能说明：
        1. 根据目标路径创建输出目录；
        2. 若 time_delay_records 为空，则创建一个空 CSV 文件；
        3. 若 time_delay_records 非空，则从第一条记录中提取字段名作为 CSV 表头；
        4. 在组织表头时主动过滤掉 Route_Records 字段；
        5. 逐条遍历 time_delay_records，将结果写入 CSV；
        6. 对列表和字典类型字段先转换为 JSON 字符串后再写入单元格；
        7. 若目标文件被其他程序占用导致写入失败，则自动生成备用文件名继续写出；
        8. 返回最终实际写出的 CSV 路径。

    相关数据结构说明：
        time_delay_records
            - 数据类型：
                  list[dict[str, object]]
            - 含义：
                  按仿真时间顺序累计保存的传输时延结果列表。

        fieldnames
            - 数据类型：
                  list[str]
            - 来源：
                  time_delay_records[0].keys()
            - 处理规则：
                  过滤掉 "Route_Records" 后作为 CSV 表头字段顺序。

        Route_Records
            - 数据类型：
                  list[dict[str, object]]
            - 含义：
                  逐跳链路明细，保留在内存结果中用于调试和路径分析。
            - 导出规则：
                  不作为 CSV 列导出。
    """
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)

    def write_to_path(target_csv_path: str) -> None:
        """
        向指定路径执行一次完整的传输时延 CSV 写入操作。

        输入参数：
            target_csv_path
                - 数据类型：
                      str
                - 含义：
                      当前实际尝试写入的 CSV 文件路径。

        输出参数：
            无。本内部函数直接写文件。

        返回值：
            None

        功能说明：
            1. 若 time_delay_records 为空，则创建空文件后直接返回；
            2. 若 time_delay_records 非空，则组织表头并逐条写入记录；
            3. Route_Records 字段在此处被过滤，不导出到 CSV。
        """
        if not time_delay_records:
            with open(target_csv_path, "w", newline="", encoding="utf-8-sig"):
                return

        fieldnames = []
        for fieldname in time_delay_records[0].keys():
            if fieldname != "Route_Records":
                fieldnames.append(fieldname)

        with open(target_csv_path, "w", newline="", encoding="utf-8-sig") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
            writer.writeheader()

            for record in time_delay_records:
                row = {}
                for key in fieldnames:
                    value = record[key]
                    if isinstance(value, (dict, list)):
                        row[key] = json.dumps(value, ensure_ascii=False)
                    else:
                        row[key] = value
                writer.writerow(row)

    try:
        write_to_path(csv_path)
        return csv_path
    except PermissionError:
        root, ext = os.path.splitext(csv_path)
        fallback_csv_path = "{}_{}{}".format(
            root,
            datetime.now().strftime("%Y%m%d_%H%M%S"),
            ext,
        )
        write_to_path(fallback_csv_path)
        print("Time-delay CSV target is locked; wrote fallback CSV:", fallback_csv_path)
        return fallback_csv_path


# =============================================================================
# 天线方向图评估脚本辅助函数
# 对应入口：Performance_Analysis/performance_antenna_pattern.py
# 本区域集中保存轨迹校验与读取、链路预算反推、散点构造和方向图导出函数。
# =============================================================================

OUTPUT_ANGLE_STEP_DEG = 1.0
OUTPUT_ANGLE_A_MAX_DEG = 180.0
TRAJECTORY_FILE_NAME_PATTERN = re.compile(
    r"^Flying_Terminal_(0|[1-9]\d*)\.csv$"
)


def calc_required_terminal_gain_dbi(
    required_cn0_db_hz,
    path_loss_db,
    effective_eirp_dbw,
    additional_loss_db=0.0,
):
    """
    反推满足目标 C/N0 所需的终端绝对接收增益。

    当前脚本中，目标 C/N0 由调用处直接传入。
    该输入值来自界面或配置，不在本函数内做额外换算。

    第一步，根据 channel.py 中的 C/N0 公式反推所需 G/T：
        Required_G/T
        = Target_C/N0
        - Effective_EIRP
        + Path_Loss
        + Additional_Loss
        + 10log10(k)

    第二步，使用 channel.py 中统一的系统噪声温度 290 K，
    将 Required G/T 转换为终端绝对接收增益：
        Required_Gain
        = Required_G/T + 10log10(290)

    合并后：
        Required_Gain
        = Target_C/N0
        - Effective_EIRP
        + Path_Loss
        + Additional_Loss
        + 10log10(k)
        + 10log10(290)

    本函数不读取终端配置页面中的最大 G/T，也不使用终端已有方向图。
    返回值可直接与绝对增益默认方向图比较，单位为 dBi。

    本函数属于天线方向图评估辅助函数，由入口脚本间接调用。
    """
    boltzmann_constant_db = 10.0 * math.log10(BOLTZMANN_CONSTANT_J_K)
    system_noise_temperature_dbk = (
        10.0 * math.log10(SYSTEM_NOISE_TEMPERATURE_K)
    )

    # 直接反推满足目标 C/N0 所需的绝对接收增益。
    # Required_Gain = Target_C/N0 - Effective_EIRP
    #                 + Path_Loss + Additional_Loss
    #                 + 10log10(k) + 10log10(290)
    required_gain_dbi = (
        float(required_cn0_db_hz)
        - float(effective_eirp_dbw)
        + float(path_loss_db)
        + float(additional_loss_db)
        + boltzmann_constant_db
        + system_noise_temperature_dbk
    )

    return required_gain_dbi


def validate_and_sort_trajectory_attitude_files(trajectory_attitude_files):
    """校验轨迹文件名和连续编号，并按终端编号排序。"""
    if not isinstance(trajectory_attitude_files, list) or not trajectory_attitude_files:
        raise ValueError("未导入终端轨迹与姿态 CSV 文件。")

    file_entries = []
    invalid_file_names = []
    for file_path in trajectory_attitude_files:
        file_name = os.path.basename(file_path)
        match = TRAJECTORY_FILE_NAME_PATTERN.fullmatch(file_name)
        if match is None:
            invalid_file_names.append(file_name)
            continue
        file_entries.append((int(match.group(1)), file_path))

    if invalid_file_names:
        raise ValueError(
            "轨迹与姿态文件必须严格命名为 "
            "Flying_Terminal_0.csv、Flying_Terminal_1.csv，依次类推。\n\n"
            "不符合要求的文件：\n{}".format("\n".join(invalid_file_names))
        )

    terminal_indexes = [item[0] for item in file_entries]
    duplicate_indexes = sorted(
        {
            terminal_index
            for terminal_index in terminal_indexes
            if terminal_indexes.count(terminal_index) > 1
        }
    )
    if duplicate_indexes:
        raise ValueError(
            "导入目录中存在重复的终端编号：{}。".format(
                ", ".join(str(index) for index in duplicate_indexes)
            )
        )

    file_entries.sort(key=lambda item: item[0])
    sorted_indexes = [item[0] for item in file_entries]
    expected_indexes = list(range(len(file_entries)))
    if sorted_indexes != expected_indexes:
        required_indexes = list(range(sorted_indexes[-1] + 1))
        missing_indexes = sorted(set(required_indexes) - set(sorted_indexes))
        raise ValueError(
            "终端文件编号必须从 0 开始并且连续。\n\n"
            "当前编号：{}\n"
            "缺少编号：{}".format(
                ", ".join(str(index) for index in sorted_indexes),
                ", ".join(str(index) for index in missing_indexes) or "无",
            )
        )

    return [file_path for _terminal_index, file_path in file_entries]


def load_trajectory_attitude_files(
    project_root,
    trajectory_attitude_files,
    simulation_duration_s,
    time_step_s,
):
    """
    按文件名中的终端编号读取多个轨迹与姿态 CSV 文件。

    功能描述：
        一个 CSV 文件代表一个飞行终端。
        文件名直接决定终端 ID：
            Flying_Terminal_0.csv -> Flying_Terminal_0
            Flying_Terminal_1.csv -> Flying_Terminal_1
            Flying_Terminal_2.csv -> Flying_Terminal_2

    输入参数：
        project_root:
            工程根目录路径。相对轨迹文件路径会以该目录为基准解析。
        trajectory_attitude_files:
            CSV 文件路径列表。
            每个元素是一个字符串路径。
        simulation_duration_s:
            仿真总时长，单位秒。
        time_step_s:
            仿真时间步长，单位秒。

    返回值：
        dict。
        key 是文件名对应的终端 ID。
        value 是该终端的文件路径和逐时刻记录。

    CSV 字段说明：
        T:
            可保留在文件中，但当前不用于定位数据行。
            与 analysis_main.py 的读取方式一致，CSV 第 0 条数据对应第 0 秒，
            第 1 条数据对应第 1 秒，依次类推。
        H:
            终端高度。
            本字段按 Output_Files/Position/Flying_Terminal 中的原系统口径直接读取，
            本脚本不再做额外单位换算。
        B:
            终端纬度，单位度。
        lambda:
            终端经度，单位度。
        phi:
            终端俯仰角 pitch，单位度。
            允许缺少或为空，缺少或为空时使用 0.0。
        psi:
            终端偏航角 yaw，单位度。
            允许缺少或为空，缺少或为空时使用 0.0。
        gamma:
            终端滚转角 roll，单位度。
            允许缺少或为空，缺少或为空时使用 0.0。
        A:
            终端发射方位角，单位度。
            允许缺少或为空。
            文件完全没有 A 列时使用 0.0。
            文件有 A 列但当前行为空时，沿用上一条有效 A；
            若此前也没有有效 A，则使用 0.0。

    实现流程：
        1. 检查是否已经导入文件；
        2. 校验文件名和连续编号，并按编号顺序读取 CSV；
        3. 检查必要字段 H、B、lambda 是否存在；
        4. 将空姿态字段按 0.0 处理；
        5. 按 CSV 数据行索引建立逐秒记录字典；
        6. 检查文件的数据行数是否覆盖仿真需要的全部时刻；
        7. 返回全部终端的轨迹与姿态数据。
    """
    trajectory_attitude_files = validate_and_sort_trajectory_attitude_files(
        trajectory_attitude_files
    )
    if float(time_step_s) <= 0.0:
        raise ValueError("仿真时间步长必须大于 0。")

    required_fieldnames = {"H", "B", "lambda"}
    trajectory_data_by_terminal = {}

    for file_path in trajectory_attitude_files:
        if not os.path.isabs(file_path):
            file_path = os.path.join(project_root, file_path)
        file_path = os.path.abspath(file_path)
        if not os.path.isfile(file_path):
            raise FileNotFoundError(
                "轨迹与姿态文件不存在：{}".format(file_path)
            )
        file_name = os.path.basename(file_path)
        terminal_id = os.path.splitext(file_name)[0]
        records_by_time = {}
        last_launch_azimuth_deg = 0.0

        with open(file_path, "r", newline="", encoding="utf-8-sig") as csv_file:
            reader = csv.DictReader(csv_file)
            fieldnames = set(reader.fieldnames or [])
            missing_fieldnames = required_fieldnames - fieldnames
            if missing_fieldnames:
                raise ValueError(
                    "文件 '{}' 缺少必要字段：{}".format(
                        file_name,
                        ", ".join(sorted(missing_fieldnames)),
                    )
                )

            for row_index, row in enumerate(reader):
                row_number = row_index + 2
                try:
                    altitude_m = float(row["H"])
                    latitude_deg = float(row["B"])
                    longitude_deg = float(row["lambda"])

                    pitch_text = (row.get("phi") or "").strip()
                    yaw_text = (row.get("psi") or "").strip()
                    roll_text = (row.get("gamma") or "").strip()
                    pitch_deg = 0.0 if pitch_text in (None, "") else float(pitch_text)
                    yaw_deg = 0.0 if yaw_text in (None, "") else float(yaw_text)
                    roll_deg = 0.0 if roll_text in (None, "") else float(roll_text)

                    launch_azimuth_text = (row.get("A") or "").strip()
                    if launch_azimuth_text != "":
                        last_launch_azimuth_deg = float(launch_azimuth_text)
                    launch_azimuth_deg = last_launch_azimuth_deg
                except (TypeError, ValueError):
                    raise ValueError(
                        "文件 '{}' 第 {} 行包含无法转换为数值的数据。".format(
                            file_name,
                            row_number,
                        )
                    )

                records_by_time[row_index] = {
                    "time_s": float(row_index),
                    "altitude_m": altitude_m,
                    "latitude_deg": latitude_deg,
                    "longitude_deg": longitude_deg,
                    "pitch_deg": pitch_deg,
                    "yaw_deg": yaw_deg,
                    "roll_deg": roll_deg,
                    "launch_azimuth_deg": launch_azimuth_deg,
                }

        step_index = 0
        while step_index * float(time_step_s) < float(simulation_duration_s):
            target_time_s = int(step_index * float(time_step_s))
            if target_time_s not in records_by_time:
                raise ValueError(
                    "文件 '{}' 缺少第 {} 秒对应的数据行。"
                    "当前仿真时长为 {} 秒，时间步长为 {} 秒。".format(
                        file_name,
                        target_time_s,
                        simulation_duration_s,
                        time_step_s,
                    )
                )
            step_index += 1

        first_record = records_by_time.get(0)
        if first_record is None:
            raise ValueError(
                "文件 '{}' 缺少第 0 秒数据，无法初始化发射点经纬度。".format(
                    file_name
                )
            )
        trajectory_data_by_terminal[terminal_id] = {
            "file_name": file_name,
            "file_path": file_path,
            "launch_point_longitude_deg": first_record["longitude_deg"],
            "launch_point_latitude_deg": first_record["latitude_deg"],
            "records_by_time": records_by_time,
        }

    return trajectory_data_by_terminal


def build_current_step_antenna_pattern_record(
    helper,
    target_terminal,
    required_cn0_db_hz,
    additional_loss_db,
):
    """
    构造当前仿真时刻的一条天线方向图原始散点记录。

    功能描述：
        本函数用于在单个仿真时刻读取目标终端的当前状态，
        并反推当前方向满足业务要求所需的绝对接收增益。

    输入参数：
        helper:
            ScenarioHelper 对象。
            用于访问当前仿真时间、卫星对象和波束对象。
        target_terminal:
            目标终端对象。
            用于读取终端编号、当前位置、姿态和当前服务关系。
        required_cn0_db_hz:
            天线方向图评估输入的 C/N0 门限，单位 dB。
            本参数由界面或配置直接输入。
        additional_loss_db:
            附加损耗，单位 dB。

    返回值：
        dict 或 None。
        若当前时刻可以形成有效样本，则返回一条原始散点记录；
        若当前时刻没有服务关系，则返回 None。

    实现流程：
        1. 读取目标终端当前服务卫星和服务下行发射波束；
        2. 获取服务卫星对象和服务波束对象；
        3. 调用主链路预算使用的原函数，按当前服务系统调整服务 Tx 波束指向；
        4. 读取终端位置、卫星位置和终端姿态；
        5. 若姿态字段不完整，则使用零姿态兜底；
        6. 读取发射方位角和第 0 秒发射点经纬度，
           并使用默认零安装姿态作为待输出方向图坐标系；
        7. 完成 LLH -> ECEF -> 发射坐标系 -> 本体坐标系 -> 天线坐标系的转系；
        8. 按主链路 pattern 查表口径，把原始 angle_a/angle_b 转换为
           Angle_A_for_Pattern/Angle_B_for_Pattern；
        9. 读取链路预算所需的频率、EIRP 和距离参数；
        10. 读取界面或配置输入的 C/N0 门限；
        11. 反推 Required_Gain_dBi；
        12. 组织当前时刻原始散点记录并返回。

    重要说明：
        本函数不使用默认方向图计算链路质量。
        本函数不使用终端已有接收天线模型选择第几套天线。
        本函数不读取界面或终端模板中的最大 G/T。
        本函数使用链路预算模块统一的 290 K 系统噪声温度，
        直接计算当前时刻满足目标 C/N0 所需的绝对 Required Gain。
        默认绝对增益方向图只在仿真结束后的导出函数中参与对比和修正。
        返回记录中只保存最终用于方向图查表和输出的
        Angle_A_for_Pattern_deg/Angle_B_for_Pattern_deg。
        Angle_A_for_Pattern_deg 的范围为 0~180 度，天线主轴对应 90 度；
        Angle_B_for_Pattern_deg 的范围为 0~360 度，不包含重复的 360 度。
    """
    terminal_id = target_terminal.get_terminal_id()
    serving_satellite_id = target_terminal.get_serving_satellite_id()
    serving_tx_beam_id = target_terminal.get_serving_downlink_tx_beam_id()

    if serving_satellite_id is None or serving_tx_beam_id is None:
        return None

    tx_satellite = helper.get_satellite_by_id(serving_satellite_id)
    tx_beam = helper.get_tx_beam_by_satellite_and_beam_id(
        serving_satellite_id,
        serving_tx_beam_id,
    )

    # 与 analysis_main.py 的下行链路预算保持相同顺序：
    # 先按服务卫星所属系统调整当前业务 Tx 波束的指向，再立即计算当前终端。
    # 原函数内部会把 tracking_deviation_deg 生成的跟踪偏差写入 coverage_center。
    # 对 GEO 抛物面天线而言，coverage_center 决定抛物面主轴方向，
    # 后续 calc_beam_tx_gain_db() 会据此计算当前链路方向的离轴增益。
    helper.adjust_terminal_beam_pointing_before_snr(
        terminal=target_terminal,
        satellite=tx_satellite,
        beam=tx_beam,
        beam_type="service",
        beam_direction="tx",
    )

    terminal_position = target_terminal.get_position()
    satellite_position = tx_satellite.get_position()

    attitude = target_terminal.get_attitude()
    if not isinstance(attitude, dict):
        attitude = {}

    yaw_deg = attitude.get("yaw_deg")
    pitch_deg = attitude.get("pitch_deg")
    roll_deg = attitude.get("roll_deg")
    yaw_deg = 0.0 if yaw_deg is None else float(yaw_deg)
    pitch_deg = 0.0 if pitch_deg is None else float(pitch_deg)
    roll_deg = 0.0 if roll_deg is None else float(roll_deg)

    terminal_attitude = {
        "yaw_deg": yaw_deg,
        "pitch_deg": pitch_deg,
        "roll_deg": roll_deg,
    }

    launch_azimuth_deg = target_terminal.get_launch_azimuth_deg()
    launch_azimuth_deg = 0.0 if launch_azimuth_deg is None else float(launch_azimuth_deg)
    launch_point_longitude_deg = target_terminal.get_launch_point_longitude_deg()
    launch_point_latitude_deg = target_terminal.get_launch_point_latitude_deg()
    if launch_point_longitude_deg is None or launch_point_latitude_deg is None:
        raise ValueError(
            "终端 {} 缺少发射点经纬度，无法完成方向角转系。".format(
                terminal_id
            )
        )
    launch_point_longitude_deg = float(launch_point_longitude_deg)
    launch_point_latitude_deg = float(launch_point_latitude_deg)

    # 距离直接由当前服务卫星位置和当前终端位置计算。
    # 这样可以避免终端对象中缓存的距离没有及时更新。
    distance_m = calc_distance_m(satellite_position, terminal_position)
    distance_m = float(distance_m)

    downlink_frequency_hz = float(tx_beam.get_downlink_frequency_hz())
    max_eirp_dbw = float(tx_beam.get_max_eirp_dbw())

    # 服务波束覆盖中心已经在主循环中通过 ScenarioHelper 刷新。
    # 当 analysis_config.tracking_deviation_deg 不为 0 时，
    # 该覆盖中心会包含跟踪误差产生的经纬度偏差。
    get_coverage_center = getattr(tx_beam, "get_coverage_center", None)
    if callable(get_coverage_center):
        beam_coverage_center = get_coverage_center()
    else:
        beam_coverage_center = {}
    if not isinstance(beam_coverage_center, dict):
        beam_coverage_center = {}

    beam_coverage_longitude_deg = beam_coverage_center.get("longitude_deg")
    beam_coverage_latitude_deg = beam_coverage_center.get("latitude_deg")
    beam_coverage_altitude_m = beam_coverage_center.get("altitude_m")

    tracking_longitude_deviation_deg = None
    tracking_latitude_deviation_deg = None
    if beam_coverage_longitude_deg is not None:
        tracking_longitude_deviation_deg = (
            float(beam_coverage_longitude_deg)
            - float(terminal_position.get("longitude_deg"))
        )
    if beam_coverage_latitude_deg is not None:
        tracking_latitude_deviation_deg = (
            float(beam_coverage_latitude_deg)
            - float(terminal_position.get("latitude_deg"))
        )

    tx_antenna_peak_gain_db = _get_satellite_tx_beam_reference_peak_gain_db(
        tx_satellite=tx_satellite,
        tx_beam=tx_beam,
    )
    tx_gain_calculation_mode = _resolve_satellite_gain_calculation_mode(
        satellite=tx_satellite,
        beam=tx_beam,
        link_direction="downlink",
    )
    tx_gain_db = calc_beam_tx_gain_db(
        tx_beam=tx_beam,
        tx_satellite=tx_satellite,
        rx_terminal=target_terminal,
    )

    # 与主链路预算保持一致，将不同来源的发射增益统一到参考峰值基准。
    if tx_gain_calculation_mode == "parameter":
        tx_antenna_model = tx_beam.get_tx_antenna_model()
        tx_array_peak_gain_db = tx_antenna_model.get_peak_gain_db()
        tx_gain_db = tx_gain_db - (
            float(tx_array_peak_gain_db) - float(tx_antenna_peak_gain_db)
        )
    elif tx_gain_calculation_mode == "pattern":
        tx_gain_db = float(tx_gain_db) + float(tx_antenna_peak_gain_db)

    effective_eirp_dbw = calc_effective_eirp_dbw(
        max_eirp_dbw=max_eirp_dbw,
        tx_gain_db=tx_gain_db,
        tx_antenna_peak_gain_db=tx_antenna_peak_gain_db,
    )
    path_loss_db = calc_free_space_path_loss_db(distance_m, downlink_frequency_hz)

    # 当前要输出的是终端所需方向图，不再选择终端已有第几套接收天线。
    # 因此这里使用零安装姿态作为待输出方向图的默认坐标系。
    antenna_yaw_deg = 0.0
    antenna_pitch_deg = 0.0
    antenna_roll_deg = 0.0
    antenna_attitude = {
        "yaw_deg": antenna_yaw_deg,
        "pitch_deg": antenna_pitch_deg,
        "roll_deg": antenna_roll_deg,
    }

    raw_angle_a_rad, raw_angle_b_rad, _, _ = calc_terminal_lcs_angle(
        satellite_position,
        terminal_position,
        launch_azimuth_deg,
        launch_point_longitude_deg,
        launch_point_latitude_deg,
        terminal_attitude,
        antenna_attitude,
    )

    # calc_terminal_lcs_angle() 已经完成：
    # LLH -> ECEF -> 终端发射坐标系 -> 终端本体坐标系 -> 终端天线坐标系。
    # 这里不做逆变换，只把原始 angle_a/angle_b 转成主链路 pattern 文件的坐标表达。
    #
    # 该转换与 calc_terminal_pattern_gain_db() 查表前使用的代码保持一致：
    # 1. 先把原始 angle_a 转成相对天线面板 X-Z 平面的俯仰量；
    # 2. 再根据方向向量的 X 分量，把该角扩展到 0~180 度；
    # 3. 原始 angle_b 只做 0~360 度归一化。
    #
    # 当方向正对天线主轴时，raw_angle_a_rad = 0，
    # 所以 Angle_A_for_Pattern = |90° - 0°| = 90°。
    angle_a_elevation_rad = abs(0.5 * math.pi - raw_angle_a_rad)
    angle_b_x_component = (
        math.sin(raw_angle_a_rad) * math.sin(raw_angle_b_rad)
    )
    if angle_b_x_component < 0.0:
        angle_a_for_pattern_rad = math.pi - angle_a_elevation_rad
    else:
        angle_a_for_pattern_rad = angle_a_elevation_rad

    angle_b_for_pattern_rad = raw_angle_b_rad
    if angle_b_for_pattern_rad < 0.0:
        angle_b_for_pattern_rad += 2.0 * math.pi

    angle_a_for_pattern_deg = math.degrees(angle_a_for_pattern_rad)
    angle_b_for_pattern_deg = math.degrees(angle_b_for_pattern_rad) % 360.0

    required_cn0_db_hz = float(required_cn0_db_hz)

    # 逐时刻直接反推满足目标 C/N0 所需的绝对接收增益。
    # 本计算不读取界面或终端模板中的最大 G/T，
    # 而是使用 channel.py 统一定义的 290 K 系统噪声温度。
    #
    # 公式一：
    # Required_G/T = Target_C/N0 - Effective_EIRP
    #                + Path_Loss + Additional_Loss + 10log10(k)
    #
    # 公式二：
    # Required_Gain = Required_G/T + 10log10(290)
    #
    # 合并公式：
    # Required_Gain = Target_C/N0 - Effective_EIRP
    #                 + Path_Loss + Additional_Loss
    #                 + 10log10(k) + 10log10(290)
    #
    # 结果单位为 dBi，可直接与绝对增益默认方向图逐方向比较。
    required_gain_dbi = calc_required_terminal_gain_dbi(
        required_cn0_db_hz=required_cn0_db_hz,
        path_loss_db=path_loss_db,
        effective_eirp_dbw=effective_eirp_dbw,
        additional_loss_db=additional_loss_db,
    )

    return {
        "Time": helper.current_time,
        "Terminal_ID": terminal_id,
        "Serving_Satellite_ID": serving_satellite_id,
        "Serving_Downlink_Tx_Beam_ID": serving_tx_beam_id,
        "Terminal_Longitude_deg": terminal_position.get("longitude_deg"),
        "Terminal_Latitude_deg": terminal_position.get("latitude_deg"),
        "Terminal_Altitude_m": terminal_position.get("altitude_m"),
        "Beam_Coverage_Longitude_deg": beam_coverage_longitude_deg,
        "Beam_Coverage_Latitude_deg": beam_coverage_latitude_deg,
        "Beam_Coverage_Altitude_m": beam_coverage_altitude_m,
        "Tracking_Longitude_Deviation_deg": tracking_longitude_deviation_deg,
        "Tracking_Latitude_Deviation_deg": tracking_latitude_deviation_deg,
        "Yaw_deg": yaw_deg,
        "Pitch_deg": pitch_deg,
        "Roll_deg": roll_deg,
        "Launch_Azimuth_deg": launch_azimuth_deg,
        "Launch_Point_Longitude_deg": launch_point_longitude_deg,
        "Launch_Point_Latitude_deg": launch_point_latitude_deg,
        "Antenna_Yaw_deg": antenna_yaw_deg,
        "Antenna_Pitch_deg": antenna_pitch_deg,
        "Antenna_Roll_deg": antenna_roll_deg,
        "Distance_m": distance_m,
        "Downlink_Frequency_Hz": downlink_frequency_hz,
        "Max_EIRP_dBW": max_eirp_dbw,
        "Tx_Gain_dB": tx_gain_db,
        "Effective_EIRP_dBW": effective_eirp_dbw,
        "Path_Loss_dB": path_loss_db,
        "Additional_Loss_dB": float(additional_loss_db),
        "Required_C_N0": required_cn0_db_hz,
        "Angle_A_for_Pattern_deg": angle_a_for_pattern_deg,
        "Angle_B_for_Pattern_deg": angle_b_for_pattern_deg,
        "Required_Gain_dBi": required_gain_dbi,
    }


def export_antenna_pattern_from_records(
    project_root,
    target_terminal,
    records,
    default_pattern_csv_path,
    output_angle_step_deg,
):
    """
    导出原始散点和修正后的天线方向图。

    功能描述：
        本函数在仿真结束后统一处理全部原始散点。
        它先导出逐时刻 Required Gain 绝对增益散点，
        再读取绝对增益默认方向图，并逐方向计算默认图的增益不足量。
        最终取全部有效散点中的最大不足量，统一提高整张默认方向图。

    输入参数：
        project_root:
            工程根目录路径。
            用于定位输出目录。
        target_terminal:
            目标终端对象。
            用于读取终端编号，并作为输出文件命名依据。
        records:
            仿真过程中累计得到的原始散点记录列表。
            每条记录保存当前方向所需的绝对 Required Gain。
        default_pattern_csv_path:
            默认天线方向图 CSV 文件路径。
            默认方向图的 Angle A 和 Angle B 间隔必须与输出间隔一致。
            第一行保存 Angle B 坐标，第一列保存 Angle A 坐标；
            单元格是对应方向的绝对增益值，单位 dBi。
        output_angle_step_deg:
            最终方向图 Angle A 和 Angle B 的输出间隔，单位度。
            当前只支持 1.0 度或 0.5 度。

    返回值：
        dict。
        返回导出文件路径、散点数量、统一修正量和方向图峰值等信息。

    实现流程：
        1. 创建原始散点目录和最终分析结果目录；
        2. 将 Required_Gain_dBi 原始散点写入 CSV；
        3. 读取绝对增益默认方向图矩阵；
        4. 检查默认图坐标、输出间隔和 A=90 度主轴峰值规则；
        5. 只保留 Angle A=0..180 范围内的散点；
        6. 对重复方向点进行合并，同一方向保留更大的 Required_Gain_dBi；
        7. 在每个散点最近的输出网格上计算增益不足量：
           Deficit = Required_Gain - Default_Gain；
        8. 取全部正不足量中的最大值：
           Uniform_Correction = max(0, all Deficit)；
        9. 整张默认方向图统一增加该修正量：
           Output_Gain = Default_Gain + Uniform_Correction；
        10. 输出修正后的绝对增益方向图矩阵 CSV。

    重要说明：
        本函数不再检查“默认方向图峰值必须为 0 dB”。
        本函数不再进行 Required G/T 相对归一化，也不再使用线性散点插值。
        统一增加同一个 dB 数不会改变默认方向图的主瓣、旁瓣、零陷和峰值位置。
        输出方向图不会降低默认方向图中的任何绝对增益值。
        每个有效散点最近的输出网格都不低于 Required_Gain_dBi。
        默认方向图不做重采样或插值。
    """
    terminal_id = target_terminal.get_terminal_id()
    output_dir = os.path.join(project_root, "Output_Files", "Antenna_Pattern")
    raw_samples_dir = os.path.join(output_dir, "Raw_Samples")
    analysis_results_dir = os.path.join(output_dir, "Analysis_Results")
    os.makedirs(raw_samples_dir, exist_ok=True)
    os.makedirs(analysis_results_dir, exist_ok=True)

    raw_csv_path = os.path.join(
        raw_samples_dir,
        terminal_id + "_raw_samples.csv",
    )
    if math.isclose(output_angle_step_deg, 1.0):
        step_name = "1deg"
    else:
        step_name = "0p5deg"
    pattern_csv_path = os.path.join(
        analysis_results_dir,
        "{}_{}_antenna_pattern.csv".format(terminal_id, step_name),
    )
    old_pattern_file_names = [
        terminal_id + "_antenna_pattern.csv",
        terminal_id + "_1deg_antenna_pattern.csv",
        terminal_id + "_0p5deg_antenna_pattern.csv",
    ]
    for old_pattern_file_name in old_pattern_file_names:
        old_pattern_csv_path = os.path.join(
            analysis_results_dir,
            old_pattern_file_name,
        )
        if os.path.isfile(old_pattern_csv_path):
            os.remove(old_pattern_csv_path)

    if not records:
        raise ValueError("终端 {} 没有可导出的天线方向图散点。".format(terminal_id))

    raw_fieldnames = [
        "Time",
        "Terminal_ID",
        "Serving_Satellite_ID",
        "Serving_Downlink_Tx_Beam_ID",
        "Terminal_Longitude_deg",
        "Terminal_Latitude_deg",
        "Terminal_Altitude_m",
        "Beam_Coverage_Longitude_deg",
        "Beam_Coverage_Latitude_deg",
        "Beam_Coverage_Altitude_m",
        "Tracking_Longitude_Deviation_deg",
        "Tracking_Latitude_Deviation_deg",
        "Yaw_deg",
        "Pitch_deg",
        "Roll_deg",
        "Launch_Azimuth_deg",
        "Launch_Point_Longitude_deg",
        "Launch_Point_Latitude_deg",
        "Antenna_Yaw_deg",
        "Antenna_Pitch_deg",
        "Antenna_Roll_deg",
        "Distance_m",
        "Downlink_Frequency_Hz",
        "Max_EIRP_dBW",
        "Tx_Gain_dB",
        "Effective_EIRP_dBW",
        "Path_Loss_dB",
        "Additional_Loss_dB",
        "Required_C_N0",
        "Angle_A_for_Pattern_deg",
        "Angle_B_for_Pattern_deg",
        "Required_Gain_dBi",
    ]

    with open(raw_csv_path, "w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=raw_fieldnames)
        writer.writeheader()
        for record in records:
            writer.writerow(record)

    with open(default_pattern_csv_path, "r", newline="", encoding="utf-8-sig") as csv_file:
        matrix_rows = list(csv.reader(csv_file))

    if not matrix_rows:
        raise ValueError("默认天线方向图 CSV 为空。")

    angle_a_count = (
        int(round(OUTPUT_ANGLE_A_MAX_DEG / output_angle_step_deg)) + 1
    )
    angle_b_count = int(round(360.0 / output_angle_step_deg))
    angle_a_values = (
        np.arange(angle_a_count, dtype=float) * output_angle_step_deg
    )
    angle_b_values = (
        np.arange(angle_b_count, dtype=float) * output_angle_step_deg
    )

    if len(matrix_rows) != angle_a_count + 1:
        raise ValueError("默认天线方向图的 Angle A 行数与输出间隔不一致。")

    header = matrix_rows[0]
    if len(header) != angle_b_count + 1:
        raise ValueError("默认天线方向图的 Angle B 列数与输出间隔不一致。")

    file_angle_b_values = np.array(
        [float(value) for value in header[1:]],
        dtype=float,
    )
    if not np.allclose(
        file_angle_b_values,
        angle_b_values,
        atol=1e-9,
        rtol=0.0,
    ):
        raise ValueError("默认天线方向图的 Angle B 坐标与输出间隔不一致。")

    default_grid_values = np.zeros(
        (angle_a_count, angle_b_count),
        dtype=float,
    )
    for angle_a_index, row in enumerate(matrix_rows[1:]):
        if len(row) != angle_b_count + 1:
            raise ValueError("默认天线方向图存在列数不正确的数据行。")

        file_angle_a = float(row[0])
        if not math.isclose(
            file_angle_a,
            float(angle_a_values[angle_a_index]),
            abs_tol=1e-9,
        ):
            raise ValueError("默认天线方向图的 Angle A 坐标与输出间隔不一致。")

        default_grid_values[angle_a_index, :] = np.array(
            [float(value) for value in row[1:]],
            dtype=float,
        )

    if not np.all(np.isfinite(default_grid_values)):
        raise ValueError("默认绝对增益方向图中存在无效数值。")

    # 当前 Angle A 定义中，A=90 度表示天线主轴方向。
    # 默认绝对增益方向图的全局最大值必须出现在 A=90 度这一行。
    default_peak_gain_dbi = float(np.max(default_grid_values))
    main_axis_index = int(round(90.0 / output_angle_step_deg))
    main_axis_peak_gain_dbi = float(
        np.max(default_grid_values[main_axis_index, :])
    )
    if not math.isclose(
        main_axis_peak_gain_dbi,
        default_peak_gain_dbi,
        abs_tol=1e-6,
    ):
        raise ValueError(
            "默认绝对增益方向图的最大增益必须位于 Angle A=90 度，"
            "当前全局峰值为 {:.6f} dBi，A=90 度行峰值为 {:.6f} dBi。".format(
                default_peak_gain_dbi,
                main_axis_peak_gain_dbi,
            )
        )

    out_of_range_record_count = 0
    merged_records = {}
    for record in records:
        try:
            angle_a = float(record["Angle_A_for_Pattern_deg"])
            angle_b = float(record["Angle_B_for_Pattern_deg"]) % 360.0
            required_gain_dbi = float(record["Required_Gain_dBi"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("原始散点中存在无法读取的方向角或 Required Gain。")

        if not all(
            math.isfinite(value)
            for value in (angle_a, angle_b, required_gain_dbi)
        ):
            raise ValueError("原始散点中存在无效的方向角或 Required Gain。")

        if angle_a < 0.0 or angle_a > OUTPUT_ANGLE_A_MAX_DEG:
            out_of_range_record_count += 1
            continue

        key = (round(angle_a, 6), round(angle_b, 6))
        if key not in merged_records:
            merged_records[key] = {
                "angle_a": angle_a,
                "angle_b": angle_b,
                "required_gain_dbi": required_gain_dbi,
            }
            continue

        if required_gain_dbi > merged_records[key]["required_gain_dbi"]:
            merged_records[key]["required_gain_dbi"] = required_gain_dbi

    # 对每个有效方向点，比较所需绝对增益与默认图最近网格的绝对增益。
    # 只记录大于 0 的不足量；默认图已经满足需求时不需要修正。
    correction_samples = []
    for item in merged_records.values():
        angle_a_index = int(
            round(item["angle_a"] / output_angle_step_deg)
        )
        angle_b_index = (
            int(round(item["angle_b"] / output_angle_step_deg))
            % angle_b_count
        )
        default_gain = default_grid_values[angle_a_index, angle_b_index]
        deficit_db = item["required_gain_dbi"] - default_gain
        if deficit_db > 0.0:
            correction_samples.append({
                "angle_a": item["angle_a"],
                "angle_b": item["angle_b"],
                "required_gain_dbi": item["required_gain_dbi"],
                "default_gain_dbi": float(default_gain),
                "deficit_db": float(deficit_db),
            })

    # 取所有方向中最大的增益不足量，并把整张默认图统一提高该数值。
    #
    # Uniform_Correction = max(0, all Deficit)
    # Output_Gain(A, B) = Default_Gain(A, B) + Uniform_Correction
    #
    # 因为每个网格增加的是同一个 dB 数，所以不会产生局部尖刺，
    # 也不会改变默认图的主瓣、旁瓣、零陷或 A=90 度峰值位置。
    uniform_correction_db = 0.0
    if correction_samples:
        uniform_correction_db = max(
            sample["deficit_db"] for sample in correction_samples
        )
    corrected_grid_values = default_grid_values + uniform_correction_db

    modified_grid_count = int(
        np.count_nonzero(
            np.abs(corrected_grid_values - default_grid_values) > 1e-9
        )
    )

    with open(pattern_csv_path, "w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(
            ["angle_A/angle_B"]
            + [
                "{:g}".format(angle_b_deg)
                for angle_b_deg in angle_b_values
            ]
        )
        for angle_a_index, angle_a_deg in enumerate(angle_a_values):
            row = ["{:g}".format(angle_a_deg)]
            for angle_b_index in range(angle_b_count):
                row.append(
                    "{:.6f}".format(
                        corrected_grid_values[
                            angle_a_index,
                            angle_b_index,
                        ]
                    )
                )
            writer.writerow(row)

    return {
        "raw_csv_path": raw_csv_path,
        "pattern_csv_path": pattern_csv_path,
        "raw_record_count": len(records),
        "out_of_range_record_count": out_of_range_record_count,
        "valid_direction_count": len(merged_records),
        "correction_sample_count": len(correction_samples),
        "modified_grid_count": modified_grid_count,
        "uniform_correction_db": uniform_correction_db,
        "default_peak_gain_dbi": default_peak_gain_dbi,
        "output_peak_gain_dbi": (
            default_peak_gain_dbi + uniform_correction_db
        ),
    }


# =============================================================================
# 链路质量评估脚本辅助函数
# 对应入口：Performance_Analysis/performance_quality.py
# 本区域集中保存配置映射、逐时刻质量记录、批量导出和服务时间线统计函数。
# =============================================================================

# todo start: stk - 链路质量单程传播时延
def calculate_one_way_propagation_delay_ms(distance_m):
    """根据星地斜距计算单程自由空间传播时延，返回值单位为毫秒。"""
    if distance_m is None:
        return None

    try:
        normalized_distance_m = float(distance_m)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(normalized_distance_m) or normalized_distance_m < 0.0:
        return None

    return normalized_distance_m / LIGHT_SPEED_M_S * 1000.0
# todo end: stk - 链路质量单程传播时延


QUALITY_FIELDNAMES = [
    "Time",
    "Downlink_Service_C_N0_dB_Hz",
    "Downlink_Signaling_C_N0_dB_Hz",
    "Uplink_Service_C_N0_dB_Hz",
    "Uplink_Signaling_C_N0_dB_Hz",
    "Serving_Satellite_ID",
    "Serving_Downlink_Tx_Beam_ID",
    "Serving_Downlink_Signaling_Tx_Beam_ID",
    "Serving_Uplink_Rx_Beam_ID",
    "Serving_Uplink_Signaling_Rx_Beam_ID",
    "Distance",
    # todo start: stk - 链路质量单程传播时延
    "Propagation_Delay_ms",
    # todo end: stk - 链路质量单程传播时延
    "Elevation",
    "Downlink_Service_Demodulation_Threshold_dB",
    "Downlink_Signaling_Demodulation_Threshold_dB",
    "Uplink_Service_Demodulation_Threshold_dB",
    "Uplink_Signaling_Demodulation_Threshold_dB",
    "Downlink_Service_Selected_Information_Rate_bps",
    "Downlink_Signaling_Selected_Information_Rate_bps",
    "Uplink_Service_Selected_Information_Rate_bps",
    "Uplink_Signaling_Selected_Information_Rate_bps",
    "Downlink_Service_Selected_Eb_N0_dB",
    "Downlink_Signaling_Selected_Eb_N0_dB",
    "Uplink_Service_Selected_Eb_N0_dB",
    "Uplink_Signaling_Selected_Eb_N0_dB",
    "Downlink_Service_Link_System_Type",
    "Downlink_Signaling_Link_System_Type",
    "Uplink_Service_Link_System_Type",
    "Uplink_Signaling_Link_System_Type",
    "Downlink_Link_Margin",
    "Downlink_Signaling_Link_Margin",
    "Uplink_Link_Margin",
    "Uplink_Signaling_Link_Margin",
    "Is_Downlink_Link_Available",
    "Is_Downlink_Signaling_Link_Available",
    "Is_Uplink_Link_Available",
    "Is_Uplink_Signaling_Link_Available",
    "Uplink_Service_Rate_bps",
    "Downlink_Service_Rate_bps",
    "Uplink_Signaling_Rate_bps",
    "Downlink_Signaling_Rate_bps",
    "Uplink_Service_Modulation",
    "Downlink_Service_Modulation",
    "Uplink_Signaling_Modulation",
    "Downlink_Signaling_Modulation",
    "Uplink_Service_Allocated_Bandwidth_Hz",
    "Uplink_Service_Bandwidth_Failure_Reason",
    "Downlink_Service_Allocated_Bandwidth_Hz",
    "Downlink_Service_Bandwidth_Failure_Reason",
    "Uplink_Signaling_Allocated_Bandwidth_Hz",
    "Uplink_Signaling_Bandwidth_Failure_Reason",
    "Downlink_Signaling_Allocated_Bandwidth_Hz",
    "Downlink_Signaling_Bandwidth_Failure_Reason",
    "Uplink_Service_Selected_Modulation",
    "Uplink_Service_Selected_Coding",
    "Uplink_Service_BER",
    "Uplink_Service_BER_Failure_Reason",
    "Downlink_Service_Selected_Modulation",
    "Downlink_Service_Selected_Coding",
    "Downlink_Service_BER",
    "Downlink_Service_BER_Failure_Reason",
    "Uplink_Signaling_Selected_Modulation",
    "Uplink_Signaling_Selected_Coding",
    "Uplink_Signaling_BER",
    "Uplink_Signaling_BER_Failure_Reason",
    "Downlink_Signaling_Selected_Modulation",
    "Downlink_Signaling_Selected_Coding",
    "Downlink_Signaling_BER",
    "Downlink_Signaling_BER_Failure_Reason",
]

LINK_SERVICE_TIMELINE_FIELDNAMES = [
    "Simulation_Start_Time",
    "Simulation_End_Time",
    "Terminal_Type",
    "Terminal_ID",
    "Segment_ID",
    "Link_Status",
    "Start_Time",
    "End_Time",
    "Duration",
    "Serving_Satellite_ID",
    "Serving_Downlink_Tx_Beam_ID",
    "Serving_Uplink_Rx_Beam_ID",
    "Change_Type",
    "Signaling_Downlink_Tx_Beam_ID",
    "Signaling_Uplink_Rx_Beam_ID",
]


def apply_link_quality_bandwidth_demand_from_analysis_config(helper, config_module):
    """
    将公共分析配置中的四类链路需求复制到本次链路质量评估的终端对象。

    本函数只读取 config_module.DEFAULT_TERMINAL_BANDWIDTH_DEMAND_MAP，
    不修改配置模块，也不写回 Config/analysis_config.py。公共带宽分配随后
    继续通过终端的 get_required_rate_bps()/get_modulation()/get_coding()
    接口读取这些值。
    """
    demand_map = getattr(
        config_module,
        "DEFAULT_TERMINAL_BANDWIDTH_DEMAND_MAP",
        None,
    )
    if not isinstance(demand_map, dict):
        raise TypeError(
            "analysis_config.DEFAULT_TERMINAL_BANDWIDTH_DEMAND_MAP must be a dict."
        )

    normalized_demands = {}
    for link_type in bandwidth_allocation.LINK_STAGE_ORDER:
        link_demand = demand_map.get(link_type)
        if not isinstance(link_demand, dict):
            raise ValueError(
                "Missing bandwidth demand config for link_type={!r}.".format(
                    link_type
                )
            )

        try:
            required_rate_bps = float(link_demand["required_rate_bps"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(
                "Invalid required_rate_bps for link_type={!r}.".format(link_type)
            )
        if not math.isfinite(required_rate_bps) or required_rate_bps < 0.0:
            raise ValueError(
                "required_rate_bps must be a finite non-negative number; "
                "link_type={!r}, value={!r}.".format(
                    link_type,
                    link_demand.get("required_rate_bps"),
                )
            )

        normalized_demands[link_type] = {
            "required_rate_bps": required_rate_bps,
            "modulation": link_demand.get("modulation"),
            "coding": link_demand.get("coding"),
        }

    terminal_maps = (
        getattr(helper, "flying_terminal_map", {}),
        getattr(helper, "fixed_terminal_map", {}),
        getattr(helper, "ttc_station_map", {}),
    )
    for terminal_map in terminal_maps:
        for terminal in terminal_map.values():
            for link_type, link_demand in normalized_demands.items():
                terminal.set_required_rate_bps(
                    link_type,
                    link_demand["required_rate_bps"],
                )
                terminal.set_modulation(
                    link_type,
                    link_demand["modulation"],
                )
                terminal.set_coding(
                    link_type,
                    link_demand["coding"],
                )


def clear_previous_quality_csv_outputs(project_root):
    """清理本轮链路质量评估生成的正式 CSV 结果。"""
    output_roots = [
        Path(project_root) / "Output_Files" / "Quality",
        Path(project_root) / "Output_Files" / "Link_Service_Timeline",
    ]

    for output_root in output_roots:
        if not output_root.exists():
            continue
        for csv_path in output_root.rglob("*.csv"):
            csv_path.unlink()


def compute_link_margin(eb_n0_db, threshold_db):
    """计算选中链路方案的余量：Eb/N0 减去该方案的解调门限。"""
    try:
        return float(eb_n0_db) - float(threshold_db)
    except (TypeError, ValueError):
        return None


def _compute_link_availability(link_margin):
    """根据链路余量判断可用性；余量无效时返回 None。"""
    try:
        return float(link_margin) >= 0.0
    except (TypeError, ValueError):
        return None


def _get_terminal_required_rate_bps(terminal, link_type):
    try:
        return terminal.get_required_rate_bps(link_type)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _get_terminal_modulation(terminal, link_type):
    try:
        return terminal.get_modulation(link_type)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _get_terminal_coding(terminal, link_type):
    try:
        return terminal.get_coding(link_type)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _get_terminal_selected_modulation(terminal, link_type):
    try:
        return terminal.get_selected_modulation(link_type)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _get_terminal_selected_coding(terminal, link_type):
    try:
        return terminal.get_selected_coding(link_type)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _get_terminal_allocated_bandwidth_hz(terminal, link_type):
    try:
        return terminal.get_allocated_bandwidth_hz(link_type)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _get_terminal_bandwidth_failure_reason(terminal, link_type):
    try:
        return terminal.get_bandwidth_allocation_failure_reason(link_type)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _get_successful_selected_information_rate_bps(
    terminal,
    link_type,
    bandwidth_failure_reason,
):
    """仅返回带宽成功且实际选中表项时的信息速率，单位 bps。"""
    if bandwidth_failure_reason is not None:
        return None

    try:
        required_rate_bps = float(terminal.get_required_rate_bps(link_type))
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    if required_rate_bps == 0.0:
        return None

    try:
        selected_information_rate_bps = terminal.get_selected_information_rate_bps(
            link_type
        )
    except (AttributeError, KeyError, TypeError, ValueError):
        selected_information_rate_bps = None

    if selected_information_rate_bps is None:
        raise ValueError(
            "Successful bandwidth allocation is missing selected information rate. "
            "terminal_id={0}, link_type={1}".format(
                terminal.get_terminal_id(),
                link_type,
            )
        )
    return float(selected_information_rate_bps)


def _has_text_value(value):
    return value is not None and str(value).strip() != ""


def _has_numeric_value(value):
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True


def _get_serving_system_id(helper, serving_satellite_id):
    if not serving_satellite_id:
        return None
    try:
        satellite = helper.get_satellite_by_id(serving_satellite_id)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None

    if hasattr(satellite, "get_system_id") and callable(getattr(satellite, "get_system_id")):
        return satellite.get_system_id()
    return getattr(satellite, "system_id", None)


SINGLE_SYSTEM_LINK = "single_system"
MULTI_SYSTEM_LINK = "multi_system"


def build_link_margin_runtime_context(helper, project_root):
    """
    构造链路余量运行上下文，并复用带宽分配的启用系统判定和参数表缓存。
    """
    enabled_system_ids = helper.get_enabled_system_ids_for_bandwidth_allocation()
    if not enabled_system_ids:
        raise ValueError("No enabled satellite communication system for link margin.")

    link_system_type = (
        SINGLE_SYSTEM_LINK
        if len(enabled_system_ids) == 1
        else MULTI_SYSTEM_LINK
    )
    required_link_types = helper.get_required_link_types_for_bandwidth_allocation()
    link_parameter_cache = bandwidth_allocation.load_system_link_parameter_tables(
        project_root=project_root,
        required_system_ids=enabled_system_ids,
        required_link_types=required_link_types,
    )
    return {
        "enabled_system_ids": set(enabled_system_ids),
        "link_system_type": link_system_type,
        "link_parameter_cache": link_parameter_cache,
    }


def _get_terminal_selected_eb_n0_db(terminal, link_type):
    try:
        return terminal.get_selected_eb_n0_db(link_type)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _get_terminal_selected_demodulation_threshold_db(terminal, link_type):
    try:
        return terminal.get_selected_demodulation_threshold_db(link_type)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _normalize_link_system_type(value):
    text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if text in {"single", "single_system", "single_system_link"}:
        return SINGLE_SYSTEM_LINK
    if text in {"multi", "multiple", "multi_system", "multi_system_link"}:
        return MULTI_SYSTEM_LINK
    return None


def _build_link_margin_option_result(
    success,
    allocated_bandwidth_hz,
    failure_reason,
    selected_row,
    selected_eb_n0_db=None,
):
    """构造与带宽方案选择函数一致的结果结构。"""
    return {
        "success": success,
        "allocated_bandwidth_hz": allocated_bandwidth_hz,
        "failure_reason": failure_reason,
        "selected_row": selected_row,
        "selected_eb_n0_db": selected_eb_n0_db,
    }


def select_link_margin_option(
    rows,
    required_rate_bps,
    modulation,
    coding,
    c_n0_db_hz,
    link_type,
    beam_total_bandwidth_hz=None,
    served_terminal_count=None,
):
    """
    按带宽方案选择规则确定链路余量表项。

    本函数复用 select_bandwidth_option() 的筛选、Eb/N0 和排序规则。唯一差异是：
    当全部候选的 Eb/N0 均低于门限时，仍返回按原排序规则选出的表项和
    Eb/N0，供单系统链路计算负余量。
    """
    supported_link_types = (
        bandwidth_allocation.UPLINK_LINK_TYPES
        | bandwidth_allocation.DOWNLINK_LINK_TYPES
    )
    if link_type not in supported_link_types:
        raise ValueError("Unsupported link_type: {!r}".format(link_type))

    if link_type in bandwidth_allocation.DOWNLINK_LINK_TYPES:
        try:
            beam_total_bandwidth_hz = float(beam_total_bandwidth_hz)
        except (TypeError, ValueError):
            raise ValueError(
                "beam_total_bandwidth_hz is required for downlink Eb/N0 calculation."
            )
        if not math.isfinite(beam_total_bandwidth_hz) or beam_total_bandwidth_hz <= 0.0:
            raise ValueError("beam_total_bandwidth_hz must be greater than 0.")
        try:
            served_terminal_count = float(served_terminal_count)
        except (TypeError, ValueError):
            raise ValueError(
                "served_terminal_count is required for downlink Eb/N0 calculation."
            )
        if not math.isfinite(served_terminal_count) or served_terminal_count <= 0.0:
            raise ValueError("served_terminal_count must be greater than 0.")

    required_rate_bps = float(required_rate_bps)
    c_n0_db_hz = float(c_n0_db_hz)
    candidate_rows = list(rows)

    if modulation is not None:
        candidate_rows = [
            row for row in candidate_rows
            if row.get("modulation") == modulation
        ]
        if not candidate_rows:
            return _build_link_margin_option_result(
                False,
                None,
                bandwidth_allocation.NO_MATCHING_MODULATION,
                None,
            )

    if coding is not None:
        candidate_rows = [
            row for row in candidate_rows
            if row.get("coding") == coding
        ]
        if not candidate_rows:
            return _build_link_margin_option_result(
                False,
                None,
                bandwidth_allocation.NO_MATCHING_CODING,
                None,
            )

    candidate_rows = [
        row for row in candidate_rows
        if row.get("information_rate_bps") is not None
        and float(row["information_rate_bps"]) >= required_rate_bps
    ]
    if not candidate_rows:
        return _build_link_margin_option_result(
            False,
            None,
            bandwidth_allocation.REQUIRED_RATE_NOT_SATISFIED,
            None,
        )

    all_candidate_options = []
    available_options = []
    for row in candidate_rows:
        if row.get("demodulation_threshold_db") is None:
            continue

        information_rate_bps = float(row["information_rate_bps"])
        if link_type in bandwidth_allocation.UPLINK_LINK_TYPES:
            eb_n0_db = bandwidth_allocation.calculate_eb_n0_db(
                c_n0_db_hz=c_n0_db_hz,
                information_rate_bps=information_rate_bps,
            )
        else:
            eb_n0_db = bandwidth_allocation.calculate_downlink_eb_n0_db(
                c_n0_db_hz=c_n0_db_hz,
                occupied_bandwidth_hz=float(row["required_bandwidth_hz"]),
                beam_total_bandwidth_hz=beam_total_bandwidth_hz,
                information_rate_bps=information_rate_bps,
                served_terminal_count=served_terminal_count,
            )

        option = (row, eb_n0_db)
        all_candidate_options.append(option)
        if eb_n0_db >= float(row["demodulation_threshold_db"]):
            available_options.append(option)

    if available_options:
        selected_row, selected_eb_n0_db = max(
            available_options,
            key=lambda option: float(option[0]["required_bandwidth_hz"]),
        )
        return _build_link_margin_option_result(
            True,
            float(selected_row["required_bandwidth_hz"]),
            None,
            selected_row,
            selected_eb_n0_db=selected_eb_n0_db,
        )

    if not all_candidate_options:
        return _build_link_margin_option_result(
            False,
            None,
            bandwidth_allocation.EB_N0_BELOW_DEMODULATION_THRESHOLD,
            None,
        )

    selected_row, selected_eb_n0_db = max(
        all_candidate_options,
        key=lambda option: float(option[0]["required_bandwidth_hz"]),
    )
    return _build_link_margin_option_result(
        False,
        None,
        bandwidth_allocation.EB_N0_BELOW_DEMODULATION_THRESHOLD,
        selected_row,
        selected_eb_n0_db=selected_eb_n0_db,
    )


def _empty_link_margin_result(
    link_system_type,
    selected_eb_n0_db=None,
    selected_threshold_db=None,
):
    return {
        "link_system_type": link_system_type,
        "selected_eb_n0_db": selected_eb_n0_db,
        "selected_demodulation_threshold_db": selected_threshold_db,
        "link_margin_db": None,
        "is_link_available": None,
    }


def _require_complete_bandwidth_margin_result(
    terminal,
    link_type,
    bandwidth_failure_reason,
    selected_eb_n0_db,
    selected_threshold_db,
):
    """带宽结果声称可用于余量时，严格校验其 Eb/N0 和门限是否完整。"""
    if selected_eb_n0_db is not None and selected_threshold_db is not None:
        return

    terminal_id = terminal.get_terminal_id()
    raise ValueError(
        "Incomplete bandwidth result for link margin. "
        "terminal_id={0}, link_type={1}, failure_reason={2!r}, "
        "selected_eb_n0_db={3!r}, "
        "selected_demodulation_threshold_db={4!r}".format(
            terminal_id,
            link_type,
            bandwidth_failure_reason,
            selected_eb_n0_db,
            selected_threshold_db,
        )
    )


def _get_downlink_beam_total_bandwidth_hz(
    helper,
    serving_satellite_id,
    serving_beam_id,
):
    beam = helper.get_tx_beam_by_satellite_and_beam_id(
        serving_satellite_id,
        serving_beam_id,
    )
    if beam is None:
        raise ValueError(
            "Downlink serving beam not found for link margin. "
            "satellite_id={0!r}, beam_id={1!r}".format(
                serving_satellite_id,
                serving_beam_id,
            )
        )
    getter = getattr(beam, "get_downlink_bandwidth_hz", None)
    if not callable(getter):
        raise AttributeError(
            "Downlink serving beam must provide get_downlink_bandwidth_hz()."
        )
    return getter()


def _get_downlink_beam_served_terminal_count(
    helper,
    serving_satellite_id,
    serving_beam_id,
):
    beam = helper.get_tx_beam_by_satellite_and_beam_id(
        serving_satellite_id,
        serving_beam_id,
    )
    if beam is None:
        raise ValueError(
            "Downlink serving beam not found for link margin. "
            "satellite_id={0!r}, beam_id={1!r}".format(
                serving_satellite_id,
                serving_beam_id,
            )
        )
    return len(getattr(beam, "served_terminal_ids", []) or [])


def _build_single_system_low_eb_n0_margin_result(
    helper,
    terminal,
    link_type,
    system_id,
    serving_satellite_id,
    serving_beam_id,
    link_parameter_cache,
):
    """复用带宽选择规则，为单系统低于门限分支补齐负链路余量。"""
    rows, rows_failure_reason = bandwidth_allocation.get_link_parameter_rows(
        table_cache=link_parameter_cache,
        system_id=system_id,
        link_type=link_type,
    )
    if rows_failure_reason is not None:
        raise ValueError(
            "Link parameter rows became unavailable after bandwidth allocation. "
            "system_id={0!r}, link_type={1!r}, failure_reason={2!r}".format(
                system_id,
                link_type,
                rows_failure_reason,
            )
        )

    required_rate_bps = terminal.get_required_rate_bps(link_type)
    modulation = terminal.get_modulation(link_type)
    coding = terminal.get_coding(link_type)
    c_n0_db_hz = bandwidth_allocation.get_terminal_link_c_n0_db_hz(
        terminal,
        link_type,
    )
    if c_n0_db_hz is None:
        raise ValueError(
            "C/N0 is missing for single-system negative link margin. "
            "terminal_id={0}, link_type={1}".format(
                terminal.get_terminal_id(),
                link_type,
            )
        )

    beam_total_bandwidth_hz = None
    served_terminal_count = None
    if link_type in bandwidth_allocation.DOWNLINK_LINK_TYPES:
        beam_total_bandwidth_hz = _get_downlink_beam_total_bandwidth_hz(
            helper,
            serving_satellite_id,
            serving_beam_id,
        )
        served_terminal_count = _get_downlink_beam_served_terminal_count(
            helper,
            serving_satellite_id,
            serving_beam_id,
        )

    option_result = select_link_margin_option(
        rows=rows,
        required_rate_bps=required_rate_bps,
        modulation=modulation,
        coding=coding,
        c_n0_db_hz=c_n0_db_hz,
        link_type=link_type,
        beam_total_bandwidth_hz=beam_total_bandwidth_hz,
        served_terminal_count=served_terminal_count,
    )
    selected_row = option_result.get("selected_row")
    selected_eb_n0_db = option_result.get("selected_eb_n0_db")
    if (
        option_result.get("failure_reason")
        != bandwidth_allocation.EB_N0_BELOW_DEMODULATION_THRESHOLD
        or selected_row is None
        or selected_eb_n0_db is None
    ):
        raise ValueError(
            "Link-margin option result is inconsistent with bandwidth failure. "
            "terminal_id={0}, link_type={1}, option_result={2!r}".format(
                terminal.get_terminal_id(),
                link_type,
                option_result,
            )
        )

    selected_threshold_db = float(selected_row["demodulation_threshold_db"])
    link_margin_db = compute_link_margin(
        selected_eb_n0_db,
        selected_threshold_db,
    )
    if link_margin_db is None or link_margin_db >= 0.0:
        raise ValueError(
            "Expected a negative single-system link margin. "
            "terminal_id={0}, link_type={1}, link_margin_db={2!r}".format(
                terminal.get_terminal_id(),
                link_type,
                link_margin_db,
            )
        )

    return {
        "link_system_type": SINGLE_SYSTEM_LINK,
        "selected_eb_n0_db": selected_eb_n0_db,
        "selected_demodulation_threshold_db": selected_threshold_db,
        "link_margin_db": link_margin_db,
        "is_link_available": False,
    }


def _build_link_margin_result(
    helper,
    terminal,
    link_type,
    bandwidth_failure_reason,
    link_system_type,
    system_id,
    serving_satellite_id,
    serving_beam_id,
    link_parameter_cache,
):
    """在带宽分配完成后，按单系统/多系统规则构造链路余量结果。"""
    normalized_system_type = _normalize_link_system_type(link_system_type)
    if normalized_system_type is None:
        raise ValueError(
            "Unsupported link_system_type: {!r}".format(link_system_type)
        )

    required_rate_bps = float(terminal.get_required_rate_bps(link_type))
    selected_eb_n0_db = _get_terminal_selected_eb_n0_db(terminal, link_type)
    selected_threshold_db = (
        _get_terminal_selected_demodulation_threshold_db(terminal, link_type)
    )

    if required_rate_bps == 0.0:
        return _empty_link_margin_result(normalized_system_type)

    if bandwidth_failure_reason is None:
        _require_complete_bandwidth_margin_result(
            terminal,
            link_type,
            bandwidth_failure_reason,
            selected_eb_n0_db,
            selected_threshold_db,
        )
    elif normalized_system_type == MULTI_SYSTEM_LINK:
        return _empty_link_margin_result(
            normalized_system_type,
            selected_eb_n0_db,
            selected_threshold_db,
        )
    elif (
        bandwidth_failure_reason
        == bandwidth_allocation.EB_N0_BELOW_DEMODULATION_THRESHOLD
    ):
        return _build_single_system_low_eb_n0_margin_result(
            helper=helper,
            terminal=terminal,
            link_type=link_type,
            system_id=system_id,
            serving_satellite_id=serving_satellite_id,
            serving_beam_id=serving_beam_id,
            link_parameter_cache=link_parameter_cache,
        )
    elif (
        bandwidth_failure_reason
        == bandwidth_allocation.INSUFFICIENT_BEAM_BANDWIDTH
    ):
        _require_complete_bandwidth_margin_result(
            terminal,
            link_type,
            bandwidth_failure_reason,
            selected_eb_n0_db,
            selected_threshold_db,
        )
    else:
        return _empty_link_margin_result(
            normalized_system_type,
            selected_eb_n0_db,
            selected_threshold_db,
        )

    link_margin_db = compute_link_margin(
        selected_eb_n0_db,
        selected_threshold_db,
    )
    return {
        "link_system_type": normalized_system_type,
        "selected_eb_n0_db": selected_eb_n0_db,
        "selected_demodulation_threshold_db": selected_threshold_db,
        "link_margin_db": link_margin_db,
        "is_link_available": _compute_link_availability(link_margin_db),
    }


def _build_ber_failure_result(failure_reason):
    return {
        "ber": None,
        "failure_reason": failure_reason,
    }


def _build_ber_result(
    demodulation_cache,
    system_id,
    link_type,
    selected_eb_n0_db,
    bandwidth_failure_reason,
    serving_satellite_id,
    serving_beam_id,
    selected_modulation,
    selected_coding,
):
    """带宽分配成功后，使用其选中 MCS 和 Eb/N0 查询 BER。"""
    if not serving_satellite_id or not serving_beam_id:
        return _build_ber_failure_result("no_serving_satellite_or_beam")

    if bandwidth_failure_reason is not None:
        return _build_ber_failure_result("bandwidth_allocation_failed")

    if not _has_text_value(selected_modulation) or not _has_text_value(selected_coding):
        return _build_ber_failure_result("no_selected_modulation_or_coding")

    if selected_eb_n0_db is None:
        return _build_ber_failure_result("no_selected_eb_n0")

    return lookup_ber_from_demodulation_cache(
        demodulation_cache=demodulation_cache or {},
        system_id=system_id,
        link_type=link_type,
        modulation=selected_modulation,
        coding=selected_coding,
        eb_n0_db=selected_eb_n0_db,
    )


def build_current_step_quality_records(
    helper,
    quality_records,
    demodulation_cache=None,
    link_margin_context=None,
):
    """
    构建当前时刻链路质量记录，并追加到累计质量记录中。

    输入参数：
        helper
            - 数据类型：
                  ScenarioHelper
            - 必需属性：
                  helper.current_time
                      当前仿真时间。
                  helper.flying_terminal_map
                      飞行终端对象字典。
                  helper.fixed_terminal_map
                      固定终端对象字典。
                  helper.ttc_station_map
                      测控站对象字典；测控站按固定终端的卫星链路接口参与统计。
            - 含义：
                  场景辅助对象，用于访问当前时刻的终端集合和终端状态。

        quality_records
            - 数据类型：
                  dict[str, dict[str, list[dict[str, object]]]]
            - 完整格式：
                  {
                      "Flying_Terminal": {
                          "Flying_Terminal_0": [record_t0, record_t1, ...],
                          "Flying_Terminal_1": [record_t0, record_t1, ...],
                          ...
                      },
                      "Fixed_Terminal": {
                          "Fixed_Terminal_0": [record_t0, record_t1, ...],
                          "Fixed_Terminal_1": [record_t0, record_t1, ...],
                          ...
                      },
                      "TTC_Station": {
                          "TTC_Station_0": [record_t0, record_t1, ...],
                          "TTC_Station_1": [record_t0, record_t1, ...],
                          ...
                      },
                      "GroundStation": {}
                  }
            - 层级含义：
                  第一层 dict：
                      key 是链路质量分组字符串，目前实际记录 "Flying_Terminal"、
                      "Fixed_Terminal" 和 "TTC_Station"，并预留 "GroundStation" 空分组。
                      value 是该分组下所有对象的记录集合。
                  第二层 dict：
                      key 是单个终端 ID，例如 "Flying_Terminal_0"；
                      value 是该终端从仿真开始到当前时刻的所有 record 列表。
                  第三层 list：
                      列表中的每个元素是一条 record；
                      record_t0、record_t1 等分别表示同一个终端在不同时间步的记录。
            - 特别说明：
                  "Flying_Terminal" 这一层不是一个终端，而是“飞行终端类型分组”；
                  它下面可以包含 0 个、1 个或多个具体飞行终端 ID。
                  "Fixed_Terminal" 也是同理。
                  "TTC_Station" 保存按固定终端卫星链路流程计算的测控站记录。
                  "GroundStation" 当前只是预留空分组，本函数目前不遍历地面站对象。
            - 本函数对它的修改：
                  会为 "TTC_Station" 和 "GroundStation" 补充分组，并为当前实际遍历到的
                  飞行终端、固定终端和测控站原地追加新记录：
                  quality_records[terminal_type][terminal_id].append(record)

    输出参数：
        quality_records
            - 数据类型：
                  dict[str, dict[str, list[dict[str, object]]]]
            - 输出方式：
                  原地修改输入参数，不通过单独的输出参数返回。
            - 修改内容：
                  为当前时刻遍历到的每一个终端追加一条 record；
                  若缺少 "TTC_Station" 分组，则补充后写入测控站记录；
                  若缺少 "GroundStation" 分组，则补充一个空字典作为预留接口。

    返回值：
        current_step_quality_records
            - 数据类型：
                  dict[str, dict[str, list[dict[str, object]]]]
            - 完整格式：
                  {
                      "Flying_Terminal": {
                          "Flying_Terminal_0": [record],
                          "Flying_Terminal_1": [record],
                          ...
                      },
                      "Fixed_Terminal": {
                          "Fixed_Terminal_0": [record],
                          "Fixed_Terminal_1": [record],
                          ...
                      },
                      "TTC_Station": {
                          "TTC_Station_0": [record],
                          "TTC_Station_1": [record],
                          ...
                      },
                      "GroundStation": {}
                  }
            - 层级含义：
                  第一层 key 是链路质量分组；
                  第二层 key 是具体终端 ID；
                  第三层 value 是该终端“当前时间步”的记录列表；
                  "GroundStation" 当前保留为空分组，不产生记录。
            - 与 quality_records 的区别：
                  quality_records 是全时段累计结果，同一个终端的 list 会随着时间增长；
                  current_step_quality_records 是本次函数调用生成的当前时间步结果，
                  每个终端 ID 下通常只有 1 条 record。

    功能说明：
        1. 从 helper 中读取当前时刻的飞行终端、固定终端和测控站对象；
        2. 读取终端的服务关系、四类链路 C/N0 和带宽分配最终结果；
        3. 直接使用带宽分配保存的选中 Eb/N0、解调门限和失败原因；
        4. 按单系统/多系统链路判定矩阵决定是否计算链路余量；
        5. 仅在带宽分配成功时，使用选中 Eb/N0、调制和编码查 BER；
        6. 构造 record；
        7. 将 record 同时写入全时段 quality_records 和当前时刻
           current_step_quality_records；
        8. 预留 "GroundStation" 空分组，但当前不遍历普通地面站对象。

    相关数据结构说明：
        helper.flying_terminal_map
            - 数据类型：
                  dict[str, FlyingTerminal]
            - 完整格式：
                  {
                      "Flying_Terminal_0": flying_terminal_obj_0,
                      "Flying_Terminal_1": flying_terminal_obj_1,
                      ...
                  }
            - 层级含义：
                  key 是具体飞行终端 ID；
                  value 是该飞行终端对象实例。
            - 数量说明：
                  该字典可以包含 0 个、1 个或多个飞行终端。

        helper.fixed_terminal_map
            - 数据类型：
                  dict[str, FixedTerminal]
            - 完整格式：
                  {
                      "Fixed_Terminal_0": fixed_terminal_obj_0,
                      "Fixed_Terminal_1": fixed_terminal_obj_1,
                      ...
                  }
            - 层级含义：
                  key 是具体固定终端 ID；
                  value 是该固定终端对象实例。
            - 数量说明：
                  该字典可以包含 0 个、1 个或多个固定终端。

        helper.ttc_station_map
            - 数据类型：
                  dict[str, TTCStation]
            - 完整格式：
                  {
                      "TTC_Station_0": ttc_station_obj_0,
                      "TTC_Station_1": ttc_station_obj_1,
                      ...
                  }
            - 层级含义：
                  key 是具体测控站 ID；
                  value 是继承 FixedTerminal 卫星链路接口的测控站对象实例。
            - 数量说明：
                  该字典可以包含 0 个、1 个或多个测控站。

        terminal_groups
            - 数据类型：
                  list[tuple[str, iterable[Terminal]]]
            - 完整格式：
                  [
                      ("Flying_Terminal", helper.flying_terminal_map.values()),
                      ("Fixed_Terminal", helper.fixed_terminal_map.values()),
                      ("TTC_Station", helper.ttc_station_map.values()),
                      # ("GroundStation", helper.ground_station_map.values()),
                  ]
            - 层级含义：
                  列表中每个元素代表一个终端类型分组；
                  二元组第 1 项 terminal_type 是终端类型字符串；
                  二元组第 2 项 terminal_iterable 是该类型下所有终端对象的可迭代集合。
                  TTC_Station 复用固定终端的卫星链路字段与读取逻辑；
                  GroundStation 行仅作为空分组保留，不进入链路质量计算。

        terminal
            - 数据类型：
                  FlyingTerminal | FixedTerminal | TTCStation
            - 必需方法：
                  get_terminal_id() -> str
                  get_serving_satellite_id()
                  get_serving_downlink_tx_beam_id()
                  get_serving_uplink_rx_beam_id()
                  get_current_elevation_deg()
            - 读取属性：
                  current_distance_m
                      当前终端到服务卫星或服务波束的距离，单位 m；不存在时为 None。
                  current_downlink_snr_db
                      公共计算层沿用的历史属性名，实际保存下行业务 C/N0，
                      单位 dB-Hz；不存在时为 None。
                  current_uplink_snr_db
                      公共计算层沿用的历史属性名，实际保存上行业务 C/N0，
                      单位 dB-Hz；不存在时为 None。

        record
            - 数据类型：
                  dict[str, object]
            - 完整格式：
                  {
                      "Time": helper.current_time,
                      "Downlink_Service_C_N0_dB_Hz": downlink_service_c_n0_db_hz,
                      "Uplink_Service_C_N0_dB_Hz": uplink_service_c_n0_db_hz,
                      "Serving_Satellite_ID": serving_satellite_id,
                      "Serving_Downlink_Tx_Beam_ID": serving_downlink_tx_beam_id,
                      "Serving_Uplink_Rx_Beam_ID": serving_uplink_rx_beam_id,
                      "Distance": distance_m,
                      # todo start: stk - 链路质量单程传播时延
                      "Propagation_Delay_ms": propagation_delay_ms,
                      # todo end: stk - 链路质量单程传播时延
                      "Elevation": elevation_deg,
                      "Downlink_Link_Margin": downlink_link_margin,
                      "Downlink_Signaling_Link_Margin": downlink_signaling_link_margin,
                      "Uplink_Link_Margin": uplink_link_margin,
                      "Uplink_Signaling_Link_Margin": uplink_signaling_link_margin,
                      "Is_Downlink_Link_Available": is_downlink_link_available,
                      "Is_Downlink_Signaling_Link_Available": is_downlink_signaling_link_available,
                      "Is_Uplink_Link_Available": is_uplink_link_available,
                      "Is_Uplink_Signaling_Link_Available": is_uplink_signaling_link_available,
                  }
            - 字段说明：
                  "Time":
                      当前仿真时间，数据类型由 helper.current_time 决定。
                  "Downlink_Service_C_N0_dB_Hz":
                      当前下行业务 C/N0，单位 dB-Hz。
                  "Uplink_Service_C_N0_dB_Hz":
                      当前上行业务 C/N0，单位 dB-Hz。
                  "Serving_Satellite_ID":
                      当前服务卫星 ID；无服务卫星时可能为 None 或空值。
                  "Serving_Downlink_Tx_Beam_ID":
                      当前服务下行发射波束 ID；无服务下行发射波束时可能为 None 或空值。
                  "Serving_Uplink_Rx_Beam_ID":
                      当前服务上行接收波束 ID；无服务上行接收波束时可能为 None 或空值。
                  "Distance":
                      当前服务距离，单位 m，通常为 int | float | None。
                  # todo start: stk - 链路质量单程传播时延
                  "Propagation_Delay_ms":
                      当前终端与服务卫星之间的单程自由空间传播时延，单位 ms；
                      当前服务距离无效或不存在时为 None。
                  # todo end: stk - 链路质量单程传播时延
                  "Elevation":
                      当前仰角，单位 degree，通常为 int | float | None。
                  "Downlink_Link_Margin":
                       当前下行链路余量，单位 dB，通常为 float | None。
                  "Downlink_Signaling_Link_Margin":
                       当前下行信令链路余量，单位 dB，通常为 float | None。
                  "Uplink_Link_Margin":
                       当前上行链路余量，单位 dB，通常为 float | None。
                  "Uplink_Signaling_Link_Margin":
                       当前上行信令链路余量，单位 dB，通常为 float | None。
                  "Is_Downlink_Link_Available":
                       当前下行链路余量是否满足可用门限，通常为 bool | None。
                  "Is_Downlink_Signaling_Link_Available":
                       当前下行信令链路余量是否大于等于零，通常为 bool | None。
                  "Is_Uplink_Link_Available":
                       当前上行链路余量是否大于等于零，通常为 bool | None。
                  "Is_Uplink_Signaling_Link_Available":
                       当前上行信令链路余量是否大于等于零，通常为 bool | None。
            - 语义：
                  一条 record 只表示“一个终端在一个时间步的一行链路质量数据”。
    """
    if not isinstance(link_margin_context, dict):
        raise ValueError("link_margin_context must be a dict.")

    link_system_type = _normalize_link_system_type(
        link_margin_context.get("link_system_type")
    )
    if link_system_type is None:
        raise ValueError(
            "Invalid link margin system type: {!r}".format(
                link_margin_context.get("link_system_type")
            )
        )
    link_parameter_cache = link_margin_context.get("link_parameter_cache")
    if not isinstance(link_parameter_cache, dict):
        raise ValueError("link_margin_context.link_parameter_cache must be a dict.")

    current_step_quality_records = {
        "Flying_Terminal": {},
        "Fixed_Terminal": {},
        "TTC_Station": {},
        "GroundStation": {},
    }

    if "TTC_Station" not in quality_records:
        quality_records["TTC_Station"] = {}
    if "GroundStation" not in quality_records:
        quality_records["GroundStation"] = {}

    terminal_groups = [
        ("Flying_Terminal", helper.flying_terminal_map.values()),
        ("Fixed_Terminal", helper.fixed_terminal_map.values()),
        ("TTC_Station", helper.ttc_station_map.values()),
        # 普通地面站按 analysis_main.py 参与位置、接入和切换，但不进入 Quality。
    ]

    for terminal_type, terminal_iterable in terminal_groups:
        for terminal in terminal_iterable:
            terminal_id = terminal.get_terminal_id()
            serving_satellite_id = terminal.get_serving_satellite_id()
            if hasattr(terminal, "get_serving_downlink_tx_beam_id") and callable(
                getattr(terminal, "get_serving_downlink_tx_beam_id")
            ):
                serving_downlink_tx_beam_id = terminal.get_serving_downlink_tx_beam_id()
            else:
                serving_downlink_tx_beam_id = getattr(
                    terminal,
                    "serving_downlink_tx_beam_id",
                    None,
                )
            if hasattr(terminal, "get_serving_uplink_rx_beam_id") and callable(
                getattr(terminal, "get_serving_uplink_rx_beam_id")
            ):
                serving_uplink_rx_beam_id = terminal.get_serving_uplink_rx_beam_id()
            else:
                serving_uplink_rx_beam_id = getattr(
                    terminal,
                    "serving_uplink_rx_beam_id",
                    None,
                )
            serving_downlink_signaling_tx_beam_id = (
                terminal.get_serving_downlink_signaling_tx_beam_id()
            )
            serving_uplink_signaling_rx_beam_id = (
                terminal.get_serving_uplink_signaling_rx_beam_id()
            )
            elevation_deg = terminal.get_current_elevation_deg()
            distance_m = getattr(terminal, "current_distance_m", None)
            # todo start: stk - 链路质量单程传播时延
            propagation_delay_ms = calculate_one_way_propagation_delay_ms(distance_m)
            # todo end: stk - 链路质量单程传播时延
            downlink_service_c_n0_db_hz = getattr(
                terminal,
                "current_downlink_snr_db",
                None,
            )
            downlink_signaling_c_n0_db_hz = getattr(
                terminal,
                "current_downlink_signaling_snr_db",
                None,
            )
            uplink_service_c_n0_db_hz = getattr(
                terminal,
                "current_uplink_snr_db",
                None,
            )
            uplink_signaling_c_n0_db_hz = getattr(
                terminal,
                "current_uplink_signaling_snr_db",
                None,
            )
            uplink_service_rate_bps = _get_terminal_required_rate_bps(
                terminal,
                "service_uplink",
            )
            downlink_service_rate_bps = _get_terminal_required_rate_bps(
                terminal,
                "service_downlink",
            )
            uplink_signaling_rate_bps = _get_terminal_required_rate_bps(
                terminal,
                "signaling_uplink",
            )
            downlink_signaling_rate_bps = _get_terminal_required_rate_bps(
                terminal,
                "signaling_downlink",
            )
            uplink_service_modulation = _get_terminal_modulation(
                terminal,
                "service_uplink",
            )
            downlink_service_modulation = _get_terminal_modulation(
                terminal,
                "service_downlink",
            )
            uplink_signaling_modulation = _get_terminal_modulation(
                terminal,
                "signaling_uplink",
            )
            downlink_signaling_modulation = _get_terminal_modulation(
                terminal,
                "signaling_downlink",
            )
            uplink_service_coding = _get_terminal_coding(
                terminal,
                "service_uplink",
            )
            downlink_service_coding = _get_terminal_coding(
                terminal,
                "service_downlink",
            )
            uplink_signaling_coding = _get_terminal_coding(
                terminal,
                "signaling_uplink",
            )
            downlink_signaling_coding = _get_terminal_coding(
                terminal,
                "signaling_downlink",
            )
            uplink_service_selected_modulation = _get_terminal_selected_modulation(
                terminal,
                "service_uplink",
            )
            uplink_service_selected_coding = _get_terminal_selected_coding(
                terminal,
                "service_uplink",
            )
            downlink_service_selected_modulation = _get_terminal_selected_modulation(
                terminal,
                "service_downlink",
            )
            downlink_service_selected_coding = _get_terminal_selected_coding(
                terminal,
                "service_downlink",
            )
            uplink_signaling_selected_modulation = _get_terminal_selected_modulation(
                terminal,
                "signaling_uplink",
            )
            uplink_signaling_selected_coding = _get_terminal_selected_coding(
                terminal,
                "signaling_uplink",
            )
            downlink_signaling_selected_modulation = _get_terminal_selected_modulation(
                terminal,
                "signaling_downlink",
            )
            downlink_signaling_selected_coding = _get_terminal_selected_coding(
                terminal,
                "signaling_downlink",
            )
            uplink_service_allocated_bandwidth_hz = _get_terminal_allocated_bandwidth_hz(
                terminal,
                "service_uplink",
            )
            uplink_service_bandwidth_failure_reason = _get_terminal_bandwidth_failure_reason(
                terminal,
                "service_uplink",
            )
            downlink_service_allocated_bandwidth_hz = _get_terminal_allocated_bandwidth_hz(
                terminal,
                "service_downlink",
            )
            downlink_service_bandwidth_failure_reason = _get_terminal_bandwidth_failure_reason(
                terminal,
                "service_downlink",
            )
            uplink_signaling_allocated_bandwidth_hz = _get_terminal_allocated_bandwidth_hz(
                terminal,
                "signaling_uplink",
            )
            uplink_signaling_bandwidth_failure_reason = _get_terminal_bandwidth_failure_reason(
                terminal,
                "signaling_uplink",
            )
            downlink_signaling_allocated_bandwidth_hz = _get_terminal_allocated_bandwidth_hz(
                terminal,
                "signaling_downlink",
            )
            downlink_signaling_bandwidth_failure_reason = _get_terminal_bandwidth_failure_reason(
                terminal,
                "signaling_downlink",
            )
            uplink_service_selected_information_rate_bps = (
                _get_successful_selected_information_rate_bps(
                    terminal,
                    "service_uplink",
                    uplink_service_bandwidth_failure_reason,
                )
            )
            downlink_service_selected_information_rate_bps = (
                _get_successful_selected_information_rate_bps(
                    terminal,
                    "service_downlink",
                    downlink_service_bandwidth_failure_reason,
                )
            )
            uplink_signaling_selected_information_rate_bps = (
                _get_successful_selected_information_rate_bps(
                    terminal,
                    "signaling_uplink",
                    uplink_signaling_bandwidth_failure_reason,
                )
            )
            downlink_signaling_selected_information_rate_bps = (
                _get_successful_selected_information_rate_bps(
                    terminal,
                    "signaling_downlink",
                    downlink_signaling_bandwidth_failure_reason,
                )
            )
            serving_system_id = _get_serving_system_id(helper, serving_satellite_id)

            uplink_service_margin_result = _build_link_margin_result(
                helper=helper,
                terminal=terminal,
                link_type="service_uplink",
                bandwidth_failure_reason=uplink_service_bandwidth_failure_reason,
                link_system_type=link_system_type,
                system_id=serving_system_id,
                serving_satellite_id=serving_satellite_id,
                serving_beam_id=serving_uplink_rx_beam_id,
                link_parameter_cache=link_parameter_cache,
            )
            downlink_service_margin_result = _build_link_margin_result(
                helper=helper,
                terminal=terminal,
                link_type="service_downlink",
                bandwidth_failure_reason=downlink_service_bandwidth_failure_reason,
                link_system_type=link_system_type,
                system_id=serving_system_id,
                serving_satellite_id=serving_satellite_id,
                serving_beam_id=serving_downlink_tx_beam_id,
                link_parameter_cache=link_parameter_cache,
            )
            uplink_signaling_margin_result = _build_link_margin_result(
                helper=helper,
                terminal=terminal,
                link_type="signaling_uplink",
                bandwidth_failure_reason=uplink_signaling_bandwidth_failure_reason,
                link_system_type=link_system_type,
                system_id=serving_system_id,
                serving_satellite_id=serving_satellite_id,
                serving_beam_id=serving_uplink_signaling_rx_beam_id,
                link_parameter_cache=link_parameter_cache,
            )
            downlink_signaling_margin_result = _build_link_margin_result(
                helper=helper,
                terminal=terminal,
                link_type="signaling_downlink",
                bandwidth_failure_reason=downlink_signaling_bandwidth_failure_reason,
                link_system_type=link_system_type,
                system_id=serving_system_id,
                serving_satellite_id=serving_satellite_id,
                serving_beam_id=serving_downlink_signaling_tx_beam_id,
                link_parameter_cache=link_parameter_cache,
            )

            uplink_service_demodulation_threshold_db = uplink_service_margin_result[
                "selected_demodulation_threshold_db"
            ]
            downlink_service_demodulation_threshold_db = downlink_service_margin_result[
                "selected_demodulation_threshold_db"
            ]
            uplink_signaling_demodulation_threshold_db = uplink_signaling_margin_result[
                "selected_demodulation_threshold_db"
            ]
            downlink_signaling_demodulation_threshold_db = downlink_signaling_margin_result[
                "selected_demodulation_threshold_db"
            ]

            uplink_service_selected_eb_n0_db = uplink_service_margin_result[
                "selected_eb_n0_db"
            ]
            downlink_service_selected_eb_n0_db = downlink_service_margin_result[
                "selected_eb_n0_db"
            ]
            uplink_signaling_selected_eb_n0_db = uplink_signaling_margin_result[
                "selected_eb_n0_db"
            ]
            downlink_signaling_selected_eb_n0_db = downlink_signaling_margin_result[
                "selected_eb_n0_db"
            ]

            uplink_link_margin = uplink_service_margin_result["link_margin_db"]
            downlink_link_margin = downlink_service_margin_result["link_margin_db"]
            uplink_signaling_link_margin = uplink_signaling_margin_result[
                "link_margin_db"
            ]
            downlink_signaling_link_margin = downlink_signaling_margin_result[
                "link_margin_db"
            ]

            is_uplink_link_available = uplink_service_margin_result[
                "is_link_available"
            ]
            is_downlink_link_available = downlink_service_margin_result[
                "is_link_available"
            ]
            is_uplink_signaling_link_available = uplink_signaling_margin_result[
                "is_link_available"
            ]
            is_downlink_signaling_link_available = downlink_signaling_margin_result[
                "is_link_available"
            ]

            uplink_service_ber_result = _build_ber_result(
                demodulation_cache=demodulation_cache,
                system_id=serving_system_id,
                link_type="service_uplink",
                selected_eb_n0_db=uplink_service_selected_eb_n0_db,
                bandwidth_failure_reason=uplink_service_bandwidth_failure_reason,
                serving_satellite_id=serving_satellite_id,
                serving_beam_id=serving_uplink_rx_beam_id,
                selected_modulation=uplink_service_selected_modulation,
                selected_coding=uplink_service_selected_coding,
            )
            downlink_service_ber_result = _build_ber_result(
                demodulation_cache=demodulation_cache,
                system_id=serving_system_id,
                link_type="service_downlink",
                selected_eb_n0_db=downlink_service_selected_eb_n0_db,
                bandwidth_failure_reason=downlink_service_bandwidth_failure_reason,
                serving_satellite_id=serving_satellite_id,
                serving_beam_id=serving_downlink_tx_beam_id,
                selected_modulation=downlink_service_selected_modulation,
                selected_coding=downlink_service_selected_coding,
            )
            uplink_signaling_ber_result = _build_ber_result(
                demodulation_cache=demodulation_cache,
                system_id=serving_system_id,
                link_type="signaling_uplink",
                selected_eb_n0_db=uplink_signaling_selected_eb_n0_db,
                bandwidth_failure_reason=uplink_signaling_bandwidth_failure_reason,
                serving_satellite_id=serving_satellite_id,
                serving_beam_id=serving_uplink_signaling_rx_beam_id,
                selected_modulation=uplink_signaling_selected_modulation,
                selected_coding=uplink_signaling_selected_coding,
            )
            downlink_signaling_ber_result = _build_ber_result(
                demodulation_cache=demodulation_cache,
                system_id=serving_system_id,
                link_type="signaling_downlink",
                selected_eb_n0_db=downlink_signaling_selected_eb_n0_db,
                bandwidth_failure_reason=downlink_signaling_bandwidth_failure_reason,
                serving_satellite_id=serving_satellite_id,
                serving_beam_id=serving_downlink_signaling_tx_beam_id,
                selected_modulation=downlink_signaling_selected_modulation,
                selected_coding=downlink_signaling_selected_coding,
            )

            record = {
                "Time": helper.current_time,
                "Downlink_Service_C_N0_dB_Hz": downlink_service_c_n0_db_hz,
                "Downlink_Signaling_C_N0_dB_Hz": downlink_signaling_c_n0_db_hz,
                "Uplink_Service_C_N0_dB_Hz": uplink_service_c_n0_db_hz,
                "Uplink_Signaling_C_N0_dB_Hz": uplink_signaling_c_n0_db_hz,
                "Serving_Satellite_ID": serving_satellite_id,
                "Serving_Downlink_Tx_Beam_ID": serving_downlink_tx_beam_id,
                "Serving_Downlink_Signaling_Tx_Beam_ID": serving_downlink_signaling_tx_beam_id,
                "Serving_Uplink_Rx_Beam_ID": serving_uplink_rx_beam_id,
                "Serving_Uplink_Signaling_Rx_Beam_ID": serving_uplink_signaling_rx_beam_id,
                "Distance": distance_m,
                # todo start: stk - 链路质量单程传播时延
                "Propagation_Delay_ms": propagation_delay_ms,
                # todo end: stk - 链路质量单程传播时延
                "Elevation": elevation_deg,
                "Downlink_Service_Demodulation_Threshold_dB": downlink_service_demodulation_threshold_db,
                "Downlink_Signaling_Demodulation_Threshold_dB": downlink_signaling_demodulation_threshold_db,
                "Uplink_Service_Demodulation_Threshold_dB": uplink_service_demodulation_threshold_db,
                "Uplink_Signaling_Demodulation_Threshold_dB": uplink_signaling_demodulation_threshold_db,
                "Downlink_Service_Selected_Information_Rate_bps": downlink_service_selected_information_rate_bps,
                "Downlink_Signaling_Selected_Information_Rate_bps": downlink_signaling_selected_information_rate_bps,
                "Uplink_Service_Selected_Information_Rate_bps": uplink_service_selected_information_rate_bps,
                "Uplink_Signaling_Selected_Information_Rate_bps": uplink_signaling_selected_information_rate_bps,
                "Downlink_Service_Selected_Eb_N0_dB": downlink_service_selected_eb_n0_db,
                "Downlink_Signaling_Selected_Eb_N0_dB": downlink_signaling_selected_eb_n0_db,
                "Uplink_Service_Selected_Eb_N0_dB": uplink_service_selected_eb_n0_db,
                "Uplink_Signaling_Selected_Eb_N0_dB": uplink_signaling_selected_eb_n0_db,
                "Downlink_Service_Link_System_Type": downlink_service_margin_result["link_system_type"],
                "Downlink_Signaling_Link_System_Type": downlink_signaling_margin_result["link_system_type"],
                "Uplink_Service_Link_System_Type": uplink_service_margin_result["link_system_type"],
                "Uplink_Signaling_Link_System_Type": uplink_signaling_margin_result["link_system_type"],
                "Downlink_Link_Margin": downlink_link_margin,
                "Downlink_Signaling_Link_Margin": downlink_signaling_link_margin,
                "Uplink_Link_Margin": uplink_link_margin,
                "Uplink_Signaling_Link_Margin": uplink_signaling_link_margin,
                "Is_Downlink_Link_Available": is_downlink_link_available,
                "Is_Downlink_Signaling_Link_Available": is_downlink_signaling_link_available,
                "Is_Uplink_Link_Available": is_uplink_link_available,
                "Is_Uplink_Signaling_Link_Available": is_uplink_signaling_link_available,
                "Uplink_Service_Rate_bps": uplink_service_rate_bps,
                "Downlink_Service_Rate_bps": downlink_service_rate_bps,
                "Uplink_Signaling_Rate_bps": uplink_signaling_rate_bps,
                "Downlink_Signaling_Rate_bps": downlink_signaling_rate_bps,
                "Uplink_Service_Modulation": uplink_service_modulation,
                "Downlink_Service_Modulation": downlink_service_modulation,
                "Uplink_Signaling_Modulation": uplink_signaling_modulation,
                "Downlink_Signaling_Modulation": downlink_signaling_modulation,
                "Uplink_Service_Allocated_Bandwidth_Hz": uplink_service_allocated_bandwidth_hz,
                "Uplink_Service_Bandwidth_Failure_Reason": uplink_service_bandwidth_failure_reason,
                "Downlink_Service_Allocated_Bandwidth_Hz": downlink_service_allocated_bandwidth_hz,
                "Downlink_Service_Bandwidth_Failure_Reason": downlink_service_bandwidth_failure_reason,
                "Uplink_Signaling_Allocated_Bandwidth_Hz": uplink_signaling_allocated_bandwidth_hz,
                "Uplink_Signaling_Bandwidth_Failure_Reason": uplink_signaling_bandwidth_failure_reason,
                "Downlink_Signaling_Allocated_Bandwidth_Hz": downlink_signaling_allocated_bandwidth_hz,
                "Downlink_Signaling_Bandwidth_Failure_Reason": downlink_signaling_bandwidth_failure_reason,
                "Uplink_Service_Selected_Modulation": uplink_service_selected_modulation,
                "Uplink_Service_Selected_Coding": uplink_service_selected_coding,
                "Uplink_Service_BER": uplink_service_ber_result["ber"],
                "Uplink_Service_BER_Failure_Reason": uplink_service_ber_result["failure_reason"],
                "Downlink_Service_Selected_Modulation": downlink_service_selected_modulation,
                "Downlink_Service_Selected_Coding": downlink_service_selected_coding,
                "Downlink_Service_BER": downlink_service_ber_result["ber"],
                "Downlink_Service_BER_Failure_Reason": downlink_service_ber_result["failure_reason"],
                "Uplink_Signaling_Selected_Modulation": uplink_signaling_selected_modulation,
                "Uplink_Signaling_Selected_Coding": uplink_signaling_selected_coding,
                "Uplink_Signaling_BER": uplink_signaling_ber_result["ber"],
                "Uplink_Signaling_BER_Failure_Reason": uplink_signaling_ber_result["failure_reason"],
                "Downlink_Signaling_Selected_Modulation": downlink_signaling_selected_modulation,
                "Downlink_Signaling_Selected_Coding": downlink_signaling_selected_coding,
                "Downlink_Signaling_BER": downlink_signaling_ber_result["ber"],
                "Downlink_Signaling_BER_Failure_Reason": downlink_signaling_ber_result["failure_reason"],
            }

            if terminal_type not in quality_records:
                quality_records[terminal_type] = {}

            if terminal_id not in quality_records[terminal_type]:
                quality_records[terminal_type][terminal_id] = []

            quality_records[terminal_type][terminal_id].append(record)

            if terminal_type not in current_step_quality_records:
                current_step_quality_records[terminal_type] = {}

            if terminal_id not in current_step_quality_records[terminal_type]:
                current_step_quality_records[terminal_type][terminal_id] = []

            current_step_quality_records[terminal_type][terminal_id].append(record)

    return current_step_quality_records


def export_quality_records_to_csv(project_root, quality_records):
    """仿真结束后，按终端将完整链路质量记录批量写入 Quality CSV。"""
    quality_output_root = Path(project_root) / "Output_Files" / "Quality"

    for terminal_type, terminal_records in quality_records.items():
        if not terminal_records:
            continue

        terminal_output_dir = quality_output_root / terminal_type
        terminal_output_dir.mkdir(parents=True, exist_ok=True)

        for terminal_id, records in terminal_records.items():
            csv_path = terminal_output_dir / f"{terminal_id}.csv"
            with csv_path.open("w", newline="", encoding="utf-8") as csv_file:
                writer = csv.DictWriter(csv_file, fieldnames=QUALITY_FIELDNAMES)
                writer.writeheader()
                writer.writerows(records)


def _is_linked_quality_record(record):
    """服务卫星和下行业务波束均存在时，认为当前有服务关系。"""
    return _has_text_value(record.get("Serving_Satellite_ID")) and _has_text_value(
        record.get("Serving_Downlink_Tx_Beam_ID")
    )


def _get_quality_record_link_key(record):
    """返回业务和信令波束均稳定时保持不变的完整连接键。"""
    if not _is_linked_quality_record(record):
        return None
    return (
        record.get("Serving_Satellite_ID"),
        record.get("Serving_Downlink_Tx_Beam_ID"),
        record.get("Serving_Uplink_Rx_Beam_ID"),
        record.get("Serving_Downlink_Signaling_Tx_Beam_ID"),
        record.get("Serving_Uplink_Signaling_Rx_Beam_ID"),
    )


def _build_link_timeline_fields(link_key):
    """将完整连接键转换为统一时间轴 CSV 字段。"""
    if link_key is None:
        return {
            "Serving_Satellite_ID": None,
            "Serving_Downlink_Tx_Beam_ID": None,
            "Serving_Uplink_Rx_Beam_ID": None,
            "Signaling_Downlink_Tx_Beam_ID": None,
            "Signaling_Uplink_Rx_Beam_ID": None,
        }

    (
        satellite_id,
        downlink_tx_beam_id,
        uplink_rx_beam_id,
        signaling_downlink_tx_beam_id,
        signaling_uplink_rx_beam_id,
    ) = link_key
    return {
        "Serving_Satellite_ID": satellite_id,
        "Serving_Downlink_Tx_Beam_ID": downlink_tx_beam_id,
        "Serving_Uplink_Rx_Beam_ID": uplink_rx_beam_id,
        "Signaling_Downlink_Tx_Beam_ID": signaling_downlink_tx_beam_id,
        "Signaling_Uplink_Rx_Beam_ID": signaling_uplink_rx_beam_id,
    }


def _classify_link_change(previous_link_key, current_link_key):
    """按卫星、业务波束、信令波束的优先级标记直接切换类型。"""
    if previous_link_key[0] != current_link_key[0]:
        return "satellite_handover"
    if previous_link_key[1:3] != current_link_key[1:3]:
        return "service_beam_change"
    return "signaling_beam_change"


def _build_linked_timeline_record(
    terminal_type,
    terminal_id,
    segment_id,
    simulation_start_time,
    simulation_end_time,
    start_time,
    last_sample_time,
    time_step_s,
    link_key,
    change_type,
):
    end_time = last_sample_time + time_step_s
    timeline_record = {
        "Simulation_Start_Time": simulation_start_time,
        "Simulation_End_Time": simulation_end_time,
        "Terminal_Type": terminal_type,
        "Terminal_ID": terminal_id,
        "Segment_ID": segment_id,
        "Link_Status": "linked",
        "Start_Time": start_time,
        "End_Time": end_time,
        "Duration": end_time - start_time,
        "Change_Type": change_type,
    }
    timeline_record.update(_build_link_timeline_fields(link_key))
    return timeline_record


def export_link_service_timeline_from_quality_records(
    project_root,
    quality_records,
    time_step_s,
):
    """把每个终端的业务/信令服务关系整理为统一时间段 CSV。"""
    time_step_s = float(time_step_s)
    if time_step_s <= 0.0:
        raise ValueError("time_step_s must be greater than zero.")

    output_root = Path(project_root) / "Output_Files" / "Link_Service_Timeline"

    for terminal_type, terminal_records in quality_records.items():
        if not terminal_records:
            continue

        terminal_output_dir = output_root / terminal_type
        terminal_output_dir.mkdir(parents=True, exist_ok=True)

        for terminal_id, records in terminal_records.items():
            timed_records = []
            for record in records:
                try:
                    current_time = float(record.get("Time"))
                except (TypeError, ValueError):
                    raise ValueError(
                        "Invalid Quality record time: terminal_id={0}, record={1!r}".format(
                            terminal_id,
                            record,
                        )
                    )
                timed_records.append((current_time, record))
            timed_records.sort(key=lambda item: item[0])

            if timed_records:
                simulation_start_time = timed_records[0][0]
                simulation_end_time = timed_records[-1][0] + time_step_s
            else:
                simulation_start_time = None
                simulation_end_time = None

            timeline_records = []
            active_link_key = None
            active_start_time = None
            active_last_sample_time = None
            active_change_type = None
            has_ever_linked = False

            for current_time, record in timed_records:
                current_link_key = _get_quality_record_link_key(record)

                if current_link_key is None:
                    if active_link_key is not None:
                        timeline_records.append(
                            _build_linked_timeline_record(
                                terminal_type=terminal_type,
                                terminal_id=terminal_id,
                                segment_id=len(timeline_records) + 1,
                                simulation_start_time=simulation_start_time,
                                simulation_end_time=simulation_end_time,
                                start_time=active_start_time,
                                last_sample_time=active_last_sample_time,
                                time_step_s=time_step_s,
                                link_key=active_link_key,
                                change_type=active_change_type,
                            )
                        )
                        active_link_key = None
                        active_start_time = None
                        active_last_sample_time = None
                        active_change_type = None
                    continue

                if active_link_key is None:
                    active_link_key = current_link_key
                    active_start_time = current_time
                    active_last_sample_time = current_time
                    active_change_type = (
                        "reconnection" if has_ever_linked else "initial_access"
                    )
                    has_ever_linked = True
                    continue

                if current_link_key == active_link_key:
                    active_last_sample_time = current_time
                    continue

                timeline_records.append(
                    _build_linked_timeline_record(
                        terminal_type=terminal_type,
                        terminal_id=terminal_id,
                        segment_id=len(timeline_records) + 1,
                        simulation_start_time=simulation_start_time,
                        simulation_end_time=simulation_end_time,
                        start_time=active_start_time,
                        last_sample_time=active_last_sample_time,
                        time_step_s=time_step_s,
                        link_key=active_link_key,
                        change_type=active_change_type,
                    )
                )
                active_change_type = _classify_link_change(
                    active_link_key,
                    current_link_key,
                )
                active_link_key = current_link_key
                active_start_time = current_time
                active_last_sample_time = current_time

            if active_link_key is not None:
                timeline_records.append(
                    _build_linked_timeline_record(
                        terminal_type=terminal_type,
                        terminal_id=terminal_id,
                        segment_id=len(timeline_records) + 1,
                        simulation_start_time=simulation_start_time,
                        simulation_end_time=simulation_end_time,
                        start_time=active_start_time,
                        last_sample_time=active_last_sample_time,
                        time_step_s=time_step_s,
                        link_key=active_link_key,
                        change_type=active_change_type,
                    )
                )

            if not timeline_records:
                no_link_record = {
                    "Simulation_Start_Time": simulation_start_time,
                    "Simulation_End_Time": simulation_end_time,
                    "Terminal_Type": terminal_type,
                    "Terminal_ID": terminal_id,
                    "Segment_ID": None,
                    "Link_Status": "no_link",
                    "Start_Time": None,
                    "End_Time": None,
                    "Duration": None,
                    "Change_Type": None,
                }
                no_link_record.update(_build_link_timeline_fields(None))
                timeline_records.append(no_link_record)

            csv_path = terminal_output_dir / "{0}.csv".format(terminal_id)
            with csv_path.open("w", newline="", encoding="utf-8-sig") as csv_file:
                writer = csv.DictWriter(
                    csv_file,
                    fieldnames=LINK_SERVICE_TIMELINE_FIELDNAMES,
                )
                writer.writeheader()
                writer.writerows(timeline_records)
