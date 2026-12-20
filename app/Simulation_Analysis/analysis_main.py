# -*- coding: utf-8 -*-
"""
analysis_main.py
=======

当前版本定位：
    当前系统级卫星通信仿真项目的第一版主程序入口。

当前版本说明：
    1. analysis_main.py 只负责显式编排仿真流程；
    2. analysis_config.py 只负责提供仿真配置；
    3. scenario_helper.py 负责读取配置、构造对象、写回状态；
    4. 当前文件不再额外定义多个辅助函数，保持主流程直观、简洁、便于阅读；
    5. 主流程结束时在终端打印仿真从开始运行到完全结束的真实耗时。

Python 版本：
    Python 3.8
"""

import os
import sys
import time

current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from Config import analysis_config
from core.scenario_helper import ScenarioHelper


if __name__ == "__main__":

    # todo start: 仿真运行耗时统计 - 记录真实墙钟起点
    # 作用：用于在仿真完全结束后，仅在终端打印从主流程开始到结束的实际运行耗时。
    simulation_wall_start = time.perf_counter()
    # todo end: 仿真运行耗时统计 - 记录真实墙钟起点

    # -------------------------------------------------------------------------
    # 1. 创建场景辅助对象，并读取运行参数
    # -------------------------------------------------------------------------
    helper = ScenarioHelper(config_module=analysis_config)

    min_elevation_deg = float(getattr(analysis_config, "min_elevation_deg", 10.0))
    additional_loss_db = float(getattr(analysis_config, "default_additional_loss_db", 0.0))

    # -------------------------------------------------------------------------
    # 2. 初始化仿真状态与各类节点对象
    # -------------------------------------------------------------------------
    helper.initialize_simulation_state()
    helper.initialize_leo_satellites()
    helper.initialize_geo_satellites()

    # TODO SET 波束参数
    # helper.configure_satellite_beam_frequencies(
    #     uplink_frequency_hz=29e9,
    #     downlink_frequency_hz=19e9,
    # )

    helper.initialize_flying_terminals()
    helper.initialize_fixed_terminals()
    # todo start: TTC 测控站节点 - 主流程初始化调用
    helper.initialize_ttc_stations()
    # todo end: TTC 测控站节点 - 主流程初始化调用
    helper.initialize_ground_stations()

    # 新增开始：初始化可选的分系统最大信息速率评估器。
    system_max_rate_evaluator = None
    if getattr(analysis_config, "enable_system_max_rate_evaluation", False):
        try:
            from core.system_max_rate import SystemMaxRateEvaluator
            system_max_rate_evaluator = SystemMaxRateEvaluator(helper, min_elevation_deg, additional_loss_db)
        except Exception as exc:
            print(f"[System_Max_Rate] 初始化失败，本轮停用该评估：{exc!r}", file=sys.stderr)
    # 新增结束：初始化可选的分系统最大信息速率评估器。


    # 3. 清理上一次运行产生的CSV文件
    helper.clear_previous_snr_csv_outputs()

    # 4. 更新各类节点对象的位置
    helper.update_leo_satellite_positions()
    helper.update_geo_satellite_positions()
    helper.update_flying_terminal_positions()
    helper.update_fixed_terminal_positions()
    # todo start: TTC 测控站节点 - 初始位置更新调用
    helper.update_ttc_station_positions()
    # todo end: TTC 测控站节点 - 初始位置更新调用
    helper.update_ground_station_positions()

    # 5. 终端初始接入服务卫星
    helper.update_flying_terminal_access_selection(min_elevation_deg=min_elevation_deg)
    helper.update_fixed_terminal_access_selection(min_elevation_deg=min_elevation_deg)
    helper.update_ground_station_access_selection(min_elevation_deg=min_elevation_deg)
    # todo start: TTC测控站卫星接入切换 - 初始接入调用
    # 作用：为全部测控站执行卫星初始接入选择并写回服务关系。
    helper.update_ttc_station_access_selection(min_elevation_deg=min_elevation_deg)
    # todo end: TTC测控站卫星接入切换 - 初始接入调用
    # todo start: 测控站接入切换 - 飞行终端初始接入测控站调用
    # 作用：为全部飞行终端选择初始服务测控站，建立独立的 fly_ 服务关系。
    helper.update_flying_terminal_ttc_access_selection(
        fly_min_elevation_deg=analysis_config.fly_min_elevation_deg,
    )
    # todo end: 测控站接入切换 - 飞行终端初始接入测控站调用

    # 6. 初始接入后的波束分配
    # todo start: 初始接入波束分配已迁移至逐对象同步调用
    # 初始接入成功后立即分配波束，不再执行延迟批量分束。
    # todo end: 初始接入波束分配已迁移至逐对象同步调用


    # -------------------------------------------------------------------------
    # 7. 主循环
    # 说明：
    #    当前 current_time 口径为“从仿真开始时刻起算的数值秒”，因此这里直接使用
    #    “当前仿真时间 <= 仿真持续时间”的方式控制循环，并包含结束时刻。
    # -------------------------------------------------------------------------

    while helper.current_time < helper.simulation_duration_s:

        print("当前仿真时刻:", helper.current_time)
        # todo start: 接入切换日志输出 - 记录每个仿真时刻
        # 作用：保留原后台运行日志输出，同时将每个仿真时间步写入接入切换日志。
        helper._record_access_handover_log_only(f"当前仿真时刻: {helper.current_time}")
        # todo end: 接入切换日志输出 - 记录每个仿真时刻

        # 7.1 更新各类节点位置
        helper.update_leo_satellite_positions()
        helper.update_geo_satellite_positions()
        helper.update_flying_terminal_positions()
        helper.update_fixed_terminal_positions()
        # todo start: TTC 测控站节点 - 时间步位置更新调用
        helper.update_ttc_station_positions()
        # todo end: TTC 测控站节点 - 时间步位置更新调用
        helper.update_ground_station_positions()

        # 7.2 每个时间步开始时，先清空全部终端和地面站的切换标志
        helper.reset_handover_flags_for_all_terminals()
        helper.reset_handover_flags_for_ground_stations()
        # todo start: TTC测控站卫星接入切换 - 切换标志重置调用
        # 作用：每个仿真时间步开始时清空全部测控站的卫星切换标志。
        helper.reset_handover_flags_for_ttc_stations()
        # todo end: TTC测控站卫星接入切换 - 切换标志重置调用
        # todo start: 测控站接入切换 - 飞行终端测控站切换标志重置调用
        # 作用：每个仿真时间步开始时清空飞行终端独立的测控站切换标志。
        helper.reset_fly_handover_flags_for_flying_terminals()
        # todo end: 测控站接入切换 - 飞行终端测控站切换标志重置调用

        # todo start: stk - 主仿真切换前修复已连接但无服务卫星的异常状态
        helper.repair_connected_state_without_serving_satellite()
        # todo end: stk - 主仿真切换前修复已连接但无服务卫星的异常状态

        # 7.3 切换判断
        helper.handover_trigger_for_flying_terminal()
        # todo start: 测控站接入切换 - 飞行终端测控站切换判断调用
        # 作用：判断飞行终端当前服务测控站是否需要切换，并处理有效切换结果。
        helper.handover_trigger_for_flying_terminal_ttc_station()
        # todo end: 测控站接入切换 - 飞行终端测控站切换判断调用
        helper.handover_trigger_for_fixed_terminal()
        helper.handover_trigger_for_ground_station()
        # todo start: TTC测控站卫星接入切换 - 切换判断调用
        # 作用：判断测控站当前服务卫星是否需要切换，并处理有效切换结果。
        helper.handover_trigger_for_ttc_station()
        # todo end: TTC测控站卫星接入切换 - 切换判断调用

        # 7.4 切换后的波束分配
        # todo start: 切换波束分配已迁移至逐对象同步调用
        # 切换成功后立即分配波束，不再执行延迟批量分束。
        # todo end: 切换波束分配已迁移至逐对象同步调用

        # 7.5 波束指向调整已迁移至 SNR 计算前逐终端执行，此处暂不调用独立刷新步骤
        # helper.refresh_serving_beam_coverage_centers_for_all_terminals()

        # 7.6 按当前服务卫星所属系统更新终端参数
        helper.update_terminal_params_for_all_terminals_by_serving_system()
        # todo start: TTC 测控站 SNR - 更新服务系统链路预算参数
        helper.update_terminal_params_for_ttc_stations_by_serving_system()
        # todo end: TTC 测控站 SNR - 更新服务系统链路预算参数

        # 7.7 计算下行 SNR
        helper.calculate_downlink_snr_for_flying_terminals(
            additional_loss_db=additional_loss_db,
        )
        helper.calculate_downlink_snr_for_fixed_terminals(
            additional_loss_db=additional_loss_db,
        )
        # todo start: TTC 测控站 SNR - 下行业务链路主流程调用
        helper.calculate_downlink_snr_for_ttc_stations(
            additional_loss_db=additional_loss_db,
        )
        # todo end: TTC 测控站 SNR - 下行业务链路主流程调用

        # 7.8 计算下行信令链路 SNR
        helper.calculate_downlink_signaling_snr_for_flying_terminals(
            additional_loss_db=additional_loss_db,
        )
        helper.calculate_downlink_signaling_snr_for_fixed_terminals(
            additional_loss_db=additional_loss_db,
        )
        # todo start: TTC 测控站 SNR - 下行信令链路主流程调用
        helper.calculate_downlink_signaling_snr_for_ttc_stations(
            additional_loss_db=additional_loss_db,
        )
        # todo end: TTC 测控站 SNR - 下行信令链路主流程调用

        # 7.9 计算上行 SNR
        helper.calculate_uplink_snr_for_flying_terminals(
            additional_loss_db=additional_loss_db,
        )
        helper.calculate_uplink_snr_for_fixed_terminals(
            additional_loss_db=additional_loss_db,
        )
        # todo start: TTC 测控站 SNR - 上行业务链路主流程调用
        helper.calculate_uplink_snr_for_ttc_stations(
            additional_loss_db=additional_loss_db,
        )
        # todo end: TTC 测控站 SNR - 上行业务链路主流程调用

        # 7.10 计算上行信令链路 SNR
        helper.calculate_uplink_signaling_snr_for_flying_terminals(
            additional_loss_db=additional_loss_db,
        )
        helper.calculate_uplink_signaling_snr_for_fixed_terminals(
            additional_loss_db=additional_loss_db,
        )
        # todo start: TTC 测控站 SNR - 上行信令链路主流程调用
        helper.calculate_uplink_signaling_snr_for_ttc_stations(
            additional_loss_db=additional_loss_db,
        )
        # todo end: TTC 测控站 SNR - 上行信令链路主流程调用

        # todo start: 多普勒频移计算 - 阶段6接入主循环
        # 7.10.1 在节点状态、接入关系和四类服务波束确定后，统一计算多普勒频移。
        # 功能关闭时 ScenarioHelper 内部直接返回，不修改任何终端状态。
        helper.calculate_doppler_shifts_for_all_terminals()
        # todo end: 多普勒频移计算 - 阶段6接入主循环

        # todo start: TTC 测控站 SNR - 带宽分配前输出独立 CSV
        helper.record_current_step_ttc_station_snr_to_csv()
        # todo end: TTC 测控站 SNR - 带宽分配前输出独立 CSV

        # 7.11 执行带宽分配
        helper.allocate_bandwidth_for_all_terminals()

        # 7.12 记录当前时刻结果，并推进仿真时间
        # helper.record_current_step()
        helper.record_current_step_snr_and_serving_satellite_to_csv()
        helper.record_current_step_bandwidth_allocation_to_csv()
        # 新增开始：在正式结果落盘后、推进时钟前评估本秒的假服务链路。
        if system_max_rate_evaluator is not None:
            try:
                system_max_rate_evaluator.record_step()
            except Exception as exc:
                print(f"[System_Max_Rate] {helper.current_time} 秒评估失败，本轮停用该评估：{exc!r}", file=sys.stderr)
                system_max_rate_evaluator = None
        # 新增结束：在正式结果落盘后、推进时钟前评估本秒的假服务链路。
        helper.advance_simulation_time()
        print("")
        # todo start: 接入切换日志输出 - 保持时间步日志分隔
        # 作用：保留原后台空行输出，同时在接入切换日志中追加空行。
        helper._record_access_handover_log_only("")
        # todo end: 接入切换日志输出 - 保持时间步日志分隔

    # -------------------------------------------------------------------------
    # 8. 简要结束提示与仿真实际运行耗时打印
    # -------------------------------------------------------------------------
    print("Simulation finished.")
    print("Recorded step count: {}".format(len(helper.simulation_records)))

    # todo start: 仿真运行耗时统计 - 终端打印真实耗时
    # 作用：仅打印墙钟耗时，不写入接入切换日志文件。
    simulation_wall_elapsed_s = time.perf_counter() - simulation_wall_start
    print(
        "Simulation wall-clock elapsed: {:.3f} s ({:.2f} min)".format(
            simulation_wall_elapsed_s,
            simulation_wall_elapsed_s / 60.0,
        )
    )
    # todo end: 仿真运行耗时统计 - 终端打印真实耗时

    # todo start: 接入切换日志输出 - 记录仿真结束信息
    # 作用：保留原后台结束提示输出，同时将结束提示写入接入切换日志。
    helper._record_access_handover_log_only("Simulation finished.")
    helper._record_access_handover_log_only("Recorded step count: {}".format(len(helper.simulation_records)))
    # todo end: 接入切换日志输出 - 记录仿真结束信息
    # print(helper.simulation_records)
