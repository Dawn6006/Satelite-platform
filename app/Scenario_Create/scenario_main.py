# ===================== STK卫星通信场景创建 - 主入口 =====================
# 项目：卫星通信STK场景创建系统
# 职责：作为系统总入口点，实现一键执行STK场景构建的完整流程
# 编码：UTF-8

import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
POSITION_OUTPUT_DIR = PROJECT_ROOT / "Output_Files" / "Position"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Scenario_Create.stk_connector import STKConnector, prepare_3d_only_display
from Scenario_Create.scenario_builder import build_complete_scenario
from Scenario_Create.input_validator import validate_scenario_input_files
from Scenario_Create.position_lla_exporter import export_position_reports
from Config.scenario_config import COMMUNICATION_SYSTEMS, GROUND_FACILITIES


def close_existing_stk_instances():
    """场景重建前关闭遗留 STK，释放 scenarios 目录中的场景文件锁。"""
    startupinfo = None
    creationflags = 0
    if os.name == "nt":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        creationflags = subprocess.CREATE_NO_WINDOW

    result = subprocess.run(
        ["taskkill", "/F", "/T", "/IM", "AgUiApplication.exe"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
        startupinfo=startupinfo,
        creationflags=creationflags,
    )
    if result.returncode == 0:
        print("已关闭旧 STK 实例并释放场景文件。")
        time.sleep(1)


def restore_stk_workspace(root):
    """恢复为单个三维窗口并把动画回到场景起点。"""
    prepare_3d_only_display(root)
    try:
        root.ExecuteCommand("Animate * Reset")
    except Exception as error:
        print(f"[界面整理警告] 动画复位失败: {error}")


def run_scenario_creation():
    """执行场景创建和位置导出；全部完成时返回 True。"""
    print("卫星通信场景创建系统")
    print("=" * 60)

    print("准备：校验场景输入文件")
    try:
        validate_scenario_input_files(
            PROJECT_ROOT,
            COMMUNICATION_SYSTEMS,
            GROUND_FACILITIES,
        )
    except (OSError, TypeError, ValueError) as error:
        print(f"❌ 场景输入文件校验失败：{error}")
        return False
    print("✅ 场景输入文件校验通过")

    print("准备：清理旧 STK 实例")
    close_existing_stk_instances()

    print("\n1. 连接 STK")
    stk_connector = STKConnector()
    if not stk_connector.connect(connect_existing=False):
        print("❌ 无法连接到 STK，场景创建终止")
        return False
    print("✅ STK 连接成功")

    scenario = None
    try:
        # build_complete_scenario 内部负责输出第 2～8 步的详细进度。
        success, scenario = build_complete_scenario(stk_connector)
        if not success or scenario is None:
            print("❌ 场景构建失败")
            return False
        print("✅ 场景构建完成")

        print("\n9. 导出位置和卫星 ECEF 速度数据")
        output_root = export_position_reports(
            root=stk_connector.root,
            scenario=scenario,
            output_root=POSITION_OUTPUT_DIR,
        )
        print(f"✅ 位置数据导出完成: {output_root}")

        print("\n10. 整理 STK 界面")
        restore_stk_workspace(stk_connector.root)
        print("\n✅ 场景创建流程全部完成")
        return True
    except Exception as error:
        print(f"\n❌ 场景创建流程失败: {error}")
        traceback.print_exc()
        if scenario is not None:
            restore_stk_workspace(stk_connector.root)
        return False


def main():
    """命令行入口，向调用方返回明确退出码。"""
    return 0 if run_scenario_creation() else 1


if __name__ == "__main__":
    raise SystemExit(main())
