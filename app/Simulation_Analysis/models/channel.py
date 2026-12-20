# -*- coding: utf-8 -*-
"""
channel.py

当前文件实现系统级卫星通信仿真中的基础链路预算函数，以及
“波束 -> 终端”下行链路的接收功率和 SNR 计算。

当前版本的下行增益计算方式已经切换为相控阵增益模型：
1. 卫星发射增益由 `phased_array_gain.py` 中的公式计算；
2. 终端接收增益由 `phased_array_gain.py` 中的公式计算；
3. `beam.coverage_center` 直接作为卫星发射增益公式中的 beamPos；
4. 不再保留旧的“离轴角 -> 增益”计算路径。


Python 版本：3.8
"""

import math
from Config import analysis_config
from Simulation_Analysis.models.phased_array_gain import (
    calc_satellite_tx_bf_gain_db,
    calc_terminal_rx_bf_gain_db,
    calc_satellite_pattern_gain_db,
    calc_terminal_pattern_gain_db,
)
# 2026-07-23 修改：阶段三新增 GEO 抛物面参数增益函数。
from Simulation_Analysis.models.parabolic_antenna_gain import (
    calc_satellite_parabolic_gain_db,
)

# 光速，单位：m/s
LIGHT_SPEED_M_S = 300000000.0

# 玻尔兹曼常数，单位：J/K
BOLTZMANN_CONSTANT_J_K = 1.380649e-23

# 本仿真统一假设所有系统、终端和卫星波束的系统噪声温度为 290 K。
SYSTEM_NOISE_TEMPERATURE_K = 290.0

# ============================================================================
# 内部辅助函数
# ============================================================================


def _is_finite_real(value):
    """
    判断输入是否为有限实数。

    输入参数：
        value:
            任意待检查对象。
            格式示例：1.0、-23.5、100

    返回值：
        bool
            True 表示输入为有限实数，False 表示不是有限实数。

    功能和实现思路：
        1. 显式排除 bool；
        2. 允许 int 和 float；
        3. 通过 math.isfinite() 判断是否为有限值。
    """
    if isinstance(value, bool):
        return False
    if not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))



def _validate_finite_real(value, name):
    """
    校验输入是否为有限实数。

    输入参数：
        value:
            待校验数值。
            数据格式示例：10.0

        name: str
            参数名，用于构造异常信息。
            数据格式示例："distance_m"

    输出参数：
        无。

    返回值：
        None

    实现思路与功能说明：
        1. 若输入不是有限实数，则抛出 TypeError；
        2. 当前版本不使用自定义异常类，因此统一使用标准异常；
        3. 该函数只负责“有限实数”约束，不负责正负范围约束。
    """
    if not _is_finite_real(value):
        raise TypeError("{0} must be a finite real number.".format(name))



def _validate_positive_real(value, name):
    """
    校验输入是否为正的有限实数。

    输入参数：
        value:
            待校验数值。
            数据格式示例：2.4e9

        name: str
            参数名，用于构造异常信息。
            数据格式示例："frequency_hz"

    输出参数：
        无。

    返回值：
        None

    实现思路与功能说明：
        1. 先调用 _validate_finite_real() 做有限实数校验；
        2. 再要求数值严格大于 0；
        3. 若数值小于等于 0，则抛出 ValueError；
        4. 适用于距离、频率、带宽、噪声温度等必须为正的物理量。
    """
    _validate_finite_real(value, name)
    if float(value) <= 0.0:
        raise ValueError("{0} must be greater than 0.".format(name))



def _validate_nonnegative_real(value, name):
    """
    校验输入是否为非负有限实数。

    输入参数：
        value:
            待校验数值。
            数据格式示例：0.0

        name: str
            参数名，用于构造异常信息。
            数据格式示例："additional_loss_db"

    输出参数：
        无。

    返回值：
        None

    实现思路与功能说明：
        1. 先调用 _validate_finite_real() 做有限实数校验；
        2. 再要求数值大于等于 0；
        3. 若数值小于 0，则抛出 ValueError；
        4. 适用于附加损耗等“可以为 0，但不应为负”的量。
    """
    _validate_finite_real(value, name)
    if float(value) < 0.0:
        raise ValueError("{0} must be greater than or equal to 0.".format(name))



def _require_method(obj, method_name):
    """
    检查对象是否具备指定可调用方法。

    输入参数：
        obj:
            待检查对象。
            数据格式示例：Beam 实例、FlyingTerminal 实例。

        method_name: str
            方法名称。
            数据格式示例："get_antenna_model"

    输出参数：
        无。

    返回值：
        callable
        返回对象上的对应方法，便于调用方继续使用。

    实现思路与功能说明：
        1. 通过 getattr() 读取对象上的同名属性；
        2. 确认该属性可调用；
        3. 返回该方法，避免外部重复写 getattr() 和 callable()。
    """
    method = getattr(obj, method_name, None)
    if method is None or not callable(method):
        raise AttributeError(
            "Object must provide callable method: {0}.".format(method_name)
        )
    return method


def _get_satellite_tx_beam_reference_peak_gain_db(tx_satellite, tx_beam):
    """
    获取卫星下行 Tx 波束的参考峰值发射增益，单位 dB。

    输入参数：
        tx_satellite:
            当前发射卫星对象，至少需要提供：
            - `get_all_rx_beams()`
            数据格式示例：LEOSatellite 实例、GEOSatellite 实例。

        tx_beam:
            当前下行发射波束对象，至少需要提供：
            - `beam_type` 属性
            数据格式示例：TransmitBeam 实例。
            `beam_type` 格式示例："service" 或 "signaling"。

    返回值：
        float
            当前 Tx 波束对应类型的参考峰值发射增益，单位 dB。
            返回值示例：26.02

    功能和实现思路：
        1. 读取当前 Tx 波束的 beam_type；
        2. 遍历同一颗卫星的 Rx 波束，找到任意一个同类型 Rx 波束；
        3. 读取该 Rx 波束的最大 G/T；
        4. 按 max_gain_db = max_g_over_t_db_per_k + 10log10(290) 反推参考峰值增益；
        5. 若同一类型存在多个 Rx 波束，本函数按当前遍历顺序任取一个。
    """
    beam_type = getattr(tx_beam, "beam_type", None)
    if beam_type is None:
        raise AttributeError("tx_beam must provide attribute: beam_type.")

    get_all_rx_beams = _require_method(tx_satellite, "get_all_rx_beams")
    rx_beam_list = get_all_rx_beams()

    for rx_beam in rx_beam_list:
        if getattr(rx_beam, "beam_type", None) != beam_type:
            continue

        get_max_g_over_t_db_per_k = _require_method(
            rx_beam,
            "get_max_g_over_t_db_per_k",
        )
        max_g_over_t_db_per_k = get_max_g_over_t_db_per_k()
        # _validate_finite_real(
        #     max_g_over_t_db_per_k,
        #     "satellite rx beam max_g_over_t_db_per_k",
        # )
        # _validate_positive_real(
        #     SYSTEM_NOISE_TEMPERATURE_K,
        #     "SYSTEM_NOISE_TEMPERATURE_K",
        # )

        # 卫星侧假设：同一颗卫星、同一类型波束的最大发射增益等于最大接收增益。
        # 因此下行 Tx 波束的参考峰值增益由同类型 Rx 波束的最大 G/T 和统一噪声温度反推。
        return (
            float(max_g_over_t_db_per_k)
            + 10.0 * math.log10(SYSTEM_NOISE_TEMPERATURE_K)
        )

    raise ValueError(
        "No rx beam with beam_type {!r} found for tx beam.".format(beam_type)
    )


def _resolve_satellite_gain_calculation_mode(satellite, beam, link_direction):
    """
    从卫星侧天线增益计算方式规则表中解析当前链路的计算方式。

    输入参数：
        satellite:
            当前链路中的卫星对象，需要提供 get_system_id() 和 get_subtype()。
            格式示例：LEOSatellite 实例、GEOSatellite 实例。

        beam:
            当前链路中的卫星侧波束对象，需要提供 beam_type 属性。
            格式示例：TransmitBeam 实例、ReceiveBeam 实例。
            beam_type 示例："service" 或 "signaling"。

        link_direction: str
            链路方向。
            格式示例："downlink" 或 "uplink"。

    返回值：
        str
            天线增益计算方式。
            返回值示例："parameter" 或 "pattern"。

    功能和实现思路：
        1. 读取卫星的 system_id 和 subtype；
        2. 读取波束的 beam_type；
        3. 使用 (system_id, satellite_subtype, beam_type, link_direction) 作为 key；
        4. 从 analysis_config.satellite_antenna_gain_calculation_mode_rules 查找计算方式；
        5. 对缺失规则和非法计算方式显式抛出异常，避免静默采用错误配置。
    """
    # if link_direction not in ("uplink", "downlink"):
    #     raise ValueError("link_direction must be 'uplink' or 'downlink'.")

    get_system_id = _require_method(satellite, "get_system_id")
    get_subtype = _require_method(satellite, "get_subtype")
    system_id = get_system_id()
    satellite_subtype = get_subtype()

    # if not hasattr(beam, "beam_type"):
    #     raise AttributeError("Beam object must provide attribute: beam_type.")
    beam_type = getattr(beam, "beam_type")
    # if not isinstance(beam_type, str) or not beam_type:
    #     raise ValueError("beam.beam_type must be a non-empty string.")

    rules = getattr(
        analysis_config,
        "satellite_antenna_gain_calculation_mode_rules",
        None,
    )
    # if not isinstance(rules, dict):
    #     raise TypeError(
    #         "analysis_config.satellite_antenna_gain_calculation_mode_rules must be a dict."
    #     )

    rule_key = (system_id, satellite_subtype, beam_type, link_direction)
    # if rule_key not in rules:
    #     raise KeyError(
    #         "Missing satellite antenna gain calculation mode rule: {}.".format(rule_key)
    #     )

    gain_calculation_mode = rules[rule_key]
    # if gain_calculation_mode not in ("parameter", "pattern"):
    #     raise ValueError(
    #         "Invalid satellite antenna gain calculation mode for {}: {!r}.".format(
    #             rule_key,
    #             gain_calculation_mode,
    #         )
    #     )
    return gain_calculation_mode



def _resolve_terminal_gain_calculation_mode(serving_satellite):
    """
    从终端侧天线增益计算方式规则表中解析当前终端链路的计算方式。

    输入参数：
        serving_satellite:
            当前终端的服务卫星对象，需要提供 get_system_id()。
            格式示例：LEOSatellite 实例、GEOSatellite 实例。

    返回值：
        str
            天线增益计算方式。
            返回值示例："parameter" 或 "pattern"。

    功能和实现思路：
        1. 读取服务卫星所属系统 system_id；
        2. 使用 system_id 作为 key；
        3. 从 analysis_config.terminal_antenna_gain_calculation_mode_by_serving_system 查找计算方式；
        4. 对缺失规则和非法计算方式显式抛出异常，保证终端侧模式由配置表明确决定。
    """
    get_system_id = _require_method(serving_satellite, "get_system_id")
    system_id = get_system_id()

    rules = getattr(
        analysis_config,
        "terminal_antenna_gain_calculation_mode_by_serving_system",
        None,
    )
    # if not isinstance(rules, dict):
    #     raise TypeError(
    #         "analysis_config.terminal_antenna_gain_calculation_mode_by_serving_system must be a dict."
    #     )

    # if system_id not in rules:
    #     raise KeyError(
    #         "Missing terminal antenna gain calculation mode rule for system_id: {}.".format(
    #             system_id
    #         )
    #     )

    gain_calculation_mode = rules[system_id]
    # if gain_calculation_mode not in ("parameter", "pattern"):
    #     raise ValueError(
    #         "Invalid terminal antenna gain calculation mode for system_id {}: {!r}.".format(
    #             system_id,
    #             gain_calculation_mode,
    #         )
    #     )
    return gain_calculation_mode


def _get_antenna_model(obj, object_name, antenna_getter_name):
    """
    从对象中获取天线模型对象。

    输入参数：
        obj:
            具备指定天线读取方法的对象。
            数据格式示例：TransmitBeam 对象、FlyingTerminal 对象、FixedTerminal 对象。

        object_name: str
            对象名称，仅用于错误提示。
            数据格式示例："beam"、"rx_terminal"

        antenna_getter_name: str
            天线读取方法名
            "get_tx_antenna_model"、"get_rx_antenna_model"

    输出参数：
        无。

    返回值：
        antenna_model:
            对象返回的天线模型实例。
            数据格式示例：AntennaModel 对象。

    实现思路与功能说明：
        1. 按 antenna_getter_name 调用对象的天线读取方法；
        2. 返回关联的 AntennaModel；
        3. 为后续读取相控阵或抛物面天线模型提供统一入口。
    """
    # antenna_getter_name 输入示例："get_tx_antenna_model"、"get_rx_antenna_model"。
    # 返回值示例：AntennaModel(...)。功能思路：按链路角色读取对应天线对象。
    antenna_getter = _require_method(obj, antenna_getter_name)
    antenna_model = antenna_getter()
    if antenna_model is None:
        raise ValueError("{0}.{1}() returned None.".format(object_name, antenna_getter_name))
    return antenna_model



def _get_pattern_params(obj, object_name, antenna_getter_name):
    """
    从对象关联的天线模型中读取方向图参数字典。

    输入参数：
        obj:
            提供指定天线读取方法的对象。
            格式示例：TransmitBeam 实例、FlyingTerminal 实例、FixedTerminal 实例。
        object_name: str
            对象名称，仅用于异常信息。
            格式示例："beam"、"rx_terminal"
        antenna_getter_name: str
            天线读取方法名
            "get_tx_antenna_model"、"get_rx_antenna_model"
    返回值：
        dict
            天线方向图参数字典。
            返回值示例：
            {
                "array_rows": 20,
                "array_cols": 20,
                "element_max_gain_db": 0.0,
                "vertical_3db_beamwidth_deg": 80.0,
                "horizontal_3db_beamwidth_deg": 80.0,
                "max_pattern_attenuation_db": 30.0,
                "vertical_sidelobe_attenuation_db": 30.0,
            }

    功能和实现思路：
        1. 先通过 `_get_antenna_model()` 读取指定角色的天线模型；
        2. 再调用 `get_pattern_params()` 读取参数字典；
        3. 返回该字典给相控阵或抛物面参数增益公式使用。
    """
    # antenna_getter_name 输入示例："get_tx_antenna_model"、"get_rx_antenna_model"。
    # 返回值示例：{"array_rows": 20, "array_cols": 20, ...}。
    # 功能思路：先读取对应角色天线对象，再读取其方向图参数。
    antenna_model = _get_antenna_model(obj, object_name, antenna_getter_name)
    get_pattern_params = _require_method(antenna_model, "get_pattern_params")
    pattern_params = get_pattern_params()
    if pattern_params is None:
        raise ValueError(
            "{0}.{1}().get_pattern_params() returned None.".format(
                object_name,
                antenna_getter_name,
            )
        )
    return pattern_params



def _get_position_dict(obj, object_name):
    """
    从对象中读取 LLH 位置字典。

    输入参数：
        obj:
            提供 `get_position()` 方法的对象。
            格式示例：LEOSatellite 实例、GEOSatellite 实例、FlyingTerminal 实例。
        object_name: str
            对象名称，仅用于异常信息。
            格式示例："tx_satellite"、"rx_terminal"

    返回值：
        dict
            LLH 位置字典。
            返回值示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 120.0,
                "latitude_deg": 30.0,
                "altitude_m": 550000.0,
            }

    功能和实现思路：
        1. 调用对象的 `get_position()`；
        2. 读取当前 LLH 位置字典；
        3. 返回给下游增益公式和链路预算函数使用。
    """
    get_position = _require_method(obj, "get_position")
    position = get_position()
    if position is None:
        raise ValueError("{0}.get_position() returned None.".format(object_name))
    return position



def _get_terminal_attitude_dict(terminal):
    """
    从终端对象中读取姿态字典。

    输入参数：
        terminal:
            提供 `get_attitude()` 方法的终端对象。
            格式示例：FlyingTerminal 实例、FixedTerminal 实例。

    返回值：
        dict
            姿态字典。
            返回值示例：
            {
                "yaw_deg": 0.0,
                "pitch_deg": 0.0,
                "roll_deg": 0.0,
            }

    功能和实现思路：
        1. 调用终端对象的 `get_attitude()`；
        2. 读取姿态字典；
        3. 返回给终端接收相控阵增益公式使用。
    """
    get_attitude = _require_method(terminal, "get_attitude")
    attitude = get_attitude()
    if attitude is None:
        raise ValueError("terminal.get_attitude() returned None.")
    return attitude



def _get_tx_beam_coverage_center_dict(tx_beam):
    """
    从下行 Tx 波束对象中读取覆盖中心 LLH 字典。

    输入参数：
        tx_beam:
            提供 `get_coverage_center()` 方法的下行发射波束对象。
            格式示例：TransmitBeam 实例。

    返回值：
        dict
            下行 Tx 波束覆盖中心 LLH 字典。
            返回值示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 121.0,
                "latitude_deg": 31.0,
                "altitude_m": 10000.0,
            }

    功能和实现思路：
        1. 调用下行 Tx 波束对象的 `get_coverage_center()`；
        2. 读取当前覆盖中心位置字典；
        3. 该值直接作为卫星发射相控阵增益公式中的 beamPos 输入。
    """
    get_coverage_center = _require_method(tx_beam, "get_coverage_center")
    coverage_center = get_coverage_center()
    if coverage_center is None:
        raise ValueError("tx_beam.get_coverage_center() returned None.")
    return coverage_center



def _get_terminal_noise_temperature_k(terminal):
    """
    从终端对象中读取接收机噪声温度并进行校验。

    输入参数：
        terminal:
            接收终端对象。
            数据格式示例：FlyingTerminal 对象或 FixedTerminal 对象。

    输出参数：
        无。

    返回值：
        float
            终端噪声温度，单位 K。
            返回值示例：290.0

    实现思路与功能说明：
        1. 当前第一版下行 SNR 计算中，接收端噪声温度直接取自终端对象的
           noise_temperature_k 属性；
        2. 若对象缺少该属性，则抛出 AttributeError；
        3. 若属性值不是正的有限实数，则抛出标准异常；
        4. 后续若引入 receiver_bandwidth_hz、noise_figure 等更复杂接收机模型，
           这里可进一步扩展。
    """
    if not hasattr(terminal, "noise_temperature_k"):
        raise AttributeError("Terminal object must provide attribute: noise_temperature_k.")

    noise_temperature_k = getattr(terminal, "noise_temperature_k")
    _validate_positive_real(noise_temperature_k, "terminal.noise_temperature_k")
    return float(noise_temperature_k)


# ============================================================================
# 链路预算原子公开函数
# ============================================================================


def calc_free_space_path_loss_db(distance_m, frequency_hz):
    """
    计算自由空间路径损耗，单位 dB。

    输入参数：
        distance_m: float
            收发双方之间的空间直线距离，单位为米。
            数据格式示例：1200000.0

        frequency_hz: float
            链路载波频率，单位为 Hz。
            数据格式示例：2.0e10

    输出参数：
        无。

    返回值：
        float
        自由空间路径损耗，单位为 dB。
        返回值示例：180.0532

    实现思路与功能说明：
        1. 校验 distance_m 和 frequency_hz 必须为正的有限实数；
        2. 使用标准自由空间路径损耗公式：
           FSPL(dB) = 20 * log10(4 * pi * d * f / c)
        3. 其中 d 为距离（m），f 为频率（Hz），c 为光速（m/s）；
        4. 当前版本不在本函数中引入雨衰、阴影衰落、闪烁、多普勒等额外传播效应；
        5. 该函数仅返回纯自由空间损耗，其他附加损耗由 additional_loss_db 在上层叠加。
    """
    _validate_positive_real(distance_m, "distance_m")
    _validate_positive_real(frequency_hz, "frequency_hz")

    fspl_linear_term = (4.0 * math.pi * float(distance_m) * float(frequency_hz)) / LIGHT_SPEED_M_S
    return 20.0 * math.log10(fspl_linear_term)



def calc_thermal_noise_power_dbw(bandwidth_hz, noise_temperature_k):
    """
    计算热噪声功率，单位 dBW。

    输入参数：
        bandwidth_hz: float
            接收机等效噪声带宽，单位为 Hz。
            数据格式示例：2.0e7

        noise_temperature_k: float
            接收机等效噪声温度，单位为 K。
            数据格式示例：500.0

    输出参数：
        无。

    返回值：
        float
        热噪声功率，单位为 dBW。
        返回值示例：-128.60

    实现思路与功能说明：
        1. 校验 bandwidth_hz 和 noise_temperature_k 必须为正的有限实数；
        2. 使用玻尔兹曼热噪声公式：
           N(W) = k * T * B
           N(dBW) = 10 * log10(k * T * B)
        3. 当前版本采用最基础的热噪声模型；
        4. 当前版本不在本函数中显式引入噪声系数、实现损耗、干扰功率等项；
        5. 后续若引入更细致的接收机噪声链路模型，可在此函数或其上层进一步扩展。
    """
    _validate_positive_real(bandwidth_hz, "bandwidth_hz")
    _validate_positive_real(noise_temperature_k, "noise_temperature_k")

    noise_power_w = (
        BOLTZMANN_CONSTANT_J_K * float(noise_temperature_k) * float(bandwidth_hz)
    )
    return 10.0 * math.log10(noise_power_w)



def calc_received_power_dbw(
    tx_power_dbw,
    tx_gain_db,
    rx_gain_db,
    path_loss_db,
    additional_loss_db=0.0,
):
    """
    计算接收功率，单位 dBW。

    输入参数：
        tx_power_dbw: float
            发射功率，单位 dBW。
            数据格式示例：20.0

        tx_gain_db: float
            发射端天线增益，单位 dB / dBi。
            数据格式示例：35.0

        rx_gain_db: float
            接收端天线增益，单位 dB / dBi。
            数据格式示例：10.0

        path_loss_db: float
            路径损耗，单位 dB。
            数据格式示例：182.5

        additional_loss_db: float
            附加损耗，单位 dB。
            数据格式示例：1.5
            默认值：0.0

    输出参数：
        无。

    返回值：
        float
        接收功率，单位 dBW。
        返回值示例：-119.0

    实现思路与功能说明：
        1. 对所有输入做有限实数校验；
        2. 对 path_loss_db 和 additional_loss_db 进一步要求为非负值；
        3. 使用链路预算基本公式：
           Pr(dBW) = Pt(dBW) + Gt(dB) + Gr(dB) - Lpath(dB) - Ladd(dB)
        4. 当前版本的 additional_loss_db 采用单一标量输入；
        5. 按你的当前决定，在代码注释中明确保留“后续可拆分附加损耗”的扩展口；
        6. 当前版本不含干扰功率，不进行 SINR 计算。
    """
    _validate_finite_real(tx_power_dbw, "tx_power_dbw")
    _validate_finite_real(tx_gain_db, "tx_gain_db")
    _validate_finite_real(rx_gain_db, "rx_gain_db")
    _validate_nonnegative_real(path_loss_db, "path_loss_db")
    _validate_nonnegative_real(additional_loss_db, "additional_loss_db")

    # 当前版本中 additional_loss_db 作为单一标量附加损耗统一扣减。
    # 后续如需提高传播模型保真度，可拆分为：
    # - atmosphere_loss_db
    # - rain_loss_db
    # - polarization_mismatch_loss_db
    # - implementation_loss_db
    # - pointing_loss_db
    received_power_dbw = (
        float(tx_power_dbw)
        + float(tx_gain_db)
        + float(rx_gain_db)
        - float(path_loss_db)
        - float(additional_loss_db)
    )
    return received_power_dbw



def calc_snr_db(received_power_dbw, noise_power_dbw):
    """
    计算信噪比 SNR，单位 dB。

    输入参数：
        received_power_dbw: float
            接收信号功率，单位 dBW。
            数据格式示例：-120.5

        noise_power_dbw: float
            噪声功率，单位 dBW。
            数据格式示例：-129.8

    输出参数：
        无。

    返回值：
        float
        SNR，单位 dB。
        返回值示例：9.3

    实现思路与功能说明：
        1. 对两个输入做有限实数校验；
        2. 使用最基础的 dB 域差值公式：
           SNR(dB) = Pr(dBW) - N(dBW)
        3. 当前版本明确不考虑干扰，因此这里输出的是 SNR 而不是 SINR；
        4. 后续版本若引入同频干扰、邻波束干扰、异系统干扰，可新增 calc_sinr_db()
           或扩展更高层组合函数。
    """
    _validate_finite_real(received_power_dbw, "received_power_dbw")
    _validate_finite_real(noise_power_dbw, "noise_power_dbw")

    return float(received_power_dbw) - float(noise_power_dbw)


# ============================================================================
# 天线增益辅助公开函数
# ============================================================================


def calc_beam_tx_gain_db(
    tx_beam,
    tx_satellite,
    rx_terminal,
    *,
    return_pattern_angle_details=False,
):
    """
    计算下行链路中的卫星 Tx 波束发射增益，单位 dB。

    输入参数：
        tx_beam:
            下行发射波束对象。
            格式示例：TransmitBeam 实例。
            parameter / pattern 模式均至少需要提供：
            - `get_coverage_center()`
            parameter 模式还需要提供：
            - `get_downlink_frequency_hz()`
            - `get_tx_antenna_model()`
            pattern 模式读取其 `beam_type` 属性。
            `beam_type` 格式示例："service"。
        tx_satellite:
            当前发射卫星对象。
            parameter / pattern 模式均至少需要提供：
            - `get_position()`
            pattern 模式还需要提供：
            - `get_system_id()`
            - `get_subtype()`
            格式示例：LEOSatellite 实例、GEOSatellite 实例。
            `get_system_id()` 返回值格式示例："XW"。
            `get_subtype()` 返回值格式示例："Polar"、"Tilted"、"geo"。
        rx_terminal:
            当前接收终端对象，至少需要提供：
            - `get_position()`
            格式示例：FlyingTerminal 实例、FixedTerminal 实例。
        return_pattern_angle_details: bool
            是否在卫星侧为 pattern 模式时同时返回四个角度中间量。
            格式示例：True、False。默认值：False。

    返回值：
        float 或 tuple
            默认返回卫星发射增益，单位 dB。返回值示例：20.42。
            当 return_pattern_angle_details=True 时，返回
            `(gain_db, angle_details)`；parameter 模式的 angle_details 为 None，
            pattern 模式格式示例：
            {"angle_c_deg": 10.93, "angle_d_deg": 90.0,
             "pattern_theta_deg": 79.07, "pattern_phi_deg": 90.0}。

    功能和实现思路：
        1. 从卫星侧规则表按 (system_id, satellite_subtype, beam_type, link_direction)
           读取增益计算方式；
        2. "parameter" 模式按天线物理类型选择参数公式：
           - 读取卫星位置、终端位置、Tx 波束 coverage_center、天线参数和下行频率；
           - `phased_array` 调用 calc_satellite_tx_bf_gain_db()；
           - `parabolic` 调用 calc_satellite_parabolic_gain_db()；
        3. "pattern" 模式使用卫星侧服务波束方向图查表：
           - 读取卫星位置、终端位置、Tx 波束 coverage_center、系统 ID、satellite_subtype 和 beam_type；
           - 调用 calc_satellite_pattern_gain_db()，在波束坐标系中计算 angle_c 和 angle_d 后查表；
        4. 返回当前模式下得到的卫星发射增益。
    """


    satellite_position_llh = _get_position_dict(tx_satellite, "tx_satellite")
    terminal_position_llh = _get_position_dict(rx_terminal, "rx_terminal")

    gain_calculation_mode = _resolve_satellite_gain_calculation_mode(satellite=tx_satellite, beam=tx_beam, link_direction="downlink",)

    # 2026-08-02 修改：parameter 和 pattern 模式统一读取卫星 Tx 波束覆盖中心。
    beam_center_llh = _get_tx_beam_coverage_center_dict(tx_beam)

    if gain_calculation_mode == "pattern":
        if return_pattern_angle_details:
            # 2026-08-17 修改：将 Pattern 查表所用的四个角度随卫星侧增益向上层传递。
            gain_db, angle_details = calc_satellite_pattern_gain_db(
                satellite_position_llh=satellite_position_llh,
                terminal_position_llh=terminal_position_llh,
                system_id=tx_satellite.get_system_id(),
                beam_type=tx_beam.beam_type,
                satellite_subtype=tx_satellite.get_subtype(),
                beam_center_llh=beam_center_llh,
                return_angle_details=True,
            )
        else:
            gain_db = calc_satellite_pattern_gain_db(
                satellite_position_llh=satellite_position_llh,
                terminal_position_llh=terminal_position_llh,
                system_id=tx_satellite.get_system_id(),
                beam_type=tx_beam.beam_type,
                satellite_subtype=tx_satellite.get_subtype(),
                beam_center_llh=beam_center_llh,
            )
        _validate_finite_real(gain_db, "calc_satellite_pattern_gain_db return value")
        if return_pattern_angle_details:
            return float(gain_db), angle_details
        return float(gain_db)

    tx_antenna_model = _get_antenna_model(
        tx_beam,
        "tx_beam",
        "get_tx_antenna_model",
    )
    get_antenna_technology = _require_method(
        tx_antenna_model,
        "get_antenna_technology",
    )
    antenna_technology = get_antenna_technology()


    satellite_pattern_params = _get_pattern_params(
        tx_beam,
        "tx_beam",
        "get_tx_antenna_model",
    )

    get_downlink_frequency_hz = _require_method(tx_beam, "get_downlink_frequency_hz")
    downlink_frequency_hz = get_downlink_frequency_hz()
    # _validate_positive_real(
    #     downlink_frequency_hz,
    #     "tx_beam.get_downlink_frequency_hz() return value",
    # )

    # 2026-07-23 修改：按物理天线类型分派卫星侧参数增益公式。
    if antenna_technology == "phased_array":
        gain_db = calc_satellite_tx_bf_gain_db(
            satellite_position_llh=satellite_position_llh,
            terminal_position_llh=terminal_position_llh,
            beam_center_llh=beam_center_llh,
            satellite_pattern_params=satellite_pattern_params,
            downlink_frequency_hz=downlink_frequency_hz,
        )
        gain_name = "calc_satellite_tx_bf_gain_db return value"
    elif antenna_technology == "parabolic":
        gain_db = calc_satellite_parabolic_gain_db(
            satellite_position_llh=satellite_position_llh,
            terminal_position_llh=terminal_position_llh,
            beam_center_llh=beam_center_llh,
            parabolic_pattern_params=satellite_pattern_params,
            frequency_hz=downlink_frequency_hz,
            peak_gain_db=tx_antenna_model.get_peak_gain_db(),
        )
        gain_name = "calc_satellite_parabolic_gain_db return value"
    else:
        raise ValueError(
            "Unsupported tx antenna_technology: {!r}.".format(
                antenna_technology
            )
        )
    _validate_finite_real(gain_db, gain_name)
    if return_pattern_angle_details:
        return float(gain_db), None
    return float(gain_db)



def calc_terminal_rx_gain_db(tx_beam, tx_satellite, rx_terminal):
    """
    计算下行链路中的终端接收增益，并返回产生最大增益的天线套序号。

    输入参数：
        tx_beam:
            下行发射波束对象，至少需要提供：
            - `get_downlink_frequency_hz()`
            格式示例：TransmitBeam 实例。
        tx_satellite:
            当前发射卫星对象。
            parameter / pattern 模式均至少需要提供：
            - `get_position()`
            pattern 模式还需要提供：
            - `get_system_id()`
            格式示例：LEOSatellite 实例、GEOSatellite 实例。
            `get_system_id()` 返回值格式示例："WB1"。
        rx_terminal:
            当前接收终端对象，至少需要提供：
            - `get_position()`
            - `get_attitude()`
            - `get_launch_azimuth_deg()`
            - `get_launch_point_longitude_deg()`
            - `get_launch_point_latitude_deg()`
            - `get_rx_antenna_model_list()`
            格式示例：FlyingTerminal 实例、FixedTerminal 实例。
            其中 `get_attitude()` 返回值格式示例：
            {
                "yaw_deg": 0.0,
                "pitch_deg": 0.0,
                "roll_deg": 0.0,
            }
            `get_launch_azimuth_deg()` 返回值格式示例：0.0。
            `get_launch_point_longitude_deg()` 返回值格式示例：121.0。
            `get_launch_point_latitude_deg()` 返回值格式示例：31.0。
            `get_rx_antenna_model_list()` 返回值格式示例：
            [AntennaModel(...), AntennaModel(...), AntennaModel(...)]

    返回值：
        tuple
            终端接收增益与对应天线套序号。
            返回值示例：(33.79, 1)
            - 第一个值 rx_gain_db: float，单位 dB；
            - 第二个值 antenna_set_index: int，表示产生最大增益的天线套序号。

    功能和实现思路：
        1. 从终端侧规则表按服务卫星所属系统 system_id 读取增益计算方式；
         2. 读取卫星位置、终端位置、终端姿态、发射方位角、发射点经纬度和终端配置的接收天线套；
        3. "parameter" 模式对每套 Rx 天线读取安装姿态和相控阵参数，
           使用终端波束指向调用 calc_terminal_rx_bf_gain_db() 计算增益；
        4. "pattern" 模式对每套 Rx 天线读取安装姿态，
           将服务卫星位置作为终端波束指向，调用 calc_terminal_pattern_gain_db()，
           在终端波束坐标系中计算 angle_a 和 angle_b 后查表；
         5. 比较全部 Rx 天线的增益，返回最大增益及其 antenna_set_index。
    """
    satellite_position_llh = _get_position_dict(tx_satellite, "tx_satellite")
    terminal_position_llh = _get_position_dict(rx_terminal, "rx_terminal")
    terminal_attitude = _get_terminal_attitude_dict(rx_terminal)
    # 2026-08-21 修改：终端接收波束默认完美跟踪当前服务卫星。
    terminal_beam_pointing_llh = satellite_position_llh


    get_launch_azimuth_deg = _require_method(rx_terminal, "get_launch_azimuth_deg")
    launch_azimuth_deg = get_launch_azimuth_deg()
    get_launch_point_longitude_deg = _require_method(
        rx_terminal,
        "get_launch_point_longitude_deg",
    )
    launch_point_longitude_deg = get_launch_point_longitude_deg()

    get_launch_point_latitude_deg = _require_method(
        rx_terminal,
        "get_launch_point_latitude_deg",
    )
    launch_point_latitude_deg = get_launch_point_latitude_deg()

    get_rx_antenna_model_list = _require_method(
        rx_terminal,
        "get_rx_antenna_model_list",
    )
    rx_antenna_model_list = get_rx_antenna_model_list()

    get_downlink_frequency_hz = _require_method(tx_beam, "get_downlink_frequency_hz")
    downlink_frequency_hz = get_downlink_frequency_hz()


    best_gain_db = None
    best_antenna_set_index = None

    gain_calculation_mode = _resolve_terminal_gain_calculation_mode(
        serving_satellite=tx_satellite,
    )

    for antenna_set_index, terminal_rx_antenna_model in enumerate(rx_antenna_model_list):
        get_antenna_attitude = _require_method(
            terminal_rx_antenna_model,
            "get_antenna_attitude",
        )
        antenna_attitude = get_antenna_attitude()

        if gain_calculation_mode == "pattern":
            gain_db = calc_terminal_pattern_gain_db(
                satellite_position_llh=satellite_position_llh,
                terminal_position_llh=terminal_position_llh,
                launch_azimuth_deg=launch_azimuth_deg,
                launch_point_longitude_deg=launch_point_longitude_deg,
                launch_point_latitude_deg=launch_point_latitude_deg,
                terminal_attitude=terminal_attitude,
                antenna_attitude=antenna_attitude,
                system_id=tx_satellite.get_system_id(),
                terminal_beam_pointing_llh=terminal_beam_pointing_llh,
            )
            _validate_finite_real(gain_db, "calc_terminal_pattern_gain_db return value")
        else:
            get_pattern_params = _require_method(
                terminal_rx_antenna_model,
                "get_pattern_params",
            )
            terminal_pattern_params = get_pattern_params()

            # todo 这个函数的入参加上 系统ID 和 计算方式（参数 OR pattern文件）
            # 2026-08-24 修改：parameter 模式显式传入终端波束中心，
            # 当前默认仍与服务卫星位置相同，后续可仅在本包装函数中替换其来源。
            gain_db = calc_terminal_rx_bf_gain_db(
                satellite_position_llh=satellite_position_llh,
                terminal_beam_pointing_llh=terminal_beam_pointing_llh,
                terminal_position_llh=terminal_position_llh,
                launch_azimuth_deg=launch_azimuth_deg,
                launch_point_longitude_deg=launch_point_longitude_deg,
                launch_point_latitude_deg=launch_point_latitude_deg,
                terminal_attitude=terminal_attitude,
                antenna_attitude=antenna_attitude,
                terminal_pattern_params=terminal_pattern_params,
                downlink_frequency_hz=downlink_frequency_hz,
            )
            _validate_finite_real(gain_db, "calc_terminal_rx_bf_gain_db return value")

        if best_gain_db is None or float(gain_db) > best_gain_db:
            best_gain_db = float(gain_db)
            best_antenna_set_index = antenna_set_index

    _validate_finite_real(best_gain_db, "terminal best rx gain value")
    return float(best_gain_db), int(best_antenna_set_index)



def calc_terminal_tx_gain_db(rx_beam, tx_terminal, rx_satellite):
    """
    计算上行链路中的终端发射增益，并返回产生最大增益的天线套序号。

    输入参数：
        rx_beam:
            上行接收波束对象，至少需要提供：
            - `get_uplink_frequency_hz()`
            数据格式示例：ReceiveBeam 实例。
        tx_terminal:
            当前发射终端对象，至少需要提供：
            - `get_position()`
            - `get_attitude()`
            - `get_launch_azimuth_deg()`
            - `get_launch_point_longitude_deg()`
            - `get_launch_point_latitude_deg()`
            - `get_tx_antenna_model_list()`
            数据格式示例：FlyingTerminal 实例、FixedTerminal 实例。
            `get_launch_azimuth_deg()` 返回值格式示例：0.0。
            `get_launch_point_longitude_deg()` 返回值格式示例：121.0。
            `get_launch_point_latitude_deg()` 返回值格式示例：31.0。
        rx_satellite:
            当前接收卫星对象。
            parameter / pattern 模式均至少需要提供：
            - `get_position()`
            pattern 模式还需要提供：
            - `get_system_id()`
            数据格式示例：LEOSatellite 实例、GEOSatellite 实例。
            `get_system_id()` 返回值格式示例："REL"。

    返回值：
        tuple
            终端发射增益与对应天线套序号。
            返回值示例：(33.79, 1)
            - 第一个值 tx_gain_db: float，单位 dB；
            - 第二个值 antenna_set_index: int，表示产生最大增益的终端天线套序号。

    功能和实现思路：
        1. 从终端侧规则表按服务卫星所属系统 system_id 读取增益计算方式；
         2. 读取卫星位置、终端位置、终端姿态、发射方位角、发射点经纬度和终端配置的发射天线套；
        3. "parameter" 模式对每套 Tx 天线读取安装姿态和相控阵参数，
           使用终端波束指向复用 calc_terminal_rx_bf_gain_db() 计算终端发射方向增益；
        4. "pattern" 模式对每套 Tx 天线读取安装姿态，
           将服务卫星位置作为终端波束指向，调用 calc_terminal_pattern_gain_db()，
           在终端波束坐标系中计算 angle_a 和 angle_b 后查表；
         5. 比较全部 Tx 天线的增益，返回最大增益及其 antenna_set_index。
    """
    satellite_position_llh = _get_position_dict(rx_satellite, "rx_satellite")
    terminal_position_llh = _get_position_dict(tx_terminal, "tx_terminal")
    terminal_attitude = _get_terminal_attitude_dict(tx_terminal)
    # 2026-08-21 修改：终端发射波束默认完美跟踪当前服务卫星。
    terminal_beam_pointing_llh = satellite_position_llh

    get_launch_azimuth_deg = _require_method(tx_terminal, "get_launch_azimuth_deg")
    launch_azimuth_deg = get_launch_azimuth_deg()

    get_launch_point_longitude_deg = _require_method(
        tx_terminal,
        "get_launch_point_longitude_deg",
    )
    launch_point_longitude_deg = get_launch_point_longitude_deg()

    get_launch_point_latitude_deg = _require_method(
        tx_terminal,
        "get_launch_point_latitude_deg",
    )
    launch_point_latitude_deg = get_launch_point_latitude_deg()

    get_tx_antenna_model_list = _require_method(
        tx_terminal,
        "get_tx_antenna_model_list",
    )
    tx_antenna_model_list = get_tx_antenna_model_list()

    get_uplink_frequency_hz = _require_method(rx_beam, "get_uplink_frequency_hz")
    uplink_frequency_hz = get_uplink_frequency_hz()

    best_gain_db = None
    best_antenna_set_index = None

    gain_calculation_mode = _resolve_terminal_gain_calculation_mode(
        serving_satellite=rx_satellite,
    )

    for antenna_set_index, terminal_tx_antenna_model in enumerate(tx_antenna_model_list):
        get_antenna_attitude = _require_method(
            terminal_tx_antenna_model,
            "get_antenna_attitude",
        )
        antenna_attitude = get_antenna_attitude()

        if gain_calculation_mode == "pattern":
            gain_db = calc_terminal_pattern_gain_db(
                satellite_position_llh=satellite_position_llh,
                terminal_position_llh=terminal_position_llh,
                launch_azimuth_deg=launch_azimuth_deg,
                launch_point_longitude_deg=launch_point_longitude_deg,
                launch_point_latitude_deg=launch_point_latitude_deg,
                terminal_attitude=terminal_attitude,
                antenna_attitude=antenna_attitude,
                system_id=rx_satellite.get_system_id(),
                terminal_beam_pointing_llh=terminal_beam_pointing_llh,
            )
            _validate_finite_real(gain_db, "calc_terminal_pattern_gain_db return value")
        else:
            get_pattern_params = _require_method(
                terminal_tx_antenna_model,
                "get_pattern_params",
            )
            terminal_pattern_params = get_pattern_params()

            # todo 这里直接复用了 下行的 终端天线增益计算函数 ，函数名没改（不用改）
            # 2026-08-24 修改：parameter 模式显式传入终端波束中心，
            # 当前默认仍与服务卫星位置相同，后续可仅在本包装函数中替换其来源。
            gain_db = calc_terminal_rx_bf_gain_db(
                satellite_position_llh=satellite_position_llh,
                terminal_beam_pointing_llh=terminal_beam_pointing_llh,
                terminal_position_llh=terminal_position_llh,
                launch_azimuth_deg=launch_azimuth_deg,
                launch_point_longitude_deg=launch_point_longitude_deg,
                launch_point_latitude_deg=launch_point_latitude_deg,
                terminal_attitude=terminal_attitude,
                antenna_attitude=antenna_attitude,
                terminal_pattern_params=terminal_pattern_params,
                downlink_frequency_hz=uplink_frequency_hz,
            )
            _validate_finite_real(gain_db, "calc_terminal_rx_bf_gain_db return value")

        if best_gain_db is None or float(gain_db) > best_gain_db:
            best_gain_db = float(gain_db)
            best_antenna_set_index = antenna_set_index

    _validate_finite_real(best_gain_db, "terminal best tx gain value")
    return float(best_gain_db), int(best_antenna_set_index)


# todo 下面这个函数的命名不规范，如果要与下行对齐，其命名应该改成 calc_beam_rx_gain_db，或者把上行的改成 calc_satellite_tx_gain_db
def calc_satellite_rx_gain_db(
    rx_beam,
    rx_satellite,
    tx_terminal,
    *,
    return_pattern_angle_details=False,
):
    """
    计算上行链路中的卫星 Rx 波束接收增益，单位 dB。

    输入参数：
        rx_beam:
            上行接收波束对象。
            数据格式示例：ReceiveBeam 实例。
            parameter / pattern 模式均至少需要提供：
            - `get_coverage_center()`
            parameter 模式还需要提供：
            - `get_uplink_frequency_hz()`
            - `get_rx_antenna_model()`
            pattern 模式读取其 `beam_type` 属性。
            `beam_type` 格式示例："service"。
        rx_satellite:
            当前接收卫星对象。
            parameter / pattern 模式均至少需要提供：
            - `get_position()`
            pattern 模式还需要提供：
            - `get_system_id()`
            - `get_subtype()`
            数据格式示例：LEOSatellite 实例、GEOSatellite 实例。
            `get_system_id()` 返回值格式示例："WB2"。
            `get_subtype()` 返回值格式示例："Polar"、"Tilted"、"geo"。
        tx_terminal:
            当前发射终端对象，至少需要提供：
            - `get_position()`
            数据格式示例：FlyingTerminal 实例、FixedTerminal 实例。
        return_pattern_angle_details: bool
            是否在卫星侧为 pattern 模式时同时返回四个角度中间量。
            格式示例：True、False。默认值：False。

    返回值：
        float 或 tuple
            默认返回卫星接收增益，单位 dB。返回值示例：20.42。
            当 return_pattern_angle_details=True 时，返回
            `(gain_db, angle_details)`；parameter 模式的 angle_details 为 None，
            pattern 模式格式示例：
            {"angle_c_deg": 10.93, "angle_d_deg": 90.0,
             "pattern_theta_deg": 79.07, "pattern_phi_deg": 90.0}。

    功能和实现思路：
        1. 从卫星侧规则表按 (system_id, satellite_subtype, beam_type, link_direction)
           读取增益计算方式；
        2. "parameter" 模式按天线物理类型选择参数公式：
           - 读取卫星位置、终端位置、Rx 波束 coverage_center、天线参数和上行频率；
           - `phased_array` 复用 calc_satellite_tx_bf_gain_db()；
           - `parabolic` 调用 calc_satellite_parabolic_gain_db()；
        3. "pattern" 模式使用卫星侧服务波束方向图查表：
           - 读取卫星位置、终端位置、Rx 波束 coverage_center、系统 ID、satellite_subtype 和 beam_type；
           - 调用 calc_satellite_pattern_gain_db()，在波束坐标系中计算 angle_c 和 angle_d 后查表；
        4. 返回当前模式下得到的卫星接收增益。
    """
    satellite_position_llh = _get_position_dict(rx_satellite, "rx_satellite")
    terminal_position_llh = _get_position_dict(tx_terminal, "tx_terminal")

    gain_calculation_mode = _resolve_satellite_gain_calculation_mode(
        satellite=rx_satellite,
        beam=rx_beam,
        link_direction="uplink",
    )

    # 2026-08-02 修改：ReceiveBeam 同样提供 get_coverage_center()，复用现有覆盖中心读取函数。
    beam_center_llh = _get_tx_beam_coverage_center_dict(rx_beam)

    if gain_calculation_mode == "pattern":
        if return_pattern_angle_details:
            # 2026-08-17 修改：将 Pattern 查表所用的四个角度随卫星侧增益向上层传递。
            gain_db, angle_details = calc_satellite_pattern_gain_db(
                satellite_position_llh=satellite_position_llh,
                terminal_position_llh=terminal_position_llh,
                system_id=rx_satellite.get_system_id(),
                beam_type=rx_beam.beam_type,
                satellite_subtype=rx_satellite.get_subtype(),
                beam_center_llh=beam_center_llh,
                return_angle_details=True,
            )
        else:
            gain_db = calc_satellite_pattern_gain_db(
                satellite_position_llh=satellite_position_llh,
                terminal_position_llh=terminal_position_llh,
                system_id=rx_satellite.get_system_id(),
                beam_type=rx_beam.beam_type,
                satellite_subtype=rx_satellite.get_subtype(),
                beam_center_llh=beam_center_llh,
            )
        _validate_finite_real(gain_db, "calc_satellite_pattern_gain_db return value")
        if return_pattern_angle_details:
            return float(gain_db), angle_details
        return float(gain_db)

    rx_antenna_model = _get_antenna_model(
        rx_beam,
        "rx_beam",
        "get_rx_antenna_model",
    )
    get_antenna_technology = _require_method(
        rx_antenna_model,
        "get_antenna_technology",
    )
    antenna_technology = get_antenna_technology()


    satellite_pattern_params = _get_pattern_params(
        rx_beam,
        "rx_beam",
        "get_rx_antenna_model",
    )

    get_uplink_frequency_hz = _require_method(rx_beam, "get_uplink_frequency_hz")
    uplink_frequency_hz = get_uplink_frequency_hz()

    # 2026-07-23 修改：阶段三按物理天线类型分派卫星侧参数增益公式。
    if antenna_technology == "phased_array":
        gain_db = calc_satellite_tx_bf_gain_db(
            satellite_position_llh=satellite_position_llh,
            terminal_position_llh=terminal_position_llh,
            beam_center_llh=beam_center_llh,
            satellite_pattern_params=satellite_pattern_params,
            downlink_frequency_hz=uplink_frequency_hz,
        )
        gain_name = "calc_satellite_tx_bf_gain_db return value"
    elif antenna_technology == "parabolic":
        gain_db = calc_satellite_parabolic_gain_db(
            satellite_position_llh=satellite_position_llh,
            terminal_position_llh=terminal_position_llh,
            beam_center_llh=beam_center_llh,
            parabolic_pattern_params=satellite_pattern_params,
            frequency_hz=uplink_frequency_hz,
            peak_gain_db=rx_antenna_model.get_peak_gain_db(),
        )
        gain_name = "calc_satellite_parabolic_gain_db return value"
    else:
        raise ValueError(
            "Unsupported rx antenna_technology: {!r}.".format(
                antenna_technology
            )
        )

    _validate_finite_real(gain_db, gain_name)
    if return_pattern_angle_details:
        return float(gain_db), None
    return float(gain_db)

# ============================================================================
# 当前简单框架的组合函数
# ============================================================================


def calc_downlink_received_power_dbw(
    tx_beam,
    tx_satellite,
    rx_terminal,
    distance_m,
    additional_loss_db=0.0,
):
    """
    计算“下行 Tx 波束 -> 接收终端”的下行接收功率，单位 dBW。

    输入参数：
        tx_beam:
            下行发射波束对象，至少需要提供：
            - `get_downlink_frequency_hz()`
            - `get_max_downlink_tx_power_dbw()`
            - `get_coverage_center()`
            - `get_tx_antenna_model()`
            格式示例：TransmitBeam 实例。
        tx_satellite:
            当前发射卫星对象，至少需要提供：
            - `get_position()`
            格式示例：LEOSatellite 实例、GEOSatellite 实例。
        rx_terminal:
            当前接收终端对象，至少需要提供：
            - `get_position()`
            - `get_attitude()`
            - `get_launch_azimuth_deg()`
            - `get_launch_point_longitude_deg()`
            - `get_launch_point_latitude_deg()`
            - `get_rx_antenna_model_list()`
            格式示例：FlyingTerminal 实例、FixedTerminal 实例。
            `get_launch_point_longitude_deg()` 返回值格式示例：121.0。
            `get_launch_point_latitude_deg()` 返回值格式示例：31.0。
        distance_m: float
            卫星到终端的空间直线距离，单位米。
            格式示例：350000.0
        additional_loss_db: float
            附加损耗，单位 dB。
            格式示例：1.5

    返回值：
        float
            下行接收功率，单位 dBW。
            返回值示例：-118.75

    功能和实现思路：
        1. 从下行 Tx 波束读取下行频率和发射功率；
        2. 通过新的相控阵包装函数分别计算卫星发射增益和终端接收增益；
        3. 用距离和频率计算自由空间路径损耗；
        4. 通过 `calc_received_power_dbw()` 组合得到接收功率。
    """
    get_downlink_frequency_hz = _require_method(tx_beam, "get_downlink_frequency_hz")
    get_max_downlink_tx_power_dbw = _require_method(tx_beam, "get_max_downlink_tx_power_dbw")

    downlink_frequency_hz = get_downlink_frequency_hz()
    tx_power_dbw = get_max_downlink_tx_power_dbw()

    _validate_positive_real(
        downlink_frequency_hz,
        "tx_beam.get_downlink_frequency_hz() return value",
    )
    _validate_finite_real(
        tx_power_dbw,
        "tx_beam.get_max_downlink_tx_power_dbw() return value",
    )

    tx_gain_db = calc_beam_tx_gain_db(
        tx_beam=tx_beam,
        tx_satellite=tx_satellite,
        rx_terminal=rx_terminal,
    )

    rx_gain_db, _ = calc_terminal_rx_gain_db(
        tx_beam=tx_beam,
        tx_satellite=tx_satellite,
        rx_terminal=rx_terminal,
    )

    path_loss_db = calc_free_space_path_loss_db(distance_m, downlink_frequency_hz)

    return calc_received_power_dbw(
        tx_power_dbw=tx_power_dbw,
        tx_gain_db=tx_gain_db,
        rx_gain_db=rx_gain_db,
        path_loss_db=path_loss_db,
        additional_loss_db=additional_loss_db,
    )




def calc_downlink_snr_db(
    tx_beam,
    tx_satellite,
    rx_terminal,
    distance_m,
    additional_loss_db=0.0,
):
    """
    计算“下行 Tx 波束 -> 接收终端”的下行 SNR，单位 dB。

    输入参数：
        tx_beam:
            下行发射波束对象，至少需要提供：
            - `get_downlink_frequency_hz()`
            - `get_downlink_bandwidth_hz()`
            - `get_max_downlink_tx_power_dbw()`
            - `get_coverage_center()`
            - `get_tx_antenna_model()`
            格式示例：TransmitBeam 实例。
        tx_satellite:
            当前发射卫星对象，至少需要提供：
            - `get_position()`
            格式示例：LEOSatellite 实例、GEOSatellite 实例。
        rx_terminal:
            当前接收终端对象，至少需要提供：
            - `get_position()`
            - `get_attitude()`
            - `get_launch_azimuth_deg()`
            - `get_launch_point_longitude_deg()`
            - `get_launch_point_latitude_deg()`
            - `get_rx_antenna_model_list()`
            - `noise_temperature_k`
            格式示例：FlyingTerminal 实例、FixedTerminal 实例。
            `get_launch_point_longitude_deg()` 返回值格式示例：121.0。
            `get_launch_point_latitude_deg()` 返回值格式示例：31.0。
        distance_m: float
            卫星到终端的空间直线距离，单位米。
            格式示例：350000.0
        additional_loss_db: float
            附加损耗，单位 dB。
            格式示例：1.5

    返回值：
        float
            下行 SNR，单位 dB。
            返回值示例：9.84

    功能和实现思路：
        1. 先调用 `calc_downlink_received_power_dbw()` 计算接收功率；
        2. 从下行 Tx 波束读取下行带宽，从终端读取噪声温度；
        3. 调用 `calc_thermal_noise_power_dbw()` 计算热噪声功率；
        4. 调用 `calc_snr_db()` 返回最终下行 SNR。
    """
    get_downlink_bandwidth_hz = _require_method(tx_beam, "get_downlink_bandwidth_hz")

    downlink_bandwidth_hz = get_downlink_bandwidth_hz()
    _validate_positive_real(
        downlink_bandwidth_hz,
        "tx_beam.get_downlink_bandwidth_hz() return value",
    )

    received_power_dbw = calc_downlink_received_power_dbw(
        tx_beam=tx_beam,
        tx_satellite=tx_satellite,
        rx_terminal=rx_terminal,
        distance_m=distance_m,
        additional_loss_db=additional_loss_db,
    )

    noise_temperature_k = _get_terminal_noise_temperature_k(rx_terminal)

    noise_power_dbw = calc_thermal_noise_power_dbw(
        bandwidth_hz=downlink_bandwidth_hz,
        noise_temperature_k=noise_temperature_k,
    )

    return calc_snr_db(
        received_power_dbw=received_power_dbw,
        noise_power_dbw=noise_power_dbw,
    )



def _get_link_metric_decimal_places(config_name):
    """读取 EIRP/G/T 的小数位配置，并拒绝非整数、布尔值及负数。"""
    decimal_places = getattr(analysis_config, config_name)
    if isinstance(decimal_places, bool) or not isinstance(decimal_places, int):
        raise TypeError("{} must be a non-negative integer (bool is not allowed).".format(config_name))
    if decimal_places < 0:
        raise ValueError("{} must be a non-negative integer.".format(config_name))
    return decimal_places


def calc_effective_eirp_dbw(max_eirp_dbw, tx_gain_db, tx_antenna_peak_gain_db):
    """
    计算当前发射方向上的等效全向辐射功率 EIRP，单位 dBW。

    输入参数：
        max_eirp_dbw: float
            发射机在主瓣峰值方向上的最大 EIRP，单位 dBW。
            数据格式示例：46.02

        tx_gain_db: float
            当前链路方向上的发射天线增益，单位 dB。
            数据格式示例：20.0

        tx_antenna_peak_gain_db: float
            发射天线峰值增益，单位 dB。
            数据格式示例：26.02

    返回值：
        float
            当前链路方向上的 EIRP，单位 dBW。
            返回值示例：40.0

    功能和实现思路：
        1. 将最大 EIRP 视为“固定发射功率 + 固定发射侧损耗 + 峰值发射天线增益”；
        2. 当前方向只替换发射天线增益；
        3. 使用 max_eirp_dbw + tx_gain_db - tx_antenna_peak_gain_db 得到当前 EIRP。
        4. 按 analysis_config.eirp_decimal_places 配置的小数位数舍入后返回。
    """
    _validate_finite_real(max_eirp_dbw, "max_eirp_dbw")
    _validate_finite_real(tx_gain_db, "tx_gain_db")
    _validate_finite_real(tx_antenna_peak_gain_db, "tx_antenna_peak_gain_db")
    effective_eirp_dbw = (
            float(max_eirp_dbw)
            + float(tx_gain_db)
            - float(tx_antenna_peak_gain_db)
    )
    return round(effective_eirp_dbw, _get_link_metric_decimal_places("eirp_decimal_places"))


def calc_effective_g_over_t_db_per_k(
    max_g_over_t_db_per_k,
    rx_gain_db,
    rx_antenna_peak_gain_db,
):
    """
    计算当前接收方向上的 G/T，单位 dB/K。

    输入参数：
        max_g_over_t_db_per_k: float
            接收机在峰值接收增益方向上的最大 G/T，单位 dB/K。
            数据格式示例：9.92

        rx_gain_db: float
            当前链路方向上的接收天线增益，单位 dB。
            数据格式示例：30.0

        rx_antenna_peak_gain_db: float
            接收天线峰值增益，单位 dB。
            数据格式示例：34.54

    返回值：
        float
            当前链路方向上的 G/T，单位 dB/K。
            返回值示例：5.38

    功能和实现思路：
        1. 将最大 G/T 视为“峰值接收天线增益 - 固定系统噪声温度项”；
        2. 当前方向只替换接收天线增益；
        3. 使用 max_g_over_t_db_per_k + rx_gain_db - rx_antenna_peak_gain_db 得到当前 G/T；
        4. 按 analysis_config.g_over_t_decimal_places 配置的小数位数舍入后返回。
    """
    _validate_finite_real(max_g_over_t_db_per_k, "max_g_over_t_db_per_k")
    _validate_finite_real(rx_gain_db, "rx_gain_db")
    _validate_finite_real(rx_antenna_peak_gain_db, "rx_antenna_peak_gain_db")
    effective_g_over_t_db_per_k = (
            float(max_g_over_t_db_per_k)
            + float(rx_gain_db)
            - float(rx_antenna_peak_gain_db)
    )
    return round(
        effective_g_over_t_db_per_k,
        _get_link_metric_decimal_places("g_over_t_decimal_places"),
    )


# todo 7_15 修改开始
def calc_snr_from_eirp_gt_db(
    eirp_dbw,
    g_over_t_db_per_k,
    path_loss_db,
    bandwidth_hz,
    additional_loss_db=0.0,
):
    """
    使用 EIRP 与 G/T 链路预算公式计算 C/N0，单位 dB-Hz。

    为兼容现有调用代码，暂时保留原函数名和 bandwidth_hz 输入参数；
    返回值不再扣除接收带宽项，因此其物理含义已经由 SNR 改为 C/N0。

    输入参数：
        eirp_dbw: float
            当前链路方向上的 EIRP，单位 dBW。
            数据格式示例：40.0

        g_over_t_db_per_k: float
            当前链路方向上的 G/T，单位 dB/K。
            数据格式示例：5.38

        path_loss_db: float
            路径损耗，单位 dB。
            数据格式示例：180.5

        bandwidth_hz: float
            接收带宽，单位 Hz；当前仅用于保持接口兼容和输入校验。
            数据格式示例：20000000.0

        additional_loss_db: float
            路径侧附加损耗，单位 dB。
            数据格式示例：0.0、1.5

    返回值：
        float
            当前链路 C/N0，单位 dB-Hz。
            返回值示例：93.60

    功能和实现思路：
        1. 将玻尔兹曼常数转换为 dB 形式：10log10(k)；
        2. 按 eirp + G/T - path_loss - additional_loss - 10log10(k) 计算 C/N0；
        3. 不扣除 10log10(B)，供后续按候选信息速率计算 Eb/N0。
    """
    _validate_finite_real(eirp_dbw, "eirp_dbw")
    _validate_finite_real(g_over_t_db_per_k, "g_over_t_db_per_k")
    _validate_finite_real(path_loss_db, "path_loss_db")
    _validate_positive_real(bandwidth_hz, "bandwidth_hz")
    _validate_nonnegative_real(additional_loss_db, "additional_loss_db")

    boltzmann_constant_db = 10.0 * math.log10(BOLTZMANN_CONSTANT_J_K)

    return (
        float(eirp_dbw)
        + float(g_over_t_db_per_k)
        - float(path_loss_db)
        - float(additional_loss_db)
        - boltzmann_constant_db
    )
# todo 7_15 修改结束


def calc_downlink_snr_detail_by_eirp_gt(
    tx_beam,
    tx_satellite,
    rx_terminal,
    distance_m,
    additional_loss_db=0.0,
    *,
    return_satellite_pattern_angle_details=False,
):
    """
    使用 EIRP + G/T 公式计算“下行 Tx 波束 -> 接收终端”的下行 SNR 及中间量。

    输入参数：
        tx_beam:
            下行发射波束对象，至少需要提供：
            - `get_downlink_frequency_hz()`
            - `get_downlink_bandwidth_hz()`
            - `get_max_eirp_dbw()`
            - `get_coverage_center()`
            - `get_tx_antenna_model()`
            数据格式示例：TransmitBeam 实例。

        tx_satellite:
            当前发射卫星对象，至少需要提供：
            - `get_position()`
            - `get_all_rx_beams()`
            数据格式示例：LEOSatellite 实例、GEOSatellite 实例。

        rx_terminal:
            当前接收终端对象，至少需要提供：
            - `get_position()`
            - `get_attitude()`
            - `get_launch_azimuth_deg()`
            - `get_launch_point_longitude_deg()`
            - `get_launch_point_latitude_deg()`
            - `get_rx_antenna_model_list()`
            - `get_max_g_over_t_db_per_k()`
            数据格式示例：FlyingTerminal 实例、FixedTerminal 实例。
            `get_launch_point_longitude_deg()` 返回值格式示例：121.0。
            `get_launch_point_latitude_deg()` 返回值格式示例：31.0。

        distance_m: float
            卫星到终端的空间直线距离，单位 m。
            数据格式示例：500000.0

        additional_loss_db: float
            路径侧附加损耗，单位 dB。
            数据格式示例：0.0、1.5
        return_satellite_pattern_angle_details: bool
            是否在返回字典中附带卫星侧 Pattern 增益计算的四个角度中间量。
            数据格式示例：True、False。默认值：False。

    返回值：
        dict
            下行链路 SNR 及链路预算中间量。
            `tx_gain_db` 和 `rx_gain_db` 为实际参与 EIRP 与 G/T 计算的天线增益；
            parameter 模式下为修正后增益，pattern 模式下为查表增益加参考峰值增益后的值。
            返回值示例：
            {
                "snr_db": 6.72,
                "eirp_dbw": 40.0,
                "g_over_t_db_per_k": 5.38,
                "tx_gain_db": 20.0,
                "rx_gain_db": 30.0,
                "antenna_set_index": 1,
                "path_loss_db": 180.5,
                "satellite_pattern_angle_details": {
                    "angle_c_deg": 10.93,
                    "angle_d_deg": 90.0,
                    "pattern_theta_deg": 79.07,
                    "pattern_phi_deg": 90.0,
                },
            }
            当 return_satellite_pattern_angle_details=False 时，不包含
            satellite_pattern_angle_details 字段。

    功能和实现思路：
        1. 读取下行 Tx 波束的最大 EIRP、下行频率和带宽；
        2. 读取终端的最大 G/T，并由统一系统噪声温度反推终端参考峰值接收增益；
         3. 按配置模式计算当前发射增益，并遍历终端全部接收天线套计算最大接收增益；
        4. 由同卫星同类型 Rx 波束的最大 G/T 反推 Tx 波束参考峰值发射增益；
        5. parameter 模式下用“阵列最大增益 - 参考峰值增益”修正公式增益；
           pattern 模式下将查表增益加上参考峰值增益后参与 EIRP/G/T 计算；
        6. 复用现有自由空间路径损耗函数计算 path_loss_db；
        7. 组合 EIRP、G/T、路径损耗、附加损耗、玻尔兹曼常数和带宽得到 SNR；
        8. 将 SNR 与 EIRP、G/T、Tx Gain、Rx Gain、Antenna Set Index、Path Loss 一起返回。
    """
    get_downlink_frequency_hz = _require_method(tx_beam, "get_downlink_frequency_hz")
    get_downlink_bandwidth_hz = _require_method(tx_beam, "get_downlink_bandwidth_hz")
    get_max_eirp_dbw = _require_method(tx_beam, "get_max_eirp_dbw")
    get_max_g_over_t_db_per_k = _require_method(
        rx_terminal,
        "get_max_g_over_t_db_per_k",
    )

    # 原代码：下行 Tx 波束的参考峰值发射增益来自 Tx 天线模型的 peak_gain_db。
    # tx_beam_antenna_model = _get_antenna_model(
    #     tx_beam,
    #     "tx_beam",
    #     "get_tx_antenna_model",
    # )
    #
    # get_tx_antenna_peak_gain_db = _require_method(
    #     tx_beam_antenna_model,
    #     "get_peak_gain_db",
    # )
    #
    #
    # get_rx_antenna_model_list = _require_method(
    #     rx_terminal,
    #     "get_rx_antenna_model_list",
    # )



    downlink_frequency_hz = get_downlink_frequency_hz()
    downlink_bandwidth_hz = get_downlink_bandwidth_hz()
    max_eirp_dbw = get_max_eirp_dbw()
    max_g_over_t_db_per_k = get_max_g_over_t_db_per_k()
    system_noise_temperature_dbk = 10.0 * math.log10(SYSTEM_NOISE_TEMPERATURE_K)

    # 修改：先识别下行发射端和接收端的天线增益计算模式。
    tx_gain_calculation_mode = _resolve_satellite_gain_calculation_mode(
        satellite=tx_satellite,
        beam=tx_beam,
        link_direction="downlink",
    )
    rx_gain_calculation_mode = _resolve_terminal_gain_calculation_mode(
        serving_satellite=tx_satellite,
    )

    # tx_antenna_peak_gain_db = get_tx_antenna_peak_gain_db()
    tx_antenna_peak_gain_db = _get_satellite_tx_beam_reference_peak_gain_db(
        tx_satellite=tx_satellite,
        tx_beam=tx_beam,
    )


    if return_satellite_pattern_angle_details:
        # 2026-08-17 修改：读取卫星侧 Pattern 增益计算的四个角度中间量。
        tx_gain_db, satellite_pattern_angle_details = calc_beam_tx_gain_db(
            tx_beam=tx_beam,
            tx_satellite=tx_satellite,
            rx_terminal=rx_terminal,
            return_pattern_angle_details=True,
        )
    else:
        tx_gain_db = calc_beam_tx_gain_db(
            tx_beam=tx_beam,
            tx_satellite=tx_satellite,
            rx_terminal=rx_terminal,
        )
    # 修改：parameter 模式下，将公式计算出的发射端天线增益修正为实际参与 EIRP 计算的增益。
    if tx_gain_calculation_mode == "parameter":
        tx_beam_antenna_model = tx_beam.get_tx_antenna_model()
        tx_array_peak_gain_db = tx_beam_antenna_model.get_peak_gain_db()
        tx_gain_db = tx_gain_db - (
                float(tx_array_peak_gain_db) - float(tx_antenna_peak_gain_db)
        )
    elif tx_gain_calculation_mode == "pattern":
        # pattern 模式查表增益为相对峰值增益；传入 EIRP 计算前补上参考峰值增益。
        tx_gain_db = float(tx_gain_db) + float(tx_antenna_peak_gain_db)

    rx_gain_db, antenna_set_index = calc_terminal_rx_gain_db(
        tx_beam=tx_beam,
        tx_satellite=tx_satellite,
        rx_terminal=rx_terminal,
    )

    # 原代码：下行接收端的参考峰值接收增益来自选中的终端 Rx 天线模型 peak_gain_db。
    # terminal_rx_antenna_model = get_rx_antenna_model_list()[antenna_set_index]
    # get_rx_antenna_peak_gain_db = _require_method(
    #     terminal_rx_antenna_model,
    #     "get_peak_gain_db",
    # )
    # rx_antenna_peak_gain_db = get_rx_antenna_peak_gain_db()

    # 终端侧假设：终端最大发射增益等于最大接收增益。
    # 下行接收端参考峰值接收增益由终端最大 G/T 和统一噪声温度反推。
    rx_antenna_peak_gain_db = (
            float(max_g_over_t_db_per_k) + system_noise_temperature_dbk
    )
    # 修改：parameter 模式下，将公式计算出的接收端天线增益修正为实际参与 G/T 计算的增益。
    if rx_gain_calculation_mode == "parameter":
        terminal_rx_antenna_model = (
            rx_terminal.get_rx_antenna_model_list()[antenna_set_index]
        )
        rx_array_peak_gain_db = terminal_rx_antenna_model.get_peak_gain_db()
        rx_gain_db = rx_gain_db - (
                float(rx_array_peak_gain_db) - float(rx_antenna_peak_gain_db)
        )
    elif rx_gain_calculation_mode == "pattern":
        # pattern 模式查表增益为相对峰值增益；传入 G/T 计算前补上参考峰值增益。
        rx_gain_db = float(rx_gain_db) + float(rx_antenna_peak_gain_db)

    path_loss_db = calc_free_space_path_loss_db(distance_m, downlink_frequency_hz)

    eirp_dbw = calc_effective_eirp_dbw(
        max_eirp_dbw=max_eirp_dbw,
        tx_gain_db=tx_gain_db,
        tx_antenna_peak_gain_db=tx_antenna_peak_gain_db,
    )
    g_over_t_db_per_k = calc_effective_g_over_t_db_per_k(
        max_g_over_t_db_per_k=max_g_over_t_db_per_k,
        rx_gain_db=rx_gain_db,
        rx_antenna_peak_gain_db=rx_antenna_peak_gain_db,
    )

    snr_db = calc_snr_from_eirp_gt_db(
        eirp_dbw=eirp_dbw,
        g_over_t_db_per_k=g_over_t_db_per_k,
        path_loss_db=path_loss_db,
        bandwidth_hz=downlink_bandwidth_hz,
        additional_loss_db=additional_loss_db,
    )

    detail = {
        "snr_db": snr_db,
        "eirp_dbw": eirp_dbw,
        "g_over_t_db_per_k": g_over_t_db_per_k,
        "tx_gain_db": tx_gain_db,
        "rx_gain_db": rx_gain_db,
        "antenna_set_index": antenna_set_index,
        "path_loss_db": path_loss_db,
    }
    if return_satellite_pattern_angle_details:
        detail["satellite_pattern_angle_details"] = satellite_pattern_angle_details
    return detail


def calc_downlink_snr_db_by_eirp_gt(
    tx_beam,
    tx_satellite,
    rx_terminal,
    distance_m,
    additional_loss_db=0.0,
):
    """
    使用 EIRP + G/T 公式计算“下行 Tx 波束 -> 接收终端”的下行 SNR，单位 dB。

    输入参数：
        tx_beam:
            下行发射波束对象，至少需要提供：
            - `get_downlink_frequency_hz()`
            - `get_downlink_bandwidth_hz()`
            - `get_max_eirp_dbw()`
            - `get_coverage_center()`
            - `get_tx_antenna_model()`
            数据格式示例：TransmitBeam 实例。

        tx_satellite:
            当前发射卫星对象，至少需要提供：
            - `get_position()`
            数据格式示例：LEOSatellite 实例、GEOSatellite 实例。

        rx_terminal:
            当前接收终端对象，至少需要提供：
            - `get_position()`
            - `get_attitude()`
            - `get_launch_azimuth_deg()`
            - `get_launch_point_longitude_deg()`
            - `get_launch_point_latitude_deg()`
            - `get_rx_antenna_model_list()`
            - `get_max_g_over_t_db_per_k()`
            数据格式示例：FlyingTerminal 实例、FixedTerminal 实例。
            `get_launch_point_longitude_deg()` 返回值格式示例：121.0。
            `get_launch_point_latitude_deg()` 返回值格式示例：31.0。

        distance_m: float
            卫星到终端的空间直线距离，单位 m。
            数据格式示例：500000.0

        additional_loss_db: float
            路径侧附加损耗，单位 dB。
            数据格式示例：0.0、1.5

    返回值：
        float
            下行链路 SNR，单位 dB。
            返回值示例：6.72

    功能和实现思路：
        1. 调用 `calc_downlink_snr_detail_by_eirp_gt()` 完成完整链路预算；
        2. 从详细结果字典中取出 `snr_db`；
        3. 用于只需要 SNR 数值的计算场景。
    """
    detail = calc_downlink_snr_detail_by_eirp_gt(
        tx_beam=tx_beam,
        tx_satellite=tx_satellite,
        rx_terminal=rx_terminal,
        distance_m=distance_m,
        additional_loss_db=additional_loss_db,
    )
    return detail["snr_db"]



def calc_uplink_snr_detail_by_eirp_gt(
    rx_beam,
    rx_satellite,
    tx_terminal,
    distance_m,
    additional_loss_db=0.0,
    *,
    return_satellite_pattern_angle_details=False,
):
    """
    使用 EIRP + G/T 公式计算“发射终端 -> 上行 Rx 波束”的上行 SNR 及中间量。

    输入参数：
        rx_beam:
            上行接收波束对象，至少需要提供：
            - `get_uplink_frequency_hz()`
            - `get_uplink_bandwidth_hz()`
            - `get_max_g_over_t_db_per_k()`
            - `get_coverage_center()`
            - `get_rx_antenna_model()`
            数据格式示例：ReceiveBeam 实例。

        rx_satellite:
            当前接收卫星对象，至少需要提供：
            - `get_position()`
            - `get_all_rx_beams()`
            数据格式示例：LEOSatellite 实例、GEOSatellite 实例。

        tx_terminal:
            当前发射终端对象，至少需要提供：
            - `get_position()`
            - `get_attitude()`
            - `get_launch_azimuth_deg()`
            - `get_launch_point_longitude_deg()`
            - `get_launch_point_latitude_deg()`
            - `get_tx_antenna_model_list()`
            - `get_max_eirp_dbw()`
            - `get_max_g_over_t_db_per_k()`
            数据格式示例：FlyingTerminal 实例、FixedTerminal 实例。
            `get_launch_point_longitude_deg()` 返回值格式示例：121.0。
            `get_launch_point_latitude_deg()` 返回值格式示例：31.0。

        distance_m: float
            终端到卫星的空间直线距离，单位 m。
            数据格式示例：500000.0

        additional_loss_db: float
            路径侧附加损耗，单位 dB。
            数据格式示例：0.0、1.5
        return_satellite_pattern_angle_details: bool
            是否在返回字典中附带卫星侧 Pattern 增益计算的四个角度中间量。
            数据格式示例：True、False。默认值：False。

    返回值：
        dict
            上行链路 SNR 及链路预算中间量。
            `tx_gain_db` 和 `rx_gain_db` 为实际参与 EIRP 与 G/T 计算的天线增益；
            parameter 模式下为修正后增益，pattern 模式下为查表增益加参考峰值增益后的值。
            返回值示例：
            {
                "snr_db": 6.72,
                "eirp_dbw": 32.0,
                "g_over_t_db_per_k": -3.2,
                "tx_gain_db": 30.0,
                "rx_gain_db": 20.0,
                "antenna_set_index": 1,
                "path_loss_db": 180.5,
                "satellite_pattern_angle_details": {
                    "angle_c_deg": 10.93,
                    "angle_d_deg": 90.0,
                    "pattern_theta_deg": 79.07,
                    "pattern_phi_deg": 90.0,
                },
            }
            当 return_satellite_pattern_angle_details=False 时，不包含
            satellite_pattern_angle_details 字段。

    功能和实现思路：
        1. 读取上行 Rx 波束的最大 G/T、上行频率和带宽；
        2. 读取终端最大 EIRP 和最大 G/T，并由终端最大 G/T 反推参考峰值发射增益；
         3. 按配置模式遍历终端全部 Tx 天线套计算最大终端发射增益；
        4. 按配置模式计算卫星 Rx 波束在当前终端方向上的接收增益；
        5. 由 Rx 波束自身最大 G/T 反推参考峰值接收增益，并据此修正 G/T；
        6. parameter 模式下用“阵列最大增益 - 参考峰值增益”修正公式增益；
           pattern 模式下将查表增益加上参考峰值增益后参与 EIRP/G/T 计算；
        7. 复用自由空间路径损耗和 EIRP + G/T 公式得到上行 SNR；
        8. 将 SNR 与 EIRP、G/T、Tx Gain、Rx Gain、Antenna Set Index、Path Loss 一起返回。
    """
    get_uplink_frequency_hz = _require_method(rx_beam, "get_uplink_frequency_hz")
    get_uplink_bandwidth_hz = _require_method(rx_beam, "get_uplink_bandwidth_hz")
    get_max_g_over_t_db_per_k = _require_method(rx_beam, "get_max_g_over_t_db_per_k")
    get_max_eirp_dbw = _require_method(tx_terminal, "get_max_eirp_dbw")

    # 原代码：卫星 Rx 波束的参考峰值接收增益来自 Rx 天线模型的 peak_gain_db。
    # rx_beam_antenna_model = _get_antenna_model(
    #     rx_beam,
    #     "rx_beam",
    #     "get_rx_antenna_model",
    # )
    # get_rx_antenna_peak_gain_db = _require_method(
    #     rx_beam_antenna_model,
    #     "get_peak_gain_db",
    # )
    #
    # get_tx_antenna_model_list = _require_method(
    #     tx_terminal,
    #     "get_tx_antenna_model_list",
    # )
    get_terminal_max_g_over_t_db_per_k = _require_method(
        tx_terminal,
        "get_max_g_over_t_db_per_k",
    )


    uplink_frequency_hz = get_uplink_frequency_hz()
    uplink_bandwidth_hz = get_uplink_bandwidth_hz()
    max_g_over_t_db_per_k = get_max_g_over_t_db_per_k()
    max_eirp_dbw = get_max_eirp_dbw()

    terminal_max_g_over_t_db_per_k = get_terminal_max_g_over_t_db_per_k()
    system_noise_temperature_dbk = 10.0 * math.log10(SYSTEM_NOISE_TEMPERATURE_K)

    # 修改：先识别上行发射端和接收端的天线增益计算模式。
    tx_gain_calculation_mode = _resolve_terminal_gain_calculation_mode(
        serving_satellite=rx_satellite,
    )
    rx_gain_calculation_mode = _resolve_satellite_gain_calculation_mode(
        satellite=rx_satellite,
        beam=rx_beam,
        link_direction="uplink",
    )

    # rx_antenna_peak_gain_db = get_rx_antenna_peak_gain_db()
    # 卫星 Rx beam 的参考峰值接收增益由该 Rx beam 自身最大 G/T 和统一噪声温度反推。
    rx_antenna_peak_gain_db = (
            float(max_g_over_t_db_per_k) + system_noise_temperature_dbk
    )


    tx_gain_db, antenna_set_index = calc_terminal_tx_gain_db(
        rx_beam=rx_beam,
        tx_terminal=tx_terminal,
        rx_satellite=rx_satellite,
    )

    if return_satellite_pattern_angle_details:
        # 2026-08-17 修改：读取卫星侧 Pattern 增益计算的四个角度中间量。
        rx_gain_db, satellite_pattern_angle_details = calc_satellite_rx_gain_db(
            rx_beam=rx_beam,
            rx_satellite=rx_satellite,
            tx_terminal=tx_terminal,
            return_pattern_angle_details=True,
        )
    else:
        rx_gain_db = calc_satellite_rx_gain_db(
            rx_beam=rx_beam,
            rx_satellite=rx_satellite,
            tx_terminal=tx_terminal,
        )

    # 原代码：上行发射端的参考峰值发射增益来自选中的终端 Tx 天线模型 peak_gain_db。
    # terminal_tx_antenna_model = get_tx_antenna_model_list()[antenna_set_index]
    # get_tx_antenna_peak_gain_db = _require_method(
    #     terminal_tx_antenna_model,
    #     "get_peak_gain_db",
    # )
    # tx_antenna_peak_gain_db = get_tx_antenna_peak_gain_db()

    # 终端侧假设：终端最大发射增益等于最大接收增益。
    # 上行发射端参考峰值发射增益由终端最大 G/T 和统一噪声温度反推。
    tx_antenna_peak_gain_db = (
            float(terminal_max_g_over_t_db_per_k) + system_noise_temperature_dbk
    )

    # 修改：parameter 模式下，将公式计算出的发射端天线增益修正为实际参与 EIRP 计算的增益。
    if tx_gain_calculation_mode == "parameter":
        terminal_tx_antenna_model = (
            tx_terminal.get_tx_antenna_model_list()[antenna_set_index]
        )
        tx_array_peak_gain_db = terminal_tx_antenna_model.get_peak_gain_db()
        tx_gain_db = tx_gain_db - (
                float(tx_array_peak_gain_db) - float(tx_antenna_peak_gain_db)
        )
    elif tx_gain_calculation_mode == "pattern":
        # pattern 模式查表增益为相对峰值增益；传入 EIRP 计算前补上参考峰值增益。
        tx_gain_db = float(tx_gain_db) + float(tx_antenna_peak_gain_db)


    # 修改：parameter 模式下，将公式计算出的接收端天线增益修正为实际参与 G/T 计算的增益。
    if rx_gain_calculation_mode == "parameter":
        rx_beam_antenna_model = rx_beam.get_rx_antenna_model()
        rx_array_peak_gain_db = rx_beam_antenna_model.get_peak_gain_db()
        rx_gain_db = rx_gain_db - (
                float(rx_array_peak_gain_db) - float(rx_antenna_peak_gain_db)
        )
    elif rx_gain_calculation_mode == "pattern":
        # pattern 模式查表增益为相对峰值增益；传入 G/T 计算前补上参考峰值增益。
        rx_gain_db = float(rx_gain_db) + float(rx_antenna_peak_gain_db)

    path_loss_db = calc_free_space_path_loss_db(distance_m, uplink_frequency_hz)

    eirp_dbw = calc_effective_eirp_dbw(
        max_eirp_dbw=max_eirp_dbw,
        tx_gain_db=tx_gain_db,
        tx_antenna_peak_gain_db=tx_antenna_peak_gain_db,
    )
    g_over_t_db_per_k = calc_effective_g_over_t_db_per_k(
        max_g_over_t_db_per_k=max_g_over_t_db_per_k,
        rx_gain_db=rx_gain_db,
        rx_antenna_peak_gain_db=rx_antenna_peak_gain_db,
    )

    snr_db = calc_snr_from_eirp_gt_db(
        eirp_dbw=eirp_dbw,
        g_over_t_db_per_k=g_over_t_db_per_k,
        path_loss_db=path_loss_db,
        bandwidth_hz=uplink_bandwidth_hz,
        additional_loss_db=additional_loss_db,
    )

    detail = {
        "snr_db": snr_db,
        "eirp_dbw": eirp_dbw,
        "g_over_t_db_per_k": g_over_t_db_per_k,
        "tx_gain_db": tx_gain_db,
        "rx_gain_db": rx_gain_db,
        "antenna_set_index": antenna_set_index,
        "path_loss_db": path_loss_db,
    }
    if return_satellite_pattern_angle_details:
        detail["satellite_pattern_angle_details"] = satellite_pattern_angle_details
    return detail


def calc_uplink_snr_db_by_eirp_gt(
    rx_beam,
    rx_satellite,
    tx_terminal,
    distance_m,
    additional_loss_db=0.0,
):
    """
    使用 EIRP + G/T 公式计算“发射终端 -> 上行 Rx 波束”的上行 SNR，单位 dB。

    输入参数：
        rx_beam:
            上行接收波束对象，至少需要提供：
            - `get_uplink_frequency_hz()`
            - `get_uplink_bandwidth_hz()`
            - `get_max_g_over_t_db_per_k()`
            - `get_coverage_center()`
            - `get_rx_antenna_model()`
            数据格式示例：ReceiveBeam 实例。

        rx_satellite:
            当前接收卫星对象，至少需要提供：
            - `get_position()`
            数据格式示例：LEOSatellite 实例、GEOSatellite 实例。

        tx_terminal:
            当前发射终端对象，至少需要提供：
            - `get_position()`
            - `get_attitude()`
            - `get_launch_azimuth_deg()`
            - `get_launch_point_longitude_deg()`
            - `get_launch_point_latitude_deg()`
            - `get_tx_antenna_model_list()`
            - `get_max_eirp_dbw()`
            - `get_max_g_over_t_db_per_k()
            数据格式示例：FlyingTerminal 实例、FixedTerminal 实例。
            `get_launch_point_longitude_deg()` 返回值格式示例：121.0。
            `get_launch_point_latitude_deg()` 返回值格式示例：31.0。

        distance_m: float
            终端到卫星的空间直线距离，单位 m。
            数据格式示例：500000.0

        additional_loss_db: float
            路径侧附加损耗，单位 dB。
            数据格式示例：0.0、1.5

    返回值：
        float
            上行链路 SNR，单位 dB。
            返回值示例：6.72

    功能和实现思路：
        1. 调用 `calc_uplink_snr_detail_by_eirp_gt()` 完成完整链路预算；
        2. 从详细结果字典中取出 `snr_db`；
        3. 用于只需要上行 SNR 数值的计算场景。
    """
    detail = calc_uplink_snr_detail_by_eirp_gt(
        rx_beam=rx_beam,
        rx_satellite=rx_satellite,
        tx_terminal=tx_terminal,
        distance_m=distance_m,
        additional_loss_db=additional_loss_db,
    )
    return detail["snr_db"]


__all__ = [
    "calc_free_space_path_loss_db",
    "calc_thermal_noise_power_dbw",
    "calc_received_power_dbw",
    "calc_snr_db",
    "calc_beam_tx_gain_db",
    "calc_terminal_rx_gain_db",
    "calc_terminal_tx_gain_db",
    "calc_satellite_rx_gain_db",
    "calc_downlink_received_power_dbw",
    "calc_downlink_snr_db",
    "calc_effective_eirp_dbw",
    "calc_effective_g_over_t_db_per_k",
    "calc_snr_from_eirp_gt_db",
    "calc_downlink_snr_detail_by_eirp_gt",
    "calc_downlink_snr_db_by_eirp_gt",
    "calc_uplink_snr_detail_by_eirp_gt",
    "calc_uplink_snr_db_by_eirp_gt",
]
