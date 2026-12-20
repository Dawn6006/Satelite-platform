# -*- coding: utf-8 -*-
"""Draw one access rate figure per endpoint with successful rate samples."""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from itertools import groupby
from pathlib import Path

from matplotlib.font_manager import FontProperties
from matplotlib.ticker import MaxNLocator, StrMethodFormatter

from Result_Display.Performance_Results.e2e_delay_drawer import (
    configure_matplotlib,
    plt,
    resolve_project_path,
    safe_filename,
    to_float,
)


DEFAULT_INPUT_CSV = Path("Output_Files/Route_Results/ui_route_access_capacity.csv")
DEFAULT_OUTPUT_DIR = Path("Output_Files/Performance_Result_Pictures/Route_Access_Rate_Pictures")
RATE_STYLES = {
    "uplink": ("返向遥测", "#2363a3"),
    "downlink": ("前向遥控", "#b75b23"),
}


def _read_access_capacity(path):
    pairs = defaultdict(lambda: defaultdict(dict))
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            time_s = to_float(row["time_index"])
            if time_s is not None:
                pair = row["source_node_id"], row["target_node_id"]
                pairs[pair][time_s][row["endpoint_role"], row["direction"]] = row
    return pairs


def _successful_rate(row):
    if row.get("status") == "ok":
        return to_float(row.get("max_information_rate_kbps"))
    return None


def _label_satellite_segments(ax, segments, renderer):
    """Place satellite names in separate lanes when their text bounds would overlap."""
    bounds = ax.get_window_extent(renderer)
    font = FontProperties(size=8)
    gap = renderer.points_to_pixels(4)
    lanes = [[], [], []]
    for start, end, satellite in sorted(segments, key=lambda item: item[1] - item[0], reverse=True):
        width, _, _ = renderer.get_text_width_height_descent(satellite, font, ismath=False)
        half_width = width / 2
        if width + 2 * gap > bounds.width:
            continue
        center = ax.get_xaxis_transform().transform(((start + end) / 2, 0))[0]
        center = min(max(center, bounds.x0 + gap + half_width), bounds.x1 - gap - half_width)
        left, right = center - half_width, center + half_width
        for lane, placed in enumerate(lanes):
            if all(right + gap <= other_left or other_right + gap <= left
                   for other_left, other_right in placed):
                ax.text((center - bounds.x0) / bounds.width, 0.95 - 0.067 * lane,
                        satellite, transform=ax.transAxes, ha="center", va="center",
                        fontproperties=font, color="#334155")
                placed.append((left, right))
                break


def _draw_direction(ax, node_id, times, rows, direction, rates):
    direction_label, color = RATE_STYLES[direction]
    link = f"{node_id} → 接入卫星" if direction == "uplink" else f"接入卫星 → {node_id}"
    ax.set_title(f"{direction_label}\n{link}",
                 pad=10, fontsize=10)
    ax.set_xlabel("仿真时间（s）")
    ax.grid(True, alpha=0.32)

    satellites = [row.get("satellite_id") or None for row in rows]
    ax.set_facecolor("white")
    time_span = times[-1] - times[0]
    padding = max(time_span * 0.025, 0.5)
    ax.set_xlim(times[0] - padding, times[-1] + padding)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=6))
    ax.set_ylabel("最大信息速率（kbps）", labelpad=7)
    max_rate = max(rate for rate in rates if rate is not None)
    ax.set_ylim(0, max(1.0, max_rate / 0.73))
    ax.yaxis.set_major_locator(MaxNLocator(nbins=4))
    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))

    segments = [
        (satellite, list(indexes))
        for satellite, indexes in groupby(range(len(times)), key=satellites.__getitem__)
    ]
    labels = []
    previous_satellite = None
    had_access = False
    for satellite, indexes in segments:
        start = times[indexes[0]]
        end = times[min(indexes[-1] + 1, len(times) - 1)]
        if satellite:
            labels.append((start, end, satellite))
        if had_access and satellite != previous_satellite:
            ax.axvline(start, color="#7d8ba0", linestyle="--", linewidth=0.85, alpha=0.8)
        previous_satellite = satellite
        had_access = had_access or satellite is not None

        # Break at missing samples and satellite changes, preserving the table's rate steps.
        points = [(times[index], rates[index]) for index in indexes]
        for valid, run in groupby(points, key=lambda point: point[1] is not None):
            if valid:
                x, y = zip(*run)
                ax.step(x, y, where="post", color=color, linewidth=1.75,
                        marker="o" if len(x) == 1 else None, markersize=3.5)
    return labels


def _draw_endpoint(pair, samples, role, output_dir):
    source, target = pair
    endpoint_label, node_id = ("发送端", source) if role == "source" else ("接收端", target)
    times = sorted(samples)
    available = []
    for direction in RATE_STYLES:
        rows = [samples[time].get((role, direction), {}) for time in times]
        rates = [_successful_rate(row) for row in rows]
        if any(rate is not None for rate in rates):
            available.append((direction, rows, rates))
    if not available:
        return None

    fig, axes = plt.subplots(1, len(available), figsize=(13, 4.5), squeeze=False, facecolor="white")
    try:
        fig.suptitle(f"{endpoint_label}接入链路最大信息速率", fontsize=15, y=0.98)
        fig.text(
            0.5, 0.90, f"{source} → {target}    采样点数：{len(times)}",
            ha="center", fontsize=9, color="#555555",
        )
        labels_by_axis = [
            (ax, _draw_direction(ax, node_id, times, rows, direction, rates))
            for ax, (direction, rows, rates) in zip(axes[0], available)
        ]
        fig.tight_layout(rect=[0, 0, 1, 0.93], w_pad=3.0)
        renderer = fig.canvas.get_renderer()
        for ax, labels in labels_by_axis:
            _label_satellite_segments(ax, labels, renderer)
        path = output_dir / f"{safe_filename(source)}_to_{safe_filename(target)}_{role}_access_rate.png"
        fig.savefig(path, bbox_inches="tight", facecolor=fig.get_facecolor())
        return path
    finally:
        plt.close(fig)


def draw_route_access_rate_result(input_csv_path=DEFAULT_INPUT_CSV, output_dir=None):
    pairs = _read_access_capacity(resolve_project_path(input_csv_path))
    if not pairs:
        return []
    configure_matplotlib()
    out_dir = resolve_project_path(output_dir if output_dir is not None else DEFAULT_OUTPUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    generated = []
    for pair, samples in pairs.items():
        for role in ("source", "target"):
            picture = _draw_endpoint(pair, samples, role, out_dir)
            if picture is not None:
                generated.append(picture)
    for old_path in out_dir.glob("*_to_*_access_rate.png"):
        if old_path not in generated and old_path.is_file():
            old_path.unlink()
    return generated


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="从选路明细生成接入最大速率图")
    parser.add_argument("--input-csv", type=Path, default=DEFAULT_INPUT_CSV)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    for picture in draw_route_access_rate_result(args.input_csv, args.output_dir):
        print(picture)
