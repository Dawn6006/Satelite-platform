# -*- coding: utf-8 -*-
"""
bandwidth_allocation.py
=======================

带宽分配算法模块。

当前阶段定义带宽分配相关常量、链路参数表缓存、查表筛选和
单链路带宽分配接口；主流程接入将在后续阶段实现。
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    import xlrd
except ImportError:  # pragma: no cover
    xlrd = None


LINK_STAGE_ORDER = [
    "signaling_uplink",
    "signaling_downlink",
    "service_uplink",
    "service_downlink",
]

# 链路方向分类。上行与下行使用不同的 Eb/N0 计算口径：
# - 上行：Eb/N0 = C/N0 - 10log10(Rb)；
# todo 8_2 修改开始：下行 Eb/N0 引入当前波束服务终端数量损失。
# - 下行：Eb/N0 = C/N0 - 10log10(Rb) - 10log10(N_served)。
#   原候选 MCS 占用带宽与服务 Tx 波束固定总带宽的比值相关计算保留在
#   calculate_downlink_eb_n0_db() 中并注释，便于后续恢复。
# todo 8_2 修改结束
UPLINK_LINK_TYPES = {
    "service_uplink",
    "signaling_uplink",
}

DOWNLINK_LINK_TYPES = {
    "service_downlink",
    "signaling_downlink",
}

SYSTEM_LINK_PARAMETER_DIR_MAP = {
    "WB1": Path("System1") / "Link_Capacity",
    "WB2": Path("System2") / "Link_Capacity",
    "REL": Path("System3") / "Link_Capacity",
    "XW": Path("System4") / "Link_Capacity",
}

LINK_SHEET_NAME_MAP = {
    "service_uplink": ("service_uplink", "业务上行"),
    "service_downlink": ("service_downlink", "业务下行"),
    "signaling_uplink": ("signaling_uplink", "信令上行"),
    "signaling_downlink": ("signaling_downlink", "信令下行"),
}

# todo 7_15 修改开始
# 当前终端字段名仍保留 SNR，但新的带宽分配流程按 C/N0 使用这些链路质量值。
LINK_C_N0_ATTR_MAP = {
    "service_uplink": "current_uplink_snr_db",
    "service_downlink": "current_downlink_snr_db",
    "signaling_uplink": "current_uplink_signaling_snr_db",
    "signaling_downlink": "current_downlink_signaling_snr_db",
}
# todo 7_15 修改结束

COLUMN_NAME_MAP = {
    "信息速率(kbps)": "information_rate_bps",
    "调制方式": "modulation",
    "编码方式": "coding",
    "解调门限(dB)": "demodulation_threshold_db",
    "占用带宽(kHz)": "required_bandwidth_hz",
}

REQUIRED_LINK_PARAMETER_COLUMNS = [
    "信息速率(kbps)",
    "调制方式",
    "编码方式",
    "解调门限(dB)",
    "占用带宽(kHz)",
]

REQUIRED_LINK_PARAMETER_FIELDS = [
    "information_rate_bps",
    "modulation",
    "coding",
    "demodulation_threshold_db",
    "required_bandwidth_hz",
]

NUMERIC_LINK_PARAMETER_FIELDS = {
    "information_rate_bps",
    "demodulation_threshold_db",
    "required_bandwidth_hz",
}

LINK_PARAMETER_FIELD_UNIT_SCALE_MAP = {
    "information_rate_bps": 1000.0,
    "required_bandwidth_hz": 1000.0,
}

TEXT_LINK_PARAMETER_FIELDS = {
    "modulation",
    "coding",
}

LINK_PARAMETER_FIELD_DISPLAY_NAME_MAP = {
    field_name: column_name
    for column_name, field_name in COLUMN_NAME_MAP.items()
}

NO_SERVING_SATELLITE_OR_BEAM = "no_serving_satellite_or_beam"
LINK_PARAMETER_TABLE_NOT_FOUND = "link_parameter_table_not_found"
LINK_PARAMETER_SHEET_NOT_FOUND = "link_parameter_sheet_not_found"
NO_MATCHING_MODULATION = "no_matching_modulation"
NO_MATCHING_CODING = "no_matching_coding"
REQUIRED_RATE_NOT_SATISFIED = "required_rate_not_satisfied"
# todo 7_15 修改开始
EB_N0_BELOW_DEMODULATION_THRESHOLD = "eb_n0_below_demodulation_threshold"
# todo 7_15 修改结束
INSUFFICIENT_BEAM_BANDWIDTH = "insufficient_beam_bandwidth"

_LINK_PARAMETER_TABLE_CACHE = {}


def reset_link_parameter_table_cache() -> None:
    """
    清空系统链路参数表缓存。

    输入参数：
        无。

    返回值：
        None

    功能和实现思路：
        清空模块级字典 _LINK_PARAMETER_TABLE_CACHE，
        供测试或手动重新加载 Excel 链路参数表时调用。
    """
    global _LINK_PARAMETER_TABLE_CACHE
    _LINK_PARAMETER_TABLE_CACHE = {}


def resolve_system_link_parameters_dir(project_root: Any) -> Optional[Path]:
    """
    查找系统链路参数表目录。

    输入参数：
        project_root: str 或 Path
            项目根目录。格式示例：
            "D:/Python_STK_Tests/AI_Coding/Multi_SatComm_Analysis_System_6.16_Test_Full_version"。

    返回值：
        Path 或 None
            存在的链路参数目录。格式示例：
            Path("D:/.../Input_Files/System")。
            若候选目录均不存在，则返回 None。

    功能和实现思路：
        检查 Input_Files/System 目录；同时兼容调用方误传入 Simulation_Analysis
        目录的情况，必要时再检查其父目录下的 Input_Files/System。
    """
    root = Path(project_root).resolve()
    root_candidates = [root]
    if root.name == "Simulation_Analysis":
        root_candidates.append(root.parent)

    relative_dir = Path("Input_Files") / "System"

    for root_candidate in root_candidates:
        parameter_dir = root_candidate / relative_dir
        if parameter_dir.is_dir():
            return parameter_dir

    return None




def resolve_system_link_parameter_workbook(parameter_dir: Any, system_id: str) -> Path:
    """
    解析指定系统的链路参数工作簿路径。

    输入参数：
        parameter_dir: str 或 Path
            系统链路参数根目录。格式示例：
            Path("D:/.../Input_Files/System")。
        system_id: str
            系统 ID。格式示例："WB1"、"WB2"、"REL" 或 "XW"。

    返回值：
        Path
            对应系统 Link_Capacity 目录中的唯一 .xls 文件路径。格式示例：
            Path("D:/.../Input_Files/System/System1/Link_Capacity/用户自定义链路参数.xls")。

    功能和实现思路：
        1. 根据 system_id 查找对应的 Link_Capacity 相对目录；
        2. 要求该目录必须存在，且目录第一层中必须有且仅有一个 .xls 文件；
        3. 忽略 Excel 打开文件时可能产生的临时锁文件，例如 "~$WB1.xls"；
        4. 若目录不存在、没有 .xls 文件或存在多个 .xls 文件，则抛出包含目录路径和
           system_id 的异常，便于用户定位输入文件问题；
        5. 仅负责解析工作簿路径，不读取文件内容，也不改变后续 sheet、表头和数据行校验规则。
    """
    if system_id not in SYSTEM_LINK_PARAMETER_DIR_MAP:
        raise ValueError("Unsupported system_id for link parameter workbook: {}".format(system_id))

    link_capacity_dir = Path(parameter_dir) / SYSTEM_LINK_PARAMETER_DIR_MAP[system_id]
    if not link_capacity_dir.is_dir():
        raise FileNotFoundError(
            "Required link parameter directory not found. "
            "system_id={}, link_capacity_dir={}".format(system_id, link_capacity_dir)
        )

    workbook_paths = sorted(
        path
        for path in link_capacity_dir.iterdir()
        if path.is_file()
        and path.suffix.lower() == ".xls"
        and not path.name.startswith("~$")
    )

    if not workbook_paths:
        raise FileNotFoundError(
            "Missing required link parameter workbook. "
            "system_id={}, link_capacity_dir={}, expected=one .xls file".format(
                system_id,
                link_capacity_dir,
            )
        )

    if len(workbook_paths) > 1:
        raise ValueError(
            "Multiple link parameter workbooks found. "
            "system_id={}, link_capacity_dir={}, workbook_paths={}".format(
                system_id,
                link_capacity_dir,
                [str(path) for path in workbook_paths],
            )
        )

    return workbook_paths[0]


def load_system_link_parameter_tables(
    project_root: Any,
    required_system_ids: Optional[Iterable[str]] = None,
    required_link_types: Optional[Iterable[str]] = None,
) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """
    加载或复用系统链路参数表缓存。

    输入参数：
        project_root: str 或 Path
            项目根目录。格式示例：
            "D:/Python_STK_Tests/AI_Coding/Multi_SatComm_Analysis_System_6.16_Test_Full_version"。
        required_system_ids: iterable[str] 或 None
            当前仿真启用且需要校验链路参数文件的系统 ID 集合。
            格式示例：{"XW", "WB1"}。若为 None，则默认校验全部已知系统。
        required_link_types: iterable[str] 或 None
            当前仿真存在非零信息速率需求、因此必须具备 sheet 的链路类型集合。
            格式示例：{"service_downlink", "signaling_uplink"}。
            若为 None，则默认校验全部已知链路类型。

    返回值：
        dict
            系统链路参数表缓存。格式示例：
            {
                "XW": {
                    "service_downlink": [
                        {
                            "information_rate_bps": 64000.0,
                            "modulation": "QPSK",
                            "coding": "1/2",
                            "demodulation_threshold_db": 3.0,
                            "required_bandwidth_hz": 100000.0,
                            "source_row_index": 2,
                        }
                    ]
                }
            }。

    功能和实现思路：
        1. 根据 required_system_ids 判断哪些系统的 Link_Capacity 目录中必须存在唯一 .xls 文件；
        2. 根据 required_link_types 判断哪些链路 sheet 必须存在且必须具备标准表头；
        3. 未启用系统不要求对应 .xls 文件存在，零速率链路不要求对应 sheet 存在；
        4. 使用“参数目录 + 必需系统集合 + 必需链路集合 + 实际工作簿路径和文件状态”
           作为缓存 key，避免同一 Python 进程中不同场景复用错误缓存；
        5. 将读取到的 sheet 行数据标准化为后续带宽分配函数可直接使用的字典列表。
    """
    global _LINK_PARAMETER_TABLE_CACHE

    if xlrd is None:
        raise ImportError("读取 .xls 链路参数表需要安装 xlrd。")

    if required_system_ids is None:
        required_system_id_set = set(SYSTEM_LINK_PARAMETER_DIR_MAP.keys())
    else:
        required_system_id_set = set(required_system_ids)

    if required_link_types is None:
        required_link_type_set = set(LINK_STAGE_ORDER)
    else:
        required_link_type_set = set(required_link_types)

    unsupported_system_ids = required_system_id_set - set(SYSTEM_LINK_PARAMETER_DIR_MAP.keys())
    if unsupported_system_ids:
        raise ValueError(
            "Unsupported required system_id(s): {}".format(
                sorted(str(system_id) for system_id in unsupported_system_ids)
            )
        )

    unsupported_link_types = required_link_type_set - set(LINK_STAGE_ORDER)
    if unsupported_link_types:
        raise ValueError(
            "Unsupported required link_type(s): {}".format(
                sorted(str(link_type) for link_type in unsupported_link_types)
            )
        )

    if not required_system_id_set or not required_link_type_set:
        return {}

    parameter_dir = resolve_system_link_parameters_dir(project_root)
    table_cache = {}

    if parameter_dir is None:
        expected_dir = Path(project_root).resolve() / "Input_Files" / "System"
        raise FileNotFoundError(
            "Required system link parameter directory not found: {}".format(expected_dir)
        )

    workbook_path_by_system = {}
    workbook_file_state_list = []
    for system_id in sorted(required_system_id_set):
        workbook_path = resolve_system_link_parameter_workbook(
            parameter_dir=parameter_dir,
            system_id=system_id,
        )
        workbook_stat = workbook_path.stat()
        workbook_path_by_system[system_id] = workbook_path
        workbook_file_state_list.append(
            (
                system_id,
                str(workbook_path.resolve()),
                workbook_stat.st_size,
                workbook_stat.st_mtime_ns,
            )
        )

    cache_key = (
        str(parameter_dir.resolve()),
        frozenset(required_system_id_set),
        frozenset(required_link_type_set),
        tuple(workbook_file_state_list),
    )
    if cache_key in _LINK_PARAMETER_TABLE_CACHE:
        return _LINK_PARAMETER_TABLE_CACHE[cache_key]

    for system_id in sorted(required_system_id_set):
        workbook_path = workbook_path_by_system[system_id]
        table_cache[system_id] = _load_single_system_table(
            workbook_path=workbook_path,
            required_link_types=required_link_type_set,
        )

    _LINK_PARAMETER_TABLE_CACHE[cache_key] = table_cache
    return _LINK_PARAMETER_TABLE_CACHE[cache_key]


def get_link_parameter_rows(
    table_cache: Dict[str, Dict[str, List[Dict[str, Any]]]],
    system_id: str,
    link_type: str,
) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
    """
    从缓存中读取指定系统和链路类型的表格行。

    输入参数：
        table_cache: dict
            系统链路参数表缓存。格式示例：
            {"XW": {"service_downlink": [{"information_rate_bps": 64000.0}]}}。
        system_id: str
            系统 ID。格式示例："XW"。
        link_type: str
            链路类型。格式示例："service_downlink"。

    返回值：
        tuple
            读取成功时返回 (rows, None)。格式示例：
            ([{"information_rate_bps": 64000.0}], None)。
            读取失败时返回 (None, failure_reason)。格式示例：
            (None, "link_parameter_sheet_not_found")。

    功能和实现思路：
        先按 system_id 查找系统级表格，再按 link_type 查找对应 sheet 行；
        若系统表格或链路 sheet 不存在，则返回稳定的失败原因 code。
    """
    system_table = table_cache.get(system_id)
    if system_table is None:
        return None, LINK_PARAMETER_TABLE_NOT_FOUND

    if link_type not in system_table:
        return None, LINK_PARAMETER_SHEET_NOT_FOUND

    return system_table[link_type], None


# todo 7_15 修改开始
def get_terminal_link_c_n0_db_hz(terminal: Any, link_type: str) -> Optional[float]:
    """
    读取终端指定链路类型的当前 C/N0。

    输入参数：
        terminal: Any
            终端对象。格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。
        link_type: str
            链路类型。格式示例："service_downlink"。

    返回值：
        float 或 None
            当前链路 C/N0，单位 dB-Hz。格式示例：72.5；
            若终端未记录该链路 C/N0，则返回 None。

    功能和实现思路：
        根据 LINK_C_N0_ATTR_MAP 将 link_type 映射到终端对象中的现有链路质量属性名，
        然后直接读取该属性；读取到 None 时表示当前链路没有可用 C/N0。
    """
    c_n0_attr_name = LINK_C_N0_ATTR_MAP.get(link_type)
    if c_n0_attr_name is None:
        return None

    c_n0_db_hz = getattr(terminal, c_n0_attr_name, None)
    if c_n0_db_hz is None:
        return None

    return float(c_n0_db_hz)


def _require_finite_real_number(value: Any, value_name: str) -> float:
    """将输入校验并转换为有限实数。"""
    if isinstance(value, bool):
        raise ValueError("{} must be a finite real number.".format(value_name))

    try:
        numeric_value = float(value)
    except (TypeError, ValueError):
        raise ValueError("{} must be a finite real number.".format(value_name))

    if not math.isfinite(numeric_value):
        raise ValueError("{} must be a finite real number.".format(value_name))

    return numeric_value


def _require_positive_finite_real_number(value: Any, value_name: str) -> float:
    """将输入校验并转换为正的有限实数。"""
    numeric_value = _require_finite_real_number(value, value_name)
    if numeric_value <= 0.0:
        raise ValueError("{} must be greater than 0.".format(value_name))
    return numeric_value


def calculate_eb_n0_db(c_n0_db_hz: float, information_rate_bps: float) -> float:
    """
    根据链路 C/N0 和候选 MCS 信息速率计算 Eb/N0。

    输入参数：
        c_n0_db_hz: float
            当前链路 C/N0，单位 dB-Hz。格式示例：72.5。
        information_rate_bps: float
            候选 MCS 的信息速率，单位 bps。格式示例：64000.0。

    返回值：
        float
            候选 MCS 对应的 Eb/N0，单位 dB。格式示例：24.44。

    功能和实现思路：
        使用 Eb/N0 = C/N0 - 10log10(Rb) 计算，其中 Rb 使用候选 MCS 的
        information_rate_bps，而不是终端需求速率。
    """
    return float(c_n0_db_hz) - 10.0 * math.log10(float(information_rate_bps))


def calculate_downlink_eb_n0_db(
    c_n0_db_hz: float,
    occupied_bandwidth_hz: float,
    beam_total_bandwidth_hz: float,
    information_rate_bps: float,
    served_terminal_count: float,
) -> float:
    """
    根据下行 C/N0、候选 MCS 信息速率和当前波束服务终端数量计算 Eb/N0。

    输入参数：
        c_n0_db_hz: float
            当前下行链路 C/N0，单位 dB-Hz。允许为负，但必须为有限实数。
        occupied_bandwidth_hz: float
            当前候选 MCS 的占用带宽，单位 Hz。对应参数表行中的
            ``required_bandwidth_hz``。当前公式不使用该参数，仅为后续恢复
            带宽相关计算保留；格式示例：100000.0。
        beam_total_bandwidth_hz: float
            当前下行 Tx 波束的固定总带宽，单位 Hz。对应
            ``TransmitBeam.downlink_bandwidth_hz``。当前公式不使用该参数，
            仅为后续恢复带宽相关计算保留；格式示例：100000000.0。
        information_rate_bps: float
            当前候选 MCS 的信息速率，单位 bps，必须为正的有限实数。
            格式示例：64000.0。
        served_terminal_count: float
            当前下行 Tx 波束服务的终端数量，包含正在评估的终端，必须为正的
            有限实数。实际调用时取 ``len(beam.served_terminal_ids)``；
            格式示例：1、2、4。

    返回值：
        float
            当前候选 MCS 对应的下行 Eb/N0，单位 dB；格式示例：24.44。

    计算公式：
        Eb/N0(dB) = C/N0(dB-Hz)
                    - 10log10(Rb)
                    - 10log10(N_served)

    功能和实现思路：
        1. 校验 C/N0、候选信息速率和当前波束服务终端数量；
        2. 根据候选 MCS 信息速率计算每比特噪声功率归一化项；
        3. 根据当前波束服务终端数量扣除共享损失；
        4. 候选占用带宽和波束总带宽参数、校验及公式项均以注释保留，
           以便后续按需恢复原带宽相关计算方式。
    """
    c_n0_db_hz = _require_finite_real_number(c_n0_db_hz, "c_n0_db_hz")
    # todo 8_2 修改开始：当前下行 Eb/N0 不再使用带宽相关校验，保留以便恢复。
    # occupied_bandwidth_hz = _require_positive_finite_real_number(
    #     occupied_bandwidth_hz,
    #     "occupied_bandwidth_hz",
    # )
    # beam_total_bandwidth_hz = _require_positive_finite_real_number(
    #     beam_total_bandwidth_hz,
    #     "beam_total_bandwidth_hz",
    # )
    # todo 8_2 修改结束
    information_rate_bps = _require_positive_finite_real_number(
        information_rate_bps,
        "information_rate_bps",
    )
    served_terminal_count = _require_positive_finite_real_number(
        served_terminal_count,
        "served_terminal_count",
    )

    return (
        c_n0_db_hz
        # todo 8_2 修改开始：停用原下行带宽相关 Eb/N0 计算项，保留以便恢复。
        # + 10.0 * math.log10(occupied_bandwidth_hz)
        # - 10.0 * math.log10(beam_total_bandwidth_hz)
        # todo 8_2 修改结束
        - 10.0 * math.log10(information_rate_bps)
        - 10.0 * math.log10(served_terminal_count)
    )


def select_bandwidth_option(
    rows: List[Dict[str, Any]],
    required_rate_bps: float,
    modulation: Optional[str],
    coding: Optional[str],
    c_n0_db_hz: float,
    link_type: str,
    beam_total_bandwidth_hz: Optional[float] = None,
    served_terminal_count: Optional[float] = None,
) -> Dict[str, Any]:
    """
    根据终端需求和链路 C/N0 从链路参数行中选择带宽方案。

    输入参数：
        rows: list[dict]
            链路参数行列表。格式示例：
            [{"information_rate_bps": 64000.0, "modulation": "QPSK",
              "coding": "1/2",
              "demodulation_threshold_db": 3.0, "required_bandwidth_hz": 100000.0}]。
        required_rate_bps: float
            终端所需信息速率，单位 bps。格式示例：64000.0。
        modulation: str 或 None
            终端指定调制方式。格式示例："QPSK" 或 None。
        coding: str 或 None
            指定编码方式。格式示例："1/2" 或 None。
        c_n0_db_hz: float
            当前链路 C/N0，单位 dB-Hz。格式示例：72.5。
        link_type: str
            当前链路类型。上行链路使用基础 Eb/N0 公式；下行链路使用包含
            当前波束服务终端数量损失的 Eb/N0 公式。
        beam_total_bandwidth_hz: float 或 None
            当前下行 Tx 波束的固定总带宽，单位 Hz。当前下行 Eb/N0 计算
            不使用该参数，但保留参数与调用链以便后续恢复；格式示例：100000000.0。
        served_terminal_count: float 或 None
            当前服务波束的终端数量。所有上下行链路均传入该参数；当前仅下行
            Eb/N0 计算使用，必须为正的有限实数；格式示例：1、2、4。

    返回值：
        dict
            方案选择结果。格式示例：
            {"success": True, "allocated_bandwidth_hz": 100000.0,
             "failure_reason": None, "selected_row": {...},
             "selected_eb_n0_db": 24.44,
             "selected_demodulation_threshold_db": 3.0}。

    功能和实现思路：
        按调制方式、编码方式和信息速率筛选候选行；所有上下行链路均接收当前
        服务波束终端数量，上行 Eb/N0 不使用该参数，下行 Eb/N0 使用该参数
        扣除共享损失；随后与解调门限比较，最后从可用方案中选择
        required_bandwidth_hz 最大的一行。带宽并列时保留表格中的第一个方案。
    """
    if link_type not in UPLINK_LINK_TYPES | DOWNLINK_LINK_TYPES:
        raise ValueError("Unsupported link_type: {!r}".format(link_type))

    if link_type in DOWNLINK_LINK_TYPES:
        if beam_total_bandwidth_hz is None:
            raise ValueError(
                "beam_total_bandwidth_hz is required for downlink Eb/N0 calculation."
            )
        beam_total_bandwidth_hz = _require_positive_finite_real_number(
            beam_total_bandwidth_hz,
            "beam_total_bandwidth_hz",
        )

    required_rate_bps = float(required_rate_bps)
    c_n0_db_hz = float(c_n0_db_hz)

    candidate_rows = list(rows)

    if modulation is not None:
        candidate_rows = [
            row for row in candidate_rows
            if row.get("modulation") == modulation
        ]
        if not candidate_rows:
            return _build_allocation_result(False, None, NO_MATCHING_MODULATION, None)

    if coding is not None:
        candidate_rows = [
            row for row in candidate_rows
            if row.get("coding") == coding
        ]
        if not candidate_rows:
            return _build_allocation_result(False, None, NO_MATCHING_CODING, None)


    candidate_rows = [
        row for row in candidate_rows
        if row.get("information_rate_bps") is not None
        and float(row["information_rate_bps"]) >= required_rate_bps
    ]
    if not candidate_rows:
        return _build_allocation_result(False, None, REQUIRED_RATE_NOT_SATISFIED, None)

    candidate_options = []
    for row in candidate_rows:
        if row.get("demodulation_threshold_db") is None:
            continue

        information_rate_bps = float(row["information_rate_bps"])
        if link_type in UPLINK_LINK_TYPES:
            eb_n0_db = calculate_eb_n0_db(
                c_n0_db_hz=c_n0_db_hz,
                information_rate_bps=information_rate_bps,
            )
        else:
            eb_n0_db = calculate_downlink_eb_n0_db(
                c_n0_db_hz=c_n0_db_hz,
                occupied_bandwidth_hz=float(row["required_bandwidth_hz"]),
                beam_total_bandwidth_hz=beam_total_bandwidth_hz,
                information_rate_bps=information_rate_bps,
                served_terminal_count=served_terminal_count,
            )
        if eb_n0_db >= float(row["demodulation_threshold_db"]):
            candidate_options.append((row, eb_n0_db))

    if not candidate_options:
        return _build_allocation_result(
            False,
            None,
            EB_N0_BELOW_DEMODULATION_THRESHOLD,
            None,
        )

    selected_row, selected_eb_n0_db = max(
        candidate_options,
        key=lambda option: float(option[0]["required_bandwidth_hz"]),
    )
    selected_bandwidth_hz = float(selected_row["required_bandwidth_hz"])
    return _build_allocation_result(
        True,
        selected_bandwidth_hz,
        None,
        selected_row,
        selected_eb_n0_db=selected_eb_n0_db,
        # todo 7_24 新增：随选中 MCS 返回其解调门限。
        selected_demodulation_threshold_db=float(
            selected_row["demodulation_threshold_db"]
        ),
    )
# todo 7_15 修改结束


# todo 7_15 修改开始
def allocate_single_link_bandwidth(
    terminal: Any,
    beam: Any,
    system_id: Optional[str],
    link_type: str,
    table_cache: Dict[str, Dict[str, List[Dict[str, Any]]]],
) -> Dict[str, Any]:
    """
    为单个终端的单类链路分配带宽。

    输入参数：
        terminal: Any
            终端对象。格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。
        beam: Any
            当前链路服务波束对象。格式示例：TransmitBeam(...) 或 ReceiveBeam(...)。
        system_id: str 或 None
            服务卫星所属系统 ID。格式示例："XW"。
        link_type: str
            链路类型。格式示例："service_downlink"。
        table_cache: dict
            系统链路参数表缓存。格式示例：
            {"XW": {"service_downlink": [{"required_bandwidth_hz": 100000.0}]}}。

    返回值：
        dict
            分配结果。格式示例：
            {"success": True, "allocated_bandwidth_hz": 100000.0,
             "failure_reason": None, "selected_row": {...}}。

    功能和实现思路：
        读取终端所需速率、指定调制方式、指定编码方式和当前链路 C/N0；零速率需求
        直接成功；非零速率需求按候选 MCS 计算 Eb/N0，选择占用带宽最大的可用方案，
        再调用服务波束扣减剩余带宽。所有链路均传入当前服务波束终端数量，当前仅
        下行 Eb/N0 使用该数量。若已选中 MCS 但波束带宽不足，保留该 MCS 的 Eb/N0
        与解调门限，用于区分链路质量满足与资源不足。
    """
    required_rate_bps = float(terminal.get_required_rate_bps(link_type))
    modulation = terminal.get_modulation(link_type)
    coding = terminal.get_coding(link_type)
    c_n0_db_hz = get_terminal_link_c_n0_db_hz(terminal, link_type)

    if required_rate_bps == 0.0:
        terminal.set_allocated_bandwidth_hz(link_type, 0.0)
        terminal.set_bandwidth_allocation_failure_reason(link_type, None)
        # todo 7_16 修改开始
        terminal.set_selected_modulation(link_type, None)
        terminal.set_selected_coding(link_type, None)
        # todo 7_16 修改结束
        terminal.set_selected_information_rate_bps(link_type, 0.0)
        terminal.set_selected_eb_n0_db(link_type, None)
        # todo 7_24 新增：零速率需求未选中 MCS，不记录解调门限。
        terminal.set_selected_demodulation_threshold_db(link_type, None)
        return _build_allocation_result(True, 0.0, None, None)

    if beam is None or system_id is None or c_n0_db_hz is None:
        terminal.set_allocated_bandwidth_hz(link_type, None)
        terminal.set_bandwidth_allocation_failure_reason(
            link_type,
            NO_SERVING_SATELLITE_OR_BEAM,
        )
        terminal.set_selected_modulation(link_type, None)
        terminal.set_selected_coding(link_type, None)
        terminal.set_selected_information_rate_bps(link_type, None)
        terminal.set_selected_eb_n0_db(link_type, None)
        # todo 7_24 新增：未选中 MCS 时不记录解调门限。
        terminal.set_selected_demodulation_threshold_db(link_type, None)
        return _build_allocation_result(
            False,
            None,
            NO_SERVING_SATELLITE_OR_BEAM,
            None,
        )

    rows, failure_reason = get_link_parameter_rows(table_cache, system_id, link_type)
    if failure_reason is not None:
        terminal.set_allocated_bandwidth_hz(link_type, None)
        terminal.set_bandwidth_allocation_failure_reason(link_type, failure_reason)
        terminal.set_selected_modulation(link_type, None)
        terminal.set_selected_coding(link_type, None)
        terminal.set_selected_information_rate_bps(link_type, None)
        terminal.set_selected_eb_n0_db(link_type, None)
        # todo 7_24 新增：参数表不可用时未选中 MCS，不记录解调门限。
        terminal.set_selected_demodulation_threshold_db(link_type, None)
        return _build_allocation_result(False, None, failure_reason, None)

    # todo 8_2 修改开始：上下行统一读取当前服务波束终端数量；仅下行 Eb/N0 使用。
    served_terminal_ids = getattr(beam, "served_terminal_ids", [])
    served_terminal_count = len(served_terminal_ids or [])
    # todo 8_2 修改结束

    beam_total_bandwidth_hz = None
    if link_type in DOWNLINK_LINK_TYPES:
        get_downlink_bandwidth_hz = getattr(beam, "get_downlink_bandwidth_hz", None)
        if get_downlink_bandwidth_hz is None or not callable(get_downlink_bandwidth_hz):
            raise AttributeError(
                "Downlink beam must provide callable get_downlink_bandwidth_hz()."
            )
        beam_total_bandwidth_hz = get_downlink_bandwidth_hz()

    option_result = select_bandwidth_option(
        rows=rows,
        required_rate_bps=required_rate_bps,
        modulation=modulation,
        coding=coding,
        c_n0_db_hz=c_n0_db_hz,
        link_type=link_type,
        beam_total_bandwidth_hz=beam_total_bandwidth_hz,
        served_terminal_count=served_terminal_count,
    )
    if option_result["success"] is not True:
        option_failure_reason = option_result["failure_reason"]
        terminal.set_allocated_bandwidth_hz(link_type, None)
        terminal.set_bandwidth_allocation_failure_reason(
            link_type,
            option_failure_reason,
        )
        if option_failure_reason in (
                REQUIRED_RATE_NOT_SATISFIED,
                EB_N0_BELOW_DEMODULATION_THRESHOLD,
        ):
            terminal.set_selected_modulation(link_type, modulation)
            terminal.set_selected_coding(link_type, coding)
        else:
            terminal.set_selected_modulation(link_type, None)
            terminal.set_selected_coding(link_type, None)
        terminal.set_selected_information_rate_bps(link_type, None)
        terminal.set_selected_eb_n0_db(link_type, None)
        # todo 7_24 新增：质量筛选未选中 MCS 时不记录解调门限。
        terminal.set_selected_demodulation_threshold_db(link_type, None)
        return option_result

    selected_bandwidth_hz = option_result["allocated_bandwidth_hz"]
    selected_row = option_result["selected_row"]
    if beam.deduct_allocatable_bandwidth_hz(selected_bandwidth_hz) is not True:
        terminal.set_allocated_bandwidth_hz(link_type, None)
        terminal.set_bandwidth_allocation_failure_reason(
            link_type,
            INSUFFICIENT_BEAM_BANDWIDTH,
        )
        terminal.set_selected_modulation(link_type, selected_row["modulation"])
        terminal.set_selected_coding(link_type, selected_row["coding"])
        terminal.set_selected_information_rate_bps(link_type, None)
        # todo 7_24 新增：MCS 已通过质量筛选，保留质量诊断值。
        terminal.set_selected_eb_n0_db(link_type, option_result["selected_eb_n0_db"])
        terminal.set_selected_demodulation_threshold_db(
            link_type,
            option_result["selected_demodulation_threshold_db"],
        )
        return _build_allocation_result(
            False,
            None,
            INSUFFICIENT_BEAM_BANDWIDTH,
            selected_row,
            selected_eb_n0_db=option_result["selected_eb_n0_db"],
            selected_demodulation_threshold_db=(
                option_result["selected_demodulation_threshold_db"]
            ),
        )

    terminal.set_allocated_bandwidth_hz(link_type, selected_bandwidth_hz)
    terminal.set_bandwidth_allocation_failure_reason(link_type, None)
    terminal.set_selected_modulation(link_type, selected_row["modulation"])
    terminal.set_selected_coding(link_type, selected_row["coding"])
    terminal.set_selected_information_rate_bps(
        link_type,
        float(selected_row["information_rate_bps"]),
    )
    terminal.set_selected_eb_n0_db(link_type, option_result["selected_eb_n0_db"])
    # todo 7_24 新增：成功分配时记录选中 MCS 的解调门限。
    terminal.set_selected_demodulation_threshold_db(
        link_type,
        option_result["selected_demodulation_threshold_db"],
    )
    return option_result
# todo 7_15 修改结束


def allocate_terminal_link_bandwidth_by_default_strategy(
    terminal: Any,
    beam: Any,
    system_id: Optional[str],
    link_type: str,
    table_cache: Dict[str, Dict[str, List[Dict[str, Any]]]],
) -> Dict[str, Any]:
    """
    使用默认策略为终端的单类链路分配带宽。

    输入参数：
        terminal: Any
            终端对象。格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。
        beam: Any
            当前链路服务波束对象。格式示例：TransmitBeam(...)。
        system_id: str 或 None
            服务卫星所属系统 ID。格式示例："WB1"。
        link_type: str
            链路类型。格式示例："service_uplink"。
        table_cache: dict
            系统链路参数表缓存。格式示例：
            {"WB1": {"service_uplink": [{"required_bandwidth_hz": 100000.0}]}}。

    返回值：
        dict
            分配结果。格式示例：
            {"success": False, "allocated_bandwidth_hz": None,
             "failure_reason": "required_rate_not_satisfied", "selected_row": None}。

    功能和实现思路：
        当前默认策略不引入链路耦合规则，直接调用单链路分配函数；
        未来可在此处加入“信令链路成功后才允许业务链路分配”等规则。
    """
    return allocate_single_link_bandwidth(
        terminal=terminal,
        beam=beam,
        system_id=system_id,
        link_type=link_type,
        table_cache=table_cache,
    )


def get_system_bandwidth_allocator(system_id: Optional[str]) -> Any:
    """
    根据系统 ID 返回带宽分配策略函数。

    输入参数：
        system_id: str 或 None
            服务卫星所属系统 ID。格式示例："REL"。

    返回值：
        callable
            带宽分配策略函数。格式示例：
            allocate_terminal_link_bandwidth_by_default_strategy。

    功能和实现思路：
        当前 XW/WB1/WB2/REL 四个系统均使用默认策略；保留该函数作为
        系统级差异化策略入口，未来可根据 system_id 返回不同函数。
    """
    _ = system_id
    return allocate_terminal_link_bandwidth_by_default_strategy


def _build_allocation_result(
    success: bool,
    allocated_bandwidth_hz: Optional[float],
    failure_reason: Optional[str],
    selected_row: Optional[Dict[str, Any]],
    # todo 7_15 修改开始
    selected_eb_n0_db: Optional[float] = None,
    # todo 7_15 修改结束
    # todo 7_24 新增：选中 MCS 的解调门限。
    selected_demodulation_threshold_db: Optional[float] = None,
) -> Dict[str, Any]:
    """
    构造统一格式的带宽分配结果。

    输入参数：
        success: bool
            是否分配成功。格式示例：True。
        allocated_bandwidth_hz: float 或 None
            分配到的带宽，单位 Hz。格式示例：100000.0 或 None。
        failure_reason: str 或 None
            分配失败原因。格式示例："insufficient_beam_bandwidth" 或 None。
        selected_row: dict 或 None
            被选中的链路参数行。格式示例：
            {"required_bandwidth_hz": 100000.0} 或 None。
        selected_eb_n0_db: float 或 None
            被选中链路参数行对应的 Eb/N0，单位 dB。格式示例：24.44 或 None。
        selected_demodulation_threshold_db: float 或 None
            被选中链路参数行对应的解调门限，单位 dB。格式示例：3.0 或 None。

    返回值：
        dict
            统一格式结果字典。格式示例：
            {"success": True, "allocated_bandwidth_hz": 100000.0,
             "failure_reason": None, "selected_row": {...},
             "selected_eb_n0_db": 24.44,
             "selected_demodulation_threshold_db": 3.0}。

    功能和实现思路：
        将各分支的返回值集中成相同结构，便于后续调度层、测试代码和
        结果记录逻辑读取。
    """
    return {
        "success": success,
        "allocated_bandwidth_hz": allocated_bandwidth_hz,
        "failure_reason": failure_reason,
        "selected_row": selected_row,
        # todo 7_15 修改开始
        "selected_eb_n0_db": selected_eb_n0_db,
        # todo 7_15 修改结束
        # todo 7_24 新增：返回选中 MCS 的解调门限。
        "selected_demodulation_threshold_db": (
            selected_demodulation_threshold_db
        ),
    }


def _load_single_system_table(
    workbook_path: Path,
    required_link_types: Optional[Iterable[str]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    读取单个系统的链路参数工作簿。

    输入参数：
        workbook_path: Path
            系统链路参数工作簿路径。格式示例：
            Path("D:/.../Input_Files/System/System4/Link_Capacity/XW.xls")。
        required_link_types: iterable[str] 或 None
            当前工作簿中必须存在且必须具备标准表头的链路类型集合。
            格式示例：{"service_downlink", "signaling_downlink"}。
            若为 None，则默认四类链路均为必需。

    返回值：
        dict
            单个系统的链路参数表。格式示例：
            {"service_downlink": [{"required_bandwidth_hz": 100000.0}]}。

    功能和实现思路：
        打开指定 .xls 文件，按 LINK_STAGE_ORDER 遍历四类链路；
        对 required_link_types 中的链路，若 sheet 缺失则直接报错，
        若 sheet 存在则先校验表头关键列；对非必需链路，sheet 缺失时跳过；
        最后读取存在的 sheet 并标准化行数据。
    """
    if required_link_types is None:
        required_link_type_set = set(LINK_STAGE_ORDER)
    else:
        required_link_type_set = set(required_link_types)

    workbook = xlrd.open_workbook(str(workbook_path))
    system_table = {}

    for link_type in LINK_STAGE_ORDER:
        sheet_name = _find_sheet_name(workbook, link_type)
        if sheet_name is None:
            if link_type in required_link_type_set:
                raise ValueError(
                    "Missing required link parameter sheet. "
                    "workbook_path={}, link_type={}, expected_sheet_names={}".format(
                        workbook_path,
                        link_type,
                        LINK_SHEET_NAME_MAP.get(link_type, (link_type,)),
                    )
                )
            continue
        sheet = workbook.sheet_by_name(sheet_name)
        if link_type in required_link_type_set:
            _validate_required_columns(sheet=sheet, workbook_path=workbook_path)
        system_table[link_type] = _read_sheet_rows(
            sheet=sheet,
            workbook_path=workbook_path,
            validate_rows=link_type in required_link_type_set,
        )

    return system_table


def _validate_required_columns(sheet: Any, workbook_path: Path) -> None:
    """
    校验必需链路参数 sheet 是否包含全部关键表头列。

    输入参数：
        sheet: Any
            xlrd sheet 对象。格式示例：workbook.sheet_by_name("service_downlink")。
        workbook_path: Path
            当前 sheet 所属工作簿路径。格式示例：
            Path("D:/.../Input_Files/System/System4/Link_Capacity/XW.xls")。

    返回值：
        None
            校验通过时无返回数据。格式示例：None。

    功能和实现思路：
        读取 sheet 第 1 行表头，将非空表头名称组成集合；
        与 REQUIRED_LINK_PARAMETER_COLUMNS 中定义的关键列逐项比对；
        若存在缺失列，则抛出 ValueError，错误信息仅包含 workbook_path、
        sheet.name 和 missing column names，便于用户定位格式问题。
    """
    actual_column_names = set()

    if sheet.nrows > 0:
        for col_index in range(sheet.ncols):
            column_name = _normalize_text(sheet.cell_value(0, col_index))
            if column_name is not None:
                actual_column_names.add(column_name)

    missing_column_names = [
        column_name
        for column_name in REQUIRED_LINK_PARAMETER_COLUMNS
        if column_name not in actual_column_names
    ]

    if missing_column_names:
        raise ValueError(
            "Invalid link parameter sheet header. "
            "workbook_path={}, sheet.name={}, missing column names={}".format(
                workbook_path,
                sheet.name,
                missing_column_names,
            )
        )


def validate_link_capacity_workbook(file_path) -> None:
    """导入前检查传输能力文件是否恰好包含四类链路的工作表。"""
    path = Path(file_path)
    if path.suffix.lower() != ".xls":
        raise ValueError("传输能力文件须使用 .xls 格式。")
    if xlrd is None:
        raise ValueError("当前运行环境无法读取 .xls 工作簿。")
    try:
        workbook = xlrd.open_workbook(str(path), on_demand=True)
    except Exception as exc:
        raise ValueError("无法读取工作簿，请检查文件格式或文件是否损坏。") from exc
    with workbook:
        # xlrd 的 nsheets 不含图表页等其他标签页。
        sheet_count = max(workbook.nsheets, getattr(workbook, "_all_sheets_count", 0))
        if sheet_count != len(LINK_SHEET_NAME_MAP) or any(
            _find_sheet_name(workbook, link_type) is None for link_type in LINK_SHEET_NAME_MAP
        ):
            raise ValueError("工作簿不符合恰好包含所需四个工作表的要求。")


def _find_sheet_name(workbook: Any, link_type: str) -> Optional[str]:
    """
    查找链路类型对应的实际 sheet 名。

    输入参数：
        workbook: Any
            xlrd 工作簿对象。格式示例：xlrd.open_workbook("XW.xls")。
        link_type: str
            链路类型。格式示例："service_downlink"。

    返回值：
        str 或 None
            工作簿中实际存在的 sheet 名。格式示例："service_downlink"；
            若候选名称均不存在，则返回 None。

    功能和实现思路：
        LINK_SHEET_NAME_MAP 中为每类链路保存候选 sheet 名；
        先做精确匹配，再做去首尾空格和小写后的宽松匹配。
    """
    sheet_names = workbook.sheet_names()
    candidate_names = LINK_SHEET_NAME_MAP.get(link_type, (link_type,))

    for candidate_name in candidate_names:
        if candidate_name in sheet_names:
            return candidate_name

    normalized_sheet_name_map = {
        str(sheet_name).strip().lower(): sheet_name
        for sheet_name in sheet_names
    }
    for candidate_name in candidate_names:
        normalized_name = str(candidate_name).strip().lower()
        if normalized_name in normalized_sheet_name_map:
            return normalized_sheet_name_map[normalized_name]

    return None


def _read_sheet_rows(
    sheet: Any,
    workbook_path: Optional[Path] = None,
    validate_rows: bool = False,
) -> List[Dict[str, Any]]:
    """
    读取并标准化单个 sheet 的数据行。

    输入参数：
        sheet: Any
            xlrd sheet 对象。格式示例：workbook.sheet_by_name("service_downlink")。
        workbook_path: Path 或 None
            当前 sheet 所属工作簿路径。格式示例：
            Path("D:/.../Input_Files/System/System4/Link_Capacity/XW.xls")。
            若为 None，则表示调用方不需要在错误信息中提供工作簿路径。
        validate_rows: bool
            是否对读取出的数据行执行必需字段和取值范围校验。
            格式示例：True 或 False。

    返回值：
        list[dict]
            标准化后的行数据列表。格式示例：
            [{"information_rate_bps": 64000.0, "modulation": "QPSK",
              "coding": "1/2", "demodulation_threshold_db": 3.0,
              "required_bandwidth_hz": 100000.0}]。

    功能和实现思路：
        将第 1 行作为表头，依据 COLUMN_NAME_MAP 将中文列名映射为英文 key；
        将表格中以 kbps/kHz 填写的能力值换算为下游算法使用的 bps/Hz；
        从第 2 行开始读取数据，跳过空行，并保留 Excel 中的 1 基行号；
        当 validate_rows 为 True 时，在每行写入 rows 前调用
        _validate_required_row_values() 校验必需字段、空值和数值范围，
        并在必需 sheet 没有任何有效数据行时抛出错误。
        未加入 COLUMN_NAME_MAP 的列（例如“编号”）不会写入缓存。
    """
    if sheet.nrows <= 0:
        return []

    column_index_map = _build_column_index_map(sheet)
    rows = []

    for row_index in range(1, sheet.nrows):
        row = _build_standard_row(
            sheet=sheet,
            row_index=row_index,
            column_index_map=column_index_map,
            workbook_path=workbook_path,
        )
        if row is not None:
            if validate_rows:
                _validate_required_row_values(
                    row=row,
                    workbook_path=workbook_path,
                    sheet=sheet,
                )
            rows.append(row)

    if validate_rows and not rows:
        raise ValueError(
            "Required link parameter sheet has no valid data rows. "
            "workbook_path={}, sheet.name={}".format(
                workbook_path,
                sheet.name,
            )
        )

    return rows


def _build_column_index_map(sheet: Any) -> Dict[int, str]:
    """
    构建 sheet 列序号到标准字段名的映射。

    输入参数：
        sheet: Any
            xlrd sheet 对象。格式示例：workbook.sheet_by_name("service_downlink")。

    返回值：
        dict
            列序号到标准字段名的映射。格式示例：
            {1: "information_rate_bps", 2: "modulation", 5: "required_bandwidth_hz"}。

    功能和实现思路：
        读取首行表头，将 COLUMN_NAME_MAP 中支持的列名转换为后续算法使用的
        英文字段名；未识别的列（例如“编号”）会被忽略。
    """
    column_index_map = {}

    for col_index in range(sheet.ncols):
        column_name = _normalize_text(sheet.cell_value(0, col_index))
        if column_name in COLUMN_NAME_MAP:
            column_index_map[col_index] = COLUMN_NAME_MAP[column_name]

    return column_index_map


def _build_standard_row(
    sheet: Any,
    row_index: int,
    column_index_map: Dict[int, str],
    workbook_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """
    构建单行标准化链路参数数据。

    输入参数：
        sheet: Any
            xlrd sheet 对象。格式示例：workbook.sheet_by_name("service_downlink")。
        row_index: int
            xlrd 的 0 基行号。格式示例：1。
        column_index_map: dict
            列序号到标准字段名的映射。格式示例：
            {1: "information_rate_bps", 2: "modulation", 3: "coding"}。
        workbook_path: Path 或 None
            当前 sheet 所属工作簿路径。格式示例：
            Path("D:/.../Input_Files/System/System4/Link_Capacity/XW.xls")。
            若为 None，则表示调用方不需要在数值转换错误中提供工作簿路径。

    返回值：
        dict 或 None
            标准化行数据。格式示例：
            {"information_rate_bps": 64000.0, "modulation": "QPSK",
             "coding": "1/2", "source_row_index": 2}。
            若该行没有任何有效字段，则返回 None。

    功能和实现思路：
        按 column_index_map 读取行内单元格，并根据目标字段类型转换为
        数值或文本；其中信息速率由 kbps 换算为 bps，占用带宽由 kHz
        换算为 Hz；若数值列无法转换为 float，则抛出包含 workbook_path、
        sheet.name、行号、列名和原始值的错误；若整行均为空，则跳过。
    """
    row = {"source_row_index": row_index + 1}
    has_value = False

    for col_index, field_name in column_index_map.items():
        raw_value = sheet.cell_value(row_index, col_index)
        if field_name in (
                "information_rate_bps",
                "demodulation_threshold_db",
                "required_bandwidth_hz",
        ):
            try:
                value = _normalize_number(raw_value)
            except (TypeError, ValueError) as exc:
                column_name = LINK_PARAMETER_FIELD_DISPLAY_NAME_MAP.get(field_name, field_name)
                raise ValueError(
                    "Invalid numeric link parameter cell. "
                    "workbook_path={}, sheet.name={}, row={}, column={}, value={!r}".format(
                        workbook_path,
                        sheet.name,
                        row_index + 1,
                        column_name,
                        raw_value,
                    )
                ) from exc
            unit_scale = LINK_PARAMETER_FIELD_UNIT_SCALE_MAP.get(field_name)
            if value is not None and unit_scale is not None:
                value *= unit_scale
        else:
            value = _normalize_text(raw_value)

        row[field_name] = value
        if value is not None:
            has_value = True

    if not has_value:
        return None

    return row


def _validate_required_row_values(
    row: Dict[str, Any],
    workbook_path: Optional[Path],
    sheet: Any,
) -> None:
    """
    校验必需链路参数 sheet 中单行标准化数据的字段完整性和基础取值范围。

    输入参数：
        row: dict
            _build_standard_row() 返回的标准化行数据。格式示例：
            {
                "source_row_index": 2,
                "information_rate_bps": 64000.0,
                "modulation": "QPSK",
                "coding": "1/2 LDPC",
                "demodulation_threshold_db": 0.0,
                "required_bandwidth_hz": 180000.0,
            }。
        workbook_path: Path 或 None
            当前 sheet 所属工作簿路径。格式示例：
            Path("D:/.../Input_Files/System/System4/Link_Capacity/XW.xls")。
            若为 None，则表示调用方不需要在错误信息中提供工作簿路径。
        sheet: Any
            xlrd sheet 对象。格式示例：workbook.sheet_by_name("service_downlink")。

    返回值：
        None
            校验通过时无返回数据。格式示例：None。

    功能和实现思路：
        针对必需 sheet 中已经标准化的单行数据，逐项检查 REQUIRED_LINK_PARAMETER_FIELDS：
        必需字段必须存在且非空；modulation/coding 必须为非空字符串；
        数值字段必须为有限数；information_rate_bps 必须大于等于 0，
        required_bandwidth_hz 必须大于 0。若任一条件不满足，则抛出包含
        workbook_path、sheet.name、行号、列名、当前值和原因的 ValueError。
    """
    row_number = row.get("source_row_index")

    for field_name in REQUIRED_LINK_PARAMETER_FIELDS:
        column_name = LINK_PARAMETER_FIELD_DISPLAY_NAME_MAP.get(field_name, field_name)

        if field_name not in row:
            raise ValueError(
                "Invalid link parameter row. "
                "workbook_path={}, sheet.name={}, row={}, column={}, value={!r}, reason={}".format(
                    workbook_path,
                    sheet.name,
                    row_number,
                    column_name,
                    None,
                    "required field is missing",
                )
            )

        value = row[field_name]
        if value is None:
            raise ValueError(
                "Invalid link parameter row. "
                "workbook_path={}, sheet.name={}, row={}, column={}, value={!r}, reason={}".format(
                    workbook_path,
                    sheet.name,
                    row_number,
                    column_name,
                    value,
                    "required value is missing",
                )
            )

        if field_name in TEXT_LINK_PARAMETER_FIELDS:
            if not isinstance(value, str) or value.strip() == "":
                raise ValueError(
                    "Invalid link parameter row. "
                    "workbook_path={}, sheet.name={}, row={}, column={}, value={!r}, reason={}".format(
                        workbook_path,
                        sheet.name,
                        row_number,
                        column_name,
                        value,
                        "required text value is empty",
                    )
                )
            continue

        if field_name in NUMERIC_LINK_PARAMETER_FIELDS:
            if isinstance(value, bool):
                numeric_value = None
            else:
                try:
                    numeric_value = float(value)
                except (TypeError, ValueError):
                    numeric_value = None

            if numeric_value is None or not math.isfinite(numeric_value):
                raise ValueError(
                    "Invalid link parameter row. "
                    "workbook_path={}, sheet.name={}, row={}, column={}, value={!r}, reason={}".format(
                        workbook_path,
                        sheet.name,
                        row_number,
                        column_name,
                        value,
                        "required value must be finite number",
                    )
                )

            if field_name == "information_rate_bps" and numeric_value < 0.0:
                raise ValueError(
                    "Invalid link parameter row. "
                    "workbook_path={}, sheet.name={}, row={}, column={}, value={!r}, reason={}".format(
                        workbook_path,
                        sheet.name,
                        row_number,
                        column_name,
                        value,
                        "information_rate_bps must be >= 0",
                    )
                )

            if field_name == "required_bandwidth_hz" and numeric_value <= 0.0:
                raise ValueError(
                    "Invalid link parameter row. "
                    "workbook_path={}, sheet.name={}, row={}, column={}, value={!r}, reason={}".format(
                        workbook_path,
                        sheet.name,
                        row_number,
                        column_name,
                        value,
                        "required_bandwidth_hz must be > 0",
                    )
                )


def _normalize_text(value: Any) -> Optional[str]:
    """
    将单元格内容转换为文本。

    输入参数：
        value: Any
            单元格原始值。格式示例："QPSK" 或 1.0。

    返回值：
        str 或 None
            去除首尾空格后的文本。格式示例："QPSK"；
            若输入为空字符串或 None，则返回 None。

    功能和实现思路：
        对字符串做 strip；对非字符串按 str(...) 转换；
        空值统一返回 None，方便后续筛选函数判断。
    """
    if value is None:
        return None

    text = str(value).strip()
    if text == "":
        return None

    return text


def _normalize_number(value: Any) -> Optional[float]:
    """
    将单元格内容转换为浮点数。

    输入参数：
        value: Any
            单元格原始值。格式示例：64000、"64000" 或 ""。

    返回值：
        float 或 None
            转换后的数值。格式示例：64000.0；
            若输入为空字符串或 None，则返回 None。

    功能和实现思路：
        空值返回 None；非空值先转为字符串并移除逗号，再转换为 float。
    """
    if value is None:
        return None

    if isinstance(value, str):
        value = value.strip()
        if value == "":
            return None
        value = value.replace(",", "")

    return float(value)
