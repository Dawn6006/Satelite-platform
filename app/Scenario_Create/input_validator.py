# -*- coding: utf-8 -*-
"""场景输入文件的数量、命名和内容校验。"""

from __future__ import annotations

import csv
import os
import math
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from Scenario_Create.file_parsers import load_ground_positions_from_csv, read_single_satellite_tle


def validate_pattern_file(file_path) -> None:
    """校验 Pattern CSV 的数据区尺寸，不计表头和首列角度编号。"""
    path = Path(file_path)
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            with path.open(encoding=encoding, newline="") as stream:
                rows = list(csv.reader(stream, strict=True))
            break
        except UnicodeDecodeError as exc:
            if encoding == "gb18030":
                raise ValueError("Pattern 文件无法读取，请使用 UTF-8 或 GB18030 编码的 CSV 文件。") from exc
        except (OSError, csv.Error) as exc:
            raise ValueError(f"Pattern 文件无法读取：{exc}") from exc

    row_count = max(len(rows) - 1, 0)
    column_count = max(len(rows[0]) - 1, 0) if rows else 0
    errors = []
    if row_count not in (180, 181):
        errors.append(
            f"Pattern 文件行数与要求不匹配：需要 180 或 181 行"
            f"（0～179 或 0～180，不含表头），实际为 {row_count} 行。"
        )
    if column_count not in (360, 361):
        errors.append(
            f"Pattern 文件列数与要求不匹配：需要 360 或 361 列"
            f"（0～359 或 0～360，不含首列角度编号），实际为 {column_count} 列。"
        )
    else:
        for line_number, row in enumerate(rows[1:], start=2):
            if len(row) != column_count + 1:
                errors.append(
                    f"Pattern 文件列数与要求不匹配：第 {line_number} 行应有 "
                    f"{column_count} 列数据，实际为 {max(len(row) - 1, 0)} 列"
                    "（不含首列角度编号）。"
                )
                break

    if errors:
        raise ValueError("\n".join(errors))


def parse_nonnegative_int(value, label: str) -> int:
    """把界面或配置值转换成非负整数。"""
    text = str(value if value is not None else "").strip()
    if not text:
        raise ValueError(f"{label}不能为空。")
    try:
        number = float(text)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label}必须是非负整数，当前值为：{text!r}。") from exc
    if not number.is_integer() or number < 0:
        raise ValueError(f"{label}必须是非负整数，当前值为：{text!r}。")
    return int(number)


def get_geo_satellite_count(config: Mapping, label: str = "GEO") -> int:
    """与 LEO 一样按数量创建；count=0 时跳过，不再读取 enabled。"""
    return parse_nonnegative_int(config.get("count", 0), f"{label}卫星数量")


def finite_number(value, label: str) -> float:
    """拒绝布尔值、NaN 和无穷大，供创建、配置同步及路由共用。"""
    if isinstance(value, bool):
        raise ValueError(f"{label}必须是有限数值。")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label}必须是有限数值。") from exc
    if not math.isfinite(number):
        raise ValueError(f"{label}必须是有限数值。")
    return number


def normalize_geo_longitude(value, label: str = "GEO定点经度") -> float:
    """新输入只接受向东量取的 0～360°；360°规范为0°，西经W对应360-W。"""
    longitude = finite_number(value, label)
    if not 0 <= longitude <= 360:
        raise ValueError(f"{label}必须在 [0, 360] 度范围内（西经W°请输入360-W）。")
    return longitude % 360.0


def satellite_creation_mode(config: Mapping) -> str:
    """GEO / LEO 共用模式名称，兼容此前的 tle 写法。"""
    mode = str(config.get("creation_mode", "parameters")).strip().lower()
    if mode == "tle":
        mode = "ephemeris"
    if mode not in ("parameters", "ephemeris"):
        raise ValueError("卫星创建方式必须是 'parameters' 或 'ephemeris'（TLE 导入）。")
    return mode


def _tle_file_name(pattern, **values):
    try:
        name = str(pattern).format(**values)
    except (KeyError, IndexError, ValueError) as exc:
        raise ValueError(f"TLE 文件名模板无效：{pattern!r}。") from exc
    if Path(name).name != name or not name.endswith(".tle"):
        raise ValueError(f"TLE 模板必须生成不含目录的 .tle 文件名：{name!r}。")
    return name


def validate_geo_satellite_config(
    config: Mapping, project_root: str | os.PathLike, label: str = "GEO",
    name_label: int | None = None,
) -> dict:
    """校验当前模式并返回规范化配置，不修改原配置或操作 STK。"""
    normalized = dict(config)
    count = get_geo_satellite_count(config, label)
    normalized["count"] = count
    if count == 0:
        return normalized
    mode = satellite_creation_mode(config)
    normalized["creation_mode"] = mode
    if name_label is None:
        name_label = {"System1": 1, "System2": 2, "System3": 0}.get(label)
    field = "longitudes" if mode == "parameters" else "ephemeris_file_pattern"
    if mode == "parameters":
        values = config.get("longitudes", [])
    else:
        directory = config.get("ephemeris_dir")
        if not directory or not str(directory).strip():
            raise ValueError(f"{label}.ephemeris_dir 不能为空。")
        prefix = config.get("name_prefix", f"GEO_{name_label}")
        pattern = str(config.get("ephemeris_file_pattern", "{name_prefix}_{sat}.tle"))
        values = [Path(directory) / _tle_file_name(pattern, name_prefix=prefix, sat=index) for index in range(count)]
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"{label}.{field} 必须为有序列表。")
    if len(values) != count:
        raise ValueError(f"{label}卫星数量为 {count}，但 {field} 有 {len(values)} 项，数量必须一致。")

    if mode == "parameters":
        normalized["longitudes"] = [
            normalize_geo_longitude(value, f"{label}.longitudes[{index}]")
            for index, value in enumerate(values)
        ]
        # 参数模式专用于赤道圆形定点轨道；半长轴由STK同步条件确定。
        for key in ("eccentricity", "inclination"):
            normalized[key] = finite_number(config.get(key, 0.0), f"{label}.{key}")
            if normalized[key] != 0.0:
                raise ValueError(f"{label}定点参数模式要求 {key}=0；非理想轨道请使用TLE导入。")
        normalized.pop("semi_major_axis", None)
    else:
        if name_label is None:
            name_label = {"System1": 1, "System2": 2, "System3": 0}.get(label)
        if count and name_label is None:
            raise ValueError(f"{label}：TLE 文件名校验需要指定系统命名标签 name_label。")
        paths, catalog_numbers = [], []
        seen_paths, seen_catalogs = set(), set()
        for index, value in enumerate(values):
            if not isinstance(value, (str, os.PathLike)) or not str(value).strip():
                raise ValueError(f"{label}.tle_files[{index}] 文件路径不能为空。")
            path = (Path(project_root) / value).resolve()
            expected_name = f"GEO_{name_label}_{index}.tle"
            if path.name != expected_name:
                raise ValueError(
                    f"{label}.tle_files[{index}] 必须选择 {expected_name}，"
                    f"当前为 {path.name}。文件名须与平台卫星编号一致。"
                )
            if path in seen_paths:
                raise ValueError(f"{label}重复选择 TLE 文件：{path}")
            if not path.is_file():
                raise ValueError(f"{label}缺少 TLE 文件：{path}")
            try:
                record = read_single_satellite_tle(path)
            except (ValueError, UnicodeError) as exc:
                raise ValueError(f"{label}.tle_files[{index}] 无效：{exc}") from exc
            catalog_number = record["catalog_number"]
            if catalog_number in seen_catalogs:
                raise ValueError(f"{label}重复卫星目录编号：{catalog_number}")
            seen_paths.add(path)
            seen_catalogs.add(catalog_number)
            paths.append(path)
            catalog_numbers.append(catalog_number)
        normalized["tle_files"] = paths
        normalized["ssc_numbers"] = catalog_numbers
        _validate_exact_tle_directory(paths, label)
    return normalized


def validate_leo_satellite_config(config: Mapping, project_root, label="LEO") -> dict:
    """与 GEO 一样按目录、模板推导文件，重建前校验全部输入。"""
    normalized = dict(config)
    normalized["creation_mode"] = satellite_creation_mode(config)
    normalized["orbit_planes"] = parse_nonnegative_int(config.get("orbit_planes", 0), f"{label}轨道面数量")
    normalized["sats_per_plane"] = parse_nonnegative_int(config.get("sats_per_plane", 0), f"{label}每面卫星数量")
    if not normalized["orbit_planes"] or not normalized["sats_per_plane"]:
        return normalized
    if normalized["creation_mode"] == "parameters":
        for key, default in (("semi_major_axis", None), ("eccentricity", 0.001),
                             ("inclination", None), ("phase_factor", 0.0)):
            normalized[key] = finite_number(config.get(key, default), f"{label}.{key}")
        if not 0 <= normalized["eccentricity"] < 1:
            raise ValueError(f"{label}.eccentricity 必须在 [0, 1) 范围内。")
        if not 0 <= normalized["inclination"] <= 180:
            raise ValueError(f"{label}.inclination 必须在 [0, 180] 度范围内。")
        if normalized["semi_major_axis"] * (1 - normalized["eccentricity"]) <= 6378137:
            raise ValueError(f"{label}近地点必须高于地球赤道半径（6378137米）。")
        return normalized
    if not config.get("ephemeris_dir"):
        raise ValueError(f"{label}.ephemeris_dir 不能为空。")
    paths = _expected_tle_paths(Path(project_root), config)
    validate_leo_tle_files(paths, config.get("orbit_planes", 0), config.get("sats_per_plane", 0),
                           config.get("name_prefix", "LEO"), label)
    _validate_existing_files(paths, label)
    _validate_exact_tle_directory(paths, label)
    catalogs = set()
    for path in paths:
        catalog = read_single_satellite_tle(path)["catalog_number"]
        if catalog in catalogs:
            raise ValueError(f"{label}重复卫星目录编号：{catalog}")
        catalogs.add(catalog)
    return normalized


def _normalized_names(file_paths: Iterable[str | os.PathLike]) -> set[str]:
    return {Path(path).name.lower() for path in file_paths}



def _format_name_difference(expected_names: set[str], actual_names: set[str]) -> str:
    missing = sorted(expected_names - actual_names)
    unexpected = sorted(actual_names - expected_names)
    details = []
    if missing:
        details.append("缺少文件：" + "、".join(missing))
    if unexpected:
        details.append("多选或名称不正确：" + "、".join(unexpected))
    return "\n".join(details)


def validate_geo_tle_files(
    file_paths: Sequence[str | os.PathLike],
    satellite_count,
    name_prefix: str = "GEO_1",
    label: str = "系统1",
) -> list[Path]:
    """复制前整组校验 GEO TLE，并按平台卫星编号排序。"""
    count = parse_nonnegative_int(satellite_count, f"{label}卫星数量")
    if len(file_paths) != count:
        raise ValueError(f"{label}需要 {count} 个 TLE 文件，实际选择 {len(file_paths)} 个。")
    paths = [Path(path) for path in file_paths]
    expected_names = {f"{name_prefix}_{index}.tle" for index in range(count)}
    actual_names = {path.name for path in paths}
    if len(actual_names) != len(paths):
        raise ValueError(f"{label}重复选择了同名 TLE 文件。")
    if actual_names != expected_names:
        detail = _format_name_difference(expected_names, actual_names)
        raise ValueError(f"{label} TLE 文件名与卫星数量不对应，编号必须从0连续排列。\n{detail}")
    ordered_paths = sorted(paths, key=lambda path: int(path.stem.rsplit("_", 1)[1]))
    catalogs = set()
    for path in ordered_paths:
        if not path.is_file():
            raise ValueError(f"{label}缺少 TLE 文件：{path}")
        try:
            catalog = read_single_satellite_tle(path)["catalog_number"]
        except (OSError, ValueError, UnicodeError) as exc:
            raise ValueError(f"{label} TLE 文件无效：{path.name}\n{exc}") from exc
        if catalog in catalogs:
            raise ValueError(f"{label}重复卫星目录编号：{catalog}")
        catalogs.add(catalog)
    return ordered_paths


def validate_leo_tle_files(
    file_paths: Sequence[str | os.PathLike],
    orbit_plane_count,
    satellites_per_plane,
    name_prefix: str,
    label: str,
) -> None:
    """校验一颗 LEO 卫星对应一个、且名称与轨道编号匹配的 TLE。"""
    planes = parse_nonnegative_int(orbit_plane_count, f"{label}轨道平面数量")
    sats = parse_nonnegative_int(satellites_per_plane, f"{label}每个轨道平面的卫星数量")
    expected_count = planes * sats
    actual_count = len(file_paths)
    if actual_count != expected_count:
        raise ValueError(
            f"{label}需要 {expected_count} 个 TLE 文件"
            f"（{planes} 个轨道面 × 每面 {sats} 颗），"
            f"实际选择 {actual_count} 个。"
        )

    expected_names = {
        f"{name_prefix}_{plane}_{sat}.tle".lower()
        for plane in range(planes)
        for sat in range(sats)
    }
    actual_names = _normalized_names(file_paths)
    if actual_names != expected_names:
        detail = _format_name_difference(expected_names, actual_names)
        raise ValueError(f"{label} TLE 文件名与轨道配置不对应。\n{detail}")


def validate_flying_trajectory_files(
    file_paths: Sequence[str | os.PathLike],
    terminal_count,
) -> None:
    """校验一台飞行终端对应一个、且内容有效的17列轨迹 CSV。"""
    count = parse_nonnegative_int(terminal_count, "飞行节点数量")
    actual_count = len(file_paths)
    if actual_count != count:
        raise ValueError(
            f"飞行节点数量为 {count}，需要选择 {count} 个轨迹 CSV，"
            f"实际选择 {actual_count} 个。"
        )

    expected_names = {f"flying_terminal_{index}.csv" for index in range(count)}
    actual_names = _normalized_names(file_paths)
    if actual_names != expected_names:
        detail = _format_name_difference(expected_names, actual_names)
        raise ValueError(f"飞行节点轨迹文件名与节点编号不对应。\n{detail}")

    # 延迟导入，避免只校验地面设施时额外加载轨迹转换依赖。
    from Scenario_Create.convert_17col_csv_to_stk import read_17col_csv

    for file_path in file_paths:
        try:
            read_17col_csv(file_path)
        except (FileNotFoundError, ValueError) as exc:
            raise ValueError(f"飞行节点轨迹文件无效：{Path(file_path).name}\n{exc}") from exc


def validate_position_file(
    file_path: str | os.PathLike,
    expected_count,
    label: str,
    expected_file_name: str | None = None,
) -> None:
    """校验单个经纬高位置 CSV 的文件名、格式和有效记录数量。"""
    path = Path(file_path)
    count = parse_nonnegative_int(expected_count, f"{label}数量")
    if expected_file_name and path.name.lower() != expected_file_name.lower():
        raise ValueError(
            f"{label}请选择文件 {expected_file_name}，当前选择为 {path.name}。"
        )
    try:
        positions = load_ground_positions_from_csv(str(path))
    except (FileNotFoundError, ValueError) as exc:
        raise ValueError(f"{label}位置文件无效：{path.name}\n{exc}") from exc
    actual_count = len(positions)
    if actual_count != count:
        raise ValueError(
            f"{label}配置数量为 {count}，"
            f"位置文件 {path.name} 中有 {actual_count} 条有效记录，两者不一致。"
        )


def _expected_tle_paths(project_root: Path, config: Mapping) -> list[Path]:
    planes = parse_nonnegative_int(config.get("orbit_planes", 0), "LEO轨道平面数量")
    sats = parse_nonnegative_int(config.get("sats_per_plane", 0), "LEO每面卫星数量")
    ephemeris_dir = project_root / str(config.get("ephemeris_dir", ""))
    pattern = str(config.get("ephemeris_file_pattern", "{name_prefix}_{plane}_{sat}.tle"))
    name_prefix = str(config.get("name_prefix", "LEO"))
    paths = []
    for plane in range(planes):
        for sat in range(sats):
            file_name = _tle_file_name(pattern, name_prefix=name_prefix, plane=plane, sat=sat)
            paths.append(ephemeris_dir / file_name)
    return paths


def _validate_existing_files(paths: Sequence[Path], label: str) -> None:
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise ValueError(f"{label}缺少 {len(missing)} 个文件：\n" + "\n".join(missing))


def _validate_exact_tle_directory(paths: Sequence[Path], label: str) -> None:
    """校验最终导入目录中既不缺少也不残留多余 TLE。"""
    if not paths:
        return
    expected_names = {path.name.lower() for path in paths}
    directory = paths[0].parent
    actual_names = {
        path.name.lower()
        for path in directory.glob("*")
        if path.is_file() and path.suffix.lower() == ".tle"
    }
    if actual_names != expected_names:
        detail = _format_name_difference(expected_names, actual_names)
        raise ValueError(f"{label}最终导入目录中的 TLE 与配置不对应。\n{detail}")


def validate_scenario_input_files(
    project_root: str | os.PathLike,
    communication_systems: Mapping,
    ground_facilities: Mapping,
) -> None:
    """在启动 STK 前，按正式配置复核最终 Input_Files。"""
    root = Path(project_root).resolve()

    for system_name, system_config in communication_systems.items():
        satellite = system_config.get("satellite", {}) or {}
        if str(satellite.get("constellation_type", "geo")).lower() == "geo":
            validate_geo_satellite_config(satellite, root, system_name)
        if satellite.get("constellation_type") == "leo":
            for key, label in (("leo_polar", "LEO极轨"), ("leo_tilted", "LEO倾斜轨")):
                leo_config = satellite.get(key, {}) or {}
                validate_leo_satellite_config(leo_config, root, label)

        ground_config = system_config.get("ground_station", {}) or {}
        if str(ground_config.get("position_source", "parameter")).lower() == "file":
            position_file = root / str(ground_config.get("position_file", ""))
            validate_position_file(
                position_file,
                ground_config.get("count", 0),
                f"{system_name}地面站",
                expected_file_name=position_file.name,
            )

    fixed_config = ground_facilities.get("fixed_terminals", {}) or {}
    if str(fixed_config.get("position_source", "parameter")).lower() == "file":
        position_file = root / str(fixed_config.get("position_file", ""))
        validate_position_file(
            position_file,
            fixed_config.get("count", 0),
            "固定节点",
            expected_file_name=position_file.name,
        )

    ttc_config = ground_facilities.get("ttc_stations", {}) or {}
    if ttc_config and str(ttc_config.get("position_source", "file")).lower() == "file":
        position_file = root / str(ttc_config.get("position_file", ""))
        validate_position_file(
            position_file,
            ttc_config.get("count", 0),
            "测控站",
            expected_file_name=position_file.name,
        )

    mobile_config = ground_facilities.get("mobile_terminals", {}) or {}
    if mobile_config.get("use_trajectory", False):
        count = parse_nonnegative_int(mobile_config.get("count", 0), "飞行节点数量")
        prefix = str(mobile_config.get("name_prefix", "Flying_Terminal_"))
        trajectory_dir = root / str(mobile_config.get("trajectory_dir", ""))
        attitude_dir = root / str(mobile_config.get("attitude_dir", ""))
        trajectory_pattern = str(
            mobile_config.get("trajectory_file_pattern", "{terminal_name}.e")
        )
        attitude_pattern = str(
            mobile_config.get("attitude_file_pattern", "{terminal_name}.a")
        )
        expected_paths = []
        for index in range(count):
            terminal_name = f"{prefix}{index}"
            expected_paths.extend(
                (
                    trajectory_dir
                    / trajectory_pattern.format(
                        i=index,
                        terminal_name=terminal_name,
                        trajectory_format=mobile_config.get("trajectory_format", "e"),
                    ),
                    attitude_dir
                    / attitude_pattern.format(
                        i=index,
                        terminal_name=terminal_name,
                        attitude_format=mobile_config.get("attitude_format", "a"),
                    ),
                )
            )
        _validate_existing_files(expected_paths, "飞行节点轨迹/姿态文件")
