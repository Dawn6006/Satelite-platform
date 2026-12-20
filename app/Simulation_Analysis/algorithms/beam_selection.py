"""
beam_selection.py
=================

无状态的波束选择算法模块。

当前版本只实现一条简单规则：
按卫星返回的波束顺序，选择第一个 beam_type 为 "service" 且 is_active 为 True 的波束。

说明：
    1. 本模块只负责选择，不负责修改终端或波束状态；
    2. “一个波束服务一个终端”的约束由上层在分配/释放阶段维护；
    3. 后续若引入更复杂的资源分配策略，可在本模块继续扩展。
"""

from typing import Any, Optional


def select_first_available_tx_beam_for_terminal(terminal: Any, satellite: Any) -> Optional[Any]:
    """
    为终端从目标卫星中按顺序选择第一个可用的 service 发射波束。

    输入参数：
        terminal : Any
            终端对象。当前版本中该参数主要用于保留统一接口形式，
            便于后续把终端状态纳入波束选择规则。
            数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

        satellite : Any
            已经确定的服务卫星对象。
            需要提供 get_all_tx_beams() 方法。
            数据格式示例：LEOSatellite(...) 或 GEOSatellite(...)。

    返回值：
        Optional[Any]
            若存在可用发射波束，则返回选中的 TransmitBeam 对象；
            若不存在可用波束，则返回 None。
            数据格式示例：TransmitBeam(...) 或 None。

    功能说明：
        - 当前仅选择 beam_type == "service" 的发射波束；
        - 暂时不选择 signaling 波束；
        - 本函数只负责选择，不修改终端或波束状态。

    实现思路：
        - 遍历 satellite.get_all_tx_beams() 返回的发射波束；
        - 找到第一个 service 且 is_active 为 True 的波束并返回；
        - 若没有可用波束，则返回 None。
    """
    _ = terminal

    for beam in satellite.get_all_tx_beams():
        if beam.beam_type == "service" and beam.is_active is True:
            return beam

    return None


def select_first_available_rx_beam_for_terminal(terminal: Any, satellite: Any) -> Optional[Any]:
    """
    为终端从目标卫星中按顺序选择第一个可用的 service 接收波束。

    输入参数：
        terminal : Any
            终端对象。当前版本中该参数主要用于保留统一接口形式，
            便于后续把终端状态纳入波束选择规则。
            数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

        satellite : Any
            已经确定的服务卫星对象。
            需要提供 get_all_rx_beams() 方法。
            数据格式示例：LEOSatellite(...) 或 GEOSatellite(...)。

    返回值：
        Optional[Any]
            若存在可用接收波束，则返回选中的 ReceiveBeam 对象；
            若不存在可用波束，则返回 None。
            数据格式示例：ReceiveBeam(...) 或 None。

    功能说明：
        - 当前仅选择 beam_type == "service" 的接收波束；
        - 暂时不选择 signaling 波束；
        - 本函数只负责选择，不修改终端或波束状态。

    实现思路：
        - 遍历 satellite.get_all_rx_beams() 返回的接收波束；
        - 找到第一个 service 且 is_active 为 True 的波束并返回；
        - 若没有可用波束，则返回 None。
    """
    _ = terminal

    for beam in satellite.get_all_rx_beams():
        if beam.beam_type == "service" and beam.is_active is True:
            return beam

    return None


def select_least_loaded_available_signaling_tx_beam_for_terminal(terminal: Any, satellite: Any) -> Optional[Any]:
    """
    为终端从目标卫星中选择负载最轻的可用 signaling 发射波束。

    输入参数：
        terminal : Any
            终端对象。当前版本中该参数主要用于保留统一接口形式，
            便于后续把终端状态纳入信令波束选择规则。
            数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

        satellite : Any
            已经确定的服务卫星对象。
            需要提供 get_all_tx_beams() 方法。
            数据格式示例：LEOSatellite(system_id="XW")。

    返回值：
        Optional[Any]
            若存在可用信令发射波束，则返回选中的 TransmitBeam 对象；
            若不存在可用信令发射波束，则返回 None。
            数据格式示例：TransmitBeam(beam_type="signaling") 或 None。

    功能说明：
        - 仅选择 beam_type == "signaling" 的发射波束；
        - 当前会检查 is_active 是否为 True，为后续更复杂规则保留扩展入口；
        - 采用均衡负载原则，优先选择 served_terminal_ids 数量最少的波束；
        - 本函数只负责选择，不修改终端或波束状态。

    实现思路：
        - 遍历 satellite.get_all_tx_beams() 返回的发射波束；
        - 跳过非 signaling 或 is_active 不为 True 的波束；
        - 比较各候选波束当前服务终端数量，返回负载最轻的波束；
        - 若负载相同，保留卫星返回顺序中最先出现的波束。
    """
    _ = terminal

    selected_beam = None
    selected_terminal_count = None
    for beam in satellite.get_all_tx_beams():
        if beam.beam_type != "signaling" or beam.is_active is not True:
            continue

        served_terminal_ids = getattr(beam, "served_terminal_ids", []) or []
        served_terminal_count = len(served_terminal_ids)
        if selected_beam is None or served_terminal_count < selected_terminal_count:
            selected_beam = beam
            selected_terminal_count = served_terminal_count

    return selected_beam


def select_least_loaded_available_signaling_rx_beam_for_terminal(terminal: Any, satellite: Any) -> Optional[Any]:
    """
    为终端从目标卫星中选择负载最轻的可用 signaling 接收波束。

    输入参数：
        terminal : Any
            终端对象。当前版本中该参数主要用于保留统一接口形式，
            便于后续把终端状态纳入信令波束选择规则。
            数据格式示例：FlyingTerminal(...) 或 FixedTerminal(...)。

        satellite : Any
            已经确定的服务卫星对象。
            需要提供 get_all_rx_beams() 方法。
            数据格式示例：LEOSatellite(system_id="XW")。

    返回值：
        Optional[Any]
            若存在可用信令接收波束，则返回选中的 ReceiveBeam 对象；
            若不存在可用信令接收波束，则返回 None。
            数据格式示例：ReceiveBeam(beam_type="signaling") 或 None。

    功能说明：
        - 仅选择 beam_type == "signaling" 的接收波束；
        - 当前会检查 is_active 是否为 True，为后续更复杂规则保留扩展入口；
        - 采用均衡负载原则，优先选择 served_terminal_ids 数量最少的波束；
        - 本函数只负责选择，不修改终端或波束状态。

    实现思路：
        - 遍历 satellite.get_all_rx_beams() 返回的接收波束；
        - 跳过非 signaling 或 is_active 不为 True 的波束；
        - 比较各候选波束当前服务终端数量，返回负载最轻的波束；
        - 若负载相同，保留卫星返回顺序中最先出现的波束。
    """
    _ = terminal

    selected_beam = None
    selected_terminal_count = None
    for beam in satellite.get_all_rx_beams():
        if beam.beam_type != "signaling" or beam.is_active is not True:
            continue

        served_terminal_ids = getattr(beam, "served_terminal_ids", []) or []
        served_terminal_count = len(served_terminal_ids)
        if selected_beam is None or served_terminal_count < selected_terminal_count:
            selected_beam = beam
            selected_terminal_count = served_terminal_count

    return selected_beam