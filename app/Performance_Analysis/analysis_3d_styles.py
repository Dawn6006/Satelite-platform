"""Restore STK 3D graphics after the route link display has run."""


def _command(root, command):
    try:
        root.ExecuteCommand(command)
        return True
    except Exception as error:
        print(f"警告: STK 样式命令未执行: {command}: {error}")
        return False


def _scenario_objects(scenario):
    try:
        children = scenario.Children
        count = int(children.Count)
    except Exception as error:
        print(f"警告: 无法读取 STK 三维显示对象: {error}")
        return
    for index in range(count):
        try:
            obj = children.Item(index)
            yield str(obj.ClassName), str(obj.InstanceName), obj
        except Exception as error:
            print(f"警告: 读取 STK 对象 {index} 失败: {error}")


def clear_route_display(root, scenario):
    """Clear the route's lines, labels, sensor cones and terminal tracks."""
    # 显示清理失败只提示，不中断原有覆盖/可见性计算。
    _command(root, "VO * ObjectLine DeleteAll")
    _command(root, "Graphics * Label Show Off")
    for class_name, name, obj in _scenario_objects(scenario):
        if class_name not in ("Satellite", "Aircraft", "Facility"):
            continue
        path = f"*/{class_name}/{name}"
        _command(root, f"Graphics {path} Label Show Off")
        if class_name in ("Aircraft", "Facility"):
            _command(root, f"VO {path} Pass3D Inherit Off")
            _command(root, f"VO {path} Pass3D GroundLead None GroundTrail None")
        if class_name not in ("Satellite", "Aircraft"):
            continue
        if class_name == "Aircraft" and not name.startswith("Flying_Terminal_"):
            continue
        try:
            sensors = obj.Children
            for index in range(int(sensors.Count)):
                sensor = sensors.Item(index)
                if str(sensor.ClassName) == "Sensor":
                    _command(root, f"Graphics {path}/Sensor/{sensor.InstanceName} Show Off")
        except Exception as error:
            print(f"警告: 清理 {path} 的 Sensor 显示失败: {error}")
    print("已清理链路展示的三维连线、对象 ID、Sensor 和终端轨迹样式")


def show_access_objects(root, scenario, terminal_id, satellite_names):
    """Show only the access terminal and satellites with reported access."""
    wanted = {("Aircraft", terminal_id)} | {
        ("Satellite", name) for name in satellite_names
    }
    shown = set()
    for class_name, name, _ in _scenario_objects(scenario):
        if (class_name, name) not in wanted:
            continue
        path = f"*/{class_name}/{name}"
        if _command(root, f"Graphics {path} Label Show On"):
            shown.add((class_name, name))
        if class_name == "Aircraft":
            _command(root, f"VO {path} Pass3D Inherit Off")
            _command(root, f"VO {path} Pass3D GroundLead All GroundTrail All")
    missing = wanted - shown
    if missing:
        print("警告: 未显示以下分析对象的 ID: " + ", ".join(sorted(name for _, name in missing)))
    print(f"航线可见性三维界面已显示 {len(shown)} 个分析对象 ID")
