"""STK 11.6 飞行终端到卫星 Sensor 的 Individual Strand Access 图片导出。"""

import json
import re
import shutil
import sys
import time
from pathlib import Path

import comtypes
from comtypes.client import CreateObject, GetActiveObject, GetBestInterface
from comtypes.gen import STKObjects

CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = CURRENT_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from Config.scenario_config import SCENARIO_CONFIG
from Performance_Analysis.performance_config import ACCESS_TERMINAL_ID, MIN_ELEVATION_ANGLE
from Scenario_Create.scenario_builder import validate_aircraft_external_files
from Performance_Analysis.analysis_3d_styles import clear_route_display, show_access_objects


class AccessReportPro:
    SENSOR_CONSTELLATION = "Satellite_Sensor_Constellation"
    NO_VISIBLE_SATELLITES_MARKER = "NO_VISIBLE_SATELLITES:"
    RESULT_STATUS_FILENAME = "route_visibility_status.json"
    SERVICE_RESULT_DIR = PROJECT_DIR / "Output_Files" / "Access_Service_Path"

    def __init__(self):
        self.app = None
        self.root = None
        self.scenario = None

    def connect_stk(self):
        comtypes.CoInitialize()
        try:
            self.app = GetActiveObject("STK11.Application")
            print("已连接到正在运行的 STK 11")
        except Exception:
            self.app = CreateObject("STK11.Application")
            self.app.Visible = True
            self.app.UserControl = True
            print("已启动 STK 11")
        for _ in range(30):
            try:
                self.root = self.app.Personality2
                self.root.UnitPreferences
                return
            except Exception:
                time.sleep(1)
        raise RuntimeError("STK 11 已启动，但 30 秒内未能取得 Personality2")

    def load_scenario(self):
        # 已连接的 STK 若有当前场景，直接在该场景上分析，不关闭、不重新加载。
        try:
            current = self.root.CurrentScenario
            if current is not None:
                current = GetBestInterface(current)
                if str(current.InstanceName).strip():
                    self.scenario = current
                    print(f"直接使用 STK 当前场景: {current.InstanceName}")
                    return
        except Exception:
            pass

        # 只有 STK 当前没有场景时，才加载场景创建阶段保存的 .sc 文件。
        scenario_path = (
            PROJECT_DIR / "Scenario_Create" / "scenarios" / f"{SCENARIO_CONFIG['name']}.sc"
        ).resolve()
        if not scenario_path.is_file():
            raise FileNotFoundError(f"场景文件不存在: {scenario_path}")
        self.root.LoadScenario(str(scenario_path))
        self.scenario = GetBestInterface(self.root.CurrentScenario)
        print(f"已加载场景: {scenario_path}")

    def _object(self, path, description):
        try:
            return GetBestInterface(self.root.GetObjectFromPath(path))
        except Exception as error:
            raise RuntimeError(f"{description}不存在: {path}") from error

    def _to_epsec(self, value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return float(self.root.ConversionUtility.ConvertDate("UTCG", "EpSec", str(value)))

    def _member_object(self, member):
        if hasattr(member, "ClassType"):
            return GetBestInterface(member)
        if hasattr(member, "LinkedObject"):
            return GetBestInterface(member.LinkedObject)
        path = str(getattr(member, "Path", member)).strip()
        if not path.startswith("*/"):
            path = "*/" + path.lstrip("/")
        return GetBestInterface(self.root.GetObjectFromPath(path))

    def validate_inputs(self, terminal_id):
        aircraft = self._object(f"*/Aircraft/{terminal_id}", "指定 Aircraft ")
        if int(aircraft.ClassType) != int(STKObjects.eAircraft):
            raise RuntimeError(f"{terminal_id} 不是 Aircraft")
        aircraft_model = aircraft.QueryInterface(STKObjects.IAgAircraft)
        if int(aircraft_model.RouteType) != int(STKObjects.ePropagatorStkExternal):
            raise RuntimeError("Aircraft Route 不是 STK External")
        route = aircraft_model.Route.QueryInterface(STKObjects.IAgVePropagatorStkExternal)
        ephemeris_path = Path(str(route.Filename)).resolve()
        if not ephemeris_path.is_file():
            raise RuntimeError(f"Aircraft 外部轨迹未加载或文件不存在: {ephemeris_path}")

        if int(aircraft_model.AttitudeType) != int(STKObjects.eAttitudeStandard):
            raise RuntimeError("Aircraft Attitude 不是 Standard")
        standard = aircraft_model.Attitude.QueryInterface(STKObjects.IAgVeRouteAttitudeStandard)
        external = standard.External.QueryInterface(STKObjects.IAgVeAttExternal)
        attitude_path = Path(str(external.FilePath)).resolve()
        if not bool(external.Enabled) or not attitude_path.is_file():
            raise RuntimeError(f"Aircraft 外部姿态未启用或文件不存在: {attitude_path}")

        validate_aircraft_external_files(
            str(ephemeris_path), str(attitude_path), SCENARIO_CONFIG
        )

        scenario_start = self._to_epsec(self.scenario.StartTime)
        scenario_stop = self._to_epsec(self.scenario.StopTime)
        attitude_start = self._to_epsec(external.StartTime)
        attitude_stop = self._to_epsec(external.StopTime)
        if attitude_start > scenario_start + 1.0e-6 or attitude_stop < scenario_stop - 1.0e-6:
            raise RuntimeError("外部姿态有效时间没有覆盖完整场景")

        terminal_sensor = self._object(
            f"*/Aircraft/{terminal_id}/Sensor/{terminal_id}_Sensor", "飞行终端 Sensor "
        )
        if int(terminal_sensor.ClassType) != int(STKObjects.eSensor):
            raise RuntimeError("飞行终端子对象不是 Sensor")

        constellation = self._object(
            f"*/Constellation/{self.SENSOR_CONSTELLATION}", "卫星 Sensor 星座 "
        )
        count = int(constellation.Objects.Count)
        if count <= 0:
            raise RuntimeError(f"{self.SENSOR_CONSTELLATION} 为空")
        for index in range(count):
            member = self._member_object(constellation.Objects.Item(index))
            if int(member.ClassType) != int(STKObjects.eSensor):
                raise RuntimeError(
                    f"{self.SENSOR_CONSTELLATION} 含非 Sensor 成员: {member.InstanceName}"
                )
        return aircraft, terminal_sensor, constellation

    @staticmethod
    def _clean_generated_directory(output_dir, expected_parent):
        output_dir = output_dir.resolve()
        if output_dir.parent != expected_parent.resolve():
            raise RuntimeError(f"拒绝清理非预期目录: {output_dir}")
        output_dir.mkdir(parents=True, exist_ok=True)
        for entry in output_dir.iterdir():
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(str(entry))
            else:
                entry.unlink()
        return output_dir

    def _clean_output_directories(self):
        access_dir = self._clean_generated_directory(
            PROJECT_DIR / "Output_Files" / "Access" / "Flying_Terminal",
            PROJECT_DIR / "Output_Files" / "Access",
        )
        service_dir = self._clean_generated_directory(
            self.SERVICE_RESULT_DIR, PROJECT_DIR / "Output_Files"
        )
        return access_dir, service_dir

    def _clear_previous_route_lines(self):
        """Restore the 3D view before running visibility analysis."""
        clear_route_display(self.root, self.scenario)

    def _run_service_path_analysis(self, report_path, service_dir):
        # The original single-TXT scripts live in the project, so this works
        # independently of the caller's working directory or desktop layout.
        pipeline_dir = CURRENT_DIR / "Access_single_txt"
        if str(pipeline_dir) not in sys.path:
            sys.path.insert(0, str(pipeline_dir))
        import stk_run_pipeline

        launch_time = str(self.scenario.StartTime)
        try:
            stk_run_pipeline.doppler.parse_utcg(launch_time)
        except ValueError:
            launch_time = str(self.root.ConversionUtility.ConvertDate(
                "EpSec", "UTCG", launch_time
            ))
        result = stk_run_pipeline.main([
            "--input", str(report_path),
            "--work-dir", str(service_dir),
            "--launch-time", launch_time,
        ])
        if result != 0:
            raise RuntimeError(
                f"最长累计服务路径、多普勒或时延分析未完成（返回码 {result}）；"
                f"请查看 {service_dir / 'data' / 'pipeline_status.json'}"
            )
        plot_dir = service_dir
        expected = (
            "uplink_doppler_analysis.png",
            "downlink_doppler_analysis.png",
            "propagation_delay_analysis.png",
        )
        missing = [name for name in expected if not (plot_dir / name).is_file()]
        if missing:
            raise RuntimeError(f"服务路径分析缺少结果图: {', '.join(missing)}")
        print(f"航线可见性及服务路径分析全部完成: {service_dir}")

    def _clean_previous_analysis_objects(self):
        """删除平台旧 Chain 和覆盖图形，保留场景基础对象。"""
        removed_names = []
        children = self.scenario.Children
        for index in range(int(children.Count) - 1, -1, -1):
            try:
                child = GetBestInterface(children.Item(index))
                name = str(getattr(child, "InstanceName", ""))
                is_chain = int(getattr(child, "ClassType")) == int(STKObjects.eChain)
                is_coverage = int(getattr(child, "ClassType")) == int(
                    STKObjects.eCoverageDefinition
                )
                if (
                    (is_chain and name.startswith("Chain_Flying_Terminal_"))
                    or (is_coverage and name == "CoverageDefinition1")
                ):
                    child.Unload()
                    removed_names.append(name)
            except Exception:
                continue
        print(
            "已清理历史航线可见性对象: "
            + (", ".join(removed_names) if removed_names else "无")
        )

    @staticmethod
    def _count_strand_access_intervals(chain):
        """返回 Chain 中所有可达 Strand 的有效时间区间总数。"""
        strand_intervals = chain.Vgt.EventIntervalCollections.Item(
            "StrandAccessIntervals"
        )
        result = strand_intervals.FindIntervalCollection()
        if not bool(result.IsValid):
            return 0

        interval_count = 0
        collections = result.IntervalCollections
        for index in range(int(collections.Count)):
            interval_count += int(collections.Item(index).Count)
        return interval_count

    @staticmethod
    def _build_no_visible_satellites_message():
        return (
            "航线可见性分析已完成。当前场景时间范围内，所选终端与卫星星座"
            "之间未形成有效可见区间，因此本次无可见卫星，未生成可见性结果图。"
        )

    def run(self, terminal_id, min_elevation_angle):
        self._clear_previous_route_lines()
        output_dir, service_dir = self._clean_output_directories()
        self._clean_previous_analysis_objects()
        aircraft, terminal_sensor, constellation = self.validate_inputs(terminal_id)
        elevation_value = float(min_elevation_angle)
        # 父 Aircraft 与实际加入 Chain 的终端 Sensor 使用同一仰角门限。
        # 这样约束既参与父对象几何判断，也能在 Sensor 的 Constraints 页面回读。
        self.root.ExecuteCommand(
            f"SetConstraint */Aircraft/{terminal_id} ElevationAngle Min "
            f"{elevation_value:g}"
        )
        self.root.ExecuteCommand(
            f"SetConstraint */Aircraft/{terminal_id}/Sensor/{terminal_id}_Sensor "
            f"ElevationAngle Min {elevation_value:g}"
        )
        print(
            f"已设置最小仰角约束: Aircraft/{terminal_id} 及其 Sensor = "
            f"{elevation_value:g} deg"
        )

        chain_name = f"Chain_{terminal_id}_Pro"
        chain = GetBestInterface(self.scenario.Children.New(STKObjects.eChain, chain_name))
        chain.Objects.AddObject(terminal_sensor)
        chain.Objects.AddObject(constellation)
        if int(chain.Objects.Count) != 2:
            chain.Unload()
            raise RuntimeError("Chain 成员数不为 2")
        linked_first = self._member_object(chain.Objects.Item(0))
        linked_second = self._member_object(chain.Objects.Item(1))
        if (
            int(linked_first.ClassType) != int(STKObjects.eSensor)
            or linked_first.InstanceName != f"{terminal_id}_Sensor"
            or int(linked_second.ClassType) != int(STKObjects.eConstellation)
            or linked_second.InstanceName != self.SENSOR_CONSTELLATION
        ):
            chain.Unload()
            raise RuntimeError("Chain 成员类型或顺序不符合新版 Access 约定")
        chain.ComputeAccess()

        access_interval_count = self._count_strand_access_intervals(chain)
        print(f"航线可见性有效区间数: {access_interval_count}")
        if access_interval_count == 0:
            message = self._build_no_visible_satellites_message()
            status_path = output_dir / self.RESULT_STATUS_FILENAME
            status_path.write_text(
                json.dumps(
                    {
                        "status": "no_visible_satellites",
                        "message": message,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(message.replace("\n", " "))
            show_access_objects(self.root, self.scenario, terminal_id, set())
            # 单行状态协议供父界面识别；换行符在界面侧还原。
            encoded_message = message.replace("\r", "").replace("\n", r"\n")
            print(f"{self.NO_VISIBLE_SATELLITES_MARKER}{encoded_message}")
            return None

        output_path = output_dir / f"{terminal_id}_individual_strand_access.png"
        started_ns = time.time_ns()
        self.root.ExecuteCommand(
            f'GraphCreate */Chain/{chain_name} Type Save Style "Individual Strand Access" '
            f'File "{output_path}" OutputSize 1600 900'
        )
        if not output_path.is_file():
            raise RuntimeError(f"GraphCreate 未生成 PNG: {output_path}")
        stat = output_path.stat()
        if stat.st_size <= 0 or stat.st_mtime_ns < started_ns - 2_000_000_000:
            raise RuntimeError(f"PNG 为空或不是本次运行生成: {output_path}")
        print(f"Individual Strand Access 图片已生成: {output_path}")
        report_path = output_dir / f"{terminal_id}_individual_strand_access.txt"
        started_ns = time.time_ns()
        self.root.ExecuteCommand(
            f'ReportCreate */Chain/{chain_name} Type Save Style "Individual Strand Access" '
            f'File "{report_path}"'
        )
        if not report_path.is_file():
            raise RuntimeError(f"ReportCreate 未生成 TXT: {report_path}")
        stat = report_path.stat()
        if stat.st_size <= 0 or stat.st_mtime_ns < started_ns - 2_000_000_000:
            raise RuntimeError(f"TXT 为空或不是本次运行生成: {report_path}")
        print(f"Individual Strand Access TXT 已生成: {report_path}")
        try:
            report_text = report_path.read_text(encoding="utf-8-sig", errors="replace")
            visible_satellites = set(
                re.findall(
                    rf"(?m)^\s*{re.escape(terminal_id)}/\S+\s+to\s+([^/\s]+)/",
                    report_text,
                )
            )
            show_access_objects(self.root, self.scenario, terminal_id, visible_satellites)
        except Exception as error:
            print(f"警告: 更新航线可见性三维显示失败: {error}")
        self._run_service_path_analysis(report_path, service_dir)
        return output_path


def main():
    analyzer = AccessReportPro()
    try:
        analyzer.connect_stk()
        analyzer.load_scenario()
        analyzer.run(ACCESS_TERMINAL_ID, MIN_ELEVATION_ANGLE)
        return True
    except Exception as error:
        print(f"Access Pro 分析失败: {error}")
        return False


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
