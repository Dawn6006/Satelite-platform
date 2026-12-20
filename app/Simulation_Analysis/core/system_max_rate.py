# -*- coding: utf-8 -*-
# 新增文件：分系统最大信息速率评估，仅由基础仿真主流程按开关调用。
"""按节点、系统和仿真时刻评估四类卫星链路的最大可用信息速率。"""

import csv
import math
from copy import deepcopy
from pathlib import Path

from Simulation_Analysis.algorithms import bandwidth_allocation as bandwidth
from Simulation_Analysis.algorithms.access_selection import select_serving_sat_for_terminal
from Simulation_Analysis.models import channel


SYSTEM_IDS = ("XW", "WB1", "WB2", "REL")
LINK_TYPES = tuple(bandwidth.LINK_STAGE_ORDER)
LINK_FIELDS = ("c_n0_db_hz", "max_information_rate_kbps", "modulation", "coding", "failure_reason")
CSV_HEADER = ["time_s", "system_id", "satellite_id", "elevation_deg"] + [
    f"{link}_{field}" for link in LINK_TYPES for field in LINK_FIELDS
]
BUDGET_INPUT_ERRORS = (ArithmeticError, AttributeError, LookupError, OSError, TypeError, ValueError)


def _select_max_rate_mcs(rows, required_rate_bps, modulation, coding, c_n0_db_hz):
    """按需求、解调门限和实际信息速率选择一行能力表。

    输入：rows 是标准化表行列表，例如 [{"information_rate_bps": 128000.0,
    "modulation": "QPSK", "coding": "1/2", "demodulation_threshold_db": 3.0}]。
    其余参数示例依次为 64000.0、"QPSK"、None、72.5，速率单位 bps，C/N₀ 单位 dB-Hz。

    返回：(选中行, 失败原因)，例如 (rows[0], None) 或 (None, "no_matching_coding")。

    思路：依次筛选调制、编码和最低速率，用每行自己的速率计算 Eb/N₀，再取最大速率。
    """
    # 复用原有函数：bandwidth_allocation.calculate_eb_n0_db。上下行均使用单链路公式。

    # rows是按照系统、链路类型筛选出的对应sheet的每一行
    # 这里在查看rows中是否有能匹配所选“调制方式”和“编码方式”的行
    for field, requested, reason in (
        ("modulation", modulation, bandwidth.NO_MATCHING_MODULATION),
        ("coding", coding, bandwidth.NO_MATCHING_CODING),
    ):
        if requested is not None:
            rows = [row for row in rows if row[field] == requested]
            if not rows:
                return None, reason

    # 筛选rows中的满足“所需信息速率”的行，填入“rate_rows”
    rate_rows = [row for row in rows if row["information_rate_bps"] >= required_rate_bps]
    if not rate_rows:
        return None, bandwidth.REQUIRED_RATE_NOT_SATISFIED

    # 筛选“rate_rows”中满足解调门限的行，填入“decodable”
    decodable = (
        row for row in rate_rows
        if bandwidth.calculate_eb_n0_db(c_n0_db_hz, row["information_rate_bps"])
        >= row["demodulation_threshold_db"]
    )

    # max 在键相等时保留原表首行，整个筛选过程只读共享表行。
    best = max(decodable, key=lambda row: row["information_rate_bps"], default=None)
    if best is None:
        return None, bandwidth.EB_N0_BELOW_DEMODULATION_THRESHOLD
    return best, None


def _first_beams(satellite):
    """按卫星原有波束顺序选取每类链路的第一束。

    输入：卫星对象，例如 LEOSatellite 实例。

    返回：按链路类型索引的只读原束引用，
    例如 {"service_downlink": tx_beam, "signaling_uplink": rx_beam}，缺束时缺相应键。

    思路：Tx、Rx 列表各扫一次，保留首次出现的类型，完全忽略占用状态。
    """
    # 复用原有函数：卫星的 get_all_tx_beams、get_all_rx_beams。
    first = {}
    for direction, beams in (
        ("downlink", satellite.get_all_tx_beams()),
        ("uplink", satellite.get_all_rx_beams()),
    ):
        for beam in beams:
            if beam.beam_type in ("service", "signaling"):
                first.setdefault(f"{beam.beam_type}_{direction}", beam)
    return first


def _link_fields(system_id, link, demand, budget, tables):
    """将单条链路的预算和 MCS 结果转换成五个 CSV 字段。

    作用：根据计算出的C/N0，从链路传输能力表格中选出一个“最大信息速率”的组合（C/N0，选中的最大信息速率，选中的调制方式，选中的编码方式，失败原因）

    输入：系统ID、链路类型、（所需信息速率、选定的调制方式、选定的编码方式）、C/N0、链路传输能力表
    输入示例：system_id="WB1"，link="service_uplink"，demand=(64000.0, "QPSK", None)，
    budget=(72.5, None) 或 (None, "no_visible_satellite")，tables={"WB1": {link: [表行]}}。

    返回示例：(72.5, 128.0, "QPSK", "1/2", None)，依次为 dB-Hz、kbps、调制、编码、原因。

    思路：零需求直接写 0 并保留预算或缺失原因；正需求有预算时才查表选档。
    """
    # 复用原有函数：bandwidth_allocation.get_link_parameter_rows；选档间接复用 calculate_eb_n0_db。
    required_rate, modulation, coding = demand
    c_n0, reason = budget
    if required_rate == 0:
        return c_n0, 0.0, None, None, reason
    if reason is None:
        rows, reason = bandwidth.get_link_parameter_rows(tables, system_id, link)
        if reason is None:
            best, reason = _select_max_rate_mcs(rows, required_rate, modulation, coding, c_n0)
            if best is not None:
                rate_kbps = best["information_rate_bps"] / 1000.0
                return c_n0, rate_kbps, best["modulation"], best["coding"], None
    return c_n0, None, None, None, reason


class SystemMaxRateEvaluator:
    """保存本轮评估的只读节点引用和输出位置。每个时间步的选择与预算仅保存在局部变量中。"""

    def __init__(self, helper, min_elevation_deg, additional_loss_db):
        """准备本轮的卫星分组和专用 CSV 目录。

        输入：已完成节点初始化的 ScenarioHelper 实例、仰角门限和附加损耗，例如
        (helper, 20.0, 0.0)，单位分别为度和 dB。返回：None，实例供随后调用 record_step()。
        思路：保存节点映射引用，按系统归集卫星，并清理三个专用子目录中的旧节点结果。
        """
        # 复用原有函数：卫星的 get_system_id。
        self.helper = helper
        self.min_elevation_deg = min_elevation_deg
        self.additional_loss_db = additional_loss_db
        self.project_root = Path(__file__).resolve().parents[2]
        self.output_dir = self.project_root / "Output_Files" / "System_Max_Rate"
        self.node_groups = (
            ("Flying_Terminal", helper.flying_terminal_map),
            ("Fixed_Terminal", helper.fixed_terminal_map),
            ("TTC_Station", helper.ttc_station_map),
        )
        self.satellites_by_system = {system: [] for system in SYSTEM_IDS}
        for satellite_map in (helper.leo_satellite_map, helper.geo_satellite_map):
            for satellite in satellite_map.values():
                self.satellites_by_system[satellite.get_system_id()].append(satellite)

        for kind, _ in self.node_groups:
            folder = self.output_dir / kind
            folder.mkdir(parents=True, exist_ok=True)
            for path in folder.glob(f"{kind}_*.csv"):
                if path.is_file() and path.stem[len(kind) + 1:].isdigit():
                    path.unlink()

    def _select_satellites(self, node):
        """为当前真实节点选出每个系统内仰角最大的可见卫星。

        输入：节点对象，例如 TTCStation 实例。

        返回示例：{"XW": {"satellite_id": "LEO_Polar_0_0",
        "elevation_deg": 40.0, "distance_m": 800000.0, "failure_reason": None}, ...}。

        思路：各系统单独调用几何选星，区分空系统与无可见星，仅提取本节点本秒的几何量。
        """
        # 复用原有函数：access_selection.select_serving_sat_for_terminal，省略波束资源准入回调。
        selections = {}
        for system, satellites in self.satellites_by_system.items():
            if not satellites:
                selections[system] = {
                    "satellite_id": None, "elevation_deg": None, "distance_m": None,
                    "failure_reason": "no_satellites_in_system",
                }
                continue
            selection = select_serving_sat_for_terminal(node, satellites, self.min_elevation_deg)
            selections[system] = {
                "satellite_id": selection["selected_satellite_id"],
                "elevation_deg": selection["selected_elevation_deg"],
                "distance_m": selection["selected_distance_m"],
                "failure_reason": None if selection["is_selected"] else "no_visible_satellite",
            }
        return selections

    def _link_budget(self, node_copy, satellite, beams, link, distance_m):
        """以独立的波束副本计算当前节点、卫星和链路的 C/N₀。

        输入示例：(终端深副本, GEO 卫星, {"service_downlink": tx, "service_uplink": rx},
        "service_downlink", 36000000.0)。

        返回示例：(72.5, None) 或 (None, "missing_reference_rx_beam")。

        思路：检查预算依赖，复制首束，按原规则调整指向，取正式预算返回的 snr_db（dB-Hz）。
        """
        # 复用原有函数：ScenarioHelper.adjust_terminal_beam_pointing_before_snr、
        # channel.calc_downlink_snr_detail_by_eirp_gt、channel.calc_uplink_snr_detail_by_eirp_gt。
        beam_type, direction = link.split("_")
        downlink = direction == "downlink"
        beam_direction = "tx" if downlink else "rx"
        if link not in beams:
            return None, f"missing_{beam_direction}_beam"
        if downlink and f"{beam_type}_uplink" not in beams:
            return None, "missing_reference_rx_beam"

        beam_copy = deepcopy(beams[link])
        try:
            self.helper.adjust_terminal_beam_pointing_before_snr(
                node_copy, satellite, beam_copy, beam_type, beam_direction
            )
            calculate = (channel.calc_downlink_snr_detail_by_eirp_gt
                         if downlink else channel.calc_uplink_snr_detail_by_eirp_gt)
            detail = calculate(beam_copy, satellite, node_copy, distance_m, self.additional_loss_db)
            c_n0 = detail["snr_db"]
            if not math.isfinite(c_n0):
                return None, "non_finite_c_n0"
            return c_n0, None
        except BUDGET_INPUT_ERRORS as exc:
            return None, f"link_budget_error: {exc}"

    def _system_row(self, node_copy, system, selection, demands, tables):
        """生成本节点当前秒在一个系统中的完整记录。

        作用：输入一个节点副本、一个系统名，输出这个节点的四类链路的C/N0以及选中的组合

        输入：node_copy 为终端深副本（无选星时可为 None），system 例如 "XW"，
        selection 为 _select_satellites 返回的单系统字典，demands 例如
        {"service_uplink": (64000.0, None, None), ...}，tables 为系统能力表缓存。

        返回示例：[25.0, "XW", "LEO_Polar_0_0", 40.0, 72.5, 128.0, "QPSK", "1/2", None, ...]。

        思路：在副本上加载假服务系统的参数，算完四个预算后逐链路选档、拼接输出列。
        """
        # 复用原有函数：get_satellite_by_id、set_serving_satellite、
        # update_antenna_params_for_terminal_by_serving_system、update_terminal_runtime_params_for_terminal_by_serving_system。
        sat_id = selection["satellite_id"]
        row = [self.helper.current_time, system, sat_id, selection["elevation_deg"]]
        reason = selection["failure_reason"]
        budgets = {}
        if sat_id is not None:
            satellite = self.helper.get_satellite_by_id(sat_id)
            node_copy.set_serving_satellite(sat_id)
            try:
                self.helper.update_antenna_params_for_terminal_by_serving_system(node_copy)
                self.helper.update_terminal_runtime_params_for_terminal_by_serving_system(node_copy)
            except BUDGET_INPUT_ERRORS as exc:
                reason = f"terminal_parameter_error: {exc}"
            else:
                beams = _first_beams(satellite)
                for link in LINK_TYPES:
                    budgets[link] = self._link_budget(node_copy, satellite, beams, link, selection["distance_m"])

        for link in LINK_TYPES:
            budget = budgets.get(link, (None, reason))
            row.extend(_link_fields(system, link, demands[link], budget, tables))
        return row

    def _node_rows(self, node, tables):
        """汇集一个节点当前秒的四条系统记录。

        输入：真实飞行终端、固定终端或 TTC 站对象，及能力表缓存，例如 {"WB1": {...}}。
        返回：按 XW、WB1、WB2、REL 排列的四行列表，例如 [[25, "XW", ...], [25, "WB1", ...], ...]。
        思路：读一次四类需求，先分系统选星，再逐系统评估，第一次有选中星时深拷贝一次节点。
        """
        # 复用原有函数：节点的 get_required_rate_bps、get_modulation、get_coding。
        demands = {
            link: (node.get_required_rate_bps(link), node.get_modulation(link), node.get_coding(link))
            for link in LINK_TYPES
        }
        # 选星
        selections = self._select_satellites(node)
        rows = []
        node_copy = None
        for system, selection in selections.items():
            if node_copy is None and selection["satellite_id"] is not None:
                node_copy = deepcopy(node)
            rows.append(self._system_row(node_copy, system, selection, demands, tables))
        return rows

    def record_step(self):
        """评估当前仿真秒并追加各节点的 CSV，由主流程负责推进时钟。

        输入：无显式参数，使用 self.helper.current_time，例如 25.0。返回：None。
        输出示例：System_Max_Rate/TTC_Station/TTC_Station_0.csv，当前秒追加四行。
        思路：按正式分配的查询条件获取只读表缓存，再逐节点计算并一次写完四行。
        """
        # 复用原有函数：get_required_link_types_for_bandwidth_allocation、
        # get_enabled_system_ids_for_bandwidth_allocation、load_system_link_parameter_tables。
        tables = {}
        required_links = self.helper.get_required_link_types_for_bandwidth_allocation()
        if required_links:
            tables = bandwidth.load_system_link_parameter_tables(
                project_root=self.project_root,
                required_system_ids=self.helper.get_enabled_system_ids_for_bandwidth_allocation(),
                required_link_types=required_links,
            )
        for kind, nodes in self.node_groups:
            for node_id, node in nodes.items():
                rows = self._node_rows(node, tables)
                path = self.output_dir / kind / f"{node_id}.csv"
                write_header = not path.exists()
                with path.open("a", encoding="utf-8-sig", newline="") as stream:
                    writer = csv.writer(stream)
                    if write_header:
                        writer.writerow(CSV_HEADER)
                    writer.writerows(rows)
