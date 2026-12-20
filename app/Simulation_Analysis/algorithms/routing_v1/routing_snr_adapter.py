# -*- coding: utf-8 -*-
"""
routing_v1 链路质量适配模块。

本文件为核心选路算法提供逐候选链路质量和方向性业务波束试算能力。
routing_main.py 不直接计算链路质量，inter_system_routing.py 也不直接操作
ScenarioHelper 的实体细节，而是通过本适配器获取候选链路质量。

主要职责：
    1. 通过 ScenarioHelper 解析真实卫星、飞行终端、固定终端和 TTC 测控站对象；
    2. 在每条候选链路预算前调用 ScenarioHelper 的波束指向调整函数；
    3. 选择可用的发射/接收业务波束，并调用共享公式计算上下行链路质量；
    4. 返回选路需要的链路质量、距离、仰角、波束 ID 和预算细节。

与 ScenarioHelper 的关系：
    直接复用：
        - ScenarioHelper 创建和维护的真实卫星/终端/TTC 对象；
        - ScenarioHelper.adjust_terminal_beam_pointing_before_snr(...) 的系统级波束指向规则。
    复用同一底层工具：
        - beam_selection.py 的 service Tx/Rx 波束选择函数；
        - channel.py 的 calc_downlink_snr_detail_by_eirp_gt(...) 和
          calc_uplink_snr_detail_by_eirp_gt(...) 链路预算公式；
        - tool.py 的距离和仰角计算函数。
    与 ScenarioHelper.calculate_terminal_*_snr(...) 的区别：
        - ScenarioHelper 的 calculate_terminal_downlink_snr()/calculate_terminal_uplink_snr()
          面向“当前已确定服务星 serving_satellite_id”的仿真状态，会写回终端当前质量字段；
        - 本模块面向“选路候选链路试算”，需要对多个 candidate_satellite 逐个计算，
          因此不依赖当前 serving_satellite_id，也不把试算结果写回终端当前服务状态；
        - 本模块计算的是候选路径评分用的临时链路预算明细，不是仿真主流程的批量 CSV。

兼容命名：公开函数名和结果字段仍保留 ``snr``，但它们调用的 channel.py 公式
当前返回 C/N0，单位 dB-Hz，并未扣除 ``10log10(带宽)``。本模块不改变该物理量。

注意：
    本模块不创建虚拟波束、不永久占用波束、不批量写 CSV，也不决定最终路径。
"""

from __future__ import annotations

import math
import warnings
from copy import deepcopy
from typing import Any, Dict, Optional

from Simulation_Analysis.models.channel import (
    calc_downlink_snr_detail_by_eirp_gt,
    calc_uplink_snr_detail_by_eirp_gt,
)
from Simulation_Analysis.utils.tool import calc_distance_m, calc_elevation_angle_deg


_DEBUG_VERBOSE = False
_MISSING = object()
_TERMINAL_RUNTIME_STATE_FIELDS = (
    "serving_satellite_id",
    "serving_downlink_tx_beam_id",
    "serving_uplink_rx_beam_id",
    "serving_downlink_signaling_tx_beam_id",
    "serving_uplink_signaling_rx_beam_id",
    "max_eirp_dbw",
    "max_g_over_t_db_per_k",
)


def _finite_float_or_none(value: Any) -> Optional[float]:
    """将输入值转换为有限浮点数；本函数不复用 ScenarioHelper，只做数值校验。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _restore_beam_coverage_center(beam: Any, old_coverage_center: Any) -> None:
    """候选试算结束后恢复原覆盖中心；不调用 ScenarioHelper，避免增加无意义转发层。"""
    beam.set_coverage_center(
        None if old_coverage_center is _MISSING else old_coverage_center
    )


def _snapshot_terminal_candidate_snr_state(terminal: Any) -> Dict[str, Any]:
    """
    保存候选 SNR 试算前的终端状态。

    候选 SNR 会临时把终端参数切到候选星所属系统。这里保存服务星、波束、
    EIRP/G/T，以及天线模型的 peak_gain_db 和 pattern_params，保证试算结束后
    可以完整恢复，不污染 ScenarioHelper 当前正式状态。

    复用关系：
        本函数不调用 ScenarioHelper。ScenarioHelper 的正式 SNR 函数会直接写回
        当前终端状态，没有“候选试算快照”，因此这里必须额外保存原状态。
    """
    snapshot = {
        "fields": {},
        "antenna_models": [],
    }

    for field_name in _TERMINAL_RUNTIME_STATE_FIELDS:
        snapshot["fields"][field_name] = getattr(terminal, field_name, _MISSING)

    antenna_set_list = terminal.get_antenna_set_list() or []

    for antenna_set in antenna_set_list:
        if not isinstance(antenna_set, dict):
            continue
        for model_key in ("tx_antenna_model", "rx_antenna_model"):
            antenna_model = antenna_set.get(model_key)
            if antenna_model is None:
                continue
            snapshot["antenna_models"].append(
                {
                    "model": antenna_model,
                    "peak_gain_db": getattr(antenna_model, "peak_gain_db", _MISSING),
                    "pattern_params": deepcopy(
                        getattr(antenna_model, "pattern_params", _MISSING)
                    ),
                }
            )

    return snapshot


def _restore_terminal_candidate_snr_state(terminal: Any, snapshot: Dict[str, Any]) -> None:
    """
    恢复候选 SNR 试算前的终端状态。

    本函数与 _snapshot_terminal_candidate_snr_state() 成对使用。即使候选计算中途
    抛错，也要在 finally 中调用，避免候选星系统参数残留到后续候选或最终状态。

    复用关系：
        本函数不调用 ScenarioHelper，只恢复本适配器临时改动过的字段。不能调用
        ScenarioHelper 的正式写回函数恢复，因为正式写回会重新清理和建立接入关系。
    """
    field_snapshot = snapshot.get("fields", {})
    for field_name, old_value in field_snapshot.items():
        if old_value is _MISSING:
            if hasattr(terminal, field_name):
                delattr(terminal, field_name)
        else:
            setattr(terminal, field_name, old_value)

    for antenna_snapshot in snapshot.get("antenna_models", []):
        antenna_model = antenna_snapshot.get("model")
        if antenna_model is None:
            continue
        for field_name in ("peak_gain_db", "pattern_params"):
            old_value = antenna_snapshot.get(field_name, _MISSING)
            if old_value is _MISSING:
                if hasattr(antenna_model, field_name):
                    delattr(antenna_model, field_name)
            else:
                setattr(antenna_model, field_name, deepcopy(old_value))


def _apply_candidate_system_terminal_params_for_snr(
    terminal: Any,
    candidate_satellite: Any,
    scenario_helper: Any,
) -> Dict[str, Any]:
    """
    为候选 C/N0 试算临时切换终端的服务系统参数，并返回恢复快照。

    调用位置：
        候选上行/下行链路预算在找到方向性业务波束后调用；正式 SNR 刷新不调用
        本函数，而由 ScenarioHelper 根据已提交服务关系计算。

    参数与返回值：
        ``terminal`` 和 ``candidate_satellite`` 是当前 ScenarioHelper 的真实对象；
        ``scenario_helper`` 负责按候选系统刷新参数。成功返回修改前的完整快照；
        候选卫星缺少 satellite_id 时抛出 ValueError。

    状态影响：
        会临时修改服务星 ID、天线和运行参数。调用者必须在 ``finally`` 中调用
        _restore_terminal_candidate_snr_state()，即使链路预算异常也恢复全部状态。

    复用 ScenarioHelper 的单终端参数更新函数：
        update_antenna_params_for_terminal_by_serving_system()
        update_terminal_runtime_params_for_terminal_by_serving_system()

    与原函数的区别及原因：
        上述两个原函数只能根据 terminal.serving_satellite_id 判断所属系统，所以
        这里先临时写入候选卫星 ID，再复用原函数加载同一套系统参数。这个临时 ID
        不是正式接入，调用方必须在 finally 中恢复快照。
    """
    snapshot = _snapshot_terminal_candidate_snr_state(terminal)
    candidate_satellite_id = getattr(candidate_satellite, "satellite_id", None)
    if candidate_satellite_id is None:
        raise ValueError("candidate_satellite must provide satellite_id")

    # 这里的服务星写入只为让 ScenarioHelper 按候选星所属系统加载终端参数；
    # 外层链路试算函数会在 finally 中用快照恢复，绝不形成正式接入关系。
    terminal.set_serving_satellite(candidate_satellite_id)

    scenario_helper.update_antenna_params_for_terminal_by_serving_system(terminal)
    scenario_helper.update_terminal_runtime_params_for_terminal_by_serving_system(terminal)

    return snapshot


def _candidate_quality_unavailable(
    reason: str,
    *,
    tx_beam: Optional[Any] = None,
    rx_beam: Optional[Any] = None,
) -> Dict[str, Any]:
    """构造一个“候选接入链路不可用”的统一结果字典。

    参数说明：
        reason:
            不可用原因。当前统一使用 ``no_uplink_rx_service_beam``、
            ``no_downlink_tx_service_beam``、``snr_unavailable`` 或
            ``snr_below_threshold``。
        tx_beam / rx_beam:
            试算过程中已经找到的方向性波束；如果失败发生在 SNR 阶段，保留
            波束及其 ID 可以帮助上层区分“没有波束”和“有波束但算不出 SNR”。

    返回值：
        返回与正常候选质量相同字段结构的 dict，但 ``snr_db=None``、
        ``resource_feasible=False``，由 inter_system_routing.py 统一硬过滤。

    状态影响：
        本函数只创建字典，不读取或修改任何场景对象。

    复用关系：
        本函数不复用 ScenarioHelper。正式 SNR 函数通常返回数值或 None，而选路还
        需要明确区分“没有方向性波束”和“SNR 无法计算”，所以在适配器中统一结果。
    """
    return {
        "snr_db": None,
        "tx_beam_id": None if tx_beam is None else getattr(tx_beam, "beam_id", None),
        "tx_beam": tx_beam,
        "rx_beam_id": None if rx_beam is None else getattr(rx_beam, "beam_id", None),
        "rx_beam": rx_beam,
        "resource_feasible": False,
        "resource_failure_reason": reason,
    }


def calculate_candidate_downlink_snr_detail(
    terminal: Any,
    candidate_satellite: Any,
    scenario_helper: Any,
    additional_loss_db: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """
    为一颗候选卫星试算“卫星 -> 终端”的业务下行链路质量。

    函数名和 ``snr_db`` 字段属于项目既有公开命名；该字段实际承载
    channel.py 计算的 C/N0（dB-Hz）。

    输入对象要求：
        terminal 和 candidate_satellite 必须直接来自当前 ScenarioHelper；本函数
        不再接受轻量占位对象，也不会在内部创建第二个 helper 重新解析实体。

    直接复用的 ScenarioHelper 函数：
        - get_routing_v1_directional_service_beam()：只查询候选卫星的 Tx 业务波束；
        - update_antenna_params_for_terminal_by_serving_system()：临时加载候选系统天线参数；
        - update_terminal_runtime_params_for_terminal_by_serving_system()：临时加载 EIRP/G/T；
        - adjust_terminal_beam_pointing_before_snr()：复用各卫星系统原有的 Tx 波束指向规则。

    与 ScenarioHelper.calculate_terminal_downlink_snr() 的区别：
        ScenarioHelper 根据 serving_satellite_id 和 serving_downlink_tx_beam_id
        计算“已正式接入”的下行链路，并把结果写回终端。本函数要依次试算多个
        尚未接入的 candidate_satellite，所以不能直接调用原函数；它复用相同
        channel.py 公式，但只返回候选明细，并在 finally 中恢复全部临时状态。

    返回结果中的资源字段：
        - 找到 Tx service 波束且 SNR 计算成功时：
          ``resource_feasible=True``、``resource_failure_reason=""``；
        - 没有 Tx service 波束时：返回结构化失败结果
          ``no_downlink_tx_service_beam``；
        - 波束存在但链路预算无法完成时：返回 ``snr_unavailable``；
        - 本函数只负责候选试算，不永久占用波束，finally 会恢复波束指向和
          终端临时系统参数。
    """
    real_satellite = candidate_satellite
    real_terminal = terminal

    if not hasattr(real_satellite, "get_all_tx_beams"):
        return _candidate_quality_unavailable("no_downlink_tx_service_beam")
    if not hasattr(real_terminal, "get_rx_antenna_model_list"):
        return _candidate_quality_unavailable("snr_unavailable")

    terminal_state_snapshot = None
    tx_beam = None
    old_coverage_center = _MISSING
    try:
        # 复用 ScenarioHelper 的只读方向性波束查询。必须在临时改写服务星之前
        # 查询，才能识别终端在当前服务星上已经合法占用的自有 Tx 波束。
        tx_beam = scenario_helper.get_routing_v1_directional_service_beam(
            terminal=real_terminal,
            satellite=real_satellite,
            link_direction="downlink",
        )
        if tx_beam is None:
            return _candidate_quality_unavailable("no_downlink_tx_service_beam")
        old_coverage_center = getattr(tx_beam, "coverage_center", _MISSING)

        terminal_state_snapshot = _apply_candidate_system_terminal_params_for_snr(
            terminal=real_terminal,
            candidate_satellite=real_satellite,
            scenario_helper=scenario_helper,
        )

        terminal_position = terminal.get_position()
        satellite_position = candidate_satellite.get_position()
        distance_m = calc_distance_m(terminal_position, satellite_position)
        elevation_deg = calc_elevation_angle_deg(terminal_position, satellite_position)

        # 复用正式 SNR 流程相同的系统级指向规则；候选试算结束后恢复覆盖中心。
        scenario_helper.adjust_terminal_beam_pointing_before_snr(
            terminal=real_terminal,
            satellite=real_satellite,
            beam=tx_beam,
            beam_type="service",
            beam_direction="tx",
        )

        snr_detail = calc_downlink_snr_detail_by_eirp_gt(
            tx_beam=tx_beam,
            tx_satellite=real_satellite,
            rx_terminal=real_terminal,
            distance_m=distance_m,
            additional_loss_db=additional_loss_db,
        )
        if snr_detail is None:
            return _candidate_quality_unavailable("snr_unavailable", tx_beam=tx_beam)

        return {
            "snr_db": snr_detail.get("snr_db"),
            "tx_beam_id": getattr(tx_beam, "beam_id", None),
            "tx_beam": tx_beam,
            "rx_beam_id": None,
            "distance_m": distance_m,
            "elevation_deg": elevation_deg,
            "eirp_dbw": snr_detail.get("eirp_dbw"),
            "g_over_t_db_per_k": snr_detail.get("g_over_t_db_per_k"),
            "tx_gain_db": snr_detail.get("tx_gain_db"),
            "rx_gain_db": snr_detail.get("rx_gain_db"),
            "path_loss_db": snr_detail.get("path_loss_db"),
            "resource_feasible": True,
            "resource_failure_reason": "",
        }
    except Exception as exc:
        warnings.warn(
            "[routing_snr_adapter] Candidate downlink SNR calculation failed; "
            f"returning None: {exc!r}",
            RuntimeWarning,
            stacklevel=2,
        )
        return _candidate_quality_unavailable("snr_unavailable", tx_beam=tx_beam)
    finally:
        if tx_beam is not None:
            _restore_beam_coverage_center(tx_beam, old_coverage_center)
        if terminal_state_snapshot is not None:
            _restore_terminal_candidate_snr_state(real_terminal, terminal_state_snapshot)


def calculate_candidate_uplink_snr_detail(
    terminal: Any,
    candidate_satellite: Any,
    scenario_helper: Any,
    additional_loss_db: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """
    为一颗候选卫星试算“终端 -> 卫星”的业务上行链路质量。

    函数名和 ``snr_db`` 字段属于项目既有公开命名；该字段实际承载
    channel.py 计算的 C/N0（dB-Hz）。

    输入对象要求：
        terminal 和 candidate_satellite 必须直接来自当前 ScenarioHelper；本函数
        不再接受轻量占位对象，也不会在内部创建第二个 helper 重新解析实体。

    直接复用的 ScenarioHelper 函数：
        - get_routing_v1_directional_service_beam()：只查询候选卫星的 Rx 业务波束；
        - update_antenna_params_for_terminal_by_serving_system()：临时加载候选系统天线参数；
        - update_terminal_runtime_params_for_terminal_by_serving_system()：临时加载 EIRP/G/T；
        - adjust_terminal_beam_pointing_before_snr()：复用各卫星系统原有的 Rx 波束指向规则。

    与 ScenarioHelper.calculate_terminal_uplink_snr() 的区别：
        ScenarioHelper 根据 serving_satellite_id 和 serving_uplink_rx_beam_id
        计算“已正式接入”的上行链路，并把结果写回终端。本函数要依次试算多个
        尚未接入的 candidate_satellite，所以不能直接调用原函数；它复用相同
        channel.py 公式，但只返回候选明细，并在 finally 中恢复全部临时状态。

    返回结果中的资源字段：
        - 找到 Rx service 波束且 SNR 计算成功时：
          ``resource_feasible=True``、``resource_failure_reason=""``；
        - 没有 Rx service 波束时：返回结构化失败结果
          ``no_uplink_rx_service_beam``；
        - 波束存在但链路预算无法完成时：返回 ``snr_unavailable``；
        - 本函数只试算，不占用波束，并在 finally 中恢复所有临时状态。
    """
    real_satellite = candidate_satellite
    real_terminal = terminal

    if not hasattr(real_satellite, "get_all_rx_beams"):
        return _candidate_quality_unavailable("no_uplink_rx_service_beam")
    if not hasattr(real_terminal, "get_tx_antenna_model_list"):
        return _candidate_quality_unavailable("snr_unavailable")
    if not hasattr(real_terminal, "get_max_eirp_dbw"):
        return _candidate_quality_unavailable("snr_unavailable")

    terminal_state_snapshot = None
    rx_beam = None
    old_coverage_center = _MISSING
    try:
        # 复用 ScenarioHelper 的只读方向性波束查询；上行必须使用卫星 Rx 波束。
        rx_beam = scenario_helper.get_routing_v1_directional_service_beam(
            terminal=real_terminal,
            satellite=real_satellite,
            link_direction="uplink",
        )
        if rx_beam is None:
            return _candidate_quality_unavailable("no_uplink_rx_service_beam")
        old_coverage_center = getattr(rx_beam, "coverage_center", _MISSING)

        terminal_state_snapshot = _apply_candidate_system_terminal_params_for_snr(
            terminal=real_terminal,
            candidate_satellite=real_satellite,
            scenario_helper=scenario_helper,
        )

        if _finite_float_or_none(real_terminal.get_max_eirp_dbw()) is None:
            return _candidate_quality_unavailable("snr_unavailable", rx_beam=rx_beam)

        terminal_position = terminal.get_position()
        satellite_position = candidate_satellite.get_position()
        distance_m = calc_distance_m(terminal_position, satellite_position)
        elevation_deg = calc_elevation_angle_deg(terminal_position, satellite_position)

        # 复用正式 SNR 流程相同的系统级指向规则；候选试算结束后恢复覆盖中心。
        scenario_helper.adjust_terminal_beam_pointing_before_snr(
            terminal=real_terminal,
            satellite=real_satellite,
            beam=rx_beam,
            beam_type="service",
            beam_direction="rx",
        )

        snr_detail = calc_uplink_snr_detail_by_eirp_gt(
            rx_beam=rx_beam,
            rx_satellite=real_satellite,
            tx_terminal=real_terminal,
            distance_m=distance_m,
            additional_loss_db=additional_loss_db,
        )
        if snr_detail is None:
            return _candidate_quality_unavailable("snr_unavailable", rx_beam=rx_beam)

        return {
            "snr_db": snr_detail.get("snr_db"),
            "tx_beam_id": None,
            "tx_beam": None,
            "rx_beam_id": getattr(rx_beam, "beam_id", None),
            "rx_beam": rx_beam,
            "distance_m": distance_m,
            "elevation_deg": elevation_deg,
            "eirp_dbw": snr_detail.get("eirp_dbw"),
            "g_over_t_db_per_k": snr_detail.get("g_over_t_db_per_k"),
            "tx_gain_db": snr_detail.get("tx_gain_db"),
            "rx_gain_db": snr_detail.get("rx_gain_db"),
            "path_loss_db": snr_detail.get("path_loss_db"),
            "resource_feasible": True,
            "resource_failure_reason": "",
        }
    except Exception as exc:
        warnings.warn(
            "[routing_snr_adapter] Candidate uplink SNR calculation failed; "
            f"returning None: {exc!r}",
            RuntimeWarning,
            stacklevel=2,
        )
        return _candidate_quality_unavailable("snr_unavailable", rx_beam=rx_beam)
    finally:
        if rx_beam is not None:
            _restore_beam_coverage_center(rx_beam, old_coverage_center)
        if terminal_state_snapshot is not None:
            _restore_terminal_candidate_snr_state(real_terminal, terminal_state_snapshot)


class RoutingSnrLinkQualityProvider:
    """
    routing_v1 使用的真实链路质量提供器。

    inter_system_routing.build_access_candidates() 在生成每条“终端/TTC -> 卫星”
    或“卫星 -> 终端/TTC”候选接入链路时，会调用本类的
    get_terminal_satellite_quality() 获取链路质量、距离、仰角和波束信息。

    本类不选择路径，也不批量写 CSV。它只做一件事：对当前候选链路
    做一次即时链路预算计算，并把结果返回给核心选路算法参与评分。

    ScenarioHelper 复用口径：
        选路主流程会把已经初始化并更新到当前时间步的 ScenarioHelper 传进来。
        本类保存该 helper，并在每次候选链路计算时交给上下行候选 SNR 函数，
        以复用真实实体、方向性波束查询、系统参数更新和波束指向规则。

    与 ScenarioHelper 正式 SNR 函数的区别：
        本类只负责把 link_type 分发到候选上行或下行试算，不写回正式 SNR 状态；
        正式提交后仍由 ScenarioHelper.calculate_terminal_*_snr() 刷新真实状态。
    """

    def __init__(
        self,
        scenario_helper: Any,
        additional_loss_db: float = 0.0,
        calculate_snr: bool = True,
    ):
        """创建 routing_v1 使用的候选接入质量提供器。

        scenario_helper 必须是 initialize_routing_context() 创建的当前新版实例；
        additional_loss_db 会原样传入 channel.py 链路预算。calculate_snr
        为 True 时同时选择波束并计算 C/N0；为 False 时不做链路预算，但仍查询
        正确方向的业务波束，使“关闭链路质量评分”不会错误地关闭波束资源约束。

        这里检查的四个 helper 方法分别用于方向性波束查询、波束指向和候选系统
        参数加载；缺少任一方法都无法保证候选试算与正式 ScenarioHelper 口径一致。
        """
        required_helper_methods = (
            "get_routing_v1_directional_service_beam",
            "adjust_terminal_beam_pointing_before_snr",
            "update_antenna_params_for_terminal_by_serving_system",
            "update_terminal_runtime_params_for_terminal_by_serving_system",
        )
        missing_methods = [
            method_name
            for method_name in required_helper_methods
            if not callable(getattr(scenario_helper, method_name, None))
        ]
        if missing_methods:
            raise TypeError(
                "RoutingSnrLinkQualityProvider requires the current ScenarioHelper; "
                "missing methods: {}".format(", ".join(missing_methods))
            )
        self.additional_loss_db = additional_loss_db
        self.scenario_helper = scenario_helper
        self.calculate_snr = bool(calculate_snr)

    def get_terminal_satellite_quality(
        self,
        terminal: Any,
        satellite: Any,
        link_type: str = "service_downlink",
    ) -> Optional[Dict[str, Any]]:
        """
        计算一条终端类节点与卫星之间的候选接入链路质量。

        参数说明：
            terminal:
                普通飞行终端、固定终端，或经卫星回退接入时的 TTC_Station。
            satellite:
                当前候选接入卫星。
            link_type:
                service_uplink 表示 terminal -> satellite；
                service_downlink 表示 satellite -> terminal。

        调用位置与关系：
            search_route_candidates() 的接入候选生成阶段，通过
            build_access_candidates() 调用本方法。

            service_uplink
                -> calculate_candidate_uplink_snr_detail()
            service_downlink
                -> calculate_candidate_downlink_snr_detail()

        ``current_time`` 不再作为参数传入：本方法从未读取它，节点位置已经在
        时间步第 1 阶段由 ScenarioHelper 更新完成。terminal 和 satellite 已经是
        当前 ScenarioHelper 初始化的真实实体。两个
        计算函数直接调用同一个 helper 的波束查询、系统参数更新和指向调整能力，
        再调用共享链路预算函数。历史 ``snr_db`` 字段实际是 C/N0（dB-Hz）。

        复用与区别：
            开启 SNR 时分发到本文件的候选上/下行函数；关闭 SNR 时只复用
            ScenarioHelper.get_routing_v1_directional_service_beam() 检查波束资源。
            不能直接调用 ScenarioHelper.calculate_terminal_*_snr()，因为该函数只
            计算当前正式服务星并写回状态，而这里评估的是尚未提交的候选卫星。
        """
        # 步骤 1：关闭 C/N0 计算时仍必须检查方向性业务波束。
        # “关闭链路质量评分”不等于“忽略真实波束资源”。
        if not self.calculate_snr:
            link_direction = "uplink" if str(link_type).endswith("uplink") else "downlink"

            # 只读查询候选卫星可供当前终端使用的 service 波束：
            # uplink 查询卫星 Rx 波束，downlink 查询卫星 Tx 波束。
            # 本调用不会修改 is_active、served_terminal_ids 或终端服务关系。
            beam = self.scenario_helper.get_routing_v1_directional_service_beam(
                terminal=terminal,
                satellite=satellite,
                link_direction=link_direction,
            )

            # 没有正确方向的业务波束时返回结构化失败原因，供上层硬过滤。
            if beam is None:
                reason = (
                    "no_uplink_rx_service_beam"
                    if link_direction == "uplink"
                    else "no_downlink_tx_service_beam"
                )
                return _candidate_quality_unavailable(reason)

            # 波束存在但本次不计算 C/N0：保留具体 beam_id 和资源成功状态，
            # snr_db 为 None；最终提交仍必须复查并使用这个具体 beam_id。
            return {
                "snr_db": None,
                "tx_beam_id": getattr(beam, "beam_id", None) if link_direction == "downlink" else None,
                "tx_beam": beam if link_direction == "downlink" else None,
                "rx_beam_id": getattr(beam, "beam_id", None) if link_direction == "uplink" else None,
                "rx_beam": beam if link_direction == "uplink" else None,
                "resource_feasible": True,
                "resource_failure_reason": "",
            }

        # 步骤 2：开启 C/N0 时按业务方向分发详细链路预算。
        # 历史函数名仍使用 snr，返回值实际为 C/N0（dB-Hz）。
        if str(link_type).endswith("uplink"):
            # 终端 -> 卫星：查询卫星 Rx service 波束，临时加载候选系统参数，
            # 调整 Rx 波束指向，并调用共享上行链路预算公式。
            return calculate_candidate_uplink_snr_detail(
                terminal=terminal,
                candidate_satellite=satellite,
                scenario_helper=self.scenario_helper,
                additional_loss_db=self.additional_loss_db,
            )

        # 卫星 -> 终端：查询卫星 Tx service 波束，临时加载候选系统参数，
        # 调整 Tx 波束指向，并调用共享下行链路预算公式。
        return calculate_candidate_downlink_snr_detail(
            terminal=terminal,
            candidate_satellite=satellite,
            scenario_helper=self.scenario_helper,
            additional_loss_db=self.additional_loss_db,
        )
