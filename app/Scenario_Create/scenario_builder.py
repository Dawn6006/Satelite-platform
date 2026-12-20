# ===================== STK卫星通信场景创建 - 场景构建器 =====================
# 项目：卫星通信STK场景创建系统
# 职责：整合所有场景创建功能
# 编码：UTF-8

import os
import sys
import math
import random
import shutil
import re
from datetime import datetime, timedelta
from comtypes.client import GetBestInterface
from comtypes.gen import STKObjects, STKUtil

current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from Config.scenario_config import (
    SCENARIO_CONFIG,
    COMMUNICATION_SYSTEMS,
    GROUND_FACILITIES,
    RELAY_SATELLITE,
    SENSOR_DISPLAY_CONFIG,
)
from Scenario_Create.stk_connector import STKConnector
from Scenario_Create.stk_time_interval import set_explicit_interval_checked, verify_interval_checked
from Scenario_Create.display_style import (
    InitialStyleError, apply_created_node_style, apply_created_satellite_sensor_style,
)
from Scenario_Create.file_parsers import load_ground_positions_from_csv, stk_tle_import_path
from Scenario_Create.input_validator import (
    validate_geo_satellite_config,
    validate_leo_satellite_config,
    validate_scenario_input_files,
    normalize_geo_longitude,
)


# ===================== 系统命名标签映射 =====================
# 决定 GEO_{label}_x / GroundStation_{label}_x 中的 label。
# 注意：此映射必须与 Simulation_Analysis 路由模块的
# infer_system_type / infer_system_type_by_prefix 前缀映射保持一致。
# System1 -> GEO_1_x / GroundStation_1_x
# System2 -> GEO_2_x / GroundStation_2_x
# System3 -> GEO_0_x / GroundStation_0_x
# System4 -> LEO + GroundStation_3_x
SYSTEM_NAME_LABEL_MAP = {
    "System1": 1,
    "System2": 2,
    "System3": 0,
    "System4": 3,
}


# ===================== 工具函数 =====================

def clamp_lat(lat):
    return max(-89.9, min(89.9, lat))

def normalize_lon(lon):
    return ((lon + 180.0) % 360.0) - 180.0

def haversine_ground_distance_km(lat1_deg, lon1_deg, lat2_deg, lon2_deg):
    earth_radius_km = 6371.0
    lat1 = math.radians(lat1_deg)
    lon1 = math.radians(lon1_deg)
    lat2 = math.radians(lat2_deg)
    lon2 = math.radians(lon2_deg)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat / 2.0) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return earth_radius_km * c

def waypoint_3d_distance_km(lat1_deg, lon1_deg, alt1_km, lat2_deg, lon2_deg, alt2_km):
    ground = haversine_ground_distance_km(lat1_deg, lon1_deg, lat2_deg, lon2_deg)
    dz = alt2_km - alt1_km
    return math.sqrt(ground * ground + dz * dz)

def compute_speeds_by_acceleration(waypoints_lla, initial_speed_kmps, acceleration_kmps2, min_speed_kmps=0.001):
    if not waypoints_lla:
        return []
    speeds = [float(initial_speed_kmps)]
    current_speed = float(initial_speed_kmps)
    for i in range(len(waypoints_lla) - 1):
        p1 = waypoints_lla[i]
        p2 = waypoints_lla[i + 1]
        distance_km = waypoint_3d_distance_km(p1[0], p1[1], p1[2], p2[0], p2[1], p2[2])
        next_speed_sq = current_speed * current_speed + 2.0 * acceleration_kmps2 * distance_km
        if next_speed_sq <= min_speed_kmps * min_speed_kmps:
            next_speed = min_speed_kmps
        else:
            next_speed = math.sqrt(next_speed_sq)
        speeds.append(next_speed)
        current_speed = next_speed
    return speeds

def set_route_method_specify_rate_acc(route):
    try:
        route.Method = STKObjects.eDetermineTimeFromVelAcc
        return
    except Exception:
        pass
    try:
        route.Method = STKObjects.eDetermineTimeAccFromVel
    except Exception:
        pass

def generate_random_waypoints(start_lat, start_lon, end_lat, end_lon,
                              num_waypoints, altitude_km, random_seed=None,
                              start_alt_km=None, end_alt_km=None,
                              lat_random_range=1.0, lon_random_range=1.0):
    if start_alt_km is None:
        start_alt_km = altitude_km
    if end_alt_km is None:
        end_alt_km = altitude_km
    if num_waypoints < 2:
        num_waypoints = 2
    if random_seed is not None:
        rng = random.Random(random_seed)
    else:
        rng = random.Random()

    waypoints = []
    for i in range(num_waypoints):
        if i == 0:
            waypoints.append((clamp_lat(start_lat), normalize_lon(start_lon), start_alt_km))
        elif i == num_waypoints - 1:
            waypoints.append((clamp_lat(end_lat), normalize_lon(end_lon), end_alt_km))
        else:
            fraction = i / (num_waypoints - 1)
            base_lat = start_lat + (end_lat - start_lat) * fraction
            base_lon = start_lon + (end_lon - start_lon) * fraction
            base_alt = start_alt_km + (end_alt_km - start_alt_km) * fraction
            lat = base_lat + rng.uniform(-lat_random_range, lat_random_range)
            lon = base_lon + rng.uniform(-lon_random_range, lon_random_range)
            alt = base_alt + rng.uniform(-altitude_km * 0.1, altitude_km * 0.1)
            waypoints.append((clamp_lat(lat), normalize_lon(lon), max(0.0, alt)))
    return waypoints


def clean_scenario_folder(folder_path):
    """
    清空场景文件夹（保留Catalog目录）
    
    参数:
        folder_path: 文件夹路径
    """
    if os.path.exists(folder_path):
        for file in os.listdir(folder_path):
            file_path = os.path.join(folder_path, file)
            
            # 保留Catalog目录
            if file == "Catalog":
                continue
            
            if os.path.isfile(file_path):
                os.remove(file_path)
            else:
                shutil.rmtree(file_path)
    else:
        os.makedirs(folder_path, exist_ok=True)


# ===================== 卫星创建函数 =====================

def normalize_angle(angle_deg):
    """
    规范化角度到[-180, 180]范围
    
    参数:
        angle_deg: 角度值(度)
    
    返回:
        float: 规范化后的角度值
    """
    angle_deg = angle_deg % 360
    if angle_deg > 180:
        angle_deg -= 360
    return angle_deg


def finalize_created_node(root, obj):
    """单对象配置成功后设置样式；失败清理对象并上报，不留下成功列表中的残影。"""
    try:
        apply_created_node_style(root, obj)
    except InitialStyleError:
        try:
            obj.Unload()
        except Exception:
            pass
        raise


def create_geo_satellite_at_longitude(root, scenario, sat_name, longitude_deg):
    """按0～360°地理定点经度创建赤道圆形同步卫星；半长轴由STK确定。"""
    longitude = normalize_geo_longitude(longitude_deg, f"{sat_name}定点经度")
    satellite = GetBestInterface(scenario.Children.New(STKObjects.eSatellite, sat_name))
    try:
        # 同步向导采用J2及配套同步半长轴；不能生成后再切回TwoBody。
        satellite.SetPropagatorType(STKObjects.ePropagatorJ2Perturbation)
        propagator = GetBestInterface(satellite.Propagator)
        GetBestInterface(propagator.InitialState.OrbitEpoch).SetExplicitTime(scenario.StartTime)
        # STK11.5+原生接口，以星下点经度定位；此处既不是RAAN也不是LAN。
        root.ExecuteCommand(
            f'OrbitWizard */Satellite/{sat_name} Geosynchronous '
            f'Inclination 0 SubsatellitePoint {longitude:.12f}'
        )
        propagator = GetBestInterface(satellite.Propagator)
        propagator.Step = 60.0
        # 先固定历元，显式区间使用Python3.8安全传参；不改变原60秒采样策略。
        GetBestInterface(propagator.InitialState.OrbitEpoch).SetExplicitTime(scenario.StartTime)
        set_explicit_interval_checked(root, propagator.EphemerisInterval,
                                      scenario.StartTime, scenario.StopTime, f"GEO {sat_name}")
        propagator.Propagate()
        verify_interval_checked(root, propagator.EphemerisInterval,
                                scenario.StartTime, scenario.StopTime, f"GEO {sat_name}传播后")
        finalize_created_node(root, satellite)
    except Exception:
        try:
            satellite.Unload()
        except Exception:
            pass
        raise
    return satellite


def create_satellite_from_parameters(root, scenario, sat_name, semi_major_axis_km, inclination_deg, 
                   eccentricity=0.001, true_anomaly_deg=0.0, raan_deg=0.0, 
                   arg_of_perigee_deg=0.0):
    """
    通过J2000惯性系六根数创建二体卫星（LEO/普通中继），历元为场景开始时刻。
    GEO定点使用专用同步轨道入口。
    
    参数:
        root: STK根对象
        scenario: 场景对象
        sat_name: 卫星名称
        semi_major_axis_km: 半长轴（千米）
        inclination_deg: 轨道倾角(度)
        eccentricity: 偏心率
        true_anomaly_deg: 真近点角(度)
        raan_deg: 升交点赤经(度)
        arg_of_perigee_deg: 近地点幅角(度)
    
    返回:
        卫星对象
    """
    satellite_raw = scenario.Children.New(STKObjects.eSatellite, sat_name)
    satellite = GetBestInterface(satellite_raw)
    
    # 设置Two-Body传播器
    satellite.SetPropagatorType(STKObjects.ePropagatorTwoBody)
    propagator = GetBestInterface(satellite.Propagator)
    
    # 设置分析间隔
    analysis_interval = scenario.Vgt.EventIntervals("AnalysisInterval")
    propagator.EphemerisInterval.SetImplicitInterval(analysis_interval)
    
    # 星历输出固定为60秒，不根据仿真时长另行推导步长。
    propagator.Step = 60.0
    # 所有参数卫星共享场景起点历元；参考系显式采用J2000惯性系。
    GetBestInterface(propagator.InitialState.OrbitEpoch).SetExplicitTime(scenario.StartTime)
    
    # 创建开普勒轨道参数
    keplerian_raw = propagator.InitialState.Representation.ConvertTo(
        STKUtil.eOrbitStateClassical
    )
    keplerian = GetBestInterface(keplerian_raw)
    keplerian.CoordinateSystemType = STKUtil.eCoordinateSystemJ2000
    
    # 设置轨道参数
    keplerian.SizeShapeType = STKObjects.eSizeShapeSemimajorAxis
    keplerian.LocationType = STKObjects.eLocationTrueAnomaly
    keplerian.Orientation.AscNodeType = STKObjects.eAscNodeRAAN
    
    size_shape = GetBestInterface(keplerian.SizeShape)
    asc_node = GetBestInterface(keplerian.Orientation.AscNode)
    location = GetBestInterface(keplerian.Location)
    
    # 大小形状
    size_shape.SemiMajorAxis = semi_major_axis_km
    size_shape.Eccentricity = eccentricity
    
    # 轨道定向
    keplerian.Orientation.Inclination = inclination_deg
    keplerian.Orientation.ArgOfPerigee = arg_of_perigee_deg
    asc_node.Value = raan_deg
    
    # 位置
    location.Value = true_anomaly_deg
    
    # 应用轨道参数并传播
    propagator.InitialState.Representation.Assign(keplerian)
    propagator.Propagate()
    
    # 传播完成即设置节点/ID颜色和轨道线状态，不等待场景末尾遍历。
    finalize_created_node(root, satellite)
    
    return satellite


def create_satellite_from_ephemeris(root, scenario, sat_name, ephemeris_file):
    """
    通过导入星历文件创建卫星对象
    
    参数:
        root: STK根对象
        scenario: 场景对象
        sat_name: 卫星名称
        ephemeris_file: 星历文件路径
    
    返回:
        卫星对象
    """
    # 如果已有同名卫星，先删除
    try:
        old_sat = scenario.Children.Item(sat_name)
        old_sat.Unload()
        print(f"[OK] 已删除旧卫星: {sat_name}")
    except Exception:
        pass

    # 创建 Satellite
    satellite_raw = scenario.Children.New(STKObjects.eSatellite, sat_name)
    satellite = GetBestInterface(satellite_raw)

    # 设置StkExternal传播器
    satellite.SetPropagatorType(STKObjects.ePropagatorStkExternal)

    # 获取StkExternal propagator
    prop = GetBestInterface(satellite.Propagator)

    # 设置星历文件路径
    prop.Filename = ephemeris_file

    # 传播轨迹
    prop.Propagate()

    finalize_created_node(root, satellite)

    print(f"[OK] 卫星创建并导入星历完成: {sat_name}")
    print(f"[OK] 星历文件: {ephemeris_file}")

    return satellite


def read_ssc_number_from_tle(tle_file):
    if not os.path.isfile(tle_file):
        raise FileNotFoundError(f"TLE file not found: {tle_file}")

    with open(tle_file, "r", encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if line.startswith("1 ") and len(line) >= 7:
                return line[2:7].strip()

    raise ValueError(f"Could not read SSC number from TLE file: {tle_file}")


def create_satellite_from_tle(root, scenario, sat_name, tle_file, ssc_number=None):
    if not os.path.isfile(tle_file):
        raise FileNotFoundError(f"TLE file not found: {tle_file}")

    if ssc_number is None:
        ssc_number = read_ssc_number_from_tle(tle_file)

    try:
        old_sat = scenario.Children.Item(sat_name)
        old_sat.Unload()
        print(f"[OK] 已删除旧卫星: {sat_name}")
    except Exception:
        pass

    satellite_raw = scenario.Children.New(STKObjects.eSatellite, sat_name)
    satellite = GetBestInterface(satellite_raw)

    satellite.SetPropagatorType(STKObjects.ePropagatorSGP4)
    propagator = GetBestInterface(satellite.Propagator)
    propagator.Step = 60.0
    set_explicit_interval_checked(root, propagator.EphemerisInterval,
                                  scenario.StartTime, scenario.StopTime, f"TLE {sat_name}")

    with stk_tle_import_path(tle_file) as tle_path:
        try:
            cmd = (
                f'ImportTLEFile * "{tle_path}" '
                f'SSCNumber {ssc_number} '
                f'Satellite Satellite/{sat_name} '
                f'AutoPropagate On '
                f'TimeStep 60.0 '
                f'Routine SGP4'
            )
            root.ExecuteCommand(cmd)
        except Exception as connect_error:
            print(f"[WARN] Connect ImportTLEFile failed: {connect_error}")
            print("[INFO] Trying SGP4 CommonTasks.AddSegsFromFile fallback...")
            propagator.CommonTasks.AddSegsFromFile(ssc_number, tle_path)
        # 导入可能更新传播范围；重新绑定申请区间，但不改TLE根数历元。
        # 普通传播失败不作为导入失败重试，样式也不进入导入回退分支。
        set_explicit_interval_checked(root, propagator.EphemerisInterval,
                                      scenario.StartTime, scenario.StopTime, f"TLE {sat_name}导入后")
        propagator.Propagate()
        verify_interval_checked(root, propagator.EphemerisInterval,
                                scenario.StartTime, scenario.StopTime, f"TLE {sat_name}传播后")

    # 必须在导入回退try/except之外，样式失败不能触发再次导入。
    finalize_created_node(root, satellite)

    print(f"[OK] 卫星创建并导入TLE完成: {sat_name}")
    print(f"[OK] TLE文件: {tle_file}")
    print(f"[OK] SSC编号: {ssc_number}")

    return satellite


def create_leo_tilted_constellation(root, scenario, config):
    """
    创建LEO倾斜轨道星座
    
    参数:
        root: STK根对象
        scenario: 场景对象
        config: 星座配置字典
    
    返回:
        卫星列表
    """
    name_prefix = config["name_prefix"]
    config = validate_leo_satellite_config(config, parent_dir)
    orbit_planes = config["orbit_planes"]
    sats_per_plane = config["sats_per_plane"]
    creation_mode = config["creation_mode"]
    
    satellites = []

    if orbit_planes <= 0 or sats_per_plane <= 0:
        print(
            f"  LEO Tilted 跳过创建：orbit_planes={orbit_planes}, "
            f"sats_per_plane={sats_per_plane}"
        )
        return satellites
    
    if creation_mode == "ephemeris":
        # 导入星历文件创建卫星
        ephemeris_dir = config.get("ephemeris_dir") or os.path.join(
            "Input_Files", "Ephemeris", "LEO_Tilted_Satellite"
        )
        ephemeris_file_pattern = config.get("ephemeris_file_pattern", "{name_prefix}_{plane}_{sat}.tle")
        
        # 构建星历文件目录的绝对路径
        ephemeris_dir_abs = os.path.abspath(os.path.join(parent_dir, ephemeris_dir))
        
        for plane in range(orbit_planes):
            for sat in range(sats_per_plane):
                sat_name = f"{name_prefix}_{plane}_{sat}"
                
                # 构建星历文件路径
                ephemeris_file = ephemeris_file_pattern.format(
                    name_prefix=name_prefix,
                    plane=plane,
                    sat=sat
                )
                ephemeris_file_abs = os.path.abspath(os.path.join(ephemeris_dir_abs, ephemeris_file))
                
                # 检查星历文件是否存在
                
                print(f"  文件是否存在: {os.path.exists(ephemeris_file_abs)}")
                if not os.path.exists(ephemeris_file_abs):
                    print(f"⚠️  TLE文件不存在: {ephemeris_file_abs}")
                    raise FileNotFoundError(ephemeris_file_abs)
                
                # 创建卫星
                print(f"  传给STK的路径: {ephemeris_file_abs}")
                satellite = create_satellite_from_tle(
                    root=root,
                    scenario=scenario,
                    sat_name=sat_name,
                    tle_file=ephemeris_file_abs
                )
                
                satellites.append(satellite)
    else:
        # 通过轨道参数创建卫星
        semi_major_axis = config["semi_major_axis"] / 1000.0
        inclination = config["inclination"]
        eccentricity = config.get("eccentricity", 0.001)
        # 面数变化后自动均匀分布，不再读取旧orbit_spacing常量。
        orbit_spacing = 360.0 / orbit_planes
        phase_factor = config.get("phase_factor", 0.0)
        phase_offset = 360.0 * phase_factor / (orbit_planes * sats_per_plane)
        
        for plane in range(orbit_planes):
            for sat in range(sats_per_plane):
                sat_name = f"{name_prefix}_{plane}_{sat}"
                
                # 计算轨道参数
                raan = normalize_angle(orbit_spacing * plane)
                true_anomaly = (360.0 / sats_per_plane * sat + phase_offset * plane) % 360.0
                
                satellite = create_satellite_from_parameters(
                    root=root,
                    scenario=scenario,
                    sat_name=sat_name,
                    semi_major_axis_km=semi_major_axis,
                    inclination_deg=inclination,
                    eccentricity=eccentricity,
                    true_anomaly_deg=true_anomaly,
                    raan_deg=raan,
                    arg_of_perigee_deg=0.0
                )
                
                satellites.append(satellite)
    
    return satellites


def create_leo_polar_constellation(root, scenario, config):
    """
    创建LEO极轨星座
    
    参数:
        root: STK根对象
        scenario: 场景对象
        config: 星座配置字典
    
    返回:
        卫星列表
    """
    name_prefix = config["name_prefix"]
    config = validate_leo_satellite_config(config, parent_dir)
    orbit_planes = config["orbit_planes"]
    sats_per_plane = config["sats_per_plane"]
    creation_mode = config["creation_mode"]
    
    satellites = []

    if orbit_planes <= 0 or sats_per_plane <= 0:
        print(
            f"  LEO Polar 跳过创建：orbit_planes={orbit_planes}, "
            f"sats_per_plane={sats_per_plane}"
        )
        return satellites
    
    if creation_mode == "ephemeris":
        # 导入星历文件创建卫星
        ephemeris_dir = config.get("ephemeris_dir") or os.path.join(
            "Input_Files", "Ephemeris", "LEO_Polar_Satellite"
        )
        ephemeris_file_pattern = config.get("ephemeris_file_pattern", "{name_prefix}_{plane}_{sat}.tle")
        
        # 构建星历文件目录的绝对路径
        ephemeris_dir_abs = os.path.abspath(os.path.join(parent_dir, ephemeris_dir))
        
        for plane in range(orbit_planes):
            for sat in range(sats_per_plane):
                sat_name = f"{name_prefix}_{plane}_{sat}"
                
                # 构建星历文件路径
                ephemeris_file = ephemeris_file_pattern.format(
                    name_prefix=name_prefix,
                    plane=plane,
                    sat=sat
                )
                ephemeris_file_abs = os.path.abspath(os.path.join(ephemeris_dir_abs, ephemeris_file))
                
                # 检查星历文件是否存在
                
                print(f"  文件是否存在: {os.path.exists(ephemeris_file_abs)}")
                if not os.path.exists(ephemeris_file_abs):
                    print(f"⚠️  TLE文件不存在: {ephemeris_file_abs}")
                    raise FileNotFoundError(ephemeris_file_abs)
                
                # 创建卫星
                print(f"  传给STK的路径: {ephemeris_file_abs}")
                satellite = create_satellite_from_tle(
                    root=root,
                    scenario=scenario,
                    sat_name=sat_name,
                    tle_file=ephemeris_file_abs
                )
                
                satellites.append(satellite)
    else:
        # 通过轨道参数创建卫星
        semi_major_axis = config["semi_major_axis"] / 1000.0
        inclination = config["inclination"]
        eccentricity = config.get("eccentricity", 0.001)
        phase_factor = config.get("phase_factor", 0.0)
        phase_offset = 360.0 * phase_factor / (orbit_planes * sats_per_plane)
        
        for plane in range(orbit_planes):
            for sat in range(sats_per_plane):
                sat_name = f"{name_prefix}_{plane}_{sat}"
                
                # 计算轨道参数
                raan = normalize_angle(360.0 / orbit_planes * plane)
                true_anomaly = (360.0 / sats_per_plane * sat + phase_offset * plane) % 360.0
                
                satellite = create_satellite_from_parameters(
                    root=root,
                    scenario=scenario,
                    sat_name=sat_name,
                    semi_major_axis_km=semi_major_axis,
                    inclination_deg=inclination,
                    eccentricity=eccentricity,
                    true_anomaly_deg=true_anomaly,
                    raan_deg=raan,
                    arg_of_perigee_deg=0.0
                )
                
                satellites.append(satellite)
    
    return satellites


def create_geo_constellation(root, scenario, system_idx, satellite_config, satellite_sensor_config):
    """
    创建单个系统的GEO卫星（来自 COMMUNICATION_SYSTEMS 的 satellite 配置）

    参数:
        root: STK根对象
        scenario: 场景对象
        system_idx: 现有系统命名标签（System1/2/3 对应 1/2/0）
        satellite_config: satellite 配置，支持 parameters / ephemeris 两种创建方式
        satellite_sensor_config: 当前系统的 satellite_sensor 配置字典

    返回:
        (卫星列表, Sensor列表)
    """
    config = validate_geo_satellite_config(
        satellite_config, parent_dir, f"GEO系统 {system_idx}", name_label=system_idx,
    )
    if config["count"] == 0:
        return [], []
    mode = config["creation_mode"]
    print(f"  创建GEO系统 {system_idx} 卫星（{mode}，{config['count']} 颗）...")

    satellites = []
    sensors = []

    for sat_idx in range(config["count"]):
        sat_name = f"GEO_{system_idx}_{sat_idx}"

        if mode == "ephemeris":
            tle_file = str(config["tle_files"][sat_idx])
            ssc_number = config["ssc_numbers"][sat_idx]
            print(f"    {sat_name} <- {tle_file}（目录编号 {ssc_number}）")
            satellite = create_satellite_from_tle(
                root=root, scenario=scenario, sat_name=sat_name,
                tle_file=tle_file, ssc_number=ssc_number,
            )
        else:
            satellite = create_geo_satellite_at_longitude(
                root=root,
                scenario=scenario,
                sat_name=sat_name,
                longitude_deg=config["longitudes"][sat_idx],
            )

        satellites.append(satellite)

    # 为当前系统的卫星创建 Sensor
    if satellites and satellite_sensor_config:
        sensor_type = satellite_sensor_config.get("type", "Conical")
        half_angle = float(satellite_sensor_config.get("half_angle", 90.0))
        pointing = satellite_sensor_config.get("pointing", "Earth")
        name_suffix = satellite_sensor_config.get("name_suffix", "_Sensor")

        for satellite in satellites:
            sensor_name = f"{satellite.InstanceName}{name_suffix}"
            sensor = create_sensor(
                root=root,
                parent=satellite,
                sensor_name=sensor_name,
                sensor_type=sensor_type,
                half_angle=half_angle,
                pointing=pointing,
            )
            if sensor is not None:
                sensors.append(sensor)
        print(f"  GEO系统 {system_idx} 创建 {len(satellites)} 颗卫星, {len(sensors)} 个Sensor")

    return satellites, sensors


def create_relay_satellites(root, scenario, config):
    """
    创建中继卫星
    
    参数:
        root: STK根对象
        scenario: 场景对象
        config: 星座配置字典
    
    返回:
        卫星列表
    """
    print("创建中继卫星...")
    
    count = config["count"]
    
    if count == 0:
        return []
    
    name_prefix = config["name_prefix"]
    semi_major_axis_km = config["semi_major_axis"] / 1000.0
    inclination_deg = config["inclination"]
    eccentricity = config.get("eccentricity", 0.001)
    
    satellites = []
    
    for i in range(count):
        sat_name = f"{name_prefix}_{i}"
        
        satellite = create_satellite_from_parameters(
                root=root,
                scenario=scenario,
                sat_name=sat_name,
                semi_major_axis_km=semi_major_axis_km,
                inclination_deg=inclination_deg,
                eccentricity=eccentricity,
                true_anomaly_deg=0.0,
                raan_deg=0.0,
                arg_of_perigee_deg=0.0
            )
        
        satellites.append(satellite)
    
    return satellites


# ===================== 地面设施创建函数 =====================

def create_facility(root, scenario, facility_name, lat_deg, lon_deg, alt_km=0.0):
    """
    创建地面设施（Facility对象）
    
    参数:
        root: STK根对象
        scenario: 场景对象
        facility_name: 设施名称
        lat_deg: 纬度(度)
        lon_deg: 经度(度)
        alt_km: 高度
    
    返回:
        设施对象
    """
    facility_raw = scenario.Children.New(STKObjects.eFacility, facility_name)
    facility = GetBestInterface(facility_raw)
    
    # 设置位置
    position = GetBestInterface(facility.Position)
    position.AssignGeodetic(lat_deg, lon_deg, alt_km)
    finalize_created_node(root, facility)
    
    return facility


def create_aircraft(
        root, 
        scenario, 
        aircraft_name, 
        lat_deg=None, 
        lon_deg=None, 
        alt_km=0.0, 
        use_external_trajectory=False
    ):
    """
    创建飞行终端（Aircraft对象）
    
    参数:
        root: STK根对象
        scenario: 场景对象
        aircraft_name: 飞行器名称
        lat_deg: 纬度(度)
        lon_deg: 经度(度)
        alt_km: 高度(千米)
        use_external_trajectory: 是否使用外部轨迹文件
    
    返回:
        飞行器对象
    """
    aircraft_raw = scenario.Children.New(STKObjects.eAircraft, aircraft_name)
    aircraft = GetBestInterface(aircraft_raw)
    
    # 此函数仅分配Aircraft/初始航点；最终样式由完成轨迹和姿态的上层设置一次。
    # 如果使用外部轨迹，不创建waypoint
    if use_external_trajectory:
        return aircraft
    
    # 普通GreatArc模式
    route = GetBestInterface(aircraft.Route)
    
    # 添加航点（注意：STK中 Waypoint.Altitude 单位是千米）
    waypoint = route.Waypoints.Add()
    waypoint.Latitude = lat_deg
    waypoint.Longitude = lon_deg
    waypoint.Altitude = alt_km  # 单位：千米
    
    return aircraft


def import_aircraft_trajectory(aircraft, trajectory_file):
    """
    给Aircraft对象导入.e格式的Ephemeris轨迹文件
    
    参数:
        aircraft: 已创建Aircraft对象
        trajectory_file: .e格式的Ephemeris轨迹文件路径
    
    返回:
        bool: 是否成功
    """
    try:
        # 获取Aircraft接口
        ac_model = aircraft.QueryInterface(STKObjects.IAgAircraft)
        
        # 检查是否支持StkExternal传播器
        if not ac_model.IsRouteTypeSupported(STKObjects.ePropagatorStkExternal):
            print(f"  ⚠️  不支持StkExternal传播器")
            return False
        
        # 设置Route类型为StkExternal
        ac_model.SetRouteType(STKObjects.ePropagatorStkExternal)
        
        # 获取StkExternal传播器接口
        stk_external = ac_model.Route.QueryInterface(STKObjects.IAgVePropagatorStkExternal)
        
        # 设置文件格式为STK Ephemeris
        stk_external.FileFormat = STKObjects.eStkExternalEphemerisFormatSTK
        
        # 设置轨迹文件路径
        stk_external.Filename = trajectory_file
        
        # 传播轨迹
        stk_external.Propagate()
        loaded_path = os.path.normcase(os.path.abspath(str(stk_external.Filename)))
        expected_path = os.path.normcase(os.path.abspath(trajectory_file))
        if loaded_path != expected_path:
            raise RuntimeError(f"STK 轨迹文件回读不一致: {stk_external.Filename}")
        
        print(f"  [成功] 导入轨迹文件: {trajectory_file}")
        return True
    except Exception as e:
        print(f"  ⚠️  导入轨迹文件失败: {e}")
        return False


_MONTH_NUMBERS = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
    "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}


def _parse_stk_epoch(value):
    match = re.fullmatch(
        r"\s*(\d{1,2})\s+([A-Za-z]{3})\s+(\d{4})\s+"
        r"(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?\s*",
        value,
    )
    if not match or match.group(2).title() not in _MONTH_NUMBERS:
        raise ValueError(f"不支持的 STK UTCG 时间: {value}")
    fraction = (match.group(7) or "0")[:6].ljust(6, "0")
    return datetime(
        int(match.group(3)), _MONTH_NUMBERS[match.group(2).title()], int(match.group(1)),
        int(match.group(4)), int(match.group(5)), int(match.group(6)), int(fraction),
    )


def _read_stk_external_file_metadata(file_path, kind):
    """读取 .e/.a 的 Epoch、声明点数和相对时间列。"""
    expected_section = "BEGIN Ephemeris" if kind == "ephemeris" else "BEGIN Attitude"
    point_key = "NumberOfEphemerisPoints" if kind == "ephemeris" else "NumberOfAttitudePoints"
    data_markers = (
        {"EphemerisLLATimePos", "EphemerisTimePos"}
        if kind == "ephemeris"
        else {"AttitudeTimeQuaternions"}
    )
    with open(file_path, "r", encoding="utf-8-sig") as file_obj:
        lines = file_obj.readlines()
    if not lines or lines[0].strip().lower() != "stk.v.11.0":
        raise ValueError(f"{file_path} 不是 stk.v.11.0 外部文件")
    if not any(line.strip() == expected_section for line in lines):
        raise ValueError(f"{file_path} 缺少 {expected_section}")

    declared_count = None
    epoch_text = None
    marker_index = None
    for index, raw_line in enumerate(lines):
        line = raw_line.strip()
        if line.startswith(point_key):
            declared_count = int(line.split()[-1])
        elif line.startswith("ScenarioEpoch"):
            epoch_text = line[len("ScenarioEpoch"):].strip()
        elif line in data_markers:
            marker_index = index
    if declared_count is None or epoch_text is None or marker_index is None:
        raise ValueError(f"{file_path} 的头字段不完整")

    times = []
    for raw_line in lines[marker_index + 1:]:
        line = raw_line.strip()
        if not line or line.startswith("END "):
            continue
        first_token = line.split()[0]
        try:
            times.append(float(first_token))
        except ValueError as exc:
            raise ValueError(f"{file_path} 存在无法解析的数据行: {line}") from exc
    if len(times) != declared_count:
        raise ValueError(f"{file_path} 声明 {declared_count} 点，实际读取 {len(times)} 点")
    if not times or any(later <= earlier for earlier, later in zip(times, times[1:])):
        raise ValueError(f"{file_path} 的时间列为空或不是严格递增")
    return {
        "epoch_text": epoch_text,
        "epoch": _parse_stk_epoch(epoch_text),
        "declared_count": declared_count,
        "times": times,
    }


def validate_aircraft_external_files(ephemeris_file, attitude_file, scenario_config):
    ephemeris = _read_stk_external_file_metadata(ephemeris_file, "ephemeris")
    attitude = _read_stk_external_file_metadata(attitude_file, "attitude")
    if ephemeris["epoch"] != attitude["epoch"]:
        raise ValueError("飞行终端 .e/.a 的 ScenarioEpoch 不一致")
    if ephemeris["declared_count"] != attitude["declared_count"]:
        raise ValueError("飞行终端 .e/.a 的点数不一致")
    if len(ephemeris["times"]) != len(attitude["times"]) or any(
        abs(left - right) > 1.0e-9
        for left, right in zip(ephemeris["times"], attitude["times"])
    ):
        raise ValueError("飞行终端 .e/.a 的采样时间不一致")

    scenario_start = _parse_stk_epoch(scenario_config["start_time"])
    scenario_stop = _parse_stk_epoch(scenario_config["stop_time"])
    data_start = ephemeris["epoch"] + timedelta(seconds=ephemeris["times"][0])
    data_stop = ephemeris["epoch"] + timedelta(seconds=ephemeris["times"][-1])
    if data_start > scenario_start or data_stop < scenario_stop:
        raise ValueError(
            "飞行终端外部文件没有完整覆盖场景时间: "
            f"数据 {data_start} 至 {data_stop}，场景 {scenario_start} 至 {scenario_stop}"
        )
    return ephemeris


def import_aircraft_attitude(aircraft, attitude_file):
    """通过 STK 11.6 Object Model 加载 Aircraft 的预计算姿态文件。"""
    ac_model = aircraft.QueryInterface(STKObjects.IAgAircraft)
    if not ac_model.IsAttitudeTypeSupported(STKObjects.eAttitudeStandard):
        raise RuntimeError("Aircraft 不支持 Standard Attitude")
    ac_model.SetAttitudeType(STKObjects.eAttitudeStandard)
    standard = ac_model.Attitude.QueryInterface(STKObjects.IAgVeRouteAttitudeStandard)
    external = standard.External.QueryInterface(STKObjects.IAgVeAttExternal)
    external.Load(os.path.abspath(attitude_file))
    if not bool(external.Enabled):
        raise RuntimeError("STK 未启用预计算姿态")
    loaded_path = os.path.normcase(os.path.abspath(str(external.FilePath)))
    expected_path = os.path.normcase(os.path.abspath(attitude_file))
    if loaded_path != expected_path:
        raise RuntimeError(f"STK 姿态文件回读不一致: {external.FilePath}")
    if not str(external.StartTime).strip() or not str(external.StopTime).strip():
        raise RuntimeError("STK 未返回预计算姿态的有效时间")
    print(
        f"  [成功] 导入姿态文件: {expected_path}\n"
        f"         有效时间: {external.StartTime} -> {external.StopTime}"
    )
    return True


def create_ground_stations(root, scenario, config, system_idx=None):
    """
    创建地面站（支持随机模式和文件导入模式）

    参数:
        root: STK根对象
        scenario: 场景对象
        config: 地面站配置字典（来自 COMMUNICATION_SYSTEMS[system][ground_station]）
        system_idx: 当前系统索引（0开始），用于命名 GroundStation_{system_idx}_{station_idx}。
                    为 None 时，使用旧的 {name_prefix}_{i} 命名（兼容固定终端等非系统对象）

    返回:
        地面站列表
    """
    if system_idx is not None:
        print(f"  创建系统 {system_idx} 地面站...")
    else:
        print("创建地面站...")

    name_prefix = config["name_prefix"]
    position_source = config.get("position_source", "random")
    if position_source == "parameter":
        position_source = "random"

    stations = []

    if position_source == "file":
        position_file = config.get("position_file", "")

        if position_file:
            file_path = os.path.abspath(os.path.join(parent_dir, position_file))

            try:
                positions = load_ground_positions_from_csv(file_path)
                print(f"  从文件加载 {len(positions)} 个地面站位置")

                for i, (lon, lat, alt_km) in enumerate(positions):
                    if system_idx is not None:
                        station_name = f"GroundStation_{system_idx}_{i}"
                    else:
                        station_name = f"{name_prefix}_{i}"

                    station = create_facility(
                        root=root,
                        scenario=scenario,
                        facility_name=station_name,
                        lat_deg=lat,
                        lon_deg=lon,
                        alt_km=alt_km,
                    )

                    stations.append(station)
            except FileNotFoundError as e:
                print(f"  ⚠️ {e}")
                print("  使用随机模式创建地面站")
                position_source = "random"
        else:
            print("  ⚠️ 未指定位置文件，使用随机模式创建地面站")
            position_source = "random"

    if position_source == "random":
        count = config["count"]
        lat_range = config["lat_range"]
        lon_range = config["lon_range"]
        alt_range = config["alt_range"]

        for i in range(count):
            if system_idx is not None:
                station_name = f"GroundStation_{system_idx}_{i}"
            else:
                station_name = f"{name_prefix}_{i}"

            lat_deg = random.uniform(lat_range[0], lat_range[1])
            lon_deg = random.uniform(lon_range[0], lon_range[1])
            alt_km = random.uniform(alt_range[0], alt_range[1])

            station = create_facility(
                root=root,
                scenario=scenario,
                facility_name=station_name,
                lat_deg=lat_deg,
                lon_deg=lon_deg,
                alt_km=alt_km,
            )

            stations.append(station)

    return stations


def create_fixed_terminals(root, scenario, config):
    """
    创建固定地面终端（支持随机模式和文件导入模式）
    
    参数:
        root: STK根对象
        scenario: 场景对象
        config: 固定终端配置字典
    
    返回:
        固定终端列表
    """
    print("创建固定地面终端...")
    
    name_prefix = config["name_prefix"]
    position_source = config.get("position_source", "random")
    if position_source == "parameter":
        position_source = "random"
    
    terminals = []
    
    if position_source == "file":
        position_file = config.get("position_file", "")
        
        if position_file:
            file_path = os.path.abspath(os.path.join(parent_dir, position_file))
            
            try:
                positions = load_ground_positions_from_csv(file_path)
                print(f"  从文件加载 {len(positions)} 个固定终端位置")
                
                for i, (lon, lat, alt_km) in enumerate(positions):
                    terminal_name = f"{name_prefix}{i}"
                    
                    terminal = create_facility(
                        root=root,
                        scenario=scenario,
                        facility_name=terminal_name,
                        lat_deg=lat,
                        lon_deg=lon,
                        alt_km=alt_km
                    )
                    
                    terminals.append(terminal)
            except FileNotFoundError as e:
                print(f"  ⚠️ {e}")
                print("  使用随机模式创建固定终端")
                position_source = "random"
        else:
            print("  ⚠️ 未指定位置文件，使用随机模式创建固定终端")
            position_source = "random"
    
    if position_source == "random":
        count = config["count"]
        lat_range = config["lat_range"]
        lon_range = config["lon_range"]
        alt_range = config["alt_range"]
        
        for i in range(count):
            terminal_name = f"{name_prefix}{i}"
            
            lat_deg = random.uniform(lat_range[0], lat_range[1])
            lon_deg = random.uniform(lon_range[0], lon_range[1])
            alt_km = random.uniform(alt_range[0], alt_range[1])
            
            terminal = create_facility(
                root=root,
                scenario=scenario,
                facility_name=terminal_name,
                lat_deg=lat_deg,
                lon_deg=lon_deg,
                alt_km=alt_km
            )
            
            terminals.append(terminal)
    
    return terminals


def create_ttc_stations(root, scenario, config):
    """
    Create TTC_Station Facility objects from a position CSV.

    TTC stations are file-only ground facilities. They keep a distinct
    TTC_Station_ prefix so they are not mixed with system GroundStation_*
    objects in later exports or routing work.
    """
    print("创建TTC测控站...")

    if not config:
        return []

    position_source = config.get("position_source", "file")
    if position_source != "file":
        raise ValueError("TTC_Station only supports position_source='file'")

    position_file = config.get("position_file", "")
    if not position_file:
        raise ValueError("TTC_Station position_file is required")

    name_prefix = config.get("name_prefix", "TTC_Station_")
    file_path = os.path.abspath(os.path.join(parent_dir, position_file))
    positions = load_ground_positions_from_csv(file_path)

    stations = []
    print(f"  从文件加载 {len(positions)} 个TTC测控站位置")

    for i, (lon, lat, alt_km) in enumerate(positions):
        station_name = f"{name_prefix}{i}"

        station = create_facility(
            root=root,
            scenario=scenario,
            facility_name=station_name,
            lat_deg=lat,
            lon_deg=lon,
            alt_km=alt_km,
        )

        stations.append(station)

    return stations


def create_mobile_terminals(root, scenario, config, scenario_config):
    """
    创建飞行终端（移动终端）
    支持两种模式：
    - 文件模式 (use_trajectory=True): 从外部轨迹文件导入
    - 参数模式 (use_trajectory=False): 手动设置起点/终点/速度/加速度，中间航点随机

    参数:
        root: STK根对象
        scenario: 场景对象
        config: 飞行终端配置字典
        scenario_config: 场景配置字典（包含时间范围）

    返回:
        飞行终端列表
    """
    print("创建飞行终端...")

    count = config["count"]
    name_prefix = config["name_prefix"]
    use_trajectory = config.get("use_trajectory", False)
    trajectory_dir = config.get("trajectory_dir", "")
    trajectory_format = config.get("trajectory_format", "txt")
    trajectory_file_pattern = config.get("trajectory_file_pattern", "{terminal_name}.{trajectory_format}")
    attitude_dir = config.get("attitude_dir", "")
    attitude_format = config.get("attitude_format", "a")
    attitude_file_pattern = config.get("attitude_file_pattern", "{terminal_name}.{attitude_format}")

    # 起始位置/目标位置（从配置读取，None 时随机）
    start_pos_config = config.get("start_position", {})
    target_pos_config = config.get("target_position", {})
    has_start_pos = (
        start_pos_config.get("latitude_deg") is not None
        and start_pos_config.get("longitude_deg") is not None
    )
    has_target_pos = (
        target_pos_config.get("latitude_deg") is not None
        and target_pos_config.get("longitude_deg") is not None
    )

    # 速度和加速度：从配置顶层读取，单位 m/s 和 m/s^2，转为 km/s 和 km/s^2
    flight_speed_m_s = config.get("flight_speed_m_s", 250.0)
    acceleration_m_s2 = config.get("acceleration_m_s2", 0.0)
    initial_speed_kmps = float(flight_speed_m_s) / 1000.0
    acceleration_kmps2 = float(acceleration_m_s2) / 1000.0

    # 随机航点配置
    waypoints_config = config.get("waypoints", {})
    num_waypoints = waypoints_config.get("num_waypoints", 5)
    altitude_km = waypoints_config.get("altitude_km", 80)
    random_seed = waypoints_config.get("random_seed", 42)

    # 转弯半径（千米），默认 5 km
    turn_radius_km = 5.0

    terminals = []

    for i in range(count):
        terminal_name = f"{name_prefix}{i}"

        if use_trajectory:
            trajectory_filename = trajectory_file_pattern.format(
                i=i, terminal_name=terminal_name, trajectory_format=trajectory_format
            )
            attitude_filename = attitude_file_pattern.format(
                i=i, terminal_name=terminal_name, attitude_format=attitude_format
            )
            trajectory_abs_path = os.path.abspath(
                os.path.join(parent_dir, trajectory_dir, trajectory_filename)
                if trajectory_dir else os.path.join(parent_dir, trajectory_filename)
            )
            attitude_abs_path = os.path.abspath(
                os.path.join(parent_dir, attitude_dir, attitude_filename)
                if attitude_dir else os.path.join(parent_dir, attitude_filename)
            )

            terminal = None
            try:
                missing = [path for path in (trajectory_abs_path, attitude_abs_path) if not os.path.isfile(path)]
                if missing:
                    raise FileNotFoundError("飞行终端外部文件缺失: " + ", ".join(missing))
                metadata = validate_aircraft_external_files(
                    trajectory_abs_path, attitude_abs_path, scenario_config
                )
                print(
                    f"  [校验] {terminal_name}: {metadata['declared_count']} 点，"
                    f"{metadata['times'][0]:g}-{metadata['times'][-1]:g} 秒"
                )
                terminal = create_aircraft(
                    root=root,
                    scenario=scenario,
                    aircraft_name=terminal_name,
                    lat_deg=0.0,
                    lon_deg=0.0,
                    alt_km=0.0,
                    use_external_trajectory=True,
                )
                if not import_aircraft_trajectory(terminal, trajectory_abs_path):
                    raise RuntimeError(f"STK 无法加载轨迹文件: {trajectory_abs_path}")
                import_aircraft_attitude(terminal, attitude_abs_path)
                finalize_created_node(root, terminal)
                terminals.append(terminal)
                print(f"  [导入] 终端 {terminal_name} 的轨迹和姿态均已生效")
            except Exception as error:
                if terminal is not None:
                    try:
                        terminal.Unload()
                    except Exception:
                        pass
                raise RuntimeError(f"飞行终端 {terminal_name} 创建失败: {error}") from error
        else:
            # 参数模式：使用 GreatArc Route + Specify Rate/Acc Method
            # 手动设置起点/终点/速度/加速度，中间航点随机
            try:
                # 1. 确定起点位置
                if has_start_pos:
                    start_lat = float(start_pos_config["latitude_deg"])
                    start_lon = float(start_pos_config["longitude_deg"])
                    start_alt_m = start_pos_config.get("altitude_m", None)
                    start_alt_km = float(start_alt_m) / 1000.0 if start_alt_m is not None else altitude_km
                else:
                    start_lat = random.uniform(-60.0, 60.0)
                    start_lon = random.uniform(-120.0, 120.0)
                    start_alt_km = altitude_km

                # 2. 确定终点位置
                if has_target_pos:
                    end_lat = float(target_pos_config["latitude_deg"])
                    end_lon = float(target_pos_config["longitude_deg"])
                    end_alt_m = target_pos_config.get("altitude_m", None)
                    end_alt_km = float(end_alt_m) / 1000.0 if end_alt_m is not None else altitude_km
                else:
                    end_lat = random.uniform(-60.0, 60.0)
                    end_lon = random.uniform(-120.0, 120.0)
                    end_alt_km = altitude_km

                # 3. 创建 Aircraft 对象（使用 GreatArc Route）
                aircraft_raw = scenario.Children.New(STKObjects.eAircraft, terminal_name)
                terminal = GetBestInterface(aircraft_raw)
                terminal.SetRouteType(STKObjects.ePropagatorGreatArc)

                # 4. 获取 Route 接口
                ac_model = GetBestInterface(terminal)
                route = GetBestInterface(ac_model.Route)

                # 5. 设置 Route Method = Specify Rate/Acc
                set_route_method_specify_rate_acc(route)

                # 6. 清空默认航点
                route.Waypoints.RemoveAll()

                # 7. 生成航点（起点/终点固定，中间随机扰动）
                waypoints_lla = generate_random_waypoints(
                    start_lat=start_lat,
                    start_lon=start_lon,
                    end_lat=end_lat,
                    end_lon=end_lon,
                    num_waypoints=num_waypoints,
                    altitude_km=altitude_km,
                    random_seed=random_seed + i,
                    start_alt_km=start_alt_km,
                    end_alt_km=end_alt_km,
                    lat_random_range=1.0,
                    lon_random_range=1.0,
                )

                # 8. 根据加速度递推计算每个航点的速度
                speeds_kmps = compute_speeds_by_acceleration(
                    waypoints_lla=waypoints_lla,
                    initial_speed_kmps=initial_speed_kmps,
                    acceleration_kmps2=acceleration_kmps2,
                    min_speed_kmps=0.001,
                )

                # 9. 将航点写入 STK：每个航点设置 Latitude/Longitude/Altitude/Speed/Acceleration/TurnRadius
                for (lat, lon, alt_km), speed in zip(waypoints_lla, speeds_kmps):
                    wp = route.Waypoints.Add()
                    wp.Latitude = float(lat)
                    wp.Longitude = float(lon)
                    wp.Altitude = float(alt_km)
                    wp.Speed = float(speed)
                    wp.Acceleration = float(acceleration_kmps2)
                    wp.TurnRadius = float(turn_radius_km)

                # 10. 传播轨迹
                route.Propagate()
                finalize_created_node(root, terminal)

                print(f"  [参数] 终端 {terminal_name}: 起点({start_lat:.4f}, {start_lon:.4f}, {start_alt_km:.1f}km) -> 终点({end_lat:.4f}, {end_lon:.4f}, {end_alt_km:.1f}km), 初始速度={initial_speed_kmps:.4f} km/s, 加速度={acceleration_kmps2:.6f} km/s^2, 航点数={len(waypoints_lla)}")
            except InitialStyleError:
                # 创建期样式失败必须终止，不能被普通航点失败的跳过逻辑吞掉。
                raise
            except Exception as e:
                print(f"  ❌ 终端 {terminal_name} 创建失败: {e}")
                continue

            terminals.append(terminal)

    return terminals


def stk_path(obj):
    """
    将STK对象路径转换为Connect命令路径格式
    
    参数:
        obj: STK对象
    
    返回:
        str: Connect命令路径格式（带*/前缀）
    """
    path = obj.Path
    
    # 去掉 Application/STK/Scenario/场景名 前缀
    if "/Scenario/" in path:
        path = path.split("/Scenario/")[-1]
    
    # 去掉 Scenario 名字（* 已经代表当前 Scenario）
    parts = path.split("/")
    if len(parts) > 1:
        path = "/".join(parts[1:])
    
    return f"*/{path}"


# ===================== Sensor创建函数 =====================

def create_sensor(root, parent, sensor_name, sensor_type="Conical", half_angle=90.0, pointing="Earth"):
    """
    创建Sensor对象
    
    参数:
        root: STK根对象
        parent: 父对象（卫星、地面设施等）
        sensor_name: Sensor名称
        sensor_type: Sensor类型
        half_angle: 半锥角(度)
        pointing: 指向方向
    
    返回:
        Sensor对象
    """
    sensor_raw = parent.Children.New(STKObjects.eSensor, sensor_name)
    sensor = GetBestInterface(sensor_raw)
    
    if str(sensor_type).lower() not in ("conical", "simple conic", "simple_conic"):
        sensor.Unload()
        raise ValueError(f"当前后端只支持 Simple Conic Sensor，收到: {sensor_type}")

    # STK 11.6 CommonTasks 会同时切换接口类型并写入参数。固定 Az-El
    # (0, 90, 0) 的中心轴是父对象机体系 +Z；Aircraft 因而跟随外部姿态。
    try:
        common_tasks = GetBestInterface(sensor.CommonTasks)
        common_tasks.SetPatternSimpleConic(float(half_angle), 0.1)
        common_tasks.SetPointingFixedAzEl(
            0.0,
            90.0,
            STKUtil.eAzElAboutBoresightHold,
        )
    except Exception:
        sensor.Unload()
        raise
    
    # 卫星Sensor直接进入最终绿色/关闭状态，避免先显示后由末尾遍历关闭。
    if str(parent.ClassName) == "Satellite":
        try:
            apply_created_satellite_sensor_style(root, sensor)
        except InitialStyleError:
            try:
                sensor.Unload()
            except Exception:
                pass
            raise
        return sensor

    # 其他Sensor保留全局显隐配置及普通显示失败警告策略。
    show_in_stk = SENSOR_DISPLAY_CONFIG.get("show_in_stk", False)
    try:
        full_path = stk_path(sensor)
        cmd = f'Graphics {full_path} Show {"On" if show_in_stk else "Off"}'
        root.ExecuteCommand(cmd)
    except Exception as e:
        print(f"  ⚠️ 无法设置Sensor显示状态: {e}")
    
    return sensor


def create_sensors_for_satellites(root, satellites, satellite_sensor_config):
    """
    为卫星创建 Sensor（直接从系统的 satellite_sensor_config 读取参数）

    参数:
        root: STK根对象
        satellites: 卫星列表
        satellite_sensor_config: 系统 satellite_sensor 配置字典（type, half_angle, pointing, name_suffix）

    返回:
        Sensor列表
    """
    if not satellite_sensor_config:
        return []

    sensor_type = satellite_sensor_config.get("type", "Conical")
    half_angle = float(satellite_sensor_config.get("half_angle", 90.0))
    pointing = satellite_sensor_config.get("pointing", "Earth")
    name_suffix = satellite_sensor_config.get("name_suffix", "_Sensor")

    sensors = []

    for satellite in satellites:
        sensor_name = f"{satellite.InstanceName}{name_suffix}"

        sensor = create_sensor(
            root=root,
            parent=satellite,
            sensor_name=sensor_name,
            sensor_type=sensor_type,
            half_angle=half_angle,
            pointing=pointing,
        )

        if sensor is not None:
            sensors.append(sensor)

    return sensors


# ===================== Constellation创建函数 =====================

def create_constellation(root, scenario, constellation_name, objects, strict=False):
    """
    创建Constellation并将对象添加到其中
    
    参数:
        root: STK根对象
        scenario: 场景对象
        constellation_name: Constellation名称
        objects: 要添加的对象列表
    
    返回:
        Constellation对象
    """
    print(f"创建Constellation: {constellation_name}")
    try:
        scenario.Children.Item(constellation_name).Unload()
        print(f"  已卸载旧 Constellation: {constellation_name}")
    except Exception:
        pass

    constellation_raw = scenario.Children.New(STKObjects.eConstellation, constellation_name)
    constellation = GetBestInterface(constellation_raw)
    
    for obj in objects:
        if obj is not None:
            try:
                constellation.Objects.AddObject(obj)
            except Exception as error:
                if strict:
                    constellation.Unload()
                    raise RuntimeError(
                        f"无法把 {getattr(obj, 'InstanceName', obj)} 加入 {constellation_name}"
                    ) from error
    if strict and int(constellation.Objects.Count) != len([obj for obj in objects if obj is not None]):
        constellation.Unload()
        raise RuntimeError(f"{constellation_name} 的成员数与输入对象数不一致")
    
    return constellation


def create_sensors_for_ground_stations(root, stations, ground_station_sensor_config):
    """
    为地面站创建 Sensor（从系统 ground_station_sensor 配置读取参数）

    参数:
        root: STK根对象
        stations: 地面站列表
        ground_station_sensor_config: 系统 ground_station_sensor 配置字典

    返回:
        Sensor列表
    """
    if not ground_station_sensor_config:
        return []

    sensor_type = ground_station_sensor_config.get("type", "Conical")
    half_angle = float(ground_station_sensor_config.get("half_angle", 90.0))
    pointing = ground_station_sensor_config.get("pointing", "Sky")
    name_suffix = ground_station_sensor_config.get("name_suffix", "_Sensor")

    sensors = []

    for station in stations:
        sensor_name = f"{station.InstanceName}{name_suffix}"

        sensor = create_sensor(
            root=root,
            parent=station,
            sensor_name=sensor_name,
            sensor_type=sensor_type,
            half_angle=half_angle,
            pointing=pointing,
        )

        if sensor is not None:
            sensors.append(sensor)

    return sensors


def create_sensors_for_mobile_terminals(root, terminals, mobile_terminal_sensor_config):
    """
    为移动终端创建Sensor（从 GROUND_FACILITIES.mobile_terminals.sensor 读取参数）

    参数:
        root: STK根对象
        terminals: 移动终端列表
        mobile_terminal_sensor_config: mobile_terminals.sensor 配置字典

    返回:
        Sensor列表
    """
    print("为移动终端创建Sensor...")

    if not mobile_terminal_sensor_config:
        return []

    sensor_type = mobile_terminal_sensor_config.get("type", "Conical")
    half_angle = float(mobile_terminal_sensor_config.get("half_angle", 90.0))
    pointing = mobile_terminal_sensor_config.get("pointing", "Sky")
    name_suffix = mobile_terminal_sensor_config.get("name_suffix", "_Sensor")

    sensors = []

    for terminal in terminals:
        sensor_name = f"{terminal.InstanceName}{name_suffix}"

        sensor = create_sensor(
            root=root,
            parent=terminal,
            sensor_name=sensor_name,
            sensor_type=sensor_type,
            half_angle=half_angle,
            pointing=pointing,
        )

        if sensor is not None:
            sensors.append(sensor)

    return sensors


def create_sensors_for_fixed_terminals(root, terminals, fixed_terminal_sensor_config):
    """
    为固定终端创建Sensor（从 GROUND_FACILITIES.fixed_terminals.sensor 读取参数）

    参数:
        root: STK根对象
        terminals: 固定终端列表
        fixed_terminal_sensor_config: fixed_terminals.sensor 配置字典

    返回:
        Sensor列表
    """
    print("为固定终端创建Sensor...")

    if not fixed_terminal_sensor_config:
        return []

    sensor_type = fixed_terminal_sensor_config.get("type", "Conical")
    half_angle = float(fixed_terminal_sensor_config.get("half_angle", 90.0))
    pointing = fixed_terminal_sensor_config.get("pointing", "Sky")
    name_suffix = fixed_terminal_sensor_config.get("name_suffix", "_Sensor")

    sensors = []

    for terminal in terminals:
        sensor_name = f"{terminal.InstanceName}{name_suffix}"

        sensor = create_sensor(
            root=root,
            parent=terminal,
            sensor_name=sensor_name,
            sensor_type=sensor_type,
            half_angle=half_angle,
            pointing=pointing,
        )

        if sensor is not None:
            sensors.append(sensor)

    return sensors


# ===================== 场景构建主函数 =====================

def build_complete_scenario(stk_connector):
    """
    构建完整场景（新版：按 COMMUNICATION_SYSTEMS 循环）

    每个系统内部顺序：卫星 -> 卫星Sensor -> 地面站 -> 地面站Sensor
    - GEO系统（System1/2/3）: 使用 create_geo_constellation
    - LEO系统（System4）: 使用 leo_tilted + leo_polar 从 system[satellite] 读取
    - 固定终端/飞行终端/中继卫星：从 GROUND_FACILITIES / RELAY_SATELLITE 读取，
      不在系统循环中重复创建。

    参数:
        stk_connector: STK连接器对象

    返回:
        tuple: (是否成功, 场景对象)
    """
    # 直接调用构建器也必须先校验，避免旧场景在配置错误时被关闭。
    validate_scenario_input_files(parent_dir, COMMUNICATION_SYSTEMS, GROUND_FACILITIES)

    # 创建场景
    print("2. 创建场景")

    scenario = stk_connector.create_scenario(
        scenario_name=SCENARIO_CONFIG["name"],
        start_time=SCENARIO_CONFIG["start_time"],
        stop_time=SCENARIO_CONFIG["stop_time"],
    )

    if scenario is None:
        print("❌ 场景创建失败")
        return False, None

    print()

    # -------------------- 系统循环创建：卫星 -> 卫星Sensor -> 地面站 -> 地面站Sensor
    print("3. 按系统创建卫星与地面设施")

    all_satellites = []
    all_sat_sensors = []
    all_ground_stations = []
    all_ground_station_sensors = []

    for system_idx, (system_name, system_config) in enumerate(COMMUNICATION_SYSTEMS.items()):
        # 命名标签：决定 GEO_{label}_x / GroundStation_{label}_x 中的 label
        name_label = SYSTEM_NAME_LABEL_MAP.get(system_name, system_idx)
        print(f"\n  --- 系统 {system_name} (命名标签 {name_label}) ---")

        satellite_config = system_config["satellite"]
        satellite_sensor_config = system_config.get("satellite_sensor", {})
        ground_station_config = system_config.get("ground_station", {})
        ground_station_sensor_config = system_config.get("ground_station_sensor", {})

        constellation_type = satellite_config.get("constellation_type", "geo").lower()

        # --- 1. 创建卫星 & 卫星Sensor
        if constellation_type == "geo":
            sats, sat_sensors = create_geo_constellation(
                root=stk_connector.root,
                scenario=scenario,
                system_idx=name_label,
                satellite_config=satellite_config,
                satellite_sensor_config=satellite_sensor_config,
            )
            all_satellites.extend(sats)
            all_sat_sensors.extend(sat_sensors)
        elif constellation_type == "leo":
            # System4: 从 satellite_config 里的 leo_tilted + leo_polar 读取
            leo_tilted_cfg = satellite_config.get("leo_tilted", {})
            leo_polar_cfg = satellite_config.get("leo_polar", {})
            # 新配置为极轨、倾斜轨分别设置 Sensor；旧扁平配置继续兼容。
            legacy_sensor_config = (
                satellite_sensor_config
                if "half_angle" in satellite_sensor_config
                else {}
            )
            leo_tilted_sensor_cfg = satellite_sensor_config.get(
                "leo_tilted", legacy_sensor_config
            )
            leo_polar_sensor_cfg = satellite_sensor_config.get(
                "leo_polar", legacy_sensor_config
            )

            if leo_tilted_cfg:
                leo_tilted_sats = create_leo_tilted_constellation(
                    root=stk_connector.root,
                    scenario=scenario,
                    config=leo_tilted_cfg,
                )
                all_satellites.extend(leo_tilted_sats)
                if leo_tilted_sensor_cfg:
                    leo_tilted_sensors = create_sensors_for_satellites(
                        root=stk_connector.root,
                        satellites=leo_tilted_sats,
                        satellite_sensor_config=leo_tilted_sensor_cfg,
                    )
                    all_sat_sensors.extend(leo_tilted_sensors)
                    print(f"  LEO Tilted 创建 {len(leo_tilted_sats)} 颗卫星, {len(leo_tilted_sensors)} 个Sensor")
                else:
                    print(f"  LEO Tilted 创建 {len(leo_tilted_sats)} 颗卫星")

            if leo_polar_cfg:
                leo_polar_sats = create_leo_polar_constellation(
                    root=stk_connector.root,
                    scenario=scenario,
                    config=leo_polar_cfg,
                )
                all_satellites.extend(leo_polar_sats)
                if leo_polar_sensor_cfg:
                    leo_polar_sensors = create_sensors_for_satellites(
                        root=stk_connector.root,
                        satellites=leo_polar_sats,
                        satellite_sensor_config=leo_polar_sensor_cfg,
                    )
                    all_sat_sensors.extend(leo_polar_sensors)
                    print(f"  LEO Polar 创建 {len(leo_polar_sats)} 颗卫星, {len(leo_polar_sensors)} 个Sensor")
                else:
                    print(f"  LEO Polar 创建 {len(leo_polar_sats)} 颗卫星")

        # --- 2. 创建地面站 & 地面站Sensor
        if ground_station_config:
            stations = create_ground_stations(
                root=stk_connector.root,
                scenario=scenario,
                config=ground_station_config,
                system_idx=name_label,
            )
            all_ground_stations.extend(stations)

            if ground_station_sensor_config:
                gs_sensors = create_sensors_for_ground_stations(
                    root=stk_connector.root,
                    stations=stations,
                    ground_station_sensor_config=ground_station_sensor_config,
                )
                all_ground_station_sensors.extend(gs_sensors)
                print(f"  系统 {system_idx} 创建 {len(stations)} 个地面站, {len(gs_sensors)} 个Sensor")
            else:
                print(f"  系统 {system_idx} 创建 {len(stations)} 个地面站")

    # -------------------- 中继卫星（独立）
    relay_sats = create_relay_satellites(
        root=stk_connector.root,
        scenario=scenario,
        config=RELAY_SATELLITE,
    )
    all_satellites.extend(relay_sats)

    print("\n✅ 卫星系统创建完成")
    print(f"   共创建 {len(all_satellites)} 颗卫星, {len(all_sat_sensors)} 个卫星Sensor, "
          f"{len(all_ground_stations)} 个地面站, {len(all_ground_station_sensors)} 个地面站Sensor")
    print()

    # -------------------- 创建唯一的 Constellation：仅包含卫星 Sensor
    print("4. 创建卫星 Sensor Constellation")

    # 兼容从旧场景继续构建的情况，确保最终不会残留旧星座。
    for legacy_constellation_name in (
        "Satellite_Constellation",
        "Ground_Facility_Constellation",
    ):
        try:
            scenario.Children.Item(legacy_constellation_name).Unload()
            print(f"  已卸载旧 Constellation: {legacy_constellation_name}")
        except Exception:
            pass

    for satellite_sensor in all_sat_sensors:
        if int(satellite_sensor.ClassType) != int(STKObjects.eSensor):
            raise RuntimeError(
                f"Satellite_Sensor_Constellation 收到非 Sensor 成员: "
                f"{satellite_sensor.InstanceName}"
            )
    satellite_sensor_constellation = create_constellation(
        root=stk_connector.root,
        scenario=scenario,
        constellation_name="Satellite_Sensor_Constellation",
        objects=all_sat_sensors,
        strict=True,
    )
    print(
        f"✅ 创建成功，已添加 {satellite_sensor_constellation.Objects.Count} 个卫星 Sensor "
        "到 Satellite_Sensor_Constellation"
    )
    print()

    # -------------------- 固定终端 & 飞行终端（独立，不在系统循环中）
    print("5. 创建固定终端与飞行终端")

    fixed_terminals = create_fixed_terminals(
        root=stk_connector.root,
        scenario=scenario,
        config=GROUND_FACILITIES["fixed_terminals"],
    )

    mobile_terminals = create_mobile_terminals(
        root=stk_connector.root,
        scenario=scenario,
        config=GROUND_FACILITIES["mobile_terminals"],
        scenario_config=SCENARIO_CONFIG,
    )

    ttc_station_cfg = GROUND_FACILITIES.get("ttc_stations", {})
    ttc_stations = create_ttc_stations(
        root=stk_connector.root,
        scenario=scenario,
        config=ttc_station_cfg,
    ) if ttc_station_cfg else []

    # 固定终端 & 飞行终端 的 Sensor 从自己内部配置读取
    ft_sensor_cfg = GROUND_FACILITIES["fixed_terminals"].get("sensor", {})
    mt_sensor_cfg = GROUND_FACILITIES["mobile_terminals"].get("sensor", {})
    ttc_sensor_cfg = ttc_station_cfg.get("sensor", {})

    fixed_terminal_sensors = create_sensors_for_fixed_terminals(
        root=stk_connector.root,
        terminals=fixed_terminals,
        fixed_terminal_sensor_config=ft_sensor_cfg,
    )
    mobile_terminal_sensors = create_sensors_for_mobile_terminals(
        root=stk_connector.root,
        terminals=mobile_terminals,
        mobile_terminal_sensor_config=mt_sensor_cfg,
    )
    # TTC stations use the same simple sky-pointing sensor shape as fixed terminals.
    ttc_station_sensors = create_sensors_for_fixed_terminals(
        root=stk_connector.root,
        terminals=ttc_stations,
        fixed_terminal_sensor_config=ttc_sensor_cfg,
    ) if ttc_stations else []

    all_sensors = (
        all_sat_sensors
        + all_ground_station_sensors
        + mobile_terminal_sensors
        + fixed_terminal_sensors
        + ttc_station_sensors
    )

    print("✅ 创建成功")
    print(f"   固定终端 {len(fixed_terminals)} 个, 飞行终端 {len(mobile_terminals)} 个")
    print()

    # -------------------- 汇总 Sensor
    print("6. Sensor汇总")
    print(f"   共创建 {len(all_sensors)} 个Sensor")
    print()

    # 节点及Sensor已在各自配置完成后设置初始样式，此处不再全场景遍历。
    print("   初始样式已逐对象设置：节点/ID及飞行轨迹可见，卫星Sensor关闭。")

    # -------------------- 清空 & 保存
    print("7. 清空原场景文件夹")

    # 修改场景保存路径到 Scenario_Create 文件夹
    scenario_dir = os.path.abspath(os.path.join(current_dir, "scenarios"))
    clean_scenario_folder(scenario_dir)

    print()

    print("8. 保存场景")

    scenario_file = os.path.abspath(os.path.join(scenario_dir, f"{SCENARIO_CONFIG['name']}.sc"))

    stk_connector.save_scenario(scenario_file)

    return True, scenario
