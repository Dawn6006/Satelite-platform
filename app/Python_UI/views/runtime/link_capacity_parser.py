# -*- coding: utf-8 -*-
"""Parse modulation/coding options from imported link-capacity files."""

from __future__ import annotations

from pathlib import Path
import math
import re
from typing import Any, Dict, Mapping


LINK_CAPACITY_SHEET_SPECS = {
    "service_uplink": "\u4e1a\u52a1\u4e0a\u884c\u4f20\u8f93\u80fd\u529b",
    "service_downlink": "\u4e1a\u52a1\u4e0b\u884c\u4f20\u8f93\u80fd\u529b",
    "signaling_uplink": "\u4fe1\u4ee4\u4e0a\u884c\u4f20\u8f93\u80fd\u529b",
    "signaling_downlink": "\u4fe1\u4ee4\u4e0b\u884c\u4f20\u8f93\u80fd\u529b",
}

MODULATION_HEADER = "\u8c03\u5236\u65b9\u5f0f"
CODING_HEADER = "\u7f16\u7801\u65b9\u5f0f"
CHINESE_COMMA = "\uff0c"
PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _resolve_project_path(file_path: str) -> Path:
    path = Path(str(file_path or "").strip())
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def _project_relative_source(path: Path) -> str:
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def parse_link_capacity_modulation_coding_file(file_path: str) -> Dict[str, Any]:
    """Return modulation/coding options grouped by link-capacity sheet."""
    if not str(file_path or "").strip():
        return {"source_file": "", "file_name": ""}
    path = _resolve_project_path(file_path)
    result: Dict[str, Any] = {
        "source_file": _project_relative_source(path),
        "file_name": path.name,
    }
    if not path.exists():
        result["error"] = "\u6587\u4ef6\u4e0d\u5b58\u5728"
        return result

    try:
        import xlrd

        workbook = xlrd.open_workbook(str(path))
    except Exception as exc:
        result["error"] = f"\u6587\u4ef6\u8bfb\u53d6\u5931\u8d25\uff1a{exc}"
        return result

    for sheet_key, sheet_label in LINK_CAPACITY_SHEET_SPECS.items():
        if sheet_key not in workbook.sheet_names():
            continue
        sheet = workbook.sheet_by_name(sheet_key)
        result[sheet_key] = {
            "label": sheet_label,
            "modulation_coding": _read_modulation_coding_options(sheet),
            "max_information_rate_kbps": _read_max_information_rate_kbps(sheet),
        }
    return result


def parse_link_capacity_modulation_coding_files(file_paths: Mapping[str, str]) -> Dict[str, Any]:
    """Parse all imported system link-capacity files."""
    parsed: Dict[str, Any] = {}
    for system_number in range(1, 5):
        file_key = f"system{system_number}_link_capacity_file"
        file_path = str(file_paths.get(file_key, "") or "").strip()
        if not file_path:
            continue
        parsed[f"system{system_number}"] = parse_link_capacity_modulation_coding_file(file_path)
    return parsed


def _read_modulation_coding_options(sheet) -> list[str]:
    modulation_column, coding_column, first_data_row = _find_modulation_coding_columns(sheet)
    if modulation_column is None or coding_column is None:
        return []

    options: list[str] = []
    for row_index in range(first_data_row, sheet.nrows):
        modulation = _cell_text(sheet.cell_value(row_index, modulation_column))
        coding = _cell_text(sheet.cell_value(row_index, coding_column))
        if _is_blank_text(modulation) or _is_blank_text(coding):
            continue
        option = f"{modulation}{CHINESE_COMMA}{coding}"
        if option not in options:
            options.append(option)
    return options


def _read_max_information_rate_kbps(sheet) -> float | None:
    for header_row in range(min(sheet.nrows, 10)):
        for column in range(sheet.ncols):
            if "kbps" not in _normalize_header(sheet.cell_value(header_row, column)).lower():
                continue
            rates = []
            for row in range(header_row + 1, sheet.nrows):
                try:
                    rate = float(sheet.cell_value(row, column))
                except (TypeError, ValueError):
                    continue
                if math.isfinite(rate) and rate >= 0:
                    rates.append(rate)
            return max(rates) if rates else None
    return None


def _find_modulation_coding_columns(sheet):
    for row_index in range(min(sheet.nrows, 10)):
        headers = [
            _normalize_header(sheet.cell_value(row_index, column_index))
            for column_index in range(sheet.ncols)
        ]
        modulation_column = _find_header_index(headers, MODULATION_HEADER)
        coding_column = _find_header_index(headers, CODING_HEADER)
        if modulation_column is not None and coding_column is not None:
            return modulation_column, coding_column, row_index + 1
    return None, None, 0


def _find_header_index(headers: list[str], target: str) -> int | None:
    for index, header in enumerate(headers):
        if header == target:
            return index
    return None


def _normalize_header(value: Any) -> str:
    return re.sub(r"\s+", "", _cell_text(value))


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return str(value)
    return str(value)


def _is_blank_text(value: Any) -> bool:
    return value is None or str(value).strip() == ""
