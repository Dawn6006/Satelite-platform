# -*- coding: utf-8 -*-
"""将方向图矩阵 CSV 绘制成同名的三维方向图 PNG。"""

import argparse
import csv
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import Normalize


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT_DIR = (
    PROJECT_ROOT
    / "Output_Files"
    / "Antenna_Pattern"
    / "Analysis_Results"
)
DEFAULT_OUTPUT_DIR = (
    PROJECT_ROOT
    / "Output_Files"
    / "Performance_Result_Pictures"
    / "Antenna_Pattern_Pictures"
)


def parse_args():
    parser = argparse.ArgumentParser(description="生成天线方向图三维图。")
    parser.add_argument(
        "--input-csv",
        type=Path,
        default=None,
        help="指定一个方向图 CSV；不填写时绘制结果目录中的全部 CSV。",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="PNG 输出目录。",
    )
    parser.add_argument(
        "--db-floor",
        type=float,
        default=-40.0,
        help="相对峰值增益的显示下限，默认 -40 dB。",
    )
    return parser.parse_args()


def resolve_project_path(path):
    path = Path(path)
    if path.is_absolute():
        return path
    return PROJECT_ROOT / path


def read_pattern_csv(csv_path):
    """读取 Angle A/Angle B 矩阵 CSV，返回角度数组和增益矩阵。"""
    if not csv_path.is_file():
        raise FileNotFoundError("未找到天线方向图 CSV：{}".format(csv_path))

    with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        rows = list(csv.reader(csv_file))

    if len(rows) < 2 or len(rows[0]) < 2:
        raise ValueError("天线方向图 CSV 内容为空或格式不完整：{}".format(csv_path))

    phi_values = np.array([float(value) for value in rows[0][1:]], dtype=float)
    theta_values = []
    gain_rows = []
    expected_column_count = len(phi_values) + 1

    for row_number, row in enumerate(rows[1:], start=2):
        if len(row) != expected_column_count:
            raise ValueError(
                "天线方向图 CSV 第 {} 行列数不正确：{}".format(
                    row_number,
                    csv_path,
                )
            )
        theta_values.append(float(row[0]))
        gain_rows.append([float(value) for value in row[1:]])

    theta_values = np.array(theta_values, dtype=float)
    gain_values = np.array(gain_rows, dtype=float)

    if not np.all(np.isfinite(theta_values)):
        raise ValueError("theta 坐标包含无效值：{}".format(csv_path))
    if not np.all(np.isfinite(phi_values)):
        raise ValueError("phi 坐标包含无效值：{}".format(csv_path))
    if not np.all(np.isfinite(gain_values)):
        raise ValueError("方向图增益包含无效值：{}".format(csv_path))
    if np.any(np.diff(theta_values) <= 0.0):
        raise ValueError("theta 坐标必须严格递增：{}".format(csv_path))
    if np.any(np.diff(phi_values) <= 0.0):
        raise ValueError("phi 坐标必须严格递增：{}".format(csv_path))

    return theta_values, phi_values, gain_values


def convert_pattern_grid_for_drawing(angle_a_values, angle_b_values, gain_values):
    """
    将链路 Pattern 的 Angle A/Angle B 网格转换为三维绘图网格。

    链路查表坐标规定 Angle A=90 度对应天线主轴，而三维球坐标绘图规定
    极角 0 度对应主轴。因此绘图使用的离轴角为：

        off_axis_angle = abs(Angle A - 90 度)

    链路代码还会根据方向向量的 X 分量，把同一个离轴角分别写到
    Angle A=90-off_axis 或 Angle A=90+off_axis。这里按相同规则为每个
    Angle B 选取有效半边，避免把两个重复方向叠加绘制。

    为了让图片直观，最后只把天线主轴旋转到绘图坐标系的 +Z 方向；
    该旋转不会改变方向图的主瓣、旁瓣或增益数值。
    """
    main_axis_matches = np.flatnonzero(
        np.isclose(angle_a_values, 90.0, atol=1e-9)
    )
    if len(main_axis_matches) != 1:
        raise ValueError("方向图 Angle A 坐标必须且只能包含一个 90 度主轴网格。")

    main_axis_index = int(main_axis_matches[0])
    off_axis_count = min(
        main_axis_index + 1,
        len(angle_a_values) - main_axis_index,
    )
    offset_indexes = np.arange(off_axis_count, dtype=int)
    left_indexes = main_axis_index - offset_indexes
    right_indexes = main_axis_index + offset_indexes

    left_off_axis = 90.0 - angle_a_values[left_indexes]
    right_off_axis = angle_a_values[right_indexes] - 90.0
    if not np.allclose(left_off_axis, right_off_axis, atol=1e-9):
        raise ValueError("方向图 Angle A 坐标在 90 度主轴两侧不对称。")

    drawing_gain_values = np.empty(
        (off_axis_count, len(angle_b_values)),
        dtype=float,
    )
    for angle_b_index, angle_b_deg in enumerate(angle_b_values):
        # 与链路查表转换保持一致：
        # sin(Angle B)<0 时使用 A>=90 度半边，否则使用 A<=90 度半边。
        if math.sin(math.radians(angle_b_deg)) < -1e-12:
            source_indexes = right_indexes
        else:
            source_indexes = left_indexes
        drawing_gain_values[:, angle_b_index] = gain_values[
            source_indexes,
            angle_b_index,
        ]

    return left_off_axis, angle_b_values, drawing_gain_values


def draw_pattern_3d(csv_path, output_dir, db_floor=-40.0):
    """绘制一个方向图 CSV，并返回生成的 PNG 路径。"""
    if db_floor >= 0.0:
        raise ValueError("db_floor 必须小于 0。")

    angle_a_values, angle_b_values, gain_values = read_pattern_csv(csv_path)
    off_axis_values, drawing_angle_b_values, drawing_gain_values = (
        convert_pattern_grid_for_drawing(
            angle_a_values,
            angle_b_values,
            gain_values,
        )
    )
    peak_gain_db = float(np.max(drawing_gain_values))
    minimum_gain_db = float(np.min(drawing_gain_values))

    # 增加 Angle B=360 度的接缝列，并复用 Angle B=0 度的增益。
    closed_angle_b_values = np.append(
        drawing_angle_b_values,
        drawing_angle_b_values[0] + 360.0,
    )
    closed_gain_values = np.column_stack(
        (drawing_gain_values, drawing_gain_values[:, 0])
    )

    # 0.5 度方向图绘图时按约 1 度抽取表面网格，避免 PNG 绘制过慢。
    off_axis_stride = max(1, int(math.ceil(len(off_axis_values) / 181.0)))
    angle_b_stride = max(
        1,
        int(math.ceil(len(closed_angle_b_values) / 361.0)),
    )
    off_axis_indexes = np.arange(
        0,
        len(off_axis_values),
        off_axis_stride,
        dtype=int,
    )
    angle_b_indexes = np.arange(
        0,
        len(closed_angle_b_values),
        angle_b_stride,
        dtype=int,
    )
    if off_axis_indexes[-1] != len(off_axis_values) - 1:
        off_axis_indexes = np.append(
            off_axis_indexes,
            len(off_axis_values) - 1,
        )
    if angle_b_indexes[-1] != len(closed_angle_b_values) - 1:
        angle_b_indexes = np.append(
            angle_b_indexes,
            len(closed_angle_b_values) - 1,
        )

    plot_off_axis = off_axis_values[off_axis_indexes]
    plot_angle_b = closed_angle_b_values[angle_b_indexes]
    plot_gain = closed_gain_values[
        np.ix_(off_axis_indexes, angle_b_indexes)
    ]

    # 使用 dB 等距半径显示方向图。
    # 峰值对应半径 1，显示下限对应半径 0，中间增益按 dB 线性展开。
    # 这里只改变图片的显示比例，不修改 CSV 中的方向图增益。
    relative_gain_db = np.clip(plot_gain - peak_gain_db, db_floor, 0.0)
    radius = (relative_gain_db - db_floor) / (0.0 - db_floor)

    off_axis_rad, angle_b_rad = np.meshgrid(
        np.radians(plot_off_axis),
        np.radians(plot_angle_b),
        indexing="ij",
    )
    x_values = radius * np.sin(off_axis_rad) * np.cos(angle_b_rad)
    y_values = radius * np.sin(off_axis_rad) * np.sin(angle_b_rad)
    z_values = radius * np.cos(off_axis_rad)

    color_min = minimum_gain_db
    color_max = peak_gain_db
    if math.isclose(color_min, color_max, abs_tol=1e-12):
        color_min -= 0.5
        color_max += 0.5
    color_norm = Normalize(vmin=color_min, vmax=color_max)
    color_map = plt.get_cmap("turbo")
    face_colors = color_map(color_norm(plot_gain))

    plt.rcParams.update(
        {
            "font.family": ["Microsoft YaHei", "SimHei", "Arial", "sans-serif"],
            "axes.unicode_minus": False,
        }
    )
    figure = plt.figure(figsize=(10, 8), dpi=120)
    axis = figure.add_subplot(111, projection="3d")
    axis.plot_surface(
        x_values,
        y_values,
        z_values,
        facecolors=face_colors,
        linewidth=0.0,
        antialiased=True,
        shade=False,
    )

    axis.set_title(
        "{}\nPeak: {:.3f} dB, Min: {:.3f} dB".format(
            csv_path.stem,
            peak_gain_db,
            minimum_gain_db,
        ),
        pad=18,
    )
    axis.set_xlabel("X")
    axis.set_ylabel("Y")
    axis.set_zlabel("Z")
    axis.set_xlim(-1.05, 1.05)
    axis.set_ylim(-1.05, 1.05)
    axis.set_zlim(-1.05, 1.05)
    axis.set_box_aspect((1.0, 1.0, 1.0))
    axis.view_init(elev=25.0, azim=45.0)

    color_bar_source = matplotlib.cm.ScalarMappable(norm=color_norm, cmap=color_map)
    color_bar_source.set_array(drawing_gain_values)
    color_bar = figure.colorbar(
        color_bar_source,
        ax=axis,
        shrink=0.72,
        pad=0.08,
    )
    color_bar.set_label("Gain (dB)")

    output_dir.mkdir(parents=True, exist_ok=True)
    # 输出图片直接沿用输入 CSV 的文件名主体。
    # 例如“测试方向图.csv”输出为“测试方向图.png”。
    output_path = output_dir / "{}.png".format(csv_path.stem)
    figure.tight_layout()
    figure.savefig(str(output_path), dpi=200, bbox_inches="tight")
    plt.close(figure)
    return output_path


def draw_antenna_pattern_results(input_csv=None, output_dir=None, db_floor=-40.0):
    """绘制指定方向图，未指定时绘制结果目录中的全部 CSV。"""
    output_dir = resolve_project_path(output_dir or DEFAULT_OUTPUT_DIR)

    if input_csv is not None:
        input_csv_paths = [resolve_project_path(input_csv)]
    else:
        # 方向图是否有效由 CSV 矩阵内容决定，不再要求文件名包含固定后缀。
        input_csv_paths = sorted(DEFAULT_INPUT_DIR.glob("*.csv"))

    if not input_csv_paths:
        raise FileNotFoundError(
            "未找到天线方向图结果 CSV：{}".format(DEFAULT_INPUT_DIR)
        )

    generated_paths = []
    for csv_path in input_csv_paths:
        generated_paths.append(
            draw_pattern_3d(
                csv_path=csv_path,
                output_dir=output_dir,
                db_floor=db_floor,
            )
        )
    return generated_paths


def main():
    args = parse_args()
    generated_paths = draw_antenna_pattern_results(
        input_csv=args.input_csv,
        output_dir=args.output_dir,
        db_floor=args.db_floor,
    )
    print("已生成天线方向图三维图：")
    for output_path in generated_paths:
        print(output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
