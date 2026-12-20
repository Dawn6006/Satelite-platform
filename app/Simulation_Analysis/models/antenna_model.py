# -*- coding: utf-8 -*-
"""
AntennaModel 类

当前版本的定位：
1. AntennaModel 不再承担“根据离轴角直接计算发射/接收增益”的职责。
2. AntennaModel 是“天线方向图参数容器”，支持相控阵和抛物面参数。
3. 具体的卫星发射增益和用户接收增益计算，将在后续的链路预算模块中完成。

# 2026-07-22 修改：阶段二新增 antenna_technology，区分相控阵和抛物面天线。

当前版本的约束：
1. 本类只保存后续参数增益公式所需的天线方向图参数。
2. 本类不再保存 `max_tx_gain_db`、`max_rx_gain_db`、`beamwidth_3db_deg`、`pattern_type`。
3. 本类不再提供 `get_tx_gain_db()`、`get_rx_gain_db()`、`get_beamwidth_deg()` 等旧接口。
4. 频率参数不存放在本类中，后续由波束对象提供。

Python 版本兼容：3.8
"""

from typing import Any, Dict, Optional
import copy
import math
from typing import Any, Dict

class AntennaModel(object):
    """
    天线模型类。

    输入参数：
    - `antenna_model_id`: str
      天线模型唯一标识。
      格式示例：
      `"ant_sat_beam_basic"`

    - `antenna_type`: str
      天线类型标识，用于区分卫星波束、终端等对象的天线配置来源。
      格式示例：
      `"satellite_beam"`
      `"terminal"`

    - `antenna_technology`: str
      天线物理类型标识，用于选择相控阵或抛物面参数增益模型。
      格式示例：
      `"phased_array"`
      `"parabolic"`

    - `pattern_params`: dict
      天线方向图参数字典。相控阵格式示例：
      {
          "array_rows": 20,
          "array_cols": 20,
          "element_max_gain_db": 0.0,
          "vertical_3db_beamwidth_deg": 80.0,
          "horizontal_3db_beamwidth_deg": 80.0,
          "max_pattern_attenuation_db": 30.0,
          "vertical_sidelobe_attenuation_db": 30.0,
      }

      抛物面格式示例：
      {
          "aperture_radius_m": 0.225,
          "max_pattern_attenuation_db": 80.0,
      }

    - `peak_gain_db`: float
      天线峰值增益，单位 dB。
      格式示例：
      `26.02`

    功能说明：
    1. 保存天线模型标识、装配类型、物理类型和峰值增益。
    2. 按物理类型校验并标准化天线方向图参数字典。
    3. 通过统一接口向后续链路预算模块提供参数副本和峰值增益。
    4. 不在本类中执行任何增益数值计算。

    实现思路：
    1. 先校验 `antenna_model_id`、`antenna_type`、`antenna_technology`。
    2. 再按物理类型校验 `pattern_params` 必需键。
    3. 将 `pattern_params` 中的数值字段转换为统一的 `int / float`。
    4. 将 `peak_gain_db` 标准化为 `float`。
    5. 将标准化后的参数保存到对象内部，避免外部直接持有原始引用。

    """

    REQUIRED_PATTERN_PARAM_KEYS = (
        "array_rows",
        "array_cols",
        "element_max_gain_db",
        "vertical_3db_beamwidth_deg",
        "horizontal_3db_beamwidth_deg",
        "max_pattern_attenuation_db",
        "vertical_sidelobe_attenuation_db",
    )

    # 2026-07-22 修改：阶段二新增天线物理类型及抛物面方向图参数约束。
    PHASED_ARRAY_TECHNOLOGY = "phased_array"
    PARABOLIC_TECHNOLOGY = "parabolic"
    SUPPORTED_ANTENNA_TECHNOLOGIES = (
        PHASED_ARRAY_TECHNOLOGY,
        PARABOLIC_TECHNOLOGY,
    )
    PARABOLIC_REQUIRED_PATTERN_PARAM_KEYS = (
        "aperture_radius_m",
        "max_pattern_attenuation_db",
    )

    def __init__(
            self,
            antenna_model_id: str,
            antenna_type: str,
            pattern_params: Dict[str, Any],
            peak_gain_db: float,
            antenna_attitude: Optional[Dict[str, Any]] = None,
            antenna_technology: str = "phased_array",

    ):
        """
        初始化天线参数容器对象。

        输入参数：
        - `antenna_model_id`: str
          天线模型唯一标识。
          格式示例：
          `"ant_ft_basic"`

        - `antenna_type`: str
          天线类型。
          格式示例：
          `"satellite_beam"`
          `"terminal"`

        - `pattern_params`: dict
          天线方向图参数字典。相控阵格式示例：
          {
              "array_rows": 30,
              "array_cols": 30,
              "element_max_gain_db": 5.0,
              "vertical_3db_beamwidth_deg": 80.0,
              "horizontal_3db_beamwidth_deg": 80.0,
              "max_pattern_attenuation_db": 30.0,
              "vertical_sidelobe_attenuation_db": 30.0,
          }

          抛物面格式示例：
          {
              "aperture_radius_m": 0.225,
              "max_pattern_attenuation_db": 80.0,
          }

        - `peak_gain_db`: float
          当前天线的峰值增益，单位 dB。
          格式示例：
          `34.54`

        - `antenna_attitude`: dict or None
          天线相对其载体本体坐标系的安装姿态，单位为度。
          数据格式示例：
          {
              "yaw_deg": 0.0,
              "pitch_deg": 0.0,
              "roll_deg": 0.0,
          }
           若为 None，则默认使用全 0 安装姿态。

        - `antenna_technology`: str
          天线物理类型。格式示例：
          `"phased_array"`
          `"parabolic"`
          若未提供，则默认使用 `"phased_array"`，保持现有配置兼容。

        返回值：
        - 无

        功能说明：
        1. 保存天线模型标识、装配类型、物理类型和峰值增益。
        2. 按物理类型对 `pattern_params` 做基础校验和标准化。
        3. 对 `antenna_attitude` 做基础校验和标准化。
        4. 天线对象本身不区分发射或接收，发射/接收语义由其关联的对象决定。
        5. 将标准化后的参数保存为对象内部状态。

        实现思路：
        1. 分别校验 `antenna_model_id`、`antenna_type` 和 `antenna_technology`。
        2. 调用内部方法 `_build_pattern_params()` 按物理类型标准化参数字典。
        3. 调用内部方法 `_build_antenna_attitude()` 标准化安装姿态字典。
        4. 将 `peak_gain_db` 标准化为 float。
        5. 将标准化结果写入对象属性。
        """
        self._validate_non_empty_string(antenna_model_id, "antenna_model_id")
        self._validate_non_empty_string(antenna_type, "antenna_type")
        self._validate_non_empty_string(antenna_technology, "antenna_technology")
        if antenna_technology not in self.SUPPORTED_ANTENNA_TECHNOLOGIES:
            raise ValueError(
                "antenna_technology must be one of: {}.".format(
                    ", ".join(self.SUPPORTED_ANTENNA_TECHNOLOGIES)
                )
            )

        self.antenna_model_id = antenna_model_id
        self.antenna_type = antenna_type
        # 2026-07-22 修改：阶段二保存物理天线类型，并按类型校验方向图参数。
        self.antenna_technology = antenna_technology
        self.pattern_params = self._build_pattern_params(
            pattern_params,
            self.antenna_technology,
        )

        self.antenna_attitude = self._build_antenna_attitude(antenna_attitude)

        self.peak_gain_db = self._validate_float(peak_gain_db, "peak_gain_db")


    def _validate_non_empty_string(self, value: Any, field_name: str) -> None:
        """
        校验输入值是否为非空字符串。

        输入参数：
        - `value`: Any
          待校验的输入值。
          格式示例：
          `"ant_sat_beam_basic"`

        - `field_name`: str
          字段名称，用于构造异常信息。
          格式示例：
          `"antenna_model_id"`

        返回值：
        - 无

        功能说明：
        用于校验 `antenna_model_id`、`antenna_type` 这类必须为非空字符串的字段。

        实现思路：
        1. 判断值是否为 `str`。
        2. 判断字符串去除首尾空白后是否为空。
        3. 不满足条件时抛出 `ValueError`。
        """
        if not isinstance(value, str) or value.strip() == "":
            raise ValueError("{} must be a non-empty string.".format(field_name))


    def _validate_positive_int(self, value: Any, field_name: str) -> int:
        """
        校验输入值是否为正整数，并返回标准化结果。

        输入参数：
        - `value`: Any
          待校验的输入值。
          格式示例：
          `20`
          `30`

        - `field_name`: str
          字段名称，用于构造异常信息。
          格式示例：
          `"array_rows"`

        返回值：
        - int
          标准化后的正整数。
          格式示例：
          `20`

        功能说明：
        用于校验阵列行数、阵列列数等必须为正整数的参数。

        实现思路：
        1. 先排除 `bool`。
        2. 再尝试转为 `int`。
        3. 要求转换前后的数值一致，避免 `20.5` 这类值被误接收。
        4. 最后要求结果大于 `0`。
        """
        if isinstance(value, bool):
            raise ValueError("{} must be a positive integer.".format(field_name))

        try:
            normalized_value = int(value)
        except (TypeError, ValueError):
            raise ValueError("{} must be a positive integer.".format(field_name))

        if float(normalized_value) != float(value):
            raise ValueError("{} must be a positive integer.".format(field_name))

        if normalized_value <= 0:
            raise ValueError("{} must be greater than 0.".format(field_name))

        return normalized_value


    def _validate_float(self, value: Any, field_name: str) -> float:
        """
        校验输入值是否可转为浮点数，并返回标准化结果。

        输入参数：
        - `value`: Any
          待校验的输入值。
          格式示例：
          `0.0`
          `30`
          `80.0`

        - `field_name`: str
          字段名称，用于构造异常信息。
          格式示例：
          `"element_max_gain_db"`

        返回值：
        - float
          标准化后的浮点数。
          格式示例：
          `30.0`

        功能说明：
        用于校验所有需要转成浮点数保存的方向图和增益参数。

        实现思路：
        1. 先排除 `bool`。
        2. 再尝试执行 `float()` 转换。
        3. 转换失败时抛出 `ValueError`。
        """
        if isinstance(value, bool):
            raise ValueError("{} must be a numeric value.".format(field_name))

        try:
            return float(value)
        except (TypeError, ValueError):
            raise ValueError("{} must be a numeric value.".format(field_name))

    def _build_pattern_params(
            self,
            pattern_params: Dict[str, Any],
            antenna_technology: str,
    ) -> Dict[str, Any]:
        """
        按物理天线类型校验并标准化 `pattern_params` 参数字典。

        输入参数：
        - `pattern_params`: dict
          原始天线方向图参数字典。相控阵格式示例：
          {
              "array_rows": 20,
              "array_cols": 20,
              "element_max_gain_db": 0.0,
              "vertical_3db_beamwidth_deg": 80.0,
              "horizontal_3db_beamwidth_deg": 80.0,
              "max_pattern_attenuation_db": 30.0,
              "vertical_sidelobe_attenuation_db": 30.0,
          }

          抛物面格式示例：
          {
              "aperture_radius_m": 0.225,
              "max_pattern_attenuation_db": 80.0,
          }

        - `antenna_technology`: str
          天线物理类型。格式示例：`"phased_array"`、`"parabolic"`。

        返回值：
        - dict
          标准化后的天线方向图参数字典。相控阵格式示例：
          {
              "array_rows": 20,
              "array_cols": 20,
              "element_max_gain_db": 0.0,
              "vertical_3db_beamwidth_deg": 80.0,
              "horizontal_3db_beamwidth_deg": 80.0,
              "max_pattern_attenuation_db": 30.0,
              "vertical_sidelobe_attenuation_db": 30.0,
          }

          抛物面格式示例：
          {
              "aperture_radius_m": 0.225,
              "max_pattern_attenuation_db": 80.0,
          }

        功能说明：
        1. 根据物理类型检查必需的方向图参数键。
        2. 对相控阵参数保持原有的整数、浮点和范围校验。
        3. 对抛物面参数校验孔径半径为正、最大方向图衰减为非负。

        实现思路：
        1. 先检查 `pattern_params` 是否为 `dict`。
        2. 根据 `antenna_technology` 选择必需键和对应的标准化分支。
        3. 对每个字段按预期类型和约束分别做标准化。
        4. 返回一个新的深拷贝字典，避免外部引用污染对象内部状态。
        """
        if not isinstance(pattern_params, dict):
            raise ValueError("pattern_params must be a dict.")

        # 2026-07-22 修改：阶段二按物理天线类型选择方向图参数契约。
        if antenna_technology == self.PARABOLIC_TECHNOLOGY:
            required_keys = self.PARABOLIC_REQUIRED_PATTERN_PARAM_KEYS
        else:
            required_keys = self.REQUIRED_PATTERN_PARAM_KEYS

        missing_keys = [
            key for key in required_keys if key not in pattern_params
        ]
        if missing_keys:
            raise ValueError(
                "pattern_params is missing required keys: {}.".format(
                    ", ".join(missing_keys)
                )
            )

        normalized_params = copy.deepcopy(pattern_params)

        if antenna_technology == self.PARABOLIC_TECHNOLOGY:
            normalized_params["aperture_radius_m"] = self._validate_float(
                normalized_params["aperture_radius_m"],
                "pattern_params['aperture_radius_m']",
            )
            if (
                    not math.isfinite(normalized_params["aperture_radius_m"])
                    or normalized_params["aperture_radius_m"] <= 0.0
            ):
                raise ValueError("pattern_params['aperture_radius_m'] must be greater than 0.")

            normalized_params["max_pattern_attenuation_db"] = self._validate_float(
                normalized_params["max_pattern_attenuation_db"],
                "pattern_params['max_pattern_attenuation_db']",
            )
            if (
                    not math.isfinite(normalized_params["max_pattern_attenuation_db"])
                    or normalized_params["max_pattern_attenuation_db"] < 0.0
            ):
                raise ValueError(
                    "pattern_params['max_pattern_attenuation_db'] must be greater than or equal to 0."
                )
            return normalized_params

        normalized_params["array_rows"] = self._validate_positive_int(
            normalized_params["array_rows"],
            "pattern_params['array_rows']",
        )
        normalized_params["array_cols"] = self._validate_positive_int(
            normalized_params["array_cols"],
            "pattern_params['array_cols']",
        )

        normalized_params["element_max_gain_db"] = self._validate_float(
            normalized_params["element_max_gain_db"],
            "pattern_params['element_max_gain_db']",
        )

        normalized_params["vertical_3db_beamwidth_deg"] = self._validate_float(
            normalized_params["vertical_3db_beamwidth_deg"],
            "pattern_params['vertical_3db_beamwidth_deg']",
        )
        if normalized_params["vertical_3db_beamwidth_deg"] <= 0.0:
            raise ValueError("pattern_params['vertical_3db_beamwidth_deg'] must be greater than 0.")

        normalized_params["horizontal_3db_beamwidth_deg"] = self._validate_float(
            normalized_params["horizontal_3db_beamwidth_deg"],
            "pattern_params['horizontal_3db_beamwidth_deg']",
        )
        if normalized_params["horizontal_3db_beamwidth_deg"] <= 0.0:
            raise ValueError("pattern_params['horizontal_3db_beamwidth_deg'] must be greater than 0.")

        normalized_params["max_pattern_attenuation_db"] = self._validate_float(
            normalized_params["max_pattern_attenuation_db"],
            "pattern_params['max_pattern_attenuation_db']",
        )
        if normalized_params["max_pattern_attenuation_db"] < 0.0:
            raise ValueError("pattern_params['max_pattern_attenuation_db'] must be greater than or equal to 0.")

        normalized_params["vertical_sidelobe_attenuation_db"] = self._validate_float(
            normalized_params["vertical_sidelobe_attenuation_db"],
            "pattern_params['vertical_sidelobe_attenuation_db']",
        )
        if normalized_params["vertical_sidelobe_attenuation_db"] < 0.0:
            raise ValueError(
                "pattern_params['vertical_sidelobe_attenuation_db'] must be greater than or equal to 0."
            )

        return normalized_params

    def _build_antenna_attitude(self, antenna_attitude: Optional[Dict[str, Any]]) -> Dict[str, float]:
        """
        校验并标准化天线安装姿态字典。

        输入参数：
        - `antenna_attitude`: dict or None
          天线相对终端本体坐标系的安装姿态。

          数据格式示例：
          {
              "yaw_deg": 0.0,
              "pitch_deg": 0.0,
              "roll_deg": 0.0,
          }

          若为 None，则使用全 0 默认安装姿态。

        返回值：
        - dict
          标准化后的安装姿态字典。
          返回值示例：
          {
              "yaw_deg": 0.0,
              "pitch_deg": 0.0,
              "roll_deg": 0.0,
          }

          功能说明：
        1. 为终端侧下行接收增益公式提供天线面板相对终端本体的安装姿态；
        2. 保持该字段为可选字段，使卫星波束天线配置不必显式提供安装姿态；
        3. 统一将姿态角保存为 float，避免链路预算阶段再处理字符串或整数输入。

        实现思路：
        1. 若输入为 None，则直接返回全 0 默认安装姿态；
        2. 若输入不是 dict，则抛出异常；
        3. 检查 yaw_deg、pitch_deg、roll_deg 三个必需键；
        4. 对三个角度分别执行 float 标准化并返回新的字典。
        """
        if antenna_attitude is None:
            return {
                "yaw_deg": 0.0,
                "pitch_deg": 0.0,
                "roll_deg": 0.0,
            }

        # if not isinstance(antenna_attitude, dict):
        #     raise ValueError("antenna_attitude must be a dict or None.")
        #
        # required_keys = ("yaw_deg", "pitch_deg", "roll_deg")
        # for key in required_keys:
        #     if key not in antenna_attitude:
        #         raise ValueError("antenna_attitude is missing required key: {}.".format(key))

        return {
            "yaw_deg": self._validate_float(
                antenna_attitude["yaw_deg"],
                "antenna_attitude['yaw_deg']",
            ),
            "pitch_deg": self._validate_float(
                antenna_attitude["pitch_deg"],
                "antenna_attitude['pitch_deg']",
            ),
            "roll_deg": self._validate_float(
                antenna_attitude["roll_deg"],
                "antenna_attitude['roll_deg']",
            ),
        }
        # return antenna_attitude


    def get_pattern_params(self) -> Dict[str, Any]:
        """
        返回当前天线模型的方向图参数副本。

        输入参数：
        - 无

        返回值：
        - dict
          当前对象内部保存的方向图参数字典副本。相控阵格式示例：
          {
              "array_rows": 20,
              "array_cols": 20,
              "element_max_gain_db": 0.0,
              "vertical_3db_beamwidth_deg": 80.0,
              "horizontal_3db_beamwidth_deg": 80.0,
              "max_pattern_attenuation_db": 30.0,
              "vertical_sidelobe_attenuation_db": 30.0,
          }

          抛物面格式示例：
          {
              "aperture_radius_m": 0.225,
              "max_pattern_attenuation_db": 80.0,
          }

        功能说明：
        为后续增益计算模块提供统一的参数读取接口。

        实现思路：
        直接返回内部 `pattern_params` 的深拷贝，避免外部代码直接修改对象内部状态。
        """
        return copy.deepcopy(self.pattern_params)


    def get_antenna_technology(self) -> str:
        """
        返回当前天线的物理类型。

        输入参数：
        - 无

        返回值：
        - str
          天线物理类型。格式示例：`"phased_array"`、`"parabolic"`。

        功能说明：
        为后续链路预算模块选择相控阵或抛物面参数增益公式提供统一接口。

        实现思路：
        直接返回初始化阶段已校验的 `antenna_technology`。
        """
        # 2026-07-22 修改：阶段二新增物理天线类型读取接口。
        return self.antenna_technology


    def get_antenna_attitude(self) -> Dict[str, float]:
        """
        返回当前天线的安装姿态。

        输入参数：
        - 无

        返回值：
        - dict
          天线相对终端本体坐标系的安装姿态字典。
        """
        return copy.deepcopy(self.antenna_attitude)


    def get_peak_gain_db(self) -> float:
        """
        返回当前天线的峰值增益。

        输入参数：
        - 无

        返回值：
        - float
          天线峰值增益，单位 dB。
          格式示例：
          `34.54`

        功能说明：
        为链路预算模块提供统一的天线峰值增益读取接口。

        实现思路：
        直接返回初始化阶段保存的 `peak_gain_db`。
        """
        return self.peak_gain_db

    def __repr__(self) -> str:
        """
        返回当前对象的可读字符串表示。

        输入参数：
        - 无

        返回值：
        - str
          对象摘要字符串。
          格式示例：
          "AntennaModel(antenna_model_id='ant_sat_beam_basic', antenna_type='satellite_beam', antenna_technology='phased_array', peak_gain_db=26.02, pattern_params={...})"`

        功能说明：
        便于调试、日志输出和对象检查。

        实现思路：
        将对象当前保存的核心字段拼装为一段简洁字符串，不再展示任何旧增益模型字段。
        """
        return "AntennaModel(antenna_model_id={!r}, antenna_type={!r}, antenna_technology={!r}, peak_gain_db={!r}, pattern_params={!r}, antenna_attitude={!r})".format(
            self.antenna_model_id,
            self.antenna_type,
            self.antenna_technology,
            self.peak_gain_db,
            self.pattern_params,
            self.antenna_attitude,
        )

__all__ = ["AntennaModel"]
