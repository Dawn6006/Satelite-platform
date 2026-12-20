"""Runtime configuration for Performance_Analysis scripts."""

# =============================================================================
# 覆盖性能分析（Coverage）
# =============================================================================

# 覆盖分析区域：纬度范围（南纬-90 ~ 北纬+90，单位：度）
COVERAGE_MIN_LATITUDE = 0.0        # 覆盖区域最小纬度（南边界）
COVERAGE_MAX_LATITUDE = 0.0        # 覆盖区域最大纬度（北边界）
# 覆盖分析区域：经度范围（-180 ~ +180，单位：度）
COVERAGE_MIN_LONGITUDE = 0.0       # 覆盖区域最小经度（西边界）
COVERAGE_MAX_LONGITUDE = 0.0       # 覆盖区域最大经度（东边界）
# 覆盖网格分辨率（单位：度）：数值越小精度越高，但计算量越大
# 建议：快速验证用 1~5 度，正式分析用 0.5~1 度
COVERAGE_RESOLUTION = 1.0

# 有效覆盖判定所需的最少同时可见卫星数（At Least N）
# 含义：同一时刻同一网格点上空必须至少有 N 颗卫星可见，才视为"有效覆盖"
# 推荐默认值：
#   - N=1：单星覆盖，容易达到 100%，适合粗略评估覆盖存在性
#   - N=2：双星冗余覆盖，更贴近实际通信系统的可靠性要求，信息量更高
#   - N=3：三星覆盖，对应更严苛的链路切换或定位需求
COVERAGE_AT_LEAST_N = 1

# 覆盖分析模式列表（UI 复选框数据源）
# 遍历此列表生成界面选项：
#   - label:   界面显示文字
#   - value:   模式内部标识（代码中用此值判断）
#   - enabled: 默认是否勾选（True=默认选中，False=默认未选）
# 使用场景：按需分别评估不同轨道层卫星的覆盖贡献
COVERAGE_ANALYSIS_MODE_OPTIONS = [
    {"label": "全部卫星",     "value": "All_Satellites",    "enabled": True},   # 全星座联合（最接近实际使用场景）
    {"label": "仅GEO卫星",   "value": "GEO_only",          "enabled": False},  # 只统计 GEO 静止轨道卫星
    {"label": "仅LEO倾斜轨", "value": "LEO_Tilted_only",   "enabled": False},  # 只统计 LEO 倾斜轨道卫星
    {"label": "仅LEO极轨",   "value": "LEO_Polar_only",    "enabled": False},  # 只统计 LEO 极轨道卫星
]

# 卫星命名前缀映射表
# 作用：根据模式标识，从 constellation 中按卫星名称前缀筛选出对应轨道层的卫星
# 例如 GEO_only 模式下，只把名字以 "GEO_" 开头的卫星加入 Coverage 资产列表
COVERAGE_SATELLITE_PREFIX_MAP = {
    "GEO_only":         "GEO_",        # GEO 卫星命名前缀
    "LEO_Tilted_only":  "LEO_Tilted_", # LEO 倾斜轨道卫星命名前缀
    "LEO_Polar_only":   "LEO_Polar_",  # LEO 极轨道卫星命名前缀
}

# =============================================================================
# Access 接入分析
# =============================================================================
# 接入分析使用的终端 ID（要计算哪颗终端到卫星的可见/接入情况）
ACCESS_TERMINAL_ID = 'Flying_Terminal_0'
# 最小仰角约束（单位：度）
# 含义：卫星仰角低于此角度时不视为可见（受地面遮挡、天线方向图下限影响）
# 设为 0 则表示不施加仰角约束
MIN_ELEVATION_ANGLE = 10.0


# =============================================================================
# Antenna pattern performance analysis
# =============================================================================

ANTENNA_PATTERN_CN0_DB_HZ = 10.0
ANTENNA_PATTERN_OUTPUT_ANGLE_STEP_DEG = 1.0
