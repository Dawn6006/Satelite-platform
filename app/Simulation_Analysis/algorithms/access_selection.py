"""
access_selection.py
===================

当前版本定位：
    一个无状态的接入选择模块，用于完成当前简单框架下基于仰角的服务卫星选择。

当前版本职责：
    1. 评估单个终端与单颗卫星之间的基础几何接入指标；
    2. 基于最小仰角门限过滤可见候选卫星；
    3. 按“最大仰角优先”的规则选择服务卫星；
    4. 返回结构化候选结果与最终选择结果，供上层模块写回对象状态。

当前版本说明：
    - Python 版本：Python 3.8；
    - 当前不直接修改终端、卫星、波束对象状态；
    - 当前只负责服务卫星选择，不负责 Tx/Rx 波束选择；
    - 当前不负责链路预算，也不重复实现几何公式；
    - 当前不引入自定义异常类，统一使用标准异常。
"""

from copy import deepcopy
from typing import Any, Dict, Iterable, List, Optional
# todo start: 剩余服务时长切换 - 导入回调类型
# 作用：剩余服务时长策略需要通过回调函数查找卫星对象和读取服务时长参数。
from typing import Callable
# todo end: 剩余服务时长切换 - 导入回调类型
import math

from Simulation_Analysis.utils.tool import calc_distance_m, calc_elevation_angle_deg, validate_llh_position


def _is_finite_real(value: Any) -> bool:
    """
    判断输入是否为有限实数，并显式排除 bool。

    输入参数：
        value:
            任意待判断对象。
            示例：1、1.5、0.0、True、"10"

    输出参数：
        无。

    返回值：
        bool
        - True：表示 value 为有限实数；
        - False：表示 value 不是有限实数，或者是 bool。

    实现思路与功能说明：
        - 当前项目中的数值输入需要显式排除 bool，避免 True/False 被当作 1/0 使用；
        - 使用 math.isfinite 进一步排除 inf 和 nan；
        - 该函数仅作为内部辅助函数使用。
    """
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _require_finite_real(value: Any, value_name: str) -> None:
    """
    校验输入是否为有限实数；若非法则抛出标准异常。

    输入参数：
        value:
            待校验的输入对象。
            示例：10.0
        value_name: str
            参数名，用于构造更清晰的异常信息。
            示例："min_elevation_deg"

    输出参数：
        无。

    返回值：
        None

    实现思路与功能说明：
        - 统一模块内部对标量输入的校验风格；
        - 若输入不是有限实数，则抛出 TypeError；
        - 该函数不返回数值，只负责异常保护。
    """
    if not _is_finite_real(value):
        raise TypeError("{0} must be a finite real number.".format(value_name))


def _require_method(obj: Any, method_name: str):
    """
    校验对象是否具备指定可调用方法，并返回该方法。

    输入参数：
        obj:
            任意对象。
            示例：terminal、leo_satellite
        method_name: str
            需要检查的方法名。
            示例："get_position"

    输出参数：
        无。

    返回值：
        callable
        - 返回对象上对应的方法引用。

    实现思路与功能说明：
        - access_selection.py 仅依赖对象的最小必要接口，而不是具体类类型；
        - 该函数统一完成“对象是否有这个方法、且该属性是否可调用”的校验；
        - 若缺失方法，则抛出 TypeError，便于上层尽快发现接口不一致问题。
    """
    method = getattr(obj, method_name, None)
    if method is None or not callable(method):
        raise TypeError("Object must provide callable method '{0}'.".format(method_name))
    return method


def _require_terminal_position(terminal: Any) -> Dict[str, Any]:
    """
    读取并校验终端当前位置字典。

    输入参数：
        terminal:
            终端对象。当前只要求其至少提供 get_position() 方法。
            示例：
                - FlyingTerminal 对象
                - FixedTerminal 对象

    输出参数：
        无。

    返回值：
        dict
        合法的 LLH 结构化字典。
        数据格式示例：
        {
            "coordinate_type": "llh",
            "longitude_deg": 116.397,
            "latitude_deg": 39.908,
            "altitude_m": 50.0,
        }

    实现思路与功能说明：
        - 通过 terminal.get_position() 读取位置；
        - 复用 tool.py 中已经实现的 LLH 格式校验函数 validate_llh_position()；
        - access_selection.py 不重复实现位置格式校验逻辑；
        - 若位置非法，则抛出 ValueError。
    """
    get_position = _require_method(terminal, "get_position")
    position = get_position()
    if not validate_llh_position(position):
        raise ValueError("terminal position must be a valid LLH position dict.")
    return position


def _require_satellite_position(leo_satellite: Any) -> Dict[str, Any]:
    """
    读取并校验 LEO 卫星当前位置字典。

    输入参数：
        leo_satellite:
            LEO 卫星对象。当前只要求其至少提供 get_position() 方法。
            示例：LEOSatellite 对象

    输出参数：
        无。

    返回值：
        dict
        合法的 LLH 结构化字典。
        数据格式示例：
        {
            "coordinate_type": "llh",
            "longitude_deg": 120.0,
            "latitude_deg": 35.0,
            "altitude_m": 550000.0,
        }

    实现思路与功能说明：
        - 通过 leo_satellite.get_position() 读取卫星位置；
        - 复用 tool.py 的 validate_llh_position() 做统一校验；
        - 若位置非法，则抛出 ValueError。
    """
    get_position = _require_method(leo_satellite, "get_position")
    position = get_position()
    if not validate_llh_position(position):
        raise ValueError("leo_satellite position must be a valid LLH position dict.")
    return position


def _require_satellite_id(leo_satellite: Any) -> str:
    """
    读取并校验卫星 ID。

    输入参数：
        leo_satellite:
            卫星对象。当前只要求其至少具有 satellite_id 属性。
            示例：LEOSatellite 对象

    输出参数：
        无。

    返回值：
        str
        卫星唯一标识。
        示例："LEO_Polar_0_0"

    实现思路与功能说明：
        - 当前 access_selection.py 不依赖具体类类型，只依赖 satellite_id 属性；
        - 卫星 ID 必须为非空字符串；
        - 若卫星对象缺失 satellite_id，或其值非法，则抛出标准异常。
    """
    if not hasattr(leo_satellite, "satellite_id"):
        raise TypeError("leo_satellite must provide 'satellite_id' attribute.")

    satellite_id = getattr(leo_satellite, "satellite_id")
    if not isinstance(satellite_id, str) or not satellite_id.strip():
        raise ValueError("leo_satellite.satellite_id must be a non-empty string.")

    return satellite_id.strip()


def _require_candidate_info(candidate_info: Any) -> Dict[str, Any]:
    """
    校验单个候选信息字典是否符合当前版本约定。

    输入参数：
        candidate_info:
            待校验的候选信息对象。
            正确格式示例：
            {
                "satellite_id": "LEO_Polar_0_0",
                "elevation_deg": 35.2,
                "distance_m": 1240000.0,
                "satellite_position": {
                    "coordinate_type": "llh",
                    "longitude_deg": 120.0,
                    "latitude_deg": 35.0,
                    "altitude_m": 550000.0,
                },
                "selection_metric_value": 35.2,
            }

    输出参数：
        无。

    返回值：
        dict
        经过格式校验后的 candidate_info 原字典对象。

    实现思路与功能说明：
        - 统一 select_best_candidate_by_max_elevation() 对输入列表元素的校验方式；
        - 当前只校验本模块实际需要的关键字段；
        - 若字段缺失、类型非法或值非法，则抛出标准异常。
    """
    if not isinstance(candidate_info, dict):
        raise TypeError("Each candidate_info must be a dict.")

    required_keys = [
        "satellite_id",
        "elevation_deg",
        "distance_m",
        "satellite_position",
        "selection_metric_value",
    ]
    for key in required_keys:
        if key not in candidate_info:
            raise ValueError("candidate_info missing required key: '{0}'.".format(key))

    satellite_id = candidate_info["satellite_id"]
    if not isinstance(satellite_id, str) or not satellite_id.strip():
        raise ValueError("candidate_info['satellite_id'] must be a non-empty string.")

    _require_finite_real(candidate_info["elevation_deg"], "candidate_info['elevation_deg']")
    _require_finite_real(candidate_info["distance_m"], "candidate_info['distance_m']")
    _require_finite_real(
        candidate_info["selection_metric_value"],
        "candidate_info['selection_metric_value']",
    )

    satellite_position = candidate_info["satellite_position"]
    if not validate_llh_position(satellite_position):
        raise ValueError("candidate_info['satellite_position'] must be a valid LLH position dict.")

    return candidate_info


def _build_empty_access_result(selection_policy: str = "max_elevation") -> Dict[str, Any]:
    """
    构建“未选中任何服务卫星”的统一结果字典。

    输入参数：
        selection_policy: str
            当前接入选择策略名称。
            当前版本默认值为 "max_elevation"。
            示例："max_elevation"

    输出参数：
        无。

    返回值：
        dict
        统一的空选择结果字典。
        数据格式示例：
        {
            "is_selected": False,
            "selected_satellite_id": None,
            "selected_elevation_deg": None,
            "selected_distance_m": None,
            "selection_policy": "max_elevation",
            "visible_candidate_infos": [],
        }

    实现思路与功能说明：
        - “没有可见卫星”在当前版本中属于正常业务场景，而不是异常；
        - 该函数用于统一空结果的数据结构，避免组合函数中重复拼装字典。
    """
    if not isinstance(selection_policy, str) or not selection_policy.strip():
        raise ValueError("selection_policy must be a non-empty string.")

    return {
        "is_selected": False,
        "selected_satellite_id": None,
        "selected_elevation_deg": None,
        "selected_distance_m": None,
        "selection_policy": selection_policy,
        "visible_candidate_infos": [],
    }


def _build_access_result_from_candidate(
    best_candidate: Dict[str, Any],
    visible_candidate_infos: List[Dict[str, Any]],
    selection_policy: str = "max_elevation",
) -> Dict[str, Any]:
    """
    根据最佳候选和可见候选列表构建统一接入结果字典。

    输入参数：
        best_candidate: dict
            最佳候选信息字典。
            数据格式示例见 _require_candidate_info()。
        visible_candidate_infos: list
            全部满足最小仰角门限的候选信息列表。
            数据格式示例：
            [
                {
                    "satellite_id": "LEO_Polar_0_0",
                    "elevation_deg": 35.2,
                    "distance_m": 1240000.0,
                    "satellite_position": {...},
                    "selection_metric_value": 35.2,
                },
                {
                    "satellite_id": "LEO_Polar_0_1",
                    "elevation_deg": 21.5,
                    "distance_m": 1460000.0,
                    "satellite_position": {...},
                    "selection_metric_value": 21.5,
                },
            ]
        selection_policy: str
            当前接入策略名称。
            示例："max_elevation"

    输出参数：
        无。

    返回值：
        dict
        统一接入结果字典。
        数据格式示例：
        {
            "is_selected": True,
            "selected_satellite_id": "LEO_Polar_0_0",
            "selected_elevation_deg": 35.2,
            "selected_distance_m": 1240000.0,
            "selection_policy": "max_elevation",
            "visible_candidate_infos": [...],
        }

    实现思路与功能说明：
        - 统一最终结果结构，便于 scenario_helper.py 直接消费；
        - 当前版本不在此处做 Tx/Rx 波束选择；
        - 返回时对候选字典进行深拷贝，避免外部修改内部结果引用。
    """
    _require_candidate_info(best_candidate)

    if not isinstance(visible_candidate_infos, list):
        raise TypeError("visible_candidate_infos must be a list.")
    for candidate_info in visible_candidate_infos:
        _require_candidate_info(candidate_info)

    if not isinstance(selection_policy, str) or not selection_policy.strip():
        raise ValueError("selection_policy must be a non-empty string.")

    # todo start: 剩余服务时长切换 - 改为先构造结果字典
    # 作用：先构造统一结果，便于在剩余服务时长策略下追加服务时长字段。
    result = {
        "is_selected": True,
        "selected_satellite_id": best_candidate["satellite_id"],
        "selected_elevation_deg": float(best_candidate["elevation_deg"]),
        "selected_distance_m": float(best_candidate["distance_m"]),
        "selection_policy": selection_policy,
        "visible_candidate_infos": deepcopy(visible_candidate_infos),
    }
    # todo end: 剩余服务时长切换 - 改为先构造结果字典

    # todo start: 剩余服务时长切换 - 输出选中卫星的剩余服务时长
    # 作用：当候选星按剩余服务时长评估时，将最终选中卫星的剩余服务时长写入结果。
    if "remaining_service_time_s" in best_candidate:
        result["selected_remaining_service_time_s"] = float(best_candidate["remaining_service_time_s"])
    # todo end: 剩余服务时长切换 - 输出选中卫星的剩余服务时长

    return result


def evaluate_sat_candidate(terminal: Any, sat_satellite: Any) -> Dict[str, Any]:
    """
    评估单个终端与单颗卫星之间的基础接入几何指标，并返回候选信息字典。

    输入参数：
        terminal:
            终端对象。
            当前最小依赖接口：
                - get_position() -> dict
            位置字典示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 116.397,
                "latitude_deg": 39.908,
                "altitude_m": 50.0,
            }

        leo_satellite:
            LEO 卫星对象。
            当前最小依赖接口 / 属性：
                - satellite_id: str
                - get_position() -> dict
            卫星位置字典示例：
            {
                "coordinate_type": "llh",
                "longitude_deg": 120.0,
                "latitude_deg": 35.0,
                "altitude_m": 550000.0,
            }

    输出参数：
        无。

    返回值：
        dict
        候选信息字典 candidate_info。
        数据格式示例：
        {
            "satellite_id": "LEO_Polar_0_0",
            "elevation_deg": 35.2,
            "distance_m": 1240000.0,
            "satellite_position": {
                "coordinate_type": "llh",
                "longitude_deg": 120.0,
                "latitude_deg": 35.0,
                "altitude_m": 550000.0,
            },
            "selection_metric_value": 35.2,
        }

    实现思路与功能说明：
        - 读取并校验终端位置与卫星位置；
        - 读取并校验卫星 ID；
        - 复用 tool.py 中的 calc_elevation_angle_deg() 和 calc_distance_m()；
        - 当前第一版的选择指标为“最大仰角”，因此 selection_metric_value 直接等于 elevation_deg；
        - 当前函数只负责评估单个候选，不负责最小仰角门限过滤，也不负责服务关系写回。
    """
    terminal_position = _require_terminal_position(terminal)
    satellite_position = _require_satellite_position(sat_satellite)
    satellite_id = _require_satellite_id(sat_satellite)

    elevation_deg = calc_elevation_angle_deg(terminal_position, satellite_position)
    distance_m = calc_distance_m(terminal_position, satellite_position)

    candidate_info = {
        "satellite_id": satellite_id,
        "elevation_deg": float(elevation_deg),
        "distance_m": float(distance_m),
        "satellite_position": deepcopy(satellite_position),
        # 当前第一版固定按最大仰角选星，因此选择指标值直接等于仰角。
        # 后续若扩展为最大 SNR 或多指标联合选择，可在此处替换或新增字段。
        "selection_metric_value": float(elevation_deg),
    }
    return candidate_info


def filter_visible_sat_candidates(
        terminal: Any,
        satellite_list: Iterable[Any],
        min_elevation_deg: float = 0.0,
) -> List[Dict[str, Any]]:
    """
    对单个终端遍历多个 LEO / GEO候选，筛选所有满足最小仰角门限的候选卫星。

    输入参数：
        terminal:
            终端对象。
            当前最小依赖接口：
                - get_position() -> dict

        leo_satellite_list:
            LEO 卫星对象可迭代集合。
            数据格式示例：
            [leo_sat_0, leo_sat_1, leo_sat_2]

        min_elevation_deg: float, optional
            最小仰角门限，单位为度。
            默认值：0.0
            示例：0.0、5.0、10.0

    输出参数：
        无。

    返回值：
        list
        所有满足最小仰角门限的 candidate_info 列表。
        数据格式示例：
        [
            {
                "satellite_id": "LEO_Polar_0_0",
                "elevation_deg": 35.2,
                "distance_m": 1240000.0,
                "satellite_position": {...},
                "selection_metric_value": 35.2,
            },
            {
                "satellite_id": "LEO_Polar_0_2",
                "elevation_deg": 18.7,
                "distance_m": 1560000.0,
                "satellite_position": {...},
                "selection_metric_value": 18.7,
            },
        ]

    实现思路与功能说明：
        - 遍历输入的全部 LEO 候选对象；
        - 对每颗卫星调用 evaluate_leo_candidate() 形成统一候选信息字典；
        - 使用 candidate_info 中已经计算出的 elevation_deg 与 min_elevation_deg 比较，完成可见性过滤；
        - 当前版本保留原始遍历顺序，不在本函数中排序；
        - 当前版本内部会跳过 is_active == False 的卫星；
        - 需要注意：后续版本中，卫星的 is_active 字段可能被移除，或“活跃性过滤”职责可能上移到 scenario_helper.py；
          因此这里在代码中保留注释说明，便于后续统一职责时调整。
    """
    _require_finite_real(min_elevation_deg, "min_elevation_deg")

    if satellite_list is None:
        raise TypeError("leo_satellite_list must be an iterable, got None.")

    try:
        satellite_iterable = iter(satellite_list)
    except TypeError:
        raise TypeError("leo_satellite_list must be an iterable of LEO satellite objects.")

    visible_candidate_infos = []
    # a=[]
    for sat_satellite in satellite_iterable:
        # 当前第一版允许在 access_selection.py 内部跳过非活跃卫星。
        # 后续版本中：
        # 1. 该过滤职责可能上移到 scenario_helper.py；
        # 2. 卫星的 is_active 字段也可能被移除，届时所有卫星默认视为启用状态。
        if hasattr(sat_satellite, "is_active") and getattr(sat_satellite, "is_active") is False:
            continue
        # 这里计算候选卫星列表
        candidate_info = evaluate_sat_candidate(terminal, sat_satellite)
        # a.append(candidate_info["elevation_deg"])
        if 90 >= candidate_info["elevation_deg"] >= min_elevation_deg:
            visible_candidate_infos.append(candidate_info)
            # print(f"加入候选卫星列表的卫星ID是{candidate_info['satellite_id']},仰角：{candidate_info['elevation_deg']}")
    # for visible_candidate_info in visible_candidate_infos:
    #     print(
    #         f"卫星ID: {visible_candidate_info['satellite_id']}，对应仰角：{visible_candidate_info['elevation_deg']}(平台方法)")
    # visible_candidate_infos是计算出的原始列表，后续可以根据其他的判决规则对表进行排序
    # 对计算出的候选卫星列表按照仰角字段降序排列
    # print("a:",a)
    terminal.get_terminal_id()
    visible_candidate_infos_based_elevation = sorted(visible_candidate_infos, key=lambda x: x["elevation_deg"],
                                                     reverse=True)
    # 这里返回排序后的候选卫星列表，列表中第一个元素为最大仰角的卫星字典
    return visible_candidate_infos_based_elevation

def select_best_candidate_by_max_elevation(
    candidate_infos: Iterable[Dict[str, Any]],
    # todo start: 接入切换波束资源准入 - 增加候选准入回调
    # 作用：按原选星顺序惰性跳过无法提供完整默认波束的候选卫星。
    candidate_admissibility_callback: Optional[Callable[[Dict[str, Any]], bool]] = None,
    # todo end: 接入切换波束资源准入 - 增加候选准入回调
) -> Optional[Dict[str, Any]]:
    """
    从候选信息列表中按最大仰角规则选择最佳候选。

    输入参数：
        candidate_infos:
            已经完成最小仰角过滤的 candidate_info 可迭代集合。
            数据格式示例：
            [
                {
                    "satellite_id": "LEO_Polar_0_0",
                    "elevation_deg": 35.2,
                    "distance_m": 1240000.0,
                    "satellite_position": {...},
                    "selection_metric_value": 35.2,
                },
                {
                    "satellite_id": "LEO_Polar_0_1",
                    "elevation_deg": 35.2,
                    "distance_m": 1210000.0,
                    "satellite_position": {...},
                    "selection_metric_value": 35.2,
                },
            ]

        candidate_admissibility_callback: callable or None, optional
            候选准入回调，输入单个 candidate_info，返回该候选是否可用。
            默认值：None，表示不进行额外准入检查。
            输入格式示例：{"satellite_id": "LEO_Polar_0_0", ...}
            返回格式示例：True

    输出参数：
        无。

    返回值：
        dict or None
        - 若输入为空，则返回 None；
        - 若存在可准入候选，则返回排序最优候选的 candidate_info 字典副本；
        - 若回调拒绝全部候选，则返回 None。

        返回值示例：
        {
            "satellite_id": "LEO_Polar_0_1",
            "elevation_deg": 35.2,
            "distance_m": 1210000.0,
            "satellite_position": {...},
            "selection_metric_value": 35.2,
        }

    实现思路与功能说明：
        - 当前第一版主规则为“仰角最大优先”；
        - 当仰角完全相等时，按“距离更小优先”进行 tie-break；
        - 需要注意：该 tie-break 规则是当前第一版的实现约定，后续版本可能更改，代码中保留注释说明；
        - 若仰角和距离都完全相同，则保持原始顺序中的先出现者优先；
        - 严格排序后依次执行可选准入回调，返回第一颗准入成功的候选。
    """
    if candidate_infos is None:
        raise TypeError("candidate_infos must be an iterable, got None.")
    if candidate_admissibility_callback is not None and not callable(candidate_admissibility_callback):
        raise TypeError("candidate_admissibility_callback must be callable or None.")

    try:
        candidate_list = list(candidate_infos)
    except TypeError:
        raise TypeError("candidate_infos must be an iterable of candidate_info dicts.")

    if not candidate_list:
        return None

    for candidate_info in candidate_list:
        _require_candidate_info(candidate_info)

    # 当前第一版固定：
    # 1. 仰角更大优先；
    # 2. 若仰角完全相同，则距离更小优先；
    # 3. 若仰角和距离都相同，则保持原始顺序中的先出现者优先。
    # 后续若接入策略调整，可将 tie-break 改为 satellite_id 字典序优先或其他规则。
    # todo start: 接入切换波束资源准入 - 按严格顺序惰性检查候选
    # 作用：只检查到第一颗可准入卫星，避免为后续候选执行不必要的波束资源扫描。
    ordered_candidates = sorted(
        candidate_list,
        key=lambda item: (-item["elevation_deg"], item["distance_m"]),
    )
    for candidate_info in ordered_candidates:
        if candidate_admissibility_callback is None or candidate_admissibility_callback(candidate_info):
            return deepcopy(candidate_info)
    return None
    # todo end: 接入切换波束资源准入 - 按严格顺序惰性检查候选


# todo start: 剩余服务时长切换 - 计算并按服务时长选星
# 作用：根据接入对象和卫星的当前/上一时刻相对运动，估算当前覆盖关系剩余可服务时间。
def calculate_remaining_service_time_s(
        access_object: Any,
        satellite: Any,
        min_elevation_deg: float,
        time_step_s: float,
        static_remaining_service_time_s: Optional[float] = None,
) -> Optional[float]:
    """
    估算接入对象相对当前卫星的剩余服务时长。

    计算思路：
        1. 由最小仰角和卫星高度计算覆盖圆半径；
        2. 由当前位置计算接入对象相对卫星星下点的位置；
        3. 由当前/上一时刻相对位置估算相对运动速度；
        4. 用匀速近似求接入对象离开覆盖圆的时间。
    """
    _require_finite_real(min_elevation_deg, "min_elevation_deg")
    _require_finite_real(time_step_s, "time_step_s")

    if time_step_s <= 0.0 or min_elevation_deg < 0.0 or min_elevation_deg >= 90.0:
        return None

    object_now = _require_terminal_position(access_object)
    satellite_now = _require_satellite_position(satellite)
    object_prev = getattr(access_object, "previous_position", None)
    satellite_prev = getattr(satellite, "previous_position", None)

    if not validate_llh_position(object_prev) or not validate_llh_position(satellite_prev):
        return None

    earth_radius_m = 6371000.0
    altitude_m = float(satellite_now["altitude_m"])
    if altitude_m <= 0.0:
        return None

    min_elevation_rad = math.radians(float(min_elevation_deg))
    coverage_arg = (earth_radius_m / (earth_radius_m + altitude_m)) * math.cos(min_elevation_rad)
    coverage_arg = max(-1.0, min(1.0, coverage_arg))
    coverage_radius_rad = math.acos(coverage_arg) - min_elevation_rad
    if not math.isfinite(coverage_radius_rad) or coverage_radius_rad <= 0.0:
        return None

    reference_lat_rad = math.radians(float(satellite_now["latitude_deg"]))

    def _wrap_to_pi(angle_rad: float) -> float:
        return (angle_rad + math.pi) % (2.0 * math.pi) - math.pi

    def _relative_vector_rad(object_position: Dict[str, Any], satellite_position: Dict[str, Any]):
        object_lon_rad = math.radians(float(object_position["longitude_deg"]))
        object_lat_rad = math.radians(float(object_position["latitude_deg"]))
        satellite_lon_rad = math.radians(float(satellite_position["longitude_deg"]))
        satellite_lat_rad = math.radians(float(satellite_position["latitude_deg"]))
        delta_lon_rad = _wrap_to_pi(object_lon_rad - satellite_lon_rad)
        delta_lat_rad = object_lat_rad - satellite_lat_rad
        return (
            delta_lon_rad * math.cos(reference_lat_rad),
            delta_lat_rad,
        )

    r_now = _relative_vector_rad(object_now, satellite_now)
    r_prev = _relative_vector_rad(object_prev, satellite_prev)
    v_rel = (
        (r_now[0] - r_prev[0]) / float(time_step_s),
        (r_now[1] - r_prev[1]) / float(time_step_s),
    )

    r_norm = math.sqrt(r_now[0] * r_now[0] + r_now[1] * r_now[1])
    if r_norm > coverage_radius_rad:
        return 0.0

    static_time = None
    if _is_finite_real(static_remaining_service_time_s) and static_remaining_service_time_s > 0.0:
        static_time = float(static_remaining_service_time_s)

    a_value = v_rel[0] * v_rel[0] + v_rel[1] * v_rel[1]
    if a_value <= 1.0e-18:
        return static_time

    b_value = 2.0 * (r_now[0] * v_rel[0] + r_now[1] * v_rel[1])
    c_value = r_norm * r_norm - coverage_radius_rad * coverage_radius_rad
    discriminant = b_value * b_value - 4.0 * a_value * c_value
    if discriminant < 0.0:
        return None

    sqrt_discriminant = math.sqrt(discriminant)
    roots = [
        (-b_value - sqrt_discriminant) / (2.0 * a_value),
        (-b_value + sqrt_discriminant) / (2.0 * a_value),
    ]
    positive_roots = [root for root in roots if root > 1.0e-9 and math.isfinite(root)]
    if positive_roots:
        return min(positive_roots)

    if r_norm < coverage_radius_rad:
        return static_time
    return 0.0


def select_best_candidate_by_remaining_service_time(
        candidate_infos: Iterable[Dict[str, Any]],
        access_object: Any,
        satellite_lookup: Callable[[str], Any],
        min_elevation_deg: float,
        time_step_s: float,
        service_time_param_getter: Optional[Callable[[Any], Optional[Dict[str, Any]]]] = None,
        # todo start: 接入切换波束资源准入 - 增加候选准入回调
        # 作用：完成全部候选的服务时长评估后，按原策略顺序惰性检查波束资源。
        candidate_admissibility_callback: Optional[Callable[[Dict[str, Any]], bool]] = None,
        # todo end: 接入切换波束资源准入 - 增加候选准入回调
) -> Optional[Dict[str, Any]]:
    """
    在可见候选卫星中，按剩余服务时长最大选择目标卫星。

    输入参数：
        candidate_infos:
            已完成可见性过滤的 candidate_info 可迭代集合。
            格式示例：[{"satellite_id": "LEO_Polar_0_0", "elevation_deg": 35.2, ...}]
        access_object:
            待接入或切换的终端、测控站对象。
            示例：FlyingTerminal 对象
        satellite_lookup: callable
            按卫星 ID 返回卫星对象的回调。
            输入格式示例："LEO_Polar_0_0"
            返回格式示例：LEOSatellite 对象
        min_elevation_deg: float
            计算剩余服务时长使用的最小仰角，单位为度。
            示例：10.0
        time_step_s: float
            仿真时间步长，单位为秒。
            示例：1.0
        service_time_param_getter: callable or None, optional
            返回卫星服务时长参数字典的回调。
            输入格式示例：LEOSatellite 对象
            返回格式示例：{"static_remaining_service_time_s": 120.0}
        candidate_admissibility_callback: callable or None, optional
            候选准入回调，输入已补充剩余服务时长的 candidate_info，返回候选是否可用。
            默认值：None，表示不进行额外准入检查。
            返回格式示例：True

    输出参数：
        无。

    返回值：
        dict or None
        - 返回严格排序后第一颗可准入候选的 candidate_info 字典副本；
        - 无可评估候选或全部候选均被拒绝时返回 None。
        格式示例：
        {"satellite_id": "LEO_Polar_0_0", "remaining_service_time_s": 120.0, ...}

    实现思路与功能说明：
        - 先为全部可评估候选计算一次剩余服务时长；
        - 再按剩余时长、仰角降序和距离升序形成稳定顺序；
        - 最后按顺序惰性执行可选准入回调，返回第一颗准入成功的候选。
    """
    if candidate_infos is None:
        raise TypeError("candidate_infos must be an iterable, got None.")
    if not callable(satellite_lookup):
        raise TypeError("satellite_lookup must be callable.")
    if candidate_admissibility_callback is not None and not callable(candidate_admissibility_callback):
        raise TypeError("candidate_admissibility_callback must be callable or None.")

    candidate_list = list(candidate_infos)
    if not candidate_list:
        return None

    evaluated_candidates = []
    for candidate_info in candidate_list:
        _require_candidate_info(candidate_info)
        satellite_id = candidate_info["satellite_id"]
        satellite = satellite_lookup(satellite_id)
        if satellite is None:
            continue

        service_time_params = {}
        if callable(service_time_param_getter):
            service_time_params = service_time_param_getter(satellite) or {}
        if not isinstance(service_time_params, dict):
            service_time_params = {}

        remaining_service_time_s = calculate_remaining_service_time_s(
            access_object=access_object,
            satellite=satellite,
            min_elevation_deg=min_elevation_deg,
            time_step_s=time_step_s,
            static_remaining_service_time_s=service_time_params.get("static_remaining_service_time_s"),
        )
        if remaining_service_time_s is None:
            continue

        enriched_candidate = deepcopy(candidate_info)
        enriched_candidate["remaining_service_time_s"] = float(remaining_service_time_s)
        enriched_candidate["selection_metric_value"] = float(remaining_service_time_s)
        evaluated_candidates.append(enriched_candidate)

    if not evaluated_candidates:
        return None

    # todo start: 接入切换波束资源准入 - 按严格顺序惰性检查候选
    # 作用：服务时长只全量计算一次，资源检查仅执行到第一颗可准入卫星。
    ordered_candidates = sorted(
        evaluated_candidates,
        key=lambda item: (
            -item["remaining_service_time_s"],
            -item["elevation_deg"],
            item["distance_m"],
        ),
    )
    for candidate_info in ordered_candidates:
        if candidate_admissibility_callback is None or candidate_admissibility_callback(candidate_info):
            return deepcopy(candidate_info)
    return None
    # todo end: 接入切换波束资源准入 - 按严格顺序惰性检查候选
# todo end: 剩余服务时长切换 - 计算并按服务时长选星


def terminal_handover(
        terminal: Any,
        satellite_list: Iterable[Any],
        min_elevation_deg: float = 0.0,
        # todo start: 剩余服务时长切换 - 扩展切换入口参数
        # 作用：新增策略名称、卫星查找回调、参数读取回调和时间步长，原调用方式不受影响。
        selection_policy: str = "max_elevation",
        satellite_lookup: Optional[Callable[[str], Any]] = None,
        service_time_param_getter: Optional[Callable[[Any], Optional[Dict[str, Any]]]] = None,
        time_step_s: float = 1.0,
        remaining_service_time_min_elevation_deg: Optional[float] = None,
        # todo end: 剩余服务时长切换 - 扩展切换入口参数
        # todo start: 接入切换波束资源准入 - 透传候选准入回调
        # 作用：切换选星时按策略顺序惰性过滤波束资源不足的候选。
        candidate_admissibility_callback: Optional[Callable[[Dict[str, Any]], bool]] = None,
        # todo end: 接入切换波束资源准入 - 透传候选准入回调
) -> Dict[str, Any]:
    # todo start: 剩余服务时长切换 - 扩展切换入口参数
    # 作用：让切换入口支持最大仰角和剩余服务时长两种策略，默认仍保持原最大仰角逻辑。
    if not isinstance(selection_policy, str) or not selection_policy.strip():
        raise ValueError("selection_policy must be a non-empty string.")
    selection_policy = selection_policy.strip()
    # todo end: 剩余服务时长切换 - 扩展切换入口参数

    # 这里的候选卫星列表是按仰角降序排列的
    visible_candidate_infos = filter_visible_sat_candidates(
        terminal=terminal,
        satellite_list=satellite_list,
        min_elevation_deg=min_elevation_deg,
    )

    if not visible_candidate_infos:
        empty_result = _build_empty_access_result(selection_policy=selection_policy)
        empty_result["visible_candidate_infos"] = []
        return empty_result

    # todo start: 剩余服务时长切换 - 选择切换选星策略
    # 作用：剩余服务时长策略需要额外的卫星查找函数和时间步长；原策略不受影响。
    if selection_policy == "remaining_service_time":
        if satellite_lookup is None:
            raise ValueError("satellite_lookup is required when selection_policy is remaining_service_time.")
        service_time_min_elevation_deg = (
            remaining_service_time_min_elevation_deg
            if remaining_service_time_min_elevation_deg is not None
            else min_elevation_deg
        )
        best_candidate = select_best_candidate_by_remaining_service_time(
            candidate_infos=visible_candidate_infos,
            access_object=terminal,
            satellite_lookup=satellite_lookup,
            min_elevation_deg=service_time_min_elevation_deg,
            time_step_s=time_step_s,
            service_time_param_getter=service_time_param_getter,
            candidate_admissibility_callback=candidate_admissibility_callback,
        )
    else:
        best_candidate = select_best_candidate_by_max_elevation(
            visible_candidate_infos,
            candidate_admissibility_callback=candidate_admissibility_callback,
        )
    # todo end: 剩余服务时长切换 - 选择切换选星策略

    if best_candidate is None:
        empty_result = _build_empty_access_result(selection_policy=selection_policy)
        empty_result["visible_candidate_infos"] = deepcopy(visible_candidate_infos)
        return empty_result

    # print(f"终端{terminal.get_terminal_id()}从卫星{terminal.get_serving_satellite_id()}切换至卫星{best_candidate['satellite_id']}")

    # todo start: 剩余服务时长切换 - 按策略选择目标卫星
    # 作用：把所选策略名称写入统一切换结果，便于日志和后续结果检查。
    return _build_access_result_from_candidate(
        best_candidate=best_candidate,
        visible_candidate_infos=visible_candidate_infos,
        selection_policy=selection_policy,
    )
    # todo end: 剩余服务时长切换 - 按策略选择目标卫星

def select_serving_sat_for_terminal(
    terminal: Any,
    satellite_list: Iterable[Any],
    min_elevation_deg: float = 0.0,
    # todo start: 接入切换波束资源准入 - 透传候选准入回调
    # 作用：初始接入选星时按仰角顺序惰性过滤波束资源不足的候选。
    candidate_admissibility_callback: Optional[Callable[[Dict[str, Any]], bool]] = None,
    # todo end: 接入切换波束资源准入 - 透传候选准入回调
) -> Dict[str, Any]:
    """
    面向单个终端，在多个 LEO 候选中完成当前简单框架所需的整体服务卫星选择。

    输入参数：
        terminal:
            终端对象。
            当前最小依赖接口：
                - get_position() -> dict

        leo_satellite_list:
            LEO 卫星对象可迭代集合。
            数据格式示例：
            [leo_sat_0, leo_sat_1, leo_sat_2]

        min_elevation_deg: float, optional
            最小仰角门限，单位为度。
            默认值：0.0
            示例：0.0、5.0、10.0

        candidate_admissibility_callback: callable or None, optional
            候选准入回调，输入单个 candidate_info，返回该候选是否可用。
            默认值：None，表示保持原选星行为。
            输入格式示例：{"satellite_id": "LEO_Polar_0_0", ...}
            返回格式示例：True

    输出参数：
        无。

    返回值：
        dict
        统一 access_result 结果字典。

        选中成功示例：
        {
            "is_selected": True,
            "selected_satellite_id": "LEO_Polar_0_1",
            "selected_elevation_deg": 35.2,
            "selected_distance_m": 1210000.0,
            "selection_policy": "max_elevation",
            "visible_candidate_infos": [...],
        }

        无可见卫星示例：
        {
            "is_selected": False,
            "selected_satellite_id": None,
            "selected_elevation_deg": None,
            "selected_distance_m": None,
            "selection_policy": "max_elevation",
            "visible_candidate_infos": [],
        }

    实现思路与功能说明：
        - 先调用 filter_visible_leo_candidates() 获取全部可见候选；
        - 再调用 select_best_candidate_by_max_elevation() 选择第一颗可准入候选；
        - 若没有可见候选或可见候选均未通过准入，则返回统一空结果，而不是抛异常；
        - 当前固定 selection_policy 为 "max_elevation"；
    """
    selection_policy = "max_elevation"

    visible_candidate_infos = filter_visible_sat_candidates(
        terminal=terminal,
        satellite_list=satellite_list,
        min_elevation_deg=min_elevation_deg,
    )


    if not visible_candidate_infos:
        empty_result = _build_empty_access_result(selection_policy=selection_policy)
        empty_result["visible_candidate_infos"] = []
        return empty_result

    best_candidate = select_best_candidate_by_max_elevation(
        visible_candidate_infos,
        candidate_admissibility_callback=candidate_admissibility_callback,
    )
    if best_candidate is None:
        empty_result = _build_empty_access_result(selection_policy=selection_policy)
        empty_result["visible_candidate_infos"] = deepcopy(visible_candidate_infos)
        return empty_result

    return _build_access_result_from_candidate(
        best_candidate=best_candidate,
        visible_candidate_infos=visible_candidate_infos,
        selection_policy=selection_policy,
    )


# todo start: 测控站接入切换 - 飞行终端选择服务测控站
# 作用：从可服务当前飞行终端的测控站中，选择仰角最大且距离更近的服务测控站。
def select_serving_ttc_station_for_flying_terminal(
    flying_terminal: Any,
    ttc_station_list: Iterable[Any],
    fly_min_elevation_deg: float = 0.0,
) -> Dict[str, Any]:
    """
    为单个飞行终端选择服务测控站，只计算并返回结果，不写回实体状态。

    物理实现流程：
        1. 读取飞行终端当前位置；
        2. 遍历全部测控站，跳过未启用的测控站；
        3. 将测控站作为地面观察点，将飞行终端作为空中目标点；
        4. 计算测控站看向飞行终端的仰角和双方三维直线距离；
        5. 保留仰角不小于 fly_min_elevation_deg 的可见测控站；
        6. 优先选择仰角最大的测控站；仰角相同时选择距离更近的测控站；
        7. 返回统一的选择结果，不修改飞行终端或测控站对象。
    """
    _require_finite_real(fly_min_elevation_deg, "fly_min_elevation_deg")
    fly_min_elevation_deg = float(fly_min_elevation_deg)
    if not 0.0 <= fly_min_elevation_deg <= 90.0:
        raise ValueError("fly_min_elevation_deg must be within [0, 90].")

    flying_terminal_position = _require_terminal_position(flying_terminal)

    if ttc_station_list is None:
        raise TypeError("ttc_station_list must be an iterable, got None.")
    try:
        ttc_station_iterable = iter(ttc_station_list)
    except TypeError:
        raise TypeError("ttc_station_list must be an iterable of TTC station objects.")

    visible_candidate_infos = []
    for ttc_station in ttc_station_iterable:
        if hasattr(ttc_station, "is_active") and getattr(ttc_station, "is_active") is False:
            continue

        get_station_id = _require_method(ttc_station, "get_station_id")
        ttc_station_id = get_station_id()
        if not isinstance(ttc_station_id, str) or not ttc_station_id.strip():
            raise ValueError("TTC station ID must be a non-empty string.")
        ttc_station_id = ttc_station_id.strip()

        ttc_station_position = _require_terminal_position(ttc_station)
        elevation_deg = calc_elevation_angle_deg(
            ttc_station_position,
            flying_terminal_position,
        )
        distance_m = calc_distance_m(
            ttc_station_position,
            flying_terminal_position,
        )
        _require_finite_real(elevation_deg, "elevation_deg")
        _require_finite_real(distance_m, "distance_m")

        if fly_min_elevation_deg <= elevation_deg <= 90.0:
            visible_candidate_infos.append(
                {
                    "ttc_station_id": ttc_station_id,
                    "elevation_deg": float(elevation_deg),
                    "distance_m": float(distance_m),
                    "ttc_station_position": deepcopy(ttc_station_position),
                    "selection_metric_value": float(elevation_deg),
                }
            )

    visible_candidate_infos = sorted(
        visible_candidate_infos,
        key=lambda item: (-item["elevation_deg"], item["distance_m"]),
    )

    if not visible_candidate_infos:
        return {
            "is_selected": False,
            "selected_ttc_station_id": None,
            "selected_elevation_deg": None,
            "selected_distance_m": None,
            "selection_policy": "max_elevation",
            "visible_candidate_infos": [],
        }

    best_candidate = visible_candidate_infos[0]
    return {
        "is_selected": True,
        "selected_ttc_station_id": best_candidate["ttc_station_id"],
        "selected_elevation_deg": best_candidate["elevation_deg"],
        "selected_distance_m": best_candidate["distance_m"],
        "selection_policy": "max_elevation",
        "visible_candidate_infos": deepcopy(visible_candidate_infos),
    }
# todo end: 测控站接入切换 - 飞行终端选择服务测控站


# todo start: 测控站接入切换 - 飞行终端测控站切换触发判断
# 作用：根据当前服务测控站看向飞行终端的实时仰角，判断是否触发测控站切换。
def whether_flying_terminal_trigger_ttc_handover(
    flying_terminal: Any,
    serving_ttc_station: Any,
    fly_min_elevation_deg: float = 0.0,
) -> bool:
    """
    判断飞行终端当前是否需要切换服务测控站，只返回布尔值，不写回实体状态。

    物理实现流程：
        1. 读取当前服务测控站位置和飞行终端位置；
        2. 将当前服务测控站作为地面观察点，将飞行终端作为空中目标点；
        3. 计算测控站看向飞行终端的实时仰角；
        4. 仰角小于或等于 fly_min_elevation_deg 时返回 True，表示触发切换；
        5. 仰角大于门限时返回 False，表示继续保持当前服务关系。
    """
    _require_finite_real(fly_min_elevation_deg, "fly_min_elevation_deg")
    fly_min_elevation_deg = float(fly_min_elevation_deg)
    if not 0.0 <= fly_min_elevation_deg <= 90.0:
        raise ValueError("fly_min_elevation_deg must be within [0, 90].")

    flying_terminal_position = _require_terminal_position(flying_terminal)
    serving_ttc_station_position = _require_terminal_position(serving_ttc_station)
    current_elevation_deg = calc_elevation_angle_deg(
        serving_ttc_station_position,
        flying_terminal_position,
    )
    _require_finite_real(current_elevation_deg, "current_elevation_deg")
    return current_elevation_deg <= fly_min_elevation_deg
# todo end: 测控站接入切换 - 飞行终端测控站切换触发判断


__all__ = [
    "evaluate_sat_candidate",
    "filter_visible_sat_candidates",
    # todo start: 剩余服务时长切换 - 导出新增策略函数
    # 作用：让 ScenarioHelper 能显式导入剩余服务时长计算和选星函数。
    "calculate_remaining_service_time_s",
    "select_best_candidate_by_remaining_service_time",
    # todo end: 剩余服务时长切换 - 导出新增策略函数
    "select_best_candidate_by_max_elevation",
    "select_serving_sat_for_terminal",
    "terminal_handover",
    # todo start: 测控站接入切换 - 导出飞行终端测控站算法函数
    # 作用：允许 ScenarioHelper 显式导入飞行终端的测控站选择和切换触发判断函数。
    "select_serving_ttc_station_for_flying_terminal",
    "whether_flying_terminal_trigger_ttc_handover",
    # todo end: 测控站接入切换 - 导出飞行终端测控站算法函数
]
