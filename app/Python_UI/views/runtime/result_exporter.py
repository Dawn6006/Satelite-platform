# -*- coding: utf-8 -*-
"""Open performance-analysis result files from the UI."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
import importlib.util
import json
import re
import shutil
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

# 修改标注【结果图下载】：新增 QBuffer、QIODevice、QSaveFile，用于读取原图和完整保存图片。
from PyQt5.QtCore import QBuffer, QIODevice, QSaveFile, Qt, QThread, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QImageReader, QPixmap
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,  # 修改标注【结果图下载】：选择保存位置和文件名。
    QHBoxLayout,  # 修改标注【结果图下载】：横向排列下载与 Close/Next 按钮。
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,  # 修改标注【结果图下载】：创建下载按钮。
    QScrollArea,
    QSizePolicy,  # 修改标注【结果图下载】：限制按钮盒宽度，让两个按钮紧挨排列。
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..components.message_dialog import show_error_dialog, show_warning_dialog


class ImageResultDialog(QDialog):
    """Display a generated result picture inside the application."""

    MAX_IMAGE_WIDTH = 1600
    MAX_IMAGE_HEIGHT = 1000

    def __init__(self, image_path: Path, title: str, parent=None, show_next=False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        available_geometry = self.screen().availableGeometry()
        max_image_width = min(
            self.MAX_IMAGE_WIDTH,
            max(800, int(available_geometry.width() * 0.94) - 48),
        )
        max_image_height = min(
            self.MAX_IMAGE_HEIGHT,
            max(600, int(available_geometry.height() * 0.90) - 96),
        )

        # 修改标注【结果图下载】开始：缓存原文件名及原始 PNG 数据，预览与下载使用同一份图片。
        self._image_file_name = image_path.name
        self._image_bytes = image_path.read_bytes()
        image_buffer = QBuffer()
        image_buffer.setData(self._image_bytes)
        image_buffer.open(QIODevice.ReadOnly)
        reader = QImageReader(image_buffer)
        # 修改标注【结果图下载】结束：替换原先按文件路径直接读取预览的方式。
        reader.setAutoTransform(True)
        image_size = reader.size()
        if image_size.isValid():
            reader.setScaledSize(
                image_size.scaled(
                    max_image_width,
                    max_image_height,
                    Qt.KeepAspectRatio,
                )
            )
        image = reader.read()
        if image.isNull():
            raise ValueError("无法读取结果图片：{0}".format(reader.errorString()))

        image_label = QLabel()
        image_label.setAlignment(Qt.AlignCenter)
        image_label.setPixmap(QPixmap.fromImage(image))

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setAlignment(Qt.AlignCenter)
        scroll_area.setWidget(image_label)

        result_buttons = QDialogButtonBox()
        # 修改标注【结果图下载】：固定按钮盒的尺寸策略，防止其拉伸导致下载按钮远离 Close/Next。
        result_buttons.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        if show_next:
            next_button = result_buttons.addButton("Next", QDialogButtonBox.AcceptRole)
            next_button.clicked.connect(self.accept)
        else:
            close_button = result_buttons.addButton(QDialogButtonBox.Close)
            close_button.clicked.connect(self.reject)

        # 修改标注【结果图下载】开始：创建下载按钮并绑定当前图片的保存方法。
        download_button = QPushButton("下载")
        download_button.clicked.connect(self._download_image)

        button_row = QHBoxLayout()
        button_row.setSpacing(8)  # 修改标注【结果图下载】：按钮之间保持 8 像素间距。
        button_row.addStretch()
        button_row.addWidget(download_button)
        button_row.addWidget(result_buttons)
        # 修改标注【结果图下载】结束：下载按钮位于 Close/Next 左侧，整体靠右。

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.addWidget(scroll_area, 1)
        # 修改标注【结果图下载】：原先直接添加 result_buttons，现改为添加整行按钮。
        layout.addLayout(button_row)

        self.resize(
            image.width() + 48,
            image.height() + 96,
        )

    # 修改标注【结果图下载】开始：新增下载方法，供链路质量各指标和端到端时延图片使用。
    def _download_image(self):
        dialog = QFileDialog(self, "保存结果图片", str(Path.home()))
        dialog.setAcceptMode(QFileDialog.AcceptSave)
        dialog.setNameFilter("PNG 图片 (*.png)")
        dialog.setDefaultSuffix("png")
        dialog.selectFile(self._image_file_name)
        if dialog.exec_() != QDialog.Accepted:
            return

        # 修改标注【结果图下载】：保存窗口确认后，检查用户指定的 PNG 文件名。
        destination = Path(dialog.selectedFiles()[0])
        if destination.suffix.lower() != ".png":
            show_error_dialog(self, "图片下载失败", "请使用 .png 文件扩展名。")
            return

        # 修改标注【结果图下载】：先写临时文件，完整写入后提交；失败时显示原因。
        output = QSaveFile(str(destination))
        if not output.open(QIODevice.WriteOnly):
            show_error_dialog(self, "图片下载失败", output.errorString())
            return
        if output.write(self._image_bytes) != len(self._image_bytes):
            error = output.errorString()
            output.cancelWriting()
            show_error_dialog(self, "图片下载失败", error)
            return
        if not output.commit():
            show_error_dialog(self, "图片下载失败", output.errorString())
            return

        QMessageBox.information(self, "图片下载成功", f"已保存到：\n{destination}")
    # 修改标注【结果图下载】结束。


class FullTextItemDelegate(QStyledItemDelegate):
    """Paint table text without replacing the end with an ellipsis."""

    def paint(self, painter, option, index):
        full_text_option = QStyleOptionViewItem(option)
        full_text_option.textElideMode = Qt.ElideNone
        super().paint(painter, full_text_option, index)


class CsvTableResultDialog(QDialog):
    """Display a CSV result file as an in-app table."""

    HEADER_LABELS = {
        "time_index": "仿真时间",
        "source_node_id": "发送节点编号",
        "source_node_type": "发送节点类型",
        "target_node_id": "接收节点编号",
        "target_node_type": "接收节点类型",
        "total_path": "完整路径",
        "source_flying_terminal_ttc_station_id": "发送端飞行终端接入测控站",
        "target_flying_terminal_ttc_station_id": "接收端飞行终端接入测控站",
    }

    def __init__(self, csv_path: Path, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        rows = self._read_csv_rows(csv_path)
        table = QTableWidget()
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setItemDelegate(FullTextItemDelegate(table))
        table.setColumnCount(max((len(row) for row in rows), default=0))
        table.setRowCount(max(len(rows) - 1, 0))

        headers = rows[0] if rows else []
        if rows:
            table.setHorizontalHeaderLabels(
                [self.HEADER_LABELS.get(name, name) for name in headers]
            )
            for row_index, row in enumerate(rows[1:]):
                for column_index, value in enumerate(row):
                    item = QTableWidgetItem(value)
                    header_name = (
                        headers[column_index].strip().lower().replace("_", " ")
                        if column_index < len(headers)
                        else ""
                    )
                    if header_name == "total path":
                        item.setToolTip(value)
                    table.setItem(row_index, column_index, item)

        table.setWordWrap(False)
        table.setTextElideMode(Qt.ElideNone)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setStretchLastSection(False)
        table.resizeColumnsToContents()
        has_total_path_column = False
        for column_index, header_text in enumerate(headers):
            normalized_header = header_text.strip().lower().replace("_", " ")
            if normalized_header == "total path":
                has_total_path_column = True
                # Keep the complete path column wide enough for normal paths;
                # longer paths remain fully accessible through horizontal scrolling.
                header.setSectionResizeMode(column_index, QHeaderView.Interactive)
                table.setColumnWidth(column_index, max(table.columnWidth(column_index), 720))
        table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarAlwaysOn if has_total_path_column else Qt.ScrollBarAsNeeded
        )
        table.verticalHeader().setVisible(False)

        close_buttons = QDialogButtonBox(QDialogButtonBox.Close)
        close_buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.addWidget(table, 1)
        layout.addWidget(close_buttons)
        self.resize(1200, 720)

    @staticmethod
    def _read_csv_rows(csv_path: Path):
        last_error = None
        for encoding in ("utf-8-sig", "gbk"):
            try:
                with csv_path.open("r", encoding=encoding, newline="") as handle:
                    return [list(row) for row in csv.reader(handle)]
            except UnicodeDecodeError as exc:
                last_error = exc
        if last_error is not None:
            raise last_error
        return []


@dataclass(frozen=True)
class ResultExportSpec:
    label: str
    base_dir: str
    patterns: Sequence[str]
    enabled: bool = False


class LinkQualityBatchExportThread(QThread):
    """从已有 CSV 串行生成图片，不启动仿真或打开图片窗口。"""

    progress_signal = pyqtSignal(int, int, str)
    USER_DIRS = {
        "固定终端": "Fixed_Terminal",
        "飞行终端": "Flying_Terminal",
        "测控站": "TTC_Station",
    }
    PICTURE_SPECS = (
        ("带宽", "占用带宽.png", "plot_and_save_terminal_bandwidth", "Quality", {}),
        ("信息速率", "信息速率.png", "plot_and_save_terminal_information_rate", "Quality", {}),
        *(
            (
                "系统支持最大信息速率", f"系统支持最大信息速率_{label}.png",
                "plot_and_save_system_max_rate", "System_Max_Rate", {"link": link},
            )
            for link, label in (("service_uplink", "业务上行"), ("service_downlink", "业务下行"))
        ),
        ("链路余量", "链路余量.png", "plot_and_save_terminal_link_margin", "Quality", {}),
        ("误码率", "误码率.png", "plot_and_save_terminal_ber", "Quality", {}),
        ("传输时延", "传播时延.png", "plot_and_save_propagation_delay", "Quality", {}),
        (
            "通信连续性及建链时间", "通信连续性及建链时间.png",
            "plot_and_save_link_service_timeline", "Link_Service_Timeline", {"mode": "continuity"},
        ),
        ("动态适应性", "载噪比.png", "plot_and_save_dynamic_snr", "Quality", {}),
        ("动态适应性", "链路可用性.png", "plot_and_save_dynamic_availability", "Quality", {}),
        (
            "动态适应性", "链路持续时间.png",
            "plot_and_save_link_service_timeline", "Link_Service_Timeline", {"mode": "continuity"},
        ),
    )

    def __init__(self, project_root, destination, users, analysis_time="", parent=None):
        super().__init__(parent)
        self.project_root = Path(project_root)
        self.destination = Path(destination)
        self.users = tuple(dict.fromkeys((str(kind), str(user_id)) for kind, user_id in users))
        self.analysis_time = analysis_time
        self.result = {}

    def cancel(self):
        self.requestInterruption()

    def _load_drawer(self):
        path = self.project_root / "Result_Display/Performance_Results/performance_quality_drawer.py"
        spec = importlib.util.spec_from_file_location("link_quality_batch_drawer", path)
        if spec is None or spec.loader is None:
            raise RuntimeError("无法加载链路质量结果绘图脚本。")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def _write_report(self):
        result = self.result
        pending = result["total"] - len(result["items"])
        lines = [
            "链路质量评估批量下载说明",
            "最近一次成功分析时间：{}".format(self.analysis_time or "未记录"),
            "本次下载时间：{}".format(datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            "下载最近一次成功分析的结果；修改配置后请重新分析。",
            "成功：{}张；跳过：{}项；失败：{}项；未处理：{}项。".format(
                result["success"], result["skipped"], result["failed"], pending
            ),
            "已取消：{}".format("是" if result["cancelled"] else "否"),
            "",
        ]
        if result["error"]:
            lines.append("停止原因：{}".format(result["error"]))
        for item in result["items"]:
            lines.append("[{}] {}：{}".format(item["status"], item["label"], item["detail"]))
        report_path = Path(result["output_dir"]) / "下载说明.txt"
        report_path.write_text("\n".join(lines), encoding="utf-8-sig")
        result["report_path"] = str(report_path)

    def run(self):
        self.result = {
            "total": len(self.users) * len(self.PICTURE_SPECS),
            "success": 0, "skipped": 0, "failed": 0,
            "cancelled": False, "error": "", "output_dir": "",
            "report_path": "", "items": [],
        }
        result = self.result
        try:
            if not self.users:
                raise ValueError("界面没有可供下载的用户。")
            for kind, user_id in self.users:
                if kind not in self.USER_DIRS or not user_id.isascii() or not user_id.isdigit():
                    raise ValueError("无效的界面用户：{} {}".format(kind, user_id))
            self.destination.mkdir(parents=True, exist_ok=True)
            output_dir = self.destination / (
                "链路质量评估_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            )
            output_dir.mkdir(exist_ok=False)
            result["output_dir"] = str(output_dir)
            drawer = self._load_drawer()
            self.progress_signal.emit(0, result["total"], "正在准备批量下载...")
            for kind, user_id in self.users:
                terminal_dir = self.USER_DIRS[kind]
                terminal_id = "{}_{}".format(terminal_dir, user_id)
                for metric, filename, function_name, source_dir, kwargs in self.PICTURE_SPECS:
                    if self.isInterruptionRequested():
                        break
                    label = "{}{} / {} / {}".format(kind, user_id, metric, filename)
                    self.progress_signal.emit(len(result["items"]), result["total"], "正在保存：" + label)
                    csv_path = self.project_root / "Output_Files" / source_dir / terminal_dir / (terminal_id + ".csv")
                    item = {"label": label, "status": "", "detail": ""}
                    if not csv_path.is_file():
                        result["skipped"] += 1
                        item.update(status="跳过", detail="缺少分析结果：{}".format(csv_path))
                    else:
                        existing_figures = set(drawer.plt.get_fignums())
                        try:
                            metric_dir = output_dir / kind / (kind + user_id) / metric
                            generated = Path(getattr(drawer, function_name)(csv_path, terminal_id, metric_dir, **kwargs))
                            if not generated.is_file() or generated.resolve().parent != metric_dir.resolve():
                                raise RuntimeError("绘图函数未在指定目录生成图片。")
                            saved_path = generated.replace(metric_dir / filename)
                            result["success"] += 1
                            item.update(status="成功", detail=str(saved_path.relative_to(output_dir)))
                        except OSError as exc:
                            result["failed"] += 1
                            item.update(status="失败", detail=str(exc))
                            result["error"] = "读取或保存文件失败，已停止下载：{}".format(exc)
                        except Exception as exc:
                            result["failed"] += 1
                            item.update(status="失败", detail=str(exc))
                        finally:
                            for figure_id in set(drawer.plt.get_fignums()) - existing_figures:
                                drawer.plt.close(figure_id)
                    result["items"].append(item)
                    self.progress_signal.emit(len(result["items"]), result["total"], label)
                    if result["error"]:
                        break
                if self.isInterruptionRequested() or result["error"]:
                    break
            result["cancelled"] = self.isInterruptionRequested()
        except Exception as exc:
            result["error"] = str(exc)
        finally:
            if result["output_dir"]:
                try:
                    self._write_report()
                except OSError as exc:
                    result["error"] += "\n无法保存下载说明：{}".format(exc)


class AntennaPatternBatchDownloadThread(QThread):
    """按本次分析清单原样复制矩阵，不执行分析或绘图。"""

    progress_signal = pyqtSignal(int, int, str)

    def __init__(self, results, destination, parent=None):
        super().__init__(parent)
        self.inputs = dict(results, files=[dict(item) for item in results["files"]])
        self.destination = Path(destination)
        self.result = {}

    def cancel(self):
        self.requestInterruption()

    def run(self):
        self.result = {
            "output_dir": "", "copied": [], "failed": [], "cancelled": False,
            "error": "", "missing": list(self.inputs["missing"]),
            "total": len(self.inputs["files"]),
        }
        result = self.result
        try:
            PerformanceResultExporter.validate_antenna_download_inputs(self.inputs)
            output_dir = self.destination / (
                "天线方向图评估_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            )
            output_dir.mkdir(parents=True, exist_ok=False)
            result["output_dir"] = str(output_dir)
            self.progress_signal.emit(0, result["total"], "正在准备下载...")
            for index, item in enumerate(self.inputs["files"]):
                if self.isInterruptionRequested():
                    break
                self.progress_signal.emit(index, result["total"], "正在保存：" + item["label"])
                try:
                    source = Path(item["path"])
                    if PerformanceResultExporter._result_file_signature(source) != item["signature"]:
                        raise ValueError("文件已删除或改变，请重新分析后下载。")
                    target_dir = output_dir / self.inputs["system_label"] / self.inputs["step_folder"] / item["label"]
                    target_dir.mkdir(parents=True, exist_ok=True)
                    target = target_dir / source.name
                    shutil.copy2(str(source), str(target))
                    if PerformanceResultExporter._result_file_signature(source) != item["signature"]:
                        raise ValueError("文件在复制期间发生变化，请重新分析后下载。")
                    result["copied"].append(str(target))
                except ValueError as exc:
                    result["failed"].append("{}：{}".format(item["label"], exc))
                except OSError as exc:
                    result["failed"].append("{}：{}".format(item["label"], exc))
                    result["error"] = "保存文件失败，已停止下载：{}".format(exc)
                self.progress_signal.emit(index + 1, result["total"], item["label"])
                if result["error"]:
                    break
            result["cancelled"] = self.isInterruptionRequested()
        except Exception as exc:
            result["error"] = str(exc)


class PerformanceResultExporter:
    """Find and open performance analysis output files."""

    RESULT_EXPORT_SPECS = {
        "link_quality": ResultExportSpec(
            label="链路质量评估",
            base_dir="Output_Files/Performance_Result_Pictures/Performance_Quality_Pictures",
            patterns=("*.png",),
            enabled=True,
        ),
        "end_to_end": ResultExportSpec(
            label="端到端性能评估",
            base_dir="Output_Files/Performance_Result_Pictures/End_to_End_Performance_Pictures",
            patterns=("*.png",),
            enabled=True,
        ),
        "coverage": ResultExportSpec(
            label="覆盖性能评估",
            base_dir="Output_Files/Coverage",
            patterns=("*.txt",),
            enabled=False,
        ),
        "coverage_region": ResultExportSpec(
            label="区域覆盖性",
            base_dir="Output_Files/Coverage",
            patterns=("*",),
            enabled=True,
        ),
        "coverage_route_visibility": ResultExportSpec(
            label="航线可见性",
            base_dir="Output_Files/Access/Flying_Terminal",
            patterns=("*.png",),
            enabled=True,
        ),
        "antenna_pattern": ResultExportSpec(
            label="天线方向图评估",
            base_dir="Output_Files/Antenna_Pattern/Analysis_Results",
            patterns=("*_antenna_pattern.csv",),
            enabled=True,
        ),
    }

    def __init__(self, project_root: Path):
        self.project_root = Path(project_root)

    def capture_antenna_download_inputs(self, config):
        systems = tuple(dict.fromkeys(config.get("_enabled_system_keys", ())))
        system_labels = {"system1": "系统1", "system2": "系统2", "system3": "系统3", "system4": "系统4"}
        if len(systems) != 1 or systems[0] not in system_labels:
            raise ValueError("无法确定本次天线方向图评估的唯一系统。")
        step = float(config.get("output_angle_step", config.get("output_angle_step_deg", "")))
        if step not in (0.5, 1.0):
            raise ValueError("方向图角度间隔只能为1或0.5度。")
        terminal_ids = [Path(path).stem for path in config.get("trajectory_attitude_files", ())]
        if not terminal_ids or any(re.fullmatch(r"Flying_Terminal_(0|[1-9][0-9]*)", name) is None for name in terminal_ids):
            raise ValueError("无法确定本次导入的飞行终端清单。")
        if len(set(terminal_ids)) != len(terminal_ids):
            raise ValueError("本次导入的飞行终端编号重复。")
        terminal_ids.sort(key=lambda name: int(name.rsplit("_", 1)[1]))
        step_tag = "1deg" if step == 1.0 else "0p5deg"
        result_dir = self.project_root / "Output_Files/Antenna_Pattern/Analysis_Results"
        files = []
        for terminal_id in terminal_ids:
            path = result_dir / "{}_{}_antenna_pattern.csv".format(terminal_id, step_tag)
            files.append({
                "label": "飞行终端" + terminal_id.rsplit("_", 1)[1],
                "path": str(path), "signature": self._result_file_signature(path),
            })
        return {
            "system_label": system_labels[systems[0]],
            "step_folder": "间隔{}度".format("1" if step == 1.0 else "0.5"),
            "cn0": str(config.get("cn0", "")), "files": files,
        }

    @classmethod
    def complete_antenna_download_inputs(cls, pending):
        files = []
        missing = []
        for item in pending["files"]:
            signature = cls._result_file_signature(item["path"])
            if signature is None:
                missing.append("{}：本次未生成方向图结果".format(item["label"]))
            elif signature == item["signature"]:
                missing.append("{}：结果本次未更新，已排除旧文件".format(item["label"]))
            else:
                files.append(dict(item, signature=signature))
        if not files:
            raise ValueError("本次未生成可下载的方向图结果。\n" + "\n".join(missing))
        return dict(pending, files=files, missing=missing)

    @classmethod
    def validate_antenna_download_inputs(cls, results):
        if not results["files"]:
            raise ValueError("本次没有可下载的方向图结果。")
        for item in results["files"]:
            if cls._result_file_signature(item["path"]) != item["signature"]:
                raise ValueError("{}的结果文件已删除或改变，请重新分析后下载。".format(item["label"]))

    @staticmethod
    def _result_file_signature(path):
        try:
            info = Path(path).stat()
        except FileNotFoundError:
            return None
        if not Path(path).is_file():
            return None
        return info.st_mtime_ns, info.st_size

    def capture_coverage_png_inputs(self, config, analysis_kind):
        if analysis_kind == "region":
            lat_min = int(float(config["latitude_range_min"]))
            lat_max = int(float(config["latitude_range_max"]))
            lon_min = int(float(config["longitude_range_min"]))
            lon_max = int(float(config["longitude_range_max"]))
            directory = self.project_root / "Output_Files/Coverage"
            pattern = "coverage_*_N*_lat_{}_{}_lon_{}_{}_percent_coverage.png".format(
                lat_min, lat_max, lon_min, lon_max
            )
            category = "区域覆盖性评估"
            subfolder = ""
        elif analysis_kind == "route_visibility":
            terminal_id = str(config.get("mobile_terminal_id", "")).strip()
            if re.fullmatch(r"Flying_Terminal_(0|[1-9][0-9]*)", terminal_id) is None:
                raise ValueError("无法确定本次航线分析的飞行终端。")
            directory = self.project_root / "Output_Files/Access/Flying_Terminal"
            pattern = terminal_id + "_individual_strand_access.png"
            category = "航线可见性评估"
            subfolder = terminal_id
        else:
            raise ValueError("不支持的覆盖性能评估类型。")
        status_path = directory / "route_visibility_status.json"
        return {
            "kind": analysis_kind, "directory": str(directory), "pattern": pattern,
            "category": category, "subfolder": subfolder,
            "before": {
                str(path): self._result_file_signature(path)
                for path in directory.glob(pattern) if path.is_file()
            },
            "status_before": self._result_file_signature(status_path)
            if analysis_kind == "route_visibility" else None,
        }

    @classmethod
    def complete_coverage_png_inputs(cls, pending):
        directory = Path(pending["directory"])
        if pending["kind"] == "route_visibility":
            status_path = directory / "route_visibility_status.json"
            signature = cls._result_file_signature(status_path)
            if signature is not None and signature != pending["status_before"]:
                status = json.loads(status_path.read_text(encoding="utf-8-sig"))
                if status.get("status") == "no_visible_satellites":
                    raise ValueError(status.get("message") or "本次无可见卫星，未生成可下载的PNG结果。")
        files = []
        excluded = []
        for path in sorted(directory.glob(pending["pattern"])):
            signature = cls._result_file_signature(path)
            if signature is None:
                continue
            if signature == pending["before"].get(str(path)):
                excluded.append(path.name)
            else:
                files.append({"path": str(path), "signature": signature})
        if not files:
            raise ValueError("本次未生成或更新可下载的PNG图片，不使用历史图片代替。")
        return {
            "category": pending["category"], "subfolder": pending["subfolder"],
            "files": files, "excluded": excluded,
        }

    @classmethod
    def validate_coverage_png_inputs(cls, results):
        if not results["files"]:
            raise ValueError("本次没有可下载的PNG图片。")
        for item in results["files"]:
            path = Path(item["path"])
            if path.suffix.lower() != ".png" or cls._result_file_signature(path) != item["signature"]:
                raise ValueError("本次图片已删除或改变，请重新分析后下载：{}".format(path.name))

    @classmethod
    def copy_coverage_png_download(cls, results, destination):
        cls.validate_coverage_png_inputs(results)
        output_dir = Path(destination) / (
            results["category"] + "_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        )
        output_dir.mkdir(parents=True, exist_ok=False)
        target_dir = output_dir / results["subfolder"] if results["subfolder"] else output_dir
        copied = []
        for item in results["files"]:
            try:
                cls.validate_coverage_png_inputs(results)
                source = Path(item["path"])
                target_dir.mkdir(parents=True, exist_ok=True)
                target = target_dir / source.name
                shutil.copy2(str(source), str(target))
                if cls._result_file_signature(source) != item["signature"]:
                    raise ValueError("图片在复制期间发生变化，请重新分析后下载。")
                copied.append(str(target))
            except (OSError, ValueError) as exc:
                return {"output_dir": str(output_dir), "copied": copied, "error": str(exc)}
        return {"output_dir": str(output_dir), "copied": copied, "error": ""}

    def _access_rate_images(self, source, target):
        folder = self.project_root / "Output_Files/Performance_Result_Pictures/Route_Access_Rate_Pictures"
        names = [re.sub(r"[^A-Za-z0-9_.-]+", "_", node).strip("_") or "route"
                 for node in (source, target)]
        return [
            (label + "接入最大速率", folder / f"{names[0]}_to_{names[1]}_{role}_access_rate.png")
            for role, label in (("source", "发送端"), ("target", "接收端"))
        ]

    def capture_end_to_end_download_inputs(self, source, target):
        source = str(source or "").strip()
        target = str(target or "").strip()
        if not source or not target:
            raise ValueError("无法确定本次分析的发送节点和接收节点。")
        source_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", source).strip("_") or "route"
        target_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", target).strip("_") or "route"
        files = (
            ("最优路径", self.project_root / "Output_Files/Route_Results/ui_route_result.csv"),
            (
                "时延",
                self.project_root / "Output_Files/Performance_Result_Pictures/End_to_End_Performance_Pictures"
                / "{}_to_{}_delay.png".format(source_name, target_name),
            ),
            *self._access_rate_images(source, target),
        )
        return {
            "pair_folder": "{}_至_{}".format(source_name, target_name),
            "files": [
                {"label": label, "path": str(path), "signature": self._result_file_signature(path),
                 "optional": label.endswith("接入最大速率")}
                for label, path in files
            ],
        }

    @classmethod
    def complete_end_to_end_download_inputs(cls, pending):
        files = []
        problems = []
        for item in pending["files"]:
            signature = cls._result_file_signature(item["path"])
            # 地面站等端点可能没有速率图，只收录本次新生成的图片。
            if item.get("optional") and signature in (None, item["signature"]):
                continue
            if signature is None:
                problems.append("{}文件未生成：{}".format(item["label"], item["path"]))
            elif signature == item["signature"]:
                problems.append("{}文件本次未更新，不能下载旧结果：{}".format(item["label"], item["path"]))
            else:
                files.append(dict(item, signature=signature))
        if problems:
            raise ValueError("\n".join(problems))
        return {"pair_folder": pending["pair_folder"], "files": files}

    @classmethod
    def validate_end_to_end_download_inputs(cls, results):
        for item in results["files"]:
            signature = cls._result_file_signature(item["path"])
            if signature is None or signature != item["signature"]:
                raise ValueError("{}文件已删除或改变，请重新分析后下载：{}".format(item["label"], item["path"]))

    @classmethod
    def copy_end_to_end_download(cls, results, destination):
        cls.validate_end_to_end_download_inputs(results)
        output_dir = Path(destination) / (
            "端到端性能评估_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        )
        output_dir.mkdir(parents=True, exist_ok=False)
        copied = []
        for item in results["files"]:
            try:
                cls.validate_end_to_end_download_inputs(results)
                source = Path(item["path"])
                target_dir = output_dir / results["pair_folder"] / item["label"]
                target_dir.mkdir(parents=True, exist_ok=True)
                target = target_dir / source.name
                shutil.copy2(str(source), str(target))
                if cls._result_file_signature(source) != item["signature"]:
                    raise ValueError("{}文件复制期间发生变化，请重新分析后下载。".format(item["label"]))
                copied.append(str(target))
            except (OSError, ValueError) as exc:
                return {
                    "output_dir": str(output_dir), "copied": copied,
                    "error": "{}复制失败：{}".format(item["label"], exc),
                }
        return {"output_dir": str(output_dir), "copied": copied, "error": ""}

    def open_latest(
        self,
        section_key: str,
        parent=None,
        section_config: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Open the newest exported result file for one performance section."""
        spec = self.RESULT_EXPORT_SPECS.get(section_key)
        if spec is None:
            QMessageBox.warning(parent, "结果展示", "当前页面结果展示暂未接入。")
            return

        if not spec.enabled:
            QMessageBox.information(parent, f"{spec.label}结果展示", "当前页面结果展示暂未接入。")
            return

        if section_key == "link_quality":
            self._draw_and_open_link_quality_result(section_config or {}, parent)
            return
        if section_key == "end_to_end":
            self._open_end_to_end_result(section_config or {}, parent)
            return
        if section_key == "antenna_pattern":
            self._open_antenna_pattern_result_folder(parent)
            return

        result_dir = self.project_root / spec.base_dir
        if not result_dir.exists():
            show_warning_dialog(
                parent,
                f"{spec.label}结果展示",
                f"未找到{spec.label}结果目录，请先完成分析。\n\n{result_dir}",
            )
            return

        result_file = self._latest_file(result_dir, spec.patterns)
        if result_file is None:
            is_route_empty_result = (
                section_key == "coverage_route_visibility"
                and self._show_route_visibility_empty_result(result_dir, parent)
            )
            if is_route_empty_result:
                return
            show_warning_dialog(
                parent,
                f"{spec.label}结果展示",
                f"未找到{spec.label}结果文件，请先完成分析。",
            )
            return

        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(result_file))):
            show_error_dialog(
                parent,
                f"{spec.label}结果展示",
                f"系统无法打开该文件：\n{result_file}",
            )

    @staticmethod
    def _show_route_visibility_empty_result(result_dir: Path, parent) -> bool:
        """显示最近一次航线分析的正常空结果；无状态记录时交回通用处理。"""
        status_path = result_dir / "route_visibility_status.json"
        if not status_path.is_file():
            return False
        try:
            status_data = json.loads(status_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return False
        if status_data.get("status") != "no_visible_satellites":
            return False
        message = str(status_data.get("message") or "").strip()
        if not message:
            return False
        QMessageBox.information(parent, "航线可见性结果展示", message)
        return True

    def _draw_and_open_link_quality_result(self, section_config, parent) -> None:
        """Generate the selected link-quality chart and open the PNG."""
        drawer_path = (
            self.project_root
            / "Result_Display"
            / "Performance_Results"
            / "performance_quality_drawer.py"
        )
        if not drawer_path.is_file():
            show_error_dialog(
                parent,
                "链路质量评估结果展示失败",
                f"结果绘图脚本不存在：\n{drawer_path}",
            )
            return

        try:
            module_spec = importlib.util.spec_from_file_location(
                "performance_quality_drawer_runtime",
                drawer_path,
            )
            if module_spec is None or module_spec.loader is None:
                raise RuntimeError("无法加载链路质量结果绘图脚本。")
            drawer_module = importlib.util.module_from_spec(module_spec)
            module_spec.loader.exec_module(drawer_module)

            result_value = drawer_module.draw_performance_quality_result(
                metric_selection=section_config.get("result_metric_selection", ""),
                user_type=section_config.get("result_user_type", ""),
                user_id=section_config.get("result_user_id", ""),
            )
            if isinstance(result_value, (str, Path)):
                result_paths = [Path(result_value)]
            else:
                result_paths = [Path(path) for path in result_value]
        except Exception as exc:
            show_error_dialog(
                parent,
                "链路质量评估结果展示失败",
                f"生成链路质量结果图失败：\n{exc}",
            )
            return

        if not result_paths:
            show_error_dialog(
                parent,
                "链路质量评估结果展示失败",
                "结果绘图函数没有返回任何结果图片。",
            )
            return

        missing_paths = [path for path in result_paths if not path.is_file()]
        if missing_paths:
            show_error_dialog(
                parent,
                "链路质量评估结果展示失败",
                "结果图生成后未找到文件：\n{0}".format(
                    "\n".join(str(path) for path in missing_paths)
                ),
            )
            return

        for index, result_path in enumerate(result_paths, start=1):
            title = "链路质量评估结果展示"
            if len(result_paths) > 1:
                title = "{} ({}/{})".format(title, index, len(result_paths))
            try:
                self._show_image_result(
                    result_path,
                    parent,
                    title,
                    show_next=index < len(result_paths),
                )
            except Exception as exc:
                show_error_dialog(
                    parent,
                    "链路质量评估结果展示失败",
                    "无法显示链路质量结果图：\n{0}\n\n{1}".format(result_path, exc),
                )
                return

    def _open_end_to_end_result(self, section_config, parent) -> None:
        metric_selection = str(section_config.get("result_metric_selection", "") or "").strip()
        if metric_selection == "接入最大速率":
            source = str(section_config.get("sender_node_id") or "").strip()
            target = str(section_config.get("receiver_node_id") or "").strip()
            images = [(label, path) for label, path in self._access_rate_images(source, target)
                      if path.is_file()]
            if not images:
                show_warning_dialog(parent, "端到端性能评估结果展示",
                                    "未找到当前收发节点的接入最大速率图，请确认节点并完成端到端性能评估。")
                return
            for index, (label, path) in enumerate(images):
                try:
                    dialog = ImageResultDialog(path, label + "结果展示", parent,
                                               show_next=index + 1 < len(images))
                    if dialog.exec_() != QDialog.Accepted:
                        break
                except Exception as exc:
                    show_error_dialog(parent, "端到端性能评估结果展示失败",
                                      f"无法显示{label}图：\n{path}\n\n{exc}")
                    break
            return
        if metric_selection == "最优路径":
            result_file = self.project_root / "Output_Files" / "Route_Results" / "ui_route_result.csv"
            if not result_file.is_file():
                show_warning_dialog(
                    parent,
                    "端到端性能评估结果展示",
                    "未找到最优路径结果文件，请先完成端到端性能评估。",
                )
                return
            try:
                CsvTableResultDialog(result_file, "端到端最优路径结果展示", parent).exec_()
            except Exception as exc:
                show_error_dialog(
                    parent,
                    "端到端性能评估结果展示失败",
                    f"无法显示最优路径结果表：\n{result_file}\n\n{exc}",
                )
            return

        result_dir = self.project_root / "Output_Files" / "Performance_Result_Pictures" / "End_to_End_Performance_Pictures"
        if not result_dir.exists():
            show_warning_dialog(
                parent,
                "端到端性能评估结果展示",
                "未找到时延结果目录，请先完成端到端性能评估。",
            )
            return
        result_file = self._latest_file(result_dir, ("*.png",))
        if result_file is None:
            show_warning_dialog(
                parent,
                "端到端性能评估结果展示",
                "未找到时延结果图片，请先完成端到端性能评估。",
            )
            return
        try:
            self._show_image_result(result_file, parent, "端到端时延结果展示")
        except Exception as exc:
            show_error_dialog(
                parent,
                "端到端性能评估结果展示失败",
                f"无法显示时延结果图：\n{result_file}\n\n{exc}",
            )

    def _open_antenna_pattern_result_folder(self, parent) -> None:
        """打开本次天线方向图评估生成的全部结果文件。"""
        result_dir = (
            self.project_root
            / "Output_Files"
            / "Antenna_Pattern"
            / "Analysis_Results"
        )
        result_files = [
            path
            for path in result_dir.glob("*_antenna_pattern.csv")
            if path.is_file()
        ]

        if not result_files:
            show_warning_dialog(
                parent,
                "天线方向图评估结果展示",
                "未找到天线方向图评估结果文件，请先完成天线方向图评估。",
            )
            return

        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(result_dir))):
            show_error_dialog(
                parent,
                "天线方向图评估结果展示失败",
                f"系统无法打开结果文件夹：\n{result_dir}",
            )

    @staticmethod
    def _show_image_result(result_path: Path, parent, title: str, show_next=False) -> None:
        dialog = ImageResultDialog(result_path, title, parent, show_next=show_next)
        dialog.exec_()

    @staticmethod
    def _latest_file(result_dir: Path, patterns: Sequence[str]) -> Optional[Path]:
        candidates = []
        for pattern in patterns:
            candidates.extend(path for path in result_dir.glob(pattern) if path.is_file())
        if not candidates:
            return None
        return max(candidates, key=lambda path: path.stat().st_mtime)
