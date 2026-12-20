# ===================== STK卫星通信场景创建 - 参数配置文件 =====================
# 项目：卫星通信STK场景创建系统
# 职责：定义所有场景创建所需的参数配置
# 编码：UTF-8
# 注意：本配置文件中的参数将被Scenario_Create/scenario_builder.py读取和使用

# ===================== 场景基础配置 =====================

SCENARIO_CONFIG = {'name': 'StarLink_Communication_Scenario',
 'start_time': '01 Jan 2026 00:00:00.000',
 'stop_time': '01 Jan 2026 00:05:00.000'}


# ===================== 通信系统配置 =====================
# 说明：按照“系统”组织卫星、卫星Sensor、地面站、地面站Sensor
# System1：GEO系统1 + 地面站系统1
# System2：GEO系统2 + 地面站系统2
# System3：GEO系统3 + 地面站系统3
# System4：LEO系统 + 地面站系统4
# System1～3 的GEO支持参数/TLE；参数模式按目标地理经度创建赤道圆形同步轨道。
# GEO 与 LEO 均由数量控制是否创建：GEO count=0 跳过，count>0 创建，不使用 enabled。
# GEO参数模式：count等于longitudes长度；经度输入0～360°，西经W°填360-W。
# 正式经度保存为[0,360)，同步半长轴由STK的J2同步向导计算；LEO仍以米保存。
# LEO参数模式：各面RAAN沿360°均匀分布，间隔自动为360/orbit_planes。
# GEO / LEO 统一使用 creation_mode = 'ephemeris' 导入 TLE，忽略手工轨道参数。
# ephemeris_dir + ephemeris_file_pattern 自动生成路径，文件必须与卫星同名。
# 路径相对于项目根目录，也支持绝对路径；每份文件只能含一颗卫星的一组 TLE。
# GEO文件使用GEO_{系统命名标签}_{编号}.tle；分析侧geo_count同步这里的数量。

COMMUNICATION_SYSTEMS = {'System1': {'system_id': 1,
             'satellite': {'constellation_type': 'geo',
                           'creation_mode': 'parameters',
                           'name_prefix': 'GEO_1',
                           'ephemeris_dir': 'Input_Files/System/System1/GEO_Satellite/Ephemeris',
                           'ephemeris_file_pattern': '{name_prefix}_{sat}.tle',
                           'longitudes': [],
                           'eccentricity': 0.0,
                           'inclination': 0.0,
                           'count': 0},
             'satellite_sensor': {'type': 'Conical', 'half_angle': 1.0, 'pointing': 'Earth', 'name_suffix': '_Sensor'},
             'ground_station': {'position_source': 'file',
                                'count': 1,
                                'lat_range': [1.0, 1.0],
                                'lon_range': [1.0, 1.0],
                                'alt_range': [0.0, 1.0],
                                'position_file': 'Input_Files/System/System1/Ground_Station/Position/Ground_Stations_System1_Position.csv',
                                'default_alt_km': 0.0,
                                'name_prefix': 'GroundStation'},
             'ground_station_sensor': {'type': 'Conical',
                                       'half_angle': 80.0,
                                       'pointing': 'Sky',
                                       'name_suffix': '_Sensor'}},
 'System2': {'system_id': 2,
             'satellite': {'constellation_type': 'geo',
                           'creation_mode': 'parameters',
                           'name_prefix': 'GEO_2',
                           'ephemeris_dir': 'Input_Files/System/System2/GEO_Satellite/Ephemeris',
                           'ephemeris_file_pattern': '{name_prefix}_{sat}.tle',
                           'longitudes': [0.0, 0.0],
                           'eccentricity': 0.0,
                           'inclination': 0.0,
                           'count': 2},
             'satellite_sensor': {'type': 'Conical', 'half_angle': 8.5, 'pointing': 'Earth', 'name_suffix': '_Sensor'},
             'ground_station': {'position_source': 'parameter',
                                'count': 5,
                                'lat_range': [-90.0, 90.0],
                                'lon_range': [-180.0, 180.0],
                                'alt_range': [0.0, 1.0],
                                'position_file': 'Input_Files/System/System2/Ground_Station/Position/Ground_Stations_System2_Position.csv',
                                'default_alt_km': 0.0,
                                'name_prefix': 'GroundStation'},
             'ground_station_sensor': {'type': 'Conical',
                                       'half_angle': 80.0,
                                       'pointing': 'Sky',
                                       'name_suffix': '_Sensor'}},
 'System3': {'system_id': 3,
             'satellite': {'constellation_type': 'geo',
                           'creation_mode': 'ephemeris',
                           'name_prefix': 'GEO_0',
                           'ephemeris_dir': 'Input_Files/System/System3/GEO_Satellite/Ephemeris',
                           'ephemeris_file_pattern': '{name_prefix}_{sat}.tle',
                           'longitudes': [],
                           'eccentricity': 0.0,
                           'inclination': 0.0,
                           'count': 1},
             'satellite_sensor': {'type': 'Conical', 'half_angle': 8.5, 'pointing': 'Earth', 'name_suffix': '_Sensor'},
             'ground_station': {'position_source': 'parameter',
                                'count': 5,
                                'lat_range': [-90.0, 90.0],
                                'lon_range': [-180.0, 180.0],
                                'alt_range': [0.0, 1.0],
                                'position_file': 'Input_Files/System/System3/Ground_Station/Position/Ground_Stations_System3_Position.csv',
                                'default_alt_km': 0.0,
                                'name_prefix': 'GroundStation'},
             'ground_station_sensor': {'type': 'Conical',
                                       'half_angle': 80.0,
                                       'pointing': 'Sky',
                                       'name_suffix': '_Sensor'}},
 'System4': {'system_id': 4,
             'satellite': {'constellation_type': 'leo',
                           'leo_tilted': {'orbit_planes': 1,
                                          'sats_per_plane': 1,
                                          'phase_factor': 1.0,
                                          'name_prefix': 'LEO_Tilted',
                                          'semi_major_axis': 1000.0,
                                          'eccentricity': 1.0,
                                          'inclination': 1.0,
                                          'creation_mode': 'ephemeris',
                                          'ephemeris_dir': 'Input_Files/System/System4/LEO_Tilted/Ephemeris',
                                          'ephemeris_file_pattern': '{name_prefix}_{plane}_{sat}.tle'},
                           'leo_polar': {'orbit_planes': 1,
                                         'sats_per_plane': 1,
                                         'phase_factor': 1.0,
                                         'name_prefix': 'LEO_Polar',
                                         'semi_major_axis': 1000.0,
                                         'eccentricity': 1.0,
                                         'inclination': 1.0,
                                         'creation_mode': 'ephemeris',
                                         'ephemeris_dir': 'Input_Files/System/System4/LEO_Polar/Ephemeris',
                                         'ephemeris_file_pattern': '{name_prefix}_{plane}_{sat}.tle'}},
             'satellite_sensor': {'leo_polar': {'type': 'Conical',
                                                'half_angle': 1.0,
                                                'pointing': 'Earth',
                                                'name_suffix': '_Sensor'},
                                  'leo_tilted': {'type': 'Conical',
                                                 'half_angle': 1.0,
                                                 'pointing': 'Earth',
                                                 'name_suffix': '_Sensor'}},
             'ground_station': {'position_source': 'file',
                                'count': 1,
                                'lat_range': [1.0, 1.0],
                                'lon_range': [1.0, 1.0],
                                'alt_range': [0.0, 1.0],
                                'position_file': 'Input_Files/System/System4/Ground_Station/Position/Ground_Stations_System4_Position.csv',
                                'default_alt_km': 0.0,
                                'name_prefix': 'GroundStation'},
             'ground_station_sensor': {'type': 'Conical',
                                       'half_angle': 80.0,
                                       'pointing': 'Sky',
                                       'name_suffix': '_Sensor'}}}


# 中继卫星配置
RELAY_SATELLITE = {
    "count": 0,  # 中继卫星数量
    "name_prefix": "Relay",  # 卫星名称前缀
    "semi_major_axis": 42164000,  # 半长轴（米），决定轨道高度和周期
    "eccentricity": 0.001,  # 轨道偏心率（0=圆形，0<e<1=椭圆）
    "inclination": 0.0,  # 轨道倾角（度），轨道平面与赤道面的夹角
}


# ===================== 地面设施配置 =====================

# 地面设施配置
# 说明：包含固定终端和移动终端两种类型的地面设施
# 地面站已经移动到COMMUNICATION_SYSTEMS中，按系统分别配置
# 每种设施支持两种位置配置模式：
# - 'file': 从CSV文件导入位置数据
# - 'parameter': 通过参数随机生成位置数据

GROUND_FACILITIES = {'fixed_terminals': {'position_source': 'file',
                     'count': 1,
                     'lat_range': [20.0, 60.0],
                     'lon_range': [-180.0, 180.0],
                     'alt_range': [0.0, 1.0],
                     'position_file': 'Input_Files/Terminal/Fixed_Terminal/Ground_Terminals_Position.csv',
                     'default_alt_km': 0.0,
                     'name_prefix': 'Fixed_Terminal_',
                     'sensor': {'type': 'Conical', 'half_angle': 60.0, 'pointing': 'Sky', 'name_suffix': '_Sensor'}},
 'ttc_stations': {'position_source': 'file',
                  'count': 1,
                  'position_file': 'Input_Files\\Terminal\\TTC_Station\\TTC_Stations_Position.csv',
                  'name_prefix': 'TTC_Station_',
                  'sensor': {'type': 'Conical', 'half_angle': 80.0, 'pointing': 'Sky', 'name_suffix': '_Sensor'}},
 'mobile_terminals': {'count': 1,
                      'name_prefix': 'Flying_Terminal_',
                      'use_trajectory': True,
                      'trajectory_dir': 'Input_Files/Terminal/Flying_Terminal/Flying_Terminal_Ephemeris',
                      'trajectory_format': 'e',
                      'trajectory_file_pattern': '{terminal_name}.e',
                      'attitude_dir': 'Input_Files/Terminal/Flying_Terminal/Flying_Terminal_Attitude',
                      'attitude_format': 'a',
                      'attitude_file_pattern': '{terminal_name}.a',
                      'start_position': {'longitude_deg': -160.0, 'latitude_deg': 5.0, 'altitude_m': 10000.0},
                      'target_position': {'longitude_deg': -150.0, 'latitude_deg': 5.0, 'altitude_m': 10000.0},
                      'flight_speed_m_s': 2200.0,
                      'acceleration_m_s2': 12.0,
                      'waypoints': {'num_waypoints': 6, 'altitude_km': 80, 'random_seed': 42},
                      'sensor': {'type': 'Conical', 'half_angle': 60.0, 'pointing': 'Sky', 'name_suffix': '_Sensor'}}}


# ===================== Sensor显示配置 =====================

SENSOR_DISPLAY_CONFIG = {
    "show_in_stk": False  # 控制非卫星Sensor初始显隐；卫星Sensor初始始终关闭，由链路展示开启。
}
