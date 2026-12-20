# -*- coding: utf-8 -*-
"""
scenario_helper.py
==================

当前版本定位：
    一个由 analysis_main.py 显式驱动的场景管理与流程辅助模块。

当前版本职责：
    1. 保存场景中的全部实体对象；
    2. 维护仿真时间状态；
    3. 读取 analysis_config.py 提供的原始配置并在初始化阶段完成对象装配；
    4. 组织接入选择、默认波束分配、下行 SNR 计算与记录；
    5. 将 access_selection.py、tool.py、channel.py 的结果写回对象状态。

当前版本不负责：
    1. 不封装 run() / run_one_step() 主循环；
    2. 不重复实现几何公式；
    3. 不重复实现链路预算公式；
    4. 不在内部直接控制完整仿真闭环。

Python 版本：
    Python 3.8
"""

from __future__ import annotations
# todo start: 多普勒频移计算 - 阶段5导入有限数校验模块
import math
# todo end: 多普勒频移计算 - 阶段5导入有限数校验模块
import re
import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parents[1]  # 以 analysis_main.py 为例
sys.path.insert(0, str(PROJECT_ROOT))  # 把根目录加入 Python 搜索路径
import Config.analysis_config as analysis_config
from copy import deepcopy
from datetime import datetime, timedelta
from numbers import Real
# todo start: 接入/切换波束资源准入 - 导入候选准入回调类型
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Literal, Tuple
# todo end: 接入/切换波束资源准入 - 导入候选准入回调类型
import csv
from Simulation_Analysis.utils import tool
from Simulation_Analysis.models.deviation_model import generate_tracking_deviation
# todo start: 多普勒频移计算 - 阶段5导入纯计算模型
from Simulation_Analysis.models.doppler import (
    calculate_geometric_doppler,
    launch_velocity_to_ecef_m_s,
)
# todo end: 多普勒频移计算 - 阶段5导入纯计算模型




try:
    # todo start: 剩余服务时长切换 - 导入切换辅助函数
    # 作用：同时导入原切换入口和新增的剩余服务时长计算函数。
    from access_selection import (
        select_serving_sat_for_terminal,
        terminal_handover,
        calculate_remaining_service_time_s,
    )
    # todo end: 剩余服务时长切换 - 导入切换辅助函数
    # todo start: 测控站接入切换 - 导入飞行终端测控站算法
    # 作用：导入飞行终端选择服务测控站和测控站切换触发判断函数。
    from access_selection import (
        select_serving_ttc_station_for_flying_terminal,
        whether_flying_terminal_trigger_ttc_handover,
    )
    # todo end: 测控站接入切换 - 导入飞行终端测控站算法
    from beam_selection import (
        select_first_available_tx_beam_for_terminal,
        select_first_available_rx_beam_for_terminal,
        select_least_loaded_available_signaling_tx_beam_for_terminal,
        select_least_loaded_available_signaling_rx_beam_for_terminal,
    )
    import bandwidth_allocation
    # from channel import calc_downlink_snr_db
    # from channel import calc_downlink_snr_db_by_eirp_gt
    from channel import (
        calc_downlink_snr_detail_by_eirp_gt,
        calc_uplink_snr_detail_by_eirp_gt,
    )
    from tool import (
        calc_distance_m,
        calc_elevation_angle_deg,
    )
    from antenna_model import AntennaModel
    from transmit_beam import TransmitBeam
    from receive_beam import ReceiveBeam
    from leo_satellite import LEOSatellite
    from geo_satellite import GEOSatellite
    from flying_terminal import FlyingTerminal
    from fixed_terminal import FixedTerminal
    # todo start: TTC 测控站节点 - 导入实体类
    from ttc_station import TTCStation
    # todo end: TTC 测控站节点 - 导入实体类
    from ground_station import GroundStation
except ImportError:  # pragma: no cover
    # todo start: 剩余服务时长切换 - 导入切换辅助函数
    # 作用：兼容包内导入方式，同时导入剩余服务时长计算函数。
    from Simulation_Analysis.algorithms.access_selection import (
        select_serving_sat_for_terminal,
        terminal_handover,
        calculate_remaining_service_time_s,
    )
    # todo end: 剩余服务时长切换 - 导入切换辅助函数
    # todo start: 测控站接入切换 - 兼容导入飞行终端测控站算法
    # 作用：兼容包内运行方式，导入飞行终端选择测控站和切换触发判断函数。
    from Simulation_Analysis.algorithms.access_selection import (
        select_serving_ttc_station_for_flying_terminal,
        whether_flying_terminal_trigger_ttc_handover,
    )
    # todo end: 测控站接入切换 - 兼容导入飞行终端测控站算法
    # 兼容包内导入方式。
    from Simulation_Analysis.algorithms.access_selection import select_serving_sat_for_terminal, terminal_handover
    from Simulation_Analysis.algorithms.beam_selection import (
        select_first_available_tx_beam_for_terminal,
        select_first_available_rx_beam_for_terminal,
        select_least_loaded_available_signaling_tx_beam_for_terminal,
        select_least_loaded_available_signaling_rx_beam_for_terminal,
    )
    from Simulation_Analysis.algorithms import bandwidth_allocation
    # from Simulation_Analysis.models.channel import calc_downlink_snr_db
    # from Simulation_Analysis.models.channel import calc_downlink_snr_db_by_eirp_gt
    from Simulation_Analysis.models.channel import (
        calc_downlink_snr_detail_by_eirp_gt,
        calc_uplink_snr_detail_by_eirp_gt,
    )
    from Simulation_Analysis.utils.tool import (
        calc_distance_m,
        calc_elevation_angle_deg,
    )
    from Simulation_Analysis.models.antenna_model import AntennaModel
    from Simulation_Analysis.entities.transmit_beam import TransmitBeam
    from Simulation_Analysis.entities.receive_beam import ReceiveBeam
    from Simulation_Analysis.entities.leo_satellite import LEOSatellite
    from Simulation_Analysis.entities.geo_satellite import GEOSatellite
    from Simulation_Analysis.entities.flying_terminal import FlyingTerminal
    from Simulation_Analysis.entities.fixed_terminal import FixedTerminal
    # todo start: TTC 测控站节点 - 导入实体类
    from Simulation_Analysis.entities.ttc_station import TTCStation
    # todo end: TTC 测控站节点 - 导入实体类
    from Simulation_Analysis.entities.ground_station import GroundStation


class ScenarioHelper(object):
    """
    场景管理与流程辅助类。

    类功能说明：
        1. 持有场景中的 LEO/GEO/飞行终端/固定终端/地面站对象；
        2. 维护当前仿真步号、当前时刻、记录容器等状态；
        3. 提供按节点类型拆分的初始化方法与位置更新方法；
        4. 组织 access_selection.py 的选星调用，并将结果写回终端与卫星；
        5. 组织默认波束分配与下行 SNR 计算；
        6. 记录每个时刻的终端状态结果。

    说明：
        - 当前版本由 analysis_main.py 显式调用；
        - 不提供 run() / run_one_step() 等总控方法；
        - 当前默认波束规则仅用于第一版流程占位，后续可替换。
    """

    def __init__(self, config_module: Any) -> None:
        """
        初始化 ScenarioHelper 对象。

        输入参数：
            config_module : Any
                配置模块对象或配置引用。
                数据格式示例：
                1. 直接传入 config 模块；
                2. 传入一个具有配置属性的对象；
                3. 传入一个拥有若干 build_xxx_configs() 方法的对象。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 保存配置引用；
            2. 尝试从配置中读取基础时间参数；
            3. 初始化全部场景对象映射；
            4. 初始化仿真状态字段和记录容器。

        当前类属性说明：
            self.config_module
                含义：配置模块对象。
                数据格式示例：<module 'config'> 或自定义配置对象。

            self.simulation_start_time
                含义：仿真开始时间，UTCG 格式字符串。
                数据格式示例："06 Feb 2026 00:00:00.000"。

            self.simulation_end_time
                含义：仿真结束时间，UTCG 格式字符串。
                数据格式示例："06 Feb 2026 00:16:40.000"。

            self.simulation_duration_s
                含义：由 simulation_end_time - simulation_start_time 计算得到的仿真总时长，单位秒。
                数据格式示例：3600、600.0。

            self.time_step_s
                含义：仿真步长，单位秒。
                数据格式示例：1、1.0。

            self.current_step_index
                含义：当前仿真步号。
                数据格式示例：0、1、2。

            self.current_time
                含义：当前仿真时刻，以仿真开始时刻为 0 的数值秒。
                数据格式示例：0、12.0。

            self.is_initialized
                含义：仿真状态是否已初始化。
                数据格式示例：False、True。

            self.enable_doppler_calculation
                含义：是否启用终端四类卫星链路的多普勒频移计算。
                数据格式示例：False、True。

            self.leo_satellite_map
                含义：LEO 卫星映射表。
                数据格式示例：{"LEO_Polar_0_0": <LEOSatellite对象>, "LEO_Polar_0_1": <LEOSatellite对象>}。

            self.geo_satellite_map
                含义：GEO 卫星映射表。
                数据格式示例：{"GEO_0": <GEOSatellite对象>}。

            self.flying_terminal_map
                含义：飞行终端映射表。
                数据格式示例：{"Flying_Terminal_0": <FlyingTerminal对象>}。

            self.fixed_terminal_map
                含义：固定终端映射表。
                数据格式示例：{"Fixed_Terminal_0": <FixedTerminal对象>}。

            self.ground_station_map
                含义：地面站映射表。
                数据格式示例：{"GroundStation_3_0": <GroundStation对象>}。

            self.simulation_records
                含义：仿真结果记录列表。
                数据格式示例：[
                    {
                        "step_index": 0,
                        "current_time": 0,
                        "flying_terminals": {...},
                        "fixed_terminals": {...},
                    }
                ]
        """
        if config_module is None:
            raise ValueError("config_module cannot be None.")

        # 配置引用。
        self.config_module = config_module

        # 基础时间配置。当前采用“尽量兼容多种配置命名”的读取方式。
        self.simulation_start_time = self._get_config_value(
            candidate_names=[
                "simulation_start_time",
            ],
            default=None,
        )
        self.simulation_end_time = self._get_config_value(
            candidate_names=[
                "simulation_end_time",
            ],
            default=None,
        )
        self.time_step_s = self._get_config_value(
            candidate_names=[
                "time_step_s",
            ],
            default=1.0,
        )

        # todo start: 多普勒频移计算 - 阶段5读取功能开关
        # 配置项将在后续阶段加入；当前缺省关闭，确保不影响已有仿真流程。
        self.enable_doppler_calculation = self._get_config_value(
            candidate_names=["enable_doppler_calculation"],
            default=False,
        )
        if not isinstance(self.enable_doppler_calculation, bool):
            raise TypeError("enable_doppler_calculation must be bool.")
        # todo end: 多普勒频移计算 - 阶段5读取功能开关

        self.simulation_start_datetime = self._parse_utcg_time(
            self.simulation_start_time,
            "simulation_start_time",
        )
        self.simulation_end_datetime = self._parse_utcg_time(
            self.simulation_end_time,
            "simulation_end_time",
        )
        self.simulation_duration_s = (
                self.simulation_end_datetime - self.simulation_start_datetime
        ).total_seconds()
        if self.simulation_duration_s < 0.0:
            raise ValueError("simulation_end_time must be greater than or equal to simulation_start_time.")

        # todo start: 剩余服务时长切换 - 生成静态服务时长兜底值
        # 作用：使用已计算出的仿真总时长，生成大于本轮仿真时长的剩余服务时间兜底值。
        static_remaining_service_time_margin_s = getattr(
            self.config_module,
            "static_remaining_service_time_margin_s",
            1000.0,
        )
        self.static_remaining_service_time_s = (
                self.simulation_duration_s
                + float(static_remaining_service_time_margin_s)
        )
        # todo end: 剩余服务时长切换 - 生成静态服务时长兜底值

        # 当前仿真状态。
        self.current_step_index = 0
        self.current_time = 0
        self.is_initialized = False

        # 场景对象容器。key 为对象 ID，value 为对象实例。
        self.leo_satellite_map = {}   # type: Dict[str, LEOSatellite]
        self.geo_satellite_map = {}   # type: Dict[str, GEOSatellite]
        self.flying_terminal_map = {}  # type: Dict[str, FlyingTerminal]
        self.fixed_terminal_map = {}   # type: Dict[str, FixedTerminal]
        # todo start: TTC 测控站节点 - 独立节点映射
        # key 示例："TTC_Station_0"；value 示例：TTCStation 对象。
        self.ttc_station_map = {}      # type: Dict[str, TTCStation]
        # todo end: TTC 测控站节点 - 独立节点映射
        self.ground_station_map = {}   # type: Dict[str, GroundStation]

        # 仿真记录容器。
        self.simulation_records = []  # type: List[Dict[str, Any]]

        # todo start: 接入切换日志输出 - 初始化日志文件
        # 作用：每轮仿真重建同一个接入切换日志文件，避免历次运行的文件累积。
        access_handover_log_dir = (
            Path(__file__).resolve().parents[2]
            / "Output_Files"
            / "Access_Handover_Log"
        )
        self.access_handover_log_path = (
            access_handover_log_dir
            / "access_handover_log.txt"
        )
        self._prepare_access_handover_log_file()
        # todo end: 接入切换日志输出 - 初始化日志文件

    def initialize_simulation_state(self) -> None:
        """
        初始化或重置仿真状态字段，不负责创建节点对象。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 将 current_step_index 重置为 0；
            2. 将 current_time 重置为 0；
            3. 清空 simulation_records；
            4. 将 is_initialized 设为 True。

        数据格式示例：
            调用前：
                self.current_step_index = 10
                self.current_time = 10
                self.simulation_records = [{...}, {...}]
            调用后：
                self.current_step_index = 0
                self.current_time = 0
                self.simulation_records = []
                self.is_initialized = True
        """
        self.current_step_index = 0
        self.current_time = 0
        self.simulation_records = []
        self.is_initialized = True

    # todo start: 接入切换日志输出 - 日志文件辅助方法
    # 作用：把当前控制台中的接入和切换日志同步输出到 Output_Files。
    def _prepare_access_handover_log_file(self) -> None:
        self.access_handover_log_path.parent.mkdir(parents=True, exist_ok=True)
        for old_log in self.access_handover_log_path.parent.glob("access_handover_log_*.txt"):
            if (
                re.fullmatch(r"access_handover_log_\d{8}_\d{6}\.txt", old_log.name)
                and old_log.is_file()
                and not old_log.is_symlink()
            ):
                old_log.unlink()
        with self.access_handover_log_path.open("w", encoding="utf-8") as log_file:
            log_file.write("========== 仿真接入切换日志 ==========\n")
            log_file.write(f"日志生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            log_file.write(f"日志文件：{self.access_handover_log_path.name}\n")
            # todo start: 接入切换日志输出 - 写入策略参数
            # 作用：在日志开头记录本次接入策略和门限，便于后续对比不同配置的仿真结果。
            handover_policy = getattr(analysis_config, "handover_policy", "max_elevation")
            policy_params_map = getattr(analysis_config, "handover_policy_params", {})
            if not isinstance(policy_params_map, dict):
                policy_params_map = {}
            policy_params = policy_params_map.get(handover_policy, {})
            if not isinstance(policy_params, dict):
                policy_params = {}

            if handover_policy == "remaining_service_time":
                log_file.write("接入策略：剩余服务时长\n")
                log_file.write(
                    "切换门限：{} s\n".format(
                        policy_params.get("remaining_service_time_threshold_s", "未配置")
                    )
                )
            else:
                log_file.write("接入策略：仰角\n")
                log_file.write(
                    "切换门限：{} deg\n".format(
                        getattr(analysis_config, "min_elevation_deg", "未配置")
                    )
                )
            # todo end: 接入切换日志输出 - 写入策略参数
            log_file.write("\n")

    def _print_and_record_access_handover_log(self, message: Any) -> None:
        log_text = str(message)
        print(log_text)
        self.access_handover_log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.access_handover_log_path.open("a", encoding="utf-8") as log_file:
            log_file.write(log_text + "\n")

    def _record_access_handover_log_only(self, message: Any) -> None:
        log_text = str(message)
        self.access_handover_log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.access_handover_log_path.open("a", encoding="utf-8") as log_file:
            log_file.write(log_text + "\n")
    # todo end: 接入切换日志输出 - 日志文件辅助方法

    def _parse_utcg_time(self, value: Any, value_name: str) -> datetime:
        """
        将 UTCG 格式时间字符串解析为 datetime 对象。

        输入参数：
            value : Any
                UTCG 格式时间字符串。
                数据格式示例："06 Feb 2026 00:00:00.000"。

            value_name : str
                参数名称，用于构造错误提示。
                数据格式示例："simulation_start_time"。

        输出参数：
            无。

        返回值：
            datetime
                解析得到的 datetime 对象。
                数据格式示例：datetime(2026, 2, 6, 0, 0, 0)。

        功能说明：
            - 解析 analysis_config.py 中的 UTCG 起止时间；
            - 支持末尾可选的 "UTCG" 标识；
            - 不依赖操作系统区域设置，避免 "%b" 在非英文系统区域下解析英文月份失败。

        实现思路 / 实现流程：
            1. 校验输入为非空字符串；
            2. 按空格拆分日期、英文月份、年份和时分秒；
            3. 通过固定英文月份映射得到月份序号；
            4. 解析秒的小数部分并补齐到微秒；
            5. 构造并返回 datetime 对象。
        """
        if not isinstance(value, str) or not value.strip():
            raise ValueError("{} must be a non-empty UTCG time string.".format(value_name))

        parts = value.strip().split()
        if len(parts) == 5 and parts[4].upper() == "UTCG":
            parts = parts[:4]
        if len(parts) != 4:
            raise ValueError(
                "{} must use UTCG format like '06 Feb 2026 00:00:00.000'.".format(value_name)
            )

        month_map = {
            "jan": 1,
            "feb": 2,
            "mar": 3,
            "apr": 4,
            "may": 5,
            "jun": 6,
            "jul": 7,
            "aug": 8,
            "sep": 9,
            "oct": 10,
            "nov": 11,
            "dec": 12,
        }

        day_text, month_text, year_text, time_text = parts
        month = month_map.get(month_text.lower())
        if month is None:
            raise ValueError("{} contains unsupported month: '{}'.".format(value_name, month_text))

        try:
            day = int(day_text)
            year = int(year_text)
            hour_text, minute_text, second_text = time_text.split(":")
            hour = int(hour_text)
            minute = int(minute_text)

            if "." in second_text:
                second_integer_text, fractional_second_text = second_text.split(".", 1)
            else:
                second_integer_text = second_text
                fractional_second_text = "0"

            second = int(second_integer_text)
            microsecond = int((fractional_second_text + "000000")[:6])
            return datetime(year, month, day, hour, minute, second, microsecond)
        except ValueError as exc:
            raise ValueError(
                "{} must use UTCG format like '06 Feb 2026 00:00:00.000'.".format(value_name)
            ) from exc

    def advance_simulation_time(self) -> None:
        """
        推进内部仿真时间状态。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 当前步号加 1；
            2. 当前版本兼容两种 current_time 类型：
               - 若为 datetime，则加 timedelta(seconds=time_step_s)；
               - 若为数值秒，则直接加 time_step_s。

        数据格式示例：
            示例1：
                current_step_index = 0 -> 1
                current_time = 0 -> 1

            示例2：
                current_time = datetime(2026, 3, 21, 8, 0, 0)
                -> datetime(2026, 3, 21, 8, 0, 1)
        """
        self.current_step_index += 1

        if isinstance(self.current_time, datetime):
            self.current_time = self.current_time + timedelta(seconds=float(self.time_step_s))
            return

        if self._is_real_number(self.current_time) and self._is_real_number(self.time_step_s):
            self.current_time = self.current_time + self.time_step_s
            return

        raise TypeError(
            "Unsupported current_time type. "
            "Current version only supports numeric seconds or datetime for advance_simulation_time()."
        )

    def initialize_leo_satellites(self) -> None:
        """
        根据配置创建全部 LEO 卫星对象，并加入 leo_satellite_map。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 优先尝试从 config_module 中读取 build_leo_satellite_configs() 返回的原始配置列表；
            2. 若不存在 builder，则继续兼容直接提供的对象列表或配置列表；
            3. 若列表元素已经是 LEOSatellite 对象，则直接使用；
            4. 若列表元素为 dict，则先执行必要的 Tx/Rx 波束对象装配，再构造 LEOSatellite 对象；
            5. 使用 satellite_id 作为 key 写入 leo_satellite_map。

        配置数据格式示例：
            1. 直接对象列表：
                config_module.leo_satellites = [leo_obj_0, leo_obj_1]

            2. 字典配置列表：
                config_module.leo_satellite_configs = [
                    {
                        "satellite_id": "LEO_Polar_0_0",
                        "system_id": "XW",
                        "leo_subtype": "Polar",
                        "position": {
                            "coordinate_type": "llh",
                            "longitude_deg": 120.0,
                            "latitude_deg": 30.0,
                            "altitude_m": 550000.0,
                        },
                        "velocity": {"vx_m_s": 0.0, "vy_m_s": 0.0, "vz_m_s": 0.0},
                        "tx_beam_id_map": {},
                        "rx_beam_id_map": {},
                        "served_terminal_ids": [],
                        "is_active": True,
                    }
                ]
        """
        # _get_entity_specs的作用就是调用"analysis_config.py"中的函数"build_leo_satellite_configs"
        specs = self._get_entity_specs(
            list_attribute_names=[
                # "leo_satellite_configs",
                # "LEO_SATELLITE_CONFIGS",
                # "leo_satellites",
                # "LEO_SATELLITES",
                # "leo_satellite_list",
                # "LEO_SATELLITE_LIST",
            ],
            builder_names=[
                "build_leo_satellite_configs",
                # "get_leo_satellite_configs",
                # "build_leo_satellites",
                # "get_leo_satellites",
            ],
        )

        # specs是一个列表，每个元素都是一个LEOSatellite对象的配置字典，但是其中的天线和波束当前还是配置字典，不是真正的类对象
        self.leo_satellite_map = self._build_entity_map(
            entity_specs=specs,
            entity_class=LEOSatellite,
            id_attribute_name="satellite_id",
            entity_name="LEO satellite",
        )


    def initialize_geo_satellites(self) -> None:
        """
        根据配置创建全部 GEO 卫星对象，并加入 geo_satellite_map。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 优先从配置中读取 build_geo_satellite_configs() 返回的原始配置列表；
            2. 支持对象实例或 dict 两种输入形式；
            3. 若输入为原始 dict，则先完成 tx_beam_id_map / rx_beam_id_map 等字段的对象装配；
            4. 使用 satellite_id 建立映射。

        配置数据格式示例：
            config_module.geo_satellite_configs = [
                {
                    "satellite_id": "GEO_0_0",
                    "system_id": "REL",
                    "geo_subtype": "geo",
                    "position": {
                        "coordinate_type": "llh",
                        "longitude_deg": 110.0,
                        "latitude_deg": 0.0,
                        "altitude_m": 35786000.0,
                    },
                    "velocity": {"vx_m_s": 0.0, "vy_m_s": 0.0, "vz_m_s": 0.0},
                    "tx_beam_id_map": {},
                    "rx_beam_id_map": {},
                    "served_terminal_ids": [],
                    "is_active": True,
                }
            ]
        """
        specs = self._get_entity_specs(
            list_attribute_names=[
                # "geo_satellite_configs",
                # "GEO_SATELLITE_CONFIGS",
                # "geo_satellites",
                # "GEO_SATELLITES",
                # "geo_satellite_list",
                # "GEO_SATELLITE_LIST",
            ],
            builder_names=[
                "build_geo_satellite_configs",
                # "get_geo_satellite_configs",
                # "build_geo_satellites",
                # "get_geo_satellites",
            ],
        )
        self.geo_satellite_map = self._build_entity_map(
            entity_specs=specs,
            entity_class=GEOSatellite,
            id_attribute_name="satellite_id",
            entity_name="GEO satellite",
        )

    def configure_satellite_beam_frequencies(
            self,
            uplink_frequency_hz: float = 1.0,
            downlink_frequency_hz: float = 1.0,
    ) -> None:
        """
        配置全部卫星 Tx/Rx 波束的载波频率。

        输入参数：
            uplink_frequency_hz : float
                上行载波频率，单位 Hz。
                数据格式示例：29e9。

            downlink_frequency_hz : float
                下行载波频率，单位 Hz。
                数据格式示例：19e9。

        输出参数：
            无。

        返回值：
            None

        功能说明：
            - 对发射波束写入 downlink_frequency_hz；
            - 对接收波束写入 uplink_frequency_hz。

        实现思路：
            - 分别遍历每颗卫星的 get_all_tx_beams() 和 get_all_rx_beams()；
            - 只改对应方向的频率字段，不再使用旧逻辑波束。
        """
        # if not self._is_real_number(uplink_frequency_hz) or float(uplink_frequency_hz) <= 0.0:
        #     raise ValueError("uplink_frequency_hz must be a positive real number.")
        # if not self._is_real_number(downlink_frequency_hz) or float(downlink_frequency_hz) <= 0.0:
        #     raise ValueError("downlink_frequency_hz must be a positive real number.")

        uplink_frequency_hz = float(uplink_frequency_hz)
        downlink_frequency_hz = float(downlink_frequency_hz)

        for satellite_map in (self.leo_satellite_map, self.geo_satellite_map):

            for satellite in satellite_map.values():

                for beam in satellite.get_all_tx_beams():
                    beam.downlink_frequency_hz = downlink_frequency_hz

                for beam in satellite.get_all_rx_beams():
                    beam.uplink_frequency_hz = uplink_frequency_hz

    def reset_remaining_allocatable_bandwidth_for_all_beams(self) -> None:
        """
        重置全部卫星 Tx/Rx 波束的剩余可分配带宽。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        功能说明：
            - 遍历全部 LEO/GEO 卫星；
            - 遍历每颗卫星的全部发射波束和接收波束；
            - 将每个波束的 remaining_allocatable_bandwidth_hz 恢复为总带宽。

        实现思路：
            - 使用 self.leo_satellite_map 和 self.geo_satellite_map 获取全部卫星；
            - 对每颗卫星分别调用 get_all_tx_beams() 和 get_all_rx_beams()；
            - 对每个波束调用 reset_remaining_allocatable_bandwidth()。
        """
        for satellite_map in (self.leo_satellite_map, self.geo_satellite_map):
            for satellite in satellite_map.values():
                for beam in satellite.get_all_tx_beams():
                    beam.reset_remaining_allocatable_bandwidth()

                for beam in satellite.get_all_rx_beams():
                    beam.reset_remaining_allocatable_bandwidth()

    # todo 7_15 修改开始
    def initialize_bandwidth_allocation_results_for_all_terminals(self) -> None:
        """
        初始化全部终端当前仿真步的带宽分配结果。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        功能说明：
            - 遍历全部飞行终端、固定终端和测控站；
            - 遍历四类链路；
            - 根据终端所需信息速率写入当前仿真步的初始分配结果。

        实现思路：
            - 若 required_rate_bps == 0.0，则该链路无需占用波束带宽，
              写入 allocated_bandwidth_hz = 0.0、failure_reason = None，
              selected_modulation = None、selected_coding = None、
              selected_information_rate_bps = 0.0、selected_eb_n0_db = None 和
              selected_demodulation_threshold_db = None；
            - 若 required_rate_bps > 0.0，则先写入默认失败结果，
              后续真正参与波束竞争并成功分配时再覆盖该结果。
            - link_type 格式示例："service_downlink"；
            - allocated_bandwidth_hz 格式示例：0.0 或 None；
            - failure_reason 格式示例："no_serving_satellite_or_beam" 或 None；
            - selected_modulation 格式示例："QPSK" 或 None；
            - selected_coding 格式示例："1/2" 或 None。
            - selected_information_rate_bps 格式示例：64000.0 或 None；
            - selected_eb_n0_db 格式示例：8.5 或 None。
            - selected_demodulation_threshold_db 格式示例：3.0 或 None。
        """
        # todo start: TTC 测控站带宽分配 - 初始化测控站带宽结果
        # 作用：测控站复用固定终端的四类链路需求和分配结果初始化逻辑。
        bandwidth_terminal_maps = (
            self.flying_terminal_map,
            self.fixed_terminal_map,
            self.ttc_station_map,
        )
        # todo end: TTC 测控站带宽分配 - 初始化测控站带宽结果

        for terminal_map in bandwidth_terminal_maps:
            for terminal in terminal_map.values():
                for link_type in bandwidth_allocation.LINK_STAGE_ORDER:
                    required_rate_bps = float(terminal.get_required_rate_bps(link_type))
                    terminal.set_selected_information_rate_bps(link_type, None)
                    terminal.set_selected_eb_n0_db(link_type, None)
                    # todo 7_24 新增：每个仿真步先清空上一时刻的解调门限。
                    terminal.set_selected_demodulation_threshold_db(link_type, None)

                    if required_rate_bps == 0.0:
                        terminal.set_allocated_bandwidth_hz(link_type, 0.0)
                        terminal.set_bandwidth_allocation_failure_reason(link_type, None)
                        # todo 7_16 修改开始
                        terminal.set_selected_modulation(link_type, None)
                        terminal.set_selected_coding(link_type, None)
                        terminal.set_selected_information_rate_bps(link_type, 0.0)
                        # todo 7_16 修改结束
                    else:
                        terminal.set_allocated_bandwidth_hz(link_type, None)
                        terminal.set_bandwidth_allocation_failure_reason(
                            link_type,
                            bandwidth_allocation.NO_SERVING_SATELLITE_OR_BEAM,
                        )
                        terminal.set_selected_modulation(link_type, None)
                        terminal.set_selected_coding(link_type, None)
    # todo 7_15 修改结束

    def allocate_bandwidth_for_link_type(
            self,
            link_type: str,
            table_cache: Dict[str, Dict[str, List[Dict[str, Any]]]],
    ) -> None:
        """
        为指定链路类型执行当前仿真步的带宽分配。

        输入参数：
            link_type: str
                链路类型。格式示例："service_downlink"。
            table_cache: dict
                系统链路参数表缓存。格式示例：
                {
                    "XW": {
                        "service_downlink": [
                            {"required_bandwidth_hz": 100000.0}
                        ]
                    }
                }。

        输出参数：
            无。

        返回值：
            None

        功能说明：
            - 按指定链路类型遍历全部 LEO/GEO 卫星的 Tx 或 Rx 波束；
            - 按波束 served_terminal_ids 顺序处理终端，实现当前版本的带宽竞争顺序；
            - 调用对应系统的带宽分配策略函数完成单终端单链路分配。

        实现思路：
            - 根据 link_type 确定遍历 TxBeam 或 RxBeam、筛选 service 或 signaling 波束；
            - 跳过 served_terminal_ids 为空的波束；
            - 读取终端对象、终端当前服务波束 ID、终端当前服务卫星 ID 和卫星 system_id；
            - 仅当终端服务关系与当前遍历到的卫星/波束一致时，调用带宽分配策略函数。
        """
        link_runtime_config = {
            "service_downlink": {
                "beam_getter_name": "get_all_tx_beams",
                "beam_type": "service",
                "terminal_beam_getter_name": "get_serving_downlink_tx_beam_id",
            },
            "service_uplink": {
                "beam_getter_name": "get_all_rx_beams",
                "beam_type": "service",
                "terminal_beam_getter_name": "get_serving_uplink_rx_beam_id",
            },
            "signaling_downlink": {
                "beam_getter_name": "get_all_tx_beams",
                "beam_type": "signaling",
                "terminal_beam_getter_name": "get_serving_downlink_signaling_tx_beam_id",
            },
            "signaling_uplink": {
                "beam_getter_name": "get_all_rx_beams",
                "beam_type": "signaling",
                "terminal_beam_getter_name": "get_serving_uplink_signaling_rx_beam_id",
            },
        }[link_type]

        beam_getter_name = link_runtime_config["beam_getter_name"]
        target_beam_type = link_runtime_config["beam_type"]
        terminal_beam_getter_name = link_runtime_config["terminal_beam_getter_name"]

        # todo start: 带宽分配节点优先级
        # 作用：读取同一波束内的节点类型优先级；数值越小，带宽分配越靠前。
        terminal_type_priority_map = getattr(
            self.config_module,
            "bandwidth_allocation_priority_by_terminal_type",
            None,
        )
        if not isinstance(terminal_type_priority_map, dict):
            raise ValueError(
                "bandwidth_allocation_priority_by_terminal_type must be a dict."
            )
        # todo end: 带宽分配节点优先级

        for satellite_map in (self.leo_satellite_map, self.geo_satellite_map):
            for satellite in satellite_map.values():
                beam_getter = getattr(satellite, beam_getter_name)

                for beam in beam_getter():
                    if getattr(beam, "beam_type", None) != target_beam_type:
                        continue

                    served_terminal_ids = getattr(beam, "served_terminal_ids", [])
                    if not served_terminal_ids:
                        continue

                    # todo start: 带宽分配节点优先级
                    # 作用：仅对本次分配生成排序副本，不修改波束服务终端列表本身。
                    # sorted() 为稳定排序，同级节点保持 served_terminal_ids 中的原有顺序。
                    ordered_terminal_ids = sorted(
                        list(served_terminal_ids),
                        key=lambda terminal_id: terminal_type_priority_map[
                            self._infer_terminal_type(
                                self.get_terminal_by_id(terminal_id)
                            )
                        ],
                    )
                    # todo end: 带宽分配节点优先级

                    for terminal_id in ordered_terminal_ids:
                        terminal = self.get_terminal_by_id(terminal_id)
                        terminal_beam_getter = getattr(terminal, terminal_beam_getter_name)
                        serving_beam_id = terminal_beam_getter()

                        # 确认终端侧和波束侧服务关系一致，否则直接跳过这个终端
                        if serving_beam_id != getattr(beam, "beam_id", None):
                            continue

                        # 确认终端侧和卫星侧服务关系一致，否则直接跳过这个终端
                        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
                        satellite_id = getattr(satellite, "satellite_id", None)
                        if serving_satellite_id != satellite_id:
                            continue

                        system_id = satellite.get_system_id()
                        allocator = bandwidth_allocation.get_system_bandwidth_allocator(system_id)
                        allocator(
                            terminal=terminal,
                            beam=beam,
                            system_id=system_id,
                            link_type=link_type,
                            table_cache=table_cache,
                        )

    def get_enabled_system_ids_for_bandwidth_allocation(self) -> set:
        """
        获取当前仿真中已启用、需要参与带宽分配表文件校验的系统 ID 集合。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            set
                当前已初始化卫星对象中出现过的系统 ID 集合。
                数据格式示例：{"XW", "WB1"}。

        功能说明：
            - 根据已初始化的 LEO/GEO 卫星对象判断系统是否启用；
            - 若某系统在 config 中卫星数量为 0，则初始化后不会出现在卫星 map 中，
              因此该系统不会被加入返回集合；
            - 返回结果会传给带宽表加载函数，用于决定哪些系统的 .xls 文件必须存在。

        实现思路 / 实现流程：
            1. 遍历 leo_satellite_map 和 geo_satellite_map；
            2. 对每颗卫星读取 get_system_id()；
            3. 将非 None 的 system_id 加入集合；
            4. 返回去重后的集合。
        """
        enabled_system_ids = set()

        for satellite_map in (self.leo_satellite_map, self.geo_satellite_map):
            for satellite in satellite_map.values():
                system_id = satellite.get_system_id()
                if system_id is not None:
                    enabled_system_ids.add(system_id)

        return enabled_system_ids

    def get_required_link_types_for_bandwidth_allocation(self) -> set:
        """
        获取当前仿真中存在非零信息速率需求、需要校验 sheet 的链路类型集合。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            set
                当前飞行终端、固定终端和测控站中 required_rate_bps > 0 的链路类型集合。
                数据格式示例：{"service_downlink", "signaling_uplink"}。

        功能说明：
            - 根据终端 bandwidth_demand_map 判断哪些链路类型真正需要查表分配；
            - 若某类链路在全部终端上的 required_rate_bps 均为 0，则该链路不加入返回集合；
            - 返回结果会传给带宽表加载函数，用于决定哪些 sheet 必须存在并具备标准表头。

        实现思路 / 实现流程：
            1. 遍历 flying_terminal_map、fixed_terminal_map 和 ttc_station_map；
            2. 对每个终端遍历 bandwidth_allocation.LINK_STAGE_ORDER 中的四类链路；
            3. 读取 terminal.get_required_rate_bps(link_type)；
            4. 若需求速率大于 0，则将 link_type 加入集合；
            5. 返回去重后的集合。
        """
        required_link_types = set()

        # todo start: TTC 测控站带宽分配 - 收集测控站非零链路需求
        # 作用：让仅由测控站提出的非零链路需求也能触发对应参数表加载。
        bandwidth_terminal_maps = (
            self.flying_terminal_map,
            self.fixed_terminal_map,
            self.ttc_station_map,
        )
        # todo end: TTC 测控站带宽分配 - 收集测控站非零链路需求

        for terminal_map in bandwidth_terminal_maps:
            for terminal in terminal_map.values():
                for link_type in bandwidth_allocation.LINK_STAGE_ORDER:
                    required_rate_bps = float(terminal.get_required_rate_bps(link_type))
                    if required_rate_bps > 0.0:
                        required_link_types.add(link_type)

        return required_link_types


    def allocate_bandwidth_for_all_terminals(self) -> None:
        """
        为全部终端执行当前仿真步的带宽分配。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        功能说明：
            - 重置全部卫星波束的当前剩余可分配带宽；
            - 初始化全部飞行终端、固定终端和测控站的当前步带宽分配结果；
            - 根据当前已初始化的卫星对象获取启用系统集合；
            - 根据当前终端带宽需求获取非零速率链路集合；
            - 加载或复用系统链路参数表缓存；
            - 按 bandwidth_allocation.LINK_STAGE_ORDER 逐类执行带宽分配。

        实现思路：
            - 先调用 reset_remaining_allocatable_bandwidth_for_all_beams()；
            - 再调用 initialize_bandwidth_allocation_results_for_all_terminals()；
            - 调用 get_enabled_system_ids_for_bandwidth_allocation() 确定哪些系统需要 xls 文件；
            - 调用 get_required_link_types_for_bandwidth_allocation() 确定哪些链路需要 sheet；
            - 通过 bandwidth_allocation.load_system_link_parameter_tables(...) 获取表格缓存；
            - 对每个 link_type 调用 allocate_bandwidth_for_link_type(link_type, table_cache)。
            - link_type 格式示例："service_downlink"；
            - table_cache 格式示例：{"XW": {"service_downlink": [{"required_bandwidth_hz": 100000.0}]}}。
        """
        self.reset_remaining_allocatable_bandwidth_for_all_beams()
        self.initialize_bandwidth_allocation_results_for_all_terminals()

        project_root = Path(__file__).resolve().parents[2]
        enabled_system_ids = self.get_enabled_system_ids_for_bandwidth_allocation()
        required_link_types = self.get_required_link_types_for_bandwidth_allocation()
        table_cache = bandwidth_allocation.load_system_link_parameter_tables(
            project_root=project_root,
            required_system_ids=enabled_system_ids,
            required_link_types=required_link_types,
        )

        for link_type in bandwidth_allocation.LINK_STAGE_ORDER:
            self.allocate_bandwidth_for_link_type(link_type, table_cache)

    def initialize_flying_terminals(self) -> None:
        """
        根据配置创建全部飞行终端对象，并加入 flying_terminal_map。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 从配置读取 FlyingTerminal 对象列表或配置列表；
            2. 支持对象实例或 dict 两种输入形式；
            3. 使用 terminal_id 建立映射。

        配置数据格式示例：
            config_module.flying_terminal_configs = [
                {
                    "terminal_id": "Flying_Terminal_0",
                    "position": {
                        "coordinate_type": "llh",
                        "longitude_deg": 121.0,
                        "latitude_deg": 31.0,
                        "altitude_m": 10000.0,
                    },
                    "velocity": {"vx_m_s": 200.0, "vy_m_s": 0.0, "vz_m_s": 0.0},
                    "attitude": {"yaw_deg": 0.0, "pitch_deg": 0.0, "roll_deg": 0.0},
                    "current_time": 0,
                    "serving_satellite_id": None,
                    "serving_downlink_tx_beam_id": None,
                    "serving_uplink_rx_beam_id": None,
                    "candidate_satellite_ids": [],
                    "current_elevation_deg": None,
                    "current_distance_m": None,
                    "current_downlink_snr_db": None,
                    "tx_power_dbw": 0.0,
                    "antenna_set_config_list": [
                        {
                            "tx_antenna_model_config": {...},
                            "rx_antenna_model_config": {...},
                        },
                        {
                            "tx_antenna_model_config": {...},
                            "rx_antenna_model_config": {...},
                        },
                        {
                            "tx_antenna_model_config": {...},
                            "rx_antenna_model_config": {...},
                        },
                    ],
                    "noise_temperature_k": 290.0,
                    "is_active": True,
                }
            ]
        """
        specs = self._get_entity_specs(
            list_attribute_names=[
                # "flying_terminal_configs",
                # "FLYING_TERMINAL_CONFIGS",
                # "flying_terminals",
                # "FLYING_TERMINALS",
                # "flying_terminal_list",
                # "FLYING_TERMINAL_LIST",
            ],
            builder_names=[
                "build_flying_terminal_configs",
                # "get_flying_terminal_configs",
                # "build_flying_terminals",
                # "get_flying_terminals",
            ],
        )
        self.flying_terminal_map = self._build_entity_map(
            entity_specs=specs,
            entity_class=FlyingTerminal,
            id_attribute_name="terminal_id",
            entity_name="flying terminal",
        )

    def initialize_fixed_terminals(self) -> None:
        """
        根据配置创建全部固定终端对象，并加入 fixed_terminal_map。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 从配置读取 FixedTerminal 对象列表或配置列表；
            2. 支持对象实例或 dict 两种输入形式；
            3. 使用 terminal_id 建立映射。

        配置数据格式示例：
            config_module.fixed_terminal_configs = [
                {
                    "terminal_id": "Fixed_Terminal_0",
                    "position": {
                        "coordinate_type": "llh",
                        "longitude_deg": 116.4,
                        "latitude_deg": 39.9,
                        "altitude_m": 50.0,
                    },
                    "attitude": {"yaw_deg": 0.0, "pitch_deg": 0.0, "roll_deg": 0.0},
                    "current_time": 0,
                    "serving_satellite_id": None,
                    "serving_downlink_tx_beam_id": None,
                    "serving_uplink_rx_beam_id": None,
                    "candidate_satellite_ids": [],
                    "current_elevation_deg": None,
                    "current_distance_m": None,
                    "current_downlink_snr_db": None,
                    "tx_power_dbw": 0.0,
                    "antenna_set_config_list": [
                        {
                            "tx_antenna_model_config": {...},
                            "rx_antenna_model_config": {...},
                        },
                        {
                            "tx_antenna_model_config": {...},
                            "rx_antenna_model_config": {...},
                        },
                        {
                            "tx_antenna_model_config": {...},
                            "rx_antenna_model_config": {...},
                        },
                    ],
                    "noise_temperature_k": 290.0,
                    "is_active": True,
                }
            ]
        """
        specs = self._get_entity_specs(
            list_attribute_names=[
                # "fixed_terminal_configs",
                # "FIXED_TERMINAL_CONFIGS",
                # "fixed_terminals",
                # "FIXED_TERMINALS",
                # "fixed_terminal_list",
                # "FIXED_TERMINAL_LIST",
            ],
            builder_names=[
                "build_fixed_terminal_configs",
                # "get_fixed_terminal_configs",
                # "build_fixed_terminals",
                # "get_fixed_terminals",
            ],
        )
        self.fixed_terminal_map = self._build_entity_map(
            entity_specs=specs,
            entity_class=FixedTerminal,
            id_attribute_name="terminal_id",
            entity_name="fixed terminal",
        )

    # todo start: TTC 测控站节点 - 配置装配与实体创建
    def initialize_ttc_stations(self) -> None:
        """
        根据分析配置创建全部测控站对象，并加入独立的 ttc_station_map。

        输入参数：
            无。
            格式示例：无。

        输出参数：
            无。
            格式示例：无。

        返回值：
            None
                格式示例：None。

        功能说明：
            只完成测控站节点的创建和注册，不执行测控站的卫星接入、
            飞行终端直连、SNR 计算、波束分配或切换判断。

        实现思路 / 实现流程：
            1. 调用 config_module.build_ttc_station_configs() 读取配置列表；
            2. 将每项配置装配成 TTCStation 对象；
            3. 使用 station_id 建立独立节点映射。

        配置数据格式示例：
            [{"station_id": "TTC_Station_0", "position": {...},
              "antenna_set_config_list": [{...}]}]
        """
        specs = self._get_entity_specs(
            list_attribute_names=[],
            builder_names=["build_ttc_station_configs"],
        )
        self.ttc_station_map = self._build_entity_map(
            entity_specs=specs,
            entity_class=TTCStation,
            id_attribute_name="station_id",
            entity_name="TTC station",
        )
    # todo end: TTC 测控站节点 - 配置装配与实体创建

    def initialize_ground_stations(self) -> None:
        """
        根据配置创建全部地面站对象，并加入 ground_station_map。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 从配置读取 GroundStation 对象列表或配置列表；
            2. 支持对象实例或 dict 两种输入形式；
            3. 使用 station_id 建立映射。

        配置数据格式示例：
            config_module.ground_station_configs = [
                {
                    "station_id": "GroundStation_3_0",
                    "system_id": "XW",
                    "position": {
                        "coordinate_type": "llh",
                        "longitude_deg": 113.0,
                        "latitude_deg": 23.0,
                        "altitude_m": 20.0,
                    },
                    "attitude": {"yaw_deg": 0.0, "pitch_deg": 0.0, "roll_deg": 0.0},
                    "tx_antenna_model_config": {...},
                    "rx_antenna_model_config": {...},
                    "tx_power_dbw": 0.0,
                    "noise_temperature_k": 290.0,
                    "current_time": 0,
                    "is_active": True,
                }
            ]
        """
        specs = self._get_entity_specs(
            list_attribute_names=[
                # "ground_station_configs",
                # "GROUND_STATION_CONFIGS",
                # "ground_stations",
                # "GROUND_STATIONS",
                # "ground_station_list",
                # "GROUND_STATION_LIST",
            ],
            builder_names=[
                "build_ground_station_configs",
                # "get_ground_station_configs",
                # "build_ground_stations",
                # "get_ground_stations",
            ],
        )
        self.ground_station_map = self._build_entity_map(
            entity_specs=specs,
            entity_class=GroundStation,
            id_attribute_name="station_id",
            entity_name="ground station",
        )

    def get_leo_satellite_by_id(self, satellite_id: str) -> LEOSatellite:
        """
        根据 ID 返回 LEO 卫星对象。

        输入参数：
            satellite_id : str
                卫星 ID。
                数据格式示例："LEO_Polar_0_0"

        输出参数：
            无。

        返回值：
            LEOSatellite
                与 satellite_id 对应的 LEO 卫星对象。

        异常：
            KeyError
                当 satellite_id 不存在时抛出。
        """
        if satellite_id not in self.leo_satellite_map:
            raise KeyError("LEO satellite_id '{}' not found.".format(satellite_id))
        return self.leo_satellite_map[satellite_id]

    def get_geo_satellite_by_id(self, satellite_id: str) -> GEOSatellite:
        """
        根据 ID 返回 GEO 卫星对象。

        输入参数：
            satellite_id : str
                卫星 ID。
                数据格式示例："GEO_0"

        输出参数：
            无。

        返回值：
            GEOSatellite
                与 satellite_id 对应的 GEO 卫星对象。

        异常：
            KeyError
                当 satellite_id 不存在时抛出。
        """
        if satellite_id not in self.geo_satellite_map:
            raise KeyError("GEO satellite_id '{}' not found.".format(satellite_id))
        return self.geo_satellite_map[satellite_id]

    def get_flying_terminal_by_id(self, terminal_id: str) -> FlyingTerminal:
        """
        根据 ID 返回飞行终端对象。

        输入参数：
            terminal_id : str
                终端 ID。
                数据格式示例："Flying_Terminal_0"

        输出参数：
            无。

        返回值：
            FlyingTerminal
                与 terminal_id 对应的飞行终端对象。

        异常：
            KeyError
                当 terminal_id 不存在时抛出。
        """
        if terminal_id not in self.flying_terminal_map:
            raise KeyError("Flying terminal_id '{}' not found.".format(terminal_id))
        return self.flying_terminal_map[terminal_id]

    def get_fixed_terminal_by_id(self, terminal_id: str) -> FixedTerminal:
        """
        根据 ID 返回固定终端对象。

        输入参数：
            terminal_id : str
                终端 ID。
                数据格式示例："Fixed_Terminal_0"

        输出参数：
            无。

        返回值：
            FixedTerminal
                与 terminal_id 对应的固定终端对象。

        异常：
            KeyError
                当 terminal_id 不存在时抛出。
        """
        if terminal_id not in self.fixed_terminal_map:
            raise KeyError("Fixed terminal_id '{}' not found.".format(terminal_id))
        return self.fixed_terminal_map[terminal_id]

    # todo start: TTC 测控站节点 - 按 ID 查询节点
    def get_ttc_station_by_id(self, station_id: str) -> TTCStation:
        """
        根据测控站 ID 返回对应的测控站节点对象。

        输入参数：
            station_id : str
                测控站 ID。
                格式示例："TTC_Station_0"。

        输出参数：
            无。
            格式示例：无。

        返回值：
            TTCStation
                与 station_id 对应的测控站对象。
                格式示例：TTCStation(station_id="TTC_Station_0", ...)。

        功能和实现思路：
            从独立的 ttc_station_map 中按 ID 查询；ID 不存在时抛出 KeyError，
            不回退到现有 ground_station_map 或 fixed_terminal_map。
        """
        if station_id not in self.ttc_station_map:
            raise KeyError("TTC station_id '{}' not found.".format(station_id))
        return self.ttc_station_map[station_id]
    # todo end: TTC 测控站节点 - 按 ID 查询节点

    def get_ground_station_by_id(self, station_id: str) -> GroundStation:
        """
        根据 ID 返回地面站对象。

        输入参数：
            station_id : str
                地面站 ID。
                数据格式示例："GroundStation_3_0"

        输出参数：
            无。

        返回值：
            GroundStation
                与 station_id 对应的地面站对象。

        异常：
            KeyError
                当 station_id 不存在时抛出。
        """
        if station_id not in self.ground_station_map:
            raise KeyError("Ground station_id '{}' not found.".format(station_id))
        return self.ground_station_map[station_id]

    def get_satellite_by_id(self, satellite_id: str) -> Any:
        """
        根据 ID 返回 LEO 或 GEO 卫星对象。

        输入参数：
            satellite_id : str
                卫星 ID。
                数据格式示例："LEO_Polar_0_0"、"GEO_0"

        输出参数：
            无。

        返回值：
            Any
                LEOSatellite 或 GEOSatellite 对象。

        实现思路 / 实现流程：
            1. 先查找 leo_satellite_map；
            2. 再查找 geo_satellite_map；
            3. 若都不存在，则抛出 KeyError。
        """
        if satellite_id in self.leo_satellite_map:
            return self.leo_satellite_map[satellite_id]
        if satellite_id in self.geo_satellite_map:
            return self.geo_satellite_map[satellite_id]
        raise KeyError("Satellite_id '{}' not found in LEO/GEO maps.".format(satellite_id))

    def get_terminal_by_id(self, terminal_id: str) -> Any:
        """
        根据 ID 返回飞行终端、固定终端或测控站对象。

        输入参数：
            terminal_id : str
                终端 ID。
                数据格式示例："Flying_Terminal_0"、"Fixed_Terminal_0"、"TTC_Station_0"

        输出参数：
            无。

        返回值：
            Any
                FlyingTerminal、FixedTerminal 或 TTCStation 对象。

        实现思路 / 实现流程：
            1. 先查找 flying_terminal_map；
            2. 再查找 fixed_terminal_map；
            3. 再查找 ttc_station_map；
            4. 若都不存在，则抛出 KeyError。
        """
        if terminal_id in self.flying_terminal_map:
            return self.flying_terminal_map[terminal_id]
        if terminal_id in self.fixed_terminal_map:
            return self.fixed_terminal_map[terminal_id]
        # todo start: TTC 测控站带宽分配 - 通用终端ID查询
        # 作用：带宽分配从波束 served_terminal_ids 读取到测控站ID后，返回对应测控站对象。
        if terminal_id in self.ttc_station_map:
            return self.ttc_station_map[terminal_id]
        # todo end: TTC 测控站带宽分配 - 通用终端ID查询

        raise KeyError(
            "Terminal_id '{}' not found in flying/fixed/TTC maps.".format(terminal_id)
        )

    # def get_beam_by_satellite_and_beam_id(self, satellite_id: str, beam_id: str) -> Any:
    #     """
    #     根据卫星 ID 和波束 ID 返回 Beam 对象。
    #
    #     输入参数：
    #         satellite_id : str
    #             卫星 ID。
    #             数据格式示例："LEO_Polar_0_0"
    #
    #         beam_id : str
    #             波束 ID。
    #             数据格式示例："Beam_0"
    #
    #     输出参数：
    #         无。
    #
    #     返回值：
    #         Any
    #             目标 Beam 对象。
    #
    #     实现思路 / 实现流程：
    #         1. 先获取卫星对象；
    #         2. 再调用卫星对象的 get_beam(beam_id) 获取波束。
    #     """
    #     satellite = self.get_satellite_by_id(satellite_id)
    #     if not hasattr(satellite, "get_beam") or not callable(getattr(satellite, "get_beam")):
    #         raise AttributeError(
    #             "Satellite '{}' does not provide callable get_beam().".format(satellite_id)
    #         )
    #     return satellite.get_beam(beam_id)

    def get_tx_beam_by_satellite_and_beam_id(self, satellite_id: str, tx_beam_id: str) -> Any:
        """
        根据卫星 ID 和发射波束 ID 返回 TransmitBeam 对象。

        输入参数：
            satellite_id : str
                卫星 ID。
                数据格式示例："LEO_Polar_0_0"。

            tx_beam_id : str
                发射波束 ID。
                数据格式示例："LEO_Polar_0_0_TxBeam_0"。

        输出参数：
            无。

        返回值：
            Any
                目标 TransmitBeam 对象。
                数据格式示例：TransmitBeam(...)。

        功能说明：
            - 为波束分配、释放和下行 SNR 计算提供统一的发射波束查询入口。

        实现思路：
            - 先根据 satellite_id 获取卫星对象；
            - 再调用卫星对象的 get_tx_beam(tx_beam_id) 获取发射波束。
        """
        satellite = self.get_satellite_by_id(satellite_id)
        return satellite.get_tx_beam(tx_beam_id)

    def get_rx_beam_by_satellite_and_beam_id(self, satellite_id: str, rx_beam_id: str) -> Any:
        """
        根据卫星 ID 和接收波束 ID 返回 ReceiveBeam 对象。

        输入参数：
            satellite_id : str
                卫星 ID。
                数据格式示例："LEO_Polar_0_0"。

            rx_beam_id : str
                接收波束 ID。
                数据格式示例："LEO_Polar_0_0_RxBeam_0"。

        输出参数：
            无。

        返回值：
            Any
                目标 ReceiveBeam 对象。
                数据格式示例：ReceiveBeam(...)。

        功能说明：
            - 为波束分配、释放和后续上行 SNR 计算提供统一的接收波束查询入口。

        实现思路：
            - 先根据 satellite_id 获取卫星对象；
            - 再调用卫星对象的 get_rx_beam(rx_beam_id) 获取接收波束。
        """
        satellite = self.get_satellite_by_id(satellite_id)
        return satellite.get_rx_beam(rx_beam_id)

    def update_leo_satellite_positions(self) -> None:
        """
        遍历全部 LEO 卫星并调用其 update_position()。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 遍历 leo_satellite_map.values()；
            2. 对每颗卫星调用 update_position(self.current_time)。

        说明：
            根据当前讨论结论，位置更新方法的传参形式暂时使用 current_time。
            若后续实体类最终改为 update_position(time_step_s)，则只需在本方法中统一调整。
        """
        self._update_positions_by_map(self.leo_satellite_map)

    def update_geo_satellite_positions(self) -> None:
        """
        遍历全部 GEO 卫星并调用其 update_position()。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        说明：
            当前第一版中 GEO 卫星的 update_position() 可能暂不实现具体轨迹推进逻辑，
            这里仅保留统一调度接口。
        """
        self._update_positions_by_map(self.geo_satellite_map)

    def update_flying_terminal_positions(self) -> None:
        """
        遍历全部飞行终端并调用其 update_position()。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        说明：
            当前第一版中飞行终端位置更新逻辑可能由后续本地轨迹文件驱动，
            这里保留统一调度接口，并按当前约定传入 current_time。
            本函数从 config_module 中读取姿态偏差幅度和随机种子，并传入飞行终端对象。
            数据格式示例：
                attitude_deviation_deg = 0.1
                deviation_random_seed = 20260623
        """
        attitude_deviation_deg = getattr(self.config_module, "attitude_deviation_deg", 0.0)
        deviation_random_seed = getattr(self.config_module, "deviation_random_seed", 0)

        for terminal_obj in self.flying_terminal_map.values():
            terminal_obj.update_position(
                self.current_time,
                attitude_deviation_deg=attitude_deviation_deg,
                deviation_random_seed=deviation_random_seed,
            )

    def update_fixed_terminal_positions(self) -> None:
        """
        遍历全部固定终端并调用其 update_position()。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        说明：
            当前固定终端通常为空操作，但保留统一接口以保持调度结构一致。
        """
        self._update_positions_by_map(self.fixed_terminal_map)

    # todo start: TTC 测控站节点 - 时间步位置更新
    def update_ttc_station_positions(self) -> None:
        """
        按当前仿真时刻更新全部测控站节点的位置。

        输入参数：
            无；使用 self.current_time。
            格式示例：self.current_time = 0。

        输出参数：
            无。
            格式示例：无。

        返回值：
            None
                格式示例：None。

        功能说明：
            只调用 TTCStation.update_position() 刷新节点位置，不建立任何链路，
            也不触发接入、SNR、波束或切换计算。

        实现思路 / 实现流程：
            遍历 ttc_station_map，并复用统一的位置更新辅助方法，将
            self.current_time 传给每个测控站对象。
        """
        self._update_positions_by_map(self.ttc_station_map)
    # todo end: TTC 测控站节点 - 时间步位置更新

    def update_ground_station_positions(self) -> None:
        """
        遍历全部地面站并调用其 update_position()。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        说明：
            当前地面站位置更新通常为空操作，但保留统一接口以保持调度结构一致。
        """
        self._update_positions_by_map(self.ground_station_map)

    def build_sat_candidate_list_for_terminal(self, terminal: Any,
                                              sat_type: Literal["leo", "geo", "all"] = "all") -> List[Any]:
        """
        为给定终端组织候选 LEO / GEO卫星对象列表。

        加入参数控制，可以选择返回LEO卫星列表还是GEO卫星列表，如果调用函数时不输入参数则默认返回所有卫星

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

        输出参数：
            无。

        返回值：
            List[LEOSatellite]
                LEO /GEO 候选卫星对象列表。
                数据格式示例：[leo_obj_0, leo_obj_1, leo_obj_2]

        实现思路 / 实现流程：
            1. 当前简单版本默认把全部 LEO 卫星作为候选对象；
            2. 不在本方法中重复实现几何过滤与选优；
            3. 后续若需要加入区域过滤、白名单或业务约束，可扩展本方法。
        """
        _ = terminal  # 当前版本中该参数主要用于保留接口含义。
        leo_satellite_list = list(self.leo_satellite_map.values())
        geo_satellite_list = list(self.geo_satellite_map.values())

        if sat_type == "leo":
            return leo_satellite_list
        elif sat_type == "geo":
            return geo_satellite_list
        elif sat_type == "all":
            return leo_satellite_list + geo_satellite_list

    # todo start: 接入/切换波束资源准入 - 透传初始接入候选准入回调
    def select_access_satellite_for_terminal(
        self,
        terminal: Any,
        min_elevation_deg: float,
        candidate_admissibility_callback: Optional[Callable[[Dict[str, Any]], bool]] = None,
    ) -> Dict[str, Any]:
        """
        为单个终端调用 access_selection.py，完成 LEO 服务卫星选择。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            min_elevation_deg : float
                最小仰角门限，单位度。
                数据格式示例：0.0、10.0、15.0。

            candidate_admissibility_callback : Optional[Callable[[Dict[str, Any]], bool]]
                候选卫星准入回调；返回 True 表示该候选可被选中，None 表示不增加资源过滤。
                数据格式示例：lambda candidate_info: candidate_info["satellite_id"] != "GEO_WB1"。

        输出参数：
            无。

        返回值：
            Dict[str, Any]
                access_selection.select_serving_leo_for_terminal(...) 返回的结构化结果字典。
                数据格式示例：
                {
                    "is_selected": True,
                    "selected_satellite_id": "LEO_Polar_0_0",
                    "selected_elevation_deg": 35.2,
                    "selected_distance_m": 1280000.0,
                    "selection_policy": "max_elevation",
                    "visible_candidate_infos": [...],
                }

        实现思路 / 实现流程：
            1. 先组织全部 LEO 候选列表；
            2. 调用 select_serving_leo_for_terminal(...)；
            3. 将可选候选准入回调透传给接入算法；
            4. 返回结构化结果；
            5. 当前方法本身不直接写回对象状态。
        """
        sat_candidates = self.build_sat_candidate_list_for_terminal(terminal, analysis_config.candidate_sat_type)
        return select_serving_sat_for_terminal(
            terminal=terminal,
            satellite_list=sat_candidates,
            min_elevation_deg=min_elevation_deg,
            candidate_admissibility_callback=candidate_admissibility_callback,
        )
    # todo end: 接入/切换波束资源准入 - 透传初始接入候选准入回调

    def apply_access_selection_result_to_terminal(
        self,
        terminal: Any,
        selection_result: Dict[str, Any],
    ) -> None:
        """
        将接入选择结果写回终端对象，并同步维护相关卫星状态。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            selection_result : Dict[str, Any]
                接入选择结果字典。
                数据格式示例：
                {
                    "is_selected": True,
                    "selected_satellite_id": "LEO_Polar_0_0",
                    "selected_elevation_deg": 35.2,
                    "selected_distance_m": 1280000.0,
                    "selection_policy": "max_elevation",
                    "visible_candidate_infos": [...],
                }

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 先做一次防御性旧关系清理；
            2. 将 visible_candidate_infos 中的卫星 ID 写入 terminal.candidate_satellite_ids；
            3. 若未选中服务卫星，则将服务关系字段、几何字段、SNR 字段和下行链路预算中间量字段清空；
            4. 若选中服务卫星，则：
               - 写入 serving_satellite_id；
               - 当前先将 serving_downlink_tx_beam_id 和 serving_uplink_rx_beam_id 置为 None；
               - 写入 elevation 和 distance；
               - 将终端加入所选卫星的 served_terminal_ids；
               - 当前将 downlink_snr 和下行链路预算中间量清空，等待后续链路预算步骤写入。
        """
        if not isinstance(selection_result, dict):
            raise TypeError("selection_result must be a dict.")

        # 防御性清理：即使上层已经在重新选星前调用过 clear_terminal_service_relationship()，
        # 这里仍保留一次兜底清理，防止旧状态残留。
        # 这个防御性清理不能删，因为不止初始选星会调用这个此函数，切换过程中也会调用此函数，切换之前可没有调用过 clear_terminal_service_relationship()
        self.clear_terminal_service_relationship(terminal)

        visible_candidate_infos = selection_result.get("visible_candidate_infos", [])
        visible_candidate_ids = []
        for candidate_info in visible_candidate_infos:
            if isinstance(candidate_info, dict) and "satellite_id" in candidate_info:
                visible_candidate_ids.append(candidate_info["satellite_id"])
        self._set_terminal_candidate_satellite_ids(terminal, visible_candidate_ids)

        if not selection_result.get("is_selected", False):
            self._set_terminal_serving_satellite(terminal, None)           # 这里的清理（置None）应该是多余的，可以移除，仅保留return即可，因为上面已经调用过 clear_terminal_service_relationship()
            self._set_terminal_serving_downlink_tx_beam_id(terminal, None)
            self._set_terminal_serving_uplink_rx_beam_id(terminal, None)
            self._set_terminal_current_elevation_deg(terminal, None)
            self._set_terminal_current_distance_m(terminal, None)
            # self._set_terminal_current_downlink_snr_db(terminal, None)
            # self._set_terminal_current_downlink_eirp_dbw(terminal, None)
            # self._set_terminal_current_downlink_g_over_t_db_per_k(terminal, None)
            # self._set_terminal_current_downlink_tx_gain_db(terminal, None)
            # self._set_terminal_current_downlink_rx_gain_db(terminal, None)
            # self._set_terminal_current_downlink_path_loss_db(terminal, None)
            return

        selected_satellite_id = selection_result.get("selected_satellite_id")
        selected_elevation_deg = selection_result.get("selected_elevation_deg")
        selected_distance_m = selection_result.get("selected_distance_m")

        self._set_terminal_serving_satellite(terminal, selected_satellite_id)
        self._set_terminal_serving_downlink_tx_beam_id(terminal, None)  # 这里的清理（置None），应该也可以移除，因为上面调用过 clear_terminal_service_relationship()
        self._set_terminal_serving_uplink_rx_beam_id(terminal, None)
        self._set_terminal_current_elevation_deg(terminal, selected_elevation_deg)
        self._set_terminal_current_distance_m(terminal, selected_distance_m)
        # self._set_terminal_current_downlink_snr_db(terminal, None)
        # self._set_terminal_current_downlink_eirp_dbw(terminal, None)
        # self._set_terminal_current_downlink_g_over_t_db_per_k(terminal, None)
        # self._set_terminal_current_downlink_tx_gain_db(terminal, None)
        # self._set_terminal_current_downlink_rx_gain_db(terminal, None)
        # self._set_terminal_current_downlink_path_loss_db(terminal, None)

        # 更新终端状态为“CONNECTED”
        self._set_terminal_current_state(terminal)

        satellite = self.get_satellite_by_id(selected_satellite_id)
        self._add_terminal_to_satellite_served_list(
            satellite=satellite,
            terminal_id=self._get_terminal_id(terminal),
        )

    def apply_handover_result_to_terminal(
        self,
        terminal: Any,
        handover_result: Dict[str, Any],
    ) -> None:
        """
        在 handover 成功判定通过后，将 handover 结果写回终端对象。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            handover_result : Dict[str, Any]
                handover 结果字典。
                数据格式示例：
                {
                    "is_selected": True,
                    "selected_satellite_id": "LEO_Polar_0_0",
                    "selected_elevation_deg": 35.2,
                    "selected_distance_m": 1280000.0,
                    "selection_policy": "max_elevation",
                    "visible_candidate_infos": [...],
                }

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 校验 handover_result 为字典；
            2. 直接复用 apply_access_selection_result_to_terminal(...)；
            3. 当前版本不建立目标波束关系，两个 serving beam 字段仍由通用写回逻辑置为 None。
        """
        if not isinstance(handover_result, dict):
            raise TypeError("handover_result must be a dict.")

        self.apply_access_selection_result_to_terminal(
            terminal=terminal,
            selection_result=handover_result,
        )

    # todo start: 接入/切换波束资源准入 - 收紧旧服务关系清理的异常处理
    def clear_terminal_service_relationship(self, terminal: Any) -> None:
        """
        清除单个终端的当前服务关系，并同步维护卫星、波束状态。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 读取终端当前 serving_satellite_id；
            2. 若存在旧服务卫星，则根据旧服务卫星所属系统清理旧 Tx/Rx 波束侧服务关系；
            3. 若存在旧服务卫星，则从对应卫星的 served_terminal_ids 中移除终端；
            4. 清空终端上的 serving_satellite_id、业务/信令 serving beam 字段、elevation、distance、snr 和下行链路预算中间量等当前服务相关字段；
            5. 将 candidate_satellite_ids 也清空，避免保留上一个时刻的候选结果。

        异常处理：
            旧卫星、所属系统或旧波束关系无法定位或清理失败时，异常直接向上传播。

        数据格式示例：
            调用前：
                terminal.serving_satellite_id = "LEO_Polar_0_0"
                terminal.serving_downlink_tx_beam_id = "LEO_Polar_0_0_TxBeam_0"
                terminal.serving_uplink_rx_beam_id = "LEO_Polar_0_0_RxBeam_0"
                terminal.serving_downlink_signaling_tx_beam_id = "LEO_Polar_0_0_TxBeam_4"
                terminal.serving_uplink_signaling_rx_beam_id = "LEO_Polar_0_0_RxBeam_4"
                terminal.current_elevation_deg = 32.5
                terminal.current_distance_m = 1300000.0
                terminal.current_downlink_snr_db = 11.2
                terminal.current_downlink_eirp_dbw = 40.0
                terminal.current_downlink_g_over_t_db_per_k = 5.3
                terminal.current_downlink_tx_gain_db = 20.0
                terminal.current_downlink_rx_gain_db = 30.0
                terminal.current_downlink_path_loss_db = 182.0

            调用后：
                terminal.serving_satellite_id = None
                terminal.serving_downlink_tx_beam_id = None
                terminal.serving_uplink_rx_beam_id = None
                terminal.serving_downlink_signaling_tx_beam_id = None
                terminal.serving_uplink_signaling_rx_beam_id = None
                terminal.current_elevation_deg = None
                terminal.current_distance_m = None
                terminal.current_downlink_snr_db = None
                terminal.current_downlink_eirp_dbw = None
                terminal.current_downlink_g_over_t_db_per_k = None
                terminal.current_downlink_tx_gain_db = None
                terminal.current_downlink_rx_gain_db = None
                terminal.current_downlink_path_loss_db = None
        """
        terminal_id = self._get_terminal_id(terminal)
        old_satellite_id = self._get_terminal_serving_satellite_id(terminal)

        # 先按旧服务卫星所属系统清理旧 Tx/Rx 波束侧服务关系。
        # 注意：系统级清理函数会从终端对象中读取旧波束 ID，因此必须在终端侧 serving beam 字段置空前调用。
        if old_satellite_id is not None:
            satellite = self.get_satellite_by_id(old_satellite_id)
            system_id = satellite.get_system_id()

            if system_id == "XW":
                self.clear_xw_terminal_service_beam_relationship(
                    terminal=terminal,
                    old_satellite_id=old_satellite_id,
                )
            elif system_id == "WB1":
                self.clear_wb1_terminal_service_beam_relationship(
                    terminal=terminal,
                    old_satellite_id=old_satellite_id,
                )
            elif system_id == "WB2":
                self.clear_wb2_terminal_service_beam_relationship(
                    terminal=terminal,
                    old_satellite_id=old_satellite_id,
                )
            elif system_id == "REL":
                self.clear_rel_terminal_service_beam_relationship(
                    terminal=terminal,
                    old_satellite_id=old_satellite_id,
                )
            else:
                raise ValueError("Unsupported beam relationship clear system_id: {}".format(system_id))

        # 再清理旧卫星关系。
        if old_satellite_id is not None:
            satellite = self.get_satellite_by_id(old_satellite_id)
            self._remove_terminal_from_satellite_served_list(
                satellite=satellite,
                terminal_id=terminal_id,
            )

        self._set_terminal_serving_satellite(terminal, None)
        self._set_terminal_serving_downlink_tx_beam_id(terminal, None)
        self._set_terminal_serving_uplink_rx_beam_id(terminal, None)
        terminal.set_serving_downlink_signaling_tx_beam_id(None)
        terminal.set_serving_uplink_signaling_rx_beam_id(None)
        self._set_terminal_current_elevation_deg(terminal, None)
        self._set_terminal_current_distance_m(terminal, None)
        # self._set_terminal_current_downlink_snr_db(terminal, None)
        # self._set_terminal_current_downlink_eirp_dbw(terminal, None)
        # self._set_terminal_current_downlink_g_over_t_db_per_k(terminal, None)
        # self._set_terminal_current_downlink_tx_gain_db(terminal, None)
        # self._set_terminal_current_downlink_rx_gain_db(terminal, None)
        # self._set_terminal_current_downlink_path_loss_db(terminal, None)
        self._set_terminal_candidate_satellite_ids(terminal, [])


    def clear_xw_terminal_service_beam_relationship(self, terminal: Any, old_satellite_id: str) -> None:
        """
        清理 XW 系统旧服务卫星上的终端业务/信令波束侧服务关系。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            old_satellite_id : str
                终端清理前的旧服务卫星 ID。
                数据格式示例："LEO_Polar_0_0"。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 仅清理 XW 系统旧服务卫星上的波束侧服务关系；
            - 不清理终端侧 serving beam 字段，也不清理旧卫星 served_terminal_ids；
            - 当前 XW 系统仍采用业务波束一对一服务终端规则；
            - 因此终端从旧 Tx/Rx 业务波束服务列表移除后，直接将旧业务波束 is_active 恢复为 True；
            - 当前 XW 系统信令波束允许同时服务多个终端，清理时仅移除终端服务关系，不修改信令波束 is_active。

        实现思路 / 实现流程：
            1. 从终端对象读取清理前的业务 Tx/Rx 波束 ID 和信令 Tx/Rx 波束 ID；
            2. 若存在旧 Tx 波束 ID，则定位旧 Tx 波束，从 served_terminal_ids 中移除终端，并恢复 is_active；
            3. 若存在旧 Rx 波束 ID，则定位旧 Rx 波束，从 served_terminal_ids 中移除终端，并恢复 is_active；
            4. 若存在旧信令 Tx/Rx 波束 ID，则定位旧信令波束并移除终端，不修改 is_active；
            5. 若旧波束无法定位或清理失败，则异常直接向上传播。

        说明：
            该函数会读取终端侧旧波束 ID，必须在 clear_terminal_service_relationship() 清空终端 serving beam 字段前调用。
        """
        terminal_id = self._get_terminal_id(terminal)
        old_service_tx_beam_id = self._get_terminal_serving_downlink_tx_beam_id(terminal)
        old_service_rx_beam_id = self._get_terminal_serving_uplink_rx_beam_id(terminal)
        old_signaling_tx_beam_id = terminal.get_serving_downlink_signaling_tx_beam_id()
        old_signaling_rx_beam_id = terminal.get_serving_uplink_signaling_rx_beam_id()

        # 先清理旧业务 Tx 波束关系。
        if old_satellite_id is not None and old_service_tx_beam_id is not None:
            old_service_tx_beam = self.get_tx_beam_by_satellite_and_beam_id(old_satellite_id, old_service_tx_beam_id)
            self._remove_terminal_from_beam_served_list(beam=old_service_tx_beam, terminal_id=terminal_id)
            old_service_tx_beam.is_active = True

        # 再清理旧业务 Rx 波束关系。
        if old_satellite_id is not None and old_service_rx_beam_id is not None:
            old_service_rx_beam = self.get_rx_beam_by_satellite_and_beam_id(old_satellite_id, old_service_rx_beam_id)
            self._remove_terminal_from_beam_served_list(beam=old_service_rx_beam, terminal_id=terminal_id)
            old_service_rx_beam.is_active = True

        # 再清理旧信令 Tx 波束关系。信令波束可同时服务多个终端，因此不修改 is_active。
        if old_satellite_id is not None and old_signaling_tx_beam_id is not None:
            old_signaling_tx_beam = self.get_tx_beam_by_satellite_and_beam_id(old_satellite_id,
                                                                              old_signaling_tx_beam_id)
            old_signaling_tx_beam.remove_served_terminal(terminal_id)

        # 最后清理旧信令 Rx 波束关系。信令波束可同时服务多个终端，因此不修改 is_active。
        if old_satellite_id is not None and old_signaling_rx_beam_id is not None:
            old_signaling_rx_beam = self.get_rx_beam_by_satellite_and_beam_id(old_satellite_id,
                                                                              old_signaling_rx_beam_id)
            old_signaling_rx_beam.remove_served_terminal(terminal_id)

    def clear_wb1_terminal_service_beam_relationship(self, terminal: Any, old_satellite_id: str) -> None:
        """
        清理 WB1 系统旧服务卫星上的终端业务/信令波束侧服务关系。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            old_satellite_id : str
                终端清理前的旧服务卫星 ID。
                数据格式示例："GEO_WB1"。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 仅清理 WB1 系统旧服务卫星上的波束侧服务关系；
            - 不清理终端侧 serving beam 字段，也不清理旧卫星 served_terminal_ids；
            - 当前 WB1 系统仍采用业务波束一对一服务终端规则；
            - 因此终端从旧 Tx/Rx 业务波束服务列表移除后，直接将旧业务波束 is_active 恢复为 True；
            - 当前 WB1 系统信令波束允许同时服务多个终端，清理时仅移除终端服务关系，不修改信令波束 is_active；
            - 清理信令波束时不区分 fixed_subsatellite 与 terminal_tracking 两类信令波束。

        实现思路 / 实现流程：
            1. 从终端对象读取清理前的业务 Tx/Rx 波束 ID 和信令 Tx/Rx 波束 ID；
            2. 若存在旧 Tx 波束 ID，则定位旧 Tx 波束，从 served_terminal_ids 中移除终端，并恢复 is_active；
            3. 若存在旧 Rx 波束 ID，则定位旧 Rx 波束，从 served_terminal_ids 中移除终端，并恢复 is_active；
            4. 若存在旧信令 Tx/Rx 波束 ID，则定位旧信令波束并移除终端，不修改 is_active；
            5. 若旧波束无法定位或清理失败，则异常直接向上传播。

        说明：
            该函数会读取终端侧旧波束 ID，必须在 clear_terminal_service_relationship() 清空终端 serving beam 字段前调用。
        """
        terminal_id = self._get_terminal_id(terminal)
        old_service_tx_beam_id = self._get_terminal_serving_downlink_tx_beam_id(terminal)
        old_service_rx_beam_id = self._get_terminal_serving_uplink_rx_beam_id(terminal)
        old_signaling_tx_beam_id = terminal.get_serving_downlink_signaling_tx_beam_id()
        old_signaling_rx_beam_id = terminal.get_serving_uplink_signaling_rx_beam_id()

        # 先清理旧业务 Tx 波束关系。
        if old_satellite_id is not None and old_service_tx_beam_id is not None:
            old_service_tx_beam = self.get_tx_beam_by_satellite_and_beam_id(old_satellite_id, old_service_tx_beam_id)
            self._remove_terminal_from_beam_served_list(beam=old_service_tx_beam, terminal_id=terminal_id)
            old_service_tx_beam.is_active = True

        # 再清理旧业务 Rx 波束关系。
        if old_satellite_id is not None and old_service_rx_beam_id is not None:
            old_service_rx_beam = self.get_rx_beam_by_satellite_and_beam_id(old_satellite_id, old_service_rx_beam_id)
            self._remove_terminal_from_beam_served_list(beam=old_service_rx_beam, terminal_id=terminal_id)
            old_service_rx_beam.is_active = True

        # 再清理旧信令 Tx 波束关系。信令波束可同时服务多个终端，因此不修改 is_active。
        if old_satellite_id is not None and old_signaling_tx_beam_id is not None:
            old_signaling_tx_beam = self.get_tx_beam_by_satellite_and_beam_id(old_satellite_id, old_signaling_tx_beam_id)
            old_signaling_tx_beam.remove_served_terminal(terminal_id)

        # 最后清理旧信令 Rx 波束关系。信令波束可同时服务多个终端，因此不修改 is_active。
        if old_satellite_id is not None and old_signaling_rx_beam_id is not None:
            old_signaling_rx_beam = self.get_rx_beam_by_satellite_and_beam_id(old_satellite_id, old_signaling_rx_beam_id)
            old_signaling_rx_beam.remove_served_terminal(terminal_id)

    def clear_wb2_terminal_service_beam_relationship(self, terminal: Any, old_satellite_id: str) -> None:
        """
        清理 WB2 系统旧服务卫星上的终端业务/信令波束侧服务关系。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            old_satellite_id : str
                终端清理前的旧服务卫星 ID。
                数据格式示例："GEO_WB2"。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 仅清理 WB2 系统旧服务卫星上的波束侧服务关系；
            - 不清理终端侧 serving beam 字段，也不清理旧卫星 served_terminal_ids；
            - 当前 WB2 系统仍采用业务波束一对一服务终端规则；
            - 因此终端从旧 Tx/Rx 业务波束服务列表移除后，直接将旧业务波束 is_active 恢复为 True；
            - 当前 WB2 系统信令波束允许同时服务多个终端，清理时仅移除终端服务关系，不修改信令波束 is_active。

        实现思路 / 实现流程：
            1. 从终端对象读取清理前的业务 Tx/Rx 波束 ID 和信令 Tx/Rx 波束 ID；
            2. 若存在旧 Tx 波束 ID，则定位旧 Tx 波束，从 served_terminal_ids 中移除终端，并恢复 is_active；
            3. 若存在旧 Rx 波束 ID，则定位旧 Rx 波束，从 served_terminal_ids 中移除终端，并恢复 is_active；
            4. 若存在旧信令 Tx/Rx 波束 ID，则定位旧信令波束并移除终端，不修改 is_active；
            5. 若旧波束无法定位或清理失败，则异常直接向上传播。

        说明：
            该函数会读取终端侧旧波束 ID，必须在 clear_terminal_service_relationship() 清空终端 serving beam 字段前调用。
        """
        terminal_id = self._get_terminal_id(terminal)
        old_service_tx_beam_id = self._get_terminal_serving_downlink_tx_beam_id(terminal)
        old_service_rx_beam_id = self._get_terminal_serving_uplink_rx_beam_id(terminal)
        old_signaling_tx_beam_id = terminal.get_serving_downlink_signaling_tx_beam_id()
        old_signaling_rx_beam_id = terminal.get_serving_uplink_signaling_rx_beam_id()

        # 先清理旧业务 Tx 波束关系。
        if old_satellite_id is not None and old_service_tx_beam_id is not None:
            old_service_tx_beam = self.get_tx_beam_by_satellite_and_beam_id(old_satellite_id, old_service_tx_beam_id)
            self._remove_terminal_from_beam_served_list(beam=old_service_tx_beam, terminal_id=terminal_id)
            old_service_tx_beam.is_active = True

        # 再清理旧业务 Rx 波束关系。
        if old_satellite_id is not None and old_service_rx_beam_id is not None:
            old_service_rx_beam = self.get_rx_beam_by_satellite_and_beam_id(old_satellite_id, old_service_rx_beam_id)
            self._remove_terminal_from_beam_served_list(beam=old_service_rx_beam, terminal_id=terminal_id)
            old_service_rx_beam.is_active = True

        # 再清理旧信令 Tx 波束关系。信令波束可同时服务多个终端，因此不修改 is_active。
        if old_satellite_id is not None and old_signaling_tx_beam_id is not None:
            old_signaling_tx_beam = self.get_tx_beam_by_satellite_and_beam_id(old_satellite_id, old_signaling_tx_beam_id)
            old_signaling_tx_beam.remove_served_terminal(terminal_id)

        # 最后清理旧信令 Rx 波束关系。信令波束可同时服务多个终端，因此不修改 is_active。
        if old_satellite_id is not None and old_signaling_rx_beam_id is not None:
            old_signaling_rx_beam = self.get_rx_beam_by_satellite_and_beam_id(old_satellite_id, old_signaling_rx_beam_id)
            old_signaling_rx_beam.remove_served_terminal(terminal_id)

    def clear_rel_terminal_service_beam_relationship(self, terminal: Any, old_satellite_id: str) -> None:
        """
        清理 REL 系统旧服务卫星上的终端业务/信令波束侧服务关系。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            old_satellite_id : str
                终端清理前的旧服务卫星 ID。
                数据格式示例："GEO_REL"。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 仅清理 REL 系统旧服务卫星上的波束侧服务关系；
            - 不清理终端侧 serving beam 字段，也不清理旧卫星 served_terminal_ids；
            - 当前 REL 系统仍采用业务波束一对一服务终端规则；
            - 因此终端从旧 Tx/Rx 业务波束服务列表移除后，直接将旧业务波束 is_active 恢复为 True；
            - 当前 REL 系统信令波束允许同时服务多个终端，清理时仅移除终端服务关系，不修改信令波束 is_active。

        实现思路 / 实现流程：
            1. 从终端对象读取清理前的业务 Tx/Rx 波束 ID 和信令 Tx/Rx 波束 ID；
            2. 若存在旧 Tx 波束 ID，则定位旧 Tx 波束，从 served_terminal_ids 中移除终端，并恢复 is_active；
            3. 若存在旧 Rx 波束 ID，则定位旧 Rx 波束，从 served_terminal_ids 中移除终端，并恢复 is_active；
            4. 若存在旧信令 Tx/Rx 波束 ID，则定位旧信令波束并移除终端，不修改 is_active；
            5. 若旧波束无法定位或清理失败，则异常直接向上传播。

        说明：
            该函数会读取终端侧旧波束 ID，必须在 clear_terminal_service_relationship() 清空终端 serving beam 字段前调用。
        """
        terminal_id = self._get_terminal_id(terminal)
        old_service_tx_beam_id = self._get_terminal_serving_downlink_tx_beam_id(terminal)
        old_service_rx_beam_id = self._get_terminal_serving_uplink_rx_beam_id(terminal)
        old_signaling_tx_beam_id = terminal.get_serving_downlink_signaling_tx_beam_id()
        old_signaling_rx_beam_id = terminal.get_serving_uplink_signaling_rx_beam_id()

        # 先清理旧业务 Tx 波束关系。
        if old_satellite_id is not None and old_service_tx_beam_id is not None:
            old_service_tx_beam = self.get_tx_beam_by_satellite_and_beam_id(old_satellite_id, old_service_tx_beam_id)
            self._remove_terminal_from_beam_served_list(beam=old_service_tx_beam, terminal_id=terminal_id)
            old_service_tx_beam.is_active = True

        # 再清理旧业务 Rx 波束关系。
        if old_satellite_id is not None and old_service_rx_beam_id is not None:
            old_service_rx_beam = self.get_rx_beam_by_satellite_and_beam_id(old_satellite_id, old_service_rx_beam_id)
            self._remove_terminal_from_beam_served_list(beam=old_service_rx_beam, terminal_id=terminal_id)
            old_service_rx_beam.is_active = True

        # 再清理旧信令 Tx 波束关系。信令波束可同时服务多个终端，因此不修改 is_active。
        if old_satellite_id is not None and old_signaling_tx_beam_id is not None:
            old_signaling_tx_beam = self.get_tx_beam_by_satellite_and_beam_id(old_satellite_id, old_signaling_tx_beam_id)
            old_signaling_tx_beam.remove_served_terminal(terminal_id)

        # 最后清理旧信令 Rx 波束关系。信令波束可同时服务多个终端，因此不修改 is_active。
        if old_satellite_id is not None and old_signaling_rx_beam_id is not None:
            old_signaling_rx_beam = self.get_rx_beam_by_satellite_and_beam_id(old_satellite_id, old_signaling_rx_beam_id)
            old_signaling_rx_beam.remove_served_terminal(terminal_id)

    # todo end: 接入/切换波束资源准入 - 收紧旧服务关系清理的异常处理


    # todo start: 接入/切换波束资源准入 - 增加按系统分发的只读波束准入判断
    def _has_available_common_default_beam_bundle(self, terminal: Any, satellite: Any) -> bool:
        """
        按当前四系统共用规则，只读判断候选卫星能否提供完整默认波束组合。

        输入参数：
            terminal : Any
                待接入或切换的终端对象。
                数据格式示例：FlyingTerminal、FixedTerminal 或 TTCStation 对象。

            satellite : Any
                待检查的候选卫星对象。
                数据格式示例：LEOSatellite(system_id="XW") 或 GEOSatellite(system_id="WB1")。

        输出参数：
            无。

        返回值：
            bool
                业务 Tx、业务 Rx、信令 Tx 和信令 Rx 均可选时返回 True，否则返回 False。
                数据格式示例：True、False。

        实现思路 / 实现流程：
            1. 依次复用当前正式分束使用的四个只读 selector；
            2. 任一方向无法选出波束时立即返回 False；
            3. 四个方向均可用时返回 True；
            4. 本方法不修改终端、卫星或波束状态，也不检查带宽。
        """
        return (
            select_first_available_tx_beam_for_terminal(terminal, satellite) is not None
            and select_first_available_rx_beam_for_terminal(terminal, satellite) is not None
            and select_least_loaded_available_signaling_tx_beam_for_terminal(terminal, satellite) is not None
            and select_least_loaded_available_signaling_rx_beam_for_terminal(terminal, satellite) is not None
        )

    def _has_available_default_beam_bundle(self, terminal: Any, satellite: Any) -> bool:
        """
        根据候选卫星所属系统分发默认波束资源准入判断。

        输入参数：
            terminal : Any
                待接入或切换的终端对象。
                数据格式示例：FlyingTerminal、FixedTerminal 或 TTCStation 对象。

            satellite : Any
                待检查的候选卫星对象，必须提供 get_system_id()。
                数据格式示例：LEOSatellite(system_id="XW") 或 GEOSatellite(system_id="REL")。

        输出参数：
            无。

        返回值：
            bool
                对应系统的准入规则通过时返回 True，否则返回 False。
                数据格式示例：True、False。

        实现思路 / 实现流程：
            1. 从候选卫星读取 system_id；
            2. 按 XW、WB1、WB2、REL 分支调用对应准入规则；
            3. 当前四个系统规则相同，暂时共用通用四束判断；
            4. 未来某系统修改正式分束规则时，仅替换该系统分支使用的准入方法；
            5. 未知 system_id 属于配置错误，直接抛出 ValueError。
        """
        system_id = satellite.get_system_id()

        # 当前四系统使用相同准入规则；保留独立分支作为未来系统差异化扩展点。
        if system_id == "XW":
            return self._has_available_common_default_beam_bundle(terminal, satellite)
        if system_id == "WB1":
            return self._has_available_common_default_beam_bundle(terminal, satellite)
        if system_id == "WB2":
            return self._has_available_common_default_beam_bundle(terminal, satellite)
        if system_id == "REL":
            return self._has_available_common_default_beam_bundle(terminal, satellite)

        raise ValueError("Unsupported beam admission system_id: {}".format(system_id))

    def _has_complete_default_beam_bundle(self, terminal: Any) -> bool:
        """
        判断终端本地记录的四个默认服务波束 ID 是否完整。

        输入参数：
            terminal : Any
                待检查的终端对象。
                数据格式示例：FlyingTerminal、FixedTerminal 或 TTCStation 对象。

        输出参数：
            无。

        返回值：
            bool
                四个 serving beam ID 均非 None 时返回 True，否则返回 False。
                数据格式示例：True、False。

        实现思路 / 实现流程：
            1. 读取业务 Tx/Rx 和信令 Tx/Rx 的 serving beam ID；
            2. 仅做终端本地完整性判断，不扫描卫星或波束 served list。
        """
        return all((
            self._get_terminal_serving_downlink_tx_beam_id(terminal) is not None,
            self._get_terminal_serving_uplink_rx_beam_id(terminal) is not None,
            terminal.get_serving_downlink_signaling_tx_beam_id() is not None,
            terminal.get_serving_uplink_signaling_rx_beam_id() is not None,
        ))

    def _is_default_beam_candidate_admissible(
        self,
        terminal: Any,
        candidate_info: Dict[str, Any],
        current_satellite_id: Optional[str] = None,
    ) -> bool:
        """
        判断严格候选序列中的一颗卫星是否满足当前终端的波束准入要求。

        输入参数：
            terminal : Any
                待接入或切换的终端对象。
                数据格式示例：FlyingTerminal、FixedTerminal 或 TTCStation 对象。

            candidate_info : Dict[str, Any]
                接入算法生成的候选卫星信息。
                数据格式示例：{"satellite_id": "LEO_Polar_0_0", "elevation_deg": 35.2}。

            current_satellite_id : Optional[str]
                切换前的当前服务卫星 ID；初始接入时为 None。
                数据格式示例："LEO_Polar_0_0"、None。

        输出参数：
            无。

        返回值：
            bool
                当前星已有完整四束，或非当前候选星存在完整可用四束时返回 True。
                数据格式示例：True、False。

        实现思路 / 实现流程：
            1. 读取 candidate_info 中的 satellite_id；
            2. 若候选为当前服务星，则检查终端现有四束是否完整，实现 keep_current；
            3. 否则获取候选卫星对象，并按其 system_id 执行只读资源准入。
        """
        candidate_satellite_id = candidate_info["satellite_id"]
        if current_satellite_id is not None and candidate_satellite_id == current_satellite_id:
            return self._has_complete_default_beam_bundle(terminal)

        candidate_satellite = self.get_satellite_by_id(candidate_satellite_id)
        return self._has_available_default_beam_bundle(terminal, candidate_satellite)

    def _assign_default_beam_bundle_or_raise(self, terminal: Any) -> None:
        """
        为已选中服务卫星的终端立即分配默认波束，并检查分配结果完整性。

        输入参数：
            terminal : Any
                已写入 serving_satellite_id 的终端对象。
                数据格式示例：FlyingTerminal、FixedTerminal 或 TTCStation 对象。

        输出参数：
            无。

        返回值：
            None
                数据格式示例：None。

        实现思路 / 实现流程：
            1. 复用 assign_default_beam_to_terminal() 执行正式分束；
            2. 检查终端四个 serving beam ID 是否完整；
            3. 若不完整则抛出 RuntimeError，中止仿真，不执行回滚。
        """
        self.assign_default_beam_to_terminal(terminal)
        if self._has_complete_default_beam_bundle(terminal):
            return None

        raise RuntimeError(
            "Default beam assignment incomplete for terminal '{}' on satellite '{}'.".format(
                self._get_terminal_id(terminal),
                self._get_terminal_serving_satellite_id(terminal),
            )
        )
    # todo end: 接入/切换波束资源准入 - 增加按系统分发的只读波束准入判断


    def update_flying_terminal_access_selection(self, min_elevation_deg: float) -> None:
        """
        遍历全部飞行终端，完成服务卫星选择并写回状态。

        输入参数：
            min_elevation_deg : float
                最小仰角门限，单位度。
                数据格式示例：0.0、10.0、15.0。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 遍历全部飞行终端；
            2. 若终端处于非活跃状态，则清理其旧服务关系后跳过；
            3. 在重新选星前调用 clear_terminal_service_relationship()；
            4. 使用只读波束准入回调选择第一颗具有完整四束资源的卫星；
            5. 调用 apply_access_selection_result_to_terminal(...) 写回结果；
            6. 选星成功时立即完成正式分束和四束 ID 完整性检查。
        """
        for terminal in self.flying_terminal_map.values():
            if hasattr(terminal, "is_active") and getattr(terminal, "is_active") is False:
                self.clear_terminal_service_relationship(terminal)
                continue

            # 根据当前已确认结论：重新选星前先清理旧服务关系，下面清理当前终端的连接卫星和候选卫星列表
            self.clear_terminal_service_relationship(terminal)  # 这行代码可以被注释
            # print(terminal.get_terminal_id())
            # todo start: 接入/切换波束资源准入 - 飞行终端初始接入后立即分束
            selection_result = self.select_access_satellite_for_terminal(
                terminal=terminal,
                min_elevation_deg=min_elevation_deg,
                # 新增本行
                candidate_admissibility_callback=lambda candidate_info: (
                    self._is_default_beam_candidate_admissible(
                        terminal=terminal,
                        candidate_info=candidate_info,
                    )
                ),
            )
            self.apply_access_selection_result_to_terminal(
                terminal=terminal,
                selection_result=selection_result,
            )
            # 新增下面两行
            if selection_result.get("is_selected", False):
                self._assign_default_beam_bundle_or_raise(terminal)
            # todo end: 接入/切换波束资源准入 - 飞行终端初始接入后立即分束

            # print(terminal.get_terminal_id())

            # todo start: 接入切换日志输出 - 记录飞行终端初始接入日志
            # 作用：保持原控制台输出，同时把初始接入结果追加到 Output_Files 接入切换日志。
            self._print_and_record_access_handover_log(
                f"终端{terminal.get_terminal_id()}选择卫星{terminal.get_serving_satellite_id()}，对应仰角{terminal.get_current_elevation_deg()}"
            )
            # todo end: 接入切换日志输出 - 记录飞行终端初始接入日志

    def update_fixed_terminal_access_selection(self, min_elevation_deg: float) -> None:
        """
        遍历全部固定终端，完成服务卫星选择并写回状态。

        输入参数：
            min_elevation_deg : float
                最小仰角门限，单位度。
                数据格式示例：0.0、10.0、15.0。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 遍历全部固定终端；
            2. 若终端处于非活跃状态，则清理其旧服务关系后跳过；
            3. 在重新选星前调用 clear_terminal_service_relationship()；
            4. 使用只读波束准入回调选择第一颗具有完整四束资源的卫星；
            5. 调用 apply_access_selection_result_to_terminal(...) 写回结果；
            6. 选星成功时立即完成正式分束和四束 ID 完整性检查。
        """
        for terminal in self.fixed_terminal_map.values():
            if hasattr(terminal, "is_active") and getattr(terminal, "is_active") is False:
                self.clear_terminal_service_relationship(terminal)
                continue

            # 根据当前已确认结论：重新选星前先清理旧服务关系。
            self.clear_terminal_service_relationship(terminal)

            # todo start: 接入/切换波束资源准入 - 固定终端初始接入后立即分束
            selection_result = self.select_access_satellite_for_terminal(
                terminal=terminal,
                min_elevation_deg=min_elevation_deg,
                candidate_admissibility_callback=lambda candidate_info: (
                    self._is_default_beam_candidate_admissible(
                        terminal=terminal,
                        candidate_info=candidate_info,
                    )
                ),
            )
            self.apply_access_selection_result_to_terminal(
                terminal=terminal,
                selection_result=selection_result,
            )
            if selection_result.get("is_selected", False):
                self._assign_default_beam_bundle_or_raise(terminal)
            # todo end: 接入/切换波束资源准入 - 固定终端初始接入后立即分束
            # todo start: 接入切换日志输出 - 记录固定终端初始接入日志
            # 作用：保持原控制台输出，同时把初始接入结果追加到 Output_Files 接入切换日志。
            self._print_and_record_access_handover_log(
                f"终端{terminal.get_terminal_id()}选择卫星{terminal.get_serving_satellite_id()}，对应仰角{terminal.get_current_elevation_deg()}"
            )
            # todo end: 接入切换日志输出 - 记录固定终端初始接入日志

    # todo start: stk - 修复已连接但无服务卫星的异常状态
    def repair_connected_state_without_serving_satellite(self) -> List[str]:
        """将 CONNECTED 但没有服务卫星的卫星接入对象恢复为 IDLE。"""
        repaired_object_keys = []
        object_groups = (
            ("flying_terminal", self.flying_terminal_map),
            ("fixed_terminal", self.fixed_terminal_map),
            ("ground_station", self.ground_station_map),
            ("ttc_station", self.ttc_station_map),
        )

        for object_type, object_map in object_groups:
            for access_object in object_map.values():
                state = getattr(access_object, "state", None)
                serving_satellite_id = self._get_terminal_serving_satellite_id(
                    access_object
                )
                if state != "CONNECTED" or serving_satellite_id is not None:
                    continue

                self.clear_terminal_service_relationship(access_object)
                access_object.clear_terminal_state()
                access_object.set_handover_flag(False)

                if getattr(access_object, "state", None) != "IDLE":
                    raise RuntimeError(
                        "Satellite access object state was not reset to IDLE."
                    )

                object_id = self._get_terminal_id(access_object)
                repaired_object_keys.append(
                    "{}:{}".format(object_type, object_id)
                )

        return repaired_object_keys
    # todo end: stk - 修复已连接但无服务卫星的异常状态

    def handover_trigger_for_flying_terminal(self):
        """

        # analysis.sat_type 判断切换的仰角计算卫星列表

        """

        for terminal in self.flying_terminal_map.values():
            # print("0")
            if terminal.state == "CONNECTED":
                # print("1")
                sat_id = terminal.get_serving_satellite_id()    # 当前服务星
                all_satellite_map = {**self.leo_satellite_map, **self.geo_satellite_map}
                # todo start: 剩余服务时长切换 - 按策略触发飞行终端切换
                # 作用：根据当前配置的切换策略判断飞行终端此刻是否需要切换。
                should_trigger_handover = self._whether_access_object_trigger_handover(
                    terminal,
                    all_satellite_map[sat_id],
                )
                # todo end: 剩余服务时长切换 - 按策略触发飞行终端切换
                if should_trigger_handover:

                    sat_candidate_list = self.build_sat_candidate_list_for_terminal(terminal, analysis_config.candidate_sat_type)   # 获取全部卫星（可选LEO/GEO/LEO+GEO）

                    # print("2")
                    # todo start: 剩余服务时长切换 - 构建飞行终端切换结果
                    # 作用：根据当前切换策略生成切换结果，原最大仰角策略仍由该入口兜底。
                    # todo start: 接入/切换波束资源准入 - 飞行终端切换候选惰性准入
                    handover_result = self._build_handover_result_(
                        terminal,
                        sat_candidate_list,
                        candidate_admissibility_callback=lambda candidate_info: (
                            self._is_default_beam_candidate_admissible(
                                terminal=terminal,
                                candidate_info=candidate_info,
                                current_satellite_id=sat_id,
                            )
                        ),
                    )
                    # todo end: 接入/切换波束资源准入 - 飞行终端切换候选惰性准入
                    # todo end: 剩余服务时长切换 - 构建飞行终端切换结果

                    whether_handover_process_occur = self.whether_get_target_sat_for_terminal(sat_id, terminal,
                                                                                              handover_result)  # 判断是否切换，返回值为True/False
                    if not whether_handover_process_occur:
                        continue

                    # todo start: 接入/切换波束资源准入 - 飞行终端成功切换后立即分束
                    old_satellite_id = sat_id
                    old_remaining_service_time_s = getattr(
                        terminal,
                        "current_remaining_service_time_s",
                        None,
                    )
                    self.apply_handover_result_to_terminal(
                        terminal=terminal,
                        handover_result=handover_result,
                    )
                    # 新增下面一行，分配波束
                    self._assign_default_beam_bundle_or_raise(terminal)

                    terminal.set_handover_flag(True)
                    # todo end: 接入/切换波束资源准入 - 飞行终端成功切换后立即分束

                    # todo start: 接入切换日志输出 - 记录飞行终端切换日志
                    # 作用：完整分束成功后，再把真实切换结果追加到 Output_Files 接入切换日志。
                    self._print_and_record_access_handover_log(
                        f"终端{terminal.get_terminal_id()}从卫星{old_satellite_id}切换至卫星{handover_result['selected_satellite_id']}"
                    )
                    # todo end: 接入切换日志输出 - 记录飞行终端切换日志
                    # todo start: 剩余服务时长切换 - 打印当前切换策略
                    # 作用：发生真实切换时输出当前策略，便于测试区分最大仰角和剩余服务时长。
                    self._print_and_record_access_handover_log(f"当前切换策略：{getattr(analysis_config, 'handover_policy', 'max_elevation')}")
                    # todo end: 剩余服务时长切换 - 打印当前切换策略
                    # todo start: 剩余服务时长切换 - 临时调试日志
                    # 作用：临时输出触发切换时的当前服务星和目标星剩余服务时长，便于验证门限是否生效。
                    if getattr(analysis_config, "handover_policy", "max_elevation") == "remaining_service_time":
                        policy_params = self._get_current_handover_policy_params()
                        self._print_and_record_access_handover_log(
                            f"当前服务卫星剩余服务时长：{old_remaining_service_time_s} s，"
                            f"切换门限：{policy_params.get('remaining_service_time_threshold_s', None)} s"
                        )
                        self._print_and_record_access_handover_log(f"目标卫星剩余服务时长：{handover_result.get('selected_remaining_service_time_s', None)} s")
                    # todo end: 剩余服务时长切换 - 临时调试日志

    def handover_trigger_for_fixed_terminal(self):

        """

        # analysis.sat_type 判断切换的仰角计算卫星列表

        """

        for terminal in self.fixed_terminal_map.values():
            if terminal.state == "CONNECTED":
                sat_id = terminal.get_serving_satellite_id()
                all_satellite_map = {**self.leo_satellite_map, **self.geo_satellite_map}
                # todo start: 剩余服务时长切换 - 按策略触发固定终端切换
                # 作用：根据当前配置的切换策略判断固定终端此刻是否需要切换。
                should_trigger_handover = self._whether_access_object_trigger_handover(
                    terminal,
                    all_satellite_map[sat_id],
                )
                # todo end: 剩余服务时长切换 - 按策略触发固定终端切换
                if should_trigger_handover:

                    sat_candidate_list = self.build_sat_candidate_list_for_terminal(terminal,
                                                                                    analysis_config.candidate_sat_type)

                    # todo start: 剩余服务时长切换 - 构建固定终端切换结果
                    # 作用：根据当前切换策略生成切换结果，原最大仰角策略仍由该入口兜底。
                    # todo start: 接入/切换波束资源准入 - 固定终端切换候选惰性准入
                    handover_result = self._build_handover_result_(
                        terminal,
                        sat_candidate_list,
                        candidate_admissibility_callback=lambda candidate_info: (
                            self._is_default_beam_candidate_admissible(
                                terminal=terminal,
                                candidate_info=candidate_info,
                                current_satellite_id=sat_id,
                            )
                        ),
                    )
                    # todo end: 接入/切换波束资源准入 - 固定终端切换候选惰性准入
                    # todo end: 剩余服务时长切换 - 构建固定终端切换结果

                    whether_handover_process_occur = self.whether_get_target_sat_for_terminal(sat_id ,terminal, handover_result)
                    if not whether_handover_process_occur:
                        continue

                    # todo start: 接入/切换波束资源准入 - 固定终端成功切换后立即分束
                    old_satellite_id = sat_id
                    old_remaining_service_time_s = getattr(
                        terminal,
                        "current_remaining_service_time_s",
                        None,
                    )
                    self.apply_handover_result_to_terminal(
                        terminal=terminal,
                        handover_result=handover_result,
                    )
                    self._assign_default_beam_bundle_or_raise(terminal)
                    terminal.set_handover_flag(True)
                    # todo end: 接入/切换波束资源准入 - 固定终端成功切换后立即分束

                    # todo start: 接入切换日志输出 - 记录固定终端切换日志
                    # 作用：完整分束成功后，再把真实切换结果追加到 Output_Files 接入切换日志。
                    self._print_and_record_access_handover_log(
                        f"终端{terminal.get_terminal_id()}从卫星{old_satellite_id}切换至卫星{handover_result['selected_satellite_id']}"
                    )
                    # todo end: 接入切换日志输出 - 记录固定终端切换日志
                    # todo start: 剩余服务时长切换 - 打印当前切换策略
                    # 作用：发生真实切换时输出当前策略，便于测试区分最大仰角和剩余服务时长。
                    self._print_and_record_access_handover_log(f"当前切换策略：{getattr(analysis_config, 'handover_policy', 'max_elevation')}")
                    # todo end: 剩余服务时长切换 - 打印当前切换策略
                    # todo start: 剩余服务时长切换 - 临时调试日志
                    # 作用：临时输出触发切换时的当前服务星和目标星剩余服务时长，便于验证门限是否生效。
                    if getattr(analysis_config, "handover_policy", "max_elevation") == "remaining_service_time":
                        policy_params = self._get_current_handover_policy_params()
                        self._print_and_record_access_handover_log(
                            f"当前服务卫星剩余服务时长：{old_remaining_service_time_s} s，"
                            f"切换门限：{policy_params.get('remaining_service_time_threshold_s', None)} s"
                        )
                        self._print_and_record_access_handover_log(f"目标卫星剩余服务时长：{handover_result.get('selected_remaining_service_time_s', None)} s")
                    # todo end: 剩余服务时长切换 - 临时调试日志


    def whether_get_target_sat_for_terminal(self, sat_id ,terminal, handover_result):
        """
        该函数判断返回的切换所需候选卫星列表中有没有合适的卫星供切换，判断条件如下
        （1）：如果返回的选星结果中的"is_selected"为None，说明没有合适的卫星，则此次切换失败，返回False
        （2）：选星列表中的卫星ID和当前终端连接的卫星ID相同，说明不发生切换，返回False
        输入参数：
        terminal： Any
        handover_result，切换结果

        """

        if not handover_result.get("is_selected", False):
            return False
        target_satellite_id = handover_result.get("selected_satellite_id")
        # todo 切换的判断条件就是判断当前终端与连接卫星的仰角低于阈值才进入处理逻辑，考虑后续是否要删除，影响不大
        if target_satellite_id is None or sat_id == target_satellite_id:
            return False
        # 上面两个语句都没问题代表可以进行切换，返回True
        return True

    def select_default_service_beams_for_terminal(self, terminal: Any) -> Tuple[Optional[Any], Optional[Any]]:
        """
        为已经选中服务卫星的终端选择一对临时默认 service 波束。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

        输出参数：
            无。

        返回值：
            Tuple[Optional[Any], Optional[Any]]
                二元组 (tx_beam, rx_beam)。
                tx_beam 为选中的 TransmitBeam 对象或 None；
                rx_beam 为选中的 ReceiveBeam 对象或 None。
                数据格式示例：(TransmitBeam(...), ReceiveBeam(...)) 或 (None, None)。

        功能说明：
            - 当前仅采用“第一个可用 service 波束”作为临时默认规则；
            - 同时为终端选择一个下行发射波束和一个上行接收波束；
            - 本函数只负责选择，不修改终端或波束状态。

        实现思路：
            1. 若终端尚未选中服务卫星，则返回 (None, None)；
            2. 找到对应服务卫星；
            3. 调用 Tx/Rx 波束选择算法分别选择发射波束和接收波束；
            4. 返回 (tx_beam, rx_beam)。
        """
        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        if serving_satellite_id is None:
            return None, None

        satellite = self.get_satellite_by_id(serving_satellite_id)
        if not hasattr(satellite, "get_all_tx_beams") or not callable(getattr(satellite, "get_all_tx_beams")):
            raise AttributeError(
                "Satellite '{}' does not provide callable get_all_tx_beams().".format(serving_satellite_id)
            )

        tx_beam = select_first_available_tx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )
        rx_beam = select_first_available_rx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )

        if tx_beam is None:
            terminal_id = self._get_terminal_id(terminal)
            print("终端{0}在卫星{1}上未分配到可用 Tx service 波束".format(terminal_id, serving_satellite_id))

        if rx_beam is None:
            terminal_id = self._get_terminal_id(terminal)
            print("终端{0}在卫星{1}上未分配到可用 Rx service 波束".format(terminal_id, serving_satellite_id))

        return tx_beam, rx_beam

    def update_beam_coverage_center_for_terminal(self, beam: Any, terminal: Any) -> None:
        """
        将指定 Tx/Rx 波束的覆盖中心更新为终端当前位置附近的跟踪指向位置。

        输入参数：
            beam : Any
                发射波束或接收波束对象。
                数据格式示例：TransmitBeam(...) 或 ReceiveBeam(...)。

            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 从终端对象读取当前位置 LLH 字典；
            2. 从 config_module 中读取 tracking_deviation_deg 和 deviation_random_seed；
               数据格式示例：tracking_deviation_deg = 0.01，deviation_random_seed = 20260623；
            3. 使用当前秒、终端 ID 和波束 ID 生成可复现经纬度随机偏差；
            4. 将经纬度偏差叠加到终端当前位置，经度归一化、纬度截断，高度保持不变；
            5. 调用 beam.set_coverage_center(...)，保持“一波束服务一终端”的覆盖中心跟踪语义。
        """
        # if not hasattr(beam, "set_coverage_center") or not callable(getattr(beam, "set_coverage_center")):
        #     raise AttributeError("Beam does not provide callable set_coverage_center().")

        terminal_position = self._get_position_from_object(
            terminal,
            object_name="terminal",
        )
        # beam.set_coverage_center(terminal_position)
        tracking_deviation_deg = getattr(self.config_module, "tracking_deviation_deg", 0.0)
        deviation_random_seed = getattr(self.config_module, "deviation_random_seed", 0)
        terminal_id = self._get_terminal_id(terminal)
        beam_id = getattr(beam, "beam_id")
        longitude_delta_deg, latitude_delta_deg = generate_tracking_deviation(
            seed=deviation_random_seed,
            time_s=self.current_time,
            terminal_id=terminal_id,
            beam_id=beam_id,
            max_abs_deg=tracking_deviation_deg,
        )
        coverage_center = deepcopy(terminal_position)
        # 修改：经度按模 360 归一化到 [-180, 180)，保证写入波束前处于合法范围。
        coverage_center["longitude_deg"] = (
                (float(coverage_center["longitude_deg"]) + longitude_delta_deg + 180.0) % 360.0
        ) - 180.0
        # 修改：纬度越界时直接截断到极点，不采用跨极反射处理。
        coverage_center["latitude_deg"] = max(
            -90.0,
            min(90.0, float(coverage_center["latitude_deg"]) + latitude_delta_deg),
        )
        coverage_center["altitude_m"] = float(coverage_center["altitude_m"])
        beam.set_coverage_center(coverage_center)

    def update_beam_coverage_center_for_satellite_subpoint(self, beam: Any, satellite: Any) -> None:
        """
        将指定 Tx/Rx 波束的覆盖中心更新为卫星当前星下点。

        输入参数：
            beam : Any
                发射波束或接收波束对象。
                数据格式示例：TransmitBeam(...) 或 ReceiveBeam(...)。

            satellite : Any
                卫星对象。
                数据格式示例：GEOSatellite(system_id="WB1")。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 用于实现 WB1 系统 fixed_subsatellite 信令波束的固定星下点指向策略；
            - 本函数不读取 beam.pointing_direction，仅根据卫星当前 LLH 位置计算覆盖中心；
            - 星下点定义为卫星当前位置的经纬度投影到地面，高度固定为 0.0 m。

        实现思路 / 实现流程：
            1. 从卫星对象读取当前 LLH 位置字典；
            2. 取卫星 longitude_deg 与 latitude_deg；
            3. 构造 altitude_m = 0.0 的 LLH 星下点字典；
            4. 调用 beam.set_coverage_center(...) 更新波束覆盖中心。
        """
        satellite_position = self._get_position_from_object(
            satellite,
            object_name="satellite",
        )
        if satellite_position.get("coordinate_type") != "llh":
            raise ValueError("Satellite position coordinate_type must be 'llh'.")

        for key in ("longitude_deg", "latitude_deg"):
            if key not in satellite_position:
                raise ValueError("Satellite position missing required key '{}'.".format(key))

        subpoint = {
            "coordinate_type": "llh",
            "longitude_deg": float(satellite_position["longitude_deg"]),
            "latitude_deg": float(satellite_position["latitude_deg"]),
            "altitude_m": 0.0,
        }
        beam.set_coverage_center(subpoint)


    def adjust_terminal_beam_pointing_before_snr(
        self,
        terminal: Any,
        satellite: Any,
        beam: Any,
        beam_type: Literal["service", "signaling"],
        beam_direction: Literal["tx", "rx"],
    ) -> None:
        """
        在单个终端 SNR 计算前，根据服务卫星所属系统分发波束指向调整流程。

        输入参数：
            terminal : Any
                当前待计算 SNR 的终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

            satellite : Any
                终端当前服务卫星对象。
                数据格式示例：LEOSatellite(system_id="XW") 或 GEOSatellite(system_id="WB1")。

            beam : Any
                当前待参与 SNR 计算的波束对象。
                数据格式示例：TransmitBeam(...) 或 ReceiveBeam(...)。

            beam_type : Literal["service", "signaling"]
                波束业务类型。
                数据格式示例："service" 表示业务波束，"signaling" 表示信令波束。

            beam_direction : Literal["tx", "rx"]
                波束方向。
                数据格式示例："tx" 表示卫星发射波束，"rx" 表示卫星接收波束。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 当前函数只负责系统分发，不直接实现具体波束指向规则；
            - 根据 satellite.get_system_id() 将指向调整请求转交给对应系统级函数；
            - 通过 beam_type 和 beam_direction 明确区分业务/信令、发射/接收四类波束。

        实现思路 / 实现流程：
            1. 读取服务卫星所属 system_id；
            2. 若 system_id 为 XW/WB1/WB2/REL，则调用对应系统的波束指向调整函数；
            3. 系统级函数根据 beam_type 与 beam_direction 执行具体指向规则；
            4. 若 system_id 不受支持，则抛出 ValueError。
        """
        system_id = satellite.get_system_id()

        if system_id == "XW":
            return self.adjust_xw_terminal_beam_pointing_before_snr(
                terminal=terminal,
                satellite=satellite,
                beam=beam,
                beam_type=beam_type,
                beam_direction=beam_direction,
            )

        if system_id == "WB1":
            return self.adjust_wb1_terminal_beam_pointing_before_snr(
                terminal=terminal,
                satellite=satellite,
                beam=beam,
                beam_type=beam_type,
                beam_direction=beam_direction,
            )

        if system_id == "WB2":
            return self.adjust_wb2_terminal_beam_pointing_before_snr(
                terminal=terminal,
                satellite=satellite,
                beam=beam,
                beam_type=beam_type,
                beam_direction=beam_direction,
            )

        if system_id == "REL":
            return self.adjust_rel_terminal_beam_pointing_before_snr(
                terminal=terminal,
                satellite=satellite,
                beam=beam,
                beam_type=beam_type,
                beam_direction=beam_direction,
            )

        raise ValueError("Unsupported beam pointing system_id: {}".format(system_id))

    def adjust_xw_terminal_beam_pointing_before_snr(
        self,
        terminal: Any,
        satellite: Any,
        beam: Any,
        beam_type: Literal["service", "signaling"],
        beam_direction: Literal["tx", "rx"],
    ) -> None:
        """
        在单个终端 SNR 计算前，执行 XW 系统波束指向调整规则。

        输入参数：
            terminal : Any
                当前待计算 SNR 的终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

            satellite : Any
                终端当前服务卫星对象。
                数据格式示例：LEOSatellite(system_id="XW")。

            beam : Any
                当前待调整指向的波束对象。
                数据格式示例：TransmitBeam(...) 或 ReceiveBeam(...)。

            beam_type : Literal["service", "signaling"]
                波束业务类型。
                数据格式示例："service" 或 "signaling"。

            beam_direction : Literal["tx", "rx"]
                波束方向。
                数据格式示例："tx" 或 "rx"。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 当前 XW 系统业务 Tx/Rx 波束的指向规则均为“指向当前待计算 SNR 的终端”；
            - 当前 XW 系统信令 Tx/Rx 波束的指向规则同样为“指向当前待计算 SNR 的终端”；
            - 当一个信令波束服务多个终端时，在逐终端计算链路指标前临时将 coverage_center 更新为当前终端位置。

        实现思路 / 实现流程：
            1. 根据 beam_type 与 beam_direction 区分业务发射、业务接收、信令发射、信令接收四类波束；
            2. 当前四类分支均调用 update_beam_coverage_center_for_terminal(...)；
            3. 若 beam_type 或 beam_direction 不是受支持取值，则抛出 ValueError。
        """
        if beam_type == "service" and beam_direction == "tx":
            self.update_beam_coverage_center_for_terminal(beam=beam, terminal=terminal)
            return None

        if beam_type == "service" and beam_direction == "rx":
            self.update_beam_coverage_center_for_terminal(beam=beam, terminal=terminal)
            return None

        if beam_type == "signaling" and beam_direction == "tx":
            self.update_beam_coverage_center_for_terminal(beam=beam, terminal=terminal)
            return None

        if beam_type == "signaling" and beam_direction == "rx":
            self.update_beam_coverage_center_for_terminal(beam=beam, terminal=terminal)
            return None

        raise ValueError(
            "Unsupported XW beam pointing mode: beam_type={}, beam_direction={}".format(
                beam_type,
                beam_direction,
            )
        )

    def adjust_wb1_terminal_beam_pointing_before_snr(
        self,
        terminal: Any,
        satellite: Any,
        beam: Any,
        beam_type: Literal["service", "signaling"],
        beam_direction: Literal["tx", "rx"],
    ) -> None:
        """
        在单个终端 SNR 计算前，执行 WB1 系统波束指向调整规则。

        输入参数：
            terminal : Any
                当前待计算 SNR 的终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

            satellite : Any
                终端当前服务卫星对象。
                数据格式示例：GEOSatellite(system_id="WB1")。

            beam : Any
                当前待调整指向的波束对象。
                数据格式示例：TransmitBeam(...) 或 ReceiveBeam(...)。

            beam_type : Literal["service", "signaling"]
                波束业务类型。
                数据格式示例："service" 或 "signaling"。

            beam_direction : Literal["tx", "rx"]
                波束方向。
                数据格式示例："tx" 或 "rx"。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 当前 WB1 系统业务 Tx/Rx 波束的指向规则均为“指向当前待计算 SNR 的终端”；
            - WB1 系统 fixed_subsatellite 信令波束的指向规则为“固定指向卫星当前星下点”；
            - WB1 系统 terminal_tracking 信令波束的指向规则为“指向当前待计算 SNR 的终端”；
            - 信令波束指向策略由 beam.beam_pointing_strategy 字段决定，不读取 pointing_direction。

        实现思路 / 实现流程：
            1. 根据 beam_type 与 beam_direction 区分业务发射、业务接收、信令发射、信令接收四类波束；
            2. 若为业务波束，则调用 update_beam_coverage_center_for_terminal(...) 指向终端；
            3. 若为信令波束，则读取 beam_pointing_strategy；
            4. 若策略为 terminal_tracking，则调用 update_beam_coverage_center_for_terminal(...) 指向终端；
            5. 若策略为 fixed_subsatellite，则调用 update_beam_coverage_center_for_satellite_subpoint(...) 指向星下点；
            6. 若 beam_type、beam_direction 或 beam_pointing_strategy 不是受支持取值，则抛出 ValueError。
        """
        if beam_type == "service" and beam_direction == "tx":
            self.update_beam_coverage_center_for_terminal(beam=beam, terminal=terminal)
            return None

        if beam_type == "service" and beam_direction == "rx":
            self.update_beam_coverage_center_for_terminal(beam=beam, terminal=terminal)
            return None

        if beam_type == "signaling" and beam_direction == "tx":

            beam_pointing_strategy = beam.get_beam_pointing_strategy()

            if beam_pointing_strategy == "terminal_tracking":
                self.update_beam_coverage_center_for_terminal(beam=beam, terminal=terminal)
                return None

            if beam_pointing_strategy == "fixed_subsatellite":
                self.update_beam_coverage_center_for_satellite_subpoint(beam=beam, satellite=satellite)
                return None

            raise ValueError(
                "Unsupported WB1 signaling beam_pointing_strategy: {}".format(beam_pointing_strategy,)
            )

        if beam_type == "signaling" and beam_direction == "rx":

            beam_pointing_strategy = beam.get_beam_pointing_strategy()

            if beam_pointing_strategy == "terminal_tracking":
                self.update_beam_coverage_center_for_terminal(beam=beam, terminal=terminal)
                return None

            if beam_pointing_strategy == "fixed_subsatellite":
                self.update_beam_coverage_center_for_satellite_subpoint(beam=beam, satellite=satellite)
                return None

            raise ValueError(
                "Unsupported WB1 signaling beam_pointing_strategy: {}".format(beam_pointing_strategy,)
            )

        raise ValueError(
            "Unsupported WB1 beam pointing mode: beam_type={}, beam_direction={}".format(
                beam_type,
                beam_direction,
            )
        )

    def adjust_wb2_terminal_beam_pointing_before_snr(
        self,
        terminal: Any,
        satellite: Any,
        beam: Any,
        beam_type: Literal["service", "signaling"],
        beam_direction: Literal["tx", "rx"],
    ) -> None:
        """
        在单个终端 SNR 计算前，执行 WB2 系统波束指向调整规则。

        输入参数：
            terminal : Any
                当前待计算 SNR 的终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

            satellite : Any
                终端当前服务卫星对象。
                数据格式示例：GEOSatellite(system_id="WB2")。

            beam : Any
                当前待调整指向的波束对象。
                数据格式示例：TransmitBeam(...) 或 ReceiveBeam(...)。

            beam_type : Literal["service", "signaling"]
                波束业务类型。
                数据格式示例："service" 或 "signaling"。

            beam_direction : Literal["tx", "rx"]
                波束方向。
                数据格式示例："tx" 或 "rx"。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 当前 WB2 系统业务 Tx/Rx 波束的指向规则均为“指向当前待计算 SNR 的终端”；
            - 当前 WB2 系统信令 Tx/Rx 波束的指向规则均为“固定指向卫星当前星下点”；
            - WB2 系统信令波束不读取 beam_pointing_strategy 字段，统一采用固定星下点策略。

        实现思路 / 实现流程：
            1. 根据 beam_type 与 beam_direction 区分业务发射、业务接收、信令发射、信令接收四类波束；
            2. 若为业务波束，则调用 update_beam_coverage_center_for_terminal(...) 指向终端；
            3. 若为信令波束，则调用 update_beam_coverage_center_for_satellite_subpoint(...) 指向星下点；
            4. 若 beam_type 或 beam_direction 不是受支持取值，则抛出 ValueError。
        """
        if beam_type == "service" and beam_direction == "tx":
            self.update_beam_coverage_center_for_terminal(beam=beam, terminal=terminal)
            return None

        if beam_type == "service" and beam_direction == "rx":
            self.update_beam_coverage_center_for_terminal(beam=beam, terminal=terminal)
            return None

        if beam_type == "signaling" and beam_direction == "tx":
            self.update_beam_coverage_center_for_satellite_subpoint(beam=beam, satellite=satellite)
            return None

        if beam_type == "signaling" and beam_direction == "rx":
            self.update_beam_coverage_center_for_satellite_subpoint(beam=beam, satellite=satellite)
            return None

        raise ValueError(
            "Unsupported WB2 beam pointing mode: beam_type={}, beam_direction={}".format(
                beam_type,
                beam_direction,
            )
        )

    def adjust_rel_terminal_beam_pointing_before_snr(
        self,
        terminal: Any,
        satellite: Any,
        beam: Any,
        beam_type: Literal["service", "signaling"],
        beam_direction: Literal["tx", "rx"],
    ) -> None:
        """
        在单个终端 SNR 计算前，执行 REL 系统波束指向调整规则。

        输入参数：
            terminal : Any
                当前待计算 SNR 的终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

            satellite : Any
                终端当前服务卫星对象。
                数据格式示例：GEOSatellite(system_id="REL")。

            beam : Any
                当前待调整指向的波束对象。
                数据格式示例：TransmitBeam(...) 或 ReceiveBeam(...)。

            beam_type : Literal["service", "signaling"]
                波束业务类型。
                数据格式示例："service" 或 "signaling"。

            beam_direction : Literal["tx", "rx"]
                波束方向。
                数据格式示例："tx" 或 "rx"。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 当前 REL 系统业务 Tx/Rx 波束的指向规则均为“指向当前待计算 SNR 的终端”；
            - 当前 REL 系统信令 Tx/Rx 波束的指向规则均为“固定指向卫星当前星下点”；
            - REL 系统信令波束不读取 beam_pointing_strategy 字段，统一采用固定星下点策略。

        实现思路 / 实现流程：
            1. 根据 beam_type 与 beam_direction 区分业务发射、业务接收、信令发射、信令接收四类波束；
            2. 若为业务波束，则调用 update_beam_coverage_center_for_terminal(...) 指向终端；
            3. 若为信令波束，则调用 update_beam_coverage_center_for_satellite_subpoint(...) 指向星下点；
            4. 若 beam_type 或 beam_direction 不是受支持取值，则抛出 ValueError。
        """
        if beam_type == "service" and beam_direction == "tx":
            self.update_beam_coverage_center_for_terminal(beam=beam, terminal=terminal)
            return None

        if beam_type == "service" and beam_direction == "rx":
            self.update_beam_coverage_center_for_terminal(beam=beam, terminal=terminal)
            return None

        if beam_type == "signaling" and beam_direction == "tx":
            self.update_beam_coverage_center_for_satellite_subpoint(beam=beam, satellite=satellite)
            return None

        if beam_type == "signaling" and beam_direction == "rx":
            self.update_beam_coverage_center_for_satellite_subpoint(beam=beam, satellite=satellite)
            return None

        raise ValueError(
            "Unsupported REL beam pointing mode: beam_type={}, beam_direction={}".format(
                beam_type,
                beam_direction,
            )
        )



    def assign_default_beam_to_terminal(self, terminal: Any) -> None:
        """
        根据终端服务卫星所属系统分发默认业务波束分配流程。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 读取终端当前服务卫星；
            - 根据服务卫星所属 system_id 分发到对应系统的默认业务波束分配函数；
            - 当前支持 XW、WB1、WB2、REL 四个系统；
            - 当前函数本身不直接执行具体波束选择和服务关系写回。

        实现思路 / 实现流程：
            1. 读取 terminal.serving_satellite_id；
            2. 若终端当前没有服务卫星，则直接返回；
            3. 根据服务卫星 ID 获取卫星对象；
            4. 读取卫星所属系统 system_id；
            5. 根据 system_id 调用对应系统的默认业务波束分配函数。
        """
        # self._clear_terminal_beam_relationship_only(terminal)  # 这行代码可以被注释，因为在切换处已经完成了彻底清理，在初始波束分配阶段无需清理

        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        if serving_satellite_id is None:
            return None

        satellite = self.get_satellite_by_id(serving_satellite_id)

        system_id = satellite.get_system_id()

        if system_id == "XW":
            return self.assign_xw_default_beam_to_terminal(
                terminal=terminal,
                satellite=satellite,
            )

        if system_id == "WB1":
            return self.assign_wb1_default_beam_to_terminal(
                terminal=terminal,
                satellite=satellite,
            )

        if system_id == "WB2":
            return self.assign_wb2_default_beam_to_terminal(
                terminal=terminal,
                satellite=satellite,
            )

        if system_id == "REL":
            return self.assign_rel_default_beam_to_terminal(
                terminal=terminal,
                satellite=satellite,
            )

        raise ValueError("Unsupported beam assignment system_id: {}".format(system_id))


    def assign_xw_default_beam_to_terminal(self, terminal: Any, satellite: Any) -> None:
        """
        为 XW 系统服务卫星上的终端分配默认业务 Tx/Rx 波束和信令 Tx/Rx 波束。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            satellite : Any
                终端当前服务卫星对象。
                数据格式示例：LEOSatellite(system_id="XW")。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 当前 XW 系统采用“第一个可用 service 波束”作为默认业务波束分配规则；
            - 当前 XW 系统采用“负载最轻的可用 signaling 波束”作为默认信令波束分配规则；
            - 同时为终端选择下行业务发射波束、上行业务接收波束、下行信令发射波束和上行信令接收波束；
            - 当前规则要求同一类波束的 Tx/Rx 必须同时选中才算该类波束分配成功；
            - 信令波束分配不受业务波束分配结果约束；
            - 业务波束分配受信令波束分配结果约束：若信令波束分配失败，业务波束也视为分配失败；
            - 分配成功后写回终端服务波束 ID，并维护波束侧 served_terminal_ids；
            - 业务波束分配成功后将 is_active 置为 False，信令波束保持 is_active 为 True。

        实现思路 / 实现流程：
            1. 校验卫星对象提供 get_all_tx_beams() 和 get_all_rx_beams()；
            2. 调用业务 Tx/Rx 波束选择函数和信令 Tx/Rx 波束选择函数；
            3. 先判断信令 Tx/Rx 是否同时选中，若成功则建立信令波束服务关系；
            4. 再判断业务 Tx/Rx 是否同时选中，并结合信令分配结果判断业务波束是否成功；
            5. 若业务波束分配成功，则建立业务波束服务关系并占用业务波束；
            6. 若业务波束分配失败，则清空终端业务波束 ID，但不影响已成功建立的信令波束关系。

        说明：
            当前逻辑仅为第一版占位逻辑，不应视为正式波束选择算法。
        """
        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        if not hasattr(satellite, "get_all_tx_beams") or not callable(getattr(satellite, "get_all_tx_beams")):
            raise AttributeError(
                "Satellite '{}' does not provide callable get_all_tx_beams().".format(serving_satellite_id)
            )
        if not hasattr(satellite, "get_all_rx_beams") or not callable(getattr(satellite, "get_all_rx_beams")):
            raise AttributeError(
                "Satellite '{}' does not provide callable get_all_rx_beams().".format(serving_satellite_id)
            )

        service_tx_beam = select_first_available_tx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )
        service_rx_beam = select_first_available_rx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )
        signaling_tx_beam = select_least_loaded_available_signaling_tx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )
        signaling_rx_beam = select_least_loaded_available_signaling_rx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )

        terminal_id = self._get_terminal_id(terminal)

        if service_tx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Tx service 波束".format(terminal_id, serving_satellite_id))

        if service_rx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Rx service 波束".format(terminal_id, serving_satellite_id))

        if signaling_tx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Tx signaling 波束".format(terminal_id, serving_satellite_id))

        if signaling_rx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Rx signaling 波束".format(terminal_id, serving_satellite_id))

        # print(beam)
        # todo 波束选中判断逻辑需再讨论，目前 XW 系统要求业务 Tx/Rx 和信令 Tx/Rx 都选中才算是选中波束
        signaling_beam_allocated = signaling_tx_beam is not None and signaling_rx_beam is not None
        service_beam_selected = service_tx_beam is not None and service_rx_beam is not None
        service_beam_allocated = service_beam_selected and signaling_beam_allocated

        if signaling_beam_allocated:
            signaling_tx_beam_id = getattr(signaling_tx_beam, "beam_id", None)
            signaling_rx_beam_id = getattr(signaling_rx_beam, "beam_id", None)
            terminal.set_serving_downlink_signaling_tx_beam_id(signaling_tx_beam_id)
            terminal.set_serving_uplink_signaling_rx_beam_id(signaling_rx_beam_id)
            signaling_tx_beam.add_served_terminal(terminal_id)
            signaling_rx_beam.add_served_terminal(terminal_id)
        else:
            terminal.set_serving_downlink_signaling_tx_beam_id(None)
            terminal.set_serving_uplink_signaling_rx_beam_id(None)


        # todo 波束选中判断逻辑需再讨论，目前 XW 系统业务波束成功受信令波束成功约束
        if not service_beam_allocated:
            self._set_terminal_serving_downlink_tx_beam_id(terminal, None)  # todo 可简化，无需编写新函数
            self._set_terminal_serving_uplink_rx_beam_id(terminal, None)  # todo 可简化，无需编写新函数
            # self._set_terminal_current_downlink_snr_db(terminal, None)  # 这行代码可以被注释
            # self._set_terminal_current_downlink_eirp_dbw(terminal, None)
            # self._set_terminal_current_downlink_g_over_t_db_per_k(terminal, None)
            # self._set_terminal_current_downlink_tx_gain_db(terminal, None)
            # self._set_terminal_current_downlink_rx_gain_db(terminal, None)
            # self._set_terminal_current_downlink_path_loss_db(terminal, None)
            return

        service_tx_beam_id = getattr(service_tx_beam, "beam_id", None)
        service_rx_beam_id = getattr(service_rx_beam, "beam_id", None)
        # if not isinstance(service_tx_beam_id, str) or service_tx_beam_id == "":
        #     raise ValueError("Selected service_tx_beam must provide non-empty string beam_id.")
        # if not isinstance(service_rx_beam_id, str) or service_rx_beam_id == "":
        #     raise ValueError("Selected service_rx_beam must provide non-empty string beam_id.")

        # self.update_beam_coverage_center_for_terminal(beam=service_tx_beam, terminal=terminal)    # 这行代码可以移除，因为仿真主流程中，在波束分配后会统一调整波束覆盖中心（凝视终端）
        # self.update_beam_coverage_center_for_terminal(beam=service_rx_beam, terminal=terminal)    # 这行代码可以移除，因为仿真主流程中，在波束分配后会统一调整波束覆盖中心（凝视终端）
        self._set_terminal_serving_downlink_tx_beam_id(terminal, service_tx_beam_id)  # todo 可简化，无需编写新函数
        self._set_terminal_serving_uplink_rx_beam_id(terminal, service_rx_beam_id)  # todo 可简化，无需编写新函数
        self._add_terminal_to_beam_served_list(beam=service_tx_beam, terminal_id=terminal_id)
        self._add_terminal_to_beam_served_list(beam=service_rx_beam, terminal_id=terminal_id)

        service_tx_beam.is_active = False
        service_rx_beam.is_active = False

        # print("终端位置：", getattr(terminal, "position", None))
        # print("发射波位：", getattr(service_tx_beam, "coverage_center", None))
        # print("接收波位：", getattr(service_rx_beam, "coverage_center", None))

    def assign_wb1_default_beam_to_terminal(self, terminal: Any, satellite: Any) -> None:
        """
        为 WB1 系统服务卫星上的终端分配默认业务 Tx/Rx 波束和信令 Tx/Rx 波束。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            satellite : Any
                终端当前服务卫星对象。
                数据格式示例：GEOSatellite(system_id="WB1")。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 当前 WB1 系统采用“第一个可用 service 波束”作为默认业务波束分配规则；
            - 当前 WB1 系统采用“负载最轻的可用 signaling 波束”作为默认信令波束分配规则；
            - 分配时不区分 fixed_subsatellite 与 terminal_tracking 两类信令波束；
            - 当前规则要求同一类波束的 Tx/Rx 必须同时选中才算该类波束分配成功；
            - 信令波束分配不受业务波束分配结果约束；
            - 业务波束分配受信令波束分配结果约束：若信令波束分配失败，业务波束也视为分配失败；
            - 业务波束分配成功后将 is_active 置为 False，信令波束保持 is_active 为 True。

        实现思路 / 实现流程：
            1. 校验卫星对象提供 get_all_tx_beams() 和 get_all_rx_beams()；
            2. 调用业务 Tx/Rx 波束选择函数和信令 Tx/Rx 波束选择函数；
            3. 先判断信令 Tx/Rx 是否同时选中，若成功则建立信令波束服务关系；
            4. 再判断业务 Tx/Rx 是否同时选中，并结合信令分配结果判断业务波束是否成功；
            5. 若业务波束分配成功，则建立业务波束服务关系并占用业务波束；
            6. 若业务波束分配失败，则清空终端业务波束 ID，但不影响已成功建立的信令波束关系。
        """
        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        if not hasattr(satellite, "get_all_tx_beams") or not callable(getattr(satellite, "get_all_tx_beams")):
            raise AttributeError(
                "Satellite '{}' does not provide callable get_all_tx_beams().".format(serving_satellite_id)
            )
        if not hasattr(satellite, "get_all_rx_beams") or not callable(getattr(satellite, "get_all_rx_beams")):
            raise AttributeError(
                "Satellite '{}' does not provide callable get_all_rx_beams().".format(serving_satellite_id)
            )

        service_tx_beam = select_first_available_tx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )
        service_rx_beam = select_first_available_rx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )
        signaling_tx_beam = select_least_loaded_available_signaling_tx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )
        signaling_rx_beam = select_least_loaded_available_signaling_rx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )

        terminal_id = self._get_terminal_id(terminal)

        if service_tx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Tx service 波束".format(terminal_id, serving_satellite_id))

        if service_rx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Rx service 波束".format(terminal_id, serving_satellite_id))

        if signaling_tx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Tx signaling 波束".format(terminal_id, serving_satellite_id))

        if signaling_rx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Rx signaling 波束".format(terminal_id, serving_satellite_id))

        signaling_beam_allocated = signaling_tx_beam is not None and signaling_rx_beam is not None
        service_beam_selected = service_tx_beam is not None and service_rx_beam is not None
        service_beam_allocated = service_beam_selected and signaling_beam_allocated

        if signaling_beam_allocated:
            signaling_tx_beam_id = getattr(signaling_tx_beam, "beam_id", None)
            signaling_rx_beam_id = getattr(signaling_rx_beam, "beam_id", None)
            terminal.set_serving_downlink_signaling_tx_beam_id(signaling_tx_beam_id)
            terminal.set_serving_uplink_signaling_rx_beam_id(signaling_rx_beam_id)
            signaling_tx_beam.add_served_terminal(terminal_id)
            signaling_rx_beam.add_served_terminal(terminal_id)
        else:
            terminal.set_serving_downlink_signaling_tx_beam_id(None)
            terminal.set_serving_uplink_signaling_rx_beam_id(None)

        # print(beam)
        # todo 波束选中判断逻辑需再讨论，目前 XW 系统业务波束成功受信令波束成功约束
        if not service_beam_allocated:
            self._set_terminal_serving_downlink_tx_beam_id(terminal, None)  # todo 可简化，无需编写新函数
            self._set_terminal_serving_uplink_rx_beam_id(terminal, None)  # todo 可简化，无需编写新函数
            # self._set_terminal_current_downlink_snr_db(terminal, None)  # 这行代码可以被注释
            # self._set_terminal_current_downlink_eirp_dbw(terminal, None)
            # self._set_terminal_current_downlink_g_over_t_db_per_k(terminal, None)
            # self._set_terminal_current_downlink_tx_gain_db(terminal, None)
            # self._set_terminal_current_downlink_rx_gain_db(terminal, None)
            # self._set_terminal_current_downlink_path_loss_db(terminal, None)
            return

        service_tx_beam_id = getattr(service_tx_beam, "beam_id", None)
        service_rx_beam_id = getattr(service_rx_beam, "beam_id", None)
        # if not isinstance(service_tx_beam_id, str) or service_tx_beam_id == "":
        #     raise ValueError("Selected service_tx_beam must provide non-empty string beam_id.")
        # if not isinstance(service_rx_beam_id, str) or service_rx_beam_id == "":
        #     raise ValueError("Selected service_rx_beam must provide non-empty string beam_id.")

        # self.update_beam_coverage_center_for_terminal(beam=service_tx_beam, terminal=terminal)    # 这行代码可以移除，因为仿真主流程中，在波束分配后会统一调整波束覆盖中心（凝视终端）
        # self.update_beam_coverage_center_for_terminal(beam=service_rx_beam, terminal=terminal)    # 这行代码可以移除，因为仿真主流程中，在波束分配后会统一调整波束覆盖中心（凝视终端）
        self._set_terminal_serving_downlink_tx_beam_id(terminal, service_tx_beam_id)  # todo 可简化，无需编写新函数
        self._set_terminal_serving_uplink_rx_beam_id(terminal, service_rx_beam_id)  # todo 可简化，无需编写新函数
        self._add_terminal_to_beam_served_list(beam=service_tx_beam, terminal_id=terminal_id)
        self._add_terminal_to_beam_served_list(beam=service_rx_beam, terminal_id=terminal_id)

        service_tx_beam.is_active = False
        service_rx_beam.is_active = False

        # print("终端位置：", getattr(terminal, "position", None))
        # print("发射波位：", getattr(service_tx_beam, "coverage_center", None))
        # print("接收波位：", getattr(service_rx_beam, "coverage_center", None))

    def assign_wb2_default_beam_to_terminal(self, terminal: Any, satellite: Any) -> None:
        """
        为 WB2 系统服务卫星上的终端分配默认业务 Tx/Rx 波束和信令 Tx/Rx 波束。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            satellite : Any
                终端当前服务卫星对象。
                数据格式示例：GEOSatellite(system_id="WB2")。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 当前 WB2 系统采用“第一个可用 service 波束”作为默认业务波束分配规则；
            - 当前 WB2 系统采用“负载最轻的可用 signaling 波束”作为默认信令波束分配规则；
            - 同时为终端选择下行业务发射波束、上行业务接收波束、下行信令发射波束和上行信令接收波束；
            - 当前规则要求同一类波束的 Tx/Rx 必须同时选中才算该类波束分配成功；
            - 信令波束分配不受业务波束分配结果约束；
            - 业务波束分配受信令波束分配结果约束：若信令波束分配失败，业务波束也视为分配失败；
            - 业务波束分配成功后将 is_active 置为 False，信令波束保持 is_active 为 True。

        实现思路 / 实现流程：
            1. 校验卫星对象提供 get_all_tx_beams() 和 get_all_rx_beams()；
            2. 调用业务 Tx/Rx 波束选择函数和信令 Tx/Rx 波束选择函数；
            3. 先判断信令 Tx/Rx 是否同时选中，若成功则建立信令波束服务关系；
            4. 再判断业务 Tx/Rx 是否同时选中，并结合信令分配结果判断业务波束是否成功；
            5. 若业务波束分配成功，则建立业务波束服务关系并占用业务波束；
            6. 若业务波束分配失败，则清空终端业务波束 ID，但不影响已成功建立的信令波束关系。
        """
        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        if not hasattr(satellite, "get_all_tx_beams") or not callable(getattr(satellite, "get_all_tx_beams")):
            raise AttributeError(
                "Satellite '{}' does not provide callable get_all_tx_beams().".format(serving_satellite_id)
            )
        if not hasattr(satellite, "get_all_rx_beams") or not callable(getattr(satellite, "get_all_rx_beams")):
            raise AttributeError(
                "Satellite '{}' does not provide callable get_all_rx_beams().".format(serving_satellite_id)
            )

        service_tx_beam = select_first_available_tx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )
        service_rx_beam = select_first_available_rx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )
        signaling_tx_beam = select_least_loaded_available_signaling_tx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )
        signaling_rx_beam = select_least_loaded_available_signaling_rx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )

        terminal_id = self._get_terminal_id(terminal)

        if service_tx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Tx service 波束".format(terminal_id, serving_satellite_id))

        if service_rx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Rx service 波束".format(terminal_id, serving_satellite_id))

        if signaling_tx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Tx signaling 波束".format(terminal_id, serving_satellite_id))

        if signaling_rx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Rx signaling 波束".format(terminal_id, serving_satellite_id))

        # print(beam)
        # todo 波束选中判断逻辑需再讨论，目前 WB2 系统要求业务 Tx/Rx 和信令 Tx/Rx 都选中才算是选中波束
        signaling_beam_allocated = signaling_tx_beam is not None and signaling_rx_beam is not None
        service_beam_selected = service_tx_beam is not None and service_rx_beam is not None
        service_beam_allocated = service_beam_selected and signaling_beam_allocated

        if signaling_beam_allocated:
            signaling_tx_beam_id = getattr(signaling_tx_beam, "beam_id", None)
            signaling_rx_beam_id = getattr(signaling_rx_beam, "beam_id", None)
            terminal.set_serving_downlink_signaling_tx_beam_id(signaling_tx_beam_id)
            terminal.set_serving_uplink_signaling_rx_beam_id(signaling_rx_beam_id)
            signaling_tx_beam.add_served_terminal(terminal_id)
            signaling_rx_beam.add_served_terminal(terminal_id)
        else:
            terminal.set_serving_downlink_signaling_tx_beam_id(None)
            terminal.set_serving_uplink_signaling_rx_beam_id(None)

        # todo 波束选中判断逻辑需再讨论，目前 WB2 系统业务波束成功受信令波束成功约束
        if not service_beam_allocated:
            self._set_terminal_serving_downlink_tx_beam_id(terminal, None)  # todo 可简化，无需编写新函数
            self._set_terminal_serving_uplink_rx_beam_id(terminal, None)  # todo 可简化，无需编写新函数
            # self._set_terminal_current_downlink_snr_db(terminal, None)  # 这行代码可以被注释
            # self._set_terminal_current_downlink_eirp_dbw(terminal, None)
            # self._set_terminal_current_downlink_g_over_t_db_per_k(terminal, None)
            # self._set_terminal_current_downlink_tx_gain_db(terminal, None)
            # self._set_terminal_current_downlink_rx_gain_db(terminal, None)
            # self._set_terminal_current_downlink_path_loss_db(terminal, None)
            return

        service_tx_beam_id = getattr(service_tx_beam, "beam_id", None)
        service_rx_beam_id = getattr(service_rx_beam, "beam_id", None)
        # if not isinstance(service_tx_beam_id, str) or service_tx_beam_id == "":
        #     raise ValueError("Selected service_tx_beam must provide non-empty string beam_id.")
        # if not isinstance(service_rx_beam_id, str) or service_rx_beam_id == "":
        #     raise ValueError("Selected service_rx_beam must provide non-empty string beam_id.")

        # self.update_beam_coverage_center_for_terminal(beam=service_tx_beam, terminal=terminal)    # 这行代码可以移除，因为仿真主流程中，在波束分配后会统一调整波束覆盖中心（凝视终端）
        # self.update_beam_coverage_center_for_terminal(beam=service_rx_beam, terminal=terminal)    # 这行代码可以移除，因为仿真主流程中，在波束分配后会统一调整波束覆盖中心（凝视终端）
        self._set_terminal_serving_downlink_tx_beam_id(terminal, service_tx_beam_id)  # todo 可简化，无需编写新函数
        self._set_terminal_serving_uplink_rx_beam_id(terminal, service_rx_beam_id)  # todo 可简化，无需编写新函数
        self._add_terminal_to_beam_served_list(beam=service_tx_beam, terminal_id=terminal_id)
        self._add_terminal_to_beam_served_list(beam=service_rx_beam, terminal_id=terminal_id)

        service_tx_beam.is_active = False
        service_rx_beam.is_active = False

        # print("终端位置：", getattr(terminal, "position", None))
        # print("发射波位：", getattr(service_tx_beam, "coverage_center", None))
        # print("接收波位：", getattr(service_rx_beam, "coverage_center", None))

    def assign_rel_default_beam_to_terminal(self, terminal: Any, satellite: Any) -> None:
        """
        为 REL 系统服务卫星上的终端分配默认业务 Tx/Rx 波束和信令 Tx/Rx 波束。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            satellite : Any
                终端当前服务卫星对象。
                数据格式示例：GEOSatellite(system_id="REL")。

        输出参数：
            无。

        返回值：
            None

            数据格式示例：None。

        功能说明：
            - 当前 REL 系统采用“第一个可用 service 波束”作为默认业务波束分配规则；
            - 当前 REL 系统采用“负载最轻的可用 signaling 波束”作为默认信令波束分配规则；
            - 同时为终端选择下行业务发射波束、上行业务接收波束、下行信令发射波束和上行信令接收波束；
            - 当前规则要求同一类波束的 Tx/Rx 必须同时选中才算该类波束分配成功；
            - 信令波束分配不受业务波束分配结果约束；
            - 业务波束分配受信令波束分配结果约束：若信令波束分配失败，业务波束也视为分配失败；
            - 业务波束分配成功后将 is_active 置为 False，信令波束保持 is_active 为 True。

        实现思路 / 实现流程：
            1. 校验卫星对象提供 get_all_tx_beams() 和 get_all_rx_beams()；
            2. 调用业务 Tx/Rx 波束选择函数和信令 Tx/Rx 波束选择函数；
            3. 先判断信令 Tx/Rx 是否同时选中，若成功则建立信令波束服务关系；
            4. 再判断业务 Tx/Rx 是否同时选中，并结合信令分配结果判断业务波束是否成功；
            5. 若业务波束分配成功，则建立业务波束服务关系并占用业务波束；
            6. 若业务波束分配失败，则清空终端业务波束 ID，但不影响已成功建立的信令波束关系。
        """
        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        if not hasattr(satellite, "get_all_tx_beams") or not callable(getattr(satellite, "get_all_tx_beams")):
            raise AttributeError(
                "Satellite '{}' does not provide callable get_all_tx_beams().".format(serving_satellite_id)
            )
        if not hasattr(satellite, "get_all_rx_beams") or not callable(getattr(satellite, "get_all_rx_beams")):
            raise AttributeError(
                "Satellite '{}' does not provide callable get_all_rx_beams().".format(serving_satellite_id)
            )

        service_tx_beam = select_first_available_tx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )
        service_rx_beam = select_first_available_rx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )
        signaling_tx_beam = select_least_loaded_available_signaling_tx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )
        signaling_rx_beam = select_least_loaded_available_signaling_rx_beam_for_terminal(
            terminal=terminal,
            satellite=satellite,
        )

        terminal_id = self._get_terminal_id(terminal)

        if service_tx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Tx service 波束".format(terminal_id, serving_satellite_id))

        if service_rx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Rx service 波束".format(terminal_id, serving_satellite_id))

        if signaling_tx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Tx signaling 波束".format(terminal_id, serving_satellite_id))

        if signaling_rx_beam is None:
            print("终端{0}在卫星{1}上未分配到可用 Rx signaling 波束".format(terminal_id, serving_satellite_id))

        # print(beam)
        # todo 波束选中判断逻辑需再讨论，目前 REL 系统要求业务 Tx/Rx 和信令 Tx/Rx 都选中才算是选中波束
        signaling_beam_allocated = signaling_tx_beam is not None and signaling_rx_beam is not None
        service_beam_selected = service_tx_beam is not None and service_rx_beam is not None
        service_beam_allocated = service_beam_selected and signaling_beam_allocated

        if signaling_beam_allocated:
            signaling_tx_beam_id = getattr(signaling_tx_beam, "beam_id", None)
            signaling_rx_beam_id = getattr(signaling_rx_beam, "beam_id", None)
            terminal.set_serving_downlink_signaling_tx_beam_id(signaling_tx_beam_id)
            terminal.set_serving_uplink_signaling_rx_beam_id(signaling_rx_beam_id)
            signaling_tx_beam.add_served_terminal(terminal_id)
            signaling_rx_beam.add_served_terminal(terminal_id)
        else:
            terminal.set_serving_downlink_signaling_tx_beam_id(None)
            terminal.set_serving_uplink_signaling_rx_beam_id(None)

        # todo 波束选中判断逻辑需再讨论，目前 REL 系统业务波束成功受信令波束成功约束
        if not service_beam_allocated:
            self._set_terminal_serving_downlink_tx_beam_id(terminal, None)  # todo 可简化，无需编写新函数
            self._set_terminal_serving_uplink_rx_beam_id(terminal, None)  # todo 可简化，无需编写新函数
            # self._set_terminal_current_downlink_snr_db(terminal, None)  # 这行代码可以被注释
            # self._set_terminal_current_downlink_eirp_dbw(terminal, None)
            # self._set_terminal_current_downlink_g_over_t_db_per_k(terminal, None)
            # self._set_terminal_current_downlink_tx_gain_db(terminal, None)
            # self._set_terminal_current_downlink_rx_gain_db(terminal, None)
            # self._set_terminal_current_downlink_path_loss_db(terminal, None)
            return

        service_tx_beam_id = getattr(service_tx_beam, "beam_id", None)
        service_rx_beam_id = getattr(service_rx_beam, "beam_id", None)
        # if not isinstance(service_tx_beam_id, str) or service_tx_beam_id == "":
        #     raise ValueError("Selected service_tx_beam must provide non-empty string beam_id.")
        # if not isinstance(service_rx_beam_id, str) or service_rx_beam_id == "":
        #     raise ValueError("Selected service_rx_beam must provide non-empty string beam_id.")

        # self.update_beam_coverage_center_for_terminal(beam=service_tx_beam, terminal=terminal)    # 这行代码可以移除，因为仿真主流程中，在波束分配后会统一调整波束覆盖中心（凝视终端）
        # self.update_beam_coverage_center_for_terminal(beam=service_rx_beam, terminal=terminal)    # 这行代码可以移除，因为仿真主流程中，在波束分配后会统一调整波束覆盖中心（凝视终端）
        self._set_terminal_serving_downlink_tx_beam_id(terminal, service_tx_beam_id)  # todo 可简化，无需编写新函数
        self._set_terminal_serving_uplink_rx_beam_id(terminal, service_rx_beam_id)  # todo 可简化，无需编写新函数
        self._add_terminal_to_beam_served_list(beam=service_tx_beam, terminal_id=terminal_id)
        self._add_terminal_to_beam_served_list(beam=service_rx_beam, terminal_id=terminal_id)

        service_tx_beam.is_active = False
        service_rx_beam.is_active = False

        # print("终端位置：", getattr(terminal, "position", None))
        # print("发射波位：", getattr(service_tx_beam, "coverage_center", None))
        # print("接收波位：", getattr(service_rx_beam, "coverage_center", None))



    def assign_default_beams_for_all_terminals(self) -> None:

        self.assign_default_beams_for_flying_terminals()
        self.assign_default_beams_for_fixed_terminals()

        return None

    def assign_default_beams_for_handover_terminals(self) -> None:
        """
        仅为当前时间步内发生切换的终端分配默认波束。
        """
        self.assign_default_beams_for_handover_flying_terminals()
        self.assign_default_beams_for_handover_fixed_terminals()

        return None

    def assign_default_beams_for_flying_terminals(self) -> None:
        """
        遍历全部飞行终端，为已选中服务卫星的终端分配临时默认波束。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 遍历 flying_terminal_map.values()；
            2. 对每个终端调用 assign_default_beam_to_terminal(...)。
        """
        for terminal in self.flying_terminal_map.values():
            self.assign_default_beam_to_terminal(terminal)

    def assign_default_beams_for_handover_flying_terminals(self) -> None:
        """
        仅为当前时间步内发生切换的飞行终端分配默认波束。
        """
        for terminal in self.flying_terminal_map.values():
            if terminal.get_handover_flag() is not True:
                continue
            if self._get_terminal_serving_satellite_id(terminal) is None:
                continue
            self.assign_default_beam_to_terminal(terminal)


    def assign_default_beams_for_fixed_terminals(self) -> None:
        """
        遍历全部固定终端，为已选中服务卫星的终端分配临时默认波束。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 遍历 fixed_terminal_map.values()；
            2. 对每个终端调用 assign_default_beam_to_terminal(...)。
        """
        for terminal in self.fixed_terminal_map.values():
            self.assign_default_beam_to_terminal(terminal)

    # todo start: TTC 测控站初始波束分配 - 复用固定终端的单节点分配逻辑
    def assign_default_beams_for_ttc_stations(self) -> None:
        """
        遍历全部测控站，为已选中服务卫星的测控站分配初始波束。

        输入参数：
            无；从 self.ttc_station_map 读取测控站对象。
            格式示例：{"TTC_Station_0": TTCStation(...)}。

        输出参数：
            无。
            格式示例：无。

        返回值：
            None
                格式示例：None。

        功能说明：
            复用固定终端正在使用的 assign_default_beam_to_terminal()，为测控站
            选择并占用业务 Tx/Rx 波束和信令 Tx/Rx 波束；不执行接入选择、
            切换判断、带宽分配或 SNR 计算。

        实现思路 / 实现流程：
            1. 按 ttc_station_map 的顺序遍历全部测控站；
            2. 对每个测控站调用通用单节点波束分配函数；
            3. 若测控站没有 serving_satellite_id，通用函数会直接返回；
            4. 若已有服务卫星，则按 XW、WB1、WB2、REL 的现有规则完成分配。
        """
        for station in self.ttc_station_map.values():
            self.assign_default_beam_to_terminal(station)

        return None
    # todo end: TTC 测控站初始波束分配 - 复用固定终端的单节点分配逻辑

    def assign_default_beams_for_handover_fixed_terminals(self) -> None:
        """
        仅为当前时间步内发生切换的固定终端分配默认波束。
        """
        for terminal in self.fixed_terminal_map.values():
            if terminal.get_handover_flag() is not True:
                continue
            if self._get_terminal_serving_satellite_id(terminal) is None:
                continue
            self.assign_default_beam_to_terminal(terminal)

    # todo start: TTC 测控站切换后波束重新分配 - 复用固定终端逻辑
    def assign_default_beams_for_handover_ttc_stations(self) -> None:
        """
        仅为当前时间步内发生卫星切换的测控站重新分配波束。

        输入参数：
            无；从 self.ttc_station_map 读取测控站对象及其切换状态。
            格式示例：{"TTC_Station_0": TTCStation(...)}。

        输出参数：
            无。
            格式示例：无。

        返回值：
            None
                格式示例：None。

        功能说明：
            复用固定终端的切换后波束分配逻辑，只为 handover_flag 为 True
            且已经写入新 serving_satellite_id 的测控站重新分配业务 Tx/Rx
            波束和信令 Tx/Rx 波束；不执行接入选择、切换判断或旧波束释放。

        实现思路 / 实现流程：
            1. 遍历 ttc_station_map；
            2. 跳过本时间步未发生切换的测控站；
            3. 跳过尚未写入新服务卫星的测控站；
            4. 对满足条件的测控站调用现有通用单节点波束分配函数。

        调用前置条件：
            接入切换模块已经释放旧卫星波束、更新 serving_satellite_id，
            并将 handover_flag 设置为 True。
        """
        for station in self.ttc_station_map.values():
            if station.get_handover_flag() is not True:
                continue
            if self._get_terminal_serving_satellite_id(station) is None:
                continue
            self.assign_default_beam_to_terminal(station)

        return None
    # todo end: TTC 测控站切换后波束重新分配 - 复用固定终端逻辑


    def reset_handover_flags_for_all_terminals(self) -> None:
        """
        在每个时间步开始时统一清空全部终端的切换标志。
        """
        self.reset_handover_flags_for_flying_terminals()
        self.reset_handover_flags_for_fixed_terminals()

        return None

    def reset_handover_flags_for_flying_terminals(self) -> None:
        """
        清空全部飞行终端的切换标志。
        """
        for terminal in self.flying_terminal_map.values():
            terminal.set_handover_flag(False)

    def reset_handover_flags_for_fixed_terminals(self) -> None:
        """
        清空全部固定终端的切换标志。
        """
        for terminal in self.fixed_terminal_map.values():
            terminal.set_handover_flag(False)

    def refresh_serving_beam_coverage_centers_for_all_terminals(self) -> None:
        """
        刷新全部已建立 Tx/Rx 波束服务关系的终端对应波束覆盖中心。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 刷新全部飞行终端当前服务 Tx/Rx 波束的覆盖中心；
            2. 刷新全部固定终端当前服务 Tx/Rx 波束的覆盖中心。
        """
        self.refresh_serving_beam_coverage_centers_for_flying_terminals()
        self.refresh_serving_beam_coverage_centers_for_fixed_terminals()

        return None

    def refresh_serving_tx_rx_beam_coverage_centers_for_terminal(self, terminal: Any) -> None:
        """
        刷新单个终端当前服务 Tx/Rx 波束的覆盖中心。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 读取终端当前服务卫星 ID、下行 Tx 波束 ID 和上行 Rx 波束 ID；
            2. 若不存在服务卫星，则直接返回；
            3. 若存在下行 Tx 波束 ID，则获取对应 TransmitBeam 并将其覆盖中心更新为终端位置；
            4. 若存在上行 Rx 波束 ID，则获取对应 ReceiveBeam 并将其覆盖中心更新为终端位置。
        """
        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        if serving_satellite_id is None:
            return None

        serving_downlink_tx_beam_id = self._get_terminal_serving_downlink_tx_beam_id(terminal)  # todo 可简化，无需编写新函数
        serving_uplink_rx_beam_id = self._get_terminal_serving_uplink_rx_beam_id(terminal)  # todo 可简化，无需编写新函数

        if serving_downlink_tx_beam_id is not None:
            tx_beam = self.get_tx_beam_by_satellite_and_beam_id(
                serving_satellite_id,
                serving_downlink_tx_beam_id,
            )
            self.update_beam_coverage_center_for_terminal(beam=tx_beam, terminal=terminal)

        if serving_uplink_rx_beam_id is not None:
            rx_beam = self.get_rx_beam_by_satellite_and_beam_id(
                serving_satellite_id,
                serving_uplink_rx_beam_id,
            )
            self.update_beam_coverage_center_for_terminal(beam=rx_beam, terminal=terminal)

        return None


    def refresh_serving_beam_coverage_centers_for_flying_terminals(self) -> None:
        """
        刷新全部飞行终端当前服务 Tx/Rx 波束的覆盖中心。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            遍历 flying_terminal_map.values()，逐个刷新终端当前服务 Tx/Rx 波束覆盖中心。
        """
        for terminal in self.flying_terminal_map.values():
            self.refresh_serving_tx_rx_beam_coverage_centers_for_terminal(terminal)

    def refresh_serving_beam_coverage_centers_for_fixed_terminals(self) -> None:
        """
        刷新全部固定终端当前服务 Tx/Rx 波束的覆盖中心。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            遍历 fixed_terminal_map.values()，逐个刷新终端当前服务 Tx/Rx 波束覆盖中心。
        """
        for terminal in self.fixed_terminal_map.values():
            self.refresh_serving_tx_rx_beam_coverage_centers_for_terminal(terminal)

    def _update_single_antenna_model_params(
            self,
            antenna_model: Any,
            antenna_param_config: Dict[str, Any],
    ) -> None:
        """
        更新单个天线模型对象的可切换参数。

        输入参数：
            antenna_model : Any
                待更新的天线模型对象。
                数据格式示例：AntennaModel(...)

            antenna_param_config : Dict[str, Any]
                指定系统对应的终端天线参数字典。
                数据格式示例：
                {
                    "peak_gain_db": 34.54,
                    "pattern_params": {
                        "array_rows": 30,
                        "array_cols": 30,
                        "element_max_gain_db": 5.0,
                        "vertical_3db_beamwidth_deg": 80.0,
                        "horizontal_3db_beamwidth_deg": 80.0,
                        "max_pattern_attenuation_db": 30.0,
                        "vertical_sidelobe_attenuation_db": 30.0,
                    },
                }

        返回值：
            None

        功能说明：
            将指定天线对象的峰值增益 peak_gain_db 和方向图参数 pattern_params
            更新为当前服务系统对应的参数。

        实现思路：
            直接更新已有 AntennaModel 对象的两个属性，不重建天线对象，
            从而保留终端原有的多套天线对象及其安装姿态 antenna_attitude。
        """
        antenna_model.peak_gain_db = float(antenna_param_config["peak_gain_db"])
        antenna_model.pattern_params = deepcopy(antenna_param_config["pattern_params"])

    def update_antenna_params_for_terminal_by_serving_system(self, terminal: Any) -> None:
        """
        根据终端服务卫星所属系统更新单个终端的天线参数。

        输入参数：
            terminal : Any
                飞行终端或固定终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)

        返回值：
            None

        功能说明：
            按终端当前 serving_satellite_id 找到服务卫星，读取该卫星 system_id，
            再从配置表 terminal_antenna_params_by_serving_system 中取出对应系统的
            终端天线参数，并同步更新该终端各套 Tx/Rx 天线对象的 peak_gain_db
            和 pattern_params。

        实现思路：
            1. 若终端当前没有服务卫星，则直接跳过；
            2. 根据 serving_satellite_id 获取服务卫星对象；
            3. 读取服务卫星所属系统 system_id；
            4. 获取该系统对应的简化版 1 套终端天线参数；
            5. 遍历终端 antenna_set_list，将这 1 套参数写入每套 Tx/Rx 天线对象。
        """
        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        if serving_satellite_id is None:
            return None

        satellite = self.get_satellite_by_id(serving_satellite_id)
        system_id = satellite.get_system_id()

        antenna_param_config_map = getattr(
            self.config_module,
            "terminal_antenna_params_by_serving_system",
        )
        antenna_param_config = antenna_param_config_map[system_id]

        for antenna_set in terminal.get_antenna_set_list():
            self._update_single_antenna_model_params(
                antenna_model=antenna_set["tx_antenna_model"],
                antenna_param_config=antenna_param_config,
            )
            self._update_single_antenna_model_params(
                antenna_model=antenna_set["rx_antenna_model"],
                antenna_param_config=antenna_param_config,
            )

        return None



    def update_terminal_runtime_params_for_terminal_by_serving_system(self, terminal: Any) -> None:
        """
        根据终端服务卫星所属系统更新单个终端的运行期参数。

        输入参数：
            terminal : Any
                飞行终端或固定终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)

        返回值：
            None

        功能说明：
            按终端当前 serving_satellite_id 找到服务卫星，读取该卫星 system_id，
            再从配置表 terminal_runtime_params_by_serving_system 中取出对应系统的
            终端运行期参数，并更新终端对象的 max_eirp_dbw 和
            max_g_over_t_db_per_k。

        实现思路：
            1. 若终端当前没有服务卫星，则直接跳过；
            2. 根据 serving_satellite_id 获取服务卫星对象；
            3. 读取服务卫星所属系统 system_id；
            4. 获取该系统对应的终端运行期参数；
            5. 将配置值写入终端对象的同名属性。
        """
        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        if serving_satellite_id is None:
            return None

        satellite = self.get_satellite_by_id(serving_satellite_id)
        system_id = satellite.get_system_id()

        terminal_param_config_map = getattr(
            self.config_module,
            "terminal_runtime_params_by_serving_system",
        )
        terminal_param_config = terminal_param_config_map[system_id]

        terminal.max_eirp_dbw = float(terminal_param_config["max_eirp_dbw"])
        terminal.max_g_over_t_db_per_k = float(terminal_param_config["max_g_over_t_db_per_k"])

        return None


    def update_terminal_params_for_flying_terminals_by_serving_system(self) -> None:
        """
        按服务卫星所属系统更新全部飞行终端参数。

        输入参数：
            无。

        返回值：
            None

        功能说明：
            遍历 flying_terminal_map 中的全部飞行终端，并对每个终端调用
            天线参数更新函数和终端运行期参数更新函数。

        实现思路：
            飞行终端持有多套 Tx/Rx 天线对象，同时持有 max_eirp_dbw 和
            max_g_over_t_db_per_k 等运行期属性；若某个终端当前没有服务卫星，
            单终端更新函数会直接跳过该终端。
        """
        for terminal in self.flying_terminal_map.values():
            self.update_antenna_params_for_terminal_by_serving_system(terminal)
            self.update_terminal_runtime_params_for_terminal_by_serving_system(terminal)

        return None

    def update_terminal_params_for_fixed_terminals_by_serving_system(self) -> None:
        """
        按服务卫星所属系统更新全部固定终端参数。

        输入参数：
            无。

        返回值：
            None

        功能说明：
            遍历 fixed_terminal_map 中的全部固定终端，并对每个终端调用
            天线参数更新函数和终端运行期参数更新函数。

        实现思路：
            固定终端同样持有多套 Tx/Rx 天线对象，同时持有 max_eirp_dbw 和
            max_g_over_t_db_per_k 等运行期属性；若某个终端当前没有服务卫星，
            单终端更新函数会直接跳过该终端。
        """
        for terminal in self.fixed_terminal_map.values():
            self.update_antenna_params_for_terminal_by_serving_system(terminal)
            self.update_terminal_runtime_params_for_terminal_by_serving_system(terminal)

        return None

    # todo start: TTC 测控站 SNR - 按服务系统更新链路预算参数
    def update_terminal_params_for_ttc_stations_by_serving_system(self) -> None:
        """
        按服务卫星所属系统更新全部测控站的链路预算参数。

        输入参数：
            无；从 self.ttc_station_map 读取测控站对象。
            格式示例：{"TTC_Station_0": TTCStation(...)}。

        输出参数：
            无。
            格式示例：无。

        返回值：
            None
                格式示例：None。

        功能说明：
            在计算测控站 SNR 前，复用固定终端的单节点参数更新逻辑，更新
            天线参数、max_eirp_dbw 和 max_g_over_t_db_per_k；不执行接入、
            切换、波束分配或带宽分配。

        实现思路 / 实现流程：
            1. 遍历 ttc_station_map；
            2. 按服务系统更新每个测控站的天线参数；
            3. 按服务系统更新每个测控站的运行期链路预算参数；
            4. 没有服务卫星时，现有单节点更新函数直接跳过。
        """
        for station in self.ttc_station_map.values():
            self.update_antenna_params_for_terminal_by_serving_system(station)
            self.update_terminal_runtime_params_for_terminal_by_serving_system(station)

        return None
    # todo end: TTC 测控站 SNR - 按服务系统更新链路预算参数


    def update_terminal_params_for_all_terminals_by_serving_system(self) -> None:
        """
        按服务卫星所属系统更新全部终端参数。

        输入参数：
            无。

        返回值：
            None

        功能说明：
            统一更新飞行终端和固定终端的各套 Tx/Rx 天线参数，以及
            max_eirp_dbw、max_g_over_t_db_per_k 等运行期终端属性，不处理地面站。

        实现思路：
            分别调用飞行终端和固定终端的批量更新函数；该函数应在每个仿真步
            下行 SNR 计算之前调用，确保链路预算读取到当前服务系统对应的终端参数。
        """
        self.update_terminal_params_for_flying_terminals_by_serving_system()
        self.update_terminal_params_for_fixed_terminals_by_serving_system()

        return None



    def calculate_terminal_downlink_snr(
        self,
        terminal: Any,
        additional_loss_db: float = 0.0,
    ) -> Optional[float]:
        """
        为单个终端计算当前服务链路的下行 SNR，并写回终端对象。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            additional_loss_db : float, optional
                附加损耗，单位 dB。
                数据格式示例：0.0、1.5、3.0。
                默认值：0.0。

        输出参数：
            无。

        返回值：
            Optional[float]
                计算得到的下行 SNR，单位 dB；若当前缺少服务卫星或下行 Tx 波束，则返回 None。

        实现思路 / 实现流程：
            1. 读取 serving_satellite_id 与 serving_downlink_tx_beam_id；
            2. 若任一为空，则将当前 SNR 和下行链路预算中间量清空并返回 None；
            3. 获取服务卫星与下行 TransmitBeam 对象；
            4. 在计算 SNR 前，根据服务卫星所属系统调整下行业务 Tx 波束指向；
            5. 用 tool.py 计算 distance_m 与 elevation_deg；
            6. 调用 channel.calc_downlink_snr_detail_by_eirp_gt(...) 计算下行 SNR 及中间量；
            7. 将 distance、elevation、snr 和下行链路预算中间量写回终端对象；
            8. 返回 snr_db。

        当前实现口径说明：
            - 当前下行链路的卫星发射增益和终端接收增益均由 channel.py 内部调用 phased_array_gain.py 计算；
            - 当前 SNR 使用 EIRP + G/T 版链路预算公式计算；
            - 当前只计算下行 SNR；
            - 当前不考虑干扰；
            - 当前在调用 channel.py 前，会按系统指向规则调整下行业务 Tx 波束覆盖中心；
            - 当前 tx_beam.coverage_center 会在 channel.py 内部直接作为卫星发射增益公式中的 beamPos 使用。

        """
        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)

        serving_downlink_tx_beam_id = self._get_terminal_serving_downlink_tx_beam_id(terminal)  # todo 分上下

        if serving_satellite_id is None or serving_downlink_tx_beam_id is None:  # todo 分上下
            self._set_terminal_current_downlink_snr_db(terminal, None)  # 这行代码可以移除
            self._set_terminal_current_downlink_eirp_dbw(terminal, None)
            self._set_terminal_current_downlink_g_over_t_db_per_k(terminal, None)
            self._set_terminal_current_downlink_tx_gain_db(terminal, None)
            self._set_terminal_current_downlink_rx_gain_db(terminal, None)
            self._set_terminal_current_downlink_path_loss_db(terminal, None)
            return None

        satellite = self.get_satellite_by_id(serving_satellite_id)
        tx_beam = self.get_tx_beam_by_satellite_and_beam_id(
            serving_satellite_id,
            serving_downlink_tx_beam_id,
        )  # todo 分上下

        self.adjust_terminal_beam_pointing_before_snr(
            terminal=terminal,
            satellite=satellite,
            beam=tx_beam,
            beam_type="service",
            beam_direction="tx",
        )

        terminal_position = self._get_position_from_object(terminal, object_name="terminal")    # 终端位置
        satellite_position = self._get_position_from_object(satellite, object_name="satellite")     # 卫星位置

        distance_m = calc_distance_m(terminal_position, satellite_position)
        elevation_deg = calc_elevation_angle_deg(terminal_position, satellite_position)

        snr_detail = calc_downlink_snr_detail_by_eirp_gt(
            tx_beam=tx_beam,
            tx_satellite=satellite,
            rx_terminal=terminal,
            distance_m=distance_m,
            additional_loss_db=additional_loss_db,
        )  # todo 分上下

        snr_db = snr_detail["snr_db"]

        self._set_terminal_current_distance_m(terminal, distance_m)  # todo 分上下
        self._set_terminal_current_elevation_deg(terminal, elevation_deg)
        self._set_terminal_current_downlink_snr_db(terminal, snr_db)
        self._set_terminal_current_downlink_eirp_dbw(terminal, snr_detail["eirp_dbw"])
        self._set_terminal_current_downlink_g_over_t_db_per_k(terminal, snr_detail["g_over_t_db_per_k"])
        self._set_terminal_current_downlink_tx_gain_db(terminal, snr_detail["tx_gain_db"])
        self._set_terminal_current_downlink_rx_gain_db(terminal, snr_detail["rx_gain_db"])
        self._set_terminal_current_downlink_path_loss_db(terminal, snr_detail["path_loss_db"])
        return snr_db

    def calculate_downlink_snr_for_flying_terminals(self, additional_loss_db: float = 0.0) -> None:
        """
        遍历全部飞行终端，计算下行 SNR。

        输入参数：
            additional_loss_db : float, optional
                附加损耗，单位 dB。
                数据格式示例：0.0、1.5。
                默认值：0.0。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 遍历全部飞行终端；
            2. 对每个终端调用 calculate_terminal_downlink_snr(...)。
        """
        for terminal in self.flying_terminal_map.values():
            self.calculate_terminal_downlink_snr(
                terminal=terminal,
                additional_loss_db=additional_loss_db,
            )

    def calculate_downlink_snr_for_fixed_terminals(self, additional_loss_db: float = 0.0) -> None:
        """
        遍历全部固定终端，计算下行 SNR。

        输入参数：
            additional_loss_db : float, optional
                附加损耗，单位 dB。
                数据格式示例：0.0、1.5。
                默认值：0.0。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 遍历全部固定终端；
            2. 对每个终端调用 calculate_terminal_downlink_snr(...)。
        """
        for terminal in self.fixed_terminal_map.values():
            self.calculate_terminal_downlink_snr(
                terminal=terminal,
                additional_loss_db=additional_loss_db,
            )

    # todo start: TTC 测控站 SNR - 下行业务链路批量计算
    def calculate_downlink_snr_for_ttc_stations(self, additional_loss_db: float = 0.0) -> None:
        """
        为全部测控站计算下行业务链路 SNR。

        输入参数：
            additional_loss_db : float, optional
                附加损耗，单位 dB。格式示例：0.0、1.5。

        输出参数：
            无。格式示例：无。

        返回值：
            None。格式示例：None。

        功能和实现思路：
            遍历 ttc_station_map，逐站复用固定终端使用的
            calculate_terminal_downlink_snr()；缺少服务卫星或业务 Tx 波束时，
            现有单节点函数将结果置为 None。
        """
        for station in self.ttc_station_map.values():
            self.calculate_terminal_downlink_snr(
                terminal=station,
                additional_loss_db=additional_loss_db,
            )
    # todo end: TTC 测控站 SNR - 下行业务链路批量计算

    def calculate_terminal_downlink_signaling_snr(
        self,
        terminal: Any,
        additional_loss_db: float = 0.0,
    ) -> Optional[float]:
        """
        为单个终端计算当前下行信令链路 SNR，并写回终端对象。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

            additional_loss_db : float, optional
                附加损耗，单位 dB。
                数据格式示例：0.0、1.5、3.0。
                默认值：0.0。

        输出参数：
            无。

        返回值：
            Optional[float]
                计算得到的下行信令链路 SNR，单位 dB；若缺少服务卫星或下行信令 Tx 波束，则返回 None。
                数据格式示例：6.72 或 None。

        功能说明：
            - 计算终端当前服务卫星到终端的下行信令链路 SNR；
            - 将 SNR、EIRP、G/T、Tx Gain、Rx Gain 和 Path Loss 写入终端的下行信令字段；
            - 当前不改变主流程调用顺序，也不修改 CSV 输出。

        实现思路 / 实现流程：
            1. 读取 serving_satellite_id 与 serving_downlink_signaling_tx_beam_id；
            2. 若任一为空，则清空当前下行信令链路结果并返回 None；
            3. 获取服务卫星与下行信令 TransmitBeam 对象；
            4. 在计算 SNR 前，按系统规则调整下行信令 Tx 波束指向；
            5. 计算终端与卫星距离、仰角；
            6. 复用 channel.calc_downlink_snr_detail_by_eirp_gt(...) 计算链路预算结果；
            7. 将结果写回终端对象，并返回 snr_db。
        """
        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        serving_downlink_signaling_tx_beam_id = terminal.get_serving_downlink_signaling_tx_beam_id()

        if serving_satellite_id is None or serving_downlink_signaling_tx_beam_id is None:
            terminal.set_current_downlink_signaling_snr_db(None)
            terminal.set_current_downlink_signaling_eirp_dbw(None)
            terminal.set_current_downlink_signaling_g_over_t_db_per_k(None)
            terminal.set_current_downlink_signaling_tx_gain_db(None)
            terminal.set_current_downlink_signaling_rx_gain_db(None)
            terminal.set_current_downlink_signaling_path_loss_db(None)
            return None

        satellite = self.get_satellite_by_id(serving_satellite_id)
        tx_beam = self.get_tx_beam_by_satellite_and_beam_id(
            serving_satellite_id,
            serving_downlink_signaling_tx_beam_id,
        )

        self.adjust_terminal_beam_pointing_before_snr(
            terminal=terminal,
            satellite=satellite,
            beam=tx_beam,
            beam_type="signaling",
            beam_direction="tx",
        )

        terminal_position = self._get_position_from_object(terminal, object_name="terminal")
        satellite_position = self._get_position_from_object(satellite, object_name="satellite")

        distance_m = calc_distance_m(terminal_position, satellite_position)
        elevation_deg = calc_elevation_angle_deg(terminal_position, satellite_position)

        snr_detail = calc_downlink_snr_detail_by_eirp_gt(
            tx_beam=tx_beam,
            tx_satellite=satellite,
            rx_terminal=terminal,
            distance_m=distance_m,
            additional_loss_db=additional_loss_db,
        )

        snr_db = snr_detail["snr_db"]

        self._set_terminal_current_distance_m(terminal, distance_m)
        self._set_terminal_current_elevation_deg(terminal, elevation_deg)
        terminal.set_current_downlink_signaling_snr_db(snr_db)
        terminal.set_current_downlink_signaling_eirp_dbw(snr_detail["eirp_dbw"])
        terminal.set_current_downlink_signaling_g_over_t_db_per_k(snr_detail["g_over_t_db_per_k"])
        terminal.set_current_downlink_signaling_tx_gain_db(snr_detail["tx_gain_db"])
        terminal.set_current_downlink_signaling_rx_gain_db(snr_detail["rx_gain_db"])
        terminal.set_current_downlink_signaling_path_loss_db(snr_detail["path_loss_db"])
        return snr_db

    def calculate_downlink_signaling_snr_for_flying_terminals(self, additional_loss_db: float = 0.0) -> None:
        """
        遍历全部飞行终端，计算下行信令链路 SNR。

        输入参数：
            additional_loss_db : float, optional
                附加损耗，单位 dB。
                数据格式示例：0.0、1.5。
                默认值：0.0。

        输出参数：
            无。

        返回值：
            None
                数据格式示例：None。

        功能说明：
            - 为 flying_terminal_map 中的每个飞行终端计算下行信令链路 SNR。

        实现思路 / 实现流程：
            1. 遍历全部飞行终端；
            2. 对每个终端调用 calculate_terminal_downlink_signaling_snr(...)。
        """
        for terminal in self.flying_terminal_map.values():
            self.calculate_terminal_downlink_signaling_snr(
                terminal=terminal,
                additional_loss_db=additional_loss_db,
            )

    def calculate_downlink_signaling_snr_for_fixed_terminals(self, additional_loss_db: float = 0.0) -> None:
        """
        遍历全部固定终端，计算下行信令链路 SNR。

        输入参数：
            additional_loss_db : float, optional
                附加损耗，单位 dB。
                数据格式示例：0.0、1.5。
                默认值：0.0。

        输出参数：
            无。

        返回值：
            None
                数据格式示例：None。

        功能说明：
            - 为 fixed_terminal_map 中的每个固定终端计算下行信令链路 SNR。

        实现思路 / 实现流程：
            1. 遍历全部固定终端；
            2. 对每个终端调用 calculate_terminal_downlink_signaling_snr(...)。
        """
        for terminal in self.fixed_terminal_map.values():
            self.calculate_terminal_downlink_signaling_snr(
                terminal=terminal,
                additional_loss_db=additional_loss_db,
            )

    # todo start: TTC 测控站 SNR - 下行信令链路批量计算
    def calculate_downlink_signaling_snr_for_ttc_stations(self, additional_loss_db: float = 0.0) -> None:
        """
        为全部测控站计算下行信令链路 SNR。

        输入参数：
            additional_loss_db : float, optional
                附加损耗，单位 dB。格式示例：0.0、1.5。

        输出参数：
            无。格式示例：无。

        返回值：
            None。格式示例：None。

        功能和实现思路：
            遍历 ttc_station_map，逐站复用固定终端使用的
            calculate_terminal_downlink_signaling_snr()；缺少服务卫星或信令
            Tx 波束时，现有单节点函数将结果置为 None。
        """
        for station in self.ttc_station_map.values():
            self.calculate_terminal_downlink_signaling_snr(
                terminal=station,
                additional_loss_db=additional_loss_db,
            )
    # todo end: TTC 测控站 SNR - 下行信令链路批量计算


    def calculate_terminal_uplink_snr(
            self,
            terminal: Any,
            additional_loss_db: float = 0.0,
    ) -> Optional[float]:
        """
        为单个终端计算当前服务链路的上行 SNR，并写回终端对象。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            additional_loss_db : float, optional
                附加损耗，单位 dB。
                数据格式示例：0.0、1.5、3.0。
                默认值：0.0。

        输出参数：
            无。

        返回值：
            Optional[float]
                计算得到的上行 SNR，单位 dB；若当前缺少服务卫星或上行 Rx 波束，则返回 None。
                数据格式示例：6.72 或 None。

        实现思路 / 实现流程：
            1. 读取 serving_satellite_id 与 serving_uplink_rx_beam_id；
            2. 若任一为空，则逐项清空当前上行 SNR 和上行链路预算中间量并返回 None；
            3. 获取服务卫星与上行 ReceiveBeam 对象；
            4. 用 tool.py 计算 distance_m 与 elevation_deg；
            5. 调用 channel.calc_uplink_snr_detail_by_eirp_gt(...) 计算上行 SNR 及中间量；
            6. 将 distance、elevation、上行 snr 和上行链路预算中间量写回终端对象；
            7. 返回 snr_db。

        当前实现口径说明：
            - 当前上行链路的终端发射增益和卫星接收增益均由 channel.py 内部调用 phased_array_gain.py 计算；
            - 当前 SNR 使用 EIRP + G/T 版链路预算公式计算；
            - 当前只计算上行 SNR；
            - 当前不考虑干扰；
            - 当前 rx_beam.coverage_center 会在 channel.py 内部直接作为卫星接收增益公式中的 beamPos 使用。
        """
        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        serving_uplink_rx_beam_id = self._get_terminal_serving_uplink_rx_beam_id(terminal)

        if serving_satellite_id is None or serving_uplink_rx_beam_id is None:
            terminal.set_current_uplink_snr_db(None)
            terminal.set_current_uplink_eirp_dbw(None)
            terminal.set_current_uplink_g_over_t_db_per_k(None)
            terminal.set_current_uplink_tx_gain_db(None)
            terminal.set_current_uplink_rx_gain_db(None)
            terminal.set_current_uplink_path_loss_db(None)
            return None

        satellite = self.get_satellite_by_id(serving_satellite_id)
        rx_beam = self.get_rx_beam_by_satellite_and_beam_id(
            serving_satellite_id,
            serving_uplink_rx_beam_id,
        )

        self.adjust_terminal_beam_pointing_before_snr(
            terminal=terminal,
            satellite=satellite,
            beam=rx_beam,
            beam_type="service",
            beam_direction="rx",
        )

        terminal_position = self._get_position_from_object(terminal, object_name="terminal")
        satellite_position = self._get_position_from_object(satellite, object_name="satellite")

        distance_m = calc_distance_m(terminal_position, satellite_position)
        elevation_deg = calc_elevation_angle_deg(terminal_position, satellite_position)

        snr_detail = calc_uplink_snr_detail_by_eirp_gt(
            rx_beam=rx_beam,
            rx_satellite=satellite,
            tx_terminal=terminal,
            distance_m=distance_m,
            additional_loss_db=additional_loss_db,
        )

        snr_db = snr_detail["snr_db"]

        self._set_terminal_current_distance_m(terminal, distance_m)
        self._set_terminal_current_elevation_deg(terminal, elevation_deg)
        terminal.set_current_uplink_snr_db(snr_db)
        terminal.set_current_uplink_eirp_dbw(snr_detail["eirp_dbw"])
        terminal.set_current_uplink_g_over_t_db_per_k(snr_detail["g_over_t_db_per_k"])
        terminal.set_current_uplink_tx_gain_db(snr_detail["tx_gain_db"])
        terminal.set_current_uplink_rx_gain_db(snr_detail["rx_gain_db"])
        terminal.set_current_uplink_path_loss_db(snr_detail["path_loss_db"])
        return snr_db

    def calculate_uplink_snr_for_flying_terminals(self, additional_loss_db: float = 0.0) -> None:
        """
        遍历全部飞行终端，计算上行 SNR。

        输入参数：
            additional_loss_db : float, optional
                附加损耗，单位 dB。
                数据格式示例：0.0、1.5。
                默认值：0.0。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 遍历全部飞行终端；
            2. 对每个终端调用 calculate_terminal_uplink_snr(...)。
        """
        for terminal in self.flying_terminal_map.values():
            self.calculate_terminal_uplink_snr(
                terminal=terminal,
                additional_loss_db=additional_loss_db,
            )

    def calculate_uplink_snr_for_fixed_terminals(self, additional_loss_db: float = 0.0) -> None:
        """
        遍历全部固定终端，计算上行 SNR。

        输入参数：
            additional_loss_db : float, optional
                附加损耗，单位 dB。
                数据格式示例：0.0、1.5。
                默认值：0.0。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 遍历全部固定终端；
            2. 对每个终端调用 calculate_terminal_uplink_snr(...)。
        """
        for terminal in self.fixed_terminal_map.values():
            self.calculate_terminal_uplink_snr(
                terminal=terminal,
                additional_loss_db=additional_loss_db,
            )

    # todo start: TTC 测控站 SNR - 上行业务链路批量计算
    def calculate_uplink_snr_for_ttc_stations(self, additional_loss_db: float = 0.0) -> None:
        """
        为全部测控站计算上行业务链路 SNR。

        输入参数：
            additional_loss_db : float, optional
                附加损耗，单位 dB。格式示例：0.0、1.5。

        输出参数：
            无。格式示例：无。

        返回值：
            None。格式示例：None。

        功能和实现思路：
            遍历 ttc_station_map，逐站复用固定终端使用的
            calculate_terminal_uplink_snr()；缺少服务卫星或业务 Rx 波束时，
            现有单节点函数将结果置为 None。
        """
        for station in self.ttc_station_map.values():
            self.calculate_terminal_uplink_snr(
                terminal=station,
                additional_loss_db=additional_loss_db,
            )
    # todo end: TTC 测控站 SNR - 上行业务链路批量计算

    def calculate_terminal_uplink_signaling_snr(
        self,
        terminal: Any,
        additional_loss_db: float = 0.0,
    ) -> Optional[float]:
        """
        为单个终端计算当前上行信令链路 SNR，并写回终端对象。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

            additional_loss_db : float, optional
                附加损耗，单位 dB。
                数据格式示例：0.0、1.5、3.0。
                默认值：0.0。

        输出参数：
            无。

        返回值：
            Optional[float]
                计算得到的上行信令链路 SNR，单位 dB；若缺少服务卫星或上行信令 Rx 波束，则返回 None。
                数据格式示例：6.72 或 None。

        功能说明：
            - 计算终端到当前服务卫星的上行信令链路 SNR；
            - 将 SNR、EIRP、G/T、Tx Gain、Rx Gain 和 Path Loss 写入终端的上行信令字段；
            - 当前不改变主流程调用顺序，也不修改 CSV 输出。

        实现思路 / 实现流程：
            1. 读取 serving_satellite_id 与 serving_uplink_signaling_rx_beam_id；
            2. 若任一为空，则清空当前上行信令链路结果并返回 None；
            3. 获取服务卫星与上行信令 ReceiveBeam 对象；
            4. 在计算 SNR 前，按系统规则调整上行信令 Rx 波束指向；
            5. 计算终端与卫星距离、仰角；
            6. 复用 channel.calc_uplink_snr_detail_by_eirp_gt(...) 计算链路预算结果；
            7. 将结果写回终端对象，并返回 snr_db。
        """
        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        serving_uplink_signaling_rx_beam_id = terminal.get_serving_uplink_signaling_rx_beam_id()

        if serving_satellite_id is None or serving_uplink_signaling_rx_beam_id is None:
            terminal.set_current_uplink_signaling_snr_db(None)
            terminal.set_current_uplink_signaling_eirp_dbw(None)
            terminal.set_current_uplink_signaling_g_over_t_db_per_k(None)
            terminal.set_current_uplink_signaling_tx_gain_db(None)
            terminal.set_current_uplink_signaling_rx_gain_db(None)
            terminal.set_current_uplink_signaling_path_loss_db(None)
            return None

        satellite = self.get_satellite_by_id(serving_satellite_id)
        rx_beam = self.get_rx_beam_by_satellite_and_beam_id(
            serving_satellite_id,
            serving_uplink_signaling_rx_beam_id,
        )

        self.adjust_terminal_beam_pointing_before_snr(
            terminal=terminal,
            satellite=satellite,
            beam=rx_beam,
            beam_type="signaling",
            beam_direction="rx",
        )

        terminal_position = self._get_position_from_object(terminal, object_name="terminal")
        satellite_position = self._get_position_from_object(satellite, object_name="satellite")

        distance_m = calc_distance_m(terminal_position, satellite_position)
        elevation_deg = calc_elevation_angle_deg(terminal_position, satellite_position)

        snr_detail = calc_uplink_snr_detail_by_eirp_gt(
            rx_beam=rx_beam,
            rx_satellite=satellite,
            tx_terminal=terminal,
            distance_m=distance_m,
            additional_loss_db=additional_loss_db,
        )

        snr_db = snr_detail["snr_db"]

        self._set_terminal_current_distance_m(terminal, distance_m)
        self._set_terminal_current_elevation_deg(terminal, elevation_deg)
        terminal.set_current_uplink_signaling_snr_db(snr_db)
        terminal.set_current_uplink_signaling_eirp_dbw(snr_detail["eirp_dbw"])
        terminal.set_current_uplink_signaling_g_over_t_db_per_k(snr_detail["g_over_t_db_per_k"])
        terminal.set_current_uplink_signaling_tx_gain_db(snr_detail["tx_gain_db"])
        terminal.set_current_uplink_signaling_rx_gain_db(snr_detail["rx_gain_db"])
        terminal.set_current_uplink_signaling_path_loss_db(snr_detail["path_loss_db"])
        return snr_db

    def calculate_uplink_signaling_snr_for_flying_terminals(self, additional_loss_db: float = 0.0) -> None:
        """
        遍历全部飞行终端，计算上行信令链路 SNR。

        输入参数：
            additional_loss_db : float, optional
                附加损耗，单位 dB。
                数据格式示例：0.0、1.5。
                默认值：0.0。

        输出参数：
            无。

        返回值：
            None
                数据格式示例：None。

        功能说明：
            - 为 flying_terminal_map 中的每个飞行终端计算上行信令链路 SNR。

        实现思路 / 实现流程：
            1. 遍历全部飞行终端；
            2. 对每个终端调用 calculate_terminal_uplink_signaling_snr(...)。
        """
        for terminal in self.flying_terminal_map.values():
            self.calculate_terminal_uplink_signaling_snr(
                terminal=terminal,
                additional_loss_db=additional_loss_db,
            )

    def calculate_uplink_signaling_snr_for_fixed_terminals(self, additional_loss_db: float = 0.0) -> None:
        """
        遍历全部固定终端，计算上行信令链路 SNR。

        输入参数：
            additional_loss_db : float, optional
                附加损耗，单位 dB。
                数据格式示例：0.0、1.5。
                默认值：0.0。

        输出参数：
            无。

        返回值：
            None
                数据格式示例：None。

        功能说明：
            - 为 fixed_terminal_map 中的每个固定终端计算上行信令链路 SNR。

        实现思路 / 实现流程：
            1. 遍历全部固定终端；
            2. 对每个终端调用 calculate_terminal_uplink_signaling_snr(...)。
        """
        for terminal in self.fixed_terminal_map.values():
            self.calculate_terminal_uplink_signaling_snr(
                terminal=terminal,
                additional_loss_db=additional_loss_db,
            )

    # todo start: TTC 测控站 SNR - 上行信令链路批量计算
    def calculate_uplink_signaling_snr_for_ttc_stations(self, additional_loss_db: float = 0.0) -> None:
        """
        为全部测控站计算上行信令链路 SNR。

        输入参数：
            additional_loss_db : float, optional
                附加损耗，单位 dB。格式示例：0.0、1.5。

        输出参数：
            无。格式示例：无。

        返回值：
            None。格式示例：None。

        功能和实现思路：
            遍历 ttc_station_map，逐站复用固定终端使用的
            calculate_terminal_uplink_signaling_snr()；缺少服务卫星或信令
            Rx 波束时，现有单节点函数将结果置为 None。
        """
        for station in self.ttc_station_map.values():
            self.calculate_terminal_uplink_signaling_snr(
                terminal=station,
                additional_loss_db=additional_loss_db,
            )
    # todo end: TTC 测控站 SNR - 上行信令链路批量计算

    # todo start: 多普勒频移计算 - 阶段5新增单终端与批量编排

    def calculate_terminal_doppler_shifts(
        self,
        terminal: Any,
    ) -> Dict[str, Optional[float]]:
        """
        计算单个终端四类卫星链路的多普勒频移并写回终端对象。

        输入参数：
            terminal : Any
                飞行终端、固定终端或 TTC 测控站对象。
                数据格式示例：FlyingTerminal(...)、FixedTerminal(...)、TTCStation(...)。

        输出参数：
            无。
            数据格式示例：无。

        返回值：
            Dict[str, Optional[float]]
                四类链路的有符号多普勒频移，单位 Hz；未建立的链路返回 None。
                数据格式示例：
                {
                    "service_downlink": 15230.5,
                    "signaling_downlink": 14810.2,
                    "service_uplink": -20140.7,
                    "signaling_uplink": -19870.4,
                }

        功能说明：
            - 分别从四类链路当前实际服务波束读取载波频率；
            - 下行链路以卫星为发送端、终端为接收端；
            - 上行链路以终端为发送端、卫星为接收端；
            - 将计算结果写入终端对应的四个多普勒频移属性。

        实现思路 / 实现流程：
            1. 使用四个现有 setter 分别清空上一时刻结果；
            2. 若没有服务卫星，则直接返回四项均为 None 的结果；
            3. 将终端和卫星的位置、速度分别统一为 ECEF 坐标；
            4. 按业务下行、信令下行、业务上行和信令上行读取实际波束及载频；
            5. 按链路实际收发方向调用 calculate_geometric_doppler()；
            6. 将各项 doppler_shift_hz 写回终端并组成结果字典返回。

        说明：
            本函数不检查 enable_doppler_calculation，便于单独调用和测试；
            功能开关由 calculate_doppler_shifts_for_all_terminals() 统一处理。
        """
        doppler_shift_map = {
            "service_downlink": None,
            "signaling_downlink": None,
            "service_uplink": None,
            "signaling_uplink": None,
        }  # type: Dict[str, Optional[float]]

        terminal.set_current_downlink_doppler_shift_hz(None)
        terminal.set_current_downlink_signaling_doppler_shift_hz(None)
        terminal.set_current_uplink_doppler_shift_hz(None)
        terminal.set_current_uplink_signaling_doppler_shift_hz(None)

        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        if serving_satellite_id is None:
            return doppler_shift_map

        satellite = self.get_satellite_by_id(serving_satellite_id)
        terminal_id = self._get_terminal_id(terminal)

        terminal_position_ecef_m = tool.llh_to_ecef(
            self._get_position_from_object(
                terminal,
                object_name="terminal '{}'".format(terminal_id),
            )
        )
        satellite_position_ecef_m = tool.llh_to_ecef(
            self._get_position_from_object(
                satellite,
                object_name="satellite '{}'".format(serving_satellite_id),
            )
        )
        terminal_velocity_ecef_m_s = self._get_object_velocity_ecef_m_s(
            terminal,
            object_name="terminal '{}'".format(terminal_id),
        )
        satellite_velocity_ecef_m_s = self._get_object_velocity_ecef_m_s(
            satellite,
            object_name="satellite '{}'".format(serving_satellite_id),
        )

        link_specs = (
            (
                "service_downlink",
                "downlink",
                self._get_terminal_serving_downlink_tx_beam_id(terminal),
                terminal.set_current_downlink_doppler_shift_hz,
            ),
            (
                "signaling_downlink",
                "downlink",
                terminal.get_serving_downlink_signaling_tx_beam_id(),
                terminal.set_current_downlink_signaling_doppler_shift_hz,
            ),
            (
                "service_uplink",
                "uplink",
                self._get_terminal_serving_uplink_rx_beam_id(terminal),
                terminal.set_current_uplink_doppler_shift_hz,
            ),
            (
                "signaling_uplink",
                "uplink",
                terminal.get_serving_uplink_signaling_rx_beam_id(),
                terminal.set_current_uplink_signaling_doppler_shift_hz,
            ),
        )

        for result_key, link_direction, beam_id, result_setter in link_specs:
            if beam_id is None:
                continue

            if link_direction == "downlink":
                beam = self.get_tx_beam_by_satellite_and_beam_id(
                    serving_satellite_id,
                    beam_id,
                )
                if beam is None:
                    raise KeyError(
                        "Tx beam_id '{}' not found on satellite '{}'.".format(
                            beam_id,
                            serving_satellite_id,
                        )
                    )
                carrier_frequency_hz = beam.get_downlink_frequency_hz()
                doppler_result = calculate_geometric_doppler(
                    transmitter_position_ecef_m=satellite_position_ecef_m,
                    transmitter_velocity_ecef_m_s=satellite_velocity_ecef_m_s,
                    receiver_position_ecef_m=terminal_position_ecef_m,
                    receiver_velocity_ecef_m_s=terminal_velocity_ecef_m_s,
                    carrier_frequency_hz=carrier_frequency_hz,
                )
            else:
                beam = self.get_rx_beam_by_satellite_and_beam_id(
                    serving_satellite_id,
                    beam_id,
                )
                if beam is None:
                    raise KeyError(
                        "Rx beam_id '{}' not found on satellite '{}'.".format(
                            beam_id,
                            serving_satellite_id,
                        )
                    )
                carrier_frequency_hz = beam.get_uplink_frequency_hz()
                doppler_result = calculate_geometric_doppler(
                    transmitter_position_ecef_m=terminal_position_ecef_m,
                    transmitter_velocity_ecef_m_s=terminal_velocity_ecef_m_s,
                    receiver_position_ecef_m=satellite_position_ecef_m,
                    receiver_velocity_ecef_m_s=satellite_velocity_ecef_m_s,
                    carrier_frequency_hz=carrier_frequency_hz,
                )

            doppler_shift_hz = doppler_result["doppler_shift_hz"]
            result_setter(doppler_shift_hz)
            doppler_shift_map[result_key] = doppler_shift_hz

        return doppler_shift_map

    def calculate_doppler_shifts_for_all_terminals(self) -> None:
        """
        为场景中的全部飞行终端、固定终端和 TTC 测控站计算多普勒频移。

        输入参数：
            无。
            数据格式示例：无。

        输出参数：
            无。
            数据格式示例：无。

        返回值：
            None
                数据格式示例：None。

        功能说明：
            - 作为主仿真流程计算四类卫星链路多普勒频移的统一入口；
            - 当前计算范围仅包含飞行终端、固定终端和 TTC 测控站，不包含地面站。

        实现思路 / 实现流程：
            1. 若 enable_doppler_calculation 为 False，则立即返回且不修改终端状态；
            2. 依次遍历三类终端对象映射；
            3. 对每个对象调用 calculate_terminal_doppler_shifts()。
        """
        if not self.enable_doppler_calculation:
            return None

        terminal_maps = (
            self.flying_terminal_map,
            self.fixed_terminal_map,
            self.ttc_station_map,
        )
        for terminal_map in terminal_maps:
            for terminal in terminal_map.values():
                self.calculate_terminal_doppler_shifts(terminal)

        return None

    # todo end: 多普勒频移计算 - 阶段5新增单终端与批量编排

    def build_terminal_record(self, terminal: Any) -> Dict[str, Any]:
        """
        为单个终端生成当前时刻记录字典。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

        输出参数：
            无。

        返回值：
            Dict[str, Any]
                单个终端当前时刻的记录字典。
                数据格式示例：
                {
                    "terminal_id": "Flying_Terminal_0",
                    "terminal_type": "flying_terminal",
                    "current_time": 10,
                    "serving_satellite_id": "LEO_Polar_0_0",
                    "serving_downlink_tx_beam_id": "LEO_Polar_0_0_TxBeam_0",
                    "serving_uplink_rx_beam_id": "LEO_Polar_0_0_RxBeam_0",
                    "current_elevation_deg": 32.5,
                    "current_distance_m": 1300000.0,
                    "current_downlink_snr_db": 11.2,
                    "current_downlink_eirp_dbw": 40.0,
                    "current_downlink_g_over_t_db_per_k": 5.3,
                    "current_downlink_tx_gain_db": 20.0,
                    "current_downlink_rx_gain_db": 30.0,
                    "current_downlink_path_loss_db": 182.0,
                }

        实现思路 / 实现流程：
            1. 读取终端基础标识字段；
            2. 读取当前服务卫星、下行 Tx 波束、上行 Rx 波束与链路结果字段；
            3. 生成统一结构化记录字典并返回。
        """
        terminal_id = self._get_terminal_id(terminal)
        terminal_type = self._infer_terminal_type(terminal)

        return {
            "terminal_id": terminal_id,
            "terminal_type": terminal_type,
            "current_time": self.current_time,
            "serving_satellite_id": self._get_terminal_serving_satellite_id(terminal),
            "serving_downlink_tx_beam_id": self._get_terminal_serving_downlink_tx_beam_id(terminal),
            "serving_uplink_rx_beam_id": self._get_terminal_serving_uplink_rx_beam_id(terminal),
            "current_elevation_deg": getattr(terminal, "current_elevation_deg", None),
            "current_distance_m": getattr(terminal, "current_distance_m", None),
            "current_downlink_snr_db": getattr(terminal, "current_downlink_snr_db", None),
            "current_downlink_eirp_dbw": getattr(terminal, "current_downlink_eirp_dbw", None),
            "current_downlink_g_over_t_db_per_k": getattr(terminal, "current_downlink_g_over_t_db_per_k", None),
            "current_downlink_tx_gain_db": getattr(terminal, "current_downlink_tx_gain_db", None),
            "current_downlink_rx_gain_db": getattr(terminal, "current_downlink_rx_gain_db", None),
            "current_downlink_path_loss_db": getattr(terminal, "current_downlink_path_loss_db", None),

        }

    def record_current_step(self) -> None:
        """
        记录当前时刻的全部终端结果，并追加到 simulation_records。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 构建 step_record 字典；
            2. 将 flying_terminal_map 中的终端按 terminal_id -> terminal_record 组织；
            3. 将 fixed_terminal_map 中的终端按 terminal_id -> terminal_record 组织；
            4. 将 step_record 追加到 simulation_records。

        结果数据格式示例：
            {
                "step_index": 0,
                "current_time": 0,
                "flying_terminals": {
                    "Flying_Terminal_0": {...}
                },
                "fixed_terminals": {
                    "Fixed_Terminal_0": {...}
                }
            }
        """
        step_record = {
            "step_index": self.current_step_index,
            "current_time": self.current_time,
            "flying_terminals": {},
            "fixed_terminals": {},
        }

        for terminal in self.flying_terminal_map.values():
            terminal_record = self.build_terminal_record(terminal)
            step_record["flying_terminals"][terminal_record["terminal_id"]] = terminal_record

        for terminal in self.fixed_terminal_map.values():
            terminal_record = self.build_terminal_record(terminal)
            step_record["fixed_terminals"][terminal_record["terminal_id"]] = terminal_record

        print(step_record)

        self.simulation_records.append(deepcopy(step_record))


    def clear_previous_snr_csv_outputs(self) -> None:
        """
        清理上一次运行产生的 SNR 和带宽分配 CSV 文件。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        功能说明：
            - 清理 Output_Files/SNR 目录下的旧 CSV 文件；
            - 清理 Output_Files/Bandwidth_Allocation 目录下的旧 CSV 文件。

        实现思路 / 实现流程：
            1. 根据当前文件位置解析项目根目录；
            2. 构造需要清理的输出目录列表；
            3. 对每个存在的目录递归查找 *.csv 文件并删除。
        """

        project_root = Path(__file__).resolve().parents[2]
        output_dirs = [
            project_root / "Output_Files" / "SNR",
            project_root / "Output_Files" / "Bandwidth_Allocation",
        ]

        for output_dir in output_dirs:
            if output_dir.exists():
                for csv_path in output_dir.rglob("*.csv"):
                    csv_path.unlink()

        return None


    # todo 7_15 修改开始
    def record_current_step_snr_and_serving_satellite_to_csv(self) -> None:
        """
        将当前时刻全部终端的上下行 SNR、Eb/N0、多普勒频移、服务关系和链路预算中间量追加记录到各自 CSV 文件。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 遍历 flying_terminal_map 中的全部飞行终端；
            2. 遍历 fixed_terminal_map 中的全部固定终端；
            3. 为每个终端构造对应的 CSV 文件路径；
            4. 若 CSV 文件不存在，则先写入表头；
            5. 按固定列顺序将 current_time、服务卫星、业务/信令波束、几何量、
               业务/信令上下行 SNR、多普勒频移、Eb/N0 和链路预算中间量作为一行结果追加写入 CSV。
        """
        project_root = Path(__file__).resolve().parents[2]
        terminal_list = []
        terminal_list.extend(self.flying_terminal_map.values())
        terminal_list.extend(self.fixed_terminal_map.values())

        for terminal in terminal_list:
            terminal_id = self._get_terminal_id(terminal)
            terminal_type = self._infer_terminal_type(terminal)

            if terminal_type == "flying_terminal":
                terminal_folder_name = "Flying_Terminal"
            elif terminal_type == "fixed_terminal":
                terminal_folder_name = "Fixed_Terminal"
            else:
                raise ValueError(
                    "Unsupported terminal type '{}' for terminal '{}'.".format(
                        terminal_type,
                        terminal_id,
                    )
                )

            csv_path = (
                    project_root
                    / "Output_Files"
                    / "SNR"
                    / terminal_folder_name
                    / "{}.csv".format(terminal_id)
            )

            csv_path.parent.mkdir(parents=True, exist_ok=True)

            is_new_file = not csv_path.exists()

            with csv_path.open("a", encoding="utf-8-sig", newline="") as csv_file:
                writer = csv.writer(csv_file)

                # Write the header only when the CSV is created in this run.
                if is_new_file:
                    writer.writerow([
                        "Time",
                        "Serving_Satellite_ID",
                        "Serving_Downlink_Tx_Beam_ID",
                        "Serving_Uplink_Rx_Beam_ID",
                        "Serving_Downlink_Signaling_Tx_Beam_ID",
                        "Serving_Uplink_Signaling_Rx_Beam_ID",
                        "Distance",
                        "Elevation",
                        "Downlink_Service_C_N0",
                        # "Downlink_Doppler_Shift_Hz",
                        "Downlink_Service_Eb_N0",
                        "Downlink_Service_EIRP",
                        "Downlink_Service_G_over_T",
                        "Downlink_Service_Tx_Gain",
                        "Downlink_Service_Rx_Gain",
                        "Downlink_Service_Path_Loss",
                        "Uplink_Service_C_N0",
                        # "Uplink_Doppler_Shift_Hz",
                        "Uplink_Service_Eb_N0",
                        "Uplink_Service_EIRP",
                        "Uplink_Service_G_over_T",
                        "Uplink_Service_Tx_Gain",
                        "Uplink_Service_Rx_Gain",
                        "Uplink_Service_Path_Loss",
                        "Downlink_Signaling_C_N0",
                        # "Downlink_Signaling_Doppler_Shift_Hz",
                        "Downlink_Signaling_Eb_N0",
                        "Downlink_Signaling_EIRP",
                        "Downlink_Signaling_G_over_T",
                        "Downlink_Signaling_Tx_Gain",
                        "Downlink_Signaling_Rx_Gain",
                        "Downlink_Signaling_Path_Loss",
                        "Uplink_Signaling_C_N0",
                        # "Uplink_Signaling_Doppler_Shift_Hz",
                        "Uplink_Signaling_Eb_N0",
                        "Uplink_Signaling_EIRP",
                        "Uplink_Signaling_G_over_T",
                        "Uplink_Signaling_Tx_Gain",
                        "Uplink_Signaling_Rx_Gain",
                        "Uplink_Signaling_Path_Loss",
                    ])

                writer.writerow([
                    self.current_time,
                    self._get_terminal_serving_satellite_id(terminal),
                    self._get_terminal_serving_downlink_tx_beam_id(terminal),
                    self._get_terminal_serving_uplink_rx_beam_id(terminal),
                    terminal.get_serving_downlink_signaling_tx_beam_id(),
                    terminal.get_serving_uplink_signaling_rx_beam_id(),
                    getattr(terminal, "current_distance_m", None),
                    getattr(terminal, "current_elevation_deg", None),
                    getattr(terminal, "current_downlink_snr_db", None),
                    # terminal.get_current_downlink_doppler_shift_hz(),
                    terminal.get_selected_eb_n0_db("service_downlink"),
                    getattr(terminal, "current_downlink_eirp_dbw", None),
                    getattr(terminal, "current_downlink_g_over_t_db_per_k", None),
                    getattr(terminal, "current_downlink_tx_gain_db", None),
                    getattr(terminal, "current_downlink_rx_gain_db", None),
                    getattr(terminal, "current_downlink_path_loss_db", None),
                    getattr(terminal, "current_uplink_snr_db", None),
                    # terminal.get_current_uplink_doppler_shift_hz(),
                    terminal.get_selected_eb_n0_db("service_uplink"),
                    getattr(terminal, "current_uplink_eirp_dbw", None),
                    getattr(terminal, "current_uplink_g_over_t_db_per_k", None),
                    getattr(terminal, "current_uplink_tx_gain_db", None),
                    getattr(terminal, "current_uplink_rx_gain_db", None),
                    getattr(terminal, "current_uplink_path_loss_db", None),
                    getattr(terminal, "current_downlink_signaling_snr_db", None),
                    # terminal.get_current_downlink_signaling_doppler_shift_hz(),
                    terminal.get_selected_eb_n0_db("signaling_downlink"),
                    getattr(terminal, "current_downlink_signaling_eirp_dbw", None),
                    getattr(terminal, "current_downlink_signaling_g_over_t_db_per_k", None),
                    getattr(terminal, "current_downlink_signaling_tx_gain_db", None),
                    getattr(terminal, "current_downlink_signaling_rx_gain_db", None),
                    getattr(terminal, "current_downlink_signaling_path_loss_db", None),
                    getattr(terminal, "current_uplink_signaling_snr_db", None),
                    # terminal.get_current_uplink_signaling_doppler_shift_hz(),
                    terminal.get_selected_eb_n0_db("signaling_uplink"),
                    getattr(terminal, "current_uplink_signaling_eirp_dbw", None),
                    getattr(terminal, "current_uplink_signaling_g_over_t_db_per_k", None),
                    getattr(terminal, "current_uplink_signaling_tx_gain_db", None),
                    getattr(terminal, "current_uplink_signaling_rx_gain_db", None),
                    getattr(terminal, "current_uplink_signaling_path_loss_db", None),
                ])
        return None
    # todo 7_15 修改结束

    # todo start: TTC 测控站 SNR - 独立 CSV 结果输出
    def record_current_step_ttc_station_snr_to_csv(self) -> None:
        """
        将当前时刻全部测控站的四类 SNR、多普勒频移和链路预算结果写入独立 CSV。

        输入参数：
            无；读取 self.current_time 和 self.ttc_station_map。
            格式示例：self.current_time = 0。

        输出参数：
            无；结果写入 Output_Files/SNR/TTC_Station。
            格式示例：Output_Files/SNR/TTC_Station/TTC_Station_0.csv。

        返回值：
            None
                格式示例：None。

        功能说明：
            使用与固定终端相同的列结构，记录服务卫星、业务/信令波束、
            几何量以及上下行业务/信令 SNR、多普勒频移和链路预算中间量；不写入固定
            终端目录，也不执行任何接入、切换、波束或带宽计算。

        实现思路 / 实现流程：
            1. 遍历 ttc_station_map；
            2. 为每个测控站构造独立 CSV 路径；
            3. 新文件先写入与固定终端相同的表头；
            4. 将当前时刻结果追加为一行，缺失结果按 None 写出。
        """
        project_root = Path(__file__).resolve().parents[2]
        header = [
            "Time",
            "Serving_Satellite_ID",
            "Serving_Downlink_Tx_Beam_ID",
            "Serving_Uplink_Rx_Beam_ID",
            "Serving_Downlink_Signaling_Tx_Beam_ID",
            "Serving_Uplink_Signaling_Rx_Beam_ID",
            "Distance",
            "Elevation",
            "Downlink_Service_C_N0",
            # "Downlink_Doppler_Shift_Hz",
            "Downlink_Service_EIRP",
            "Downlink_Service_G_over_T",
            "Downlink_Service_Tx_Gain",
            "Downlink_Service_Rx_Gain",
            "Downlink_Service_Path_Loss",
            "Uplink_Service_C_N0",
            # "Uplink_Doppler_Shift_Hz",
            "Uplink_Service_EIRP",
            "Uplink_Service_G_over_T",
            "Uplink_Service_Tx_Gain",
            "Uplink_Service_Rx_Gain",
            "Uplink_Service_Path_Loss",
            "Downlink_Signaling_C_N0",
            # "Downlink_Signaling_Doppler_Shift_Hz",
            "Downlink_Signaling_EIRP",
            "Downlink_Signaling_G_over_T",
            "Downlink_Signaling_Tx_Gain",
            "Downlink_Signaling_Rx_Gain",
            "Downlink_Signaling_Path_Loss",
            "Uplink_Signaling_C_N0",
            # "Uplink_Signaling_Doppler_Shift_Hz",
            "Uplink_Signaling_EIRP",
            "Uplink_Signaling_G_over_T",
            "Uplink_Signaling_Tx_Gain",
            "Uplink_Signaling_Rx_Gain",
            "Uplink_Signaling_Path_Loss",
        ]

        for station in self.ttc_station_map.values():
            station_id = self._get_terminal_id(station)
            csv_path = (
                project_root
                / "Output_Files"
                / "SNR"
                / "TTC_Station"
                / "{}.csv".format(station_id)
            )
            csv_path.parent.mkdir(parents=True, exist_ok=True)
            is_new_file = not csv_path.exists()

            with csv_path.open("a", encoding="utf-8-sig", newline="") as csv_file:
                writer = csv.writer(csv_file)
                if is_new_file:
                    writer.writerow(header)

                writer.writerow([
                    self.current_time,
                    self._get_terminal_serving_satellite_id(station),
                    self._get_terminal_serving_downlink_tx_beam_id(station),
                    self._get_terminal_serving_uplink_rx_beam_id(station),
                    station.get_serving_downlink_signaling_tx_beam_id(),
                    station.get_serving_uplink_signaling_rx_beam_id(),
                    getattr(station, "current_distance_m", None),
                    getattr(station, "current_elevation_deg", None),
                    getattr(station, "current_downlink_snr_db", None),
                    # station.get_current_downlink_doppler_shift_hz(),
                    getattr(station, "current_downlink_eirp_dbw", None),
                    getattr(station, "current_downlink_g_over_t_db_per_k", None),
                    getattr(station, "current_downlink_tx_gain_db", None),
                    getattr(station, "current_downlink_rx_gain_db", None),
                    getattr(station, "current_downlink_path_loss_db", None),
                    getattr(station, "current_uplink_snr_db", None),
                    # station.get_current_uplink_doppler_shift_hz(),
                    getattr(station, "current_uplink_eirp_dbw", None),
                    getattr(station, "current_uplink_g_over_t_db_per_k", None),
                    getattr(station, "current_uplink_tx_gain_db", None),
                    getattr(station, "current_uplink_rx_gain_db", None),
                    getattr(station, "current_uplink_path_loss_db", None),
                    getattr(station, "current_downlink_signaling_snr_db", None),
                    # station.get_current_downlink_signaling_doppler_shift_hz(),
                    getattr(station, "current_downlink_signaling_eirp_dbw", None),
                    getattr(station, "current_downlink_signaling_g_over_t_db_per_k", None),
                    getattr(station, "current_downlink_signaling_tx_gain_db", None),
                    getattr(station, "current_downlink_signaling_rx_gain_db", None),
                    getattr(station, "current_downlink_signaling_path_loss_db", None),
                    getattr(station, "current_uplink_signaling_snr_db", None),
                    # station.get_current_uplink_signaling_doppler_shift_hz(),
                    getattr(station, "current_uplink_signaling_eirp_dbw", None),
                    getattr(station, "current_uplink_signaling_g_over_t_db_per_k", None),
                    getattr(station, "current_uplink_signaling_tx_gain_db", None),
                    getattr(station, "current_uplink_signaling_rx_gain_db", None),
                    getattr(station, "current_uplink_signaling_path_loss_db", None),
                ])

        return None
    # todo end: TTC 测控站 SNR - 独立 CSV 结果输出

    # todo 7_15 修改开始
    def record_current_step_bandwidth_allocation_to_csv(self) -> None:
        """
        将当前时刻全部终端的带宽分配结果追加记录到各自 CSV 文件。

        输入参数：
            无。

        输出参数：
            无。

        返回值：
            None

        功能说明：
            - 遍历全部飞行终端、固定终端和测控站；
            - 为每个终端创建或追加写入一个带宽分配结果 CSV；
            - 记录四类链路的 allocated_bandwidth_hz、failure_reason、
              selected_modulation、selected_coding、选中 MCS 的信息速率、Eb/N0
              与解调门限。


        实现思路 / 实现流程：
            1. 构造终端列表；
            2. 根据终端类型选择输出子目录；
            3. 若 CSV 文件不存在，则先写入表头；
            4. 依次读取 service_uplink、service_downlink、signaling_uplink、
               signaling_downlink 的带宽分配结果并追加一行。
            5. allocated_bandwidth_hz 格式示例：100000.0 或 None；
            6. failure_reason 格式示例："insufficient_beam_bandwidth" 或 None；
            7. selected_modulation 格式示例："BPSK" 或 None；
            8. selected_coding 格式示例："2/3 LDPC" 或 None。
            9. selected_information_rate_kbps 格式示例：64.0 或 None。
            10. selected_eb_n0_db 格式示例：8.5 或 None。
            11. selected_demodulation_threshold_db 格式示例：3.0 或 None。
        """
        project_root = Path(__file__).resolve().parents[2]
        terminal_list = []
        terminal_list.extend(self.flying_terminal_map.values())
        terminal_list.extend(self.fixed_terminal_map.values())
        # todo start: TTC 测控站带宽分配 - 加入带宽结果输出列表
        # 作用：按固定终端相同列结构记录测控站四类链路的带宽分配结果。
        terminal_list.extend(self.ttc_station_map.values())
        # todo end: TTC 测控站带宽分配 - 加入带宽结果输出列表

        link_type_list = [
            "service_uplink",
            "service_downlink",
            "signaling_uplink",
            "signaling_downlink",
        ]

        for terminal in terminal_list:
            terminal_id = self._get_terminal_id(terminal)
            terminal_type = self._infer_terminal_type(terminal)

            if terminal_type == "flying_terminal":
                terminal_folder_name = "Flying_Terminal"
            elif terminal_type == "fixed_terminal":
                terminal_folder_name = "Fixed_Terminal"
            # todo start: TTC 测控站带宽分配 - 独立结果目录
            # 作用：测控站结果写入 Bandwidth_Allocation/TTC_Station，避免混入固定终端目录。
            elif terminal_type == "ttc_station":
                terminal_folder_name = "TTC_Station"
            # todo end: TTC 测控站带宽分配 - 独立结果目录
            else:
                raise ValueError(
                    "Unsupported terminal type '{}' for terminal '{}'.".format(
                        terminal_type,
                        terminal_id,
                    )
                )

            csv_path = (
                    project_root
                    / "Output_Files"
                    / "Bandwidth_Allocation"
                    / terminal_folder_name
                    / "{}.csv".format(terminal_id)
            )

            csv_path.parent.mkdir(parents=True, exist_ok=True)
            is_new_file = not csv_path.exists()

            with csv_path.open("a", encoding="utf-8-sig", newline="") as csv_file:
                writer = csv.writer(csv_file)

                if is_new_file:
                    header = [
                        "current_time",
                        "terminal_id",
                        "serving_satellite_id",
                    ]
                    for link_type in link_type_list:
                        header.extend([
                            "{}_selected_modulation".format(link_type),
                            "{}_selected_coding".format(link_type),
                            "{}_selected_information_rate_kbps".format(link_type),
                            # todo 7_24 新增：相邻记录 Eb/N0 与选中 MCS 的门限，便于比较。
                            "{}_selected_eb_n0_db".format(link_type),
                            "{}_selected_demodulation_threshold_db".format(link_type),
                            "{}_allocated_bandwidth_hz".format(link_type),
                            "{}_failure_reason".format(link_type),
                        ])
                    writer.writerow(header)

                row = [
                    self.current_time,
                    terminal_id,
                    self._get_terminal_serving_satellite_id(terminal),
                ]
                for link_type in link_type_list:
                    row.append(terminal.get_selected_modulation(link_type))
                    row.append(terminal.get_selected_coding(link_type))
                    selected_information_rate_bps = terminal.get_selected_information_rate_bps(link_type)
                    row.append(
                        None
                        if selected_information_rate_bps is None
                        else selected_information_rate_bps / 1000.0
                    )
                    # todo 7_24 新增：输出选中 MCS 的质量评估值。
                    row.append(terminal.get_selected_eb_n0_db(link_type))
                    row.append(
                        terminal.get_selected_demodulation_threshold_db(link_type)
                    )
                    row.append(terminal.get_allocated_bandwidth_hz(link_type))
                    row.append(terminal.get_bandwidth_allocation_failure_reason(link_type))

                writer.writerow(row)

        return None
    # todo 7_15 修改结束

    # ---------------------------------------------------------------------
    # 以下为内部辅助方法
    # ---------------------------------------------------------------------

    def _get_config_value(self, candidate_names: Sequence[str], default: Any = None) -> Any:
        """
        从配置对象中按候选名称顺序读取配置值。

        输入参数：
            candidate_names : Sequence[str]
                候选属性名列表。
                数据格式示例：["time_step_s", "TIME_STEP_S", "time_step"]

            default : Any, optional
                当所有候选属性均不存在时返回的默认值。

        输出参数：
            无。

        返回值：
            Any
                读取到的配置值或默认值。
        """
        for name in candidate_names:
            if hasattr(self.config_module, name):
                value = getattr(self.config_module, name)
                if callable(value):
                    return value()
                return value
        return default

    def _get_entity_specs(
        self,
        list_attribute_names: Sequence[str],
        builder_names: Sequence[str],
    ) -> List[Any]:
        """
        从配置中读取实体对象列表或实体配置列表。

        输入参数：
            list_attribute_names : Sequence[str]
                可能的列表属性名称列表。
                数据格式示例：["leo_satellite_configs", "LEO_SATELLITE_CONFIGS"]

            builder_names : Sequence[str]
                可能的 builder 方法名列表。
                数据格式示例：["build_leo_satellite_configs", "get_leo_satellite_configs"]

        输出参数：
            无。

        返回值：
            List[Any]
                实体对象或实体配置的列表。

        说明：
            当前版本优先使用 builder 接口，以对齐“analysis_config.py 输出原始配置、
            scenario_helper.py 在初始化阶段完成对象装配”的职责划分；
            若 builder 不存在，再兼容直接提供的列表属性。
        """
        for builder_name in builder_names:
            if hasattr(self.config_module, builder_name):
                builder = getattr(self.config_module, builder_name)
                if callable(builder):
                    result = builder()
                    return self._normalize_specs_to_list(result)


        # for attribute_name in list_attribute_names:
        #     if hasattr(self.config_module, attribute_name):
        #         result = getattr(self.config_module, attribute_name)
        #         return self._normalize_specs_to_list(result)

        return []

    def _normalize_specs_to_list(self, specs: Any) -> List[Any]:
        """
        将配置读取结果归一化为列表。

        输入参数：
            specs : Any
                原始配置读取结果。
                数据格式示例：
                1. None
                2. 单个对象
                3. 单个 dict
                4. list/tuple
                5. dict 映射

        输出参数：
            无。

        返回值：
            List[Any]
                归一化后的列表。
        """
        if specs is None:
            return []
        if isinstance(specs, list):
            return specs
        if isinstance(specs, tuple):
            return list(specs)
        if isinstance(specs, dict):
            return list(specs.values())
        return [specs]

    def _build_entity_map(
        self,
        entity_specs: List[Any],
        entity_class: Any,
        id_attribute_name: str,
        entity_name: str,
    ) -> Dict[str, Any]:
        """
        将对象列表或配置列表转换为 ID -> 对象的映射表。

        输入参数：
            entity_specs : List[Any]
                实体对象列表或实体配置列表。

            entity_class : Any
                实体类，例如 LEOSatellite、FlyingTerminal。

            id_attribute_name : str
                对象 ID 属性名。
                数据格式示例："satellite_id"、"terminal_id"、"station_id"。

            entity_name : str
                实体名称，仅用于错误提示。
                数据格式示例："LEO satellite"。

        输出参数：
            无。

        返回值：
            Dict[str, Any]
                对象 ID 到对象实例的映射表。
        """
        result_map = {}

        for spec in entity_specs: #遍历字典列表
            entity_obj = self._instantiate_entity(spec=spec, entity_class=entity_class) # 生成类对象
            entity_id = getattr(entity_obj, id_attribute_name, None)

            # # 验证ID有效性
            # if not isinstance(entity_id, str) or entity_id == "":
            #     raise ValueError(
            #         "Each {} must provide non-empty string attribute '{}'.".format(
            #             entity_name,
            #             id_attribute_name,
            #         )
            #     )

            # # 验证ID唯一性
            # if entity_id in result_map:
            #     raise ValueError(
            #         "Duplicate {} id detected: '{}'".format(entity_name, entity_id)
            #     )

            result_map[entity_id] = entity_obj

        return result_map

    def _instantiate_entity(self, spec: Any, entity_class: Any) -> Any:
        """
        根据输入 spec 构造实体对象。

        输入参数：
            spec : Any
                单个对象实例或 dict 配置。

            entity_class : Any
                目标实体类。

        输出参数：
            无。

        返回值：
            Any
                构造得到的实体对象。

        实现思路 / 实现流程：
            1. 若 spec 已经是目标类对象，则直接返回；
            2. 若 spec 为 dict，则先做“配置到对象输入”的归一化处理；
            3. 若 dict 中未显式提供 current_time，则自动补上当前 self.current_time；
            4. 对终端中的 antenna_set_config_list 做 AntennaModel 构造；
            5. 对地面站中的 tx_antenna_model_config / rx_antenna_model_config 做 AntennaModel 构造；
            6. 对卫星中的 tx_beam_id_map / rx_beam_id_map 原始配置分别构造 TransmitBeam / ReceiveBeam；
            7. 对 system_id、leo_subtype、geo_subtype 等普通字段保持透传；
            8. 最后调用 entity_class(**spec_dict) 构造实体；
            9. 其余情况抛出 TypeError。
        """
        # if isinstance(spec, entity_class):
        #     return spec

        if isinstance(spec, dict):
            spec_copy = deepcopy(spec)
            spec_copy.setdefault("current_time", self.current_time)
            # system_id 等普通标量字段保持原样透传，这里只处理需要对象化的嵌套配置

            # 将配置字典中的键"antenna_model_config"换成键"antenna_model"，将"antenna_model_config"的值换成AntennaModel对象
            # 将终端 antenna_set_config_list、地面站天线配置换成 AntennaModel 对象
            # 将配置字典中的 Tx/Rx 波束配置字典换成 TransmitBeam / ReceiveBeam 对象字典
            # 即创建 AntennaModel 对象和 Tx/Rx 波束对象
            spec_copy = self._normalize_entity_spec_for_instantiation(
                spec_dict=spec_copy,
                entity_class=entity_class,
            )

            return entity_class(**spec_copy)  # 根据字典创建 LEOSatellite/GEOSatellite/FlyingTerminal/FixedTerminal/GroundStation 对象

        raise TypeError(
            "Entity spec must be an instance of {} or dict, got {}.".format(
                entity_class.__name__,
                type(spec).__name__,
            )
        )

    def _normalize_entity_spec_for_instantiation(
        self,
        spec_dict: Dict[str, Any],
        entity_class: Any,
    ) -> Dict[str, Any]:
        """
        将“纯配置字典”归一化为可直接传入实体类构造函数的输入字典。
        将终端配置字典中的 "antenna_set_config_list" 替换为 "antenna_set_list"，并将每套天线配置转换为 AntennaModel 对象。
        将地面站配置字典中的 "tx_antenna_model_config" / "rx_antenna_model_config" 分别替换为 "tx_antenna_model" / "rx_antenna_model"，其“值”赋值为天线对象。
        将卫星配置字典中的 tx_beam_id_map / rx_beam_id_map 中每个 beam_ID 对应的“值”赋值成创建好的波束对象

        输入参数：
            spec_dict : Dict[str, Any]
                单个实体的原始配置字典。

            entity_class : Any
                目标实体类。

        输出参数：
            无。

        返回值：
            Dict[str, Any]
                已完成嵌套对象构造的配置字典。

        说明：
            当前该方法的主要作用是支持以下两类“纯配置风格”输入：
            1. 终端 antenna_set_config_list -> antenna_set_list；
            2. 地面站 tx_antenna_model_config / rx_antenna_model_config -> AntennaModel 对象；
            3. tx_beam_id_map 中的原始波束配置 dict -> TransmitBeam 对象；
            4. rx_beam_id_map 中的原始波束配置 dict -> ReceiveBeam 对象。
            5. system_id、leo_subtype、geo_subtype 等普通字段保持不变，直接传给实体类构造函数。

            这样可以保持 analysis_config.py 仅保存配置数据，不直接构造对象。
        """
        normalized = deepcopy(spec_dict)

        # 飞行终端 / 固定终端：构造多套终端天线对象。
        if entity_class in (FlyingTerminal, FixedTerminal):
            if "antenna_set_config_list" in normalized:
                normalized["antenna_set_list"] = self._build_antenna_set_list_from_config(
                    normalized.pop("antenna_set_config_list")
                )

        # todo start: TTC 测控站节点 - 构造卫星链路天线对象
        # TTCStation 虽继承 FixedTerminal，但 entity_class 是独立类型，需要显式装配天线。
        if entity_class is TTCStation:
            if "antenna_set_config_list" in normalized:
                normalized["antenna_set_list"] = self._build_antenna_set_list_from_config(
                    normalized.pop("antenna_set_config_list")
                )
        # todo end: TTC 测控站节点 - 构造卫星链路天线对象

        # 地面站：分别构造发射天线对象和接收天线对象。
        if entity_class is GroundStation:
            if "tx_antenna_model_config" in normalized:
                normalized["tx_antenna_model"] = self._build_antenna_model_from_config(
                    normalized.pop("tx_antenna_model_config")
                )
            if "rx_antenna_model_config" in normalized:
                normalized["rx_antenna_model"] = self._build_antenna_model_from_config(
                    normalized.pop("rx_antenna_model_config")
                )


        # elif isinstance(normalized.get("antenna_model"), dict):
        #     normalized["antenna_model"] = self._build_antenna_model_from_config(
        #         normalized["antenna_model"]
        #     )

        # 卫星：支持 tx_beam_id_map / rx_beam_id_map 的 value 为原始波束配置 dict。
        if entity_class in (LEOSatellite, GEOSatellite):

            tx_beam_id_map = normalized.get("tx_beam_id_map", {})
            if isinstance(tx_beam_id_map, dict):
                normalized["tx_beam_id_map"] = self._normalize_tx_beam_id_map(
                    tx_beam_id_map=tx_beam_id_map,
                    parent_satellite_id=normalized.get("satellite_id"),
                )

            rx_beam_id_map = normalized.get("rx_beam_id_map", {})
            if isinstance(rx_beam_id_map, dict):
                normalized["rx_beam_id_map"] = self._normalize_rx_beam_id_map(
                    rx_beam_id_map=rx_beam_id_map,
                    parent_satellite_id=normalized.get("satellite_id"),
                )

        return normalized

    def _normalize_tx_beam_id_map(
        self,
        tx_beam_id_map: Dict[str, Any],
        parent_satellite_id: Optional[str] = None,
    ) -> Dict[str, TransmitBeam]:
        """
        将 tx_beam_id_map 归一化为 tx_beam_id -> TransmitBeam 对象的映射。

        输入参数：
            tx_beam_id_map : Dict[str, Any]
                原始发射波束映射。
                数据格式示例：
                {
                    "LEO_Polar_0_0_TxBeam_0": {原始发射波束配置字典}
                }

            parent_satellite_id : Optional[str]
                所属卫星 ID。
                数据格式示例："LEO_Polar_0_0"。

        输出参数：
            无。

        返回值：
            Dict[str, TransmitBeam]
                发射波束 ID 到 TransmitBeam 对象的映射。
                数据格式示例：{"LEO_Polar_0_0_TxBeam_0": TransmitBeam(...)}。

        功能说明：
            - 将配置模板生成的发射波束 dict 转换为 TransmitBeam 对象；
            - 该结果直接传入 LEOSatellite / GEOSatellite 的 tx_beam_id_map。

        实现思路：
            - 遍历原始映射；
            - 对每个 value 调用 _build_tx_beam_from_spec()；
            - 保留原始 beam_id 作为字典 key。
        """
        normalized_map = {}

        for beam_id, beam_spec in tx_beam_id_map.items():
            normalized_map[beam_id] = self._build_tx_beam_from_spec(
                beam_spec=beam_spec,
                default_beam_id=beam_id,
                default_parent_satellite_id=parent_satellite_id,
            )

        return normalized_map

    def _normalize_rx_beam_id_map(
        self,
        rx_beam_id_map: Dict[str, Any],
        parent_satellite_id: Optional[str] = None,
    ) -> Dict[str, ReceiveBeam]:
        """
        将 rx_beam_id_map 归一化为 rx_beam_id -> ReceiveBeam 对象的映射。

        输入参数：
            rx_beam_id_map : Dict[str, Any]
                原始接收波束映射。
                数据格式示例：
                {
                    "LEO_Polar_0_0_RxBeam_0": {原始接收波束配置字典}
                }

            parent_satellite_id : Optional[str]
                所属卫星 ID。
                数据格式示例："LEO_Polar_0_0"。

        输出参数：
            无。

        返回值：
            Dict[str, ReceiveBeam]
                接收波束 ID 到 ReceiveBeam 对象的映射。
                数据格式示例：{"LEO_Polar_0_0_RxBeam_0": ReceiveBeam(...)}。

        功能说明：
            - 将配置模板生成的接收波束 dict 转换为 ReceiveBeam 对象；
            - 该结果直接传入 LEOSatellite / GEOSatellite 的 rx_beam_id_map。

        实现思路：
            - 遍历原始映射；
            - 对每个 value 调用 _build_rx_beam_from_spec()；
            - 保留原始 beam_id 作为字典 key。
        """
        normalized_map = {}

        for beam_id, beam_spec in rx_beam_id_map.items():
            normalized_map[beam_id] = self._build_rx_beam_from_spec(
                beam_spec=beam_spec,
                default_beam_id=beam_id,
                default_parent_satellite_id=parent_satellite_id,
            )

        return normalized_map


    def _build_antenna_set_list_from_config(self, antenna_set_config_list: List[Dict[str, Any]]) -> List[Dict[str, AntennaModel]]:
        """
        根据终端天线套配置列表构造终端天线套对象列表。

        输入参数：
            antenna_set_config_list : List[Dict[str, Any]]
                终端天线套原始配置列表。
                数据格式示例：
                [
                    {
                        "tx_antenna_model_config": {...},
                        "rx_antenna_model_config": {...},
                    },
                    {
                        "tx_antenna_model_config": {...},
                        "rx_antenna_model_config": {...},
                    },
                    {
                        "tx_antenna_model_config": {...},
                        "rx_antenna_model_config": {...},
                    },
                ]

        输出参数：
            无。

        返回值：
            List[Dict[str, AntennaModel]]
                终端天线套对象列表。
                返回值示例：
                [
                    {
                        "tx_antenna_model": AntennaModel(...),
                        "rx_antenna_model": AntennaModel(...),
                    }
                ]

        功能说明：
             - 将 analysis_config.py 中的终端天线配置转换为实体层需要的 antenna_set_list；
            - 每一套天线包含一个发射天线对象和一个接收天线对象。

        实现思路：
            1. 遍历 antenna_set_config_list；
            2. 分别读取每套配置中的 tx_antenna_model_config 和 rx_antenna_model_config；
            3. 调用 _build_antenna_model_from_config() 构造 AntennaModel 对象；
            4. 将 Tx/Rx 天线对象组装为一套天线并追加到返回列表。
        """
        antenna_set_list = []

        for antenna_set_config in antenna_set_config_list:
            antenna_set_list.append(
                {
                    "tx_antenna_model": self._build_antenna_model_from_config(
                        antenna_set_config["tx_antenna_model_config"]
                    ),
                    "rx_antenna_model": self._build_antenna_model_from_config(
                        antenna_set_config["rx_antenna_model_config"]
                    ),
                }
            )

        return antenna_set_list


    def _build_antenna_model_from_config(self, antenna_model_config: Any) -> AntennaModel:
        """
        根据天线原始配置字典构造 AntennaModel 对象。

        输入参数：
            antenna_model_config : Any
                天线配置字典。

        输出参数：
            无。

        返回值：
            AntennaModel
                构造得到的天线模型对象。

        功能和实现思路：
            该函数只接收原始天线配置 dict，并通过 AntennaModel(**config) 构造天线模型对象。
        """
        # if isinstance(antenna_model_config, AntennaModel):
        #     return antenna_model_config

        if not isinstance(antenna_model_config, dict):
            raise TypeError(
                "antenna_model_config must be dict, got {}.".format(
                    type(antenna_model_config).__name__
                )
            )

        return AntennaModel(**deepcopy(antenna_model_config))

    def _build_tx_beam_from_spec(
        self,
        beam_spec: Any,
        default_beam_id: Optional[str] = None,
        default_parent_satellite_id: Optional[str] = None,
    ) -> TransmitBeam:
        """
        根据原始发射波束配置构造 TransmitBeam 对象。

        输入参数：
            beam_spec : Any
                原始发射波束配置字典。
                数据格式示例：
                {
                    "beam_id": "LEO_Polar_0_0_TxBeam_0",
                    "downlink_frequency_hz": 19e9,
                    "tx_antenna_model_config": {...}
                }

            default_beam_id : Optional[str]
                当 beam_spec 中缺少 beam_id 时使用的默认值。
                数据格式示例："LEO_Polar_0_0_TxBeam_0"。

            default_parent_satellite_id : Optional[str]
                当 beam_spec 中缺少 parent_satellite_id 时使用的默认值。
                数据格式示例："LEO_Polar_0_0"。

        输出参数：
            无。

        返回值：
            TransmitBeam
                构造得到的发射波束对象。
                数据格式示例：TransmitBeam(...)。

        功能说明：
            - 将纯配置风格的发射波束 dict 转换为 TransmitBeam；
            - 同时把 tx_antenna_model_config 转换为 tx_antenna_model。

        实现思路：
            - 复制原始配置；
            - 补齐默认 beam_id 与 parent_satellite_id；
            - 构造发射侧天线模型；
            - 调用 TransmitBeam(**beam_spec_copy)。
        """
        beam_spec_copy = deepcopy(beam_spec)
        beam_spec_copy.setdefault("beam_id", default_beam_id)
        beam_spec_copy.setdefault("parent_satellite_id", default_parent_satellite_id)

        if "tx_antenna_model_config" in beam_spec_copy and "tx_antenna_model" not in beam_spec_copy:
            beam_spec_copy["tx_antenna_model"] = self._build_antenna_model_from_config(
                beam_spec_copy.pop("tx_antenna_model_config")
            )

        return TransmitBeam(**beam_spec_copy)

    def _build_rx_beam_from_spec(
        self,
        beam_spec: Any,
        default_beam_id: Optional[str] = None,
        default_parent_satellite_id: Optional[str] = None,
    ) -> ReceiveBeam:
        """
        根据原始接收波束配置构造 ReceiveBeam 对象。

        输入参数：
            beam_spec : Any
                原始接收波束配置字典。
                数据格式示例：
                {
                    "beam_id": "LEO_Polar_0_0_RxBeam_0",
                    "uplink_frequency_hz": 29e9,
                    "rx_antenna_model_config": {...}
                }

            default_beam_id : Optional[str]
                当 beam_spec 中缺少 beam_id 时使用的默认值。
                数据格式示例："LEO_Polar_0_0_RxBeam_0"。

            default_parent_satellite_id : Optional[str]
                当 beam_spec 中缺少 parent_satellite_id 时使用的默认值。
                数据格式示例："LEO_Polar_0_0"。

        输出参数：
            无。

        返回值：
            ReceiveBeam
                构造得到的接收波束对象。
                数据格式示例：ReceiveBeam(...)。

        功能说明：
            - 将纯配置风格的接收波束 dict 转换为 ReceiveBeam；
            - 同时把 rx_antenna_model_config 转换为 rx_antenna_model。

        实现思路：
            - 复制原始配置；
            - 补齐默认 beam_id 与 parent_satellite_id；
            - 构造接收侧天线模型；
            - 调用 ReceiveBeam(**beam_spec_copy)。
        """
        beam_spec_copy = deepcopy(beam_spec)
        beam_spec_copy.setdefault("beam_id", default_beam_id)
        beam_spec_copy.setdefault("parent_satellite_id", default_parent_satellite_id)

        if "rx_antenna_model_config" in beam_spec_copy and "rx_antenna_model" not in beam_spec_copy:
            beam_spec_copy["rx_antenna_model"] = self._build_antenna_model_from_config(
                beam_spec_copy.pop("rx_antenna_model_config")
            )

        return ReceiveBeam(**beam_spec_copy)

    def _update_positions_by_map(self, node_map: Dict[str, Any]) -> None:
        """
        遍历映射表中的对象并调用其 update_position(self.current_time)。

        输入参数：
            node_map : Dict[str, Any]
                对象映射表。
                数据格式示例：{"LEO_Polar_0_0": leo_obj_0, "LEO_Polar_0_1": leo_obj_1}

        输出参数：
            无。

        返回值：
            None
        """
        for node_obj in node_map.values():

            node_obj.update_position(self.current_time)

    def _get_terminal_id(self, terminal: Any) -> str:
        """
        读取终端 ID。

        输入参数：
            terminal : Any
                终端对象。

        输出参数：
            无。

        返回值：
            str
                终端 ID。
        """
        terminal_id = getattr(terminal, "terminal_id", None)
        if not isinstance(terminal_id, str) or terminal_id == "":
            raise ValueError("Terminal must provide non-empty string attribute 'terminal_id'.")
        return terminal_id

    def _get_terminal_serving_satellite_id(self, terminal: Any) -> Optional[str]:
        """
        读取终端当前服务卫星 ID。

        输入参数：
            terminal : Any
                终端对象。

        输出参数：
            无。

        返回值：
            Optional[str]
                服务卫星 ID；若为空则返回 None。
        """
        if hasattr(terminal, "get_serving_satellite_id") and callable(getattr(terminal, "get_serving_satellite_id")):
            return terminal.get_serving_satellite_id()
        return getattr(terminal, "serving_satellite_id", None)


    def _get_terminal_serving_downlink_tx_beam_id(self, terminal: Any) -> Optional[str]:
        """
        读取终端当前服务下行发射波束 ID。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

        输出参数：
            无。

        返回值：
            Optional[str]
                服务下行发射波束 ID；若为空则返回 None。
                数据格式示例："LEO_Polar_0_0_TxBeam_0" 或 None。

        功能说明：
            - 为波束分配、资源释放和下行 SNR 计算提供统一读取入口。

        实现思路：
            - 优先调用终端对象的 get_serving_downlink_tx_beam_id()；
            - 若终端没有该方法，则直接读取 serving_downlink_tx_beam_id 属性。
        """
        if hasattr(terminal, "get_serving_downlink_tx_beam_id") and callable(getattr(terminal, "get_serving_downlink_tx_beam_id")):
            return terminal.get_serving_downlink_tx_beam_id()
        return getattr(terminal, "serving_downlink_tx_beam_id", None)

    def _get_terminal_serving_uplink_rx_beam_id(self, terminal: Any) -> Optional[str]:
        """
        读取终端当前服务上行接收波束 ID。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

        输出参数：
            无。

        返回值：
            Optional[str]
                服务上行接收波束 ID；若为空则返回 None。
                数据格式示例："LEO_Polar_0_0_RxBeam_0" 或 None。

        功能说明：
            - 为波束分配、资源释放和后续上行 SNR 计算提供统一读取入口。

        实现思路：
            - 优先调用终端对象的 get_serving_uplink_rx_beam_id()；
            - 若终端没有该方法，则直接读取 serving_uplink_rx_beam_id 属性。
        """
        if hasattr(terminal, "get_serving_uplink_rx_beam_id") and callable(getattr(terminal, "get_serving_uplink_rx_beam_id")):
            return terminal.get_serving_uplink_rx_beam_id()
        return getattr(terminal, "serving_uplink_rx_beam_id", None)


    # def _get_terminal_serving_beam_id(self, terminal: Any) -> Optional[str]:
    #     """
    #     读取终端当前服务波束 ID。
    #
    #     输入参数：
    #         terminal : Any
    #             终端对象。
    #
    #     输出参数：
    #         无。
    #
    #     返回值：
    #         Optional[str]
    #             服务波束 ID；若为空则返回 None。
    #     """
    #     if hasattr(terminal, "get_serving_beam_id") and callable(getattr(terminal, "get_serving_beam_id")):
    #         return terminal.get_serving_beam_id()
    #     return getattr(terminal, "serving_beam_id", None)

    def _set_terminal_serving_satellite(self, terminal: Any, satellite_id: Optional[str]) -> None:
        """
        设置终端当前服务卫星 ID。

        输入参数：
            terminal : Any
                终端对象。

            satellite_id : Optional[str]
                服务卫星 ID。
                数据格式示例："LEO_Polar_0_0" 或 None。

        输出参数：
            无。

        返回值：
            None
        """
        if hasattr(terminal, "set_serving_satellite") and callable(getattr(terminal, "set_serving_satellite")):
            terminal.set_serving_satellite(satellite_id)
            return
        setattr(terminal, "serving_satellite_id", satellite_id)

    def _set_terminal_serving_downlink_tx_beam_id(self, terminal: Any, tx_beam_id: Optional[str]) -> None:
        """
        设置终端当前服务下行发射波束 ID。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

            tx_beam_id : Optional[str]
                服务下行发射波束 ID。
                数据格式示例："LEO_Polar_0_0_TxBeam_0" 或 None。

        输出参数：
            无。

        返回值：
            None

        功能说明：
            - 为波束分配和资源释放提供统一的下行发射波束写回入口。

        实现思路：
            - 优先调用终端对象的 set_serving_downlink_tx_beam_id()；
            - 若终端没有该方法，则直接写入 serving_downlink_tx_beam_id 属性。
        """
        if hasattr(terminal, "set_serving_downlink_tx_beam_id") and callable(
                getattr(terminal, "set_serving_downlink_tx_beam_id")):
            terminal.set_serving_downlink_tx_beam_id(tx_beam_id)
            return
        setattr(terminal, "serving_downlink_tx_beam_id", tx_beam_id)

    def _set_terminal_serving_uplink_rx_beam_id(self, terminal: Any, rx_beam_id: Optional[str]) -> None:
        """
        设置终端当前服务上行接收波束 ID。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

            rx_beam_id : Optional[str]
                服务上行接收波束 ID。
                数据格式示例："LEO_Polar_0_0_RxBeam_0" 或 None。

        输出参数：
            无。

        返回值：
            None

        功能说明：
            - 为波束分配和资源释放提供统一的上行接收波束写回入口。

        实现思路：
            - 优先调用终端对象的 set_serving_uplink_rx_beam_id()；
            - 若终端没有该方法，则直接写入 serving_uplink_rx_beam_id 属性。
        """
        if hasattr(terminal, "set_serving_uplink_rx_beam_id") and callable(
                getattr(terminal, "set_serving_uplink_rx_beam_id")):
            terminal.set_serving_uplink_rx_beam_id(rx_beam_id)
            return
        setattr(terminal, "serving_uplink_rx_beam_id", rx_beam_id)


    # def _set_terminal_serving_beam(self, terminal: Any, beam_id: Optional[str]) -> None:
    #     """
    #     设置终端当前服务波束 ID。
    #
    #     输入参数：
    #         terminal : Any
    #             终端对象。
    #
    #         beam_id : Optional[str]
    #             服务波束 ID。
    #             数据格式示例："Beam_0" 或 None。
    #
    #     输出参数：
    #         无。
    #
    #     返回值：
    #         None
    #     """
    #     if hasattr(terminal, "set_serving_beam") and callable(getattr(terminal, "set_serving_beam")):
    #         terminal.set_serving_beam(beam_id)
    #         return
    #     setattr(terminal, "serving_beam_id", beam_id)

    def _set_terminal_current_elevation_deg(self, terminal: Any, elevation_deg: Optional[float]) -> None:
        """
        设置终端当前服务仰角。

        输入参数：
            terminal : Any
                终端对象。

            elevation_deg : Optional[float]
                仰角，单位度。
                数据格式示例：35.2 或 None。

        输出参数：
            无。

        返回值：
            None
        """
        if hasattr(terminal, "set_current_elevation_deg") and callable(getattr(terminal, "set_current_elevation_deg")):
            terminal.set_current_elevation_deg(elevation_deg)
            return
        setattr(terminal, "current_elevation_deg", elevation_deg)

    def _set_terminal_current_distance_m(self, terminal: Any, distance_m: Optional[float]) -> None:
        """
        设置终端当前服务距离。

        输入参数：
            terminal : Any
                终端对象。

            distance_m : Optional[float]
                距离，单位米。
                数据格式示例：1300000.0 或 None。

        输出参数：
            无。

        返回值：
            None
        """
        if hasattr(terminal, "set_current_distance_m") and callable(getattr(terminal, "set_current_distance_m")):
            terminal.set_current_distance_m(distance_m)
            return
        setattr(terminal, "current_distance_m", distance_m)

    def _set_terminal_current_downlink_snr_db(self, terminal: Any, snr_db: Optional[float]) -> None:
        """
        设置终端当前下行 SNR。

        输入参数：
            terminal : Any
                终端对象。

            snr_db : Optional[float]
                下行 SNR，单位 dB。
                数据格式示例：11.2 或 None。

        输出参数：
            无。

        返回值：
            None
        """
        if hasattr(terminal, "set_current_downlink_snr_db") and callable(getattr(terminal, "set_current_downlink_snr_db")):
            terminal.set_current_downlink_snr_db(snr_db)
            return
        setattr(terminal, "current_downlink_snr_db", snr_db)

    def _set_terminal_current_downlink_eirp_dbw(self, terminal: Any, eirp_dbw: Optional[float]) -> None:
        """
        设置终端当前下行链路预算中的 EIRP。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            eirp_dbw : Optional[float]
                当前下行 EIRP，单位 dBW。
                数据格式示例：40.0 或 None。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 若终端对象提供 set_current_downlink_eirp_dbw(...)，则优先调用该 setter；
            2. 否则直接写入 terminal.current_downlink_eirp_dbw；
            3. 支持传入 None，用于清空当前时刻的下行 EIRP 结果。
        """
        if hasattr(terminal, "set_current_downlink_eirp_dbw") and callable(getattr(terminal, "set_current_downlink_eirp_dbw")):
            terminal.set_current_downlink_eirp_dbw(eirp_dbw)
            return
        setattr(terminal, "current_downlink_eirp_dbw", eirp_dbw)

    def _set_terminal_current_downlink_g_over_t_db_per_k(
        self,
        terminal: Any,
        g_over_t_db_per_k: Optional[float],
    ) -> None:
        """
        设置终端当前下行链路预算中的 G/T。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            g_over_t_db_per_k : Optional[float]
                当前下行 G/T，单位 dB/K。
                数据格式示例：5.3 或 None。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 若终端对象提供 set_current_downlink_g_over_t_db_per_k(...)，则优先调用该 setter；
            2. 否则直接写入 terminal.current_downlink_g_over_t_db_per_k；
            3. 支持传入 None，用于清空当前时刻的下行 G/T 结果。
        """
        if hasattr(terminal, "set_current_downlink_g_over_t_db_per_k") and callable(
            getattr(terminal, "set_current_downlink_g_over_t_db_per_k")
        ):
            terminal.set_current_downlink_g_over_t_db_per_k(g_over_t_db_per_k)
            return
        setattr(terminal, "current_downlink_g_over_t_db_per_k", g_over_t_db_per_k)

    def _set_terminal_current_downlink_tx_gain_db(self, terminal: Any, tx_gain_db: Optional[float]) -> None:
        """
        设置终端当前下行链路预算中的发射增益。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            tx_gain_db : Optional[float]
                当前下行链路的发射天线增益，单位 dB。
                数据格式示例：20.0 或 None。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 若终端对象提供 set_current_downlink_tx_gain_db(...)，则优先调用该 setter；
            2. 否则直接写入 terminal.current_downlink_tx_gain_db；
            3. 支持传入 None，用于清空当前时刻的发射增益结果。
        """
        if hasattr(terminal, "set_current_downlink_tx_gain_db") and callable(
            getattr(terminal, "set_current_downlink_tx_gain_db")
        ):
            terminal.set_current_downlink_tx_gain_db(tx_gain_db)
            return
        setattr(terminal, "current_downlink_tx_gain_db", tx_gain_db)

    def _set_terminal_current_downlink_rx_gain_db(self, terminal: Any, rx_gain_db: Optional[float]) -> None:
        """
        设置终端当前下行链路预算中的接收增益。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            rx_gain_db : Optional[float]
                当前下行链路的接收天线增益，单位 dB。
                数据格式示例：30.0 或 None。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 若终端对象提供 set_current_downlink_rx_gain_db(...)，则优先调用该 setter；
            2. 否则直接写入 terminal.current_downlink_rx_gain_db；
            3. 支持传入 None，用于清空当前时刻的接收增益结果。
        """
        if hasattr(terminal, "set_current_downlink_rx_gain_db") and callable(
            getattr(terminal, "set_current_downlink_rx_gain_db")
        ):
            terminal.set_current_downlink_rx_gain_db(rx_gain_db)
            return
        setattr(terminal, "current_downlink_rx_gain_db", rx_gain_db)

    def _set_terminal_current_downlink_path_loss_db(
        self,
        terminal: Any,
        path_loss_db: Optional[float],
    ) -> None:
        """
        设置终端当前下行链路预算中的路径损耗。

        输入参数：
            terminal : Any
                终端对象。
                数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

            path_loss_db : Optional[float]
                当前下行链路的路径损耗，单位 dB。
                数据格式示例：182.0 或 None。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 若终端对象提供 set_current_downlink_path_loss_db(...)，则优先调用该 setter；
            2. 否则直接写入 terminal.current_downlink_path_loss_db；
            3. 支持传入 None，用于清空当前时刻的路径损耗结果。
        """
        if hasattr(terminal, "set_current_downlink_path_loss_db") and callable(
            getattr(terminal, "set_current_downlink_path_loss_db")
        ):
            terminal.set_current_downlink_path_loss_db(path_loss_db)
            return
        setattr(terminal, "current_downlink_path_loss_db", path_loss_db)

    def _set_terminal_current_state(self, terminal: Any) -> None:
        """
        更新终端的状态
        输入参数：
            terminal : Any
                终端对象。
        输出参数：
            无。
        """
        terminal.update_terminal_state()

    def _set_terminal_candidate_satellite_ids(self, terminal: Any, satellite_id_list: List[str]) -> None:
        """
        设置终端候选卫星 ID 列表。

        输入参数：
            terminal : Any
                终端对象。

            satellite_id_list : List[str]
                候选卫星 ID 列表。
                数据格式示例：["LEO_Polar_0_0", "LEO_Polar_0_1"]。

        输出参数：
            无。

        返回值：
            None
        """
        setattr(terminal, "candidate_satellite_ids", list(satellite_id_list))

    def _add_terminal_to_satellite_served_list(self, satellite: Any, terminal_id: str) -> None:
        """
        将终端加入卫星服务列表。

        输入参数：
            satellite : Any
                卫星对象。

            terminal_id : str
                终端 ID。
                数据格式示例："Flying_Terminal_0"。

        输出参数：
            无。

        返回值：
            None
        """
        if hasattr(satellite, "add_served_terminal") and callable(getattr(satellite, "add_served_terminal")):
            satellite.add_served_terminal(terminal_id)
            return

        served_terminal_ids = getattr(satellite, "served_terminal_ids", None)
        if served_terminal_ids is None:
            setattr(satellite, "served_terminal_ids", [terminal_id])
            return
        if terminal_id not in served_terminal_ids:
            served_terminal_ids.append(terminal_id)

    def _remove_terminal_from_satellite_served_list(self, satellite: Any, terminal_id: str) -> None:
        """
        将终端从卫星服务列表中移除。

        输入参数：
            satellite : Any
                卫星对象。

            terminal_id : str
                终端 ID。
                数据格式示例："Flying_Terminal_0"。

        输出参数：
            无。

        返回值：
            None
        """
        if hasattr(satellite, "remove_served_terminal") and callable(getattr(satellite, "remove_served_terminal")):
            satellite.remove_served_terminal(terminal_id)
            return

        served_terminal_ids = getattr(satellite, "served_terminal_ids", None)
        if isinstance(served_terminal_ids, list) and terminal_id in served_terminal_ids:
            served_terminal_ids.remove(terminal_id)

    def _add_terminal_to_beam_served_list(self, beam: Any, terminal_id: str) -> None:
        """
        将终端加入波束服务列表。

        输入参数：
            beam : Any
                波束对象。

            terminal_id : str
                终端 ID。
                数据格式示例："Flying_Terminal_0"。

        输出参数：
            无。

        返回值：
            None
        """
        if hasattr(beam, "add_served_terminal") and callable(getattr(beam, "add_served_terminal")):
            beam.add_served_terminal(terminal_id)
            return

        served_terminal_ids = getattr(beam, "served_terminal_ids", None)
        if served_terminal_ids is None:
            setattr(beam, "served_terminal_ids", [terminal_id])
            return
        if terminal_id not in served_terminal_ids:
            served_terminal_ids.append(terminal_id)

    def _remove_terminal_from_beam_served_list(self, beam: Any, terminal_id: str) -> None:
        """
        将终端从波束服务列表中移除。

        输入参数：
            beam : Any
                波束对象。

            terminal_id : str
                终端 ID。
                数据格式示例："Flying_Terminal_0"。

        输出参数：
            无。

        返回值：
            None
        """
        if hasattr(beam, "remove_served_terminal") and callable(getattr(beam, "remove_served_terminal")):
            beam.remove_served_terminal(terminal_id)
            return

        served_terminal_ids = getattr(beam, "served_terminal_ids", None)
        if isinstance(served_terminal_ids, list) and terminal_id in served_terminal_ids:
            served_terminal_ids.remove(terminal_id)

    def _clear_terminal_beam_relationship_only(self, terminal: Any) -> None:
        """
        仅清理终端当前服务 Tx/Rx 波束关系，不清理 serving_satellite_id。

        输入参数：
            terminal : Any
                终端对象。

        输出参数：
            无。

        返回值：
            None

        实现思路 / 实现流程：
            1. 读取 serving_satellite_id、serving_downlink_tx_beam_id 与 serving_uplink_rx_beam_id；
            2. 若能定位到旧 Tx/Rx 波束，则从对应波束服务列表中移除终端；
            3. 将旧 Tx/Rx 波束 is_active 恢复为 True；
            4. 清空终端两个 serving beam 字段；
            5. 清空当前下行 SNR 和下行链路预算中间量，等待重新计算。
        """
        terminal_id = self._get_terminal_id(terminal)
        serving_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        serving_downlink_tx_beam_id = self._get_terminal_serving_downlink_tx_beam_id(terminal)  # todo 可简化，无需编写新函数
        serving_uplink_rx_beam_id = self._get_terminal_serving_uplink_rx_beam_id(terminal)  # todo 可简化，无需编写新函数

        if serving_satellite_id is not None and serving_downlink_tx_beam_id is not None:
            tx_beam = self.get_tx_beam_by_satellite_and_beam_id(
                serving_satellite_id,
                serving_downlink_tx_beam_id,
            )
            self._remove_terminal_from_beam_served_list(beam=tx_beam, terminal_id=terminal_id)
            tx_beam.is_active = True

        if serving_satellite_id is not None and serving_uplink_rx_beam_id is not None:
            rx_beam = self.get_rx_beam_by_satellite_and_beam_id(
                serving_satellite_id,
                serving_uplink_rx_beam_id,
            )
            self._remove_terminal_from_beam_served_list(beam=rx_beam, terminal_id=terminal_id)
            rx_beam.is_active = True

        self._set_terminal_serving_downlink_tx_beam_id(terminal, None) # todo 可简化，无需编写新函数
        self._set_terminal_serving_uplink_rx_beam_id(terminal, None) # todo 可简化，无需编写新函数
        # self._set_terminal_current_downlink_snr_db(terminal, None)
        # self._set_terminal_current_downlink_eirp_dbw(terminal, None)
        # self._set_terminal_current_downlink_g_over_t_db_per_k(terminal, None)
        # self._set_terminal_current_downlink_tx_gain_db(terminal, None)
        # self._set_terminal_current_downlink_rx_gain_db(terminal, None)
        # self._set_terminal_current_downlink_path_loss_db(terminal, None)

    # todo start: 多普勒频移计算 - 阶段5新增统一 ECEF 速度读取与转换

    def _get_object_velocity_ecef_m_s(
        self,
        obj: Any,
        object_name: str,
    ) -> Tuple[float, float, float]:
        """
        读取节点速度，并根据坐标系标识统一转换为 ECEF 速度。

        输入参数：
            obj : Any
                带有 velocity 属性或 get_velocity() 方法的节点对象。
                数据格式示例：LEOSatellite(...)、FlyingTerminal(...)。

            object_name : str
                用于错误信息的节点名称。
                数据格式示例："satellite 'LEO_Polar_0_0'"、
                "terminal 'Flying_Terminal_0'"。

        输出参数：
            无。
            数据格式示例：无。

        返回值：
            Tuple[float, float, float]
                ECEF 坐标系中的速度三元组，单位 m/s。
                数据格式示例：(125.4, -42.8, 3.6)。

        功能说明：
            - 为多普勒频移计算统一提供 ECEF 速度；
            - 坐标系由 velocity["coordinate_type"] 决定，不根据节点类型推断；
            - ECEF 速度直接返回，发射坐标系速度调用新增的独立转换函数处理。

        实现思路 / 实现流程：
            1. 优先调用 get_velocity()，否则读取 velocity 属性；
            2. 校验坐标系标识和三个有限实数速度分量；
            3. 对 ecef 速度直接返回标准化三元组；
            4. 对 launch 速度读取固定发射点经纬度及固定发射方位角；
            5. 调用 launch_velocity_to_ecef_m_s() 并将结果转换为浮点三元组。
        """
        velocity_getter = getattr(obj, "get_velocity", None)
        velocity = (
            velocity_getter()
            if callable(velocity_getter)
            else getattr(obj, "velocity", None)
        )
        if not isinstance(velocity, dict):
            raise TypeError(
                "{} must provide dict velocity or callable get_velocity().".format(
                    object_name
                )
            )

        coordinate_type = velocity.get("coordinate_type")
        velocity_components = []
        for component_name in ("vx_m_s", "vy_m_s", "vz_m_s"):
            if component_name not in velocity:
                raise ValueError(
                    "{} velocity is missing '{}'.".format(
                        object_name,
                        component_name,
                    )
                )
            component_value = velocity[component_name]
            if (
                isinstance(component_value, bool)
                or not isinstance(component_value, Real)
                or not math.isfinite(float(component_value))
            ):
                raise ValueError(
                    "{} velocity['{}'] must be a finite real number.".format(
                        object_name,
                        component_name,
                    )
                )
            velocity_components.append(float(component_value))

        normalized_velocity = tuple(velocity_components)
        if coordinate_type == "ecef":
            return normalized_velocity
        if coordinate_type != "launch":
            raise ValueError(
                "{} velocity coordinate_type must be 'ecef' or 'launch'.".format(
                    object_name
                )
            )

        launch_parameter_getters = (
            "get_launch_point_longitude_deg",
            "get_launch_point_latitude_deg",
            "get_launch_azimuth_deg",
        )
        launch_parameters = []
        for getter_name in launch_parameter_getters:
            getter = getattr(obj, getter_name, None)
            if not callable(getter):
                raise AttributeError(
                    "{} with launch velocity must provide callable {}().".format(
                        object_name,
                        getter_name,
                    )
                )
            launch_parameters.append(getter())

        velocity_ecef_m_s = launch_velocity_to_ecef_m_s(
            velocity_launch_m_s=normalized_velocity,
            launch_longitude_deg=launch_parameters[0],
            launch_latitude_deg=launch_parameters[1],
            launch_azimuth_deg=launch_parameters[2],
        )
        return tuple(float(component) for component in velocity_ecef_m_s)

    # todo end: 多普勒频移计算 - 阶段5新增统一 ECEF 速度读取与转换

    def _get_position_from_object(self, obj: Any, object_name: str) -> Dict[str, Any]:
        """
        从对象中读取 position 字典。

        输入参数：
            obj : Any
                任意带位置字段的对象。

            object_name : str
                对象名称，仅用于错误提示。
                数据格式示例："terminal"、"satellite"。

        输出参数：
            无。

        返回值：
            Dict[str, Any]
                LLH 结构化位置字典。
                数据格式示例：
                {
                    "coordinate_type": "llh",
                    "longitude_deg": 120.0,
                    "latitude_deg": 30.0,
                    "altitude_m": 550000.0,
                }
        """
        if hasattr(obj, "get_position") and callable(getattr(obj, "get_position")):
            position = obj.get_position()
        else:
            position = getattr(obj, "position", None)

        if not isinstance(position, dict):
            raise TypeError("{} must provide dict position or callable get_position().".format(object_name))

        return position

    def _infer_terminal_type(self, terminal: Any) -> str:
        """
        推断终端类型字符串。

        输入参数：
            terminal : Any
                终端对象。

        输出参数：
            无。

        返回值：
            str
                终端类型字符串。
                数据格式示例："flying_terminal"、"fixed_terminal"、"ttc_station"、"unknown_terminal"。
        """
        terminal_id = self._get_terminal_id(terminal)
        if terminal_id in self.flying_terminal_map:
            return "flying_terminal"
        if terminal_id in self.fixed_terminal_map:
            return "fixed_terminal"
        # todo start: TTC 测控站带宽分配 - 测控站类型识别
        # 作用：为测控站选择独立的带宽分配结果输出目录。
        if terminal_id in self.ttc_station_map:
            return "ttc_station"
        # todo end: TTC 测控站带宽分配 - 测控站类型识别
        return "unknown_terminal"

    @staticmethod
    def _is_real_number(value: Any) -> bool:
        """
        判断输入是否为有限实数，并排除 bool。

        输入参数：
            value : Any
                任意输入值。

        输出参数：
            无。

        返回值：
            bool
                若 value 为有限实数且不是 bool，则返回 True；否则返回 False。
        """
        if isinstance(value, bool):
            return False
        return isinstance(value, Real)


    # todo: 地面站初始接入新增包装函数开始
    def clear_ground_station_service_relationship(self, ground_station: Any) -> None:
        """
        清理单个地面站当前接入关系。

        当前版本直接复用终端服务关系清理逻辑。
        """
        self.clear_terminal_service_relationship(ground_station)

    def select_access_satellite_for_ground_station(
        self,
        ground_station: Any,
        min_elevation_deg: float,
    ) -> Dict[str, Any]:
        """
        为单个地面站执行初始接入选星。

        当前版本直接复用终端初始接入选星逻辑。
        """
        return self.select_access_satellite_for_terminal(
            terminal=ground_station,
            min_elevation_deg=min_elevation_deg,
        )

    def apply_access_selection_result_to_ground_station(
        self,
        ground_station: Any,
        selection_result: Dict[str, Any],
    ) -> None:
        """
        将地面站初始接入结果写回地面站对象和目标卫星对象。

        当前版本直接复用终端接入结果写回逻辑。
        """
        self.apply_access_selection_result_to_terminal(
            terminal=ground_station,
            selection_result=selection_result,
        )

    def update_ground_station_access_selection(self, min_elevation_deg: float) -> None:
        """
        遍历全部地面站，完成初始接入服务卫星选择并写回状态。

        当前版本按照终端初始接入流程处理地面站。
        """
        for ground_station in self.ground_station_map.values():
            if hasattr(ground_station, "is_active") and getattr(ground_station, "is_active") is False:
                self.clear_ground_station_service_relationship(ground_station)
                continue

            self.clear_ground_station_service_relationship(ground_station)
            selection_result = self.select_access_satellite_for_ground_station(
                ground_station=ground_station,
                min_elevation_deg=min_elevation_deg,
            )
            self.apply_access_selection_result_to_ground_station(
                ground_station=ground_station,
                selection_result=selection_result,
            )
            # todo start: 接入切换日志输出 - 记录地面站初始接入日志
            # 作用：保持原控制台输出，同时把地面站初始接入结果追加到 Output_Files 接入切换日志。
            self._print_and_record_access_handover_log(
                f"地面站{ground_station.get_terminal_id()}选择卫星{ground_station.get_serving_satellite_id()}，对应仰角{ground_station.get_current_elevation_deg()}"
            )
            # todo end: 接入切换日志输出 - 记录地面站初始接入日志
    # todo: 地面站初始接入新增包装函数结束

    # todo: 地面站切换新增函数开始
    def reset_handover_flags_for_ground_stations(self) -> None:
        """
        清空全部地面站的切换标志。
        """
        for ground_station in self.ground_station_map.values():
            ground_station.set_handover_flag(False)

    def apply_handover_result_to_ground_station(
        self,
        ground_station: Any,
        handover_result: Dict[str, Any],
    ) -> None:
        """
        将地面站切换结果写回地面站对象和目标卫星对象。

        当前版本直接复用终端切换结果写回逻辑。
        """
        self.apply_handover_result_to_terminal(
            terminal=ground_station,
            handover_result=handover_result,
        )

    def handover_trigger_for_ground_station(self) -> None:
        """
        给全部已连接地面站执行切换触发判断。
        """
        for ground_station in self.ground_station_map.values():
            if ground_station.state == "CONNECTED":
                sat_id = ground_station.get_serving_satellite_id()
                all_satellite_map = {**self.leo_satellite_map, **self.geo_satellite_map}

                # todo start: 剩余服务时长切换 - 按策略触发地面站切换
                # 作用：根据当前配置的切换策略判断地面站此刻是否需要切换。
                should_trigger_handover = self._whether_access_object_trigger_handover(
                    ground_station,
                    all_satellite_map[sat_id],
                )
                # todo end: 剩余服务时长切换 - 按策略触发地面站切换
                if should_trigger_handover:
                    sat_candidate_list = self.build_sat_candidate_list_for_terminal(
                        ground_station,
                        analysis_config.candidate_sat_type,
                    )

                    # todo start: 剩余服务时长切换 - 构建地面站切换结果
                    # 作用：根据当前切换策略生成切换结果，原最大仰角策略仍由该入口兜底。
                    handover_result = self._build_handover_result_(ground_station, sat_candidate_list)
                    # todo end: 剩余服务时长切换 - 构建地面站切换结果

                    whether_handover_process_occur = self.whether_get_target_sat_for_terminal(
                        sat_id,
                        ground_station,
                        handover_result,
                    )
                    if not whether_handover_process_occur:
                        continue

                    ground_station.set_handover_flag(True)
                    # todo start: 接入切换日志输出 - 记录地面站切换日志
                    # 作用：保持原控制台输出，同时把地面站真实切换结果追加到 Output_Files 接入切换日志。
                    self._print_and_record_access_handover_log(
                        f"地面站{ground_station.get_terminal_id()}从卫星{ground_station.get_serving_satellite_id()}"
                        f"切换至卫星{handover_result['selected_satellite_id']}"
                    )
                    # todo end: 接入切换日志输出 - 记录地面站切换日志
                    # todo start: 剩余服务时长切换 - 打印当前切换策略
                    # 作用：发生真实切换时输出当前策略，便于测试区分最大仰角和剩余服务时长。
                    self._print_and_record_access_handover_log(f"当前切换策略：{getattr(analysis_config, 'handover_policy', 'max_elevation')}")
                    # todo end: 剩余服务时长切换 - 打印当前切换策略
                    # todo start: 剩余服务时长切换 - 临时调试日志
                    # 作用：临时输出触发切换时的当前服务星和目标星剩余服务时长，便于验证门限是否生效。
                    if getattr(analysis_config, "handover_policy", "max_elevation") == "remaining_service_time":
                        policy_params = self._get_current_handover_policy_params()
                        self._print_and_record_access_handover_log(
                            f"当前服务卫星剩余服务时长：{getattr(ground_station, 'current_remaining_service_time_s', None)} s，"
                            f"切换门限：{policy_params.get('remaining_service_time_threshold_s', None)} s"
                        )
                        self._print_and_record_access_handover_log(f"目标卫星剩余服务时长：{handover_result.get('selected_remaining_service_time_s', None)} s")
                    # todo end: 剩余服务时长切换 - 临时调试日志

                    self.apply_handover_result_to_ground_station(
                        ground_station=ground_station,
                        handover_result=handover_result,
                    )
    # todo: 地面站切换新增函数结束

    # todo start: 剩余服务时长切换 - 策略路由辅助方法
    # 作用：集中处理切换策略判断和切换结果构造，减少飞行终端、固定终端、地面站中的重复逻辑。
    def _get_current_handover_policy_params(self) -> Dict[str, Any]:
        handover_policy = getattr(analysis_config, "handover_policy", "max_elevation")
        policy_params_map = getattr(analysis_config, "handover_policy_params", {})
        if not isinstance(policy_params_map, dict):
            return {}

        policy_params = policy_params_map.get(handover_policy, {})
        if not isinstance(policy_params, dict):
            return {}
        return policy_params

    def _get_remaining_service_time_params_for_satellite(self, satellite: Any) -> Dict[str, Any]:
        # todo start: 剩余服务时长切换 - 简化卫星参数获取
        # 作用：第一版只提供由仿真总时长生成的静态兜底服务时长，不按卫星系统拆复杂参数。
        params = {
            "static_remaining_service_time_s": self.static_remaining_service_time_s,
        }
        # todo end: 剩余服务时长切换 - 简化卫星参数获取
        return params

    # todo start: 剩余服务时长切换 - 判断对象是否触发切换
    # 作用：根据 handover_policy 在“原仰角门限触发”和“剩余服务时长触发”之间切换。
    def _whether_access_object_trigger_handover(self, access_object: Any, serving_satellite: Any) -> bool:
        handover_policy = getattr(analysis_config, "handover_policy", "max_elevation")

        if handover_policy == "remaining_service_time":
            policy_params = self._get_current_handover_policy_params()
            service_time_params = self._get_remaining_service_time_params_for_satellite(serving_satellite)
            remaining_service_time_s = calculate_remaining_service_time_s(
                access_object=access_object,
                satellite=serving_satellite,
                min_elevation_deg=policy_params.get(
                    "remaining_service_time_min_elevation_deg",
                    analysis_config.min_elevation_deg,
                ),
                time_step_s=float(self.time_step_s),
                static_remaining_service_time_s=service_time_params.get("static_remaining_service_time_s"),
            )
            if remaining_service_time_s is None:
                return False

            setattr(access_object, "current_remaining_service_time_s", remaining_service_time_s)
            return remaining_service_time_s <= float(
                policy_params.get("remaining_service_time_threshold_s", 0.0)
            )

        return (
                tool.calc_elevation_angle_deg(
                    access_object.get_position(),
                    serving_satellite.get_position(),
                )
                <= analysis_config.min_elevation_deg
        )
    # todo end: 剩余服务时长切换 - 判断对象是否触发切换

    # todo start: 剩余服务时长切换 - 构建策略切换结果
    # 作用：触发切换后，根据 handover_policy 选择最大仰角或剩余服务时长选星入口。
    # todo start: 接入/切换波束资源准入 - 透传切换候选准入回调
    def _build_handover_result_(
        self,
        access_object: Any,
        sat_candidate_list: Iterable[Any],
        candidate_admissibility_callback: Optional[Callable[[Dict[str, Any]], bool]] = None,
    ) -> Dict[str, Any]:
        handover_policy = getattr(analysis_config, "handover_policy", "max_elevation")

        if handover_policy == "remaining_service_time":
            policy_params = self._get_current_handover_policy_params()
            return terminal_handover(
                access_object,
                sat_candidate_list,
                analysis_config.min_elevation_deg,
                selection_policy="remaining_service_time",
                satellite_lookup=self.get_satellite_by_id,
                service_time_param_getter=self._get_remaining_service_time_params_for_satellite,
                time_step_s=float(self.time_step_s),
                remaining_service_time_min_elevation_deg=policy_params.get(
                    "remaining_service_time_min_elevation_deg",
                    analysis_config.min_elevation_deg,
                ),
                # 新增下面这一行
                candidate_admissibility_callback=candidate_admissibility_callback,
            )

        return terminal_handover(
            access_object,
            sat_candidate_list,
            analysis_config.min_elevation_deg,
            candidate_admissibility_callback=candidate_admissibility_callback,
        )
    # todo end: 接入/切换波束资源准入 - 透传切换候选准入回调
    # todo end: 剩余服务时长切换 - 构建策略切换结果
    # todo end: 剩余服务时长切换 - 策略路由辅助方法

    # todo start: TTC测控站卫星接入切换 - 初始接入
    # 作用：遍历全部测控站，复用终端选星算法建立测控站与服务卫星之间的初始关系。
    def update_ttc_station_access_selection(self, min_elevation_deg: float) -> None:
        """为全部启用的测控站执行初始服务卫星选择。"""
        for ttc_station in self.ttc_station_map.values():
            if hasattr(ttc_station, "is_active") and getattr(ttc_station, "is_active") is False:
                self.clear_terminal_service_relationship(ttc_station)
                continue

            self.clear_terminal_service_relationship(ttc_station)
            # todo start: 接入/切换波束资源准入 - 测控站初始接入后立即分束
            selection_result = self.select_access_satellite_for_terminal(
                terminal=ttc_station,
                min_elevation_deg=min_elevation_deg,
                candidate_admissibility_callback=lambda candidate_info: (
                    self._is_default_beam_candidate_admissible(
                        terminal=ttc_station,
                        candidate_info=candidate_info,
                    )
                ),
            )
            self.apply_access_selection_result_to_terminal(
                terminal=ttc_station,
                selection_result=selection_result,
            )
            if selection_result.get("is_selected", False):
                self._assign_default_beam_bundle_or_raise(ttc_station)
            # todo end: 接入/切换波束资源准入 - 测控站初始接入后立即分束
            self._print_and_record_access_handover_log(
                f"测控站{ttc_station.get_station_id()}选择卫星"
                f"{ttc_station.get_serving_satellite_id()}，对应仰角"
                f"{ttc_station.get_current_elevation_deg()}"
            )
    # todo end: TTC测控站卫星接入切换 - 初始接入

    # todo start: TTC测控站卫星接入切换 - 切换标志重置
    # 作用：每个仿真时间步开始时清空全部测控站的卫星切换标志。
    def reset_handover_flags_for_ttc_stations(self) -> None:
        """清空全部测控站当前时间步的卫星切换标志。"""
        for ttc_station in self.ttc_station_map.values():
            ttc_station.set_handover_flag(False)
    # todo end: TTC测控站卫星接入切换 - 切换标志重置

    # todo start: TTC测控站卫星接入切换 - 切换判断
    # 作用：复用终端卫星切换策略，为已连接测控站判断并执行服务卫星切换。
    def handover_trigger_for_ttc_station(self) -> None:
        """为全部已连接测控站执行服务卫星切换判断。"""
        for ttc_station in self.ttc_station_map.values():
            if ttc_station.state == "CONNECTED":
                sat_id = ttc_station.get_serving_satellite_id()
                all_satellite_map = {**self.leo_satellite_map, **self.geo_satellite_map}
                should_trigger_handover = self._whether_access_object_trigger_handover(
                    ttc_station,
                    all_satellite_map[sat_id],
                )
                if should_trigger_handover:
                    sat_candidate_list = self.build_sat_candidate_list_for_terminal(
                        ttc_station,
                        analysis_config.candidate_sat_type,
                    )
                    # todo start: 接入/切换波束资源准入 - 测控站切换候选惰性准入
                    handover_result = self._build_handover_result_(
                        ttc_station,
                        sat_candidate_list,
                        candidate_admissibility_callback=lambda candidate_info: (
                            self._is_default_beam_candidate_admissible(
                                terminal=ttc_station,
                                candidate_info=candidate_info,
                                current_satellite_id=sat_id,
                            )
                        ),
                    )
                    # todo end: 接入/切换波束资源准入 - 测控站切换候选惰性准入
                    whether_handover_process_occur = self.whether_get_target_sat_for_terminal(
                        sat_id,
                        ttc_station,
                        handover_result,
                    )
                    if not whether_handover_process_occur:
                        continue

                    # todo start: 接入/切换波束资源准入 - 测控站成功切换后立即分束
                    old_satellite_id = sat_id
                    old_remaining_service_time_s = getattr(
                        ttc_station,
                        "current_remaining_service_time_s",
                        None,
                    )
                    self.apply_handover_result_to_terminal(
                        terminal=ttc_station,
                        handover_result=handover_result,
                    )
                    self._assign_default_beam_bundle_or_raise(ttc_station)
                    ttc_station.set_handover_flag(True)
                    # todo end: 接入/切换波束资源准入 - 测控站成功切换后立即分束

                    self._print_and_record_access_handover_log(
                        f"测控站{ttc_station.get_station_id()}从卫星"
                        f"{old_satellite_id}切换至卫星"
                        f"{handover_result['selected_satellite_id']}"
                    )
                    self._print_and_record_access_handover_log(
                        f"当前切换策略：{getattr(analysis_config, 'handover_policy', 'max_elevation')}"
                    )
                    if getattr(analysis_config, "handover_policy", "max_elevation") == "remaining_service_time":
                        policy_params = self._get_current_handover_policy_params()
                        self._print_and_record_access_handover_log(
                            f"当前服务卫星剩余服务时长："
                            f"{old_remaining_service_time_s} s，"
                            f"切换门限："
                            f"{policy_params.get('remaining_service_time_threshold_s', None)} s"
                        )
                        self._print_and_record_access_handover_log(
                            f"目标卫星剩余服务时长："
                            f"{handover_result.get('selected_remaining_service_time_s', None)} s"
                        )
    # todo end: TTC测控站卫星接入切换 - 切换判断

    # todo start: 测控站接入切换 - 清理飞行终端测控站服务关系
    # 作用：只清理飞行终端与测控站之间的旧关系，不影响飞行终端原有卫星服务关系。
    def clear_flying_terminal_ttc_service_relationship(
        self,
        flying_terminal: Any,
    ) -> None:
        """清理单个飞行终端当前的测控站服务关系。"""
        terminal_id = flying_terminal.get_terminal_id()
        serving_ttc_station_id = flying_terminal.get_fly_serving_ttc_station_id()

        if serving_ttc_station_id is not None:
            serving_ttc_station = self.get_ttc_station_by_id(serving_ttc_station_id)
            serving_ttc_station.remove_fly_served_terminal(terminal_id)

        flying_terminal.set_fly_serving_ttc_station_id(None)
        flying_terminal.set_fly_candidate_ttc_station_ids([])
        flying_terminal.set_fly_current_elevation_deg(None)
        flying_terminal.set_fly_current_distance_m(None)
        flying_terminal.clear_fly_state()
    # todo end: 测控站接入切换 - 清理飞行终端测控站服务关系

    # todo start: 测控站接入切换 - 写回飞行终端测控站选择结果
    # 作用：把选站结果写入飞行终端的 fly_ 字段，并同步维护测控站的服务终端列表。
    def apply_ttc_access_selection_result_to_flying_terminal(
        self,
        flying_terminal: Any,
        selection_result: Dict[str, Any],
    ) -> None:
        """写回飞行终端的测控站选择结果和双向服务关系。"""
        if not isinstance(selection_result, dict):
            raise TypeError("selection_result must be a dict.")

        self.clear_flying_terminal_ttc_service_relationship(flying_terminal)

        visible_candidate_infos = selection_result.get("visible_candidate_infos", [])
        candidate_ttc_station_ids = []
        for candidate_info in visible_candidate_infos:
            if isinstance(candidate_info, dict) and "ttc_station_id" in candidate_info:
                candidate_ttc_station_ids.append(candidate_info["ttc_station_id"])
        flying_terminal.set_fly_candidate_ttc_station_ids(candidate_ttc_station_ids)

        if not selection_result.get("is_selected", False):
            return

        selected_ttc_station_id = selection_result.get("selected_ttc_station_id")
        selected_ttc_station = self.get_ttc_station_by_id(selected_ttc_station_id)
        flying_terminal.set_fly_serving_ttc_station_id(selected_ttc_station_id)
        flying_terminal.set_fly_current_elevation_deg(
            selection_result.get("selected_elevation_deg")
        )
        flying_terminal.set_fly_current_distance_m(
            selection_result.get("selected_distance_m")
        )
        flying_terminal.update_fly_state()
        selected_ttc_station.add_fly_served_terminal(
            flying_terminal.get_terminal_id()
        )
    # todo end: 测控站接入切换 - 写回飞行终端测控站选择结果

    # todo start: 测控站接入切换 - 飞行终端初始接入测控站
    # 作用：遍历飞行终端，选择初始服务测控站并建立双方的服务关系。
    def update_flying_terminal_ttc_access_selection(
        self,
        fly_min_elevation_deg: float,
    ) -> None:
        """为全部启用的飞行终端执行初始服务测控站选择。"""
        for flying_terminal in self.flying_terminal_map.values():
            if (
                hasattr(flying_terminal, "is_active")
                and getattr(flying_terminal, "is_active") is False
            ):
                self.clear_flying_terminal_ttc_service_relationship(flying_terminal)
                continue

            self.clear_flying_terminal_ttc_service_relationship(flying_terminal)
            selection_result = select_serving_ttc_station_for_flying_terminal(
                flying_terminal=flying_terminal,
                ttc_station_list=self.ttc_station_map.values(),
                fly_min_elevation_deg=fly_min_elevation_deg,
            )
            self.apply_ttc_access_selection_result_to_flying_terminal(
                flying_terminal=flying_terminal,
                selection_result=selection_result,
            )
            self._print_and_record_access_handover_log(
                f"飞行终端{flying_terminal.get_terminal_id()}选择测控站"
                f"{flying_terminal.get_fly_serving_ttc_station_id()}，对应仰角"
                f"{flying_terminal.get_fly_current_elevation_deg()}"
            )
    # todo end: 测控站接入切换 - 飞行终端初始接入测控站

    # todo start: 测控站接入切换 - 重置飞行终端测控站切换标志
    # 作用：每个仿真时间步开始时，只清空飞行终端的测控站切换标志。
    def reset_fly_handover_flags_for_flying_terminals(self) -> None:
        """清空全部飞行终端当前时间步的测控站切换标志。"""
        for flying_terminal in self.flying_terminal_map.values():
            flying_terminal.set_fly_handover_flag(False)
    # todo end: 测控站接入切换 - 重置飞行终端测控站切换标志

    # todo start: 测控站接入切换 - 飞行终端切换服务测控站
    # 作用：按仰角门限判断并执行飞行终端的服务测控站切换，不修改卫星服务关系。
    def handover_trigger_for_flying_terminal_ttc_station(self) -> None:
        """为全部已接入测控站的飞行终端执行测控站切换判断。"""
        for flying_terminal in self.flying_terminal_map.values():
            if flying_terminal.fly_state != "CONNECTED":
                continue

            serving_ttc_station_id = (
                flying_terminal.get_fly_serving_ttc_station_id()
            )
            if serving_ttc_station_id is None:
                continue

            serving_ttc_station = self.get_ttc_station_by_id(
                serving_ttc_station_id
            )
            should_trigger_handover = (
                whether_flying_terminal_trigger_ttc_handover(
                    flying_terminal=flying_terminal,
                    serving_ttc_station=serving_ttc_station,
                    fly_min_elevation_deg=analysis_config.fly_min_elevation_deg,
                )
            )
            if not should_trigger_handover:
                continue

            handover_result = select_serving_ttc_station_for_flying_terminal(
                flying_terminal=flying_terminal,
                ttc_station_list=self.ttc_station_map.values(),
                fly_min_elevation_deg=analysis_config.fly_min_elevation_deg,
            )
            if not handover_result.get("is_selected", False):
                continue

            target_ttc_station_id = handover_result.get(
                "selected_ttc_station_id"
            )
            if (
                target_ttc_station_id is None
                or target_ttc_station_id == serving_ttc_station_id
            ):
                continue

            self._print_and_record_access_handover_log(
                f"飞行终端{flying_terminal.get_terminal_id()}从测控站"
                f"{serving_ttc_station_id}切换至测控站{target_ttc_station_id}"
            )
            flying_terminal.set_fly_handover_flag(True)
            self.apply_ttc_access_selection_result_to_flying_terminal(
                flying_terminal=flying_terminal,
                selection_result=handover_result,
            )
    # todo end: 测控站接入切换 - 飞行终端切换服务测控站

    # ============================================================================
    # routing_v1 集成接口：批量接入/切换排除包装器、TTC 查询和方向性波束提交
    # ============================================================================
    # 说明：
    #   这一组函数只供 routing_v1 使用，不替代 analysis_main.py 当前调用的原始函数。
    #   routing_v1 在每个时间步先完成当前 UI 源端/目标端选路，并把最终服务星、
    #   波束和 TTC 接入状态写回 ScenarioHelper。
    #   随后 routing_v1 调用这些 *_except wrapper，对其他背景节点执行批量接入/切换。
    #
    # 为什么需要 excluded_*：
    #   如果继续调用原始批量函数，当前 UI 选路端点可能会被 ScenarioHelper 的批量
    #   接入/切换结果覆盖，导致 CSV 中的选路结果和实体当前状态不一致。
    #
    # 合并注意：
    #   这一整块是 routing_v1 与主仿真实体状态之间的正式兼容层。
    #   原始 update_xxx_access_selection() / handover_trigger_xxx() 函数保持不动。

    def _routing_v1_is_excluded_id(self, node_id: Any, excluded_ids: Optional[Iterable[str]]) -> bool:
        """判断节点 ID 是否在 routing_v1 当前 UI 选路端点排除集合中。"""
        if node_id is None or excluded_ids is None:
            return False
        return str(node_id) in {str(item) for item in excluded_ids}

    def _routing_v1_run_initial_access_selection_except(
        self,
        object_map: Dict[str, Any],
        min_elevation_deg: float,
        excluded_ids: Optional[Iterable[str]],
        clear_func: Any,
        select_func: Any,
        apply_func: Any,
        assign_bundle_func: Optional[Callable[[Any], None]],
        object_label: str,
        preserve_existing_connections: bool = False,
    ) -> None:
        """
        routing_v1 专用初始接入通用流程。

        复用原始初始接入函数已经使用的 clear/select/apply/assign 底层函数，只在
        遍历时跳过当前 UI 选路源端和目标端，避免覆盖 routing_v1 已写回的方向性
        服务关系。FlyingTerminal、FixedTerminal 和 TTCStation 由调用方传入
        ``_assign_default_beam_bundle_or_raise``，从而在当前对象选星成功后立即完成
        四束分配；GroundStation 传入 None，保持其不参加四束准入和分配的规则。

        ``select_func`` 负责决定是否传入候选资源准入 callback。本函数不重新实现
        候选排序或波束选择算法，只负责固定执行顺序：clear -> select -> apply ->
        immediate assign。这样后处理对象能够看到前处理对象刚占用的真实波束资源。
        """
        for access_object in object_map.values():
            object_id = self._get_terminal_id(access_object)
            if self._routing_v1_is_excluded_id(object_id, excluded_ids):
                continue

            if hasattr(access_object, "is_active") and getattr(access_object, "is_active") is False:
                clear_func(access_object)
                continue

            if (
                preserve_existing_connections
                and self._get_terminal_serving_satellite_id(access_object) is not None
            ):
                continue

            clear_func(access_object)
            selection_result = select_func(access_object, min_elevation_deg)
            apply_func(access_object, selection_result)
            if (
                selection_result.get("is_selected", False)
                and assign_bundle_func is not None
            ):
                # 直接复用正常仿真新增的“正式分束 + 四个 beam ID 完整性检查”。
                # 该调用必须紧跟 apply，不能再推迟到 routing_runner 批量执行。
                assign_bundle_func(access_object)
            self._print_and_record_access_handover_log(
                f"{object_label}{object_id}选择卫星"
                f"{access_object.get_serving_satellite_id()}，对应仰角"
                f"{access_object.get_current_elevation_deg()}"
            )

    def _routing_v1_run_satellite_handover_except(
        self,
        object_map: Dict[str, Any],
        excluded_ids: Optional[Iterable[str]],
        apply_func: Any,
        assign_bundle_func: Optional[Callable[[Any], None]],
        object_label: str,
    ) -> None:
        """
        routing_v1 专用卫星切换通用流程。

        复用原始 handover_trigger_xxx() 使用的触发判断、候选构造、资源准入、
        apply 和立即分束函数，只跳过当前 UI 选路端点。对于需要默认四束的背景
        FlyingTerminal、FixedTerminal 和 TTCStation，``assign_bundle_func`` 传入
        ``_assign_default_beam_bundle_or_raise``；GroundStation 传入 None。

        切换标志和成功日志只能在 apply 与正式分束均完成后写入。候选为空或严格
        排序最终选中当前星时，``whether_get_target_sat_for_terminal`` 返回 False，
        本函数不清理、不重新分束，完整保留旧连接。
        """
        for access_object in object_map.values():
            object_id = self._get_terminal_id(access_object)
            if self._routing_v1_is_excluded_id(object_id, excluded_ids):
                continue
            if getattr(access_object, "is_active", True) is False:
                continue
            if access_object.state != "CONNECTED":
                continue

            sat_id = access_object.get_serving_satellite_id()
            all_satellite_map = {**self.leo_satellite_map, **self.geo_satellite_map}
            if sat_id not in all_satellite_map:
                continue

            should_trigger_handover = self._whether_access_object_trigger_handover(
                access_object,
                all_satellite_map[sat_id],
            )
            if not should_trigger_handover:
                continue

            sat_candidate_list = self.build_sat_candidate_list_for_terminal(
                access_object,
                analysis_config.candidate_sat_type,
            )
            candidate_admissibility_callback = None
            if assign_bundle_func is not None:
                # 直接复用正常仿真的四束准入函数。当前星由该函数检查终端已有四束，
                # 其他星检查可用四束；GroundStation 不创建此 callback。
                candidate_admissibility_callback = lambda candidate_info: (
                    self._is_default_beam_candidate_admissible(
                        terminal=access_object,
                        candidate_info=candidate_info,
                        current_satellite_id=sat_id,
                    )
                )
            handover_result = self._build_handover_result_(
                access_object,
                sat_candidate_list,
                candidate_admissibility_callback=candidate_admissibility_callback,
            )
            whether_handover_process_occur = self.whether_get_target_sat_for_terminal(
                sat_id,
                access_object,
                handover_result,
            )
            if not whether_handover_process_occur:
                continue

            old_satellite_id = sat_id
            apply_func(access_object, handover_result)
            if assign_bundle_func is not None:
                # 正式切换后立即复用正常仿真的四束分配与完整性检查；异常直接传播，
                # 因而下面的 flag 和日志只代表真正完成的切换。
                assign_bundle_func(access_object)
            access_object.set_handover_flag(True)
            self._print_and_record_access_handover_log(
                f"{object_label}{object_id}从卫星"
                f"{old_satellite_id}切换至卫星"
                f"{handover_result['selected_satellite_id']}"
            )
            self._print_and_record_access_handover_log(
                f"当前切换策略：{getattr(analysis_config, 'handover_policy', 'max_elevation')}"
            )

    def update_flying_terminal_access_selection_except(
        self,
        min_elevation_deg: float,
        excluded_terminal_ids: Optional[Iterable[str]] = None,
        preserve_existing_connections: bool = False,
    ) -> None:
        """为非 UI 飞行终端执行初始接入，并在选星成功后立即完成默认四束。

        本包装器调用通用 ``_routing_v1_run_initial_access_selection_except``；候选
        选择、写回和分束分别复用 ``select_access_satellite_for_terminal``、
        ``apply_access_selection_result_to_terminal`` 和
        ``_assign_default_beam_bundle_or_raise``。
        """
        self._routing_v1_run_initial_access_selection_except(
            object_map=self.flying_terminal_map,
            min_elevation_deg=min_elevation_deg,
            excluded_ids=excluded_terminal_ids,
            clear_func=self.clear_terminal_service_relationship,
            select_func=lambda terminal, threshold: self.select_access_satellite_for_terminal(
                terminal=terminal,
                min_elevation_deg=threshold,
                candidate_admissibility_callback=lambda candidate_info: (
                    self._is_default_beam_candidate_admissible(
                        terminal=terminal,
                        candidate_info=candidate_info,
                    )
                ),
            ),
            apply_func=lambda terminal, result: self.apply_access_selection_result_to_terminal(
                terminal=terminal,
                selection_result=result,
            ),
            assign_bundle_func=self._assign_default_beam_bundle_or_raise,
            object_label="终端",
            preserve_existing_connections=preserve_existing_connections,
        )

    def handover_trigger_for_flying_terminal_except(
        self,
        excluded_terminal_ids: Optional[Iterable[str]] = None,
    ) -> None:
        """为非 UI 飞行终端判断并执行卫星切换，成功后立即完成默认四束。

        调用通用 ``_routing_v1_run_satellite_handover_except``，并复用飞行终端的
        ``apply_handover_result_to_terminal`` 与四束分配函数。
        """
        self._routing_v1_run_satellite_handover_except(
            object_map=self.flying_terminal_map,
            excluded_ids=excluded_terminal_ids,
            apply_func=lambda terminal, result: self.apply_handover_result_to_terminal(
                terminal=terminal,
                handover_result=result,
            ),
            assign_bundle_func=self._assign_default_beam_bundle_or_raise,
            object_label="终端",
        )

    def update_fixed_terminal_access_selection_except(
        self,
        min_elevation_deg: float,
        excluded_terminal_ids: Optional[Iterable[str]] = None,
        preserve_existing_connections: bool = False,
    ) -> None:
        """为非 UI 固定终端执行初始接入，并在选星成功后立即完成默认四束。

        调用 routing_v1 初始接入通用包装器，内部直接复用普通固定终端正在使用的
        select/apply/``_assign_default_beam_bundle_or_raise`` 三段函数。
        """
        self._routing_v1_run_initial_access_selection_except(
            object_map=self.fixed_terminal_map,
            min_elevation_deg=min_elevation_deg,
            excluded_ids=excluded_terminal_ids,
            clear_func=self.clear_terminal_service_relationship,
            select_func=lambda terminal, threshold: self.select_access_satellite_for_terminal(
                terminal=terminal,
                min_elevation_deg=threshold,
                candidate_admissibility_callback=lambda candidate_info: (
                    self._is_default_beam_candidate_admissible(
                        terminal=terminal,
                        candidate_info=candidate_info,
                    )
                ),
            ),
            apply_func=lambda terminal, result: self.apply_access_selection_result_to_terminal(
                terminal=terminal,
                selection_result=result,
            ),
            assign_bundle_func=self._assign_default_beam_bundle_or_raise,
            object_label="终端",
            preserve_existing_connections=preserve_existing_connections,
        )

    def handover_trigger_for_fixed_terminal_except(
        self,
        excluded_terminal_ids: Optional[Iterable[str]] = None,
    ) -> None:
        """为非 UI 固定终端判断并执行卫星切换，成功后立即完成默认四束。

        调用 routing_v1 切换通用包装器，复用普通终端的切换写回函数和默认四束
        分配函数，不在此处复制选星或波束选择规则。
        """
        self._routing_v1_run_satellite_handover_except(
            object_map=self.fixed_terminal_map,
            excluded_ids=excluded_terminal_ids,
            apply_func=lambda terminal, result: self.apply_handover_result_to_terminal(
                terminal=terminal,
                handover_result=result,
            ),
            assign_bundle_func=self._assign_default_beam_bundle_or_raise,
            object_label="终端",
        )

    def update_ground_station_access_selection_except(
        self,
        min_elevation_deg: float,
        excluded_station_ids: Optional[Iterable[str]] = None,
        preserve_existing_connections: bool = False,
    ) -> None:
        """为非 UI GroundStation 执行原有初始选星，但不套用终端默认四束。

        调用初始接入通用包装器，并复用 GroundStation 专属 select/apply；传入
        ``assign_bundle_func=None``，保持地面站原有资源模型。
        """
        self._routing_v1_run_initial_access_selection_except(
            object_map=self.ground_station_map,
            min_elevation_deg=min_elevation_deg,
            excluded_ids=excluded_station_ids,
            clear_func=self.clear_ground_station_service_relationship,
            select_func=lambda station, threshold: self.select_access_satellite_for_ground_station(
                ground_station=station,
                min_elevation_deg=threshold,
            ),
            apply_func=lambda station, result: self.apply_access_selection_result_to_ground_station(
                ground_station=station,
                selection_result=result,
            ),
            assign_bundle_func=None,
            object_label="地面站",
            preserve_existing_connections=preserve_existing_connections,
        )

    def handover_trigger_for_ground_station_except(
        self,
        excluded_station_ids: Optional[Iterable[str]] = None,
    ) -> None:
        """为非 UI GroundStation 执行原有卫星切换，但不套用终端默认四束。

        调用切换通用包装器并复用 GroundStation 专属 apply；不创建四束准入
        callback，也不调用四束分配函数。
        """
        self._routing_v1_run_satellite_handover_except(
            object_map=self.ground_station_map,
            excluded_ids=excluded_station_ids,
            apply_func=lambda station, result: self.apply_handover_result_to_ground_station(
                ground_station=station,
                handover_result=result,
            ),
            assign_bundle_func=None,
            object_label="地面站",
        )

    def update_ttc_station_access_selection_except(
        self,
        min_elevation_deg: float,
        excluded_station_ids: Optional[Iterable[str]] = None,
        preserve_existing_connections: bool = False,
    ) -> None:
        """为非 UI TTC 测控站执行初始接入，并在选星成功后立即完成默认四束。

        TTC 的卫星侧接入复用普通终端 select/apply 和默认四束函数；本包装器只把
        TTC 映射及 UI 排除集合交给 routing_v1 初始接入通用流程。
        """
        self._routing_v1_run_initial_access_selection_except(
            object_map=self.ttc_station_map,
            min_elevation_deg=min_elevation_deg,
            excluded_ids=excluded_station_ids,
            clear_func=self.clear_terminal_service_relationship,
            select_func=lambda station, threshold: self.select_access_satellite_for_terminal(
                terminal=station,
                min_elevation_deg=threshold,
                candidate_admissibility_callback=lambda candidate_info: (
                    self._is_default_beam_candidate_admissible(
                        terminal=station,
                        candidate_info=candidate_info,
                    )
                ),
            ),
            apply_func=lambda station, result: self.apply_access_selection_result_to_terminal(
                terminal=station,
                selection_result=result,
            ),
            assign_bundle_func=self._assign_default_beam_bundle_or_raise,
            object_label="测控站",
            preserve_existing_connections=preserve_existing_connections,
        )

    def handover_trigger_for_ttc_station_except(
        self,
        excluded_station_ids: Optional[Iterable[str]] = None,
    ) -> None:
        """为非 UI TTC 测控站判断并执行卫星切换，成功后立即完成默认四束。

        调用 routing_v1 切换通用包装器，复用普通终端切换写回和默认四束分配；
        Flying-TTC 的直连关系由另一组专用函数独立维护。
        """
        self._routing_v1_run_satellite_handover_except(
            object_map=self.ttc_station_map,
            excluded_ids=excluded_station_ids,
            apply_func=lambda station, result: self.apply_handover_result_to_terminal(
                terminal=station,
                handover_result=result,
            ),
            assign_bundle_func=self._assign_default_beam_bundle_or_raise,
            object_label="测控站",
        )

    def update_flying_terminal_ttc_access_selection_except(
        self,
        fly_min_elevation_deg: float,
        excluded_terminal_ids: Optional[Iterable[str]] = None,
        preserve_existing_connections: bool = False,
    ) -> None:
        """routing_v1 专用：为飞行终端初始选择 TTC，跳过当前 UI 选路端点。"""
        for flying_terminal in self.flying_terminal_map.values():
            terminal_id = flying_terminal.get_terminal_id()
            if self._routing_v1_is_excluded_id(terminal_id, excluded_terminal_ids):
                continue

            if (
                hasattr(flying_terminal, "is_active")
                and getattr(flying_terminal, "is_active") is False
            ):
                self.clear_flying_terminal_ttc_service_relationship(flying_terminal)
                continue

            if (
                preserve_existing_connections
                and flying_terminal.get_fly_serving_ttc_station_id() is not None
            ):
                continue

            self.clear_flying_terminal_ttc_service_relationship(flying_terminal)
            selection_result = self.evaluate_ttc_access_for_flying_terminal(
                flying_terminal=flying_terminal,
                min_elevation_deg=fly_min_elevation_deg,
            )
            self.apply_ttc_access_selection_result_to_flying_terminal(
                flying_terminal=flying_terminal,
                selection_result=selection_result,
            )
            self._print_and_record_access_handover_log(
                f"飞行终端{terminal_id}选择测控站"
                f"{flying_terminal.get_fly_serving_ttc_station_id()}，对应仰角"
                f"{flying_terminal.get_fly_current_elevation_deg()}"
            )

    def handover_trigger_for_flying_terminal_ttc_station_except(
        self,
        excluded_terminal_ids: Optional[Iterable[str]] = None,
    ) -> None:
        """routing_v1 专用：为飞行终端执行 TTC 切换，跳过当前 UI 选路端点。"""
        for flying_terminal in self.flying_terminal_map.values():
            terminal_id = flying_terminal.get_terminal_id()
            if self._routing_v1_is_excluded_id(terminal_id, excluded_terminal_ids):
                continue
            if getattr(flying_terminal, "is_active", True) is False:
                continue
            if flying_terminal.fly_state != "CONNECTED":
                continue

            serving_ttc_station_id = flying_terminal.get_fly_serving_ttc_station_id()
            if serving_ttc_station_id is None:
                continue

            serving_ttc_station = self.get_ttc_station_by_id(serving_ttc_station_id)
            should_trigger_handover = whether_flying_terminal_trigger_ttc_handover(
                flying_terminal=flying_terminal,
                serving_ttc_station=serving_ttc_station,
                fly_min_elevation_deg=analysis_config.fly_min_elevation_deg,
            )
            if not should_trigger_handover:
                continue

            handover_result = self.evaluate_ttc_access_for_flying_terminal(
                flying_terminal=flying_terminal,
                min_elevation_deg=analysis_config.fly_min_elevation_deg,
            )
            if not handover_result.get("is_selected", False):
                continue

            target_ttc_station_id = handover_result.get("selected_ttc_station_id")
            if target_ttc_station_id is None or target_ttc_station_id == serving_ttc_station_id:
                continue

            self._print_and_record_access_handover_log(
                f"飞行终端{terminal_id}从测控站"
                f"{serving_ttc_station_id}切换至测控站{target_ttc_station_id}"
            )
            flying_terminal.set_fly_handover_flag(True)
            self.apply_ttc_access_selection_result_to_flying_terminal(
                flying_terminal=flying_terminal,
                selection_result=handover_result,
            )

    def evaluate_ttc_access_for_flying_terminal(
        self,
        flying_terminal: Any,
        min_elevation_deg: float,
        ttc_station_list: Optional[Iterable[Any]] = None,
    ) -> Dict[str, Any]:
        """只读评估指定飞行终端的 TTC 接入候选，不写回服务关系。

        调用位置：
            routing_v1 的 TTC 直连搜索、失败结果展示，以及本类的背景 TTC
            初始接入/切换流程都会调用本方法。正式状态写回由
            apply_ttc_access_selection_result_to_flying_terminal() 负责。

        参数：
            flying_terminal:
                当前 ScenarioHelper 持有的真实飞行终端对象。
            min_elevation_deg:
                飞行终端看 TTC 的最小仰角，单位为度。
            ttc_station_list:
                ``None`` 表示评估场景中的全部 TTC；传入列表时只评估该列表。
                TTC—飞行终端直连分支会传入只含用户指定 TTC 的单元素列表，
                因此不会在全部 TTC 中换选另一个站。

        返回值：
            返回底层 select_serving_ttc_station_for_flying_terminal() 的只读
            选择结果，包含是否选中、TTC ID、仰角、距离和可见候选明细。

        状态影响与失败处理：
            不修改飞行终端、TTC、卫星或波束。无站满足门限时通过结果中的
            ``is_selected=False`` 表示，不抛出业务失败异常。
        """
        candidate_ttc_stations = (
            self.ttc_station_map.values()
            if ttc_station_list is None
            else ttc_station_list
        )
        return select_serving_ttc_station_for_flying_terminal(
            flying_terminal=flying_terminal,
            ttc_station_list=candidate_ttc_stations,
            fly_min_elevation_deg=min_elevation_deg,
        )

    def get_flying_terminal_ttc_access_candidates(
        self,
        flying_terminal: Any,
        min_elevation_deg: float,
    ) -> List[Dict[str, Any]]:
        """返回指定飞行终端当前可连接的全部 TTC 候选，不写回服务关系。"""
        selection_result = self.evaluate_ttc_access_for_flying_terminal(
            flying_terminal=flying_terminal,
            min_elevation_deg=min_elevation_deg,
        )
        visible_candidates = selection_result.get("visible_candidate_infos", [])
        return [dict(candidate) for candidate in visible_candidates]

    def get_ttc_satellite_access_candidates(
        self,
        ttc_station: Any,
        min_elevation_deg: float,
    ) -> List[Dict[str, Any]]:
        """按 ScenarioHelper 的统一接入规则返回指定 TTC 的可见卫星候选。

        该接口只生成候选，不写回服务卫星、波束或 SNR 状态，供 routing_v1
        在候选路径试算阶段复用主仿真的候选星类型、启用状态和仰角规则。
        """
        selection_result = self.select_access_satellite_for_terminal(
            terminal=ttc_station,
            min_elevation_deg=min_elevation_deg,
        )
        visible_candidates = selection_result.get("visible_candidate_infos", [])
        return [dict(candidate) for candidate in visible_candidates]

    def get_routing_v1_directional_service_beam(
        self,
        terminal: Any,
        satellite: Any,
        link_direction: str,
    ) -> Optional[Any]:
        """为 routing_v1 查询指定方向可使用的业务波束，不修改场景状态。

        使用场景：
            routing_v1 会逐颗试算终端的候选接入卫星。试算只需要知道某个
            方向是否有可用业务波束，不能在候选阶段真正占用或释放波束。

        参数说明：
            terminal:
                当前发送端或接收端对象，可以是飞行终端、固定终端或 TTC。
            satellite:
                当前正在评估的候选卫星对象。
            link_direction:
                ``"uplink"`` 表示终端向卫星发送，必须使用卫星 Rx service
                波束；``"downlink"`` 表示卫星向终端发送，必须使用卫星
                Tx service 波束。

        返回值：
            找到可使用的业务波束时返回波束对象；没有对应方向的可用波束时
            返回 ``None``。

        重要规则：
            1. 如果候选卫星就是终端当前服务星，先检查终端当前记录的方向性
               波束是否确实把该终端记录在 ``served_terminal_ids`` 中；
            2. 满足上述条件时，即使波束 ``is_active=False`` 也允许返回，因为
               False 在这里表示波束已被当前终端合法占用，而不是资源失效；
            3. 不能复用当前波束时，再调用原有 beam_selection.py 的“第一个
               可用 service 波束”算法；
            4. 本函数只查询，不修改 terminal、satellite、beam 的任何字段。

        复用关系、区别与新增原因：
            - 复用 beam_selection.py 的
              select_first_available_tx_beam_for_terminal() 和
              select_first_available_rx_beam_for_terminal()，没有重写“第一个
              可用业务波束”的选择算法；
            - 不能直接调用本类 select_default_service_beams_for_terminal()：
              原函数只读取终端当前服务星并同时返回 Tx/Rx 两个方向，不能查询
              指定候选卫星、指定单一方向，也不能复用 is_active=False 但确由
              当前终端占用的自有波束；
            - 因此本函数只补充“任意候选星 + 指定方向 + 自有波束复用”的只读
              查询能力，供候选 SNR 试算和提交前预检查使用。
        """
        # 统一大小写和空白，避免调用方传入 "UPLINK" 等形式导致分支错误。
        normalized_direction = str(link_direction).strip().lower()
        if normalized_direction not in {"uplink", "downlink"}:
            raise ValueError("link_direction must be 'uplink' or 'downlink'.")

        terminal_id = self._get_terminal_id(terminal)
        satellite_id = getattr(satellite, "satellite_id", None)
        current_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        # 不同业务方向使用不同的卫星波束池和终端服务波束字段。
        if normalized_direction == "uplink":
            current_beam_id = self._get_terminal_serving_uplink_rx_beam_id(terminal)
            beam_getter = getattr(satellite, "get_rx_beam", None)
            fallback_selector = select_first_available_rx_beam_for_terminal
        else:
            current_beam_id = self._get_terminal_serving_downlink_tx_beam_id(terminal)
            beam_getter = getattr(satellite, "get_tx_beam", None)
            fallback_selector = select_first_available_tx_beam_for_terminal

        # 优先复用“当前终端自己已占用”的波束。必须同时核对服务星、波束 ID
        # 和 served_terminal_ids，防止终端本地残留的旧 beam_id 被误当成有效资源。
        if (
            satellite_id is not None
            and str(current_satellite_id) == str(satellite_id)
            and current_beam_id is not None
            and callable(beam_getter)
        ):
            current_beam = beam_getter(current_beam_id)
            served_terminal_ids = getattr(current_beam, "served_terminal_ids", []) or []
            if (
                getattr(current_beam, "beam_type", None) == "service"
                and terminal_id in served_terminal_ids
            ):
                return current_beam

        # 当前波束不可复用时，直接复用 beam_selection.py 原有的“第一个可用
        # service 波束”规则；本函数没有另写一套波束排序或资源选择算法。
        return fallback_selector(terminal=terminal, satellite=satellite)

    def apply_routing_v1_directional_access_selection(
        self,
        terminal: Any,
        selection_result: Dict[str, Any],
        link_direction: str,
        beam_id: str,
    ) -> bool:
        """正式写回 routing_v1 选中的单向卫星接入和业务波束关系。

        使用场景：
            候选路径已经完成仰角、SNR 和 cost 计算后，routing_runner 会调用
            本函数把最终发送端上行或接收端下行关系写入真实场景对象。

        参数说明：
            terminal:
                需要正式建立接入关系的飞行终端、固定终端或 TTC 对象。
            selection_result:
                与原 ``apply_access_selection_result_to_terminal()`` 相同结构的
                接入结果，必须包含 ``is_selected``、``selected_satellite_id``、
                仰角、距离和可见候选信息。
            link_direction:
                ``"uplink"`` 只建立终端上行所需的卫星 Rx service 波束；
                ``"downlink"`` 只建立接收端下行所需的卫星 Tx service 波束。
            beam_id:
                候选 SNR 试算阶段已经选中的方向性业务波束 ID。

        返回值：
            ``True``：资源验证通过，接入卫星和方向性波束均已正式写回；
            ``False``：选择结果不完整、波束类型错误或波束已被其他终端占用。

        状态影响与安全保证：
            1. 在清理旧连接之前完成卫星、波束类型和可用性验证；普通资源不足
               直接返回 False，因此不会破坏终端上一时间步的连接；
            2. 验证成功后复用原接入写回函数，统一释放旧卫星、旧业务波束和
               旧信令波束关系；
            3. 只写入当前业务方向需要的一个波束，并同时维护终端 beam_id、
               波束 served_terminal_ids 和 beam.is_active，禁止只改单侧字段；
            4. 最后按新服务系统更新终端天线与运行参数，供正式 SNR 计算使用；
            5. 参数类型或程序结构错误直接抛出异常，不静默伪装成资源不足。

        复用关系、区别与新增原因：
            - 复用 apply_access_selection_result_to_terminal() 完成旧关系清理、
              服务卫星、仰角、距离和卫星 served_terminal_ids 的统一写回；
            - 不能直接调用 assign_default_beam_to_terminal()：原函数会重新选择
              波束，并通常同时分配 Tx/Rx 业务波束和相关信令波束；routing_v1
              必须提交候选阶段已经评分过的具体 beam_id，而且源端只提交上行
              Rx 波束、目标端只提交下行 Tx 波束；
            - 因此本函数只增加“指定方向 + 指定 beam_id + 提交前资源验证”，
              波束选择规则和通用接入关系写回仍复用项目原有实现。
        """
        # 第一阶段：只校验输入，不触碰终端原有连接。
        if not isinstance(selection_result, dict):
            raise TypeError("selection_result must be a dict.")
        normalized_direction = str(link_direction).strip().lower()
        if normalized_direction not in {"uplink", "downlink"}:
            raise ValueError("link_direction must be 'uplink' or 'downlink'.")
        if not selection_result.get("is_selected", False) or not beam_id:
            return False

        selected_satellite_id = selection_result.get("selected_satellite_id")
        if not selected_satellite_id:
            return False
        satellite = self.get_satellite_by_id(selected_satellite_id)
        terminal_id = self._get_terminal_id(terminal)

        # 第二阶段：根据业务方向取得候选卫星上的真实波束对象，并读取终端
        # 当前同方向波束 ID，用于判断是否属于“复用自己的旧波束”。
        if normalized_direction == "uplink":
            beam = self.get_rx_beam_by_satellite_and_beam_id(
                selected_satellite_id,
                beam_id,
            )
            current_beam_id = self._get_terminal_serving_uplink_rx_beam_id(terminal)
        else:
            beam = self.get_tx_beam_by_satellite_and_beam_id(
                selected_satellite_id,
                beam_id,
            )
            current_beam_id = self._get_terminal_serving_downlink_tx_beam_id(terminal)

        # routing_v1 的端到端业务只能占用 service 波束，不能误用 signaling 波束。
        if getattr(beam, "beam_type", None) != "service":
            return False

        current_satellite_id = self._get_terminal_serving_satellite_id(terminal)
        served_terminal_ids = getattr(beam, "served_terminal_ids", []) or []
        is_current_own_beam = (
            str(current_satellite_id) == str(selected_satellite_id)
            and str(current_beam_id) == str(beam_id)
            and terminal_id in served_terminal_ids
        )
        # 新波束必须处于空闲状态；唯一例外是终端正在合法复用自己的当前波束。
        if getattr(beam, "is_active", False) is not True and not is_current_own_beam:
            return False

        # 当前星、当前方向业务波束和 served list 三者均一致时执行真正的
        # keep_current。不能继续调用 apply_access_selection_result_to_terminal()，
        # 因为该通用函数会先清理全部旧卫星/波束关系，再重建同一关系。这里仅刷新
        # 本时间步几何量、候选列表和所属系统参数，保留已经合法占用的原波束。
        if is_current_own_beam:
            visible_candidate_ids = [
                candidate_info["satellite_id"]
                for candidate_info in selection_result.get("visible_candidate_infos", [])
                if isinstance(candidate_info, dict) and "satellite_id" in candidate_info
            ]
            self._set_terminal_candidate_satellite_ids(terminal, visible_candidate_ids)
            self._set_terminal_current_elevation_deg(
                terminal,
                selection_result.get("selected_elevation_deg"),
            )
            self._set_terminal_current_distance_m(
                terminal,
                selection_result.get("selected_distance_m"),
            )
            self._set_terminal_current_state(terminal)
            self.update_antenna_params_for_terminal_by_serving_system(terminal)
            self.update_terminal_runtime_params_for_terminal_by_serving_system(terminal)
            return True

        # 第三阶段：复用原 apply_access_selection_result_to_terminal()。它会统一
        # 释放旧卫星、业务波束和信令波束关系，再写入新的服务卫星；这里不重复
        # 实现通用接入状态维护，只在其后提交 routing_v1 指定方向的具体 beam_id。
        self.apply_access_selection_result_to_terminal(
            terminal=terminal,
            selection_result=selection_result,
        )
        # 第四阶段：只建立当前单向业务真正需要的波束关系。
        if normalized_direction == "uplink":
            self._set_terminal_serving_uplink_rx_beam_id(terminal, beam_id)
        else:
            self._set_terminal_serving_downlink_tx_beam_id(terminal, beam_id)
        self._add_terminal_to_beam_served_list(beam=beam, terminal_id=terminal_id)
        beam.is_active = False

        # 第五阶段：切换到新服务系统对应的链路预算参数，为正式 SNR 计算做准备。
        self.update_antenna_params_for_terminal_by_serving_system(terminal)
        self.update_terminal_runtime_params_for_terminal_by_serving_system(terminal)
        return True

    def evaluate_routing_v1_access_handover_decision(
        self,
        access_object: Any,
        current_satellite: Any,
    ) -> Dict[str, Any]:
        """只读判断 routing_v1 的 A/B 当前服务星是否到达重选时机。

        调用位置：
            ``inter_system_routing.build_policy_constrained_access_candidates()`` 在 A 或
            B 已有可解析服务星时调用。上层根据返回的 ``handover_triggered`` 决定
            是只保留当前星，还是让全部物理可用卫星进入端到端 cost 比较。

        复用关系：
            直接调用新版普通接入/切换流程共用的
            ``_whether_access_object_trigger_handover()``。因此 ``max_elevation`` 和
            ``remaining_service_time`` 两种配置继续使用同一套阈值、剩余服务时长
            计算与回退规则；这里不复制策略公式，也不选择目标卫星。

        状态边界：
            本函数不清理服务关系、不设置 handover_flag、不分配或释放波束。剩余
            服务时长策略可能按原公共函数行为刷新对象的
            ``current_remaining_service_time_s`` 诊断值。
        """
        if current_satellite is None:
            raise ValueError("current_satellite is required for handover evaluation.")

        policy = str(getattr(analysis_config, "handover_policy", "max_elevation"))
        handover_triggered = bool(
            self._whether_access_object_trigger_handover(
                access_object,
                current_satellite,
            )
        )
        return {
            "policy": policy,
            "handover_triggered": handover_triggered,
            "trigger_reason": (
                "{}_threshold_reached".format(policy)
                if handover_triggered
                else "{}_threshold_not_reached".format(policy)
            ),
            "current_satellite_id": self._get_terminal_serving_satellite_id(access_object),
            "current_remaining_service_time_s": getattr(
                access_object,
                "current_remaining_service_time_s",
                None,
            ),
        }

    def finalize_routing_v1_handover_flag(
        self,
        access_object: Any,
        old_satellite_id: Optional[str],
    ) -> None:
        """在 routing_v1 的双端资源事务成功后统一写入卫星切换标志。

        调用位置：
            ``routing_runner.apply_selected_route_to_scenario_helper()`` 已成功提交 A、B
            所需方向性业务束，并完成正式链路质量刷新后调用。runner 在提交前保存
            ``old_satellite_id``，本函数读取提交后的真实服务星进行比较。

        规则与状态影响：
            - 首次接入：旧服务星为空，不算切换，flag=False；
            - 保持当前星：新旧 ID 相同，flag=False；
            - 真正换星：新旧 ID 均存在且不同，flag=True。

        本函数只复用实体已有的 ``set_handover_flag()`` 写一个布尔状态，不参与
        选星、清理关系或分配波束。把它放在整个提交事务成功之后，可以避免某个
        候选回滚时留下错误的切换标志。
        """
        set_handover_flag = getattr(access_object, "set_handover_flag", None)
        if not callable(set_handover_flag):
            raise AttributeError("routing_v1 access object has no set_handover_flag().")

        new_satellite_id = self._get_terminal_serving_satellite_id(access_object)
        did_handover = (
            old_satellite_id is not None
            and new_satellite_id is not None
            and str(old_satellite_id) != str(new_satellite_id)
        )
        set_handover_flag(did_handover)
    # ============================================================================
    # routing_v1 集成接口结束
    # ============================================================================

__all__ = ["ScenarioHelper"]
