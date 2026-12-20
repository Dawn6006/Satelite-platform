"""Plot uplink/downlink Doppler and one-way delay from STK result CSV.

The input is ``综合逐秒结果.csv`` produced by ``stk_doppler_from_stk.py``.
Only the stitched serving path is plotted.  Each selected service segment is
drawn separately, so an interruption is left blank instead of being joined by
an artificial line.
"""

from __future__ import annotations

import argparse
import csv
import math
import re
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from result_files import publish_files

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib import font_manager


# todo start: stk - direct-run plotting paths
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent.parent
ACCESS_SERVICE_DIR = PROJECT_DIR / "Output_Files" / "Access_Service_Path"
INPUT_RESULTS_CSV = ACCESS_SERVICE_DIR / "data" / "combined_per_second_results.csv"
PLOT_OUTPUT_DIR = ACCESS_SERVICE_DIR
# todo end: stk - direct-run plotting paths

PREFERRED_SERIES_TYPE = "stitched_service_path"
LEGACY_VALIDATION_SERIES_TYPE = "active_stk_single_link_validation"
LAUNCH_EPOCH_RE = re.compile(
    r"T0_(?P<date>\d{8})_(?P<time>\d{6})(?!\d)",
    re.IGNORECASE,
)

MONTHS = {
    "Jan": 1,
    "Feb": 2,
    "Mar": 3,
    "Apr": 4,
    "May": 5,
    "Jun": 6,
    "Jul": 7,
    "Aug": 8,
    "Sep": 9,
    "Oct": 10,
    "Nov": 11,
    "Dec": 12,
}


@dataclass(frozen=True)
class PlotSample:
    segment_order: int
    satellite_id: str
    time: datetime
    launch_time: datetime
    service_start: datetime
    service_stop: datetime
    uplink_doppler_khz: float
    downlink_doppler_khz: float
    one_way_delay_ms: float
    sample_step_s: float = 1.0


def parse_utcg(value: str) -> datetime:
    match = re.fullmatch(
        r"\s*(?P<day>\d{1,2})\s+(?P<month>[A-Za-z]{3})\s+"
        r"(?P<year>\d{4})\s+(?P<hour>\d{2}):(?P<minute>\d{2}):"
        r"(?P<second>\d{2})(?:\.(?P<fraction>\d{1,9}))?\s*",
        value,
    )
    if match is None:
        raise ValueError("Invalid UTCG value: {!r}".format(value))
    month = match.group("month").title()
    if month not in MONTHS:
        raise ValueError("Unsupported UTCG month: {!r}".format(month))
    fraction = (match.group("fraction") or "")[:6].ljust(6, "0")
    return datetime(
        int(match.group("year")),
        MONTHS[month],
        int(match.group("day")),
        int(match.group("hour")),
        int(match.group("minute")),
        int(match.group("second")),
        int(fraction or "0"),
    )


def parse_launch_time(baseline_access_report: str) -> datetime:
    match = LAUNCH_EPOCH_RE.search(PureWindowsPath(baseline_access_report).name)
    if match is None:
        raise ValueError(
            "Baseline_Access_Report does not contain launch epoch "
            "T0_YYYYMMDD_HHMMSS: {!r}".format(baseline_access_report)
        )
    try:
        return datetime.strptime(
            match.group("date") + match.group("time"),
            "%Y%m%d%H%M%S",
        )
    except ValueError as exc:
        raise ValueError(
            "Baseline_Access_Report contains an invalid launch epoch: {!r}".format(
                baseline_access_report
            )
        ) from exc


def _required_text(row: Dict[str, str], field: str, row_number: int) -> str:
    value = (row.get(field) or "").strip()
    if not value:
        raise ValueError(
            "Input row {} has no {!r} value".format(row_number, field)
        )
    return value


def _finite_float(row: Dict[str, str], field: str, row_number: int) -> float:
    text = _required_text(row, field, row_number)
    try:
        value = float(text)
    except ValueError as exc:
        raise ValueError(
            "Input row {} has invalid {}={!r}".format(row_number, field, text)
        ) from exc
    if not math.isfinite(value):
        raise ValueError(
            "Input row {} has non-finite {}={!r}".format(row_number, field, text)
        )
    return value


def _select_series_type(rows: Sequence[Dict[str, str]]) -> str:
    available = {
        (row.get("Series_Type") or "").strip()
        for row in rows
        if (row.get("Series_Type") or "").strip()
    }
    if PREFERRED_SERIES_TYPE in available:
        return PREFERRED_SERIES_TYPE
    if available == {LEGACY_VALIDATION_SERIES_TYPE}:
        print(
            "WARNING: formal stitched_service_path rows were not found; "
            "plotting the legacy single-link validation series.",
            file=sys.stderr,
        )
        return LEGACY_VALIDATION_SERIES_TYPE
    raise ValueError(
        "Input CSV has no {!r} rows. Available Series_Type values: {}".format(
            PREFERRED_SERIES_TYPE,
            sorted(available),
        )
    )


def read_plot_samples(path: Path) -> List[PlotSample]:
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError("Input result CSV does not exist: {}".format(path))

    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError("Input result CSV is empty: {}".format(path))
        required = {
            "Series_Type",
            "Segment_Order",
            "Satellite_ID",
            "Time_UTCG",
            "Selected_Service_Start_UTCG",
            "Selected_Service_Stop_UTCG",
            "Uplink_Doppler_kHz",
            "Downlink_Doppler_kHz",
            "One_Way_Propagation_Delay_ms",
            "Baseline_Access_Report",
        }
        missing = sorted(required.difference(reader.fieldnames))
        if missing:
            raise ValueError(
                "Input result CSV is missing columns: {}".format(
                    ", ".join(missing)
                )
            )
        raw_rows = list(reader)

    if not raw_rows:
        raise ValueError("Input result CSV has no data rows: {}".format(path))
    selected_series = _select_series_type(raw_rows)

    samples: List[PlotSample] = []
    for row_number, row in enumerate(raw_rows, start=2):
        if (row.get("Series_Type") or "").strip() != selected_series:
            continue
        try:
            segment_order = int(_required_text(row, "Segment_Order", row_number))
        except ValueError as exc:
            raise ValueError(
                "Input row {} has invalid Segment_Order".format(row_number)
            ) from exc
        if segment_order <= 0:
            raise ValueError(
                "Input row {} has non-positive Segment_Order".format(row_number)
            )

        service_start = parse_utcg(
            _required_text(row, "Selected_Service_Start_UTCG", row_number)
        )
        service_stop = parse_utcg(
            _required_text(row, "Selected_Service_Stop_UTCG", row_number)
        )
        sample_time = parse_utcg(_required_text(row, "Time_UTCG", row_number))
        launch_time = (parse_utcg(row["Launch_Time_UTCG"]) if row.get("Launch_Time_UTCG")
                       else parse_launch_time(_required_text(row, "Baseline_Access_Report", row_number)))
        if service_stop < service_start:
            raise ValueError(
                "Input row {} service stop precedes its start".format(row_number)
            )
        if sample_time < service_start or sample_time > service_stop:
            raise ValueError(
                "Input row {} sample time is outside its selected service interval".format(
                    row_number
                )
            )
        if sample_time < launch_time:
            raise ValueError(
                "Input row {} sample time precedes the recorded launch epoch".format(row_number)
            )

        samples.append(
            PlotSample(
                segment_order=segment_order,
                satellite_id=_required_text(row, "Satellite_ID", row_number),
                time=sample_time,
                launch_time=launch_time,
                service_start=service_start,
                service_stop=service_stop,
                uplink_doppler_khz=_finite_float(
                    row, "Uplink_Doppler_kHz", row_number
                ),
                downlink_doppler_khz=_finite_float(
                    row, "Downlink_Doppler_kHz", row_number
                ),
                one_way_delay_ms=_finite_float(
                    row, "One_Way_Propagation_Delay_ms", row_number
                ),
                sample_step_s=(
                    _finite_float(row, "Sample_Step_s", row_number)
                    if row.get("Sample_Step_s") else 1.0
                ),
            )
        )

    if not samples:
        raise ValueError(
            "Input result CSV has no usable rows for Series_Type={!r}".format(
                selected_series
            )
        )
    samples.sort(key=lambda item: (item.segment_order, item.time))
    _validate_segments(samples)
    return samples


def _validate_segments(samples: Sequence[PlotSample]) -> None:
    launch_times = {sample.launch_time for sample in samples}
    if len(launch_times) != 1:
        raise ValueError(
            "Selected plotting rows contain multiple launch epochs: {}".format(
                sorted(value.isoformat(sep=" ") for value in launch_times)
            )
        )
    by_segment = group_by_segment(samples)
    # Fully missing service segments have no sample rows; keep original IDs.
    expected = sorted(by_segment)
    if any(order <= 0 for order in expected):
        raise ValueError("Segment_Order must be positive")
    previous_stop: Optional[datetime] = None
    for order in expected:
        segment = by_segment[order]
        if any(sample.sample_step_s <= 0 for sample in segment):
            raise ValueError("Sample_Step_s must be positive")
        if len({sample.time for sample in segment}) != len(segment):
            raise ValueError("Duplicate sample timestamp in segment {}".format(order))
        satellite_ids = {sample.satellite_id for sample in segment}
        starts = {sample.service_start for sample in segment}
        stops = {sample.service_stop for sample in segment}
        if len(satellite_ids) != 1 or len(starts) != 1 or len(stops) != 1:
            raise ValueError(
                "Segment {} contains inconsistent satellite or service bounds".format(
                    order
                )
            )
        start = next(iter(starts))
        stop = next(iter(stops))
        if previous_stop is not None and start < previous_stop:
            raise ValueError(
                "Segment {} overlaps the previous selected service segment".format(order)
            )
        previous_stop = stop


def group_by_segment(
    samples: Sequence[PlotSample],
) -> Dict[int, List[PlotSample]]:
    grouped: Dict[int, List[PlotSample]] = {}
    for sample in samples:
        grouped.setdefault(sample.segment_order, []).append(sample)
    for segment in grouped.values():
        segment.sort(key=lambda item: item.time)
    return grouped


def continuous_curve_runs(samples: Sequence[PlotSample]) -> Dict[int, List[PlotSample]]:
    """Keep STK-dropped internal samples visible as gaps rather than interpolating."""
    runs: Dict[int, List[PlotSample]] = {}
    for segment in group_by_segment(samples).values():
        run: List[PlotSample] = []
        for sample in segment:
            if run and (sample.time - run[-1].time).total_seconds() > run[-1].sample_step_s + 1e-6:
                runs[len(runs) + 1] = run
                run = []
            run.append(sample)
        if run:
            runs[len(runs) + 1] = run
    return runs


def _configure_chinese_font() -> None:
    preferred = [
        "Microsoft YaHei",
        "SimHei",
        "Noto Sans CJK SC",
        "Source Han Sans SC",
        "Arial Unicode MS",
    ]
    installed = {font.name for font in font_manager.fontManager.ttflist}
    selected = next((name for name in preferred if name in installed), "DejaVu Sans")
    plt.rcParams["font.family"] = [selected, "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False


def _satellite_order(samples: Sequence[PlotSample]) -> List[str]:
    result: List[str] = []
    for sample in samples:
        if sample.satellite_id not in result:
            result.append(sample.satellite_id)
    return result


def _color_map(samples: Sequence[PlotSample]) -> Dict[str, object]:
    colors = list(plt.get_cmap("tab10").colors)
    return {
        satellite_id: colors[index % len(colors)]
        for index, satellite_id in enumerate(_satellite_order(samples))
    }


# todo start: stk - mark the actual first/last data point of every plotted curve
def _actual_curve_endpoints(
    segments: Dict[int, List[PlotSample]],
) -> List[datetime]:
    return sorted(
        {
            endpoint
            for segment in segments.values()
            for endpoint in (segment[0].time, segment[-1].time)
        }
    )


def _add_endpoint_axis_labels(
    ax: object,
    segments: Dict[int, List[PlotSample]],
    launch_time: datetime,
) -> None:
    endpoints = _actual_curve_endpoints(segments)
    for endpoint in endpoints:
        ax.axvline(
            endpoint,
            color="#777777",
            linestyle="--",
            linewidth=1.15,
            alpha=0.78,
            zorder=1,
        )
        ax.plot(
            [endpoint, endpoint],
            [0.0, -0.018],
            color="#4d4d4d",
            linewidth=0.8,
            transform=ax.get_xaxis_transform(),
            clip_on=False,
        )

    label_endpoints: Dict[int, datetime] = {}
    for endpoint in endpoints:
        elapsed_seconds = (endpoint - launch_time).total_seconds()
        if elapsed_seconds < 0.0:
            raise ValueError(
                "Curve endpoint {} precedes launch epoch {}".format(
                    endpoint.isoformat(sep=" "),
                    launch_time.isoformat(sep=" "),
                )
            )
        elapsed_whole_seconds = int(math.floor(elapsed_seconds + 0.5))
        if elapsed_whole_seconds == 0:
            continue
        current = label_endpoints.get(elapsed_whole_seconds)
        if current is None or abs(elapsed_seconds - elapsed_whole_seconds) < abs(
            (current - launch_time).total_seconds() - elapsed_whole_seconds
        ):
            label_endpoints[elapsed_whole_seconds] = endpoint

    labels = []
    for elapsed_whole_seconds, endpoint in sorted(label_endpoints.items()):
        labels.append(ax.annotate(
            "{}s".format(elapsed_whole_seconds),
            xy=(endpoint, 0.0),
            xycoords=("data", "axes fraction"),
            xytext=(0, -32),
            textcoords="offset points",
            rotation=0,
            ha="center",
            va="top",
            fontsize=7.8,
            color="#333333",
            annotation_clip=False,
            gid="endpoint-time",
        ))
    if not labels:
        return
    ax.figure.canvas.draw()
    renderer = ax.figure.canvas.get_renderer()
    bounds = ax.get_window_extent(renderer)
    gap = 4.0
    widths = [label.get_window_extent(renderer).width for label in labels]
    if sum(widths) + gap * (len(labels) - 1) > bounds.width - 4:
        raise ValueError("Too many endpoint labels for one horizontal row; increase figure width")
    anchors = [ax.get_xaxis_transform().transform((mdates.date2num(label.xy[0]), 0))[0]
               for label in labels]
    centers = []
    for index, (anchor, width) in enumerate(zip(anchors, widths)):
        minimum = (centers[-1] + widths[index-1]/2 + gap + width/2
                   if centers else bounds.x0 + 2 + width/2)
        centers.append(max(anchor, minimum))
    centers[-1] = min(centers[-1], bounds.x1 - 2 - widths[-1]/2)
    for index in range(len(centers)-2, -1, -1):
        centers[index] = min(centers[index], centers[index+1] - widths[index+1]/2 - gap - widths[index]/2)
    for label, anchor, center in zip(labels, anchors, centers):
        offset = (center-anchor) * 72 / ax.figure.dpi
        label.set_position((offset, -32))
        if abs(offset) > 0.5:
            ax.annotate("", xy=label.xy, xycoords=("data", "axes fraction"),
                        xytext=(offset, -29), textcoords="offset points",
                        arrowprops={"arrowstyle": "-", "color": "#999999", "linewidth": 0.5},
                        annotation_clip=False)
# todo end: stk - mark the actual first/last data point of every plotted curve


def _add_launch_time_axis_label(ax: object, launch_time: datetime) -> None:
    ax.annotate(
        launch_time.strftime("%H:%M:%S"),
        xy=(launch_time, 0.0),
        xycoords=("data", "axes fraction"),
        xytext=(0, -18),
        textcoords="offset points",
        ha="left",
        va="top",
        fontsize=9.5,
        color="#222222",
        annotation_clip=False,
    )


def _annotate_segment(
    ax: object,
    segment: Sequence[PlotSample],
    values: Sequence[float],
    color: object,
    value_min: float,
    value_max: float,
    time_min: datetime,
    time_max: datetime,
) -> None:
    total_time_s = max((time_max - time_min).total_seconds(), 1.0)
    segment_center_s = (
        segment[len(segment) // 2].time - time_min
    ).total_seconds()
    horizontal_position = segment_center_s / total_time_s
    if horizontal_position >= 0.82:
        index = len(segment) - 1
        horizontal_alignment = "right"
    elif horizontal_position <= 0.18:
        index = 0
        horizontal_alignment = "left"
    else:
        index = min(
            len(segment) - 1,
            max(0, int(round((len(segment) - 1) * 0.45))),
        )
        horizontal_alignment = "center"
    y_span = max(value_max - value_min, max(abs(value_min), abs(value_max)) * 0.1, 1.0)
    offset = max(y_span * 0.025, 0.01)
    is_upper_curve = values[index] > (value_min + value_max) / 2.0
    ax.text(
        segment[index].time,
        values[index] - offset if is_upper_curve else values[index] + offset,
        "Satellite {}".format(segment[index].satellite_id),
        color=color,
        fontsize=9,
        fontweight="bold",
        ha=horizontal_alignment,
        va="top" if is_upper_curve else "bottom",
        clip_on=True,
        gid="curve-label",
    )


def _fit_curve_labels(ax: object) -> None:
    """Keep curve labels inside the axes and separate neighbouring labels."""
    ax.figure.canvas.draw()
    renderer = ax.figure.canvas.get_renderer()
    bounds = ax.get_window_extent(renderer)
    placed = []
    for label in ax.texts:
        if label.get_gid() != "curve-label":
            continue
        for _ in range(40):
            box = label.get_window_extent(renderer)
            dx = max(0.0, bounds.x0 + 5 - box.x0) - max(0.0, box.x1 - bounds.x1 + 5)
            dy = max(0.0, bounds.y0 + 5 - box.y0) - max(0.0, box.y1 - bounds.y1 + 5)
            if not dx and not dy and any(box.expanded(1.03, 1.2).overlaps(other) for other in placed):
                dy = -(box.height + 5)
            if not dx and not dy:
                break
            x, y = label.get_position()
            pixel = label.get_transform().transform((ax.convert_xunits(x), ax.convert_yunits(y)))
            label.set_position(label.get_transform().inverted().transform((pixel[0] + dx, pixel[1] + dy)))
        placed.append(label.get_window_extent(renderer))


def _save_plot(
    samples: Sequence[PlotSample],
    value_field: str,
    title: str,
    y_label: str,
    x_label: str,
    output_path: Path,
    show_markers: bool,
) -> None:
    segments = continuous_curve_runs(samples)
    launch_times = {sample.launch_time for sample in samples}
    if len(launch_times) != 1:
        raise ValueError("Plot data must contain exactly one launch epoch")
    launch_time = next(iter(launch_times))
    colors = _color_map(samples)
    endpoint_count = len(_actual_curve_endpoints(segments))
    figure_width = max(16.0, min(24.0, 12.0 + endpoint_count * 0.55))
    figure, ax = plt.subplots(figsize=(figure_width, 8.0))

    all_values = [float(getattr(sample, value_field)) for sample in samples]
    time_min = min(sample.time for sample in samples)
    time_max = max(sample.time for sample in samples)
    value_min = min(all_values)
    value_max = max(all_values)
    y_span = max(value_max - value_min, max(abs(value_min), abs(value_max)) * 0.1, 1.0)
    labeled_satellites: Set[str] = set()

    for order in sorted(segments):
        segment = segments[order]
        satellite_id = segment[0].satellite_id
        color = colors[satellite_id]
        times = [sample.time for sample in segment]
        values = [float(getattr(sample, value_field)) for sample in segment]
        line_label = None
        if satellite_id not in labeled_satellites:
            line_label = "Satellite {}".format(satellite_id)
            labeled_satellites.add(satellite_id)
        ax.plot(
            times,
            values,
            color=color,
            linewidth=2.0,
            marker="." if show_markers else None,
            markersize=2.5 if show_markers else 0.0,
            label=line_label,
            zorder=3,
        )
        ax.scatter(
            [times[0], times[-1]],
            [values[0], values[-1]],
            s=28,
            facecolor="white",
            edgecolor=color,
            linewidth=1.4,
            zorder=4,
        )
        _annotate_segment(
            ax,
            segment,
            values,
            color,
            value_min,
            value_max,
            time_min,
            time_max,
        )

    ax.set_title(title, fontsize=18, pad=14)
    ax.set_xlabel(x_label, fontsize=13, labelpad=8)
    ax.set_ylabel(y_label, fontsize=13)
    ax.grid(True, linestyle=":", linewidth=0.75, color="#c9c9c9", alpha=0.9)
    ax.legend(
        loc="upper left",
        bbox_to_anchor=(1.015, 1.0),
        borderaxespad=0.0,
        fontsize=9.5,
        frameon=True,
    )
    ax.margins(y=0.08)
    ax.set_xlim(launch_time, time_max)

    locator = mdates.AutoDateLocator(minticks=8, maxticks=16)
    ax.xaxis.set_major_locator(locator)
    ax.tick_params(axis="x", which="both", labelbottom=False)
    ax.tick_params(axis="both", labelsize=9.5)

    figure.subplots_adjust(left=0.075, right=0.79, top=0.91, bottom=0.22)
    _fit_curve_labels(ax)
    _add_launch_time_axis_label(ax, launch_time)
    _add_endpoint_axis_labels(ax, segments, launch_time)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=220, facecolor="white")
    plt.close(figure)


def generate_plots(input_csv: Path, output_dir: Path) -> List[Path]:
    _configure_chinese_font()
    samples = read_plot_samples(input_csv)
    output_dir = output_dir.resolve()
    outputs = [
        output_dir / "uplink_doppler_analysis.png",
        output_dir / "downlink_doppler_analysis.png",
        output_dir / "propagation_delay_analysis.png",
    ]
    specifications = [
        ("uplink_doppler_khz", "上行多普勒分析图", "多普勒频移 (kHz)", "时间 (UTCG)", False),
        ("downlink_doppler_khz", "下行多普勒分析图", "多普勒频移 (kHz)", "时间 (UTCG)", False),
        ("one_way_delay_ms", "传播时延折线图", "时延 (ms)", "时间点 (UTCG)", True),
    ]
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".plot-stage-", dir=str(output_dir)) as directory:
        staged = {}
        for destination, (column, title, ylabel, xlabel, markers) in zip(outputs, specifications):
            path = Path(directory) / destination.name
            _save_plot(samples, column, title, ylabel, xlabel, path, show_markers=markers)
            staged[path] = destination
        publish_files(staged)
    return outputs


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Plot report-style uplink/downlink Doppler and one-way propagation "
            "delay from 综合逐秒结果.csv."
        )
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=INPUT_RESULTS_CSV,
        help="Input 综合逐秒结果.csv; defaults to INPUT_RESULTS_CSV in this file.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PLOT_OUTPUT_DIR,
        help="PNG output directory; defaults to PLOT_OUTPUT_DIR in this file.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_argument_parser().parse_args(argv)
    try:
        outputs = generate_plots(args.input, args.output_dir)
    except Exception as exc:
        print("ERROR: {}".format(exc), file=sys.stderr)
        return 1
    print("Plot generation completed.")
    for output in outputs:
        print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
