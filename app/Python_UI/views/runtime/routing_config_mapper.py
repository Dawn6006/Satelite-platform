# -*- coding: utf-8 -*-
"""Map end-to-end UI parameters into routing_v1/routing_config.py."""

from __future__ import annotations

from typing import Any, Dict

from .config_mapping_utils import DeclarativeConfigMapper, field


class RoutingConfigMapper(DeclarativeConfigMapper):
    """Synchronize end-to-end routing parameters into the routing config."""

    CONFIG_RELATIVE_PATH = "Simulation_Analysis/algorithms/routing_v1/routing_config.py"
    RESULT_PATH_KEY = "routing_config_path"
    UI_MODULE_NAME = "routing_ui_config_runtime"

    FIELD_MAPPINGS = (
        field("END_TO_END_PERFORMANCE_CONFIG.nodes.sender_node_id", "SOURCE_NODE_ID"),
        field("END_TO_END_PERFORMANCE_CONFIG.nodes.sender_node_type", "SOURCE_NODE_TYPE"),
        field("END_TO_END_PERFORMANCE_CONFIG.nodes.receiver_node_id", "TARGET_NODE_ID"),
        field("END_TO_END_PERFORMANCE_CONFIG.nodes.receiver_node_type", "TARGET_NODE_TYPE"),
        field(
            "END_TO_END_PERFORMANCE_CONFIG.path_selection_strategy.max_isl_hops",
            "MAX_ISL_HOPS",
            "required_non_negative_int",
        ),
        field(
            "END_TO_END_PERFORMANCE_CONFIG.path_selection_strategy.delay_weight",
            "W_DELAY",
            "required_non_negative_float",
        ),
        field(
            "END_TO_END_PERFORMANCE_CONFIG.path_selection_strategy.snr_weight",
            "W_SNR",
            "required_non_negative_float",
        ),
        field(
            "END_TO_END_PERFORMANCE_CONFIG.path_selection_strategy.elevation_weight",
            "W_ELEVATION",
            "required_non_negative_float",
        ),
    )

    @classmethod
    def _required_non_negative_int(cls, value: Any) -> int:
        if not cls._has_value(value):
            raise ValueError("星间最大跳数不能为空。")
        try:
            number = cls._to_int(value)
        except ValueError as exc:
            raise ValueError(f"星间最大跳数必须是整数，当前值为{value!r}。") from exc
        if number is None:
            raise ValueError("星间最大跳数不能为空。")
        if number < 0:
            raise ValueError("星间最大跳数不能为负数。")
        return number

    @classmethod
    def _required_non_negative_float(cls, value: Any) -> float:
        if not cls._has_value(value):
            raise ValueError("路径选择策略权重不能为空。")
        number = cls._to_float(value)
        if number is None:
            raise ValueError("路径选择策略权重不能为空。")
        if number < 0:
            raise ValueError("路径选择策略权重不能为负数。")
        return number

    def validate_updates(self, updates: Dict[str, Any], ui_module: Any, formal_module: Any) -> None:
        source_node_type = str(updates.get("SOURCE_NODE_TYPE") or "").strip()
        target_node_type = str(updates.get("TARGET_NODE_TYPE") or "").strip()
        if source_node_type == "ground_station" and target_node_type == "ground_station":
            raise ValueError("不支持发送节点和接收节点均为地面站。")

        weights = [
            updates.get("W_DELAY"),
            updates.get("W_SNR"),
            updates.get("W_ELEVATION"),
        ]
        if any(weight is None for weight in weights):
            return
        total = sum(float(weight) for weight in weights)
        if abs(total - 1.0) > 1e-6:
            raise ValueError(
                "路径选择策略中传输时延权重、SNR权重、仰角权重之和必须等于1，"
                f"当前为{total:g}。"
            )
