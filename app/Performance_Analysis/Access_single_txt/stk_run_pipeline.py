"""Select a service path inside ONE TXT, then calculate in the active STK scene.

This version never discovers, rewrites or reloads trajectory/attitude files.
The operator must open the scene corresponding to the supplied report.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import stk_service_path_selector as selector
import stk_doppler_from_stk as doppler
import stk_doppler_delay_plotter as plotter
from result_files import publish_files


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent.parent
# Set a TXT path here, or leave None and put exactly one TXT in input_access_txt.
INPUT_REPORT_FILE = None  # The platform passes its generated TXT with --input.
INPUT_REPORT_DIR = PROJECT_DIR / "Output_Files" / "Access" / "Flying_Terminal"
DEFAULT_WORK_DIR = PROJECT_DIR / "Output_Files" / "Access_Service_Path"
# Required for a plain report filename without T0_YYYYMMDD_HHMMSS.
# Used ONLY for elapsed-time plot labels, never to adjust the STK scene.
LAUNCH_TIME_UTCG = None  # Example: "31 Aug 2026 11:00:00.000"
MIN_SERVICE_DURATION_S = 20.0


def resolve_input_report(value=None):
    if value is not None:
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = SCRIPT_DIR / path
        path = path.resolve()
        if not path.is_file() or path.suffix.lower() != ".txt":
            raise ValueError("Input must be one existing TXT file: {}".format(path))
        return path
    reports = sorted(path.resolve() for path in INPUT_REPORT_DIR.iterdir()
                     if path.is_file() and path.suffix.lower() == ".txt")
    if len(reports) != 1:
        raise ValueError("Put exactly ONE visibility TXT in {}; found {}. No launch-time comparison is performed.".format(
            INPUT_REPORT_DIR, len(reports)))
    return reports[0]


def resolve_launch_time(report, configured):
    from_name = plotter.parse_launch_time(report.name) if plotter.LAUNCH_EPOCH_RE.search(report.name) else None
    explicit = doppler.parse_utcg(configured) if configured is not None else None
    if explicit is not None and from_name is not None and explicit != from_name:
        raise ValueError("LAUNCH_TIME_UTCG conflicts with the TXT filename; correct the input before running")
    launch = explicit if explicit is not None else from_name
    if launch is None:
        raise ValueError("TXT filename has no launch time. Set LAUNCH_TIME_UTCG in stk_run_pipeline.py "
                         "(for example '31 Aug 2026 11:00:00.000'). This only labels plots; STK is not changed.")
    return launch


def file_record(path):
    return {"path": os.path.relpath(path, PROJECT_DIR),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def select_report_path(report, launch, minimum):
    baseline = doppler.read_baseline_access_report(report)
    sources = {source for source, target in baseline.strands}
    if len(sources) != 1:
        raise ValueError("This version requires exactly one terminal Sensor in the TXT; found {}".format(sorted(sources)))
    windows = selector.parse_stk_individual_strand_access(report)
    selected = selector.select_longest_service_path(windows, min_service_duration_s=minimum)
    if not selected:
        raise ValueError("No service path meets the minimum service duration in this TXT")
    if selected[0].start < launch:
        raise ValueError("Selected service starts before LAUNCH_TIME_UTCG; check the launch time")
    rows = selector.build_selected_rows(selected)
    for row in rows:
        row["Launch_Time_UTCG"] = doppler.format_utcg(launch)
        row["Source_Report"] = os.path.relpath(report, PROJECT_DIR)
    return rows


def save_selection(report, rows, output):
    if report.parent == output.resolve():
        raise ValueError("Input TXT must not be inside the generated selection folder")
    output.mkdir(parents=True, exist_ok=True)
    obsolete = selector.previous_generated_paths(output)
    path_csv = output / "BEST_service_path.csv"
    baseline = output / ("best_" + report.name)
    with tempfile.TemporaryDirectory(prefix=".single-txt-stage-", dir=str(output)) as directory:
        staged_csv, staged_txt = Path(directory) / path_csv.name, Path(directory) / baseline.name
        selector.write_csv(staged_csv, rows)
        shutil.copy2(report, staged_txt)
        publish_files({staged_csv: path_csv, staged_txt: baseline}, obsolete)
    return path_csv, baseline


def run_pipeline(args):
    work = args.work_dir.resolve()
    data_dir = work / "data"
    status_path = data_dir / "pipeline_status.json"
    status = {"status": "running", "mode": "single_txt_existing_scene",
              "started_utc": datetime.now(timezone.utc).isoformat(),
              "stage": "preflight", "completed_stages": [],
              "motion_files_modified": False, "motion_files_reloaded": False,
              "scenario_times_modified": False}

    def record():
        data_dir.mkdir(parents=True, exist_ok=True)
        temporary = status_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(status, indent=2, ensure_ascii=False), encoding="utf-8")
        temporary.replace(status_path)

    def stage(name):
        status["stage"] = name
        record()
        print("STAGE: " + name, flush=True)

    try:
        record()
        doppler.validate_calculation_settings(doppler.DEFAULT_STEP_S,
            doppler.DEFAULT_UPLINK_FREQUENCY_HZ, doppler.DEFAULT_DOWNLINK_FREQUENCY_HZ)
        report = resolve_input_report(args.input if args.input is not None else INPUT_REPORT_FILE)
        launch = resolve_launch_time(report, args.launch_time if args.launch_time is not None else LAUNCH_TIME_UTCG)
        rows = select_report_path(report, launch, args.min_service_duration_s)
        status.update(input_report=file_record(report), launch_epoch_utcg=doppler.format_utcg(launch),
                      terminal_id=rows[0]["Terminal_ID"],
                      min_service_duration_s=args.min_service_duration_s,
                      sampling_step_s=doppler.DEFAULT_STEP_S,
                      access_search_max_step_s=doppler.ACCESS_SEARCH_MAX_STEP_S,
                      uplink_frequency_hz=doppler.DEFAULT_UPLINK_FREQUENCY_HZ,
                      downlink_frequency_hz=doppler.DEFAULT_DOWNLINK_FREQUENCY_HZ,
                      missing_sample_policy=doppler.MISSING_SAMPLE_POLICY)

        stage("select_path_in_single_txt")
        selected_csv, baseline = save_selection(report, rows, data_dir)
        status.update(selected_path=file_record(selected_csv), baseline_report=file_record(baseline),
                      planned_service_duration_s=sum(row["Selected_Service_Duration_s"] for row in rows))
        status["completed_stages"].append("select_path_in_single_txt")
        sequence = []
        for row in rows:
            if not sequence or sequence[-1] != row["Satellite_ID"]:
                sequence.append(row["Satellite_ID"])
        print("PATH: " + " -> ".join(sequence))
        print("SERVED: {:.3f}s".format(status["planned_service_duration_s"]))
        if args.select_only:
            status["status"] = "selected_only"
            return status

        stage("calculate_doppler_delay_in_current_scene")
        results = data_dir
        code = doppler.main(["--selected-path", str(selected_csv), "--output-dir", str(results)])
        if code not in (0, 2):
            raise RuntimeError("Doppler/delay calculation failed; see the preceding ERROR")
        status["completed_stages"].append("calculate_doppler_delay_in_current_scene")
        import csv
        with (results / "access_summary.csv").open(encoding="utf-8-sig", newline="") as handle:
            summary = list(csv.DictReader(handle))
        status["stk_scenario"] = summary[0]["STK_Scenario"]
        dropped = sum(int(row["Dropped_Sample_Count"]) for row in summary)
        dropped_full = sum(int(row.get("Full_Access_Dropped_Sample_Count") or 0) for row in summary)
        status.update(dropped_service_samples=dropped, dropped_full_access_samples=dropped_full)
        plots = []
        if code == 0:
            stage("plot")
            plots = plotter.generate_plots(results / "combined_per_second_results.csv", work)
            status["completed_stages"].append("plot")
            status["status"] = "completed_with_missing_samples" if dropped or dropped_full else "completed"
        else:
            status["status"] = "no_service_data"
            status["plot_skipped_reason"] = "No service samples; missing records saved without fabricated curves"
        status["outputs"] = [file_record(path) for path in [
            results / "combined_per_second_results.csv", results / "access_summary.csv", *plots]]
        return status
    except BaseException as exc:
        status.update(status="failed", error=str(exc) or type(exc).__name__)
        raise
    finally:
        status["finished_utc"] = datetime.now(timezone.utc).isoformat()
        record()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="One TXT file, not a directory")
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--launch-time", help="UTCG launch time used only for plot labels")
    parser.add_argument("--min-service-duration-s", type=float, default=MIN_SERVICE_DURATION_S)
    parser.add_argument("--select-only", action="store_true", help="Only select the service path; do not connect to STK")
    try:
        status = run_pipeline(parser.parse_args(argv))
    except Exception as exc:
        print("ERROR: {}".format(exc), file=sys.stderr)
        return 1
    print("Pipeline status: " + status["status"])
    return 2 if status["status"] == "no_service_data" else 0


if __name__ == "__main__":
    raise SystemExit(main())
