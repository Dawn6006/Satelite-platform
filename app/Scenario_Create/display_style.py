# -*- coding: utf-8 -*-
"""场景创建与链路展示共用的节点、ID、轨迹和卫星 Sensor 样式。"""

from comtypes.client import GetBestInterface
from comtypes.gen import STKObjects


SATELLITE_DISPLAY_COLOR = "green"
GROUND_NODE_DISPLAY_COLOR = "green"
FLYING_TERMINAL_DISPLAY_COLOR = "yellow"
GREEN_RGB = 65280
YELLOW_RGB = 65535


class InitialStyleError(RuntimeError):
    """创建期样式失败必须上报，不能被导入回退或跳过对象的逻辑吞掉。"""


def apply_node_color(obj):
    """移动对象的节点/ID/轨迹共用 Basic 颜色，Facility 显式设置节点和 ID。"""
    obj = GetBestInterface(obj)
    object_class = str(obj.ClassName)
    is_flying = object_class == "Aircraft" or str(obj.InstanceName).startswith("Flying_Terminal")
    color = YELLOW_RGB if is_flying else GREEN_RGB
    graphics = GetBestInterface(obj.Graphics)
    if object_class == "Facility":
        graphics.InheritFromScenario = False
        graphics.Color = color
        graphics.MarkerColor = color
        graphics.LabelColor = color
        graphics.IsObjectGraphicsVisible = True
    elif object_class in ("Satellite", "Aircraft"):
        # 同一类型不重复切换，防止重置已设置的轨道线、标签和轨迹属性。
        if graphics.AttributesType != STKObjects.eAttributesBasic:
            graphics.SetAttributesType(STKObjects.eAttributesBasic)
        attrs = GetBestInterface(graphics.Attributes)
        attrs.Inherit = False
        attrs.Color = color
        attrs.IsVisible = True
        if object_class == "Aircraft":
            attrs.IsRouteMarkerVisible = True
        # 空间轨道使用二维 Basic 颜色，避免旧场景的独立三维颜色覆盖。
        if object_class == "Satellite":
            attrs.IsOrbitMarkerVisible = True
            systems = GetBestInterface(obj.VO).OrbitSystems
            for index in range(systems.Count):
                GetBestInterface(systems.Item(index)).Inherit = True
    else:
        raise ValueError(f"不支持的节点类型: {object_class}")


def set_aircraft_track_visible(root, aircraft, visible):
    """控制 Aircraft 的完整飞行轨迹（包括两端飞行终端），不处理静态地面点。"""
    aircraft = GetBestInterface(aircraft)
    path = f"*/Aircraft/{aircraft.InstanceName}"
    extent = "All" if visible else "None"
    attrs = GetBestInterface(GetBestInterface(aircraft.Graphics).Attributes)
    attrs.IsRouteVisible = visible
    root.ExecuteCommand(f"Graphics {path} Pass2D GrndLead {extent} GrndTrail {extent}")
    root.ExecuteCommand(f"VO {path} Pass3D Inherit Off GroundLead {extent} GroundTrail {extent}")


def apply_satellite_sensor_color(sensor):
    """通过 STK 11 的 IAgSnGraphics.Color 设置 Sensor 主颜色，不改变显隐状态。"""
    sensor = GetBestInterface(sensor)
    graphics = GetBestInterface(sensor.Graphics)
    graphics.InheritFromScenario = False
    graphics.Color = GREEN_RGB
    # BoresightColor 只控制视轴图形，不是 Sensor 主颜色；本次运行拒绝此赋值。
    # 保留原语句供对照，不将非必要的视轴设置加入创建和链路展示流程。
    # graphics.BoresightColor = GREEN_RGB


def apply_created_node_style(root, obj):
    """单对象配置/传播完成后立即调用；不遍历全场景，也不改变运行期展示规则。"""
    obj = GetBestInterface(obj)
    step = "节点颜色"
    try:
        apply_node_color(obj)
        step = "ID标签"
        graphics = GetBestInterface(obj.Graphics)
        if str(obj.ClassName) == "Facility":
            graphics.LabelVisible = True
        else:
            attrs = GetBestInterface(graphics.Attributes)
            attrs.LabelVisible = True
            if str(obj.ClassName) == "Aircraft":
                step = "二维/三维完整轨迹"
                set_aircraft_track_visible(root, obj, True)
            else:
                # 颜色函数已完成Basic属性及三维颜色继承；最后关闭轨道线。
                step = "关闭卫星轨道线"
                attrs.IsOrbitVisible = False
    except Exception as error:
        raise InitialStyleError(f"{obj.ClassName}/{obj.InstanceName} 初始样式失败（{step}）：{error}") from error


def apply_created_satellite_sensor_style(root, sensor):
    """卫星Sensor初始绿色且关闭，不受全局show_in_stk=True覆盖。"""
    sensor = GetBestInterface(sensor)
    step = "Sensor主颜色"
    try:
        apply_satellite_sensor_color(sensor)
        step = "关闭卫星Sensor"
        path = sensor.Path.split("/Scenario/", 1)[-1].split("/", 1)[-1]
        root.ExecuteCommand(f"Graphics */{path} Show Off")
    except Exception as error:
        raise InitialStyleError(f"Sensor/{sensor.InstanceName} 初始样式失败（{step}）：{error}") from error


def configure_created_scene_graphics(root, scenario):
    """兼容已有调用的手动恢复工具；正式创建流程逐对象设置，不再调用此遍历。"""
    for index in range(scenario.Children.Count):
        obj = GetBestInterface(scenario.Children.Item(index))
        object_class = str(obj.ClassName)
        if object_class not in ("Satellite", "Facility", "Aircraft"):
            continue
        apply_created_node_style(root, obj)

        if object_class == "Satellite":
            for child_index in range(obj.Children.Count):
                child = GetBestInterface(obj.Children.Item(child_index))
                if str(child.ClassName) == "Sensor":
                    apply_created_satellite_sensor_style(root, child)
    print("   初始样式：卫星/地面节点及 ID 为绿色，全部飞行终端节点/ID/轨迹为黄色；卫星 Sensor 关闭。")
