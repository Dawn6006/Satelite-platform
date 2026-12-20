# routing_v1 调用逻辑与选路方案（新手版）

本文说明当前 `routing_v1` 代码的调用顺序、选路策略和资源维护方式。

## 1. 先记住一句话

每个时间步，程序更新位置并保留背景节点已有的波束占用，为发送端和接收端
各找最多 5 颗“看得见、有正确业务波束、链路质量达标”的接入卫星；然后枚举两端接入星的组合，在卫星/地面站网络中为
每组生成前 K 条最低传播时延内部路径；再综合比较时延、链路质量和仰角，按综合代价
顺序尝试提交路径并占用波束。随后评估已提交路径两端的接入能力，再维护背景节点的必要切换
并为未接入节点尝试接入。

同一LEO星座内部默认只搜索该星座的星间子图；星间不可达时淘汰该接入组合，不经地面绕行。不同轨道面仍可同属同一星座。倾斜轨与极轨之间、不同系统之间保留地面转发。

这里有两个必须分清的阶段：

1. **计算候选**：只是试算，不永久改变终端和波束状态。
2. **提交路径**：选出路径后，才正式写回服务星、波束和服务关系。

资源模型必须区分两类对象：背景 Flying/Fixed/TTC 沿用新版仿真的默认四束接入；
当前 UI 发送端 A 只占卫星 Rx 业务束，接收端 B 只占卫星 Tx 业务束。GroundStation
和 Flying-TTC 关系继续使用各自原有规则，不套用默认四束。

背景占用跨时间步保留，不会在 A、B 搜索前统一释放。首个时间步若背景均未接入，
仍先处理 A、B，再安排背景初始接入；后续步 A、B 搜索时能看到背景此前保留的占用。

## 2. 文件分别负责什么

| 文件 | 可以把它理解成 | 主要职责 |
|---|---|---|
| `routing_config.py` | 设置面板 | 收发节点、时间、门限、权重、输出目录 |
| `routing_main.py` | 总导演 | 按“配置 → 初始化 → 循环 → 输出”调度 |
| `routing_runner.py` | 现场执行 | 初始化场景、编排时间步、提交资源、处理背景节点、写 CSV |
| `inter_system_routing.py` | 选路大脑 | 生成候选、建图、Dijkstra、评分，返回独立搜索结果 |
| `routing_snr_adapter.py` | 链路试算员 | 为一颗候选卫星查询正确方向的业务波束并计算链路质量 |
| `routing_access_capacity.py` | 接入能力评估 | 对已提交的接入星计算两端各方向的最大信息速率 |
| `scenario_helper.py` | 真实场景管家 | 持有真实节点、卫星和波束状态，负责最终写回及背景节点接入/切换 |

## 3. 程序入口

### 3.1 正确的命令行入口

```text
python Simulation_Analysis/algorithms/routing_v1/routing_main.py
```

`routing_main.py` 的顶层执行顺序是：

```text
build_ui_request_from_config()
    ↓
initialize_routing_context()
    ↓
run_routing_time_loop()
    ↓
write_routing_outputs()
```

### 3.2 当前 UI 入口的实际情况

当前 `Python_UI/views/main_window.py` 将 `routing_main.py` 传给分析线程。
`routing_runner.py` 是编排库，手工运行也应从 `routing_main.py` 开始。

## 4. 初始化阶段做了什么

`routing_main.py` 先调用 `build_ui_request_from_config()`，把配置常量整理成一个
`ui_request` 字典。这一步不加载节点，也不选路。

随后调用 `initialize_routing_context()`：

1. `_load_nodes_via_scenario_helper()` 创建一个 `ScenarioHelper`。
2. 初始化 LEO、GEO、飞行终端、固定终端、TTC、地面站真实对象。
3. `_detect_position_common_max_time_index()` 找所有 Position 文件共同覆盖的时间上限。
4. 根据 `time_range`、`time_index` 和 `step_interval` 生成真实时间步列表。
5. `find_node_by_id()` 找到本次 UI 指定的源节点和目标节点对象。
6. 按 ID 前缀校正节点类型，避免配置类型与真实节点不一致。
7. 按原有 UI/函数参数/默认配置优先级构造不可变 `RoutingOptions`。
8. 创建 `RoutingSnrLinkQualityProvider`，并强制绑定这一个新版 `ScenarioHelper`。
9. 把对象和唯一一份 `routing_options` 装入 `RoutingContext`。

初始化会打印一次规范化后的三种仰角门限、C/N0 开关与门限、最大 ISL 跳数、
五项权重和双端链路方向。这个日志只是帮助核对实际生效配置，不写入 CSV。

初始化只准备共享材料，不执行任何时间步选路。

## 5. 一个时间步的完整调用顺序

`run_routing_time_loop()` 对每个 `time_index` 调用一次
`run_single_routing_step()`。单步顺序不能打乱：

```text
1. prepare_routing_step_state()
   更新所有节点位置 + 重置切换标志
                    ↓
2. search_route_candidates()
   保留背景已有资源占用，只读生成并评分候选，返回 RouteSearchResult
                    ↓
3. commit_best_route_candidate()
   按候选优先级和综合代价预检查并提交第一条仍可分配的路径
                    ↓
4. evaluate_selected_route_access_capacity()
   按已提交路径补齐两端的业务上行和下行能力
                    ↓
5. update_background_nodes_after_ui_route()
   跳过当前 UI 两端，维护已有背景连接的必要切换，再为未接入节点尝试接入
                    ↓
6. fill_route_display_fields()
   补充飞行终端当前 TTC 展示字段
```

### 第 1 步：只准备位置，不提前选星

`prepare_routing_step_state(helper, time_index)` 按固定顺序直接调用：

- 设置 `helper.current_time`，再依次更新 LEO、GEO、飞行终端、固定终端、TTC、地面站；
- `reset_handover_flags_for_flying_terminals()`：清除飞行终端的卫星切换标志；
- `reset_handover_flags_for_fixed_terminals()`：清除固定终端的卫星切换标志；
- `reset_handover_flags_for_ground_stations()`：清除地面站的卫星切换标志；
- `reset_handover_flags_for_ttc_stations()`：清除 TTC 测控站的卫星切换标志；
- `reset_fly_handover_flags_for_flying_terminals()`：清除飞行终端的 TTC 切换标志。

这里故意不再调用名字含糊的 `reset_handover_flags_for_all_terminals()`；该历史包装
函数实际只包含飞行终端和固定终端，并不包含 TTC 或地面站。

本阶段**不做**初始接入、卫星切换、资源释放或波束分配。位置更新后直接搜索
A、B 路径，背景已有资源占用保持不变。本步背景切换和接入在 UI 搜索提交后处理，
其资源变化会影响下一时间步的 A、B 搜索。

## 6. 核心算法怎样产生一条路径

核心入口是 `search_route_candidates()`。它返回 `RouteSearchResult`：成功时
`candidates` 是独立候选字典列表，失败时由 `failure_result` 保存失败字段。
候选内部不包含 `route_candidates`，因此不再存在列表包含自身的循环引用。

### 6.1 先识别端点类型

支持的源端：卫星、地面站、飞行终端、固定终端、TTC。

支持的目标端：地面站、飞行终端、固定终端、TTC。当前目标卫星会被判为不支持。

不同端点进入图的方式不同：

- 终端/TTC：必须先生成接入卫星候选；
- 卫星源端：自己就是搜索起点，不需要源接入段；
- 地面站：自己已在混合拓扑中，不需要另造接入候选；
- 终端/TTC 目标：目标接入卫星是搜索终点；
- 地面站目标：地面站本身是搜索终点。

### 6.2 TTC 与飞行终端有一个直连优先分支

只有端点刚好是 `TTC_Station ↔ Flying_Terminal` 时，才调用
`_try_direct_ttc_flying_route()`：

1. 调用 `ScenarioHelper.evaluate_ttc_access_for_flying_terminal()`；
2. 参数 `ttc_station_list=[用户指定的 TTC]` 只有一个元素，所以只判断这一座 TTC；
3. ScenarioHelper 再调用底层 `select_serving_ttc_station_for_flying_terminal()`，
   统一复用 TTC 列表和几何规则，但整个查询不写回状态；
4. 达到 TTC-飞行终端仰角门限时，立即返回两节点直连路径；
5. 不达标时返回 `None`，TTC 会像固定终端一样继续尝试经卫星通信。

`ScenarioHelper` 是 `routing_runner` 显式传给核心入口、再显式传给本函数的；
它不再伪装成 `business_info` 中的回调。这里实行的是**直连硬优先**，因此只要
直连达标，就不会再与卫星路径比较综合 cost。

当前直连只检查几何可见性，不检查直连链路质量、带宽或天线资源。

### 6.3 普通接入候选如何生成

`build_access_candidates()` 对源端和目标端分别执行。默认最多各保留 5 个候选。

一颗卫星成为候选，需要依次通过：

1. 卫星处于启用状态；
2. 满足 GEO 排除规则（若调用方要求排除）；
3. 终端看卫星的仰角不低于门限；
4. 能计算距离和传播时延；
5. 发送端上行必须有卫星 **Rx service beam**；
6. 接收端下行必须有卫星 **Tx service beam**；
7. 启用链路质量时，值必须存在、有限且不低于 `snr_threshold_db`；
8. 通过硬过滤后，对单段传播时延、对应方向的 C/N0 和接入仰角评分，取代价最小的前 5 个。同分时优先仰角较高的候选。

接入候选评分复用界面的时延、C/N0 和仰角权重。每一端独立以通过准入的候选为参考，
用最大时延和最大仰角归一化对应指标，并将相对最大 C/N0 的差值转为线性奖励。接入段代价
等于加权时延减去加权 C/N0 奖励和仰角奖励。关闭 C/N0 计算时该奖励为零。

TTC 经卫星时，会先调用 `ScenarioHelper.get_ttc_satellite_access_candidates()`，
复用主仿真的 TTC 可见卫星规则；普通飞行/固定终端仍由本函数直接遍历全部卫星。
这个 helper 同样通过函数参数显式传递，不再藏在业务参数字典中。

若 A 或 B 尚未接入，扫描所有卫星；若没有触发切换且当前星仍通过硬过滤，只保留
当前星以避免抖动；若已触发切换或当前星失效，则重新扫描全部卫星。触发切换只
代表“允许换星”，当前星通过硬过滤后仍可参与接入候选排序；最终仍选当前星时，提交
接口走 `keep_current`，保留原方向性业务束而不重复释放、分配。

### 6.4 候选链路质量为何不会污染真实状态

`RoutingSnrLinkQualityProvider.get_terminal_satellite_quality()` 根据链路方向调用：

- `calculate_candidate_uplink_snr_detail()`：终端 → 卫星，查询卫星 Rx 业务波束；
- `calculate_candidate_downlink_snr_detail()`：卫星 → 终端，查询卫星 Tx 业务波束。

试算过程会：

1. 直接使用当前 `ScenarioHelper` 初始化的真实终端和卫星对象；
2. 保存终端当前服务星、波束、EIRP、G/T 等状态；
3. 通过同一个 helper 查询候选方向的可用业务波束；
4. 临时把终端服务系统参数切到候选卫星所属系统；
5. 通过同一个 helper 调整候选波束指向；
6. 调用 `channel.py` 的共享链路预算公式；
7. 在 `finally` 中恢复波束指向和终端原状态。

因此“候选试算”只读资源并临时改状态，不永久占用波束。

当前版本不再支持轻量旧节点、不再自动创建第二个 helper，也不会在 helper 波束
指向失败时改用另一套“直接指向终端位置”算法。新版接口缺失会明确报错。

> 命名提醒：代码和 CSV 沿用 `snr_db`，但当前底层公式实际返回 C/N0，单位
> dB-Hz，没有扣除 `10log10(带宽)`。门限和权重应按 C/N0 理解。

关闭 `enable_snr` 时，不计算/过滤 C/N0，但仍查询正确方向的业务波束；关闭链路
质量评分不等于关闭资源约束。

## 7. 中间网络怎样建图

`build_mixed_topology()` 返回无向邻接表：

```text
graph[A][B] = {
    distance_m,
    delay_ms,
    link_type,
    elevation_deg,
}
```

当前有四类边：

1. `LEO_LEO`：同一 LEO 星座的固定邻接星间链路，并受最大距离限制；
2. `SAT_GROUND`：同系统卫星与地面站之间、且仰角达标的链路；
3. `GROUND_GROUND`：任意活动地面站之间的地面骨干链路。
4. `GEO_GEO`：仅System1或System2各自内部，通过WGS84地球遮挡检查及独立GEO距离门限。

不会建立：

- Tilted LEO 与 Polar LEO 的直接星间边；
- 不同系统卫星的直接边；
- System3内部的GEO星间边、跨系统GEO边或GEO-LEO直接星间边；
- 卫星与不同系统地面站的边；
- 普通业务路径中的自动 TTC 中继边。

## 8. 严格受限 Dijkstra 与 K 条内部路径

每组接入组合调用 `build_internal_path_candidates()`：先生成K条最低时延路径，再按配置补入至多一条最少地面中转候选并去重。默认K=3，因此每组最多4条。

同一LEO星座默认只在同星座LEO_LEO子图搜索，地面捷径不会进入候选。`LEO_INTERNAL_GROUND_FALLBACK=True`可允许其地面回退；默认为False。星间不连通、距离超限或跳数超限时，该接入组合可能不可达。

Dijkstra 的边代价仍只有 `delay_ms`，K 条路径按内部传播时延从低到高生成。
`max_isl_hops` 对LEO_LEO与GEO_GEO累计计数，淘汰总星间跳数超限的路径。

综合权重不直接进入 Dijkstra。每条内部路径先独立变成端到端候选，所有接入星
组合及其 K 条路径收集完成后，再按现有动态 cost 统一比较。因此时延略高但系统
切换或地面中转更少的路径现在也有机会成为最终最优。

受限 Dijkstra 的状态现在是 `(node_id, used_isl_hops)`。同一节点的“低时延但
跳数多”状态不会覆盖“时延稍高但剩余跳数更多”的状态，因此在非负时延边权下，
每次 spur path 搜索都严格满足最大 ISL 跳数约束。K 条简单路径由 Yen 算法生成。

## 9. 一条候选包含哪些指标

`_make_result()` 把两端接入段和 Dijkstra 内部路径合并，主要得到：

- `total_path`：供 UI 展示的完整节点序列；
- 源/目标接入卫星、系统、距离、仰角、波束 ID；
- 源/目标链路质量和端到端瓶颈值；
- 内部传播时延、接入时延、处理时延、排队时延、总时延；
- 星间跳数、系统切换次数、地面中转次数；
- `_source_access_candidate` / `_target_access_candidate`：最终提交资源所需的原候选。

每条有效路径计入一次固定处理时延，默认值为 `E2E_FIXED_PROCESSING_DELAY_MS = 50.0`。
总时延为各链路传播时延、固定处理时延和排队时延之和。时延图读取结果中的处理时延字段。

## 10. 综合评分方案

所有可达候选生成完后，`_apply_dynamic_route_candidate_costs()` 在**当前时间步的
候选集合内**动态归一化：

```text
delay_cost      = 候选总时延 / 本时间步最大候选总时延
quality_reward  = 10 ^ ((候选有效 C/N0 - 本时间步最大 C/N0) / 10)
elev_reward     = 候选最小接入仰角 / 本时间步最大“最小接入仰角”

cost = w_delay * delay_cost
     - w_snr * quality_reward
     - w_elevation * elev_reward
     + w_system_switch * 系统切换次数
     + w_ground_relay * 地面中转次数
```

`cost` 越小越好。直观理解：

- 时延越小越好；
- 瓶颈链路质量越高越好；
- 两端较差一侧的接入仰角越高越好。

默认 `W_SYSTEM_SWITCH = 0.0`、`W_GROUND_RELAY = 0.0` 且 `PREFER_NO_GROUND_RELAY = False`。
所有候选的 `selection_priority` 都为 0，按综合代价排序，同分时保留枚举顺序。若显式
开启无地面中转优先，则先比较 `selection_priority`，同级按综合代价排序。地面站作为
源、目标时不计为中转。接入候选按单段接入综合代价排序。

## 11. 暂定最优为什么还要再次提交

`search_route_candidates()` 只返回候选容器，不修改真实场景，也不宣称某条候选
已经提交成功。

`commit_best_route_candidate()` 按selection_priority、cost升序尝试：

1. `_preflight_selected_satellite_access()` 无副作用复查候选中的具体波束 ID；
2. 源端需要上行 Rx 波束，目标端需要下行 Tx 波束；
3. 两侧都通过后，`apply_selected_route_to_scenario_helper()` 正式写回；
4. `ScenarioHelper.apply_routing_v1_directional_access_selection()` 同时维护：
   - 终端服务卫星 ID；
   - 终端方向性 beam ID；
   - 波束 `served_terminal_ids`；
   - 波束 `is_active`；
   - 终端所属系统的天线和运行参数；
5. 某候选无法提交时，继续尝试下一条；全部失败才返回选路失败。

UI 提交只分配当前通信方向需要的一束：A 使用卫星 Rx service beam，B 使用卫星
Tx service beam。它不会调用背景终端的默认四束分配函数。

两端预检查通过后，正式写回及链路预算刷新由状态快照保护。任一侧提交失败或
刷新异常时恢复快照，再尝试下一候选。搜索失败或全部候选提交失败时保留 A、B
已有连接状态，但本步仍记录 `is_success=False`；状态保留不代表旧链路仍满足
本时刻的物理通信条件。

这正是当前代码对“候选阶段看到资源”和“提交时真正占用资源”的二次保护。

UI 路径的资源可行性检查覆盖两端所需方向的业务束，背景 Flying/Fixed/TTC 的
接入另有完整四束准入；尚未检查带宽容量、业务速率或全路径并发容量。

## 12. 背景节点如何跨时间步保留资源

`update_background_nodes_after_ui_route()` 在 UI 搜索和提交完成后执行，即使 UI
选路失败也会执行。它按节点类别构造 UI 端点排除集合，整个维护过程都跳过 A、B。

### 12.1 先维护已有连接的必要切换

依次调用 Flying、Fixed、GroundStation、TTC 的卫星切换 `*_except` 包装器，
再调用 Flying-TTC 的切换包装器。已有连接按以下规则处理：

- 未触发切换：保留服务星和波束，不清理、不重复分配；
- 触发切换但未找到可接入新星，或候选仍为当前星：保留已有连接；
- 切换到新星：释放旧服务关系，写入新服务星，Flying/Fixed/TTC 立即分配默认四束；
- 停用节点不参与切换，在随后接入维护阶段清理其服务关系和资源。

“保留连接”指保留服务关系和资源状态，不额外承诺链路仍然物理有效。当前背景
切换失败采用保持已有连接的处理，并没有在这里另加失效链路强制断连策略。

### 12.2 再为未接入节点尝试接入

依次调用 Flying、Fixed、GroundStation、TTC 及 Flying-TTC 的初始接入包装器，
并显式传入 `preserve_existing_connections=True`：

- 已有服务星的活动节点直接跳过，保留其已有波束；Flying-TTC 独立检查已有服务 TTC；
- 尚未接入的节点尝试选星或选 TTC，接入失败则留待后续时间步重试；
- Flying/Fixed/TTC 接入时要求业务 Tx/Rx 和信令 Tx/Rx 四束可用，并在选星后立即分配；
- GroundStation 不执行默认四束分配，Flying-TTC 独立维护直连关系；
- 停用节点清理服务关系，即使已有连接也不保留。

`preserve_existing_connections` 默认值为 `False`，保留包装器全量初始接入的
调用方式；端到端主流程显式设为 `True`，只为未接入对象执行初始接入。
背景维护根据连接状态决定是否接入，不用 `step_idx` 区分首步和后续步。

某个背景终端完成接入或切换后立即占用波束，后续对象可看到该占用。业务束分配后
`is_active=False`，不能分给其他终端；信令束允许共享，按服务终端数选择负载较轻的束。
若准入后实际分配的四束仍不完整，`_assign_default_beam_bundle_or_raise()` 抛出异常，
该背景分配流程不提供回滚。

最后刷新已连接背景终端的天线和运行参数，不再次执行波束分配，避免重复占用。

### 12.3 背景数量何时影响端到端结果

首步若所有背景节点都未接入，A、B 先选路，随后背景节点接入。从后续时间步开始，
A、B 搜索看到背景此前保留的占用；本步 UI 之后的背景切换释放或新增的资源，要到
下一时间步才参与 A、B 搜索。

因此，增加飞行终端数量**可能**改变接入候选、最终路径或选路成败，但不保证结果
一定变化。新增终端必须实际竞争相同卫星的有限业务束，才会形成相应资源限制。
若资源充足、背景接入其他卫星，或 A、B 能继续复用自己的业务束，结果仍可能相同。

## 13. TTC 展示字段不是主路径的一部分

`fill_route_display_fields()` 会为飞行终端补充：

- `source_flying_terminal_ttc_station_id`；
- `target_flying_terminal_ttc_station_id`。

直连结果保留直连指定 TTC；成功路径读取提交阶段已经写回的 TTC 状态；失败路径
才执行只读 TTC 查询。它们用于前端展示“飞行终端当前连接哪个测控站”。除显式
`TTC ↔ Flying` 直连外，它们不会插入 `total_path`，也不参与 Dijkstra 或评分。

## 14. 输出文件

`write_routing_outputs()` 写出：

- `ui_route_result.csv`：每个时间步的路径总览、两端接入星、四个方向的最大信息速率及状态；
- `ui_route_detail.csv`：时延和路径明细；
- `ui_route_SNR.csv`：两端兼容命名的链路质量摘要；
- `ui_route_access_capacity.csv`：每个时间步四行，记录端点和方向、波束、C/N₀（dB-Hz）、最大信息速率（kbps）、占用带宽（kHz）及结果来源；
- `ui_route_full_candidates.csv`：全部候选及评分分项（配置开启时）；
- 可选端到端时延图；
- 自动生成接入最大速率图，目录为 `Output_Files/Performance_Result_Pictures/Route_Access_Rate_Pictures/`。
  文件名按端点分别以 `_source_access_rate.png` 和 `_target_access_rate.png` 结尾。

选路启用 C/N₀ 时，发送端上行和接收端下行采用正式提交值（`committed`）。
选路关闭 C/N₀ 时，这两个方向使用已经分配的具体波束补算（`committed_beam_readonly`）。
发送端下行与接收端上行在各自已选星上查询可用波束并用副本预算（`unreserved_beam_readonly`）。
这两个方向的评估反映提交完成、背景节点更新前的资源状态。

每个方向查实际接入星所属系统的业务上行或业务下行表。对符合调制与编码条件的行，
用该行信息速率（bps）计算 `Eb/N₀ = C/N₀ - 10 log10(Rb)`。从达到各自门限的行中取速率最高的一行，
再记录该速率是否满足节点的业务需求。零业务需求仍评估最大能力。
缺波束、预算失败或无可解调档位时，速率留空并写原因。
固定终端、飞行终端和使用卫星接入的 TTC 站适用。地面站端点及 TTC 与飞行终端直连标为不适用。

发送端和接收端各自生成速率图。一端的图只包含有成功速率记录的方向，两方向都没有成功记录时省略整张图。
成功记录之间的缺失采样用断线表示。图中标注的是该端接入星及观测到切换的采样时刻。
同一接入星下中间网络路径的变化不会触发切换标记。
如果已有 CSV，可单独执行 `python -m Result_Display.Performance_Results.route_access_rate_drawer` 重新绘图。

候选CSV新增selection_priority、selection_rank、same_leo_constellation及leo_internal_ground_fallback。cost_rank保留纯综合代价排名；selection_rank才是资源提交尝试顺序。存在资源拒绝时，最终所选不一定是selection_rank=1。

## 15. 推荐阅读顺序

推荐按以下顺序阅读代码：

1. `routing_config.py`：看本次输入和五类权重；
2. `routing_main.py`：看四个顶层阶段；
3. `routing_runner.py::run_single_routing_step()`：看一个时间步；
4. `inter_system_routing.py::search_route_candidates()`：看核心十个步骤；
5. `build_access_candidates()`：看候选如何被硬过滤；
6. `routing_snr_adapter.py::get_terminal_satellite_quality()`：看上下行方向；
7. `build_mixed_topology()`、`dijkstra()` 和 `k_shortest_paths()`：看图与搜索；
8. `_make_result()` 和 `_apply_dynamic_route_candidate_costs()`：看评分；
9. `commit_best_route_candidate()`：看真实资源提交；
10. `update_background_nodes_after_ui_route()`：看背景连接保持、必要切换和未接入重试；
11. `ScenarioHelper._routing_v1_run_initial_access_selection_except()`：看保持已有连接的开关；
12. `ScenarioHelper._routing_v1_run_satellite_handover_except()`：看切换触发、准入和资源更新。

## 16. 当前实现的约束与边界

当前代码已经实现：

- `snr_threshold_db` 进入源/目标接入候选硬过滤；
- 方向性业务波束进入候选硬过滤；
- 最终路径提交前重新预检查波束；
- 提交失败后按selection_priority、cost顺序尝试下一条候选；
- ScenarioHelper 同步维护 beam ID、`served_terminal_ids` 和 `is_active`；
- 接入系统类型从卫星 ID 推断；
- routing_v1 调用共享 ScenarioHelper 查询 TTC、波束、系统参数并调整指向；
- 背景 Flying/Fixed/TTC 的接入/切换与默认四束分配合并在一次包装调用中；
- A/B 只提交各自通信方向所需的 Rx/Tx 业务束，当前星保留时走 `keep_current`；
- 背景资源跨时间步保留，未接入节点重试，停用节点清理资源。

当前仍需注意：

- UI 从 `routing_main.py` 启动选路；
- 每组接入星保留前 K 条最低时延简单路径，并可补充至多一条最少地面中转路径；
  这是有限候选搜索，不代表枚举图中的全部简单路径；
- 源/目标候选各按单段接入综合代价截断为前 5 个；
- TTC-Flying 直连只做几何判定；
- `snr` 命名与实际 C/N0 物理含义仍未统一；
- 带宽、业务速率、共享信令容量上限和全路径容量尚未完整参与可行性判断；
- 背景切换发生在本步 UI 搜索之后；背景竞争采用顺序处理，没有公平调度保证；
- A、B 全部候选失败及背景切换失败时，保留的旧状态不等于本步通信成功。
