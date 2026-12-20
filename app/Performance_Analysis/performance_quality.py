# -*- coding: utf-8 -*-
"""
performance_quality.py
======================

链路质量性能分析入口脚本。

本脚本只负责编排链路质量评估主流程，统计与导出辅助逻辑统一放在
Performance_Analysis/statistics.py 中实现。
"""

import os
import sys

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from Config import analysis_config
from Performance_Analysis.link_demodulation_reader import load_link_demodulation_capability_tables
from Performance_Analysis.statistics import (
    apply_link_quality_bandwidth_demand_from_analysis_config,
    build_link_margin_runtime_context,
    build_current_step_quality_records,
    clear_previous_quality_csv_outputs,
    export_quality_records_to_csv,
    export_link_service_timeline_from_quality_records,
)
from Simulation_Analysis.core.scenario_helper import ScenarioHelper


if __name__ == "__main__":
    min_elevation_deg = float(getattr(analysis_config, "min_elevation_deg", 10.0))

    helper = ScenarioHelper(config_module=analysis_config)

    additional_loss_db = float(getattr(analysis_config, "default_additional_loss_db", 0.0))
    demodulation_cache = load_link_demodulation_capability_tables(project_root)

    helper.initialize_simulation_state()
    helper.initialize_leo_satellites()
    helper.initialize_geo_satellites()
    helper.initialize_flying_terminals()
    helper.initialize_fixed_terminals()
    helper.initialize_ttc_stations()
    helper.initialize_ground_stations()
    # 公共终端构建逻辑保持原样。本模块只把 analysis_config 中唯一的
    # DEFAULT_TERMINAL_BANDWIDTH_DEMAND_MAP 复制到本次运行的终端和测控站对象。
    apply_link_quality_bandwidth_demand_from_analysis_config(
        helper=helper,
        config_module=analysis_config,
    )
    link_margin_context = build_link_margin_runtime_context(
        helper=helper,
        project_root=project_root,
    )
    helper.clear_previous_snr_csv_outputs()
    clear_previous_quality_csv_outputs(project_root)

    # 新增开始：初始化可选的分系统最大信息速率评估器。
    system_max_rate_evaluator = None
    if getattr(analysis_config, "enable_system_max_rate_evaluation", False):
        try:
            from Simulation_Analysis.core.system_max_rate import SystemMaxRateEvaluator
            system_max_rate_evaluator = SystemMaxRateEvaluator(helper, min_elevation_deg, additional_loss_db)
        except Exception as exc:
            print(f"[System_Max_Rate] 初始化失败，本轮停用该评估：{exc!r}", file=sys.stderr)
    # 新增结束：初始化可选的分系统最大信息速率评估器。

    helper.update_leo_satellite_positions()
    helper.update_geo_satellite_positions()
    helper.update_flying_terminal_positions()
    helper.update_fixed_terminal_positions()
    helper.update_ttc_station_positions()
    helper.update_ground_station_positions()

    helper.update_flying_terminal_access_selection(min_elevation_deg=min_elevation_deg)
    helper.update_fixed_terminal_access_selection(min_elevation_deg=min_elevation_deg)
    helper.update_ground_station_access_selection(min_elevation_deg=min_elevation_deg)
    helper.update_ttc_station_access_selection(min_elevation_deg=min_elevation_deg)

    # 初始接入函数已在每个对象选星成功后立即完成正式分束。
    # 旧批量调用必须停用，否则会为同一对象重复占用波束资源。
    # helper.assign_default_beams_for_all_terminals()
    # helper.assign_default_beams_for_ttc_stations()

    quality_records = {
        "Flying_Terminal": {},
        "Fixed_Terminal": {},
        "TTC_Station": {},
    }

    while helper.current_time < helper.simulation_duration_s:
        print("当前仿真时刻:", helper.current_time)
        # todo start: 接入切换日志输出 - 链路质量评估记录每个仿真时刻
        # 作用：保留原后台运行日志输出，同时将链路质量评估的每个仿真时间步写入接入切换日志。
        helper._record_access_handover_log_only(f"当前仿真时刻: {helper.current_time}")
        # todo end: 接入切换日志输出 - 链路质量评估记录每个仿真时刻

        helper.update_leo_satellite_positions()
        helper.update_geo_satellite_positions()
        helper.update_flying_terminal_positions()
        helper.update_fixed_terminal_positions()
        helper.update_ttc_station_positions()
        helper.update_ground_station_positions()

        helper.reset_handover_flags_for_all_terminals()
        helper.reset_handover_flags_for_ground_stations()
        helper.reset_handover_flags_for_ttc_stations()

        # todo start: stk - 切换前修复已连接但无服务卫星的异常状态
        helper.repair_connected_state_without_serving_satellite()
        # todo end: stk - 切换前修复已连接但无服务卫星的异常状态

        helper.handover_trigger_for_flying_terminal()
        helper.handover_trigger_for_fixed_terminal()
        helper.handover_trigger_for_ground_station()
        helper.handover_trigger_for_ttc_station()

        # 切换函数已在切换成功后立即完成正式分束。
        # 旧批量调用必须停用，否则会覆盖终端波束 ID 并遗留首次占用关系。
        # helper.assign_default_beams_for_handover_terminals()
        # helper.assign_default_beams_for_handover_ttc_stations()
        # 波束指向调整已迁移至 SNR 计算前逐终端执行，此处暂不调用独立刷新步骤。
        # helper.refresh_serving_beam_coverage_centers_for_all_terminals()
        helper.update_terminal_params_for_all_terminals_by_serving_system()
        helper.update_terminal_params_for_ttc_stations_by_serving_system()

        # 公共接口沿用历史 snr 命名，当前实际计算并保存的是 C/N0（dB-Hz）。
        helper.calculate_downlink_snr_for_flying_terminals(
            additional_loss_db=additional_loss_db,
        )
        helper.calculate_downlink_snr_for_fixed_terminals(
            additional_loss_db=additional_loss_db,
        )
        helper.calculate_downlink_snr_for_ttc_stations(
            additional_loss_db=additional_loss_db,
        )

        helper.calculate_downlink_signaling_snr_for_flying_terminals(
            additional_loss_db=additional_loss_db,
        )
        helper.calculate_downlink_signaling_snr_for_fixed_terminals(
            additional_loss_db=additional_loss_db,
        )
        helper.calculate_downlink_signaling_snr_for_ttc_stations(
            additional_loss_db=additional_loss_db,
        )

        helper.calculate_uplink_snr_for_flying_terminals(
            additional_loss_db=additional_loss_db,
        )
        helper.calculate_uplink_snr_for_fixed_terminals(
            additional_loss_db=additional_loss_db,
        )
        helper.calculate_uplink_snr_for_ttc_stations(
            additional_loss_db=additional_loss_db,
        )

        helper.calculate_uplink_signaling_snr_for_flying_terminals(
            additional_loss_db=additional_loss_db,
        )
        helper.calculate_uplink_signaling_snr_for_fixed_terminals(
            additional_loss_db=additional_loss_db,
        )
        helper.calculate_uplink_signaling_snr_for_ttc_stations(
            additional_loss_db=additional_loss_db,
        )

        helper.record_current_step_ttc_station_snr_to_csv()
        helper.allocate_bandwidth_for_all_terminals()

        build_current_step_quality_records(
            helper=helper,
            quality_records=quality_records,
            demodulation_cache=demodulation_cache,
            link_margin_context=link_margin_context,
        )

        helper.record_current_step()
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
        # todo start: 接入切换日志输出 - 链路质量评估保持时间步日志分隔
        # 作用：保留原后台空行输出，同时在接入切换日志中追加空行。
        helper._record_access_handover_log_only("")
        # todo end: 接入切换日志输出 - 链路质量评估保持时间步日志分隔

    export_quality_records_to_csv(project_root, quality_records)
    export_link_service_timeline_from_quality_records(
        project_root,
        quality_records,
        helper.time_step_s,
    )

    print("仿真结束。")
    print("记录步数：{0}".format(len(helper.simulation_records)))
    # todo start: 接入切换日志输出 - 链路质量评估记录仿真结束信息
    # 作用：保留原后台结束提示输出，同时将链路质量评估结束提示写入接入切换日志。
    helper._record_access_handover_log_only("仿真结束。")
    helper._record_access_handover_log_only("记录步数：{0}".format(len(helper.simulation_records)))
    # todo end: 接入切换日志输出 - 链路质量评估记录仿真结束信息
