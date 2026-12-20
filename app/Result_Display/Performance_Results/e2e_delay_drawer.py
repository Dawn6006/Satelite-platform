# -*- coding: utf-8 -*-
"""Draw clear end-to-end delay figures from ui_route_detail.csv."""

from __future__ import annotations

import argparse
import csv
import math
import re
import shutil
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


DelayRow = Dict[str, str]


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def default_input_csv() -> Path:
    return Path("Output_Files") / "Route_Results" / "ui_route_detail.csv"


def default_output_dir() -> Path:
    return (
        Path("Output_Files")
        / "Performance_Result_Pictures"
        / "End_to_End_Performance_Pictures"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Draw end-to-end delay figures from ui_route_detail.csv."
    )
    parser.add_argument("--input-csv", type=Path, default=default_input_csv())
    parser.add_argument("--output-dir", type=Path, default=default_output_dir())
    parser.add_argument("--source-node-id", default=None)
    parser.add_argument("--target-node-id", default=None)
    parser.add_argument(
        "--keep-existing",
        action="store_true",
        help="Keep existing files instead of clearing the picture folder before drawing.",
    )
    return parser.parse_args()


def resolve_project_path(path: Union[str, Path]) -> Path:
    path_obj = Path(path)
    if path_obj.is_absolute():
        return path_obj
    return project_root() / path_obj


def configure_matplotlib() -> None:
    try:
        plt.style.use("seaborn-v0_8-whitegrid")
    except OSError:
        plt.style.use("default")

    plt.rcParams.update(
        {
            "figure.dpi": 120,
            "savefig.dpi": 180,
            "font.family": ["Microsoft YaHei", "SimHei", "Arial", "sans-serif"],
            "axes.unicode_minus": False,
            "axes.titlesize": 12,
            "axes.labelsize": 10,
            "legend.fontsize": 8,
            "xtick.labelsize": 9,
            "ytick.labelsize": 9,
            "lines.linewidth": 2.0,
        }
    )


def read_delay_csv(path: Path) -> List[DelayRow]:
    if not path.exists():
        raise FileNotFoundError(f"delay csv not found: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    rows.sort(
        key=lambda row: (
            to_float(row.get("time_index")) is None,
            to_float(row.get("time_index")) or 0.0,
        )
    )
    return rows


def filter_rows(
    rows: Sequence[DelayRow],
    source_node_id: Optional[str],
    target_node_id: Optional[str],
) -> List[DelayRow]:
    filtered: List[DelayRow] = []
    for row in rows:
        if source_node_id and row.get("source_node_id") != source_node_id:
            continue
        if target_node_id and row.get("target_node_id") != target_node_id:
            continue
        filtered.append(row)
    return filtered


def group_by_pair(rows: Sequence[DelayRow]) -> Dict[Tuple[str, str], List[DelayRow]]:
    grouped: Dict[Tuple[str, str], List[DelayRow]] = defaultdict(list)
    for row in rows:
        source = row.get("source_node_id") or "unknown_source"
        target = row.get("target_node_id") or "unknown_target"
        grouped[(source, target)].append(row)
    return dict(grouped)


def to_float(value: object) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        result = float(text)
    except (TypeError, ValueError):
        return None
    if math.isnan(result) or math.isinf(result):
        return None
    return result


def x_values(rows: Sequence[DelayRow]) -> List[float]:
    values: List[float] = []
    for fallback_index, row in enumerate(rows):
        time_index = to_float(row.get("time_index"))
        values.append(float(fallback_index if time_index is None else time_index))
    return values


def numeric_series(rows: Sequence[DelayRow], field: str) -> List[Optional[float]]:
    return [to_float(row.get(field)) for row in rows]


def route_segments(rows: Sequence[DelayRow]) -> Tuple[List[Tuple[int, int]], List[int]]:
    """Return half-open route-stable slices and the indexes where routes change."""
    if not rows:
        return [], []

    routes = [str(row.get("total_path") or "").strip() for row in rows]
    segments: List[Tuple[int, int]] = []
    change_indexes: List[int] = []
    start = 0
    for index in range(1, len(rows)):
        if routes[index] != routes[index - 1]:
            segments.append((start, index))
            change_indexes.append(index)
            start = index
    segments.append((start, len(rows)))
    return segments, change_indexes


def sum_series(
    left: Sequence[Optional[float]],
    right: Sequence[Optional[float]],
) -> List[Optional[float]]:
    values: List[Optional[float]] = []
    for a, b in zip(left, right):
        if a is None and b is None:
            values.append(None)
        else:
            values.append(float(a or 0.0) + float(b or 0.0))
    return values


def derived_intermediate_delay(
    total: Sequence[Optional[float]],
    access: Sequence[Optional[float]],
    processing: Sequence[Optional[float]],
) -> List[Optional[float]]:
    values: List[Optional[float]] = []
    for total_value, access_value, processing_value in zip(total, access, processing):
        if total_value is None:
            values.append(None)
            continue
        residual = total_value - float(access_value or 0.0) - float(processing_value or 0.0)
        if abs(residual) < 1e-9:
            residual = 0.0
        values.append(max(residual, 0.0))
    return values


def finite_values(*series_list: Sequence[Optional[float]]) -> List[float]:
    values: List[float] = []
    for series in series_list:
        for value in series:
            if value is not None and math.isfinite(value):
                values.append(value)
    return values


def has_valid_data(values: Sequence[Optional[float]]) -> bool:
    return any(value is not None and math.isfinite(value) for value in values)


def has_nonzero_data(values: Sequence[Optional[float]], eps: float = 1e-9) -> bool:
    return any(value is not None and math.isfinite(value) and abs(value) > eps for value in values)


def marker_every(x: Sequence[float]) -> int:
    return max(1, len(x) // 28)


def safe_filename(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", text).strip("_")
    return cleaned or "route"


def clear_picture_folder(output_dir: Path) -> None:
    """Clear the whole end-to-end performance picture folder before drawing."""
    output_dir.mkdir(parents=True, exist_ok=True)
    for child in output_dir.iterdir():
        try:
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
        except OSError:
            pass


def route_title(source: str, target: str, rows: Sequence[DelayRow]) -> str:
    if not rows:
        return f"端到端时延：{source} → {target}"
    start = to_float(rows[0].get("time_index"))
    end = to_float(rows[-1].get("time_index"))
    if start is None or end is None:
        return f"端到端时延：{source} → {target}（{len(rows)}个采样点）"
    return (
        f"端到端时延：{source} → {target} "
        f"（{len(rows)}个采样点，仿真时间：{start:g}～{end:g}）"
    )


def stats_text(total_delay: Sequence[Optional[float]]) -> str:
    values = finite_values(total_delay)
    if not values:
        return "无有效总时延数据"
    return (
        f"最小值 {min(values):.2f} 毫秒\n"
        f"平均值 {sum(values) / len(values):.2f} 毫秒\n"
        f"最大值 {max(values):.2f} 毫秒"
    )


def set_delay_ylim(
    ax: plt.Axes,
    *series_list: Sequence[Optional[float]],
    include_zero: bool = True,
) -> None:
    values = finite_values(*series_list)
    if include_zero:
        values.append(0.0)
    if not values:
        return

    ymin = min(values)
    ymax = max(values)
    if math.isclose(ymin, ymax):
        pad = max(abs(ymax) * 0.08, 1.0)
    else:
        pad = (ymax - ymin) * 0.10
    ax.set_ylim(max(0.0, ymin - pad), ymax + pad)


def draw_series(
    ax: plt.Axes,
    x: Sequence[float],
    y: Sequence[Optional[float]],
    label: str,
    *,
    color: str,
    linestyle: str = "-",
    marker: Optional[str] = None,
    linewidth: float = 2.0,
    plot_zero_series: bool = False,
) -> bool:
    if not has_valid_data(y):
        return False
    if not plot_zero_series and not has_nonzero_data(y):
        return False

    ax.plot(
        x,
        y,
        label=label,
        color=color,
        linestyle=linestyle,
        linewidth=linewidth,
        marker=marker,
        markevery=marker_every(x),
        markersize=3.2,
    )
    return True


def draw_segmented_series(
    ax: plt.Axes,
    x: Sequence[float],
    y: Sequence[Optional[float]],
    segments: Sequence[Tuple[int, int]],
    label: str,
    *,
    color: str,
    linestyle: str = "-",
    marker: Optional[str] = None,
    linewidth: float = 2.0,
    plot_zero_series: bool = False,
) -> bool:
    """Draw route-stable pieces without connecting samples across a route change."""
    if not has_valid_data(y):
        return False
    if not plot_zero_series and not has_nonzero_data(y):
        return False

    label_pending = True
    for start, end in segments:
        segment_x = list(x[start:end])
        segment_y = list(y[start:end])
        if not has_valid_data(segment_y):
            continue
        ax.plot(
            segment_x,
            segment_y,
            label=label if label_pending else "_nolegend_",
            color=color,
            linestyle=linestyle,
            linewidth=linewidth,
            marker=marker,
            markevery=marker_every(segment_x),
            markersize=3.2,
        )
        label_pending = False
    return not label_pending


def add_route_change_markers(
    axes: Sequence[plt.Axes],
    x: Sequence[float],
    change_indexes: Sequence[int],
) -> None:
    """保留图内切换虚线，切换时间由各子图的横轴说明显示。"""
    for marker_index, change_index in enumerate(change_indexes):
        switch_time = x[change_index]
        for axis in axes:
            axis.axvline(
                switch_time,
                color="#808080",
                linestyle="--",
                linewidth=0.9,
                alpha=0.50,
                label="路径切换" if marker_index == 0 and axis is axes[0] else "_nolegend_",
            )


# 修改开始：端到端预览和下载只保留时间轴及图例，去掉轴下说明。
def finish_axis(ax: plt.Axes) -> None:
    ax.tick_params(axis="x", labelbottom=True)
    ax.set_xlabel("仿真时间（s）")
    ax.grid(True, alpha=0.32)
    handles, _ = ax.get_legend_handles_labels()
    if handles:
        # 按横轴实际高度定位图例，避免遮挡时间标签。
        fig = ax.figure
        renderer = fig.canvas.get_renderer()
        axis_box = ax.xaxis.get_tightbbox(renderer)
        gap = (ax.bbox.y0 - axis_box.y0) / fig.dpi
        anchor = ax.transAxes + matplotlib.transforms.ScaledTranslation(
            0, -gap, fig.dpi_scale_trans
        )
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, 0), bbox_transform=anchor,
                  ncol=len(handles), frameon=True)
# 修改结束：端到端子图排版。


def draw_delay_for_pair(
    source: str,
    target: str,
    rows: Sequence[DelayRow],
    output_dir: Path,
) -> Path:
    x = x_values(rows)
    source_access = numeric_series(rows, "source_access_delay_ms")
    target_access = numeric_series(rows, "target_access_delay_ms")
    access = numeric_series(rows, "access_delay_ms")
    if not has_valid_data(access):
        access = sum_series(source_access, target_access)
    processing = numeric_series(rows, "processing_delay_ms")
    total = numeric_series(rows, "total_delay_ms")
    intermediate = derived_intermediate_delay(total, access, processing)
    segments, change_indexes = route_segments(rows)

    fig, (ax_total, ax_components) = plt.subplots(
        2,
        1,
        figsize=(13, 8),
        sharex=True,
        gridspec_kw={"height_ratios": [2.1, 1.4]},
    )
    fig.suptitle("端到端时延变化", fontsize=15, y=0.98)
    fig.text(
        0.5, 0.925,
        f"发送节点：{source}    接收节点：{target}    采样点数：{len(rows)}",
        ha="center", fontsize=9, color="#555555",
    )

    draw_segmented_series(
        ax_total,
        x,
        total,
        segments,
        "总时延",
        color="#1f77b4",
        linewidth=2.4,
        plot_zero_series=True,
    )
    ax_total.set_title("端到端总时延")
    ax_total.set_ylabel("时延（毫秒）")
    set_delay_ylim(ax_total, total)

    draw_segmented_series(
        ax_components,
        x,
        source_access,
        segments,
        "发送端接入时延",
        color="#2ca02c",
    )
    draw_segmented_series(
        ax_components,
        x,
        target_access,
        segments,
        "接收端接入时延",
        color="#ff7f0e",
    )
    draw_segmented_series(
        ax_components,
        x,
        intermediate,
        segments,
        "中间路径时延",
        color="#9467bd",
        linestyle="--",
    )
    draw_segmented_series(
        ax_components,
        x,
        processing,
        segments,
        "处理时延",
        color="#7f7f7f",
        linestyle=":",
    )
    ax_components.set_title("时延组成")
    ax_components.set_ylabel("时延（毫秒）")
    set_delay_ylim(ax_components, source_access, target_access, intermediate, processing)
    if x:
        ax_components.set_xlim(min(x), max(x))
    add_route_change_markers((ax_total, ax_components), x, change_indexes)
    # 修改：保留路径切换标记和图例空间，取消统计文字、切换时刻列表及其额外高度。
    fig.set_figheight(fig.get_figheight() + 0.8)
    finish_axis(ax_total)
    finish_axis(ax_components)

    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{safe_filename(source)}_to_{safe_filename(target)}_delay.png"
    fig.tight_layout(rect=[0, 0, 1, 0.90])
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)
    return output_path


def draw_e2e_delay_result(
    source_node_id: Optional[str] = None,
    target_node_id: Optional[str] = None,
    input_csv_path: Optional[Union[str, Path]] = None,
    output_dir: Optional[Union[str, Path]] = None,
    clear_existing: bool = True,
) -> List[Path]:
    input_csv = Path(input_csv_path) if input_csv_path else default_input_csv()
    input_csv = resolve_project_path(input_csv)

    out_dir = Path(output_dir) if output_dir else default_output_dir()
    out_dir = resolve_project_path(out_dir)

    if clear_existing:
        clear_picture_folder(out_dir)

    configure_matplotlib()
    rows = read_delay_csv(input_csv)
    rows = filter_rows(rows, source_node_id or None, target_node_id or None)
    if not rows:
        raise RuntimeError("no rows match the selected filters")

    generated: List[Path] = []
    for (source, target), pair_rows in group_by_pair(rows).items():
        generated.append(draw_delay_for_pair(source, target, pair_rows, out_dir))
    return generated


def main() -> int:
    args = parse_args()
    generated = draw_e2e_delay_result(
        source_node_id=args.source_node_id,
        target_node_id=args.target_node_id,
        input_csv_path=args.input_csv,
        output_dir=args.output_dir,
        clear_existing=not args.keep_existing,
    )
    print("Generated delay figures:")
    for path in generated:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
