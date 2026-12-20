# -*- coding: utf-8 -*-
"""
选路统一配置模块。

集中配置端到端选路。默认按时延、链路质量和接入仰角评分，
系统切换和地面中转可通过独立权重计入代价。

兼容命名说明：当前 ``snr_db``/``SNR_*`` 字段沿用历史名称，但底层 channel.py
公式实际返回 C/N0，单位 dB-Hz。修改阈值或参考值时应按 C/N0 理解，不能把它
当作已经扣除接收带宽后的普通 SNR。
"""

import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from Config import analysis_config


@dataclass(frozen=True)
class RoutingOptions:
    """一次 routing_v1 运行实际使用的不可变选路参数。

    调用位置：
        initialize_routing_context() 按原有配置优先级构造本对象；随后
        run_single_routing_step() 只把这一份参数传给搜索、提交和背景处理阶段。

    单位与方向：
        三个 elevation 字段单位均为度；距离单位为米；时延字段单位为毫秒；
        ``snr_*`` 沿用历史命名，实际表示 C/N0（dB-Hz）。源端默认采用
        ``service_uplink``，即终端发送、卫星使用 Rx service beam；目标端默认
        采用 ``service_downlink``，即卫星发送、终端使用 Tx service beam。

    状态影响：
        本对象只保存规范化配置，``frozen=True`` 保证运行中不能被意外改写。
        它不读取节点、不执行搜索，也不修改任何终端、卫星、波束或 TTC 状态。

    兼容规则：
        ``max_isl_hops=None`` 或负数表示关闭跳数约束；``snr_threshold_db=None``
        表示不执行 C/N0 门限比较；``internal_path_candidate_count`` 表示每组
        接入星保留的最低时延路径数；可额外补入一条最少地面中转候选。
        动态评分仍使用本项目现有公式。
    """

    min_elevation_deg: float
    ttc_flying_min_elevation_deg: float
    ttc_satellite_min_elevation_deg: float
    max_leo_isl_distance_m: float
    max_isl_hops: Optional[int]
    access_candidate_count: int
    internal_path_candidate_count: int

    enable_snr: bool
    snr_threshold_db: Optional[float]

    delay_weight: float
    snr_weight: float
    elevation_weight: float
    system_switch_weight: float
    ground_relay_weight: float
    missing_snr_score: float

    fixed_processing_delay_ms: float
    queue_delay_ms: float

    source_access_link_type: str
    target_access_link_type: str

    delay_reference_ms: float
    snr_reference_db: float
    elevation_reference_deg: float
    # GEO独立距离门限；None表示仅按地球遮挡判定，不代表实际射频预算已验证。
    max_geo_isl_distance_m: Optional[float] = None
    include_min_ground_path: bool = True
    leo_internal_ground_fallback: bool = False
    prefer_no_ground_relay: bool = False

    def to_business_info(self) -> Dict[str, Any]:
        """按核心评分函数沿用的字段名返回一份独立参数字典。

        这是 dataclass 与历史内部字段名之间的结构转换，不重新读取默认值，也不
        改变优先级。调用者可以在副本中加入当前端点门限等时间步字段，而不会
        修改不可变 RoutingOptions。
        """
        return {
            "enable_snr": self.enable_snr,
            "snr_threshold_db": self.snr_threshold_db,
            "delay_weight": self.delay_weight,
            "snr_weight": self.snr_weight,
            "elevation_weight": self.elevation_weight,
            "system_switch_weight": self.system_switch_weight,
            "ground_relay_weight": self.ground_relay_weight,
            "missing_snr_score": self.missing_snr_score,
            "fixed_processing_delay_ms": self.fixed_processing_delay_ms,
            "queue_delay_ms": self.queue_delay_ms,
            "source_access_link_type": self.source_access_link_type,
            "target_access_link_type": self.target_access_link_type,
            "delay_reference_ms": self.delay_reference_ms,
            "snr_ref_db": self.snr_reference_db,
            "elevation_ref_deg": self.elevation_reference_deg,
        }


# ---------------------------------------------------------------------------
# 节点选择：指定本次选路的源节点与目标节点
# ---------------------------------------------------------------------------

# 发送端 ID 须与场景中的节点一致，例如 LEO_Tilted_0_4、GEO_1_0、
# Flying_Terminal_0、Fixed_Terminal_0、GroundStation_1_0、TTC_Station_0。
SOURCE_NODE_ID = 'Flying_Terminal_0'
# 发送端类型可选 satellite、flying_terminal、fixed_terminal、ground_station、ttc_station。
SOURCE_NODE_TYPE = 'flying_terminal'


# 接收端 ID 须与场景中的飞行终端、固定终端、地面站或测控站一致。
TARGET_NODE_ID = 'Flying_Terminal_0'

# 接收端类型可选 flying_terminal、fixed_terminal、ground_station、ttc_station。
TARGET_NODE_TYPE = 'flying_terminal'


# ---------------------------------------------------------------------------
# 时间选择：控制选路仿真的时间范围与采样步长
# ---------------------------------------------------------------------------

# 选路时间范围 [起始秒, 结束秒]；为 None 时使用 Position 文件共同覆盖的范围。
TIME_RANGE: Optional[List[int]] = None
# 时间步长（秒），每隔该步长执行一次选路
STEP_INTERVAL: int = 1


# ---------------------------------------------------------------------------
# 链路与拓扑约束：限定可视接入与星间转发的物理边界
# ---------------------------------------------------------------------------

# 剩余服务时长策略下，端到端使用的普通卫星接入仰角（度）。
# 仰角策略使用系统通用配置的 analysis_config.min_elevation_deg。
MIN_ELEVATION_DEG: float = 10
# 飞行终端与 TTC 测控站直连的仰角门限（度），也用于结果表中的测控站展示列。
TTC_FLYING_MIN_ELEVATION_DEG: float = 5.0
# 剩余服务时长策略下，TTC 测控站经卫星接入使用的仰角门限。
TTC_SATELLITE_MIN_ELEVATION_DEG: float = MIN_ELEVATION_DEG
# LEO 星间链路（ISL）最大物理距离（米），超过则两星不可建链
MAX_LEO_ISL_DISTANCE_M: float = 6_000_000.0

# 只开放System1、System2各自内部的GEO星间链，跨系统仍禁止。
# None不施加额外距离上限；可按星间终端能力改为正数（米）。
MAX_GEO_ISL_DISTANCE_M: Optional[float] = None
# 每组接入星在原K条时延路径外，补充一条地面中转最少、同数量中时延最小的路径。
INCLUDE_MIN_GROUND_PATH: bool = True

# 同一LEO星座内部仅走星间链；False时星间不可达直接淘汰该接入组合。
# 改为True可恢复同星座地面回退；倾斜轨与极轨之间仍允许地面转发。
LEO_INTERNAL_GROUND_FALLBACK: bool = False
# 启用时先尝试无中间地面站的路径；默认关闭，所有候选按综合代价排序。
PREFER_NO_GROUND_RELAY: bool = False

# 星间转发最大跳数约束：LEO_LEO与GEO_GEO均计入，超过该值则剪枝。
# 设为 None 或负数可关闭该约束。
MAX_ISL_HOPS = 1

# 每一侧通过活动状态、最低仰角、方向波束和 C/N0 硬过滤后最多保留的接入星数。
# 保持当前星时不受其它卫星排名影响；开放重选时按单段时延、C/N0 和仰角取前 N 颗。
ACCESS_CANDIDATE_COUNT: int = 5

# 每组接入星组合用 Yen 算法保留的最低传播时延路径数；另可补入一条最少中转路径。
INTERNAL_PATH_CANDIDATE_COUNT: int = 3


# ---------------------------------------------------------------------------
# 选路代价权重：综合代价 = 时延项 - 链路质量奖励 - 仰角奖励 + 系统切换项 + 地面中转项
# ---------------------------------------------------------------------------
# 接入候选排序复用时延、C/N0 和仰角三个权重，分别以各端通过准入的候选集归一化。
# 最终评分会在“当前时间步的全部可达候选”中动态归一化：
# cost =
#     w_delay * (候选时延 / 本时间步最大候选时延)
#   - w_snr * 10 ** ((候选有效链路质量 - 本时间步最大链路质量) / 10)
#   - w_elevation * (候选最小接入仰角 / 本时间步最大最小接入仰角)
#   + w_system_switch * 系统切换次数
#   + w_ground_relay * 地面中转次数
# DELAY_REF_MS/SNR_REF_DB/ELEVATION_REF_DEG 仍用于构造候选的初始评分字段和兼容
# 调用；最终 search_route_candidates() 会用动态参考值覆盖相关归一化分项。

# 时延权重（越大越偏好低时延路径）
W_DELAY = 0.5
# 链路质量权重（历史名 W_SNR；越大越偏好高 C/N0 路径）
W_SNR = 0.2
# 仰角权重（越大越偏好高仰角接入，提升链路稳定性）
W_ELEVATION = 0.3
# 系统切换和地面中转惩罚默认关闭，权重为零。
W_SYSTEM_SWITCH = 0.0
W_GROUND_RELAY: float = 0.0

# 时延归一化参考值（毫秒）
DELAY_REF_MS: float = 50.0
# 链路质量兼容参考值（历史名 SNR_REF_DB；当前底层数值为 C/N0，单位 dB-Hz）
SNR_REF_DB: float = 100.0
# 仰角归一化参考值（度）
ELEVATION_REF_DEG: float = 90.0
# 链路质量缺失惩罚倍数（历史名 MISSING_SNR_SCORE；无量纲策略参数，非权重）。
# 复用 W_SNR 作为基底：缺失时惩罚 = W_SNR * MISSING_SNR_SCORE，越大越排斥无 SNR 路径。
# 取 1.0 表示缺失时增加一个 W_SNR 权重单位的代价。
MISSING_SNR_SCORE: float = 1.0


# ---------------------------------------------------------------------------
# 链路质量集成：控制是否启用候选 C/N0 评估及额外损耗（字段名保留 SNR 兼容名称）
# ---------------------------------------------------------------------------

# 是否启用候选链路质量计算（False 时跳过 C/N0 硬门限和评分项，但仍检查波束）
ENABLE_SNR: bool = True
# 额外链路损耗（dB），叠加到 C/N0 链路预算中
ADDITIONAL_LOSS_DB: float = float(
    analysis_config.default_additional_loss_db
)
# 候选链路质量门限（历史名 SNR_THRESHOLD_DB；实际比较 C/N0，单位 dB-Hz）
SNR_THRESHOLD_DB: float = 10.0


# ---------------------------------------------------------------------------
# 输入输出路径：位置数据与选路结果存放目录
# ---------------------------------------------------------------------------

# 节点位置数据根目录（相对项目根）
DEFAULT_POSITION_DIR: str = os.path.join("Output_Files", "Position")
# 选路结果输出目录（相对项目根）
DEFAULT_OUTPUT_DIR: str = os.path.join("Output_Files", "Route_Results")


# ---------------------------------------------------------------------------
# 端到端时延与结果输出
# ---------------------------------------------------------------------------

# 每条有效路径计入一次的固定处理时延（毫秒），用于总时延和时延图。
E2E_FIXED_PROCESSING_DELAY_MS: float = 50.0
# 每条有效路径计入的排队时延（毫秒）。
E2E_QUEUE_DELAY_MS: float = 0.0
# 调试输出开关，控制是否写出全候选路径 CSV。
WRITE_FULL_CANDIDATES_CSV: bool = True

# 旧接口的结果路径和评估参数，保留这些字段供兼容调用。
E2E_ROUTE_RESULT_CSV = "Output_Files/Route_Results/ui_route_result.csv"
E2E_PERFORMANCE_OUTPUT_CSV = "Output_Files/Route_Results/e2e_performance_summary.csv"
E2E_UPLINK_SNR_THRESHOLD_DB = 10.0
E2E_DOWNLINK_SNR_THRESHOLD_DB = 10.0
E2E_DELAY_THRESHOLD_MS = 100.0
E2E_BER_THRESHOLD = 1e-6
E2E_RESULT_METRIC_SELECTION = "all"
E2E_RESULT_ONLY_SUCCESS = False


ROUTING_CONFIG: Dict[str, Any] = {
    "source_node_id": SOURCE_NODE_ID,
    "source_node_type": SOURCE_NODE_TYPE,
    "target_node_id": TARGET_NODE_ID,
    "target_node_type": TARGET_NODE_TYPE,
    "time_range": TIME_RANGE,
    "step_interval": STEP_INTERVAL,
    "min_elevation_deg": MIN_ELEVATION_DEG,
    "ttc_flying_min_elevation_deg": TTC_FLYING_MIN_ELEVATION_DEG,
    "ttc_satellite_min_elevation_deg": TTC_SATELLITE_MIN_ELEVATION_DEG,
    "max_leo_isl_distance_m": MAX_LEO_ISL_DISTANCE_M,
    "max_geo_isl_distance_m": MAX_GEO_ISL_DISTANCE_M,
    "include_min_ground_path": INCLUDE_MIN_GROUND_PATH,
    "leo_internal_ground_fallback": LEO_INTERNAL_GROUND_FALLBACK,
    "prefer_no_ground_relay": PREFER_NO_GROUND_RELAY,
    "max_isl_hops": MAX_ISL_HOPS,
    "access_candidate_count": ACCESS_CANDIDATE_COUNT,
    "internal_path_candidate_count": INTERNAL_PATH_CANDIDATE_COUNT,
    "w_delay": W_DELAY,
    "w_snr": W_SNR,
    "w_elevation": W_ELEVATION,
    "w_system_switch": W_SYSTEM_SWITCH,
    "w_ground_relay": W_GROUND_RELAY,
    "delay_ref_ms": DELAY_REF_MS,
    "snr_ref_db": SNR_REF_DB,
    "elevation_ref_deg": ELEVATION_REF_DEG,
    "missing_snr_score": MISSING_SNR_SCORE,
    "enable_snr": ENABLE_SNR,
    "additional_loss_db": ADDITIONAL_LOSS_DB,
    "snr_threshold_db": SNR_THRESHOLD_DB,
    "position_dir": DEFAULT_POSITION_DIR,
    "output_dir": DEFAULT_OUTPUT_DIR,
    "e2e_fixed_processing_delay_ms": E2E_FIXED_PROCESSING_DELAY_MS,
    "e2e_queue_delay_ms": E2E_QUEUE_DELAY_MS,
    "e2e_route_result_csv": E2E_ROUTE_RESULT_CSV,
    "e2e_performance_output_csv": E2E_PERFORMANCE_OUTPUT_CSV,
    "e2e_uplink_snr_threshold_db": E2E_UPLINK_SNR_THRESHOLD_DB,
    "e2e_downlink_snr_threshold_db": E2E_DOWNLINK_SNR_THRESHOLD_DB,
    "e2e_delay_threshold_ms": E2E_DELAY_THRESHOLD_MS,
    "e2e_ber_threshold": E2E_BER_THRESHOLD,
    "e2e_result_metric_selection": E2E_RESULT_METRIC_SELECTION,
    "e2e_result_only_success": E2E_RESULT_ONLY_SUCCESS,
    "write_full_candidates_csv": WRITE_FULL_CANDIDATES_CSV,
}


def build_ui_request_from_config(cfg: Dict[str, Any] = ROUTING_CONFIG) -> Dict[str, Any]:
    """
    将 routing_config.py 中的静态配置整理成 UI 请求字典。

    routing_main.py 首先调用本函数。它不初始化节点、不读取 Position 文件、
    不执行选路，只负责把配置项转换成后续 initialize_routing_context()
    能统一消费的字段。

    主要输出字段：
        source_node_id/source_node_type:
            发送端节点 ID 和类型。
        target_node_id/target_node_type:
            接收端节点 ID 和类型，可以表示飞行终端、固定终端、TTC 或地面站。
            同时输出的 target_terminal_id/type 仅为旧 UI/API 兼容别名，不代表
            目标端必须属于普通终端类型。
        time_range/step_interval:
            选路时间范围和采样步长。
        ttc_flying_min_elevation_deg:
            TTC 与飞行终端直连、以及飞行终端 TTC 展示列使用的仰角门限。
        ttc_satellite_min_elevation_deg:
            TTC 经卫星接入时使用的仰角门限。
        source_access_link_type/target_access_link_type:
            源端/目标端接入卫星时采用上行还是下行链路预算。
        internal_path_candidate_count:
            每组源/目标接入星最多生成的内部简单路径数量。

    返回值：
        dict
            供 routing_runner.initialize_routing_context() 使用的 ui_request。
    """
    target_node_id = cfg["target_node_id"]
    target_node_type = cfg["target_node_type"]
    return {
        "source_node_id": cfg["source_node_id"],
        "source_node_type": cfg["source_node_type"],
        "target_node_id": target_node_id,
        "target_node_type": target_node_type,
        "target_terminal_id": target_node_id,  # 旧 UI/API 兼容别名
        "target_terminal_type": target_node_type,  # 旧 UI/API 兼容别名
        "time_range": list(cfg["time_range"]) if cfg.get("time_range") is not None else None,
        "step_interval": cfg["step_interval"],
        "max_isl_hops": cfg.get("max_isl_hops"),
        "access_candidate_count": cfg.get("access_candidate_count", 5),
        "internal_path_candidate_count": cfg.get("internal_path_candidate_count", 1),
        "max_geo_isl_distance_m": cfg.get("max_geo_isl_distance_m"),
        "include_min_ground_path": cfg.get("include_min_ground_path", True),
        "leo_internal_ground_fallback": cfg.get("leo_internal_ground_fallback", False),
        "prefer_no_ground_relay": cfg.get("prefer_no_ground_relay", PREFER_NO_GROUND_RELAY),
        "ttc_flying_min_elevation_deg": cfg.get(
            "ttc_flying_min_elevation_deg",
            cfg["min_elevation_deg"],
        ),
        "ttc_satellite_min_elevation_deg": cfg.get(
            "ttc_satellite_min_elevation_deg",
            cfg["min_elevation_deg"],
        ),
        "source_access_link_type": cfg.get("source_access_link_type", "service_uplink"),
        "target_access_link_type": cfg.get("target_access_link_type", "service_downlink"),
        "snr_threshold_db": cfg["snr_threshold_db"],
        "w_elevation": cfg["w_elevation"],
        "w_system_switch": cfg["w_system_switch"],
        "w_ground_relay": cfg["w_ground_relay"],
    }
