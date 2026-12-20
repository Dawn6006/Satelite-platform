# -*- coding: utf-8 -*-
"""后台加载已有 STK 场景文件。"""

from __future__ import annotations

import time
from pathlib import Path

from PyQt5.QtCore import QThread, pyqtSignal


class SceneLoadThread(QThread):
    """在后台连接 STK11 并加载指定的 .sc 场景文件。"""

    progress_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(bool, str)

    def __init__(self, scenario_path: Path, parent=None, position_output_root: Path = None):
        super().__init__(parent)
        self.scenario_path = Path(scenario_path)
        self.project_root = Path(__file__).resolve().parents[3]
        self.position_output_root = (
            Path(position_output_root)
            if position_output_root is not None
            else self.project_root / "Output_Files" / "Position"
        )
        self._cancel_requested = False

    def cancel(self):
        """请求取消已有场景加载。"""
        self._cancel_requested = True

    @staticmethod
    def _get_current_scenario(root, get_best_interface):
        try:
            current = getattr(root, "CurrentScenario", None)
            if current is None:
                return None
            scenario = get_best_interface(current)
            scenario_name = str(getattr(scenario, "InstanceName", "")).strip()
            return scenario if scenario_name else None
        except Exception:
            return None

    @staticmethod
    def _connect_stk(create_object, get_active_object):
        try:
            ui_app = get_active_object("STK11.Application")
        except Exception:
            ui_app = create_object("STK11.Application")

        ui_app.Visible = True
        ui_app.UserControl = True

        for _attempt in range(15):
            try:
                root = ui_app.Personality2
                root.UnitPreferences
                return root
            except Exception:
                time.sleep(1)
        raise RuntimeError("STK11 启动超时。")

    @staticmethod
    def _set_unit_preferences(root):
        root.UnitPreferences.Item("DateFormat").SetCurrentUnit("UTCG")
        root.UnitPreferences.Item("Distance").SetCurrentUnit("km")
        root.UnitPreferences.Item("Time").SetCurrentUnit("sec")
        root.UnitPreferences.Item("Angle").SetCurrentUnit("deg")
        root.UnitPreferences.Item("Frequency").SetCurrentUnit("GHz")
        try:
            root.UnitPreferences.Item("Power").SetCurrentUnit("dBW")
        except Exception:
            pass

    def run(self):
        comtypes_module = None
        try:
            if not self.scenario_path.exists():
                raise FileNotFoundError(f"场景文件不存在：\n{self.scenario_path}")

            import comtypes as comtypes_module
            from comtypes.client import CreateObject, GetActiveObject, GetBestInterface

            comtypes_module.CoInitialize()
            self.progress_signal.emit("正在连接 STK11...")
            if self._cancel_requested:
                self.finished_signal.emit(False, "加载已有场景已取消。")
                return

            root = self._connect_stk(CreateObject, GetActiveObject)
            self._set_unit_preferences(root)
            if self._cancel_requested:
                self.finished_signal.emit(False, "加载已有场景已取消。")
                return

            current_scenario = self._get_current_scenario(root, GetBestInterface)
            if current_scenario is not None:
                current_name = str(getattr(current_scenario, "InstanceName", "")).strip()
                self.progress_signal.emit(f"正在关闭当前场景：{current_name}")
                root.CloseScenario()
                time.sleep(1)
            if self._cancel_requested:
                self.finished_signal.emit(False, "加载已有场景已取消。")
                return

            self.progress_signal.emit("正在加载已有场景，请稍候...")
            root.LoadScenario(str(self.scenario_path))
            if self._cancel_requested:
                self.finished_signal.emit(False, "加载已有场景已取消。")
                return

            loaded_scenario = None
            for _attempt in range(20):
                loaded_scenario = self._get_current_scenario(root, GetBestInterface)
                if loaded_scenario is not None:
                    break
                time.sleep(1)
            if loaded_scenario is None:
                raise RuntimeError("STK 已执行加载命令，但未获取到当前场景。")

            loaded_name = str(getattr(loaded_scenario, "InstanceName", "")).strip()
            expected_name = self.scenario_path.stem
            if loaded_name != expected_name:
                raise RuntimeError(
                    f"场景文件加载后名称不一致：当前={loaded_name}，期望={expected_name}"
                )

            if self._cancel_requested:
                self.finished_signal.emit(False, "加载已有场景已取消。")
                return

            self.progress_signal.emit("正在导出 Position 数据，请稍候...")
            from Scenario_Create.position_lla_exporter import export_position_reports

            output_root = export_position_reports(
                root=root,
                scenario=loaded_scenario,
                output_root=self.position_output_root,
            )

            try:
                root.Rewind()
            except Exception:
                pass

            self.finished_signal.emit(True, f"已有场景加载成功，Position 已导出：\n{output_root}")

        except Exception as exc:
            self.finished_signal.emit(False, f"加载已有场景失败：\n{exc}")
        finally:
            if comtypes_module is not None:
                try:
                    comtypes_module.CoUninitialize()
                except Exception:
                    pass
