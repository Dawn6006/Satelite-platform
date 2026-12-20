# -*- coding: utf-8 -*-
"""Map UI dictionaries into Config/analysis_config.py."""

from __future__ import annotations

import csv
# todo start: GEO抛物面天线半径联动校验
import math
# todo end: GEO抛物面天线半径联动校验
from copy import deepcopy

from .config_mapping_utils import (
    DeclarativeConfigMapper,
    ParameterMappingError,
    field,
)


def _parabolic_aperture_radius_m(width_deg, frequency_hz):
    width = float(width_deg)
    frequency = float(frequency_hz)
    if not all(math.isfinite(value) and value > 0.0 for value in (width, frequency)):
        raise ValueError("波束宽度和载波频率必须为有限正数。")
    # 与 GEO 天线一致，先由半功率波束宽度求口径直径，再除以 2。
    radius = 58.96 * 3.0e8 / (2.0 * frequency * width)
    if not math.isfinite(radius) or radius <= 0.0:
        raise ValueError("计算得到的天线半径必须为有限正数。")
    return radius


class AnalysisConfigMapper(DeclarativeConfigMapper):
    """
    Synchronize simulation-analysis values.

    The mapper only uses keys that already exist in ui_config.py, and writes
    them into existing analysis_config.py dictionaries.
    """

    CONFIG_RELATIVE_PATH = "Config/analysis_config.py"
    RESULT_PATH_KEY = "analysis_config_path"
    UI_MODULE_NAME = "analysis_ui_config_runtime"

    FIELD_MAPPINGS = (
        field(
            "SIMULATION_TIME_CONFIG.start_time",
            "simulation_start_time",
        ),
        field(
            "SIMULATION_TIME_CONFIG.stop_time",
            "simulation_end_time",
        ),
        field(
            "SYSTEM_COMMON_CONFIG.channel_propagation.atmospheric_loss_db",
            "default_atmospheric_loss_db",
            "float",
        ),
        field(
            "SYSTEM_COMMON_CONFIG.channel_propagation.rain_attenuation_db",
            "default_rain_attenuation_db",
            "float",
        ),
        field(
            "SYSTEM_COMMON_CONFIG.channel_propagation.shadow_fading_db",
            "default_shadow_fading_loss_db",
            "float",
        ),
        field(
            "SYSTEM_COMMON_CONFIG.channel_propagation.scintillation_loss_db",
            "default_scintillation_loss_db",
            "float",
        ),
        field(
            "SYSTEM_COMMON_CONFIG.attitude_tracking_error.tracking_accuracy_deg",
            "tracking_deviation_deg",
            "float",
        ),
        field(
            "SYSTEM_COMMON_CONFIG.attitude_tracking_error.attitude_control_deviation_deg",
            "attitude_deviation_deg",
            "float",
        ),
    )

    GEO_SYSTEM_PACKAGES = {
        "system1": "WB1_GEO_CONFIG",
        "system2": "WB2_GEO_CONFIG",
        "system3": "REL_GEO_CONFIG",
    }
    GROUND_STATION_PACKAGES = {
        "system1": "WB1_GROUND_STATION_CONFIG",
        "system2": "WB2_GROUND_STATION_CONFIG",
        "system3": "REL_GROUND_STATION_CONFIG",
        "system4": "XW_GROUND_STATION_CONFIG",
    }
    TERMINAL_SYSTEM_CODES = {
        "system1": "WB1",
        "system2": "WB2",
        "system3": "REL",
        "system4": "XW",
    }

    BEAM_VALUE_MAPPINGS = (
        ("uplink_carrier_frequency", "rx_beam_template_configs", "uplink_frequency_hz"),
        ("downlink_carrier_frequency", "tx_beam_template_configs", "downlink_frequency_hz"),
        ("uplink_bandwidth", "rx_beam_template_configs", "uplink_bandwidth_hz"),
        ("downlink_bandwidth", "tx_beam_template_configs", "downlink_bandwidth_hz"),
        ("max_eirp", "tx_beam_template_configs", "max_eirp_dbw"),
        ("max_gt", "rx_beam_template_configs", "max_g_over_t_db_per_k"),
        ("beam_width", "tx_beam_template_configs", "beamwidth_deg"),
        ("beam_width", "rx_beam_template_configs", "beamwidth_deg"),
    )
    SATELLITE_ANTENNA_PARAM_MAPPINGS = {
        "max_tx_gain": (
            ("tx_beam_template_configs", "tx_antenna_model_config", "peak_gain_db"),
        ),
        "max_rx_gain": (
            ("rx_beam_template_configs", "rx_antenna_model_config", "peak_gain_db"),
        ),
        "pitch_3db_beamwidth": (
            ("tx_beam_template_configs", "tx_antenna_model_config", "pattern_params", "vertical_3db_beamwidth_deg"),
            ("rx_beam_template_configs", "rx_antenna_model_config", "pattern_params", "vertical_3db_beamwidth_deg"),
        ),
        "azimuth_3db_beamwidth": (
            ("tx_beam_template_configs", "tx_antenna_model_config", "pattern_params", "horizontal_3db_beamwidth_deg"),
            ("rx_beam_template_configs", "rx_antenna_model_config", "pattern_params", "horizontal_3db_beamwidth_deg"),
        ),
        "horizontal_array_count": (
            ("tx_beam_template_configs", "tx_antenna_model_config", "pattern_params", "array_cols"),
            ("rx_beam_template_configs", "rx_antenna_model_config", "pattern_params", "array_cols"),
        ),
        "vertical_array_count": (
            ("tx_beam_template_configs", "tx_antenna_model_config", "pattern_params", "array_rows"),
            ("rx_beam_template_configs", "rx_antenna_model_config", "pattern_params", "array_rows"),
        ),
        "max_attenuation": (
            ("tx_beam_template_configs", "tx_antenna_model_config", "pattern_params", "max_pattern_attenuation_db"),
            ("rx_beam_template_configs", "rx_antenna_model_config", "pattern_params", "max_pattern_attenuation_db"),
        ),
        "sidelobe_limit": (
            ("tx_beam_template_configs", "tx_antenna_model_config", "pattern_params", "vertical_sidelobe_attenuation_db"),
            ("rx_beam_template_configs", "rx_antenna_model_config", "pattern_params", "vertical_sidelobe_attenuation_db"),
        ),
    }
    TERMINAL_ANTENNA_PARAM_MAPPINGS = {
        "array_max_gain_db": ("peak_gain_db",),
        "element_max_gain_db": ("pattern_params", "element_max_gain_db"),
        "pitch_3db_beamwidth_deg": ("pattern_params", "vertical_3db_beamwidth_deg"),
        "azimuth_3db_beamwidth_deg": ("pattern_params", "horizontal_3db_beamwidth_deg"),
        "horizontal_array_count": ("pattern_params", "array_cols"),
        "vertical_array_count": ("pattern_params", "array_rows"),
        "max_attenuation_db": ("pattern_params", "max_pattern_attenuation_db"),
        "sidelobe_limit_db": ("pattern_params", "vertical_sidelobe_attenuation_db"),
    }

    @staticmethod
    def _is_parameter_antenna_mode(mode):
        normalized = str(mode or "parameter").strip().lower()
        return normalized not in {"import", "file", "pattern"}

    LINK_QUALITY_RATE_MAPPINGS = (
        ("uplink_service_rate_bps", "uplink_service_modulation", "service_uplink"),
        ("downlink_service_rate_bps", "downlink_service_modulation", "service_downlink"),
        ("uplink_signaling_rate_bps", "uplink_signaling_modulation", "signaling_uplink"),
        ("downlink_signaling_rate_bps", "downlink_signaling_modulation", "signaling_downlink"),
    )

    def extend_updates(self, updates, ui_module, formal_module):
        """
        输入参数:
            updates: dict, 已准备写回 analysis_config.py 的变量表。
                示例: {"SITUATION_DISPLAY_CONFIG": {"node_type": "satellite"}}
            ui_module: module, 由 ui_config.py 加载出的模块对象。
                示例: ui_module.SYSTEM1_CONFIG
            formal_module: module, 由 Config/analysis_config.py 加载出的模块对象。
                示例: formal_module.WB1_GEO_CONFIG
        返回值:
            None。直接修改 updates。
        函数功能:
            将 GEO、LEO、终端及测控站数量和终端天线等 UI 已有字段传递到 analysis_config.py。
        实现思路:
            分三段调用系统1/2/3、系统4、终端配置映射；地面站、仿真时间、
            飞行终端位置、固定终端经纬度范围、波束扫描范围不参与映射。
        """
        self._map_geo_systems(updates, ui_module, formal_module)
        self._map_system4_leo(updates, ui_module, formal_module)
        self._map_terminal_config(updates, ui_module, formal_module)
        self._map_antenna_gain_modes(updates, ui_module, formal_module)
        self._map_link_quality_required_information_rate(updates, ui_module, formal_module)
        self._map_ground_station_config(updates, ui_module, formal_module)
        # todo start: 剩余服务时长切换 - 映射系统通用切换配置
        # 作用：只新增系统通用配置中的切换策略和切换门限映射，不改变其它配置映射逻辑。
        self._map_system_common_handover_config(updates, ui_module, formal_module)
        # todo end: 剩余服务时长切换 - 映射系统通用切换配置

    def _map_antenna_gain_modes(self, updates, ui_module, formal_module):
        satellite_rules = self._formal_copy(
            updates, formal_module, "satellite_antenna_gain_calculation_mode_rules"
        )
        terminal_rules = self._formal_copy(
            updates, formal_module, "terminal_antenna_gain_calculation_mode_by_serving_system"
        )
        satellite_changed = False
        terminal_changed = False
        systems = (
            ("SYSTEM1_CONFIG", "WB1", "geo", ""),
            ("SYSTEM2_CONFIG", "WB2", "geo", ""),
            ("SYSTEM3_CONFIG", "REL", "geo", ""),
            ("SYSTEM4_CONFIG", "XW", "Polar", "polar_"),
            ("SYSTEM4_CONFIG", "XW", "Tilted", "tilted_"),
        )
        for ui_name, system_id, subtype, prefix in systems:
            ui_config = getattr(ui_module, ui_name, {}) or {}
            for beam_prefix, beam_type in (("business", "service"), ("signaling", "signaling")):
                mode = ui_config.get(f"{prefix}{beam_prefix}_antenna_mode")
                if not mode:
                    continue
                gain_mode = "parameter" if self._is_parameter_antenna_mode(mode) else "pattern"
                for direction in ("downlink", "uplink"):
                    satellite_rules[(system_id, subtype, beam_type, direction)] = gain_mode
                satellite_changed = True

        antenna_systems = (getattr(ui_module, "TERMINAL_CONFIG", {}) or {}).get(
            "antenna_systems", {}
        )
        for system_key, system_id in self.TERMINAL_SYSTEM_CODES.items():
            mode = (antenna_systems.get(system_key, {}) or {}).get("mode")
            if mode:
                terminal_rules[system_id] = (
                    "parameter" if self._is_parameter_antenna_mode(mode) else "pattern"
                )
                terminal_changed = True

        if satellite_changed:
            updates["satellite_antenna_gain_calculation_mode_rules"] = satellite_rules
        if terminal_changed:
            updates["terminal_antenna_gain_calculation_mode_by_serving_system"] = terminal_rules

    # todo start: 剩余服务时长切换 - 系统通用切换参数映射
    # 作用：把系统通用配置页的切换策略和切换门限正式写入 analysis_config.py。
    @staticmethod
    def _normalize_handover_policy(strategy):
        strategy_text = str(strategy or "").strip()
        strategy_text_lower = strategy_text.lower()
        if "剩余" in strategy_text or "service_time" in strategy_text_lower:
            return "remaining_service_time"
        if "仰角" in strategy_text or "elevation" in strategy_text_lower:
            return "max_elevation"
        return "max_elevation"

    def _map_system_common_handover_config(self, updates, ui_module, formal_module):
        system_common_config = getattr(ui_module, "SYSTEM_COMMON_CONFIG", {}) or {}
        access_handover_config = system_common_config.get("access_handover", {}) or {}

        handover_policy = self._normalize_handover_policy(
            access_handover_config.get("strategy", "")
        )
        updates["handover_policy"] = handover_policy

        handover_threshold = access_handover_config.get("handover_threshold")
        if handover_threshold in ("", None):
            return

        if handover_policy == "remaining_service_time":
            handover_policy_params = self._formal_copy(
                updates,
                formal_module,
                "handover_policy_params",
            )
            remaining_service_time_params = handover_policy_params.setdefault(
                "remaining_service_time",
                {},
            )
            remaining_service_time_params["remaining_service_time_threshold_s"] = float(
                handover_threshold
            )
            updates["handover_policy_params"] = handover_policy_params
            return

        updates["min_elevation_deg"] = float(handover_threshold)
    # todo end: 剩余服务时长切换 - 系统通用切换参数映射

    def _map_link_quality_required_information_rate(self, updates, ui_module, formal_module):
        """
        输入参数:
            updates: dict, 已准备写回 analysis_config.py 的变量表。
                示例: {"DEFAULT_TERMINAL_BANDWIDTH_DEMAND_MAP": {"service_uplink": {...}}}
            ui_module: module, 由 ui_config.py 加载出的模块对象。
                示例: ui_module.LINK_QUALITY_CONFIG["required_information_rate"]
            formal_module: module, 由 Config/analysis_config.py 加载出的模块对象。
                示例: formal_module.DEFAULT_TERMINAL_BANDWIDTH_DEMAND_MAP
        返回值:
            None。直接修改 updates。
        函数功能:
            将链路质量评估中的终端所需信息速率、调制方式和编码方式映射到 analysis_config.py。
        实现思路:
            读取 LINK_QUALITY_CONFIG.required_information_rate；四个速率写入 required_rate_bps，
            四个调制方式拆分后分别写入 modulation 和 coding；显式空值会清除旧 MCS。
            同一组结果同时写入默认需求模板以及飞行终端、固定终端和测控站的实际类型配置。
        """
        ui_config = ui_module.LINK_QUALITY_CONFIG["required_information_rate"]
        demand_map = self._formal_copy(updates, formal_module, "DEFAULT_TERMINAL_BANDWIDTH_DEMAND_MAP")
        terminal_type_configs = {
            "flying_terminal_type_configs": self._formal_copy(
                updates,
                formal_module,
                "flying_terminal_type_configs",
            ),
            "fixed_terminal_type_configs": self._formal_copy(
                updates,
                formal_module,
                "fixed_terminal_type_configs",
            ),
            "ttc_station_type_configs": self._formal_copy(
                updates,
                formal_module,
                "ttc_station_type_configs",
            ),
        }
        terminal_bandwidth_demand_maps = []
        for type_config in terminal_type_configs["flying_terminal_type_configs"].values():
            terminal_bandwidth_demand_maps.append(type_config["bandwidth_demand_map"])
        for type_config in terminal_type_configs["fixed_terminal_type_configs"].values():
            terminal_bandwidth_demand_maps.append(type_config["bandwidth_demand_map"])
        for type_config in terminal_type_configs["ttc_station_type_configs"].values():
            terminal_bandwidth_demand_maps.append(
                type_config["satellite_link_template"]["bandwidth_demand_map"]
            )

        changed = False
        terminal_config_changed = False
        for rate_key, modulation_key, link_type in self.LINK_QUALITY_RATE_MAPPINGS:
            rate_changed = self._copy_number(
                ui_config,
                rate_key,
                demand_map[link_type],
                "required_rate_bps",
                source_path=f"LINK_QUALITY_CONFIG.required_information_rate.{rate_key}",
                target_path=f"DEFAULT_TERMINAL_BANDWIDTH_DEMAND_MAP.{link_type}.required_rate_bps",
            )
            changed |= rate_changed
            if rate_changed:
                required_rate_bps = demand_map[link_type]["required_rate_bps"]
                for terminal_demand_map in terminal_bandwidth_demand_maps:
                    terminal_demand_map[link_type]["required_rate_bps"] = required_rate_bps
                terminal_config_changed = True

            if modulation_key in ui_config:
                modulation = ui_config.get(modulation_key)
                if modulation in ("", None):
                    modulation_value, coding_value = None, None
                else:
                    modulation_value, coding_value = self._split_modulation_coding(modulation)
                demand_map[link_type]["modulation"] = modulation_value
                demand_map[link_type]["coding"] = coding_value
                for terminal_demand_map in terminal_bandwidth_demand_maps:
                    terminal_demand_map[link_type]["modulation"] = modulation_value
                    terminal_demand_map[link_type]["coding"] = coding_value
                changed = True
                terminal_config_changed = True

        if changed:
            updates["DEFAULT_TERMINAL_BANDWIDTH_DEMAND_MAP"] = demand_map
        if terminal_config_changed:
            updates.update(terminal_type_configs)

    def _split_modulation_coding(self, value):
        """
        输入参数:
            value: str, UI 下拉框保存的调制编码组合文本。
                示例: "BPSK，1/2LDPC" 或 "QPSK, 2/3LDPC"
        返回值:
            tuple。示例: ("BPSK", "1/2LDPC")
        函数功能:
            将界面中一个字段保存的调制方式和编码方式拆成 analysis_config.py 的两个字段值。
        实现思路:
            优先按中文逗号拆分，再按英文逗号拆分；没有编码分隔符时仅返回调制方式，编码返回 None。
        """
        text = str(value).strip()
        for separator in ("，", ","):
            if separator not in text:
                continue
            modulation, coding = text.split(separator, 1)
            return modulation.strip() or None, coding.strip() or None
        return text or None, None

    def _map_ground_station_config(self, updates, ui_module, formal_module):
        """同步地面站数量、链路参数、天线模式和默认模型口径。"""
        mode_rules_name = "ground_station_antenna_gain_calculation_mode_rules"
        mode_rules = None
        numeric_fields = {
            "ground_antenna_max_eirp": "max_eirp_dbw",
            "ground_antenna_max_gt": "max_g_over_t_db_per_k",
        }
        for system_key, package_name in self.GROUND_STATION_PACKAGES.items():
            ui_name = f"SYSTEM{system_key[-1]}_CONFIG"
            ui_config = getattr(ui_module, ui_name)
            package = self._formal_copy(updates, formal_module, package_name)
            changed = self._copy_number(
                ui_config,
                "ground_station_count",
                package,
                "station_count",
                integer=True,
                source_path=f"{ui_name}.ground_station_count",
                target_path=f"{package_name}.station_count",
            )
            for ui_key, formal_key in numeric_fields.items():
                if ui_key not in ui_config:
                    continue
                if ui_config[ui_key] is None:
                    package[formal_key] = None
                    changed = True
                    continue
                changed |= self._copy_number(
                    ui_config,
                    ui_key,
                    package,
                    formal_key,
                    source_path=f"{ui_name}.{ui_key}",
                    target_path=f"{package_name}.{formal_key}",
                )
            mode = ui_config.get("ground_antenna_mode")
            width = ui_config.get("ground_antenna_beam_width")
            if self._has_value(width) and self._is_parameter_antenna_mode(mode):
                changed |= self._map_ground_station_aperture(
                    updates, formal_module, system_key, package, width
                )
            if changed:
                updates[package_name] = package

            if mode:
                if mode_rules is None:
                    mode_rules = self._formal_copy(updates, formal_module, mode_rules_name)
                gain_mode = "parameter" if self._is_parameter_antenna_mode(mode) else "pattern"
                for direction in ("tx", "rx"):
                    mode_rules[(package["system_id"], direction)] = gain_mode
        if mode_rules is not None:
            updates[mode_rules_name] = mode_rules

    def _map_ground_station_aperture(self, updates, formal_module, system_key, package, width):
        if system_key in self.GEO_SYSTEM_PACKAGES:
            satellite = self._formal_copy(updates, formal_module, self.GEO_SYSTEM_PACKAGES[system_key])
            beam_ui_prefix = "business_beam"
        else:
            polar = self._formal_copy(updates, formal_module, "XW_POLAR_LEO_CONFIG")
            tilted = self._formal_copy(updates, formal_module, "XW_TILTED_LEO_CONFIG")
            # 系统4共用一套地面站天线，只启用倾斜轨时用其业务频率，其余用极轨频率。
            polar_enabled = polar["plane_count"] > 0 and polar["sats_per_plane"] > 0
            tilted_enabled = tilted["plane_count"] > 0 and tilted["sats_per_plane"] > 0
            if tilted_enabled and not polar_enabled:
                satellite, beam_ui_prefix = tilted, "tilted_business_beam"
            else:
                satellite, beam_ui_prefix = polar, "polar_business_beam"

        changed = False
        ui_name = f"SYSTEM{system_key[-1]}_CONFIG"
        for direction, satellite_direction, link in (("tx", "rx", "uplink"), ("rx", "tx", "downlink")):
            antenna_key = f"{direction}_antenna_model_config"
            antenna = package[antenna_key]
            if antenna.get("antenna_technology") != "parabolic":
                continue
            templates = satellite[f"{satellite_direction}_beam_template_configs"]
            try:
                service_beam = next(
                    (template for template in templates.values() if template.get("beam_type") == "service"),
                    None,
                )
                if service_beam is None:
                    raise ValueError("缺少用于计算地面站天线口径的卫星业务波束。")
                antenna["pattern_params"]["aperture_radius_m"] = _parabolic_aperture_radius_m(
                    width, service_beam[f"{link}_frequency_hz"]
                )
                changed = True
            except Exception as exc:
                raise ParameterMappingError(
                    (f"{ui_name}.ground_antenna_beam_width",
                     f"{ui_name}.{beam_ui_prefix}_{link}_carrier_frequency"),
                    f"{self.GROUND_STATION_PACKAGES[system_key]}.{antenna_key}.pattern_params.aperture_radius_m",
                    exc,
                ) from exc
        return changed

    def _map_geo_systems(self, updates, ui_module, formal_module):
        """
        输入参数:
            updates: dict, 待写回变量表。
                示例: {"WB1_GEO_CONFIG": {...}}
            ui_module: module, UI 配置模块。
                示例: ui_module.SYSTEM1_CONFIG = {"geo_satellite_count": 1}
            formal_module: module, 正式分析配置模块。
                示例: formal_module.WB1_GEO_CONFIG = {"geo_count": 3}
        返回值:
            None。直接修改 updates。
        函数功能:
            映射系统1/2/3的 GEO 数量、业务/信令波束参数、业务/信令天线参数。
        实现思路:
            逐个系统取 UI 字典，复制对应 GEO 配置包，非空 UI 值覆盖正式配置中的同语义字段。
        """
        for system_key, package_name in self.GEO_SYSTEM_PACKAGES.items():
            ui_root = f"SYSTEM{system_key[-1]}_CONFIG"
            ui_config = getattr(ui_module, ui_root)
            package = self._formal_copy(updates, formal_module, package_name)
            changed = False
            changed |= self._copy_number(
                ui_config,
                "geo_satellite_count",
                package,
                "geo_count",
                integer=True,
                source_path=f"SYSTEM{system_key[-1]}_CONFIG.geo_satellite_count",
                target_path=f"{package_name}.geo_count",
            )
            changed |= self._map_satellite_beam_group(
                ui_config, package, "business_beam", "service", ui_root, package_name
            )
            changed |= self._map_satellite_beam_group(
                ui_config, package, "signaling_beam", "signaling", ui_root, package_name
            )
            # todo start: 按映射后的HPBW和载波频率联动GEO抛物面天线半径
            for ui_kind, beam_type in (("business", "service"), ("signaling", "signaling")):
                if not self._is_parameter_antenna_mode(ui_config.get(f"{ui_kind}_antenna_mode", "default")):
                    continue
                for direction, frequency_key, frequency_suffix in (
                    ("tx", "downlink_frequency_hz", "downlink_carrier_frequency"),
                    ("rx", "uplink_frequency_hz", "uplink_carrier_frequency"),
                ):
                    for template_key, template in package[f"{direction}_beam_template_configs"].items():
                        antenna = template.get(f"{direction}_antenna_model_config", {})
                        if template.get("beam_type") != beam_type or antenna.get("antenna_technology") != "parabolic":
                            continue
                        target_path = (
                            f"{package_name}.{direction}_beam_template_configs.{template_key}."
                            f"{direction}_antenna_model_config.pattern_params.aperture_radius_m"
                        )
                        try:
                            antenna["pattern_params"]["aperture_radius_m"] = _parabolic_aperture_radius_m(
                                template["beamwidth_deg"], template[frequency_key]
                            )
                            changed = True
                        except Exception as exc:
                            raise ParameterMappingError(
                                (f"{ui_root}.{ui_kind}_beam_beam_width",
                                 f"{ui_root}.{ui_kind}_beam_{frequency_suffix}"),
                                target_path, exc,
                            ) from exc
            # todo end: 按映射后的HPBW和载波频率联动GEO抛物面天线半径
            if changed:
                updates[package_name] = package

    def _map_system4_leo(self, updates, ui_module, formal_module):
        """
        输入参数:
            updates: dict, 待写回变量表。
                示例: {"XW_POLAR_LEO_CONFIG": {...}}
            ui_module: module, UI 配置模块。
                示例: ui_module.SYSTEM4_CONFIG = {"polar_satellite_count": 10}
            formal_module: module, 正式分析配置模块。
                示例: formal_module.XW_POLAR_LEO_CONFIG = {"sats_per_plane": 10}
        返回值:
            None。直接修改 updates。
        函数功能:
            映射系统4 LEO 的轨道面数量、每轨卫星数量、业务/信令波束和天线参数。
        实现思路:
            将 UI 中 polar_* 字段写入 XW_POLAR_LEO_CONFIG 中已有的直接对应字段。
        """
        ui_config = ui_module.SYSTEM4_CONFIG
        polar_package = self._formal_copy(updates, formal_module, "XW_POLAR_LEO_CONFIG")
        polar_changed = self._map_leo_package(
            ui_config, polar_package, "polar", "XW_POLAR_LEO_CONFIG"
        )
        if polar_changed:
            updates["XW_POLAR_LEO_CONFIG"] = polar_package

        tilted_package = self._formal_copy(updates, formal_module, "XW_TILTED_LEO_CONFIG")
        tilted_changed = self._map_leo_package(
            ui_config, tilted_package, "tilted", "XW_TILTED_LEO_CONFIG"
        )
        if tilted_changed:
            updates["XW_TILTED_LEO_CONFIG"] = tilted_package

    def _map_leo_package(self, ui_config, package, orbit_prefix, package_name):
        """
        输入参数:
            ui_config: dict, 系统4 UI 配置字典。
                示例: {"tilted_orbit_plane_count": 6, "tilted_business_beam_tx_beam_count": 2}
            package: dict, analysis_config.py 中的 LEO 配置包。
                示例: {"plane_count": 6, "tx_beam_payload_config": {"service": {"count": 1}}}
            orbit_prefix: str, LEO 轨道类型前缀。
                示例: "polar"、"tilted"
        返回值:
            bool。示例: True 表示至少写入了一个 LEO 配置字段。
        函数功能:
            映射单个 LEO 配置包的轨道面数量、每轨卫星数量、业务/信令波束和天线参数。
        实现思路:
            根据 orbit_prefix 拼出 UI 字段名前缀，再复用卫星波束和卫星天线映射函数。
        """
        changed = False
        changed |= self._copy_number(
            ui_config,
            f"{orbit_prefix}_orbit_plane_count",
            package,
            "plane_count",
            integer=True,
            source_path=f"SYSTEM4_CONFIG.{orbit_prefix}_orbit_plane_count",
            target_path=f"XW_{orbit_prefix.upper()}_LEO_CONFIG.plane_count",
        )
        changed |= self._copy_number(
            ui_config,
            f"{orbit_prefix}_satellite_count",
            package,
            "sats_per_plane",
            integer=True,
            source_path=f"SYSTEM4_CONFIG.{orbit_prefix}_satellite_count",
            target_path=f"XW_{orbit_prefix.upper()}_LEO_CONFIG.sats_per_plane",
        )
        changed |= self._map_satellite_beam_group(
            ui_config,
            package,
            f"{orbit_prefix}_business_beam",
            "service",
            "SYSTEM4_CONFIG",
            package_name,
        )
        changed |= self._map_satellite_beam_group(
            ui_config,
            package,
            f"{orbit_prefix}_signaling_beam",
            "signaling",
            "SYSTEM4_CONFIG",
            package_name,
        )
        changed |= self._map_leo_array_params_by_beam_width(
            ui_config, package, orbit_prefix, package_name,
        )
        return changed

    def _map_leo_array_params_by_beam_width(self, ui_config, package, orbit_prefix, package_name):
        """Map default LEO antenna width to array gain and element counts."""
        changed = False
        for ui_kind, beam_type in (("business", "service"), ("signaling", "signaling")):
            prefix = f"{orbit_prefix}_{ui_kind}"
            mode = ui_config.get(f"{prefix}_antenna_mode", "default")
            if not self._is_parameter_antenna_mode(mode):
                continue
            source_key = f"{prefix}_beam_beam_width"
            try:
                width = self._to_float(ui_config.get(source_key))
                if width is None:
                    continue
                if not 0.0 < width < float("inf"):
                    raise ValueError("Beam width must be finite and greater than zero.")
                table_path = (
                    self.project_root / "Input_Files"
                    / "PhasedArrayAntenna_Beamwidth_ElementCount_MaxArrayGain"
                    / "PhasedArrayAntenna_Beamwidth_ElementCount_MaxArrayGain.csv"
                )
                with table_path.open("r", encoding="gbk", newline="") as stream:
                    rows = list(csv.DictReader(stream))
                if not rows:
                    raise ValueError("Phased-array antenna table is empty.")
                selected = min(rows, key=lambda row: abs(float(row["3dB宽度"]) - width))
                values = (
                    (("peak_gain_db",), float(selected["最大阵列增益"])),
                    (("pattern_params", "array_rows"), int(selected["纵列阵元数量"])),
                    (("pattern_params", "array_cols"), int(selected["横排阵元数量"])),
                )
                for direction in ("tx", "rx"):
                    for path, value in values:
                        changed |= self._set_for_templates(
                            package, f"{direction}_beam_template_configs", beam_type,
                            (f"{direction}_antenna_model_config", *path), value,
                        )
            except ParameterMappingError:
                raise
            except Exception as exc:
                raise ParameterMappingError(
                    (f"SYSTEM4_CONFIG.{source_key}",), package_name, exc,
                ) from exc
        return changed

    def _map_terminal_config(self, updates, ui_module, formal_module):
        """
        输入参数:
            updates: dict, 待写回变量表。
                示例: {"flying_terminal_type_configs": {...}}
            ui_module: module, UI 配置模块。
                示例: ui_module.TERMINAL_CONFIG["mobile_terminals"]["count"] = 5
            formal_module: module, 正式分析配置模块。
                示例: formal_module.terminal_antenna_params_by_serving_system["WB1"]
        返回值:
            None。直接修改 updates。
        函数功能:
            映射飞行终端数量、固定终端数量、测控站数量、各系统终端天线参数和终端运行期 EIRP/G/T。
        实现思路:
            只读取 TERMINAL_CONFIG 中已有的 count 与 antenna_systems 字段；
            位置字段和 beam_scan_range_deg 不参与映射。
        """
        ui_config = ui_module.TERMINAL_CONFIG
        flying_types = self._formal_copy(updates, formal_module, "flying_terminal_type_configs")
        fixed_types = self._formal_copy(updates, formal_module, "fixed_terminal_type_configs")
        ttc_types = self._formal_copy(updates, formal_module, "ttc_station_type_configs")
        antenna_params = self._formal_copy(updates, formal_module, "terminal_antenna_params_by_serving_system")
        runtime_params = self._formal_copy(updates, formal_module, "terminal_runtime_params_by_serving_system")

        flying_changed = self._copy_number(
            ui_config["mobile_terminals"],
            "count",
            flying_types["aircraft_type_a"],
            "terminal_count",
            integer=True,
            source_path="TERMINAL_CONFIG.mobile_terminals.count",
            target_path="flying_terminal_type_configs.aircraft_type_a.terminal_count",
        )
        fixed_changed = self._copy_number(
            ui_config["fixed_terminals"],
            "count",
            fixed_types["ground_user_type_a"],
            "terminal_count",
            integer=True,
            source_path="TERMINAL_CONFIG.fixed_terminals.count",
            target_path="fixed_terminal_type_configs.ground_user_type_a.terminal_count",
        )
        ttc_changed = self._copy_number(
            ui_config["ttc_stations"],
            "count",
            ttc_types["ttc_station_type_a"],
            "station_count",
            integer=True,
            source_path="TERMINAL_CONFIG.ttc_stations.count",
            target_path="ttc_station_type_configs.ttc_station_type_a.station_count",
        )
        antenna_changed = False
        runtime_changed = False
        for system_key, system_code in self.TERMINAL_SYSTEM_CODES.items():
            system_config = ui_config["antenna_systems"][system_key]
            source_root = f"TERMINAL_CONFIG.antenna_systems.{system_key}"
            # todo start: 四系统终端波束宽度查表映射
            antenna_changed |= self._map_terminal_array_params_by_beam_width(
                system_config,
                antenna_params[system_code],
                source_root,
                f"terminal_antenna_params_by_serving_system.{system_code}",
            )
            # todo end: 四系统终端波束宽度查表映射
            runtime_changed |= self._map_terminal_runtime_params(
                system_config,
                runtime_params[system_code],
                source_root,
                f"terminal_runtime_params_by_serving_system.{system_code}",
            )

        if flying_changed:
            updates["flying_terminal_type_configs"] = flying_types
        if fixed_changed:
            updates["fixed_terminal_type_configs"] = fixed_types
        if ttc_changed:
            updates["ttc_station_type_configs"] = ttc_types
        if antenna_changed:
            updates["terminal_antenna_params_by_serving_system"] = antenna_params
        if runtime_changed:
            updates["terminal_runtime_params_by_serving_system"] = runtime_params

    def _map_satellite_beam_group(
        self,
        ui_config,
        package,
        ui_prefix,
        beam_type,
        source_root="",
        target_root="",
    ):
        """
        输入参数:
            ui_config: dict, 单个系统的 UI 字典。
                示例: {"business_beam_tx_beam_count": 2, "business_beam_max_eirp": 46}
            package: dict, analysis_config.py 中的卫星系统包。
                示例: {"tx_beam_payload_config": {"service": {"count": 1}}}
            ui_prefix: str, UI 字段前缀。
                示例: "business_beam"、"polar_signaling_beam"
            beam_type: str, 正式配置中的波束类型。
                示例: "service"、"signaling"
        返回值:
            bool。示例: True 表示至少写入了一个字段，False 表示没有写入。
        函数功能:
            映射发射/接收波束数量、频率、带宽、EIRP、G/T、波束宽度。
        实现思路:
            数量写入 payload_config；其他数值按 BEAM_VALUE_MAPPINGS 写入对应 Tx/Rx 模板。
        """
        changed = False
        tx_count_key = f"{ui_prefix}_tx_beam_count"
        rx_count_key = f"{ui_prefix}_rx_beam_count"
        changed |= self._copy_payload_count(
            ui_config,
            tx_count_key,
            package,
            "tx_beam_payload_config",
            beam_type,
            source_path=f"{source_root}.{tx_count_key}" if source_root else tx_count_key,
            target_path=(
                f"{target_root}.tx_beam_payload_config.{beam_type}.count"
                if target_root
                else f"tx_beam_payload_config.{beam_type}.count"
            ),
        )
        changed |= self._copy_payload_count(
            ui_config,
            rx_count_key,
            package,
            "rx_beam_payload_config",
            beam_type,
            source_path=f"{source_root}.{rx_count_key}" if source_root else rx_count_key,
            target_path=(
                f"{target_root}.rx_beam_payload_config.{beam_type}.count"
                if target_root
                else f"rx_beam_payload_config.{beam_type}.count"
            ),
        )
        for ui_suffix, template_group_key, target_key in self.BEAM_VALUE_MAPPINGS:
            ui_key = f"{ui_prefix}_{ui_suffix}"
            source_path = f"{source_root}.{ui_key}" if source_root else ui_key
            target_path = ".".join(
                part
                for part in (target_root, template_group_key, beam_type, target_key)
                if part
            )
            try:
                value = self._to_float(ui_config.get(ui_key))
                if value is not None:
                    changed |= self._set_for_templates(
                        package,
                        template_group_key,
                        beam_type,
                        (target_key,),
                        value,
                    )
            except ParameterMappingError:
                raise
            except Exception as exc:
                raise ParameterMappingError((source_path,), target_path, exc) from exc
        return changed

    def _map_satellite_antenna_group(
        self,
        ui_config,
        package,
        ui_prefix,
        beam_type,
        source_root="",
        target_root="",
    ):
        """
        输入参数:
            ui_config: dict, 单个系统的 UI 字典。
                示例: {"business_antenna_max_tx_gain": 26, "business_antenna_vertical_array_count": 20}
            package: dict, analysis_config.py 中的卫星系统包。
                示例: {"tx_beam_template_configs": {"service_tx_beam": {...}}}
            ui_prefix: str, UI 天线字段前缀。
                示例: "business_antenna"、"polar_business_antenna"
            beam_type: str, 正式配置中的波束类型。
                示例: "service"、"signaling"
        返回值:
            bool。示例: True 表示至少写入了一个天线参数。
        函数功能:
            映射卫星侧 Tx/Rx 天线增益和 pattern_params 中的阵列参数。
        实现思路:
            每个 UI 字段对应一个或多个模板路径，非空值直接写入这些路径。
        """
        if not self._is_parameter_antenna_mode(ui_config.get(f"{ui_prefix}_mode", "parameter")):
            return False

        changed = False
        for ui_suffix, target_paths in self.SATELLITE_ANTENNA_PARAM_MAPPINGS.items():
            ui_key = f"{ui_prefix}_{ui_suffix}"
            source_path = f"{source_root}.{ui_key}" if source_root else ui_key
            try:
                value = self._to_float(ui_config.get(ui_key))
                if value is None:
                    continue
                if ui_suffix in {"horizontal_array_count", "vertical_array_count"}:
                    value = int(value)
                for target_path in target_paths:
                    changed |= self._set_for_templates(
                        package,
                        target_path[0],
                        beam_type,
                        target_path[1:],
                        value,
                    )
            except ParameterMappingError:
                raise
            except Exception as exc:
                target_text = "、".join(
                    ".".join(part for part in (target_root, *path) if part)
                    for path in target_paths
                )
                raise ParameterMappingError((source_path,), target_text, exc) from exc
        return changed

    def _map_terminal_antenna_params(
        self,
        ui_config,
        target_config,
        source_root="",
        target_root="",
    ):
        """
        输入参数:
            ui_config: dict, 单个系统的终端天线 UI 字典。
                示例: {"array_max_gain_db": 33.2, "horizontal_array_count": 28}
            target_config: dict, terminal_antenna_params_by_serving_system 中的单系统配置。
                示例: {"peak_gain_db": 33.2, "pattern_params": {"array_cols": 28}}
        返回值:
            bool。示例: True 表示至少写入了一个终端天线参数。
        函数功能:
            映射终端天线阵列增益、阵元增益、3dB 波束宽度、阵元数量和旁瓣参数。
        实现思路:
            按 TERMINAL_ANTENNA_PARAM_MAPPINGS 将 UI 字段写入已有目标路径。
        """
        if not self._is_parameter_antenna_mode(ui_config.get("mode", "parameter")):
            return False

        changed = False
        for ui_key, target_path in self.TERMINAL_ANTENNA_PARAM_MAPPINGS.items():
            try:
                value = self._to_float(ui_config.get(ui_key))
                if value is None:
                    continue
                if ui_key in {"horizontal_array_count", "vertical_array_count"}:
                    value = int(value)
                self._set_path(target_config, target_path, value)
                changed = True
            except ParameterMappingError:
                raise
            except Exception as exc:
                source_path = f"{source_root}.{ui_key}" if source_root else ui_key
                formal_path = ".".join(
                    part
                    for part in (target_root, *target_path)
                    if part
                )
                raise ParameterMappingError((source_path,), formal_path, exc) from exc
        return changed

    def _map_terminal_array_params_by_beam_width(
        self,
        ui_config,
        target_config,
        source_root="",
        target_root="",
    ):
        """
        输入参数:
            ui_config: dict，单个系统的终端波束 UI 字典。
                示例: {"beam_width_deg": 3.5}
            target_config: dict，单个系统的终端天线配置。
                示例: {"peak_gain_db": 34.5, "pattern_params": {"array_rows": 30, "array_cols": 30}}
            source_root: str，UI 参数路径前缀。
                示例: "TERMINAL_CONFIG.antenna_systems.system1"
            target_root: str，分析配置路径前缀。
                示例: "terminal_antenna_params_by_serving_system.WB1"
        返回值:
            bool。示例: True 表示已依据查表结果更新阵元数量和最大阵列增益。
        函数功能:
            根据界面 3 dB 波束宽度，在相控阵天线参数表中选择最接近的行，更新最大阵列增益、纵列阵元数量和横排阵元数量。
        实现思路:
            使用 GBK 编码读取 CSV，按 |表内3dB宽度 - 界面波束宽度| 取最小值；仅写 peak_gain_db、array_rows、array_cols，保持两项 3 dB 宽度固定为 80 度。
        """
        source_path = f"{source_root}.beam_width_deg" if source_root else "beam_width_deg"
        target_path = f"{target_root}.peak_gain_db" if target_root else "peak_gain_db"
        try:
            beam_width_deg = self._to_float(ui_config.get("beam_width_deg"))
            if beam_width_deg is None:
                return False
            if beam_width_deg <= 0.0:
                raise ValueError("beam_width_deg must be greater than 0.")
            table_path = (
                self.project_root
                / "Input_Files"
                / "PhasedArrayAntenna_Beamwidth_ElementCount_MaxArrayGain"
                / "PhasedArrayAntenna_Beamwidth_ElementCount_MaxArrayGain.csv"
            )
            with table_path.open("r", encoding="gbk", newline="") as table_file:
                table_rows = list(csv.DictReader(table_file))
            if not table_rows:
                raise ValueError("Phased-array antenna beamwidth table is empty.")
            selected_row = min(
                table_rows,
                key=lambda row: abs(float(row["3dB宽度"]) - beam_width_deg),
            )
            # todo start: 峰值增益等于查表阵列增益加本系统阵元最大增益
            target_config["peak_gain_db"] = (
                float(selected_row["最大阵列增益"])
                + float(target_config["pattern_params"]["element_max_gain_db"])
            )
            # todo end: 峰值增益等于查表阵列增益加本系统阵元最大增益
            target_config["pattern_params"]["array_rows"] = int(selected_row["纵列阵元数量"])
            target_config["pattern_params"]["array_cols"] = int(selected_row["横排阵元数量"])
            return True
        except ParameterMappingError:
            raise
        except Exception as exc:
            raise ParameterMappingError((source_path,), target_path, exc) from exc

    def _map_terminal_runtime_params(
        self,
        ui_config,
        target_config,
        source_root="",
        target_root="",
    ):
        """
        输入参数:
            ui_config: dict, 单个系统的终端天线 UI 字典。
                示例: {"max_eirp_dbw": 35.8, "max_gt_db_k": 8.7}
            target_config: dict, terminal_runtime_params_by_serving_system 中的单系统配置。
                示例: {"max_eirp_dbw": 35.8, "max_g_over_t_db_per_k": 8.7}
        返回值:
            bool。示例: True 表示至少写入了 EIRP 或 G/T。
        函数功能:
            映射终端运行期最大 EIRP 和最大 G/T。
        实现思路:
            UI 的 max_gt_db_k 写入正式配置的 max_g_over_t_db_per_k，其余字段同名写入。
        """
        changed = False
        changed |= self._copy_number(
            ui_config,
            "max_eirp_dbw",
            target_config,
            "max_eirp_dbw",
            source_path=f"{source_root}.max_eirp_dbw" if source_root else "max_eirp_dbw",
            target_path=f"{target_root}.max_eirp_dbw" if target_root else "max_eirp_dbw",
        )
        changed |= self._copy_number(
            ui_config,
            "max_gt_db_k",
            target_config,
            "max_g_over_t_db_per_k",
            source_path=f"{source_root}.max_gt_db_k" if source_root else "max_gt_db_k",
            target_path=(
                f"{target_root}.max_g_over_t_db_per_k"
                if target_root
                else "max_g_over_t_db_per_k"
            ),
        )
        return changed

    def _copy_payload_count(
        self,
        ui_config,
        ui_key,
        package,
        payload_config_key,
        beam_type,
        source_path=None,
        target_path=None,
    ):
        """
        输入参数:
            ui_config: dict, 单个系统 UI 字典。
                示例: {"business_beam_tx_beam_count": 2}
            ui_key: str, UI 数量字段名。
                示例: "business_beam_tx_beam_count"
            package: dict, 卫星系统包。
                示例: {"tx_beam_payload_config": {"service": {"count": 1}}}
            payload_config_key: str, payload 配置名称。
                示例: "tx_beam_payload_config"
            beam_type: str, 波束类型。
                示例: "service"
        返回值:
            bool。示例: True 表示 count 被更新。
        函数功能:
            将 UI 中的波束数量写入正式配置的 payload count。
        实现思路:
            读取 UI 数字，非空时转为 int，然后写入 package[payload_config_key][beam_type]["count"]。
        """
        target_path = target_path or f"{payload_config_key}.{beam_type}.count"
        try:
            value = self._to_int(ui_config.get(ui_key))
            if value is None:
                return False
            payload_configs = package[payload_config_key]
            matching_keys = [beam_type] if beam_type in payload_configs else [
                key for key in payload_configs if key.startswith(f"{beam_type}_")
            ]
            if not matching_keys:
                return False
            # The UI shows the combined count of both WB1 signaling groups.
            if (
                package.get("system_id") == "WB1"
                and beam_type == "signaling"
                and set(matching_keys) == {
                    "signaling_fixed_subsatellite",
                    "signaling_terminal_tracking",
                }
            ):
                tracking_count = min(
                    value, payload_configs["signaling_terminal_tracking"]["count"]
                )
                payload_configs["signaling_terminal_tracking"]["count"] = tracking_count
                payload_configs["signaling_fixed_subsatellite"]["count"] = value - tracking_count
                return True
            for key in matching_keys:
                payload_configs[key]["count"] = value
            return True
        except ParameterMappingError:
            raise
        except Exception as exc:
            raise ParameterMappingError((source_path or ui_key,), target_path, exc) from exc

    def _copy_number(
        self,
        source,
        source_key,
        target,
        target_key,
        integer=False,
        source_path=None,
        target_path=None,
    ):
        """
        输入参数:
            source: dict, 来源字典。
                示例: {"geo_satellite_count": "3"}
            source_key: str, 来源字段名。
                示例: "geo_satellite_count"
            target: dict, 目标字典。
                示例: {"geo_count": 1}
            target_key: str, 目标字段名。
                示例: "geo_count"
            integer: bool, 是否按整数写入。
                示例: True
        返回值:
            bool。示例: True 表示目标值被更新。
        函数功能:
            将一个 UI 数值写入一个正式配置数值字段。
        实现思路:
            空值不写；integer=True 时转 int，否则转 float。
        """
        try:
            value = self._to_int(source.get(source_key)) if integer else self._to_float(source.get(source_key))
            if value is None:
                return False
            target[target_key] = value
            return True
        except ParameterMappingError:
            raise
        except Exception as exc:
            raise ParameterMappingError(
                (source_path or source_key,),
                target_path or target_key,
                exc,
            ) from exc

    def _set_for_templates(self, package, template_group_key, beam_type, relative_path, value):
        """
        输入参数:
            package: dict, 卫星系统包。
                示例: {"tx_beam_template_configs": {"service_tx_beam": {"beam_type": "service"}}}
            template_group_key: str, 模板组字段名。
                示例: "tx_beam_template_configs"
            beam_type: str, 需要写入的波束类型。
                示例: "service"
            relative_path: tuple, 模板内目标路径。
                示例: ("tx_antenna_model_config", "peak_gain_db")
            value: Any, 写入值。
                示例: 26.02
        返回值:
            bool。示例: True 表示至少有一个模板被写入。
        函数功能:
            将同一个值写入指定 Tx/Rx 模板组中同一 beam_type 的所有模板。
        实现思路:
            遍历模板组，按 template["beam_type"] 过滤，再调用 _set_path 写入。
        """
        changed = False
        for template in package[template_group_key].values():
            if template["beam_type"] == beam_type:
                self._set_path(template, relative_path, value)
                changed = True
        return changed

    def _set_path(self, target, path, value):
        """
        输入参数:
            target: dict, 目标字典。
                示例: {"pattern_params": {"array_rows": 20}}
            path: tuple, 目标路径。
                示例: ("pattern_params", "array_rows")
            value: Any, 写入值。
                示例: 30
        返回值:
            None。
        函数功能:
            按路径写入嵌套字典。
        实现思路:
            顺着 path 的前 N-1 段向下取字典，最后一段直接赋值。
        """
        cursor = target
        for key in path[:-1]:
            cursor = cursor[key]
        cursor[path[-1]] = value

    @staticmethod
    def _formal_copy(updates, formal_module, name):
        """
        输入参数:
            updates: dict, 已准备写回的变量表。
                示例: {"WB1_GEO_CONFIG": {...}}
            formal_module: module, 正式分析配置模块。
                示例: formal_module.WB1_GEO_CONFIG
            name: str, 变量名。
                示例: "WB1_GEO_CONFIG"
        返回值:
            Any。示例: {"geo_count": 3, "tx_beam_payload_config": {...}}
        函数功能:
            取得一个正式配置变量的可修改副本。
        实现思路:
            如果 updates 中已有该变量，复制 updates 中的值；否则复制 formal_module 中的原值。
        """
        return deepcopy(updates[name] if name in updates else getattr(formal_module, name))
