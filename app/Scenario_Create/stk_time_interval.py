"""STK11/Python3.8共用的显式时间区间写入与读回校验。

只处理COM参数和时间边界，不修改场景时长、轨道历元、传播器或步长。
创建和链路展示分别决定各自所需范围，避免两条路径重复实现兼容逻辑。
"""
import math

from comtypes.automation import VARIANT


def _seconds(root, value, date_format):
    return float(root.ConversionUtility.ConvertDate(date_format, "EpSec", str(value)))


def _expected_bounds(root, start, stop, context):
    date_format = root.UnitPreferences.GetCurrentUnitAbbrv("DateFormat")
    expected = (_seconds(root, start, date_format), _seconds(root, stop, date_format))
    if not all(math.isfinite(value) for value in expected) or expected[1] <= expected[0]:
        raise ValueError(f"{context}：结束时间必须晚于开始时间，申请区间 {start} -> {stop}")
    return date_format, expected


def _verify_bounds(root, interval, start, stop, date_format, expected, context):
    actual_start, actual_stop = interval.FindStartTime(), interval.FindStopTime()
    actual = (_seconds(root, actual_start, date_format), _seconds(root, actual_stop, date_format))
    if (not all(math.isfinite(value) for value in actual) or actual[1] <= actual[0]
            or any(not math.isclose(value, target, rel_tol=0, abs_tol=1e-6)
                   for value, target in zip(actual, expected))):
        raise RuntimeError(
            f"{context}：STK实际传播区间与申请不一致，"
            f"申请 {start} -> {stop}；实际 {actual_start} -> {actual_stop}"
        )
    return actual


def set_explicit_interval_checked(root, interval, start, stop, context="卫星传播"):
    """分别保活两个VARIANT，写入后立即核对实际边界，返回EpSec起止秒数。

    Python3.8/comtypes直接转换两个字符串时可能把开始值也转换为结束值。
    必须保留独立变量，不能改回裸字符串，也不能以内联临时参数替代。
    """
    date_format, expected = _expected_bounds(root, start, stop, context)
    start_arg = VARIANT(start)
    stop_arg = VARIANT(stop)
    interval.SetExplicitInterval(start_arg, stop_arg)
    return _verify_bounds(root, interval, start, stop, date_format, expected, context)


def verify_interval_checked(root, interval, start, stop, context="卫星传播"):
    """传播完成或错误恢复后只核对区间，不再次写入或掩盖不一致。"""
    date_format, expected = _expected_bounds(root, start, stop, context)
    return _verify_bounds(root, interval, start, stop, date_format, expected, context)
