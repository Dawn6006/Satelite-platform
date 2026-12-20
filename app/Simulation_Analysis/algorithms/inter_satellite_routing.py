"""
模块: inter_satellite_routing.py
描述: 实现低轨卫星星座同星座卫星建链，不同星座卫星借助地面站实现路由设计
作者: Lucius
日期: 2026/3/26
"""
import math
from operator import truediv

import numpy as np
from sgp4.propagation import false

import Dijkstra
from Simulation_Analysis.entities.leo_satellite import LEOSatellite
from Simulation_Analysis.entities.ground_station import GroundStation
import Simulation_Analysis.utils.tool as tool
from Simulation_Analysis.models.antenna_model import AntennaModel
from Simulation_Analysis.utils.tool import llh_to_ecef


def BuildInterSatelliteLinks(num_planes, satellites_per_plane, F):
    """
    该函数只建立右链和下链，卫星编号从1开始
    Args:
        num_planes: 卫星轨道面个数
        satellites_per_plane: 每一个轨道面的卫星个数
        F: 相位因子

    Returns:

    """
    horizontalSideLinks = []  # 相邻轨道面：side link
    verticalSideLinks = []  # 同轨道面：vertical link

    for planeNum in range(1, num_planes + 1):  # 从1开始
        for currentSatNumInPlane in range(1, satellites_per_plane + 1):  # 从1开始
            sideSatelliteNum = 0
            verticalSatelliteNum = 0
            currentSatNum = (planeNum - 1) * satellites_per_plane + currentSatNumInPlane

            # Link to the satellite in the previous plane
            # n ~ n-1键链（右链）
            sideSatNumInPlane = currentSatNumInPlane - 1
            if sideSatNumInPlane == 0:
                sideSatNumInPlane = satellites_per_plane

            sidePlaneNum = planeNum + 1
            if sidePlaneNum > num_planes:
                sidePlaneNum = 1
                sideSatNumInPlane = (sideSatNumInPlane + F) % satellites_per_plane
            if sideSatNumInPlane == 0:
                sideSatNumInPlane = satellites_per_plane
            sideSatelliteNum = (sidePlaneNum - 1) * satellites_per_plane + sideSatNumInPlane
            horizontalSideLinks.append((currentSatNum, sideSatelliteNum))

            # 建立下链
            verticalSatNumInPlane = currentSatNumInPlane - 1
            if verticalSatNumInPlane == 0:
                verticalSatNumInPlane = satellites_per_plane
            verticalSatelliteNum = (planeNum - 1) * satellites_per_plane + verticalSatNumInPlane
            verticalSideLinks.append((currentSatNum, verticalSatelliteNum))

    return horizontalSideLinks, verticalSideLinks

def FixSatelliteLinks(satelliteLinks, satelliteNum):
    """
    由于建链只键了一半，所以通过该函数把另一半补齐
    Args:
        satelliteLinks:
        satelliteNum:

    Returns:

    """
    satelliteLinksDict = {}
    link_1 = 0
    link_2 = 0
    for satellite in range(1, satelliteNum + 1):
        satLinksListIndex = satellite - 1
        link_1 = satelliteLinks[satLinksListIndex][1]
        for satLinkEntity in satelliteLinks:
            if satLinkEntity[1] == satellite:
                link_2 = satLinkEntity[0]
        satelliteLinksDict[satellite] = [link_1, link_2]
    return satelliteLinksDict

def CombineHorizontalAndVerticalSatelliteLinks(satNum, horizontalSatLinksDict: dict, verticalSatLinksDict: dict):
    ISLDict = {}
    for satIndex in range(1, satNum + 1):
        sideLink_1 = horizontalSatLinksDict.get(satIndex)[0]
        sideLink_2 = horizontalSatLinksDict.get(satIndex)[1]
        sideLink_3 = verticalSatLinksDict.get(satIndex)[0]
        sideLink_4 = verticalSatLinksDict.get(satIndex)[1]
        # ISLDict[str(satIndex)] = {str(sideLink_1): 1, str(sideLink_2): 1, str(sideLink_3): 1, str(sideLink_4): 1}
        ISLDict[satIndex] = {sideLink_1: 1, sideLink_2: 1, sideLink_3: 1, sideLink_4: 1}
    return ISLDict

def CalcInterSatelliteRoutePath(satellitesNum, planesNum, F, sourceSatID, targetSatID):
    """

    Args:
        satellitesNum:
        planesNum:
        F: 相位因子
        sourceSatID: 源卫星ID
        targetSatID: 目标卫星ID

    Returns:

    """
    satellitesNumPerPlane = int(satellitesNum / planesNum)  # 每一个卫星轨道上的卫星个数
    # （1）生成卫星水平和竖直方向的单向链路
    horizontalSideLinks, verticalSideLinks = BuildInterSatelliteLinks(planesNum, satellitesNumPerPlane, F)
    # （2）根据单向链路，生成水平和竖直方向的全向的链路
    sideLinksDict = FixSatelliteLinks(horizontalSideLinks, satellitesNum)
    verticalLinksDict = FixSatelliteLinks(verticalSideLinks, satellitesNum)
    # （3）将水平竖直方向链路融合生成总链路，每一条路径的权重都设置为”1“
    ISLDict = CombineHorizontalAndVerticalSatelliteLinks(satellitesNum, sideLinksDict, verticalLinksDict)
    # （4）使用Dijkstra算法进行路由
    if sourceSatID == targetSatID:
        routePath = [sourceSatID]
        shortestPath = 0
    else:
        dijk = Dijkstra.Dijkstra(ISLDict, sourceSatID, targetSatID)
        routePath, shortestPath = dijk.shortest_path()
    return routePath, shortestPath

def CalcVisibility(sate:LEOSatellite, station:GroundStation):
    # 提取卫星经纬高
    satLong = sate.position['longitude_deg']
    satLat = sate.position['latitude_deg']
    satAlt = sate.position['altitude_m']
    # 提取地面站经纬高
    stationLong = station.position['longitude_deg']
    stationLat = station.position['latitude_deg']
    stationAlt = station.position['altitude_m']

    satPosition = [satLong, satLat, satAlt]
    stationPosition = [stationLong, stationLat, stationAlt]
    distance = tool.distance_ecef(llh_to_ecef(satPosition), llh_to_ecef(stationPosition))
    satRn = float(6378 * 1000 / math.sqrt(1 - pow(0.0818191910428, 2) * math.sin(satLat * math.pi / 180) * math.sin(satLat * math.pi / 180)))  # Rn：卫星的地球曲率半径 单位：m
    stationRn = float(6378 * 1000 / math.sqrt(1 - pow(0.0818191910428, 2) * math.sin(stationLat * math.pi / 180) * math.sin(stationLat * math.pi / 180)))  # Rn：用户的地球曲率半径 单位：m

    sat2EarthCenter = satAlt + satRn  # 单位：m
    station2EarthCenter = stationAlt + stationRn  # 单位：m

    cosAlpha = ((distance ** 2) + (station2EarthCenter ** 2) - (sat2EarthCenter ** 2)) / (2 * distance * station2EarthCenter)  # 卫星到地心距离对应的角度
    cosScanAngle = ((sat2EarthCenter ** 2) + (distance ** 2) - (station2EarthCenter ** 2)) / (2 * distance * sat2EarthCenter)

    if cosAlpha < -1:
        cosAlpha = -1
    if cosScanAngle > 1:
        cosScanAngle = 1
    alpha = math.acos(cosAlpha)
    elevation = alpha - math.pi / 2  # 用户的仰角（高度角）
    scanAngle = math.acos(cosScanAngle)  # 卫星的扫描角

    return elevation <= math.radians(90) and elevation > math.radians(25)

def get_satellite_id(sate:LEOSatellite):
    parts = sate.satellite_id.split('_')
    plane = int(parts[2])
    sat_in_plane = int(parts[3])
    if sate.leo_subtype == "Tilted":
        return plane * 9 + sat_in_plane
    else:
        return plane * 10 + sat_in_plane

def CalcSatelliteRoutePath(sourceSate:LEOSatellite, targetSate:LEOSatellite, ground_station_map, leo_satellite_map):
    """

        Args:
            sourceSatID: 源卫星对象
            targetSatID: 目标卫星对象
            ground_station_map: 地面站对象实体字典Dict[str, GroundStation]
            leo_satellite_map：低轨卫星对象实体字典Dict[str, LEOSatellite]

        Returns:

        """
    if sourceSate.leo_subtype == targetSate.leo_subtype:
        if sourceSate.leo_subtype == "Tilted":
            routePath, shortestPath = CalcInterSatelliteRoutePath(108, 12, 1, int(sourceSate.satellite_id), int(targetSate.satellite_id)) # 计算倾斜轨星座的最短路径和跳数
        else:
            routePath, shortestPath = CalcInterSatelliteRoutePath(60, 6, 1, int(sourceSate.satellite_id), int(targetSate.satellite_id)) # 计算极轨星座的最短路径和跳数
    else:
        # 1.1 生成倾斜轨星座卫星水平和竖直方向的单向链路
        tiltedHorizontalLinks, tiltedVerticalLinks = BuildInterSatelliteLinks(12, 9, 1)
        # 1.2 根据单向链路，生成倾斜轨星座水平和竖直方向的全向的链路
        tiltedSideLinksDict = FixSatelliteLinks(tiltedHorizontalLinks, 108)
        tiltedVerticalLinksDict = FixSatelliteLinks(tiltedVerticalLinks, 108)
        # 1.3 将水平竖直方向链路融合生成倾斜轨星座总链路，每一条路径的权重都设置为”1“
        tiltedISLDict = CombineHorizontalAndVerticalSatelliteLinks(108, tiltedSideLinksDict, tiltedVerticalLinksDict)

        # 2.1 生成极轨星座卫星水平和竖直方向的单向链路
        polarHorizontalLinks, polarVerticalLinks = BuildInterSatelliteLinks(6, 10, 1)
        # 2.2 根据单向链路，生成极轨星座水平和竖直方向的全向的链路
        polarSideLinksDict = FixSatelliteLinks(polarHorizontalLinks, 60)
        polarVerticalLinksDict = FixSatelliteLinks(polarVerticalLinks, 60)
        # 2.3 将水平竖直方向链路融合生成极轨星座总链路，每一条路径的权重都设置为”1“
        polarISLDict = CombineHorizontalAndVerticalSatelliteLinks(60, polarSideLinksDict, polarVerticalLinksDict)

        # 合并倾斜轨和极轨邻接点的无向图
        merged_graph = {}
        polar_offset = 108

        # 将倾斜轨星座和极轨星座的无向图合并到merged_graph中，前108为倾斜轨，109~168为极轨
        for tiltedSate, tiltedNeighbors in tiltedISLDict.items():
            merged_graph.setdefault(tiltedSate,{})
            for neighbor, weight in tiltedNeighbors.items():
                merged_graph[tiltedSate][neighbor] = weight
                merged_graph.setdefault(neighbor,{})[tiltedSate] = weight  # 这个地方是简化写法，意思就是补充邻接点到该卫星的权重

        for polarSate, polarNeighbors in polarISLDict.items():
            polarSate_offset = polarSate + polar_offset
            merged_graph.setdefault(polarSate_offset,{})
            for neighbor, weight in polarNeighbors.items():
                neighbor_offset = neighbor + polar_offset
                merged_graph[polarSate_offset][neighbor_offset] = weight
                merged_graph.setdefault(neighbor_offset,{})[polarSate_offset] = weight

        # 先收集所有卫星对象信息
        sateEntities = {get_satellite_id(sat): sat for sat in leo_satellite_map.values()}

        for stationIndex, stationEntity in ground_station_map.items():
            merged_graph.setdefault(stationIndex,{})
            for sateIndex, sateEntity in sateEntities.items():
                # 判断可见性
                if CalcVisibility(sateEntity, stationEntity):
                    # 确定该卫星在合并图中的节点ID
                    if sateEntity.leo_subtype == "Tilted":
                        node_id = sateIndex
                    else:
                        node_id = sateIndex + polar_offset
                    merged_graph[stationIndex][node_id] = 1
                    merged_graph.setdefault(node_id, {})[stationIndex] = 1
        # 确定源卫星和目标卫星的ID
        sourceIndex = get_satellite_id(sourceSate)
        targetIndex = get_satellite_id(targetSate)

        dijk = Dijkstra.Dijkstra(merged_graph, sourceIndex, targetIndex)
        routePath, shortestPath = dijk.shortest_path()
    return merged_graph
    # return routePath, shortestPath

if __name__ == '__main__':
    """
        测试两个低轨卫星星座之间通过地面站进行中继的过程
    """
    leo_a = LEOSatellite(satellite_id="LEO_Tilted_0_6", leo_subtype="Tilted", position={"coordinate_type":"llh", "longitude_deg": 118.0, "latitude_deg": 45.0, "altitude_m": 550000.0})
    leo_b = LEOSatellite(satellite_id="LEO_Polar_2_3", leo_subtype="Polar", position={"coordinate_type": "llh", "longitude_deg": 116.0, "latitude_deg": 46.0,"altitude_m": 550000.0})

    antenna = AntennaModel(
        antenna_model_id="ANT_BEIJING",  # 唯一标识
        antenna_type="parabolic",  # 天线类型，字符串标识
        max_tx_gain_db=30.0,  # 最大发射增益（dBi）
        max_rx_gain_db=30.0,  # 最大接收增益（dBi）
        beamwidth_3db_deg=2.0,  # 3 dB 波束宽度（度）
        pattern_type="ideal",  # 方向图类型，当前仅支持 "ideal"
        pattern_params={  # 主瓣外增益配置
            "outside_tx_gain_db": -10.0,  # 主瓣外发射增益（dBi），默认 -20.0
            "outside_rx_gain_db": -10.0  # 主瓣外接收增益（dBi）
        }
    )
    position_station1 = {"coordinate_type": "llh", "longitude_deg": 116.4, "latitude_deg": 45.5, "altitude_m": 50.0}
    station1 = GroundStation(station_id="GS_BEIJING", position=position_station1, antenna_model=antenna)

    ground_station_map = {1000: station1}
    leo_satellite_map = {"LEO_Tilted_0_6": leo_a, "LEO_Polar_2_3": leo_b}
    print(CalcSatelliteRoutePath(leo_a, leo_b, ground_station_map, leo_satellite_map))