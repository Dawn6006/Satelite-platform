# -*- coding: utf-8 -*-
"""
routing_v1 核心选路算法模块。

本文件只负责路径选择规则，不负责主流程调度，也不负责从 CSV 加载节点。
routing_main.py 会在每个时间步准备好节点状态后调用本模块。

主要职责：
    1. 判断显式 TTC_Station 与 Flying_Terminal 通信时是否可直接链路；
    2. 为终端/TTC 枚举可见接入卫星候选，并计算距离、时延、仰角、链路质量和波束可用性；
    3. 构造卫星、地面站、星间链路和地面骨干链路拓扑；
    4. 在候选接入星和混合拓扑上搜索端到端路径；
    5. 按时延、链路质量、仰角、系统切换惩罚、地面中转惩罚计算综合代价并选择最优路径。

命名说明：代码为兼容现有 CSV 和调用方仍使用 ``snr_db`` 字段，但当前底层
channel.py 返回的是 C/N0（dB-Hz）。本模块只传递和比较该值，不在这里扣除带宽。

当前拓扑规则：
    - 终端可以接入任意满足仰角门限的已配置 GEO/LEO 卫星；
    - 同星座 LEO 星间链路按既有固定邻接规则构建；
    - LEO_Tilted 与 LEO_Polar 不直接互联；
    - 默认同一LEO星座内部只走星间链，星间不可达时不借地面站绕行；
    - 不同系统卫星不直接互联；
    - System1、System2各自内部的GEO按地球遮挡及独立距离门限建链；
    - LEO-GEO及跨系统卫星不直接建链；
    - 卫星只连接同系统地面站；
    - 地面站之间可作为地面骨干链路互联。
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple

from Simulation_Analysis.algorithms.access_selection import calculate_remaining_service_time_s
from Simulation_Analysis.algorithms.routing_v1.routing_config import ROUTING_CONFIG, RoutingOptions
from Simulation_Analysis.algorithms.routing_v1.routing_snr_adapter import (
    RoutingSnrLinkQualityProvider,
)
from Config import analysis_config
from Config import scenario_config
from Scenario_Create.input_validator import finite_number, parse_nonnegative_int
from Simulation_Analysis.core.scenario_helper import ScenarioHelper
from Simulation_Analysis.utils.tool import (
    calc_distance_m, calc_elevation_angle_deg, llh_to_ecef, WGS84_A_M, WGS84_B_M,
)


LIGHT_SPEED_M_S = 299792458.0
ISL_LINK_TYPES = frozenset(("LEO_LEO", "GEO_GEO"))


@dataclass
class RouteSearchResult:
    """保存一次只读路径搜索产生的候选或失败结果。

    ``search_route_candidates()`` 返回本对象，routing_runner 随后按 cost 尝试
    正式提交。候选字典不得再包含 ``route_candidates``，从结构上避免候选引用
    其所在列表；搜索失败时，``failure_result`` 保留旧流程的失败字段。

    本对象只组织返回数据，不修改 ScenarioHelper、终端、卫星或波束状态。
    """

    candidates: List[Dict[str, Any]]
    failure_result: Optional[Dict[str, Any]] = None


def _delay_ms(distance_m: float) -> float:
    """将传播距离（米）转换为单程光速传播时延（毫秒）。

    拓扑建边和终端接入候选都会调用本函数。这里只计算自由空间传播时间，
    不包含节点处理时延、排队时延或重传时延，也不修改任何场景状态。
    """
    return float(distance_m) / LIGHT_SPEED_M_S * 1000.0


def _clip(value: float, min_value: float = 0.0, max_value: float = 1.0) -> float:
    """将数值限制在给定闭区间内。

    路径评分阶段用它保护归一化后的 C/N0 奖励和仰角奖励，避免浮点误差或
    异常参考值使奖励越过预期范围。函数只返回截断后的新数值。
    """
    return max(min_value, min(max_value, float(value)))


def _finite_float_or_none(value: Any) -> Optional[float]:
    """将输入值转换为有限浮点数；无法转换时返回 ``None``。

    候选 C/N0 硬过滤和动态评分都调用本函数，以统一排除空值、非数字字符串、
    NaN 和正负无穷；它不区分字段物理含义。
    """
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _get_node_id(obj: Any) -> str:
    """从真实实体中读取 routing_v1 使用的统一节点 ID。

    读取优先级为 ``satellite_id -> station_id -> terminal_id``。拓扑构建、
    类型识别、结果装配都通过该入口避免在主流程中重复判断实体类别；
    不支持的对象显式抛错，防止把空 ID 写入图。
    """
    if hasattr(obj, "satellite_id"):
        return str(obj.satellite_id)
    if hasattr(obj, "station_id"):
        return str(obj.station_id)
    if hasattr(obj, "terminal_id"):
        return str(obj.terminal_id)
    raise ValueError(f"Unsupported node object: {type(obj).__name__}")


def _get_node_type(obj: Any) -> str:
    """根据实体属性和 ID 前缀推断统一节点类型。

    返回 satellite、ground_station、ttc_station、flying_terminal、
    fixed_terminal、terminal 或 unknown。``search_route_candidates()`` 使用
    该结果决定端点是否需要额外生成一段卫星接入候选。
    """
    if hasattr(obj, "satellite_id"):
        return "satellite"
    node_id = (
        getattr(obj, "terminal_id", None)
        or getattr(obj, "station_id", None)
    )
    if node_id is not None and _is_ttc_station_id(str(node_id)):
        return "ttc_station"
    if hasattr(obj, "station_id"):
        return "ground_station"
    if hasattr(obj, "terminal_id"):
        node_id = str(obj.terminal_id)
        if node_id.startswith("Flying_Terminal"):
            return "flying_terminal"
        if node_id.startswith("Fixed_Terminal"):
            return "fixed_terminal"
        return "terminal"
    return "unknown"


def _requires_satellite_access_candidate(node_type: str) -> bool:
    """判断端点是否需要先生成一段卫星接入候选。

    参数 ``node_type`` 是 _get_node_type() 产生的统一类型字符串。
    飞行终端、固定终端、TTC 和通用 terminal 都不直接位于混合拓扑中，必须
    通过接入卫星进入或离开拓扑；地面站和卫星本身已经是拓扑节点，不需要额外
    接入候选。这个名称描述的是选路处理方式，不把 TTC 误称为普通终端。
    """
    return node_type in ("flying_terminal", "fixed_terminal", "ttc_station", "terminal")


def _is_satellite_id(node_id: str) -> bool:
    """判断 ID 是否属于 GEO/LEO 卫星；供拓扑校验和路径统计使用。"""
    return node_id.startswith("GEO_") or node_id.startswith("LEO_")


def _is_ground_station_id(node_id: str) -> bool:
    """判断 ID 是否属于地面中继站；供建边、结果装配和中转计数使用。"""
    return node_id.startswith("GroundStation_")


def _is_ttc_station_id(node_id: str) -> bool:
    """判断 ID 是否属于 TTC 测控站；用于区分 TTC 与普通地面站/终端。"""
    return node_id.startswith("TTC_Station")


def infer_system_type_by_prefix(node_id: str) -> Optional[str]:
    """根据节点 ID 前缀推断 routing_v1 的通信系统标签。

    本函数只做前缀映射，返回 System1～System4、TERMINAL 或 ``None``。
    路径系统序列、跨系统切换计数和拓扑规则校验都使用这一统一口径；
    它不读取实体的 XW/WB1/WB2/REL ``system_id``。
    """
    if node_id.startswith("GEO_1_") or node_id.startswith("GroundStation_1_"):
        return "System1"
    if node_id.startswith("GEO_2_") or node_id.startswith("GroundStation_2_"):
        return "System2"
    if node_id.startswith("GEO_0_") or node_id.startswith("GroundStation_0_"):
        return "System3"
    if (
        node_id.startswith("LEO_Tilted_")
        or node_id.startswith("LEO_Polar_")
        or node_id.startswith("GroundStation_3_")
    ):
        return "System4"
    if (
        node_id.startswith("Flying_Terminal")
        or node_id.startswith("Fixed_Terminal")
        or _is_ttc_station_id(node_id)
    ):
        return "TERMINAL"
    return None


def infer_system_type(node_id: str) -> str:
    """
    根据节点 ID 推断其所属系统类型。

    四系统划分：
        System1  : GEO_1_x 卫星 和 GroundStation_1_x 地面站
        System2  : GEO_2_x 卫星 和 GroundStation_2_x 地面站
        System3  : GEO_0_x 卫星 和 GroundStation_0_x 地面站
        System4  : LEO_Tilted_x_x / LEO_Polar_x_x 卫星 和 GroundStation_3_x 地面站
        TERMINAL : 飞行终端 / 固定终端
        UNKNOWN  : 未识别
    """
    sys_type = infer_system_type_by_prefix(node_id)
    return sys_type if sys_type is not None else "UNKNOWN"


def _get_satellite_system_id(satellite: Any) -> Optional[str]:
    """读取卫星实体在主仿真中使用的物理系统 ID。

    这里的 ``system_id`` 与选路中的 ``System1``～``System4`` 不是同一个概念：

    - ``system_id`` 是 ScenarioHelper、波束和链路预算使用的系统配置标识，
      例如 ``XW``、``WB1``、``WB2`` 或 ``REL``；
    - ``system_type`` 是 routing_v1 根据节点 ID 前缀划分的拓扑系统标签，
      用于统计跨系统切换。

    卫星实体只定义了 ``get_system_id()/system_id``，并没有统一的
    ``system_type`` 属性。将二者混用正是候选 CSV 中系统类型长期显示
    ``UNKNOWN`` 的原因。该 helper 只负责兼容读取物理系统 ID，不修改实体。
    """
    getter = getattr(satellite, "get_system_id", None)
    value = getter() if callable(getter) else getattr(satellite, "system_id", None)
    return None if value is None else str(value)


def _routing_system_type_for_satellite(satellite: Any) -> str:
    """返回卫星在 routing_v1 拓扑中的 ``System1``～``System4`` 标签。

    选路的系统划分来自卫星 ID 前缀，因此必须调用 ``infer_system_type()``，
    不能读取并不存在的 ``satellite.system_type``，也不能直接把 ``XW/REL``
    等物理 ``system_id`` 写入该字段。这样候选表中的接入系统类型、路径系统
    序列和系统切换计数才能使用完全相同的口径。
    """
    return infer_system_type(_get_node_id(satellite))


def _add_undirected_edge(
    graph: Dict[str, Dict[str, Dict[str, Any]]],
    node_a: str,
    node_b: str,
    distance_m: float,
    link_type: str,
    elevation_deg: Optional[float] = None,
) -> None:
    """向邻接表图中添加一条属性完全对称的双向边。

    ``build_mixed_topology()`` 用它添加 LEO-LEO、卫星-地面站等物理链路。
    函数根据距离调用 ``_delay_ms()`` 生成传播时延，并同时写入两个方向；
    不判断该边是否符合系统规则，规则由调用方和后续校验函数负责。
    """
    graph.setdefault(node_a, {})
    graph.setdefault(node_b, {})
    edge_info = {
        "distance_m": float(distance_m),
        "delay_ms": _delay_ms(distance_m),
        "link_type": link_type,
        "elevation_deg": elevation_deg,
    }
    graph[node_a][node_b] = edge_info
    graph[node_b][node_a] = dict(edge_info)


def parse_leo_id(satellite_id: str) -> Tuple[str, int, int]:
    """把 ``LEO_<类型>_<轨道面>_<星号>`` 解析成邻接计算所需三元组。

    ``build_fixed_leo_isl_edges()`` 用解析结果寻找同轨前一颗卫星和相邻轨道面
    卫星；调用方必须保证 ID 遵循项目 LEO 命名规则。
    """
    parts = satellite_id.split("_")
    return parts[1].upper(), int(parts[2]), int(parts[3])


def build_leo_id(constellation_type: str, plane_idx: int, sat_idx: int) -> str:
    """按项目命名规则反向生成一个 LEO 卫星 ID。

    仅供固定邻接 ISL 构造使用；TILTED 生成 ``LEO_Tilted`` 前缀，其余类型
    按 POLAR 处理。本函数只生成字符串，不验证该卫星是否实际存在。
    """
    prefix = "LEO_Tilted" if constellation_type == "TILTED" else "LEO_Polar"
    return f"{prefix}_{plane_idx}_{sat_idx}"


def get_leo_constellation_config(constellation_type: str) -> Dict[str, int]:
    """返回固定邻接算法所需的 LEO 星座结构参数。

    数量和相位统一从场景配置读取，不要求分析配置增加相位字段。
    只核对分析侧已有的数量，确保实体初始化规模与场景一致。
    相位在这里是首尾面的整数编号偏移；非整数轨道相位不能静默取整。
    实际停用/缺失卫星仍由sat_map过滤，不用活动数量反推完整星座规模。
    """
    packages = {
        "TILTED": (analysis_config.XW_TILTED_LEO_CONFIG, "leo_tilted"),
        "POLAR": (analysis_config.XW_POLAR_LEO_CONFIG, "leo_polar"),
    }
    if constellation_type not in packages:
        raise ValueError(f"未知LEO星座类型：{constellation_type}")
    package, scene_key = packages[constellation_type]
    scene = scenario_config.COMMUNICATION_SYSTEMS["System4"]["satellite"][scene_key]
    cfg = {
        "plane_count": parse_nonnegative_int(scene["orbit_planes"], "场景轨道面数"),
        "sats_per_plane": parse_nonnegative_int(scene["sats_per_plane"], "场景每面卫星数"),
    }
    phase = finite_number(scene.get("phase_factor", 0.0), "场景相位因子")
    if not phase.is_integer():
        raise ValueError("固定编号邻接只支持整数值相位因子（1.0等同1），不能将非整数相位截断为编号。")
    cfg["phase_factor"] = int(phase)
    analysis_counts = (
        parse_nonnegative_int(package["plane_count"], "分析轨道面数"),
        parse_nonnegative_int(package["sats_per_plane"], "分析每面卫星数"),
    )
    if (cfg["plane_count"], cfg["sats_per_plane"]) != analysis_counts:
        raise ValueError(f"{constellation_type}场景与分析的数量配置不一致，请重新同步配置并创建场景。")
    return cfg


def build_fixed_leo_isl_edges(leo_satellites: List[Any]) -> List[Tuple[Any, Any]]:
    """根据星座编号关系生成去重后的固定 LEO 星间邻接对。

    流程：
        1. 排除停用卫星并建立 ID 索引；
        2. 对每颗卫星连接同轨前一颗卫星；
        3. 连接相邻轨道面的对应卫星，跨首尾面时应用相位因子；
        4. 只保留两端实体均存在的无向边，并用排序后的 ID 对去重。

    ``build_mixed_topology()`` 随后还会按当前空间距离过滤这些固定邻接对。
    """
    sat_map = {
        sat.satellite_id: sat
        for sat in leo_satellites
        if not (hasattr(sat, "is_active") and getattr(sat, "is_active") is False)
    }
    edges: List[Tuple[Any, Any]] = []
    seen = set()
    configs = {}

    def add_edge(id_a: str, id_b: str) -> None:
        """把一对存在且尚未记录的卫星实体加入局部 ISL 结果。"""
        if id_a == id_b:
            return
        key = tuple(sorted((id_a, id_b)))
        if key in seen:
            return
        seen.add(key)
        if id_a in sat_map and id_b in sat_map:
            edges.append((sat_map[id_a], sat_map[id_b]))

    for sat_id in sat_map:
        constellation_type, plane_idx, sat_idx = parse_leo_id(sat_id)
        if constellation_type not in configs:
            configs[constellation_type] = get_leo_constellation_config(constellation_type)
        cfg = configs[constellation_type]
        plane_count = cfg["plane_count"]
        sats_per_plane = cfg["sats_per_plane"]
        phase_factor = cfg["phase_factor"]
        if not plane_count or not sats_per_plane:
            raise ValueError(f"{constellation_type}配置为零数量却仍有活动卫星：{sat_id}")
        if not (0 <= plane_idx < plane_count and 0 <= sat_idx < sats_per_plane):
            raise ValueError(f"卫星编号超出配置规模：{sat_id}")

        add_edge(
            sat_id,
            build_leo_id(constellation_type, plane_idx, (sat_idx - 1) % sats_per_plane),
        )

        # 单面星座只有面内链路，不把本面伪装成相邻面。
        if plane_count == 1:
            continue
        side_plane_idx = plane_idx + 1
        side_sat_idx = (sat_idx - 1) % sats_per_plane
        if side_plane_idx >= plane_count:
            side_plane_idx = 0
            side_sat_idx = (side_sat_idx + phase_factor) % sats_per_plane
        add_edge(sat_id, build_leo_id(constellation_type, side_plane_idx, side_sat_idx))

    return edges


def _sort_access_candidates(
    candidates: List[Dict[str, Any]],
    delay_weight: float,
    snr_weight: float,
    elevation_weight: float,
) -> None:
    """按单段接入的综合代价排序，参考值取同一端通过硬过滤的候选。"""
    if len(candidates) < 2:
        return

    max_delay_ms = max(candidate["delay_ms"] for candidate in candidates) or 1.0
    max_elevation_deg = max(candidate["elevation_deg"] for candidate in candidates)
    snr_values = [_finite_float_or_none(candidate["snr_db"]) for candidate in candidates]
    max_snr_db = max((value for value in snr_values if value is not None), default=0.0)

    def sort_key(candidate: Dict[str, Any]) -> Tuple[float, float]:
        snr_db = _finite_float_or_none(candidate["snr_db"])
        # 关闭 C/N0 计算时该项为零，仍可按时延和仰角比较。
        snr_reward = 0.0 if snr_db is None else 10.0 ** ((snr_db - max_snr_db) / 10.0)
        elevation_deg = candidate["elevation_deg"]
        elevation_reward = (
            _clip(elevation_deg / max_elevation_deg) if max_elevation_deg > 0.0 else 0.0
        )
        cost = (
            delay_weight * (candidate["delay_ms"] / max_delay_ms)
            - snr_weight * snr_reward
            - elevation_weight * elevation_reward
        )
        return cost, -elevation_deg

    candidates.sort(key=sort_key)


def build_access_candidates(
    terminal: Any,
    satellites: List[Any],
    scenario_helper: ScenarioHelper,
    link_quality_provider: RoutingSnrLinkQualityProvider,
    min_elevation_deg: float = 10.0,
    max_candidates: int = 5,
    exclude_geo: bool = False,
    link_type: str = "service_downlink",
    snr_threshold_db: Optional[float] = None,
    require_snr: bool = False,
    *,
    delay_weight: float = ROUTING_CONFIG["w_delay"],
    snr_weight: float = ROUTING_CONFIG["w_snr"],
    elevation_weight: float = ROUTING_CONFIG["w_elevation"],
) -> List[Dict[str, Any]]:
    """
    为一个终端类节点生成可接入卫星候选。

    本函数用于普通飞行终端、固定终端，也用于 TTC_Station 经卫星回退时的
    卫星接入段。它只生成候选，不决定最终路径。

    参数：
        terminal:
            需要接入的真实终端或 TTC 对象。
        satellites:
            按既有顺序枚举的候选卫星对象；该顺序会影响同分候选先后关系。
        scenario_helper / link_quality_provider:
            当前场景唯一 helper 及绑定该 helper 的候选链路试算器。
        min_elevation_deg:
            卫星接入最低仰角，单位为度。
        max_candidates:
            硬过滤后按单段接入综合代价保留的最大数量；非正数表示不截断。
        exclude_geo:
            是否排除 ID 以 GEO_ 开头的卫星。
        link_type:
            ``service_uplink`` 使用卫星 Rx service beam；
            ``service_downlink`` 使用卫星 Tx service beam。
        snr_threshold_db / require_snr:
            历史命名下的 C/N0 门限（dB-Hz）及是否启用质量硬过滤。
        delay_weight / snr_weight / elevation_weight:
            对单段接入传播时延、对应方向 C/N0、终端看卫星仰角的评分权重。

    调用步骤：
        1. TTC 使用 ScenarioHelper.get_ttc_satellite_access_candidates() 取得统一
           口径的可见星；普通终端直接遍历所有候选卫星；
        2. 普通终端用 calc_elevation_angle_deg() 计算终端到卫星仰角；
        3. 过滤低于 min_elevation_deg 的卫星；
        4. 用 calc_distance_m() 和 _delay_ms() 计算距离与传播时延；
        5. 调用 link_quality_provider.get_terminal_satellite_quality()，取得
           正确方向的业务波束 ID、资源状态和候选链路质量；
        6. 上行候选必须有卫星 Rx service 波束，下行候选必须有卫星 Tx
           service 波束；缺少波束的候选直接淘汰；
        7. require_snr=True 时，继续淘汰链路质量为空、非有限值或低于
           snr_threshold_db 的候选；
        8. 先完成上述硬过滤，再按单段接入综合代价升序保留 max_candidates 个。

    新增参数：
        snr_threshold_db:
            历史兼容字段名；当前表示候选接入链路最低 C/N0（dB-Hz），仅在
            require_snr=True 时生效。
        require_snr:
            True 表示波束与链路质量门限都是硬条件；False 表示关闭链路质量
            计算/评分，但波束资源仍然是硬条件。

    返回值：
        只返回真正具备方向性业务波束、并通过所需链路质量门限的候选列表。
        每个候选保留 resource_feasible 和 resource_failure_reason 字段，供后续
        调试和结果扩展使用。本函数不占用波束，也不写回终端服务状态。

    注意：
        scenario_helper 是当前时间步的新版 ScenarioHelper。TTC 候选必须通过它
        复用主仿真的可见星规则，不能再从 business_info 中传入隐藏回调。
        最终路径不在这里选择，而是在 search_route_candidates() 中综合
        源/目标接入候选、拓扑路径、SNR、时延和权重后决定。
    """
    # 步骤 0：准备只读扫描变量。terminal 的位置已在当前时间步开始时更新；
    # candidates 暂存逐颗卫星的完整检查结果，最终再统一执行硬过滤。
    candidates: List[Dict[str, Any]] = []
    terminal_position = terminal.get_position()

    # 普通终端直接按几何位置判断可见性；TTC 必须复用 ScenarioHelper 的
    # TTC 专用可见星规则，因此预留“卫星 ID -> TTC 候选明细”的查询索引。
    provider_candidates_by_id: Optional[Dict[str, Dict[str, Any]]] = None

    # 步骤 1：TTC 先调用 get_ttc_satellite_access_candidates()，取得已经按
    # TTC 专用仰角门限计算好的可见卫星、仰角和距离。本函数不重复计算这些量。
    if _get_node_type(terminal) == "ttc_station":
        provider_candidates = scenario_helper.get_ttc_satellite_access_candidates(
            ttc_station=terminal,
            min_elevation_deg=min_elevation_deg,
        )
        provider_candidates_by_id = {
            str(candidate["satellite_id"]): candidate
            for candidate in provider_candidates
            if isinstance(candidate, dict) and candidate.get("satellite_id") is not None
        }
    # 步骤 2：逐颗扫描调用方传入的 LEO/GEO。整个循环只查询和试算，
    # 不会正式写入 serving_satellite_id，也不会占用或释放波束。
    for sat in satellites:
        sat_id = sat.satellite_id

        # 2.1 明确停用的卫星不能成为接入候选。
        if hasattr(sat, "is_active") and getattr(sat, "is_active") is False:
            continue

        # 2.2 某些调用场景只允许 LEO；此时按卫星 ID 前缀排除 GEO。
        if exclude_geo and sat_id.startswith("GEO_"):
            continue

        # 调用 Simulation_Analysis.utils.tool.calc_elevation_angle_deg()
        # 计算“终端/TTC 看卫星”的仰角，用于接入门限过滤。
        # TTC 从步骤 1 的统一结果取值；普通终端现场计算并执行最低仰角硬门限。
        provider_candidate = (
            None
            if provider_candidates_by_id is None
            else provider_candidates_by_id.get(str(sat_id))
        )
        if provider_candidates_by_id is not None:
            if provider_candidate is None:
                continue
            elevation_deg = float(provider_candidate["elevation_deg"])
        else:
            elevation_deg = calc_elevation_angle_deg(terminal_position, sat.get_position())
            if elevation_deg < min_elevation_deg:
                continue

        # 步骤 3：取得终端到卫星的三维直线距离。TTC 复用 helper 的结果；
        # 普通终端调用 calc_distance_m()。稍后 _delay_ms() 将距离换成单程时延。
        # 调用 Simulation_Analysis.utils.tool.calc_distance_m() 计算斜距，
        # 后面再用本文件的 _delay_ms() 把距离换算成光速传播时延。
        distance_m = (
            float(provider_candidate["distance_m"])
            if provider_candidate is not None
            else calc_distance_m(terminal_position, sat.get_position())
        )

        # 步骤 4：调用链路质量提供器查询正确方向的业务波束，并按配置试算 C/N0。
        # service_uplink 查询卫星 Rx service beam，计算“终端 -> 卫星”；
        # service_downlink 查询卫星 Tx service beam，计算“卫星 -> 终端”。
        # 即使关闭 C/N0，provider 仍会执行波束资源检查；该调用不正式占用波束。
        # 波束资源始终是硬条件，因此 provider 必须存在；即使关闭 C/N0 计算，
        # provider 仍会按方向查询上行 Rx 或下行 Tx 业务波束。
        quality = link_quality_provider.get_terminal_satellite_quality(
            terminal=terminal,
            satellite=sat,
            link_type=link_type,
        )

        # 步骤 5：检查是否取得了正确方向的具体业务波束 ID。
        # 上行必须存在 rx_beam_id，下行必须存在 tx_beam_id；仅返回 quality
        # 而没有对应 beam_id 仍然视为资源不可行。
        is_uplink = str(link_type).endswith("uplink")
        required_beam_id = None
        if quality is not None:
            required_beam_id = quality.get("rx_beam_id" if is_uplink else "tx_beam_id")
        resource_feasible = bool(
            quality is not None
            and quality.get("resource_feasible", True)
            and required_beam_id is not None
        )
        resource_failure_reason = "" if quality is None else str(
            quality.get("resource_failure_reason") or ""
        )
        if not resource_feasible and not resource_failure_reason:
            resource_failure_reason = (
                "no_uplink_rx_service_beam"
                if is_uplink
                else "no_downlink_tx_service_beam"
            )

        # 步骤 6：启用 C/N0 时执行质量硬过滤。_finite_float_or_none()
        # 排除 None、NaN、无穷大和不可转换值；snr_threshold_db 是历史名称，
        # 当前实际表示 C/N0 门限，单位 dB-Hz。
        snr_db = None if quality is None else quality.get("snr_db")
        if resource_feasible and require_snr:
            finite_snr_db = _finite_float_or_none(snr_db)
            if finite_snr_db is None:
                resource_feasible = False
                resource_failure_reason = "snr_unavailable"
            elif snr_threshold_db is not None and finite_snr_db < float(snr_threshold_db):
                resource_feasible = False
                resource_failure_reason = "snr_below_threshold"

        # 步骤 7：保存本颗卫星的完整扫描结果。候选中的具体 beam_id 会一直
        # 传到最终提交阶段，确保正式提交的正是候选 C/N0 试算过的同一条波束。
        candidates.append(
            {
                "satellite_id": sat_id,
                "satellite": sat,
                "elevation_deg": float(elevation_deg),
                "distance_m": float(distance_m),
                "delay_ms": _delay_ms(distance_m),
                # system_type 是 routing_v1 的 System1～System4 拓扑标签；
                # system_id 是主仿真实体使用的 XW/WB1/WB2/REL 配置标识。
                # 两者分开保存，避免把不存在的 satellite.system_type 写成 UNKNOWN。
                "system_type": _routing_system_type_for_satellite(sat),
                "system_id": _get_satellite_system_id(sat),
                "snr_db": snr_db,
                "tx_beam_id": None if quality is None else quality.get("tx_beam_id"),
                "rx_beam_id": None if quality is None else quality.get("rx_beam_id"),
                "snr_detail": quality,
                "resource_feasible": resource_feasible,
                "resource_failure_reason": resource_failure_reason,
            }
        )
    # 步骤 8：统一移除没有方向性业务波束、C/N0 不可用或低于门限的项。
    # 资源/C/N0 硬约束必须先于 Top-N 截断，避免高仰角但无波束的卫星
    # 挤掉仰角略低、实际可用的候选卫星。
    candidates = [candidate for candidate in candidates if candidate["resource_feasible"]]

    _sort_access_candidates(candidates, delay_weight, snr_weight, elevation_weight)

    # max_candidates > 0 时只保留综合代价最低的前 N 颗。
    if max_candidates > 0:
        candidates = candidates[:max_candidates]
    return candidates


def _evaluate_routing_access_handover(
    terminal: Any,
    current_satellite: Any,
    scenario_helper: ScenarioHelper,
    min_elevation_deg: float,
) -> Dict[str, Any]:
    """按本端的卫星接入仰角判断是否开放重选。"""
    policy = str(getattr(analysis_config, "handover_policy", "max_elevation"))
    remaining_service_time_s = None
    if policy == "remaining_service_time":
        policy_params = scenario_helper._get_current_handover_policy_params()
        service_time_params = scenario_helper._get_remaining_service_time_params_for_satellite(
            current_satellite
        )
        remaining_service_time_s = calculate_remaining_service_time_s(
            access_object=terminal,
            satellite=current_satellite,
            min_elevation_deg=min_elevation_deg,
            time_step_s=float(scenario_helper.time_step_s),
            static_remaining_service_time_s=service_time_params.get("static_remaining_service_time_s"),
        )
        threshold_s = float(policy_params.get("remaining_service_time_threshold_s", 0.0))
        triggered = remaining_service_time_s is not None and remaining_service_time_s <= threshold_s
    else:
        elevation_deg = calc_elevation_angle_deg(terminal.get_position(), current_satellite.get_position())
        triggered = elevation_deg <= min_elevation_deg

    return {
        "policy": policy,
        "handover_triggered": triggered,
        "trigger_reason": f"{policy}_threshold_{'reached' if triggered else 'not_reached'}",
        "current_satellite_id": current_satellite.satellite_id,
        "current_remaining_service_time_s": remaining_service_time_s,
    }


def build_policy_constrained_access_candidates(
    terminal: Any,
    satellites: List[Any],
    scenario_helper: ScenarioHelper,
    min_elevation_deg: float,
    max_candidates: int,
    link_quality_provider: RoutingSnrLinkQualityProvider,
    exclude_geo: bool = False,
    link_type: str = "service_downlink",
    snr_threshold_db: Optional[float] = None,
    require_snr: bool = True,
    *,
    delay_weight: float = ROUTING_CONFIG["w_delay"],
    snr_weight: float = ROUTING_CONFIG["w_snr"],
    elevation_weight: float = ROUTING_CONFIG["w_elevation"],
) -> List[Dict[str, Any]]:
    """
    根据接入保持/切换策略，生成一侧终端可参与端到端选路的卫星候选。

    调用关系：
        search_route_candidates()
        -> 本函数确定保持当前星，还是开放替代星；
        -> _evaluate_routing_access_handover()
           判断最大仰角或剩余服务时长策略是否触发；
        -> build_access_candidates()
           检查卫星状态、最低仰角、方向性业务波束和候选 C/N0，并按综合代价截断；
        -> 返回候选给 search_route_candidates() 继续计算完整路径和 cost。

    本函数只生成候选，不正式切换服务星，也不占用或释放波束。
    """
    # 第 1 步：建立卫星 ID 索引，用于查找终端当前连接的真实卫星对象。
    satellite_by_id = {
        str(getattr(satellite, "satellite_id", "")): satellite
        for satellite in satellites
        if getattr(satellite, "satellite_id", None) is not None
    }

    # 第 2 步：读取终端当前服务星 ID。
    # 优先调用 get_serving_satellite_id()，没有该方法时读取对象属性。
    get_serving_id = getattr(terminal, "get_serving_satellite_id", None)
    current_satellite_id = (
        get_serving_id()
        if callable(get_serving_id)
        else getattr(terminal, "serving_satellite_id", None)
    )

    # 根据 ID 查找当前服务星；初始接入或卫星实体不存在时得到 None。
    current_satellite = (
        satellite_by_id.get(str(current_satellite_id))
        if current_satellite_id is not None
        else None
    )

    def scan(scan_satellites: List[Any]) -> List[Dict[str, Any]]:
        """对指定卫星执行物理准入和单段接入评分。"""
        return build_access_candidates(
            terminal=terminal,
            satellites=scan_satellites,
            scenario_helper=scenario_helper,
            min_elevation_deg=min_elevation_deg,
            max_candidates=max_candidates,
            link_quality_provider=link_quality_provider,
            exclude_geo=exclude_geo,
            link_type=link_type,
            snr_threshold_db=snr_threshold_db,
            require_snr=require_snr,
            delay_weight=delay_weight,
            snr_weight=snr_weight,
            elevation_weight=elevation_weight,
        )

    # 第 3 步：没有当前服务星时调用 scan() 扫描全部卫星。
    # ID 非空但找不到卫星实体时，也按重新接入处理。
    if current_satellite is None:
        decision = {
            # 记录当前配置策略用于诊断；初始接入本身不需要触发换星。
            "policy": str(getattr(analysis_config, "handover_policy", "max_elevation")),
            "handover_triggered": False,
            "trigger_reason": (
                "initial_access"
                if current_satellite_id in (None, "")
                else "current_satellite_entity_missing"
            ),
            "current_satellite_id": current_satellite_id,
        }
        # list(...) 生成局部列表，避免后续排序或处理影响调用方传入的容器。
        candidates = scan(list(satellites))
    else:
        # 第 4 步：用本端接入门限判断是否开放换星。
        decision = _evaluate_routing_access_handover(
            terminal=terminal,
            current_satellite=current_satellite,
            scenario_helper=scenario_helper,
            min_elevation_deg=min_elevation_deg,
        )

        # 第 5 步：无论策略是否触发，都单独检查当前星是否仍满足仰角、波束和 C/N0 条件。
        current_candidates = scan([current_satellite])
        current_is_physically_usable = bool(current_candidates)
        decision["current_satellite_physically_usable"] = current_is_physically_usable

        # 第 6 步：未触发切换且当前星可用，只保留当前星，避免频繁换星。
        if not decision.get("handover_triggered", False) and current_is_physically_usable:
            candidates = current_candidates
            decision["candidate_scope"] = "hold_current_satellite"
        else:
            # 第 7 步：触发切换表示“允许离开当前星”，并不表示必须排除当前星。
            # 因此把当前星和其他星一起重新扫描，最终由完整端到端 cost 决定选哪颗。
            # 若最终仍选当前星，正式提交阶段会走 keep_current，原有方向性业务束
            # 不会被释放后重复分配；若当前星已经不可用，scan() 会自然过滤它。
            candidates = scan(list(satellites))

            # 第 8 步：记录本次重新比较的候选范围，方便 CSV/日志解释选星结果。
            if candidates:
                decision["candidate_scope"] = (
                    "forced_reselection_usable_satellites"
                    if not current_is_physically_usable
                    else "handover_candidates_including_current"
                )
                if not current_is_physically_usable:
                    decision["trigger_reason"] = "current_satellite_physically_unusable"
            else:
                # 第 9 步：所有卫星都未通过可见性与方向性资源硬过滤。
                decision["candidate_scope"] = "no_usable_satellite"
                decision["trigger_reason"] = "all_satellites_unusable"

    # 给每个候选附加切换决策，供日志和结果分析使用。
    for candidate in candidates:
        candidate["handover_decision"] = dict(decision)

    # 返回 search_route_candidates()，继续组合两侧候选并搜索端到端路径。
    return candidates


def _geo_line_is_clear(position_a, position_b):
    """在WGS84椭球缩放坐标中检查两星线段；相切、穿地、重合均不建链。

    与普通对地业务波束无关；这里只验证几何视线，不模拟星间射频或资源。
    """
    axes = (WGS84_A_M, WGS84_A_M, WGS84_B_M)
    a = tuple(x / axis for x, axis in zip(llh_to_ecef(position_a), axes))
    b = tuple(x / axis for x, axis in zip(llh_to_ecef(position_b), axes))
    if not all(math.isfinite(x) for x in a + b):
        return False
    delta = tuple(y - x for x, y in zip(a, b))
    length_squared = sum(x * x for x in delta)
    if length_squared <= 1e-24:
        return False
    fraction = max(0.0, min(1.0, -sum(x * d for x, d in zip(a, delta)) / length_squared))
    closest = tuple(x + fraction * d for x, d in zip(a, delta))
    return sum(x * x for x in closest) > 1.0 + 1e-12


def build_mixed_topology(
    leo_satellites: List[Any],
    geo_satellites: List[Any],
    ground_stations: List[Any],
    min_elevation_deg: float,
    max_leo_isl_distance_m: float = 6000000.0,
    max_geo_isl_distance_m: Optional[float] = None,
) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """
    构建卫星和地面站组成的混合拓扑图。

    search_route_candidates() 在完成源端/目标端接入候选生成后，会调用本函数
    得到中间转发网络 graph。终端和 TTC 不直接放入这个 graph；它们先通过
    build_access_candidates() 接入某颗卫星，然后从接入卫星进入拓扑搜索。

    图结构：
        graph[node_a][node_b] = {
            "distance_m": 距离,
            "delay_ms": 传播时延,
            "link_type": 链路类型,
            "elevation_deg": 星地链路仰角或 None,
        }

    构建的链路类型：
        LEO_LEO:
            同星座 LEO 固定邻接星间链路，且距离不能超过 max_leo_isl_distance_m。
        GEO_GEO:
            System1或System2各自内部，视线不被WGS84地球遮挡，且满足独立距离门限。
        SAT_GROUND:
            卫星到同系统地面站链路，需满足 min_elevation_deg。
        GROUND_GROUND:
            地面站之间的地面骨干链路。

    返回值：
        dict
            Dijkstra 使用的无向图。每条边都会写入两个方向。
    """
    graph: Dict[str, Dict[str, Dict[str, Any]]] = {}
    all_satellites = list(leo_satellites) + list(geo_satellites)
    if max_geo_isl_distance_m is not None:
        max_geo_isl_distance_m = finite_number(max_geo_isl_distance_m, "GEO星间距离门限")
        if max_geo_isl_distance_m <= 0:
            raise ValueError("GEO星间距离门限必须为正数或None")

    active_geo = [sat for sat in geo_satellites
                  if getattr(sat, "is_active", True) is not False
                  and sat.satellite_id.startswith("GEO_")
                  and infer_system_type_by_prefix(sat.satellite_id) in ("System1", "System2")]
    for index, sat_a in enumerate(active_geo):
        for sat_b in active_geo[index + 1:]:
            if infer_system_type(sat_a.satellite_id) != infer_system_type(sat_b.satellite_id):
                continue
            position_a, position_b = sat_a.get_position(), sat_b.get_position()
            distance_m = calc_distance_m(position_a, position_b)
            if max_geo_isl_distance_m is not None and distance_m > max_geo_isl_distance_m:
                continue
            if _geo_line_is_clear(position_a, position_b):
                _add_undirected_edge(graph, sat_a.satellite_id, sat_b.satellite_id,
                                     distance_m, "GEO_GEO")

    for sat_a, sat_b in build_fixed_leo_isl_edges(leo_satellites):
        # LEO-LEO 星间边只需要距离约束，不计算仰角。
        distance_m = calc_distance_m(sat_a.get_position(), sat_b.get_position())
        if distance_m <= max_leo_isl_distance_m:
            _add_undirected_edge(
                graph,
                sat_a.satellite_id,
                sat_b.satellite_id,
                distance_m,
                "LEO_LEO",
            )

    for gs in ground_stations:
        if hasattr(gs, "is_active") and getattr(gs, "is_active") is False:
            continue
        gs_id = _get_node_id(gs)
        gs_system = infer_system_type_by_prefix(gs_id)
        gs_position = gs.get_position()
        for sat in all_satellites:
            if hasattr(sat, "is_active") and getattr(sat, "is_active") is False:
                continue
            sat_system = infer_system_type_by_prefix(sat.satellite_id)
            if gs_system != sat_system:
                continue
            # 调用 Simulation_Analysis.utils.tool.calc_elevation_angle_deg()
            # 计算“地面站看卫星”的仰角，低于门限就不建立星地边。
            elevation_deg = calc_elevation_angle_deg(gs_position, sat.get_position())
            if elevation_deg < min_elevation_deg:
                continue
            # 星地边保留距离和传播时延，供 Dijkstra 路径指标和最终时延统计使用。
            distance_m = calc_distance_m(gs_position, sat.get_position())
            _add_undirected_edge(
                graph,
                gs_id,
                sat.satellite_id,
                distance_m,
                "SAT_GROUND",
                elevation_deg=elevation_deg,
            )

    active_ground_stations = [
        gs for gs in ground_stations
        if not (hasattr(gs, "is_active") and getattr(gs, "is_active") is False)
    ]
    for idx, gs_a in enumerate(active_ground_stations):
        node_a = _get_node_id(gs_a)
        pos_a = gs_a.get_position()
        for gs_b in active_ground_stations[idx + 1:]:
            node_b = _get_node_id(gs_b)
            # 地面站骨干边按地面站间直线距离估算传播时延，不做仰角过滤。
            distance_m = calc_distance_m(pos_a, gs_b.get_position())
            _add_undirected_edge(
                graph,
                node_a,
                node_b,
                distance_m,
                "GROUND_GROUND",
            )

    validate_topology_system_rules(graph)
    return graph


def validate_topology_system_rules(graph: Dict[str, Dict[str, Dict[str, Any]]]) -> int:
    """校验混合拓扑系统约束，并打印已构建边数量摘要。

    ``build_mixed_topology()`` 在返回图之前调用本函数。它遍历无向图但用
    ``seen_pairs`` 保证每条物理边只校验一次，检查：

    1. 卫星—卫星边不能跨 System1～System4；
    2. Tilted 与 Polar LEO 之间不能直接建边；
    3. 卫星—地面站边必须属于同一系统。

    返回违规物理边数量。函数只诊断和打印警告，不删除边、不抛错，也不修改图。
    """
    illegal_count = 0
    seen_pairs = set()
    counts = {"LEO_LEO": 0, "GEO_GEO": 0, "SAT_GROUND": 0, "GROUND_GROUND": 0}
    for node_a, neighbors in graph.items():
        for node_b, edge in neighbors.items():
            link_type = edge.get("link_type", "")
            if link_type in counts:
                counts[link_type] += 1
            key = tuple(sorted((node_a, node_b)))
            if key in seen_pairs:
                continue
            seen_pairs.add(key)

            a_sat = _is_satellite_id(node_a)
            b_sat = _is_satellite_id(node_b)
            if a_sat and b_sat:
                sys_a = infer_system_type_by_prefix(node_a)
                sys_b = infer_system_type_by_prefix(node_b)
                if sys_a != sys_b:
                    illegal_count += 1
                    print(f"[topology warning] illegal cross-system satellite edge: {node_a} -> {node_b}")
                if link_type == "GEO_GEO" and not (
                    node_a.startswith("GEO_") and node_b.startswith("GEO_")
                    and sys_a == sys_b and sys_a in ("System1", "System2")
                ):
                    illegal_count += 1
                    print(f"[topology warning] illegal GEO edge: {node_a} -> {node_b}")
                if (
                    (node_a.startswith("LEO_Tilted_") and node_b.startswith("LEO_Polar_"))
                    or (node_a.startswith("LEO_Polar_") and node_b.startswith("LEO_Tilted_"))
                ):
                    illegal_count += 1
                    print(f"[topology warning] illegal Tilted-Polar edge: {node_a} -> {node_b}")

            sat_node = node_a if a_sat else node_b if b_sat else None
            gs_node = (
                node_a if _is_ground_station_id(node_a)
                else node_b if _is_ground_station_id(node_b)
                else None
            )
            if sat_node and gs_node:
                sat_system = infer_system_type_by_prefix(sat_node)
                gs_system = infer_system_type_by_prefix(gs_node)
                if sat_system != gs_system:
                    illegal_count += 1
                    print(
                        "[topology warning] illegal cross-system satellite-ground edge: "
                        f"{sat_node} ({sat_system}) -> {gs_node} ({gs_system})"
                    )

    print(
        "[topology summary] "
        f"LEO_LEO={counts['LEO_LEO'] // 2}, "
        f"GEO_GEO={counts['GEO_GEO'] // 2}, "
        f"SAT_GROUND={counts['SAT_GROUND'] // 2}, "
        f"GROUND_GROUND={counts['GROUND_GROUND'] // 2}, "
        f"illegal={illegal_count}"
    )
    return illegal_count


def _constrained_shortest_path(
    graph: Dict[str, Dict[str, Dict[str, Any]]],
    start: str,
    goal: str,
    max_isl_hops: Optional[int] = None,
    initial_isl_hops: int = 0,
    excluded_nodes: Optional[Set[str]] = None,
    excluded_edges: Optional[Set[Tuple[str, str]]] = None,
    ground_first: bool = False,
) -> Tuple[List[str], float]:
    """按时延或(中间地面站数量,时延)搜索，严格满足全部星间链的跳数上限。

    这是 dijkstra() 和 k_shortest_paths() 共用的内部搜索器。与旧实现的关键
    区别是：访问状态为 ``(node_id, used_isl_hops)``，同一节点以不同 ISL
    跳数到达时不会互相覆盖。所有边时延必须为非负数。

    参数：
        graph:
            当前时间步的混合拓扑邻接表。
        start / goal:
            spur path 的起点和终点节点 ID。
        max_isl_hops:
            整条路径允许的LEO_LEO与GEO_GEO总边数；``None`` 或负数表示不限制。
        initial_isl_hops:
            进入 start 前的 root path 已经使用的 ISL 跳数。
        excluded_nodes / excluded_edges:
            Yen 偏离搜索临时禁用的节点和有向边集合。

    ``initial_isl_hops`` 用于 K 短路的 spur path：root path 已经消耗的 ISL
    跳数会带入后续搜索。``excluded_nodes`` 和 ``excluded_edges`` 只在 Yen
    算法生成替代路径时使用，不修改原图。

    返回 ``(path, delay_ms)``；无可行路径时返回 ``([], inf)``。本函数只读图。
    """
    blocked_nodes = excluded_nodes or set()
    blocked_edges = excluded_edges or set()

    if start in blocked_nodes or goal in blocked_nodes:
        return [], float("inf")
    if start == goal:
        return [start], 0.0
    if start not in graph:
        return [], float("inf")

    hop_limit_enabled = max_isl_hops is not None and max_isl_hops >= 0
    if hop_limit_enabled and initial_isl_hops > int(max_isl_hops):
        return [], float("inf")

    # 队列保留完整 path 是为了排除环。所有时延为非负数时，最短可行路径必然
    # 可以取简单路径，因此禁止重复节点不会漏掉更优解。
    # 普通Dijkstra与Yen仍按时延排序；额外候选仅把中间地面站数量放在首位。
    queue = [
        ((0, 0.0), start, int(initial_isl_hops), [start])
    ]
    initial_state_hops = int(initial_isl_hops) if hop_limit_enabled else 0
    best_cost = {(start, initial_state_hops): (0, 0.0)}

    while queue:
        cost, node, used_isl_hops, path = heapq.heappop(queue)
        state_hops = used_isl_hops if hop_limit_enabled else 0
        if cost > best_cost.get((node, state_hops), (float("inf"), float("inf"))):
            continue
        if node == goal:
            return path, cost[1]

        for next_node, edge in graph.get(node, {}).items():
            if next_node in blocked_nodes or (node, next_node) in blocked_edges:
                continue
            if next_node in path:
                continue

            next_isl_hops = used_isl_hops
            if edge.get("link_type") in ISL_LINK_TYPES:
                next_isl_hops += 1
            if hop_limit_enabled and next_isl_hops > int(max_isl_hops):
                continue

            relay = int(ground_first and next_node != goal and _is_ground_station_id(next_node))
            next_cost = (cost[0] + relay, cost[1] + float(edge["delay_ms"]))
            next_state_hops = next_isl_hops if hop_limit_enabled else 0
            next_state = (next_node, next_state_hops)
            if next_cost >= best_cost.get(next_state, (float("inf"), float("inf"))):
                continue

            best_cost[next_state] = next_cost
            heapq.heappush(
                queue,
                (next_cost, next_node, next_isl_hops, path + [next_node]),
            )

    return [], float("inf")


def dijkstra(
    graph: Dict[str, Dict[str, Dict[str, Any]]],
    start: str,
    goal: str,
    max_isl_hops: Optional[int] = None,
) -> Tuple[List[str], float]:
    """
    在混合拓扑图中搜索 start 到 goal 的最低时延路径。

    search_route_candidates() 会针对每一组“源接入候选 x 目标接入候选”
    调用本函数一次。这里的 start/goal 通常是卫星或地面站：
        - 源端是终端/TTC 时，start 是源端接入卫星；
        - 源端是卫星/地面站时，start 是源节点本身；
        - 目标端是终端/TTC 时，goal 是目标端接入卫星；
        - 目标端是地面站时，goal 是目标地面站。

    代价：
        使用 graph 边上的 delay_ms 作为搜索代价。

    约束：
        max_isl_hops 用于限制路径中的LEO_LEO与GEO_GEO总星间跳数；为 None 或负数时不限制。

    正确性说明：
        当前实现以 ``(node_id, used_isl_hops)`` 为访问状态。同一个节点的
        “低时延但跳数多”状态不会覆盖“时延稍高但剩余跳数更多”的状态，因此
        在非负边权和给定 ISL 跳数上限下能返回严格最低时延可行路径。

    返回值：
        (path, cost)
            path 是节点 ID 列表；找不到路径时返回 ([], inf)。
    """
    return _constrained_shortest_path(
        graph=graph,
        start=start,
        goal=goal,
        max_isl_hops=max_isl_hops,
    )


def k_shortest_paths(
    graph: Dict[str, Dict[str, Dict[str, Any]]],
    start: str,
    goal: str,
    path_count: int,
    max_isl_hops: Optional[int] = None,
) -> List[Tuple[List[str], float]]:
    """按传播时延升序返回至多 K 条严格满足 ISL 跳数约束的简单路径。

    调用位置：
        search_route_candidates() 对每组“源接入星 × 目标接入星”调用一次。
        返回的每条内部路径都会独立生成端到端候选，随后继续使用现有动态 cost
        公式统一比较时延、C/N0、仰角、系统切换和地面中转。

    算法：
        使用 Yen K-shortest simple paths。首条路径由严格受限 Dijkstra 得到；
        后续逐个偏离已接收路径的 root，临时排除相同下一条边及 root 中已走节点，
        再用同一个严格受限搜索器求 spur path。

    参数：
        graph:
            当前时间步的混合拓扑邻接表。
        start / goal:
            当前一组接入星对应的内部路径起点和终点节点 ID。
        path_count:
            每组接入星最多保留的内部路径数；小于等于 0 时返回空列表。
        max_isl_hops:
            整条内部路径允许的LEO_LEO与GEO_GEO总边数；``None`` 或负数表示不限制。

    返回值与状态影响：
        返回 ``[(path, delay_ms), ...]``，按时延非降序排列且路径不重复。
        本函数只读 graph，不修改场景、波束或候选状态。
    """
    requested_count = int(path_count)
    if requested_count <= 0:
        return []

    first_path, first_cost = dijkstra(
        graph=graph,
        start=start,
        goal=goal,
        max_isl_hops=max_isl_hops,
    )
    if not first_path:
        return []

    accepted: List[Tuple[List[str], float]] = [(first_path, first_cost)]
    accepted_keys = {tuple(first_path)}
    candidate_heap: List[Tuple[float, Tuple[str, ...], List[str]]] = []
    queued_keys: Set[Tuple[str, ...]] = set()

    while len(accepted) < requested_count:
        previous_path = accepted[-1][0]
        for spur_index in range(len(previous_path) - 1):
            root_path = previous_path[: spur_index + 1]
            spur_node = root_path[-1]

            excluded_edges: Set[Tuple[str, str]] = set()
            for accepted_path, _ in accepted:
                if (
                    len(accepted_path) > spur_index + 1
                    and accepted_path[: spur_index + 1] == root_path
                ):
                    excluded_edges.add(
                        (accepted_path[spur_index], accepted_path[spur_index + 1])
                    )

            root_isl_hops = 0
            root_cost = 0.0
            for node_a, node_b in zip(root_path[:-1], root_path[1:]):
                edge = graph[node_a][node_b]
                root_cost += float(edge["delay_ms"])
                if edge.get("link_type") in ISL_LINK_TYPES:
                    root_isl_hops += 1

            spur_path, spur_cost = _constrained_shortest_path(
                graph=graph,
                start=spur_node,
                goal=goal,
                max_isl_hops=max_isl_hops,
                initial_isl_hops=root_isl_hops,
                excluded_nodes=set(root_path[:-1]),
                excluded_edges=excluded_edges,
            )
            if not spur_path:
                continue

            total_path = root_path[:-1] + spur_path
            path_key = tuple(total_path)
            if path_key in accepted_keys or path_key in queued_keys:
                continue
            total_cost = root_cost + spur_cost
            heapq.heappush(candidate_heap, (total_cost, path_key, total_path))
            queued_keys.add(path_key)

        if not candidate_heap:
            break

        next_cost, next_key, next_path = heapq.heappop(candidate_heap)
        queued_keys.discard(next_key)
        accepted.append((next_path, next_cost))
        accepted_keys.add(next_key)

    return accepted


def same_leo_constellation(start, goal):
    """轨道面不同仍可同属一个LEO星座；不混淆System4下的倾斜轨与极轨。"""
    return any(start.startswith(prefix) and goal.startswith(prefix)
               for prefix in ("LEO_Tilted_", "LEO_Polar_"))


def build_internal_path_candidates(graph, start, goal, path_count, max_isl_hops=None,
                                   include_min_ground_path=True,
                                   leo_internal_ground_fallback=False):
    """原K条最低时延路径加至多一条最少地面中转路径，去重后统一参与综合评分。

    补充路径的中转数相同则优先时延更小；不强制最终结果必须选择它。
    默认同一LEO星座的接入组合只在该星座的LEO_LEO子图搜索，禁止地面绕行。
    其它组合或显式开启同星座地面回退时，仍在混合图搜索。
    源、目标本身是地面站时不计为中间中转；不修改原图。
    """
    if same_leo_constellation(start, goal) and not leo_internal_ground_fallback:
        prefix = "LEO_Tilted_" if start.startswith("LEO_Tilted_") else "LEO_Polar_"
        graph = {a: {b: edge for b, edge in neighbors.items()
                     if b.startswith(prefix) and edge.get("link_type") == "LEO_LEO"}
                 for a, neighbors in graph.items() if a.startswith(prefix)}
    paths = k_shortest_paths(graph, start, goal, path_count, max_isl_hops)
    if include_min_ground_path and paths:
        path, delay = _constrained_shortest_path(graph, start, goal, max_isl_hops,
                                                  ground_first=True)
        if path and all(path != old_path for old_path, _ in paths):
            paths.append((path, delay))
    return paths


def evaluate_route(
    graph: Dict[str, Dict[str, Dict[str, Any]]],
    path: List[str],
    source_access: Optional[Dict[str, Any]],
    target_access: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """汇总一条内部拓扑路径及两端接入段的基础指标。

    ``_make_result()`` 调用本函数，将图内各边 ``delay_ms`` 相加，再叠加可选的
    源端上行和目标端下行接入时延，同时取两侧接入仰角的最小值。空路径返回
    失败和无穷时延；函数不计算 C/N0 或综合 cost，也不修改输入。
    """
    if not path:
        return {"is_success": False, "inter_delay_ms": float("inf"), "total_delay_ms": float("inf")}
    inter_delay_ms = sum(graph[a][b]["delay_ms"] for a, b in zip(path[:-1], path[1:]))
    source_delay = 0.0 if source_access is None else float(source_access.get("delay_ms") or 0.0)
    target_delay = 0.0 if target_access is None else float(target_access.get("delay_ms") or 0.0)
    elevations = [
        access.get("elevation_deg")
        for access in (source_access, target_access)
        if access is not None and access.get("elevation_deg") is not None
    ]
    return {
        "is_success": True,
        "inter_delay_ms": inter_delay_ms,
        "total_delay_ms": inter_delay_ms + source_delay + target_delay,
        "min_access_elevation_deg": min(elevations) if elevations else None,
    }


def _effective_snr(
    source_snr_db: Optional[float],
    target_snr_db: Optional[float],
    require_source_snr: bool = False,
    require_target_snr: bool = False,
) -> Optional[float]:
    """按路径实际需要的接入侧，计算端到端瓶颈链路质量。

    历史参数名保留 ``snr``，当前数值实际是 C/N0（dB-Hz）。source_snr_db 是
    发送端上行接入值，target_snr_db 是接收端下行接入值。
    require_source_snr/require_target_snr 表示对应路径是否确实存在该侧终端接入段：

    - 终端到终端：两侧都必需，任意一侧为 None 都返回 None；
    - 卫星到终端：只要求目标侧，下行值即为有效链路质量；
    - 终端到卫星：只要求源侧，上行值即为有效链路质量；
    - 没有需要计入的接入链路质量：返回 None。

    两侧都存在时取较小值，因为端到端性能由较差的接入链路决定。本函数只做
    数值汇总，不修改候选或场景状态。
    """
    # “必需但缺失”代表路径不完整，不能像旧逻辑一样忽略 None 使用另一侧数值。
    if require_source_snr and source_snr_db is None:
        return None
    if require_target_snr and target_snr_db is None:
        return None
    values = [float(v) for v in (source_snr_db, target_snr_db) if v is not None]
    return min(values) if values else None


def _path_system_sequence(path: List[str]) -> List[str]:
    """提取路径中按节点顺序出现的 System1～System4 标签。

    终端、TTC 和无法识别的节点不会进入序列；地面站会按其系统前缀进入。
    ``_make_result()`` 用返回值统计相邻转发节点之间的系统切换次数。
    """
    sequence: List[str] = []
    for node_id in path:
        system_type = infer_system_type_by_prefix(node_id)
        if system_type in ("System1", "System2", "System3", "System4"):
            sequence.append(system_type)
    return sequence


def _unique_in_order(values: List[str]) -> List[str]:
    """在保持首次出现顺序的前提下去重。

    结果展示使用它生成“路径涉及哪些系统”的简洁列表；切换次数不能使用
    该去重结果计算，因为重复返回某系统本身也可能形成真实切换。
    """
    result: List[str] = []
    seen = set()
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _system_switch_count(system_sequence: List[str]) -> int:
    """统计系统序列中相邻标签发生变化的次数。

    例如 ``[System4, System4, System1]`` 计为一次。该数量进入综合 cost 的
    ``system_switch_weight`` 惩罚项，不是终端实体上的 handover_flag。
    """
    return sum(
        1
        for left, right in zip(system_sequence[:-1], system_sequence[1:])
        if left != right
    )


def _ground_station_hop_count(path: List[str]) -> int:
    """统计路径中 GROUND_GROUND 类型所对应的地面站—地面站直接跳数。

    该值用于结果诊断，表示走了多少段地面骨干；它不同于
    ``_ground_relay_count()`` 的“中间地面站节点数量”。
    """
    return sum(
        1
        for node_a, node_b in zip(path[:-1], path[1:])
        if _is_ground_station_id(node_a) and _is_ground_station_id(node_b)
    )


def _ground_relay_count(path: List[str]) -> int:
    """统计路径首尾之间作为中继出现的地面站节点数量。

    只检查 ``path[1:-1]``，避免把源/目标本身就是地面站的情况误计为中转；
    返回值进入综合 cost 的 ``ground_relay_weight`` 惩罚项。
    """
    if len(path) <= 2:
        return 0
    return sum(1 for node_id in path[1:-1] if _is_ground_station_id(node_id))


def _isl_hop_count(
    graph: Dict[str, Dict[str, Dict[str, Any]]],
    path: List[str],
) -> int:
    """统计候选拓扑路径中LEO_LEO与GEO_GEO星间链路总跳数。

    ``hop_count`` 统计路径中的全部图边，可能同时包含LEO_LEO、GEO_GEO、SAT_GROUND
    和 GROUND_GROUND；它不能直接与 ``max_isl_hops`` 比较。本函数逐边读取
    build_mixed_topology() 写入的 ``link_type``，累计 ``LEO_LEO`` 与 ``GEO_GEO``，从而让
    调试 CSV 可以直接核对 Dijkstra 的最大星间跳数约束是否被正确执行。
    """
    return sum(
        1
        for node_a, node_b in zip(path[:-1], path[1:])
        if graph.get(node_a, {}).get(node_b, {}).get("link_type") in ISL_LINK_TYPES
    )


def _calculate_weighted_route_cost(
    total_delay_ms: float,
    source_snr_db: Optional[float],
    target_snr_db: Optional[float],
    source_elevation_deg: Optional[float] = None,
    target_elevation_deg: Optional[float] = None,
    system_switch_count: int = 0,
    ground_relay_count: int = 0,
    business_info: Optional[dict] = None,
) -> Dict[str, Any]:
    """
    使用固定参考值计算单条候选路径的初始综合代价。

    _make_result() 会调用本函数，为每条可达候选路径生成 cost 和各分项。
    所有候选收集完成后，_apply_dynamic_route_candidate_costs() 会按本时间步候选
    集合重新归一化并覆盖最终 cost。因此这里的固定参考值结果主要用于字段初始化
    和兼容调用。

    代价组成：
        delay_weight * delay_cost
            时延越大，代价越大。
        - snr_weight * snr_reward
            SNR 越高，奖励越大，因此从总代价中减去。
        - elevation_weight * elevation_reward
            接入仰角越高，奖励越大，因此从总代价中减去。
        + system_switch_weight * system_switch_count
            跨系统切换越多，惩罚越大。
        + ground_relay_weight * ground_relay_count
            地面中转越多，惩罚越大。

    链路质量和仰角处理：
        源端和目标端都有接入链路时，使用较差的一侧作为有效值；
        链路质量缺失时使用 missing_snr_score 作为惩罚。历史 ``snr`` 字段实际
        承载 C/N0（dB-Hz）。

    返回值：
        dict
            包含 cost、delay_cost、snr_reward、elevation_reward、各权重和参考值，
            会被写入候选路径调试 CSV。
    """
    info = business_info or {}
    delay_ref = float(info.get("delay_reference_ms", 50.0))
    snr_ref = float(info.get("snr_ref_db", 100.0))
    elevation_ref = float(info.get("elevation_ref_deg", 90.0))
    delay_weight = float(info.get("delay_weight", 0.50))
    snr_weight = float(info.get("snr_weight", 0.20))
    elevation_weight = float(info.get("elevation_weight", 0.20))
    system_switch_weight = float(info.get("system_switch_weight", 0.0))
    ground_relay_weight = float(info.get("ground_relay_weight", 0.0))
    missing_snr_score = float(info.get("missing_snr_score", 1.0))
    delay_cost = float(total_delay_ms) / delay_ref if delay_ref > 0 else float(total_delay_ms)
    effective_snr_db = _effective_snr(
        source_snr_db,
        target_snr_db,
        require_source_snr=bool(info.get("require_source_access_snr", False)),
        require_target_snr=bool(info.get("require_target_access_snr", False)),
    )
    if effective_snr_db is None or snr_ref <= 0:
        snr_reward = 0.0
        snr_term = snr_weight * missing_snr_score
    else:
        snr_reward = _clip(max(effective_snr_db, 0.0) / snr_ref)
        snr_term = -snr_weight * snr_reward
    elevation_values = [v for v in (source_elevation_deg, target_elevation_deg) if v is not None]
    effective_elevation_deg = min(elevation_values) if elevation_values else None
    elevation_reward = (
        0.0
        if effective_elevation_deg is None or elevation_ref <= 0
        else _clip(max(effective_elevation_deg, 0.0) / elevation_ref)
    )
    system_switch_cost = system_switch_weight * float(system_switch_count)
    ground_relay_cost = ground_relay_weight * float(ground_relay_count)
    cost = (
        delay_weight * delay_cost
        + snr_term
        - elevation_weight * elevation_reward
        + system_switch_cost
        + ground_relay_cost
    )
    return {
        "cost": cost,
        "delay_cost": delay_cost,
        "snr_reward": snr_reward,
        "elevation_reward": elevation_reward,
        "effective_elevation_deg": effective_elevation_deg,
        "system_switch_cost": system_switch_cost,
        "ground_relay_cost": ground_relay_cost,
        "effective_snr_db": effective_snr_db,
        "delay_weight": delay_weight,
        "snr_weight": snr_weight,
        "elevation_weight": elevation_weight,
        "system_switch_weight": system_switch_weight,
        "ground_relay_weight": ground_relay_weight,
        "delay_reference_ms": delay_ref,
        "snr_ref_db": snr_ref,
        "elevation_reference_deg": elevation_ref,
        "missing_snr_score": missing_snr_score,
    }


def _apply_dynamic_route_candidate_costs(
    route_candidates: List[Dict[str, Any]],
    business_info: Optional[dict] = None,
) -> None:
    """在当前时间步的可达候选路径集合内统一归一化并覆盖最终代价。

    时延除以候选最大时延；仰角除以候选最大有效仰角；链路质量先以本时间步
    最大 C/N0 为 0 dB 基准，按 ``10 ** ((value - max_value) / 10)`` 转为相对
    线性奖励。随后加入系统切换和地面中转惩罚。该函数原地更新候选字典。
    """
    if not route_candidates:
        return

    info = business_info or {}
    delay_weight = float(info.get("delay_weight", 0.50))
    snr_weight = float(info.get("snr_weight", 0.20))
    elevation_weight = float(info.get("elevation_weight", 0.20))
    system_switch_weight = float(info.get("system_switch_weight", 0.0))
    ground_relay_weight = float(info.get("ground_relay_weight", 0.0))
    missing_snr_score = float(info.get("missing_snr_score", 1.0))

    delay_values = [
        value for value in (
            _finite_float_or_none(candidate.get("total_delay_ms"))
            for candidate in route_candidates
        )
        if value is not None and value > 0.0
    ]
    max_delay_ms = max(delay_values) if delay_values else 1.0

    snr_values = [
        value for value in (
            _finite_float_or_none(candidate.get("effective_snr_db"))
            for candidate in route_candidates
        )
        if value is not None
    ]
    max_snr_db = max(snr_values) if snr_values else None

    elevation_values = [
        value for value in (
            _finite_float_or_none(candidate.get("effective_elevation_deg"))
            for candidate in route_candidates
        )
        if value is not None and value > 0.0
    ]
    max_elevation_deg = max(elevation_values) if elevation_values else 1.0

    for candidate in route_candidates:
        total_delay_ms = _finite_float_or_none(candidate.get("total_delay_ms"))
        delay_cost = (
            total_delay_ms / max_delay_ms
            if total_delay_ms is not None and max_delay_ms > 0.0
            else 0.0
        )

        effective_snr_db = _finite_float_or_none(candidate.get("effective_snr_db"))
        if effective_snr_db is None or max_snr_db is None:
            snr_reward = 0.0
            snr_term = snr_weight * missing_snr_score
        else:
            snr_reward = _clip(10.0 ** ((effective_snr_db - max_snr_db) / 10.0))
            snr_term = -snr_weight * snr_reward

        effective_elevation_deg = _finite_float_or_none(candidate.get("effective_elevation_deg"))
        elevation_reward = (
            _clip(effective_elevation_deg / max_elevation_deg)
            if effective_elevation_deg is not None and max_elevation_deg > 0.0
            else 0.0
        )

        system_switch_count = float(candidate.get("system_switch_count") or 0.0)
        ground_relay_count = float(candidate.get("ground_relay_count") or 0.0)
        system_switch_cost = system_switch_weight * system_switch_count
        ground_relay_cost = ground_relay_weight * ground_relay_count
        cost = (
            delay_weight * delay_cost
            + snr_term
            - elevation_weight * elevation_reward
            + system_switch_cost
            + ground_relay_cost
        )

        candidate.update(
            {
                "cost": cost,
                "delay_cost": delay_cost,
                "snr_reward": snr_reward,
                "elevation_reward": elevation_reward,
                "system_switch_cost": system_switch_cost,
                "ground_relay_cost": ground_relay_cost,
                "delay_weight": delay_weight,
                "snr_weight": snr_weight,
                "elevation_weight": elevation_weight,
                "system_switch_weight": system_switch_weight,
                "ground_relay_weight": ground_relay_weight,
                "delay_reference_ms": max_delay_ms,
                "snr_ref_db": "" if max_snr_db is None else max_snr_db,
                "snr_reference_db": "" if max_snr_db is None else max_snr_db,
                "elevation_reference_deg": max_elevation_deg,
                "missing_snr_score": missing_snr_score,
                "normalization_scope": "per_time_route_candidates",
            }
        )
def _build_endpoint_access_candidate(
    endpoint: Any,
    satellite: Any,
    business_info: Dict[str, Any],
    link_type: str,
) -> Optional[Dict[str, Any]]:
    """把地面站与路径相邻卫星的物理边格式化成统一接入候选。

    普通终端/TTC 的接入候选由 ``build_access_candidates()`` 产生；地面站已在
    图内，没有独立候选，因此结果装配时调用本函数补齐距离、时延、仰角和系统
    字段。地面站边不使用终端业务波束/C/N0，故相关字段为 None，并标记
    ``skip_snr_threshold=True``。``business_info/link_type`` 保留接口语义。
    """
    if endpoint is None or satellite is None:
        return None
    # 调用 utils.tool 中的距离/仰角工具，给地面站作为源端或目标端时补齐接入段指标。
    distance_m = calc_distance_m(endpoint.get_position(), satellite.get_position())
    elevation_deg = calc_elevation_angle_deg(endpoint.get_position(), satellite.get_position())
    candidate = {
        "satellite_id": satellite.satellite_id,
        "satellite": satellite,
        "elevation_deg": float(elevation_deg),
        "distance_m": float(distance_m),
        "delay_ms": _delay_ms(distance_m),
        "system_type": _routing_system_type_for_satellite(satellite),
        "system_id": _get_satellite_system_id(satellite),
        "snr_db": None,
        "tx_beam_id": None,
        "rx_beam_id": None,
        "snr_detail": None,
        "skip_snr_threshold": True,
    }
    return candidate


def _find_first_ground_to_satellite_access(
    path: List[str],
    node_by_id: Dict[str, Any],
    satellite_by_id: Dict[str, Any],
    business_info: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """查找路径中的第一条“地面站 -> 卫星”边并构造源侧接入记录。

    当 UI 源端是地面站时，每条 K 短路可能从不同卫星离开地面，因此必须针对
    具体 path 查找，不能复用其他路径的接入星。找不到相应边时返回 None。
    """
    for node_a, node_b in zip(path[:-1], path[1:]):
        if _is_ground_station_id(node_a) and _is_satellite_id(node_b):
            return _build_endpoint_access_candidate(
                node_by_id.get(node_a),
                satellite_by_id.get(node_b),
                business_info,
                business_info.get("source_access_link_type", "service_uplink"),
            )
    return None


def _find_last_satellite_to_ground_access(
    path: List[str],
    node_by_id: Dict[str, Any],
    satellite_by_id: Dict[str, Any],
    business_info: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """逆序查找最后一条“卫星 -> 地面站”边并构造目标侧接入记录。

    当 UI 目标端是地面站时，不同内部路径可能从不同卫星落地；本函数确保结果
    中的目标接入卫星、距离和仰角与当前具体 path 一致。
    """
    for node_a, node_b in reversed(list(zip(path[:-1], path[1:]))):
        if _is_satellite_id(node_a) and _is_ground_station_id(node_b):
            return _build_endpoint_access_candidate(
                node_by_id.get(node_b),
                satellite_by_id.get(node_a),
                business_info,
                business_info.get("target_access_link_type", "service_downlink"),
            )
    return None


def _access_satellite_id(access: Optional[Dict[str, Any]]) -> Optional[str]:
    """安全读取接入候选的卫星 ID；供结果装配统一处理可选接入段。"""
    return None if access is None else access.get("satellite_id")


def _access_system_type(access: Optional[Dict[str, Any]], fallback: str = "UNKNOWN") -> str:
    """读取 routing_v1 的 System1～System4 接入标签，缺失时返回默认值。"""
    return fallback if access is None else access.get("system_type") or fallback


def _access_system_id(access: Optional[Dict[str, Any]]) -> Optional[str]:
    """读取 XW/WB1/WB2/REL 物理系统 ID；用于正式场景状态和调试输出。"""
    return None if access is None else access.get("system_id")


def _target_goal(target_node: Any, target_access: Optional[Dict[str, Any]], target_is_ground_station: bool) -> str:
    """确定当前接入组合在混合拓扑图中的搜索终点。

    目标为地面站时直接返回其节点 ID；目标为终端/TTC 时，它不在图内，所以
    返回目标侧候选接入卫星 ID。调用前必须保证后一种情况存在 target_access。
    """
    return _get_node_id(target_node) if target_is_ground_station else target_access["satellite_id"]


def _target_access_for_result(
    target_access: Optional[Dict[str, Any]],
    path: List[str],
    target_is_ground_station: bool,
    node_by_id: Dict[str, Any],
    satellite_by_id: Dict[str, Any],
    business_info: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """取得与当前具体内部路径匹配的目标侧接入记录。

    终端/TTC 直接使用预先生成的 ``target_access``；地面站则从当前 path
    最后一条星地边动态构造，避免 K 条路径错误共享同一目标接入卫星。
    """
    if not target_is_ground_station:
        return target_access
    return _find_last_satellite_to_ground_access(path, node_by_id, satellite_by_id, business_info)


def _build_total_path(
    source_node: Any,
    target_node: Any,
    path: List[str],
    source_requires_satellite_access: bool,
    target_requires_satellite_access: bool,
) -> List[str]:
    """按端点是否需要卫星接入，在内部拓扑路径两端补齐真实端点 ID。

    ``source_node``/``target_node`` 是 UI 两端对象，``path`` 只包含混合拓扑
    中的卫星和地面站。``source_requires_satellite_access`` 或
    ``target_requires_satellite_access`` 为 True 时，相应飞行终端、固定终端、
    TTC 或通用 terminal 不在拓扑图中，需要补到 path 首尾；地面站和卫星无需
    重复补入。本函数只创建新的 ``total_path`` 列表，不修改输入或场景状态。
    """
    result = list(path)
    if source_requires_satellite_access:
        result = [_get_node_id(source_node)] + result
    if target_requires_satellite_access:
        result = result + [_get_node_id(target_node)]
    return result


def _make_result(
    source_node: Any,
    target_node: Any,
    source_access: Optional[Dict[str, Any]],
    target_access: Optional[Dict[str, Any]],
    path: List[str],
    graph: Dict[str, Dict[str, Dict[str, Any]]],
    business_info: Dict[str, Any],
) -> Dict[str, Any]:
    """
    将一条可达拓扑路径及两端接入记录转换为完整选路结果。

    本函数负责计算时延分项、SNR/仰角摘要、跳数、系统切换惩罚、地面中转惩罚、
    total_path，以及初始综合代价字段。
    """
    source_node_id = _get_node_id(source_node)
    target_node_id = _get_node_id(target_node)
    source_type = _get_node_type(source_node)
    target_type = _get_node_type(target_node)
    source_requires_satellite_access = _requires_satellite_access_candidate(source_type)
    target_requires_satellite_access = _requires_satellite_access_candidate(target_type)
    # 调用本文件 evaluate_route()，汇总 Dijkstra 路径内部边和两端接入段的传播时延。
    metrics = evaluate_route(
        graph,
        path,
        source_access if source_requires_satellite_access else None,
        target_access if target_requires_satellite_access else None,
    )
    hop_count = max(len(path) - 1, 0)
    source_access_delay_ms = (
        source_access.get("delay_ms")
        if source_requires_satellite_access and source_access is not None
        else 0.0
    )
    target_access_delay_ms = (
        target_access.get("delay_ms")
        if target_requires_satellite_access and target_access is not None
        else 0.0
    )
    access_delay_ms = float(source_access_delay_ms or 0.0) + float(target_access_delay_ms or 0.0)
    propagation_delay_ms = float(metrics["total_delay_ms"])
    processing_delay_ms = float(
        business_info.get(
            "fixed_processing_delay_ms",
            ROUTING_CONFIG["e2e_fixed_processing_delay_ms"],
        )
        or 0.0
    )
    queue_delay_ms = float(
        business_info.get("queue_delay_ms", ROUTING_CONFIG.get("e2e_queue_delay_ms", 0.0))
        or 0.0
    )
    total_delay_ms = propagation_delay_ms + processing_delay_ms + queue_delay_ms
    source_snr = None if source_access is None else source_access.get("snr_db")
    target_snr = None if target_access is None else target_access.get("snr_db")
    source_elevation = None if source_access is None else source_access.get("elevation_deg")
    target_elevation = None if target_access is None else target_access.get("elevation_deg")
    # 下面这些 helper 都在本文件内定义，用于统计路径经过系统、系统切换和地面中转次数。
    system_sequence = _path_system_sequence(path)
    switch_count = _system_switch_count(system_sequence)
    ground_relay_count = _ground_relay_count(path)
    # 调用本文件 _calculate_weighted_route_cost()，
    # 根据总时延、SNR、仰角、系统切换和地面中转生成初始 cost 分项。
    cost_business_info = dict(business_info)
    cost_business_info["require_source_access_snr"] = source_requires_satellite_access
    cost_business_info["require_target_access_snr"] = target_requires_satellite_access
    cost_info = _calculate_weighted_route_cost(
        total_delay_ms=total_delay_ms,
        source_snr_db=source_snr,
        target_snr_db=target_snr,
        source_elevation_deg=source_elevation,
        target_elevation_deg=target_elevation,
        system_switch_count=switch_count,
        ground_relay_count=ground_relay_count,
        business_info=cost_business_info,
    )
    # 调用本文件 _build_total_path()，把源/目标终端补到 Dijkstra 拓扑路径两端。
    total_path = _build_total_path(
        source_node,
        target_node,
        path,
        source_requires_satellite_access,
        target_requires_satellite_access,
    )
    # target_terminal_id/type 是旧 CSV/API 兼容字段，值始终等于新的
    # target_node_id/type；字段名不表示目标端只能是普通终端。
    return {
        "is_success": True,
        "source_node_id": source_node_id,
        "source_node_type": source_type,
        "target_node_id": target_node_id,
        "target_node_type": target_type,
        "target_terminal_id": target_node_id,
        "target_terminal_type": target_type,
        "source_access_satellite_id": _access_satellite_id(source_access) or (source_node_id if source_type == "satellite" else None),
        "target_access_satellite_id": _access_satellite_id(target_access),
        "source_access_system_type": _access_system_type(
            source_access,
            infer_system_type(source_node_id),
        ),
        "target_access_system_type": _access_system_type(
            target_access,
            infer_system_type(target_node_id),
        ),
        # system_type 用于拓扑/切换判断；system_id 用于核对实际链路预算配置。
        # 对卫星源节点没有额外接入字典，因此需要直接从源卫星实体读取 system_id。
        "source_access_system_id": (
            _access_system_id(source_access)
            or (_get_satellite_system_id(source_node) if source_type == "satellite" else None)
        ),
        "target_access_system_id": _access_system_id(target_access),
        "path": path,
        "total_path": total_path,
        "path_system_sequence": system_sequence,
        "involved_system_types": _unique_in_order(system_sequence),
        "system_switch_count": switch_count,
        "ground_relay_count": ground_relay_count,
        "ground_station_hop_count": _ground_station_hop_count(path),
        "inter_delay_ms": metrics["inter_delay_ms"],
        "propagation_delay_ms": propagation_delay_ms,
        "source_access_delay_ms": source_access_delay_ms,
        "target_access_delay_ms": target_access_delay_ms,
        "access_delay_ms": access_delay_ms,
        "processing_delay_ms": processing_delay_ms,
        "queue_delay_ms": queue_delay_ms,
        "total_delay_ms": total_delay_ms,
        "source_elevation_deg": None if source_access is None else source_access.get("elevation_deg"),
        "target_elevation_deg": None if target_access is None else target_access.get("elevation_deg"),
        "min_access_elevation_deg": metrics.get("min_access_elevation_deg"),
        "source_access_distance_m": None if source_access is None else source_access.get("distance_m"),
        "target_access_distance_m": None if target_access is None else target_access.get("distance_m"),
        "source_elevation_threshold_deg": business_info.get("source_elevation_threshold_deg"),
        "target_elevation_threshold_deg": business_info.get("target_elevation_threshold_deg"),
        "snr_threshold_db": business_info.get("snr_threshold_db"),
        "max_isl_hops": business_info.get("max_isl_hops"),
        "source_access_snr_db": source_snr,
        "target_access_snr_db": target_snr,
        "source_access_tx_beam_id": None if source_access is None else source_access.get("tx_beam_id"),
        "target_access_tx_beam_id": None if target_access is None else target_access.get("tx_beam_id"),
        "source_access_rx_beam_id": None if source_access is None else source_access.get("rx_beam_id"),
        "target_access_rx_beam_id": None if target_access is None else target_access.get("rx_beam_id"),
        "_source_access_candidate": source_access,
        "_target_access_candidate": target_access,
        "route_policy": "weighted_delay_snr_elevation_switch_ground_cost_v5",
        "hop_count": hop_count,
        "isl_hop_count": _isl_hop_count(graph, path),
        **cost_info,
    }


def _try_direct_ttc_flying_route(
    scenario_helper: ScenarioHelper,
    source_node: Any,
    target_node: Any,
    min_elevation_deg: float,
    business_info: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """
    显式 TTC_Station 与 Flying_Terminal 通信时，优先尝试直连路径。

    search_route_candidates() 会在生成卫星接入候选之前先调用本函数。
    只有当源/目标刚好是一端 TTC、一端飞行终端时，本函数才会处理；
    其他节点组合直接返回 None，后续继续走普通卫星选路流程。

    直连判据：
        直接调用当前新版 ScenarioHelper.evaluate_ttc_access_for_flying_terminal()，
        并传入只含用户指定 TTC 的单元素列表。该接口继续复用统一 TTC 接入算法；
        达到 min_elevation_deg 时认为直连可用。

    直连逻辑：
        - 只用仰角门限判定是否可用；
        - 不计算直连 SNR；
        - 时延按两节点距离传播时延 + 处理时延 + 排队时延计算；
        - 返回 total_path = [source_node_id, target_node_id]。

    返回值：
        dict:
            直连成功时返回一条完整 route result。
        None:
            节点类型不匹配或仰角不达标时返回 None，由 search_route_candidates()
            继续执行 TTC 经卫星回退或普通端到端选路。

    注意：
        这是“直连硬优先”规则。只要直连满足门限就立即返回，不再把它与卫星路径
        比较 cost；只有直连不满足门限时，才继续执行 TTC 经卫星回退。
    """
    source_type = _get_node_type(source_node)
    target_type = _get_node_type(target_node)
    type_pair = {source_type, target_type}
    if type_pair != {"ttc_station", "flying_terminal"}:
        return None

    if source_type == "ttc_station":
        ttc_node = source_node
        flying_node = target_node
    else:
        ttc_node = target_node
        flying_node = source_node

    # 单元素列表表示“只判断 UI 明确指定的这一座 TTC”，不是在全部 TTC 中
    # 重新选择。该查询只计算几何接入，不修改飞行终端或 TTC 的真实状态。
    direct_access_result = scenario_helper.evaluate_ttc_access_for_flying_terminal(
        flying_terminal=flying_node,
        min_elevation_deg=min_elevation_deg,
        ttc_station_list=[ttc_node],
    )
    if not direct_access_result.get("is_selected", False):
        return None
    elevation_deg = direct_access_result.get("selected_elevation_deg")
    distance_m = direct_access_result.get("selected_distance_m")

    source_node_id = _get_node_id(source_node)
    target_node_id = _get_node_id(target_node)
    # 使用 ScenarioHelper 返回的两端斜距，再用本文件 _delay_ms() 换算传播时延。
    propagation_delay_ms = _delay_ms(distance_m)
    hop_count = 1
    processing_delay_ms = float(
        business_info.get(
            "fixed_processing_delay_ms",
            ROUTING_CONFIG["e2e_fixed_processing_delay_ms"],
        )
        or 0.0
    )
    queue_delay_ms = float(
        business_info.get("queue_delay_ms", ROUTING_CONFIG.get("e2e_queue_delay_ms", 0.0))
        or 0.0
    )
    total_delay_ms = propagation_delay_ms + processing_delay_ms + queue_delay_ms
    # 调用本文件 _calculate_weighted_route_cost()，
    # 按直连路径的时延和仰角生成 cost、delay_cost、elevation_reward 等代价字段。
    cost_info = _calculate_weighted_route_cost(
        total_delay_ms=total_delay_ms,
        source_snr_db=None,
        target_snr_db=None,
        source_elevation_deg=elevation_deg,
        target_elevation_deg=elevation_deg,
        system_switch_count=0,
        ground_relay_count=0,
        business_info=business_info,
    )
    total_path = [source_node_id, target_node_id]

    # 直连结果同样保留 target_terminal_* 历史输出字段，但内部参数已经统一
    # 使用 target_node，TTC 作为目标端不会被误判为普通地面站。
    return {
        "is_success": True,
        "source_node_id": source_node_id,
        "source_node_type": source_type,
        "target_node_id": target_node_id,
        "target_node_type": target_type,
        "target_terminal_id": target_node_id,
        "target_terminal_type": target_type,
        "source_access_satellite_id": None,
        "target_access_satellite_id": None,
        "source_access_system_type": "TERMINAL",
        "target_access_system_type": "TERMINAL",
        "source_access_system_id": None,
        "target_access_system_id": None,
        "path": total_path,
        "total_path": total_path,
        "path_system_sequence": ["TERMINAL", "TERMINAL"],
        "involved_system_types": ["TERMINAL"],
        "system_switch_count": 0,
        "ground_relay_count": 0,
        "ground_station_hop_count": 0,
        "inter_delay_ms": 0.0,
        "propagation_delay_ms": propagation_delay_ms,
        "direct_distance_m": distance_m,
        "source_access_delay_ms": 0.0,
        "target_access_delay_ms": 0.0,
        "access_delay_ms": 0.0,
        "processing_delay_ms": processing_delay_ms,
        "queue_delay_ms": queue_delay_ms,
        "total_delay_ms": total_delay_ms,
        "source_elevation_deg": elevation_deg,
        "target_elevation_deg": elevation_deg,
        "min_access_elevation_deg": elevation_deg,
        "source_access_distance_m": None,
        "target_access_distance_m": None,
        "source_elevation_threshold_deg": min_elevation_deg,
        "target_elevation_threshold_deg": min_elevation_deg,
        "snr_threshold_db": business_info.get("snr_threshold_db"),
        "max_isl_hops": business_info.get("max_isl_hops"),
        "source_access_snr_db": None,
        "target_access_snr_db": None,
        "source_access_tx_beam_id": None,
        "source_access_rx_beam_id": None,
        "target_access_tx_beam_id": None,
        "target_access_rx_beam_id": None,
        "direct_link_type": "TTC_FLYING_DIRECT",
        "route_policy": "ttc_flying_direct_elevation_gate_v1",
        "hop_count": hop_count,
        "isl_hop_count": 0,
        **cost_info,
    }


def search_route_candidates(
    source_node: Any,
    target_node: Any,
    leo_satellites: List[Any],
    geo_satellites: List[Any],
    ground_stations: List[Any],
    scenario_helper: ScenarioHelper,
    link_quality_provider: RoutingSnrLinkQualityProvider,
    options: RoutingOptions,
) -> RouteSearchResult:
    """
    搜索当前时间步所有可行的端到端路径，并计算每条路径的 cost。

    调用位置：
        run_single_routing_step()
        -> search_route_candidates()
        -> commit_best_route_candidate()

        本函数只负责搜索候选，下一步才会正式占用波束和写回服务星。

    主要流程：
        1. 识别源端和目标端类型，确定各自使用的接入仰角门限；
        2. 调用 _try_direct_ttc_flying_route()，优先判断 TTC—飞行终端直连；
        3. 调用 build_policy_constrained_access_candidates()，分别生成源端和
           目标端的接入卫星候选；
        4. 调用 build_mixed_topology()，构建卫星和地面站中间网络；
        5. 枚举“源端候选星 × 目标端候选星”；
        6. 为每组接入星搜索K条时延路径，并按配置补入最少地面中转候选；
        7. 调用 _make_result()，把接入段和内部路径组成完整端到端候选；
        8. 调用 _apply_dynamic_route_candidate_costs()，统一计算所有候选的 cost；
        9. 返回全部候选，交给提交阶段选择第一条资源仍可用的最优路径。

    关键规则：
        - 切换策略只决定保持当前星还是开放替代星，不直接决定最终接入星；
        - 接入候选必须通过最低仰角、方向性业务波束和 C/N0硬条件；
        - 源端默认使用上行 Rx service beam；
        - 目标端默认使用下行 Tx service beam；
        - 历史 snr_db 字段实际表示 C/N0，单位为 dB-Hz；
        - 地面站已经在拓扑中，不需要普通终端式接入候选。

    返回值：
        搜索成功时，RouteSearchResult.candidates 保存全部已评分路径；
        搜索失败时，RouteSearchResult.failure_result 保存失败原因。

    状态影响：
        本函数不正式修改服务星、不占用波束、不设置 handover_flag。
    """
    # ----------------------------------------------------------------------
    # 第 1 步：从不可变 RoutingOptions 生成本次搜索使用的内部业务/评分字典。
    #
    # info 是局部副本，后面会补充源/目标实际仰角门限和最大 ISL 跳数，不会
    # 反向修改 RoutingOptions 或全局 ROUTING_CONFIG。
    info = options.to_business_info()

    # 合并 LEO 和 GEO，供两侧接入候选扫描使用。同分且同仰角时保留输入顺序。
    all_satellites = list(leo_satellites) + list(geo_satellites)

    # 建立“卫星 ID -> 卫星实体”索引。地面站作为源/目标时，需要根据具体
    # 内部路径的星地边反查接入卫星及其系统信息。
    satellite_by_id = {sat.satellite_id: sat for sat in all_satellites}

    # 建立混合拓扑节点索引。普通终端不放入图中，所以这里只包含卫星和地面站。
    node_by_id = {_get_node_id(node): node for node in list(all_satellites) + list(ground_stations)}

    # ----------------------------------------------------------------------
    # 第 2 步：识别两端节点类型，并执行最早期合法性检查。
    source_type = _get_node_type(source_node)
    target_type = _get_node_type(target_node)

    # 同一真实接入实体不能同时作为源和目标。否则正式提交时会先按源端建立
    # 上行关系，再按目标端清理同一实体的旧关系，造成两次方向性提交互相覆盖。
    if source_node is target_node:
        return RouteSearchResult(
            candidates=[],
            failure_result={
                "is_success": False,
                "reason": "source and target must be different entities",
                "source_node_id": _get_node_id(source_node),
                "source_node_type": source_type,
                "target_node_id": _get_node_id(target_node),
                "target_node_type": target_type,
            },
        )

    # 判断两侧是否需要额外的“终端/TTC <-> 接入卫星”链路。需要接入的节点
    # 不直接进入混合图；卫星/地面站等拓扑节点则可以直接作为路径起点或终点。
    source_requires_satellite_access = _requires_satellite_access_candidate(source_type)
    target_requires_satellite_access = _requires_satellite_access_candidate(target_type)
    target_is_ground_station = target_type == "ground_station"

    # ----------------------------------------------------------------------
    # 第 3 步：为源端和目标端分别确定卫星接入最低仰角硬门限。
    #
    # TTC 经卫星回退时使用 TTC 专用门限；普通飞行/固定终端使用通用门限。
    # 这里的门限决定物理可见性，不是“什么时候触发切换”的切换门限。
    source_satellite_min_elevation_deg = (
        options.ttc_satellite_min_elevation_deg
        if source_type == "ttc_station"
        else options.min_elevation_deg
    )
    target_satellite_min_elevation_deg = (
        options.ttc_satellite_min_elevation_deg
        if target_type == "ttc_station"
        else options.min_elevation_deg
    )
    # 将本次调用真正使用的硬门限随候选结果一起保存。调试 CSV 只有同时看到
    # “实际值”和“门限值”，才能独立核对候选为何应当保留或淘汰。
    info["source_elevation_threshold_deg"] = source_satellite_min_elevation_deg
    info["target_elevation_threshold_deg"] = target_satellite_min_elevation_deg
    info["max_isl_hops"] = options.max_isl_hops

    # ----------------------------------------------------------------------
    # 第 4 步：优先处理 TTC 与飞行终端的显式直连规则。
    #
    # 只有“源端/目标端一侧是 TTC，另一侧是飞行终端”时该函数才可能返回结果。
    # 直连满足 TTC 专用仰角门限时立即返回一条直连候选，不构建卫星拓扑；
    # 如果仰角不达标则返回 None，后续把 TTC 当作固定接入对象走卫星回退。
    direct_ttc_flying_result = _try_direct_ttc_flying_route(
        scenario_helper=scenario_helper,
        source_node=source_node,
        target_node=target_node,
        min_elevation_deg=options.ttc_flying_min_elevation_deg,
        business_info=info,
    )
    if direct_ttc_flying_result is not None:
        return RouteSearchResult(candidates=[direct_ttc_flying_result])

    # ----------------------------------------------------------------------
    # 第 5 步：生成目标侧接入选择，确定内部拓扑最后怎样到达目标端。
    #
    # 飞行终端、固定终端、TTC 和通用 terminal 不直接放进混合拓扑图，
    # 因此必须先生成最多 access_candidate_count 条“候选卫星 -> 目标端”
    # 的下行接入选择。策略约束会先决定保持当前星还是开放替代星。
    if target_requires_satellite_access:
        # build_policy_constrained_access_candidates() 只查询和试算，不会正式
        # 设置目标端 serving_satellite_id，也不会占用或释放真实波束。
        target_candidates = build_policy_constrained_access_candidates(
            # 要接收数据的真实目标对象；参数沿用 terminal 这个历史名称，传入 TTC 也受支持。
            terminal=target_node,
            # 从当前全部 LEO 和 GEO 卫星中寻找目标侧接入星。
            satellites=all_satellites,
            # 提供 TTC 统一候选入口、方向性业务波束查询和场景实体。
            scenario_helper=scenario_helper,
            # TTC 使用 TTC 专用卫星接入门限，其他终端使用普通接入仰角门限，单位为度。
            min_elevation_deg=target_satellite_min_elevation_deg,
            # 完成策略约束和硬过滤后，按单段接入综合代价最多保留 N 颗。
            max_candidates=options.access_candidate_count,
            # 用于候选链路 C/N0 试算；试算期间产生的临时状态会在内部恢复。
            link_quality_provider=link_quality_provider,
            # 目标侧默认是业务下行：卫星发送、目标端接收，因此查询卫星 Tx service beam。
            link_type=info.get("target_access_link_type", "service_downlink"),
            # C/N0 硬门限；字段保留历史名 snr_threshold_db，当前数值实际按 dB-Hz 使用。
            snr_threshold_db=info.get("snr_threshold_db"),
            # True 时要求候选通过 C/N0 门限；False 时不做 C/N0 门限过滤，但仍检查方向性波束。
            require_snr=bool(info.get("enable_snr", True)),
            delay_weight=options.delay_weight,
            snr_weight=options.snr_weight,
            elevation_weight=options.elevation_weight,
        )
    elif target_is_ground_station:
        # 地面站已是混合拓扑图中的节点，不需要额外的“卫星 -> 目标”接入段。
        # [None] 是“有一种无需接入段的合法选择”，不是“没有候选”或选路失败。
        target_candidates = [None]
    else:
        # 既不需要卫星接入、又不是地面站，说明目标类型不属于本流程支持的目标端类型。
        # 返回结构化失败结果；此处没有搜索路径，也不会修改任何场景实体状态。
        return RouteSearchResult(
            # 空列表明确表示没有可供后续 Dijkstra 组合枚举的目标侧候选。
            candidates=[],
            failure_result={
                # 对外结果沿用现有 is_success 字段表达本次搜索失败。
                "is_success": False,
                # 记录实际类型，便于调用者和 CSV/日志定位不受支持的目标对象。
                "reason": f"unsupported target node type: {target_type}",
                # 以下四项仅记录本次 UI 两端的身份，不会改变源端或目标端对象。
                "source_node_id": _get_node_id(source_node),
                "source_node_type": source_type,
                "target_node_id": _get_node_id(target_node),
                "target_node_type": target_type,
            },
        )

    # 目标端需要卫星接入但一颗可用候选都没有时，不可能形成完整路径。
    # 常见原因是低仰角、没有下行 Tx service beam、波束忙或 C/N0未过门限。
    if not target_candidates:
        return RouteSearchResult(
            candidates=[],
            failure_result={
                "is_success": False,
                "reason": "no route with allocatable directional service beams",
                "source_node_id": _get_node_id(source_node),
                "source_node_type": source_type,
                "target_node_id": _get_node_id(target_node),
                "target_node_type": target_type,
            },
        )

    # ----------------------------------------------------------------------
    # 第 6 步：生成源侧接入选择。
    #
    # 源端是终端或 TTC：源端必须先接入某颗卫星，所以这里生成“源端 -> 卫星”的候选。
    # 源端是卫星或地面站：源节点本身已经在 graph 中，所以用 [None] 表示不需要额外接入段。
    if source_requires_satellite_access:
        # 调用策略约束候选函数，先判断保持/切换范围，再执行活动状态、最低
        # 仰角、上行 Rx service beam 和候选 C/N0硬过滤。历史 SNR 名实际为 C/N0。
        source_candidates = build_policy_constrained_access_candidates(
            # 当前真实发送端；TTC 经卫星回退时也通过 terminal 参数传入。
            terminal=source_node,
            # 初始接入或开放重选时，从当前全部 LEO/GEO 中扫描。
            satellites=all_satellites,
            # 提供只读切换决策、TTC 可见星规则和真实波束查询。
            scenario_helper=scenario_helper,
            # TTC 和普通终端已经在上面分别选好对应硬门限。
            min_elevation_deg=source_satellite_min_elevation_deg,
            # 通过硬过滤后，按单段接入综合代价最多保留 N 颗。
            max_candidates=options.access_candidate_count,
            # 候选上行 C/N0试算器；临时状态由适配器负责恢复。
            link_quality_provider=link_quality_provider,
            # 源端默认终端发射、卫星接收，所以需要卫星 Rx service beam。
            link_type=info.get("source_access_link_type", "service_uplink"),
            # 历史字段名；实际比较的是 C/N0门限，单位 dB-Hz。
            snr_threshold_db=info.get("snr_threshold_db"),
            # 关闭时跳过 C/N0计算/门限，但正确方向的业务波束仍是硬条件。
            require_snr=bool(info.get("enable_snr", True)),
            delay_weight=options.delay_weight,
            snr_weight=options.snr_weight,
            elevation_weight=options.elevation_weight,
        )
        # 源侧没有接入候选时，任何目标候选都无法组成完整端到端路径。
        if not source_candidates:
            return RouteSearchResult(
                candidates=[],
                failure_result={
                    "is_success": False,
                    "reason": "no route with allocatable directional service beams",
                    "source_node_id": _get_node_id(source_node),
                    "source_node_type": source_type,
                    "target_node_id": _get_node_id(target_node),
                    "target_node_type": target_type,
                },
            )
    else:
        # [None] 表示源端已是拓扑节点，不需要额外的终端上行接入段。
        source_candidates = [None]

    # ----------------------------------------------------------------------
    # 第 7 步：构建当前时间步的卫星—地面站混合中间拓扑。
    #
    # 混合拓扑包含卫星、地面站、星间链路、星地链路和地面站骨干链路。
    # 注意：普通端到端选路不会自动插入 TTC，TTC 只在用户显式选择时进入主路径。
    # 调用本文件 build_mixed_topology() 构建当前时间步的中间网络；位置已经更新，
    # 所以必须每步重建，不能复用可能对应旧位置的外部图。
    graph = build_mixed_topology(
        leo_satellites=leo_satellites,
        geo_satellites=geo_satellites,
        ground_stations=ground_stations,
        min_elevation_deg=options.min_elevation_deg,
        max_leo_isl_distance_m=options.max_leo_isl_distance_m,
        max_geo_isl_distance_m=options.max_geo_isl_distance_m,
    )

    # 所有“接入组合 + 内部路径”转换得到的端到端候选统一追加到这里。
    # 搜索阶段只保存字典，不占用候选中记录的 beam_id。
    route_candidates: List[Dict[str, Any]] = []

    # ----------------------------------------------------------------------
    # 第 8 步：枚举“源侧接入选择 × 目标侧接入选择”。
    #
    # 每组接入星不再只保留最低传播时延的一条内部路径，而是按时延生成前 K 条
    # 严格满足 ISL 跳数约束的简单路径。这样，时延略高但系统切换或地面中转
    # 更少的内部路径也能进入最终动态 cost 比较。
    for source_access in source_candidates:
        # 普通终端/TTC从其源接入卫星进入图；源端本身已经在图中时直接使用
        # 实体 ID。source_access 为 None 只会出现在“不需要额外接入段”的分支。
        start_node = (
            source_access["satellite_id"]
            if source_requires_satellite_access
            else _get_node_id(source_node)
        )
        for target_access_base in target_candidates:
            # 普通终端/TTC以目标接入卫星为内部图终点；目标是地面站时直接
            # 以地面站 ID 为终点。具体规则集中在 _target_goal()。
            goal_node = _target_goal(target_node, target_access_base, target_is_ground_station)

            # --------------------------------------------------------------
            # 第 9 步：保留K条时延路径，并最多补入一条最少地面中转的受限路径。
            #
            # 返回项为 (节点路径, 内部传播时延)。空列表表示当前接入组合在本
            # 时间步拓扑中不可达，只跳过这一组，不影响其它接入组合。
            internal_paths = build_internal_path_candidates(
                graph=graph,
                start=start_node,
                goal=goal_node,
                path_count=options.internal_path_candidate_count,
                max_isl_hops=options.max_isl_hops,
                include_min_ground_path=options.include_min_ground_path,
                leo_internal_ground_fallback=options.leo_internal_ground_fallback,
            )
            if not internal_paths:
                continue

            # --------------------------------------------------------------
            # 第 10 步：把每条内部路径分别转换成完整端到端候选。
            for internal_path_rank, (path, internal_path_delay_ms) in enumerate(
                internal_paths,
                start=1,
            ):
                source_access_for_result = source_access
                if source_type == "ground_station":
                    # 地面站源端的接入卫星取决于具体内部路径，因此 K 条路径必须
                    # 分别提取，不能在路径循环外复用第一条路径的接入记录。
                    source_access_for_result = _find_first_ground_to_satellite_access(
                        path,
                        node_by_id,
                        satellite_by_id,
                        info,
                    )

                # 地面站目标侧同理，要从每条具体路径分别提取最后一条星地边。
                target_access_for_result = _target_access_for_result(
                    target_access_base,
                    path,
                    target_is_ground_station,
                    node_by_id,
                    satellite_by_id,
                    info,
                )

                # _make_result() 拼接源接入段、内部路径和目标接入段，并统计总
                # 时延、有效 C/N0、最小接入仰角、跳数、系统切换和地面中转等。
                # 它仍然只构造结果字典，不正式提交卫星或波束关系。
                result = _make_result(
                    source_node,
                    target_node,
                    source_access_for_result,
                    target_access_for_result,
                    path,
                    graph,
                    info,
                )
                # 记录该路径在当前接入组合中的 K 短路排名，仅用于诊断。
                result["internal_path_rank"] = internal_path_rank
                # 保存 K 短路函数返回的内部传播时延，便于和总时延分开核对。
                result["internal_path_delay_ms"] = internal_path_delay_ms
                # candidate_index 是生成顺序索引；最终顺序由selection_priority和cost共同决定。
                result["candidate_index"] = len(route_candidates)
                # 优先级是独立硬排序层，不混入时延、质量等物理指标或综合cost。
                result["selection_priority"] = int(
                    options.prefer_no_ground_relay and result["ground_relay_count"] > 0
                )
                result["leo_internal_ground_fallback"] = options.leo_internal_ground_fallback
                result["same_leo_constellation"] = same_leo_constellation(start_node, goal_node)
                route_candidates.append(result)

    # ----------------------------------------------------------------------
    # 第 11 步：全部候选生成完成后，统一动态归一化并计算综合 cost。
    #
    # 候选都生成后再统一做动态归一化代价计算，避免先后顺序影响评分基准。
    # 空列表也可安全传入；函数不会生成候选或修改真实场景。
    _apply_dynamic_route_candidate_costs(route_candidates, info)

    # ----------------------------------------------------------------------
    # 第 12 步：处理“接入候选存在，但所有组合在内部拓扑中都不可达”的失败。
    if not route_candidates:
        return RouteSearchResult(
            candidates=[],
            failure_result={
                "is_success": False,
                "reason": "no reachable path found",
                "leo_internal_ground_fallback": options.leo_internal_ground_fallback,
                "source_node_id": _get_node_id(source_node),
                "source_node_type": source_type,
                "target_node_id": _get_node_id(target_node),
                "target_node_type": target_type,
                "target_terminal_id": _get_node_id(target_node),
                "target_terminal_type": target_type,
                # 保留空候选列表，方便输出层使用统一字段而无需特殊判断。
                "route_candidates": route_candidates,
            },
        )

    # 返回所有已完成指标统计和 cost 评分的候选。这里不排序也不正式提交；
    # commit_best_route_candidate() 按候选优先级和综合代价尝试，资源提交失败时尝试下一条。
    # 到下一条候选。
    return RouteSearchResult(candidates=route_candidates)
