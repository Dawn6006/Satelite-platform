# todo start: stk - STK native communication-link Doppler calculation
"""Calculate 30 GHz/20 GHz Doppler and delay in the active STK 11 scenario.

The script reads ``BEST_service_path.csv`` and the complete ``best_*.txt``
visibility report produced by the first script.  The TXT is used to verify the
provenance of the selected path.  Because repeated STK exports can split or
merge the same access coverage differently, the active scenario is checked
only for the required Chain and selected Sensor objects; its access windows are
not compared with the TXT.  Existing trajectories, attitudes, sensors,
pointing modes, and constraints are never changed.

Temporary transmitters and receivers are created only after validation, used
for STK native ``Link Information``, and removed before returning.  Distance is
read from the original sensor-to-sensor AER provider.  The active STK instance
and scenario remain open and are never saved or closed by this script.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import tempfile
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from result_files import publish_files

from stk_service_path_selector import (
    CHAIN_RE,
    STRAND_RE,
    AccessWindow,
    parse_stk_individual_strand_access,
    read_report_text,
)


DEFAULT_UPLINK_FREQUENCY_HZ = 30_000_000_000.0
DEFAULT_DOWNLINK_FREQUENCY_HZ = 20_000_000_000.0
DEFAULT_STEP_S = 1.0
ACCESS_SEARCH_MAX_STEP_S = 1.0  # Independent of the report sampling grid.
MISSING_SAMPLE_POLICY = "skip"  # "skip": warn and leave gaps; "error": stop.
SAMPLE_FIELDNAMES = (
    "Series_Type", "Segment_Order", "Terminal_ID", "Satellite_ID", "Transition_Type",
    "Sample_Role", "Time_UTCG", "Access_Start_UTCG", "Access_Stop_UTCG",
    "Selected_Service_Start_UTCG", "Selected_Service_Stop_UTCG",
    "Sampled_Window_Start_UTCG", "Sampled_Window_Stop_UTCG", "Range_m", "Link_Range_m",
    "AER_Azimuth_deg", "AER_Elevation_deg", "AER_Range_km", "AER_Range_m",
    "AER_vs_Link_Range_Difference_m", "One_Way_Propagation_Delay_s",
    "One_Way_Propagation_Delay_ms", "Speed_Of_Light_mps", "Uplink_Carrier_Hz",
    "Uplink_Received_Frequency_GHz", "Uplink_Doppler_GHz", "Uplink_Doppler_Hz",
    "Uplink_Doppler_kHz", "Downlink_Carrier_Hz", "Downlink_Received_Frequency_GHz",
    "Downlink_Doppler_GHz", "Downlink_Doppler_Hz", "Downlink_Doppler_kHz",
    "Calculation_Method", "Source_STK_Path", "Target_STK_Path", "Transmitter_STK_Path",
    "Receiver_STK_Path", "Strand", "STK_Data_Provider", "STK_Distance_Data_Provider",
    "STK_Scenario", "STK_Session_Mode", "Baseline_Access_Report", "Selected_Path_File",
    "Sample_Step_s", "Launch_Time_UTCG",
)
SPEED_OF_LIGHT_MPS = 299_792_458.0
ACCESS_COMPARE_TOLERANCE_S = 0.002
TEMP_TRANSMITTER_PREFIX = "TmpDopplerTx"
TEMP_RECEIVER_PREFIX = "TmpDopplerRx"
STK_UNIT_SETTINGS = (
    ("DateFormat", "UTCG"),
    ("Distance", "m"),
    ("Time", "sec"),
    ("Angle", "deg"),
    ("Frequency", "GHz"),
)

# todo start: stk - direct-run input and output paths
# All paths are relative to this script, so the complete Access folder can be
# copied to another Windows computer without changing the user name.
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent.parent


def relative_output_path(path):
    """Store portable provenance paths in generated CSV files."""
    return os.path.relpath(path, PROJECT_DIR)
SELECTED_SERVICE_PATH_FILE = (
    PROJECT_DIR / "Output_Files" / "Access_Service_Path" / "data" / "BEST_service_path.csv"
)
DOPPLER_OUTPUT_DIR = PROJECT_DIR / "Output_Files" / "Access_Service_Path" / "data"
# todo end: stk - direct-run input and output paths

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
MONTH_NAMES = tuple(MONTHS)


@dataclass(frozen=True)
class ServiceSegment:
    segment_order: int
    terminal_id: str
    satellite_id: str
    access_start: datetime
    access_stop: datetime
    service_start: datetime
    service_stop: datetime
    source_stk_path: str
    target_stk_path: str
    strand: str
    transition_type: str

    @property
    def duration_s(self) -> float:
        return (self.service_stop - self.service_start).total_seconds()


@dataclass(frozen=True)
class BaselineAccessReport:
    path: Path
    chain_name: str
    strands: Tuple[Tuple[str, str], ...]
    windows_by_strand: Dict[Tuple[str, str], Tuple[AccessWindow, ...]]


def parse_utcg(value: str) -> datetime:
    """Parse an STK UTCG date with zero to nine fractional-second digits."""
    import re

    match = re.fullmatch(
        r"\s*(?P<day>\d{1,2})\s+(?P<month>[A-Za-z]{3})\s+"
        r"(?P<year>\d{4})\s+(?P<hour>\d{2}):(?P<minute>\d{2}):"
        r"(?P<second>\d{2})(?:\.(?P<fraction>\d{1,9}))?\s*",
        value,
    )
    if match is None:
        raise ValueError("Invalid UTCG value: {!r}".format(value))

    month_text = match.group("month").title()
    if month_text not in MONTHS:
        raise ValueError("Unsupported UTCG month: {!r}".format(month_text))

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
    """Format UTCG with microseconds so STK receives exact segment bounds."""
    return (
        "{} {} {:04d} {:02d}:{:02d}:{:02d}.{:06d}".format(
            value.day,
            MONTH_NAMES[value.month - 1],
            value.year,
            value.hour,
            value.minute,
            value.second,
            value.microsecond,
        )
    )


def _required_text(row: Dict[str, str], field: str, row_number: int) -> str:
    value = (row.get(field) or "").strip()
    if not value:
        raise ValueError(
            "Selected-path row {} has no {!r} value".format(row_number, field)
        )
    return value


def split_strand(strand: str) -> Tuple[str, str]:
    """Split ``source/path to target/path`` without guessing object classes."""
    marker = " to "
    if marker not in strand:
        raise ValueError(
            "Invalid Strand value; expected 'source/path to target/path': {!r}".format(
                strand
            )
        )
    source_path, target_path = strand.split(marker, 1)
    source_path = source_path.strip().strip("/")
    target_path = target_path.strip().strip("/")
    if not source_path or not target_path:
        raise ValueError("Invalid Strand value: {!r}".format(strand))
    return source_path, target_path


def find_baseline_access_report(selected_path_file: Path) -> Path:
    """Find the single complete best_*.txt copied by the selector."""
    result_dir = selected_path_file.resolve().parent
    if not result_dir.is_dir():
        raise FileNotFoundError(
            "Selected-path result directory does not exist: {}".format(result_dir)
        )
    candidates = sorted(
        path.resolve()
        for path in result_dir.iterdir()
        if path.is_file()
        and path.name.casefold().startswith("best_")
        and path.suffix.casefold() == ".txt"
    )
    if len(candidates) != 1:
        raise RuntimeError(
            "Expected exactly one best_*.txt beside BEST_service_path.csv, got "
            "{}: {}".format(
                len(candidates),
                ", ".join(path.name for path in candidates) or "<none>",
            )
        )
    return candidates[0]


def read_baseline_access_report(path: Path) -> BaselineAccessReport:
    """Read chain name, every strand heading, and all access windows."""
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError("Baseline access TXT does not exist: {}".format(path))

    text = read_report_text(path)
    chain_names: List[str] = []
    strands: List[Tuple[str, str]] = []
    for line in text.splitlines():
        chain_match = CHAIN_RE.match(line)
        if chain_match:
            chain_name = chain_match.group("chain").strip()
            if chain_name and chain_name not in chain_names:
                chain_names.append(chain_name)
            continue
        strand_match = STRAND_RE.match(line)
        if strand_match:
            strand = (
                strand_match.group("source").strip().strip("/"),
                strand_match.group("target").strip().strip("/"),
            )
            if strand not in strands:
                strands.append(strand)

    if len(chain_names) != 1:
        raise ValueError(
            "Baseline access TXT must contain exactly one Chain header; got {} in "
            "{}".format(chain_names, path)
        )
    if not strands:
        raise ValueError("Baseline access TXT contains no Strand headings: {}".format(path))

    windows_by_strand: Dict[Tuple[str, str], List[AccessWindow]] = {
        strand: [] for strand in strands
    }
    for window in parse_stk_individual_strand_access(path):
        strand = (
            window.source_path.strip().strip("/"),
            window.target_path.strip().strip("/"),
        )
        windows_by_strand.setdefault(strand, []).append(window)

    normalized_windows = {
        strand: tuple(sorted(windows, key=lambda item: (item.start, item.stop)))
        for strand, windows in windows_by_strand.items()
    }
    all_windows = [
        window
        for strand_windows in normalized_windows.values()
        for window in strand_windows
    ]
    if not all_windows:
        raise ValueError(
            "Baseline access TXT contains no access windows: {}".format(path)
        )
    return BaselineAccessReport(
        path=path,
        chain_name=chain_names[0],
        strands=tuple(strands),
        windows_by_strand=normalized_windows,
    )


def _datetime_difference_s(left: datetime, right: datetime) -> float:
    return abs((left - right).total_seconds())


def validate_selected_path_against_baseline(
    segments: Sequence[ServiceSegment],
    baseline: BaselineAccessReport,
    tolerance_s: float = ACCESS_COMPARE_TOLERANCE_S,
) -> None:
    """Require every selected CSV access window to exist in the full TXT."""
    for segment in segments:
        strand = (segment.source_stk_path, segment.target_stk_path)
        baseline_windows = baseline.windows_by_strand.get(strand)
        if baseline_windows is None:
            raise RuntimeError(
                "Selected segment {} Strand is absent from baseline TXT: {} to {}".format(
                    segment.segment_order,
                    segment.source_stk_path,
                    segment.target_stk_path,
                )
            )
        matching_window = next(
            (
                window
                for window in baseline_windows
                if _datetime_difference_s(window.start, segment.access_start)
                <= tolerance_s
                and _datetime_difference_s(window.stop, segment.access_stop)
                <= tolerance_s
            ),
            None,
        )
        if matching_window is None:
            raise RuntimeError(
                "Selected segment {} access {} -> {} is absent from baseline TXT "
                "for {!r}.".format(
                    segment.segment_order,
                    format_utcg(segment.access_start),
                    format_utcg(segment.access_stop),
                    segment.strand,
                )
            )


def read_selected_service_path(path: Path) -> List[ServiceSegment]:
    """Read and validate one service path selected by the first script."""
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError("Selected service path does not exist: {}".format(path))

    segments: List[ServiceSegment] = []
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError("Selected service path is empty: {}".format(path))

        required = {
            "Segment_Order",
            "Terminal_ID",
            "Satellite_ID",
            "Access_Start_UTCG",
            "Access_Stop_UTCG",
            "Selected_Service_Start_UTCG",
            "Selected_Service_Stop_UTCG",
            "Strand",
        }
        missing = sorted(required.difference(reader.fieldnames))
        if missing:
            raise ValueError(
                "Selected service path is missing columns: {}".format(
                    ", ".join(missing)
                )
            )

        for row_number, row in enumerate(reader, start=2):
            strand = _required_text(row, "Strand", row_number)
            source_path, target_path = split_strand(strand)
            try:
                segment_order = int(
                    _required_text(row, "Segment_Order", row_number)
                )
            except ValueError as exc:
                raise ValueError(
                    "Selected-path row {} has an invalid Segment_Order".format(
                        row_number
                    )
                ) from exc

            access_start = parse_utcg(
                _required_text(row, "Access_Start_UTCG", row_number)
            )
            access_stop = parse_utcg(
                _required_text(row, "Access_Stop_UTCG", row_number)
            )
            service_start = parse_utcg(
                _required_text(row, "Selected_Service_Start_UTCG", row_number)
            )
            service_stop = parse_utcg(
                _required_text(row, "Selected_Service_Stop_UTCG", row_number)
            )
            if access_stop < access_start:
                raise ValueError(
                    "Selected-path row {} access stops before it starts".format(
                        row_number
                    )
                )
            if service_stop < service_start:
                raise ValueError(
                    "Selected-path row {} stops before it starts".format(row_number)
                )
            if service_start < access_start or service_stop > access_stop:
                raise ValueError(
                    "Selected-path row {} service interval is outside its original "
                    "access interval".format(row_number)
                )

            satellite_id = _required_text(row, "Satellite_ID", row_number)
            terminal_id = _required_text(row, "Terminal_ID", row_number)
            if source_path.split("/")[0] != terminal_id:
                raise ValueError("Terminal_ID does not match Strand source at row {}".format(row_number))
            target_names = target_path.split("/")
            if satellite_id != target_names[0]:
                raise ValueError(
                    "Selected-path row {} names satellite {!r}, but its Strand target "
                    "is {!r}".format(row_number, satellite_id, target_path)
                )

            segments.append(
                ServiceSegment(
                    segment_order=segment_order,
                    terminal_id=_required_text(row, "Terminal_ID", row_number),
                    satellite_id=satellite_id,
                    access_start=access_start,
                    access_stop=access_stop,
                    service_start=service_start,
                    service_stop=service_stop,
                    source_stk_path=source_path,
                    target_stk_path=target_path,
                    strand=strand,
                    transition_type=(row.get("Transition_Type") or "").strip(),
                )
            )

    if not segments:
        raise ValueError("Selected service path contains no segments: {}".format(path))

    segments.sort(key=lambda item: item.segment_order)
    expected_orders = list(range(1, len(segments) + 1))
    actual_orders = [item.segment_order for item in segments]
    if actual_orders != expected_orders:
        raise ValueError(
            "Segment_Order must be consecutive from 1; got {}".format(actual_orders)
        )

    terminal_ids = {item.terminal_id for item in segments}
    if len(terminal_ids) != 1:
        raise ValueError(
            "One selected-path CSV must describe exactly one terminal; got {}".format(
                sorted(terminal_ids)
            )
        )
    return segments


# todo start: stk - validate selected service order without changing it
def validate_non_overlapping_service_order(
    segments: Sequence[ServiceSegment],
) -> List[ServiceSegment]:
    """Reject overlap or reversed order; never alter selector output times."""
    previous_stop: Optional[datetime] = None

    for segment in segments:
        if segment.service_stop <= segment.service_start:
            raise ValueError(
                "Segment {} for satellite {!r} has a non-positive service interval "
                "({} -> {}).".format(
                    segment.segment_order,
                    segment.satellite_id,
                    format_utcg(segment.service_start),
                    format_utcg(segment.service_stop),
                )
            )
        if previous_stop is not None and segment.service_start < previous_stop:
            raise ValueError(
                "Selected service segments overlap before segment {}: previous stop "
                "{}, current start {}. The second script will not modify selector "
                "times.".format(
                    segment.segment_order,
                    format_utcg(previous_stop),
                    format_utcg(segment.service_start),
                )
            )
        previous_stop = segment.service_stop

    return list(segments)
# todo end: stk - validate selected service order without changing it


def build_sample_times(
    start: datetime,
    stop: datetime,
    step_s: float,
) -> List[datetime]:
    """Create STK-style fixed-step samples on the half-open interval [start, stop)."""
    if not math.isfinite(step_s) or step_s <= 0.0:
        raise ValueError("step_s must be a finite value greater than zero")
    if step_s < 0.000001:
        raise ValueError("step_s must be at least one microsecond (datetime precision)")
    if stop < start:
        raise ValueError("stop must not be earlier than start")
    if stop == start:
        return [start]

    duration_s = (stop - start).total_seconds()
    times: List[datetime] = []
    index = 0
    while index * step_s < duration_s - 1e-9:
        sample = start + timedelta(seconds=index * step_s)
        if sample >= stop:
            break
        times.append(sample)
        index += 1
    return times


def build_path_sample_times(
    segments: Sequence[ServiceSegment],
    step_s: float,
) -> List[List[datetime]]:
    """Build samples without duplicating a handover boundary timestamp.

    Service intervals are treated as half-open at a contiguous handover.  The
    exact handover timestamp belongs to the new satellite, so one timestamp
    can never appear under two serving satellites in the output.
    """
    result: List[List[datetime]] = []
    for index, segment in enumerate(segments):
        times = build_sample_times(segment.service_start, segment.service_stop, step_s)
        if index + 1 < len(segments):
            next_segment = segments[index + 1]
            if next_segment.service_start == segment.service_stop:
                times = [value for value in times if value != segment.service_stop]
        if not times:
            raise ValueError(
                "Segment {} has no unique sample time after handover boundary "
                "deduplication.".format(segment.segment_order)
            )
        result.append(times)
    return result


def _flatten_com_array(value: object) -> List[object]:
    """Normalize scalar, flat, and one-column SAFEARRAY results from STK."""
    if isinstance(value, (str, bytes)):
        return [value]
    if not isinstance(value, (tuple, list)):
        return [value]

    result: List[object] = []
    for item in value:
        if isinstance(item, (tuple, list)):
            if len(item) == 1:
                result.append(item[0])
            else:
                result.extend(item)
        else:
            result.append(item)
    return result


def _resolve_object_by_name_path(scenario: object, path: str, get_best_interface):
    names = [part.strip() for part in path.strip("/").split("/") if part.strip()]
    if not names:
        raise ValueError("STK object path is empty")

    try:
        obj = get_best_interface(scenario.Children.Item(names[0]))
        for name in names[1:]:
            obj = get_best_interface(obj.Children.Item(name))
        return obj
    except Exception as exc:
        raise RuntimeError(
            "Cannot resolve STK object path {!r}. The selected-path CSV and the "
            "loaded STK scenario must contain the same object names.".format(path)
        ) from exc


def _data_set_values(
    result: object,
    element_name: str,
    element_index: Optional[int] = None,
) -> List[object]:
    """Read one STK provider column from either supported result shape."""
    try:
        data_set = result.DataSets.GetDataSetByName(element_name)
        return _flatten_com_array(data_set.GetValues())
    except Exception as data_set_error:
        if element_index is not None:
            try:
                return _flatten_com_array(result.GetArray(element_index))
            except Exception:
                pass
        raise RuntimeError(
            "STK Link Information did not return element {!r}".format(element_name)
        ) from data_set_error


@dataclass(frozen=True)
class ConfiguredLink:
    satellite_id: str
    satellite_sensor: object
    receiver: object
    receiver_path: str


class NoDirectAccessSamplesError(RuntimeError):
    """STK computed access successfully but none of the requested times qualify."""


class ActiveStkSession:
    """Use the currently open STK scenario without closing or saving it."""

    def __init__(self) -> None:
        self.app = None
        self.root = None
        self.scenario = None
        self.get_best_interface = None
        self.stk_objects = None
        self._saved_units: Dict[str, str] = {}
        self._created_children: List[object] = []
        self._saved_access_settings: List[tuple] = []

    def __enter__(self) -> "ActiveStkSession":
        try:
            from comtypes.client import GetActiveObject, GetBestInterface
        except ImportError as exc:
            raise RuntimeError(
                "STK Python COM libraries are unavailable. Run this script with "
                "the platform's Python environment on a computer with STK 11."
            ) from exc

        self.get_best_interface = GetBestInterface
        try:
            self.app = GetActiveObject("STK11.Application")
            self.root = self.app.Personality2
            current_scenario = self.root.CurrentScenario
            if current_scenario is None:
                raise RuntimeError("STK 11 is open, but no scenario is loaded.")
            self.scenario = GetBestInterface(current_scenario)
            from comtypes.gen import STKObjects
            self.stk_objects = STKObjects

            unit_preferences = self.root.UnitPreferences
            for dimension, required_unit in STK_UNIT_SETTINGS:
                self._saved_units[dimension] = str(
                    unit_preferences.GetCurrentUnitAbbrv(dimension)
                )
                unit_preferences.SetCurrentUnit(dimension, required_unit)
            return self
        except OSError as exc:
            self.close()
            raise RuntimeError(
                "Cannot connect to an active STK 11 instance. Open exactly one STK "
                "11 application and load the prepared scenario first. Original "
                "error: {}".format(exc)
            ) from exc
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        cleanup_errors: List[str] = []
        for advanced, fixed, maximum, minimum in reversed(self._saved_access_settings):
            try:
                advanced.UseFixedTimeStep = False
                advanced.MaxTimeStep = maximum
                advanced.MinTimeStep = minimum
                advanced.UseFixedTimeStep = fixed
            except Exception as exc:
                cleanup_errors.append("cannot restore access search settings: {}".format(exc))
        self._saved_access_settings.clear()
        for child in reversed(self._created_children):
            try:
                self.get_best_interface(child).Unload()
            except Exception as exc:
                cleanup_errors.append(
                    "cannot remove temporary object {!r}: {}".format(
                        getattr(child, "InstanceName", "<unknown>"),
                        exc,
                    )
                )
        self._created_children.clear()

        if self.root is not None and self._saved_units:
            unit_preferences = self.root.UnitPreferences
            for dimension, original_unit in self._saved_units.items():
                try:
                    unit_preferences.SetCurrentUnit(dimension, original_unit)
                except Exception as exc:
                    cleanup_errors.append("cannot restore STK unit {}: {}".format(dimension, exc))
        self._saved_units.clear()

        self.scenario = None
        self.root = None
        self.app = None
        if cleanup_errors:
            raise RuntimeError("; ".join(cleanup_errors))

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        try:
            self.close()
        except Exception as cleanup_error:
            if exc_type is None:
                raise
            print(
                "WARNING: active STK cleanup also failed: {}".format(cleanup_error),
                file=sys.stderr,
            )

    def _epsec(self, value: str) -> float:
        return float(self.root.ConversionUtility.ConvertDate("UTCG", "EpSec", value))

    def _compute_access(self, source: object, target: object) -> object:
        access = self.get_best_interface(source.GetAccessToObject(target))
        advanced = self.get_best_interface(access.Advanced)
        saved = (advanced, advanced.UseFixedTimeStep,
                 advanced.MaxTimeStep, advanced.MinTimeStep)
        self._saved_access_settings.append(saved)
        advanced.UseFixedTimeStep = False
        advanced.MinTimeStep = min(float(saved[3]), 0.01, ACCESS_SEARCH_MAX_STEP_S)
        advanced.MaxTimeStep = ACCESS_SEARCH_MAX_STEP_S
        access.ComputeAccess()
        return access

    def validate_active_scenario_objects(
        self,
        baseline: BaselineAccessReport,
        segments: Sequence[ServiceSegment],
    ) -> None:
        """Check required object identities without comparing access times."""
        try:
            chain = self.get_best_interface(
                self.scenario.Children.Item(baseline.chain_name)
            )
        except Exception as exc:
            raise RuntimeError(
                "Active STK scenario does not contain baseline Chain {!r}.".format(
                    baseline.chain_name
                )
            ) from exc
        if str(chain.ClassName).casefold() != "chain":
            raise RuntimeError(
                "Baseline object {!r} is a {}, not a Chain.".format(
                    baseline.chain_name,
                    chain.ClassName,
                )
            )

        required_paths = {
            object_path
            for segment in segments
            for object_path in (
                segment.source_stk_path,
                segment.target_stk_path,
            )
        }
        for object_path in sorted(required_paths):
            sensor = _resolve_object_by_name_path(
                self.scenario,
                object_path,
                self.get_best_interface,
            )
            if str(sensor.ClassName).casefold() != "sensor":
                raise RuntimeError(
                    "Selected path {!r} resolves to a {}, not a Sensor.".format(
                        object_path,
                        sensor.ClassName,
                    )
                )

    def filter_sample_times_to_direct_access(
        self,
        source_sensor: object,
        target_sensor: object,
        segment: ServiceSegment,
        sample_times: Sequence[datetime],
    ) -> List[datetime]:
        """Keep only requested timestamps for which active STK has direct access."""
        if MISSING_SAMPLE_POLICY not in ("skip", "error"):
            raise ValueError("MISSING_SAMPLE_POLICY must be 'skip' or 'error'")
        access = self._compute_access(source_sensor, target_sensor)
        interval_collection = access.ComputedAccessIntervalTimes
        intervals: List[Tuple[float, float]] = []
        for index in range(interval_collection.Count):
            start, stop = interval_collection.GetInterval(index)
            intervals.append((self._epsec(str(start)), self._epsec(str(stop))))

        retained: List[datetime] = []
        dropped: List[datetime] = []
        for sample_time in sample_times:
            sample_s = self._epsec(format_utcg(sample_time))
            if any(start_s <= sample_s <= stop_s for start_s, stop_s in intervals):
                retained.append(sample_time)
            else:
                dropped.append(sample_time)

        if not retained:
            raise NoDirectAccessSamplesError(
                "Active STK has no direct-access sample time for segment {} "
                "({!r}).".format(segment.segment_order, segment.strand)
            )
        if dropped:
            if MISSING_SAMPLE_POLICY == "error":
                raise RuntimeError("Missing {} direct-access samples for segment {} (policy=error)".format(
                    len(dropped), segment.segment_order))
            preview = ", ".join(format_utcg(value) for value in dropped[:5])
            print(
                "WARNING: skipped {} requested sample(s) outside active STK "
                "direct access for segment {}: {}{}".format(
                    len(dropped),
                    segment.segment_order,
                    preview,
                    " ..." if len(dropped) > 5 else "",
                ),
                file=sys.stderr,
            )
        return retained

    # todo start: stk - create temporary communication objects only
    def _create_temporary_child(
        self,
        parent: object,
        object_type: object,
        name: str,
        expected_class_name: str,
    ) -> object:
        try:
            parent.Children.Item(name)
        except Exception:
            pass
        else:
            raise RuntimeError(
                "Refusing to modify existing STK child {!r} under {!r}.".format(
                    name,
                    str(parent.InstanceName),
                )
            )

        child = parent.Children.New(object_type, name)
        self._created_children.append(child)
        child = self.get_best_interface(child)
        actual_class_name = str(child.ClassName)
        if actual_class_name.lower() != expected_class_name.lower():
            raise RuntimeError(
                "Temporary STK child {!r} under {!r} is a {} rather than a {}.".format(
                    name,
                    str(parent.InstanceName),
                    actual_class_name,
                    expected_class_name,
                )
            )
        return child

    def _configure_transmitter(
        self,
        source_sensor: object,
        initial_frequency_hz: float,
        name: str,
    ) -> object:
        transmitter = self._create_temporary_child(
            source_sensor,
            self.stk_objects.eTransmitter,
            name,
            "Transmitter",
        )
        transmitter.SetModel("Simple Transmitter Model")
        self.set_transmitter_frequency(transmitter, initial_frequency_hz)
        return transmitter

    def set_transmitter_frequency(
        self,
        transmitter: object,
        frequency_hz: float,
    ) -> None:
        if not math.isfinite(frequency_hz) or frequency_hz <= 0.0:
            raise ValueError("frequency_hz must be finite and greater than zero")
        model = self.get_best_interface(transmitter.Model)
        model.Frequency = frequency_hz / 1_000_000_000.0

    def _configure_receiver(self, satellite_sensor: object, name: str) -> object:
        receiver = self._create_temporary_child(
            satellite_sensor,
            self.stk_objects.eReceiver,
            name,
            "Receiver",
        )
        receiver.SetModel("Simple Receiver Model")
        model = self.get_best_interface(receiver.Model)
        model.AutoTrackFrequency = True
        return receiver

    def configure_link_objects(
        self,
        segments: Sequence[ServiceSegment],
        initial_frequency_hz: float,
    ) -> Tuple[object, object, Dict[str, ConfiguredLink]]:
        if not math.isfinite(initial_frequency_hz) or initial_frequency_hz <= 0.0:
            raise ValueError(
                "initial_frequency_hz must be finite and greater than zero"
            )

        source_paths = {segment.source_stk_path for segment in segments}
        if len(source_paths) != 1:
            raise ValueError(
                "One selected service path must use one terminal sensor; got {}".format(
                    sorted(source_paths)
                )
            )

        source_path = next(iter(source_paths))
        source_sensor = _resolve_object_by_name_path(
            self.scenario,
            source_path,
            self.get_best_interface,
        )
        run_token = uuid.uuid4().hex[:12]
        transmitter_name = "{}_{}".format(TEMP_TRANSMITTER_PREFIX, run_token)
        receiver_name = "{}_{}".format(TEMP_RECEIVER_PREFIX, run_token)
        transmitter = self._configure_transmitter(
            source_sensor,
            initial_frequency_hz,
            transmitter_name,
        )

        configured: Dict[str, ConfiguredLink] = {}
        for segment in segments:
            if segment.target_stk_path in configured:
                continue
            satellite_sensor = _resolve_object_by_name_path(
                self.scenario,
                segment.target_stk_path,
                self.get_best_interface,
            )
            receiver = self._configure_receiver(satellite_sensor, receiver_name)
            configured[segment.target_stk_path] = ConfiguredLink(
                satellite_id=segment.satellite_id,
                satellite_sensor=satellite_sensor,
                receiver=receiver,
                receiver_path="{}/{}".format(
                    segment.target_stk_path,
                    receiver_name,
                ),
            )

        return source_sensor, transmitter, configured
    # todo end: stk - create temporary communication objects only

    # todo start: stk - read native Link Information for one serving satellite
    def sample_link_segment(
        self,
        transmitter: object,
        configured_link: ConfiguredLink,
        segment: ServiceSegment,
        sample_times: Sequence[datetime],
    ) -> List[Optional[Tuple[str, float, float, float]]]:
        access = self._compute_access(transmitter, configured_link.receiver)

        providers = access.DataProviders.QueryInterface(
            self.stk_objects.IAgDataProviderCollection
        )
        link_information = self.get_best_interface(providers.Item("Link Information"))
        requested_times = [format_utcg(value) for value in sample_times]
        elements = [
            "Time",
            "Range",
            "Rcvd. Frequency",
            "Freq. Doppler Shift",
        ]
        result = link_information.ExecSingleElementsArray(
            requested_times,
            elements,
        )
        returned_times = _data_set_values(result, "Time", 0)
        ranges = _data_set_values(result, "Range", 1)
        received_frequencies = _data_set_values(result, "Rcvd. Frequency", 2)
        doppler_shifts = _data_set_values(result, "Freq. Doppler Shift", 3)

        expected_count = len(requested_times)
        actual_counts = (
            len(returned_times),
            len(ranges),
            len(received_frequencies),
            len(doppler_shifts),
        )
        if actual_counts != (
            expected_count,
            expected_count,
            expected_count,
            expected_count,
        ):
            raise RuntimeError(
                "STK returned inconsistent Link Information sample counts for "
                "segment {}: expected {}, got Time/Range/RcvdFrequency/Doppler "
                "{}".format(
                    segment.segment_order,
                    expected_count,
                    actual_counts,
                )
            )

        return [
            None if any(values[index] is None for values in
                        (returned_times, ranges, received_frequencies, doppler_shifts)) else (
                str(returned_times[index]),
                float(ranges[index]),
                float(received_frequencies[index]),
                float(doppler_shifts[index]),
            )
            for index in range(expected_count)
        ]
    # todo end: stk - read native Link Information for one serving satellite

    # todo start: stk - read native AER distance for delay calculation
    def sample_aer_segment(
        self,
        source_sensor: object,
        configured_link: ConfiguredLink,
        segment: ServiceSegment,
        sample_times: Sequence[datetime],
    ) -> List[Optional[Tuple[str, float, float, float]]]:
        access = self._compute_access(source_sensor, configured_link.satellite_sensor)

        providers = access.DataProviders.QueryInterface(
            self.stk_objects.IAgDataProviderCollection
        )
        aer_group = providers.Item("AER Data").QueryInterface(
            self.stk_objects.IAgDataProviderGroup
        )
        aer_provider = aer_group.Group.Item("Default").QueryInterface(
            self.stk_objects.IAgDataPrvTimeVar
        )
        requested_times = [format_utcg(value) for value in sample_times]
        elements = ["Time", "Azimuth", "Elevation", "Range"]
        result = aer_provider.ExecSingleElementsArray(requested_times, elements)
        returned_times = _data_set_values(result, "Time", 0)
        azimuths = _data_set_values(result, "Azimuth", 1)
        elevations = _data_set_values(result, "Elevation", 2)
        ranges = _data_set_values(result, "Range", 3)

        expected_count = len(requested_times)
        actual_counts = (
            len(returned_times),
            len(azimuths),
            len(elevations),
            len(ranges),
        )
        if actual_counts != (
            expected_count,
            expected_count,
            expected_count,
            expected_count,
        ):
            raise RuntimeError(
                "STK returned inconsistent AER sample counts for segment {}: "
                "expected {}, got Time/Azimuth/Elevation/Range {}".format(
                    segment.segment_order,
                    expected_count,
                    actual_counts,
                )
            )

        return [
            None if any(values[index] is None for values in
                        (returned_times, azimuths, elevations, ranges)) else (
                str(returned_times[index]),
                float(azimuths[index]),
                float(elevations[index]),
                float(ranges[index]),
            )
            for index in range(expected_count)
        ]
    # todo end: stk - read native AER distance for delay calculation


def _sample_role(sample_time: datetime, segment: ServiceSegment) -> str:
    if sample_time == segment.service_start and sample_time == segment.service_stop:
        return "segment_start_stop"
    if sample_time == segment.service_start:
        return "segment_start"
    if sample_time == segment.service_stop:
        return "segment_stop"
    return "interior"


def _build_dual_frequency_sample_row(
    series_type: str,
    segment: ServiceSegment,
    sampled_interval: ServiceSegment,
    sample_time: datetime,
    uplink_stk_row: Tuple[str, float, float, float],
    downlink_stk_row: Tuple[str, float, float, float],
    aer_stk_row: Tuple[str, float, float, float],
    uplink_frequency_hz: float,
    downlink_frequency_hz: float,
    transmitter_path: str,
    receiver_path: str,
    scenario_name: str,
    baseline_report_file: Path,
    selected_path_file: Path,
) -> Dict[str, object]:
    (
        uplink_time_utcg,
        uplink_range_m,
        uplink_received_frequency_ghz,
        uplink_doppler_ghz,
    ) = uplink_stk_row
    (
        downlink_time_utcg,
        downlink_range_m,
        downlink_received_frequency_ghz,
        downlink_doppler_ghz,
    ) = downlink_stk_row
    (
        aer_time_utcg,
        aer_azimuth_deg,
        aer_elevation_deg,
        aer_range_m,
    ) = aer_stk_row
    numeric_values = (
        uplink_range_m, downlink_range_m, aer_range_m,
        uplink_received_frequency_ghz, downlink_received_frequency_ghz,
        uplink_doppler_ghz, downlink_doppler_ghz, aer_azimuth_deg, aer_elevation_deg,
    )
    if not all(math.isfinite(value) for value in numeric_values):
        raise RuntimeError("STK returned non-finite link/AER data")
    if min(uplink_range_m, downlink_range_m, aer_range_m) < 0:
        raise RuntimeError("STK returned a negative range")
    for returned_time in (uplink_time_utcg, downlink_time_utcg, aer_time_utcg):
        if abs((parse_utcg(returned_time) - sample_time).total_seconds()) > 0.000001:
            raise RuntimeError("STK returned a timestamp different from the requested sample time")
    # Each timestamp has already been compared with the requested instant.
    # Formatting differences such as .000 and .000000 are not time differences.
    if abs(uplink_range_m - downlink_range_m) > 0.001:
        raise RuntimeError(
            "STK returned different ranges for the same link and time at "
            "30 GHz and 20 GHz"
        )

    uplink_doppler_hz = uplink_doppler_ghz * 1_000_000_000.0
    downlink_doppler_hz = downlink_doppler_ghz * 1_000_000_000.0
    propagation_delay_s = aer_range_m / SPEED_OF_LIGHT_MPS
    return {
        "Series_Type": series_type,
        "Segment_Order": segment.segment_order,
        "Terminal_ID": segment.terminal_id,
        "Satellite_ID": segment.satellite_id,
        "Transition_Type": segment.transition_type,
        "Sample_Role": _sample_role(sample_time, sampled_interval),
        "Time_UTCG": uplink_time_utcg,
        "Access_Start_UTCG": format_utcg(segment.access_start),
        "Access_Stop_UTCG": format_utcg(segment.access_stop),
        "Selected_Service_Start_UTCG": format_utcg(segment.service_start),
        "Selected_Service_Stop_UTCG": format_utcg(segment.service_stop),
        "Sampled_Window_Start_UTCG": format_utcg(sampled_interval.service_start),
        "Sampled_Window_Stop_UTCG": format_utcg(sampled_interval.service_stop),
        "Range_m": round(aer_range_m, 6),
        "Link_Range_m": round(uplink_range_m, 6),
        "AER_Azimuth_deg": round(aer_azimuth_deg, 9),
        "AER_Elevation_deg": round(aer_elevation_deg, 9),
        "AER_Range_km": round(aer_range_m / 1000.0, 9),
        "AER_Range_m": round(aer_range_m, 6),
        "AER_vs_Link_Range_Difference_m": round(
            aer_range_m - uplink_range_m,
            6,
        ),
        "One_Way_Propagation_Delay_s": round(propagation_delay_s, 12),
        "One_Way_Propagation_Delay_ms": round(propagation_delay_s * 1000.0, 9),
        "Speed_Of_Light_mps": SPEED_OF_LIGHT_MPS,
        "Uplink_Carrier_Hz": uplink_frequency_hz,
        "Uplink_Received_Frequency_GHz": round(
            uplink_received_frequency_ghz,
            12,
        ),
        "Uplink_Doppler_GHz": round(uplink_doppler_ghz, 15),
        "Uplink_Doppler_Hz": round(uplink_doppler_hz, 9),
        "Uplink_Doppler_kHz": round(uplink_doppler_hz / 1000.0, 9),
        "Downlink_Carrier_Hz": downlink_frequency_hz,
        "Downlink_Received_Frequency_GHz": round(
            downlink_received_frequency_ghz,
            12,
        ),
        "Downlink_Doppler_GHz": round(downlink_doppler_ghz, 15),
        "Downlink_Doppler_Hz": round(downlink_doppler_hz, 9),
        "Downlink_Doppler_kHz": round(downlink_doppler_hz / 1000.0, 9),
        "Calculation_Method": "same_link_frequency_switch_{:g}GHz_then_{:g}GHz".format(
            uplink_frequency_hz / 1e9, downlink_frequency_hz / 1e9),
        "Source_STK_Path": segment.source_stk_path,
        "Target_STK_Path": segment.target_stk_path,
        "Transmitter_STK_Path": transmitter_path,
        "Receiver_STK_Path": receiver_path,
        "Strand": segment.strand,
        "STK_Data_Provider": "Link Information",
        "STK_Distance_Data_Provider": "AER Data/Default",
        "STK_Scenario": scenario_name,
        "STK_Session_Mode": "currently_open_active_scenario",
        "Baseline_Access_Report": relative_output_path(baseline_report_file),
        "Selected_Path_File": relative_output_path(selected_path_file),
    }


def validate_calculation_settings(step_s, uplink_frequency_hz, downlink_frequency_hz):
    for name, value in (("step_s", step_s), ("uplink_frequency_hz", uplink_frequency_hz),
                        ("downlink_frequency_hz", downlink_frequency_hz),
                        ("ACCESS_SEARCH_MAX_STEP_S", ACCESS_SEARCH_MAX_STEP_S)):
        if not math.isfinite(value) or value <= 0:
            raise ValueError("{} must be finite and positive".format(name))
    if step_s < 0.000001:
        raise ValueError("step_s must be at least one microsecond")
    if MISSING_SAMPLE_POLICY not in ("skip", "error"):
        raise ValueError("MISSING_SAMPLE_POLICY must be 'skip' or 'error'")


def _retain_complete_samples(times, uplink, downlink, aer, allow_missing):
    """Keep positional alignment across all providers; never fill absent data."""
    if not (len(times) == len(uplink) == len(downlink) == len(aer)):
        raise RuntimeError("30 GHz, 20 GHz, and AER returned different sample counts")
    retained = ([], [], [], [])
    missing = 0
    for time, up, down, distance in zip(times, uplink, downlink, aer):
        for row in (up, down, distance):
            if row is not None:
                if not all(math.isfinite(value) for value in row[1:]):
                    raise RuntimeError("STK returned non-finite link/AER data")
                if abs((parse_utcg(row[0]) - time).total_seconds()) > 0.000001:
                    raise RuntimeError("STK returned a timestamp different from the requested sample time")
        if any(row is None for row in (up, down, distance)):
            missing += 1
            continue
        for values, value in zip(retained, (time, up, down, distance)):
            values.append(value)
    if missing:
        if not allow_missing:
            raise RuntimeError("Missing {} provider samples (policy=error)".format(missing))
        print("WARNING: skipped {} empty provider samples; missing timestamps are recorded in access_summary.csv".format(
            missing), file=sys.stderr)
    return retained


def read_selected_launch_time(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    values = [(row.get("Launch_Time_UTCG") or "").strip() for row in rows]
    if not any(values):
        return ""
    if not all(values):
        raise ValueError("Launch_Time_UTCG must be present in every selected-path row")
    times = {parse_utcg(value) for value in values}
    if len(times) != 1:
        raise ValueError("Selected path contains conflicting launch times")
    return format_utcg(next(iter(times)))


def calculate_path_samples(
    baseline_report_file: Path,
    selected_path_file: Path,
    step_s: float,
    uplink_frequency_hz: float,
    downlink_frequency_hz: float,
) -> Tuple[
    List[Dict[str, object]],
    List[Dict[str, object]],
    List[Dict[str, object]],
]:
    validate_calculation_settings(step_s, uplink_frequency_hz, downlink_frequency_hz)
    # todo start: stk - validate selector output without changing its times
    segments = validate_non_overlapping_service_order(
        read_selected_service_path(selected_path_file)
    )
    launch_time = read_selected_launch_time(selected_path_file)
    if launch_time and segments[0].service_start < parse_utcg(launch_time):
        raise ValueError("Selected service starts before Launch_Time_UTCG")
    baseline = read_baseline_access_report(baseline_report_file)
    validate_selected_path_against_baseline(segments, baseline)
    sample_times_by_segment = build_path_sample_times(segments, step_s)
    # todo end: stk - validate selector output without changing its times
    stitched_sample_rows: List[Dict[str, object]] = []
    selected_satellite_sample_rows: List[Dict[str, object]] = []
    summary_rows: List[Dict[str, object]] = []

    with ActiveStkSession() as stk:
        scenario_name = str(stk.scenario.InstanceName)
        # Check names/classes only. Repeated STK exports can split or merge the
        # same visibility coverage, so live access windows are not compared.
        stk.validate_active_scenario_objects(baseline, segments)
        source_sensor, transmitter, configured = stk.configure_link_objects(
            segments,
            uplink_frequency_hz,
        )
        transmitter_path = "{}/{}".format(
            segments[0].source_stk_path,
            transmitter.InstanceName,
        )

        for segment, sample_times in zip(segments, sample_times_by_segment):
            requested_times = list(sample_times)
            requested_count = len(sample_times)
            configured_link = configured[segment.target_stk_path]
            try:
                sample_times = stk.filter_sample_times_to_direct_access(
                    source_sensor, configured_link.satellite_sensor, segment, sample_times)
            except NoDirectAccessSamplesError:
                if MISSING_SAMPLE_POLICY != "skip":
                    raise
                print("WARNING: no service samples for {} (segment {}); recording missing times and continuing".format(
                    segment.satellite_id, segment.segment_order), file=sys.stderr)
                sample_times = []
            uplink_stk_rows, downlink_stk_rows, aer_stk_rows = [], [], []
            if sample_times:
                stk.set_transmitter_frequency(transmitter, uplink_frequency_hz)
                uplink_stk_rows = stk.sample_link_segment(transmitter, configured_link, segment, sample_times)
                stk.set_transmitter_frequency(transmitter, downlink_frequency_hz)
                downlink_stk_rows = stk.sample_link_segment(transmitter, configured_link, segment, sample_times)
                aer_stk_rows = stk.sample_aer_segment(source_sensor, configured_link, segment, sample_times)
            sample_times, uplink_stk_rows, downlink_stk_rows, aer_stk_rows = _retain_complete_samples(
                sample_times, uplink_stk_rows, downlink_stk_rows, aer_stk_rows,
                allow_missing=MISSING_SAMPLE_POLICY == "skip")
            segment_rows: List[Dict[str, object]] = []

            for sample_time, uplink_stk_row, downlink_stk_row, aer_stk_row in zip(
                sample_times,
                uplink_stk_rows,
                downlink_stk_rows,
                aer_stk_rows,
            ):
                row = _build_dual_frequency_sample_row(
                    series_type="stitched_service_path",
                    segment=segment,
                    sampled_interval=segment,
                    sample_time=sample_time,
                    uplink_stk_row=uplink_stk_row,
                    downlink_stk_row=downlink_stk_row,
                    aer_stk_row=aer_stk_row,
                    uplink_frequency_hz=uplink_frequency_hz,
                    downlink_frequency_hz=downlink_frequency_hz,
                    transmitter_path=transmitter_path,
                    receiver_path=configured_link.receiver_path,
                    scenario_name=scenario_name,
                    baseline_report_file=baseline_report_file,
                    selected_path_file=selected_path_file,
                )
                segment_rows.append(row)
                row["Sample_Step_s"] = step_s
                stitched_sample_rows.append(row)

            summary_rows.append(
                {
                    "Segment_Order": segment.segment_order,
                    "Terminal_ID": segment.terminal_id,
                    "Satellite_ID": segment.satellite_id,
                    "Transition_Type": segment.transition_type,
                    "Access_Start_UTCG": format_utcg(segment.access_start),
                    "Access_Stop_UTCG": format_utcg(segment.access_stop),
                    "Service_Start_UTCG": format_utcg(segment.service_start),
                    "Service_Stop_UTCG": format_utcg(segment.service_stop),
                    "Service_Duration_s": round(segment.duration_s, 6),
                    "Sample_Count": len(segment_rows),
                    "Requested_Sample_Count": requested_count,
                    "Dropped_Sample_Count": requested_count - len(segment_rows),
                    "Coverage_Status": ("missing" if not segment_rows else
                                        "complete" if requested_count == len(segment_rows) else "partial"),
                    "Sample_Step_s": step_s,
                    "First_Recorded_UTCG": format_utcg(sample_times[0]) if sample_times else "",
                    "Last_Recorded_UTCG": format_utcg(sample_times[-1]) if sample_times else "",
                    "Dropped_Sample_Times_UTCG": "; ".join(
                        format_utcg(value) for value in requested_times
                        if value not in set(sample_times)
                    ),
                    "Source_STK_Path": segment.source_stk_path,
                    "Target_STK_Path": segment.target_stk_path,
                    "Transmitter_STK_Path": transmitter_path,
                    "Receiver_STK_Path": configured_link.receiver_path,
                    "STK_Scenario": scenario_name,
                    "STK_Session_Mode": "currently_open_active_scenario",
                    "Baseline_Access_Report": relative_output_path(baseline_report_file),
                    "Selected_Path_File": relative_output_path(selected_path_file),
                }
            )

        # todo start: stk - full Doppler series for every satellite in best path
        sampled_access_windows = set()
        selected_targets = {}
        for selected_segment in segments:
            selected_targets.setdefault(selected_segment.target_stk_path, selected_segment)
        full_segments = [
            replace(template, access_start=window.start, access_stop=window.stop)
            for target, template in selected_targets.items()
            for window in baseline.windows_by_strand[(template.source_stk_path, target)]
        ]
        full_counts = {target: {"windows": 0, "requested": 0, "returned": 0,
                               "missing_windows": [], "partial_windows": []}
                       for target in selected_targets}
        for segment in full_segments:
            access_window_key = (
                segment.target_stk_path,
                segment.access_start,
                segment.access_stop,
            )
            if access_window_key in sampled_access_windows:
                continue
            sampled_access_windows.add(access_window_key)

            access_interval = replace(
                segment,
                service_start=segment.access_start,
                service_stop=segment.access_stop,
            )
            access_sample_times = build_sample_times(
                segment.access_start,
                segment.access_stop,
                step_s,
            )
            counts = full_counts[segment.target_stk_path]
            counts["windows"] += 1
            counts["requested"] += len(access_sample_times)
            requested_reference_times = list(access_sample_times)
            configured_link = configured[segment.target_stk_path]
            participates_in_service = any(
                selected.source_stk_path == segment.source_stk_path
                and selected.target_stk_path == segment.target_stk_path
                and selected.service_start < segment.access_stop
                and selected.service_stop > segment.access_start
                for selected in segments
            )
            try:
                access_sample_times = stk.filter_sample_times_to_direct_access(
                    source_sensor,
                    configured_link.satellite_sensor,
                    access_interval,
                    access_sample_times,
                )
            except NoDirectAccessSamplesError:
                if participates_in_service and MISSING_SAMPLE_POLICY != "skip":
                    raise
                missing = {
                    "start_utcg": format_utcg(segment.access_start),
                    "stop_utcg": format_utcg(segment.access_stop),
                    "requested_samples": len(access_sample_times),
                    "reason": "no_direct_access_samples",
                }
                counts["missing_windows"].append(missing)
                print("WARNING: skipped reference window for {}: {} to {}; {} missing samples".format(
                    segment.satellite_id, missing["start_utcg"], missing["stop_utcg"],
                    missing["requested_samples"]), file=sys.stderr)
                continue
            stk.set_transmitter_frequency(transmitter, uplink_frequency_hz)
            uplink_stk_rows = stk.sample_link_segment(
                transmitter,
                configured_link,
                access_interval,
                access_sample_times,
            )
            stk.set_transmitter_frequency(transmitter, downlink_frequency_hz)
            downlink_stk_rows = stk.sample_link_segment(
                transmitter,
                configured_link,
                access_interval,
                access_sample_times,
            )
            aer_stk_rows = stk.sample_aer_segment(
                source_sensor,
                configured_link,
                access_interval,
                access_sample_times,
            )
            access_sample_times, uplink_stk_rows, downlink_stk_rows, aer_stk_rows = _retain_complete_samples(
                access_sample_times, uplink_stk_rows, downlink_stk_rows, aer_stk_rows,
                allow_missing=not participates_in_service or MISSING_SAMPLE_POLICY == "skip")
            counts["returned"] += len(access_sample_times)
            retained_set = set(access_sample_times)
            missing_reference_times = [time for time in requested_reference_times if time not in retained_set]
            if not access_sample_times:
                counts["missing_windows"].append({
                    "start_utcg": format_utcg(segment.access_start),
                    "stop_utcg": format_utcg(segment.access_stop),
                    "requested_samples": len(requested_reference_times),
                    "reason": "no_complete_provider_samples",
                })
            elif missing_reference_times:
                counts["partial_windows"].append({
                    "start_utcg": format_utcg(segment.access_start),
                    "stop_utcg": format_utcg(segment.access_stop),
                    "missing_times_utcg": [format_utcg(time) for time in missing_reference_times],
                })
            for sample_time, uplink_stk_row, downlink_stk_row, aer_stk_row in zip(
                access_sample_times,
                uplink_stk_rows,
                downlink_stk_rows,
                aer_stk_rows,
            ):
                selected_satellite_sample_rows.append(
                    _build_dual_frequency_sample_row(
                        series_type="selected_satellite_full_access",
                        segment=segment,
                        sampled_interval=access_interval,
                        sample_time=sample_time,
                        uplink_stk_row=uplink_stk_row,
                        downlink_stk_row=downlink_stk_row,
                        aer_stk_row=aer_stk_row,
                        uplink_frequency_hz=uplink_frequency_hz,
                        downlink_frequency_hz=downlink_frequency_hz,
                        transmitter_path=transmitter_path,
                        receiver_path=configured_link.receiver_path,
                        scenario_name=scenario_name,
                        baseline_report_file=baseline_report_file,
                        selected_path_file=selected_path_file,
                    )
                )
                # Reference windows are not assignments to a selected service segment.
                selected_satellite_sample_rows[-1].update({
                    "Segment_Order": "", "Transition_Type": "reference_access",
                    "Selected_Service_Start_UTCG": "", "Selected_Service_Stop_UTCG": "",
                })
        # todo end: stk - full Doppler series for every satellite in best path

        # Aggregate reference-window coverage once per target, not per service
        # segment, so repeated visits to a satellite do not duplicate totals.
        reported_targets = set()
        for row in summary_rows:
            target = row["Target_STK_Path"]
            counts = full_counts[target]
            values = {
                "Full_Access_Window_Count": counts["windows"],
                "Full_Access_Requested_Sample_Count": counts["requested"],
                "Full_Access_Sample_Count": counts["returned"],
                "Full_Access_Dropped_Sample_Count": counts["requested"] - counts["returned"],
                "Full_Access_Skipped_Window_Count": len(counts["missing_windows"]),
                "Full_Access_Skipped_Windows_JSON": json.dumps(counts["missing_windows"], ensure_ascii=False),
                "Full_Access_Partial_Windows_JSON": json.dumps(counts["partial_windows"], ensure_ascii=False),
            }
            row.update({key: value if target not in reported_targets else ""
                        for key, value in values.items()})
            reported_targets.add(target)

    for row in selected_satellite_sample_rows:
        row["Sample_Step_s"] = step_s
    for row in stitched_sample_rows + selected_satellite_sample_rows + summary_rows:
        row["Launch_Time_UTCG"] = launch_time
    return stitched_sample_rows, selected_satellite_sample_rows, summary_rows


def _write_csv_atomic(path: Path, rows: Sequence[Dict[str, object]], fieldnames=None) -> None:
    if not rows and not fieldnames:
        raise ValueError("Refusing to write a CSV with no rows: {}".format(path))
    path.parent.mkdir(parents=True, exist_ok=True)

    file_descriptor, temporary_name = tempfile.mkstemp(
        prefix="{}-".format(path.stem),
        suffix=".tmp",
        dir=str(path.parent),
    )
    try:
        with os.fdopen(
            file_descriptor,
            "w",
            newline="",
            encoding="utf-8-sig",
        ) as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames if fieldnames is not None else list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        raise


# todo start: stk - persist native STK report data for traceability
def build_raw_report_rows(
    sample_rows: Sequence[Dict[str, object]],
) -> Tuple[
    List[Dict[str, object]],
    List[Dict[str, object]],
    List[Dict[str, object]],
]:
    uplink_rows: List[Dict[str, object]] = []
    downlink_rows: List[Dict[str, object]] = []
    aer_rows: List[Dict[str, object]] = []

    for row in sample_rows:
        common = {
            "Series_Type": row["Series_Type"],
            "Segment_Order": row["Segment_Order"],
            "Terminal_ID": row["Terminal_ID"],
            "Satellite_ID": row["Satellite_ID"],
            "Time_UTCG": row["Time_UTCG"],
            "Source_STK_Path": row["Source_STK_Path"],
            "Target_STK_Path": row["Target_STK_Path"],
            "Transmitter_STK_Path": row["Transmitter_STK_Path"],
            "Receiver_STK_Path": row["Receiver_STK_Path"],
            "STK_Scenario": row["STK_Scenario"],
        }
        uplink_rows.append(
            {
                **common,
                "Carrier_Frequency_Hz": row["Uplink_Carrier_Hz"],
                "Range_m": row["Link_Range_m"],
                "Received_Frequency_GHz": row["Uplink_Received_Frequency_GHz"],
                "Doppler_GHz": row["Uplink_Doppler_GHz"],
                "Doppler_Hz": row["Uplink_Doppler_Hz"],
                "Doppler_kHz": row["Uplink_Doppler_kHz"],
                "STK_Data_Provider": "Link Information",
            }
        )
        downlink_rows.append(
            {
                **common,
                "Carrier_Frequency_Hz": row["Downlink_Carrier_Hz"],
                "Range_m": row["Link_Range_m"],
                "Received_Frequency_GHz": row["Downlink_Received_Frequency_GHz"],
                "Doppler_GHz": row["Downlink_Doppler_GHz"],
                "Doppler_Hz": row["Downlink_Doppler_Hz"],
                "Doppler_kHz": row["Downlink_Doppler_kHz"],
                "STK_Data_Provider": "Link Information",
            }
        )
        aer_rows.append(
            {
                **common,
                "Azimuth_deg": row["AER_Azimuth_deg"],
                "Elevation_deg": row["AER_Elevation_deg"],
                "Range_km": row["AER_Range_km"],
                "Range_m": row["AER_Range_m"],
                "One_Way_Propagation_Delay_s": row[
                    "One_Way_Propagation_Delay_s"
                ],
                "One_Way_Propagation_Delay_ms": row[
                    "One_Way_Propagation_Delay_ms"
                ],
                "Speed_Of_Light_mps": row["Speed_Of_Light_mps"],
                "STK_Data_Provider": "AER Data/Default",
            }
        )

    return uplink_rows, downlink_rows, aer_rows
# todo end: stk - persist native STK report data for traceability


# todo start: stk - remove only stale files generated by this script
def clear_previous_doppler_results(output_dir: Path) -> None:
    """Delete prior Doppler CSV outputs without touching unrelated files."""
    if not output_dir.exists():
        return
    if not output_dir.is_dir():
        raise NotADirectoryError(
            "Doppler output path is not a directory: {}".format(output_dir)
        )

    generated_names = (
        "combined_per_second_results.csv",
        "access_summary.csv",
    )
    generated_paths = set()
    generated_paths.update(
        output_dir / name
        for name in generated_names
        if (output_dir / name).is_file()
    )
    for plot_name in ("uplink_doppler_analysis.png", "downlink_doppler_analysis.png",
                      "propagation_delay_analysis.png"):
        plot = output_dir / "analysis_plots" / plot_name
        if plot.is_file():
            generated_paths.add(plot)
    for generated_path in generated_paths:
        generated_path.unlink()
# todo end: stk - remove only stale files generated by this script


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Verify the selected path provenance and required objects in the "
            "currently open STK 11 scenario, create temporary communication "
            "objects, calculate the same link first at 30 GHz and then at 20 GHz, "
            "and export native Link Information Doppler plus AER range/delay."
        )
    )
    parser.add_argument(
        "--selected-path",
        type=Path,
        default=SELECTED_SERVICE_PATH_FILE,
        help=(
            "BEST_service_path.csv produced by stk_service_path_selector.py; "
            "when omitted, use SELECTED_SERVICE_PATH_FILE configured in this "
            "Python file."
        ),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DOPPLER_OUTPUT_DIR,
        help=(
            "Output folder; when omitted, use DOPPLER_OUTPUT_DIR configured "
            "in this Python file."
        ),
    )
    parser.add_argument(
        "--step-s",
        type=float,
        default=DEFAULT_STEP_S,
        help="Sampling step inside each service segment (default: 1.0 s).",
    )
    parser.add_argument(
        "--uplink-frequency-hz",
        type=float,
        default=DEFAULT_UPLINK_FREQUENCY_HZ,
        help="Uplink carrier frequency (default: 30e9 Hz).",
    )
    parser.add_argument(
        "--downlink-frequency-hz",
        type=float,
        default=DEFAULT_DOWNLINK_FREQUENCY_HZ,
        help=(
            "Second-pass carrier frequency on the same link "
            "(default: 20e9 Hz)."
        ),
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_argument_parser().parse_args(argv)
    selected_path = args.selected_path.resolve()
    output_dir = args.output_dir.resolve()
    samples_path = output_dir / "combined_per_second_results.csv"
    summary_path = output_dir / "access_summary.csv"

    try:
        baseline_report = find_baseline_access_report(selected_path)
        sample_rows, selected_satellite_rows, summary_rows = calculate_path_samples(
            baseline_report_file=baseline_report,
            selected_path_file=selected_path,
            step_s=args.step_s,
            uplink_frequency_hz=args.uplink_frequency_hz,
            downlink_frequency_hz=args.downlink_frequency_hz,
        )
        comprehensive_rows = list(sample_rows) + list(selected_satellite_rows)
        output_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".doppler-stage-", dir=str(output_dir)) as directory:
            staged_samples = Path(directory) / samples_path.name
            staged_summary = Path(directory) / summary_path.name
            _write_csv_atomic(staged_samples, comprehensive_rows, fieldnames=SAMPLE_FIELDNAMES)
            _write_csv_atomic(staged_summary, summary_rows)
            publish_files({staged_samples: samples_path, staged_summary: summary_path}, obsolete=[
                output_dir / "analysis_plots" / name for name in (
                    "uplink_doppler_analysis.png", "downlink_doppler_analysis.png",
                    "propagation_delay_analysis.png")])
    except Exception as exc:
        print("ERROR: {}".format(exc), file=sys.stderr)
        return 1

    print("Doppler calculation completed.")
    print("Verified selected-path source TXT: {}".format(baseline_report))
    print("Live STK access-window comparison: disabled")
    print("Active STK scenario: {}".format(summary_rows[0]["STK_Scenario"]))
    print("Comprehensive per-second CSV: {}".format(samples_path))
    print("Access summary CSV: {}".format(summary_path))
    print("Segments: {}".format(len(summary_rows)))
    print("Comprehensive samples: {}".format(len(comprehensive_rows)))
    if not sample_rows:
        print("WARNING: no service samples available; missing records saved, service plots must be skipped", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

# todo end: stk - STK native communication-link Doppler calculation
