# -*- coding: utf-8 -*-
"""
analysis_config.py
=========

当前版本定位：
    为 scenario_helper.py 提供第一版“纯配置数据”文件。

当前版本职责：
    1. 记录基础仿真时间参数；
    2. 记录全局流程占位参数；
    3. 记录天线模型模板配置与 Tx/Rx 波束模板配置；
    4. 记录各类节点类型模板配置；
    5. 通过 build_xxx_configs() 生成各类节点的“原始配置字典列表”；
    6. 将对象构造所需参数完整保留在原始字典中，供 scenario_helper.py 在初始化阶段装配。

当前版本不负责：
    1. 不在本文件中构造 AntennaModel 对象；
    2. 不在本文件中构造 TransmitBeam / ReceiveBeam 对象；
    3. 不在本文件中构造 LEOSatellite / GEOSatellite / Terminal / GroundStation 对象；
    4. 不实现 analysis_main.py 主循环；
    5. 不实现轨迹文件读取与复杂轨道推进。

与当前项目分工的关系：
    1. analysis_config.py 仅负责“描述仿真配置”；
    2. scenario_helper.py 负责读取这些原始配置，并在初始化阶段构造对象；
    3. access_selection.py / channel.py / tool.py 继续保持无状态功能模块定位。

Python 版本：
    Python 3.8
"""

from __future__ import annotations

from copy import deepcopy


# =============================================================================
# 1. 基础仿真时间参数
# =============================================================================

# 仿真开始时刻，UTCG 格式。
# 数据格式示例："06 Feb 2026 00:00:00.000"。
# 说明：
#     本字段仅用于和 simulation_end_time 计算仿真持续时间；
#     ScenarioHelper.current_time 仍统一使用“从 0 开始的数值秒”口径。
simulation_start_time = '01 Jan 2026 00:00:00.000'

# 仿真结束时刻，UTCG 格式，且结束时刻包含在仿真内。
# 数据格式示例："06 Feb 2026 00:16:40.000"。
# 说明：
#     仿真持续时间由 simulation_end_time - simulation_start_time 自动计算，单位为秒。
simulation_end_time = '01 Jan 2026 00:05:00.000'

# 仿真步长，单位：秒。
# 数据格式示例：1、1.0、10.0。
time_step_s = 1.0

# 新增开始：分系统最大可用信息速率评估，仅由 analysis_main.py 使用。
# True 时逐秒生成 Output_Files/System_Max_Rate 下的独立结果，默认关闭。
enable_system_max_rate_evaluation = True
# 新增结束：分系统最大可用信息速率评估。

# todo start: 多普勒频移计算 - 阶段6新增功能开关
# 是否计算飞行终端、固定终端和 TTC 测控站四类卫星链路的多普勒频移。
# 数据格式示例：False、True。
# 卫星和飞行终端速度已接入轨迹 CSV 实时更新，正式启用多普勒频移计算。
enable_doppler_calculation = False
# todo end: 多普勒频移计算 - 阶段6新增功能开关


# =============================================================================
# 2. 全局流程占位参数
# =============================================================================

# 当前接入选择使用的最小仰角门限，单位：度。
# 数据格式示例：10.0。
min_elevation_deg = 0.0

# 用于判断输候选卫星列表的计算只考虑LEO还是GEO还是both
candidate_sat_type = "all"

# todo start: 测控站接入切换 - 飞行终端与测控站仰角门限
# 作用：独立控制飞行终端与测控站之间的初始接入过滤、切换触发和切换候选过滤。
# 说明：该参数不影响飞行终端、固定终端和地面站与卫星之间的接入切换流程。
fly_min_elevation_deg = 10.0
# todo end: 测控站接入切换 - 飞行终端与测控站仰角门限

# todo start: 剩余服务时长切换 - 静态服务时长余量配置
# 作用：当相对运动接近 0 且对象仍在覆盖范围内时，使用“仿真总时长 + 余量”作为兜底服务时长。
static_remaining_service_time_margin_s = 1000.0
# todo end: 剩余服务时长切换 - 静态服务时长余量配置

# todo start: 剩余服务时长切换 - 切换策略配置
# 作用：选择切换触发和切换选星策略，不改变初始接入逻辑。
# "max_elevation" 表示保留原来的仰角门限触发方式。
# "remaining_service_time" 表示在当前服务即将结束时触发切换。
handover_policy = 'max_elevation'

handover_policy_params = {'max_elevation': {},
 'remaining_service_time': {'remaining_service_time_threshold_s': 10.0,
                            'remaining_service_time_min_elevation_deg': 20.0,
                            'system_params': {'WB1': {'satellite_type': 'GEO'},
                                              'WB2': {'satellite_type': 'GEO'},
                                              'REL': {'satellite_type': 'GEO'},
                                              'XW': {'satellite_type': 'LEO', 'leo_polar': {}, 'leo_tilted': {}}}}}
# todo end: 剩余服务时长切换 - 切换策略配置

# 飞行终端姿态随机偏差最大值，单位：deg。
# 说明：
#     pitch / yaw / roll 每秒分别叠加一个
#     [-attitude_deviation_deg, +attitude_deviation_deg] 范围内的随机偏差。
#     设置为 0.0 时等价于关闭姿态偏差。
# 数据格式示例：0.0、0.1、0.2。
attitude_deviation_deg = 0.0

# 波束跟踪随机偏差最大值，单位：deg。
# 说明：
#     终端跟踪型波束的 coverage_center 经度 / 纬度每次分别叠加一个
#     [-tracking_deviation_deg, +tracking_deviation_deg] 范围内的随机偏差。
#     高度不叠加偏差；固定指向卫星星下点的波束不使用该偏差。
#     设置为 0.0 时等价于关闭跟踪偏差。
# 数据格式示例：0.0、0.005、0.01。
tracking_deviation_deg = 0.0

# 姿态偏差与跟踪偏差使用的随机种子。
# 说明：
#     相同 seed、相同仿真输入和相同偏差配置下，偏差随机值可复现。
# 数据格式示例：20260623。
deviation_random_seed = 20260623

# 卫星侧天线增益计算方式规则表。
# key 格式：(system_id, satellite_subtype, beam_type, link_direction)。
# key 示例：("XW", "Polar", "signaling", "downlink")。
# value 可选值：
#     "parameter"：根据配置好的天线参数计算增益；
#     "pattern"：根据方向图文件查表读取增益。
satellite_antenna_gain_calculation_mode_rules = {('XW', 'Polar', 'service', 'downlink'): 'parameter',
 ('XW', 'Polar', 'service', 'uplink'): 'parameter',
 ('XW', 'Polar', 'signaling', 'downlink'): 'parameter',
 ('XW', 'Polar', 'signaling', 'uplink'): 'parameter',
 ('XW', 'Tilted', 'service', 'downlink'): 'parameter',
 ('XW', 'Tilted', 'service', 'uplink'): 'parameter',
 ('XW', 'Tilted', 'signaling', 'downlink'): 'parameter',
 ('XW', 'Tilted', 'signaling', 'uplink'): 'parameter',
 ('WB1', 'geo', 'service', 'downlink'): 'pattern',
 ('WB1', 'geo', 'service', 'uplink'): 'pattern',
 ('WB1', 'geo', 'signaling', 'downlink'): 'parameter',
 ('WB1', 'geo', 'signaling', 'uplink'): 'parameter',
 ('WB2', 'geo', 'service', 'downlink'): 'parameter',
 ('WB2', 'geo', 'service', 'uplink'): 'parameter',
 ('WB2', 'geo', 'signaling', 'downlink'): 'parameter',
 ('WB2', 'geo', 'signaling', 'uplink'): 'parameter',
 ('REL', 'geo', 'service', 'downlink'): 'parameter',
 ('REL', 'geo', 'service', 'uplink'): 'parameter',
 ('REL', 'geo', 'signaling', 'downlink'): 'parameter',
 ('REL', 'geo', 'signaling', 'uplink'): 'parameter'}

# 终端侧天线增益计算方式规则表。
# key 为服务卫星所属系统 system_id，格式示例："XW"。
# value 可选值同 satellite_antenna_gain_calculation_mode_rules。
terminal_antenna_gain_calculation_mode_by_serving_system = {'XW': 'parameter', 'WB1': 'pattern', 'WB2': 'parameter', 'REL': 'parameter'}

# 地面站侧天线增益计算方式规则表。
# 键为 (地面站所属系统 system_id, 天线方向)，"tx" 对应上行，"rx" 对应下行。
# 取值："parameter" 按天线参数计算，"pattern" 按方向图文件查表。
ground_station_antenna_gain_calculation_mode_rules = {('WB1', 'tx'): 'parameter',
 ('WB1', 'rx'): 'parameter',
 ('WB2', 'tx'): 'parameter',
 ('WB2', 'rx'): 'parameter',
 ('REL', 'tx'): 'parameter',
 ('REL', 'rx'): 'parameter',
 ('XW', 'tx'): 'parameter',
 ('XW', 'rx'): 'parameter'}

# EIRP 和 G/T 分别保留的小数位数，只接受非负整数（不接受布尔值）。
# 示例：0 表示舍入到整数位，3 表示保留到小数点后 3 位；默认均为 1。
# 舍入后的数值用于后续链路计算、状态保存和 CSV 输出；CSV 不强制补末尾零。
eirp_decimal_places = 1
g_over_t_decimal_places = 1

# 当前上下行链路预算中使用的额外损耗分量，单位：dB。
# 说明：
#     analysis_main.py 会将以下 4 类损耗相加，作为 SNR 计算函数的 additional_loss_db 输入。
# 数据格式示例：0.0、1.5。
default_atmospheric_loss_db = 0.0
default_rain_attenuation_db = 0.0
default_shadow_fading_loss_db = 0.0
default_scintillation_loss_db = 0.0
default_additional_loss_db = (
        default_atmospheric_loss_db
        + default_rain_attenuation_db
        + default_shadow_fading_loss_db
        + default_scintillation_loss_db
)


# =============================================================================
# 3. 通用基础模板
# =============================================================================

DEFAULT_VELOCITY = {
    "vx_m_s": 0.0,
    "vy_m_s": 0.0,
    "vz_m_s": 0.0,
}

DEFAULT_ATTITUDE_AIR = {
    "yaw_deg": 0.0,
    "pitch_deg": 0.0,
    "roll_deg": 0.0,
}

DEFAULT_ATTITUDE_GROUND = {
    "yaw_deg": 0.0,
    "pitch_deg": 0.0,
    "roll_deg": 0.0,
}

DEFAULT_TERMINAL_BANDWIDTH_DEMAND_MAP = {'service_uplink': {'required_rate_bps': 0.0, 'modulation': None, 'coding': None},
 'service_downlink': {'required_rate_bps': 0.0, 'modulation': None, 'coding': None},
 'signaling_uplink': {'required_rate_bps': 0.0, 'modulation': None, 'coding': None},
 'signaling_downlink': {'required_rate_bps': 0.0, 'modulation': None, 'coding': None}}

# todo start: 带宽分配节点优先级
# 作用：同一波束内带宽竞争时，数值越小的节点类型越优先参与分配。
# 固定终端与测控站同级；同级节点保持波束 served_terminal_ids 中的原有顺序。
bandwidth_allocation_priority_by_terminal_type = {
    "flying_terminal": 0,
    "fixed_terminal": 1,
    "ttc_station": 1,
}
# todo end: 带宽分配节点优先级

# =============================================================================
# 4. 天线模型模板配置（纯配置，不构造对象）
# =============================================================================

# 说明：
#     1. 本字典仅保存 AntennaModel 的原始构造参数；
#     2. analysis_config.py 不直接调用 AntennaModel(...)；
#     3. 对象构造应由 scenario_helper.py 在初始化节点时完成。

antenna_model_template_configs = {
    # Satellite service beam antenna template.
    # This config is consumed later by AntennaModel(...), and AntennaModel is
    # now only a phased-array parameter container. The old ideal-pattern
    # fields have been removed and replaced by the raw array/pattern params
    # required by the new downlink gain formulas.
    "sat_beam_basic": {
        "antenna_model_id": "ant_sat_beam_basic",
        "antenna_type": "satellite_beam",
        "peak_gain_db": 26.02,
        "pattern_params": {
            "array_rows": 20,
            "array_cols": 20,
            "element_max_gain_db": 0.0,
            "vertical_3db_beamwidth_deg": 80.0,
            "horizontal_3db_beamwidth_deg": 80.0,
            "max_pattern_attenuation_db": 30.0,
            "vertical_sidelobe_attenuation_db": 30.0,
        },
    },
    # Flying terminal antenna set templates.
    # Each flying terminal uses two antenna sets:
    #   set 0: yaw/pitch/roll = 0/0/0
    #   set 1: yaw/pitch/roll = 0/0/180
    # The terminal Sensor keeps its 60 deg half-angle (120 deg full cone).
    # Tx/Rx antennas within one set share the same template.
    "flying_terminal_ant_set_0": {
        "antenna_model_id": "ant_ft_set_0",
        "antenna_type": "terminal",
        "peak_gain_db": 34.54,
        "antenna_attitude": {
            "yaw_deg": 0.0,
            "pitch_deg": 0.0,
            "roll_deg": 0.0,
        },
        "pattern_params": {
            "array_rows": 30,
            "array_cols": 30,
            "element_max_gain_db": 5.0,
            "vertical_3db_beamwidth_deg": 80.0,
            "horizontal_3db_beamwidth_deg": 80.0,
            "max_pattern_attenuation_db": 30.0,
            "vertical_sidelobe_attenuation_db": 30.0,
        },
    },
    "flying_terminal_ant_set_1": {
        "antenna_model_id": "ant_ft_set_1",
        "antenna_type": "terminal",
        "peak_gain_db": 32.0,
        "antenna_attitude": {
            "yaw_deg": 0.0,
            "pitch_deg": 0.0,
            "roll_deg": 180.0,
        },
        "pattern_params": {
            "array_rows": 24,
            "array_cols": 24,
            "element_max_gain_db": 5.0,
            "vertical_3db_beamwidth_deg": 85.0,
            "horizontal_3db_beamwidth_deg": 85.0,
            "max_pattern_attenuation_db": 30.0,
            "vertical_sidelobe_attenuation_db": 30.0,
        },
    },
    # Fixed terminal antenna set templates.
    # Fixed terminal installation attitudes are always zero, but the three
    # antenna sets still use different antenna parameters.
    "fixed_terminal_ant_set_0": {
        "antenna_model_id": "ant_gt_set_0",
        "antenna_type": "terminal",
        "peak_gain_db": 34.54,
        "antenna_attitude": {
            "yaw_deg": 0.0,
            "pitch_deg": 0.0,
            "roll_deg": 0.0,
        },
        "pattern_params": {
            "array_rows": 30,
            "array_cols": 30,
            "element_max_gain_db": 5.0,
            "vertical_3db_beamwidth_deg": 80.0,
            "horizontal_3db_beamwidth_deg": 80.0,
            "max_pattern_attenuation_db": 30.0,
            "vertical_sidelobe_attenuation_db": 30.0,
        },
    },
    "fixed_terminal_ant_set_1": {
        "antenna_model_id": "ant_gt_set_1",
        "antenna_type": "terminal",
        "peak_gain_db": 31.5,
        "antenna_attitude": {
            "yaw_deg": 0.0,
            "pitch_deg": 0.0,
            "roll_deg": 0.0,
        },
        "pattern_params": {
            "array_rows": 22,
            "array_cols": 22,
            "element_max_gain_db": 5.0,
            "vertical_3db_beamwidth_deg": 90.0,
            "horizontal_3db_beamwidth_deg": 90.0,
            "max_pattern_attenuation_db": 30.0,
            "vertical_sidelobe_attenuation_db": 30.0,
        },
    },
    "fixed_terminal_ant_set_2": {
        "antenna_model_id": "ant_gt_set_2",
        "antenna_type": "terminal",
        "peak_gain_db": 28.0,
        "antenna_attitude": {
            "yaw_deg": 0.0,
            "pitch_deg": 0.0,
            "roll_deg": 0.0,
        },
        "pattern_params": {
            "array_rows": 16,
            "array_cols": 16,
            "element_max_gain_db": 5.0,
            "vertical_3db_beamwidth_deg": 100.0,
            "horizontal_3db_beamwidth_deg": 100.0,
            "max_pattern_attenuation_db": 30.0,
            "vertical_sidelobe_attenuation_db": 30.0,
        },
    },
    # Ground-station antenna template.
    # This template is switched to the new AntennaModel interface together
    # with the terminal templates so that object initialization remains
    # complete. The parameter values here are currently an interface-alignment
    # placeholder and do not yet represent a final ground-station gain model.
    "ground_station_basic": {
        "antenna_model_id": "ant_gs_basic",
        "antenna_type": "ground_station",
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
    },
}


# =============================================================================
# 5. 按服务系统切换的终端天线参数配置
# =============================================================================

# 说明：
#     1. 当前先实现简化版：每个系统只配置 1 套终端天线参数；
#     2. 每个仿真步计算 SNR 前，会将对应系统的这 1 套参数同步写入终端的 2 套 Tx/Rx 天线对象；
#     3. 本字典是独立的系统级终端天线参数表，不引用飞行终端或固定终端的初始化模板；
#     4. 当前数值为合理占位参数，后续可直接替换为各系统真实参数。
terminal_antenna_params_by_serving_system = {'XW': {'peak_gain_db': 34.24795995797912,
        'pattern_params': {'array_rows': 29,
                           'array_cols': 29,
                           'element_max_gain_db': 5,
                           'vertical_3db_beamwidth_deg': 80.0,
                           'horizontal_3db_beamwidth_deg': 80.0,
                           'max_pattern_attenuation_db': 30.0,
                           'vertical_sidelobe_attenuation_db': 30.0}},
 'WB1': {'peak_gain_db': 34.24795995797912,
         'pattern_params': {'array_rows': 29,
                            'array_cols': 29,
                            'element_max_gain_db': 5,
                            'vertical_3db_beamwidth_deg': 80.0,
                            'horizontal_3db_beamwidth_deg': 80.0,
                            'max_pattern_attenuation_db': 30.0,
                            'vertical_sidelobe_attenuation_db': 30.0}},
 'WB2': {'peak_gain_db': 34.24795995797912,
         'pattern_params': {'array_rows': 29,
                            'array_cols': 29,
                            'element_max_gain_db': 5,
                            'vertical_3db_beamwidth_deg': 80.0,
                            'horizontal_3db_beamwidth_deg': 80.0,
                            'max_pattern_attenuation_db': 30.0,
                            'vertical_sidelobe_attenuation_db': 30.0}},
 'REL': {'peak_gain_db': 34.24795995797912,
         'pattern_params': {'array_rows': 29,
                            'array_cols': 29,
                            'element_max_gain_db': 5,
                            'vertical_3db_beamwidth_deg': 80.0,
                            'horizontal_3db_beamwidth_deg': 80.0,
                            'max_pattern_attenuation_db': 30.0,
                            'vertical_sidelobe_attenuation_db': 30.0}}}





# 说明：
#     1. 每个仿真步计算 SNR 前，会按终端当前服务卫星所属系统更新终端运行期参数；
#     2. 当前先配置 max_eirp_dbw 和 max_g_over_t_db_per_k，后续可继续增加其他终端属性；
#     3. 当前数值为合理占位参数，后续可直接替换为各系统真实参数。
terminal_runtime_params_by_serving_system = {'XW': {'max_eirp_dbw': 41.0, 'max_g_over_t_db_per_k': 3.0},
 'WB1': {'max_eirp_dbw': 39.0, 'max_g_over_t_db_per_k': -1.0},
 'WB2': {'max_eirp_dbw': 39.0, 'max_g_over_t_db_per_k': -1.0},
 'REL': {'max_eirp_dbw': 39.0, 'max_g_over_t_db_per_k': -1.0}}

# =============================================================================
# 6. 卫星配置包与本地天线/波束模板配置
# =============================================================================

XW_POLAR_LEO_CONFIG = {'system_id': 'XW',
 'leo_subtype': 'Polar',
 'plane_count': 1,
 'sats_per_plane': 1,
 'default_altitude_m': 550000.0,
 'default_velocity': {'vx_m_s': 0.0, 'vy_m_s': 0.0, 'vz_m_s': 0.0},
 'tx_beam_template_configs': {'service_tx_beam': {'beam_type': 'service',
                                                  'downlink_frequency_hz': 1000000000.0,
                                                  'downlink_bandwidth_hz': 1000000.0,
                                                  'max_downlink_tx_power_dbw': 20.0,
                                                  'max_eirp_dbw': 1.0,
                                                  'pointing_direction': {'type': 'fixed_nadir'},
                                                  'coverage_center': {'coordinate_type': 'llh',
                                                                      'longitude_deg': 105.0,
                                                                      'latitude_deg': 30.0,
                                                                      'altitude_m': 0.0},
                                                  'beamwidth_deg': 1.0,
                                                  'tx_antenna_model_config': {'antenna_model_id': 'ant_xw_polar_service_tx',
                                                                              'antenna_type': 'satellite_beam',
                                                                              'peak_gain_db': 40.086427475652854,
                                                                              'pattern_params': {'array_rows': 101,
                                                                                                 'array_cols': 101,
                                                                                                 'element_max_gain_db': 0.0,
                                                                                                 'vertical_3db_beamwidth_deg': 80.0,
                                                                                                 'horizontal_3db_beamwidth_deg': 80.0,
                                                                                                 'max_pattern_attenuation_db': 30.0,
                                                                                                 'vertical_sidelobe_attenuation_db': 30.0}},
                                                  'served_terminal_ids': [],
                                                  'is_active': True},
                              'signaling_tx_beam': {'beam_type': 'signaling',
                                                    'downlink_frequency_hz': 1000000000.0,
                                                    'downlink_bandwidth_hz': 1000000.0,
                                                    'max_downlink_tx_power_dbw': 20.0,
                                                    'max_eirp_dbw': 1.0,
                                                    'pointing_direction': {'type': 'fixed_nadir'},
                                                    'coverage_center': {'coordinate_type': 'llh',
                                                                        'longitude_deg': 105.0,
                                                                        'latitude_deg': 30.0,
                                                                        'altitude_m': 0.0},
                                                    'beamwidth_deg': 1.0,
                                                    'tx_antenna_model_config': {'antenna_model_id': 'ant_xw_polar_signaling_tx',
                                                                                'antenna_type': 'satellite_beam',
                                                                                'peak_gain_db': 40.086427475652854,
                                                                                'pattern_params': {'array_rows': 101,
                                                                                                   'array_cols': 101,
                                                                                                   'element_max_gain_db': 0.0,
                                                                                                   'vertical_3db_beamwidth_deg': 80.0,
                                                                                                   'horizontal_3db_beamwidth_deg': 80.0,
                                                                                                   'max_pattern_attenuation_db': 30.0,
                                                                                                   'vertical_sidelobe_attenuation_db': 30.0}},
                                                    'served_terminal_ids': [],
                                                    'is_active': True}},
 'rx_beam_template_configs': {'service_rx_beam': {'beam_type': 'service',
                                                  'uplink_frequency_hz': 1000000000.0,
                                                  'uplink_bandwidth_hz': 1000000.0,
                                                  'max_g_over_t_db_per_k': 1.0,
                                                  'pointing_direction': {'type': 'fixed_nadir'},
                                                  'coverage_center': {'coordinate_type': 'llh',
                                                                      'longitude_deg': 105.0,
                                                                      'latitude_deg': 30.0,
                                                                      'altitude_m': 0.0},
                                                  'beamwidth_deg': 1.0,
                                                  'rx_antenna_model_config': {'antenna_model_id': 'ant_xw_polar_service_rx',
                                                                              'antenna_type': 'satellite_beam',
                                                                              'peak_gain_db': 40.086427475652854,
                                                                              'pattern_params': {'array_rows': 101,
                                                                                                 'array_cols': 101,
                                                                                                 'element_max_gain_db': 0.0,
                                                                                                 'vertical_3db_beamwidth_deg': 80.0,
                                                                                                 'horizontal_3db_beamwidth_deg': 80.0,
                                                                                                 'max_pattern_attenuation_db': 30.0,
                                                                                                 'vertical_sidelobe_attenuation_db': 30.0}},
                                                  'served_terminal_ids': [],
                                                  'is_active': True},
                              'signaling_rx_beam': {'beam_type': 'signaling',
                                                    'uplink_frequency_hz': 1000000000.0,
                                                    'uplink_bandwidth_hz': 1000000.0,
                                                    'max_g_over_t_db_per_k': 1.0,
                                                    'pointing_direction': {'type': 'fixed_nadir'},
                                                    'coverage_center': {'coordinate_type': 'llh',
                                                                        'longitude_deg': 105.0,
                                                                        'latitude_deg': 30.0,
                                                                        'altitude_m': 0.0},
                                                    'beamwidth_deg': 1.0,
                                                    'rx_antenna_model_config': {'antenna_model_id': 'ant_xw_polar_signaling_rx',
                                                                                'antenna_type': 'satellite_beam',
                                                                                'peak_gain_db': 40.086427475652854,
                                                                                'pattern_params': {'array_rows': 101,
                                                                                                   'array_cols': 101,
                                                                                                   'element_max_gain_db': 0.0,
                                                                                                   'vertical_3db_beamwidth_deg': 80.0,
                                                                                                   'horizontal_3db_beamwidth_deg': 80.0,
                                                                                                   'max_pattern_attenuation_db': 30.0,
                                                                                                   'vertical_sidelobe_attenuation_db': 30.0}},
                                                    'served_terminal_ids': [],
                                                    'is_active': True}},
 'tx_beam_payload_config': {'service': {'template_key': 'service_tx_beam', 'count': 1},
                            'signaling': {'template_key': 'signaling_tx_beam', 'count': 1}},
 'rx_beam_payload_config': {'service': {'template_key': 'service_rx_beam', 'count': 1},
                            'signaling': {'template_key': 'signaling_rx_beam', 'count': 1}},
 'is_active': True}

XW_TILTED_LEO_CONFIG = {'system_id': 'XW',
 'leo_subtype': 'Tilted',
 'plane_count': 1,
 'sats_per_plane': 1,
 'default_altitude_m': 600000.0,
 'default_velocity': {'vx_m_s': 0.0, 'vy_m_s': 0.0, 'vz_m_s': 0.0},
 'tx_beam_template_configs': {'service_tx_beam': {'beam_type': 'service',
                                                  'downlink_frequency_hz': 1000000000.0,
                                                  'downlink_bandwidth_hz': 1000000.0,
                                                  'max_downlink_tx_power_dbw': 20.0,
                                                  'max_eirp_dbw': 1.0,
                                                  'pointing_direction': {'type': 'fixed_nadir'},
                                                  'coverage_center': {'coordinate_type': 'llh',
                                                                      'longitude_deg': 105.0,
                                                                      'latitude_deg': 30.0,
                                                                      'altitude_m': 0.0},
                                                  'beamwidth_deg': 1.0,
                                                  'tx_antenna_model_config': {'antenna_model_id': 'ant_xw_tilted_service_tx',
                                                                              'antenna_type': 'satellite_beam',
                                                                              'peak_gain_db': 40.086427475652854,
                                                                              'pattern_params': {'array_rows': 101,
                                                                                                 'array_cols': 101,
                                                                                                 'element_max_gain_db': 0.0,
                                                                                                 'vertical_3db_beamwidth_deg': 80.0,
                                                                                                 'horizontal_3db_beamwidth_deg': 80.0,
                                                                                                 'max_pattern_attenuation_db': 30.0,
                                                                                                 'vertical_sidelobe_attenuation_db': 30.0}},
                                                  'served_terminal_ids': [],
                                                  'is_active': True},
                              'signaling_tx_beam': {'beam_type': 'signaling',
                                                    'downlink_frequency_hz': 1000000000.0,
                                                    'downlink_bandwidth_hz': 1000000.0,
                                                    'max_downlink_tx_power_dbw': 20.0,
                                                    'max_eirp_dbw': 1.0,
                                                    'pointing_direction': {'type': 'fixed_nadir'},
                                                    'coverage_center': {'coordinate_type': 'llh',
                                                                        'longitude_deg': 105.0,
                                                                        'latitude_deg': 30.0,
                                                                        'altitude_m': 0.0},
                                                    'beamwidth_deg': 1.0,
                                                    'tx_antenna_model_config': {'antenna_model_id': 'ant_xw_tilted_signaling_tx',
                                                                                'antenna_type': 'satellite_beam',
                                                                                'peak_gain_db': 40.086427475652854,
                                                                                'pattern_params': {'array_rows': 101,
                                                                                                   'array_cols': 101,
                                                                                                   'element_max_gain_db': 0.0,
                                                                                                   'vertical_3db_beamwidth_deg': 80.0,
                                                                                                   'horizontal_3db_beamwidth_deg': 80.0,
                                                                                                   'max_pattern_attenuation_db': 30.0,
                                                                                                   'vertical_sidelobe_attenuation_db': 30.0}},
                                                    'served_terminal_ids': [],
                                                    'is_active': True}},
 'rx_beam_template_configs': {'service_rx_beam': {'beam_type': 'service',
                                                  'uplink_frequency_hz': 1000000000.0,
                                                  'uplink_bandwidth_hz': 1000000.0,
                                                  'max_g_over_t_db_per_k': 1.0,
                                                  'pointing_direction': {'type': 'fixed_nadir'},
                                                  'coverage_center': {'coordinate_type': 'llh',
                                                                      'longitude_deg': 105.0,
                                                                      'latitude_deg': 30.0,
                                                                      'altitude_m': 0.0},
                                                  'beamwidth_deg': 1.0,
                                                  'rx_antenna_model_config': {'antenna_model_id': 'ant_xw_tilted_service_rx',
                                                                              'antenna_type': 'satellite_beam',
                                                                              'peak_gain_db': 40.086427475652854,
                                                                              'pattern_params': {'array_rows': 101,
                                                                                                 'array_cols': 101,
                                                                                                 'element_max_gain_db': 0.0,
                                                                                                 'vertical_3db_beamwidth_deg': 80.0,
                                                                                                 'horizontal_3db_beamwidth_deg': 80.0,
                                                                                                 'max_pattern_attenuation_db': 30.0,
                                                                                                 'vertical_sidelobe_attenuation_db': 30.0}},
                                                  'served_terminal_ids': [],
                                                  'is_active': True},
                              'signaling_rx_beam': {'beam_type': 'signaling',
                                                    'uplink_frequency_hz': 1000000000.0,
                                                    'uplink_bandwidth_hz': 1000000.0,
                                                    'max_g_over_t_db_per_k': 1.0,
                                                    'pointing_direction': {'type': 'fixed_nadir'},
                                                    'coverage_center': {'coordinate_type': 'llh',
                                                                        'longitude_deg': 105.0,
                                                                        'latitude_deg': 30.0,
                                                                        'altitude_m': 0.0},
                                                    'beamwidth_deg': 1.0,
                                                    'rx_antenna_model_config': {'antenna_model_id': 'ant_xw_tilted_signaling_rx',
                                                                                'antenna_type': 'satellite_beam',
                                                                                'peak_gain_db': 40.086427475652854,
                                                                                'pattern_params': {'array_rows': 101,
                                                                                                   'array_cols': 101,
                                                                                                   'element_max_gain_db': 0.0,
                                                                                                   'vertical_3db_beamwidth_deg': 80.0,
                                                                                                   'horizontal_3db_beamwidth_deg': 80.0,
                                                                                                   'max_pattern_attenuation_db': 30.0,
                                                                                                   'vertical_sidelobe_attenuation_db': 30.0}},
                                                    'served_terminal_ids': [],
                                                    'is_active': True}},
 'tx_beam_payload_config': {'service': {'template_key': 'service_tx_beam', 'count': 1},
                            'signaling': {'template_key': 'signaling_tx_beam', 'count': 1}},
 'rx_beam_payload_config': {'service': {'template_key': 'service_rx_beam', 'count': 1},
                            'signaling': {'template_key': 'signaling_rx_beam', 'count': 1}},
 'is_active': True}


# 2026-07-23 修改：将全部 GEO 波束天线迁移为抛物面天线。
# 孔径半径由 D = 58.96 * lambda / HPBW 计算；Tx/Rx 分别使用 20/30 GHz。
# peak_gain_db 按当前方案置为 0.0 dB，方向图最大衰减统一为 30.0 dB。
WB1_GEO_CONFIG = {'system_id': 'WB1',
 'geo_subtype': 'geo',
 'geo_count': 0,
 'default_longitude_deg': 110.0,
 'default_latitude_deg': 0.0,
 'default_altitude_m': 35786000.0,
 'default_velocity': {'vx_m_s': 0.0, 'vy_m_s': 0.0, 'vz_m_s': 0.0},
 'tx_beam_template_configs': {'service_tx_beam': {'beam_type': 'service',
                                                  'downlink_frequency_hz': 1000000000.0,
                                                  'downlink_bandwidth_hz': 1000000.0,
                                                  'max_downlink_tx_power_dbw': 20.0,
                                                  'max_eirp_dbw': 1.0,
                                                  'pointing_direction': {'type': 'fixed_nadir'},
                                                  'coverage_center': {'coordinate_type': 'llh',
                                                                      'longitude_deg': 105.0,
                                                                      'latitude_deg': 30.0,
                                                                      'altitude_m': 0.0},
                                                  'beamwidth_deg': 1.0,
                                                  'tx_antenna_model_config': {'antenna_model_id': 'ant_wb1_geo_service_tx',
                                                                              'antenna_type': 'satellite_beam',
                                                                              'antenna_technology': 'parabolic',
                                                                              'peak_gain_db': 0.0,
                                                                              'pattern_params': {'aperture_radius_m': 0.2211,
                                                                                                 'max_pattern_attenuation_db': 30.0}},
                                                  'served_terminal_ids': [],
                                                  'is_active': True},
                              'signaling_tx_beam': {'beam_type': 'signaling',
                                                    'downlink_frequency_hz': 1000000000.0,
                                                    'downlink_bandwidth_hz': 1000000.0,
                                                    'max_downlink_tx_power_dbw': 20.0,
                                                    'max_eirp_dbw': 1.0,
                                                    'pointing_direction': {'type': 'fixed_nadir'},
                                                    'coverage_center': {'coordinate_type': 'llh',
                                                                        'longitude_deg': 105.0,
                                                                        'latitude_deg': 30.0,
                                                                        'altitude_m': 0.0},
                                                    'beamwidth_deg': 1.0,
                                                    'beam_pointing_strategy': 'fixed_subsatellite',
                                                    'tx_antenna_model_config': {'antenna_model_id': 'ant_wb1_geo_signaling_tx',
                                                                                'antenna_type': 'satellite_beam',
                                                                                'antenna_technology': 'parabolic',
                                                                                'peak_gain_db': 0.0,
                                                                                'pattern_params': {'aperture_radius_m': 8.844,
                                                                                                   'max_pattern_attenuation_db': 30.0}},
                                                    'served_terminal_ids': [],
                                                    'is_active': True},
                              'terminal_tracking_signaling_tx_beam': {'beam_type': 'signaling',
                                                                      'downlink_frequency_hz': 1000000000.0,
                                                                      'downlink_bandwidth_hz': 1000000.0,
                                                                      'max_downlink_tx_power_dbw': 20.0,
                                                                      'max_eirp_dbw': 1.0,
                                                                      'pointing_direction': {'type': 'fixed_nadir'},
                                                                      'coverage_center': {'coordinate_type': 'llh',
                                                                                          'longitude_deg': 105.0,
                                                                                          'latitude_deg': 30.0,
                                                                                          'altitude_m': 0.0},
                                                                      'beamwidth_deg': 1.0,
                                                                      'beam_pointing_strategy': 'terminal_tracking',
                                                                      'tx_antenna_model_config': {'antenna_model_id': 'ant_wb1_geo_terminal_tracking_signaling_tx',
                                                                                                  'antenna_type': 'satellite_beam',
                                                                                                  'antenna_technology': 'parabolic',
                                                                                                  'peak_gain_db': 0.0,
                                                                                                  'pattern_params': {'aperture_radius_m': 8.844,
                                                                                                                     'max_pattern_attenuation_db': 30.0}},
                                                                      'served_terminal_ids': [],
                                                                      'is_active': True}},
 'rx_beam_template_configs': {'service_rx_beam': {'beam_type': 'service',
                                                  'uplink_frequency_hz': 1000000000.0,
                                                  'uplink_bandwidth_hz': 1000000.0,
                                                  'max_g_over_t_db_per_k': 1.0,
                                                  'pointing_direction': {'type': 'fixed_nadir'},
                                                  'coverage_center': {'coordinate_type': 'llh',
                                                                      'longitude_deg': 105.0,
                                                                      'latitude_deg': 30.0,
                                                                      'altitude_m': 0.0},
                                                  'beamwidth_deg': 1.0,
                                                  'rx_antenna_model_config': {'antenna_model_id': 'ant_wb1_geo_service_rx',
                                                                              'antenna_type': 'satellite_beam',
                                                                              'antenna_technology': 'parabolic',
                                                                              'peak_gain_db': 0.0,
                                                                              'pattern_params': {'aperture_radius_m': 0.1474,
                                                                                                 'max_pattern_attenuation_db': 30.0}},
                                                  'served_terminal_ids': [],
                                                  'is_active': True},
                              'signaling_rx_beam': {'beam_type': 'signaling',
                                                    'uplink_frequency_hz': 1000000000.0,
                                                    'uplink_bandwidth_hz': 1000000.0,
                                                    'max_g_over_t_db_per_k': 1.0,
                                                    'pointing_direction': {'type': 'fixed_nadir'},
                                                    'coverage_center': {'coordinate_type': 'llh',
                                                                        'longitude_deg': 105.0,
                                                                        'latitude_deg': 30.0,
                                                                        'altitude_m': 0.0},
                                                    'beamwidth_deg': 1.0,
                                                    'beam_pointing_strategy': 'fixed_subsatellite',
                                                    'rx_antenna_model_config': {'antenna_model_id': 'ant_wb1_geo_signaling_rx',
                                                                                'antenna_type': 'satellite_beam',
                                                                                'antenna_technology': 'parabolic',
                                                                                'peak_gain_db': 0.0,
                                                                                'pattern_params': {'aperture_radius_m': 8.844,
                                                                                                   'max_pattern_attenuation_db': 30.0}},
                                                    'served_terminal_ids': [],
                                                    'is_active': True},
                              'terminal_tracking_signaling_rx_beam': {'beam_type': 'signaling',
                                                                      'uplink_frequency_hz': 1000000000.0,
                                                                      'uplink_bandwidth_hz': 1000000.0,
                                                                      'max_g_over_t_db_per_k': 1.0,
                                                                      'pointing_direction': {'type': 'fixed_nadir'},
                                                                      'coverage_center': {'coordinate_type': 'llh',
                                                                                          'longitude_deg': 105.0,
                                                                                          'latitude_deg': 30.0,
                                                                                          'altitude_m': 0.0},
                                                                      'beamwidth_deg': 1.0,
                                                                      'beam_pointing_strategy': 'terminal_tracking',
                                                                      'rx_antenna_model_config': {'antenna_model_id': 'ant_wb1_geo_terminal_tracking_signaling_rx',
                                                                                                  'antenna_type': 'satellite_beam',
                                                                                                  'antenna_technology': 'parabolic',
                                                                                                  'peak_gain_db': 0.0,
                                                                                                  'pattern_params': {'aperture_radius_m': 8.844,
                                                                                                                     'max_pattern_attenuation_db': 30.0}},
                                                                      'served_terminal_ids': [],
                                                                      'is_active': True}},
 'tx_beam_payload_config': {'service': {'template_key': 'service_tx_beam', 'count': 1},
                            'signaling_fixed_subsatellite': {'template_key': 'signaling_tx_beam', 'count': 0},
                            'signaling_terminal_tracking': {'template_key': 'terminal_tracking_signaling_tx_beam',
                                                            'count': 1}},
 'rx_beam_payload_config': {'service': {'template_key': 'service_rx_beam', 'count': 1},
                            'signaling_fixed_subsatellite': {'template_key': 'signaling_rx_beam', 'count': 0},
                            'signaling_terminal_tracking': {'template_key': 'terminal_tracking_signaling_rx_beam',
                                                            'count': 1}},
 'is_active': True}

WB2_GEO_CONFIG = {'system_id': 'WB2',
 'geo_subtype': 'geo',
 'geo_count': 2,
 'default_longitude_deg': 110.0,
 'default_latitude_deg': 0.0,
 'default_altitude_m': 35786000.0,
 'default_velocity': {'vx_m_s': 0.0, 'vy_m_s': 0.0, 'vz_m_s': 0.0},
 'tx_beam_template_configs': {'service_tx_beam': {'beam_type': 'service',
                                                  'downlink_frequency_hz': 20000000000.0,
                                                  'downlink_bandwidth_hz': 100000000.0,
                                                  'max_downlink_tx_power_dbw': 20.0,
                                                  'max_eirp_dbw': 57.0,
                                                  'pointing_direction': {'type': 'fixed_nadir'},
                                                  'coverage_center': {'coordinate_type': 'llh',
                                                                      'longitude_deg': 105.0,
                                                                      'latitude_deg': 30.0,
                                                                      'altitude_m': 0.0},
                                                  'beamwidth_deg': 2.0,
                                                  'tx_antenna_model_config': {'antenna_model_id': 'ant_wb2_geo_service_tx',
                                                                              'antenna_type': 'satellite_beam',
                                                                              'antenna_technology': 'parabolic',
                                                                              'peak_gain_db': 0.0,
                                                                              'pattern_params': {'aperture_radius_m': 0.2211,
                                                                                                 'max_pattern_attenuation_db': 30.0}},
                                                  'served_terminal_ids': [],
                                                  'is_active': True},
                              'signaling_tx_beam': {'beam_type': 'signaling',
                                                    'downlink_frequency_hz': 20000000000.0,
                                                    'downlink_bandwidth_hz': 100000000.0,
                                                    'max_downlink_tx_power_dbw': 20.0,
                                                    'max_eirp_dbw': 34.5,
                                                    'pointing_direction': {'type': 'fixed_nadir'},
                                                    'coverage_center': {'coordinate_type': 'llh',
                                                                        'longitude_deg': 105.0,
                                                                        'latitude_deg': 30.0,
                                                                        'altitude_m': 0.0},
                                                    'beamwidth_deg': 2.0,
                                                    'tx_antenna_model_config': {'antenna_model_id': 'ant_wb2_geo_signaling_tx',
                                                                                'antenna_type': 'satellite_beam',
                                                                                'antenna_technology': 'parabolic',
                                                                                'peak_gain_db': 0.0,
                                                                                'pattern_params': {'aperture_radius_m': 0.2211,
                                                                                                   'max_pattern_attenuation_db': 30.0}},
                                                    'served_terminal_ids': [],
                                                    'is_active': True}},
 'rx_beam_template_configs': {'service_rx_beam': {'beam_type': 'service',
                                                  'uplink_frequency_hz': 30000000000.0,
                                                  'uplink_bandwidth_hz': 100000000.0,
                                                  'max_g_over_t_db_per_k': 10.0,
                                                  'pointing_direction': {'type': 'fixed_nadir'},
                                                  'coverage_center': {'coordinate_type': 'llh',
                                                                      'longitude_deg': 105.0,
                                                                      'latitude_deg': 30.0,
                                                                      'altitude_m': 0.0},
                                                  'beamwidth_deg': 2.0,
                                                  'rx_antenna_model_config': {'antenna_model_id': 'ant_wb2_geo_service_rx',
                                                                              'antenna_type': 'satellite_beam',
                                                                              'antenna_technology': 'parabolic',
                                                                              'peak_gain_db': 0.0,
                                                                              'pattern_params': {'aperture_radius_m': 0.1474,
                                                                                                 'max_pattern_attenuation_db': 30.0}},
                                                  'served_terminal_ids': [],
                                                  'is_active': True},
                              'signaling_rx_beam': {'beam_type': 'signaling',
                                                    'uplink_frequency_hz': 30000000000.0,
                                                    'uplink_bandwidth_hz': 100000000.0,
                                                    'max_g_over_t_db_per_k': -14.0,
                                                    'pointing_direction': {'type': 'fixed_nadir'},
                                                    'coverage_center': {'coordinate_type': 'llh',
                                                                        'longitude_deg': 105.0,
                                                                        'latitude_deg': 30.0,
                                                                        'altitude_m': 0.0},
                                                    'beamwidth_deg': 2.0,
                                                    'rx_antenna_model_config': {'antenna_model_id': 'ant_wb2_geo_signaling_rx',
                                                                                'antenna_type': 'satellite_beam',
                                                                                'antenna_technology': 'parabolic',
                                                                                'peak_gain_db': 0.0,
                                                                                'pattern_params': {'aperture_radius_m': 0.1474,
                                                                                                   'max_pattern_attenuation_db': 30.0}},
                                                    'served_terminal_ids': [],
                                                    'is_active': True}},
 'tx_beam_payload_config': {'service': {'template_key': 'service_tx_beam', 'count': 7},
                            'signaling': {'template_key': 'signaling_tx_beam', 'count': 2}},
 'rx_beam_payload_config': {'service': {'template_key': 'service_rx_beam', 'count': 7},
                            'signaling': {'template_key': 'signaling_rx_beam', 'count': 2}},
 'is_active': True}

REL_GEO_CONFIG = {'system_id': 'REL',
 'geo_subtype': 'geo',
 'geo_count': 1,
 'default_longitude_deg': 110.0,
 'default_latitude_deg': 0.0,
 'default_altitude_m': 35786000.0,
 'default_velocity': {'vx_m_s': 0.0, 'vy_m_s': 0.0, 'vz_m_s': 0.0},
 'tx_beam_template_configs': {'service_tx_beam': {'beam_type': 'service',
                                                  'downlink_frequency_hz': 20000000000.0,
                                                  'downlink_bandwidth_hz': 100000000.0,
                                                  'max_downlink_tx_power_dbw': 20.0,
                                                  'max_eirp_dbw': 56.0,
                                                  'pointing_direction': {'type': 'fixed_nadir'},
                                                  'coverage_center': {'coordinate_type': 'llh',
                                                                      'longitude_deg': 105.0,
                                                                      'latitude_deg': 30.0,
                                                                      'altitude_m': 0.0},
                                                  'beamwidth_deg': 2.0,
                                                  'tx_antenna_model_config': {'antenna_model_id': 'ant_rel_geo_service_tx',
                                                                              'antenna_type': 'satellite_beam',
                                                                              'antenna_technology': 'parabolic',
                                                                              'peak_gain_db': 0.0,
                                                                              'pattern_params': {'aperture_radius_m': 0.2211,
                                                                                                 'max_pattern_attenuation_db': 30.0}},
                                                  'served_terminal_ids': [],
                                                  'is_active': True},
                              'signaling_tx_beam': {'beam_type': 'signaling',
                                                    'downlink_frequency_hz': 20000000000.0,
                                                    'downlink_bandwidth_hz': 100000000.0,
                                                    'max_downlink_tx_power_dbw': 20.0,
                                                    'max_eirp_dbw': 34.5,
                                                    'pointing_direction': {'type': 'fixed_nadir'},
                                                    'coverage_center': {'coordinate_type': 'llh',
                                                                        'longitude_deg': 105.0,
                                                                        'latitude_deg': 30.0,
                                                                        'altitude_m': 0.0},
                                                    'beamwidth_deg': 2.0,
                                                    'tx_antenna_model_config': {'antenna_model_id': 'ant_rel_geo_signaling_tx',
                                                                                'antenna_type': 'satellite_beam',
                                                                                'antenna_technology': 'parabolic',
                                                                                'peak_gain_db': 0.0,
                                                                                'pattern_params': {'aperture_radius_m': 0.2211,
                                                                                                   'max_pattern_attenuation_db': 30.0}},
                                                    'served_terminal_ids': [],
                                                    'is_active': True}},
 'rx_beam_template_configs': {'service_rx_beam': {'beam_type': 'service',
                                                  'uplink_frequency_hz': 30000000000.0,
                                                  'uplink_bandwidth_hz': 100000000.0,
                                                  'max_g_over_t_db_per_k': 9.0,
                                                  'pointing_direction': {'type': 'fixed_nadir'},
                                                  'coverage_center': {'coordinate_type': 'llh',
                                                                      'longitude_deg': 105.0,
                                                                      'latitude_deg': 30.0,
                                                                      'altitude_m': 0.0},
                                                  'beamwidth_deg': 2.0,
                                                  'rx_antenna_model_config': {'antenna_model_id': 'ant_rel_geo_service_rx',
                                                                              'antenna_type': 'satellite_beam',
                                                                              'antenna_technology': 'parabolic',
                                                                              'peak_gain_db': 0.0,
                                                                              'pattern_params': {'aperture_radius_m': 0.1474,
                                                                                                 'max_pattern_attenuation_db': 30.0}},
                                                  'served_terminal_ids': [],
                                                  'is_active': True},
                              'signaling_rx_beam': {'beam_type': 'signaling',
                                                    'uplink_frequency_hz': 30000000000.0,
                                                    'uplink_bandwidth_hz': 100000000.0,
                                                    'max_g_over_t_db_per_k': -14.0,
                                                    'pointing_direction': {'type': 'fixed_nadir'},
                                                    'coverage_center': {'coordinate_type': 'llh',
                                                                        'longitude_deg': 105.0,
                                                                        'latitude_deg': 30.0,
                                                                        'altitude_m': 0.0},
                                                    'beamwidth_deg': 2.0,
                                                    'rx_antenna_model_config': {'antenna_model_id': 'ant_rel_geo_signaling_rx',
                                                                                'antenna_type': 'satellite_beam',
                                                                                'antenna_technology': 'parabolic',
                                                                                'peak_gain_db': 0.0,
                                                                                'pattern_params': {'aperture_radius_m': 0.1474,
                                                                                                   'max_pattern_attenuation_db': 30.0}},
                                                    'served_terminal_ids': [],
                                                    'is_active': True}},
 'tx_beam_payload_config': {'service': {'template_key': 'service_tx_beam', 'count': 7},
                            'signaling': {'template_key': 'signaling_tx_beam', 'count': 2}},
 'rx_beam_payload_config': {'service': {'template_key': 'service_rx_beam', 'count': 7},
                            'signaling': {'template_key': 'signaling_rx_beam', 'count': 2}},
 'is_active': True}



LEO_CONFIG_PACKAGES = [
    XW_POLAR_LEO_CONFIG,
    XW_TILTED_LEO_CONFIG,
]

GEO_CONFIG_PACKAGES = [
    REL_GEO_CONFIG,
    WB1_GEO_CONFIG,
    WB2_GEO_CONFIG,
]

# =============================================================================
# 7. Node type template configs
# =============================================================================

flying_terminal_type_configs = {'aircraft_type_a': {'terminal_count': 1,
                     'default_position': {'coordinate_type': 'llh',
                                          'longitude_deg': 116.0,
                                          'latitude_deg': 39.0,
                                          'altitude_m': 10000.0},
                     'default_velocity': {'vx_m_s': 0.0, 'vy_m_s': 0.0, 'vz_m_s': 0.0},
                     'default_attitude': {'yaw_deg': 0.0, 'pitch_deg': 0.0, 'roll_deg': 0.0},
                     'default_launch_azimuth_deg': 0.0,
                     'bandwidth_demand_map': {'service_uplink': {'required_rate_bps': 0.0,
                                                                 'modulation': None,
                                                                 'coding': None},
                                              'service_downlink': {'required_rate_bps': 0.0,
                                                                   'modulation': None,
                                                                   'coding': None},
                                              'signaling_uplink': {'required_rate_bps': 0.0,
                                                                   'modulation': None,
                                                                   'coding': None},
                                              'signaling_downlink': {'required_rate_bps': 0.0,
                                                                     'modulation': None,
                                                                     'coding': None}},
                     'tx_power_dbw': 0.0,
                     'max_eirp_dbw': 34.54,
                     'antenna_set_config_list': [{'tx_antenna_model_config': {'antenna_model_id': 'ant_ft_set_0',
                                                                              'antenna_type': 'terminal',
                                                                              'peak_gain_db': 34.54,
                                                                              'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                   'pitch_deg': 0.0,
                                                                                                   'roll_deg': 0.0},
                                                                              'pattern_params': {'array_rows': 30,
                                                                                                 'array_cols': 30,
                                                                                                 'element_max_gain_db': 5.0,
                                                                                                 'vertical_3db_beamwidth_deg': 80.0,
                                                                                                 'horizontal_3db_beamwidth_deg': 80.0,
                                                                                                 'max_pattern_attenuation_db': 30.0,
                                                                                                 'vertical_sidelobe_attenuation_db': 30.0}},
                                                  'rx_antenna_model_config': {'antenna_model_id': 'ant_ft_set_0',
                                                                              'antenna_type': 'terminal',
                                                                              'peak_gain_db': 34.54,
                                                                              'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                   'pitch_deg': 0.0,
                                                                                                   'roll_deg': 0.0},
                                                                              'pattern_params': {'array_rows': 30,
                                                                                                 'array_cols': 30,
                                                                                                 'element_max_gain_db': 5.0,
                                                                                                 'vertical_3db_beamwidth_deg': 80.0,
                                                                                                 'horizontal_3db_beamwidth_deg': 80.0,
                                                                                                 'max_pattern_attenuation_db': 30.0,
                                                                                                 'vertical_sidelobe_attenuation_db': 30.0}}},
                                                 {'tx_antenna_model_config': {'antenna_model_id': 'ant_ft_set_1',
                                                                              'antenna_type': 'terminal',
                                                                              'peak_gain_db': 32.0,
                                                                              'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                   'pitch_deg': 0.0,
                                                                                                   'roll_deg': 180.0},
                                                                              'pattern_params': {'array_rows': 24,
                                                                                                 'array_cols': 24,
                                                                                                 'element_max_gain_db': 5.0,
                                                                                                 'vertical_3db_beamwidth_deg': 85.0,
                                                                                                 'horizontal_3db_beamwidth_deg': 85.0,
                                                                                                 'max_pattern_attenuation_db': 30.0,
                                                                                                 'vertical_sidelobe_attenuation_db': 30.0}},
                                                  'rx_antenna_model_config': {'antenna_model_id': 'ant_ft_set_1',
                                                                              'antenna_type': 'terminal',
                                                                              'peak_gain_db': 32.0,
                                                                              'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                   'pitch_deg': 0.0,
                                                                                                   'roll_deg': 180.0},
                                                                              'pattern_params': {'array_rows': 24,
                                                                                                 'array_cols': 24,
                                                                                                 'element_max_gain_db': 5.0,
                                                                                                 'vertical_3db_beamwidth_deg': 85.0,
                                                                                                 'horizontal_3db_beamwidth_deg': 85.0,
                                                                                                 'max_pattern_attenuation_db': 30.0,
                                                                                                 'vertical_sidelobe_attenuation_db': 30.0}}}],
                     'noise_temperature_k': 290.0,
                     'max_g_over_t_db_per_k': 9.92,
                     'is_active': True}}

fixed_terminal_type_configs = {'ground_user_type_a': {'terminal_count': 1,
                        'default_position': {'coordinate_type': 'llh',
                                             'longitude_deg': -8.4,
                                             'latitude_deg': 40.9,
                                             'altitude_m': 50.0},
                        'default_attitude': {'yaw_deg': 0.0, 'pitch_deg': 0.0, 'roll_deg': 0.0},
                        'default_launch_azimuth_deg': 0.0,
                        'bandwidth_demand_map': {'service_uplink': {'required_rate_bps': 0.0,
                                                                    'modulation': None,
                                                                    'coding': None},
                                                 'service_downlink': {'required_rate_bps': 0.0,
                                                                      'modulation': None,
                                                                      'coding': None},
                                                 'signaling_uplink': {'required_rate_bps': 0.0,
                                                                      'modulation': None,
                                                                      'coding': None},
                                                 'signaling_downlink': {'required_rate_bps': 0.0,
                                                                        'modulation': None,
                                                                        'coding': None}},
                        'tx_power_dbw': 0.0,
                        'max_eirp_dbw': 34.54,
                        'antenna_set_config_list': [{'tx_antenna_model_config': {'antenna_model_id': 'ant_gt_set_0',
                                                                                 'antenna_type': 'terminal',
                                                                                 'peak_gain_db': 34.54,
                                                                                 'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                      'pitch_deg': 0.0,
                                                                                                      'roll_deg': 0.0},
                                                                                 'pattern_params': {'array_rows': 30,
                                                                                                    'array_cols': 30,
                                                                                                    'element_max_gain_db': 5.0,
                                                                                                    'vertical_3db_beamwidth_deg': 80.0,
                                                                                                    'horizontal_3db_beamwidth_deg': 80.0,
                                                                                                    'max_pattern_attenuation_db': 30.0,
                                                                                                    'vertical_sidelobe_attenuation_db': 30.0}},
                                                     'rx_antenna_model_config': {'antenna_model_id': 'ant_gt_set_0',
                                                                                 'antenna_type': 'terminal',
                                                                                 'peak_gain_db': 34.54,
                                                                                 'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                      'pitch_deg': 0.0,
                                                                                                      'roll_deg': 0.0},
                                                                                 'pattern_params': {'array_rows': 30,
                                                                                                    'array_cols': 30,
                                                                                                    'element_max_gain_db': 5.0,
                                                                                                    'vertical_3db_beamwidth_deg': 80.0,
                                                                                                    'horizontal_3db_beamwidth_deg': 80.0,
                                                                                                    'max_pattern_attenuation_db': 30.0,
                                                                                                    'vertical_sidelobe_attenuation_db': 30.0}}},
                                                    {'tx_antenna_model_config': {'antenna_model_id': 'ant_gt_set_1',
                                                                                 'antenna_type': 'terminal',
                                                                                 'peak_gain_db': 31.5,
                                                                                 'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                      'pitch_deg': 0.0,
                                                                                                      'roll_deg': 0.0},
                                                                                 'pattern_params': {'array_rows': 22,
                                                                                                    'array_cols': 22,
                                                                                                    'element_max_gain_db': 5.0,
                                                                                                    'vertical_3db_beamwidth_deg': 90.0,
                                                                                                    'horizontal_3db_beamwidth_deg': 90.0,
                                                                                                    'max_pattern_attenuation_db': 30.0,
                                                                                                    'vertical_sidelobe_attenuation_db': 30.0}},
                                                     'rx_antenna_model_config': {'antenna_model_id': 'ant_gt_set_1',
                                                                                 'antenna_type': 'terminal',
                                                                                 'peak_gain_db': 31.5,
                                                                                 'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                      'pitch_deg': 0.0,
                                                                                                      'roll_deg': 0.0},
                                                                                 'pattern_params': {'array_rows': 22,
                                                                                                    'array_cols': 22,
                                                                                                    'element_max_gain_db': 5.0,
                                                                                                    'vertical_3db_beamwidth_deg': 90.0,
                                                                                                    'horizontal_3db_beamwidth_deg': 90.0,
                                                                                                    'max_pattern_attenuation_db': 30.0,
                                                                                                    'vertical_sidelobe_attenuation_db': 30.0}}},
                                                    {'tx_antenna_model_config': {'antenna_model_id': 'ant_gt_set_2',
                                                                                 'antenna_type': 'terminal',
                                                                                 'peak_gain_db': 28.0,
                                                                                 'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                      'pitch_deg': 0.0,
                                                                                                      'roll_deg': 0.0},
                                                                                 'pattern_params': {'array_rows': 16,
                                                                                                    'array_cols': 16,
                                                                                                    'element_max_gain_db': 5.0,
                                                                                                    'vertical_3db_beamwidth_deg': 100.0,
                                                                                                    'horizontal_3db_beamwidth_deg': 100.0,
                                                                                                    'max_pattern_attenuation_db': 30.0,
                                                                                                    'vertical_sidelobe_attenuation_db': 30.0}},
                                                     'rx_antenna_model_config': {'antenna_model_id': 'ant_gt_set_2',
                                                                                 'antenna_type': 'terminal',
                                                                                 'peak_gain_db': 28.0,
                                                                                 'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                      'pitch_deg': 0.0,
                                                                                                      'roll_deg': 0.0},
                                                                                 'pattern_params': {'array_rows': 16,
                                                                                                    'array_cols': 16,
                                                                                                    'element_max_gain_db': 5.0,
                                                                                                    'vertical_3db_beamwidth_deg': 100.0,
                                                                                                    'horizontal_3db_beamwidth_deg': 100.0,
                                                                                                    'max_pattern_attenuation_db': 30.0,
                                                                                                    'vertical_sidelobe_attenuation_db': 30.0}}}],
                        'noise_temperature_k': 290.0,
                        'max_g_over_t_db_per_k': 9.92,
                        'is_active': True}}


# todo start: TTC 测控站仿真分析配置
TTC_STATION_DIRECT_BEAM_COUNT = 1
TTC_STATION_TERMINALS_PER_DIRECT_BEAM = 1

ttc_station_type_configs = {'ttc_station_type_a': {'station_count': 1,
                        'default_position': {'coordinate_type': 'llh',
                                             'longitude_deg': 0.0,
                                             'latitude_deg': 0.0,
                                             'altitude_m': 0.0},
                        'satellite_link_template': {'terminal_count': 1,
                                                    'default_position': {'coordinate_type': 'llh',
                                                                         'longitude_deg': -8.4,
                                                                         'latitude_deg': 40.9,
                                                                         'altitude_m': 50.0},
                                                    'default_attitude': {'yaw_deg': 0.0,
                                                                         'pitch_deg': 0.0,
                                                                         'roll_deg': 0.0},
                                                    'default_launch_azimuth_deg': 0.0,
                                                    'bandwidth_demand_map': {'service_uplink': {'required_rate_bps': 0.0,
                                                                                                'modulation': None,
                                                                                                'coding': None},
                                                                             'service_downlink': {'required_rate_bps': 0.0,
                                                                                                  'modulation': None,
                                                                                                  'coding': None},
                                                                             'signaling_uplink': {'required_rate_bps': 0.0,
                                                                                                  'modulation': None,
                                                                                                  'coding': None},
                                                                             'signaling_downlink': {'required_rate_bps': 0.0,
                                                                                                    'modulation': None,
                                                                                                    'coding': None}},
                                                    'tx_power_dbw': 0.0,
                                                    'max_eirp_dbw': 34.54,
                                                    'antenna_set_config_list': [{'tx_antenna_model_config': {'antenna_model_id': 'ant_gt_set_0',
                                                                                                             'antenna_type': 'terminal',
                                                                                                             'peak_gain_db': 34.54,
                                                                                                             'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                                                  'pitch_deg': 0.0,
                                                                                                                                  'roll_deg': 0.0},
                                                                                                             'pattern_params': {'array_rows': 30,
                                                                                                                                'array_cols': 30,
                                                                                                                                'element_max_gain_db': 5.0,
                                                                                                                                'vertical_3db_beamwidth_deg': 80.0,
                                                                                                                                'horizontal_3db_beamwidth_deg': 80.0,
                                                                                                                                'max_pattern_attenuation_db': 30.0,
                                                                                                                                'vertical_sidelobe_attenuation_db': 30.0}},
                                                                                 'rx_antenna_model_config': {'antenna_model_id': 'ant_gt_set_0',
                                                                                                             'antenna_type': 'terminal',
                                                                                                             'peak_gain_db': 34.54,
                                                                                                             'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                                                  'pitch_deg': 0.0,
                                                                                                                                  'roll_deg': 0.0},
                                                                                                             'pattern_params': {'array_rows': 30,
                                                                                                                                'array_cols': 30,
                                                                                                                                'element_max_gain_db': 5.0,
                                                                                                                                'vertical_3db_beamwidth_deg': 80.0,
                                                                                                                                'horizontal_3db_beamwidth_deg': 80.0,
                                                                                                                                'max_pattern_attenuation_db': 30.0,
                                                                                                                                'vertical_sidelobe_attenuation_db': 30.0}}},
                                                                                {'tx_antenna_model_config': {'antenna_model_id': 'ant_gt_set_1',
                                                                                                             'antenna_type': 'terminal',
                                                                                                             'peak_gain_db': 31.5,
                                                                                                             'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                                                  'pitch_deg': 0.0,
                                                                                                                                  'roll_deg': 0.0},
                                                                                                             'pattern_params': {'array_rows': 22,
                                                                                                                                'array_cols': 22,
                                                                                                                                'element_max_gain_db': 5.0,
                                                                                                                                'vertical_3db_beamwidth_deg': 90.0,
                                                                                                                                'horizontal_3db_beamwidth_deg': 90.0,
                                                                                                                                'max_pattern_attenuation_db': 30.0,
                                                                                                                                'vertical_sidelobe_attenuation_db': 30.0}},
                                                                                 'rx_antenna_model_config': {'antenna_model_id': 'ant_gt_set_1',
                                                                                                             'antenna_type': 'terminal',
                                                                                                             'peak_gain_db': 31.5,
                                                                                                             'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                                                  'pitch_deg': 0.0,
                                                                                                                                  'roll_deg': 0.0},
                                                                                                             'pattern_params': {'array_rows': 22,
                                                                                                                                'array_cols': 22,
                                                                                                                                'element_max_gain_db': 5.0,
                                                                                                                                'vertical_3db_beamwidth_deg': 90.0,
                                                                                                                                'horizontal_3db_beamwidth_deg': 90.0,
                                                                                                                                'max_pattern_attenuation_db': 30.0,
                                                                                                                                'vertical_sidelobe_attenuation_db': 30.0}}},
                                                                                {'tx_antenna_model_config': {'antenna_model_id': 'ant_gt_set_2',
                                                                                                             'antenna_type': 'terminal',
                                                                                                             'peak_gain_db': 28.0,
                                                                                                             'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                                                  'pitch_deg': 0.0,
                                                                                                                                  'roll_deg': 0.0},
                                                                                                             'pattern_params': {'array_rows': 16,
                                                                                                                                'array_cols': 16,
                                                                                                                                'element_max_gain_db': 5.0,
                                                                                                                                'vertical_3db_beamwidth_deg': 100.0,
                                                                                                                                'horizontal_3db_beamwidth_deg': 100.0,
                                                                                                                                'max_pattern_attenuation_db': 30.0,
                                                                                                                                'vertical_sidelobe_attenuation_db': 30.0}},
                                                                                 'rx_antenna_model_config': {'antenna_model_id': 'ant_gt_set_2',
                                                                                                             'antenna_type': 'terminal',
                                                                                                             'peak_gain_db': 28.0,
                                                                                                             'antenna_attitude': {'yaw_deg': 0.0,
                                                                                                                                  'pitch_deg': 0.0,
                                                                                                                                  'roll_deg': 0.0},
                                                                                                             'pattern_params': {'array_rows': 16,
                                                                                                                                'array_cols': 16,
                                                                                                                                'element_max_gain_db': 5.0,
                                                                                                                                'vertical_3db_beamwidth_deg': 100.0,
                                                                                                                                'horizontal_3db_beamwidth_deg': 100.0,
                                                                                                                                'max_pattern_attenuation_db': 30.0,
                                                                                                                                'vertical_sidelobe_attenuation_db': 30.0}}}],
                                                    'noise_temperature_k': 290.0,
                                                    'max_g_over_t_db_per_k': 9.92,
                                                    'is_active': True},
                        'tracked_flying_terminal_ids': [],
                        'fly_served_terminal_ids': [],
                        'air_link_config': {'direct_beam_count': 1,
                                            'terminals_per_direct_beam': 1,
                                            'calculate_snr': False},
                        'is_active': True}}
# todo end: TTC 测控站仿真分析配置


# 地面站口径半径 0.225 m 为初始模型参数，按各系统的 Tx/Rx 设备参数分别维护。
# 最大 EIRP（dBW）和最大 G/T（dB/K）直接配置，None 表示尚未给定。
XW_GROUND_STATION_CONFIG = {'system_id': 'XW',
 'station_count': 1,
 'default_position': {'coordinate_type': 'llh', 'longitude_deg': 113.0, 'latitude_deg': 23.0, 'altitude_m': 20.0},
 'default_attitude': {'yaw_deg': 0.0, 'pitch_deg': 0.0, 'roll_deg': 0.0},
 'tx_power_dbw': 20.0,
 'max_eirp_dbw': 1.0,
 'max_g_over_t_db_per_k': 1.0,
 'tx_antenna_model_config': {'antenna_model_id': 'ant_xw_ground_station_tx',
                             'antenna_type': 'ground_station',
                             'antenna_technology': 'parabolic',
                             'peak_gain_db': 34.54,
                             'pattern_params': {'aperture_radius_m': 8.844, 'max_pattern_attenuation_db': 30.0}},
 'rx_antenna_model_config': {'antenna_model_id': 'ant_xw_ground_station_rx',
                             'antenna_type': 'ground_station',
                             'antenna_technology': 'parabolic',
                             'peak_gain_db': 34.54,
                             'pattern_params': {'aperture_radius_m': 8.844, 'max_pattern_attenuation_db': 30.0}},
 'noise_temperature_k': 290.0,
 'is_active': True}

WB1_GROUND_STATION_CONFIG = {'system_id': 'WB1',
 'station_count': 1,
 'default_position': {'coordinate_type': 'llh', 'longitude_deg': 113.0, 'latitude_deg': 23.0, 'altitude_m': 20.0},
 'default_attitude': {'yaw_deg': 0.0, 'pitch_deg': 0.0, 'roll_deg': 0.0},
 'tx_power_dbw': 20.0,
 'max_eirp_dbw': 1.0,
 'max_g_over_t_db_per_k': 1.0,
 'tx_antenna_model_config': {'antenna_model_id': 'ant_wb1_ground_station_tx',
                             'antenna_type': 'ground_station',
                             'antenna_technology': 'parabolic',
                             'peak_gain_db': 34.54,
                             'pattern_params': {'aperture_radius_m': 8.844, 'max_pattern_attenuation_db': 30.0}},
 'rx_antenna_model_config': {'antenna_model_id': 'ant_wb1_ground_station_rx',
                             'antenna_type': 'ground_station',
                             'antenna_technology': 'parabolic',
                             'peak_gain_db': 34.54,
                             'pattern_params': {'aperture_radius_m': 8.844, 'max_pattern_attenuation_db': 30.0}},
 'noise_temperature_k': 290.0,
 'is_active': True}

WB2_GROUND_STATION_CONFIG = {'system_id': 'WB2',
 'station_count': 5,
 'default_position': {'coordinate_type': 'llh', 'longitude_deg': 113.0, 'latitude_deg': 23.0, 'altitude_m': 20.0},
 'default_attitude': {'yaw_deg': 0.0, 'pitch_deg': 0.0, 'roll_deg': 0.0},
 'tx_power_dbw': 20.0,
 'max_eirp_dbw': 39.0,
 'max_g_over_t_db_per_k': -1.0,
 'tx_antenna_model_config': {'antenna_model_id': 'ant_wb2_ground_station_tx',
                             'antenna_type': 'ground_station',
                             'antenna_technology': 'parabolic',
                             'peak_gain_db': 34.54,
                             'pattern_params': {'aperture_radius_m': 0.08422857142857143,
                                                'max_pattern_attenuation_db': 30.0}},
 'rx_antenna_model_config': {'antenna_model_id': 'ant_wb2_ground_station_rx',
                             'antenna_type': 'ground_station',
                             'antenna_technology': 'parabolic',
                             'peak_gain_db': 34.54,
                             'pattern_params': {'aperture_radius_m': 0.12634285714285715,
                                                'max_pattern_attenuation_db': 30.0}},
 'noise_temperature_k': 290.0,
 'is_active': True}

REL_GROUND_STATION_CONFIG = {'system_id': 'REL',
 'station_count': 5,
 'default_position': {'coordinate_type': 'llh', 'longitude_deg': 113.0, 'latitude_deg': 23.0, 'altitude_m': 20.0},
 'default_attitude': {'yaw_deg': 0.0, 'pitch_deg': 0.0, 'roll_deg': 0.0},
 'tx_power_dbw': 20.0,
 'max_eirp_dbw': 39.0,
 'max_g_over_t_db_per_k': -1.0,
 'tx_antenna_model_config': {'antenna_model_id': 'ant_rel_ground_station_tx',
                             'antenna_type': 'ground_station',
                             'antenna_technology': 'parabolic',
                             'peak_gain_db': 34.54,
                             'pattern_params': {'aperture_radius_m': 0.08422857142857143,
                                                'max_pattern_attenuation_db': 30.0}},
 'rx_antenna_model_config': {'antenna_model_id': 'ant_rel_ground_station_rx',
                             'antenna_type': 'ground_station',
                             'antenna_technology': 'parabolic',
                             'peak_gain_db': 34.54,
                             'pattern_params': {'aperture_radius_m': 0.12634285714285715,
                                                'max_pattern_attenuation_db': 30.0}},
 'noise_temperature_k': 290.0,
 'is_active': True}

GROUND_STATION_CONFIG_PACKAGES = [
    REL_GROUND_STATION_CONFIG,
    WB1_GROUND_STATION_CONFIG,
    WB2_GROUND_STATION_CONFIG,
    XW_GROUND_STATION_CONFIG,
]

# =============================================================================
# 8. 内部辅助函数（仅做配置展开，不构造对象）
# =============================================================================

def _clone_position(position_dict):
    return deepcopy(position_dict)


def _clone_velocity(velocity_dict):
    return deepcopy(velocity_dict)


def _clone_attitude(attitude_dict):
    return deepcopy(attitude_dict)


def _build_directional_beam_config_map(
    parent_satellite_id,
    beam_payload_config,
    beam_template_config_map,
    beam_id_label,
):
    """
    根据指定方向的波束载荷数量配置构造原始波束配置字典。

    输入参数：
        parent_satellite_id : str
            所属卫星 ID。
            数据格式示例："LEO_Polar_0_0"。

        beam_payload_config : dict
            按 beam 类型组织的载荷数量配置。
            数据格式示例：{"service": {"template_key": "service_tx_beam", "count": 4}}。

        beam_template_config_map : dict
            指定方向的波束模板字典。
            数据格式示例：tx_beam_template_configs。

        beam_id_label : str
            波束 ID 中用于表示方向的标签。
            数据格式示例："TxBeam" 或 "RxBeam"。

    输出参数：
        无。

    返回值：
        dict
            当前卫星的原始波束配置映射。
            数据格式示例：
            {
                "LEO_Polar_0_0_TxBeam_0": {
                    "beam_id": "LEO_Polar_0_0_TxBeam_0",
                    "parent_satellite_id": "LEO_Polar_0_0",
                    ...
                }
            }

    功能说明：
        - 当前返回值中的 value 仍然是原始配置字典，不是波束对象；
        - 后续由 scenario_helper.py 在初始化实体时构造 TransmitBeam 或 ReceiveBeam。

    实现思路：
        - 逐类读取 payload 中的模板 key 和数量；
        - 按方向标签生成唯一 beam_id；
        - 将 beam_id、parent_satellite_id、served_terminal_ids 和 is_active 写入模板副本。
    """
    directional_beam_id_map = {}
    beam_index = 0

    for _, payload_item in beam_payload_config.items():
        beam_template_key = payload_item["template_key"]
        beam_count = payload_item.get("count", 0)

        for _ in range(beam_count):
            template = deepcopy(beam_template_config_map[beam_template_key])
            beam_id = "{}_{}_{}".format(parent_satellite_id, beam_id_label, beam_index)

            template["beam_id"] = beam_id
            template["parent_satellite_id"] = parent_satellite_id
            template["served_terminal_ids"] = []
            template["is_active"] = template.get("is_active", True)

            directional_beam_id_map[beam_id] = template
            beam_index += 1

    return directional_beam_id_map


def _build_tx_beam_config_map(
    parent_satellite_id,
    tx_beam_payload_config,
    tx_beam_template_config_map,
):
    """
    输入参数：
        parent_satellite_id : str
            所属卫星 ID。
            数据格式示例："LEO_Polar_0_0"、"GEO_1_2"。

        tx_beam_payload_config : dict
            发射波束数量配置。
            数据格式示例：{"service": {"template_key": "service_tx_beam", "count": 4}}。

        tx_beam_template_config_map : dict
            当前配置包内的发射波束模板字典。
            数据格式示例：
            {
                "service_tx_beam": {...},
                "signaling_tx_beam": {...},
            }

    返回值：
        dict
            发射波束 ID 到原始配置字典的映射。
            数据格式示例：{"LEO_Polar_0_0_TxBeam_0": {"beam_type": "service"}}。

    功能和思路：
        基于当前配置包提供的发射波束模板与数量配置，生成单星 tx_beam_id_map。
    """
    return _build_directional_beam_config_map(
        parent_satellite_id=parent_satellite_id,
        beam_payload_config=tx_beam_payload_config,
        beam_template_config_map=tx_beam_template_config_map,
        beam_id_label="TxBeam",
    )


def _build_rx_beam_config_map(
    parent_satellite_id,
    rx_beam_payload_config,
    rx_beam_template_config_map,
):
    """
    输入参数：
        parent_satellite_id : str
            所属卫星 ID。
            数据格式示例："LEO_Polar_0_0"、"GEO_1_2"。

        rx_beam_payload_config : dict
            接收波束数量配置。
            数据格式示例：{"service": {"template_key": "service_rx_beam", "count": 4}}。

        rx_beam_template_config_map : dict
            当前配置包内的接收波束模板字典。
            数据格式示例：
            {
                "service_rx_beam": {...},
                "signaling_rx_beam": {...},
            }

    返回值：
        dict
            接收波束 ID 到原始配置字典的映射。
            数据格式示例：{"LEO_Polar_0_0_RxBeam_0": {"beam_type": "service"}}。

    功能和思路：
        基于当前配置包提供的接收波束模板与数量配置，生成单星 rx_beam_id_map。
    """
    return _build_directional_beam_config_map(
        parent_satellite_id=parent_satellite_id,
        beam_payload_config=rx_beam_payload_config,
        beam_template_config_map=rx_beam_template_config_map,
        beam_id_label="RxBeam",
    )


def _get_geo_system_digit(system_id):
    """
    输入参数：
        system_id : str
            GEO 所属系统代号。
            数据格式示例："REL"、"WB1"、"WB2"。

    返回值：
        str
            GEO 系统数字标识。
            数据格式示例："0"、"1"、"2"。

    功能和思路：
        将 GEO 系统代号映射为卫星命名中使用的数字。
    """
    geo_system_digit_map = {
        "REL": "0",
        "WB1": "1",
        "WB2": "2",
    }
    return geo_system_digit_map[system_id]


def _build_geo_satellite_id(system_id, local_idx):
    """
    输入参数：
        system_id : str
            GEO 所属系统代号。
            数据格式示例："REL"、"WB1"、"WB2"。

        local_idx : int
            当前系统内的卫星序号。
            数据格式示例：0、1、2。

    返回值：
        str
            GEO 卫星 ID。
            数据格式示例："GEO_0_0"、"GEO_1_2"。

    功能和思路：
        先将系统代号映射为数字，再按 GEO_系统数字_系统内序号 的规则生成卫星 ID。
    """
    return "GEO_{}_{}".format(_get_geo_system_digit(system_id), local_idx)


def _get_ground_station_system_digit(system_id):
    """
    输入参数：
        system_id : str
            地面站所属系统代号。
            数据格式示例："REL"、"WB1"、"WB2"、"XW"。

    返回值：
        str
            地面站系统数字标识。
            数据格式示例："0"、"1"、"2"、"3"。

    功能和实现思路：
        将地面站系统代号映射为 ID 命名中使用的数字编号。
        REL/WB1/WB2 沿用 GEO 卫星的 0/1/2 编号，XW 扩展为 3。
    """
    ground_station_system_digit_map = {
        "REL": "0",
        "WB1": "1",
        "WB2": "2",
        "XW": "3",
    }
    return ground_station_system_digit_map[system_id]


def _build_ground_station_id(system_id, local_idx):
    """
    输入参数：
        system_id : str
            地面站所属系统代号。
            数据格式示例："REL"、"WB1"、"WB2"、"XW"。

        local_idx : int
            当前系统内的地面站序号。
            数据格式示例：0、1、2。

    返回值：
        str
            地面站 ID。
            数据格式示例："GroundStation_0_0"、"GroundStation_3_12"。

    功能和实现思路：
        先将系统代号映射为数字编号，再按
        GroundStation_系统数字_系统内序号 的规则生成地面站 ID。
    """
    return "GroundStation_{}_{}".format(
        _get_ground_station_system_digit(system_id),
        local_idx,
    )

# =============================================================================
# 9. 对外构建函数：供 scenario_helper.py 读取
# =============================================================================

# 说明：
#     1. 这些函数统一返回“原始配置字典列表”；
#     2. 列表中的字段命名尽量对齐各实体类构造函数；
#     3. 但 antenna_set_config_list / tx_antenna_model_config / rx_antenna_model_config / tx_beam_id_map / rx_beam_id_map 中的 value 仍保持纯配置，
# #        不在 analysis_config.py 中完成对象实例化；
#     4. 真正的对象装配由 scenario_helper.py 在 initialize_xxx() 阶段完成。


def build_leo_satellite_configs():
    """
    输入参数：
        无。

    返回值：
        list
            LEO 卫星原始配置字典列表。
            数据格式示例：
            [
                {
                    "satellite_id": "LEO_Polar_0_0",
                    "system_id": "XW",
                    "leo_subtype": "Polar",
                    "tx_beam_id_map": {...},
                    "rx_beam_id_map": {...},
                }
            ]

    功能和思路：
        遍历 LEO_CONFIG_PACKAGES，按轨道面数量和每个轨道面的卫星数量展开全部 LEO 卫星配置。
    """
    leo_configs = []

    for package_cfg in LEO_CONFIG_PACKAGES:
        plane_count = package_cfg["plane_count"]
        sats_per_plane = package_cfg["sats_per_plane"]

        for plane_idx in range(plane_count):
            for sat_idx in range(sats_per_plane):
                satellite_id = "LEO_{}_{}_{}".format(
                    package_cfg["leo_subtype"],
                    plane_idx,
                    sat_idx,
                )

                cfg = {
                    "satellite_id": satellite_id,
                    "system_id": package_cfg["system_id"],
                    "leo_subtype": package_cfg["leo_subtype"],
                    "position": {
                        "coordinate_type": "llh",
                        "longitude_deg": 0.0,
                        "latitude_deg": 0.0,
                        "altitude_m": package_cfg["default_altitude_m"],
                    },
                    "velocity": _clone_velocity(package_cfg["default_velocity"]),
                    "current_time": 0,
                    "tx_beam_id_map": _build_tx_beam_config_map(
                        parent_satellite_id=satellite_id,
                        tx_beam_payload_config=package_cfg["tx_beam_payload_config"],
                        tx_beam_template_config_map=package_cfg["tx_beam_template_configs"],
                    ),
                    "rx_beam_id_map": _build_rx_beam_config_map(
                        parent_satellite_id=satellite_id,
                        rx_beam_payload_config=package_cfg["rx_beam_payload_config"],
                        rx_beam_template_config_map=package_cfg["rx_beam_template_configs"],
                    ),
                    "served_terminal_ids": [],
                    "is_active": package_cfg.get("is_active", True),
                }
                leo_configs.append(cfg)

    return leo_configs


def build_geo_satellite_configs():
    """
    输入参数：
        无。

    返回值：
        list
            GEO 卫星原始配置字典列表。
            数据格式示例：
            [
                {
                    "satellite_id": "GEO_1_2",
                    "system_id": "WB1",
                    "geo_subtype": "geo",
                    "tx_beam_id_map": {...},
                    "rx_beam_id_map": {...},
                }
            ]

    功能和思路：
        遍历 GEO_CONFIG_PACKAGES，按每个系统包内的 geo_count 展开全部 GEO 卫星配置，
        并按新的 GEO 命名规则生成 satellite_id。
    """
    geo_configs = []

    for package_cfg in GEO_CONFIG_PACKAGES:
        for local_idx in range(package_cfg["geo_count"]):
            satellite_id = _build_geo_satellite_id(
                system_id=package_cfg["system_id"],
                local_idx=local_idx,
            )

            cfg = {
                "satellite_id": satellite_id,
                "system_id": package_cfg["system_id"],
                "geo_subtype": package_cfg["geo_subtype"],
                "position": {
                    "coordinate_type": "llh",
                    "longitude_deg": package_cfg["default_longitude_deg"],
                    "latitude_deg": package_cfg["default_latitude_deg"],
                    "altitude_m": package_cfg["default_altitude_m"],
                },
                "velocity": _clone_velocity(package_cfg["default_velocity"]),
                "current_time": 0,
                "tx_beam_id_map": _build_tx_beam_config_map(
                    parent_satellite_id=satellite_id,
                    tx_beam_payload_config=package_cfg["tx_beam_payload_config"],
                    tx_beam_template_config_map=package_cfg["tx_beam_template_configs"],
                ),
                "rx_beam_id_map": _build_rx_beam_config_map(
                    parent_satellite_id=satellite_id,
                    rx_beam_payload_config=package_cfg["rx_beam_payload_config"],
                    rx_beam_template_config_map=package_cfg["rx_beam_template_configs"],
                ),
                "served_terminal_ids": [],
                "is_active": package_cfg.get("is_active", True),
            }
            geo_configs.append(cfg)

    return geo_configs




def build_flying_terminal_configs():
    """
    返回飞行终端原始配置列表。

    输入参数：
        无。

    返回值：
        list
            飞行终端原始配置字典列表。
            数据格式示例：
            [{"terminal_id": "Flying_Terminal_0", "antenna_set_config_list": [{...}, {...}, {...}]}]

    说明：
        antenna_set_config_list 保持为原始 dict 列表，
        不在 analysis_config.py 中构造 AntennaModel 对象。

    功能和实现思路：
        逐个展开飞行终端类型配置，为每个终端生成独立的 2 套天线配置副本。
    """
    terminal_configs = []
    global_index = 0

    for _, type_cfg in flying_terminal_type_configs.items():
        for _ in range(type_cfg["terminal_count"]):
            terminal_id = "Flying_Terminal_{}".format(global_index)
            global_index += 1

            cfg = {
                "terminal_id": terminal_id,
                "position": _clone_position(type_cfg["default_position"]),
                "velocity": _clone_velocity(type_cfg["default_velocity"]),
                "attitude": _clone_attitude(type_cfg["default_attitude"]),
                "launch_azimuth_deg": type_cfg.get("default_launch_azimuth_deg", 0.0),
                "current_time": 0,
                "bandwidth_demand_map": deepcopy(type_cfg["bandwidth_demand_map"]),
                "serving_satellite_id": None,
                "serving_downlink_tx_beam_id": None,
                "serving_uplink_rx_beam_id": None,
                "candidate_satellite_ids": [],
                "current_elevation_deg": None,
                "current_distance_m": None,
                "current_downlink_snr_db": None,
                "tx_power_dbw": type_cfg["tx_power_dbw"],
                "max_eirp_dbw": type_cfg["max_eirp_dbw"],
                "antenna_set_config_list": deepcopy(type_cfg["antenna_set_config_list"]),
                "noise_temperature_k": type_cfg["noise_temperature_k"],
                "max_g_over_t_db_per_k": type_cfg["max_g_over_t_db_per_k"],
                "is_active": type_cfg.get("is_active", True),
            }
            terminal_configs.append(cfg)

    return terminal_configs


def build_fixed_terminal_configs():
    """
    返回固定终端原始配置列表。

    输入参数：
        无。

    返回值：
        list
            固定终端原始配置字典列表。
            数据格式示例：
            [{"terminal_id": "Fixed_Terminal_0", "antenna_set_config_list": [{...}, {...}, {...}]}]

    功能和实现思路：
        逐个展开固定终端类型配置，为每个终端生成独立的 3 套天线配置副本。
    """
    terminal_configs = []
    global_index = 0

    for _, type_cfg in fixed_terminal_type_configs.items():
        for _ in range(type_cfg["terminal_count"]):
            terminal_id = "Fixed_Terminal_{}".format(global_index)
            global_index += 1

            cfg = {
                "terminal_id": terminal_id,
                "position": _clone_position(type_cfg["default_position"]),
                "attitude": _clone_attitude(type_cfg["default_attitude"]),
                "launch_azimuth_deg": 0.0,
                "current_time": 0,
                "bandwidth_demand_map": deepcopy(type_cfg["bandwidth_demand_map"]),
                "serving_satellite_id": None,
                "serving_downlink_tx_beam_id": None,
                "serving_uplink_rx_beam_id": None,
                "candidate_satellite_ids": [],
                "current_elevation_deg": None,
                "current_distance_m": None,
                "current_downlink_snr_db": None,
                "tx_power_dbw": type_cfg["tx_power_dbw"],
                "max_eirp_dbw": type_cfg["max_eirp_dbw"],
                "antenna_set_config_list": deepcopy(type_cfg["antenna_set_config_list"]),
                "noise_temperature_k": type_cfg["noise_temperature_k"],
                "max_g_over_t_db_per_k": type_cfg["max_g_over_t_db_per_k"],
                "is_active": type_cfg.get("is_active", True),
            }
            terminal_configs.append(cfg)

    return terminal_configs


# todo start: TTC 测控站 UI 数量映射目标与配置构建函数
def build_ttc_station_configs():
    """
    返回测控站原始配置列表。

    输入参数：
        无。

    返回值：
        list
            测控站原始配置字典列表。
            格式示例：
            [
                {
                    "station_id": "TTC_Station_0",
                    "position": {
                        "coordinate_type": "llh",
                        "longitude_deg": -162.0,
                        "latitude_deg": 70.0,
                        "altitude_m": 0.0,
                    },
                    "antenna_set_config_list": [{...}, {...}, {...}],
                    "air_link_config": {
                        "direct_beam_count": 1,
                        "terminals_per_direct_beam": 1,
                        "calculate_snr": False,
                    },
                }
            ]

    功能和实现思路：
        与固定终端配置构建方式一致，按照 station_count 展开测控站配置，
        生成 TTC_Station_{i} 编号和独立配置副本。station_count 是后续
        UI 映射器写入的目标字段；卫星链路参数复用固定终端模板；飞行
        终端直连链路当前配置为每站1个波束、每波束服务1个终端且不计算SNR。
    """
    station_configs = []
    global_index = 0

    for _, type_cfg in ttc_station_type_configs.items():
        satellite_template = type_cfg["satellite_link_template"]
        for _ in range(type_cfg["station_count"]):
            station_id = "TTC_Station_{}".format(global_index)
            cfg = {
                "station_id": station_id,
                "position": _clone_position(type_cfg["default_position"]),
                "attitude": _clone_attitude(satellite_template["default_attitude"]),
                "launch_azimuth_deg": satellite_template.get(
                    "default_launch_azimuth_deg",
                    0.0,
                ),
                "current_time": 0,
                "bandwidth_demand_map": deepcopy(
                    satellite_template["bandwidth_demand_map"]
                ),
                "serving_satellite_id": None,
                "serving_downlink_tx_beam_id": None,
                "serving_uplink_rx_beam_id": None,
                "serving_downlink_signaling_tx_beam_id": None,
                "serving_uplink_signaling_rx_beam_id": None,
                "candidate_satellite_ids": [],
                "current_elevation_deg": None,
                "current_distance_m": None,
                "current_downlink_snr_db": None,
                "tx_power_dbw": satellite_template["tx_power_dbw"],
                "max_eirp_dbw": satellite_template["max_eirp_dbw"],
                "antenna_set_config_list": deepcopy(
                    satellite_template["antenna_set_config_list"]
                ),
                "noise_temperature_k": satellite_template["noise_temperature_k"],
                "max_g_over_t_db_per_k": satellite_template[
                    "max_g_over_t_db_per_k"
                ],
                "tracked_flying_terminal_ids": list(
                    type_cfg["tracked_flying_terminal_ids"]
                ),
                "fly_served_terminal_ids": list(
                    type_cfg["fly_served_terminal_ids"]
                ),
                "air_link_config": deepcopy(type_cfg["air_link_config"]),
                "is_active": type_cfg.get("is_active", True),
            }
            station_configs.append(cfg)
            global_index += 1

    return station_configs
# todo end: TTC 测控站 UI 数量映射目标与配置构建函数


def build_ground_station_configs():
    """
    返回地面站原始配置列表。

    输入参数：
        无。

    返回值：
        list
            地面站原始配置字典列表。
            数据格式示例：
            [
                {
                    "station_id": "GroundStation_3_0",
                    "system_id": "XW",
                    "tx_antenna_model_config": {...},
                    "rx_antenna_model_config": {...},
                }
            ]

    功能和实现思路：
        遍历 GROUND_STATION_CONFIG_PACKAGES，按每个系统包内的 station_count 展开地面站配置。
        每个地面站 ID 按 GroundStation_系统数字_系统内序号 生成，并保留独立的系统级 Tx/Rx 天线配置副本。
    """
    station_configs = []

    for package_cfg in GROUND_STATION_CONFIG_PACKAGES:
        for local_idx in range(package_cfg["station_count"]):
            station_id = _build_ground_station_id(
                system_id=package_cfg["system_id"],
                local_idx=local_idx,
            )

            cfg = {
                "station_id": station_id,
                "system_id": package_cfg["system_id"],
                "position": _clone_position(package_cfg["default_position"]),
                "attitude": _clone_attitude(package_cfg["default_attitude"]),
                "tx_antenna_model_config": deepcopy(package_cfg["tx_antenna_model_config"]),
                "rx_antenna_model_config": deepcopy(package_cfg["rx_antenna_model_config"]),
                "tx_power_dbw": package_cfg["tx_power_dbw"],
                "noise_temperature_k": package_cfg["noise_temperature_k"],
                "max_eirp_dbw": package_cfg.get("max_eirp_dbw"),
                "max_g_over_t_db_per_k": package_cfg.get("max_g_over_t_db_per_k"),
                "current_time": 0,
                "is_active": package_cfg.get("is_active", True),
            }
            station_configs.append(cfg)

    return station_configs
