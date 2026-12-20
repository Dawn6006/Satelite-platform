# -*- coding: utf-8 -*-
"""
plot_all_terminal_snr_save.py
=============================

功能：
    遍历全部终端的 SNR CSV 文件，为每个终端绘制上下行 SNR 折线图，
    并将图片保存到指定文件夹。

说明：
    1. 当前脚本放在 Result_Display/SNR_Plot 文件夹中；
    2. Output_Files 文件夹与 Result_Display 文件夹同级；
    3. Python 版本兼容 3.8。
"""

from pathlib import Path
import csv
import matplotlib.pyplot as plt


# 图片保存子目录名称
# ====================
SAVE_DIR_NAME = "SNR_Pictures"


def normalize_id(value):
    """
    将 CSV 中的空字符串统一转换为 None，便于后续显示与比较。
    """
    if value is None:
        return None

    value = str(value).strip()
    if value == "":
        return None

    return value


def parse_optional_float(value):
    """
    Convert a CSV cell to float. Empty or invalid values are returned as None.
    """
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def read_terminal_snr_csv(csv_path):
    """
    读取单个终端的 SNR CSV 文件。

    输入参数：
        csv_path : Path
            CSV 文件路径。
            数据格式示例：Path("Output_Files/SNR/Flying_Terminal/Flying_Terminal_0.csv")

    返回值：
        times : list
            仿真时间列表。
            数据格式示例：[0.0, 1.0, 2.0]
        downlink_snr_values : list
            下行 SNR 列表。
            数据格式示例：[12.5, 12.3, None]
        uplink_snr_values : list
            上行 SNR 列表。
            数据格式示例：[8.1, 8.0, None]
        satellite_ids : list
            服务卫星 ID 列表。
            数据格式示例：["LEO_Polar_0_0", "LEO_Polar_0_0", None]
        tx_beam_ids : list
            服务下行 Tx 波束 ID 列表。
            数据格式示例：["LEO_Polar_0_0_TxBeam_0", "LEO_Polar_0_0_TxBeam_0", None]
        rx_beam_ids : list
            服务上行 Rx 波束 ID 列表。
            数据格式示例：["LEO_Polar_0_0_RxBeam_0", "LEO_Polar_0_0_RxBeam_0", None]

    输出参数：
        无。

    功能和实现思路：
        1. 使用 csv.DictReader 逐行读取终端 SNR CSV；
        2. 读取 Time、Downlink_SNR、Uplink_SNR、Serving_Satellite_ID、
           Serving_Downlink_Tx_Beam_ID、Serving_Uplink_Rx_Beam_ID；
        3. 将时间和上下行 SNR 转换为数值，服务关系字段统一做空字符串归一化；
        4. 返回绘图和标注所需的列表。
    """
    times = []
    downlink_snr_values = []
    uplink_snr_values = []
    downlink_signaling_snr_values = []
    uplink_signaling_snr_values = []
    satellite_ids = []
    tx_beam_ids = []
    rx_beam_ids = []
    signaling_tx_beam_ids = []
    signaling_rx_beam_ids = []

    with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)

        for row in reader:
            time_value = row.get("Time")
            downlink_snr_value = parse_optional_float(row.get("Downlink_SNR"))
            uplink_snr_value = parse_optional_float(row.get("Uplink_SNR"))
            downlink_signaling_snr_value = parse_optional_float(row.get("Downlink_Signaling_SNR"))
            uplink_signaling_snr_value = parse_optional_float(row.get("Uplink_Signaling_SNR"))
            satellite_id = normalize_id(row.get("Serving_Satellite_ID"))
            tx_beam_id = normalize_id(row.get("Serving_Downlink_Tx_Beam_ID"))
            rx_beam_id = normalize_id(row.get("Serving_Uplink_Rx_Beam_ID"))
            signaling_tx_beam_id = normalize_id(row.get("Serving_Downlink_Signaling_Tx_Beam_ID"))
            signaling_rx_beam_id = normalize_id(row.get("Serving_Uplink_Signaling_Rx_Beam_ID"))

            try:
                time_value = float(time_value)
            except (TypeError, ValueError):
                pass

            times.append(time_value)
            downlink_snr_values.append(downlink_snr_value)
            uplink_snr_values.append(uplink_snr_value)
            downlink_signaling_snr_values.append(downlink_signaling_snr_value)
            uplink_signaling_snr_values.append(uplink_signaling_snr_value)
            satellite_ids.append(satellite_id)
            tx_beam_ids.append(tx_beam_id)
            rx_beam_ids.append(rx_beam_id)
            signaling_tx_beam_ids.append(signaling_tx_beam_id)
            signaling_rx_beam_ids.append(signaling_rx_beam_id)

    return (
        times,
        downlink_snr_values,
        uplink_snr_values,
        downlink_signaling_snr_values,
        uplink_signaling_snr_values,
        satellite_ids,
        tx_beam_ids,
        rx_beam_ids,
        signaling_tx_beam_ids,
        signaling_rx_beam_ids,
    )


def get_annotation_indices(
    satellite_ids,
    tx_beam_ids,
    rx_beam_ids,
    signaling_tx_beam_ids,
    signaling_rx_beam_ids,
):
    """
    获取需要显示标注的位置：
    仅在服务卫星 ID、下行 Tx 波束 ID 或上行 Rx 波束 ID 发生变化时进行标注。

    输入参数：
        satellite_ids : list
            服务卫星 ID 列表。
            数据格式示例：["LEO_Polar_0_0", "LEO_Polar_0_1"]。

        tx_beam_ids : list
            服务下行 Tx 波束 ID 列表。
            数据格式示例：["LEO_Polar_0_0_TxBeam_0", None]。

        rx_beam_ids : list
            服务上行 Rx 波束 ID 列表。
            数据格式示例：["LEO_Polar_0_0_RxBeam_0", None]。

    输出参数：
        无。

    返回值：
        list
            需要绘制标注的行索引。
            数据格式示例：[0, 12, 25]。

    功能和实现思路：
        遍历每个时刻，首个点强制标注；后续只在卫星、Tx beam 或 Rx beam 任一变化时标注。
    """
    annotation_indices = []

    for i in range(len(satellite_ids)):
        if i == 0:
            annotation_indices.append(i)
            continue

        if (
                satellite_ids[i] != satellite_ids[i - 1]
                or tx_beam_ids[i] != tx_beam_ids[i - 1]
                or rx_beam_ids[i] != rx_beam_ids[i - 1]
                or signaling_tx_beam_ids[i] != signaling_tx_beam_ids[i - 1]
                or signaling_rx_beam_ids[i] != signaling_rx_beam_ids[i - 1]
        ):
            annotation_indices.append(i)

    return annotation_indices


def get_valid_snr_reference(snr_values, current_index):
    """
    为标注寻找可用的纵坐标。

    当当前时刻 SNR 为空时：
        1. 优先使用当前时刻之前最近的有效 SNR；
        2. 若之前没有，则使用之后最近的有效 SNR；
        3. 若整段数据都为空，则返回 0.0。
    """
    if snr_values[current_index] is not None:
        return snr_values[current_index]

    for i in range(current_index - 1, -1, -1):
        if snr_values[i] is not None:
            return snr_values[i]

    for i in range(current_index + 1, len(snr_values)):
        if snr_values[i] is not None:
            return snr_values[i]

    return 0.0


def choose_annotation_offset(y_value, y_min, y_max, order_index):
    """
    根据标注位置自动选择上下偏移，尽量避免文字被坐标轴裁掉。
    """
    if y_max <= y_min:
        return (0, 10), "bottom"

    y_span = y_max - y_min

    # 靠近顶部时向下偏移，靠近底部时向上偏移
    if y_value >= y_max - 0.15 * y_span:
        return (0, -12), "top"
    if y_value <= y_min + 0.15 * y_span:
        return (0, 10), "bottom"

    # 中间区域交替放置，减少重叠
    if order_index % 2 == 0:
        return (0, 10), "bottom"
    return (0, -12), "top"


def plot_and_save_terminal_snr(csv_path, terminal_type, save_dir):
    """
    为单个终端绘制 SNR 图并保存。

    输入参数：
        csv_path : Path
            终端 CSV 文件路径。
            数据格式示例：Path("Output_Files/SNR/Flying_Terminal/Flying_Terminal_0.csv")
        terminal_type : str
            终端类型。
            数据格式示例："Flying_Terminal"
        save_dir : Path
            图片保存目录。
            数据格式示例：Path("Output_Files/SNR_Pictures")

    输出参数：
        无。

    返回值：
        None
            数据格式示例：None

    功能和实现思路：
        1. 读取终端 CSV 中的时间、上下行 SNR、服务卫星、下行 Tx 波束和上行 Rx 波束；
        2. 用不同颜色绘制下行 SNR 与上行 SNR 随时间变化的折线图，并添加图例；
        3. 在服务卫星、Tx beam 或 Rx beam 变化的位置添加标注；
        4. 将图片保存到 save_dir。
    """
    terminal_id = csv_path.stem
    (
        times,
        downlink_snr_values,
        uplink_snr_values,
        downlink_signaling_snr_values,
        uplink_signaling_snr_values,
        satellite_ids,
        tx_beam_ids,
        rx_beam_ids,
        signaling_tx_beam_ids,
        signaling_rx_beam_ids,
    ) = read_terminal_snr_csv(csv_path)

    if not times:
        return

    fig, ax = plt.subplots(figsize=(12, 6))
    ax.plot(
        times,
        downlink_snr_values,
        color="tab:blue",
        linewidth=1.8,
        solid_capstyle="round",
        solid_joinstyle="round",
        label="Service Downlink SNR",
    )
    ax.plot(
        times,
        uplink_snr_values,
        color="tab:orange",
        linewidth=1.8,
        solid_capstyle="round",
        solid_joinstyle="round",
        label="Service Uplink SNR",
    )
    ax.plot(
        times,
        downlink_signaling_snr_values,
        linestyle="--",
        color="tab:green",
        linewidth=1.8,
        dash_capstyle="round",
        dash_joinstyle="round",
        label="Signaling Downlink SNR",
    )
    ax.plot(
        times,
        uplink_signaling_snr_values,
        linestyle="--",
        color="tab:red",
        linewidth=1.8,
        dash_capstyle="round",
        dash_joinstyle="round",
        label="Signaling Uplink SNR",
    )

    # 关键修正：当后半段 SNR 全为空时，matplotlib 自动缩放只会显示到最后一个非空 SNR。
    # 因此需要显式设置 x 轴范围，确保整段仿真时间都能显示出来。
    ax.set_xlim(min(times), max(times))

    valid_snr_values = [
        value
        for value in (
            downlink_snr_values
            + uplink_snr_values
            + downlink_signaling_snr_values
            + uplink_signaling_snr_values
        )
        if value is not None
    ]
    if valid_snr_values:
        y_min = min(valid_snr_values)
        y_max = max(valid_snr_values)
        y_margin = max((y_max - y_min) * 0.08, 1.0)
        ax.set_ylim(y_min - y_margin, y_max + y_margin)
    else:
        y_min = 0.0
        y_max = 1.0
        ax.set_ylim(-1.0, 1.0)

    annotation_indices = get_annotation_indices(
        satellite_ids=satellite_ids,
        tx_beam_ids=tx_beam_ids,
        rx_beam_ids=rx_beam_ids,
        signaling_tx_beam_ids=signaling_tx_beam_ids,
        signaling_rx_beam_ids=signaling_rx_beam_ids,
    )
    annotation_snr_values = []
    for i in range(len(times)):
        reference_value = None
        for value in (
            downlink_snr_values[i],
            uplink_snr_values[i],
            downlink_signaling_snr_values[i],
            uplink_signaling_snr_values[i],
        ):
            if value is not None:
                reference_value = value
                break
        annotation_snr_values.append(reference_value)

    for order_index, i in enumerate(annotation_indices):
        label_text = "Sat: {}\nSvc Tx: {}\nSvc Rx: {}\nSig Tx: {}\nSig Rx: {}".format(
            satellite_ids[i],
            tx_beam_ids[i],
            rx_beam_ids[i],
            signaling_tx_beam_ids[i],
            signaling_rx_beam_ids[i],
        )

        y_value = get_valid_snr_reference(annotation_snr_values, i)
        offset, va = choose_annotation_offset(y_value, y_min, y_max, order_index)

        ax.annotate(
            label_text,
            xy=(times[i], y_value),
            xytext=offset,
            textcoords="offset points",
            fontsize=8,
            rotation=0,
            ha="center",
            va=va,
            annotation_clip=False,
        )

    ax.set_title("Service and Signaling SNR Curve of {}".format(terminal_id))
    ax.set_xlabel("Simulation Time")
    ax.set_ylabel("SNR (dB)")
    ax.grid(True)
    ax.legend(ncol=2)

    fig.tight_layout()
    save_path = save_dir / "{}_snr.png".format(terminal_id)
    fig.savefig(str(save_path), dpi=300)
    plt.close(fig)


def plot_all_terminal_snr():
    """
    遍历全部终端 CSV 文件并生成图片。
    """
    project_root = Path(__file__).resolve().parents[2]

    snr_root = project_root / "Output_Files" / "SNR"
    save_dir = project_root / "Output_Files" / SAVE_DIR_NAME
    save_dir.mkdir(parents=True, exist_ok=True)

    terminal_type_list = ["Flying_Terminal", "Fixed_Terminal"]

    for terminal_type in terminal_type_list:
        terminal_dir = snr_root / terminal_type

        if not terminal_dir.exists():
            continue

        for csv_path in terminal_dir.glob("*.csv"):
            plot_and_save_terminal_snr(
                csv_path=csv_path,
                terminal_type=terminal_type,
                save_dir=save_dir,
            )

    print("全部终端 SNR 图片已保存到：{}".format(save_dir))


if __name__ == "__main__":
    plot_all_terminal_snr()
