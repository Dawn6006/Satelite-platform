# -*- coding: utf-8 -*-
"""Evaluate business access links using only the satellites on the committed route."""

from __future__ import annotations

import math
from copy import deepcopy
from pathlib import Path

from Simulation_Analysis.algorithms import bandwidth_allocation as bandwidth
from Simulation_Analysis.models import channel
from Simulation_Analysis.utils.tool import calc_distance_m


ENDPOINT_ROLES = ("source", "target")
DIRECTIONS = ("uplink", "downlink")
ACCESS_NODE_TYPES = {"flying_terminal", "fixed_terminal", "ttc_station"}

DETAIL_FIELDS = (
    "time_index", "source_node_id", "target_node_id", "endpoint_role",
    "endpoint_node_id", "direction", "satellite_id", "system_id", "beam_id",
    "c_n0_db_hz", "max_information_rate_kbps", "modulation", "coding",
    "occupied_bandwidth_khz", "required_rate_kbps", "demand_satisfied",
    "budget_source", "status", "failure_reason",
)

STATUS_LABELS = {
    "ok": "成功",
    "route_failed": "选路失败",
    "not_applicable": "不适用",
    "no_uplink_rx_service_beam": "无可用上行波束",
    "no_downlink_tx_service_beam": "无可用下行波束",
    "budget_failed": "链路预算失败",
    "capacity_table_error": "能力表缺失或读取失败",
    "link_parameter_table_not_found": "能力表缺失",
    "link_parameter_sheet_not_found": "方向工作表缺失",
    "no_matching_modulation": "无匹配调制",
    "no_matching_coding": "无匹配编码",
    "eb_n0_below_demodulation_threshold": "无可解调档位",
    "rate_evaluation_failed": "速率评估失败",
}


def _failure(record, status, reason=None):
    record.update(status=status, failure_reason=str(reason) if reason is not None else status)


def _select_max_information_rate(rows, modulation, coding, c_n0_db_hz):
    """Choose the fastest decodable row under the configured modulation and coding."""
    for field, requested, reason in (
        ("modulation", modulation, bandwidth.NO_MATCHING_MODULATION),
        ("coding", coding, bandwidth.NO_MATCHING_CODING),
    ):
        if requested is not None:
            rows = [row for row in rows if row[field] == requested]
            if not rows:
                return None, reason

    decodable = (
        row for row in rows
        if bandwidth.calculate_eb_n0_db(c_n0_db_hz, row["information_rate_bps"])
        >= row["demodulation_threshold_db"]
    )
    best = max(decodable, key=lambda row: row["information_rate_bps"], default=None)
    return best, None if best is not None else bandwidth.EB_N0_BELOW_DEMODULATION_THRESHOLD


def _calculate_readonly_access_budget(helper, node, satellite, beam, direction, loss_db):
    # The directional commit already loaded the terminal parameters for this satellite.
    # Keep pointing changes and any local budget changes off the scene objects.
    node_copy = deepcopy(node)
    beam_copy = deepcopy(beam)
    downlink = direction == "downlink"
    helper.adjust_terminal_beam_pointing_before_snr(
        terminal=node_copy,
        satellite=satellite,
        beam=beam_copy,
        beam_type="service",
        beam_direction="tx" if downlink else "rx",
    )
    distance_m = calc_distance_m(node_copy.get_position(), satellite.get_position())
    calculate = (channel.calc_downlink_snr_detail_by_eirp_gt
                 if downlink else channel.calc_uplink_snr_detail_by_eirp_gt)
    return calculate(beam_copy, satellite, node_copy, distance_m, loss_db)["snr_db"]


class RouteAccessCapacityEvaluator:
    """Evaluate and cache capacity table lookups for one routing run."""

    def __init__(self):
        self.project_root = Path(__file__).resolve().parents[3]
        self._link_rows = {}

    def _get_link_rows(self, system_id, link_type):
        key = system_id, link_type
        if key not in self._link_rows:
            try:
                tables = bandwidth.load_system_link_parameter_tables(
                    project_root=self.project_root,
                    required_system_ids=(system_id,),
                    required_link_types=(link_type,),
                )
                rows, reason = bandwidth.get_link_parameter_rows(tables, system_id, link_type)
                self._link_rows[key] = rows, reason, reason
            except Exception as exc:
                # Table failures belong to the affected direction, not the committed route.
                self._link_rows[key] = None, "capacity_table_error", str(exc)
        return self._link_rows[key]

    def evaluate_selected_route_access_capacity(self, context, result):
        records = []
        for role in ENDPOINT_ROLES:
            for direction in DIRECTIONS:
                record = {
                    key: result.get(key)
                    for key in ("time_index", "source_node_id", "target_node_id")
                }
                record.update(
                    endpoint_role=role, direction=direction,
                    endpoint_node_id=result.get(f"{role}_node_id"),
                )
                self._evaluate_direction(context, result, record)
                records.append(record)
        return records

    def _evaluate_direction(self, context, result, record):
        role, direction = record["endpoint_role"], record["direction"]
        if not result.get("is_success"):
            _failure(record, "route_failed", result.get("reason"))
            return
        if (getattr(context, f"{role}_node_type") not in ACCESS_NODE_TYPES
                or result.get("direct_link_type") == "TTC_FLYING_DIRECT"):
            _failure(record, "not_applicable")
            return

        node = getattr(context, f"{role}_node")
        satellite_id = result.get(f"{role}_access_satellite_id")
        record["satellite_id"] = satellite_id
        formal_direction = (role, direction) in {("source", "uplink"), ("target", "downlink")}
        downlink = direction == "downlink"
        beam_suffix = "tx" if downlink else "rx"

        try:
            if not satellite_id:
                raise ValueError("selected_satellite_missing")
            satellite = context.helper.get_satellite_by_id(satellite_id)
            record["system_id"] = satellite.get_system_id()
            if formal_direction:
                record["beam_id"] = result.get(f"{role}_access_{beam_suffix}_beam_id")

            if formal_direction and context.routing_options.enable_snr:
                record["budget_source"] = "committed"
                c_n0 = result.get(f"{role}_access_snr_db")
            else:
                record["budget_source"] = (
                    "committed_beam_readonly" if formal_direction else "unreserved_beam_readonly"
                )
                if formal_direction:
                    get_beam = satellite.get_tx_beam if downlink else satellite.get_rx_beam
                    beam = get_beam(record["beam_id"])
                else:
                    beam = context.helper.get_routing_v1_directional_service_beam(
                        terminal=node, satellite=satellite, link_direction=direction,
                    )
                if beam is None:
                    _failure(record, f"no_{direction}_{beam_suffix}_service_beam")
                    return
                record["beam_id"] = beam.beam_id
                c_n0 = _calculate_readonly_access_budget(
                    context.helper, node, satellite, beam, direction,
                    context.snr_provider.additional_loss_db,
                )
            if c_n0 is None or not math.isfinite(c_n0):
                raise ValueError("missing_or_non_finite_c_n0")
            record["c_n0_db_hz"] = c_n0
        except Exception as exc:
            _failure(record, "budget_failed", exc)
            return

        link_type = f"service_{direction}"
        try:
            required_bps = node.get_required_rate_bps(link_type)
            record["required_rate_kbps"] = required_bps / 1000.0
            rows, status, reason = self._get_link_rows(record["system_id"], link_type)
            if status is not None:
                _failure(record, status, reason)
                return
            best, reason = _select_max_information_rate(
                rows, node.get_modulation(link_type), node.get_coding(link_type), c_n0,
            )
            if best is None:
                _failure(record, reason)
                return
            rate_bps = best["information_rate_bps"]
            record.update(
                status="ok",
                max_information_rate_kbps=rate_bps / 1000.0,
                modulation=best["modulation"],
                coding=best["coding"],
                occupied_bandwidth_khz=best["required_bandwidth_hz"] / 1000.0,
                demand_satisfied=rate_bps >= required_bps,
            )
        except Exception as exc:
            _failure(record, "rate_evaluation_failed", exc)
