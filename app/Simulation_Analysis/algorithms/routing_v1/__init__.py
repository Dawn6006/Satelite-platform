# -*- coding: utf-8 -*-
"""
routing_v1 包

第一版选路模块，包含以下文件：
    - routing_config.py         节点、门限、权重、时间范围和输出配置
    - routing_snr_adapter.py    候选链路质量与方向性业务波束试算
    - inter_system_routing.py   候选、拓扑、搜索、评分核心算法
    - routing_runner.py         场景初始化、时间步编排、资源提交和输出
    - routing_main.py           推荐命令行入口

阅读入口：同目录 ROUTING_V1_CALL_LOGIC_GUIDE.md 从一次时间步开始解释完整调用链。

注：位置加载与更新已统一由 scenario_helper.ScenarioHelper 承担。
"""

from Simulation_Analysis.algorithms.routing_v1.inter_system_routing import (
    RouteSearchResult,
    search_route_candidates,
    build_access_candidates,
    build_mixed_topology,
    dijkstra,
    k_shortest_paths,
    evaluate_route,
    infer_system_type,
)
