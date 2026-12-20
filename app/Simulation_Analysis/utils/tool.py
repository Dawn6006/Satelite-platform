"""
tool.py

系统级卫星通信仿真项目中的无状态底层工具模块。

当前版本定位：
1. 提供位置与 pointing_direction 的基础格式校验；
2. 提供 LLH 与 ECEF 之间的坐标转换；
3. 提供距离、仰角、方位角、离轴角等基础几何计算；
4. 为 channel.py、scenario_helper.py 等上层模块提供可复用的纯函数接口。

当前版本说明：
- 兼容 Python 3.8；
- 仅实现当前版本推荐的最小实现集；
- 不封装自定义异常类；
- 校验函数返回 bool；
- 核心计算函数遇到非法输入时抛出标准异常（TypeError / ValueError）。
"""

import math


# ==============================
# WGS84 常量定义
# ==============================
# 说明：
# - 所有 LLH <-> ECEF 转换均基于 WGS84 椭球模型；
# - 长度单位统一为米。
WGS84_A_M = 6378137.0
WGS84_F = 1.0 / 298.257223563
WGS84_B_M = WGS84_A_M * (1.0 - WGS84_F)
WGS84_E2 = WGS84_F * (2.0 - WGS84_F)
WGS84_EP2 = (WGS84_A_M ** 2 - WGS84_B_M ** 2) / (WGS84_B_M ** 2)


# ==============================
# 内部辅助函数（非对外最小接口）
# ==============================

def _is_real_number(value):
    """
    判断输入是否为有限实数。

    输入参数：
    - value: 任意对象

    输出参数：
    - 无

    返回值：
    - bool

    数据格式示例：
    - 输入：1.0 -> True
    - 输入：0 -> True
    - 输入: True -> False
    - 输入: float("nan") -> False

    实现思路：
    - 只接受 int / float；
    - 显式排除 bool（因为 bool 是 int 的子类）；
    - 要求数值是有限值，避免 nan / inf 进入后续几何计算。
    """
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _require_valid_llh_position(position_llh):
    """
    对 LLH 位置字典做严格校验；若非法则抛出异常。

    输入参数：
    - position_llh: dict
      LLH 结构化字典，例如：
      {
          "coordinate_type": "llh",
          "longitude_deg": 116.4,
          "latitude_deg": 39.9,
          "altitude_m": 50.0,
      }

    输出参数：
    - 无

    返回值：
    - 无；校验通过则正常返回，失败则抛异常。

    数据格式示例：
    - 合法输入：见上方 LLH 字典
    - 非法输入：{"longitude_deg": 10.0}

    实现思路：
    - 复用 validate_llh_position() 做布尔判断；
    - 若失败，再进一步根据常见错误类型给出更明确的异常信息，便于上层定位问题。
    """
    if not isinstance(position_llh, dict):
        raise TypeError("position_llh must be a dict.")

    required_keys = [
        "coordinate_type",
        "longitude_deg",
        "latitude_deg",
        "altitude_m",
    ]
    for key in required_keys:
        if key not in position_llh:
            raise ValueError("position_llh is missing required key: {}".format(key))

    if position_llh.get("coordinate_type") != "llh":
        raise ValueError("position_llh['coordinate_type'] must be 'llh'.")

    longitude_deg = position_llh.get("longitude_deg")
    latitude_deg = position_llh.get("latitude_deg")
    altitude_m = position_llh.get("altitude_m")

    if not _is_real_number(longitude_deg):
        raise TypeError("position_llh['longitude_deg'] must be a finite real number.")
    if not _is_real_number(latitude_deg):
        raise TypeError("position_llh['latitude_deg'] must be a finite real number.")
    if not _is_real_number(altitude_m):
        raise TypeError("position_llh['altitude_m'] must be a finite real number.")

    if not (-180.0 <= float(longitude_deg) <= 180.0):
        raise ValueError("longitude_deg must be in [-180, 180].")
    if not (-90.0 <= float(latitude_deg) <= 90.0):
        raise ValueError("latitude_deg must be in [-90, 90].")


def _require_valid_ecef_vector(vector, vector_name="vector"):
    """
    对三维向量做严格校验；若非法则抛出异常。

    输入参数：
    - vector: tuple / list
      三维向量，例如：(1.0, 2.0, 3.0)
    - vector_name: str
      向量名，仅用于构造异常信息，例如："boresight_vector_ecef"

    输出参数：
    - 无

    返回值：
    - 无；校验通过则正常返回，失败则抛异常。

    数据格式示例：
    - 输入：(1.0, 2.0, 3.0)
    - 输入：[100.0, 200.0, 300.0]

    实现思路：
    - 统一约束所有向量计算函数的输入格式；
    - 要求输入为长度为 3 的 tuple 或 list；
    - 每个分量都必须是有限实数。
    """
    if not isinstance(vector, (tuple, list)):
        raise TypeError("{} must be a tuple or list of length 3.".format(vector_name))
    if len(vector) != 3:
        raise ValueError("{} must contain exactly 3 elements.".format(vector_name))

    for idx, value in enumerate(vector):
        if not _is_real_number(value):
            raise TypeError(
                "{}[{}] must be a finite real number.".format(vector_name, idx)
            )


def _require_valid_pointing_direction(pointing_direction):
    """
    对 pointing_direction 字典做严格校验；若非法则抛出异常。

    输入参数：
    - pointing_direction: dict
      波束指向描述字典，例如：
      {"type": "fixed_nadir"}
      或
      {
          "type": "geo_point",
          "target_llh": {
              "coordinate_type": "llh",
              "longitude_deg": 120.0,
              "latitude_deg": 30.0,
              "altitude_m": 0.0,
          }
      }

    输出参数：
    - 无

    返回值：
    - 无；校验通过则正常返回，失败则抛异常。

    数据格式示例：
    - 输入：{"type": "fixed_nadir"}
    - 输入：{"type": "target_tracking", "target_id": "ft_0001"}

    实现思路：
    - 复用 validate_pointing_direction() 做布尔判断；
    - 若失败，则进一步按当前支持的三种 type 给出更明确的异常说明。
    """
    if not isinstance(pointing_direction, dict):
        raise TypeError("pointing_direction must be a dict.")

    if "type" not in pointing_direction:
        raise ValueError("pointing_direction is missing required key: 'type'.")

    direction_type = pointing_direction.get("type")
    if direction_type not in ("fixed_nadir", "geo_point", "target_tracking"):
        raise ValueError(
            "pointing_direction['type'] must be one of: 'fixed_nadir', 'geo_point', 'target_tracking'."
        )

    if direction_type == "fixed_nadir":
        return

    if direction_type == "geo_point":
        if "target_llh" not in pointing_direction:
            raise ValueError("geo_point pointing_direction must contain 'target_llh'.")
        _require_valid_llh_position(pointing_direction["target_llh"])
        return

    if direction_type == "target_tracking":
        if "target_id" not in pointing_direction:
            raise ValueError("target_tracking pointing_direction must contain 'target_id'.")
        target_id = pointing_direction.get("target_id")
        if not isinstance(target_id, str):
            raise TypeError("pointing_direction['target_id'] must be a string.")
        if not target_id.strip():
            raise ValueError("pointing_direction['target_id'] must be a non-empty string.")


def _ecef_to_enu_vector(observer_llh, ecef_vector):
    """
    将 ECEF 坐标系下的相对向量转换为观察点本地 ENU 向量。

    输入参数：
    - observer_llh: dict
      观察点 LLH 位置字典，例如：
      {
          "coordinate_type": "llh",
          "longitude_deg": 116.4,
          "latitude_deg": 39.9,
          "altitude_m": 0.0,
      }
    - ecef_vector: tuple
      ECEF 下的相对向量，例如：(1000.0, 2000.0, 3000.0)

    输出参数：
    - 无

    返回值：
    - tuple
      ENU 三维向量 (east, north, up)，单位与输入向量一致。

    数据格式示例：
    - 返回：(120.0, -35.0, 890.0)

    实现思路：
    - 使用观察点经纬度构造 ECEF 到 ENU 的局部旋转关系；
    - 本函数作为内部基础工具，供仰角和方位角计算复用；
    - 这样可避免在多个函数中重复书写局部坐标变换公式。
    """
    _require_valid_llh_position(observer_llh)
    _require_valid_ecef_vector(ecef_vector, vector_name="ecef_vector")

    longitude_rad = deg_to_rad(float(observer_llh["longitude_deg"]))
    latitude_rad = deg_to_rad(float(observer_llh["latitude_deg"]))

    sin_lon = math.sin(longitude_rad)
    cos_lon = math.cos(longitude_rad)
    sin_lat = math.sin(latitude_rad)
    cos_lat = math.cos(latitude_rad)

    dx, dy, dz = float(ecef_vector[0]), float(ecef_vector[1]), float(ecef_vector[2])

    east = -sin_lon * dx + cos_lon * dy
    north = -sin_lat * cos_lon * dx - sin_lat * sin_lon * dy + cos_lat * dz
    up = cos_lat * cos_lon * dx + cos_lat * sin_lon * dy + sin_lat * dz

    return east, north, up


# ==============================
# 1. 数据校验类函数
# ==============================

def validate_llh_position(position):
    """
    检查输入对象是否为合法的 LLH（经度、纬度、高度）结构化字典。

    输入参数：
    - position: dict
      LLH 位置字典，标准格式示例如下：
      {
          "coordinate_type": "llh",
          "longitude_deg": 116.4,
          "latitude_deg": 39.9,
          "altitude_m": 50.0,
      }

    输出参数：
    - 无

    返回值：
    - bool
      合法返回 True；不合法返回 False。

    数据格式示例：
    - 输入：
      {
          "coordinate_type": "llh",
          "longitude_deg": 120.0,
          "latitude_deg": 30.0,
          "altitude_m": 1000.0,
      }
      返回：True
    - 输入：
      {
          "coordinate_type": "ecef",
          "longitude_deg": 120.0,
          "latitude_deg": 30.0,
          "altitude_m": 1000.0,
      }
      返回：False

    实现思路：
    - 本函数只负责“格式与取值合法性判断”，不抛异常；
    - 检查是否为 dict、是否包含必需字段、coordinate_type 是否为 'llh'；
    - 检查经度范围是否在 [-180, 180]，纬度范围是否在 [-90, 90]；
    - 检查高度字段是否为有限实数。
    """
    if not isinstance(position, dict):
        return False

    required_keys = [
        "coordinate_type",
        "longitude_deg",
        "latitude_deg",
        "altitude_m",
    ]
    for key in required_keys:
        if key not in position:
            return False

    if position.get("coordinate_type") != "llh":
        return False

    longitude_deg = position.get("longitude_deg")
    latitude_deg = position.get("latitude_deg")
    altitude_m = position.get("altitude_m")

    if not _is_real_number(longitude_deg):
        return False
    if not _is_real_number(latitude_deg):
        return False
    if not _is_real_number(altitude_m):
        return False

    if not (-180.0 <= float(longitude_deg) <= 180.0):
        return False
    if not (-90.0 <= float(latitude_deg) <= 90.0):
        return False

    return True



def validate_pointing_direction(pointing_direction):
    """
    检查 Beam.pointing_direction 是否符合当前版本已确定的数据格式。

    输入参数：
    - pointing_direction: dict
      波束指向结构化字典，当前支持以下三种形式：

      形式 1：固定天底指向
      {"type": "fixed_nadir"}

      形式 2：指向固定地理位置
      {
          "type": "geo_point",
          "target_llh": {
              "coordinate_type": "llh",
              "longitude_deg": 120.0,
              "latitude_deg": 30.0,
              "altitude_m": 0.0,
          }
      }

      形式 3：目标跟踪
      {
          "type": "target_tracking",
          "target_id": "ft_0001",
      }

    输出参数：
    - 无

    返回值：
    - bool
      合法返回 True；不合法返回 False。

    数据格式示例：
    - 输入：{"type": "fixed_nadir"}，返回：True
    - 输入：{"type": "geo_point", "target_llh": {...}}，返回：True
    - 输入：{"type": "geo_point"}，返回：False

    实现思路：
    - 本函数仅做格式校验，不抛异常；
    - 先检查是否为 dict、是否包含 type；
    - 再按不同 type 检查其附属字段是否合法；
    - 对 geo_point 类型复用 validate_llh_position() 校验 target_llh；
    - 对 target_tracking 类型检查 target_id 是否为非空字符串。
    """
    if not isinstance(pointing_direction, dict):
        return False

    if "type" not in pointing_direction:
        return False

    direction_type = pointing_direction.get("type")

    if direction_type == "fixed_nadir":
        return True

    if direction_type == "geo_point":
        target_llh = pointing_direction.get("target_llh")
        return validate_llh_position(target_llh)

    if direction_type == "target_tracking":
        target_id = pointing_direction.get("target_id")
        return isinstance(target_id, str) and bool(target_id.strip())

    return False


# ==============================
# 2. 角度与数学基础函数
# ==============================

def deg_to_rad(angle_deg):
    """
    将角度转换为弧度。

    输入参数：
    - angle_deg: float
      角度值，单位为度。
      示例：180.0

    输出参数：
    - 无

    返回值：
    - float
      对应弧度值。

    数据格式示例：
    - 输入：180.0
      返回：3.141592653589793
    - 输入：90.0
      返回：1.5707963267948966

    实现思路：
    - 调用 math.radians() 完成标准角度到弧度转换；
    - 在转换前对输入类型做有限实数检查，避免非法数值进入后续几何计算。
    """
    if not _is_real_number(angle_deg):
        raise TypeError("angle_deg must be a finite real number.")

    return math.radians(float(angle_deg))



def rad_to_deg(angle_rad):
    """
    将弧度转换为角度。

    输入参数：
    - angle_rad: float
      弧度值。
      示例：3.141592653589793

    输出参数：
    - 无

    返回值：
    - float
      对应角度值，单位为度。

    数据格式示例：
    - 输入：3.141592653589793
      返回：180.0
    - 输入：1.5707963267948966
      返回：90.0

    实现思路：
    - 调用 math.degrees() 完成标准弧度到角度转换；
    - 在转换前对输入类型做有限实数检查。
    """
    if not _is_real_number(angle_rad):
        raise TypeError("angle_rad must be a finite real number.")

    return math.degrees(float(angle_rad))



def clip_value(value, min_value, max_value):
    """
    将数值约束在指定闭区间 [min_value, max_value] 内。

    输入参数：
    - value: float
      待约束的数值，例如：1.0000001
    - min_value: float
      区间下界，例如：-1.0
    - max_value: float
      区间上界，例如：1.0

    输出参数：
    - 无

    返回值：
    - float
      截断后的数值。

    数据格式示例：
    - 输入：value=1.2, min_value=-1.0, max_value=1.0
      返回：1.0
    - 输入：value=0.5, min_value=-1.0, max_value=1.0
      返回：0.5

    实现思路：
    - 用 max/min 完成区间裁剪；
    - 常用于 acos/asin 前的数值保护，避免浮点误差导致参数略微越界；
    - 若 min_value > max_value，则抛出 ValueError，防止静默使用错误区间。
    """
    if not _is_real_number(value):
        raise TypeError("value must be a finite real number.")
    if not _is_real_number(min_value):
        raise TypeError("min_value must be a finite real number.")
    if not _is_real_number(max_value):
        raise TypeError("max_value must be a finite real number.")

    value = float(value)
    min_value = float(min_value)
    max_value = float(max_value)

    if min_value > max_value:
        raise ValueError("min_value must be less than or equal to max_value.")

    return max(min_value, min(value, max_value))



def vector_norm(vector):
    """
    计算三维向量的模长。

    输入参数：
    - vector: tuple 或 list
      三维向量，例如：
      (3.0, 4.0, 12.0)

    输出参数：
    - 无

    返回值：
    - float
      向量模长。

    数据格式示例：
    - 输入：(3.0, 4.0, 12.0)
      返回：13.0
    - 输入：(0.0, 0.0, 0.0)
      返回：0.0

    实现思路：
    - 校验输入是长度为 3 的数值向量；
    - 使用欧氏范数 sqrt(x^2 + y^2 + z^2) 计算模长；
    - 该函数供归一化、离轴角等计算复用。
    """
    _require_valid_ecef_vector(vector, vector_name="vector")

    x_val = float(vector[0])
    y_val = float(vector[1])
    z_val = float(vector[2])
    return math.sqrt(x_val * x_val + y_val * y_val + z_val * z_val)



def normalize_vector(vector):
    """
    将三维向量归一化为单位向量。

    输入参数：
    - vector: tuple 或 list
      三维向量，例如：
      (3.0, 0.0, 4.0)

    输出参数：
    - 无

    返回值：
    - tuple
      单位向量 (x_unit, y_unit, z_unit)。

    数据格式示例：
    - 输入：(3.0, 0.0, 4.0)
      返回：(0.6, 0.0, 0.8)

    实现思路：
    - 先调用 vector_norm() 计算模长；
    - 再用各分量除以模长得到单位向量；
    - 若输入为零向量，则抛出 ValueError，避免静默掩盖上层几何错误。
    """
    _require_valid_ecef_vector(vector, vector_name="vector")

    norm_value = vector_norm(vector)
    if norm_value == 0.0:
        raise ValueError("Cannot normalize a zero vector.")

    return (
        float(vector[0]) / norm_value,
        float(vector[1]) / norm_value,
        float(vector[2]) / norm_value,
    )



def dot_product(vec_a, vec_b):
    """
    计算两个三维向量的点积。

    输入参数：
    - vec_a: tuple 或 list
      第一个三维向量，例如：(1.0, 2.0, 3.0)
    - vec_b: tuple 或 list
      第二个三维向量，例如：(4.0, 5.0, 6.0)

    输出参数：
    - 无

    返回值：
    - float
      两向量点积结果。

    数据格式示例：
    - 输入：vec_a=(1.0, 2.0, 3.0), vec_b=(4.0, 5.0, 6.0)
      返回：32.0

    实现思路：
    - 对两个输入向量分别做格式检查；
    - 直接按三维点积公式 a·b = ax*bx + ay*by + az*bz 计算；
    - 该函数供离轴角、投影关系等计算复用。
    """
    _require_valid_ecef_vector(vec_a, vector_name="vec_a")
    _require_valid_ecef_vector(vec_b, vector_name="vec_b")

    return (
        float(vec_a[0]) * float(vec_b[0])
        + float(vec_a[1]) * float(vec_b[1])
        + float(vec_a[2]) * float(vec_b[2])
    )


# ==============================
# 3. 坐标转换函数
# ==============================

def llh_to_ecef(position_llh):
    """
    将 LLH 结构化字典转换为 ECEF 三维坐标。

    输入参数：
    - position_llh: dict
      LLH 位置字典，例如：
      {
          "coordinate_type": "llh",
          "longitude_deg": 116.4,
          "latitude_deg": 39.9,
          "altitude_m": 50.0,
      }

    输出参数：
    - 无

    返回值：
    - tuple
      ECEF 三维坐标 (x_m, y_m, z_m)，单位为米。

    数据格式示例：
    - 输入：
      {
          "coordinate_type": "llh",
          "longitude_deg": 0.0,
          "latitude_deg": 0.0,
          "altitude_m": 0.0,
      }
      返回近似：
      (6378137.0, 0.0, 0.0)

    实现思路：
    - 先校验 LLH 字典是否合法；
    - 使用 WGS84 椭球模型；
    - 按标准地理坐标到地心地固坐标转换公式，先计算卯酉圈曲率半径 N；
    - 再计算 x、y、z 坐标。
    """
    _require_valid_llh_position(position_llh)

    longitude_rad = deg_to_rad(float(position_llh["longitude_deg"]))
    latitude_rad = deg_to_rad(float(position_llh["latitude_deg"]))
    altitude_m = float(position_llh["altitude_m"])

    sin_lat = math.sin(latitude_rad)
    cos_lat = math.cos(latitude_rad)
    sin_lon = math.sin(longitude_rad)
    cos_lon = math.cos(longitude_rad)

    n_radius = WGS84_A_M / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)

    x_m = (n_radius + altitude_m) * cos_lat * cos_lon
    y_m = (n_radius + altitude_m) * cos_lat * sin_lon
    z_m = (n_radius * (1.0 - WGS84_E2) + altitude_m) * sin_lat

    return x_m, y_m, z_m



def ecef_to_llh(x_m, y_m, z_m):
    """
    将 ECEF 坐标转换为 LLH 结构化字典。

    输入参数：
    - x_m: float
      ECEF x 坐标，单位米。例如：6378137.0
    - y_m: float
      ECEF y 坐标，单位米。例如：0.0
    - z_m: float
      ECEF z 坐标，单位米。例如：0.0

    输出参数：
    - 无

    返回值：
    - dict
      LLH 结构化字典，格式如下：
      {
          "coordinate_type": "llh",
          "longitude_deg": float,
          "latitude_deg": float,
          "altitude_m": float,
      }

    数据格式示例：
    - 输入：x_m=6378137.0, y_m=0.0, z_m=0.0
      返回近似：
      {
          "coordinate_type": "llh",
          "longitude_deg": 0.0,
          "latitude_deg": 0.0,
          "altitude_m": 0.0,
      }

    实现思路：
    - 先校验 x/y/z 是否为有限实数；
    - 使用 WGS84 模型；
    - 先根据 atan2(y, x) 计算经度；
    - 再采用常见迭代法求解纬度与高度，保证与 llh_to_ecef() 配套可用；
    - 对极区（x=y=0）做单独处理，避免数值不稳定。
    """
    if not _is_real_number(x_m):
        raise TypeError("x_m must be a finite real number.")
    if not _is_real_number(y_m):
        raise TypeError("y_m must be a finite real number.")
    if not _is_real_number(z_m):
        raise TypeError("z_m must be a finite real number.")

    x_m = float(x_m)
    y_m = float(y_m)
    z_m = float(z_m)

    longitude_rad = math.atan2(y_m, x_m)
    p_value = math.sqrt(x_m * x_m + y_m * y_m)

    # 极区特殊处理：此时经度可定义为 0，高度相对短半轴计算。
    if p_value < 1e-12:
        latitude_rad = math.pi / 2.0 if z_m >= 0.0 else -math.pi / 2.0
        altitude_m = abs(z_m) - WGS84_B_M
        return {
            "coordinate_type": "llh",
            "longitude_deg": 0.0,
            "latitude_deg": rad_to_deg(latitude_rad),
            "altitude_m": altitude_m,
        }

    latitude_rad = math.atan2(z_m, p_value * (1.0 - WGS84_E2))
    altitude_m = 0.0

    for _ in range(10):
        sin_lat = math.sin(latitude_rad)
        n_radius = WGS84_A_M / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
        altitude_m = p_value / math.cos(latitude_rad) - n_radius

        next_latitude_rad = math.atan2(
            z_m,
            p_value * (1.0 - WGS84_E2 * n_radius / (n_radius + altitude_m))
        )

        if abs(next_latitude_rad - latitude_rad) < 1e-12:
            latitude_rad = next_latitude_rad
            break
        latitude_rad = next_latitude_rad

    sin_lat = math.sin(latitude_rad)
    n_radius = WGS84_A_M / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
    altitude_m = p_value / math.cos(latitude_rad) - n_radius

    return {
        "coordinate_type": "llh",
        "longitude_deg": rad_to_deg(longitude_rad),
        "latitude_deg": rad_to_deg(latitude_rad),
        "altitude_m": altitude_m,
    }


# ==============================
# 4. 几何关系计算函数
# ==============================

def calc_distance_m(position_a_llh, position_b_llh):
    """
    计算两个 LLH 位置之间的三维直线距离，单位为米。

    输入参数：
    - position_a_llh: dict
      第一个点的 LLH 位置字典，例如：
      {
          "coordinate_type": "llh",
          "longitude_deg": 116.4,
          "latitude_deg": 39.9,
          "altitude_m": 0.0,
      }
    - position_b_llh: dict
      第二个点的 LLH 位置字典，格式同上。

    输出参数：
    - 无

    返回值：
    - float
      两点在三维空间中的欧氏距离，单位米。

    数据格式示例：
    - 输入：两个位置字典
      返回：1234567.89

    实现思路：
    - 先分别将两个 LLH 点转换为 ECEF 坐标；
    - 再计算三维欧氏距离；
    - 该函数可用于星地距离、星间距离、站星距离等基础几何场景。
    """
    ecef_a = llh_to_ecef(position_a_llh)
    ecef_b = llh_to_ecef(position_b_llh)

    dx = ecef_b[0] - ecef_a[0]
    dy = ecef_b[1] - ecef_a[1]
    dz = ecef_b[2] - ecef_a[2]

    return vector_norm((dx, dy, dz))



def calc_los_vector_ecef(observer_llh, target_llh):
    """
    计算从观察点指向目标点的视线方向向量（ECEF 坐标系下）。

    输入参数：
    - observer_llh: dict
      观察点 LLH 位置字典，例如地面终端位置。
    - target_llh: dict
      目标点 LLH 位置字典，例如卫星位置。

    输出参数：
    - 无

    返回值：
    - tuple
      ECEF 坐标系下的视线向量 (dx, dy, dz)，单位米。

    数据格式示例：
    - 返回：
      (1200000.0, -530000.0, 680000.0)

    实现思路：
    - 将观察点和目标点都转换为 ECEF 坐标；
    - 用目标点坐标减去观察点坐标，得到从观察点指向目标点的相对向量；
    - 该向量后续可用于仰角、方位角、离轴角等计算。
    """
    observer_ecef = llh_to_ecef(observer_llh)
    target_ecef = llh_to_ecef(target_llh)

    return (
        target_ecef[0] - observer_ecef[0],
        target_ecef[1] - observer_ecef[1],
        target_ecef[2] - observer_ecef[2],
    )



def calc_elevation_angle_deg(observer_llh, target_llh):
    """
    计算观察点对目标点的仰角，单位为度。

    输入参数：
    - observer_llh: dict
      观察点 LLH 位置字典，例如终端/地面站位置。
    - target_llh: dict
      目标点 LLH 位置字典，例如卫星位置。

    输出参数：
    - 无

    返回值：
    - float
      仰角，单位度。
      一般情况下：
      - 大于 0 表示目标位于地平线上方；
      - 小于 0 表示目标位于地平线下方。

    数据格式示例：
    - 返回：35.7
    - 返回：-8.2

    实现思路：
    - 先求观察点到目标点的 ECEF 视线向量；
    - 再把该向量转换到观察点本地 ENU 坐标系；
    - 仰角可由 atan2(up, sqrt(east^2 + north^2)) 计算得到；
    - 这种写法清晰且与方位角计算逻辑一致。
    """
    los_vector_ecef = calc_los_vector_ecef(observer_llh, target_llh)
    east, north, up = _ecef_to_enu_vector(observer_llh, los_vector_ecef)

    horizontal_distance = math.sqrt(east * east + north * north)
    elevation_rad = math.atan2(up, horizontal_distance)

    return rad_to_deg(elevation_rad)



def calc_azimuth_angle_deg(observer_llh, target_llh):
    """
    计算观察点对目标点的方位角，单位为度。

    输入参数：
    - observer_llh: dict
      观察点 LLH 位置字典，例如终端/地面站位置。
    - target_llh: dict
      目标点 LLH 位置字典，例如卫星位置。

    输出参数：
    - 无

    返回值：
    - float
      方位角，单位度，定义为：
      - 正北方向为 0°；
      - 顺时针增加；
      - 取值范围为 [0, 360)。

    数据格式示例：
    - 返回：0.0   （目标在正北方向）
    - 返回：90.0  （目标在正东方向）
    - 返回：225.3

    实现思路：
    - 先求观察点到目标点的 ECEF 视线向量；
    - 再转换到本地 ENU 坐标系；
    - 方位角由 atan2(east, north) 得到；
    - 最后将结果映射到 [0, 360) 区间，便于后续统一使用。
    """
    los_vector_ecef = calc_los_vector_ecef(observer_llh, target_llh)
    east, north, _ = _ecef_to_enu_vector(observer_llh, los_vector_ecef)

    azimuth_rad = math.atan2(east, north)
    azimuth_deg = rad_to_deg(azimuth_rad)

    return azimuth_deg % 360.0



def is_visible_by_elevation(observer_llh, target_llh, min_elevation_deg=0.0):
    """
    根据最小仰角门限判断目标是否可见。

    输入参数：
    - observer_llh: dict
      观察点 LLH 位置字典。
    - target_llh: dict
      目标点 LLH 位置字典。
    - min_elevation_deg: float
      最小可见仰角门限，单位度。
      默认值为 0.0。

    输出参数：
    - 无

    返回值：
    - bool
      若目标仰角大于等于门限，则返回 True；否则返回 False。

    数据格式示例：
    - 输入：min_elevation_deg=0.0
      返回：True 或 False
    - 输入：min_elevation_deg=10.0
      返回：True 或 False

    实现思路：
    - 先调用 calc_elevation_angle_deg() 计算实际仰角；
    - 再与 min_elevation_deg 做比较；
    - 该函数适合接入筛选、切换门限判断等场景。
    """
    if not _is_real_number(min_elevation_deg):
        raise TypeError("min_elevation_deg must be a finite real number.")

    elevation_deg = calc_elevation_angle_deg(observer_llh, target_llh)
    return elevation_deg >= float(min_elevation_deg)



def calc_off_axis_angle_deg(boresight_vector_ecef, target_vector_ecef):
    """
    计算波束主轴方向与目标方向之间的离轴角，单位为度。

    输入参数：
    - boresight_vector_ecef: tuple 或 list
      波束主轴方向向量（ECEF），例如：
      (0.0, 0.0, -1.0)
    - target_vector_ecef: tuple 或 list
      指向目标的方向向量（ECEF），例如：
      (0.2, 0.1, -0.97)

    输出参数：
    - 无

    返回值：
    - float
      离轴角，单位度，取值范围通常为 [0, 180]。

    数据格式示例：
    - 返回：0.0   （主轴与目标方向完全一致）
    - 返回：5.7
    - 返回：180.0 （方向完全相反）

    实现思路：
    - 先分别将两个输入向量归一化；
    - 再利用点积公式 cos(theta)=u·v 求夹角；
    - 在调用 acos 前对点积值做 clip_value() 保护，避免浮点误差导致越界。
    """
    boresight_unit = normalize_vector(boresight_vector_ecef)
    target_unit = normalize_vector(target_vector_ecef)

    cos_theta = dot_product(boresight_unit, target_unit)
    cos_theta = clip_value(cos_theta, -1.0, 1.0)

    return rad_to_deg(math.acos(cos_theta))


# ==============================
# 5. pointing_direction 辅助函数
# ==============================

def get_nadir_pointing_vector_ecef(satellite_llh):
    """
    返回卫星天底指向的主轴方向单位向量（ECEF）。

    输入参数：
    - satellite_llh: dict
      卫星 LLH 位置字典，例如：
      {
          "coordinate_type": "llh",
          "longitude_deg": 100.0,
          "latitude_deg": 10.0,
          "altitude_m": 550000.0,
      }

    输出参数：
    - 无

    返回值：
    - tuple
      天底指向单位向量 (vx, vy, vz)，ECEF 坐标系。

    数据格式示例：
    - 返回：(-0.12, -0.98, 0.15)

    实现思路：
    - 先将卫星位置转换为 ECEF 坐标；
    - 天底方向可近似视为“从卫星指向地心”的方向；
    - 因此使用卫星位置向量取反后归一化即可。
    """
    satellite_ecef = llh_to_ecef(satellite_llh)
    return normalize_vector((-satellite_ecef[0], -satellite_ecef[1], -satellite_ecef[2]))



def get_geo_pointing_vector_ecef(satellite_llh, target_llh):
    """
    返回卫星指向某固定地理位置的主轴方向单位向量（ECEF）。

    输入参数：
    - satellite_llh: dict
      卫星 LLH 位置字典。
    - target_llh: dict
      目标地理点 LLH 位置字典。

    输出参数：
    - 无

    返回值：
    - tuple
      指向目标方向的单位向量 (vx, vy, vz)，ECEF 坐标系。

    数据格式示例：
    - 返回：(0.52, -0.11, -0.85)

    实现思路：
    - 先求从卫星位置指向目标位置的视线向量；
    - 再将该向量归一化，得到波束主轴方向；
    - 该函数主要支撑 geo_point 类型 pointing_direction 的解析。
    """
    los_vector = calc_los_vector_ecef(satellite_llh, target_llh)
    return normalize_vector(los_vector)



def resolve_beam_boresight_vector_ecef(satellite_llh, pointing_direction, target_position_llh=None):
    """
    根据 Beam.pointing_direction 解析当前波束主轴方向单位向量（ECEF）。

    输入参数：
    - satellite_llh: dict
      卫星 LLH 位置字典。
    - pointing_direction: dict
      波束指向结构化字典，当前支持：
      1) {"type": "fixed_nadir"}
      2) {"type": "geo_point", "target_llh": {...}}
      3) {"type": "target_tracking", "target_id": "..."}
    - target_position_llh: dict 或 None
      当 pointing_direction["type"] == "target_tracking" 时，
      由调用方传入当前目标位置的 LLH 字典。
      示例：
      {
          "coordinate_type": "llh",
          "longitude_deg": 118.0,
          "latitude_deg": 32.0,
          "altitude_m": 10000.0,
      }

    输出参数：
    - 无

    返回值：
    - tuple
      波束主轴方向单位向量 (vx, vy, vz)，ECEF 坐标系。

    数据格式示例：
    - 输入：fixed_nadir
      返回：天底方向单位向量
    - 输入：geo_point
      返回：指向目标地理点的单位向量
    - 输入：target_tracking + target_position_llh
      返回：指向动态目标的单位向量

    实现思路：
    - 先对 satellite_llh 和 pointing_direction 做严格校验；
    - 对 fixed_nadir，调用 get_nadir_pointing_vector_ecef()；
    - 对 geo_point，调用 get_geo_pointing_vector_ecef()；
    - 对 target_tracking，不负责根据 target_id 查对象，而是要求调用方显式传入 target_position_llh；
    - 这样保持 tool.py 的无状态纯函数属性。
    """
    _require_valid_llh_position(satellite_llh)
    _require_valid_pointing_direction(pointing_direction)

    direction_type = pointing_direction["type"]

    if direction_type == "fixed_nadir":
        return get_nadir_pointing_vector_ecef(satellite_llh)

    if direction_type == "geo_point":
        return get_geo_pointing_vector_ecef(satellite_llh, pointing_direction["target_llh"])

    if direction_type == "target_tracking":
        if target_position_llh is None:
            raise ValueError(
                "target_position_llh must be provided when pointing_direction['type'] == 'target_tracking'."
            )
        _require_valid_llh_position(target_position_llh)
        return get_geo_pointing_vector_ecef(satellite_llh, target_position_llh)

    raise ValueError("Unsupported pointing_direction type: {}".format(direction_type))

def llh_to_ecef_list(llh):
    """
        将LLH坐标（度、米）转换为ECEF笛卡尔坐标（米）。
        输入参数为列表

    """
    lon_rad = math.radians(llh[0])
    lat_rad = math.radians(llh[1])
    alt = llh[2]
    r = WGS84_A_M + alt
    x = r * math.cos(lat_rad) * math.cos(lon_rad)
    y = r * math.cos(lat_rad) * math.sin(lon_rad)
    z = r * math.sin(lat_rad)
    return (x, y, z)

def distance_ecef_list(p1, p2):
    """
        计算两个ECEF点之间的欧氏距离（米）。

    """
    return math.sqrt((p1[0]-p2[0])**2 + (p1[1]-p2[1])**2 + (p1[2]-p2[2])**2)

__all__ = [
    "validate_llh_position",
    "validate_pointing_direction",
    "deg_to_rad",
    "rad_to_deg",
    "clip_value",
    "vector_norm",
    "normalize_vector",
    "dot_product",
    "llh_to_ecef",
    "ecef_to_llh",
    "calc_distance_m",
    "calc_los_vector_ecef",
    "calc_elevation_angle_deg",
    "calc_azimuth_angle_deg",
    "is_visible_by_elevation",
    "calc_off_axis_angle_deg",
    "get_nadir_pointing_vector_ecef",
    "get_geo_pointing_vector_ecef",
    "resolve_beam_boresight_vector_ecef",
]
