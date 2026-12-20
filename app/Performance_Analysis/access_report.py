import csv
import os
import re
import sys
import time
import comtypes
from comtypes.client import CreateObject, GetActiveObject, GetBestInterface
from comtypes.gen import STKObjects
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from performance_config import ACCESS_TERMINAL_ID, MIN_ELEVATION_ANGLE

class AccessAnalyzer:
    ACCESS_CHAIN_PREFIX = "Chain_"

    def __init__(self):
        self.root = None
        self.scenario = None
        self.app = None

    # 完全保留原始STK连接逻辑，不修改已有实例的界面设置，避免界面错乱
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

    def load_or_use_current_scenario(self, scenario_path, expected_name="StarLink_Communication_Scenario"):
        try:
            try:
                current = self.root.CurrentScenario
                if current is not None:
                    current = GetBestInterface(current)
                    if current.InstanceName == expected_name:
                        self.scenario = current
                        print(f"??????: {current.InstanceName}")
                        self._hide_global_labels()
                        return True
                    self.root.CloseScenario()
                    print(f"???????: {current.InstanceName}")
                    time.sleep(1)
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

    # 修复：适配STK输出的小写to格式，修复大小写不匹配导致的卫星名称提取失败
    @staticmethod
    def _extract_satellite_name(strand_name):
        strand_text = str(strand_name or "").strip()
        if not strand_text:
            return ""
        # 不区分大小写分割，兼容STK不同版本的To/to格式
        parts = re.split(r"\s+to\s+", strand_text, flags=re.IGNORECASE)
        parts = [part.strip() for part in parts if part.strip()]
        if not parts:
            return strand_text
        last_part = parts[-1]
        if "/" in last_part:
            return last_part.split("/")[-1].strip()
        return last_part

    @staticmethod
    def _normalize_endpoint_name(endpoint_name):
        endpoint_text = str(endpoint_name or "").strip()
        if "/" in endpoint_text:
            endpoint_text = endpoint_text.split("/")[-1].strip()
        return endpoint_text

    @classmethod
    def _extract_satellite_from_strand_title(cls, strand_title, terminal_id):
        strand_text = str(strand_title or "").strip()
        if " to " not in strand_text:
            return ""
        left_text, right_text = strand_text.split(" to ", 1)
        left_name = cls._normalize_endpoint_name(left_text)
        right_name = cls._normalize_endpoint_name(right_text)
        terminal_name = cls._normalize_endpoint_name(terminal_id)
        if left_name == terminal_name and right_name:
            return right_name
        if right_name == terminal_name and left_name:
            return left_name
        return left_name or right_name

    # 优化：增强正则兼容性，增加统计行过滤，避免误解析
    @staticmethod
    def _parse_time_ordered_access_report(report_txt_path):
        rows = []
        line_pattern = re.compile(
            r"^\s*(\d{1,2}\s+\w{3}\s+\d{4}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?)"
            r"\s+(\d{1,2}\s+\w{3}\s+\d{4}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?)"
            r"\s+([0-9.]+)\s*$"
        )
        # 过滤表头、统计行关键词，避免误匹配
        exclude_keywords = {"Start Time", "Stop Time", "Global Statistics",
                            "Min Duration", "Max Duration", "Mean Duration", "Total Duration"}
        # 空文件校验，避免无效解析
        if not os.path.exists(report_txt_path) or os.path.getsize(report_txt_path) == 0:
            print("警告: Time Ordered报告文件为空或不存在")
            return rows
        with open(report_txt_path, "r", encoding="utf-8", errors="ignore") as file_obj:
            for line in file_obj:
                line_stripped = line.rstrip("\n").strip()
                if any(key in line_stripped for key in exclude_keywords):
                    continue
                matched = line_pattern.match(line_stripped)
                if matched:
                    rows.append(
                        {
                            "Start Time": matched.group(1),
                            "Stop Time": matched.group(2),
                            "Duration": matched.group(3),
                        }
                    )
        return rows

    # 优化：增加统计行过滤，提升解析准确性
    @classmethod
    def _parse_individual_strand_access_report(cls, report_txt_path, terminal_id):
        rows = []
        current_satellite = ""
        line_pattern = re.compile(
            r"^\s*(\d{1,2}\s+\w{3}\s+\d{4}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?)"
            r"\s+(\d{1,2}\s+\w{3}\s+\d{4}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?)"
            r"\s+([0-9.]+)\s*$"
        )
        exclude_keywords = {"Start Time", "Stop Time", "Global Statistics",
                            "Min Duration", "Max Duration", "Mean Duration", "Total Duration"}
        if not os.path.exists(report_txt_path) or os.path.getsize(report_txt_path) == 0:
            print("警告: Individual Strand报告文件为空或不存在")
            return rows
        with open(report_txt_path, "r", encoding="utf-8", errors="ignore") as file_obj:
            for raw_line in file_obj:
                line = raw_line.rstrip("\n")
                stripped_line = line.strip()
                if not stripped_line:
                    continue
                # 过滤统计行和表头
                if any(key in stripped_line for key in exclude_keywords):
                    continue
                if " to " in stripped_line:
                    current_satellite = cls._extract_satellite_from_strand_title(
                        stripped_line,
                        terminal_id,
                    )
                    continue
                matched = line_pattern.match(stripped_line)
                if matched:
                    rows.append(
                        {
                            "Access Number": len(rows) + 1,
                            "Satellite": current_satellite,
                            "Start Time": matched.group(1),
                            "Stop Time": matched.group(2),
                            "Duration": matched.group(3),
                        }
                    )
        return rows

    @classmethod
    def _write_access_summary_csv(cls, output_path, terminal_id, satellite_names, access_rows):
        satellite_list = list(satellite_names or [])
        with open(output_path, "w", encoding="utf-8-sig", newline="") as file_obj:
            writer = csv.writer(file_obj)
            writer.writerow(
                ["Access Number", "Terminal", "Satellite", "Start Time", "Stop Time", "Duration"]
            )
            for row_index, access_row in enumerate(access_rows, start=1):
                satellite_name = access_row.get("Satellite", "")
                if not satellite_name:
                    satellite_name = (
                        satellite_list[row_index - 1] if row_index - 1 < len(satellite_list) else ""
                    )
                writer.writerow(
                    [
                        access_row.get("Access Number", row_index),
                        terminal_id,
                        satellite_name,
                        access_row.get("Start Time", ""),
                        access_row.get("Stop Time", ""),
                        access_row.get("Duration", ""),
                    ]
                )

    def _get_access_chain_name(self, terminal_id):
        return f"{self.ACCESS_CHAIN_PREFIX}{terminal_id}"

    def _get_time_ordered_access_satellite_names(self, chain):
        data_providers = chain.DataProviders.QueryInterface(STKObjects.IAgDataProviderCollection)
        time_ordered_provider = GetBestInterface(
            data_providers.Item("Time Ordered Access")
        ).QueryInterface(STKObjects.IAgDataPrvInterval)
        time_ordered_result = time_ordered_provider.Exec(
            self.scenario.StartTime,
            self.scenario.StopTime,
        )
        data_sets = time_ordered_result.DataSets
        strand_names = []
        for index in range(data_sets.Count):
            data_set = data_sets.Item(index)
            if str(data_set.ElementName) == "Strand Name":
                strand_names = list(data_set.GetValues())
                break
        return [self._extract_satellite_name(strand_name) for strand_name in strand_names]

    def get_terminal_object(self, terminal_id):
        try:
            children = self.scenario.Children
            supported_types = {
                STKObjects.eAircraft: "Aircraft",
                STKObjects.eFacility: "Facility",
                STKObjects.ePlace: "Place",
                STKObjects.eGroundVehicle: "GroundVehicle",
            }
            for index in range(children.Count):
                obj = children.Item(index)
                try:
                    if obj.InstanceName == terminal_id:
                        obj_type = getattr(obj, "ClassType", None)
                        if obj_type is None:
                            obj_type = obj.Type
                        if obj_type in supported_types:
                            return GetBestInterface(obj)
                except Exception:
                    continue
            try:
                obj = self.scenario.Children.Item(terminal_id)
                if obj is not None:
                    return GetBestInterface(obj)
            except Exception:
                pass
            print(f"未找到终端对象: {terminal_id}")
            return None
        except Exception as error:
            print(f"查找终端对象失败: {error}")
            return None

    # ==================== 设置终端仰角约束（最终版） ====================
    def set_terminal_elevation_constraint(self, terminal_obj, min_elevation_deg):
        """
        给终端对象设置最小仰角约束
        使用STK Connect命令：SetConstraint
        """
        if min_elevation_deg is None or min_elevation_deg <= 0:
            print("最小仰角为0或未设置，跳过仰角约束")
            return True

        try:
            # 获取终端对象的类型名称
            obj_type = getattr(terminal_obj, "ClassType", None)
            if obj_type is None:
                obj_type = terminal_obj.Type

            type_map = {
                STKObjects.eAircraft: "Aircraft",
                STKObjects.eFacility: "Facility",
                STKObjects.ePlace: "Place",
                STKObjects.eGroundVehicle: "GroundVehicle",
            }
            type_name = type_map.get(obj_type, "Aircraft")
            obj_path = f"*/{type_name}/{terminal_obj.InstanceName}"

            # 使用SetConstraint命令设置仰角约束
            self.root.ExecuteCommand(
                f'SetConstraint {obj_path} ElevationAngle Min {float(min_elevation_deg)}'
            )

            print(f"已设置终端最小仰角约束: {min_elevation_deg} 度")
            return True
        except Exception as error:
            print(f"设置仰角约束失败: {error}")
            return False
    # =================================================================

    def create_terminal_chain(self, terminal_id, terminal_obj):
        try:
            chain_name = self._get_access_chain_name(terminal_id)
            try:
                old_chain = self.scenario.Children.Item(chain_name)
                old_chain.Unload()
            except Exception:
                pass
            chain_raw = self.scenario.Children.New(STKObjects.eChain, chain_name)
            chain = GetBestInterface(chain_raw)
            chain.Objects.AddObject(terminal_obj)
            sat_const = None
            children = self.scenario.Children
            for index in range(children.Count):
                obj = children.Item(index)
                if obj.InstanceName == "Satellite_Constellation":
                    sat_const = GetBestInterface(obj)
                    break
            if sat_const is None:
                print("未找到Satellite_Constellation对象")
                return False
            chain.Objects.AddObject(sat_const)
            print(f"已创建真实Chain: {chain_name}")
            return True
        except Exception as error:
            print(f"创建终端Chain失败: {error}")
            return False

    def compute_terminal_access(self, terminal_id):
        try:
            chain_name = self._get_access_chain_name(terminal_id)
            chain = GetBestInterface(self.scenario.Children.Item(chain_name))
            chain.ComputeAccess()
            return True
        except Exception as error:
            print(f"计算终端Access失败: {error}")
            return False

    def export_terminal_access_report(self, output_dir, terminal_id):
        try:
            os.makedirs(output_dir, exist_ok=True)
            filename = f"{terminal_id}_access.csv"
            output_path = os.path.join(output_dir, filename)
            report_txt_path = os.path.join(output_dir, f"{terminal_id}_access_report.txt")
            graph_png_path = os.path.join(output_dir, f"{terminal_id}_individual_strand_access.png")
            chain_name = self._get_access_chain_name(terminal_id)
            chain = GetBestInterface(self.scenario.Children.Item(chain_name))
            connect_chain_path = f"*/Chain/{chain_name}"
            satellite_names = []
            access_rows = []
            try:
                self.root.ExecuteCommand(
                    f'ReportCreate {connect_chain_path} '
                    f'Type Save Style "Individual Strand Access" '
                    f'File "{os.path.abspath(report_txt_path)}"'
                )
                access_rows = self._parse_individual_strand_access_report(
                    report_txt_path,
                    terminal_id,
                )
                print("已使用 Individual Strand Access 导出 Access 报告")
            except Exception as individual_error:
                print(f"警告: Individual Strand Access 导出失败，回退到 Time Ordered Access: {individual_error}")
                self.root.ExecuteCommand(
                    f'ReportCreate {connect_chain_path} '
                    f'Type Save Style "Time Ordered Access" '
                    f'File "{os.path.abspath(report_txt_path)}"'
                )
                access_rows = self._parse_time_ordered_access_report(report_txt_path)
                satellite_names = self._get_time_ordered_access_satellite_names(chain)
            try:
                self.root.ExecuteCommand(
                    f'GraphCreate {connect_chain_path} '
                    f'Type Save Style "Individual Strand Access" '
                    f'File "{os.path.abspath(graph_png_path)}"'
                )
                print(f"Individual Strand Access 图导出成功: {os.path.basename(graph_png_path)}")
            except Exception as graph_error:
                print(f"警告: Individual Strand Access 图导出失败: {graph_error}")
            self._write_access_summary_csv(
                output_path,
                terminal_id,
                satellite_names,
                access_rows,
            )
            print(f"Access报告导出成功: {filename}")
            print(f"报告来源Chain: {chain_name}")
            return True
        except Exception as error:
            print(f"导出终端Access报告失败: {error}")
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


def _clear_output_directory(output_dir, extensions=(".txt", ".png", ".csv")):
    """
    清空输出目录下指定扩展名的旧文件，保留子目录。
    在每次导出报告前调用，避免历史残留文件干扰本次结果。
    """
    if not os.path.isdir(output_dir):
        return
    cleared_count = 0
    for file_name in os.listdir(output_dir):
        file_path = os.path.join(output_dir, file_name)
        if os.path.isfile(file_path) and file_name.lower().endswith(extensions):
            try:
                os.remove(file_path)
                cleared_count += 1
            except Exception as error:
                print(f"清理文件失败 {file_name}: {error}")
    print(f"已清理输出目录 {output_dir} 下 {cleared_count} 个旧文件")


def main():
    print("Access 分析报告")
    print("=" * 60)
    print(f"  分析终端: {ACCESS_TERMINAL_ID}")
    print(f"  最小仰角: {MIN_ELEVATION_ANGLE} 度")
    analyzer = AccessAnalyzer()
    if not analyzer.connect_stk():
        return False
    scenario_path, project_root = _find_scenario_path()
    print(f"连接场景: {scenario_path}")
    if not analyzer.load_or_use_current_scenario(scenario_path):
        return False
    terminal_obj = analyzer.get_terminal_object(ACCESS_TERMINAL_ID)
    if terminal_obj is None:
        return False

    # ========== 设置仰角约束 ==========
    if not analyzer.set_terminal_elevation_constraint(terminal_obj, MIN_ELEVATION_ANGLE):
        print("警告: 仰角约束设置失败，将继续使用无约束模式")
    # ===================================

    if not analyzer.create_terminal_chain(ACCESS_TERMINAL_ID, terminal_obj):
        return False
    if not analyzer.compute_terminal_access(ACCESS_TERMINAL_ID):
        return False
    access_output_dir = os.path.join(project_root, "Output_Files", "Access", "Flying_Terminal")
    _clear_output_directory(access_output_dir, extensions=(".txt", ".png", ".csv"))
    if not analyzer.export_terminal_access_report(access_output_dir, ACCESS_TERMINAL_ID):
        return False
    print("Access 报告导出完成")
    print(f"输出目录: {access_output_dir}")
    return True

if __name__ == "__main__":
    main()
