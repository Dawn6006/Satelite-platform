# -*- coding: utf-8 -*-
"""
FixedTerminal 类

根据《系统级卫星通信仿真项目：类设计草案（第一版）》实现的第一版地面固定终端类。
当前版本仅实现“当前简单框架下必须实现的属性和方法”，并结合当前项目已经确认的约定：
1. 当前终端位置使用经度、纬度、高度（LLH）结构化字典表示；
2. FixedTerminal 与 FlyingTerminal 尽量保持接口风格一致，固定终端速度为 ECEF 零向量；
3. update_position 方法保留统一接口，当前实现为空操作；
4. Python 版本兼容 3.8。
"""
import sys
from pathlib import Path
import copy
import math
import csv

# 自动获取项目根目录（无需手动修改）
PROJECT_ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

import Config.analysis_config as analysis_config
from Simulation_Analysis.models.antenna_model import AntennaModel
from Simulation_Analysis.utils import tool
class FixedTerminal(object):
    """
    地面固定终端类。

    该类表示地面固定终端对象，用于维护终端当前状态以及其与服务卫星、
    下行发射波束、上行接收波束之间的关联关系。当前第一版主要承担以下职责：
    1. 保存终端基础状态，例如位置、姿态、当前时刻、启用状态；
    2. 保存当前服务卫星 ID、服务下行发射波束 ID 与服务上行接收波束 ID；
    3. 保存候选卫星集合以及链路评估结果，例如仰角、距离、下行 SNR；
    4. 持有并返回终端关联的多套天线对象；
    5. 为后续接入、切换和链路计算模块提供统一接口。

    说明：
    - 当前版本不拥有 Beam 子对象；
    - 当前版本的位置通常不变化，但仍保留 update_position 接口以保持调度统一；
    - 为与当前项目其他类保持一致，位置字段统一使用 LLH 结构化字典。
    """

    def __init__(
        self,
        terminal_id,
        position,

        antenna_set_list,

        attitude=None,

        launch_azimuth_deg=0.0,

        current_time=None,
        serving_satellite_id=None,
        serving_downlink_tx_beam_id=None,
        serving_uplink_rx_beam_id=None,
        serving_downlink_signaling_tx_beam_id=None,
        serving_uplink_signaling_rx_beam_id=None,
        candidate_satellite_ids=None,
        current_elevation_deg=None,
        current_distance_m=None,

        current_downlink_snr_db=None,
        current_downlink_eirp_dbw=None,
        current_downlink_g_over_t_db_per_k=None,
        current_downlink_tx_gain_db=None,
        current_downlink_rx_gain_db=None,
        current_downlink_path_loss_db=None,

        current_downlink_signaling_snr_db=None,
        current_downlink_signaling_eirp_dbw=None,
        current_downlink_signaling_g_over_t_db_per_k=None,
        current_downlink_signaling_tx_gain_db=None,
        current_downlink_signaling_rx_gain_db=None,
        current_downlink_signaling_path_loss_db=None,

        current_uplink_snr_db=None,
        current_uplink_eirp_dbw=None,
        current_uplink_g_over_t_db_per_k=None,
        current_uplink_tx_gain_db=None,
        current_uplink_rx_gain_db=None,
        current_uplink_path_loss_db=None,

        current_uplink_signaling_snr_db=None,
        current_uplink_signaling_eirp_dbw=None,
        current_uplink_signaling_g_over_t_db_per_k=None,
        current_uplink_signaling_tx_gain_db=None,
        current_uplink_signaling_rx_gain_db=None,
        current_uplink_signaling_path_loss_db=None,

        bandwidth_demand_map=None,
        bandwidth_allocation_map=None,

        tx_power_dbw=0.0,
        max_eirp_dbw=None,

        noise_temperature_k=290.0,
        is_active=True,
        max_g_over_t_db_per_k=None,

        # todo start: 多普勒频移计算 - 阶段2新增四类链路结果初始化参数
        current_downlink_doppler_shift_hz=None,
        current_downlink_signaling_doppler_shift_hz=None,
        current_uplink_doppler_shift_hz=None,
        current_uplink_signaling_doppler_shift_hz=None,
        # todo end: 多普勒频移计算 - 阶段2新增四类链路结果初始化参数
    ):
        """
        初始化地面固定终端对象。

        输入参数：
        - terminal_id: str
            终端唯一标识。
        - position: dict
            当前终端位置，采用 LLH 结构化字典：
            {
                "coordinate_type": "llh",
                "longitude_deg": float,
                "latitude_deg": float,
                "altitude_m": float,
            }
        - attitude: dict 或 None
            当前终端姿态信息。
            当前简单版本中可仅保存基础姿态字段。
            若为 None，则默认初始化为空字典。
        - launch_azimuth_deg: float
            固定终端发射方位角，单位为度，当前必须为 0.0。
            格式示例：0.0。
        - current_time: 任意对象
            当前终端状态对应的仿真时刻。
            当前版本不限制其具体类型，可由调度层自行统一。
        - serving_satellite_id: str 或 None
            当前服务卫星 ID。
            若为 None，则表示当前尚未接入服务卫星。
        - serving_downlink_tx_beam_id: str 或 None
            当前服务下行发射波束 ID。
            格式示例："GEO_0_TxBeam_0"。
            若为 None，则表示当前尚未分配下行发射波束。
        - serving_uplink_rx_beam_id: str 或 None
            当前服务上行接收波束 ID。
            格式示例："GEO_0_RxBeam_0"。
            若为 None，则表示当前尚未分配上行接收波束。
        - serving_downlink_signaling_tx_beam_id: str 或 None
            当前服务下行信令发射波束 ID。
            格式示例："GEO_0_TxBeam_1"。
            若为 None，则表示当前尚未分配下行信令发射波束。
        - serving_uplink_signaling_rx_beam_id: str 或 None
            当前服务上行信令接收波束 ID。
            格式示例："GEO_0_RxBeam_1"。
            若为 None，则表示当前尚未分配上行信令接收波束。
        - candidate_satellite_ids: list 或 None
            当前候选卫星 ID 列表。
            若为 None，则初始化为空列表。
        - current_elevation_deg: float 或 None
            当前服务卫星仰角，单位为度。
        - current_distance_m: float 或 None
            当前服务距离，单位为米。
        - current_downlink_snr_db: float 或 None
            当前下行信噪比，单位为 dB。
        - current_downlink_eirp_dbw: float 或 None
            当前下行链路 EIRP，单位为 dBW。
            格式示例：40.0
        - current_downlink_g_over_t_db_per_k: float 或 None
            当前下行链路 G/T，单位为 dB/K。
            格式示例：5.38
        - current_downlink_tx_gain_db: float 或 None
            当前下行链路发射天线增益，单位为 dB。
            格式示例：20.0
        - current_downlink_rx_gain_db: float 或 None
            当前下行链路接收天线增益，单位为 dB。
            格式示例：30.0
        - current_downlink_path_loss_db: float 或 None
            当前下行链路路径损耗，单位为 dB。
            格式示例：180.5
        - current_downlink_signaling_snr_db: float 或 None
            当前下行信令链路信噪比，单位为 dB。格式示例：6.72
        - current_downlink_signaling_eirp_dbw: float 或 None
            当前下行信令链路 EIRP，单位为 dBW。格式示例：40.0
        - current_downlink_signaling_g_over_t_db_per_k: float 或 None
            当前下行信令链路 G/T，单位为 dB/K。格式示例：5.38
        - current_downlink_signaling_tx_gain_db: float 或 None
            当前下行信令链路发射天线增益，单位为 dB。格式示例：20.0
        - current_downlink_signaling_rx_gain_db: float 或 None
            当前下行信令链路接收天线增益，单位为 dB。格式示例：30.0
        - current_downlink_signaling_path_loss_db: float 或 None
            当前下行信令链路路径损耗，单位为 dB。格式示例：180.5
        - current_uplink_snr_db: float 或 None
            当前上行信噪比，单位为 dB。格式示例：6.72
        - current_uplink_eirp_dbw: float 或 None
            当前上行链路 EIRP，单位为 dBW。格式示例：34.54
        - current_uplink_g_over_t_db_per_k: float 或 None
            当前上行链路 G/T，单位为 dB/K。格式示例：1.40
        - current_uplink_tx_gain_db: float 或 None
            当前上行链路发射天线增益，单位为 dB。格式示例：30.0
        - current_uplink_rx_gain_db: float 或 None
            当前上行链路接收天线增益，单位为 dB。格式示例：20.0
        - current_uplink_path_loss_db: float 或 None
            当前上行链路路径损耗，单位为 dB。格式示例：185.0
        - current_uplink_signaling_snr_db: float 或 None
            当前上行信令链路信噪比，单位为 dB。格式示例：6.72
        - current_uplink_signaling_eirp_dbw: float 或 None
            当前上行信令链路 EIRP，单位为 dBW。格式示例：34.54
        - current_uplink_signaling_g_over_t_db_per_k: float 或 None
            当前上行信令链路 G/T，单位为 dB/K。格式示例：1.40
        - current_uplink_signaling_tx_gain_db: float 或 None
            当前上行信令链路发射天线增益，单位为 dB。格式示例：30.0
        - current_uplink_signaling_rx_gain_db: float 或 None
            当前上行信令链路接收天线增益，单位为 dB。格式示例：20.0
        - current_uplink_signaling_path_loss_db: float 或 None
            当前上行信令链路路径损耗，单位为 dB。格式示例：185.0
        - bandwidth_demand_map: dict 或 None
            各链路带宽需求配置，记录所需信息速率、指定调制方式和指定编码方式。
            格式示例：
            {
                "service_uplink": {"required_rate_bps": 64000.0, "modulation": "QPSK", "coding": "1/2"},
                "service_downlink": {"required_rate_bps": 128000.0, "modulation": None, "coding": None},
            }
        - bandwidth_allocation_map: dict 或 None
            当前步带宽分配结果，记录已分配带宽、失败原因、选中的调制方式和编码方式。
            格式示例：
            {
                "service_uplink": {
                    "allocated_bandwidth_hz": 0.0,
                    "failure_reason": None,
                    "selected_modulation": "BPSK",
                    "selected_coding": "1/2",
                },
                "service_downlink": {
                    "allocated_bandwidth_hz": None,
                    "failure_reason": "snr_below_threshold",
                    "selected_modulation": None,
                    "selected_coding": None,
                },
            }
        - tx_power_dbw: float
            当前终端发射功率，单位为 dBW。
        - max_eirp_dbw: float 或 None
            终端最大 EIRP，单位为 dBW。格式示例：34.54
        - antenna_set_list: list 或 None
            终端关联的多套天线对象列表。
            数据格式示例：
            [
                {
                    "tx_antenna_model": AntennaModel(...),
                    "rx_antenna_model": AntennaModel(...),
                },
                {
                    "tx_antenna_model": AntennaModel(...),
                    "rx_antenna_model": AntennaModel(...),
                },
                {
                    "tx_antenna_model": AntennaModel(...),
                    "rx_antenna_model": AntennaModel(...),
                },
            ]
        - noise_temperature_k: float
            终端接收噪声温度，单位为 K。
        - is_active: bool
            终端是否处于启用状态。
        - max_g_over_t_db_per_k: float 或 None
            终端最大 G/T，单位 dB/K。
            格式示例：9.92
        - current_downlink_doppler_shift_hz: float 或 None
            当前业务下行链路的有符号多普勒频移，单位 Hz。
            格式示例：-125000.0 或 None。
        - current_downlink_signaling_doppler_shift_hz: float 或 None
            当前信令下行链路的有符号多普勒频移，单位 Hz。
            格式示例：-124500.0 或 None。
        - current_uplink_doppler_shift_hz: float 或 None
            当前业务上行链路的有符号多普勒频移，单位 Hz。
            格式示例：95000.0 或 None。
        - current_uplink_signaling_doppler_shift_hz: float 或 None
            当前信令上行链路的有符号多普勒频移，单位 Hz。
            格式示例：94800.0 或 None。

        输出：
        - 无返回值。

        功能说明：
        - 保存当前简单框架所需的基础属性；
        - 校验位置、全 0 姿态、全 0 发射方位角、候选卫星列表及链路状态字段的合法性；
        - 保存终端关联的多套天线对象，后续链路计算可遍历这些天线对象选择最大增益；
        - 保持与 FlyingTerminal 尽量一致的接口风格，降低后续调度和算法模块的适配成本。
        """
        if not isinstance(terminal_id, str) or not terminal_id:
            raise ValueError("terminal_id 必须是非空字符串。")

        normalized_position = self._normalize_llh_position(position)
        normalized_attitude = self._normalize_attitude(attitude)
        normalized_serving_satellite_id = self._normalize_optional_id(
            serving_satellite_id,
            "serving_satellite_id",
        )
        normalized_serving_downlink_tx_beam_id = self._normalize_optional_id(
            serving_downlink_tx_beam_id,
            "serving_downlink_tx_beam_id",
        )
        normalized_serving_uplink_rx_beam_id = self._normalize_optional_id(
            serving_uplink_rx_beam_id,
            "serving_uplink_rx_beam_id",
        )
        normalized_serving_downlink_signaling_tx_beam_id = self._normalize_optional_id(
            serving_downlink_signaling_tx_beam_id,
            "serving_downlink_signaling_tx_beam_id",
        )
        normalized_serving_uplink_signaling_rx_beam_id = self._normalize_optional_id(
            serving_uplink_signaling_rx_beam_id,
            "serving_uplink_signaling_rx_beam_id",
        )
        normalized_candidate_satellite_ids = self._normalize_candidate_satellite_ids(
            candidate_satellite_ids
        )

        if bandwidth_demand_map is None:
            bandwidth_demand_map = {
                "service_uplink": {"required_rate_bps": 0.0, "modulation": None, "coding": None},
                "service_downlink": {"required_rate_bps": 0.0, "modulation": None, "coding": None},
                "signaling_uplink": {"required_rate_bps": 0.0, "modulation": None, "coding": None},
                "signaling_downlink": {"required_rate_bps": 0.0, "modulation": None, "coding": None},
            }
        if bandwidth_allocation_map is None:
            bandwidth_allocation_map = {
                "service_uplink": {
                    "allocated_bandwidth_hz": None,
                    "failure_reason": None,
                    "selected_modulation": None,
                    "selected_coding": None,
                    # todo 7_15 修改开始
                    "selected_information_rate_bps": None,
                    "selected_eb_n0_db": None,
                    # todo 7_24 新增：记录选中 MCS 的解调门限。
                    "selected_demodulation_threshold_db": None,
                    # todo 7_15 修改结束
                },
                "service_downlink": {
                    "allocated_bandwidth_hz": None,
                    "failure_reason": None,
                    "selected_modulation": None,
                    "selected_coding": None,
                    # todo 7_15 修改开始
                    "selected_information_rate_bps": None,
                    "selected_eb_n0_db": None,
                    # todo 7_24 新增：记录选中 MCS 的解调门限。
                    "selected_demodulation_threshold_db": None,
                    # todo 7_15 修改结束
                },
                "signaling_uplink": {
                    "allocated_bandwidth_hz": None,
                    "failure_reason": None,
                    "selected_modulation": None,
                    "selected_coding": None,
                    # todo 7_15 修改开始
                    "selected_information_rate_bps": None,
                    "selected_eb_n0_db": None,
                    # todo 7_24 新增：记录选中 MCS 的解调门限。
                    "selected_demodulation_threshold_db": None,
                    # todo 7_15 修改结束
                },
                "signaling_downlink": {
                    "allocated_bandwidth_hz": None,
                    "failure_reason": None,
                    "selected_modulation": None,
                    "selected_coding": None,
                    # todo 7_15 修改开始
                    "selected_information_rate_bps": None,
                    "selected_eb_n0_db": None,
                    # todo 7_24 新增：记录选中 MCS 的解调门限。
                    "selected_demodulation_threshold_db": None,
                    # todo 7_15 修改结束
                },
            }

        # if current_elevation_deg is not None:
        #     self._validate_number(current_elevation_deg, "current_elevation_deg")
        #     current_elevation_deg = float(current_elevation_deg)
        #
        # if current_distance_m is not None:
        #     self._validate_number(current_distance_m, "current_distance_m")
        #     current_distance_m = float(current_distance_m)
        #     if current_distance_m < 0.0:
        #         raise ValueError("current_distance_m 不能为负数。")

        # if current_downlink_snr_db is not None:
        #     self._validate_number(current_downlink_snr_db, "current_downlink_snr_db")
        #     current_downlink_snr_db = float(current_downlink_snr_db)
        #
        # if current_downlink_eirp_dbw is not None:
        #     self._validate_number(current_downlink_eirp_dbw, "current_downlink_eirp_dbw")
        #     current_downlink_eirp_dbw = float(current_downlink_eirp_dbw)
        #
        # if current_downlink_g_over_t_db_per_k is not None:
        #     self._validate_number(
        #         current_downlink_g_over_t_db_per_k,
        #         "current_downlink_g_over_t_db_per_k",
        #     )
        #     current_downlink_g_over_t_db_per_k = float(
        #         current_downlink_g_over_t_db_per_k
        #     )
        #
        # if current_downlink_tx_gain_db is not None:
        #     self._validate_number(
        #         current_downlink_tx_gain_db,
        #         "current_downlink_tx_gain_db",
        #     )
        #     current_downlink_tx_gain_db = float(current_downlink_tx_gain_db)
        #
        # if current_downlink_rx_gain_db is not None:
        #     self._validate_number(
        #         current_downlink_rx_gain_db,
        #         "current_downlink_rx_gain_db",
        #     )
        #     current_downlink_rx_gain_db = float(current_downlink_rx_gain_db)
        #
        # if current_downlink_path_loss_db is not None:
        #     self._validate_number(
        #         current_downlink_path_loss_db,
        #         "current_downlink_path_loss_db",
        #     )
        #     current_downlink_path_loss_db = float(current_downlink_path_loss_db)

        self._validate_number(launch_azimuth_deg, "launch_azimuth_deg")
        if float(launch_azimuth_deg) != 0.0:
            raise ValueError("FixedTerminal launch_azimuth_deg 必须为 0。")

        if max_g_over_t_db_per_k is not None:
            self._validate_number(max_g_over_t_db_per_k, "max_g_over_t_db_per_k")


        if not isinstance(is_active, bool):
            raise ValueError("is_active 必须是 bool 类型。")

        # ====================
        # 当前简单框架下必须实现的属性
        # ====================

        # 终端唯一标识
        self.terminal_id = terminal_id

        # 当前终端位置，采用 LLH 结构化字典描述
        self.position = normalized_position

        # todo start: 多普勒频移计算 - 阶段2新增固定终端 ECEF 零速度
        # 地面固定终端相对 ECEF 坐标系静止，速度在对象创建后保持不变。
        self.velocity = {
            "coordinate_type": "ecef",
            "vx_m_s": 0.0,
            "vy_m_s": 0.0,
            "vz_m_s": 0.0,
        }
        # todo end: 多普勒频移计算 - 阶段2新增固定终端 ECEF 零速度

        # todo start: 剩余服务时长切换 - 缓存上一时刻位置
        # 作用：保存对象上一时刻位置，用于后续根据当前位置和上一时刻位置估算相对运动。
        self.previous_position = None
        # todo end: 剩余服务时长切换 - 缓存上一时刻位置

        # 当前终端姿态信息
        self.attitude = normalized_attitude

        # 地面固定终端发射方位角固定为 0 度
        self.launch_azimuth_deg = 0.0

        # 当前状态对应的仿真时刻
        self.current_time = current_time

        # 当前服务卫星 ID，若尚未接入则为 None
        self.serving_satellite_id = normalized_serving_satellite_id

        # 当前服务下行发射波束 ID，若尚未分配则为 None
        self.serving_downlink_tx_beam_id = normalized_serving_downlink_tx_beam_id

        # 当前服务上行接收波束 ID，若尚未分配则为 None
        self.serving_uplink_rx_beam_id = normalized_serving_uplink_rx_beam_id

        # 当前服务下行信令发射波束 ID，若尚未分配则为 None
        self.serving_downlink_signaling_tx_beam_id = normalized_serving_downlink_signaling_tx_beam_id

        # 当前服务上行信令接收波束 ID，若尚未分配则为 None
        self.serving_uplink_signaling_rx_beam_id = normalized_serving_uplink_signaling_rx_beam_id

        # 当前候选卫星 ID 列表
        self.candidate_satellite_ids = normalized_candidate_satellite_ids

        # 当前候选卫星列表，数据结构{卫星ID，当前终端与对应卫星仰角}
        self.candidate_satellite_list = []

        # 当前服务卫星仰角，单位为度
        self.current_elevation_deg = current_elevation_deg

        # 当前服务距离，单位为米
        self.current_distance_m = current_distance_m

        # 当前下行信噪比，单位为 dB
        self.current_downlink_snr_db = current_downlink_snr_db

        # 当前下行链路 EIRP，单位为 dBW
        self.current_downlink_eirp_dbw = current_downlink_eirp_dbw

        # 当前下行链路 G/T，单位为 dB/K
        self.current_downlink_g_over_t_db_per_k = current_downlink_g_over_t_db_per_k

        # 当前下行链路发射天线增益，单位为 dB
        self.current_downlink_tx_gain_db = current_downlink_tx_gain_db

        # 当前下行链路接收天线增益，单位为 dB
        self.current_downlink_rx_gain_db = current_downlink_rx_gain_db

        # 当前下行链路路径损耗，单位为 dB
        self.current_downlink_path_loss_db = current_downlink_path_loss_db

        # 当前下行信令链路信噪比，单位为 dB
        self.current_downlink_signaling_snr_db = current_downlink_signaling_snr_db

        # 当前下行信令链路 EIRP，单位为 dBW
        self.current_downlink_signaling_eirp_dbw = current_downlink_signaling_eirp_dbw

        # 当前下行信令链路 G/T，单位为 dB/K
        self.current_downlink_signaling_g_over_t_db_per_k = current_downlink_signaling_g_over_t_db_per_k

        # 当前下行信令链路发射天线增益，单位为 dB
        self.current_downlink_signaling_tx_gain_db = current_downlink_signaling_tx_gain_db

        # 当前下行信令链路接收天线增益，单位为 dB
        self.current_downlink_signaling_rx_gain_db = current_downlink_signaling_rx_gain_db

        # 当前下行信令链路路径损耗，单位为 dB
        self.current_downlink_signaling_path_loss_db = current_downlink_signaling_path_loss_db

        # 当前上行信噪比，单位为 dB
        self.current_uplink_snr_db = current_uplink_snr_db

        # 当前上行链路 EIRP，单位为 dBW
        self.current_uplink_eirp_dbw = current_uplink_eirp_dbw

        # 当前上行链路 G/T，单位为 dB/K
        self.current_uplink_g_over_t_db_per_k = current_uplink_g_over_t_db_per_k

        # 当前上行链路发射天线增益，单位为 dB
        self.current_uplink_tx_gain_db = current_uplink_tx_gain_db

        # 当前上行链路接收天线增益，单位为 dB
        self.current_uplink_rx_gain_db = current_uplink_rx_gain_db

        # 当前上行链路路径损耗，单位为 dB
        self.current_uplink_path_loss_db = current_uplink_path_loss_db

        # 当前上行信令链路信噪比，单位为 dB
        self.current_uplink_signaling_snr_db = current_uplink_signaling_snr_db

        # 当前上行信令链路 EIRP，单位为 dBW
        self.current_uplink_signaling_eirp_dbw = current_uplink_signaling_eirp_dbw

        # 当前上行信令链路 G/T，单位为 dB/K
        self.current_uplink_signaling_g_over_t_db_per_k = current_uplink_signaling_g_over_t_db_per_k

        # 当前上行信令链路发射天线增益，单位为 dB
        self.current_uplink_signaling_tx_gain_db = current_uplink_signaling_tx_gain_db

        # 当前上行信令链路接收天线增益，单位为 dB
        self.current_uplink_signaling_rx_gain_db = current_uplink_signaling_rx_gain_db

        # 当前上行信令链路路径损耗，单位为 dB
        self.current_uplink_signaling_path_loss_db = current_uplink_signaling_path_loss_db

        # todo start: 多普勒频移计算 - 阶段2初始化四类链路结果
        self.set_current_downlink_doppler_shift_hz(
            current_downlink_doppler_shift_hz
        )
        self.set_current_downlink_signaling_doppler_shift_hz(
            current_downlink_signaling_doppler_shift_hz
        )
        self.set_current_uplink_doppler_shift_hz(
            current_uplink_doppler_shift_hz
        )
        self.set_current_uplink_signaling_doppler_shift_hz(
            current_uplink_signaling_doppler_shift_hz
        )
        # todo end: 多普勒频移计算 - 阶段2初始化四类链路结果

        # 终端各链路带宽需求，包含所需信息速率和指定调制方式
        self.bandwidth_demand_map = copy.deepcopy(bandwidth_demand_map)

        # 当前仿真步各链路带宽分配结果，包含已分配带宽和失败原因
        self.bandwidth_allocation_map = copy.deepcopy(bandwidth_allocation_map)

        # 当前终端发射功率，单位为 dBW
        self.tx_power_dbw = float(tx_power_dbw)

        # 终端最大 EIRP，单位为 dBW
        self.max_eirp_dbw = None if max_eirp_dbw is None else float(max_eirp_dbw)

        # 终端关联的多套天线对象
        self.antenna_set_list = antenna_set_list

        # 终端接收噪声温度，单位为 K
        self.noise_temperature_k = float(noise_temperature_k)

        # 终端最大 G/T，单位为 dB/K
        self.max_g_over_t_db_per_k = (
            None if max_g_over_t_db_per_k is None
            else float(max_g_over_t_db_per_k)
        )

        # 终端是否处于启用状态
        self.is_active = is_active

        # 终端是否发生切换
        self.handover_flag = False

        # 终端状态
        self.state = "IDLE"

    def _validate_number(self, value, field_name):
        """
        校验输入值是否为可转为浮点数的数值。

        输入参数：
        - value: 任意对象
            待校验的输入值。
        - field_name: str
            字段名称，用于构造错误提示信息。

        输出：
        - 无返回值。

        功能说明：
        - 用于检查经度、纬度、高度、仰角、距离、SNR 等数值型字段；
        - 若输入值无法转换为浮点数，则抛出异常。
        """
        try:
            float(value)
        except (TypeError, ValueError):
            raise ValueError("{} 必须为数值。".format(field_name))


    def _normalize_llh_position(self, position_dict):
        """
        校验并规范化经度、纬度、高度位置字典。

        输入参数：
        - position_dict: dict
            原始位置字典。

        输出：
        - dict
            标准化后的 LLH 位置字典。

        功能说明：
        - 统一当前版本固定终端位置字段的数据格式；
        - 校验经度、纬度、高度字段的存在性与取值合法性；
        - 约束经度范围为 [-180, 180]，纬度范围为 [-90, 90]。
        """
        if not isinstance(position_dict, dict):
            raise ValueError("position 必须为 dict。")

        coordinate_type = position_dict.get("coordinate_type")
        if coordinate_type != "llh":
            raise ValueError("position['coordinate_type'] 必须为 'llh'。")

        required_keys = ["longitude_deg", "latitude_deg", "altitude_m"]
        for key in required_keys:
            if key not in position_dict:
                raise ValueError("position 缺少必要键：{}。".format(key))
            self._validate_number(position_dict[key], key)

        longitude_deg = float(position_dict["longitude_deg"])
        latitude_deg = float(position_dict["latitude_deg"])
        altitude_m = float(position_dict["altitude_m"])

        if longitude_deg < -180.0 or longitude_deg > 180.0:
            raise ValueError("longitude_deg 必须位于 [-180, 180] 范围内。")

        if latitude_deg < -90.0 or latitude_deg > 90.0:
            raise ValueError("latitude_deg 必须位于 [-90, 90] 范围内。")

        return {
            "coordinate_type": "llh",
            "longitude_deg": longitude_deg,
            "latitude_deg": latitude_deg,
            "altitude_m": altitude_m,
        }

    def _normalize_attitude(self, attitude):
        """
        校验并规范化姿态字段。

        输入参数：
        - attitude: dict 或 None
            原始姿态字段。

        格式示例：
            {
                "yaw_deg": 0.0,
                "pitch_deg": 0.0,
                "roll_deg": 0.0,
            }

        输出：
        - dict
            标准化后的姿态字典。

        返回值示例：
            {
                "yaw_deg": 0.0,
                "pitch_deg": 0.0,
                "roll_deg": 0.0,
            }

        返回值：
        - dict
            固定终端标准化后的全 0 姿态字典。

        功能说明：
        - 地面固定终端姿态固定为全 0；
        - 若未提供姿态，则返回全 0 默认姿态。

        实现思路：
        1. 若 attitude 为 None，则返回全 0 姿态；
        2. 若 attitude 不是 dict，则抛出异常；
        3. 检查 yaw_deg、pitch_deg、roll_deg 三个必需键；
        4. 对三个角度做数值校验，并要求取值均为 0；
        5. 返回统一的全 0 姿态字典。
        """
        if attitude is None:
            return {
                "yaw_deg": 0.0,
                "pitch_deg": 0.0,
                "roll_deg": 0.0,
            }

        if not isinstance(attitude, dict):
            raise ValueError("attitude 必须为 dict 或 None。")

        required_keys = ("yaw_deg", "pitch_deg", "roll_deg")
        for key in required_keys:
            if key not in attitude:
                raise ValueError("attitude 缺少必要键：{}。".format(key))
            self._validate_number(attitude[key], key)
            if float(attitude[key]) != 0.0:
                raise ValueError("FixedTerminal attitude['{}'] 必须为 0。".format(key))

        return {
            "yaw_deg": 0.0,
            "pitch_deg": 0.0,
            "roll_deg": 0.0,
        }

    def _normalize_optional_id(self, value, field_name):
        """
        校验可选 ID 字段。

        输入参数：
        - value: str 或 None
            待校验的 ID 字段值。
        - field_name: str
            字段名称。

        输出：
        - str 或 None
            标准化后的 ID 字段值。

        功能说明：
        - 用于服务卫星 ID、服务波束 ID 等可选字符串字段的校验；
        - 允许以 None 表示“当前未设置”。
        """
        if value is None:
            return None

        if not isinstance(value, str) or not value:
            raise ValueError("{} 必须是非空字符串或 None。".format(field_name))

        return value

    def _normalize_candidate_satellite_ids(self, candidate_satellite_ids):
        """
        校验并规范化候选卫星 ID 列表。

        输入参数：
        - candidate_satellite_ids: list 或 None
            原始候选卫星 ID 列表。

        输出：
        - list
            去重并保持原有顺序后的卫星 ID 列表。

        功能说明：
        - 统一固定终端对象对候选卫星列表的存储方式；
        - 避免重复卫星 ID 被初始化到列表中。
        """
        if candidate_satellite_ids is None:
            return []

        if not isinstance(candidate_satellite_ids, list):
            raise ValueError("candidate_satellite_ids 必须为 list 或 None。")

        normalized_ids = []
        seen_ids = set()
        for satellite_id in candidate_satellite_ids:
            if not isinstance(satellite_id, str) or not satellite_id:
                raise ValueError(
                    "candidate_satellite_ids 中的元素必须是非空字符串。"
                )
            if satellite_id not in seen_ids:
                normalized_ids.append(satellite_id)
                seen_ids.add(satellite_id)

        return normalized_ids

    def update_position(self, time_step_s):
        """
        按时间步更新终端位置。

        输入参数：
        - time_step_s: float
            仿真时间步长，单位为秒。

        输出：
        - 无返回值。

        功能说明：
        - 为保持与 FlyingTerminal 及其他实体类的调度接口一致，保留该方法；
        - 对于地面固定终端，当前位置通常不随时间变化，因此从本地轨迹文件中读取第一秒时的终端状态；
        """

        target_time_s = int(time_step_s)

        project_root = Path(__file__).resolve().parents[2]
        csv_path = (
                project_root
                / "Output_Files"
                / "Position"
                / "Fixed_Terminal"
                / f"{self.terminal_id}.csv"
        )

        if not csv_path.exists():
            raise FileNotFoundError("未找到终端位置文件: {}".format(csv_path))

        selected_row = None

        with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)

            # for row in reader:
            #     if int(float(row["Time"])) == target_time_s:
            #         selected_row = row
            #         break

            # 地面固定终端的位置是固定的，直接读取第一行数据
            selected_row = next(reader)

        longitude_deg = float(selected_row["Longitude"])
        latitude_deg = float(selected_row["Latitude"])
        altitude_km = float(selected_row["Altitude"])

        # todo start: 剩余服务时长切换 - 更新上一时刻位置
        # 作用：在写入新位置前保存旧位置，供剩余服务时长计算使用。
        if self.position is not None:
            self.previous_position = copy.deepcopy(self.position)
        # todo end: 剩余服务时长切换 - 更新上一时刻位置

        self.position = self._normalize_llh_position(
            {
                "coordinate_type": "llh",
                "longitude_deg": longitude_deg,
                "latitude_deg": latitude_deg,
                "altitude_m": altitude_km * 1000.0,
            }
        )
        self.current_time = target_time_s

        # self._validate_number(time_step_s, "time_step_s")
        # return None

    def clear_candidate_satellite_list(self):
        """
        清空候选卫星列表

        输出：
        - 无返回值。
        """
        self.candidate_satellite_list.clear()

    def get_current_elevation_deg(self):

        return self.current_elevation_deg

    def get_terminal_id(self):
        """
        返回终端ID。

        输入参数：
        - 无。

        输出：
        - dict
        当前终端位置的 LLH 结构化字典副本。

        功能说明：
        - 为几何计算、接入选择和链路计算模块提供统一的位置读取接口；
        - 返回副本以避免外部代码直接修改内部状态。
        """
        return self.terminal_id

    def update_terminal_state(self):

        self.state = "CONNECTED"

    def clear_terminal_state(self):

        self.state = "IDLE"

    def get_position(self):
        """
        返回当前位置。

        输入参数：
        - 无。

        输出：
        - dict
            当前终端位置的 LLH 结构化字典副本。

        功能说明：
        - 为几何计算、接入选择和链路计算模块提供统一的位置读取接口；
        - 返回副本以避免外部代码直接修改内部状态。
        """
        return copy.deepcopy(self.position)

    # todo start: 多普勒频移计算 - 阶段2新增固定终端速度与四类链路结果接口

    def get_velocity(self):
        """
        返回固定终端的 ECEF 零速度。

        输入参数：
        - 无。

        返回值：
        - dict
            固定终端速度字典的副本，单位为 m/s。
            格式示例：
            {
                "coordinate_type": "ecef",
                "vx_m_s": 0.0,
                "vy_m_s": 0.0,
                "vz_m_s": 0.0,
            }

        功能说明：
        - 为多普勒频移计算提供固定终端在 ECEF 坐标系中的速度；
        - 固定终端相对 ECEF 坐标系静止，因此三个速度分量恒为 0。

        实现思路：
        - 返回 self.velocity 的深拷贝，避免外部代码修改对象内部的固定速度。
        """
        return copy.deepcopy(self.velocity)

    def get_current_downlink_doppler_shift_hz(self):
        """
        返回当前业务下行链路的多普勒频移。

        输入参数：
        - 无。

        返回值：
        - float 或 None
            有符号多普勒频移，单位 Hz；未获得有效结果时返回 None。
            格式示例：-125000.0 或 None。

        功能说明：
        - 为场景编排和后续结果使用方提供业务下行多普勒频移读取接口。

        实现思路：
        - 直接返回当前对象保存的业务下行多普勒频移。
        """
        return self.current_downlink_doppler_shift_hz

    def set_current_downlink_doppler_shift_hz(self, doppler_shift_hz):
        """
        写入当前业务下行链路的多普勒频移。

        输入参数：
        - doppler_shift_hz: float 或 None
            有符号多普勒频移，单位 Hz；传入 None 表示清空当前结果。
            格式示例：-125000.0 或 None。

        返回值：
        - None
            无返回值。格式示例：None。

        功能说明：
        - 保存业务下行链路的一阶几何多普勒频移；
        - 支持在链路无效或计算条件不足时清空结果。

        实现思路：
        - None 直接写入；其他输入必须是可转换为 float 的有限数值。
        """
        if doppler_shift_hz is None:
            self.current_downlink_doppler_shift_hz = None
            return
        if isinstance(doppler_shift_hz, bool):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self._validate_number(doppler_shift_hz, "doppler_shift_hz")
        normalized_value = float(doppler_shift_hz)
        if not math.isfinite(normalized_value):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self.current_downlink_doppler_shift_hz = normalized_value

    def get_current_downlink_signaling_doppler_shift_hz(self):
        """
        返回当前信令下行链路的多普勒频移。

        输入参数：
        - 无。

        返回值：
        - float 或 None
            有符号多普勒频移，单位 Hz；未获得有效结果时返回 None。
            格式示例：-124500.0 或 None。

        功能说明：
        - 为场景编排和后续结果使用方提供信令下行多普勒频移读取接口。

        实现思路：
        - 直接返回当前对象保存的信令下行多普勒频移。
        """
        return self.current_downlink_signaling_doppler_shift_hz

    def set_current_downlink_signaling_doppler_shift_hz(self, doppler_shift_hz):
        """
        写入当前信令下行链路的多普勒频移。

        输入参数：
        - doppler_shift_hz: float 或 None
            有符号多普勒频移，单位 Hz；传入 None 表示清空当前结果。
            格式示例：-124500.0 或 None。

        返回值：
        - None
            无返回值。格式示例：None。

        功能说明：
        - 保存信令下行链路的一阶几何多普勒频移；
        - 支持在链路无效或计算条件不足时清空结果。

        实现思路：
        - None 直接写入；其他输入必须是可转换为 float 的有限数值。
        """
        if doppler_shift_hz is None:
            self.current_downlink_signaling_doppler_shift_hz = None
            return
        if isinstance(doppler_shift_hz, bool):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self._validate_number(doppler_shift_hz, "doppler_shift_hz")
        normalized_value = float(doppler_shift_hz)
        if not math.isfinite(normalized_value):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self.current_downlink_signaling_doppler_shift_hz = normalized_value

    def get_current_uplink_doppler_shift_hz(self):
        """
        返回当前业务上行链路的多普勒频移。

        输入参数：
        - 无。

        返回值：
        - float 或 None
            有符号多普勒频移，单位 Hz；未获得有效结果时返回 None。
            格式示例：95000.0 或 None。

        功能说明：
        - 为场景编排和后续结果使用方提供业务上行多普勒频移读取接口。

        实现思路：
        - 直接返回当前对象保存的业务上行多普勒频移。
        """
        return self.current_uplink_doppler_shift_hz

    def set_current_uplink_doppler_shift_hz(self, doppler_shift_hz):
        """
        写入当前业务上行链路的多普勒频移。

        输入参数：
        - doppler_shift_hz: float 或 None
            有符号多普勒频移，单位 Hz；传入 None 表示清空当前结果。
            格式示例：95000.0 或 None。

        返回值：
        - None
            无返回值。格式示例：None。

        功能说明：
        - 保存业务上行链路的一阶几何多普勒频移；
        - 支持在链路无效或计算条件不足时清空结果。

        实现思路：
        - None 直接写入；其他输入必须是可转换为 float 的有限数值。
        """
        if doppler_shift_hz is None:
            self.current_uplink_doppler_shift_hz = None
            return
        if isinstance(doppler_shift_hz, bool):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self._validate_number(doppler_shift_hz, "doppler_shift_hz")
        normalized_value = float(doppler_shift_hz)
        if not math.isfinite(normalized_value):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self.current_uplink_doppler_shift_hz = normalized_value

    def get_current_uplink_signaling_doppler_shift_hz(self):
        """
        返回当前信令上行链路的多普勒频移。

        输入参数：
        - 无。

        返回值：
        - float 或 None
            有符号多普勒频移，单位 Hz；未获得有效结果时返回 None。
            格式示例：94800.0 或 None。

        功能说明：
        - 为场景编排和后续结果使用方提供信令上行多普勒频移读取接口。

        实现思路：
        - 直接返回当前对象保存的信令上行多普勒频移。
        """
        return self.current_uplink_signaling_doppler_shift_hz

    def set_current_uplink_signaling_doppler_shift_hz(self, doppler_shift_hz):
        """
        写入当前信令上行链路的多普勒频移。

        输入参数：
        - doppler_shift_hz: float 或 None
            有符号多普勒频移，单位 Hz；传入 None 表示清空当前结果。
            格式示例：94800.0 或 None。

        返回值：
        - None
            无返回值。格式示例：None。

        功能说明：
        - 保存信令上行链路的一阶几何多普勒频移；
        - 支持在链路无效或计算条件不足时清空结果。

        实现思路：
        - None 直接写入；其他输入必须是可转换为 float 的有限数值。
        """
        if doppler_shift_hz is None:
            self.current_uplink_signaling_doppler_shift_hz = None
            return
        if isinstance(doppler_shift_hz, bool):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self._validate_number(doppler_shift_hz, "doppler_shift_hz")
        normalized_value = float(doppler_shift_hz)
        if not math.isfinite(normalized_value):
            raise ValueError("doppler_shift_hz 必须为有限数值或 None。")
        self.current_uplink_signaling_doppler_shift_hz = normalized_value

    # todo end: 多普勒频移计算 - 阶段2新增固定终端速度与四类链路结果接口

    def get_attitude(self):
        """
        返回当前姿态。

        输入参数：
        - 无。

        输出：
        - dict
            当前终端姿态字典的副本。

        功能说明：
        - 为后续姿态相关几何计算、天线指向和平台状态分析提供统一接口；
        - 返回副本以避免外部代码直接修改内部状态。
        """
        return copy.deepcopy(self.attitude)

    def get_launch_azimuth_deg(self):
        """
        返回地面固定终端发射方位角。

        输入参数：
        - 无。

        输出：
        - float
            地面固定终端发射方位角，固定为 0 度。
        """
        return self.launch_azimuth_deg

    def get_launch_point_longitude_deg(self):
        """
        返回固定终端发射点经度。

        输入参数：
        - 无。

        返回值：
        - float
            发射点经度，单位为度；格式示例：121.0。

        功能说明：
        - 为终端侧天线增益计算提供固定发射坐标系所需的发射点经度；
        - 固定终端位置不随仿真步进变化，因此当前将固定终端自身经度作为发射点经度。

        实现思路：
        - 直接从 self.position["longitude_deg"] 读取固定终端经度并返回。
        """
        return float(self.position["longitude_deg"])

    def get_launch_point_latitude_deg(self):
        """
        返回固定终端发射点纬度。

        输入参数：
        - 无。

        返回值：
        - float
            发射点纬度，单位为度；格式示例：31.0。

        功能说明：
        - 为终端侧天线增益计算提供固定发射坐标系所需的发射点纬度；
        - 固定终端位置不随仿真步进变化，因此当前将固定终端自身纬度作为发射点纬度。

        实现思路：
        - 直接从 self.position["latitude_deg"] 读取固定终端纬度并返回。
        """
        return float(self.position["latitude_deg"])

    def set_launch_azimuth_deg(self, launch_azimuth_deg):
        """
        写入地面固定终端发射方位角。

        当前地面固定终端发射方位角固定为 0 度。
        """
        self._validate_number(launch_azimuth_deg, "launch_azimuth_deg")
        if float(launch_azimuth_deg) != 0.0:
            raise ValueError("FixedTerminal launch_azimuth_deg 必须为 0。")
        self.launch_azimuth_deg = 0.0


    def set_serving_satellite(self, satellite_id):
        """
        设置当前服务卫星 ID。

        输入参数：
        - satellite_id: str 或 None
            服务卫星唯一标识。
            当传入 None 时，表示清空当前服务卫星关联。

        输出：
        - 无返回值。

        功能说明：
        - 用于在接入建立、切换完成或断链时更新终端当前关联的服务卫星；
        - 允许传入 None，以支持“未接入”状态。
        """
        self.serving_satellite_id = self._normalize_optional_id(
            satellite_id,
            "satellite_id",
        )

    def set_serving_beam(self, beam_id):
        """
        设置当前服务波束 ID。

        输入参数：
        - beam_id: str 或 None
            服务波束唯一标识。
            当传入 None 时，表示清空当前服务波束关联。

        输出：
        - 无返回值。

        功能说明：
        - 用于在接入建立、切换完成或断链时更新终端当前关联的服务波束；
        - 允许传入 None，以支持“未接入”状态。
        """
        self.serving_beam_id = self._normalize_optional_id(
            beam_id,
            "beam_id",
        )


    def set_serving_downlink_tx_beam_id(self, tx_beam_id):
        """
        设置当前服务下行发射波束 ID。

        输入参数：
        - tx_beam_id: str 或 None
            下行发射波束 ID。
            格式示例："GEO_0_TxBeam_0"。
            当传入 None 时，表示清空当前服务下行发射波束关联。

        输出：
        - 无返回值。

        功能说明：
        - 用于在波束分配、切换完成或波束释放时更新终端当前服务下行发射波束；
        - 当前字段只记录 ID，真正的波束对象仍由卫星侧 tx_beam_id_map 维护。

        实现思路：
        - 使用可选 ID 字段的统一处理逻辑；
        - 将处理后的 ID 直接写入 serving_downlink_tx_beam_id。
        """
        self.serving_downlink_tx_beam_id = self._normalize_optional_id(
            tx_beam_id,
            "tx_beam_id",
        )

    def set_serving_uplink_rx_beam_id(self, rx_beam_id):
        """
        设置当前服务上行接收波束 ID。

        输入参数：
        - rx_beam_id: str 或 None
            上行接收波束 ID。
            格式示例："GEO_0_RxBeam_0"。
            当传入 None 时，表示清空当前服务上行接收波束关联。

        输出：
        - 无返回值。

        功能说明：
        - 用于在波束分配、切换完成或波束释放时更新终端当前服务上行接收波束；
        - 当前字段只记录 ID，真正的波束对象仍由卫星侧 rx_beam_id_map 维护。

        实现思路：
        - 使用可选 ID 字段的统一处理逻辑；
        - 将处理后的 ID 直接写入 serving_uplink_rx_beam_id。
        """
        self.serving_uplink_rx_beam_id = self._normalize_optional_id(
            rx_beam_id,
            "rx_beam_id",
        )

    def set_serving_downlink_signaling_tx_beam_id(self, tx_beam_id):
        """
        设置当前信令下行发射波束 ID。

        输入参数：
        - tx_beam_id: str 或 None
            信令下行发射波束 ID。
            格式示例："GEO_0_TxBeam_1"。
            当传入 None 时，表示清空当前信令下行发射波束关联。

        返回值：
        - None

        功能和实现思路：
        - 用于记录终端当前连接的信令下行发射波束；
        - 使用可选 ID 字段的统一处理逻辑，将处理后的 ID 写入对象属性。
        """
        self.serving_downlink_signaling_tx_beam_id = self._normalize_optional_id(
            tx_beam_id,
            "tx_beam_id",
        )

    def set_serving_uplink_signaling_rx_beam_id(self, rx_beam_id):
        """
        设置当前信令上行接收波束 ID。

        输入参数：
        - rx_beam_id: str 或 None
            信令上行接收波束 ID。
            格式示例："GEO_0_RxBeam_1"。
            当传入 None 时，表示清空当前信令上行接收波束关联。

        返回值：
        - None

        功能和实现思路：
        - 用于记录终端当前连接的信令上行接收波束；
        - 使用可选 ID 字段的统一处理逻辑，将处理后的 ID 写入对象属性。
        """
        self.serving_uplink_signaling_rx_beam_id = self._normalize_optional_id(
            rx_beam_id,
            "rx_beam_id",
        )

    def get_serving_satellite_id(self):
        """
        返回服务卫星 ID。

        输入参数：
        - 无。

        输出：
        - str 或 None
            当前服务卫星 ID；若尚未接入，则返回 None。

        功能说明：
        - 为接入控制、切换判断和状态查询提供统一的服务卫星读取接口。
        """
        return self.serving_satellite_id


    def get_serving_downlink_tx_beam_id(self):
        """
        返回当前服务下行发射波束 ID。

        输入参数：
        - 无。

        输出：
        - str 或 None
            当前服务下行发射波束 ID；若尚未分配，则返回 None。
            格式示例："GEO_0_TxBeam_0"。

        功能说明：
        - 为下行波束资源释放、覆盖中心指向调整和下行 SNR 计算提供统一读取接口。

        实现思路：
        - 直接返回对象中保存的 serving_downlink_tx_beam_id。
        """
        return self.serving_downlink_tx_beam_id

    def get_serving_uplink_rx_beam_id(self):
        """
        返回当前服务上行接收波束 ID。

        输入参数：
        - 无。

        输出：
        - str 或 None
            当前服务上行接收波束 ID；若尚未分配，则返回 None。
            格式示例："GEO_0_RxBeam_0"。

        功能说明：
        - 为上行波束资源释放、覆盖中心指向调整和后续上行 SNR 计算提供统一读取接口。

        实现思路：
        - 直接返回对象中保存的 serving_uplink_rx_beam_id。
        """
        return self.serving_uplink_rx_beam_id

    def get_serving_downlink_signaling_tx_beam_id(self):
        """
        返回当前信令下行发射波束 ID。

        输入参数：
        - 无。

        返回值：
        - str 或 None
            当前信令下行发射波束 ID；若尚未分配，则返回 None。
            格式示例："GEO_0_TxBeam_1"。

        功能和实现思路：
        - 为后续信令下行波束释放、覆盖中心指向调整和 SNR 计算提供统一读取接口；
        - 直接返回对象中保存的 serving_downlink_signaling_tx_beam_id。
        """
        return self.serving_downlink_signaling_tx_beam_id

    def get_serving_uplink_signaling_rx_beam_id(self):
        """
        返回当前信令上行接收波束 ID。

        输入参数：
        - 无。

        返回值：
        - str 或 None
            当前信令上行接收波束 ID；若尚未分配，则返回 None。
            格式示例："GEO_0_RxBeam_1"。

        功能和实现思路：
        - 为后续信令上行波束释放和 SNR 计算提供统一读取接口；
        - 直接返回对象中保存的 serving_uplink_signaling_rx_beam_id。
        """
        return self.serving_uplink_signaling_rx_beam_id

    def get_required_rate_bps(self, link_type):
        """
        返回指定链路的终端所需信息速率。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_uplink"。

        返回值：
        - float
            所需信息速率，单位 bps。格式示例：64000.0。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_demand_map；
        - 返回该链路 "required_rate_bps" 字段的取值。
        """
        return self.bandwidth_demand_map[link_type]["required_rate_bps"]

    def set_required_rate_bps(self, link_type, required_rate_bps):
        """
        写入指定链路的终端所需信息速率。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_downlink"。
        - required_rate_bps: float
            所需信息速率，单位 bps。格式示例：128000.0。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_demand_map；
        - 将 required_rate_bps 写入该链路的 "required_rate_bps" 字段。
        """
        self.bandwidth_demand_map[link_type]["required_rate_bps"] = required_rate_bps

    def get_modulation(self, link_type):
        """
        返回指定链路的终端指定调制方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。

        返回值：
        - str 或 None
            指定调制方式。格式示例："QPSK" 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_demand_map；
        - 返回该链路 "modulation" 字段的取值。
        """
        return self.bandwidth_demand_map[link_type]["modulation"]

    def set_modulation(self, link_type, modulation):
        """
        写入指定链路的终端指定调制方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_downlink"。
        - modulation: str 或 None
            指定调制方式。格式示例："BPSK" 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_demand_map；
        - 将 modulation 写入该链路的 "modulation" 字段。
        """
        self.bandwidth_demand_map[link_type]["modulation"] = modulation

    def get_coding(self, link_type):
        """
        返回指定链路的终端指定编码方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。

        返回值：
        - str 或 None
            指定编码方式。格式示例："1/2" 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_demand_map；
        - 返回该链路 "coding" 字段的取值。
        """
        return self.bandwidth_demand_map[link_type]["coding"]

    def set_coding(self, link_type, coding):
        """
        写入指定链路的终端指定编码方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_downlink"。
        - coding: str 或 None
            指定编码方式。格式示例："3/4" 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_demand_map；
        - 将 coding 写入该链路的 "coding" 字段。
        """
        self.bandwidth_demand_map[link_type]["coding"] = coding

    def get_allocated_bandwidth_hz(self, link_type):
        """
        返回指定链路当前步已分配带宽。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_uplink"。

        返回值：
        - float 或 None
            已分配带宽，单位 Hz。格式示例：0.0、125000.0 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 返回该链路 "allocated_bandwidth_hz" 字段的取值。
        """
        return self.bandwidth_allocation_map[link_type]["allocated_bandwidth_hz"]

    def set_allocated_bandwidth_hz(self, link_type, allocated_bandwidth_hz):
        """
        写入指定链路当前步已分配带宽。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_downlink"。
        - allocated_bandwidth_hz: float 或 None
            已分配带宽，单位 Hz。格式示例：0.0、125000.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 将 allocated_bandwidth_hz 写入该链路的 "allocated_bandwidth_hz" 字段。
        """
        self.bandwidth_allocation_map[link_type]["allocated_bandwidth_hz"] = allocated_bandwidth_hz

    def get_selected_modulation(self, link_type):
        """
        返回指定链路当前步带宽分配选中的调制方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_uplink"。

        返回值：
        - str 或 None
            选中的调制方式。格式示例："QPSK" 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 返回该链路 "selected_modulation" 字段的取值。
        """
        return self.bandwidth_allocation_map[link_type]["selected_modulation"]

    def set_selected_modulation(self, link_type, selected_modulation):
        """
        写入指定链路当前步带宽分配选中的调制方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_downlink"。
        - selected_modulation: str 或 None
            选中的调制方式。格式示例："BPSK" 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 将 selected_modulation 写入该链路的 "selected_modulation" 字段。
        """
        self.bandwidth_allocation_map[link_type]["selected_modulation"] = selected_modulation

    def get_selected_coding(self, link_type):
        """
        返回指定链路当前步带宽分配选中的编码方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。

        返回值：
        - str 或 None
            选中的编码方式。格式示例："2/3 LDPC" 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 返回该链路 "selected_coding" 字段的取值。
        """
        return self.bandwidth_allocation_map[link_type]["selected_coding"]

    def set_selected_coding(self, link_type, selected_coding):
        """
        写入指定链路当前步带宽分配选中的编码方式。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_downlink"。
        - selected_coding: str 或 None
            选中的编码方式。格式示例："1/2" 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 将 selected_coding 写入该链路的 "selected_coding" 字段。
        """
        self.bandwidth_allocation_map[link_type]["selected_coding"] = selected_coding

    # todo 7_15 修改开始
    def get_selected_information_rate_bps(self, link_type):
        """
        返回指定链路当前步带宽分配选中的信息速率。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_downlink"。

        返回值：
        - float 或 None
            选中 MCS 的信息速率，单位 bps。格式示例：64000.0 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 返回该链路 "selected_information_rate_bps" 字段的取值。
        """
        return self.bandwidth_allocation_map[link_type]["selected_information_rate_bps"]

    def set_selected_information_rate_bps(self, link_type, selected_information_rate_bps):
        """
        写入指定链路当前步带宽分配选中的信息速率。

        输入参数：
        - link_type: str
            链路类型。格式示例："service_downlink"。
        - selected_information_rate_bps: float 或 None
            选中 MCS 的信息速率，单位 bps。格式示例：64000.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 将 selected_information_rate_bps 写入对应字段。
        """
        self.bandwidth_allocation_map[link_type]["selected_information_rate_bps"] = (
            selected_information_rate_bps
        )

    def get_selected_eb_n0_db(self, link_type):
        """
        返回指定链路当前步带宽分配选中的 Eb/N0。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。

        返回值：
        - float 或 None
            选中 MCS 对应的 Eb/N0，单位 dB。格式示例：8.5 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 返回该链路 "selected_eb_n0_db" 字段的取值。
        """
        return self.bandwidth_allocation_map[link_type]["selected_eb_n0_db"]

    def set_selected_eb_n0_db(self, link_type, selected_eb_n0_db):
        """
        写入指定链路当前步带宽分配选中的 Eb/N0。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。
        - selected_eb_n0_db: float 或 None
            选中 MCS 对应的 Eb/N0，单位 dB。格式示例：8.5 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 将 selected_eb_n0_db 写入对应字段。
        """
        self.bandwidth_allocation_map[link_type]["selected_eb_n0_db"] = selected_eb_n0_db

    # todo 7_24 新增解调门限记录开始
    def get_selected_demodulation_threshold_db(self, link_type):
        """
        返回指定链路当前步带宽分配选中 MCS 的解调门限。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。

        返回值：
        - float 或 None
            选中 MCS 的解调门限，单位 dB。格式示例：3.0 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 返回该链路 "selected_demodulation_threshold_db" 字段的取值。
        """
        return self.bandwidth_allocation_map[link_type][
            "selected_demodulation_threshold_db"
        ]

    def set_selected_demodulation_threshold_db(
        self,
        link_type,
        selected_demodulation_threshold_db,
    ):
        """
        写入指定链路当前步带宽分配选中 MCS 的解调门限。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。
        - selected_demodulation_threshold_db: float 或 None
            选中 MCS 的解调门限，单位 dB。格式示例：3.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 将 selected_demodulation_threshold_db 写入对应字段。
        """
        self.bandwidth_allocation_map[link_type][
            "selected_demodulation_threshold_db"
        ] = selected_demodulation_threshold_db
    # todo 7_24 新增解调门限记录结束
    # todo 7_15 修改结束

    def get_bandwidth_allocation_failure_reason(self, link_type):
        """
        返回指定链路当前步带宽分配失败原因。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_uplink"。

        返回值：
        - str 或 None
            分配失败原因。格式示例："insufficient_beam_bandwidth" 或 None。

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 返回该链路 "failure_reason" 字段的取值。
        """
        return self.bandwidth_allocation_map[link_type]["failure_reason"]

    def set_bandwidth_allocation_failure_reason(self, link_type, failure_reason):
        """
        写入指定链路当前步带宽分配失败原因。

        输入参数：
        - link_type: str
            链路类型。格式示例："signaling_downlink"。
        - failure_reason: str 或 None
            分配失败原因。格式示例："snr_below_threshold" 或 None。

        返回值：
        - None

        功能和实现思路：
        - 根据 link_type 访问 bandwidth_allocation_map；
        - 将 failure_reason 写入该链路的 "failure_reason" 字段。
        """
        self.bandwidth_allocation_map[link_type]["failure_reason"] = failure_reason

    def set_handover_flag(self, handover_flag):
        """
        设置当前时间步的切换标志。

        输入参数：
        - handover_flag: bool
            True 表示当前时间步内发生了切换；
            False 表示当前时间步内未发生切换。

        输出：
        - 无返回值。
        """
        if not isinstance(handover_flag, bool):
            raise TypeError("handover_flag must be bool.")
        self.handover_flag = handover_flag

    def get_handover_flag(self):
        """
        返回当前时间步的切换标志。

        输入参数：
        - 无。

        输出：
        - bool
            当前时间步切换标志。
        """
        return self.handover_flag

    def set_current_elevation_deg(self, elevation_deg):
        """
        写入当前服务卫星仰角。

        输入参数：
        - elevation_deg: float 或 None
            当前服务卫星仰角，单位为度。
            当传入 None 时，表示清空当前仰角记录。

        输出：
        - 无返回值。

        功能说明：
        - 用于在几何计算后写入当前服务卫星仰角；
        - 允许传入 None，以支持状态清空。
        """
        if elevation_deg is None:
            self.current_elevation_deg = None
            return

        self._validate_number(elevation_deg, "elevation_deg")
        self.current_elevation_deg = float(elevation_deg)

    def set_current_distance_m(self, distance_m):
        """
        写入当前服务距离。

        输入参数：
        - distance_m: float 或 None
            当前服务距离，单位为米。
            当传入 None 时，表示清空当前距离记录。

        输出：
        - 无返回值。

        功能说明：
        - 用于在距离计算后写入当前服务距离；
        - 允许传入 None，以支持状态清空。
        """
        if distance_m is None:
            self.current_distance_m = None
            return

        self._validate_number(distance_m, "distance_m")
        distance_m = float(distance_m)
        if distance_m < 0.0:
            raise ValueError("distance_m 不能为负数。")

        self.current_distance_m = distance_m

    def set_current_downlink_snr_db(self, snr_db):
        """
        写入下行 SNR。

        输入参数：
        - snr_db: float 或 None
            当前下行信噪比，单位为 dB。
            当传入 None 时，表示清空当前下行 SNR 记录。

        输出：
        - 无返回值。

        功能说明：
        - 用于在链路预算或信道计算后写入当前下行 SNR；
        - 允许传入 None，以支持状态清空。
        """
        if snr_db is None:
            self.current_downlink_snr_db = None
            return

        self._validate_number(snr_db, "snr_db")
        self.current_downlink_snr_db = float(snr_db)

    def set_current_downlink_eirp_dbw(self, eirp_dbw):
        """
        写入当前下行链路 EIRP。

        输入参数：
        - eirp_dbw: float 或 None
            当前下行链路 EIRP，单位为 dBW。
            数据格式示例：40.0 或 None。

        返回值：
        - None

        功能说明：
        - 用于记录 EIRP + G/T 版下行 SNR 计算过程中的 EIRP；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        if eirp_dbw is None:
            self.current_downlink_eirp_dbw = None
            return

        self._validate_number(eirp_dbw, "eirp_dbw")
        self.current_downlink_eirp_dbw = float(eirp_dbw)

    def set_current_downlink_g_over_t_db_per_k(self, g_over_t_db_per_k):
        """
        写入当前下行链路 G/T。

        输入参数：
        - g_over_t_db_per_k: float 或 None
            当前下行链路 G/T，单位为 dB/K。
            数据格式示例：5.38 或 None。

        返回值：
        - None

        功能说明：
        - 用于记录 EIRP + G/T 版下行 SNR 计算过程中的 G/T；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        if g_over_t_db_per_k is None:
            self.current_downlink_g_over_t_db_per_k = None
            return

        self._validate_number(g_over_t_db_per_k, "g_over_t_db_per_k")
        self.current_downlink_g_over_t_db_per_k = float(g_over_t_db_per_k)

    def set_current_downlink_tx_gain_db(self, tx_gain_db):
        """
        写入当前下行链路发射天线增益。

        输入参数：
        - tx_gain_db: float 或 None
            当前下行链路发射天线增益，单位为 dB。
            数据格式示例：20.0 或 None。

        返回值：
        - None

        功能说明：
        - 用于记录 EIRP + G/T 版下行 SNR 计算过程中的 Tx Gain；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        if tx_gain_db is None:
            self.current_downlink_tx_gain_db = None
            return

        self._validate_number(tx_gain_db, "tx_gain_db")
        self.current_downlink_tx_gain_db = float(tx_gain_db)

    def set_current_downlink_rx_gain_db(self, rx_gain_db):
        """
        写入当前下行链路接收天线增益。

        输入参数：
        - rx_gain_db: float 或 None
            当前下行链路接收天线增益，单位为 dB。
            数据格式示例：30.0 或 None。

        返回值：
        - None

        功能说明：
        - 用于记录 EIRP + G/T 版下行 SNR 计算过程中的 Rx Gain；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        if rx_gain_db is None:
            self.current_downlink_rx_gain_db = None
            return

        self._validate_number(rx_gain_db, "rx_gain_db")
        self.current_downlink_rx_gain_db = float(rx_gain_db)

    def set_current_downlink_path_loss_db(self, path_loss_db):
        """
        写入当前下行链路路径损耗。

        输入参数：
        - path_loss_db: float 或 None
            当前下行链路路径损耗，单位为 dB。
            数据格式示例：180.5 或 None。

        返回值：
        - None

        功能说明：
        - 用于记录 EIRP + G/T 版下行 SNR 计算过程中的 Path Loss；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        if path_loss_db is None:
            self.current_downlink_path_loss_db = None
            return

        self._validate_number(path_loss_db, "path_loss_db")
        self.current_downlink_path_loss_db = float(path_loss_db)

    def set_current_downlink_signaling_snr_db(self, snr_db):
        """
        写入下行信令链路 SNR。

        输入参数：
        - snr_db: float 或 None
            当前下行信令链路信噪比，单位为 dB。
            格式示例：6.72 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存下行信令链路预算得到的 SNR；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_downlink_signaling_snr_db = None if snr_db is None else float(snr_db)

    def set_current_downlink_signaling_eirp_dbw(self, eirp_dbw):
        """
        写入当前下行信令链路 EIRP。

        输入参数：
        - eirp_dbw: float 或 None
            当前下行信令链路 EIRP，单位为 dBW。
            格式示例：40.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存信令发射波束在当前方向上的实际 EIRP；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_downlink_signaling_eirp_dbw = None if eirp_dbw is None else float(eirp_dbw)

    def set_current_downlink_signaling_g_over_t_db_per_k(self, g_over_t_db_per_k):
        """
        写入当前下行信令链路 G/T。

        输入参数：
        - g_over_t_db_per_k: float 或 None
            当前下行信令链路接收端 G/T，单位为 dB/K。
            格式示例：0.38 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存终端接收信令链路时的实际 G/T；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_downlink_signaling_g_over_t_db_per_k = (
            None if g_over_t_db_per_k is None else float(g_over_t_db_per_k)
        )

    def set_current_downlink_signaling_tx_gain_db(self, tx_gain_db):
        """
        写入当前下行信令链路发射天线增益。

        输入参数：
        - tx_gain_db: float 或 None
            当前下行信令链路发射天线增益，单位为 dB。
            格式示例：20.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存卫星信令发射波束在当前方向上的发射增益；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_downlink_signaling_tx_gain_db = None if tx_gain_db is None else float(tx_gain_db)

    def set_current_downlink_signaling_rx_gain_db(self, rx_gain_db):
        """
        写入当前下行信令链路接收天线增益。

        输入参数：
        - rx_gain_db: float 或 None
            当前下行信令链路终端接收天线增益，单位为 dB。
            格式示例：0.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存终端接收信令链路时的接收增益；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_downlink_signaling_rx_gain_db = None if rx_gain_db is None else float(rx_gain_db)

    def set_current_downlink_signaling_path_loss_db(self, path_loss_db):
        """
        写入当前下行信令链路路径损耗。

        输入参数：
        - path_loss_db: float 或 None
            当前下行信令链路路径损耗，单位为 dB。
            格式示例：180.5 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存使用下行信令频率计算得到的路径损耗；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_downlink_signaling_path_loss_db = None if path_loss_db is None else float(path_loss_db)

    def set_current_uplink_snr_db(self, snr_db):
        """
        写入上行 SNR。

        输入参数：
        - snr_db: float 或 None
            当前上行信噪比，单位为 dB。格式示例：6.72 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存上行链路预算得到的 SNR；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_snr_db = None if snr_db is None else float(snr_db)

    def set_current_uplink_eirp_dbw(self, eirp_dbw):
        """
        写入当前上行链路 EIRP。

        输入参数：
        - eirp_dbw: float 或 None
            当前上行链路 EIRP，单位为 dBW。格式示例：34.54 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存终端在当前发射方向上的实际 EIRP；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_eirp_dbw = None if eirp_dbw is None else float(eirp_dbw)

    def set_current_uplink_g_over_t_db_per_k(self, g_over_t_db_per_k):
        """
        写入当前上行链路 G/T。

        输入参数：
        - g_over_t_db_per_k: float 或 None
            当前上行链路接收端 G/T，单位为 dB/K。格式示例：1.40 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存卫星接收波束在当前接收方向上的实际 G/T；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_g_over_t_db_per_k = (
            None if g_over_t_db_per_k is None else float(g_over_t_db_per_k)
        )

    def set_current_uplink_tx_gain_db(self, tx_gain_db):
        """
        写入当前上行链路发射天线增益。

        输入参数：
        - tx_gain_db: float 或 None
            当前上行链路终端发射天线增益，单位为 dB。格式示例：30.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存终端发射天线在当前上行方向上的增益；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_tx_gain_db = None if tx_gain_db is None else float(tx_gain_db)

    def set_current_uplink_rx_gain_db(self, rx_gain_db):
        """
        写入当前上行链路接收天线增益。

        输入参数：
        - rx_gain_db: float 或 None
            当前上行链路卫星接收波束增益，单位为 dB。格式示例：20.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存卫星接收波束在当前上行方向上的接收增益；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_rx_gain_db = None if rx_gain_db is None else float(rx_gain_db)

    def set_current_uplink_path_loss_db(self, path_loss_db):
        """
        写入当前上行链路路径损耗。

        输入参数：
        - path_loss_db: float 或 None
            当前上行链路路径损耗，单位为 dB。格式示例：185.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存使用上行频率计算得到的路径损耗；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_path_loss_db = None if path_loss_db is None else float(path_loss_db)

    def set_current_uplink_signaling_snr_db(self, snr_db):
        """
        写入上行信令链路 SNR。

        输入参数：
        - snr_db: float 或 None
            当前上行信令链路信噪比，单位为 dB。
            格式示例：6.72 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存上行信令链路预算得到的 SNR；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_signaling_snr_db = None if snr_db is None else float(snr_db)

    def set_current_uplink_signaling_eirp_dbw(self, eirp_dbw):
        """
        写入当前上行信令链路 EIRP。

        输入参数：
        - eirp_dbw: float 或 None
            当前上行信令链路 EIRP，单位为 dBW。
            格式示例：34.54 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存终端在上行信令方向上的实际 EIRP；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_signaling_eirp_dbw = None if eirp_dbw is None else float(eirp_dbw)

    def set_current_uplink_signaling_g_over_t_db_per_k(self, g_over_t_db_per_k):
        """
        写入当前上行信令链路 G/T。

        输入参数：
        - g_over_t_db_per_k: float 或 None
            当前上行信令链路接收端 G/T，单位为 dB/K。
            格式示例：1.40 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存卫星信令接收波束在当前方向上的实际 G/T；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_signaling_g_over_t_db_per_k = (
            None if g_over_t_db_per_k is None else float(g_over_t_db_per_k)
        )

    def set_current_uplink_signaling_tx_gain_db(self, tx_gain_db):
        """
        写入当前上行信令链路发射天线增益。

        输入参数：
        - tx_gain_db: float 或 None
            当前上行信令链路终端发射天线增益，单位为 dB。
            格式示例：30.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存终端发射信令链路时的发射增益；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_signaling_tx_gain_db = None if tx_gain_db is None else float(tx_gain_db)

    def set_current_uplink_signaling_rx_gain_db(self, rx_gain_db):
        """
        写入当前上行信令链路接收天线增益。

        输入参数：
        - rx_gain_db: float 或 None
            当前上行信令链路卫星接收天线增益，单位为 dB。
            格式示例：20.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存卫星信令接收波束在当前方向上的接收增益；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_signaling_rx_gain_db = None if rx_gain_db is None else float(rx_gain_db)

    def set_current_uplink_signaling_path_loss_db(self, path_loss_db):
        """
        写入当前上行信令链路路径损耗。

        输入参数：
        - path_loss_db: float 或 None
            当前上行信令链路路径损耗，单位为 dB。
            格式示例：185.0 或 None。

        返回值：
        - None

        功能和实现思路：
        - 保存使用上行信令频率计算得到的路径损耗；
        - 传入 None 时清空当前记录，非 None 时转为 float 保存。
        """
        self.current_uplink_signaling_path_loss_db = None if path_loss_db is None else float(path_loss_db)


    def clear_current_uplink_result(self):
        """
        清空当前上行链路预算结果。

        输入参数：
        - 无。

        返回值：
        - None

        功能和实现思路：
        - 将当前上行 SNR、EIRP、G/T、Tx Gain、Rx Gain 和 Path Loss 全部置为 None；
        - 用于终端未接入、波束释放或后续上行链路计算失败时清理旧结果。
        """
        self.current_uplink_snr_db = None
        self.current_uplink_eirp_dbw = None
        self.current_uplink_g_over_t_db_per_k = None
        self.current_uplink_tx_gain_db = None
        self.current_uplink_rx_gain_db = None
        self.current_uplink_path_loss_db = None

    def get_antenna_set_list(self):
        """
        返回终端关联的多套天线对象列表。

        输入参数：
        - 无。

        输出参数：
        - 无。

        返回值：
        - list
            多套天线对象列表。
            返回值示例：
            [
                {
                    "tx_antenna_model": AntennaModel(...),
                    "rx_antenna_model": AntennaModel(...),
                }
            ]

        功能说明：
        - 为后续链路计算提供终端关联的全部天线套装；
        - 每一套天线包含一个发射天线对象和一个接收天线对象。

        实现思路：
        - 返回列表的浅拷贝，避免调用方直接替换终端对象内部列表。
        """
        return list(self.antenna_set_list)

    def get_tx_antenna_model_list(self):
        """
        返回终端关联的全部发射天线模型对象。

        输入参数：
        - 无。

        输出参数：
        - 无。

        返回值：
        - list
            发射天线模型对象列表。
            返回值示例：[AntennaModel(...), AntennaModel(...), AntennaModel(...)]

        功能说明：
        - 为后续上行链路预算、发射增益计算和终端能力分析提供全部发射天线模型。

        实现思路：
        - 遍历 antenna_set_list，取出每套天线中的 tx_antenna_model。
        """
        return [item["tx_antenna_model"] for item in self.antenna_set_list]

    def get_rx_antenna_model_list(self):
        """
        返回终端关联的全部接收天线模型对象。

        输入参数：
        - 无。

        输出参数：
        - 无。

        返回值：
        - list
            接收天线模型对象列表。
            返回值示例：[AntennaModel(...), AntennaModel(...), AntennaModel(...)]

        功能说明：
        - 为后续下行链路预算、接收增益计算和终端能力分析提供全部接收天线模型。

        实现思路：
        - 遍历 antenna_set_list，取出每套天线中的 rx_antenna_model。
        """
        return [item["rx_antenna_model"] for item in self.antenna_set_list]


    def get_max_eirp_dbw(self):
        """
        返回终端最大 EIRP。

        输入参数：
        - 无。

        返回值：
        - float 或 None
            终端最大 EIRP，单位 dBW。格式示例：34.54。

        功能和实现思路：
        - 为 EIRP + G/T 口径下的上行链路预算提供终端发射侧最大 EIRP；
        - 直接返回初始化阶段保存的 max_eirp_dbw；当旧配置未提供该字段时返回 None。
        """
        return self.max_eirp_dbw


    def get_max_g_over_t_db_per_k(self):
        """
        返回终端最大 G/T。

        输入参数：
        - 无。

        输出：
        - float 或 None
            终端最大 G/T，单位 dB/K。
            格式示例：9.92

        功能说明：
        - 为 EIRP + G/T 口径下的下行链路预算提供终端级最大 G/T 配置。

        实现思路：
        - 直接返回初始化阶段保存的 max_g_over_t_db_per_k；当旧配置未提供该字段时返回 None。
        """
        return self.max_g_over_t_db_per_k

    def __repr__(self):
        """
        返回对象的可读字符串表示。

        输入参数：
        - 无。

        输出：
        - str
            当前对象的简要描述字符串。

        功能说明：
        - 便于调试、日志输出与对象检查。
        """
        return (
            "FixedTerminal(terminal_id={!r}, position={!r}, current_time={!r}, "
            "serving_satellite_id={!r}, serving_downlink_tx_beam_id={!r}, "
            "serving_uplink_rx_beam_id={!r}, is_active={!r})"
        ).format(
            self.terminal_id,
            self.position,
            self.current_time,
            self.serving_satellite_id,
            self.serving_downlink_tx_beam_id,
            self.serving_uplink_rx_beam_id,
            self.is_active,
        )
