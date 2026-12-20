import argparse
import csv
import math
import os
import re
import shutil
import time
from collections.abc import Iterable as IterableABC
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from comtypes.client import CreateObject, GetActiveObject, GetBestInterface
from comtypes.gen import STKObjects


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCENARIOS_DIR = PROJECT_ROOT / "Scenario_Create" / "scenarios"
OUTPUT_ROOT = PROJECT_ROOT / "Output_Files" / "Position"
FLYING_TERMINAL_TRAJECTORY_INPUT_DIR = (
    PROJECT_ROOT / "Input_Files" / "Terminal" / "Flying_Terminal" / "Trajectory"
)

USER_CONSTELLATION_NAME = "Ground_Facility_Constellation"
SATELLITE_CONSTELLATION_NAME = "Satellite_Constellation"

GROUND_OBJECT_PREFIX_LIST = ["User", "GroundStation", "Fixed_Terminal", "TTC_Station", "Aircraft", "Flying_Terminal"]
GROUND_OBJECT_CLASS_NAME_LIST = ["Facility", "Aircraft"]
SATELLITE_PREFIX_LIST = ["LEO_Tilted", "LEO_Polar", "GEO_Sat", "GEO_"]
SATELLITE_CLASS_NAME_LIST = ["Satellite"]

OBJECT_EXPORT_RULE_LIST = [
    {
        "category_name": "GroundStation",
        "class_name_list": ["Facility"],
        "prefix_list": ["GroundStation"],
        "position_mode": "fixed",
        "output_file_prefix": "GroundStation",
    },
    {
        "category_name": "Fixed_Terminal",
        "class_name_list": ["Facility"],
        "prefix_list": ["User", "Fixed_Terminal"],
        "position_mode": "fixed",
        "output_file_prefix": "Fixed_Terminal",
    },
    {
        "category_name": "TTC_Station",
        "class_name_list": ["Facility"],
        "prefix_list": ["TTC_Station"],
        "position_mode": "fixed",
        "output_file_prefix": "TTC_Station",
    },
    {
        "category_name": "Flying_Terminal",
        "class_name_list": ["Aircraft"],
        "prefix_list": ["Aircraft", "Flying_Terminal"],
        "position_mode": "dynamic",
        "output_file_prefix": "Flying_Terminal",
    },
    {
        "category_name": "LEO_Tilted_Satellite",
        "class_name_list": ["Satellite"],
        "prefix_list": ["LEO_Tilted"],
        "position_mode": "dynamic",
        "output_file_prefix": "LEO_Tilted",
    },
    {
        "category_name": "LEO_Polar_Satellite",
        "class_name_list": ["Satellite"],
        "prefix_list": ["LEO_Polar"],
        "position_mode": "dynamic",
        "output_file_prefix": "LEO_Polar",
    },
    {
        "category_name": "GEO_Satellite",
        "class_name_list": ["Satellite"],
        "prefix_list": ["GEO_Sat", "GEO_"],
        "position_mode": "dynamic",
        "output_file_prefix": "GEO",
    },
]

POSITION_PROVIDER_NAME = "LLA State"
POSITION_GROUP_NAME = "Fixed"
POSITION_READ_COLUMNS = ["Time", "Lat", "Lon", "Alt"]
POSITION_EXPORT_FIELD_NAME_LIST = ["Time (UTCG)", "Longitude", "Latitude", "Altitude"]
VELOCITY_PROVIDER_NAME = "Cartesian Velocity"
VELOCITY_GROUP_NAME = "Fixed"
VELOCITY_READ_COLUMNS = ["Time", "x", "y", "z", "speed"]
SATELLITE_POSITION_EXPORT_FIELD_NAME_LIST = POSITION_EXPORT_FIELD_NAME_LIST + [
    "vx", "vy", "vz", "speed"
]
FLYING_TERMINAL_EXPORT_FIELD_NAME_LIST = ["T", "H", "X", "Y", "Z", "Vx", "Vy", "Vz", "DVx", "DVy", "DVz", "phi", "psi",
                                          "gamma", "B", "lambda", "A"]
FLYING_TERMINAL_KINEMATICS_PLOT_DIR_NAME = "Kinematics_Plots"


def _get_mobile_terminal_use_trajectory() -> bool:
    config_path = PROJECT_ROOT / "Config" / "scenario_config.py"
    namespace: Dict[str, Any] = {}
    try:
        exec(compile(config_path.read_text(encoding="utf-8"), str(config_path), "exec"), namespace)
        ground_facilities = namespace.get("GROUND_FACILITIES", {})
        mobile_terminals = ground_facilities.get("mobile_terminals", {})
        return bool(mobile_terminals.get("use_trajectory", False))
    except Exception as exc:
        print(f"  [Position导出警告] 无法读取飞行终端轨迹模式配置，按参数模式处理: {exc}")
        return False


def _object_identity(root: Any, scenario: Any, stk_object: Any) -> str:
    try:
        return _normalize_object_path(root, scenario, stk_object.Path)
    except Exception:
        object_class = str(getattr(stk_object, "ClassName", ""))
        object_name = str(getattr(stk_object, "InstanceName", ""))
        return f"{object_class}/{object_name}"


def _natural_sort_key(text: str) -> List[Any]:
    # natural sort key
    return [int(item) if item.isdigit() else item.lower() for item in re.split(r"(\d+)", str(text))]


def _parse_utcg_datetime(time_text: str) -> datetime:
    # parse utcg datetime
    normalized_time_text = " ".join(str(time_text).split())
    if "." in normalized_time_text:
        time_head, fractional_text = normalized_time_text.split(".", 1)
        fractional_digits = "".join(char for char in fractional_text if char.isdigit())
        normalized_time_text = f"{time_head}.{(fractional_digits + '000000')[:6]}"
        try:
            return datetime.strptime(normalized_time_text, "%d %b %Y %H:%M:%S.%f")
        except ValueError:
            import locale as _locale_module
            try:
                _locale_module.setlocale(_locale_module.LC_TIME, "C")
                return datetime.strptime(normalized_time_text, "%d %b %Y %H:%M:%S.%f")
            except (ValueError, _locale_module.Error):
                for fmt in ("%d %m %Y %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S.%f"):
                    try:
                        return datetime.strptime(normalized_time_text, fmt)
                    except ValueError:
                        continue
                raise
    try:
        return datetime.strptime(normalized_time_text, "%d %b %Y %H:%M:%S")
    except ValueError:
        import locale as _locale_module
        try:
            _locale_module.setlocale(_locale_module.LC_TIME, "C")
            return datetime.strptime(normalized_time_text, "%d %b %Y %H:%M:%S")
        except (ValueError, _locale_module.Error):
            for fmt in ("%d %m %Y %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
                try:
                    return datetime.strptime(normalized_time_text, fmt)
                except ValueError:
                    continue
            raise


_MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _format_utcg_datetime(time_value: datetime) -> str:
    # STK expects UTCG like "1 Jan 2025 00:00:00.000".
    day = time_value.day
    month_abbr = _MONTH_ABBR[time_value.month - 1]
    year = time_value.year
    hhmmss = time_value.strftime("%H:%M:%S")
    millis = time_value.microsecond // 1000
    return f"{day} {month_abbr} {year} {hhmmss}.{millis:03d}"


def _normalize_time_text(time_text: Any) -> Optional[str]:
    # normalize time text
    if time_text is None:
        return None
    normalized_text = str(time_text).strip()
    if not normalized_text:
        return None
    return _format_utcg_datetime(_parse_utcg_datetime(normalized_text))


def _find_first_scenario_path() -> Path:
    # find first scenario path
    scenario_path_list = sorted(SCENARIOS_DIR.glob("*.sc"))
    if not scenario_path_list:
        raise RuntimeError(f"No .sc scenario file found in {SCENARIOS_DIR}")
    if len(scenario_path_list) > 1:
        raise RuntimeError(
            f"Multiple .sc scenario files found in {SCENARIOS_DIR}; expected exactly one."
        )
    return scenario_path_list[0].resolve()


def _connect_stk(
    connect_existing: bool,
    visible: bool,
    user_control: bool,
    max_wait_second: int = 15,
) -> Any:
    # connect STK
    ui_app = None
    if connect_existing:
        try:
            ui_app = GetActiveObject("STK11.Application")
        except Exception:
            try:
                ui_app = GetActiveObject("STK.Application")
            except Exception:
                ui_app = None

    if ui_app is None:
        try:
            ui_app = CreateObject("STK11.Application")
        except Exception:
            ui_app = CreateObject("STK.Application")

    ui_app.Visible = bool(visible)
    ui_app.UserControl = bool(user_control)

    root = None
    wait_second = 0
    while wait_second < max_wait_second:
        try:
            root = ui_app.Personality2
            root.UnitPreferences
            break
        except Exception:
            time.sleep(1)
            wait_second += 1

    if root is None:
        raise RuntimeError("Failed to connect to STK root within the allowed wait time.")

    return root


def _set_unit_preferences(root: Any) -> None:
    # set unit preferences
    root.UnitPreferences.Item("DateFormat").SetCurrentUnit("UTCG")
    root.UnitPreferences.Item("Distance").SetCurrentUnit("km")
    root.UnitPreferences.Item("Time").SetCurrentUnit("sec")
    root.UnitPreferences.Item("Angle").SetCurrentUnit("deg")
    root.UnitPreferences.Item("Frequency").SetCurrentUnit("GHz")
    try:
        root.UnitPreferences.Item("Power").SetCurrentUnit("dBW")
    except Exception:
        pass


def _get_current_scenario_safe(root: Any) -> Optional[Any]:
    # Safely probe STK CurrentScenario because COM may expose a null pointer before initialization completes.
    try:
        current_scenario_handle = getattr(root, "CurrentScenario", None)
        if current_scenario_handle is None:
            return None
        current_scenario = GetBestInterface(current_scenario_handle)
        current_scenario_name = str(getattr(current_scenario, "InstanceName", "")).strip()
        if not current_scenario_name:
            return None
        return current_scenario
    except Exception:
        return None


def _load_scenario(root: Any, scenario_path: Path) -> Any:
    # load scenario
    if not scenario_path.exists():
        raise FileNotFoundError(f"Scenario file not found: {scenario_path}")

    _set_unit_preferences(root)

    current_scenario = _get_current_scenario_safe(root)

    if current_scenario is not None:
        current_scenario_name = str(getattr(current_scenario, "InstanceName", "")).strip()
        expected_scenario_name = scenario_path.stem
        if current_scenario_name and current_scenario_name != expected_scenario_name:
            raise RuntimeError(
                "A different scenario is already loaded in STK: "
                f"current={current_scenario_name}, expected={expected_scenario_name}. "
                "Please close the current scenario or rerun with the matching one."
            )
        scenario = current_scenario
    else:
        root.LoadScenario(str(scenario_path))
        scenario = None
        for _ in range(15):
            scenario = _get_current_scenario_safe(root)
            if scenario is not None:
                break
            time.sleep(1)
        if scenario is None:
            raise RuntimeError(
                f"STK loaded scenario file but CurrentScenario is still unavailable: {scenario_path}"
            )

    root.Rewind()
    return scenario


def _normalize_object_path(root: Any, scenario: Any, object_path: str) -> str:
    # normalize object path
    normalized_path = str(object_path).strip()
    if normalized_path.startswith("*/"):
        return normalized_path[2:]

    scenario_marker = f"/Scenario/{scenario.InstanceName}/"
    if scenario_marker in normalized_path:
        return normalized_path.split(scenario_marker, 1)[1]

    return normalized_path.strip("/")


def _get_constellation_object(root: Any, constellation_name: str) -> Any:
    # get constellation object
    try:
        return GetBestInterface(root.GetObjectFromPath(f"Constellation/{constellation_name}"))
    except Exception as exc:
        raise RuntimeError(f"Constellation not found: {constellation_name}") from exc


def _get_constellation_object_optional(root: Any, constellation_name: str) -> Optional[Any]:
    try:
        return _get_constellation_object(root, constellation_name)
    except Exception:
        return None


def _read_constellation_member_object_list(root: Any, scenario: Any, constellation_object: Any) -> List[Any]:
    # read constellation member object list
    member_object_list: List[Any] = []
    for member_index in range(constellation_object.Objects.Count):
        object_link = GetBestInterface(constellation_object.Objects.Item(member_index))
        member_path = _normalize_object_path(root, scenario, object_link.Path)
        member_object_list.append(GetBestInterface(root.GetObjectFromPath(member_path)))

    unique_object_dict: Dict[str, Any] = {}
    for member_object in member_object_list:
        unique_object_dict[_normalize_object_path(root, scenario, member_object.Path)] = member_object
    return list(unique_object_dict.values())


def _read_scenario_child_object_list(root: Any, scenario: Any) -> List[Any]:
    object_list: List[Any] = []
    try:
        children = scenario.Children
        for child_index in range(children.Count):
            try:
                object_list.append(GetBestInterface(children.Item(child_index)))
            except Exception:
                continue
    except Exception:
        return []

    unique_object_dict: Dict[str, Any] = {}
    for stk_object in object_list:
        unique_object_dict[_object_identity(root, scenario, stk_object)] = stk_object
    return list(unique_object_dict.values())


def _merge_unique_object_lists(root: Any, scenario: Any, *object_lists: List[Any]) -> List[Any]:
    unique_object_dict: Dict[str, Any] = {}
    for object_list in object_lists:
        for stk_object in object_list:
            unique_object_dict[_object_identity(root, scenario, stk_object)] = stk_object
    return list(unique_object_dict.values())


def _filter_object_list(
    object_list: List[Any],
    allowed_prefix_list: List[str],
    allowed_class_name_list: List[str],
) -> List[Any]:
    # filter object list
    filtered_object_list: List[Any] = []
    for stk_object in object_list:
        object_name = str(getattr(stk_object, "InstanceName", ""))
        object_class = str(getattr(stk_object, "ClassName", ""))

        if allowed_class_name_list and object_class not in allowed_class_name_list:
            continue
        if allowed_prefix_list and not any(object_name.startswith(prefix) for prefix in allowed_prefix_list):
            continue
        filtered_object_list.append(stk_object)

    return sorted(
        filtered_object_list,
        key=lambda stk_object: _natural_sort_key(str(getattr(stk_object, "InstanceName", ""))),
    )


def _find_export_rule(stk_object: Any) -> Optional[Dict[str, Any]]:
    # find export rule for object
    object_name = str(getattr(stk_object, "InstanceName", ""))
    object_class_name = str(getattr(stk_object, "ClassName", ""))

    for export_rule in OBJECT_EXPORT_RULE_LIST:
        if object_class_name not in export_rule["class_name_list"]:
            continue
        if any(object_name.startswith(prefix) for prefix in export_rule["prefix_list"]):
            return export_rule
    return None


def _limit_object_list(object_list: List[Any], max_count: Optional[int]) -> List[Any]:
    # limit object list
    if max_count is None:
        return list(object_list)
    return list(object_list[: int(max_count)])


def _get_grouped_provider(provider_owner: Any, provider_name: str, group_name: str) -> Any:
    # get grouped provider
    data_provider = GetBestInterface(provider_owner.DataProviders.Item(provider_name))
    try:
        # 灏濊瘯鑾峰彇鍒嗙粍
        data_provider_group = data_provider.QueryInterface(STKObjects.IAgDataProviderGroup)
        if data_provider_group.Group.Count > 0:
            return GetBestInterface(data_provider_group.Group.Item(group_name))
    except Exception:
        pass
    # 濡傛灉娌℃湁瀛愬垎缁勶紝鐩存帴杩斿洖 provider 鏈韩
    return data_provider


def _read_fixed_position(provider_owner: Any) -> Dict[str, Any]:
    # read fixed position
    fixed_provider = GetBestInterface(provider_owner.DataProviders.Item(POSITION_PROVIDER_NAME))
    fixed_provider = fixed_provider.QueryInterface(STKObjects.IAgDataPrvFixed)
    data_result = fixed_provider.ExecElements(["Lat", "Lon", "Alt"])

    lat_list = list(data_result.DataSets.GetDataSetByName("Lat").GetValues())
    lon_list = list(data_result.DataSets.GetDataSetByName("Lon").GetValues())
    alt_list = list(data_result.DataSets.GetDataSetByName("Alt").GetValues())
    if not lat_list or not lon_list or not alt_list:
        raise RuntimeError("Fixed-position provider returned empty values.")

    return {
        "Latitude": lat_list[0],
        "Longitude": lon_list[0],
        "Altitude": alt_list[0],
    }


def _normalize_com_value_list(raw_values: Any) -> List[Any]:
    """把 comtypes/NumPy 返回的一维或单列二维数组转换为普通列表。"""
    def is_nested_sequence(value: Any) -> bool:
        return not isinstance(value, (str, bytes, bytearray)) and isinstance(
            value, IterableABC
        )

    if hasattr(raw_values, "tolist"):
        raw_values = raw_values.tolist()
    values = list(raw_values)
    while len(values) == 1 and is_nested_sequence(values[0]):
        nested_values = values[0]
        if hasattr(nested_values, "tolist"):
            nested_values = nested_values.tolist()
        values = list(nested_values)
    if values and all(
        is_nested_sequence(value) and len(value) == 1
        for value in values
    ):
        return [value[0] for value in values]
    return values


def _extract_dataset_value_list(
    data_result: Any,
    dataset_name: str,
    dataset_index: Optional[int] = None,
) -> List[Any]:
    """读取 STK DataSet，兼容 STK 11.6 的名称差异和 COM 索引访问。"""
    try:
        return _normalize_com_value_list(
            data_result.DataSets.GetDataSetByName(dataset_name).GetValues()
        )
    except Exception:
        pass

    normalized_name = dataset_name.strip().lower()
    try:
        for index in range(int(data_result.DataSets.Count)):
            dataset = data_result.DataSets.Item(index)
            element_name = str(getattr(dataset, "ElementName", "")).strip().lower()
            if element_name == normalized_name or element_name.startswith(normalized_name + " "):
                return _normalize_com_value_list(dataset.GetValues())
    except Exception:
        pass

    if dataset_index is not None:
        try:
            return _normalize_com_value_list(data_result.DataSets.Item(dataset_index).GetValues())
        except Exception:
            pass
    return []


def _build_position_by_time_dict(
    time_value_list: List[Any],
    lat_value_list: List[Any],
    lon_value_list: List[Any],
    alt_value_list: List[Any],
) -> Dict[str, Dict[str, Any]]:
    # build time position dict
    position_by_time_dict: Dict[str, Dict[str, Any]] = {}
    row_count = max(
        len(time_value_list),
        len(lat_value_list),
        len(lon_value_list),
        len(alt_value_list),
    )
    for index in range(row_count):
        normalized_time_text = _normalize_time_text(time_value_list[index] if index < len(time_value_list) else None)
        if normalized_time_text is None:
            continue

        position_by_time_dict[normalized_time_text] = {
            "Latitude": lat_value_list[index] if index < len(lat_value_list) else "",
            "Longitude": lon_value_list[index] if index < len(lon_value_list) else "",
            "Altitude": alt_value_list[index] if index < len(alt_value_list) else "",
        }

    return position_by_time_dict


def _build_velocity_by_time_dict(
    time_value_list: List[Any],
    vx_value_list: List[Any],
    vy_value_list: List[Any],
    vz_value_list: List[Any],
    speed_value_list: List[Any],
) -> Dict[str, Dict[str, Any]]:
    """按 UTCG 时间建立 ECEF(Fixed) 速度索引。"""
    velocity_by_time_dict: Dict[str, Dict[str, Any]] = {}
    row_count = max(
        len(time_value_list),
        len(vx_value_list),
        len(vy_value_list),
        len(vz_value_list),
        len(speed_value_list),
    )
    for index in range(row_count):
        normalized_time_text = _normalize_time_text(
            time_value_list[index] if index < len(time_value_list) else None
        )
        if normalized_time_text is None:
            continue
        velocity_by_time_dict[normalized_time_text] = {
            "vx": vx_value_list[index] if index < len(vx_value_list) else "",
            "vy": vy_value_list[index] if index < len(vy_value_list) else "",
            "vz": vz_value_list[index] if index < len(vz_value_list) else "",
            "speed": speed_value_list[index] if index < len(speed_value_list) else "",
        }
    return velocity_by_time_dict


def _read_satellite_ecef_velocity(
    satellite: Any,
    time_text_list: List[str],
) -> Dict[str, Dict[str, Any]]:
    """读取 Satellite 的 Cartesian Velocity/Fixed，即 ECEF 速度。"""
    if not time_text_list:
        return {}

    grouped_provider = _get_grouped_provider(
        satellite, VELOCITY_PROVIDER_NAME, VELOCITY_GROUP_NAME
    )
    read_method = "ExecSingleElementsArray"
    try:
        # 与位置导出使用相同的精确时间数组接口，避免 STK 11.6 的
        # ExecElements(start, stop, step) 在部分环境中只返回一个采样点。
        data_result = grouped_provider.ExecSingleElementsArray(
            list(time_text_list),
            VELOCITY_READ_COLUMNS,
        )
        if not bool(getattr(data_result, "Valid", True)):
            raise RuntimeError("STK 返回的速度时间数组结果无效")
        time_values = _normalize_com_value_list(data_result.GetArray(0))
        vx_values = _normalize_com_value_list(data_result.GetArray(1))
        vy_values = _normalize_com_value_list(data_result.GetArray(2))
        vz_values = _normalize_com_value_list(data_result.GetArray(3))
        speed_values = _normalize_com_value_list(data_result.GetArray(4))
    except Exception as array_error:
        read_method = f"ExecElements fallback ({array_error})"
        time_var_provider = grouped_provider.QueryInterface(STKObjects.IAgDataPrvTimeVar)
        step_second = 1.0
        if len(time_text_list) >= 2:
            step_second = (
                _parse_utcg_datetime(time_text_list[1])
                - _parse_utcg_datetime(time_text_list[0])
            ).total_seconds()
        data_result = time_var_provider.ExecElements(
            time_text_list[0],
            time_text_list[-1],
            step_second,
            VELOCITY_READ_COLUMNS,
        )
        time_values = _extract_dataset_value_list(data_result, "Time", 0)
        vx_values = _extract_dataset_value_list(data_result, "x", 1)
        vy_values = _extract_dataset_value_list(data_result, "y", 2)
        vz_values = _extract_dataset_value_list(data_result, "z", 3)
        speed_values = _extract_dataset_value_list(data_result, "speed", 4)
    velocity_by_time = _build_velocity_by_time_dict(
        time_values,
        vx_values,
        vy_values,
        vz_values,
        speed_values,
    )

    missing_times = [time_text for time_text in time_text_list if time_text not in velocity_by_time]
    incomplete_times = [
        time_text
        for time_text in time_text_list
        if time_text in velocity_by_time
        and any(
            velocity_by_time[time_text].get(field_name, "") in ("", None)
            for field_name in ("vx", "vy", "vz", "speed")
        )
    ]
    if missing_times or incomplete_times:
        object_name = str(getattr(satellite, "InstanceName", "Unknown"))
        raise RuntimeError(
            f"Satellite {object_name} 的 ECEF 速度与位置时间列无法逐点对齐: "
            f"缺少 {len(missing_times)} 点，不完整 {len(incomplete_times)} 点；"
            f"STK返回列数 Time/x/y/z/speed="
            f"{len(time_values)}/{len(vx_values)}/{len(vy_values)}/"
            f"{len(vz_values)}/{len(speed_values)}；读取方式={read_method}"
        )
    return velocity_by_time


def _read_time_range_position(provider_owner: Any, time_text_list: List[str]) -> Dict[str, Dict[str, Any]]:
    # read time range position
    if not time_text_list:
        return {}

    grouped_provider = _get_grouped_provider(provider_owner, POSITION_PROVIDER_NAME, POSITION_GROUP_NAME)
    time_var_provider = grouped_provider.QueryInterface(STKObjects.IAgDataPrvTimeVar)

    step_second = 1.0
    if len(time_text_list) >= 2:
        step_second = max(
            1.0,
            (_parse_utcg_datetime(time_text_list[1]) - _parse_utcg_datetime(time_text_list[0])).total_seconds(),
        )

    data_result = time_var_provider.ExecElements(
        time_text_list[0],
        time_text_list[-1],
        step_second,
        POSITION_READ_COLUMNS,
    )

    time_values = _extract_dataset_value_list(data_result, "Time")
    lat_values = _extract_dataset_value_list(data_result, "Lat")
    lon_values = _extract_dataset_value_list(data_result, "Lon")
    alt_values = _extract_dataset_value_list(data_result, "Alt")

    if not time_values or (not lat_values and not lon_values and not alt_values):
        object_name = str(getattr(provider_owner, "InstanceName", "Unknown"))
        print(
            f"  警告: [{object_name}] STK 位置数据为空 ({len(time_values)} 个时间点)，"
            f"请检查 ephemeris/传播器是否覆盖场景时间 {time_text_list[0]} ~ {time_text_list[-1]}"
        )

    return _build_position_by_time_dict(time_values, lat_values, lon_values, alt_values)


def _read_time_array_position(provider_owner: Any, time_text_list: List[str]) -> Dict[str, Dict[str, Any]]:
    # read time array position
    grouped_provider = _get_grouped_provider(provider_owner, POSITION_PROVIDER_NAME, POSITION_GROUP_NAME)
    query_time_text_list = list(time_text_list)

    try:
        route = GetBestInterface(provider_owner.Route)
        route_start = _parse_utcg_datetime(str(route.StartTime))
        route_stop = _parse_utcg_datetime(str(route.StopTime))
        filtered_time_text_list = [
            time_text
            for time_text in time_text_list
            if route_start <= _parse_utcg_datetime(time_text) <= route_stop
        ]
        if filtered_time_text_list:
            query_time_text_list = filtered_time_text_list
    except Exception:
        pass

    if query_time_text_list:
        try:
            data_result = grouped_provider.ExecSingleElementsArray(
                query_time_text_list,
                POSITION_READ_COLUMNS,
            )
            if bool(getattr(data_result, "Valid", True)):
                return _build_position_by_time_dict(
                    list(data_result.GetArray(0)),
                    list(data_result.GetArray(1)),
                    list(data_result.GetArray(2)),
                    list(data_result.GetArray(3)),
                )
        except Exception:
            pass

    return _read_time_range_position(provider_owner, query_time_text_list)


def _build_export_time_text_list(start_time_text: str, stop_time_text: str, step_second: int = 1) -> List[str]:
    # build export time text list
    start_datetime = _parse_utcg_datetime(start_time_text)
    stop_datetime = _parse_utcg_datetime(stop_time_text)

    time_text_list: List[str] = []
    current_datetime = start_datetime
    while current_datetime < stop_datetime:
        time_text_list.append(_format_utcg_datetime(current_datetime))
        current_datetime += timedelta(seconds=step_second)

    return time_text_list


def _build_fixed_position_rows(
    fixed_position_dict: Dict[str, Any],
    time_text_list: List[str],
) -> List[Dict[str, Any]]:
    # build fixed position time rows
    row_list: List[Dict[str, Any]] = []
    for time_text in time_text_list:
        row_dict: Dict[str, Any] = {
            "Time (UTCG)": time_text,
            "Longitude": fixed_position_dict.get("Longitude", ""),
            "Latitude": fixed_position_dict.get("Latitude", ""),
            "Altitude": fixed_position_dict.get("Altitude", ""),
        }
        row_list.append(row_dict)
    return row_list


def _build_dynamic_position_rows(
    position_by_time_dict: Dict[str, Dict[str, Any]],
    time_text_list: List[str],
) -> List[Dict[str, Any]]:
    # build dynamic position time rows
    row_list: List[Dict[str, Any]] = []
    for time_text in time_text_list:
        position_row_dict = position_by_time_dict.get(time_text, {})
        row_list.append(
            {
                "Time (UTCG)": time_text,
                "Longitude": position_row_dict.get("Longitude", ""),
                "Latitude": position_row_dict.get("Latitude", ""),
                "Altitude": position_row_dict.get("Altitude", ""),
            }
        )
    return row_list


def _build_satellite_position_velocity_rows(
    satellite: Any,
    time_text_list: List[str],
) -> List[Dict[str, Any]]:
    """合并卫星 LLA/Fixed 位置与 Cartesian Velocity/Fixed 速度。"""
    position_by_time = _read_time_array_position(satellite, time_text_list)
    velocity_by_time = _read_satellite_ecef_velocity(satellite, time_text_list)
    rows = _build_dynamic_position_rows(position_by_time, time_text_list)
    for row in rows:
        time_text = row["Time (UTCG)"]
        row.update(velocity_by_time[time_text])
    return rows


def _terminal_number_from_object_name(object_name: str) -> Optional[str]:
    if object_name.startswith("Aircraft"):
        suffix = object_name[len("Aircraft"):].strip("_")
        return suffix or None
    match = re.search(r"(\d+)$", object_name)
    if match:
        return match.group(1)
    return None


def _resolve_terminal_trajectory_csv(stk_object: Any) -> Optional[Path]:
    object_name = str(getattr(stk_object, "InstanceName", ""))
    candidate_name_list = []
    terminal_number = _terminal_number_from_object_name(object_name)
    if terminal_number is not None:
        candidate_name_list.append(f"Flying_Terminal_{terminal_number}.csv")
    candidate_name_list.append(f"{object_name}.csv")

    trajectory_dir = FLYING_TERMINAL_TRAJECTORY_INPUT_DIR
    for candidate_name in candidate_name_list:
        candidate_path = trajectory_dir / candidate_name
        if candidate_path.exists():
            return candidate_path
    return None


def _normalize_flying_terminal_row(row: Dict[str, Any], fallback_time_s: float) -> Dict[str, Any]:
    normalized_row: Dict[str, Any] = {}
    for field_name in FLYING_TERMINAL_EXPORT_FIELD_NAME_LIST:
        normalized_row[field_name] = row.get(field_name, 0)
    if normalized_row.get("T") in ("", None):
        normalized_row["T"] = fallback_time_s
    return normalized_row


def _km_to_m_value(value: Any) -> Any:
    if value in ("", None):
        return value
    try:
        return float(value) * 1000.0
    except (TypeError, ValueError):
        return value


def _build_flying_terminal_parameter_row(
    time_s: float,
    altitude_km: Any,
    latitude: Any,
    longitude: Any,
) -> Dict[str, Any]:
    row = {field_name: 0 for field_name in FLYING_TERMINAL_EXPORT_FIELD_NAME_LIST}
    row["T"] = time_s
    row["H"] = _km_to_m_value(altitude_km)
    row["B"] = latitude
    row["lambda"] = longitude
    return row


def _read_trajectory_csv_rows(trajectory_csv_path: Path, time_text_list: List[str]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    with trajectory_csv_path.open("r", newline="", encoding="utf-8-sig") as csv_file:
        reader = csv.DictReader(csv_file)
        fieldnames = set(reader.fieldnames or [])
        required_fieldnames = {"T", "H", "B", "lambda"}
        missing_fieldnames = required_fieldnames - fieldnames
        if missing_fieldnames:
            raise RuntimeError(
                "Flying terminal trajectory CSV is missing required columns: "
                f"{trajectory_csv_path} ({', '.join(sorted(missing_fieldnames))})"
            )

        for row_index, row in enumerate(reader):
            rows.append(_normalize_flying_terminal_row(row, float(row_index)))

    if not rows:
        raise RuntimeError(f"Flying terminal trajectory CSV has no data rows: {trajectory_csv_path}")
    return rows


def _build_object_position_rows(
    stk_object: Any,
    time_text_list: List[str],
    resolved_output_root: Path
) -> List[Dict[str, Any]]:
    export_rule = _find_export_rule(stk_object)
    if export_rule is None:
        raise RuntimeError(
            "Unsupported object for Position export: "
            f"{getattr(stk_object, 'ClassName', 'Unknown')} "
            f"({getattr(stk_object, 'InstanceName', 'Unknown')})"
    )

    if export_rule["category_name"] == "Flying_Terminal":
        if _get_mobile_terminal_use_trajectory():
            trajectory_csv_path = _resolve_terminal_trajectory_csv(stk_object)
            if trajectory_csv_path is not None:
                return _read_trajectory_csv_rows(trajectory_csv_path, time_text_list)
            object_name = str(getattr(stk_object, "InstanceName", "Unknown"))
            raise RuntimeError(
                f"Flying terminal {object_name} uses trajectory mode, "
                "but no matching CSV was found under "
                "Input_Files/Terminal/Flying_Terminal/Trajectory."
            )

        position_by_time = _read_time_array_position(stk_object, time_text_list)
        valid_position_list = [
            position
            for position in position_by_time.values()
            if all(position.get(field_name, "") not in ("", None) for field_name in ("Latitude", "Longitude", "Altitude"))
        ]
        if not valid_position_list:
            object_name = str(getattr(stk_object, "InstanceName", "Unknown"))
            raise RuntimeError(
                "Aircraft {} did not return any valid position data. "
                "Please check route propagation and scenario time.".format(object_name)
            )

        last_position = valid_position_list[0]
        rows = []
        start_dt = _parse_utcg_datetime(time_text_list[0]) if time_text_list else None
        for time_text in time_text_list:
            current_position = position_by_time.get(time_text)
            if current_position and all(
                current_position.get(field_name, "") not in ("", None)
                for field_name in ("Latitude", "Longitude", "Altitude")
            ):
                last_position = current_position
            position = last_position
            current_dt = _parse_utcg_datetime(time_text)
            t = (current_dt - start_dt).total_seconds() if start_dt is not None else 0.0
            rows.append(
                _build_flying_terminal_parameter_row(
                    time_s=t,
                    altitude_km=position.get("Altitude", ""),
                    latitude=position.get("Latitude", ""),
                    longitude=position.get("Longitude", ""),
                )
            )
        return rows

    position_mode = export_rule["position_mode"]
    if position_mode == "fixed":
        return _build_fixed_position_rows(_read_fixed_position(stk_object), time_text_list)
    if position_mode == "dynamic":
        if str(getattr(stk_object, "ClassName", "")) == "Satellite":
            return _build_satellite_position_velocity_rows(stk_object, time_text_list)
        return _build_dynamic_position_rows(_read_time_array_position(stk_object, time_text_list), time_text_list)
    raise RuntimeError(
        f"Unsupported position mode for Position export: {position_mode} "
        f"({getattr(stk_object, 'InstanceName', 'Unknown')})"
    )


def _reset_output_root(output_root: Path, category_name_list: List[str]) -> None:
    # reset output root
    if output_root.exists():
        for child_path in output_root.iterdir():
            try:
                if child_path.is_dir():
                    shutil.rmtree(child_path)
                else:
                    child_path.unlink()
            except PermissionError as exc:
                raise RuntimeError(
                    f"Cannot remove locked output path: {child_path}. "
                    "Please close files under this folder and rerun."
                ) from exc

    output_root.mkdir(parents=True, exist_ok=True)
    for category_name in category_name_list:
        (output_root / category_name).mkdir(parents=True, exist_ok=True)


def _build_output_category_name_list(export_object_list: List[Any]) -> List[str]:
    # build output category name list
    category_name_set = set()
    for export_object in export_object_list:
        export_rule = _find_export_rule(export_object)
        if export_rule is None:
            raise RuntimeError(
                "Unable to resolve output category from scenario object: "
                f"{getattr(export_object, 'ClassName', 'Unknown')} "
                f"({getattr(export_object, 'InstanceName', 'Unknown')})"
            )
        category_name_set.add(str(export_rule["category_name"]))

    category_name_list = [
        export_rule["category_name"]
        for export_rule in OBJECT_EXPORT_RULE_LIST
        if export_rule["category_name"] in category_name_set
    ]
    return category_name_list


def _resolve_output_category_name(stk_object: Any, available_category_name_list: List[str]) -> str:
    # resolve output category name
    export_rule = _find_export_rule(stk_object)
    if export_rule is None:
        raise RuntimeError(
            "Unable to resolve output category for Position export: "
            f"{getattr(stk_object, 'ClassName', 'Unknown')} "
            f"({getattr(stk_object, 'InstanceName', 'Unknown')})"
        )

    category_name = str(export_rule["category_name"])
    if category_name not in available_category_name_list:
        available_category_name_list.append(category_name)
    return category_name


def _extract_object_index_suffix(object_name: str, prefix_list: List[str]) -> Optional[str]:
    # extract object index suffix
    for prefix in sorted(prefix_list, key=len, reverse=True):
        if not object_name.startswith(prefix):
            continue

        suffix_text = object_name[len(prefix):].strip("_")
        if suffix_text:
            return suffix_text

    match = re.search(r"(\d+(?:_\d+)*)$", object_name)
    if match:
        return match.group(1)
    return None


def _build_output_file_name(stk_object: Any) -> str:
    # build output file name
    object_name = str(getattr(stk_object, "InstanceName", ""))
    export_rule = _find_export_rule(stk_object)
    if export_rule is None:
        raise RuntimeError(
            "Unable to resolve output file name for Position export: "
            f"{getattr(stk_object, 'ClassName', 'Unknown')} "
            f"({object_name or 'Unknown'})"
        )

    output_file_prefix = str(export_rule["output_file_prefix"])
    object_index_suffix = _extract_object_index_suffix(object_name, export_rule["prefix_list"])
    if object_index_suffix:
        return f"{output_file_prefix}_{object_index_suffix}.csv"
    return f"{output_file_prefix}.csv"


def _write_position_csv(
    output_path: Path,
    field_name_list: List[str],
    row_list: Iterable[Dict[str, Any]],
) -> None:
    # write position CSV
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=field_name_list, extrasaction="ignore")
        writer.writeheader()
        for row_dict in row_list:
            writer.writerow(row_dict)


def _is_flying_terminal_object(stk_object: Any) -> bool:
    export_rule = _find_export_rule(stk_object)
    return export_rule is not None and export_rule["category_name"] == "Flying_Terminal"


def _copy_flying_terminal_trajectory_files(output_root: Path) -> int:
    source_dir = FLYING_TERMINAL_TRAJECTORY_INPUT_DIR
    target_dir = output_root / "Flying_Terminal"

    if not source_dir.exists() or not source_dir.is_dir():
        raise FileNotFoundError(
            "Flying terminal trajectory input directory not found: "
            f"{source_dir}"
        )

    target_dir.mkdir(parents=True, exist_ok=True)
    for old_path in target_dir.iterdir():
        if old_path.is_dir():
            shutil.rmtree(old_path)
        else:
            old_path.unlink()

    copied_file_count = 0
    for source_path in source_dir.iterdir():
        target_path = target_dir / source_path.name
        if source_path.is_dir():
            shutil.copytree(source_path, target_path, dirs_exist_ok=True)
            copied_file_count += sum(1 for child_path in source_path.rglob("*") if child_path.is_file())
        elif source_path.is_file():
            shutil.copy2(source_path, target_path)
            copied_file_count += 1

    if copied_file_count == 0:
        raise RuntimeError(
            "No flying terminal trajectory files found under "
            f"{source_dir}"
        )
    return copied_file_count


def _read_required_plot_float(
    row: Dict[str, Any],
    field_name: str,
    csv_path: Path,
    row_number: int,
) -> float:
    """读取绘图所需的数值字段，并提供包含文件与行号的错误信息。"""
    raw_value = row.get(field_name)
    if raw_value is None or str(raw_value).strip() == "":
        raise ValueError(f"{csv_path} 第 {row_number} 行字段 {field_name} 为空或缺失")
    try:
        value = float(raw_value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{csv_path} 第 {row_number} 行字段 {field_name} 不是有效数值: {raw_value!r}"
        ) from exc
    if not math.isfinite(value):
        raise ValueError(f"{csv_path} 第 {row_number} 行字段 {field_name} 不是有限数值")
    return value


def _read_flying_terminal_kinematics(csv_path: Path) -> Tuple[List[float], List[float], List[float]]:
    """读取发射坐标系三轴分量，返回时间、合速度和合加速度。"""
    time_values: List[float] = []
    speed_values: List[float] = []
    acceleration_values: List[float] = []
    required_fields = ("T", "Vx", "Vy", "Vz", "DVx", "DVy", "DVz")

    with csv_path.open("r", newline="", encoding="utf-8-sig") as csv_file:
        reader = csv.DictReader(csv_file)
        # todo start: stk - 运动曲线兼容加速度列名
        available_fields = set(reader.fieldnames or [])
        field_sources = {name: name for name in required_fields}
        for canonical, alias in (("DVx", "Dx"), ("DVy", "Dy"), ("DVz", "Dz")):
            if canonical not in available_fields and alias in available_fields:
                field_sources[canonical] = alias
        missing_fields = {
            name for name, source in field_sources.items() if source not in available_fields
        }
        if missing_fields:
            raise ValueError(
                f"{csv_path} 缺少绘图所需列: {', '.join(sorted(missing_fields))}"
            )
        # todo end: stk - 运动曲线兼容加速度列名

        for row_number, row in enumerate(reader, start=2):
            values = {
                # todo start: stk - 运动曲线兼容加速度列名读取
                field_name: _read_required_plot_float(
                    row, field_sources[field_name], csv_path, row_number
                )
                # todo end: stk - 运动曲线兼容加速度列名读取
                for field_name in required_fields
            }
            time_values.append(values["T"])
            speed_values.append(math.sqrt(
                values["Vx"] ** 2 + values["Vy"] ** 2 + values["Vz"] ** 2
            ))
            acceleration_values.append(math.sqrt(
                values["DVx"] ** 2 + values["DVy"] ** 2 + values["DVz"] ** 2
            ))

    if not time_values:
        raise ValueError(f"{csv_path} 没有可用于绘图的数据行")
    return time_values, speed_values, acceleration_values


def plot_flying_terminal_kinematics(output_root: Path) -> List[Path]:
    """为每个飞行终端绘制发射坐标系合速度、合加速度随时间变化图。"""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.ticker import AutoMinorLocator
    except ImportError as exc:
        raise RuntimeError("绘制飞行终端速度/加速度曲线需要安装 matplotlib") from exc

    terminal_dir = output_root / "Flying_Terminal"
    if not terminal_dir.is_dir():
        print("  [飞行终端运动曲线] 未找到 Flying_Terminal 目录，跳过绘图")
        return []

    csv_paths = sorted(terminal_dir.glob("*.csv"), key=lambda path: _natural_sort_key(path.name))
    if not csv_paths:
        print("  [飞行终端运动曲线] 没有找到 CSV 文件，跳过绘图")
        return []

    plot_dir = terminal_dir / FLYING_TERMINAL_KINEMATICS_PLOT_DIR_NAME
    plot_dir.mkdir(parents=True, exist_ok=True)
    for old_path in plot_dir.iterdir():
        if old_path.is_dir():
            shutil.rmtree(old_path)
        else:
            old_path.unlink()
    print(f"  [飞行终端运动曲线] 已清空旧图片目录: {plot_dir}")

    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "axes.edgecolor": "#CBD5E1",
        "axes.labelcolor": "#334155",
        "xtick.color": "#475569",
        "ytick.color": "#475569",
        "figure.facecolor": "#F8FAFC",
    })

    generated_paths: List[Path] = []
    for csv_path in csv_paths:
        time_values, speed_values, acceleration_values = _read_flying_terminal_kinematics(csv_path)
        figure, axes = plt.subplots(2, 1, figsize=(11, 7), sharex=True, constrained_layout=True)
        figure.suptitle(f"{csv_path.stem}  |  Launch-frame kinematics", fontsize=15, fontweight="bold")

        series = (
            (axes[0], speed_values, "Speed", "Speed (m/s)", "m/s", "#2563EB"),
            (axes[1], acceleration_values, "Acceleration", "Acceleration (m/s²)", "m/s²", "#EA580C"),
        )
        time_midpoint = (min(time_values) + max(time_values)) / 2.0
        for axis, values, label, ylabel, value_unit, color in series:
            axis.plot(time_values, values, color=color, linewidth=1.8, label=label)
            axis.fill_between(time_values, values, color=color, alpha=0.10)
            axis.set_ylabel(ylabel, fontsize=10)
            axis.margins(y=0.12)
            axis.grid(which="major", color="#CBD5E1", linewidth=0.7, alpha=0.75)
            axis.grid(which="minor", color="#E2E8F0", linewidth=0.5, alpha=0.55)
            axis.yaxis.set_minor_locator(AutoMinorLocator(2))
            axis.legend(loc="upper right", frameon=False)
            axis.spines["top"].set_visible(False)
            axis.spines["right"].set_visible(False)

            peak_index = max(range(len(values)), key=values.__getitem__)
            peak_time = time_values[peak_index]
            peak_value = values[peak_index]
            annotation_offset_x = -18 if peak_time > time_midpoint else 18
            annotation_alignment = "right" if annotation_offset_x < 0 else "left"
            axis.scatter(
                [peak_time],
                [peak_value],
                color="#DC2626",
                edgecolor="white",
                linewidth=1.2,
                s=58,
                zorder=6,
            )
            axis.annotate(
                f"Max: {peak_value:,.2f} {value_unit}\nt = {peak_time:,.2f} s",
                xy=(peak_time, peak_value),
                xytext=(annotation_offset_x, -34),
                textcoords="offset points",
                ha=annotation_alignment,
                va="top",
                fontsize=9,
                fontweight="bold",
                color="#B91C1C",
                bbox={
                    "boxstyle": "round,pad=0.35",
                    "facecolor": "white",
                    "edgecolor": "#DC2626",
                    "alpha": 0.94,
                },
                arrowprops={"arrowstyle": "->", "color": "#DC2626", "linewidth": 1.1},
                zorder=7,
            )

        axes[1].set_xlabel("Time (s)", fontsize=10)
        axes[1].xaxis.set_minor_locator(AutoMinorLocator(2))
        output_path = plot_dir / f"{csv_path.stem}_speed_acceleration.png"
        figure.savefig(output_path, dpi=180, bbox_inches="tight")
        plt.close(figure)
        generated_paths.append(output_path)
        print(f"  -> 运动曲线: {output_path.relative_to(output_root)}")

    print(f"[飞行终端运动曲线] 已生成 {len(generated_paths)} 张图: {plot_dir}")
    return generated_paths


def export_position_reports(
    scenario_path: Optional[Path] = None,
    connect_existing: bool = False,
    visible: bool = True,
    user_control: bool = True,
    max_user_count: Optional[int] = None,
    max_satellite_count: Optional[int] = None,
    output_root: Optional[Path] = None,
    root: Optional[Any] = None,
    scenario: Optional[Any] = None,
) -> Path:
    # 瀵煎嚭浣嶇疆鏁版嵁
    if root is None:
        root = _connect_stk(
            connect_existing=connect_existing,
            visible=visible,
            user_control=user_control,
        )

    # 调用方传入已连接的 root 时也必须显式固定单位，确保数据提供器的
    # Time、Fixed 位置和 Fixed 速度使用 UTCG、km、sec。
    _set_unit_preferences(root)
    
    if scenario is None:
        scenario = _load_scenario(root, scenario_path or _find_first_scenario_path())

    scenario_object_list = _read_scenario_child_object_list(root, scenario)
    user_constellation_object = _get_constellation_object_optional(root, USER_CONSTELLATION_NAME)
    satellite_constellation_object = _get_constellation_object_optional(root, SATELLITE_CONSTELLATION_NAME)

    user_constellation_member_list = (
        _read_constellation_member_object_list(root, scenario, user_constellation_object)
        if user_constellation_object is not None
        else []
    )
    satellite_constellation_member_list = (
        _read_constellation_member_object_list(root, scenario, satellite_constellation_object)
        if satellite_constellation_object is not None
        else []
    )

    user_object_list = _filter_object_list(
        _merge_unique_object_lists(root, scenario, user_constellation_member_list, scenario_object_list),
        GROUND_OBJECT_PREFIX_LIST,
        GROUND_OBJECT_CLASS_NAME_LIST,
    )
    satellite_object_list = _filter_object_list(
        _merge_unique_object_lists(root, scenario, satellite_constellation_member_list, scenario_object_list),
        SATELLITE_PREFIX_LIST,
        SATELLITE_CLASS_NAME_LIST,
    )

    user_object_list = _limit_object_list(user_object_list, max_user_count)
    satellite_object_list = _limit_object_list(satellite_object_list, max_satellite_count)

    export_object_list = list(user_object_list) + list(satellite_object_list)

    try:
        raw_start_time = str(scenario.StartTime)
        raw_stop_time = str(scenario.StopTime)
        time_text_list = _build_export_time_text_list(raw_start_time, raw_stop_time)
        print(f"\n[Position导出] 场景时间: {raw_start_time} -> {raw_stop_time}")
        print(
            f"[Position导出] 导出时间点数: {len(time_text_list)}, "
            f"导出对象数: {len(export_object_list)} "
            f"({len(user_object_list)} 地面/终端 + {len(satellite_object_list)} 卫星)"
        )
    except Exception as time_err:
        print(f"\n[Position导出] 时间解析失败: {time_err}")
        print(f"   原始场景 StartTime: {str(scenario.StartTime)!r}")
        print(f"   原始场景 StopTime: {str(scenario.StopTime)!r}")
        raise

    resolved_output_root = (output_root or OUTPUT_ROOT).resolve()
    output_category_name_list = _build_output_category_name_list(export_object_list)
    _reset_output_root(resolved_output_root, output_category_name_list)

    mobile_terminal_use_trajectory = _get_mobile_terminal_use_trajectory()
    has_flying_terminal = any(_is_flying_terminal_object(export_object) for export_object in export_object_list)
    if mobile_terminal_use_trajectory and has_flying_terminal:
        copied_file_count = _copy_flying_terminal_trajectory_files(resolved_output_root)
        print(
            "  -> 飞行终端使用轨迹文件模式，已复制 "
            f"{copied_file_count} 个文件: "
            "Input_Files/Terminal/Flying_Terminal/Trajectory "
            "-> Position/Flying_Terminal"
        )

    for export_object in export_object_list:
        object_category = _resolve_output_category_name(export_object, output_category_name_list)
        if object_category == "Flying_Terminal" and mobile_terminal_use_trajectory:
            continue

        output_file_name = _build_output_file_name(export_object)
        # 瀵逛簬椋炶缁堢锛屽鐞嗕笉鍚岀殑鍛藉悕鏍煎紡
        if object_category == "Flying_Terminal":
            if output_file_name.startswith("Aircraft"):
                # 鏃ф牸寮忥細Aircraft0.csv -> Flying_Terminal_0.csv
                terminal_num = output_file_name[8:-4]
                output_file_name = f"Flying_Terminal_{terminal_num}.csv"
            elif output_file_name.startswith("Flying_Terminal_"):
                # 鏂版牸寮忥細Flying_Terminal_0.csv 淇濇寔涓嶅彉
                pass
        output_path = resolved_output_root / object_category / output_file_name
        object_name = str(getattr(export_object, "InstanceName", "Unknown"))
        object_class = str(getattr(export_object, "ClassName", "Unknown"))
        print(f"  -> 正在导出 [{object_class}] {object_name} -> {object_category}/{output_path.name}")
        row_list = _build_object_position_rows(export_object, time_text_list, resolved_output_root)
        if object_category == "Flying_Terminal":
            _write_position_csv(output_path, FLYING_TERMINAL_EXPORT_FIELD_NAME_LIST, row_list)
        elif object_class == "Satellite":
            _write_position_csv(
                output_path,
                SATELLITE_POSITION_EXPORT_FIELD_NAME_LIST,
                row_list,
            )
        else:
            _write_position_csv(output_path, POSITION_EXPORT_FIELD_NAME_LIST, row_list)
        if row_list and len(row_list) > 0:
            first_row = row_list[0]
            pos_fields = [k for k in ("Latitude", "Longitude", "Altitude", "B", "lambda", "H", "T") if k in first_row]
            sample_values = {k: first_row.get(k, "") for k in pos_fields if first_row.get(k, "") not in ("", None)}
            if not sample_values:
                print("     警告: 首行没有有效位置数据")
            else:
                print(f"     成功 ({len(row_list)} 行)")

    plot_flying_terminal_kinematics(resolved_output_root)
    return resolved_output_root


def _build_argument_parser() -> argparse.ArgumentParser:
    # build argument parser
    parser = argparse.ArgumentParser(
        description="Export Position CSV files directly from STK LLA State providers.",
    )
    parser.add_argument("--scenario-path", default=None, help="Optional path to a .sc scenario file.")
    parser.add_argument("--connect-existing", dest="connect_existing", action="store_true")
    parser.add_argument("--hidden", dest="hidden", action="store_true")
    parser.add_argument("--max-user-count", dest="max_user_count", type=int, default=None)
    parser.add_argument("--max-satellite-count", dest="max_satellite_count", type=int, default=None)
    parser.add_argument(
        "--output-root",
        default=str(OUTPUT_ROOT),
        help="Output root directory. Defaults to Output_Files/Position.",
    )
    return parser


def run_from_cli() -> Path:
    # run from cli
    parser = _build_argument_parser()
    args = parser.parse_args()
    return export_position_reports(
        scenario_path=Path(args.scenario_path).expanduser().resolve() if args.scenario_path else None,
        connect_existing=args.connect_existing,
        visible=not args.hidden,
        user_control=not args.hidden,
        max_user_count=args.max_user_count,
        max_satellite_count=args.max_satellite_count,
        output_root=Path(args.output_root),
    )


if __name__ == "__main__":
    output_root = run_from_cli()
    print("Position directory:", output_root)
