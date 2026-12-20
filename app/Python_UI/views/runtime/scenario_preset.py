# -*- coding: utf-8 -*-
"""默认参数设置：每个 TXT 只包含一个子模块，仅读取和回填当前页面。"""

import configparser
import filecmp
import shutil
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from PyQt5.QtCore import QLocale, Qt
from PyQt5.QtWidgets import QComboBox

from Scenario_Create import convert_17col_csv_to_stk as trajectory
from Scenario_Create import input_validator as checks
from ..pages import secure_import


# 默认参数设置开始：TXT 用普通键值对，只读取数据，不执行文件中的代码。
ROOT = Path(secure_import.project_target_dir()).resolve()
INPUT = ROOT / "Input_Files"
PRESET_DIR = INPUT / "Scenario_Presets"
POSITION_FILES = {
    "fixed_trajectory_file": ("fixed_terminal_count", "Ground_Terminals_Position.csv"),
    "ttc_position_file": ("ttc_station_count", "TTC_Stations_Position.csv"),
}


# 默认参数设置：旧节点 TXT 的手填轨迹参数仅用于兼容，导入轨迹时不校验、不回填。
LEGACY_FLIGHT_FIELDS = {
    "flying_start_longitude", "flying_start_latitude", "flying_start_altitude",
    "flying_target_longitude", "flying_target_latitude", "flying_target_altitude",
    "flying_speed", "flying_acceleration",
}


def _check_keys(data, required, optional=()):
    missing = set(required) - data.keys()
    unknown = data.keys() - set(required) - set(optional)
    if missing:
        raise ValueError("缺少：" + "、".join(sorted(missing)))
    if unknown:
        raise ValueError("无法识别：" + "、".join(sorted(unknown)))


def _read_preset(path, section):
    config = configparser.ConfigParser(interpolation=None, delimiters=("=",))
    config.optionxform = str
    try:
        config.read_string(path.read_text(encoding="utf-8-sig"), source=path.name)
    except UnicodeError as exc:
        raise ValueError("请将场景 TXT 另存为 UTF-8 编码。") from exc
    except configparser.Error as exc:
        raise ValueError(f"TXT 格式有误，请检查分区、重复字段和等号。\n{exc}") from exc
    if config.defaults():
        raise ValueError("请在各分区中单独填写参数，不要使用 [DEFAULT]。")
    # 默认参数设置：拒绝错页文件和旧版多分区文件，校验通过前不修改界面和输入文件。
    if config.sections() != [section]:
        raise ValueError(f"当前页面只接受包含 [{section}] 单个分区的 TXT。"
                         f"请从 Scenario_Presets/{section} 选择对应文件。")
    return dict(config[section])


def _validate_times(times):
    """默认参数设置：只检查仿真时间，返回时长（秒）。"""
    _check_keys(times, {"start_time", "stop_time"})
    dates = []
    for key in ("start_time", "stop_time"):
        try:
            times[key] = trajectory.parse_scenario_epoch(times[key])
        except ValueError as exc:
            raise ValueError(f"[scenario] {key}：{exc}") from exc
        dt = QLocale.c().toDateTime(times[key], "dd MMM yyyy HH:mm:ss.zzz")
        if not dt.isValid():
            raise ValueError(f"[scenario] {key} 时间无效。")
        dt.setTimeSpec(Qt.UTC)
        dates.append(dt)
    duration = dates[0].msecsTo(dates[1]) / 1000
    if duration <= 0:
        raise ValueError("[scenario] 仿真结束时间必须晚于开始时间。")
    return duration


def _validate_page(page, values):
    # 默认参数设置：跟随实际编辑框和单选按钮校验，避免漏掉经度、范围上下限等隐藏项。
    required = page.field_editors.keys() | page.mode_radios.keys()
    if "ttc_position_file" in page.import_buttons:
        required.add("ttc_position_mode")
    # 默认参数设置：飞行节点与测控站一样仅支持导入，固定节点仍可选参数配置。
    if "flying_position_mode" in page.mode_radios:
        if values.get("flying_position_mode") != "import":
            raise ValueError("飞行节点位置仅支持导入轨迹，请设置 flying_position_mode = import。")
        required -= LEGACY_FLIGHT_FIELDS
        for key in LEGACY_FLIGHT_FIELDS:
            values.pop(key, None)
    _check_keys(values, required, page.import_buttons)
    if values.get("ttc_position_mode", "import") != "import":
        raise ValueError("测控站位置只支持 import。")
    for key, radios in page.mode_radios.items():
        other = radios.get("parameter_mode_value", "parameter")
        if values[key] not in ("import", other):
            raise ValueError(f"{key} 只能填写 {other} 或 import。")
    for key, editor in page.field_editors.items():
        if key in LEGACY_FLIGHT_FIELDS:  # 默认参数设置：轨迹数据只从 CSV 获取。
            continue
        number = checks.finite_number(values[key], key)
        if key.endswith("_count"):
            values[key] = str(checks.parse_nonnegative_int(values[key], key))
        if isinstance(editor, QComboBox) and editor.findText(values[key]) < 0:
            raise ValueError(f"{key} 超出界面可选范围。")
        if key.startswith("geo_satellite") and key.endswith("_longitude"):
            checks.normalize_geo_longitude(number, key)
        elif "longitude" in key and abs(number) > 180:
            raise ValueError(f"{key} 经度必须在 -180 到 180 度之间。")
        if "latitude" in key and abs(number) > 90:
            raise ValueError(f"{key} 纬度必须在 -90 到 90 度之间。")
        if key.endswith("_min") and number > float(values[key[:-3] + "max"]):
            raise ValueError(f"{key} 下限不能大于上限。")
        if key.endswith(("_carrier_frequency", "_bandwidth", "_beam_width")) and number <= 0:
            raise ValueError(f"{key} 必须大于 0。")
    for prefix in ("polar", "tilted"):
        if values.get(prefix + "_position_mode") == "parameter":
            checks.validate_leo_satellite_config({
                "creation_mode": "parameters",
                "orbit_planes": values[prefix + "_orbit_plane_count"],
                "sats_per_plane": values[prefix + "_satellite_count"],
                "semi_major_axis": float(values[prefix + "_semi_major_axis"]) * 1000,
                "eccentricity": values[prefix + "_eccentricity"],
                "inclination": values[prefix + "_inclination"],
            }, ROOT, prefix)


def _scan(path, scanner):
    if scanner and not scanner.scan_file_detail(str(path)).is_clean:
        raise ValueError(f"文件未通过安全扫描：{path.name}")


def _sources(value, suffix, scanner):
    if not value:
        raise ValueError("已选择导入，请填写对应文件或目录。")
    location = Path(value)
    if location.drive or location.root:
        raise ValueError("请使用以 Input_Files 或 Source_Files 开头的项目相对路径。")
    # 默认参数设置：兼容原 TXT 的 Full 和 One 路径，均直接读取现有输入文件。
    # 继续严格校验实际数量，不补文件、不截取记录、不生成示例数据目录。
    parts = location.parts
    if (len(parts) >= 5 and parts[:2] == ("Input_Files", "Scenario_Preset_Data")
            and parts[2] in ("Full", "One") and parts[3] in ("System", "Terminal")):
        location = Path("Input_Files", *parts[3:])
    path = (ROOT / location).resolve()

    def check_location(item):
        if not any(item.resolve().is_relative_to(folder) for folder in (INPUT, ROOT / "Source_Files")):
            raise ValueError("文件必须位于 app 下的 Input_Files 或 Source_Files。")

    check_location(path)
    if suffix and path.is_dir():
        files = sorted(path.glob("*" + suffix))
    else:
        files = [path]
    if not files:
        raise ValueError(f"目录中没有 {suffix} 文件：{path}")
    for item in files:
        check_location(item)
        if not item.is_file() or item.suffix.lower() != (suffix or ".csv"):
            raise ValueError(f"找不到所需的 {suffix or '.csv'} 文件：{item}")
        _scan(item, scanner)
    return files


def _prepare_files(section, page, key, values, sources, changes):
    # 默认参数设置：复用手动导入的目录及校验器。仅准备当前子模块的数据。
    target = Path(page._import_target_dir_for_file_key(key))
    if key == "flying_trajectory_file":
        # 默认参数设置：此处只导入并校验节点 CSV，不读取或更改仿真时间页。
        target = INPUT / "Terminal" / "Flying_Terminal" / "Trajectory"
        checks.validate_flying_trajectory_files(sources, values["flying_terminal_count"])
    elif key == "geo_ephemeris_file":
        prefix = f"GEO_{page.GEO_NAME_LABELS[page.system_key]}"
        sources = checks.validate_geo_tle_files(sources, values["geo_satellite_count"], prefix, page.system_key)
    elif key.endswith("_ephemeris_file"):
        prefix = key.split("_")[0]
        checks.validate_leo_tle_files(
            sources, values[prefix + "_orbit_plane_count"], values[prefix + "_satellite_count"],
            "LEO_" + prefix.title(), prefix,
        )
        catalogs = {checks.read_single_satellite_tle(p)["catalog_number"] for p in sources}
        if len(catalogs) != len(sources):
            raise ValueError("星历中存在重复的卫星目录编号。")
    else:
        source = sources[0]
        if key.endswith("_pattern_file"):
            checks.validate_pattern_file(source)
            name = "Pattern.csv"
        else:
            if key == "ground_position_file":
                count_key = "ground_station_count"
                name = f"Ground_Stations_{section.capitalize()}_Position.csv"
            else:
                count_key, name = POSITION_FILES[key]
            label = {"fixed_terminal_count": "固定节点", "ttc_station_count": "测控站"}.get(count_key, "地面站")
            checks.validate_position_file(source, values[count_key], label, expected_file_name=name)
        changes[target / name] = source
        return str(target / name)

    destinations = {target / p.name: p for p in sources}
    # 多文件导入替换同类旧数据，其他类型的文件原样保留。
    group = "Flying_Terminal_*.csv" if key == "flying_trajectory_file" else "*.tle"
    for old in target.glob(group):
        if old.is_file() and old not in destinations:
            changes[old] = None
    changes.update(destinations)
    return [str(p) for p in destinations]


def _install_files(changes, work):
    # 默认参数设置：先备齐所有新文件。替换失败时逆序恢复，避免本页仅部分文件被替换。
    pending = {}
    for index, (target, source) in enumerate(changes.items()):
        if not target.resolve().is_relative_to(INPUT):
            raise ValueError(f"无效的导入目录：{target.parent}")
        if source and target.is_file() and (
            target == source or filecmp.cmp(target, source, shallow=False)
        ):
            continue
        staged = work / f"new_{index}" if source else None
        if source:
            shutil.copyfile(source, staged)
        pending[target] = staged
    # 默认参数设置：按原目录结构保留本次替换的 CSV、TLE、星历 .e 和姿态 .a。
    backup = INPUT / "UI" / "Scenario_Backups" / uuid4().hex
    with ExitStack() as rollback:
        for target, staged in pending.items():
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_file():
                old = backup / target.relative_to(INPUT)
                old.parent.mkdir(parents=True, exist_ok=True)
                target.replace(old)
                rollback.callback(old.replace, target)
            if staged:
                staged.replace(target)
                rollback.callback(target.unlink, missing_ok=True)
        rollback.pop_all()


def _fill_page(page, values, imported):
    for key, editor in page.field_editors.items():
        if key in LEGACY_FLIGHT_FIELDS:  # 默认参数设置：保留隐藏编辑框原值。
            continue
        if isinstance(editor, QComboBox):
            editor.setCurrentText(values[key])
        else:
            editor.setText(values[key])
    for key, radios in page.mode_radios.items():
        radios["import" if values[key] == "import" else "parameter"].setChecked(True)
    page.import_file_paths.clear()
    page.import_file_paths.update(imported)
    for key, button in page.import_buttons.items():
        paths = imported.get(key)
        multiple = key.endswith("_ephemeris_file")
        button.setProperty("importedFilePaths", paths if multiple else None)
        button.setProperty("importedFilePath", None if multiple else paths)
        button.setProperty("importedSourceFilePath", paths if isinstance(paths, str) else None)
        if isinstance(paths, list):
            button.setToolTip(f"已导入 {len(paths)} 个文件\n{Path(paths[0]).parent}")
        else:
            button.setToolTip(paths or "")


# 默认参数设置：单页入口不接收其他页面的对象，避免跨页回填或清空其他页的导入记录。
def load_page_defaults(path, section, page):
    path = Path(path)
    if path.suffix.lower() != ".txt":
        raise ValueError("请选择 .txt 参数文件。")
    scanner = secure_import.FileScanner() if secure_import.ENABLE_FILE_SECURITY_SCAN else None
    _scan(path, scanner)
    values = _read_preset(path, section)
    if section == "scenario":
        _validate_times(values)
        page.start_time_edit.setText(values["start_time"])
        page.stop_time_edit.setText(values["stop_time"])
        return

    _validate_page(page, values)
    imported, changes = {}, {}
    for key in page.import_buttons:
        mode = ("ttc_position_mode" if key == "ttc_position_file"
                else page._mode_key_for_import_file(key))
        if values[mode] != "import":
            continue
        suffix = ".tle" if key.endswith("_ephemeris_file") else None
        if key == "flying_trajectory_file":
            suffix = ".csv"
        try:
            sources = _sources(values.get(key), suffix, scanner)
            imported[key] = _prepare_files(section, page, key, values, sources, changes)
        except (ValueError, OSError) as exc:
            raise ValueError(f"[{section}] {key}\n{exc}") from exc
    if changes:
        with TemporaryDirectory(dir=INPUT, prefix=".preset_") as temp:
            _install_files(changes, Path(temp))
    _fill_page(page, values, imported)


def sync_default_trajectories(ui_values):
    """默认参数设置：点击参数配置后，才将节点轨迹和最终仿真时间合并。"""
    terminal = ui_values["terminal"]
    if terminal.get("flying_position_mode") != "import":
        return
    # 只改仿真时间且本次未导入节点时，不重读或改写其他场景遗留的节点文件。
    selected = terminal.get("flying_trajectory_file")
    if not selected:
        return
    count = checks.parse_nonnegative_int(terminal["flying_terminal_count"], "飞行节点数量")
    times = {key: ui_values[key] for key in ("start_time", "stop_time")}
    duration = _validate_times(times)
    start = times["start_time"]
    target = INPUT / "Terminal" / "Flying_Terminal" / "Trajectory"
    sources = [Path(secure_import.resolve_project_path(path)) for path in selected]
    checks.validate_flying_trajectory_files(sources, count)
    changes = {}
    with TemporaryDirectory(dir=INPUT, prefix=".preset_") as temp:
        work = Path(temp)
        for source in sources:
            track = trajectory.read_17col_csv(source)
            if track.times_s[0] > 0 or track.times_s[-1] < duration:
                raise ValueError(f"{source.name} 的轨迹未覆盖仿真所需的 0 至 {duration:g} 秒。")
            samples = trajectory.convert_track(track)
            # 使用最终提交的时间，允许先设置节点再选择时间文件。
            e, a = work / (track.name + ".e"), work / (track.name + ".a")
            trajectory.write_output_pair(
                e, a, trajectory.build_ephemeris_text(samples, start),
                trajectory.build_attitude_text(samples, start),
            )
            changes[target.parent / "Flying_Terminal_Ephemeris" / e.name] = e
            changes[target.parent / "Flying_Terminal_Attitude" / a.name] = a
        _install_files(changes, work)
# 默认参数设置结束
