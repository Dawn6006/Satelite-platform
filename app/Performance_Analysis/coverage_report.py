import os
import shutil
import sys
import time
import comtypes
from comtypes.client import CreateObject, GetActiveObject, GetBestInterface
from comtypes.gen import STKObjects
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from performance_config import (
    COVERAGE_MAX_LATITUDE,
    COVERAGE_MAX_LONGITUDE,
    COVERAGE_MIN_LATITUDE,
    COVERAGE_MIN_LONGITUDE,
    COVERAGE_RESOLUTION,
    COVERAGE_AT_LEAST_N,
    COVERAGE_ANALYSIS_MODE_OPTIONS,
    COVERAGE_SATELLITE_PREFIX_MAP,
)
from analysis_3d_styles import clear_route_display

class CoverageAnalyzer:
    def __init__(self):
        self.root = None
        self.scenario = None
        self.app = None

    def connect_stk(self):
        try:
            comtypes.CoInitialize()
        except Exception:
            pass
        try:
            self.app = GetActiveObject("STK11.Application")
            self.root = self._wait_for_root(self.app)
            print("已连接到已打开的 STK11 实例")
            return True
        except Exception as error:
            print(f"未找到已打开的 STK11 实例，尝试自动启动: {error}")
        try:
            self.app = CreateObject("STK11.Application")
            try:
                self.app.Visible = True
                self.app.UserControl = True
            except Exception:
                pass
            self.root = self._wait_for_root(self.app)
            print("已自动启动新的 STK11 实例")
            return True
        except Exception as create_error:
            print(f"连接STK失败: {create_error}")
            return False

    @staticmethod
    def _wait_for_root(app, max_wait_seconds=30):
        try:
            app.Visible = True
            app.UserControl = True
        except Exception:
            pass
        for _ in range(max_wait_seconds):
            try:
                root = app.Personality2
                root.UnitPreferences
                return root
            except Exception:
                time.sleep(1)
        raise RuntimeError("STK11 startup timed out before Personality2 was ready.")

    def _hide_global_labels(self):
        try:
            self.root.ExecuteCommand("Graphics * Label Show Off")
            print("已关闭 STK 全局对象标签显示")
        except Exception as error:
            print(f"警告: 关闭 STK 对象标签失败: {error}")

    def clear_previous_route_lines(self):
        """Restore the 3D view before running coverage analysis."""
        clear_route_display(self.root, self.scenario)

    def load_or_use_current_scenario(self, scenario_path, expected_name="StarLink_Communication_Scenario"):
        try:
            try:
                current = self.root.CurrentScenario
                if current is not None:
                    current = GetBestInterface(current)
                    if str(current.InstanceName).strip():
                        self.scenario = current
                        print(f"直接使用 STK 当前场景: {current.InstanceName}")
                        self._hide_global_labels()
                        return True
            except Exception:
                pass
            if not os.path.exists(scenario_path):
                print(f"???????: {scenario_path}")
                return False
            scenario_abs_path = os.path.abspath(scenario_path)
            last_error = None
            for attempt in range(1, 4):
                try:
                    self.root.LoadScenario(scenario_abs_path)
                    last_error = None
                    break
                except Exception as error:
                    last_error = error
                    print(f"LoadScenario attempt {attempt} failed; retrying after STK finishes initializing: {error}")
                    time.sleep(2)
            if last_error is not None:
                raise last_error
            self.scenario = None
            for _ in range(20):
                try:
                    current = self.root.CurrentScenario
                    if current is not None:
                        self.scenario = GetBestInterface(current)
                        break
                except Exception:
                    pass
                time.sleep(1)
            if self.scenario is None:
                raise RuntimeError("STK accepted LoadScenario, but CurrentScenario was not available.")
            print(f"?????: {self.scenario.InstanceName}")
            self._hide_global_labels()
            return True
        except Exception as error:
            print(f"??/??????: {error}")
            return False

    def create_coverage_definition(self):
        try:
            coverage_name = "CoverageDefinition1"
            try:
                old_cov = self.scenario.Children.Item(coverage_name)
                old_cov.Unload()
                print(f"已删除旧CoverageDefinition: {coverage_name}")
            except Exception:
                pass
            cov_raw = self.scenario.Children.New(STKObjects.eCoverageDefinition, coverage_name)
            coverage = GetBestInterface(cov_raw).QueryInterface(STKObjects.IAgCoverageDefinition)
            coverage.Interval.UseScenarioInterval = True
            print(f"创建CoverageDefinition成功: {coverage_name}")
            return True
        except Exception as error:
            print(f"创建CoverageDefinition失败: {error}")
            return False

    def clean_previous_analysis_objects(self):
        """删除平台旧覆盖对象和航线可见性 Chain，保留基础对象。"""
        removed_names = []
        children = self.scenario.Children
        for index in range(int(children.Count) - 1, -1, -1):
            try:
                child = GetBestInterface(children.Item(index))
                name = str(getattr(child, "InstanceName", ""))
                is_coverage = int(getattr(child, "ClassType")) == int(
                    STKObjects.eCoverageDefinition
                )
                is_access_chain = (
                    int(getattr(child, "ClassType")) == int(STKObjects.eChain)
                    and name.startswith("Chain_Flying_Terminal_")
                )
                if (is_coverage and name == "CoverageDefinition1") or is_access_chain:
                    child.Unload()
                    removed_names.append(name)
            except Exception:
                continue
        print(
            "已清理历史区域覆盖对象: "
            + (", ".join(removed_names) if removed_names else "无")
        )

    def set_coverage_grid(self, min_latitude, max_latitude, min_longitude, max_longitude, resolution=6.0):
        try:
            coverage = GetBestInterface(self.scenario.Children.Item("CoverageDefinition1"))
            grid = GetBestInterface(coverage.Grid)
            grid.BoundsType = STKObjects.eBoundsLatLonRegion
            bounds = GetBestInterface(grid.Bounds)
            bounds.MinLatitude = float(min_latitude)
            bounds.MaxLatitude = float(max_latitude)
            bounds.MinLongitude = float(min_longitude)
            bounds.MaxLongitude = float(max_longitude)
            grid.ResolutionType = STKObjects.eResolutionLatLon
            resolution_obj = GetBestInterface(grid.Resolution)
            resolution_obj.LatLon = float(resolution)
            print(
                f"Coverage Grid 设置成功: "
                f"Lat {min_latitude}~{max_latitude}, "
                f"Lon {min_longitude}~{max_longitude}, "
                f"Resolution={resolution} deg"
            )
            return True
        except Exception as error:
            print(f"设置Grid失败: {error}")
            return False

    def set_coverage_assets(self, mode="All_Satellites"):
        """
        配置 CoverageDefinition 的资产列表。
        Args:
            mode: 分析模式
                - "All_Satellites": 全部卫星
                - "GEO_only": 仅 GEO 卫星
                - "LEO_Tilted_only": 仅 LEO 倾斜轨道卫星
                - "LEO_Polar_only": 仅 LEO 极轨卫星
        """
        try:
            coverage = GetBestInterface(self.scenario.Children.Item("CoverageDefinition1"))
            try:
                coverage.AssetList.RemoveAll()
            except Exception:
                pass
            sensor_const = None
            children = self.scenario.Children
            for index in range(children.Count):
                obj = children.Item(index)
                if obj.InstanceName == "Satellite_Sensor_Constellation":
                    sensor_const = GetBestInterface(obj)
                    break
            if sensor_const is None:
                print("未找到Satellite_Sensor_Constellation")
                return False
            objects = sensor_const.Objects
            if objects.Count == 0:
                print("Satellite_Sensor_Constellation中没有卫星Sensor")
                return False
            # 根据父卫星名称筛选卫星 Sensor
            prefix = COVERAGE_SATELLITE_PREFIX_MAP.get(mode)
            added_count = 0
            for index in range(objects.Count):
                sensor_link = objects.Item(index)
                sensor_path = str(sensor_link.Path)
                if int(sensor_link.Type) != int(STKObjects.eSensor):
                    print(f"Satellite_Sensor_Constellation含非Sensor成员: {sensor_path}")
                    return False
                if not bool(coverage.AssetList.CanAssignAsset(sensor_path)):
                    print(f"CoverageDefinition不能把该Sensor设为资产: {sensor_path}")
                    return False
                # 筛选逻辑
                if mode == "All_Satellites":
                    coverage.AssetList.Add(sensor_path)
                    added_count += 1
                elif prefix and prefix in sensor_path:
                    coverage.AssetList.Add(sensor_path)
                    added_count += 1
            print(f"已添加 {added_count} 个卫星Sensor到 Coverage 资产列表 (模式: {mode})")
            if added_count == 0:
                print(f"警告: 模式 {mode} 下未找到匹配的卫星")
                return False
            if int(coverage.AssetList.Count) != added_count:
                print(
                    f"Coverage资产回读数量不一致: 期望 {added_count}，"
                    f"实际 {coverage.AssetList.Count}"
                )
                return False
            return True
        except Exception as error:
            print(f"配置Assets失败: {error}")
            return False

    def set_assets_required(self, n=1):
        """
        设置有效覆盖所需的最少卫星数量（At Least N）。
        Args:
            n: 最少同时可见卫星数，1/2/3
        """
        try:
            coverage = GetBestInterface(self.scenario.Children.Item("CoverageDefinition1"))
            coverage = coverage.QueryInterface(STKObjects.IAgCoverageDefinition)
            advanced = GetBestInterface(coverage.Advanced)
            advanced.NAssetsSatisfactionType = STKObjects.eCvAtLeast
            advanced.NAssetsSatisfactionThreshold = int(n)
            print(f"已设置有效覆盖最少卫星数: At Least {n}")
            return True
        except Exception as error:
            print(f"设置Assets required失败: {error}")
            return False

    def compute_coverage(self):
        try:
            coverage = GetBestInterface(self.scenario.Children.Item("CoverageDefinition1"))
            coverage.ClearAccesses()
            coverage.ComputeAccesses()
            print("Coverage Accesses 计算完成")
            return True
        except Exception as error:
            print(f"计算Coverage失败: {error}")
            return False

    @staticmethod
    def _write_data_provider_table(file_obj, title, data_provider_result):
        data_sets = data_provider_result.DataSets
        if data_sets.Count == 0:
            file_obj.write(f"\n[{title}]\n")
            file_obj.write("No data\n")
            return
        columns = []
        headers = []
        max_row_count = 0
        for index in range(data_sets.Count):
            data_set = data_sets.Item(index)
            values = list(data_set.GetValues())
            headers.append(str(data_set.ElementName))
            columns.append(values)
            max_row_count = max(max_row_count, len(values))
        file_obj.write(f"\n[{title}]\n")
        file_obj.write("\t".join(headers) + "\n")
        for row_index in range(max_row_count):
            row_values = []
            for values in columns:
                row_values.append(str(values[row_index]) if row_index < len(values) else "")
            file_obj.write("\t".join(row_values) + "\n")

    @staticmethod
    def _read_fixed_provider(data_providers, provider_name):
        provider = GetBestInterface(
            data_providers.Item(provider_name)
        ).QueryInterface(STKObjects.IAgDataPrvFixed)
        return provider.Exec()

    @staticmethod
    def _read_timevar_provider(data_providers, provider_name, start_time, stop_time, step_seconds):
        provider = GetBestInterface(
            data_providers.Item(provider_name)
        ).QueryInterface(STKObjects.IAgDataPrvTimeVar)
        return provider.Exec(start_time, stop_time, step_seconds)

    @staticmethod
    def _data_provider_result_to_rows(data_provider_result):
        data_sets = data_provider_result.DataSets
        columns = {}
        max_row_count = 0
        for index in range(data_sets.Count):
            data_set = data_sets.Item(index)
            values = list(data_set.GetValues())
            columns[str(data_set.ElementName)] = values
            max_row_count = max(max_row_count, len(values))

        rows = []
        for row_index in range(max_row_count):
            row = {}
            for name, values in columns.items():
                row[name] = values[row_index] if row_index < len(values) else ""
            rows.append(row)
        return rows

    def _make_sample_times(self, step_seconds):
        converter = self.root.ConversionUtility
        start_epsec = float(converter.ConvertDate("UTCG", "EpSec", self.scenario.StartTime))
        stop_epsec = float(converter.ConvertDate("UTCG", "EpSec", self.scenario.StopTime))

        sample_times = []
        current_epsec = start_epsec
        while current_epsec <= stop_epsec + 1.0e-6:
            sample_times.append(converter.ConvertDate("EpSec", "UTCG", str(current_epsec)))
            current_epsec += float(step_seconds)

        last_sample_epsec = float(converter.ConvertDate("UTCG", "EpSec", sample_times[-1]))
        if abs(last_sample_epsec - stop_epsec) > 1.0e-6:
            sample_times.append(self.scenario.StopTime)
        return sample_times

    def _read_percent_coverage_samples(self, data_providers, step_seconds=60):
        provider = GetBestInterface(
            data_providers.Item("Percent Coverage")
        ).QueryInterface(STKObjects.IAgDataPrvTimeVar)

        # STK sometimes returns only the final row for Coverage Percent Coverage.
        # Querying each requested time instant gives a stable 0, 60, ..., stop series.
        rows = []
        for sample_time in self._make_sample_times(step_seconds):
            try:
                result = provider.Exec(sample_time, sample_time, step_seconds)
                result_rows = self._data_provider_result_to_rows(result)
                if result_rows:
                    row = result_rows[-1]
                    row["Time"] = sample_time
                    rows.append(row)
            except Exception:
                fallback_stop = self.root.ConversionUtility.ConvertDate(
                    "EpSec",
                    "UTCG",
                    str(float(self.root.ConversionUtility.ConvertDate("UTCG", "EpSec", sample_time)) + 0.001),
                )
                result = provider.Exec(sample_time, fallback_stop, step_seconds)
                result_rows = self._data_provider_result_to_rows(result)
                if result_rows:
                    row = result_rows[0]
                    row["Time"] = sample_time
                    rows.append(row)

        if len(rows) <= 1:
            result = provider.Exec(self.scenario.StartTime, self.scenario.StopTime, step_seconds)
            rows = self._data_provider_result_to_rows(result)
        return rows

    @staticmethod
    def _float_or_zero(value):
        try:
            return float(value)
        except Exception:
            return 0.0

    def _append_optional_provider(
        self,
        file_obj,
        data_providers,
        provider_name,
        provider_type,
        section_title,
        step_seconds=60,
    ):
        try:
            if provider_type == "fixed":
                result = self._read_fixed_provider(data_providers, provider_name)
            else:
                result = self._read_timevar_provider(
                    data_providers,
                    provider_name,
                    self.scenario.StartTime,
                    self.scenario.StopTime,
                    step_seconds,
                )
            self._write_data_provider_table(file_obj, section_title, result)
            return True
        except Exception as error:
            file_obj.write(f"\n[{section_title}]\n")
            file_obj.write(f"Unavailable: {error}\n")
            return False

    def _append_report_style_section(self, file_obj, coverage_name, style_name, section_title):
        temp_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_coverage_report_temp")
        os.makedirs(temp_dir, exist_ok=True)
        safe_name = (
            section_title.replace(" ", "_")
            .replace("/", "_")
            .replace(":", "_")
        )
        report_path = os.path.join(temp_dir, f"{safe_name}.txt")
        try:
            self.root.ExecuteCommand(
                f'ReportCreate */CoverageDefinition/{coverage_name} '
                f'Type Save Style "{style_name}" '
                f'File "{os.path.abspath(report_path)}"'
            )
            file_obj.write(f"\n[{section_title}]\n")
            with open(report_path, "r", encoding="utf-8", errors="ignore") as report_file:
                file_obj.write(report_file.read().strip())
                file_obj.write("\n")
            return True
        except Exception as error:
            file_obj.write(f"\n[{section_title}]\n")
            file_obj.write(f"Unavailable: {error}\n")
            return False

    @staticmethod
    def _extract_number_of_points(coverage_definition_result):
        try:
            data_sets = coverage_definition_result.DataSets
            for index in range(data_sets.Count):
                data_set = data_sets.Item(index)
                if str(data_set.ElementName).strip() == "Number of Points":
                    values = list(data_set.GetValues())
                    if values:
                        return int(float(values[0]))
        except Exception:
            pass
        return None

    def export_coverage_report(self, output_dir, min_latitude, max_latitude, min_longitude, max_longitude,
                               mode="All_Satellites", at_least_n=1):
        try:
            os.makedirs(output_dir, exist_ok=True)
            # 统一文件前缀，txt与png共用
            file_prefix = (
                f"coverage_{mode}_N{at_least_n}_"
                f"lat_{int(min_latitude)}_{int(max_latitude)}_"
                f"lon_{int(min_longitude)}_{int(max_longitude)}"
            )
            output_txt = os.path.join(output_dir, f"{file_prefix}.txt")
            output_png = os.path.join(output_dir, f"{file_prefix}_percent_coverage.png")

            coverage_name = "CoverageDefinition1"
            coverage = GetBestInterface(self.scenario.Children.Item(coverage_name))
            data_providers = coverage.DataProviders.QueryInterface(STKObjects.IAgDataProviderCollection)

            # 读取两类核心数据
            step_seconds = 60
            percent_coverage_rows = self._read_percent_coverage_samples(data_providers, step_seconds)

            # ========== 输出精简TXT报告 ==========
            with open(output_txt, "w", encoding="utf-8", newline="") as file_obj:
                file_obj.write("Percent Coverage Report\n")
                file_obj.write("=" * 60 + "\n")
                file_obj.write(f"Analysis Mode: {mode}\n")
                file_obj.write(f"Assets Required (At Least N): {at_least_n}\n")
                file_obj.write(f"Region: Lat {min_latitude}~{max_latitude}, Lon {min_longitude}~{max_longitude}\n")
                file_obj.write(f"Scenario Interval: {self.scenario.StartTime} -> {self.scenario.StopTime}\n")
                file_obj.write(f"Grid Resolution: {COVERAGE_RESOLUTION} deg\n")
                file_obj.write(f"Report Step: {step_seconds} sec\n")
                file_obj.write(f"Sample Count: {len(percent_coverage_rows)}\n")
                file_obj.write("\nAnalysis Note:\n")
                file_obj.write(f"This report evaluates coverage with at least {at_least_n} satellites simultaneously visible.\n")
                file_obj.write("Percent Coverage slightly over 100% can be treated as 100% due to STK numerical error.\n")
                if mode == "All_Satellites":
                    file_obj.write("Satellite Scope: All GEO + LEO Tilted + LEO Polar satellites\n")
                elif mode == "GEO_only":
                    file_obj.write("Satellite Scope: Only GEO satellites\n")
                elif mode == "LEO_Tilted_only":
                    file_obj.write("Satellite Scope: Only LEO Tilted satellites\n")
                elif mode == "LEO_Polar_only":
                    file_obj.write("Satellite Scope: Only LEO Polar satellites\n")
                file_obj.write("=" * 60 + "\n")

                # 仅保留两大核心数据，删除所有ReportCreate样式报表
                file_obj.write("\n[Percent Coverage]\n")
                file_obj.write(
                    "Time\tPercent Coverage\tArea Coverage\t"
                    "Percent Accum Coverage\tAccum Area Coverage\n"
                )
                for row in percent_coverage_rows:
                    file_obj.write(
                        f"{row.get('Time', '')}\t"
                        f"{row.get('Percent Coverage', '')}\t"
                        f"{row.get('Area Coverage', '')}\t"
                        f"{row.get('Percent Accum Coverage', '')}\t"
                        f"{row.get('Accum Area Coverage', '')}\n"
                    )

            print(f"精简文本报告导出成功: {os.path.basename(output_txt)}")

            # 使用 STK 11.6 原生 Percent Coverage Graph，保证与 GUI 中
            # Report & Graph Manager 选择同名样式时采用相同的数据和绘图规则。
            try:
                graph_started_ns = time.time_ns()
                self.root.ExecuteCommand(
                    f'GraphCreate */CoverageDefinition/{coverage_name} '
                    f'Type Save Style "Percent Coverage" '
                    f'File "{os.path.abspath(output_png)}" OutputSize 1600 900'
                )
                if not os.path.isfile(output_png):
                    raise RuntimeError("STK GraphCreate 未生成 PNG 文件")
                graph_stat = os.stat(output_png)
                if graph_stat.st_size <= 0 or graph_stat.st_mtime_ns < graph_started_ns - 2_000_000_000:
                    raise RuntimeError("生成的 PNG 为空或不是本次运行结果")
                print(f"STK 原生 Percent Coverage 图导出成功: {os.path.basename(output_png)}")
            except Exception as plot_err:
                print(f"STK Percent Coverage 图导出失败: {plot_err}")
                return False

            return True
        except Exception as error:
            print(f"导出Coverage报告失败: {error}")
            return False

def _find_scenario_path():
    current_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.dirname(current_dir)
    scenarios_dir = os.path.join(project_root, "Scenario_Create", "scenarios")
    if not os.path.isdir(scenarios_dir):
        raise FileNotFoundError(f"场景目录不存在: {scenarios_dir}")
    files = [file_name for file_name in os.listdir(scenarios_dir) if file_name.endswith(".sc")]
    if not files:
        raise FileNotFoundError(f"未找到 .sc 场景文件: {scenarios_dir}")
    return os.path.join(scenarios_dir, files[0]), project_root


def _clear_output_directory(output_dir, extensions=None):
    """
    清空输出目录内的全部旧文件和子目录。
    在每次批量导出报告前调用，避免历史残留文件干扰本次结果。
    """
    os.makedirs(output_dir, exist_ok=True)
    cleared_count = 0
    for entry_name in os.listdir(output_dir):
        entry_path = os.path.join(output_dir, entry_name)
        try:
            if os.path.isdir(entry_path) and not os.path.islink(entry_path):
                shutil.rmtree(entry_path)
            else:
                os.remove(entry_path)
            cleared_count += 1
        except Exception as error:
            print(f"清理结果失败 {entry_name}: {error}")
    print(f"已清理输出目录 {output_dir} 下 {cleared_count} 个旧项目")


def _clear_temp_report_dir():
    """
    清理 ReportCreate 生成的中间文件目录 _coverage_report_temp。
    """
    temp_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_coverage_report_temp")
    if not os.path.isdir(temp_dir):
        return
    cleared_count = 0
    for file_name in os.listdir(temp_dir):
        file_path = os.path.join(temp_dir, file_name)
        if os.path.isfile(file_path):
            try:
                os.remove(file_path)
                cleared_count += 1
            except Exception as error:
                print(f"清理临时文件失败 {file_name}: {error}")
    print(f"已清理临时目录 {temp_dir} 下 {cleared_count} 个文件")


def main():
    # 从配置中提取已启用的选项（UI 勾选的项）
    at_least_n_list = [int(COVERAGE_AT_LEAST_N)]
    analysis_modes = [opt["value"] for opt in COVERAGE_ANALYSIS_MODE_OPTIONS if opt.get("enabled", True)]
    print("Coverage 分析报告")
    print("=" * 60)
    print(
        f"  覆盖范围: Lat {COVERAGE_MIN_LATITUDE}~{COVERAGE_MAX_LATITUDE}, "
        f"Lon {COVERAGE_MIN_LONGITUDE}~{COVERAGE_MAX_LONGITUDE}"
    )
    print(f"  网格分辨率: {COVERAGE_RESOLUTION} deg")
    print(f"  分析模式: {', '.join(analysis_modes)}")
    print(f"  At Least N: {COVERAGE_AT_LEAST_N}")
    print("=" * 60)
    analyzer = CoverageAnalyzer()
    if not analyzer.connect_stk():
        return False
    scenario_path, project_root = _find_scenario_path()
    print(f"连接场景: {scenario_path}")
    if not analyzer.load_or_use_current_scenario(scenario_path):
        return False
    analyzer.clear_previous_route_lines()
    analyzer.clean_previous_analysis_objects()
    coverage_output_dir = os.path.join(project_root, "Output_Files", "Coverage")
    _clear_output_directory(coverage_output_dir)
    _clear_temp_report_dir()
    if not analyzer.create_coverage_definition():
        return False
    if not analyzer.set_coverage_grid(
        COVERAGE_MIN_LATITUDE,
        COVERAGE_MAX_LATITUDE,
        COVERAGE_MIN_LONGITUDE,
        COVERAGE_MAX_LONGITUDE,
        COVERAGE_RESOLUTION,
    ):
        return False
    success_count = 0
    total_count = len(analysis_modes) * len(at_least_n_list)
    print(f"\n开始批量分析，共 {total_count} 组配置")
    print("-" * 60)
    for mode in analysis_modes:
        for at_least_n in at_least_n_list:
            print(f"\n>>> 分析: {mode} | At Least {at_least_n}")
            # 设置资产（按模式筛选卫星）
            if not analyzer.set_coverage_assets(mode=mode):
                print(f"  跳过: 资产配置失败")
                continue
            # 设置 At Least N
            if not analyzer.set_assets_required(n=at_least_n):
                print(f"  跳过: 设置At Least N失败")
                continue
            # 计算覆盖
            if not analyzer.compute_coverage():
                print(f"  跳过: 覆盖计算失败")
                continue
            # 导出报告
            if analyzer.export_coverage_report(
                coverage_output_dir,
                COVERAGE_MIN_LATITUDE,
                COVERAGE_MAX_LATITUDE,
                COVERAGE_MIN_LONGITUDE,
                COVERAGE_MAX_LONGITUDE,
                mode=mode,
                at_least_n=at_least_n,
            ):
                success_count += 1
    print("\n" + "=" * 60)
    print(f"Coverage 批量分析完成: {success_count}/{total_count} 成功")
    print(f"输出目录: {coverage_output_dir}")
    return success_count > 0

if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
