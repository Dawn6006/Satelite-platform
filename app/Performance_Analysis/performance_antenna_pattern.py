# -*- coding: utf-8 -*-
"""
performance_antenna_pattern.py
==============================

天线方向图评估脚本。

本脚本用于在仿真过程中生成导入终端的天线方向图评估结果。

当前版本定位：
    1. 按规范文件名读取多个终端轨迹与姿态文件；
    2. 导入文件数量等于场景飞行终端数量；
    3. 全部导入终端参与接入选择和波束分配；
    4. 为全部导入终端分别输出方向图；
    5. 不在主循环中使用默认方向图计算链路质量；
    6. 不选择终端已有的第几套接收天线；
    7. 将满足目标 C/N0 所需的终端绝对接收增益作为未知量；
    8. 根据当前位置、姿态、服务卫星、服务波束和链路预算参数，
       先把卫星方向转换到终端天线坐标系，
       再反推当前方向下满足业务要求所需的绝对增益；
    9. 仿真结束后，将 Required Gain 与绝对增益默认方向图逐方向比较，
       用全部散点中的最大增益不足量统一提高整张默认方向图；
    10. C/N0 由界面或配置直接输入，脚本直接使用该值完成反推；
    11. 仿真结束后，先输出原始散点，再按最大不足量统一修正默认方向图。

核心物理计算：
    1. 每个有效仿真时刻先反推 Required G/T：
       Required G/T
       = Target C/N0
       - Effective EIRP
       + Path Loss
       + Additional Loss
       + 10log10(k)
    2. 使用链路预算模块统一的 290 K 系统噪声温度换算绝对接收增益：
       Required Gain = Required G/T + 10log10(290)
    3. 仿真结束后计算各散点的增益不足量：
       Deficit = Required Gain - Default Gain
    4. 取最大正不足量统一修正整张默认图：
       Uniform Correction = max(0, all Deficit)
       Output Gain = Default Gain + Uniform Correction

重要口径：
    1. 本脚本不读取终端配置页面或终端模板中的最大 G/T；
    2. 系统噪声温度使用链路预算模块统一定义的 290 K；
    3. 本脚本不使用终端已有方向图计算当前链路质量；
    4. 默认绝对增益方向图只在仿真结束后的后处理阶段参与比较和修正；
    5. 卫星发射增益、有效 EIRP、自由空间路径损耗和坐标转系继续复用原系统函数。
    6. 整张图只统一增加同一个 dB 数，不使用局部插值，
       因此默认图的主瓣、旁瓣、零陷和峰值位置保持不变。

代码组织原则：
    1. 本文件只保留参数读取、仿真编排和函数调用；
    2. 轨迹读取、链路预算反推、散点构造和方向图导出函数统一放在
       Performance_Analysis/statistics.py 的“天线方向图评估脚本辅助函数”区域；
    3. 复杂调用前使用注释说明该调用读取什么数据、完成什么工作。
"""

# copy 用于在覆盖终端当前位置之前保存上一时刻位置。
# 剩余服务时长切换需要比较前后两个时刻的位置，因此这里必须使用深拷贝，
# 避免 previous_position 和 position 指向同一个可变字典。
# todo start: 剩余服务时长切换 - 导入位置缓存工具
# 作用：保存外部导入轨迹上一时刻位置时使用深拷贝，避免当前位置覆盖影响剩余服务时长计算。
import copy
# todo end: 剩余服务时长切换 - 导入位置缓存工具

# math 用于判断输出角度间隔是否为 1.0 或 0.5。
# os 用于组成工程目录、扫描导入文件和清理历史输出。
# sys 用于把工程根目录加入模块搜索路径。
import math
import os
import sys


# __file__ 是当前脚本路径。
# current_dir 是 Performance_Analysis 目录。
# project_root 是整个 Multi_SatComm_Analysis_System_7.23 工程根目录。
# 将 project_root 放入 sys.path 后，无论从工程根目录还是脚本目录启动，
# 都可以稳定导入 Config、Performance_Analysis 和 Simulation_Analysis。
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
if project_root not in sys.path:
    sys.path.insert(0, project_root)


# 天线方向图评估只扫描这个固定目录。
# 界面每次整批导入轨迹文件时，会先替换该目录中的上一批文件。
# 脚本不从 performance_config.py 读取轨迹绝对路径，避免配置快照与实际目录不一致。
TRAJECTORY_IMPORT_DIR = os.path.join(
    project_root,
    "Input_Files",
    "Performance_Evaluation",
    "Antenna_Pattern_Evaluation",
    "Import_File",
)

# analysis_config 提供场景、卫星、接入、切换、波束和仿真时间等配置。
# performance_config 只提供天线方向图评估自己的目标 C/N0 和输出角度间隔。
from Config import analysis_config
from Performance_Analysis import performance_config

# 以下辅助量和函数统一定义在 statistics.py：
# OUTPUT_ANGLE_STEP_DEG：
#     performance_config 未提供角度间隔时使用的默认值。
# validate_and_sort_trajectory_attitude_files()：
#     校验 Flying_Terminal_N.csv 文件名和连续编号，并按数字编号排序。
# load_trajectory_attitude_files()：
#     一次性读取全部轨迹与姿态数据，并按终端 ID 和数据行索引缓存。
# build_current_step_antenna_pattern_record()：
#     计算当前终端在当前时刻的方向角和绝对 Required Gain 散点。
# export_antenna_pattern_from_records()：
#     仿真结束后完成默认绝对增益图比较、统一修正和 CSV 导出。
from Performance_Analysis.statistics import (
    OUTPUT_ANGLE_STEP_DEG,
    build_current_step_antenna_pattern_record,
    export_antenna_pattern_from_records,
    load_trajectory_attitude_files,
    validate_and_sort_trajectory_attitude_files,
)

# ScenarioHelper 是原仿真系统的统一场景管理对象。
# 本脚本复用它创建卫星、终端和波束，并执行接入、切换、波束分配和时间推进。
from Simulation_Analysis.core.scenario_helper import ScenarioHelper

# generate_attitude_deviation() 根据随机种子、仿真时刻和终端 ID
# 生成可复现的 yaw/pitch/roll 姿态控制偏差。
from Simulation_Analysis.models.deviation_model import generate_attitude_deviation


SYSTEM_ID_TO_EVALUATION_SYSTEM = {
    "WB1": ("System1", "系统1"),
    "WB2": ("System2", "系统2"),
    "REL": ("System3", "系统3"),
    "XW": ("System4", "系统4"),
}


def resolve_single_evaluation_system(helper):
    """根据实际初始化出的卫星校验并返回唯一评估系统。"""
    enabled_system_ids = set()
    for satellite_map in (helper.geo_satellite_map, helper.leo_satellite_map):
        for satellite in satellite_map.values():
            system_id = satellite.get_system_id()
            if system_id is not None:
                enabled_system_ids.add(str(system_id))

    unsupported_system_ids = sorted(
        system_id
        for system_id in enabled_system_ids
        if system_id not in SYSTEM_ID_TO_EVALUATION_SYSTEM
    )
    if unsupported_system_ids:
        raise ValueError(
            "天线方向图评估检测到不支持的卫星系统：{}。".format(
                "、".join(unsupported_system_ids)
            )
        )

    enabled_systems = sorted(
        (
            SYSTEM_ID_TO_EVALUATION_SYSTEM[system_id]
            for system_id in enabled_system_ids
        ),
        key=lambda item: item[0],
    )
    if not enabled_systems:
        raise ValueError(
            "未检测到已启用的卫星系统。\n\n"
            "请先在“场景设定”中完成卫星系统配置。"
        )
    if len(enabled_systems) > 1:
        enabled_system_labels = "、".join(item[1] for item in enabled_systems)
        raise ValueError(
            "检测到多个卫星系统：{}。\n\n"
            "天线方向图评估仅支持单系统场景。\n"
            "请在“场景设定”中仅保留一个卫星系统后重新分析。".format(
                enabled_system_labels
            )
        )

    return enabled_systems[0]


# =============================================================================
# 天线方向图评估主流程
# =============================================================================
# 本入口只组织调用。全部具体计算和文件解析函数位于 statistics.py 的
# “天线方向图评估脚本辅助函数”区域。
if __name__ == "__main__":
    # min_elevation_deg：
    #     终端选择候选服务卫星时使用的最小仰角门限。
    # additional_loss_db：
    #     链路预算中除自由空间路径损耗外统一叠加的附加损耗。
    # attitude_deviation_deg：
    #     姿态控制偏差的最大绝对值，用于生成每秒姿态误差。
    # deviation_random_seed：
    #     固定随机种子，保证同一输入条件下重复运行得到相同姿态偏差。
    min_elevation_deg = float(getattr(analysis_config, "min_elevation_deg", 10.0))
    additional_loss_db = float(getattr(analysis_config, "default_additional_loss_db", 0.0))
    attitude_deviation_deg = float(getattr(analysis_config, "attitude_deviation_deg", 0.0))
    deviation_random_seed = getattr(analysis_config, "deviation_random_seed", 0)

    # required_cn0_db_hz 是界面直接输入的目标 C/N0。
    # 本脚本直接使用该值反推 Required Gain，不经过链路余量或解调门限换算。
    required_cn0_db_hz = performance_config.ANTENNA_PATTERN_CN0_DB_HZ
    if required_cn0_db_hz in (None, ""):
        raise ValueError("请先在天线方向图评估界面填写 C/N0。")
    required_cn0_db_hz = float(required_cn0_db_hz)
    # 确保固定导入目录存在，然后扫描其中的全部普通文件。
    # 此处先收集相对工程根目录的路径，后续由统计函数统一解析为绝对路径。
    os.makedirs(TRAJECTORY_IMPORT_DIR, exist_ok=True)
    trajectory_attitude_files = []
    for file_name in os.listdir(TRAJECTORY_IMPORT_DIR):
        file_path = os.path.join(TRAJECTORY_IMPORT_DIR, file_name)
        if os.path.isfile(file_path):
            trajectory_attitude_files.append(os.path.relpath(file_path, project_root))

    # 校验导入文件名必须从 Flying_Terminal_0.csv 开始连续编号。
    # 文件名中的数字直接决定终端 ID，不使用文件选择顺序重新编号。
    # 按数字编号排序后，文件、终端对象、散点文件和方向图文件保持一一对应。
    trajectory_attitude_files = validate_and_sort_trajectory_attitude_files(
        trajectory_attitude_files
    )

    # 创建统一场景助手。
    # helper 内部保存 simulation_duration_s、time_step_s、current_time，
    # 以及卫星表、终端表、波束表和当前服务关系。
    helper = ScenarioHelper(config_module=analysis_config)

    # 一次性读取全部导入轨迹和姿态。
    # 返回结构为：
    # {
    #     "Flying_Terminal_0": {
    #         "file_name": ...,
    #         "launch_point_longitude_deg": ...,
    #         "launch_point_latitude_deg": ...,
    #         "records_by_time": {0: {...}, 1: {...}, ...},
    #     },
    # }
    # 读取阶段同时检查必要字段和仿真时间覆盖范围，主循环不再反复打开 CSV。
    trajectory_data_by_terminal = load_trajectory_attitude_files(
        project_root=project_root,
        trajectory_attitude_files=trajectory_attitude_files,
        simulation_duration_s=helper.simulation_duration_s,
        time_step_s=helper.time_step_s,
    )

    # 输出角度间隔来自天线方向图评估界面。
    # 1.0 度和 0.5 度必须分别读取对应分辨率的真实默认方向图；
    # 本脚本不会把 1 度默认图自动重采样成 0.5 度默认图。
    output_angle_step_deg = float(
        getattr(
            performance_config,
            "ANTENNA_PATTERN_OUTPUT_ANGLE_STEP_DEG",
            OUTPUT_ANGLE_STEP_DEG,
        )
    )
    if not (
        math.isclose(output_angle_step_deg, 1.0)
        or math.isclose(output_angle_step_deg, 0.5)
    ):
        raise ValueError("方向图角度间隔只支持 1.0 或 0.5 度。")

    # 先按正式配置建立卫星对象，再根据实际创建结果执行单系统校验。
    # 这样直接运行脚本也无法绕过界面的单系统限制。
    helper.initialize_simulation_state()
    helper.initialize_leo_satellites()
    helper.initialize_geo_satellites()
    evaluation_system_dir, evaluation_system_label = resolve_single_evaluation_system(
        helper
    )

    if math.isclose(output_angle_step_deg, 1.0):
        resolution_dir = "1deg"
        resolution_label = "1°"
    else:
        resolution_dir = "0p5deg"
        resolution_label = "0.5°"

    # 每个系统持有独立的默认方向图文件；文件格式继续使用8.26新版
    # Pattern读取和绝对增益计算所要求的Angle A/Angle B网格口径。
    default_pattern_csv_path = os.path.join(
        project_root,
        "Input_Files",
        "Performance_Evaluation",
        "Antenna_Pattern_Evaluation",
        "Default_Antenna_Pattern",
        evaluation_system_dir,
        resolution_dir,
        "Default_Antenna_Pattern.csv",
    )
    if not os.path.isfile(default_pattern_csv_path):
        raise FileNotFoundError(
            "未找到{}的{}默认天线方向图。\n\n"
            "请补充对应的预置文件后重新分析。".format(
                evaluation_system_label,
                resolution_label,
            )
        )

    # Raw_Samples 保存每秒原始绝对增益需求散点。
    # Analysis_Results 保存最终 1 度或 0.5 度绝对增益方向图矩阵。
    # 每次运行开始前清理旧 CSV，避免本次结果与上一轮终端集合混合。
    output_dir = os.path.join(project_root, "Output_Files", "Antenna_Pattern")
    raw_samples_dir = os.path.join(output_dir, "Raw_Samples")
    analysis_results_dir = os.path.join(output_dir, "Analysis_Results")
    for result_dir in (raw_samples_dir, analysis_results_dir):
        os.makedirs(result_dir, exist_ok=True)
        for old_file_name in os.listdir(result_dir):
            old_file_path = os.path.join(result_dir, old_file_name)
            if os.path.isfile(old_file_path) and old_file_name.lower().endswith(".csv"):
                os.remove(old_file_path)

    # 飞行终端对象仍由原系统 initialize_flying_terminals() 创建。
    # 但本功能的终端数量由实际导入文件数量决定，因此这里只在内存中临时修改：
    # 1. 保存各类飞行终端原 terminal_count；
    # 2. 暂时把所有类型数量清零；
    # 3. 把第一种飞行终端模板的数量设为导入文件数量；
    # 4. 调用原函数创建 Flying_Terminal_0、1、2...；
    # 5. 无论初始化是否成功，都在 finally 中恢复原配置对象。
    # 该过程不会改写 analysis_config.py 文件。
    flying_terminal_type_configs = analysis_config.flying_terminal_type_configs
    original_terminal_counts = {
        type_name: type_config["terminal_count"]
        for type_name, type_config in flying_terminal_type_configs.items()
    }
    try:
        for type_config in flying_terminal_type_configs.values():
            type_config["terminal_count"] = 0

        first_type_config = next(iter(flying_terminal_type_configs.values()))
        first_type_config["terminal_count"] = len(trajectory_data_by_terminal)

        # 按导入 CSV 数量创建飞行终端，确保每个规范文件名都能找到同 ID 终端对象。
        helper.initialize_flying_terminals()
    finally:
        for type_name, terminal_count in original_terminal_counts.items():
            flying_terminal_type_configs[type_name]["terminal_count"] = terminal_count

    # 打印本次动态终端数量及“终端 ID <- 源文件名”的对应关系。
    # 后续每个终端都会独立积累散点并独立输出一张方向图。
    print("评估终端数量：{}".format(len(trajectory_data_by_terminal)))
    for terminal_id, trajectory_data in trajectory_data_by_terminal.items():
        print("{} <- {}".format(terminal_id, trajectory_data["file_name"]))
    print("输入 C/N0：{} dB".format(required_cn0_db_hz))
    print("方向图角度间隔：{} 度".format(output_angle_step_deg))
    print("当前评估系统：{}".format(evaluation_system_label))
    print("默认天线方向图文件：{}".format(default_pattern_csv_path))

    # antenna_pattern_records_by_terminal 的数据结构为：
    # {
    #     "Flying_Terminal_0": [record_0, record_1, ...],
    #     "Flying_Terminal_1": [record_0, record_1, ...],
    # }
    # 每个列表只保存对应终端具备有效服务链路时生成的散点。
    antenna_pattern_records_by_terminal = {}
    for terminal_id, trajectory_data in trajectory_data_by_terminal.items():
        terminal = helper.get_terminal_by_id(terminal_id)

        # 第 0 条轨迹记录的经纬度作为终端发射坐标系的原点参考。
        # calc_terminal_lcs_angle() 后续需要发射点和发射方位角完成完整坐标转系。
        terminal.launch_point_longitude_deg = float(
            trajectory_data["launch_point_longitude_deg"]
        )
        terminal.launch_point_latitude_deg = float(
            trajectory_data["launch_point_latitude_deg"]
        )
        antenna_pattern_records_by_terminal[terminal_id] = []
    # todo start: 剩余服务时长切换 - 天线方向图接入切换状态
    # 作用：天线方向图评估首个时间步执行初始接入，后续时间步复用 ScenarioHelper 的两种切换策略。
    is_initial_access_done = False
    # todo end: 剩余服务时长切换 - 天线方向图接入切换状态

    # 主循环从 current_time=0 开始。
    # 每轮顺序固定为：
    # 更新卫星位置
    # -> 写入全部终端当前位置和姿态
    # -> 初始接入或切换判断
    # -> 波束分配和覆盖中心刷新
    # -> 为全部终端计算当前秒散点
    # -> 推进仿真时间。
    while helper.current_time < helper.simulation_duration_s:
        # 轨迹缓存使用整数数据行索引。
        # 当前工程按“第 0 条数据对应第 0 秒”的原系统读取口径取记录。
        target_time_s = int(helper.current_time)
        print("当前仿真时刻:", helper.current_time)

        # 从位置结果中读取当前时刻的 LEO 经纬高，更新所有 LEO 对象当前位置。
        helper.update_leo_satellite_positions()

        # 从位置结果中读取当前时刻的 GEO 经纬高，更新所有 GEO 对象当前位置。
        helper.update_geo_satellite_positions()

        # 所有导入终端都参与同一个场景中的接入、切换和波束资源分配。
        # 这里先把当前秒外部状态写回原有终端对象，再调用原系统流程。
        for terminal_id, trajectory_data in trajectory_data_by_terminal.items():
            records_by_time = trajectory_data["records_by_time"]
            terminal = helper.get_terminal_by_id(terminal_id)
            trajectory_record = records_by_time[target_time_s]

            # 将外部 CSV 中的当前状态写入原有飞行终端对象。
            # 后面的接入选择和波束分配继续复用原有 ScenarioHelper 流程。
            # todo start: 剩余服务时长切换 - 缓存导入轨迹上一时刻位置
            # 作用：天线方向图评估直接写入外部轨迹位置，因此需要在覆盖当前位置前保存上一时刻位置。
            if getattr(terminal, "position", None) is not None:
                terminal.previous_position = copy.deepcopy(terminal.position)
            # todo end: 剩余服务时长切换 - 缓存导入轨迹上一时刻位置
            # position 使用原系统统一的 LLH 字典格式：
            # longitude_deg 和 latitude_deg 的单位为度；
            # altitude_m 按导入文件 H 字段的原系统口径直接写入。
            terminal.position = {
                "coordinate_type": "llh",
                "longitude_deg": float(trajectory_record["longitude_deg"]),
                "latitude_deg": float(trajectory_record["latitude_deg"]),
                "altitude_m": float(trajectory_record["altitude_m"]),
            }
            # base_yaw/pitch/roll 是导入文件提供的基础姿态。
            # 文件缺失姿态列或单元格为空时，load_trajectory_attitude_files()
            # 已经将对应值处理为 0.0。
            base_yaw_deg = float(trajectory_record["yaw_deg"])
            base_pitch_deg = float(trajectory_record["pitch_deg"])
            base_roll_deg = float(trajectory_record["roll_deg"])
            # 按固定随机种子、仿真时间和终端 ID 生成可复现的姿态误差，
            # 再叠加到导入文件提供的基础偏航、俯仰和滚转角上。
            # 姿态偏差不是每次运行都任意变化。
            # 相同 seed、time_s、terminal_id 和 max_abs_deg 会得到同一组偏差，
            # 便于对比不同配置下的重复试验结果。
            attitude_delta = generate_attitude_deviation(
                seed=deviation_random_seed,
                time_s=helper.current_time,
                terminal_id=terminal_id,
                max_abs_deg=attitude_deviation_deg,
            )
            terminal.attitude = {
                "yaw_deg": base_yaw_deg + attitude_delta["yaw_deg"],
                "pitch_deg": base_pitch_deg + attitude_delta["pitch_deg"],
                "roll_deg": base_roll_deg + attitude_delta["roll_deg"],
            }
            # A 字段对应终端发射方位角。
            # 轨迹读取函数已经处理“当前行为空时沿用上一有效值”的规则。
            if trajectory_record["launch_azimuth_deg"] is not None:
                terminal.set_launch_azimuth_deg(
                    trajectory_record["launch_azimuth_deg"]
                )
            terminal.current_time = helper.current_time

        # todo start: 剩余服务时长切换 - 天线方向图评估接入切换流程
        # 作用：首个仿真步执行初始接入，后续仿真步按 analysis_config.handover_policy 执行切换判断。
        # 第 0 秒还没有任何历史服务关系，因此执行初始接入。
        # 第 1 秒及以后复用原系统切换流程，不在本脚本中重新实现接入算法。
        if not is_initial_access_done:
            # 初始接入：计算每个终端对候选卫星的仰角，并按接入策略选择服务卫星。
            helper.update_flying_terminal_access_selection(min_elevation_deg=min_elevation_deg)

            # 初始接入函数已在每个飞行终端选星成功后立即完成正式分束。
            # helper.assign_default_beams_for_flying_terminals()
            is_initial_access_done = True
        else:
            # 每个后续时间步先清空切换标志，避免沿用上一时刻的切换状态。
            helper.reset_handover_flags_for_all_terminals()

            # todo start: stk - 天线方向图切换前修复已连接但无服务卫星的异常状态
            helper.repair_connected_state_without_serving_satellite()
            # todo end: stk - 天线方向图切换前修复已连接但无服务卫星的异常状态

            # 按 analysis_config.handover_policy 执行仰角切换或剩余服务时长切换判断。
            helper.handover_trigger_for_flying_terminal()

            # 切换函数已在飞行终端切换成功后立即完成正式分束。
            # helper.assign_default_beams_for_handover_flying_terminals()
        # todo end: 剩余服务时长切换 - 天线方向图评估接入切换流程
        for terminal_id in trajectory_data_by_terminal:
            terminal = helper.get_terminal_by_id(terminal_id)

            # build_current_step_antenna_pattern_record() 完成以下工作：
            # 1. 读取当前服务卫星、服务波束、终端位置和终端姿态；
            # 2. 复用主链路预算的原函数调整当前终端的服务 Tx 波束指向；
            # 3. 复用 calc_terminal_lcs_angle() 计算当前方向 Theta/Phi；
            # 4. 复用卫星发射增益、有效 EIRP、距离和路径损耗计算函数；
            # 5. 按目标 C/N0 反推当前方向所需的绝对 Required Gain；
            # 6. 返回一条 dict 散点记录。
            # 当前时刻没有服务卫星或服务波束时返回 None。
            # 此处不读取界面或终端模板中的最大 G/T。
            record = build_current_step_antenna_pattern_record(
                helper=helper,
                target_terminal=terminal,
                required_cn0_db_hz=required_cn0_db_hz,
                additional_loss_db=additional_loss_db,
            )
            if record is not None:
                antenna_pattern_records_by_terminal[terminal_id].append(record)

        # advance_simulation_time() 同时更新 current_time 和 current_step_index。
        # 本轮所有终端处理完成后才推进时间，确保它们使用同一仿真时刻的场景状态。
        helper.advance_simulation_time()
        print("")

    print("仿真结束。")
    print("记录步数：{}".format(helper.current_step_index))

    # 主循环结束后才进行绝对增益方向图后处理。
    # 每个终端分别计算自己的最大增益不足量，不混用其他终端的散点。
    for terminal_id, antenna_pattern_records in antenna_pattern_records_by_terminal.items():
        terminal = helper.get_terminal_by_id(terminal_id)

        # 全程没有有效服务链路时，该终端没有可用于评估的方向散点。
        # 删除可能残留的同名旧结果，避免用户误把历史文件当成本轮结果。
        if not antenna_pattern_records:
            old_output_paths = [
                os.path.join(raw_samples_dir, terminal_id + "_raw_samples.csv"),
                os.path.join(analysis_results_dir, terminal_id + "_antenna_pattern.csv"),
                os.path.join(analysis_results_dir, terminal_id + "_1deg_antenna_pattern.csv"),
                os.path.join(analysis_results_dir, terminal_id + "_0p5deg_antenna_pattern.csv"),
            ]
            for old_output_csv_path in old_output_paths:
                if os.path.isfile(old_output_csv_path):
                    os.remove(old_output_csv_path)

            print("终端 {} 没有有效散点，跳过输出。".format(terminal_id))
            continue

        # export_antenna_pattern_from_records() 的处理顺序：
        # 1. 输出包含 Required_Gain_dBi 的原始散点 CSV；
        # 2. 读取绝对增益默认方向图；
        # 3. 在每个散点最近网格计算 Deficit = Required Gain - Default Gain；
        # 4. Uniform Correction = max(0, all Deficit)；
        # 5. Output Gain = Default Gain + Uniform Correction；
        # 6. 输出最终 Angle A/Angle B 绝对增益方向图矩阵。
        export_result = export_antenna_pattern_from_records(
            project_root=project_root,
            target_terminal=terminal,
            records=antenna_pattern_records,
            default_pattern_csv_path=default_pattern_csv_path,
            output_angle_step_deg=output_angle_step_deg,
        )

        print("终端：{}".format(terminal_id))
        print("原始天线方向图散点数量：{}".format(export_result["raw_record_count"]))
        print("超出方向图范围散点数量：{}".format(export_result["out_of_range_record_count"]))
        print("有效方向点数量：{}".format(export_result["valid_direction_count"]))
        print("增益不足散点数量：{}".format(export_result["correction_sample_count"]))
        print("修改网格数量：{}".format(export_result["modified_grid_count"]))
        print(
            "统一增益修正量：{} dB".format(
                export_result["uniform_correction_db"]
            )
        )
        print(
            "默认方向图峰值：{} dBi".format(
                export_result["default_peak_gain_dbi"]
            )
        )
        print(
            "输出方向图峰值：{} dBi".format(
                export_result["output_peak_gain_dbi"]
            )
        )
        print("原始散点 CSV：", export_result["raw_csv_path"])
        print("天线方向图 CSV：", export_result["pattern_csv_path"])
