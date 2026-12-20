
"""Select the longest-service satellite sequence from STK text reports."""

from __future__ import annotations

import argparse
import csv
import math
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from result_files import publish_files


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

UTCG_PATTERN = (
    r"\d{1,2}\s+[A-Za-z]{3}\s+\d{4}\s+"
    r"\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?"
)
WINDOW_ROW_RE = re.compile(
    rf"^\s*(?P<start>{UTCG_PATTERN})\s+"
    rf"(?P<stop>{UTCG_PATTERN})\s+"
    r"(?P<duration>\d+(?:\.\d+)?)\s*$"
)
STRAND_RE = re.compile(r"^\s*(?P<source>.+?)\s+to\s+(?P<target>.+?)\s*$")
CHAIN_RE = re.compile(r"^\s*Chain-(?P<chain>.+?):\s+Individual Strand Access\s*$")
# todo start: stk - preserve the complete dated scenario identifier
SCENARIO_ID_RE = re.compile(
    r"(?P<scenario>T0_(?:\d{8}_)?\d{6})",
    re.IGNORECASE,
)
# todo end: stk - preserve the complete dated scenario identifier
REPORT_TERMINAL_RE = re.compile(
    r"^(?P<terminal>.+?)_T0_(?:\d{8}_)?\d{6}_individual_strand_access$",
    re.IGNORECASE,
)

# todo start: stk - direct-run input and output paths
# The platform exports reports and selected-path data below Output_Files.
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent.parent
INPUT_REPORT_PATH = PROJECT_DIR / "Output_Files" / "Access" / "Flying_Terminal"
OUTPUT_RESULT_DIR = PROJECT_DIR / "Output_Files" / "Access_Service_Path" / "data"
# todo end: stk - direct-run input and output paths

# todo start: stk - ignore service segments shorter than 20 seconds
DEFAULT_MIN_SERVICE_DURATION_S = 20.0
# todo end: stk - ignore service segments shorter than 20 seconds


@dataclass(frozen=True)
class AccessWindow:
    report_path: Path
    chain_name: str
    source_path: str
    target_path: str
    terminal_id: str
    satellite_id: str
    start: datetime
    stop: datetime
    reported_duration_s: float

    @property
    def duration_s(self) -> float:
        return (self.stop - self.start).total_seconds()

    @property
    def strand(self) -> str:
        return f"{self.source_path} to {self.target_path}"


@dataclass
class PathState:
    served_duration_s: float
    interruption_duration_s: float
    satellite_switches: int
    window_indices: Tuple[int, ...]


@dataclass(frozen=True)
class Transition:
    allowed: bool
    added_service_s: float = 0.0
    overlap_s: float = 0.0
    interruption_s: float = 0.0
    satellite_switches: int = 0


def parse_utcg(value: str) -> datetime:
    match = re.fullmatch(
        r"(?P<day>\d{1,2})\s+(?P<month>[A-Za-z]{3})\s+"
        r"(?P<year>\d{4})\s+(?P<hour>\d{2}):(?P<minute>\d{2}):"
        r"(?P<second>\d{2})(?:\.(?P<fraction>\d{1,9}))?",
        value.strip(),
    )
    if match is None:
        raise ValueError(f"Invalid UTCG value: {value!r}")

    month_text = match.group("month").title()
    if month_text not in MONTHS:
        raise ValueError(f"Unsupported UTCG month: {month_text!r}")
    fraction = (match.group("fraction") or "")[:6].ljust(6, "0")
    return datetime(
        int(match.group("year")),
        MONTHS[month_text],
        int(match.group("day")),
        int(match.group("hour")),
        int(match.group("minute")),
        int(match.group("second")),
        int(fraction or "0"),
    )


def format_utcg(value: datetime) -> str:
    month = tuple(MONTHS)[value.month - 1]
    fraction = (f"{value.microsecond // 1000:03d}" if value.microsecond % 1000 == 0
                else f"{value.microsecond:06d}")
    return (
        f"{value.day} {month} {value.year:04d} "
        f"{value.hour:02d}:{value.minute:02d}:{value.second:02d}."
        f"{fraction}"
    )


def read_report_text(path: Path) -> str:
    last_error: Optional[UnicodeError] = None
    for encoding in ("utf-8-sig", "utf-16", "gb18030"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeError as exc:
            last_error = exc
    raise ValueError(f"Cannot decode STK report {path}: {last_error}")


def parse_stk_individual_strand_access(path: Path) -> List[AccessWindow]:
    path = path.resolve()
    lines = read_report_text(path).splitlines()
    chain_name = path.stem
    source_path: Optional[str] = None
    target_path: Optional[str] = None
    windows: List[AccessWindow] = []
    is_individual_strand_report = False

    for line_number, line in enumerate(lines, start=1):
        chain_match = CHAIN_RE.match(line)
        if chain_match:
            chain_name = chain_match.group("chain").strip()
            is_individual_strand_report = True
            continue

        strand_match = STRAND_RE.match(line)
        if strand_match:
            source_path = strand_match.group("source").strip()
            target_path = strand_match.group("target").strip()
            continue

        window_match = WINDOW_ROW_RE.match(line)
        if window_match is None:
            if re.match(r"^\s*\d{1,2}\s+[A-Za-z]{3}\s+\d{4}\s+", line) and len(
                re.findall(r"\d{2}:\d{2}:\d{2}", line)
            ) >= 2:
                raise ValueError(f"Malformed access row in {path}, line {line_number}.")
            continue
        if source_path is None or target_path is None:
            raise ValueError(
                f"Access row before Strand heading in {path}, line {line_number}."
            )

        start = parse_utcg(window_match.group("start"))
        stop = parse_utcg(window_match.group("stop"))
        reported_duration_s = float(window_match.group("duration"))
        if stop <= start:
            raise ValueError(
                f"Non-positive access window in {path}, line {line_number}."
            )
        calculated_duration_s = (stop - start).total_seconds()
        if abs(calculated_duration_s - reported_duration_s) > 0.01:
            raise ValueError(
                f"Duration mismatch in {path}, line {line_number}: "
                f"reported={reported_duration_s}, calculated={calculated_duration_s}."
            )

        terminal_id = source_path.split("/", 1)[0].strip()
        satellite_id = target_path.split("/", 1)[0].strip()
        if not terminal_id or not satellite_id:
            raise ValueError(
                f"Cannot extract terminal/satellite ID in {path}, line {line_number}."
            )

        windows.append(
            AccessWindow(
                report_path=path,
                chain_name=chain_name,
                source_path=source_path,
                target_path=target_path,
                terminal_id=terminal_id,
                satellite_id=satellite_id,
                start=start,
                stop=stop,
                reported_duration_s=reported_duration_s,
            )
        )

    if not is_individual_strand_report:
        raise ValueError(f"Not an STK Individual Strand Access report: {path}.")
    return windows


def deduplicate_windows(windows: Iterable[AccessWindow]) -> List[AccessWindow]:
    unique: Dict[Tuple[str, datetime, datetime], AccessWindow] = {}
    for window in windows:
        key = (window.satellite_id, window.start, window.stop)
        unique.setdefault(key, window)
    return sorted(
        unique.values(),
        key=lambda item: (item.stop, item.start, item.satellite_id),
    )


def evaluate_transition(
    previous: AccessWindow,
    current: AccessWindow,
    min_overlap_s: float,
    min_service_duration_s: float,
    allow_interruptions: bool,
    max_interruption_s: Optional[float],
) -> Transition:
    if current.stop <= previous.stop:
        return Transition(False)

    gap_s = (current.start - previous.stop).total_seconds()
    is_satellite_change = current.satellite_id != previous.satellite_id
    if gap_s <= 0.0:
        overlap_s = max(
            0.0,
            (previous.stop - max(previous.start, current.start)).total_seconds(),
        )
        if is_satellite_change and overlap_s + 1e-9 < min_overlap_s:
            return Transition(False)
        added_service_s = (current.stop - previous.stop).total_seconds()
        if added_service_s + 1e-9 < min_service_duration_s:
            return Transition(False)
        return Transition(
            True,
            added_service_s=added_service_s,
            overlap_s=overlap_s,
            satellite_switches=int(is_satellite_change),
        )

    if not allow_interruptions:
        return Transition(False)
    if max_interruption_s is not None and gap_s - 1e-9 > max_interruption_s:
        return Transition(False)
    if current.duration_s + 1e-9 < min_service_duration_s:
        return Transition(False)
    return Transition(
        True,
        added_service_s=current.duration_s,
        interruption_s=gap_s,
        satellite_switches=int(is_satellite_change),
    )


def state_rank(state: PathState) -> Tuple[float, float, int, int]:
    return (
        round(state.served_duration_s, 9),
        -round(state.interruption_duration_s, 9),
        -state.satellite_switches,
        -len(state.window_indices),
    )


def select_longest_service_path(
    windows: Iterable[AccessWindow],
    min_overlap_s: float = 0.0,
    min_service_duration_s: float = DEFAULT_MIN_SERVICE_DURATION_S,
    allow_interruptions: bool = True,
    max_interruption_s: Optional[float] = None,
) -> List[AccessWindow]:
    if not math.isfinite(min_overlap_s) or min_overlap_s < 0.0:
        raise ValueError("min_overlap_s must be a finite non-negative number.")
    if max_interruption_s is not None:
        if not math.isfinite(max_interruption_s) or max_interruption_s < 0.0:
            raise ValueError(
                "max_interruption_s must be None or a finite non-negative number."
            )
        if not allow_interruptions:
            raise ValueError(
                "max_interruption_s requires allow_interruptions=True."
            )
    if (
        not math.isfinite(min_service_duration_s)
        or min_service_duration_s < 0.0
    ):
        raise ValueError(
            "min_service_duration_s must be a finite non-negative number."
        )

    # todo start: stk - ignore service segments shorter than 20 seconds
    ordered = [
        window
        for window in deduplicate_windows(windows)
        if window.duration_s + 1e-9 >= min_service_duration_s
    ]
    # todo end: stk - ignore service segments shorter than 20 seconds
    if not ordered:
        return []

    states: List[PathState] = []
    for current_index, current in enumerate(ordered):
        best = PathState(current.duration_s, 0.0, 0, (current_index,))
        for previous_index in range(current_index):
            previous = ordered[previous_index]
            transition = evaluate_transition(
                previous,
                current,
                min_overlap_s,
                min_service_duration_s,
                allow_interruptions,
                max_interruption_s,
            )
            if not transition.allowed:
                continue
            previous_state = states[previous_index]
            candidate = PathState(
                served_duration_s=(
                    previous_state.served_duration_s + transition.added_service_s
                ),
                interruption_duration_s=(
                    previous_state.interruption_duration_s
                    + transition.interruption_s
                ),
                satellite_switches=(
                    previous_state.satellite_switches
                    + transition.satellite_switches
                ),
                window_indices=previous_state.window_indices + (current_index,),
            )
            if state_rank(candidate) > state_rank(best):
                best = candidate
        states.append(best)

    best_state = max(states, key=state_rank)
    return [ordered[index] for index in best_state.window_indices]


def build_selected_rows(path: Sequence[AccessWindow]) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    previous: Optional[AccessWindow] = None
    for order, window in enumerate(path, start=1):
        if previous is None:
            transition_type = "initial_access"
            selected_start = window.start
            overlap_s = 0.0
            interruption_s = 0.0
            previous_satellite_id = ""
            handover_time = ""
        else:
            gap_s = (window.start - previous.stop).total_seconds()
            previous_satellite_id = previous.satellite_id
            if gap_s <= 0.0:
                overlap_s = max(
                    0.0,
                    (previous.stop - max(previous.start, window.start)).total_seconds(),
                )
                interruption_s = 0.0
                selected_start = previous.stop
                transition_type = (
                    "handover"
                    if window.satellite_id != previous.satellite_id
                    else "same_satellite_continuation"
                )
                handover_time = format_utcg(previous.stop)
            else:
                overlap_s = 0.0
                interruption_s = gap_s
                selected_start = window.start
                transition_type = "reaccess_after_interruption"
                handover_time = format_utcg(window.start)

        rows.append(
            {
                "Segment_Order": order,
                "Terminal_ID": window.terminal_id,
                "Satellite_ID": window.satellite_id,
                "Previous_Satellite_ID": previous_satellite_id,
                "Transition_Type": transition_type,
                "Access_Start_UTCG": format_utcg(window.start),
                "Access_Stop_UTCG": format_utcg(window.stop),
                "Access_Duration_s": round(window.duration_s, 6),
                "Selected_Service_Start_UTCG": format_utcg(selected_start),
                "Selected_Service_Stop_UTCG": format_utcg(window.stop),
                "Selected_Service_Duration_s": round(
                    (window.stop - selected_start).total_seconds(), 6
                ),
                "Overlap_With_Previous_s": round(overlap_s, 6),
                "Interruption_Before_s": round(interruption_s, 6),
                "Handover_Or_Reaccess_UTCG": handover_time,
                "Strand": window.strand,
                "Source_Report": str(window.report_path),
            }
        )
        previous = window
    return rows


def summarize_path(
    group_name: str,
    path: Sequence[AccessWindow],
    min_overlap_s: float,
    min_service_duration_s: float,
    allow_interruptions: bool,
    max_interruption_s: Optional[float],
) -> Dict[str, object]:
    rows = build_selected_rows(path)
    report_path = path[0].report_path
    scenario_id = extract_scenario_id(report_path)
    served_s = sum(float(row["Selected_Service_Duration_s"]) for row in rows)
    interruptions_s = sum(float(row["Interruption_Before_s"]) for row in rows)
    elapsed_s = (path[-1].stop - path[0].start).total_seconds()
    sequence: List[str] = []
    for window in path:
        if not sequence or sequence[-1] != window.satellite_id:
            sequence.append(window.satellite_id)
    return {
        "Group": group_name,
        "Scenario_ID": scenario_id,
        "Report_File": report_path.name,
        "Source_Report": str(report_path),
        "Terminal_ID": path[0].terminal_id,
        "Selection_Mode": (
            "cumulative_with_interruptions"
            if allow_interruptions
            else "continuous_service"
        ),
        "Min_Overlap_s": min_overlap_s,
        "Min_Service_Duration_s": min_service_duration_s,
        "Max_Interruption_s": (
            "not_allowed"
            if not allow_interruptions
            else (
                "unlimited"
                if max_interruption_s is None
                else max_interruption_s
            )
        ),
        "Path_Start_UTCG": format_utcg(path[0].start),
        "Path_Stop_UTCG": format_utcg(path[-1].stop),
        "Served_Duration_s": round(served_s, 6),
        "Elapsed_Span_s": round(elapsed_s, 6),
        "Interruption_Duration_s": round(interruptions_s, 6),
        "Coverage_Ratio": round(served_s / elapsed_s, 9),
        "Satellite_Count": len(sequence),
        "Satellite_Switch_Count": max(0, len(sequence) - 1),
        "Satellite_Sequence": " -> ".join(sequence),
    }


def safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._")
    return cleaned or "service_path"


def extract_scenario_id(report_path: Path) -> str:
    match = SCENARIO_ID_RE.search(report_path.stem)
    return match.group("scenario").upper() if match else report_path.stem


def extract_terminal_id_from_report_name(report_path: Path) -> str:
    match = REPORT_TERMINAL_RE.match(report_path.stem)
    if match:
        return match.group("terminal")
    return "unknown_terminal"


def collect_report_paths(inputs: Sequence[str]) -> List[Path]:
    paths: List[Path] = []
    for raw_value in inputs:
        path = Path(raw_value).resolve()
        if path.is_dir():
            paths.extend(sorted(path.rglob("*.txt")))
        elif path.is_file():
            paths.append(path)
        else:
            raise FileNotFoundError(f"Input does not exist: {path}")
    unique_paths = list(dict.fromkeys(paths))
    if not unique_paths:
        raise ValueError("No TXT reports were found.")
    return unique_paths


def group_windows_by_report_and_terminal(
    windows: Sequence[AccessWindow],
) -> Dict[Tuple[Path, str], List[AccessWindow]]:
    groups: Dict[Tuple[Path, str], List[AccessWindow]] = {}
    for window in windows:
        key = (window.report_path, window.terminal_id)
        groups.setdefault(key, []).append(window)
    return groups


def summarize_empty_report(
    report_path: Path,
    min_overlap_s: float,
    min_service_duration_s: float,
    allow_interruptions: bool,
    max_interruption_s: Optional[float],
) -> Dict[str, object]:
    terminal_id = extract_terminal_id_from_report_name(report_path)
    return {
        "Group": report_path.stem,
        "Scenario_ID": extract_scenario_id(report_path),
        "Report_File": report_path.name,
        "Source_Report": str(report_path),
        "Terminal_ID": terminal_id,
        "Selection_Mode": (
            "cumulative_with_interruptions"
            if allow_interruptions
            else "continuous_service"
        ),
        "Min_Overlap_s": min_overlap_s,
        "Min_Service_Duration_s": min_service_duration_s,
        "Max_Interruption_s": (
            "not_allowed"
            if not allow_interruptions
            else (
                "unlimited"
                if max_interruption_s is None
                else max_interruption_s
            )
        ),
        "Path_Start_UTCG": "",
        "Path_Stop_UTCG": "",
        "Served_Duration_s": 0.0,
        "Elapsed_Span_s": 0.0,
        "Interruption_Duration_s": 0.0,
        "Coverage_Ratio": 0.0,
        "Satellite_Count": 0,
        "Satellite_Switch_Count": 0,
        "Satellite_Sequence": "",
    }


def mark_and_collect_best_scenarios(
    summaries: Sequence[Dict[str, object]],
) -> List[Dict[str, object]]:
    by_terminal: Dict[str, List[Dict[str, object]]] = {}
    for summary in summaries:
        terminal_id = str(summary["Terminal_ID"])
        by_terminal.setdefault(terminal_id, []).append(summary)

    best_summaries: List[Dict[str, object]] = []
    for terminal_summaries in by_terminal.values():
        best_duration_s = max(
            float(summary["Served_Duration_s"])
            for summary in terminal_summaries
        )
        tied_best = [
            summary
            for summary in terminal_summaries
            if math.isclose(
                float(summary["Served_Duration_s"]),
                best_duration_s,
                rel_tol=1e-12,
                abs_tol=1e-6,
            )
        ]
        tie_count = len(tied_best)
        for summary in terminal_summaries:
            is_best = summary in tied_best
            summary["Is_Best_Scenario"] = "yes" if is_best else "no"
            summary["Best_Scenario_Tie_Count"] = tie_count if is_best else 0
            if is_best:
                best_summaries.append(summary)
    return best_summaries


def write_csv(path: Path, rows: Sequence[Dict[str, object]]) -> None:
    if not rows:
        raise ValueError(f"Cannot write empty CSV: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    with temporary_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    temporary_path.replace(path)


# todo start: stk - keep only the winning TXT and its selected path
def clear_previous_generated_results(output_dir: Path) -> None:
    """Remove only files generated by this selector in earlier runs."""
    for generated_path in previous_generated_paths(output_dir):
        if generated_path.is_file():
            generated_path.unlink()


def previous_generated_paths(output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)
    exact_names = {
        "selected_path_summary.csv",
        "best_scenario_summary.csv",
        "BEST_service_path.csv",
    }
    generated_paths = [output_dir / name for name in exact_names]
    previous_csv = output_dir / "BEST_service_path.csv"
    if previous_csv.is_file():
        with previous_csv.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                name = Path(row.get("Source_Report", "")).name
                if name and name.lower().endswith(".txt"):
                    generated_paths.append(output_dir / ("best_" + name))
    return set(generated_paths)


def choose_single_best_summary(
    best_summaries: Sequence[Dict[str, object]],
) -> Dict[str, object]:
    """Resolve an equal-duration tie without producing multiple result sets."""
    if not best_summaries:
        raise RuntimeError("No best service scenario is available.")
    return min(
        best_summaries,
        key=lambda summary: (
            -float(summary["Served_Duration_s"]),
            float(summary["Interruption_Duration_s"]),
            int(summary["Satellite_Switch_Count"]),
            str(summary["Scenario_ID"]),
            str(summary["Report_File"]),
        ),
    )
# todo end: stk - keep only the winning TXT and its selected path


def run(args: argparse.Namespace) -> int:
    report_paths = collect_report_paths(args.inputs)
    output_dir = Path(args.output_dir).resolve()
    summaries: List[Dict[str, object]] = []
    # todo start: stk - retain paths in memory until the best TXT is known
    selected_paths_by_group: Dict[Tuple[str, str], List[AccessWindow]] = {}
    # todo end: stk - retain paths in memory until the best TXT is known

    for report_path in report_paths:
        report_windows = parse_stk_individual_strand_access(report_path)
        if not report_windows:
            summaries.append(
                summarize_empty_report(
                    report_path,
                    args.min_overlap_s,
                    args.min_service_duration_s,
                    args.allow_interruptions,
                    args.max_interruption_s,
                )
            )
            continue

        groups = group_windows_by_report_and_terminal(report_windows)
        for (group_report_path, terminal_id), candidate_windows in groups.items():
            selected = select_longest_service_path(
                candidate_windows,
                min_overlap_s=args.min_overlap_s,
                min_service_duration_s=args.min_service_duration_s,
                allow_interruptions=args.allow_interruptions,
                max_interruption_s=args.max_interruption_s,
            )
            if not selected:
                continue
            scenario_id = extract_scenario_id(group_report_path)
            group_name = f"{terminal_id}_{scenario_id}"
            summary = summarize_path(
                group_name,
                selected,
                args.min_overlap_s,
                args.min_service_duration_s,
                args.allow_interruptions,
                args.max_interruption_s,
            )
            summaries.append(summary)
            # todo start: stk - do not write non-winning scenario details
            selected_paths_by_group[(str(group_report_path), terminal_id)] = selected
            # todo end: stk - do not write non-winning scenario details

    if not summaries or not selected_paths_by_group:
        raise RuntimeError("No service path could be selected.")
    selectable_summaries = [summary for summary in summaries
                            if (str(summary["Source_Report"]), str(summary["Terminal_ID"]))
                            in selected_paths_by_group]
    best_summaries = mark_and_collect_best_scenarios(selectable_summaries)
    # todo start: stk - output only the winning TXT and its selected path
    best_summary = choose_single_best_summary(best_summaries)
    best_path = selected_paths_by_group[
        (str(best_summary["Source_Report"]), str(best_summary["Terminal_ID"]))
    ]
    source_report = Path(str(best_summary["Source_Report"]))

    if any(path.parent == output_dir for path in report_paths):
        raise ValueError("Input reports and generated results must use separate folders.")

    previous = previous_generated_paths(output_dir)
    best_report_output = output_dir / f"best_{source_report.name}"
    best_path_output = output_dir / "BEST_service_path.csv"
    with tempfile.TemporaryDirectory(prefix=".selector-stage-", dir=str(output_dir)) as directory:
        staged_report = Path(directory) / best_report_output.name
        staged_path = Path(directory) / best_path_output.name
        shutil.copy2(source_report, staged_report)
        write_csv(staged_path, build_selected_rows(best_path))
        publish_files({staged_report: best_report_output, staged_path: best_path_output}, previous)

    print(f"BEST TXT: {best_report_output}")
    print(f"BEST PATH: {best_summary['Satellite_Sequence']}")
    print(f"SERVED: {best_summary['Served_Duration_s']:.3f}s")
    print(f"PATH CSV: {best_path_output}")
    # todo end: stk - output only the winning TXT and its selected path
    print(f"Results: {output_dir}")
    return 0


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Select a maximum-service satellite sequence from STK "
            "Individual Strand Access TXT reports."
        )
    )
    parser.add_argument(
        "inputs",
        nargs="*",
        default=[str(INPUT_REPORT_PATH)],
        help=(
            "TXT report files or directories; when omitted, use "
            "INPUT_REPORT_PATH configured in this Python file"
        ),
    )
    parser.add_argument(
        "--output-dir",
        default=str(OUTPUT_RESULT_DIR),
        help="directory for result CSV files",
    )
    parser.add_argument(
        "--min-overlap-s",
        type=float,
        default=0.0,
        help="minimum overlap required for a satellite handover",
    )
    # todo start: stk - ignore service segments shorter than 20 seconds
    parser.add_argument(
        "--min-service-duration-s",
        type=float,
        default=DEFAULT_MIN_SERVICE_DURATION_S,
        help=(
            "minimum actual service contribution required for every selected "
            "segment (default: 20.0 s)"
        ),
    )
    # todo end: stk - ignore service segments shorter than 20 seconds
    parser.add_argument(
        "--allow-interruptions",
        action="store_true",
        default=True,
        help="allow reaccess after an uncovered time gap",
    )
    parser.add_argument(
        "--max-interruption-s",
        type=float,
        default=None,
        help="maximum allowed gap when --allow-interruptions is used",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_argument_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
