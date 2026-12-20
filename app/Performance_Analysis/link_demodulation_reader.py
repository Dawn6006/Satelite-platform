# -*- coding: utf-8 -*-
"""
Link demodulation capability table loading and BER lookup helpers.

The cache shape is:
    cache[system_id][link_type][normalized_modulation][normalized_coding][eb_n0_db] = ber
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import xlrd
except ImportError:  # pragma: no cover
    xlrd = None

try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None


SERVICE_UPLINK = "service_uplink"
SERVICE_DOWNLINK = "service_downlink"
SIGNALING_UPLINK = "signaling_uplink"
SIGNALING_DOWNLINK = "signaling_downlink"

EB_N0_STEP_DB = 0.5

DEMODULATION_TABLE_NOT_FOUND = "demodulation_table_not_found"
DEMODULATION_SHEET_NOT_FOUND = "demodulation_sheet_not_found"
NO_MATCHING_MODULATION = "no_matching_modulation"
NO_MATCHING_CODING = "no_matching_coding"
NO_EB_N0 = "no_eb_n0"
EB_N0_OUT_OF_DEMODULATION_TABLE_RANGE = (
    "eb_n0_out_of_demodulation_table_range"
)

MULTIPLE_DEMODULATION_TABLES_FOUND = "multiple_demodulation_tables_found"
DUPLICATE_MODULATION_CODING = "duplicate_modulation_coding"
INVALID_EB_N0_COLUMN = "invalid_eb_n0_column"
MISSING_REQUIRED_EB_N0_COLUMN = "missing_required_eb_n0_column"
INVALID_BER_VALUE = "invalid_ber_value"
MISSING_MODULATION_OR_CODING = "missing_modulation_or_coding"
SYSTEM_INPUT_DIR_NOT_FOUND = "system_input_dir_not_found"

SYSTEM_LINK_DEMODULATION_DIR_MAP = {
    "WB1": Path("System1") / "Link_Demodulation",
    "WB2": Path("System2") / "Link_Demodulation",
    "REL": Path("System3") / "Link_Demodulation",
    "XW": Path("System4") / "Link_Demodulation",
}

LINK_SHEET_NAME_MAP = {
    SERVICE_UPLINK: (SERVICE_UPLINK, "业务上行"),
    SERVICE_DOWNLINK: (SERVICE_DOWNLINK, "业务下行"),
    SIGNALING_UPLINK: (SIGNALING_UPLINK, "信令上行"),
    SIGNALING_DOWNLINK: (SIGNALING_DOWNLINK, "信令下行"),
}

MODULATION_COLUMN_ALIASES = {"调制方式", "modulation"}
CODING_COLUMN_ALIASES = {"编码方式", "coding"}
IGNORED_COLUMN_ALIASES = {
    "编号",
    "序号",
    "id",
    "调制编码组合",
    "调制编码",
    "modulationcodingcombination",
    "modulation_coding_combination",
}
EXCEL_SUFFIXES = {".xls", ".xlsx", ".xlsm"}

_EB_N0_HEADER_RE = re.compile(
    r"^\s*([+-]?\d+(?:\.\d+)?)\s*(?:db)?\s*$",
    re.IGNORECASE,
)
_LINK_DEMODULATION_CAPABILITY_CACHE = None

# Compatibility aliases for callers that still import the old SNR-oriented names.
SNR_STEP_DB = EB_N0_STEP_DB
NO_SNR = NO_EB_N0
SNR_OUT_OF_DEMODULATION_TABLE_RANGE = EB_N0_OUT_OF_DEMODULATION_TABLE_RANGE
INVALID_SNR_COLUMN = INVALID_EB_N0_COLUMN
MISSING_REQUIRED_SNR_COLUMN = MISSING_REQUIRED_EB_N0_COLUMN


def reset_link_demodulation_capability_cache() -> None:
    global _LINK_DEMODULATION_CAPABILITY_CACHE
    _LINK_DEMODULATION_CAPABILITY_CACHE = None


def load_link_demodulation_capability_tables(project_root: Any) -> Dict[str, Dict[str, Dict[str, Dict[str, Dict[float, float]]]]]:
    global _LINK_DEMODULATION_CAPABILITY_CACHE

    system_root = _resolve_system_root(project_root)
    demodulation_cache = {}
    if system_root is None:
        raise FileNotFoundError(
            "{0}: project_root={1}, expected=Input_Files/System".format(
                SYSTEM_INPUT_DIR_NOT_FOUND,
                project_root,
            )
        )

    for system_id, relative_dir in SYSTEM_LINK_DEMODULATION_DIR_MAP.items():
        demodulation_dir = system_root / relative_dir
        workbook_path = _find_single_demodulation_workbook(demodulation_dir, system_id)
        if workbook_path is None:
            continue
        demodulation_cache[system_id] = _load_single_demodulation_workbook(
            workbook_path=workbook_path,
            system_id=system_id,
        )

    _LINK_DEMODULATION_CAPABILITY_CACHE = demodulation_cache
    return _LINK_DEMODULATION_CAPABILITY_CACHE


def lookup_ber_from_demodulation_cache(
    demodulation_cache: Dict[str, Dict[str, Dict[str, Dict[str, Dict[float, float]]]]],
    system_id: Optional[str],
    link_type: str,
    modulation: Optional[str],
    coding: Optional[str],
    eb_n0_db: Optional[float],
) -> Dict[str, Any]:
    if eb_n0_db is None:
        return _build_lookup_result(None, NO_EB_N0)

    system_table = demodulation_cache.get(system_id)
    if system_table is None:
        return _build_lookup_result(None, DEMODULATION_TABLE_NOT_FOUND)

    link_table = system_table.get(link_type)
    if link_table is None:
        return _build_lookup_result(None, DEMODULATION_SHEET_NOT_FOUND)

    modulation_key = _normalize_lookup_key(modulation)
    if modulation_key not in link_table:
        return _build_lookup_result(None, NO_MATCHING_MODULATION)

    coding_key = _normalize_lookup_key(coding)
    coding_table = link_table[modulation_key]
    if coding_key not in coding_table:
        return _build_lookup_result(None, NO_MATCHING_CODING)

    ber_table = coding_table[coding_key]
    rounded_eb_n0_db = round_eb_n0_to_nearest_half_db(
        eb_n0_db,
        ber_table.keys(),
    )
    if rounded_eb_n0_db is None:
        return _build_lookup_result(
            None,
            EB_N0_OUT_OF_DEMODULATION_TABLE_RANGE,
        )

    ber = ber_table.get(rounded_eb_n0_db)
    if ber is None:
        return _build_lookup_result(
            None,
            EB_N0_OUT_OF_DEMODULATION_TABLE_RANGE,
        )

    return _build_lookup_result(ber, None)


def round_eb_n0_to_nearest_half_db(
    eb_n0_db: Any,
    available_eb_n0_values: Optional[Any] = None,
) -> Optional[float]:
    """Round to 0.5 dB, using the table's edge column for out-of-range values."""
    try:
        eb_n0_value = float(eb_n0_db)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(eb_n0_value):
        return None

    available_eb_n0_list = _sorted_eb_n0_values(available_eb_n0_values)
    if available_eb_n0_list:
        if eb_n0_value < available_eb_n0_list[0]:
            return available_eb_n0_list[0]
        if eb_n0_value > available_eb_n0_list[-1]:
            return available_eb_n0_list[-1]

    rounded = (
        math.floor((eb_n0_value / EB_N0_STEP_DB) + 0.5)
        * EB_N0_STEP_DB
    )
    rounded_eb_n0_db = _canonical_eb_n0_value(rounded)
    if (
        available_eb_n0_list
        and rounded_eb_n0_db not in available_eb_n0_list
    ):
        return None
    return rounded_eb_n0_db


def round_snr_to_nearest_half_db(
    snr_db: Any,
    available_snr_values: Optional[Any] = None,
) -> Optional[float]:
    """Compatibility wrapper for the former SNR-oriented public helper."""
    return round_eb_n0_to_nearest_half_db(
        eb_n0_db=snr_db,
        available_eb_n0_values=available_snr_values,
    )


def _resolve_system_root(project_root: Any) -> Optional[Path]:
    root = Path(project_root).resolve()
    root_candidates = [root]
    if root.name == "Simulation_Analysis":
        root_candidates.append(root.parent)

    for root_candidate in root_candidates:
        system_root = root_candidate / "Input_Files" / "System"
        if system_root.is_dir():
            return system_root
    return None


def _find_single_demodulation_workbook(demodulation_dir: Path, system_id: str) -> Optional[Path]:
    if not demodulation_dir.is_dir():
        return None

    workbook_paths = [
        path
        for path in demodulation_dir.iterdir()
        if path.is_file()
        and path.suffix.lower() in EXCEL_SUFFIXES
        and not path.name.startswith("~$")
    ]

    if len(workbook_paths) > 1:
        raise ValueError(
            "{0}: system={1}, dir={2}, files={3}".format(
                MULTIPLE_DEMODULATION_TABLES_FOUND,
                system_id,
                demodulation_dir,
                [path.name for path in workbook_paths],
            )
        )

    if not workbook_paths:
        return None

    return workbook_paths[0]


def _load_single_demodulation_workbook(
    workbook_path: Path,
    system_id: str,
) -> Dict[str, Dict[str, Dict[str, Dict[float, float]]]]:
    workbook_kind, workbook = _open_workbook(workbook_path)
    try:
        sheet_names = _get_sheet_names(workbook_kind, workbook)
        system_cache = {}
        for link_type, aliases in LINK_SHEET_NAME_MAP.items():
            sheet_name = _find_sheet_name(sheet_names, aliases)
            if sheet_name is None:
                continue
            rows = _read_sheet_rows(workbook_kind, workbook, sheet_name)
            system_cache[link_type] = _load_demodulation_sheet(
                workbook_path=workbook_path,
                system_id=system_id,
                link_type=link_type,
                sheet_name=sheet_name,
                rows=rows,
            )
        return system_cache
    finally:
        if workbook_kind == "openpyxl":
            workbook.close()


def validate_link_demodulation_workbook(file_path) -> None:
    """导入前检查链路解调能力文件是否恰好包含四类链路的工作表。"""
    try:
        workbook_kind, workbook = _open_workbook(Path(file_path), on_demand=True)
    except Exception as exc:
        raise ValueError("无法读取工作簿，请检查文件格式或文件是否损坏。") from exc
    try:
        sheet_names = _get_sheet_names(workbook_kind, workbook)
        if workbook_kind == "xlrd":
            # xlrd 的 nsheets 不含图表页等其他标签页。
            sheet_count = max(workbook.nsheets, getattr(workbook, "_all_sheets_count", 0))
        else:
            sheet_count = len(workbook.sheetnames)
        if sheet_count != len(LINK_SHEET_NAME_MAP) or any(
            _find_sheet_name(sheet_names, aliases) is None for aliases in LINK_SHEET_NAME_MAP.values()
        ):
            raise ValueError("工作簿不符合恰好包含所需四个工作表的要求。")
    finally:
        if workbook_kind == "xlrd":
            workbook.release_resources()
        else:
            workbook.close()


def _open_workbook(workbook_path: Path, *, on_demand: bool = False) -> Tuple[str, Any]:
    suffix = workbook_path.suffix.lower()
    if suffix == ".xls":
        if xlrd is None:
            raise ImportError("Reading .xls demodulation tables requires xlrd.")
        return "xlrd", xlrd.open_workbook(str(workbook_path), on_demand=on_demand)

    if suffix in (".xlsx", ".xlsm"):
        if openpyxl is None:
            raise ImportError("Reading .xlsx/.xlsm demodulation tables requires openpyxl.")
        return "openpyxl", openpyxl.load_workbook(
            filename=str(workbook_path),
            read_only=True,
            data_only=True,
        )

    raise ValueError(
        "{0}: workbook={1}".format(INVALID_EB_N0_COLUMN, workbook_path)
    )


def _get_sheet_names(workbook_kind: str, workbook: Any) -> List[str]:
    if workbook_kind == "xlrd":
        return workbook.sheet_names()
    return [sheet.title for sheet in workbook.worksheets]


def _find_sheet_name(sheet_names: List[str], aliases: Tuple[str, ...]) -> Optional[str]:
    normalized_aliases = {_normalize_sheet_name(alias) for alias in aliases}
    for sheet_name in sheet_names:
        if _normalize_sheet_name(sheet_name) in normalized_aliases:
            return sheet_name
    return None


def _read_sheet_rows(workbook_kind: str, workbook: Any, sheet_name: str) -> List[List[Any]]:
    if workbook_kind == "xlrd":
        sheet = workbook.sheet_by_name(sheet_name)
        return [
            [sheet.cell_value(row_index, col_index) for col_index in range(sheet.ncols)]
            for row_index in range(sheet.nrows)
        ]

    sheet = workbook[sheet_name]
    rows = []
    for row in sheet.iter_rows(values_only=True):
        rows.append(list(row))
    return rows


def _load_demodulation_sheet(
    workbook_path: Path,
    system_id: str,
    link_type: str,
    sheet_name: str,
    rows: List[List[Any]],
) -> Dict[str, Dict[str, Dict[float, float]]]:
    if not rows:
        raise ValueError(
            "{0}: system={1}, link_type={2}, workbook={3}, sheet={4}".format(
                MISSING_REQUIRED_EB_N0_COLUMN,
                system_id,
                link_type,
                workbook_path,
                sheet_name,
            )
        )

    header = rows[0]
    modulation_col, coding_col, eb_n0_columns = _parse_header(
        header=header,
        system_id=system_id,
        link_type=link_type,
        workbook_path=workbook_path,
        sheet_name=sheet_name,
    )

    link_cache = {}
    for row_index, row in enumerate(rows[1:], start=2):
        if _is_empty_row(row):
            continue

        modulation = _cell_to_text(_get_cell(row, modulation_col))
        coding = _cell_to_text(_get_cell(row, coding_col))
        if not modulation or not coding:
            raise ValueError(
                "{0}: system={1}, link_type={2}, workbook={3}, sheet={4}, row={5}".format(
                    MISSING_MODULATION_OR_CODING,
                    system_id,
                    link_type,
                    workbook_path,
                    sheet_name,
                    row_index,
                )
            )

        modulation_key = _normalize_lookup_key(modulation)
        coding_key = _normalize_lookup_key(coding)
        modulation_cache = link_cache.setdefault(modulation_key, {})
        if coding_key in modulation_cache:
            raise ValueError(
                "{0}: system={1}, link_type={2}, workbook={3}, sheet={4}, row={5}, modulation={6}, coding={7}".format(
                    DUPLICATE_MODULATION_CODING,
                    system_id,
                    link_type,
                    workbook_path,
                    sheet_name,
                    row_index,
                    modulation,
                    coding,
                )
            )

        ber_by_eb_n0 = {}
        for eb_n0_value, col_index in eb_n0_columns.items():
            cell_value = _get_cell(row, col_index)
            if _is_empty_cell(cell_value):
                raise ValueError(
                    "{0}: system={1}, link_type={2}, workbook={3}, sheet={4}, row={5}, eb_n0={6}".format(
                        INVALID_BER_VALUE,
                        system_id,
                        link_type,
                        workbook_path,
                        sheet_name,
                        row_index,
                        eb_n0_value,
                    )
                )
            try:
                ber_by_eb_n0[eb_n0_value] = float(cell_value)
            except (TypeError, ValueError):
                raise ValueError(
                    "{0}: system={1}, link_type={2}, workbook={3}, sheet={4}, row={5}, eb_n0={6}, value={7!r}".format(
                        INVALID_BER_VALUE,
                        system_id,
                        link_type,
                        workbook_path,
                        sheet_name,
                        row_index,
                        eb_n0_value,
                        cell_value,
                    )
                )

        modulation_cache[coding_key] = ber_by_eb_n0

    return link_cache


def _parse_header(
    header: List[Any],
    system_id: str,
    link_type: str,
    workbook_path: Path,
    sheet_name: str,
) -> Tuple[int, int, Dict[float, int]]:
    modulation_col = None
    coding_col = None
    eb_n0_columns = {}

    for col_index, header_value in enumerate(header):
        if _is_empty_cell(header_value):
            continue

        normalized_header = _normalize_header_label(header_value)
        if normalized_header in MODULATION_COLUMN_ALIASES:
            modulation_col = col_index
            continue
        if normalized_header in CODING_COLUMN_ALIASES:
            coding_col = col_index
            continue
        if normalized_header in IGNORED_COLUMN_ALIASES:
            continue

        eb_n0_value = _parse_eb_n0_header(header_value)
        if eb_n0_value is None:
            raise ValueError(
                "{0}: system={1}, link_type={2}, workbook={3}, sheet={4}, column={5}, header={6!r}".format(
                    INVALID_EB_N0_COLUMN,
                    system_id,
                    link_type,
                    workbook_path,
                    sheet_name,
                    col_index + 1,
                    header_value,
                )
            )
        if eb_n0_value in eb_n0_columns:
            raise ValueError(
                "{0}: system={1}, link_type={2}, workbook={3}, sheet={4}, eb_n0={5}".format(
                    INVALID_EB_N0_COLUMN,
                    system_id,
                    link_type,
                    workbook_path,
                    sheet_name,
                    eb_n0_value,
                )
            )
        eb_n0_columns[eb_n0_value] = col_index

    if modulation_col is None or coding_col is None:
        raise ValueError(
            "{0}: system={1}, link_type={2}, workbook={3}, sheet={4}".format(
                MISSING_MODULATION_OR_CODING,
                system_id,
                link_type,
                workbook_path,
                sheet_name,
            )
        )

    if not eb_n0_columns:
        raise ValueError(
            "{0}: system={1}, link_type={2}, workbook={3}, sheet={4}".format(
                MISSING_REQUIRED_EB_N0_COLUMN,
                system_id,
                link_type,
                workbook_path,
                sheet_name,
            )
        )

    _validate_dynamic_eb_n0_grid(
        eb_n0_columns=eb_n0_columns,
        system_id=system_id,
        link_type=link_type,
        workbook_path=workbook_path,
        sheet_name=sheet_name,
    )

    ordered_eb_n0_columns = {
        eb_n0_value: eb_n0_columns[eb_n0_value]
        for eb_n0_value in sorted(eb_n0_columns)
    }
    return modulation_col, coding_col, ordered_eb_n0_columns


def _validate_dynamic_eb_n0_grid(
    eb_n0_columns: Dict[float, int],
    system_id: str,
    link_type: str,
    workbook_path: Path,
    sheet_name: str,
) -> None:
    """Validate a continuous 0.5 dB grid derived from the table's own range."""
    sorted_eb_n0_values = sorted(eb_n0_columns)
    minimum_eb_n0_db = sorted_eb_n0_values[0]
    maximum_eb_n0_db = sorted_eb_n0_values[-1]

    for eb_n0_value in sorted_eb_n0_values:
        grid_index = eb_n0_value / EB_N0_STEP_DB
        if not math.isclose(grid_index, round(grid_index), abs_tol=1e-9):
            raise ValueError(
                "{0}: system={1}, link_type={2}, workbook={3}, sheet={4}, "
                "eb_n0={5}, required_step_db={6}".format(
                    INVALID_EB_N0_COLUMN,
                    system_id,
                    link_type,
                    workbook_path,
                    sheet_name,
                    eb_n0_value,
                    EB_N0_STEP_DB,
                )
            )

    interval_count = int(
        round((maximum_eb_n0_db - minimum_eb_n0_db) / EB_N0_STEP_DB)
    )
    expected_eb_n0_values = [
        _canonical_eb_n0_value(minimum_eb_n0_db + index * EB_N0_STEP_DB)
        for index in range(interval_count + 1)
    ]
    missing_eb_n0_values = [
        eb_n0_value
        for eb_n0_value in expected_eb_n0_values
        if eb_n0_value not in eb_n0_columns
    ]
    if missing_eb_n0_values:
        raise ValueError(
            "{0}: system={1}, link_type={2}, workbook={3}, sheet={4}, "
            "table_range=[{5}, {6}], required_step_db={7}, missing_eb_n0={8}".format(
                MISSING_REQUIRED_EB_N0_COLUMN,
                system_id,
                link_type,
                workbook_path,
                sheet_name,
                minimum_eb_n0_db,
                maximum_eb_n0_db,
                EB_N0_STEP_DB,
                missing_eb_n0_values,
            )
        )


def _parse_eb_n0_header(header_value: Any) -> Optional[float]:
    if isinstance(header_value, (int, float)):
        return _canonical_eb_n0_value(header_value)

    match = _EB_N0_HEADER_RE.match(str(header_value))
    if match is None:
        return None
    return _canonical_eb_n0_value(float(match.group(1)))


def _canonical_eb_n0_value(value: Any) -> float:
    canonical_value = round(float(value), 1)
    if canonical_value == -0.0:
        return 0.0
    return canonical_value


def _sorted_eb_n0_values(values: Optional[Any]) -> List[float]:
    if values is None:
        return []
    return sorted(_canonical_eb_n0_value(value) for value in values)


def _normalize_lookup_key(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    normalized = re.sub(r"\s+", "", str(value))
    if normalized == "":
        return None
    return normalized.lower()


def _normalize_header_label(value: Any) -> str:
    return re.sub(r"\s+", "", str(value)).lower()


def _normalize_sheet_name(value: Any) -> str:
    return re.sub(r"\s+", "", str(value)).lower()


def _cell_to_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value)).strip()
    return str(value).strip()


def _get_cell(row: List[Any], col_index: int) -> Any:
    if col_index >= len(row):
        return None
    return row[col_index]


def _is_empty_row(row: List[Any]) -> bool:
    return all(_is_empty_cell(value) for value in row)


def _is_empty_cell(value: Any) -> bool:
    return value is None or str(value).strip() == ""


def _build_lookup_result(ber: Optional[float], failure_reason: Optional[str]) -> Dict[str, Any]:
    return {
        "ber": ber,
        "failure_reason": failure_reason,
    }
