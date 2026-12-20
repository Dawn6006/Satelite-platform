# -*- coding: utf-8 -*-
"""Shared safe file import helpers for UI pages."""

import os
import shutil
import stat

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QDialog, QFileDialog, QLabel, QMessageBox, QVBoxLayout

from ..components.message_dialog import show_error_dialog, show_warning_dialog

try:
    from ui_core.ui_file_scanner import ERROR, INFECTED, UNAVAILABLE, FileScanner
except ImportError:
    from ...ui_core.ui_file_scanner import ERROR, INFECTED, UNAVAILABLE, FileScanner


_PAGES_DIR = os.path.dirname(os.path.abspath(__file__))
_PYTHON_UI_DIR = os.path.abspath(os.path.join(_PAGES_DIR, "..", ".."))
_PROJECT_ROOT = os.path.dirname(_PYTHON_UI_DIR)
_SCANNED_IMPORT_DIR = os.path.join(
    _PROJECT_ROOT,
    "Input_Files",
    "UI",
    "Scanned_Imports",
)
# Temporary delivery switch: keep import/copy behavior, but do not invoke ClamAV.
ENABLE_FILE_SECURITY_SCAN = False


def input_files_target_dir(*parts):
    return os.path.join(_PROJECT_ROOT, "Input_Files", *parts)


def project_target_dir(*parts):
    return os.path.join(_PROJECT_ROOT, *parts)


def project_relative_path(file_path):
    """将工程目录内的绝对路径转换为可迁移的工程相对路径。"""
    file_text = str(file_path or "").strip()
    if not file_text:
        return ""
    if not os.path.isabs(file_text):
        return os.path.normpath(file_text)

    absolute_path = os.path.abspath(file_text)
    try:
        if os.path.commonpath([_PROJECT_ROOT, absolute_path]) == _PROJECT_ROOT:
            return os.path.normpath(os.path.relpath(absolute_path, _PROJECT_ROOT))
    except ValueError:
        pass
    return os.path.normpath(absolute_path)


def resolve_project_path(file_path):
    """将配置中的工程相对路径解析为当前工程下的绝对路径。"""
    file_text = str(file_path or "").strip()
    if not file_text:
        return ""
    if os.path.isabs(file_text):
        return os.path.normpath(os.path.abspath(file_text))
    return os.path.normpath(os.path.abspath(os.path.join(_PROJECT_ROOT, file_text)))


def _original_name_target_path(target_dir, file_name):
    return os.path.join(target_dir, file_name)


def _unique_temp_target_path(target_path):
    base_path = f"{target_path}.importing"
    for index in range(1000):
        temp_path = f"{base_path}.{os.getpid()}.{index}.tmp"
        if not os.path.exists(temp_path):
            return temp_path
    raise FileExistsError(base_path)


def _run_with_readonly_target_retry(operation, target_path, *operation_args):
    """Retry a managed-file operation only for Windows' readonly file attribute."""
    try:
        return operation(*operation_args)
    except PermissionError as original_error:
        if os.name != "nt" or getattr(original_error, "winerror", None) != 5:
            raise
        try:
            target_stat = os.lstat(target_path)
        except OSError:
            raise original_error
        attributes = target_stat.st_file_attributes
        if (
            not stat.S_ISREG(target_stat.st_mode)
            or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not attributes & stat.FILE_ATTRIBUTE_READONLY
        ):
            raise
        original_mode = target_stat.st_mode
        try:
            os.chmod(target_path, original_mode | stat.S_IWRITE)
        except OSError:
            raise original_error
        try:
            return operation(*operation_args)
        except OSError:
            try:
                os.chmod(target_path, original_mode)
            finally:
                raise original_error


def _replace_import_file(source_path, target_path):
    return _run_with_readonly_target_retry(os.replace, target_path, source_path, target_path)


def _remove_import_file(file_path):
    return _run_with_readonly_target_retry(os.remove, file_path, file_path)


def _remove_old_files_in_single_file_dir(target_dir, keep_paths):
    keep_paths = {os.path.abspath(path) for path in keep_paths if path}
    for entry_name in os.listdir(target_dir):
        entry_path = os.path.join(target_dir, entry_name)
        if os.path.abspath(entry_path) in keep_paths:
            continue
        if os.path.isfile(entry_path) or os.path.islink(entry_path):
            _remove_import_file(entry_path)


def _copy_to_single_file_target_dir(file_path, target_dir, target_file_name=None):
    os.makedirs(target_dir, exist_ok=True)
    file_name = os.path.basename(target_file_name or file_path)
    target_path = _original_name_target_path(target_dir, file_name)
    temp_path = _unique_temp_target_path(target_path)

    shutil.copy2(file_path, temp_path)
    try:
        _remove_old_files_in_single_file_dir(
            target_dir,
            keep_paths={target_path, temp_path},
        )
        _replace_import_file(temp_path, target_path)
    except Exception:
        if os.path.exists(temp_path):
            try:
                _remove_import_file(temp_path)
            except OSError:
                pass
        raise

    return target_path


def _copy_to_multi_file_target_dir(file_paths, target_dir):
    os.makedirs(target_dir, exist_ok=True)

    target_paths = []
    seen_target_paths = set()
    for file_path in file_paths:
        target_path = _original_name_target_path(target_dir, os.path.basename(file_path))
        normalized_target_path = os.path.normcase(os.path.abspath(target_path))
        if normalized_target_path in seen_target_paths:
            raise FileExistsError(target_path)
        seen_target_paths.add(normalized_target_path)
        target_paths.append((file_path, target_path))

    copied_files = []
    try:
        for file_path, target_path in target_paths:
            temp_path = _unique_temp_target_path(target_path)
            shutil.copy2(file_path, temp_path)
            copied_files.append((file_path, target_path, temp_path))

        _remove_old_files_in_single_file_dir(
            target_dir,
            keep_paths={
                path
                for _file_path, target_path, temp_path in copied_files
                for path in (target_path, temp_path)
            },
        )

        imported_files = []
        for file_path, target_path, temp_path in copied_files:
            _replace_import_file(temp_path, target_path)
            imported_files.append(
                {
                    "source_path": file_path,
                    "imported_path": target_path,
                }
            )
        return imported_files
    except Exception:
        for _file_path, _target_path, temp_path in copied_files:
            if os.path.exists(temp_path):
                try:
                    _remove_import_file(temp_path)
                except OSError:
                    pass
        raise


def _copy_to_scanned_import_dir(
    file_path,
    target_dir=None,
    replace_existing=False,
    target_file_name=None,
):
    target_dir = target_dir or _SCANNED_IMPORT_DIR
    os.makedirs(target_dir, exist_ok=True)

    if replace_existing:
        return _copy_to_single_file_target_dir(
            file_path,
            target_dir,
            target_file_name=target_file_name,
        )

    file_name = os.path.basename(target_file_name or file_path)
    target_path = _original_name_target_path(target_dir, file_name)
    if os.path.exists(target_path):
        raise FileExistsError(target_path)

    shutil.copy2(file_path, target_path)
    return target_path


def _show_duplicate_file_message(parent, file_path, target_path):
    show_warning_dialog(
        parent,
        "文件导入失败",
        "目标文件夹中已存在同名文件，已取消导入。\n\n"
        f"文件名：{os.path.basename(file_path)}\n\n"
        f"目标位置：\n{target_path}",
    )


def _show_scan_progress(parent, total_count=1):
    label_text = "安全扫描中，请稍候..."
    if total_count > 1:
        label_text = f"安全扫描中（0/{total_count}），请稍候..."

    dialog = QDialog(parent)
    dialog.setWindowTitle("安全扫描中")
    dialog.setWindowModality(Qt.WindowModal)
    dialog.setWindowFlags(dialog.windowFlags() & ~Qt.WindowContextHelpButtonHint)
    dialog.setFixedWidth(380)

    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(18, 14, 18, 14)
    layout.setSpacing(8)

    label = QLabel(label_text)
    label.setAlignment(Qt.AlignCenter)
    label.setWordWrap(True)
    dialog._scan_label = label
    layout.addWidget(label)

    dialog.show()
    QApplication.processEvents()
    return dialog


def _update_scan_progress(dialog, file_path, index=None, total_count=None):
    if dialog is None:
        return

    file_name = os.path.basename(file_path)
    label = getattr(dialog, "_scan_label", None)
    if label is None:
        return
    if total_count and total_count > 1 and index is not None:
        label.setText(f"安全扫描中（{index}/{total_count}）...\n{file_name}")
    else:
        label.setText(f"安全扫描中...\n{file_name}")
    QApplication.processEvents()


def _close_scan_progress(dialog):
    if dialog is None:
        return
    dialog.close()
    dialog.deleteLater()
    QApplication.processEvents()


def show_scan_blocked_message(parent, file_path, scan_result):
    file_name = os.path.basename(file_path)
    detail = scan_result.message
    if scan_result.output:
        detail = f"{detail}\n\n扫描输出：\n{scan_result.output}"

    if scan_result.status == INFECTED:
        show_error_dialog(
            parent,
            "文件导入已阻止",
            f"文件：{file_name}\n\n原因：检测到病毒或可疑威胁。\n\n请更换安全文件后重新导入。",
        )
        return

    if scan_result.status == ERROR:
        show_warning_dialog(
            parent,
            "文件导入已阻止",
            f"文件：{file_name}\n\n原因：杀毒程序运行出错，已阻止导入。\n\n{detail}",
        )
        return

    if scan_result.status == UNAVAILABLE:
        show_warning_dialog(
            parent,
            "文件导入已阻止",
            f"文件：{file_name}\n\n原因：文件安全扫描组件缺失或病毒库缺失，已阻止导入。\n\n{detail}",
        )
        return

    show_warning_dialog(
        parent,
        "文件导入已阻止",
        f"文件：{file_name}\n\n原因：{detail}",
    )


def select_scan_and_stage_file(
    parent,
    dialog_title,
    button=None,
    target_dir=None,
    replace_existing=False,
    file_filter="All Files (*.*)",
    target_file_name=None,
    initial_dir="",
    file_validator=None,
):
    file_path, _selected_filter = QFileDialog.getOpenFileName(
        parent,
        dialog_title,
        initial_dir,
        file_filter,
    )
    if not file_path:
        return ""

    if file_validator is not None:
        try:
            file_validator(file_path)
        except ValueError as exc:
            show_warning_dialog(parent, "文件导入失败", str(exc))
            return ""

    if ENABLE_FILE_SECURITY_SCAN:
        progress_dialog = _show_scan_progress(parent)
        try:
            _update_scan_progress(progress_dialog, file_path)
            scan_result = FileScanner().scan_file_detail(file_path)
        finally:
            _close_scan_progress(progress_dialog)

        if not scan_result.is_clean:
            show_scan_blocked_message(parent, file_path, scan_result)
            return ""

    try:
        imported_path = _copy_to_scanned_import_dir(
            file_path,
            target_dir=target_dir,
            replace_existing=replace_existing,
            target_file_name=target_file_name,
        )
    except FileExistsError as exc:
        _show_duplicate_file_message(parent, file_path, str(exc))
        return ""
    except OSError as exc:
        show_warning_dialog(
            parent,
            "File import failed",
            f"The file could not be imported to the target directory.\n\n{exc}",
        )
        return ""

    if button is not None:
        button.setProperty("importedFilePath", imported_path)
        button.setProperty("importedSourceFilePath", file_path)
        if ENABLE_FILE_SECURITY_SCAN:
            button.setToolTip(f"已通过安全扫描并导入：{imported_path}")
        else:
            button.setToolTip(f"已成功导入：{imported_path}")

    success_message = "文件已成功导入。"
    if ENABLE_FILE_SECURITY_SCAN:
        success_message = "文件已通过安全扫描，可以导入。"
    QMessageBox.information(
        parent,
        "文件导入成功",
        f"{success_message}\n\n已暂存到：\n{imported_path}",
    )
    return imported_path


def select_scan_and_stage_files(
    parent,
    dialog_title,
    target_dir=None,
    replace_existing=False,
    file_filter="All Files (*.*)",
    selection_validator=None,
    initial_dir="",
):
    """选择并安全暂存多个文件，返回保留选择顺序的导入结果列表。

    selection_validator 在复制文件前接收本次选择的完整路径列表。
    校验不通过时应抛出 ValueError，此时不会修改目标目录。
    """
    file_paths, _selected_filter = QFileDialog.getOpenFileNames(
        parent,
        dialog_title,
        initial_dir,
        file_filter,
    )
    if not file_paths:
        return []

    if selection_validator is not None:
        try:
            selection_validator(file_paths)
        except ValueError as exc:
            show_warning_dialog(
                parent,
                "文件导入失败",
                str(exc),
            )
            return []

    if ENABLE_FILE_SECURITY_SCAN:
        scanner = FileScanner()
        progress_dialog = _show_scan_progress(parent, total_count=len(file_paths))
        blocked_file = ""
        blocked_result = None
        try:
            for index, file_path in enumerate(file_paths, start=1):
                _update_scan_progress(
                    progress_dialog,
                    file_path,
                    index=index,
                    total_count=len(file_paths),
                )
                scan_result = scanner.scan_file_detail(file_path)
                if not scan_result.is_clean:
                    blocked_file = file_path
                    blocked_result = scan_result
                    break
        finally:
            _close_scan_progress(progress_dialog)

        if blocked_result is not None:
            show_scan_blocked_message(parent, blocked_file, blocked_result)
            return []

    imported_files = []
    if replace_existing:
        try:
            imported_files = _copy_to_multi_file_target_dir(
                file_paths,
                target_dir or _SCANNED_IMPORT_DIR,
            )
        except FileExistsError as exc:
            show_warning_dialog(
                parent,
                "鏂囦欢瀵煎叆澶辫触",
                "鏈閫夋嫨涓瓨鍦ㄥ悓鍚嶇洰鏍囨枃浠讹紝宸插彇娑堝鍏ャ€俓n\n"
                f"鐩爣浣嶇疆锛歕n{exc}",
            )
            return []
        except OSError as exc:
            show_warning_dialog(
                parent,
                "File import failed",
                f"The files could not be imported to the target directory.\n\n{exc}",
            )
            return []
    else:
        for file_path in file_paths:
            try:
                imported_path = _copy_to_scanned_import_dir(file_path, target_dir=target_dir)
            except FileExistsError as exc:
                _show_duplicate_file_message(parent, file_path, str(exc))
                continue
            except OSError as exc:
                show_warning_dialog(
                    parent,
                    "File import failed",
                    f"The file could not be imported to the target directory.\n\n{exc}",
                )
                continue

            imported_files.append(
                {
                    "source_path": file_path,
                    "imported_path": imported_path,
                }
            )

    if imported_files:
        success_message = "已成功导入 {} 个文件。".format(len(imported_files))
        if ENABLE_FILE_SECURITY_SCAN:
            success_message = "已通过安全扫描并导入 {} 个文件。".format(
                len(imported_files)
            )
        QMessageBox.information(
            parent,
            "文件导入成功",
            success_message,
        )
    return imported_files


def select_and_scan_files(
    parent,
    dialog_title,
    file_filter="All Files (*.*)",
    selection_validator=None,
):
    """选择并安全扫描多个文件，但不复制、覆盖或删除任何源文件。"""
    file_paths, _selected_filter = QFileDialog.getOpenFileNames(
        parent, dialog_title, "", file_filter
    )
    if not file_paths:
        return []

    if selection_validator is not None:
        try:
            selection_validator(file_paths)
        except ValueError as exc:
            show_warning_dialog(parent, "文件选择失败", str(exc))
            return []

    if ENABLE_FILE_SECURITY_SCAN:
        scanner = FileScanner()
        progress_dialog = _show_scan_progress(parent, total_count=len(file_paths))
        blocked_file = ""
        blocked_result = None
        try:
            for index, file_path in enumerate(file_paths, start=1):
                _update_scan_progress(
                    progress_dialog,
                    file_path,
                    index=index,
                    total_count=len(file_paths),
                )
                scan_result = scanner.scan_file_detail(file_path)
                if not scan_result.is_clean:
                    blocked_file = file_path
                    blocked_result = scan_result
                    break
        finally:
            _close_scan_progress(progress_dialog)

        if blocked_result is not None:
            show_scan_blocked_message(parent, blocked_file, blocked_result)
            return []

    return file_paths


# todo start: stk - 独立安全扫描入口
def select_and_scan_files_with_results(parent, dialog_title="选择需要安全扫描的文件", file_filter="All Files (*.*)"):
    """选择一个或多个文件，并使用随盘 ClamAV 完成安全扫描。

    此入口只提供扫描结果，不复制文件、不改变导入目录，也不修改当前配置。
    """
    file_paths, _selected_filter = QFileDialog.getOpenFileNames(
        parent,
        dialog_title,
        "",
        file_filter,
    )
    if not file_paths:
        return []

    scanner = FileScanner()
    scan_results = []
    progress_dialog = _show_scan_progress(parent, total_count=len(file_paths))
    try:
        for index, file_path in enumerate(file_paths, start=1):
            _update_scan_progress(
                progress_dialog,
                file_path,
                index=index,
                total_count=len(file_paths),
            )
            scan_results.append((file_path, scanner.scan_file_detail(file_path)))
    finally:
        _close_scan_progress(progress_dialog)

    blocked_results = [
        (file_path, result)
        for file_path, result in scan_results
        if not result.is_clean
    ]
    if blocked_results:
        infected_files = [
            os.path.basename(file_path)
            for file_path, result in blocked_results
            if result.status == INFECTED
        ]
        failed_results = [
            (file_path, result)
            for file_path, result in blocked_results
            if result.status != INFECTED
        ]

        message_parts = []
        if infected_files:
            message_parts.append(
                "检测到病毒或可疑威胁：\n" + "\n".join(infected_files)
            )
        if failed_results:
            failed_lines = [
                "{}：{}".format(os.path.basename(file_path), result.message)
                for file_path, result in failed_results
            ]
            message_parts.append("以下文件未完成安全扫描：\n" + "\n".join(failed_lines))

        message_parts.append("未通过安全扫描的文件不应导入或使用。")
        title = "安全扫描未通过" if infected_files else "安全扫描失败"
        dialog_func = show_error_dialog if infected_files else show_warning_dialog
        dialog_func(parent, title, "\n\n".join(message_parts))
        return scan_results

    QMessageBox.information(
        parent,
        "安全扫描完成",
        "已完成 {} 个文件的安全扫描，未检测到病毒或可疑威胁。".format(
            len(scan_results)
        ),
    )
    return scan_results
# todo end: stk - 独立安全扫描入口
