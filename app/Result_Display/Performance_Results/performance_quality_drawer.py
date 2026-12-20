# -*- coding: utf-8 -*-
"""
performance_quality_drawer.py
=============================

链路质量评估结果展示绘图脚本。

支持带宽、信息速率、系统支持最大信息速率、链路余量、误码率、传输时延以及链路服务指标：
    - 根据链路质量页面选择的用户类型和用户 ID；
    - 读取 Quality、System_Max_Rate 或统一链路服务时间轴 CSV；
    - 绘制对应终端的指标结果图；
    - 保存到 Output_Files/Performance_Result_Pictures/Performance_Quality_Pictures。
"""

from __future__ import annotations

import argparse
import csv
import math
import re
import types
import unicodedata
from functools import wraps
from itertools import groupby
from pathlib import Path

if __name__ == "__main__" and not __package__:
    from panel_notes import pack_notes
    from system_display_names import format_system_display_text, system_display_name
else:
    from Result_Display.Performance_Results.panel_notes import pack_notes
    from Result_Display.Performance_Results.system_display_names import format_system_display_text, system_display_name

try:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
except ModuleNotFoundError as exc:
    raise ModuleNotFoundError(
        "绘制链路质量结果图需要 matplotlib，请先在当前 Python 环境安装 matplotlib。"
    ) from exc


SAVE_ROOT_DIR_NAME = "Performance_Result_Pictures"
SAVE_DIR_NAME = "Performance_Quality_Pictures"
FOUR_PANEL_FIGSIZE = (16, 10)
BANDWIDTH_HZ_PER_KHZ = 1000.0
INFORMATION_RATE_BPS_PER_KBPS = 1000.0
SIMULATION_TIME_LABEL = "仿真时间（s）"
SUPPORTED_METRIC_BANDWIDTH = "带宽"
SUPPORTED_METRIC_INFORMATION_RATE = "信息速率"
SUPPORTED_METRIC_SYSTEM_MAX_RATE = "系统支持最大信息速率"
SUPPORTED_METRIC_LINK_MARGIN = "链路余量"
SUPPORTED_METRIC_BER = "误码率"
# todo start: stk - 链路质量单程传播时延
SUPPORTED_METRIC_PROPAGATION_DELAY = "传输时延"
# todo end: stk - 链路质量单程传播时延
SUPPORTED_METRIC_COMMUNICATION_CONTINUITY = "通信连续性/建链时间"
SUPPORTED_METRIC_DYNAMIC_ADAPTABILITY = "动态适应性"

SYSTEM_MAX_RATE_LINKS = {"service_uplink": "返向遥测", "service_downlink": "前向遥控"}
SYSTEM_MAX_RATE_SYSTEM_STYLES = (
    ("XW", "tab:blue", "o"),
    ("WB1", "tab:orange", "s"),
    ("WB2", "tab:green", "^"),
    ("REL", "tab:red", "D"),
)
SYSTEM_MAX_RATE_REASON_LABELS = {
    "no_satellites_in_system": "本次场景没有该系统的卫星",
    "no_visible_satellite": "无满足仰角要求的可见卫星",
    "eb_n0_below_demodulation_threshold": "Eb/N₀ 低于解调门限",
    "missing_tx_beam": "缺少发射波束",
    "missing_rx_beam": "缺少接收波束",
    "missing_reference_rx_beam": "缺少参考接收波束",
    "non_finite_c_n0": "载噪比无效",
    "terminal_parameter_error": "终端参数错误",
    "link_budget_error": "链路预算计算失败",
    "missing_evaluation_sample": "该时刻无评估记录",
    "missing_rate_value": "未记录有效速率",
}

TIMELINE_REQUIRED_FIELDS = {
    "Simulation_Start_Time",
    "Simulation_End_Time",
    "Link_Status",
    "Start_Time",
    "End_Time",
    "Duration",
    "Serving_Satellite_ID",
    "Change_Type",
}

CHANGE_TYPE_MARKERS = {
    "initial_access": "o",
    "reconnection": "P",
    "satellite_handover": "^",
    "service_beam_change": "D",
    "signaling_beam_change": "s",
}

CHANGE_TYPE_LABELS = {
    "initial_access": "初始接入",
    "reconnection": "重新接入",
    "satellite_handover": "卫星切换",
    "service_beam_change": "业务波束切换",
    "signaling_beam_change": "信令波束切换",
}

# 每个元组的第一个字段是后续统一命名，后面的字段用于兼容当前已有结果。
LINK_MARGIN_PANEL_SPECS = (
    (
        "返向遥测链路余量",
        ("Uplink_Service_Link_Margin", "Uplink_Link_Margin"),
        ("Uplink_Service_Link_Margin_Failure_Reason",),
        "tab:blue",
        "o",
    ),
    (
        "前向遥控链路余量",
        ("Downlink_Service_Link_Margin", "Downlink_Link_Margin"),
        ("Downlink_Service_Link_Margin_Failure_Reason",),
        "tab:orange",
        "s",
    ),
    (
        "信令上行链路余量",
        ("Uplink_Signaling_Link_Margin",),
        ("Uplink_Signaling_Link_Margin_Failure_Reason",),
        "tab:green",
        "^",
    ),
    (
        "信令下行链路余量",
        ("Downlink_Signaling_Link_Margin",),
        ("Downlink_Signaling_Link_Margin_Failure_Reason",),
        "tab:red",
        "D",
    ),
)

BER_PANEL_SPECS = (
    (
        "返向遥测误码率",
        ("Uplink_Service_BER",),
        ("Uplink_Service_BER_Failure_Reason",),
        ("Uplink_Service_Selected_Modulation",),
        ("Uplink_Service_Selected_Coding",),
        "tab:blue",
        "o",
    ),
    (
        "前向遥控误码率",
        ("Downlink_Service_BER",),
        ("Downlink_Service_BER_Failure_Reason",),
        ("Downlink_Service_Selected_Modulation",),
        ("Downlink_Service_Selected_Coding",),
        "tab:orange",
        "s",
    ),
    (
        "信令上行误码率",
        ("Uplink_Signaling_BER",),
        ("Uplink_Signaling_BER_Failure_Reason",),
        ("Uplink_Signaling_Selected_Modulation",),
        ("Uplink_Signaling_Selected_Coding",),
        "tab:green",
        "^",
    ),
    (
        "信令下行误码率",
        ("Downlink_Signaling_BER",),
        ("Downlink_Signaling_BER_Failure_Reason",),
        ("Downlink_Signaling_Selected_Modulation",),
        ("Downlink_Signaling_Selected_Coding",),
        "tab:red",
        "D",
    ),
)

DYNAMIC_C_N0_PANEL_SPECS = (
    (
        "返向遥测载噪比（C/N0）",
        ("Uplink_Service_C_N0_dB_Hz", "Uplink_Service_SNR", "Uplink_SNR"),
        "tab:blue",
        "o",
    ),
    (
        "前向遥控载噪比（C/N0）",
        (
            "Downlink_Service_C_N0_dB_Hz",
            "Downlink_Service_SNR",
            "Downlink_SNR",
        ),
        "tab:orange",
        "s",
    ),
    (
        "信令上行载噪比（C/N0）",
        ("Uplink_Signaling_C_N0_dB_Hz", "Uplink_Signaling_SNR"),
        "tab:green",
        "^",
    ),
    (
        "信令下行载噪比（C/N0）",
        ("Downlink_Signaling_C_N0_dB_Hz", "Downlink_Signaling_SNR"),
        "tab:red",
        "D",
    ),
)

USER_TYPE_TO_DIR = {
    "飞行终端": "Flying_Terminal",
    "Flying_Terminal": "Flying_Terminal",
    "固定终端": "Fixed_Terminal",
    "Fixed_Terminal": "Fixed_Terminal",
    "测控站": "TTC_Station",
    "TTC_Station": "TTC_Station",
}

TERMINAL_PREFIX_BY_DIR = {
    "Flying_Terminal": "Flying_Terminal",
    "Fixed_Terminal": "Fixed_Terminal",
    "TTC_Station": "TTC_Station",
}

FAILURE_REASON_LABELS = {
    "success": "成功",
    "no_serving_satellite_or_beam": "无服务卫星或服务波束",
    "insufficient_beam_bandwidth": "波束可用带宽不足",
    "link_parameter_table_not_found": "未找到链路传输能力表",
    "link_parameter_sheet_not_found": "未找到对应的链路传输能力工作表",
    "no_matching_modulation": "未找到匹配的调制方式",
    "no_matching_coding": "未找到匹配的编码方式",
    "required_rate_not_satisfied": "无法满足所需信息速率",
    "eb_n0_below_demodulation_threshold": (
        "每比特能量与噪声功率谱密度之比（Eb/N0）低于解调门限"
    ),
    "bandwidth_allocation_failed": "带宽分配失败",
    "no_selected_modulation_or_coding": "未选定调制或编码方式",
    "no_selected_eb_n0": (
        "缺少所选方案的每比特能量与噪声功率谱密度之比（Eb/N0）"
    ),
    "no_eb_n0": "缺少每比特能量与噪声功率谱密度之比（Eb/N0）数据",
    "demodulation_table_not_found": "未找到链路解调能力表",
    "demodulation_sheet_not_found": "未找到对应的链路解调能力工作表",
    "eb_n0_out_of_demodulation_table_range": (
        "每比特能量与噪声功率谱密度之比（Eb/N0）超出解调能力表范围"
    ),
    "snr_below_threshold": "信噪比低于门限",
    "multiple_demodulation_tables_found": "检测到多个链路解调能力表",
    "duplicate_modulation_coding": "调制编码组合重复",
    "invalid_eb_n0_column": "每比特能量与噪声功率谱密度之比（Eb/N0）列格式无效",
    "missing_required_eb_n0_column": (
        "缺少必需的每比特能量与噪声功率谱密度之比（Eb/N0）列"
    ),
    "invalid_ber_value": "误码率数值无效",
    "missing_modulation_or_coding": "缺少调制或编码信息",
    "system_input_dir_not_found": "未找到对应系统的输入目录",
}

FIELD_DISPLAY_LABELS = {
    field: spec[0]
    for spec in LINK_MARGIN_PANEL_SPECS + BER_PANEL_SPECS + DYNAMIC_C_N0_PANEL_SPECS
    for field in spec[1]
}
FIELD_DISPLAY_LABELS["Propagation_Delay_ms"] = "传播时延"


def _with_chinese_font(plotter):
    """仅在本模块绘图期间应用中文字体，避免影响其他结果图。"""
    @wraps(plotter)
    def wrapped(*args, **kwargs):
        available_fonts = {font.name for font in font_manager.fontManager.ttflist}
        families = [
            name for name in (
                "Microsoft YaHei", "SimHei", "Noto Sans CJK SC",
                "Source Han Sans SC", "WenQuanYi Micro Hei", "SimSun",
            ) if name in available_fonts
        ]
        with matplotlib.rc_context({
            "font.family": families + ["sans-serif"],
            "axes.unicode_minus": False,
        }):
            return plotter(*args, **kwargs)
    return wrapped


def _terminal_display_name(terminal_id):
    text = normalize_text(terminal_id)
    for prefix, label in (
        ("Flying_Terminal_", "飞行终端"),
        ("Fixed_Terminal_", "固定终端"),
        ("TTC_Station_", "测控站"),
    ):
        if text.startswith(prefix):
            return label + text[len(prefix):]
    return text


def _field_display_name(field_name):
    return FIELD_DISPLAY_LABELS.get(field_name, field_name)


def _wrap_display_text(text, max_width=44):
    """按中英文显示宽度换行，保留完整名称和英文标识。"""
    lines = []
    for source_line in str(text).split("\n"):
        line = ""
        width = 0
        for token in re.findall(r"（[A-Za-z0-9_./+-]+）|[A-Za-z0-9_./+-]+|[^\n]", source_line):
            token_width = sum(
                2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
                for char in token
            )
            if line and width + token_width > max_width:
                lines.append(line)
                line = ""
                width = 0
            line += token
            width += token_width
        lines.append(line)
    return "\n".join(lines)


def normalize_text(value):
    """将空字符串统一整理为空字符串，非空值去掉首尾空格。"""
    if value is None:
        return ""
    return str(value).strip()


def optional_float(value):
    """将 CSV 字段转成 float；空值或非法值返回 None。"""
    text = normalize_text(value)
    if not text:
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def optional_bool_float(value):
    """将 CSV 中的 True/False 链路状态转成 1.0/0.0；空值返回 None。"""
    text = normalize_text(value).lower()
    if not text:
        return None
    if text in ("true", "1", "yes", "y", "available"):
        return 1.0
    if text in ("false", "0", "no", "n", "unavailable"):
        return 0.0
    return None


def resolve_project_root():
    """根据当前脚本位置定位工程根目录。"""
    return Path(__file__).resolve().parents[2]


def load_ui_config_module(project_root):
    """读取 Python_UI/ui_config/ui_config.py，供无命令行参数时取页面选择。"""
    ui_config_path = project_root / "Python_UI" / "ui_config" / "ui_config.py"
    if not ui_config_path.exists():
        return None

    module = types.ModuleType("performance_quality_drawer_ui_config")
    module.__file__ = str(ui_config_path)
    source = ui_config_path.read_text(encoding="utf-8")
    exec(compile(source, str(ui_config_path), "exec"), module.__dict__)
    return module


def read_link_quality_result_selection(project_root):
    """
    从 UI 配置读取链路质量结果展示选择。

    返回：
        dict，包含 metric_selection、user_type、user_id。
    """
    module = load_ui_config_module(project_root)
    if module is None:
        return {
            "metric_selection": "",
            "user_type": "",
            "user_id": "",
        }

    link_quality_config = getattr(module, "LINK_QUALITY_CONFIG", {}) or {}
    if not isinstance(link_quality_config, dict):
        link_quality_config = {}

    result_display = link_quality_config.get("result_display", {}) or {}
    if not isinstance(result_display, dict):
        result_display = {}

    return {
        "metric_selection": normalize_text(result_display.get("metric_selection")),
        "user_type": normalize_text(result_display.get("user_type")),
        "user_id": normalize_text(result_display.get("user_id")),
    }


def resolve_terminal_type_dir(user_type):
    """将页面上的用户类型转换为输出目录名称。"""
    return USER_TYPE_TO_DIR.get(normalize_text(user_type), "")


def build_terminal_id(terminal_type_dir, user_id):
    """
    根据用户类型目录和用户 ID 生成终端 ID。

    页面用户 ID 现在是 0、1、2 这种索引；这里转换成 Flying_Terminal_0、
    Fixed_Terminal_0 或 TTC_Station_0。若传入已经是完整终端 ID，则直接使用。
    """
    user_id_text = normalize_text(user_id)
    if not terminal_type_dir or not user_id_text:
        return ""

    prefix = TERMINAL_PREFIX_BY_DIR.get(terminal_type_dir, terminal_type_dir)
    if user_id_text.startswith(prefix + "_"):
        return user_id_text
    return "{}_{}".format(prefix, user_id_text)


def find_first_bandwidth_csv(project_root):
    """
    当页面还没有选择用户类型或用户 ID 时，兜底选择第一个已有带宽 CSV。
    """
    bandwidth_root = project_root / "Output_Files" / "Quality"
    for terminal_type_dir in ("Flying_Terminal", "Fixed_Terminal", "TTC_Station"):
        terminal_dir = bandwidth_root / terminal_type_dir
        if not terminal_dir.exists():
            continue
        csv_files = sorted(terminal_dir.glob("*.csv"))
        if csv_files:
            return csv_files[0], terminal_type_dir, csv_files[0].stem
    return None, "", ""


def resolve_bandwidth_csv_path(project_root, user_type, user_id):
    """
    根据页面用户类型和用户 ID 定位带宽 CSV。
    """
    terminal_type_dir = resolve_terminal_type_dir(user_type)
    terminal_id = build_terminal_id(terminal_type_dir, user_id)

    if terminal_type_dir and terminal_id:
        csv_path = (
            project_root
            / "Output_Files"
            / "Quality"
            / terminal_type_dir
            / "{}.csv".format(terminal_id)
        )
        if csv_path.exists():
            return csv_path, terminal_type_dir, terminal_id
        raise FileNotFoundError("未找到带宽分配结果文件：{}".format(csv_path))

    csv_path, terminal_type_dir, terminal_id = find_first_bandwidth_csv(project_root)
    if csv_path is None:
        raise FileNotFoundError("未找到任何带宽分配结果 CSV，请先运行链路质量评估。")
    return csv_path, terminal_type_dir, terminal_id


def resolve_quality_csv_path(project_root, user_type, user_id):
    """根据页面用户类型和用户 ID 定位 Quality CSV。"""
    terminal_type_dir = resolve_terminal_type_dir(user_type)
    terminal_id = build_terminal_id(terminal_type_dir, user_id)

    if terminal_type_dir and terminal_id:
        csv_path = (
            project_root
            / "Output_Files"
            / "Quality"
            / terminal_type_dir
            / "{}.csv".format(terminal_id)
        )
        if csv_path.exists():
            return csv_path, terminal_type_dir, terminal_id
        raise FileNotFoundError("未找到链路质量结果文件：{}".format(csv_path))

    quality_root = project_root / "Output_Files" / "Quality"
    for candidate_type_dir in ("Flying_Terminal", "Fixed_Terminal", "TTC_Station"):
        candidate_dir = quality_root / candidate_type_dir
        if not candidate_dir.exists():
            continue
        csv_files = sorted(candidate_dir.glob("*.csv"))
        if csv_files:
            return csv_files[0], candidate_type_dir, csv_files[0].stem

    raise FileNotFoundError("未找到任何链路质量结果 CSV，请先运行链路质量评估。")


def resolve_link_service_timeline_csv_path(project_root, user_type, user_id):
    """根据页面用户类型和用户 ID 定位统一链路时间轴 CSV。"""
    terminal_type_dir = resolve_terminal_type_dir(user_type)
    terminal_id = build_terminal_id(terminal_type_dir, user_id)
    timeline_root = project_root / "Output_Files" / "Link_Service_Timeline"

    if terminal_type_dir and terminal_id:
        csv_path = timeline_root / terminal_type_dir / "{}.csv".format(terminal_id)
        if csv_path.exists():
            return csv_path, terminal_type_dir, terminal_id
        raise FileNotFoundError("未找到链路服务时间轴结果文件：{}".format(csv_path))

    for candidate_type_dir in ("Flying_Terminal", "Fixed_Terminal", "TTC_Station"):
        candidate_dir = timeline_root / candidate_type_dir
        if not candidate_dir.exists():
            continue
        csv_files = sorted(candidate_dir.glob("*.csv"))
        if csv_files:
            return csv_files[0], candidate_type_dir, csv_files[0].stem

    raise FileNotFoundError("未找到任何链路服务时间轴 CSV，请先运行链路质量评估。")


def read_quality_csv(csv_path):
    """读取 Quality CSV，并保留表头供预留字段检测使用。"""
    with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        rows = list(reader)
        fieldnames = list(reader.fieldnames or [])

    if not rows:
        raise ValueError("链路质量 CSV 没有数据行：{}".format(csv_path))

    times = [optional_float(row.get("Time", row.get("current_time"))) for row in rows]
    satellite_ids = [normalize_text(row.get("Serving_Satellite_ID")) for row in rows]
    return rows, fieldnames, times, satellite_ids


def read_link_service_timeline_csv(csv_path):
    """读取并校验统一链路服务时间轴 CSV。"""
    with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        rows = list(reader)
        fieldnames = set(reader.fieldnames or [])

    missing_fields = sorted(TIMELINE_REQUIRED_FIELDS - fieldnames)
    if missing_fields:
        raise ValueError(
            "链路服务时间轴 CSV 缺少字段：{}".format(", ".join(missing_fields))
        )
    if not rows:
        raise ValueError("链路服务时间轴 CSV 没有数据行：{}".format(csv_path))

    simulation_start_time = optional_float(rows[0].get("Simulation_Start_Time"))
    simulation_end_time = optional_float(rows[0].get("Simulation_End_Time"))
    linked_segments = []
    for row in rows:
        if normalize_text(row.get("Link_Status")) != "linked":
            continue
        start_time = optional_float(row.get("Start_Time"))
        end_time = optional_float(row.get("End_Time"))
        duration = optional_float(row.get("Duration"))
        satellite_id = normalize_text(row.get("Serving_Satellite_ID"))
        if start_time is None or end_time is None or not satellite_id:
            continue
        linked_segments.append(
            {
                "start_time": start_time,
                "end_time": end_time,
                "duration": duration if duration is not None else end_time - start_time,
                "satellite_id": satellite_id,
                "change_type": normalize_text(row.get("Change_Type")),
            }
        )

    linked_segments.sort(key=lambda segment: segment["start_time"])
    return simulation_start_time, simulation_end_time, linked_segments


def resolve_existing_field(fieldnames, candidates):
    """按候选顺序返回 CSV 中已经存在的字段名。"""
    for field_name in candidates:
        if field_name in fieldnames:
            return field_name
    return ""


def read_float_series(rows, field_name):
    """读取数值序列；预留字段不存在时返回等长空序列。"""
    if not field_name:
        return [None] * len(rows)
    return [optional_float(row.get(field_name)) for row in rows]


def read_text_series(rows, field_name):
    """读取文本序列；预留字段不存在时返回等长空序列。"""
    if not field_name:
        return [""] * len(rows)
    return [normalize_text(row.get(field_name)) for row in rows]


def read_bool_float_series(rows, field_name):
    """读取 True/False 状态序列，并转成适合绘图的 1/0 数值。"""
    if not field_name:
        return [None] * len(rows)
    return [optional_bool_float(row.get(field_name)) for row in rows]


def read_terminal_bandwidth_csv(csv_path):
    """
    读取单个终端的带宽分配 CSV。

    返回时间、服务卫星，以及业务/信令上下行的带宽和失败原因。
    """
    times = []
    service_uplink_bandwidth_values = []
    service_downlink_bandwidth_values = []
    signaling_uplink_bandwidth_values = []
    signaling_downlink_bandwidth_values = []
    satellite_ids = []
    service_uplink_failure_reasons = []
    service_downlink_failure_reasons = []
    signaling_uplink_failure_reasons = []
    signaling_downlink_failure_reasons = []

    with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        for row in reader:
            times.append(optional_float(row.get("current_time")))
            service_uplink_bandwidth_values.append(
                optional_float(row.get("service_uplink_allocated_bandwidth_hz"))
            )
            service_downlink_bandwidth_values.append(
                optional_float(row.get("service_downlink_allocated_bandwidth_hz"))
            )
            signaling_uplink_bandwidth_values.append(
                optional_float(row.get("signaling_uplink_allocated_bandwidth_hz"))
            )
            signaling_downlink_bandwidth_values.append(
                optional_float(row.get("signaling_downlink_allocated_bandwidth_hz"))
            )
            satellite_ids.append(normalize_text(row.get("serving_satellite_id")))
            service_uplink_failure_reasons.append(
                normalize_text(row.get("service_uplink_failure_reason"))
            )
            service_downlink_failure_reasons.append(
                normalize_text(row.get("service_downlink_failure_reason"))
            )
            signaling_uplink_failure_reasons.append(
                normalize_text(row.get("signaling_uplink_failure_reason"))
            )
            signaling_downlink_failure_reasons.append(
                normalize_text(row.get("signaling_downlink_failure_reason"))
            )

    return (
        times,
        service_uplink_bandwidth_values,
        service_downlink_bandwidth_values,
        signaling_uplink_bandwidth_values,
        signaling_downlink_bandwidth_values,
        satellite_ids,
        service_uplink_failure_reasons,
        service_downlink_failure_reasons,
        signaling_uplink_failure_reasons,
        signaling_downlink_failure_reasons,
    )


def read_terminal_bandwidth_from_quality_csv(csv_path):
    """Read bandwidth display series from the link-quality module's Quality CSV."""
    rows, fieldnames, times, satellite_ids = read_quality_csv(csv_path)

    return (
        times,
        read_float_series(
            rows,
            resolve_existing_field(fieldnames, ("Uplink_Service_Allocated_Bandwidth_Hz",)),
        ),
        read_float_series(
            rows,
            resolve_existing_field(fieldnames, ("Downlink_Service_Allocated_Bandwidth_Hz",)),
        ),
        read_float_series(
            rows,
            resolve_existing_field(fieldnames, ("Uplink_Signaling_Allocated_Bandwidth_Hz",)),
        ),
        read_float_series(
            rows,
            resolve_existing_field(fieldnames, ("Downlink_Signaling_Allocated_Bandwidth_Hz",)),
        ),
        satellite_ids,
        read_text_series(
            rows,
            resolve_existing_field(fieldnames, ("Uplink_Service_Bandwidth_Failure_Reason",)),
        ),
        read_text_series(
            rows,
            resolve_existing_field(fieldnames, ("Downlink_Service_Bandwidth_Failure_Reason",)),
        ),
        read_text_series(
            rows,
            resolve_existing_field(fieldnames, ("Uplink_Signaling_Bandwidth_Failure_Reason",)),
        ),
        read_text_series(
            rows,
            resolve_existing_field(fieldnames, ("Downlink_Signaling_Bandwidth_Failure_Reason",)),
        ),
    )


def read_terminal_information_rate_from_quality_csv(csv_path):
    """读取带宽分配成功后实际选中的四类信息速率，单位 bps。"""
    rows, fieldnames, times, satellite_ids = read_quality_csv(csv_path)
    rate_fields = (
        "Uplink_Service_Selected_Information_Rate_bps",
        "Downlink_Service_Selected_Information_Rate_bps",
        "Uplink_Signaling_Selected_Information_Rate_bps",
        "Downlink_Signaling_Selected_Information_Rate_bps",
    )
    missing_fields = [field_name for field_name in rate_fields if field_name not in fieldnames]
    if missing_fields:
        raise ValueError(
            "链路质量 CSV 缺少信息速率字段：{}".format(", ".join(missing_fields))
        )

    return (
        times,
        *(read_float_series(rows, field_name) for field_name in rate_fields),
        satellite_ids,
        read_text_series(
            rows,
            resolve_existing_field(fieldnames, ("Uplink_Service_Bandwidth_Failure_Reason",)),
        ),
        read_text_series(
            rows,
            resolve_existing_field(fieldnames, ("Downlink_Service_Bandwidth_Failure_Reason",)),
        ),
        read_text_series(
            rows,
            resolve_existing_field(fieldnames, ("Uplink_Signaling_Bandwidth_Failure_Reason",)),
        ),
        read_text_series(
            rows,
            resolve_existing_field(fieldnames, ("Downlink_Signaling_Bandwidth_Failure_Reason",)),
        ),
    )


# 修改：链路质量预览和下载共用此入口，仅显示时间轴名称，保留原有分段计算和调用方式。
def _add_panel_notes(ax, notes):
    ax.set_xlabel(SIMULATION_TIME_LABEL)


# 修改：段首和段尾均为实际采样时刻，单点只列一次时间。
def _sample_span(first, last):
    return f"{first:g} s" if first == last else f"{first:g}–{last:g} s"


def _four_panel_figure():
    """创建两行两列共用时间轴的结果图。"""
    fig, axes = plt.subplots(2, 2, figsize=FOUR_PANEL_FIGSIZE, sharex=True)
    fig.subplots_adjust(left=0.07, right=0.98, wspace=0.14)
    return fig, axes


def _layout_result_figure(fig):
    # 修改：每幅子图保留横轴刻度和单位，取消多行说明的额外高度和行间距。
    for ax in fig.axes:
        ax.tick_params(axis="x", labelbottom=True)
        if not ax.get_xlabel():
            ax.set_xlabel(SIMULATION_TIME_LABEL)
    fig.tight_layout(h_pad=1.08,
                     rect=(0, 0, 1, 0.96) if fig._suptitle else (0, 0, 1, 1))
# 修改结束：链路质量图统一排版。


def format_failure_reason(value):
    """只转换显示文案，不改动结果文件中的失败原因。"""
    text = normalize_text(value)
    return format_system_display_text(FAILURE_REASON_LABELS.get(text, text)) if text else "成功"


# 修改开始：带宽、信息速率、误码率按实际曲线和空白分段，不再限制为 12 条。
def _add_quality_notes(ax, times, values, satellite_ids, failure_reasons,
                       modulation_values=None, coding_values=None):
    def segment_key(i):
        # 0 是有效带宽/速率，只有缺失或非有限值才视为空白。
        blank = values[i] is None or not math.isfinite(values[i])
        return (blank, satellite_ids[i], failure_reasons[i],
                modulation_values[i] if modulation_values else "",
                coding_values[i] if coding_values else "")

    entries = []
    valid = (i for i, time in enumerate(times) if time is not None and math.isfinite(time))
    for state, indices in groupby(valid, key=segment_key):
        blank, satellite, reason, modulation, coding = state
        segment = list(indices)
        first, last = segment[0], segment[-1]
        status = "无有效数据" if blank and not reason else format_failure_reason(reason)
        details = [_sample_span(times[first], times[last]),
                   f"服务卫星：{satellite or '无'}", f"状态：{status}"]
        if modulation or coding:
            details.append(f"调制编码：{modulation or '无'} / {coding or '无'}")
        entries.append("  ".join(details))

    # 修改：时间顺序不变，能放下的连续段并排，长说明单独换行。
    ax.xaxis.label.set_fontsize(9)
    _add_panel_notes(ax, pack_notes(ax, entries))
# 修改结束：链路质量分段说明。


def plot_bandwidth_panel(
    ax,
    times,
    bandwidth_values,
    satellite_ids,
    failure_reasons,
    title,
    color,
    marker,
):
    """在一个子图中绘制一种链路类型的带宽结果。"""
    bandwidth_values_khz = [
        value / BANDWIDTH_HZ_PER_KHZ if value is not None else None
        for value in bandwidth_values
    ]
    mark_interval = max(1, len(times) // 20)
    ax.plot(
        times,
        bandwidth_values_khz,
        color=color,
        marker=marker,
        markevery=mark_interval,
        linewidth=1.5,
        markersize=4,
    )

    valid_times = [time_value for time_value in times if time_value is not None]
    if valid_times:
        ax.set_xlim(min(valid_times), max(valid_times))

    valid_values = [value for value in bandwidth_values_khz if value is not None]
    if valid_values:
        y_min = min(0.0, min(valid_values))
        y_max = max(valid_values)
        y_margin = max((y_max - y_min) * 0.08, 1.0)
        ax.set_ylim(y_min - y_margin, y_max + y_margin)
    else:
        ax.set_ylim(-1.0, 1.0)

    # 修改：说明随横轴排版，不再覆盖曲线。
    _add_quality_notes(ax, times, bandwidth_values_khz, satellite_ids, failure_reasons)

    ax.set_title(title)
    ax.set_ylabel("占用带宽（kHz）")
    ax.grid(True)


@_with_chinese_font
def plot_and_save_terminal_bandwidth(csv_path, terminal_id, save_dir):
    """
    为一个终端绘制业务/信令上下行四宫格带宽图并保存。
    """
    (
        times,
        service_uplink_bandwidth_values,
        service_downlink_bandwidth_values,
        signaling_uplink_bandwidth_values,
        signaling_downlink_bandwidth_values,
        satellite_ids,
        service_uplink_failure_reasons,
        service_downlink_failure_reasons,
        signaling_uplink_failure_reasons,
        signaling_downlink_failure_reasons,
    ) = read_terminal_bandwidth_from_quality_csv(csv_path)

    if not times:
        raise ValueError("带宽 CSV 没有数据行：{}".format(csv_path))

    fig, axes = _four_panel_figure()
    panel_specs = (
        (
            axes[0, 0],
            service_uplink_bandwidth_values,
            service_uplink_failure_reasons,
            "返向遥测占用带宽",
            "tab:blue",
            "o",
        ),
        (
            axes[0, 1],
            service_downlink_bandwidth_values,
            service_downlink_failure_reasons,
            "前向遥控占用带宽",
            "tab:orange",
            "s",
        ),
        (
            axes[1, 0],
            signaling_uplink_bandwidth_values,
            signaling_uplink_failure_reasons,
            "信令上行占用带宽",
            "tab:green",
            "^",
        ),
        (
            axes[1, 1],
            signaling_downlink_bandwidth_values,
            signaling_downlink_failure_reasons,
            "信令下行占用带宽",
            "tab:red",
            "D",
        ),
    )
    for ax, values, reasons, title, color, marker in panel_specs:
        plot_bandwidth_panel(
            ax,
            times,
            values,
            satellite_ids,
            reasons,
            title,
            color,
            marker,
        )

    fig.suptitle("{}占用带宽".format(_terminal_display_name(terminal_id)), fontsize=14)
    _layout_result_figure(fig)
    save_dir.mkdir(parents=True, exist_ok=True)
    save_path = save_dir / "{}_bandwidth.png".format(terminal_id)
    fig.savefig(str(save_path), dpi=300)
    plt.close(fig)
    return save_path


def plot_information_rate_panel(
    ax,
    times,
    information_rate_values,
    satellite_ids,
    failure_reasons,
    title,
    color,
    marker,
):
    """在一个子图中绘制带宽分配成功后实际选中的信息速率。"""
    information_rate_values_kbps = [
        value / INFORMATION_RATE_BPS_PER_KBPS if value is not None else None
        for value in information_rate_values
    ]
    mark_interval = max(1, len(times) // 20)
    ax.plot(
        times,
        information_rate_values_kbps,
        color=color,
        marker=marker,
        markevery=mark_interval,
        linewidth=1.5,
        markersize=4,
    )

    valid_times = [time_value for time_value in times if time_value is not None]
    if valid_times:
        ax.set_xlim(min(valid_times), max(valid_times))

    valid_values = [value for value in information_rate_values_kbps if value is not None]
    if valid_values:
        y_min = min(0.0, min(valid_values))
        y_max = max(valid_values)
        y_margin = max((y_max - y_min) * 0.08, max(abs(y_max) * 0.03, 1.0))
        ax.set_ylim(y_min - y_margin, y_max + y_margin)
    else:
        ax.set_ylim(-1.0, 1.0)

    # 修改：说明随横轴排版，不再覆盖曲线。
    _add_quality_notes(ax, times, information_rate_values_kbps, satellite_ids, failure_reasons)

    ax.set_title(title)
    ax.set_ylabel("信息速率（kbps）")
    ax.grid(True)


@_with_chinese_font
def plot_and_save_terminal_information_rate(csv_path, terminal_id, save_dir):
    """为一个终端绘制业务/信令上下行四宫格信息速率图并保存。"""
    (
        times,
        service_uplink_information_rate_values,
        service_downlink_information_rate_values,
        signaling_uplink_information_rate_values,
        signaling_downlink_information_rate_values,
        satellite_ids,
        service_uplink_failure_reasons,
        service_downlink_failure_reasons,
        signaling_uplink_failure_reasons,
        signaling_downlink_failure_reasons,
    ) = read_terminal_information_rate_from_quality_csv(csv_path)

    if not times:
        raise ValueError("链路质量 CSV 没有信息速率数据行：{}".format(csv_path))

    fig, axes = _four_panel_figure()
    panel_specs = (
        (
            axes[0, 0],
            service_uplink_information_rate_values,
            service_uplink_failure_reasons,
            "返向遥测信息速率",
            "tab:blue",
            "o",
        ),
        (
            axes[0, 1],
            service_downlink_information_rate_values,
            service_downlink_failure_reasons,
            "前向遥控信息速率",
            "tab:orange",
            "s",
        ),
        (
            axes[1, 0],
            signaling_uplink_information_rate_values,
            signaling_uplink_failure_reasons,
            "信令上行信息速率",
            "tab:green",
            "^",
        ),
        (
            axes[1, 1],
            signaling_downlink_information_rate_values,
            signaling_downlink_failure_reasons,
            "信令下行信息速率",
            "tab:red",
            "D",
        ),
    )
    for ax, values, reasons, title, color, marker in panel_specs:
        plot_information_rate_panel(
            ax,
            times,
            values,
            satellite_ids,
            reasons,
            title,
            color,
            marker,
        )

    fig.suptitle("{}信息速率".format(_terminal_display_name(terminal_id)), fontsize=14)
    _layout_result_figure(fig)
    save_dir.mkdir(parents=True, exist_ok=True)
    save_path = save_dir / "{}_information_rate.png".format(terminal_id)
    fig.savefig(str(save_path), dpi=300)
    plt.close(fig)
    return save_path


def draw_bandwidth_result(project_root, user_type="", user_id=""):
    """绘制链路质量“带宽”结果图。"""
    csv_path, _, terminal_id = resolve_quality_csv_path(
        project_root,
        user_type,
        user_id,
    )
    save_dir = project_root / "Output_Files" / SAVE_ROOT_DIR_NAME / SAVE_DIR_NAME
    return plot_and_save_terminal_bandwidth(
        csv_path=csv_path,
        terminal_id=terminal_id,
        save_dir=save_dir,
    )


def draw_information_rate_result(project_root, user_type="", user_id=""):
    """绘制链路质量“信息速率”结果图。"""
    csv_path, _, terminal_id = resolve_quality_csv_path(
        project_root,
        user_type,
        user_id,
    )
    save_dir = project_root / "Output_Files" / SAVE_ROOT_DIR_NAME / SAVE_DIR_NAME
    return plot_and_save_terminal_information_rate(
        csv_path=csv_path,
        terminal_id=terminal_id,
        save_dir=save_dir,
    )


def resolve_system_max_rate_csv_path(project_root, user_type, user_id):
    """Locate the selected node's output from SystemMaxRateEvaluator."""
    root = project_root / "Output_Files" / "System_Max_Rate"
    terminal_type = resolve_terminal_type_dir(user_type)
    if user_type and not terminal_type:
        raise ValueError("不支持的用户类型：{}".format(user_type))
    terminal_id = build_terminal_id(terminal_type, user_id)
    if terminal_id:
        path = root / terminal_type / "{}.csv".format(terminal_id)
        if path.is_file():
            return path, terminal_id
        raise FileNotFoundError("未找到 {} 的系统支持最大信息速率结果，请启用该评估并重新运行链路质量评估。".format(terminal_id))

    terminal_types = (terminal_type,) if terminal_type else TERMINAL_PREFIX_BY_DIR
    for kind in terminal_types:
        files = sorted((root / kind).glob("*.csv"))
        if files:
            return files[0], files[0].stem
    raise FileNotFoundError("未找到系统支持最大信息速率结果，请启用该评估并重新运行链路质量评估。")


def read_terminal_system_max_rate_csv(csv_path):
    """Read per-system rates in kbps and align them on the same time axis."""
    rate_fields = [link + "_max_information_rate_kbps" for link in SYSTEM_MAX_RATE_LINKS]
    rows_by_system = {}
    times = set()
    with csv_path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = {"time_s", "system_id", *rate_fields} - set(reader.fieldnames or ())
        if missing:
            raise ValueError("系统支持最大信息速率 CSV 缺少字段：{}".format("、".join(sorted(missing))))
        for row in reader:
            time = optional_float(row["time_s"])
            system_id = normalize_text(row["system_id"])
            if time is None or not math.isfinite(time) or not system_id:
                continue
            times.add(time)
            rows_by_system.setdefault(system_id, {})[time] = row
    if not times:
        raise ValueError("系统支持最大信息速率 CSV 没有有效数据：{}".format(csv_path))

    times = sorted(times)
    rates = {}
    reasons = {}
    for system_id, rows in rows_by_system.items():
        rates[system_id] = {}
        reasons[system_id] = {}
        for link, field in zip(SYSTEM_MAX_RATE_LINKS, rate_fields):
            values = []
            failure_reasons = []
            for time in times:
                row = rows.get(time)
                value = optional_float(row.get(field)) if row else None
                reason = normalize_text(row.get(link + "_failure_reason")) if row else "missing_evaluation_sample"
                if reason in ("", "success"):
                    reason = "" if value is not None and math.isfinite(value) and value >= 0 else "missing_rate_value"
                values.append(None if reason else value)
                failure_reasons.append(reason)
            rates[system_id][link] = values
            reasons[system_id][link] = failure_reasons
    return times, rates, reasons


# 修改：按时间保留每个失败区间，不再把同类原因截为前三段。
def system_max_rate_failure_notes(system_id, times, failure_reasons):
    notes = []
    reason_codes = [reason.split(":", 1)[0] for reason in failure_reasons]
    for reason, samples in groupby(zip(times, reason_codes), key=lambda sample: sample[1]):
        if not reason:
            continue
        affected_times = [time for time, _ in samples]
        span = "全程" if len(affected_times) == len(times) else _sample_span(
            affected_times[0], affected_times[-1]
        )
        text = SYSTEM_MAX_RATE_REASON_LABELS.get(reason) or format_failure_reason(reason)
        notes.append(f"{system_display_name(system_id)} · {span} · {text}")
    return notes


def _plot_system_max_rate_panel(ax, times, values, title, color, marker):
    """标出速率变化点，并在时间轴下方列出对应时刻和速率。"""
    if len(times) > 1:
        set_panel_time_range(ax, times)
    ax.set_title(title)
    ax.set_ylabel("最大信息速率（kbps）")
    ax.grid(True)

    turning_points = [
        (time, value)
        for index, (time, value) in enumerate(zip(times, values))
        if value is not None and (index == 0 or value != values[index - 1])
    ]
    if not turning_points:
        ax.set_yticks([])
        _add_panel_notes(ax, ["暂无可用速率数据"])
        return

    ax.step(times, values, where="post", color=color, linewidth=1.8)
    point_times, point_rates = zip(*turning_points)
    ax.plot(point_times, point_rates, linestyle="None", color=color,
            marker=marker, markersize=4, zorder=3)
    if all(value == 0 for value in point_rates):
        # Keep a real zero-rate line clear of the axis without showing negative rates.
        ax.set_ylim(-0.12, 0.88)
        ax.set_yticks([0])
    else:
        ax.margins(y=0.12)
    # 修改：保留曲线上的转折点，数值按时间顺序移到横轴下方。
    entries = [f"{time:g} s → {value:.12g}" for time, value in turning_points]
    _add_panel_notes(ax, pack_notes(ax, entries, prefix="速率（kbps）：", separator="；"))


def _save_system_max_rate_figure(terminal_id, save_dir, link, times, rates, reasons):
    notes = {
        system_id: system_max_rate_failure_notes(
            system_id, times, reasons.get(system_id, {}).get(link, ["missing_evaluation_sample"] * len(times))
        )
        for system_id, _, _ in SYSTEM_MAX_RATE_SYSTEM_STYLES
    }
    # 修改：各子图统一由 _layout_result_figure 排版。
    fig, axes = _four_panel_figure()
    try:
        for ax, (system_id, color, marker) in zip(axes.flat, SYSTEM_MAX_RATE_SYSTEM_STYLES):
            _plot_system_max_rate_panel(
                ax, times, rates.get(system_id, {}).get(link, [None] * len(times)),
                system_display_name(system_id), color, marker,
            )
            if notes[system_id]:
                _add_panel_notes(ax, pack_notes(ax, notes[system_id], prefix="无曲线原因："))
        fig.suptitle(
            "{} · {} · {}".format(_terminal_display_name(terminal_id),
                                   SUPPORTED_METRIC_SYSTEM_MAX_RATE, SYSTEM_MAX_RATE_LINKS[link]),
            fontsize=14,
        )
        _layout_result_figure(fig)
        save_dir.mkdir(parents=True, exist_ok=True)
        save_path = save_dir / "{}_system_max_rate_{}.png".format(terminal_id, link)
        fig.savefig(str(save_path), dpi=300)
        return save_path
    finally:
        plt.close(fig)


@_with_chinese_font
def plot_and_save_system_max_rate(csv_path, terminal_id, save_dir, link):
    """Save all four systems for one service-link direction."""
    if link not in SYSTEM_MAX_RATE_LINKS:
        raise ValueError("不支持的业务链路：{}".format(link))
    return _save_system_max_rate_figure(
        terminal_id, save_dir, link, *read_terminal_system_max_rate_csv(csv_path)
    )


@_with_chinese_font
def plot_and_save_terminal_system_max_rate(csv_path, terminal_id, save_dir):
    """Save the uplink and downlink as two four-system charts."""
    data = read_terminal_system_max_rate_csv(csv_path)
    return [
        _save_system_max_rate_figure(terminal_id, save_dir, link, *data)
        for link in SYSTEM_MAX_RATE_LINKS
    ]

def draw_system_max_rate_result(project_root, user_type="", user_id=""):
    csv_path, terminal_id = resolve_system_max_rate_csv_path(project_root, user_type, user_id)
    save_dir = project_root / "Output_Files" / SAVE_ROOT_DIR_NAME / SAVE_DIR_NAME
    return plot_and_save_terminal_system_max_rate(csv_path, terminal_id, save_dir)


def set_panel_time_range(ax, times):
    """将子图横轴限制到 CSV 的有效仿真时间范围。"""
    valid_times = [time_value for time_value in times if time_value is not None]
    if valid_times:
        ax.set_xlim(min(valid_times), max(valid_times))


def show_pending_field(ax, field_name):
    """预留字段尚未写入 Quality CSV 时，在对应子图中给出明确状态。"""
    # 修改：缺少字段的提示也放在横轴下方。
    _add_panel_notes(ax, [_wrap_display_text(
        "链路质量结果缺少所需数据字段：{}".format(_field_display_name(field_name))
    )])


def plot_link_margin_panel(
    ax,
    times,
    values,
    satellite_ids,
    failure_reasons,
    title,
    color,
    marker,
    field_available,
    pending_field_name,
):
    """绘制一类业务/信令上下行链路余量。"""
    set_panel_time_range(ax, times)
    ax.set_title(title)
    ax.set_ylabel("链路余量（dB）")
    ax.axhline(0.0, color="black", linestyle="--", linewidth=1.0)

    if not field_available:
        show_pending_field(ax, pending_field_name)
    else:
        mark_interval = max(1, len(times) // 20)
        ax.plot(
            times,
            values,
            color=color,
            marker=marker,
            markevery=mark_interval,
            linewidth=1.5,
            markersize=4,
        )
        valid_values = [value for value in values if value is not None]
        if valid_values:
            y_min = min(valid_values + [0.0])
            y_max = max(valid_values + [0.0])
            y_margin = max((y_max - y_min) * 0.08, 1.0)
            ax.set_ylim(y_min - y_margin, y_max + y_margin)
        else:
            ax.set_ylim(-1.0, 1.0)
            # 修改：空数据提示放在仿真时间下方。
            _add_panel_notes(ax, ["无有效链路余量数据"])
    ax.grid(True)


def plot_ber_panel(
    ax,
    times,
    values,
    satellite_ids,
    failure_reasons,
    modulation_values,
    coding_values,
    title,
    color,
    marker,
    field_available,
    pending_field_name,
):
    """绘制一类业务/信令上下行 BER；有效正数使用对数纵轴。"""
    set_panel_time_range(ax, times)
    ax.set_title(title)
    ax.set_ylabel("误码率")

    if not field_available:
        show_pending_field(ax, pending_field_name)
    else:
        positive_values = [value for value in values if value is not None and value > 0.0]
        plot_values = [
            value if value is not None and value > 0.0 else None for value in values
        ]
        mark_interval = max(1, len(times) // 20)
        ax.plot(
            times,
            plot_values,
            color=color,
            marker=marker,
            markevery=mark_interval,
            linewidth=1.5,
            markersize=4,
        )
        if positive_values:
            ax.set_yscale("log")
            y_min = min(positive_values)
            y_max = max(positive_values)
            if y_min == y_max:
                ax.set_ylim(y_min / 10.0, y_max * 10.0)
        else:
            ax.set_ylim(0.0, 1.0)
            # 修改：空数据提示放在仿真时间下方。
            _add_panel_notes(ax, ["无有效误码率数据"])
        # 修改：误码率的调制编码和状态一起放到时间轴下方。
        _add_quality_notes(
            ax,
            times,
            plot_values,
            satellite_ids,
            failure_reasons,
            modulation_values,
            coding_values,
        )
    # BER 使用对数纵轴，仅显示数量级主网格，避免次刻度横线过密。
    ax.grid(True, which="major", alpha=0.45)
    ax.grid(False, which="minor")


@_with_chinese_font
def plot_and_save_terminal_link_margin(csv_path, terminal_id, save_dir):
    """绘制业务/信令上下行四宫格链路余量图。"""
    rows, fieldnames, times, satellite_ids = read_quality_csv(csv_path)
    fig, axes = _four_panel_figure()

    for ax, panel_spec in zip(axes.flat, LINK_MARGIN_PANEL_SPECS):
        title, value_candidates, reason_candidates, color, marker = panel_spec
        value_field = resolve_existing_field(fieldnames, value_candidates)
        reason_field = resolve_existing_field(fieldnames, reason_candidates)
        plot_link_margin_panel(
            ax=ax,
            times=times,
            values=read_float_series(rows, value_field),
            satellite_ids=satellite_ids,
            failure_reasons=read_text_series(rows, reason_field),
            title=title,
            color=color,
            marker=marker,
            field_available=bool(value_field),
            pending_field_name=value_candidates[0],
        )

    fig.suptitle("{}链路余量".format(_terminal_display_name(terminal_id)), fontsize=14)
    _layout_result_figure(fig)
    save_dir.mkdir(parents=True, exist_ok=True)
    save_path = save_dir / "{}_link_margin.png".format(terminal_id)
    fig.savefig(str(save_path), dpi=300)
    plt.close(fig)
    return save_path


@_with_chinese_font
def plot_and_save_terminal_ber(csv_path, terminal_id, save_dir):
    """绘制业务/信令上下行四宫格 BER 图。"""
    rows, fieldnames, times, satellite_ids = read_quality_csv(csv_path)
    fig, axes = _four_panel_figure()

    for ax, panel_spec in zip(axes.flat, BER_PANEL_SPECS):
        (
            title,
            value_candidates,
            reason_candidates,
            modulation_candidates,
            coding_candidates,
            color,
            marker,
        ) = panel_spec
        value_field = resolve_existing_field(fieldnames, value_candidates)
        reason_field = resolve_existing_field(fieldnames, reason_candidates)
        modulation_field = resolve_existing_field(fieldnames, modulation_candidates)
        coding_field = resolve_existing_field(fieldnames, coding_candidates)
        plot_ber_panel(
            ax=ax,
            times=times,
            values=read_float_series(rows, value_field),
            satellite_ids=satellite_ids,
            failure_reasons=read_text_series(rows, reason_field),
            modulation_values=read_text_series(rows, modulation_field),
            coding_values=read_text_series(rows, coding_field),
            title=title,
            color=color,
            marker=marker,
            field_available=bool(value_field),
            pending_field_name=value_candidates[0],
        )

    fig.suptitle("{}误码率".format(_terminal_display_name(terminal_id)), fontsize=14)
    _layout_result_figure(fig)
    save_dir.mkdir(parents=True, exist_ok=True)
    save_path = save_dir / "{}_ber.png".format(terminal_id)
    fig.savefig(str(save_path), dpi=300)
    plt.close(fig)
    return save_path


def _plot_dynamic_series(
    ax,
    times,
    series_specs,
    ylabel,
    empty_message,
    step=False,
):
    """绘制动态适应性单图中的多条时间序列。"""
    set_panel_time_range(ax, times)
    has_valid_data = False
    mark_interval = max(1, len(times) // 20)
    for label, values, color, marker in series_specs:
        valid_values = [value for value in values if value is not None]
        if valid_values:
            has_valid_data = True
        if step:
            ax.step(
                times,
                values,
                where="post",
                label=label,
                color=color,
                linewidth=1.8,
            )
        else:
            ax.plot(
                times,
                values,
                label=label,
                color=color,
                marker=marker,
                markevery=mark_interval,
                linewidth=1.6,
                markersize=4,
            )

    ax.set_xlabel(SIMULATION_TIME_LABEL)
    ax.set_ylabel(ylabel)
    ax.grid(True)
    if not has_valid_data:
        # 修改：空数据提示放在仿真时间下方。
        _add_panel_notes(ax, [empty_message])
    # 修改：图例紧随时间轴，空数据也使用同样的间距。
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12),
              ncol=max(1, len(series_specs)))


def plot_dynamic_snr_panel(ax, times, values, title, color, marker, field_available, pending_field_name):
    """Plot one service/signaling uplink/downlink C/N0 series in a single panel."""
    set_panel_time_range(ax, times)
    ax.set_title(title)
    ax.set_ylabel("载噪比（C/N0）（dB-Hz）")

    if not field_available:
        show_pending_field(ax, pending_field_name)
    else:
        mark_interval = max(1, len(times) // 20)
        ax.plot(
            times,
            values,
            color=color,
            marker=marker,
            markevery=mark_interval,
            linewidth=1.6,
            markersize=4,
        )
        valid_values = [value for value in values if value is not None]
        if valid_values:
            y_min = min(valid_values)
            y_max = max(valid_values)
            y_margin = max((y_max - y_min) * 0.08, 1.0)
            ax.set_ylim(y_min - y_margin, y_max + y_margin)
        else:
            # 修改：空数据提示放在仿真时间下方。
            _add_panel_notes(ax, ["无有效载噪比（C/N0）数据"])
    ax.grid(True)


@_with_chinese_font
def plot_and_save_dynamic_snr(csv_path, terminal_id, save_dir):
    """Plot dynamic adaptability C/N0 as four service/signaling panels."""
    rows, fieldnames, times, _satellite_ids = read_quality_csv(csv_path)
    fig, axes = _four_panel_figure()

    for ax, panel_spec in zip(axes.flat, DYNAMIC_C_N0_PANEL_SPECS):
        title, value_candidates, color, marker = panel_spec
        value_field = resolve_existing_field(fieldnames, value_candidates)
        plot_dynamic_snr_panel(
            ax=ax,
            times=times,
            values=read_float_series(rows, value_field),
            title=title,
            color=color,
            marker=marker,
            field_available=bool(value_field),
            pending_field_name=value_candidates[0],
        )

    fig.suptitle(
        "{}动态适应性——载噪比（C/N0）".format(_terminal_display_name(terminal_id)),
        fontsize=14,
    )
    _layout_result_figure(fig)
    save_dir.mkdir(parents=True, exist_ok=True)
    save_path = save_dir / "{}_dynamic_snr.png".format(terminal_id)
    fig.savefig(str(save_path), dpi=300)
    plt.close(fig)
    return save_path


def plot_dynamic_availability_panel(ax, times, values, title, color, marker):
    """Plot one link availability series in a single panel."""
    set_panel_time_range(ax, times)
    mark_interval = max(1, len(times) // 20)
    valid_values = [value for value in values if value is not None]

    if valid_values:
        ax.step(
            times,
            values,
            where="post",
            color=color,
            linewidth=1.8,
        )
        ax.plot(
            times,
            values,
            linestyle="None",
            color=color,
            marker=marker,
            markevery=mark_interval,
            markersize=4,
        )
    else:
        # 修改：空数据提示放在仿真时间下方。
        _add_panel_notes(ax, ["无有效链路可用性数据"])

    ax.set_title(title)
    ax.set_ylabel("链路可用性")
    ax.set_ylim(-0.1, 1.1)
    ax.set_yticks([0.0, 1.0])
    ax.set_yticklabels(["不可用", "可用"])
    ax.grid(True)


@_with_chinese_font
def plot_and_save_dynamic_availability(csv_path, terminal_id, save_dir):
    """Plot dynamic link availability as four separate panels."""
    rows, fieldnames, times, _satellite_ids = read_quality_csv(csv_path)
    service_uplink_availability_field = resolve_existing_field(
        fieldnames,
        ("Is_Uplink_Service_Link_Available", "Is_Uplink_Link_Available"),
    )
    service_downlink_availability_field = resolve_existing_field(
        fieldnames,
        ("Is_Downlink_Service_Link_Available", "Is_Downlink_Link_Available"),
    )
    signaling_uplink_availability_field = resolve_existing_field(
        fieldnames,
        ("Is_Uplink_Signaling_Link_Available",),
    )
    signaling_downlink_availability_field = resolve_existing_field(
        fieldnames,
        ("Is_Downlink_Signaling_Link_Available",),
    )

    fig, axes = _four_panel_figure()
    panel_specs = (
        (
            axes[0, 0],
            read_bool_float_series(rows, service_uplink_availability_field),
            "返向遥测链路可用性",
            "tab:blue",
            "o",
        ),
        (
            axes[0, 1],
            read_bool_float_series(rows, service_downlink_availability_field),
            "前向遥控链路可用性",
            "tab:orange",
            "s",
        ),
        (
            axes[1, 0],
            read_bool_float_series(rows, signaling_uplink_availability_field),
            "信令上行链路可用性",
            "tab:green",
            "^",
        ),
        (
            axes[1, 1],
            read_bool_float_series(rows, signaling_downlink_availability_field),
            "信令下行链路可用性",
            "tab:red",
            "D",
        ),
    )
    for ax, values, title, color, marker in panel_specs:
        plot_dynamic_availability_panel(ax, times, values, title, color, marker)

    fig.suptitle(
        "{}动态适应性——链路可用性".format(_terminal_display_name(terminal_id)),
        fontsize=14,
    )
    _layout_result_figure(fig)
    save_dir.mkdir(parents=True, exist_ok=True)
    save_path = save_dir / "{}_dynamic_link_availability.png".format(terminal_id)
    fig.savefig(str(save_path), dpi=300)
    plt.close(fig)
    return save_path


# todo start: stk - 链路质量单程传播时延
@_with_chinese_font
def plot_and_save_propagation_delay(csv_path, terminal_id, save_dir):
    """绘制终端到当前服务卫星的单程自由空间传播时延。"""
    rows, fieldnames, times, _satellite_ids = read_quality_csv(csv_path)
    field_name = "Propagation_Delay_ms"
    if field_name not in fieldnames:
        raise ValueError(
            "链路质量 CSV 缺少字段 {}，请重新运行链路质量评估。".format(
                field_name
            )
        )

    propagation_delay_values = read_float_series(rows, field_name)
    fig, ax = plt.subplots(figsize=(12, 6))
    set_panel_time_range(ax, times)

    if any(value is not None for value in propagation_delay_values):
        mark_interval = max(1, len(times) // 20)
        ax.plot(
            times,
            propagation_delay_values,
            color="tab:blue",
            linewidth=1.8,
            marker="o",
            markevery=mark_interval,
            markersize=4,
        )
    else:
        # 修改：空数据提示放在仿真时间下方。
        _add_panel_notes(ax, ["无有效传播时延数据"])

    ax.set_title("{}传播时延".format(_terminal_display_name(terminal_id)))
    ax.set_ylabel("传播时延（ms）")
    ax.grid(True)
    _layout_result_figure(fig)

    save_dir.mkdir(parents=True, exist_ok=True)
    save_path = save_dir / "{}_propagation_delay.png".format(terminal_id)
    fig.savefig(str(save_path), dpi=300)
    plt.close(fig)
    return save_path
# todo end: stk - 链路质量单程传播时延


def _format_duration_seconds(duration):
    """把持续时间整理为适合横轴下方展示的秒数文本。"""
    if duration is None:
        return ""
    if float(duration).is_integer():
        return "{} s".format(int(duration))
    duration_text = "{:.3f}".format(duration).rstrip("0").rstrip(".")
    return "{} s".format(duration_text)


@_with_chinese_font
def plot_and_save_link_service_timeline(
    csv_path,
    terminal_id,
    save_dir,
    mode,
):
    """使用统一时间轴 CSV 绘制建链时间或通信连续性图。"""
    if mode not in ("establishment", "continuity"):
        raise ValueError("Unsupported link timeline plot mode: {}".format(mode))

    simulation_start_time, simulation_end_time, segments = (
        read_link_service_timeline_csv(csv_path)
    )
    if simulation_start_time is None:
        simulation_start_time = min(
            (segment["start_time"] for segment in segments),
            default=0.0,
        )
    if simulation_end_time is None:
        simulation_end_time = max(
            (segment["end_time"] for segment in segments),
            default=simulation_start_time + 1.0,
        )
    if simulation_end_time <= simulation_start_time:
        simulation_end_time = simulation_start_time + 1.0

    satellite_ids = []
    for segment in segments:
        satellite_id = segment["satellite_id"]
        if satellite_id not in satellite_ids:
            satellite_ids.append(satellite_id)

    figure_height = max(6.0, len(satellite_ids) * 0.55 + 2.5)
    fig, ax = plt.subplots(figsize=(12, figure_height))
    ax.set_xlim(simulation_start_time, simulation_end_time)
    ax.set_xlabel(SIMULATION_TIME_LABEL)
    ax.set_ylabel("服务卫星标识")
    ax.grid(True, axis="x")

    if mode == "establishment":
        title = "{}建链时间轴".format(_terminal_display_name(terminal_id))
        save_suffix = "link_establishment"
    else:
        title = "{}通信连续性/建链时间".format(
            _terminal_display_name(terminal_id)
        )
        save_suffix = "communication_continuity_link_establishment"
    ax.set_title(title)

    if not segments:
        ax.set_yticks([])
        # 修改：空数据提示放在仿真时间下方。
        _add_panel_notes(ax, ["仿真期间无有效服务链路记录"])
    else:
        satellite_y_map = {
            satellite_id: index for index, satellite_id in enumerate(satellite_ids)
        }
        color_map = plt.get_cmap("tab20")
        satellite_colors = {
            satellite_id: color_map(index % color_map.N)
            for index, satellite_id in enumerate(satellite_ids)
        }
        shown_change_types = set()

        # 修改：汇总每段服务的卫星、起止时刻和持续时间。
        duration_notes = []
        for segment in segments:
            satellite_id = segment["satellite_id"]
            y_value = satellite_y_map[satellite_id]
            start_time = segment["start_time"]
            end_time = segment["end_time"]
            duration = segment["duration"]
            color = satellite_colors[satellite_id]

            ax.hlines(
                y=y_value,
                xmin=start_time,
                xmax=end_time,
                color=color,
                linewidth=6,
                alpha=0.85,
            )

            if mode == "establishment":
                change_type = segment["change_type"] or "initial_access"
                marker = CHANGE_TYPE_MARKERS.get(change_type, "o")
                legend_label = None
                if change_type not in shown_change_types:
                    legend_label = CHANGE_TYPE_LABELS.get(change_type, change_type)
                    shown_change_types.add(change_type)
                ax.scatter(
                    [start_time],
                    [y_value],
                    color=color,
                    edgecolors="black",
                    linewidths=0.6,
                    marker=marker,
                    s=55,
                    zorder=3,
                    label=legend_label,
                )
                ax.scatter(
                    [end_time],
                    [y_value],
                    color=color,
                    marker="|",
                    s=90,
                    zorder=3,
                )
            else:
                ax.scatter(
                    [start_time, end_time],
                    [y_value, y_value],
                    color=color,
                    edgecolors="black",
                    linewidths=0.4,
                    s=22,
                    zorder=3,
                )
                duration_text = _format_duration_seconds(duration)
                if duration_text:
                    duration_notes.append(
                        f"{satellite_id}（{start_time:g}–{end_time:g} s）持续 {duration_text}"
                    )

        if duration_notes:
            _add_panel_notes(ax, pack_notes(ax, duration_notes))
        ax.set_yticks(range(len(satellite_ids)))
        ax.set_yticklabels(satellite_ids)
        ax.set_ylim(-0.7, len(satellite_ids) - 0.3)
        if mode == "establishment" and shown_change_types:
            # 修改：把建链事件图例放在时间标签下方。
            ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12),
                      ncol=len(shown_change_types), fontsize=8)

    _layout_result_figure(fig)
    save_dir.mkdir(parents=True, exist_ok=True)
    save_path = save_dir / "{}_{}.png".format(terminal_id, save_suffix)
    fig.savefig(str(save_path), dpi=300)
    plt.close(fig)
    return save_path


def draw_link_margin_result(project_root, user_type="", user_id=""):
    """绘制链路质量“链路余量”结果图。"""
    csv_path, _, terminal_id = resolve_quality_csv_path(project_root, user_type, user_id)
    save_dir = project_root / "Output_Files" / SAVE_ROOT_DIR_NAME / SAVE_DIR_NAME
    return plot_and_save_terminal_link_margin(csv_path, terminal_id, save_dir)


def draw_ber_result(project_root, user_type="", user_id=""):
    """绘制链路质量“误码率”结果图。"""
    csv_path, _, terminal_id = resolve_quality_csv_path(project_root, user_type, user_id)
    save_dir = project_root / "Output_Files" / SAVE_ROOT_DIR_NAME / SAVE_DIR_NAME
    return plot_and_save_terminal_ber(csv_path, terminal_id, save_dir)


# todo start: stk - 链路质量单程传播时延
def draw_propagation_delay_result(project_root, user_type="", user_id=""):
    """绘制链路质量“传输时延”结果图。"""
    csv_path, _, terminal_id = resolve_quality_csv_path(
        project_root,
        user_type,
        user_id,
    )
    save_dir = project_root / "Output_Files" / SAVE_ROOT_DIR_NAME / SAVE_DIR_NAME
    return plot_and_save_propagation_delay(csv_path, terminal_id, save_dir)
# todo end: stk - 链路质量单程传播时延


def draw_link_establishment_result(project_root, user_type="", user_id=""):
    """绘制链路质量“建链时间”结果图。"""
    csv_path, _, terminal_id = resolve_link_service_timeline_csv_path(
        project_root,
        user_type,
        user_id,
    )
    save_dir = project_root / "Output_Files" / SAVE_ROOT_DIR_NAME / SAVE_DIR_NAME
    return plot_and_save_link_service_timeline(
        csv_path,
        terminal_id,
        save_dir,
        mode="establishment",
    )


def draw_communication_continuity_result(project_root, user_type="", user_id=""):
    """绘制链路质量“通信连续性/建链时间”结果图。"""
    csv_path, _, terminal_id = resolve_link_service_timeline_csv_path(
        project_root,
        user_type,
        user_id,
    )
    save_dir = project_root / "Output_Files" / SAVE_ROOT_DIR_NAME / SAVE_DIR_NAME
    return plot_and_save_link_service_timeline(
        csv_path,
        terminal_id,
        save_dir,
        mode="continuity",
    )


def draw_dynamic_adaptability_result(project_root, user_type="", user_id=""):
    """绘制链路质量“动态适应性”结果图：C/N0、链路可用性、链路持续时间。"""
    quality_csv_path, _, terminal_id = resolve_quality_csv_path(
        project_root,
        user_type,
        user_id,
    )
    timeline_csv_path, _, _timeline_terminal_id = resolve_link_service_timeline_csv_path(
        project_root,
        user_type,
        user_id,
    )
    save_dir = project_root / "Output_Files" / SAVE_ROOT_DIR_NAME / SAVE_DIR_NAME
    return [
        plot_and_save_dynamic_snr(quality_csv_path, terminal_id, save_dir),
        plot_and_save_dynamic_availability(quality_csv_path, terminal_id, save_dir),
        plot_and_save_link_service_timeline(
            timeline_csv_path,
            terminal_id,
            save_dir,
            mode="continuity",
        ),
    ]


def draw_performance_quality_result(metric_selection="", user_type="", user_id=""):
    """
    根据页面选择绘制链路质量评估结果。

    系统支持最大信息速率使用独立的分系统评估结果。
    """
    project_root = resolve_project_root()
    selection = read_link_quality_result_selection(project_root)

    metric_selection = normalize_text(metric_selection) or selection["metric_selection"]
    user_type = normalize_text(user_type) or selection["user_type"]
    user_id = normalize_text(user_id) or selection["user_id"]

    if not metric_selection:
        metric_selection = SUPPORTED_METRIC_BANDWIDTH

    draw_functions = {
        SUPPORTED_METRIC_BANDWIDTH: draw_bandwidth_result,
        SUPPORTED_METRIC_INFORMATION_RATE: draw_information_rate_result,
        SUPPORTED_METRIC_SYSTEM_MAX_RATE: draw_system_max_rate_result,
        SUPPORTED_METRIC_LINK_MARGIN: draw_link_margin_result,
        SUPPORTED_METRIC_BER: draw_ber_result,
        # todo start: stk - 链路质量单程传播时延
        SUPPORTED_METRIC_PROPAGATION_DELAY: draw_propagation_delay_result,
        # todo end: stk - 链路质量单程传播时延
        SUPPORTED_METRIC_COMMUNICATION_CONTINUITY: draw_communication_continuity_result,
        SUPPORTED_METRIC_DYNAMIC_ADAPTABILITY: draw_dynamic_adaptability_result,
    }
    draw_function = draw_functions.get(metric_selection)
    if draw_function is None:
        raise NotImplementedError("暂不支持“{}”结果绘图。".format(metric_selection))

    return draw_function(project_root, user_type=user_type, user_id=user_id)


def parse_args():
    parser = argparse.ArgumentParser(description="绘制链路质量评估结果图。")
    parser.add_argument(
        "--metric",
        default="",
        # todo start: stk - 链路质量单程传播时延
        help="指标选择：带宽、信息速率、系统支持最大信息速率、链路余量、误码率、传输时延、通信连续性/建链时间、动态适应性",
        # todo end: stk - 链路质量单程传播时延
    )
    parser.add_argument(
        "--user-type",
        default="",
        help="用户类型，例如：飞行终端、固定终端、测控站",
    )
    parser.add_argument("--user-id", default="", help="用户 ID，例如：0")
    return parser.parse_args()


def main():
    args = parse_args()
    save_result = draw_performance_quality_result(
        metric_selection=args.metric,
        user_type=args.user_type,
        user_id=args.user_id,
    )
    if isinstance(save_result, (list, tuple)):
        for save_path in save_result:
            print("链路质量结果图已保存到：{}".format(save_path))
    else:
        print("链路质量结果图已保存到：{}".format(save_result))


if __name__ == "__main__":
    main()
