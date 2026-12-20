# -*- coding: utf-8 -*-
"""Read-only workbook data for a future in-app preview; no UI wiring or writes."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
import hashlib
import math
import os
from pathlib import Path
import re
import stat
from typing import Tuple


DEFAULT_MAX_FILE_BYTES = 32 * 1024 * 1024
DEFAULT_MAX_CELLS = 1_000_000
_FILE_KEY_PATTERN = re.compile(r"system([1-4])_link_(capacity|demodulation)_file")
_IMPORT_SUFFIXES = {
    "capacity": {".xls"},
    "demodulation": {".xls", ".xlsx", ".xlsm"},
}


class WorkbookPreviewError(ValueError):
    """A preview cannot be prepared; the caller can display this message."""


@dataclass(frozen=True)
class WorksheetPreview:
    name: str
    row_count: int
    column_count: int
    cells: Tuple[Tuple[str, ...], ...]
    # Zero-based, half-open ranges: (row_start, row_end, col_start, col_end).
    merged_ranges: Tuple[Tuple[int, int, int, int], ...] = ()


@dataclass(frozen=True)
class WorkbookPreview:
    file_path: str
    file_name: str
    file_size: int
    modified_ns: int
    sha256: str
    sheets: Tuple[WorksheetPreview, ...]
    file_key: str = ""


def resolve_system_workbook_path(project_root, file_key):
    """Resolve one of the existing eight slots without guessing the newest file."""
    match = _FILE_KEY_PATTERN.fullmatch(str(file_key))
    if match is None:
        raise WorkbookPreviewError("无法识别系统文件类型：{}".format(file_key))
    system_number, table_kind = match.groups()
    subdirectory = "Link_Capacity" if table_kind == "capacity" else "Link_Demodulation"
    directory = Path(project_root) / "Input_Files" / "System" / (
        "System" + system_number
    ) / subdirectory
    try:
        entries = list(directory.iterdir())
        candidates = sorted(
            (path for path in entries
             if not path.name.startswith("~$")
             and path.suffix.lower() in _IMPORT_SUFFIXES[table_kind]
             and path.is_file()),
            key=lambda path: path.name.lower(),
        )
    except FileNotFoundError as exc:
        raise WorkbookPreviewError("尚未导入对应系统文件：{}".format(file_key)) from exc
    except OSError as exc:
        raise WorkbookPreviewError("无法读取系统文件目录：{}\n{}".format(directory, exc)) from exc
    if not candidates:
        raise WorkbookPreviewError("尚未导入对应系统文件：{}".format(file_key))
    if len(candidates) != 1:
        raise WorkbookPreviewError(
            "对应目录存在多个能力文件，无法确定应查看哪一份：\n{}".format(
                "\n".join(path.name for path in candidates)
            )
        )
    try:
        path = candidates[0].resolve(strict=True)
        if path.parent != directory.resolve(strict=True):
            raise WorkbookPreviewError("系统文件指向了对应导入目录之外的位置。")
    except OSError as exc:
        raise WorkbookPreviewError("系统文件已删除或无法访问：{}".format(candidates[0])) from exc
    return path


def _file_signature(info):
    return info.st_size, info.st_mtime_ns, info.st_ino


def _read_snapshot(path, max_file_bytes):
    try:
        before = path.stat()
        if not stat.S_ISREG(before.st_mode):
            raise WorkbookPreviewError("所选路径不是普通文件：{}".format(path))
        if before.st_size > max_file_bytes:
            raise WorkbookPreviewError("文件过大，超过预览读取上限。")
        # Parse bytes, not a live workbook file, so the preview retains no disk handle.
        with path.open("rb") as handle:
            opened = os.fstat(handle.fileno())
            content = handle.read(max_file_bytes + 1)
        after = path.stat()
    except FileNotFoundError as exc:
        raise WorkbookPreviewError("文件不存在或已被删除：{}".format(path)) from exc
    except OSError as exc:
        raise WorkbookPreviewError("文件无法读取，可能被占用或没有访问权限：\n{}\n{}".format(path, exc)) from exc
    if len(content) > max_file_bytes:
        raise WorkbookPreviewError("文件过大，超过预览读取上限。")
    if (_file_signature(before) != _file_signature(opened)
            or _file_signature(before) != _file_signature(after)
            or len(content) != after.st_size):
        raise WorkbookPreviewError("文件在读取期间发生变化，请稍后重新查看。")
    return content, after


def _cell_text(cell, date_mode, xlrd):
    value = cell.value
    if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return ""
    if cell.ctype == xlrd.XL_CELL_NUMBER:
        number = float(value)
        if math.isfinite(number) and number.is_integer() and abs(number) < 1e15:
            return str(int(number))
        return str(value)
    if cell.ctype == xlrd.XL_CELL_DATE:
        try:
            converted = xlrd.xldate_as_datetime(value, date_mode)
            if 0 <= value < 1:
                return converted.time().isoformat()
            return converted.isoformat(sep=" ")
        except (ValueError, OverflowError):
            return str(value)
    if cell.ctype == xlrd.XL_CELL_BOOLEAN:
        return "TRUE" if value else "FALSE"
    if cell.ctype == xlrd.XL_CELL_ERROR:
        return xlrd.error_text_from_code.get(value, "#ERROR({})".format(value))
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    return str(value) if value is not None else ""


def _read_xls_sheets(content, max_cells):
    try:
        import xlrd
    except ImportError as exc:
        raise WorkbookPreviewError("当前运行环境缺少已有的 .xls 读取依赖 xlrd，无法预览。") from exc
    workbook = None
    try:
        workbook = xlrd.open_workbook(
            file_contents=content, on_demand=True, formatting_info=True
        )
        sheets = []
        cell_count = 0
        for index in range(workbook.nsheets):
            sheet = workbook.sheet_by_index(index)
            cell_count += sheet.nrows * sheet.ncols
            if cell_count > max_cells:
                raise WorkbookPreviewError("表格单元格数量超过预览上限，未截取部分内容冒充完整结果。")
            cells = tuple(
                tuple(_cell_text(sheet.cell(row, column), workbook.datemode, xlrd)
                      for column in range(sheet.ncols))
                for row in range(sheet.nrows)
            )
            sheets.append(WorksheetPreview(
                name=sheet.name, row_count=sheet.nrows, column_count=sheet.ncols,
                cells=cells, merged_ranges=tuple(tuple(item) for item in sheet.merged_cells),
            ))
            workbook.unload_sheet(index)
        if not sheets:
            raise WorkbookPreviewError("工作簿中没有可查看的工作表。")
        return tuple(sheets)
    except WorkbookPreviewError:
        raise
    except Exception as exc:
        raise WorkbookPreviewError(
            "无法读取 .xls 工作簿，文件可能损坏、已加密或实际格式与扩展名不符。\n{}".format(exc)
        ) from exc
    finally:
        if workbook is not None:
            workbook.release_resources()


def read_workbook_preview(file_path, *, max_file_bytes=DEFAULT_MAX_FILE_BYTES,
                          max_cells=DEFAULT_MAX_CELLS):
    """Read saved cell values without editing, recalculation, or executing macros."""
    if max_file_bytes <= 0 or max_cells <= 0:
        raise WorkbookPreviewError("预览读取上限必须大于0。")
    path = Path(file_path)
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        raise WorkbookPreviewError(
            "本次预览后台仅支持当前8份 .xls 文件。"
            ".xlsx/.xlsm 预览需要另行确认 openpyxl 依赖，尚未启用。"
        )
    if path.suffix.lower() != ".xls":
        raise WorkbookPreviewError("当前预览仅支持 .xls 文件。")
    content, info = _read_snapshot(path, max_file_bytes)
    sheets = _read_xls_sheets(content, max_cells)
    return WorkbookPreview(
        file_path=str(path.absolute()), file_name=path.name,
        file_size=len(content), modified_ns=info.st_mtime_ns,
        sha256=hashlib.sha256(content).hexdigest(), sheets=sheets,
    )


def read_system_workbook_preview(project_root, file_key, *,
                                 max_file_bytes=DEFAULT_MAX_FILE_BYTES,
                                 max_cells=DEFAULT_MAX_CELLS):
    path = resolve_system_workbook_path(project_root, file_key)
    return replace(read_workbook_preview(
        path, max_file_bytes=max_file_bytes, max_cells=max_cells
    ), file_key=file_key)
