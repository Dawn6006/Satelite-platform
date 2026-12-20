# -*- coding: utf-8 -*-
"""
routing_main.py
===============

routing_v1 选路主流程脚本。

本文件只负责按步骤调度选路仿真，结构对齐 Simulation_Analysis/analysis_main.py。
也就是说：这里展示“选路从配置读取到结果输出的完整顺序”，具体计算细节放在
对应模块中实现。

具体执行能力分别放在其他脚本中：
    1. routing_config.py: 选路配置和 UI 请求构造；
    2. routing_runner.py: 运行上下文初始化、时间步循环、单步选路、CSV 输出；
    3. inter_system_routing.py: TTC 直连、卫星回退、拓扑构建、路径搜索、代价评分；
    4. routing_snr_adapter.py: 逐候选链路质量和方向性业务波束试算。

整体调用链：
    routing_main.py
        -> build_ui_request_from_config()                  读取 routing_config.py，整理 UI 请求参数
        -> initialize_routing_context()                    初始化节点、时间范围、SNR provider 和业务参数
            -> ScenarioHelper.initialize_xxx()             初始化卫星、终端、TTC、地面站对象
            -> _detect_position_common_max_time_index()    检查 Position 文件共同可用时间范围
            -> find_node_by_id()                           找到发送端和接收端真实对象
            -> RoutingSnrLinkQualityProvider()             绑定当前 helper，创建候选链路质量试算器
        -> run_routing_time_loop()                         按时间步循环执行选路
            -> run_single_routing_step()                   执行一个时间步的一次选路
                -> prepare_routing_step_state()             只更新位置并重置切换标志
                -> search_route_candidates()                保留背景占用，只读搜索并评分全部候选
                    -> _try_direct_ttc_flying_route()      TTC 与飞行终端直连判定
                    -> build_policy_constrained_access_candidates()
                                                            应用保持/切换许可并生成硬过滤候选
                    -> build_mixed_topology()              构建卫星/地面站混合拓扑
                    -> k_shortest_paths()                  为每组接入星生成 K 条最低时延内部路径
                    -> _apply_dynamic_route_candidate_costs()
                                                            在本时间步候选内归一化并评分
                -> commit_best_route_candidate()
                                                            先无地面中转、同层按 cost 预检查并正式提交资源
                -> evaluate_selected_route_access_capacity()
                                                            沿用已提交预算，补算反方向并查最大信息速率
                -> update_background_nodes_after_ui_route()
                                                            跳过 UI 端点，维护背景必要切换与未接入节点
                -> fill_route_display_fields()
                                                            补充飞行终端当前 TTC 展示列
        -> write_routing_outputs()                         写出选路结果并生成速率图

推荐运行方式：
    python Simulation_Analysis/algorithms/routing_v1/routing_main.py

Python 版本：
    Python 3.8
"""

from __future__ import annotations

import os
import sys
import time


# ---------------------------------------------------------------------------
# 0. 准备项目根目录导入路径
# ---------------------------------------------------------------------------
# 作用：
#     本脚本位于 Simulation_Analysis/algorithms/routing_v1/ 目录下。
#     如果直接运行本脚本，Python 默认只能稳定找到当前目录附近的模块。
#     这里把项目根目录加入 sys.path，保证下面可以使用绝对导入：
#         Simulation_Analysis.algorithms.routing_v1.xxx
#         Config.xxx
#     这一步只影响 Python 模块搜索路径，不读取配置、不创建节点、不执行选路。
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(os.path.dirname(os.path.dirname(current_dir)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)


# 从 routing_config.py 导入：
#     ROUTING_CONFIG:
#         选路统一配置字典，包含收发节点、时间范围、步长、权重、仰角门限、输出目录等。
#     build_ui_request_from_config():
#         把 ROUTING_CONFIG 转成后续选路流程统一使用的 ui_request 字典。
from Simulation_Analysis.algorithms.routing_v1.routing_config import (
    ROUTING_CONFIG,
    build_ui_request_from_config,
)

# 从 routing_runner.py 导入公开编排函数：
#     initialize_routing_context():
#         初始化本次选路需要的所有运行上下文。
#     run_routing_time_loop():
#         按时间步循环调用核心选路。
#     write_routing_outputs():
#         把选路结果统一写入 CSV。
#     write_flying_terminal_batch_outputs():
#         把其他飞行终端的试算结果写入独立目录。
#
# 注意：
#     routing_main.py 不直接导入 routing_runner.py 中以下划线开头的内部工具函数。
#     这样可以保持调用关系清晰：主流程只调公开编排函数，细节留在 runner 内部。
from Simulation_Analysis.algorithms.routing_v1.routing_runner import (
    initialize_routing_context,
    run_routing_time_loop,
    write_flying_terminal_batch_outputs,
    write_routing_outputs,
)


if __name__ == "__main__":
    # 记录主流程真实运行耗时。
    # 这里统计的是从进入 routing_main.py 到写出结果结束的墙钟时间，
    # 不写入 CSV，只用于终端提示。
    routing_wall_start = time.perf_counter()

    # -----------------------------------------------------------------------
    # 1. 读取 routing_config.py，并构造 UI 请求
    # -----------------------------------------------------------------------
    # build_ui_request_from_config():
    #     所属脚本：
    #         routing_config.py
    #     输入：
    #         ROUTING_CONFIG 配置字典。
    #     输出：
    #         ui_request 字典。
    #     作用：
    #         把配置文件中的发送端、接收端、节点类型、时间范围、步长等参数整理成
    #         后续 initialize_routing_context() 能统一读取的请求格式。
    #     说明：
    #         这一步只做“配置格式整理”，不会初始化 ScenarioHelper，也不会执行选路。
    ui_request = build_ui_request_from_config(ROUTING_CONFIG)

    # 打印本次选路的关键配置，便于运行前确认：
    #     - 本次从哪个节点发，发到哪个节点；
    #     - 使用哪个时间范围和时间步长；
    #     - 三个前端业务权重是多少；
    #     - 后端固定惩罚项是多少；
    #     - 普通接入、TTC 直连、TTC 卫星接入分别使用哪个仰角门限。
    print("=" * 72)
    print("[routing_main] routing_v1 选路仿真主流程")
    print("=" * 72)
    print("  发送端: {} ({})".format(
        ROUTING_CONFIG["source_node_id"],
        ROUTING_CONFIG["source_node_type"],
    ))
    print("  接收端: {} ({})".format(
        ROUTING_CONFIG["target_node_id"],
        ROUTING_CONFIG["target_node_type"],
    ))
    if ROUTING_CONFIG["time_range"] is None:
        time_range_text = "auto(Position common range)"
    else:
        time_range_text = "{} ~ {}".format(
            ROUTING_CONFIG["time_range"][0],
            ROUTING_CONFIG["time_range"][1],
        )
    print("  时间范围: {}, 步长: {}".format(time_range_text, ROUTING_CONFIG["step_interval"]))
    print("  前端业务权重(归一化): 时延 w_delay={}, C/N0 w_snr={}, 仰角 w_elevation={}".format(
        ROUTING_CONFIG["w_delay"],
        ROUTING_CONFIG["w_snr"],
        ROUTING_CONFIG["w_elevation"],
    ))
    print("  可选路径惩罚权重: 系统切换 w_system_switch={} / 次, 地面中转 w_ground_relay={} / 个".format(
        ROUTING_CONFIG["w_system_switch"],
        ROUTING_CONFIG["w_ground_relay"],
    ))
    print("  最大星间跳数: {}".format(ROUTING_CONFIG.get("max_isl_hops")))
    print("  单侧接入候选卫星数: {}".format(
        ROUTING_CONFIG.get("access_candidate_count", 5)
    ))
    print("  每组接入星内部候选路径数: {}".format(
        ROUTING_CONFIG.get("internal_path_candidate_count", 1)
    ))
    print("=" * 72)

    # -----------------------------------------------------------------------
    # 2. 初始化选路运行上下文
    # -----------------------------------------------------------------------
    # initialize_routing_context():
    #     所属脚本：
    #         routing_runner.py
    #     输入：
    #         position_dir:
    #             Position CSV 根目录，用于判断各类节点共同可用的时间范围。
    #         output_dir:
    #             后续 CSV 输出目录，先存入 context，真正写文件发生在步骤 4。
    #         ui_request:
    #             步骤 1 生成的收发节点和时间范围请求。
    #         min_elevation_deg:
    #             普通终端/地面站接入卫星的仰角门限。
    #         ttc_flying_min_elevation_deg:
    #             TTC 与飞行终端直连、以及飞行终端展示 TTC 连接关系时使用的仰角门限。
    #         ttc_satellite_min_elevation_deg:
    #             TTC 作为固定终端经卫星接入时使用的仰角门限。
    #         权重、兼容命名的链路质量参考值、额外损耗等：
    #             后续传给核心选路和 RoutingSnrLinkQualityProvider。
    #     内部主要调用：
    #         _load_nodes_via_scenario_helper():
    #             创建 ScenarioHelper，并初始化卫星、飞行终端、固定终端、TTC、地面站。
    #         _detect_position_common_max_time_index():
    #             读取 Position 目录，得到所有节点共同可用的最大时间步。
    #         find_node_by_id():
    #             从 nodes_dict 中找到 source_node 和 target_node 的真实对象。
    #         RoutingSnrLinkQualityProvider():
    #             创建逐候选链路质量/方向性波束试算器，供后续
    #             build_access_candidates() 调用。
    #     输出：
    #         context:
    #             RoutingContext 对象。后续步骤不再散传大量变量，而是统一从 context 读取。
    #     说明：
    #         这一步会初始化对象和准备参数，但不会开始逐时间步选路。
    context = initialize_routing_context(
        position_dir=ROUTING_CONFIG["position_dir"],
        output_dir=ROUTING_CONFIG["output_dir"],
        ui_request=ui_request,
        min_elevation_deg=ROUTING_CONFIG["min_elevation_deg"],
        ttc_flying_min_elevation_deg=ROUTING_CONFIG["ttc_flying_min_elevation_deg"],
        ttc_satellite_min_elevation_deg=ROUTING_CONFIG["ttc_satellite_min_elevation_deg"],
        max_leo_isl_distance_m=ROUTING_CONFIG["max_leo_isl_distance_m"],
        max_isl_hops=ROUTING_CONFIG.get("max_isl_hops"),
        enable_snr=ROUTING_CONFIG["enable_snr"],
        delay_ref_ms=ROUTING_CONFIG["delay_ref_ms"],
        snr_ref_db=ROUTING_CONFIG["snr_ref_db"],
        w_delay=ROUTING_CONFIG["w_delay"],
        w_snr=ROUTING_CONFIG["w_snr"],
        w_elevation=ROUTING_CONFIG["w_elevation"],
        missing_snr_score=ROUTING_CONFIG["missing_snr_score"],
        additional_loss_db=ROUTING_CONFIG["additional_loss_db"],
        log_prefix="[routing_main]",
    )

    # -----------------------------------------------------------------------
    # 3. 按时间步执行选路
    # -----------------------------------------------------------------------
    # run_routing_time_loop():
    #     所属脚本：
    #         routing_runner.py
    #     输入：
    #         context:
    #             步骤 2 生成的 RoutingContext。
    #     内部循环：
    #         for time_index in context.time_indices:
    #             run_single_routing_step(context, time_index, step_idx)
    #     run_single_routing_step() 内部调用关系：
    #         1. prepare_routing_step_state()
    #            所属脚本：routing_runner.py
    #            作用：
    #                设置 helper.current_time；
    #                更新 LEO/GEO/飞行终端/固定终端/TTC/地面站位置；
    #                重置普通接入、地面站、TTC 和飞行终端测控切换标志。
    #            注意：
    #                这一步本身不做初始接入、切换或波束分配；当前位置准备完成后，
    #                下一步在保留背景节点已有资源占用的情况下开始 UI 候选搜索。
    #
    #         2. search_route_candidates()
    #            所属脚本：inter_system_routing.py
    #            作用：
    #                执行真正的核心选路算法。
    #                如果用户显式选择 TTC_Station 与 Flying_Terminal 通信，先判断直连；
    #                若直连不满足仰角门限，则把 TTC 当作固定终端生成卫星接入候选；
    #                之后构建/使用混合拓扑；为每组接入星生成 K 条严格满足 ISL
    #                跳数约束的最低时延简单路径；再在全部候选内统一动态评分。
    #
    #         3. commit_best_route_candidate()
    #            所属脚本：routing_runner.py
    #            作用：
    #                核心算法返回独立候选集合。本步骤按候选优先级和 cost 升序
    #                复查真实波束，并正式写回第一条可提交路径。
    #         4. evaluate_selected_route_access_capacity()
    #            读取已提交路径，对两端业务上下行查最大速率。
    #         5. update_background_nodes_after_ui_route()
    #            所属脚本：routing_runner.py
    #            作用：跳过 A、B，维护已连接背景节点的必要切换，仅为未接入节点
    #                尝试初始接入。背景波束占用跨时间步保留，不逐步统一清理。
    #                首步背景尚未接入时仍在 UI 之后接入；本步背景资源变化影响下一步
    #                UI 搜索。增加背景数量可能改变选路结果，但不保证每次都不同。
    #         6. fill_route_display_fields()
    #            所属脚本：routing_runner.py
    #            作用：
    #                如果源端或目标端是飞行终端，补充其当前 TTC_Station 展示列。
    #                这两列不插入 total_path，也不参与 Dijkstra 或 cost 评分。
    #     输出：
    #         all_results:
    #             每个时间步一条选路结果，后续交给 write_routing_outputs() 写 CSV。
    #         batch_results:
    #             当接收端为飞行终端时，收集其他飞行终端每步的试算结果。
    batch_results = {}
    all_results = run_routing_time_loop(
        context=context,
        log_prefix="[routing_main]",
        batch_results=batch_results,
    )

    # -----------------------------------------------------------------------
    # 4. 写出 CSV 结果
    # -----------------------------------------------------------------------
    # write_routing_outputs():
    #     所属脚本：
    #         routing_runner.py
    #     输入：
    #         all_results:
    #             步骤 3 得到的所有时间步选路结果。
    #         context.output_dir:
    #             ROUTING_CONFIG 中配置的输出目录。
    #     内部调用：
    #         _write_route_result_csv():
    #             写 ui_route_result.csv，包含 time_index、source/target、total_path、
    #             source_flying_terminal_ttc_station_id、target_flying_terminal_ttc_station_id。
    #         _write_route_detail_csv():
    #             写 ui_route_detail.csv，主要用于查看接入时延、处理时延、总时延。
    #         _write_route_snr_csv():
    #             写 ui_route_SNR.csv，记录源/目标接入卫星和 SNR 摘要。
    #         _write_route_access_capacity_csv():
    #             写 ui_route_access_capacity.csv，记录两端各方向的接入能力。
    #         _write_route_full_candidates_csv():
    #             如果 write_full_candidates_csv=True，写全部候选路径，便于调试为什么选这条路。
    #         _draw_delay_figures_after_routing():
    #             根据 detail CSV 生成端到端时延图。
    #         _draw_access_rate_figures_after_routing():
    #             根据接入能力明细自动生成最大速率图。
    #     输出：
    #         output_paths:
    #             各 CSV 文件路径，供步骤 5 打印。
    output_paths = write_routing_outputs(
        results=all_results,
        output_dir=context.output_dir,
        log_prefix="[routing_main]",
    )
    batch_output_dir = write_flying_terminal_batch_outputs(batch_results, context.output_dir)

    # -----------------------------------------------------------------------
    # 5. 打印完成信息和运行耗时
    # -----------------------------------------------------------------------
    # 这一步不再调用选路函数，只做终端汇总展示：
    #     - 总共生成多少条结果；
    #     - 成功/失败各多少条；
    #     - 输出文件在哪里；
    #     - 本次主流程真实运行耗时。
    routing_wall_elapsed_s = time.perf_counter() - routing_wall_start
    print("")
    print("[routing_main] 选路仿真完成。")
    print("  总结果数: {}".format(len(all_results)))
    print("  成功数:   {}".format(sum(1 for item in all_results if item.get("is_success", False))))
    print("  失败数:   {}".format(sum(1 for item in all_results if not item.get("is_success", False))))
    print("  结果文件: {}".format(output_paths.get("route_result_path") or "未写出"))
    print("  详情文件: {}".format(output_paths.get("route_detail_path") or "未写出"))
    print("  SNR 文件: {}".format(output_paths.get("route_snr_path") or "未写出"))
    print("  接入能力明细: {}".format(output_paths.get("route_access_capacity_path") or "未写出"))
    for picture_path in output_paths["route_access_rate_picture_paths"]:
        print("  接入最大速率图: {}".format(picture_path))
    if output_paths.get("route_full_candidates_path"):
        print("  候选路径文件: {}".format(output_paths["route_full_candidates_path"]))
    if batch_output_dir:
        print("  飞行终端批量试算目录: {}".format(batch_output_dir))
    print("  运行耗时: {:.3f} s ({:.2f} min)".format(
        routing_wall_elapsed_s,
        routing_wall_elapsed_s / 60.0,
    ))
