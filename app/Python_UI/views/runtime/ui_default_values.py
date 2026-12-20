# -*- coding: utf-8 -*-
"""Build UI startup values from the current formal configuration files."""

from __future__ import annotations

from pathlib import Path
import types
from typing import Any, Dict

from .ui_config_generator import GROUND_STATION_ANTENNA_KEYS


def _load_module(path: Path, module_name: str):
    module = types.ModuleType(module_name)
    module.__file__ = str(path)
    source = path.read_text(encoding="utf-8")
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module


def _first_template(package: Dict[str, Any], group_key: str, beam_type: str) -> Dict[str, Any]:
    for template in package.get(group_key, {}).values():
        if template.get("beam_type") == beam_type:
            return template
    return {}


def _payload_count(package: Dict[str, Any], group_key: str, beam_type: str):
    payloads = package.get(group_key, {})
    if beam_type in payloads:
        return payloads[beam_type].get("count")
    counts = [
        payload.get("count")
        for key, payload in payloads.items()
        if key == beam_type or key.startswith(f"{beam_type}_")
    ]
    counts = [value for value in counts if value is not None]
    return sum(counts) if counts else None


def _hz_to_ghz(value):
    if value in (None, ""):
        return value
    try:
        return float(value) / 1_000_000_000.0
    except (TypeError, ValueError):
        return value


def _hz_to_mhz(value):
    if value in (None, ""):
        return value
    try:
        return float(value) / 1_000_000.0
    except (TypeError, ValueError):
        return value


def _beam_defaults(package: Dict[str, Any], prefix: str, beam_type: str) -> Dict[str, Any]:
    tx_template = _first_template(package, "tx_beam_template_configs", beam_type)
    rx_template = _first_template(package, "rx_beam_template_configs", beam_type)
    tx_antenna = tx_template.get("tx_antenna_model_config", {})
    rx_antenna = rx_template.get("rx_antenna_model_config", {})
    antenna = tx_antenna or rx_antenna
    pattern = antenna.get("pattern_params", {})

    return {
        f"{prefix}_tx_beam_count": _payload_count(package, "tx_beam_payload_config", beam_type),
        f"{prefix}_rx_beam_count": _payload_count(package, "rx_beam_payload_config", beam_type),
        f"{prefix}_uplink_carrier_frequency": _hz_to_ghz(rx_template.get("uplink_frequency_hz")),
        f"{prefix}_downlink_carrier_frequency": _hz_to_ghz(tx_template.get("downlink_frequency_hz")),
        f"{prefix}_uplink_bandwidth": _hz_to_mhz(rx_template.get("uplink_bandwidth_hz")),
        f"{prefix}_downlink_bandwidth": _hz_to_mhz(tx_template.get("downlink_bandwidth_hz")),
        f"{prefix}_max_eirp": tx_template.get("max_eirp_dbw"),
        f"{prefix}_max_gt": rx_template.get("max_g_over_t_db_per_k"),
        f"{prefix}_beam_width": tx_template.get("beamwidth_deg", rx_template.get("beamwidth_deg")),
        f"{prefix.replace('_beam', '_antenna')}_array_max_gain": antenna.get("peak_gain_db"),
        f"{prefix.replace('_beam', '_antenna')}_element_max_gain": pattern.get("element_max_gain_db"),
        f"{prefix.replace('_beam', '_antenna')}_pitch_3db_beamwidth": pattern.get(
            "vertical_3db_beamwidth_deg"
        ),
        f"{prefix.replace('_beam', '_antenna')}_azimuth_3db_beamwidth": pattern.get(
            "horizontal_3db_beamwidth_deg"
        ),
        f"{prefix.replace('_beam', '_antenna')}_horizontal_array_count": pattern.get("array_cols"),
        f"{prefix.replace('_beam', '_antenna')}_vertical_array_count": pattern.get("array_rows"),
        f"{prefix.replace('_beam', '_antenna')}_max_attenuation": pattern.get(
            "max_pattern_attenuation_db"
        ),
        f"{prefix.replace('_beam', '_antenna')}_sidelobe_limit": pattern.get(
            "vertical_sidelobe_attenuation_db"
        ),
    }


def _range_defaults(prefix: str, values) -> Dict[str, Any]:
    values = list(values or [])
    return {
        f"{prefix}_min": values[0] if len(values) > 0 else None,
        f"{prefix}_max": values[1] if len(values) > 1 else None,
    }


def _geo_defaults(system_config, analysis_package) -> Dict[str, Any]:
    satellite = system_config.get("satellite", {})
    satellite_sensor = system_config.get("satellite_sensor", {})
    ground_station = system_config.get("ground_station", {})
    longitudes = list(satellite.get("longitudes", []))
    satellite_count = satellite.get("count", 3 if satellite.get("enabled") else 0)
    if not satellite.get("enabled", True):
        satellite_count = 0

    defaults = {
        "geo_satellite_count": satellite_count,
        "geo_satellite1_longitude": longitudes[0] if len(longitudes) > 0 else None,
        "geo_satellite2_longitude": longitudes[1] if len(longitudes) > 1 else None,
        "geo_satellite3_longitude": longitudes[2] if len(longitudes) > 2 else None,
        "ground_station_count": ground_station.get("count"),
    }
    defaults.update(_range_defaults("ground_longitude_range", ground_station.get("lon_range")))
    defaults.update(_range_defaults("ground_latitude_range", ground_station.get("lat_range")))
    defaults.update(_beam_defaults(analysis_package, "business_beam", "service"))
    defaults.update(_beam_defaults(analysis_package, "signaling_beam", "signaling"))
    for prefix in ("business", "signaling"):
        defaults[f"{prefix}_beam_beam_scan_range"] = satellite_sensor.get("half_angle")
        defaults[f"{prefix}_antenna_beam_scan_range"] = satellite_sensor.get("half_angle")
    return defaults


def _leo_defaults(system_config, analysis_module) -> Dict[str, Any]:
    satellite = system_config.get("satellite", {})
    satellite_sensor = system_config.get("satellite_sensor", {})
    ground_station = system_config.get("ground_station", {})
    defaults = {
        "ground_station_count": ground_station.get("count"),
    }
    defaults.update(_range_defaults("ground_longitude_range", ground_station.get("lon_range")))
    defaults.update(_range_defaults("ground_latitude_range", ground_station.get("lat_range")))

    for orbit_prefix, formal_name, scenario_key in (
        ("polar", "XW_POLAR_LEO_CONFIG", "leo_polar"),
        ("tilted", "XW_TILTED_LEO_CONFIG", "leo_tilted"),
    ):
        orbit = satellite.get(scenario_key, {})
        orbit_sensor = satellite_sensor.get(scenario_key, satellite_sensor)
        package = getattr(analysis_module, formal_name)
        defaults.update(
            {
                f"{orbit_prefix}_orbit_plane_count": orbit.get("orbit_planes", package.get("plane_count")),
                f"{orbit_prefix}_satellite_count": orbit.get("sats_per_plane", package.get("sats_per_plane")),
                f"{orbit_prefix}_semi_major_axis": (
                    orbit.get("semi_major_axis") / 1000.0 if orbit.get("semi_major_axis") is not None else None
                ),
                f"{orbit_prefix}_eccentricity": orbit.get("eccentricity"),
                f"{orbit_prefix}_inclination": orbit.get("inclination"),
                f"{orbit_prefix}_phase_factor": orbit.get("phase_factor", package.get("phase_factor", 1.0)),
            }
        )
        defaults.update(_beam_defaults(package, f"{orbit_prefix}_business_beam", "service"))
        defaults.update(_beam_defaults(package, f"{orbit_prefix}_signaling_beam", "signaling"))
        for beam_kind in ("business", "signaling"):
            defaults[f"{orbit_prefix}_{beam_kind}_beam_beam_scan_range"] = orbit_sensor.get("half_angle")
            defaults[f"{orbit_prefix}_{beam_kind}_antenna_beam_scan_range"] = orbit_sensor.get("half_angle")
    return defaults


def _terminal_defaults(ground_facilities, analysis_module) -> Dict[str, Any]:
    mobile = ground_facilities.get("mobile_terminals", {})
    fixed = ground_facilities.get("fixed_terminals", {})
    ttc = ground_facilities.get("ttc_stations", {})
    start = mobile.get("start_position", {})
    target = mobile.get("target_position", {})
    defaults = {
        "fixed_terminal_count": fixed.get("count"),
        "flying_terminal_count": mobile.get("count"),
        "ttc_station_count": ttc.get(
            "count",
            analysis_module.ttc_station_type_configs["ttc_station_type_a"].get("station_count"),
        ),
        "flying_start_longitude": start.get("longitude_deg"),
        "flying_start_latitude": start.get("latitude_deg"),
        "flying_start_altitude": start.get("altitude_m"),
        "flying_target_longitude": target.get("longitude_deg"),
        "flying_target_latitude": target.get("latitude_deg"),
        "flying_target_altitude": target.get("altitude_m"),
        "flying_speed": mobile.get("flight_speed_m_s"),
        "flying_acceleration": mobile.get("acceleration_m_s2"),
    }
    defaults.update(_range_defaults("fixed_longitude_range", fixed.get("lon_range")))
    defaults.update(_range_defaults("fixed_latitude_range", fixed.get("lat_range")))

    antenna_configs = analysis_module.terminal_antenna_params_by_serving_system
    runtime_configs = analysis_module.terminal_runtime_params_by_serving_system
    system_codes = {1: "WB1", 2: "WB2", 3: "REL", 4: "XW"}
    # todo start: stk - 三类节点扫描范围分别读取场景默认值
    defaults["fixed_beam_scan_range"] = fixed.get("sensor", {}).get("half_angle")
    defaults["flying_beam_scan_range"] = mobile.get("sensor", {}).get("half_angle")
    defaults["ttc_beam_scan_range"] = ttc.get("sensor", {}).get("half_angle")
    beam_scan_range = defaults["flying_beam_scan_range"]
    # todo end: stk - 三类节点扫描范围分别读取场景默认值
    for system_number, system_code in system_codes.items():
        antenna = antenna_configs[system_code]
        pattern = antenna.get("pattern_params", {})
        runtime = runtime_configs.get(system_code, {})
        prefix = f"system{system_number}_antenna"
        defaults.update(
            {
                f"{prefix}_max_eirp": runtime.get("max_eirp_dbw"),
                f"{prefix}_max_gt": runtime.get("max_g_over_t_db_per_k"),
                # todo start: 四系统终端波束宽度界面默认值
                f"{prefix}_beam_width": 3.5,
                # todo end: 四系统终端波束宽度界面默认值
                f"{prefix}_array_max_gain": antenna.get("peak_gain_db"),
                f"{prefix}_element_max_gain": pattern.get("element_max_gain_db"),
                f"{prefix}_pitch_3db_beamwidth": pattern.get("vertical_3db_beamwidth_deg"),
                f"{prefix}_azimuth_3db_beamwidth": pattern.get("horizontal_3db_beamwidth_deg"),
                f"{prefix}_horizontal_array_count": pattern.get("array_cols"),
                f"{prefix}_vertical_array_count": pattern.get("array_rows"),
                f"{prefix}_max_attenuation": pattern.get("max_pattern_attenuation_db"),
                f"{prefix}_sidelobe_limit": pattern.get("vertical_sidelobe_attenuation_db"),
                f"{prefix}_beam_scan_range": beam_scan_range,
            }
        )
    return defaults


def load_ui_default_values(project_root: Path) -> Dict[str, Dict[str, Any]]:
    """Return raw widget-key defaults for the currently configured project."""
    scenario_module = _load_module(project_root / "Config" / "scenario_config.py", "ui_scenario_defaults")
    analysis_module = _load_module(project_root / "Config" / "analysis_config.py", "ui_analysis_defaults")
    systems = scenario_module.COMMUNICATION_SYSTEMS
    geo_packages = {
        "system1": analysis_module.WB1_GEO_CONFIG,
        "system2": analysis_module.WB2_GEO_CONFIG,
        "system3": analysis_module.REL_GEO_CONFIG,
    }
    defaults = {
        system_key: _geo_defaults(systems[f"System{system_key[-1]}"], package)
        for system_key, package in geo_packages.items()
    }
    for number in (1, 2, 3):
        satellite = systems[f"System{number}"].get("satellite", {})
        defaults[f"system{number}"]["geo_position_mode"] = (
            "import" if satellite.get("creation_mode") in {"ephemeris", "tle"}
            else "parameter"
        )
        for index, longitude in enumerate(satellite.get("longitudes", [])[:6], start=1):
            defaults[f"system{number}"][f"geo_satellite{index}_longitude"] = longitude
    defaults["system4"] = _leo_defaults(systems["System4"], analysis_module)
    defaults["terminal"] = _terminal_defaults(scenario_module.GROUND_FACILITIES, analysis_module)
    defaults["scenario"] = {
        "start_time": scenario_module.SCENARIO_CONFIG.get("start_time"),
        "stop_time": scenario_module.SCENARIO_CONFIG.get("stop_time"),
    }
    defaults["system_common"] = {
        "atmospheric_loss_edit": getattr(analysis_module, "default_atmospheric_loss_db", 0),
        "rain_attenuation_edit": getattr(analysis_module, "default_rain_attenuation_db", 0),
        "shadow_fading_edit": getattr(analysis_module, "default_shadow_fading_loss_db", 0),
        "scintillation_loss_edit": getattr(analysis_module, "default_scintillation_loss_db", 0),
    }
    ui_config_path = project_root / "Python_UI" / "ui_config" / "ui_config.py"
    if ui_config_path.is_file():
        try:
            ui_module = _load_module(ui_config_path, "ui_ground_antenna_defaults")
        except Exception as exc:
            print(f"[ui_defaults] 无法恢复地面站天线界面参数：{exc}")
        else:
            for number in range(1, 5):
                saved = getattr(ui_module, f"SYSTEM{number}_CONFIG", {})
                if isinstance(saved, dict):
                    defaults[f"system{number}"].update(
                        {key: saved[key] for key in GROUND_STATION_ANTENNA_KEYS if key in saved}
                    )
    return defaults
