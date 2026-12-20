# ===================== STK卫星通信场景创建 - STK连接模块 =====================
# 项目：卫星通信STK场景创建系统
# 职责：负责STK COM接口的自动检测、连接和管理
# 编码：UTF-8

import time
from comtypes.client import CreateObject, GetActiveObject, GetBestInterface
from comtypes import POINTER, cast
from comtypes.gen import STKObjects, STKUtil


def _execute_display_command(root, command):
    try:
        root.ExecuteCommand(command)
        return True
    except Exception:
        # STK 11 不同小版本支持的窗口命令可能存在差异，失败时静默跳过。
        return False


def _current_scenario_path(root):
    try:
        scenario = root.CurrentScenario
        if scenario is not None:
            name = str(scenario.InstanceName).strip()
            if name:
                return f"*/Scenario/{name}"
    except Exception:
        pass
    return None


def prepare_3d_only_display(root, width=1280, height=800, raise_window=True):
    """仅保留一个正常显示的浮动三维窗口。

    该函数可在场景创建前安全调用，也可在 STK 创建、加载或修改场景后
    重复调用，以确保界面始终恢复为仅显示浮动三维窗口的状态。
    """
    commands = ["ObjectBrowser / Hide", "Window2D * Minimize"]
    scenario_path = _current_scenario_path(root)
    if scenario_path:
        commands.extend(
            [
                f"Timeline {scenario_path} CloseWindow",
                f"Timeline {scenario_path} Remove",
            ]
        )
    commands.extend(
        [
            "Window3D * Float",
            "Window3D * SetFrame Normal",
            f"Window3D * Size {int(width)} {int(height)}",
        ]
    )
    if raise_window:
        commands.append("Window3D * Raise")

    succeeded = False
    for command in commands:
        succeeded = _execute_display_command(root, command) or succeeded
    return succeeded


class STKConnector:
    """
    STK连接器类
    自动检测STK版本并建立连接
    """
    
    def __init__(self, visible=True, user_control=True):
        """
        初始化STK连接器
        
        参数:
            visible: STK界面是否可见
            user_control: 是否允许用户控制STK界面
        """
        self.ui_app = None
        self.root = None
        self.scenario = None
        self.visible = visible
        self.user_control = user_control
        self.connected = False
        self.stk_version = None
        
    def connect(self, connect_existing=True):
        try:
            # 1️⃣ 连接STK（优先连接已有实例）
            if connect_existing:
                try:
                    self.ui_app = GetActiveObject("STK11.Application")
                except Exception:
                    self.ui_app = CreateObject("STK11.Application")
            else:
                self.ui_app = CreateObject("STK11.Application")

            self.ui_app.Visible = self.visible
            self.ui_app.UserControl = self.user_control

            for i in range(15):
                try:
                    self.root = self.ui_app.Personality2
                    self.root.UnitPreferences
                    break
                except:
                    time.sleep(1)
            else:
                raise RuntimeError("STK加载超时")

            self.connected = True
            self.set_unit_preferences()
            prepare_3d_only_display(self.root, raise_window=False)
            
            return True

        except Exception as e:
            print(f"❌ STK连接失败: {e}")
            return False
    
    def create_scenario(self, scenario_name, start_time, stop_time):
        """
        创建新的STK场景
        
        参数:
            scenario_name: 场景名称
            start_time: 场景开始时间
            stop_time: 场景结束时间
            
        返回:
            scenario对象
        """
        try:
            self._close_current_scenario()
            
            simplified_name = scenario_name.replace("-", "").replace(" ", "")
            if len(simplified_name) > 25:
                simplified_name = simplified_name[:25]
            
            self.root.NewScenario(simplified_name)
            self.scenario = GetBestInterface(self.root.CurrentScenario)
            prepare_3d_only_display(self.root)
            
            try:
                self.scenario.StartTime = start_time
                self.scenario.StopTime = stop_time
                self.scenario.Epoch = start_time
                self.root.Rewind()
                print(f"⏰ 时间设置: {start_time} → {stop_time}")
            except Exception:
                self.scenario.StartTime = "1 Jan 2026 00:00:00.000"
                self.scenario.StopTime = "1 Jan 2026 01:00:00.000"
                self.scenario.Epoch = "1 Jan 2026 00:00:00.000"
                self.root.Rewind()
            
            print(f"✨ 场景创建成功: {simplified_name}")
            
            return self.scenario
            
        except Exception as e:
            print(f"❌ 创建场景失败: {e}")
            return None
    
    def _close_current_scenario(self):
        """
        关闭当前场景
        """
        try:
            current = self.root.CurrentScenario
            if current is not None:
                self.root.CloseScenario()
        except Exception:
            pass
    
    def set_unit_preferences(self):
        """
        设置STK单位偏好
        """
        try:
            self.root.UnitPreferences.Item("DateFormat").SetCurrentUnit("UTCG")
            self.root.UnitPreferences.Item("Distance").SetCurrentUnit("km")
            self.root.UnitPreferences.Item("Time").SetCurrentUnit("sec")
            self.root.UnitPreferences.Item("Angle").SetCurrentUnit("deg")
            self.root.UnitPreferences.Item("Frequency").SetCurrentUnit("GHz")
            
            try:
                self.root.UnitPreferences.Item("Power").SetCurrentUnit("dBW")
            except Exception:
                pass
        except Exception:
            pass
    
    def remove_object_if_exists(self, object_path):
        """
        删除已存在的对象
        
        参数:
            object_path: 对象路径
        """
        try:
            obj = self.root.GetObjectFromPath(object_path)
            if obj is not None:
                GetBestInterface(obj).Unload()
        except Exception:
            pass
    
    def save_scenario(self, save_path):
        """
        保存场景；失败向上抛出，不能在未成功保存时报告场景创建成功。
        
        参数:
            save_path: 保存路径
        """
        try:
            import os
            save_path = os.path.abspath(save_path)
            folder = os.path.dirname(save_path)
            if folder and not os.path.exists(folder):
                os.makedirs(folder)
            self.root.SaveAs(save_path)
            print(f"💾 场景已保存: {save_path}")
        except Exception as e:
            raise RuntimeError(f"保存场景失败：{save_path}：{e}") from e
    
    def disconnect(self):
        """
        断开STK连接
        """
        try:
            if self.ui_app:
                self.ui_app.Quit()
                self.ui_app = None
                self.root = None
                self.scenario = None
                self.connected = False
                print("✅ STK连接已断开")
        except Exception as e:
            print(f"⚠️ 断开STK连接失败: {e}")
