# -*- coding: utf-8 -*-
"""某信息实时更新系统标准主界面。"""

import ast
from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QComboBox,
    QFileDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from Result_Display.Performance_Results.system_display_names import (
    SYSTEM_DISPLAY_NAMES, format_system_display_text, system_display_name,
)

from .components.footer_action_bar import FooterActionBar
from .components.message_dialog import show_error_dialog, show_warning_dialog
from .components.tab_header import TabHeader
from .pages import PerformancePage, ScenarioPage, SituationPage, SystemGeoPage, SystemLeoPage, TerminalPage
from .runtime import (
    AntennaPatternAnalysisThread,
    CoverageAnalysisThread,
    EndToEndAnalysisThread,
    LinkQualityAnalysisThread,
    PerformanceResultExporter,
    RoutePathDisplayThread,
    SceneCreationThread,
    SceneLoadThread,
    UIRunner,
)
from .runtime.config_mapping_utils import UI_CONFIG_ROOT_LABELS, ui_parameter_display_name
from .runtime.ui_config_generator import (
    GROUND_STATION_ANTENNA_NUMBER_FIELDS,
    ground_station_pattern_relative_path,
)
from .runtime.ui_default_values import load_ui_default_values
from .runtime.result_exporter import AntennaPatternBatchDownloadThread, LinkQualityBatchExportThread


UI_STYLE = """
QWidget {
    background-color: #f5f7fa;
    font-family: "Microsoft YaHei", "微软雅黑", Arial, sans-serif;
}

QGroupBox {
    background-color: white;
    border: 1px solid #e1e8ed;
    border-radius: 12px;
    margin-top: 15px;
    padding: 20px 15px 15px 15px;
    font-size: 23px;
    font-weight: bold;
    color: #25384c;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 0 10px;
    font-size: 23px;
    font-weight: bold;
    color: #25384c;
    background-color: white;
}

QLineEdit {
    background-color: #f8f9fa;
    border: 2px solid #e1e8ed;
    border-radius: 6px;
    padding: 8px 12px;
    font-size: 16px;
    color: #2c3e50;
}

QLineEdit:focus {
    background-color: white;
    border: 2px solid #4CAF50;
    outline: none;
}

QLineEdit:hover {
    border: 2px solid #b8c5d0;
}

QComboBox {
    background-color: #f8f9fa;
    border: 2px solid #e1e8ed;
    border-radius: 6px;
    padding: 8px 12px;
    font-size: 14px;
    color: #2c3e50;
}

QComboBox QAbstractItemView {
    font-size: 14px;
}

QComboBox:focus {
    background-color: white;
    border: 2px solid #4CAF50;
    outline: none;
}

QComboBox:hover {
    border: 2px solid #b8c5d0;
}

QComboBox::drop-down {
    border: none;
    width: 26px;
    background: transparent;
}

QComboBox::down-arrow {
    width: 10px;
    height: 10px;
}

QPushButton {
    background-color: #4CAF50;
    color: white;
    border: none;
    border-radius: 6px;
    padding: 10px 20px;
    font-size: 14px;
    font-weight: bold;
    min-width: 100px;
}

QPushButton#secondaryNavButton {
    padding: 4px 6px;
    min-width: 59px;
    max-width: 59px;
    min-height: 18px;
    max-height: 18px;
}

QPushButton#performanceSubpageNavButton {
    padding: 0px 12px;
    min-width: 142px;
    max-width: 142px;
    min-height: 36px;
    max-height: 36px;
}

QPushButton:hover {
    background-color: #45a049;
}

QPushButton:pressed {
    background-color: #3d8b40;
}

QPushButton:disabled {
    background-color: #cccccc;
    color: #666666;
}

QPushButton#importButton {
    background-color: #2196F3;
    color: white;
    font-size: 15px;
}

QPushButton#importButton:hover {
    background-color: #1976D2;
}

QPushButton#importButton:pressed {
    background-color: #1565C0;
}

QPushButton:checked {
    background-color: #4CAF50;
    color: white;
}

QPushButton:!checked {
    background-color: white;
    color: #2c3e50;
    border: 2px solid #e1e8ed;
}

QLabel {
    color: #5a6c7d;
    font-size: 16px;
    background-color: transparent;
}

QLabel#pageTitle {
    color: #1f3247;
    font-size: 30px;
    font-weight: bold;
}

QLabel#pageHint {
    color: #8a97a6;
    font-size: 13px;
}

QLabel#sectionTitle {
    color: #1f3247;
    font-size: 30px;
    font-weight: bold;
}

QLabel#sectionHint {
    color: #8a97a6;
    font-size: 13px;
}

QLabel#subSectionTitle {
    color: #37a34a;
    font-size: 16px;
    font-weight: bold;
    padding-top: 6px;
}

QLabel#majorSubSectionTitle {
    color: #2f80ed;
    font-size: 18px;
    font-weight: bold;
    padding-top: 4px;
}

QGroupBox#beamConfigGroup {
    background-color: transparent;
    border: 1px solid #dfe5eb;
    border-radius: 4px;
    margin-top: 12px;
    padding: 10px;
    font-size: 18px;
    font-weight: bold;
    color: #25384c;
}

QGroupBox#beamConfigGroup::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    background-color: white;
    color: #2f80ed;
    font-size: 18px;
    font-weight: bold;
}

QFrame#beamSectionDivider {
    background-color: #dfe5eb;
    border: none;
    min-height: 1px;
    max-height: 1px;
}

QLabel#antennaNestedTitle {
    color: #37a34a;
    font-size: 16px;
    font-weight: bold;
}

QLabel#terminalSectionTitle {
    color: #25384c;
    font-size: 23px;
    font-weight: bold;
    padding-top: 4px;
}

QLabel#modeSectionTitle {
    color: #a23cc9;
    font-size: 15px;
    font-weight: bold;
    padding-top: 4px;
}

QWidget#fieldCell {
    background-color: transparent;
}

QWidget#transparentPanel {
    background-color: transparent;
}

QWidget#performanceBottomFill {
    background-color: white;
}

QWidget#performanceContentArea {
    background-color: white;
}

QLabel#secondaryBreadcrumb {
    color: #8a97a6;
    font-size: 12px;
}

QRadioButton {
    color: #2c3e50;
    font-size: 16px;
    font-weight: bold;
    spacing: 8px;
    background-color: transparent;
    min-height: 24px;
    padding: 0px;
    margin: 0px;
}

QRadioButton::indicator {
    width: 18px;
    height: 18px;
    border: 2px solid #b8c5d0;
    border-radius: 11px;
    background: white;
    margin: 0px 2px 0px 0px;
}

QRadioButton::indicator:checked {
    border: 2px solid #4CAF50;
    background: #4CAF50;
}

QScrollArea {
    border: none;
}

QScrollBar:vertical {
    background-color: #f5f7fa;
    width: 12px;
    border-radius: 6px;
}

QScrollBar::handle:vertical {
    background-color: #b8c5d0;
    border-radius: 6px;
    min-height: 20px;
}

QScrollBar::handle:vertical:hover {
    background-color: #4CAF50;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""

SCENE_SETTING_PAGE_SPECS = [
    ("system1", lambda: SystemGeoPage("system1", f"{system_display_name('system1')}配置")),
    ("system2", lambda: SystemGeoPage("system2", f"{system_display_name('system2')}配置")),
    ("system3", lambda: SystemGeoPage("system3", f"{system_display_name('system3')}配置")),
    ("system4", SystemLeoPage),
    ("terminal", TerminalPage),
    ("scenario", ScenarioPage),
]

class MainWindow(QWidget):
    """标准主界面，负责页面装配、信号接线和配置同步。"""

    WINDOW_INITIAL_WIDTH = 1420
    WINDOW_INITIAL_HEIGHT = 640
    WINDOW_MIN_WIDTH = 1280
    WINDOW_MIN_HEIGHT = 560

    def __init__(self, parent=None):
        """初始化主页面并完成页面装配和信号接线。"""
        super().__init__(parent)
        self.setWindowTitle("xxxx信息实时更新仿真软件")
        self.resize(self.WINDOW_INITIAL_WIDTH, self.WINDOW_INITIAL_HEIGHT)
        self.setMinimumSize(self.WINDOW_MIN_WIDTH, self.WINDOW_MIN_HEIGHT)
        self.setStyleSheet(UI_STYLE)

        self.runner = UIRunner()
        self.last_runtime_result = None
        self.scene_setting_pages = {}
        # 默认参数设置：节点和时间可分开加载，正式提交时再统一校验轨迹时间。
        self._use_default_trajectory_time = False
        self.scene_creation_thread = None
        self.scene_load_thread = None
        self.scene_load_progress_dialog = None
        self.scene_progress_dialog = None
        self.link_quality_analysis_thread = None
        self.link_quality_progress_dialog = None
        self.link_quality_batch_export_thread = None
        self.link_quality_batch_progress_dialog = None
        self._link_quality_batch_download_ready = False
        self._link_quality_analysis_cancelled = False
        self._link_quality_last_success_time = ""
        self.end_to_end_analysis_thread = None
        self.end_to_end_progress_dialog = None
        self._end_to_end_pending_download = None
        self._end_to_end_download_results = None
        self._end_to_end_download_check_error = ""
        self._end_to_end_analysis_cancelled = False
        self._end_to_end_download_in_progress = False
        self.coverage_analysis_thread = None
        self.coverage_progress_dialog = None
        self._coverage_analysis_kind = None
        self._coverage_analysis_cancelled = False
        self._coverage_pending_download = None
        self._coverage_download_check_error = ""
        self._coverage_download_results = {"region": None, "route_visibility": None}
        self._coverage_png_download_in_progress = False
        self.antenna_pattern_analysis_thread = None
        self.antenna_pattern_progress_dialog = None
        self.antenna_pattern_batch_download_thread = None
        self.antenna_pattern_download_progress_dialog = None
        self._antenna_pattern_pending_download = None
        self._antenna_pattern_download_results = None
        self._antenna_pattern_download_check_error = ""
        self._antenna_pattern_analysis_cancelled = False
        self.route_path_display_thread = None
        self._analysis_control_state_snapshot = {}

        self._build_ui()
        self._apply_startup_default_values()
        self._sync_situation_end_to_end_nodes()
        self.performance_page.config_committed.connect(self._handle_performance_config_committed)
        self.performance_page.result_export_requested.connect(self._handle_result_export_requested)
        self.performance_page.batch_export_requested.connect(self._handle_batch_result_export_requested)
        self.situation_page.export_requested.connect(self._handle_situation_export_requested)
        self.primary_tabs.current_changed.connect(self._handle_primary_page_changed)
        self.primary_pages.setCurrentIndex(0)

    @staticmethod
    def _format_default_value(value):
        if value is None:
            return ""
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value)

    def _set_editor_default(self, editor, value):
        if value is None:
            return
        text = self._format_default_value(value)
        if isinstance(editor, QComboBox):
            index = editor.findText(text)
            if index >= 0:
                editor.setCurrentIndex(index)
            return
        editor.setText(text)

    def _apply_startup_default_values(self):
        """Fill visible inputs from formal configs, then use zero for undefined numeric defaults."""
        project_root = Path(__file__).resolve().parents[2]
        try:
            defaults = load_ui_default_values(project_root)
        except Exception as exc:
            print(f"[ui_defaults] 无法读取正式配置默认值，将使用0补齐空输入框：{exc}")
            defaults = {}

        optional_editors = set()
        for page_key, page in self.scene_setting_pages.items():
            page_defaults = defaults.get(page_key, {})
            if page_key in {"system1", "system2", "system3"}:
                page.apply_geo_position_defaults(page_defaults)
            for field_key, editor in getattr(page, "field_editors", {}).items():
                if field_key in page_defaults:
                    self._set_editor_default(editor, page_defaults[field_key])
                if field_key in GROUND_STATION_ANTENNA_NUMBER_FIELDS:
                    optional_editors.add(editor)
            antenna_mode = getattr(page, "mode_radios", {}).get("ground_antenna_mode")
            if antenna_mode:
                if page_defaults.get("ground_antenna_mode") == "import":
                    antenna_mode["import"].setChecked(True)
                file_path = ground_station_pattern_relative_path(page_key)
                if (project_root / file_path).is_file():
                    for button in page.findChildren(QPushButton, "importButton"):
                        if button.property("groundAntennaPatternImport"):
                            button.setToolTip(f"已导入文件：{file_path}")

        scenario_defaults = defaults.get("scenario", {})
        self._set_editor_default(self.scenario_page.start_time_edit, scenario_defaults.get("start_time"))
        self._set_editor_default(self.scenario_page.stop_time_edit, scenario_defaults.get("stop_time"))

        system_common = self.performance_page.sections.get("system_common")
        if system_common is not None:
            for attr_name, value in defaults.get("system_common", {}).items():
                editor = getattr(system_common, attr_name, None)
                if editor is not None:
                    self._set_editor_default(editor, value)

        for editor in self.findChildren(QLineEdit):
            if editor not in optional_editors and not editor.text().strip():
                editor.setText("0")

    def _build_ui(self):
        """构建主界面基础布局，包括一级标签页和页面容器。"""
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(10)

        self.primary_tabs = TabHeader(
            ["场景设定", "仿真分析与性能评估", "态势展示"],
            active_index=0,
            emit_clicks=True,
            button_size=(0, 36),
            button_font_size=17,
            equal_width=True,
        )
        main_layout.addWidget(self.primary_tabs)

        self.primary_pages = QStackedWidget()
        self.primary_tabs.current_changed.connect(self.primary_pages.setCurrentIndex)
        self.primary_pages.addWidget(self._build_scene_setting_page())

        self.performance_page = PerformancePage()
        performance_container = QWidget()
        performance_layout = QVBoxLayout(performance_container)
        performance_layout.setContentsMargins(0, 0, 0, 0)
        performance_layout.setSpacing(10)
        performance_navigation = self.performance_page.secondary_tabs.parentWidget()
        self.performance_page.layout().removeWidget(performance_navigation)
        performance_layout.addWidget(performance_navigation)
        performance_layout.addWidget(self._wrap_scroll(self.performance_page), 1)
        self.primary_pages.addWidget(performance_container)

        self.situation_page = SituationPage()
        self.primary_pages.addWidget(self._wrap_scroll(self.situation_page))

        main_layout.addWidget(self.primary_pages, 1)

    def _build_scene_setting_page(self):
        """构建场景设定页，并装配系统配置页、终端配置页、场景构建页和页内操作栏。"""
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        secondary_group = QWidget()
        secondary_group_layout = QVBoxLayout(secondary_group)
        secondary_group_layout.setContentsMargins(16, 0, 16, 0)
        secondary_group_layout.setSpacing(4)

        # 默认参数设置：标签栏和选取文件对话框使用相同的子模块名称。
        self.scene_page_titles = [
            *(system_display_name(f"system{i}") for i in range(1, 5)), "节点配置", "仿真时间配置"
        ]
        self.secondary_tabs = TabHeader(
            self.scene_page_titles,
            active_index=0,
            button_size=(0, 30),
            equal_width=True,
            layout_margins=(0, 0, 0, 0),
            spacing=8,
            button_font_size=15,
            button_object_name="secondaryNavButton",
        )
        secondary_group_layout.addWidget(self.secondary_tabs)
        layout.addWidget(secondary_group)

        self.scene_pages = QStackedWidget()
        self.secondary_tabs.current_changed.connect(self.scene_pages.setCurrentIndex)
        self.scene_setting_pages = {
            page_key: page_factory()
            for page_key, page_factory in SCENE_SETTING_PAGE_SPECS
        }
        self.geo_pages = {
            page_key: page
            for page_key, page in self.scene_setting_pages.items()
            if page_key.startswith("system") and page_key != "system4"
        }
        self.leo_page = self.scene_setting_pages["system4"]
        self.terminal_page = self.scene_setting_pages["terminal"]
        self.scenario_page = self.scene_setting_pages["scenario"]
        self.scenario_page.scene_button.clicked.connect(self._run_scene_creation)
        self.scenario_page.load_scene_button.clicked.connect(self._load_existing_scene)

        for page_key, _page_factory in SCENE_SETTING_PAGE_SPECS:
            self.scene_pages.addWidget(self._wrap_scroll(self.scene_setting_pages[page_key]))
        self.scene_pages.setCurrentIndex(0)
        layout.addWidget(self.scene_pages, 1)

        self.footer_bar = FooterActionBar()
        # 默认参数设置：根据当前标签选择本页 TXT，正式配置仍由右侧按钮生成。
        self.footer_bar.defaults_button.clicked.connect(self._load_page_defaults)
        self.footer_bar.param_button.clicked.connect(self._generate_ui_config)
        layout.addWidget(self.footer_bar)
        return container

    def _handle_performance_config_committed(self, section_key, _config):
        """仅系统通用配置页的参数配置按钮触发正式配置同步。"""
        if self._coverage_png_download_in_progress:
            return
        if self.antenna_pattern_batch_download_thread is not None:
            QMessageBox.warning(self, "正在批量下载", "请等待天线方向图下载完成或取消后再执行此操作。")
            return
        if self.link_quality_batch_export_thread is not None or self._end_to_end_download_in_progress:
            QMessageBox.warning(self, "正在批量下载", "请等待批量下载完成或取消后再执行此操作。")
            return
        if section_key == "system_common":
            self._generate_ui_config()
        elif section_key == "link_quality":
            self._refresh_performance_terminal_options()
            self._run_link_quality_analysis(_config)
        elif section_key == "end_to_end":
            self._run_end_to_end_analysis(_config)
        elif section_key == "coverage_region":
            self._run_coverage_analysis(_config, "region")
        elif section_key == "coverage_route_visibility":
            self._run_coverage_analysis(_config, "route_visibility")
        elif section_key == "antenna_pattern":
            self._run_antenna_pattern_analysis(_config)

    def _handle_primary_page_changed(self, index):
        """Refresh cross-page dynamic options when entering performance pages."""
        if index == 1:
            self._refresh_performance_terminal_options()
        elif index == 2:
            self._sync_situation_end_to_end_nodes()

    def _refresh_performance_terminal_options(self):
        """Push current terminal counts into performance-page dynamic controls."""
        if not hasattr(self.performance_page, "set_terminal_runtime_config"):
            return
        if not hasattr(self.terminal_page, "get_runtime_values"):
            return
        self.performance_page.set_terminal_runtime_config(self.terminal_page.get_runtime_values())

    def _current_end_to_end_config(self):
        """读取端到端性能评估页当前节点配置。"""
        section = self.performance_page.sections.get("end_to_end")
        if section is None or not hasattr(section, "get_current_config"):
            return {}
        return section.get_current_config()

    def _sync_situation_end_to_end_nodes(self):
        """态势展示页只展示端到端性能评估页的发送/接收节点。"""
        if hasattr(self.situation_page, "set_end_to_end_config"):
            self.situation_page.set_end_to_end_config(self._current_end_to_end_config())

    def _handle_result_export_requested(self, section_key):
        """Open result files exported by performance analysis pages."""
        if self._coverage_png_download_in_progress:
            return
        if self.antenna_pattern_batch_download_thread is not None:
            return
        if self.link_quality_batch_export_thread is not None or self._end_to_end_download_in_progress:
            return
        project_root = Path(__file__).resolve().parents[2]
        section_config = {}
        section = self.performance_page.sections.get(section_key)
        if section is not None and hasattr(section, "get_current_config"):
            section_config = section.get_current_config()
        PerformanceResultExporter(project_root).open_latest(
            section_key,
            self,
            section_config=section_config,
        )

    def _set_link_quality_batch_download_ready(self, ready):
        self._link_quality_batch_download_ready = bool(ready)
        button = self.performance_page.sections["link_quality"].batch_download_button
        button.setEnabled(bool(ready) and self.link_quality_batch_export_thread is None
                          and not self._analysis_control_state_snapshot)
        button.setToolTip(
            "下载最近一次成功分析的全部链路质量评估结果；修改配置后请重新分析。"
            if ready else "请先成功完成一次链路质量评估。"
        )

    def _handle_batch_result_export_requested(self, section_key):
        if self._coverage_png_download_in_progress:
            return
        if self.antenna_pattern_batch_download_thread is not None:
            return
        if self._end_to_end_download_in_progress:
            return
        if section_key in ("coverage_region", "coverage_route_visibility"):
            self._handle_coverage_png_download_requested(section_key)
            return
        if section_key == "antenna_pattern":
            self._handle_antenna_pattern_download_requested()
            return
        if section_key == "end_to_end":
            self._handle_end_to_end_download_requested()
            return
        if section_key != "link_quality" or self.link_quality_batch_export_thread is not None:
            return
        if not self._link_quality_batch_download_ready:
            QMessageBox.warning(self, "无法批量下载", "请先成功完成一次链路质量评估。")
            return
        if self._analysis_control_state_snapshot or any(
            thread is not None and thread.isRunning()
            for thread in (
                self.link_quality_analysis_thread, self.end_to_end_analysis_thread,
                self.coverage_analysis_thread, self.antenna_pattern_analysis_thread,
                self.scene_creation_thread, self.scene_load_thread,
            )
        ):
            QMessageBox.warning(self, "无法批量下载", "请等待当前任务结束后再下载。")
            return
        self._refresh_performance_terminal_options()
        users = self.performance_page.sections["link_quality"].get_batch_export_users()
        if not users:
            QMessageBox.warning(self, "无法批量下载", "界面没有可供下载的用户。")
            return
        destination = QFileDialog.getExistingDirectory(
            self, "选择批量下载保存位置", str(Path.home())
        )
        if not destination:
            return
        self.link_quality_batch_export_thread = LinkQualityBatchExportThread(
            Path(__file__).resolve().parents[2], destination, users,
            analysis_time=self._link_quality_last_success_time, parent=self,
        )
        self._set_analysis_runtime_controls_enabled(False)
        self.performance_page.sections["link_quality"].batch_download_button.setText("下载中...")
        self.link_quality_batch_progress_dialog = self._configure_progress_dialog(
            QProgressDialog("正在准备批量下载...", "取消", 0, len(users) * 9, self),
            "链路质量评估批量下载", minimum_width=560,
        )
        thread = self.link_quality_batch_export_thread
        thread.progress_signal.connect(self._update_link_quality_batch_progress)
        thread.finished.connect(self._on_link_quality_batch_export_finished)
        self.link_quality_batch_progress_dialog.canceled.connect(self._cancel_link_quality_batch_export)
        self.link_quality_batch_progress_dialog.show()
        thread.start()

    def _update_link_quality_batch_progress(self, completed, total, message):
        dialog = self.link_quality_batch_progress_dialog
        if dialog is not None:
            dialog.setMaximum(total)
            dialog.setValue(completed)
            dialog.setLabelText("{}\n已处理 {}/{} 张".format(message, completed, total))

    def _cancel_link_quality_batch_export(self):
        if self.link_quality_batch_export_thread is not None:
            self.link_quality_batch_export_thread.cancel()
        if self.link_quality_batch_progress_dialog is not None:
            self.link_quality_batch_progress_dialog.setLabelText("正在取消，当前图片保存后停止...")

    def _on_link_quality_batch_export_finished(self):
        thread = self.link_quality_batch_export_thread
        if thread is None:
            return
        result = thread.result
        self.link_quality_batch_export_thread = None
        if self.link_quality_batch_progress_dialog is not None:
            self.link_quality_batch_progress_dialog.close()
            self.link_quality_batch_progress_dialog = None
        thread.deleteLater()
        self._set_analysis_runtime_controls_enabled(True)
        self._set_link_quality_batch_download_ready(self._link_quality_batch_download_ready)
        message = "成功保存：{}张；跳过：{}项；失败：{}项；未处理：{}项。".format(
            result["success"], result["skipped"], result["failed"],
            result["total"] - len(result["items"]),
        )
        if result["output_dir"]:
            message += "\n\n保存位置：\n{}".format(result["output_dir"])
        if result["report_path"]:
            message += "\n\n详细情况见该目录中的“下载说明.txt”。"
        if result["error"]:
            message += "\n\n停止原因：{}".format(result["error"])
        if result["cancelled"]:
            QMessageBox.information(self, "批量下载已取消", message)
        elif result["error"] or result["failed"] or result["skipped"]:
            show_warning_dialog(self, "批量下载未全部完成", message)
        else:
            QMessageBox.information(self, "批量下载完成", message)

    def _set_end_to_end_download_results(self, results, reason=""):
        self._end_to_end_download_results = results
        button = self.performance_page.sections["end_to_end"].batch_download_button
        button.setEnabled(results is not None and not self._analysis_control_state_snapshot
                          and not self._end_to_end_download_in_progress
                          and self.link_quality_batch_export_thread is None)
        button.setToolTip(
            "下载本次时延图、最优路径表及已生成的接入最大速率图；修改节点或配置后请重新分析。"
            if results is not None else reason or "请先完成端到端分析并生成本次时延图和最优路径表。"
        )

    def _handle_end_to_end_download_requested(self):
        if self.antenna_pattern_batch_download_thread is not None:
            return
        if self.link_quality_batch_export_thread is not None or self._end_to_end_download_in_progress:
            return
        if self._analysis_control_state_snapshot or any(
            thread is not None and thread.isRunning()
            for thread in (
                self.end_to_end_analysis_thread, self.link_quality_analysis_thread,
                self.coverage_analysis_thread, self.antenna_pattern_analysis_thread,
                self.scene_creation_thread, self.scene_load_thread,
            )
        ):
            QMessageBox.warning(self, "无法批量下载", "请等待当前任务结束后再下载。")
            return
        results = self._end_to_end_download_results
        if results is None:
            QMessageBox.warning(self, "无法批量下载", "请先完成端到端分析并生成本次时延图和最优路径表。")
            return
        try:
            PerformanceResultExporter.validate_end_to_end_download_inputs(results)
        except (OSError, ValueError) as exc:
            self._set_end_to_end_download_results(None, str(exc))
            show_warning_dialog(self, "无法批量下载", str(exc))
            return
        self._end_to_end_download_in_progress = True
        self._set_analysis_runtime_controls_enabled(False)
        try:
            destination = QFileDialog.getExistingDirectory(self, "选择端到端结果保存位置", str(Path.home()))
            if not destination:
                return
            self.performance_page.sections["end_to_end"].batch_download_button.setText("下载中...")
            copied = PerformanceResultExporter.copy_end_to_end_download(results, destination)
            if copied["error"]:
                show_warning_dialog(
                    self, "批量下载未全部完成",
                    "已复制{}个文件。\n{}\n\n保存位置：\n{}".format(
                        len(copied["copied"]), copied["error"], copied["output_dir"]
                    ),
                )
            else:
                QMessageBox.information(
                    self, "批量下载完成",
                    "本次端到端评估结果已原样保存。\n\n保存位置：\n{}".format(copied["output_dir"]),
                )
        except ValueError as exc:
            self._set_end_to_end_download_results(None, str(exc))
            show_warning_dialog(self, "无法批量下载", str(exc))
        except OSError as exc:
            show_error_dialog(self, "批量下载失败", "无法保存结果文件：\n{}".format(exc))
        finally:
            self._end_to_end_download_in_progress = False
            self._set_analysis_runtime_controls_enabled(True)
            self._set_end_to_end_download_results(self._end_to_end_download_results)

    def _set_antenna_pattern_download_results(self, results, reason=""):
        self._antenna_pattern_download_results = results
        button = self.performance_page.sections["antenna_pattern"].batch_download_button
        button.setEnabled(results is not None and not self._analysis_control_state_snapshot
                          and self.antenna_pattern_batch_download_thread is None
                          and self.link_quality_batch_export_thread is None
                          and not self._end_to_end_download_in_progress)
        button.setToolTip(
            "原样下载本次系统、角度间隔及导入终端的方向图矩阵CSV；修改配置后请重新分析。"
            if results is not None else reason or "请先成功完成本次天线方向图评估。"
        )

    def _handle_antenna_pattern_download_requested(self):
        if (self.antenna_pattern_batch_download_thread is not None
                or self.link_quality_batch_export_thread is not None
                or self._end_to_end_download_in_progress):
            return
        if self._analysis_control_state_snapshot or any(
            thread is not None and thread.isRunning()
            for thread in (
                self.antenna_pattern_analysis_thread, self.link_quality_analysis_thread,
                self.end_to_end_analysis_thread, self.coverage_analysis_thread,
                self.scene_creation_thread, self.scene_load_thread,
            )
        ):
            QMessageBox.warning(self, "无法批量下载", "请等待当前任务结束后再下载。")
            return
        results = self._antenna_pattern_download_results
        if results is None:
            QMessageBox.warning(self, "无法批量下载", "本次没有可下载的方向图结果，请先完成分析。")
            return
        try:
            PerformanceResultExporter.validate_antenna_download_inputs(results)
        except (OSError, ValueError) as exc:
            self._set_antenna_pattern_download_results(None, str(exc))
            show_warning_dialog(self, "无法批量下载", str(exc))
            return
        destination = QFileDialog.getExistingDirectory(self, "选择天线方向图结果保存位置", str(Path.home()))
        if not destination:
            return
        self.antenna_pattern_batch_download_thread = AntennaPatternBatchDownloadThread(results, destination, self)
        self._set_analysis_runtime_controls_enabled(False)
        self.performance_page.sections["antenna_pattern"].batch_download_button.setText("下载中...")
        self.antenna_pattern_download_progress_dialog = self._configure_progress_dialog(
            QProgressDialog("正在准备下载...", "取消", 0, len(results["files"]), self),
            "天线方向图评估仿真结果图批量下载", minimum_width=560,
        )
        thread = self.antenna_pattern_batch_download_thread
        thread.progress_signal.connect(self._update_antenna_pattern_download_progress)
        thread.finished.connect(self._on_antenna_pattern_download_finished)
        self.antenna_pattern_download_progress_dialog.canceled.connect(self._cancel_antenna_pattern_download)
        self.antenna_pattern_download_progress_dialog.show()
        thread.start()

    def _update_antenna_pattern_download_progress(self, completed, total, message):
        dialog = self.antenna_pattern_download_progress_dialog
        if dialog is not None:
            dialog.setValue(completed)
            dialog.setLabelText("{}\n已处理 {}/{} 个结果文件".format(message, completed, total))

    def _cancel_antenna_pattern_download(self):
        if self.antenna_pattern_batch_download_thread is not None:
            self.antenna_pattern_batch_download_thread.cancel()
        if self.antenna_pattern_download_progress_dialog is not None:
            self.antenna_pattern_download_progress_dialog.setLabelText("正在取消，当前文件复制后停止...")

    def _on_antenna_pattern_download_finished(self):
        thread = self.antenna_pattern_batch_download_thread
        if thread is None:
            return
        result = thread.result
        results = self._antenna_pattern_download_results
        self.antenna_pattern_batch_download_thread = None
        if self.antenna_pattern_download_progress_dialog is not None:
            self.antenna_pattern_download_progress_dialog.close()
            self.antenna_pattern_download_progress_dialog = None
        thread.deleteLater()
        self._set_analysis_runtime_controls_enabled(True)
        try:
            if results is not None:
                PerformanceResultExporter.validate_antenna_download_inputs(results)
        except (OSError, ValueError):
            results = None
        self._set_antenna_pattern_download_results(results)
        pending = result["total"] - len(result["copied"]) - len(result["failed"])
        message = "已保存{}个文件；本次未生成或未更新{}项；复制失败{}项；未处理{}项。".format(
            len(result["copied"]), len(result["missing"]), len(result["failed"]), pending
        )
        if result["output_dir"]:
            message += "\n\n保存位置：\n{}".format(result["output_dir"])
        details = result["missing"] + result["failed"]
        if details:
            message += "\n\n具体情况：\n" + "\n".join(details)
        if result["error"]:
            message += "\n\n停止原因：{}".format(result["error"])
        if result["cancelled"]:
            QMessageBox.information(self, "天线方向图批量下载已取消", message)
        elif result["error"] or details:
            show_warning_dialog(self, "天线方向图批量下载未全部完成", message)
        else:
            QMessageBox.information(self, "天线方向图批量下载完成", message)

    def _set_coverage_download_results(self, analysis_kind, results, reason=""):
        keys = {"region": "coverage_region", "route_visibility": "coverage_route_visibility"}
        if analysis_kind not in keys:
            return
        self._coverage_download_results[analysis_kind] = results
        section = self.performance_page.sections["coverage"]
        button = dict(section.batch_download_buttons)[keys[analysis_kind]]
        button.setEnabled(results is not None and not self._analysis_control_state_snapshot
                          and not self._coverage_png_download_in_progress
                          and not self._end_to_end_download_in_progress
                          and self.link_quality_batch_export_thread is None
                          and self.antenna_pattern_batch_download_thread is None)
        button.setToolTip(
            "只下载本次分析生成的PNG图片；修改参数后请重新分析。"
            if results is not None else reason or "请先完成对应分析并生成本次PNG结果。"
        )

    def _handle_coverage_png_download_requested(self, section_key):
        if (self._coverage_png_download_in_progress or self._end_to_end_download_in_progress
                or self.link_quality_batch_export_thread is not None
                or self.antenna_pattern_batch_download_thread is not None):
            return
        if self._analysis_control_state_snapshot or any(
            thread is not None and thread.isRunning()
            for thread in (
                self.coverage_analysis_thread, self.link_quality_analysis_thread,
                self.end_to_end_analysis_thread, self.antenna_pattern_analysis_thread,
                self.scene_creation_thread, self.scene_load_thread,
            )
        ):
            QMessageBox.warning(self, "无法批量下载", "请等待当前任务结束后再下载。")
            return
        kind = "region" if section_key == "coverage_region" else "route_visibility"
        results = self._coverage_download_results[kind]
        if results is None:
            QMessageBox.warning(self, "无法批量下载", "请先完成对应分析并生成本次PNG图片。")
            return
        try:
            PerformanceResultExporter.validate_coverage_png_inputs(results)
        except (OSError, ValueError) as exc:
            self._set_coverage_download_results(kind, None, str(exc))
            show_warning_dialog(self, "无法批量下载", str(exc))
            return
        self._coverage_png_download_in_progress = True
        self._set_analysis_runtime_controls_enabled(False)
        try:
            destination = QFileDialog.getExistingDirectory(
                self, "选择{}图片保存位置".format(results["category"]), str(Path.home())
            )
            if not destination:
                return
            button = dict(self.performance_page.sections["coverage"].batch_download_buttons)[section_key]
            button.setText("下载中...")
            copied = PerformanceResultExporter.copy_coverage_png_download(results, destination)
            message = "已原样保存{}张PNG图片，不包含TXT报告。\n\n保存位置：\n{}".format(
                len(copied["copied"]), copied["output_dir"]
            )
            if results["excluded"]:
                message += "\n\n已排除本次未更新的旧图：\n" + "\n".join(results["excluded"])
            if copied["error"]:
                message += "\n\n复制失败：{}".format(copied["error"])
                show_warning_dialog(self, "图片下载未全部完成", message)
            else:
                QMessageBox.information(self, "图片下载完成", message)
        except ValueError as exc:
            self._set_coverage_download_results(kind, None, str(exc))
            show_warning_dialog(self, "无法批量下载", str(exc))
        except OSError as exc:
            show_error_dialog(self, "图片下载失败", "无法保存图片：\n{}".format(exc))
        finally:
            self._coverage_png_download_in_progress = False
            self._set_analysis_runtime_controls_enabled(True)
            current = self._coverage_download_results[kind]
            if current is not None:
                try:
                    PerformanceResultExporter.validate_coverage_png_inputs(current)
                except (OSError, ValueError):
                    current = None
            self._set_coverage_download_results(kind, current)

    def closeEvent(self, event):
        if self._coverage_png_download_in_progress:
            event.ignore()
            return
        if self.antenna_pattern_batch_download_thread is not None:
            self._cancel_antenna_pattern_download()
            event.ignore()
            return
        if self._end_to_end_download_in_progress:
            event.ignore()
            return
        if self.link_quality_batch_export_thread is not None:
            self._cancel_link_quality_batch_export()
            event.ignore()
            return
        super().closeEvent(event)

    def _handle_situation_export_requested(self, payload):
        """Handle situation-display action buttons."""
        action = payload.get("action")
        if action == "display_3d_dynamic":
            self._sync_situation_end_to_end_nodes()
            self._run_route_path_display()
        elif action == "play_3d_dynamic":
            self._control_route_path_animation("play")
        elif action == "pause_3d_dynamic":
            self._control_route_path_animation("pause")
        elif action == "reset_3d_dynamic":
            self._control_route_path_animation("reset")

    def _route_path_display_script(self):
        return (
            Path(__file__).resolve().parents[2]
            / "Result_Display"
            / "Link_Test"
            / "run_route_path_display.py"
        )

    def _control_route_path_animation(self, action):
        """Ask the display script to control the existing STK 3D animation."""
        if self.route_path_display_thread is not None and self.route_path_display_thread.isRunning():
            return

        script_path = self._route_path_display_script()
        self.route_path_display_thread = RoutePathDisplayThread(
            script_path, self, control_action=action
        )
        self.route_path_display_thread.log_signal.connect(self._append_route_path_display_log)
        self.route_path_display_thread.finished_signal.connect(self._on_route_path_display_finished)
        self.route_path_display_thread.start()

    def _run_route_path_display(self):
        """Run the route-path 3D dynamic display script."""
        if self.route_path_display_thread is not None and self.route_path_display_thread.isRunning():
            QMessageBox.information(self, "三维动态结果展示", "三维动态结果展示脚本正在执行，请稍候。")
            return

        script_path = self._route_path_display_script()
        if not script_path.exists():
            show_error_dialog(self, "三维动态结果展示失败", f"脚本不存在：\n{script_path}")
            return

        button = self.situation_page.result_buttons.get("display_3d_dynamic")
        if button is not None:
            button.setEnabled(False)
            button.setText("展示中...")

        self.situation_page.dynamic_log_edit.clear()
        self.situation_page.dynamic_log_edit.appendPlainText("正在启动三维动态结果展示...")
        self.route_path_display_thread = RoutePathDisplayThread(script_path, self)
        self.route_path_display_thread.log_signal.connect(self._append_route_path_display_log)
        self.route_path_display_thread.finished_signal.connect(self._on_route_path_display_finished)
        self.route_path_display_thread.start()

    def _append_route_path_display_log(self, message):
        """Append route display script output to the link-status box."""
        self.situation_page.dynamic_log_edit.appendPlainText(format_system_display_text(message))
        print(f"[route_path_display] {message}")

    def _on_route_path_display_finished(self, success, message):
        """Restore route display button and report script result."""
        self.situation_page.dynamic_log_edit.appendPlainText(format_system_display_text(message))

        button = self.situation_page.result_buttons.get("display_3d_dynamic")
        if button is not None:
            button.setEnabled(True)
            button.setText("三维动态结果展示")

        if success:
            for action_key in ("play_3d_dynamic", "pause_3d_dynamic", "reset_3d_dynamic"):
                control_button = self.situation_page.result_buttons.get(action_key)
                if control_button is not None:
                    control_button.setEnabled(True)

        thread = self.route_path_display_thread
        self.route_path_display_thread = None
        if thread is not None:
            thread.deleteLater()

        if not success:
            show_error_dialog(self, "三维动态结果展示失败", message)

    def _run_link_quality_analysis(self, link_quality_config):
        """映射链路质量评估参数，并在后台执行分析脚本。"""
        if self._coverage_png_download_in_progress:
            return
        if self.antenna_pattern_batch_download_thread is not None:
            return
        if self.link_quality_batch_export_thread is not None or self._end_to_end_download_in_progress:
            return
        if self.link_quality_analysis_thread is not None and self.link_quality_analysis_thread.isRunning():
            return
        if self.end_to_end_analysis_thread is not None and self.end_to_end_analysis_thread.isRunning():
            QMessageBox.warning(self, "分析任务正在运行", "当前已有端到端性能评估正在执行，请等待完成后再启动链路质量评估。")
            return
        if self.coverage_analysis_thread is not None and self.coverage_analysis_thread.isRunning():
            QMessageBox.warning(self, "分析任务正在运行", "当前已有覆盖性能评估正在执行，请等待完成后再启动链路质量评估。")
            return
        if self.antenna_pattern_analysis_thread is not None and self.antenna_pattern_analysis_thread.isRunning():
            QMessageBox.warning(self, "分析任务正在运行", "当前已有天线方向图评估正在执行，请等待完成后再启动链路质量评估。")
            return
        if self.scene_creation_thread is not None and self.scene_creation_thread.isRunning():
            QMessageBox.warning(self, "场景构建正在运行", "当前场景构建正在执行，请等待完成后再启动链路质量评估。")
            return

        self._set_link_quality_batch_download_ready(False)
        self._link_quality_analysis_cancelled = False
        self._link_quality_last_success_time = ""
        analysis_script_path = Path(__file__).resolve().parents[2] / "Performance_Analysis" / "performance_quality.py"
        if not analysis_script_path.exists():
            show_error_dialog(self, "链路质量评估失败", f"分析脚本不存在：\n{analysis_script_path}")
            return

        try:
            normalized_config = LinkQualityAnalysisThread.normalize_config(link_quality_config)
        except ValueError as exc:
            show_error_dialog(self, "链路质量评估参数错误", str(exc))
            return

        self._set_analysis_runtime_controls_enabled(False, active_section_key="link_quality")

        self.link_quality_progress_dialog = QProgressDialog("正在读取页面参数...", "取消", 0, 0, self)
        self.link_quality_progress_dialog.setWindowTitle("链路质量评估")
        self.link_quality_progress_dialog.setWindowModality(Qt.WindowModal)
        self.link_quality_progress_dialog.setWindowFlags(self.link_quality_progress_dialog.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.link_quality_progress_dialog.setMinimumWidth(420)
        self.link_quality_progress_dialog.setMinimumHeight(150)
        self.link_quality_progress_dialog.setAutoClose(False)
        self.link_quality_progress_dialog.setAutoReset(False)

        self.link_quality_analysis_thread = LinkQualityAnalysisThread(
            analysis_script_path,
            normalized_config,
            self,
        )
        self.link_quality_analysis_thread.status_signal.connect(self._update_link_quality_analysis_status)
        self.link_quality_analysis_thread.log_signal.connect(self._update_link_quality_analysis_log)
        self.link_quality_analysis_thread.finished_signal.connect(self._on_link_quality_analysis_finished)
        self.link_quality_progress_dialog.canceled.connect(self._cancel_link_quality_analysis)
        self.link_quality_progress_dialog.show()
        self.link_quality_analysis_thread.start()

    def _cancel_link_quality_analysis(self):
        """取消正在执行的链路质量评估分析。"""
        self._link_quality_analysis_cancelled = True
        self._set_link_quality_batch_download_ready(False)
        if self.link_quality_progress_dialog is not None:
            self.link_quality_progress_dialog.setLabelText("正在取消分析...")
        if self.link_quality_analysis_thread is not None and self.link_quality_analysis_thread.isRunning():
            self.link_quality_analysis_thread.cancel()

    def _update_link_quality_analysis_status(self, message):
        """更新链路质量评估进度框状态文字。"""
        if self.link_quality_progress_dialog is not None:
            self.link_quality_progress_dialog.setLabelText(format_system_display_text(message))

    @staticmethod
    def _update_link_quality_analysis_log(message):
        """将链路质量评估脚本输出同步到终端。"""
        print(f"[link_quality_analysis] {message}")

    def _on_link_quality_analysis_finished(self, success, message):
        """恢复分析按钮，并反馈链路质量评估结果。"""
        if self.link_quality_progress_dialog is not None:
            self.link_quality_progress_dialog.canceled.disconnect(self._cancel_link_quality_analysis)
            self.link_quality_progress_dialog.close()
            self.link_quality_progress_dialog = None

        thread = self.link_quality_analysis_thread
        self.link_quality_analysis_thread = None
        if thread is not None:
            thread.deleteLater()

        self._set_analysis_runtime_controls_enabled(True)

        self._set_link_quality_batch_download_ready(success and not self._link_quality_analysis_cancelled)
        if self._link_quality_batch_download_ready:
            self._link_quality_last_success_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if success:
            QMessageBox.information(self, "链路质量评估完成", format_system_display_text(message))
        elif "已取消" in message:
            QMessageBox.information(self, "链路质量评估已取消", format_system_display_text(message))
        else:
            show_error_dialog(self, "链路质量评估失败", message)

    def _run_end_to_end_analysis(self, end_to_end_config):
        """映射端到端性能评估参数，并在后台执行 routing_main.py。"""
        if self._coverage_png_download_in_progress:
            return
        if self.antenna_pattern_batch_download_thread is not None:
            return
        if self.link_quality_batch_export_thread is not None or self._end_to_end_download_in_progress:
            return
        if self.end_to_end_analysis_thread is not None and self.end_to_end_analysis_thread.isRunning():
            return
        if self.link_quality_analysis_thread is not None and self.link_quality_analysis_thread.isRunning():
            QMessageBox.warning(self, "分析任务正在运行", "当前已有链路质量评估正在执行，请等待完成后再启动端到端性能评估。")
            return
        if self.coverage_analysis_thread is not None and self.coverage_analysis_thread.isRunning():
            QMessageBox.warning(self, "分析任务正在运行", "当前已有覆盖性能评估正在执行，请等待完成后再启动端到端性能评估。")
            return
        if self.antenna_pattern_analysis_thread is not None and self.antenna_pattern_analysis_thread.isRunning():
            QMessageBox.warning(self, "分析任务正在运行", "当前已有天线方向图评估正在执行，请等待完成后再启动端到端性能评估。")
            return
        if self.scene_creation_thread is not None and self.scene_creation_thread.isRunning():
            QMessageBox.warning(self, "场景构建正在运行", "当前场景构建正在执行，请等待完成后再启动端到端性能评估。")
            return

        self._set_end_to_end_download_results(None)
        self._end_to_end_pending_download = None
        self._end_to_end_download_check_error = ""
        self._end_to_end_analysis_cancelled = False
        routing_script_path = (
            Path(__file__).resolve().parents[2]
            / "Simulation_Analysis"
            / "algorithms"
            / "routing_v1"
            / "routing_main.py"
        )
        if not routing_script_path.exists():
            show_error_dialog(self, "端到端性能评估失败", f"分析脚本不存在：\n{routing_script_path}")
            return

        try:
            self._end_to_end_pending_download = PerformanceResultExporter(
                Path(__file__).resolve().parents[2]
            ).capture_end_to_end_download_inputs(
                end_to_end_config.get("sender_node_id"), end_to_end_config.get("receiver_node_id")
            )
        except (OSError, ValueError) as exc:
            self._end_to_end_download_check_error = str(exc)

        self._set_analysis_runtime_controls_enabled(False, active_section_key="end_to_end")

        self.end_to_end_progress_dialog = QProgressDialog("正在读取页面参数...", "取消", 0, 0, self)
        self.end_to_end_progress_dialog.setWindowTitle("端到端性能评估")
        self.end_to_end_progress_dialog.setWindowModality(Qt.WindowModal)
        self.end_to_end_progress_dialog.setWindowFlags(self.end_to_end_progress_dialog.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.end_to_end_progress_dialog.setMinimumWidth(420)
        self.end_to_end_progress_dialog.setMinimumHeight(150)
        self.end_to_end_progress_dialog.setAutoClose(False)
        self.end_to_end_progress_dialog.setAutoReset(False)

        self.end_to_end_analysis_thread = EndToEndAnalysisThread(
            routing_script_path,
            end_to_end_config,
            self,
        )
        self.end_to_end_analysis_thread.status_signal.connect(self._update_end_to_end_analysis_status)
        self.end_to_end_analysis_thread.log_signal.connect(self._update_end_to_end_analysis_log)
        self.end_to_end_analysis_thread.finished_signal.connect(self._on_end_to_end_analysis_finished)
        self.end_to_end_progress_dialog.canceled.connect(self._cancel_end_to_end_analysis)
        self.end_to_end_progress_dialog.show()
        self.end_to_end_analysis_thread.start()

    def _cancel_end_to_end_analysis(self):
        """取消正在执行的端到端性能评估分析。"""
        self._end_to_end_analysis_cancelled = True
        self._set_end_to_end_download_results(None)
        if self.end_to_end_progress_dialog is not None:
            self.end_to_end_progress_dialog.setLabelText("正在取消分析...")
        if self.end_to_end_analysis_thread is not None and self.end_to_end_analysis_thread.isRunning():
            self.end_to_end_analysis_thread.cancel()

    def _update_end_to_end_analysis_status(self, message):
        """更新端到端性能评估进度框状态文字。"""
        if self.end_to_end_progress_dialog is not None:
            self.end_to_end_progress_dialog.setLabelText(format_system_display_text(message))

    @staticmethod
    def _update_end_to_end_analysis_log(message):
        """将端到端性能评估脚本输出同步到终端。"""
        print(f"[end_to_end_analysis] {message}")

    def _on_end_to_end_analysis_finished(self, success, message):
        """恢复分析按钮，并反馈端到端性能评估结果。"""
        if self.end_to_end_progress_dialog is not None:
            self.end_to_end_progress_dialog.canceled.disconnect(self._cancel_end_to_end_analysis)
            self.end_to_end_progress_dialog.close()
            self.end_to_end_progress_dialog = None

        thread = self.end_to_end_analysis_thread
        self.end_to_end_analysis_thread = None
        if thread is not None:
            thread.deleteLater()

        self._set_analysis_runtime_controls_enabled(True)

        pending = self._end_to_end_pending_download
        self._end_to_end_pending_download = None
        self._set_end_to_end_download_results(None)
        if success and not self._end_to_end_analysis_cancelled:
            try:
                if pending is None:
                    raise ValueError(self._end_to_end_download_check_error or "未记录本次分析的节点对。")
                results = PerformanceResultExporter.complete_end_to_end_download_inputs(pending)
                self._set_end_to_end_download_results(results)
            except (OSError, ValueError) as exc:
                self._set_end_to_end_download_results(None, str(exc))
                message += "\n\n批量下载暂不可用：\n{}".format(exc)

        if success:
            QMessageBox.information(self, "端到端性能评估完成", format_system_display_text(message))
        elif "已取消" in message:
            QMessageBox.information(self, "端到端性能评估已取消", format_system_display_text(message))
        else:
            show_error_dialog(self, "端到端性能评估失败", message)

    def _run_coverage_analysis(self, coverage_config, analysis_kind):
        """映射覆盖评估参数，并在后台执行分析报告脚本。"""
        if (self._coverage_png_download_in_progress or self._end_to_end_download_in_progress
                or self.link_quality_batch_export_thread is not None
                or self.antenna_pattern_batch_download_thread is not None):
            return
        if self.coverage_analysis_thread is not None and self.coverage_analysis_thread.isRunning():
            return
        if self.end_to_end_analysis_thread is not None and self.end_to_end_analysis_thread.isRunning():
            QMessageBox.warning(self, "分析任务正在运行", "当前已有端到端性能评估正在执行，请等待完成后再启动覆盖性能评估。")
            return
        if self.link_quality_analysis_thread is not None and self.link_quality_analysis_thread.isRunning():
            QMessageBox.warning(self, "分析任务正在运行", "当前已有链路质量评估正在执行，请等待完成后再启动覆盖性能评估。")
            return
        if self.antenna_pattern_analysis_thread is not None and self.antenna_pattern_analysis_thread.isRunning():
            QMessageBox.warning(self, "分析任务正在运行", "当前已有天线方向图评估正在执行，请等待完成后再启动覆盖性能评估。")
            return
        if self.scene_creation_thread is not None and self.scene_creation_thread.isRunning():
            QMessageBox.warning(self, "场景构建正在运行", "当前场景构建正在执行，请等待完成后再启动覆盖性能评估。")
            return

        analysis_specs = {
            "region": ("区域覆盖性分析", "coverage_report.py", "coverage_region"),
            "route_visibility": ("航线可见性分析", "access_report_pro.py", "coverage_route_visibility"),
        }
        if analysis_kind not in analysis_specs:
            show_error_dialog(self, "覆盖性能评估失败", f"不支持的覆盖性能评估类型：{analysis_kind}")
            return
        self._set_coverage_download_results(analysis_kind, None)
        self._coverage_analysis_kind = analysis_kind
        self._coverage_analysis_cancelled = False
        self._coverage_pending_download = None
        self._coverage_download_check_error = ""
        analysis_title, script_name, active_control_key = analysis_specs[analysis_kind]
        analysis_report_path = Path(__file__).resolve().parents[2] / "Performance_Analysis" / script_name
        if not analysis_report_path.exists():
            show_error_dialog(self, f"{analysis_title}失败", f"分析脚本不存在：\n{analysis_report_path}")
            return

        try:
            normalized_config = CoverageAnalysisThread.normalize_config(coverage_config, analysis_kind)
        except ValueError as exc:
            show_error_dialog(self, f"{analysis_title}参数错误", str(exc))
            return

        try:
            self._coverage_pending_download = PerformanceResultExporter(
                Path(__file__).resolve().parents[2]
            ).capture_coverage_png_inputs(normalized_config, analysis_kind)
        except (OSError, ValueError) as exc:
            self._coverage_download_check_error = str(exc)

        self._set_analysis_runtime_controls_enabled(False, active_section_key=active_control_key)

        self.coverage_progress_dialog = QProgressDialog("正在读取页面参数...", "取消", 0, 0, self)
        self.coverage_progress_dialog.setWindowTitle(analysis_title)
        self.coverage_progress_dialog.setWindowModality(Qt.WindowModal)
        self.coverage_progress_dialog.setWindowFlags(self.coverage_progress_dialog.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.coverage_progress_dialog.setMinimumWidth(420)
        self.coverage_progress_dialog.setMinimumHeight(150)
        self.coverage_progress_dialog.setAutoClose(False)
        self.coverage_progress_dialog.setAutoReset(False)

        self.coverage_analysis_thread = CoverageAnalysisThread(
            analysis_report_path,
            normalized_config,
            analysis_kind,
            self,
        )
        self.coverage_analysis_thread.status_signal.connect(self._update_coverage_analysis_status)
        self.coverage_analysis_thread.log_signal.connect(self._update_coverage_analysis_log)
        self.coverage_analysis_thread.finished_signal.connect(self._on_coverage_analysis_finished)
        self.coverage_progress_dialog.canceled.connect(self._cancel_coverage_analysis)
        self.coverage_progress_dialog.show()
        self.coverage_analysis_thread.start()

    def _cancel_coverage_analysis(self):
        """取消正在执行的覆盖性能评估分析。"""
        self._coverage_analysis_cancelled = True
        self._set_coverage_download_results(self._coverage_analysis_kind, None)
        if self.coverage_progress_dialog is not None:
            self.coverage_progress_dialog.setLabelText("正在取消分析...")
        if self.coverage_analysis_thread is not None and self.coverage_analysis_thread.isRunning():
            self.coverage_analysis_thread.cancel()

    def _update_coverage_analysis_status(self, message):
        """更新覆盖性能评估进度框状态文字。"""
        if self.coverage_progress_dialog is not None:
            self.coverage_progress_dialog.setLabelText(format_system_display_text(message))

    @staticmethod
    def _update_coverage_analysis_log(message):
        """将覆盖性能评估日志同步到终端。"""
        print(f"[coverage_analysis] {message}")

    def _on_coverage_analysis_finished(self, success, message):
        """恢复覆盖评估按钮，并反馈分析结果。"""
        if self.coverage_progress_dialog is not None:
            self.coverage_progress_dialog.canceled.disconnect(self._cancel_coverage_analysis)
            self.coverage_progress_dialog.close()
            self.coverage_progress_dialog = None

        thread = self.coverage_analysis_thread
        self.coverage_analysis_thread = None
        if thread is not None:
            thread.deleteLater()

        self._set_analysis_runtime_controls_enabled(True)

        kind = self._coverage_analysis_kind
        self._coverage_analysis_kind = None
        pending = self._coverage_pending_download
        self._coverage_pending_download = None
        self._set_coverage_download_results(kind, None)
        if success and not self._coverage_analysis_cancelled:
            try:
                if pending is None:
                    raise ValueError(self._coverage_download_check_error or "未记录本次图片范围。")
                results = PerformanceResultExporter.complete_coverage_png_inputs(pending)
                self._set_coverage_download_results(kind, results)
            except (OSError, ValueError) as exc:
                self._set_coverage_download_results(kind, None, str(exc))
                message += "\n\n对应图片下载暂不可用：\n{}".format(exc)

        if success:
            QMessageBox.information(self, "覆盖性能评估完成", format_system_display_text(message))
        elif "已取消" in message:
            QMessageBox.information(self, "覆盖性能评估已取消", format_system_display_text(message))
        else:
            show_error_dialog(self, "覆盖性能评估失败", message)

    @staticmethod
    def _antenna_pattern_system_label(system_key):
        return system_display_name(system_key)

    @classmethod
    def _validate_antenna_pattern_system_context(cls, parent, antenna_config):
        """在创建分析线程前校验单系统限制和对应预置方向图。"""
        raw_system_keys = antenna_config.get("_enabled_system_keys", [])
        if not isinstance(raw_system_keys, (list, tuple)):
            raw_system_keys = []
        enabled_system_keys = tuple(dict.fromkeys(raw_system_keys))

        if not enabled_system_keys:
            show_warning_dialog(
                parent,
                "无法开始天线方向图评估",
                "未检测到已启用的卫星系统。\n\n"
                "请先在“场景设定”中完成卫星系统配置。",
            )
            return False

        if len(enabled_system_keys) > 1:
            enabled_system_labels = "、".join(
                cls._antenna_pattern_system_label(system_key)
                for system_key in enabled_system_keys
            )
            show_warning_dialog(
                parent,
                "无法开始天线方向图评估",
                "检测到多个卫星系统：{}。\n\n"
                "天线方向图评估仅支持单系统场景。\n"
                "请在“场景设定”中仅保留一个卫星系统后重新分析。".format(
                    enabled_system_labels
                ),
            )
            return False

        output_angle_step_value = antenna_config.get(
            "output_angle_step",
            antenna_config.get("output_angle_step_deg"),
        )
        try:
            output_angle_step = float(output_angle_step_value)
        except (TypeError, ValueError):
            return True

        if output_angle_step == 1.0:
            resolution_dir = "1deg"
            resolution_label = "1°"
        elif output_angle_step == 0.5:
            resolution_dir = "0p5deg"
            resolution_label = "0.5°"
        else:
            return True

        system_key = enabled_system_keys[0]
        system_label = cls._antenna_pattern_system_label(system_key)
        system_folder = (
            system_key.capitalize() if system_key in SYSTEM_DISPLAY_NAMES
            else str(system_key).replace("系统", "System")
        )
        project_root = Path(__file__).resolve().parents[2]
        default_pattern_path = (
            project_root
            / "Input_Files"
            / "Performance_Evaluation"
            / "Antenna_Pattern_Evaluation"
            / "Default_Antenna_Pattern"
            / system_folder
            / resolution_dir
            / "Default_Antenna_Pattern.csv"
        )
        if not default_pattern_path.is_file():
            show_warning_dialog(
                parent,
                "无法开始天线方向图评估",
                "未找到{}的{}默认天线方向图。\n\n"
                "请补充对应的预置文件后重新分析。".format(
                    system_label,
                    resolution_label,
                ),
            )
            return False

        return True

    def _run_antenna_pattern_analysis(self, antenna_config):
        """映射天线方向图评估参数，并在后台执行分析脚本。"""
        if self._coverage_png_download_in_progress:
            return
        if (self.antenna_pattern_batch_download_thread is not None
                or self.link_quality_batch_export_thread is not None
                or self._end_to_end_download_in_progress):
            return
        if self.antenna_pattern_analysis_thread is not None and self.antenna_pattern_analysis_thread.isRunning():
            return
        if self.end_to_end_analysis_thread is not None and self.end_to_end_analysis_thread.isRunning():
            QMessageBox.warning(self, "分析任务正在运行", "当前已有端到端性能评估正在执行，请等待完成后再启动天线方向图评估。")
            return
        if self.link_quality_analysis_thread is not None and self.link_quality_analysis_thread.isRunning():
            QMessageBox.warning(self, "分析任务正在运行", "当前已有链路质量评估正在执行，请等待完成后再启动天线方向图评估。")
            return
        if self.coverage_analysis_thread is not None and self.coverage_analysis_thread.isRunning():
            QMessageBox.warning(self, "分析任务正在运行", "当前已有覆盖性能评估正在执行，请等待完成后再启动天线方向图评估。")
            return
        if self.scene_creation_thread is not None and self.scene_creation_thread.isRunning():
            QMessageBox.warning(self, "场景构建正在运行", "当前场景构建正在执行，请等待完成后再启动天线方向图评估。")
            return

        self._set_antenna_pattern_download_results(None)
        self._antenna_pattern_pending_download = None
        self._antenna_pattern_download_check_error = ""
        self._antenna_pattern_analysis_cancelled = False
        if not self._validate_antenna_pattern_system_context(self, antenna_config):
            return

        analysis_script_path = Path(__file__).resolve().parents[2] / "Performance_Analysis" / "performance_antenna_pattern.py"
        if not analysis_script_path.exists():
            show_error_dialog(self, "天线方向图评估失败", f"分析脚本不存在：\n{analysis_script_path}")
            return

        try:
            self._antenna_pattern_pending_download = PerformanceResultExporter(
                Path(__file__).resolve().parents[2]
            ).capture_antenna_download_inputs(antenna_config)
        except (OSError, ValueError, TypeError) as exc:
            self._antenna_pattern_download_check_error = str(exc)

        self._set_analysis_runtime_controls_enabled(False, active_section_key="antenna_pattern")

        self.antenna_pattern_progress_dialog = QProgressDialog("正在读取页面参数...", "取消", 0, 0, self)
        self.antenna_pattern_progress_dialog.setWindowTitle("天线方向图评估")
        self.antenna_pattern_progress_dialog.setWindowModality(Qt.WindowModal)
        self.antenna_pattern_progress_dialog.setWindowFlags(self.antenna_pattern_progress_dialog.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.antenna_pattern_progress_dialog.setMinimumWidth(420)
        self.antenna_pattern_progress_dialog.setMinimumHeight(150)
        self.antenna_pattern_progress_dialog.setAutoClose(False)
        self.antenna_pattern_progress_dialog.setAutoReset(False)

        self.antenna_pattern_analysis_thread = AntennaPatternAnalysisThread(
            analysis_script_path,
            antenna_config,
            self,
        )
        self.antenna_pattern_analysis_thread.status_signal.connect(self._update_antenna_pattern_analysis_status)
        self.antenna_pattern_analysis_thread.log_signal.connect(self._update_antenna_pattern_analysis_log)
        self.antenna_pattern_analysis_thread.finished_signal.connect(self._on_antenna_pattern_analysis_finished)
        self.antenna_pattern_progress_dialog.canceled.connect(self._cancel_antenna_pattern_analysis)
        self.antenna_pattern_progress_dialog.show()
        self.antenna_pattern_analysis_thread.start()

    def _cancel_antenna_pattern_analysis(self):
        """取消正在执行的天线方向图评估分析。"""
        self._antenna_pattern_analysis_cancelled = True
        self._set_antenna_pattern_download_results(None)
        if self.antenna_pattern_progress_dialog is not None:
            self.antenna_pattern_progress_dialog.setLabelText("正在取消分析...")
        if self.antenna_pattern_analysis_thread is not None and self.antenna_pattern_analysis_thread.isRunning():
            self.antenna_pattern_analysis_thread.cancel()

    def _update_antenna_pattern_analysis_status(self, message):
        """更新天线方向图评估进度框状态文字。"""
        if self.antenna_pattern_progress_dialog is not None:
            self.antenna_pattern_progress_dialog.setLabelText(format_system_display_text(message))

    @staticmethod
    def _update_antenna_pattern_analysis_log(message):
        """将天线方向图评估脚本输出同步到终端。"""
        print(f"[antenna_pattern_analysis] {message}")

    def _on_antenna_pattern_analysis_finished(self, success, message):
        """恢复分析按钮，并反馈天线方向图评估结果。"""
        if self.antenna_pattern_progress_dialog is not None:
            self.antenna_pattern_progress_dialog.canceled.disconnect(self._cancel_antenna_pattern_analysis)
            self.antenna_pattern_progress_dialog.close()
            self.antenna_pattern_progress_dialog = None

        thread = self.antenna_pattern_analysis_thread
        self.antenna_pattern_analysis_thread = None
        if thread is not None:
            thread.deleteLater()

        self._set_analysis_runtime_controls_enabled(True)

        pending = self._antenna_pattern_pending_download
        self._antenna_pattern_pending_download = None
        self._set_antenna_pattern_download_results(None)
        if success and not self._antenna_pattern_analysis_cancelled:
            try:
                if pending is None:
                    raise ValueError(self._antenna_pattern_download_check_error or "未记录本次终端清单。")
                results = PerformanceResultExporter.complete_antenna_download_inputs(pending)
                self._set_antenna_pattern_download_results(results)
                if results["missing"]:
                    message += "\n\n以下终端没有本次可下载的新结果：\n" + "\n".join(results["missing"])
            except (OSError, ValueError) as exc:
                self._set_antenna_pattern_download_results(None, str(exc))
                message += "\n\n批量下载暂不可用：\n{}".format(exc)

        if success:
            QMessageBox.information(self, "天线方向图评估完成", format_system_display_text(message))
        elif "已取消" in message:
            QMessageBox.information(self, "天线方向图评估已取消", format_system_display_text(message))
        else:
            show_error_dialog(self, "天线方向图评估失败", message)

    def _configure_progress_dialog(self, dialog, title, minimum_width=420, minimum_height=150, auto_close=False):
        """????????????????????????"""
        dialog.setWindowTitle(title)
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setMinimumWidth(minimum_width)
        dialog.setMinimumHeight(minimum_height)
        dialog.setWindowFlags(dialog.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        dialog.setAutoClose(auto_close)
        dialog.setAutoReset(False)
        return dialog

    def _set_analysis_runtime_controls_enabled(self, enabled, active_section_key=None):
        """禁用或恢复分析运行期间不能触发的按钮。"""
        if not enabled:
            self._analysis_control_state_snapshot = {}
            control_specs = []
            for section_key in ("system_common", "link_quality", "end_to_end", "coverage", "antenna_pattern"):
                section = self.performance_page.sections.get(section_key)
                if section is not None and hasattr(section, "action_button"):
                    control_specs.append((section_key, section.action_button))
                for action_key, button in getattr(section, "analysis_action_buttons", []):
                    control_specs.append((action_key, button))
                if section is not None and hasattr(section, "export_button"):
                    control_specs.append((f"{section_key}_export", section.export_button))
                if section is not None and hasattr(section, "batch_download_button"):
                    control_specs.append((f"{section_key}_batch", section.batch_download_button))
                for download_key, button in getattr(section, "batch_download_buttons", []):
                    control_specs.append((f"{download_key}_batch", button))
                for result_index, (_result_key, button) in enumerate(
                    getattr(section, "result_export_buttons", [])
                ):
                    control_specs.append((f"{section_key}_result_{result_index}", button))
            control_specs.extend(
                [
                    # 默认参数设置：与参数配置同步锁定，防止分析期间更换输入。
                    ("footer_defaults", self.footer_bar.defaults_button),
                    ("footer_param", self.footer_bar.param_button),
                ]
            )
            scene_button = getattr(self.scenario_page, "scene_button", None)
            if scene_button is not None:
                control_specs.append(("scenario_scene", scene_button))
            load_scene_button = getattr(self.scenario_page, "load_scene_button", None)
            if load_scene_button is not None:
                control_specs.append(("scenario_load_scene", load_scene_button))

            for control_key, button in control_specs:
                self._analysis_control_state_snapshot[control_key] = {
                    "button": button,
                    "enabled": button.isEnabled(),
                    "text": button.text(),
                }
                button.setEnabled(False)
                if control_key == active_section_key:
                    button.setText("分析中...")
            return

        for state in self._analysis_control_state_snapshot.values():
            button = state["button"]
            button.setEnabled(state["enabled"])
            button.setText(state["text"])
        self._analysis_control_state_snapshot = {}

    def _export_ui_config_snapshot(self, ui_config_path):
        """将本次全量 UI 配置写入 Output_Files，便于交付和排查。"""
        ui_config_path = Path(ui_config_path)
        project_root = Path(__file__).resolve().parents[2]
        output_dir = project_root / "Output_Files" / "UI_Config_Snapshots"
        output_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        snapshot_path = output_dir / f"ui_config_{timestamp}.txt"
        source_text = ui_config_path.read_text(encoding="utf-8")
        snapshot_path.write_text(
            self._build_annotated_ui_config_snapshot_text(source_text),
            encoding="utf-8-sig",
        )
        return snapshot_path

    @staticmethod
    def _build_annotated_ui_config_snapshot_text(source_text):
        """Add visible UI labels before ui_config.py lines when a field can be resolved."""
        line_labels = {}
        skipped_line_numbers = set()

        def add_label(line_no, label):
            label_text = str(label or "").strip()
            if not label_text:
                return
            labels = line_labels.setdefault(line_no, [])
            if label_text not in labels:
                labels.append(label_text)

        def visit_value(node, path_parts):
            if isinstance(node, ast.Dict):
                for key_node, value_node in zip(node.keys, node.values):
                    if isinstance(key_node, ast.Constant) and isinstance(key_node.value, str):
                        if key_node.value == "link_capacity_modulation_coding_options":
                            end_lineno = getattr(value_node, "end_lineno", key_node.lineno)
                            skipped_line_numbers.update(range(key_node.lineno, end_lineno + 1))
                            continue
                        child_path = [*path_parts, key_node.value]
                        add_label(
                            key_node.lineno,
                            ui_parameter_display_name(".".join(child_path)),
                        )
                        visit_value(value_node, child_path)
                    else:
                        visit_value(value_node, path_parts)
                return
            if isinstance(node, (ast.List, ast.Tuple)):
                for index, item_node in enumerate(node.elts):
                    visit_value(item_node, [*path_parts, str(index)])

        try:
            tree = ast.parse(source_text)
        except SyntaxError:
            return source_text

        pending_root_labels = []
        for node in tree.body:
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if not isinstance(target, ast.Name):
                    continue
                root_name = target.id
                if isinstance(node.value, ast.Dict):
                    visit_value(node.value, [root_name])
                root_label = UI_CONFIG_ROOT_LABELS.get(root_name)
                if root_label:
                    pending_root_labels.append((target.lineno, root_label))

        for line_no, root_label in pending_root_labels:
            if line_no not in line_labels:
                add_label(line_no, root_label)

        annotated_lines = []
        for line_no, line_text in enumerate(source_text.splitlines(), start=1):
            if line_no in skipped_line_numbers:
                continue
            labels = line_labels.get(line_no)
            if labels:
                annotated_lines.append("{} -> {}".format(" / ".join(labels), line_text))
            else:
                annotated_lines.append(line_text)

        if source_text.endswith("\n"):
            return "\n".join(annotated_lines) + "\n"
        return "\n".join(annotated_lines)

    # 默认参数设置开始：与场景标签使用同一份页面顺序，只传入当前子页。
    def _load_page_defaults(self):
        from .runtime.scenario_preset import PRESET_DIR, load_page_defaults

        if any(t is not None and t.isRunning() for t in (self.scene_creation_thread, self.scene_load_thread)):
            show_warning_dialog(self, "默认参数设置", "请等待场景构建或加载结束后再更换场景输入。")
            return
        index = self.scene_pages.currentIndex()
        if index < 0:
            return
        key = SCENE_SETTING_PAGE_SPECS[index][0]
        title = self.scene_page_titles[index]
        path, _ = QFileDialog.getOpenFileName(
            self, f"默认参数设置 · {title}", str(PRESET_DIR / key), "参数文件 (*.txt)"
        )
        if not path:
            return
        try:
            load_page_defaults(path, key, self.scene_setting_pages[key])
        except Exception as exc:
            show_error_dialog(self, f"{title} · 默认参数设置失败", str(exc))
            return
        if key in ("terminal", "scenario"):
            self._use_default_trajectory_time = True
        QMessageBox.information(
            self, "默认参数设置",
            f"已从 {Path(path).name} 填入「{title}」，其他页面保持不变。\n"
            "核对后请点击“参数配置”保存。"
        )
    # 默认参数设置结束

    def _generate_ui_config(self):
        """
        生成功能配置文件和场景配置文件。

        该函数负责收集场景页、系统页、性能评估页和态势展示页中的当前参数，
        调用 runtime 层生成 UI 配置并同步正式配置，随后刷新底部状态栏提示。
        """
        ui_values = self._collect_ui_values()
        self.last_runtime_result = self._try_write_ui_config(ui_values)
        if self.last_runtime_result is None:
            return
        ui_config_path = self.last_runtime_result["ui_config_path"]
        formal_config_paths = self.last_runtime_result.get("formal_config_paths", {})
        formal_config_results = self.last_runtime_result.get("formal_config_results", {})
        start_time = ui_values["start_time"]
        stop_time = ui_values["stop_time"]
        formal_tooltip = "\n".join(
            f"{label}: {formal_config_paths[path_key]}"
            for label, path_key in [
                ("场景正式配置", "scenario_config_path"),
                ("分析正式配置", "analysis_config_path"),
                ("性能正式配置", "performance_config_path"),
                ("路由正式配置", "routing_config_path"),
            ]
            if path_key in formal_config_paths
        )
        self.footer_bar.param_button.setToolTip(
            f"界面配置: {ui_config_path}\n{formal_tooltip}"
        )
        failed_results = [
            result
            for result in formal_config_results.values()
            if result.get("status") == "failed"
        ]
        if failed_results:
            failed_labels = "、".join(result["label"] for result in failed_results)
            self.footer_bar.set_status_text(
                f"界面配置已保存，以下配置未同步：{failed_labels}"
            )
        else:
            try:
                snapshot_path = self._export_ui_config_snapshot(ui_config_path)
            except Exception as exc:
                self.footer_bar.set_status_text(f"参数配置已同步，但配置快照输出失败：{exc}")
                show_error_dialog(
                    self,
                    "参数配置输出失败",
                    f"界面配置已保存并同步成功，但输出配置快照失败：\n{exc}",
                )
                return self.last_runtime_result
            self.last_runtime_result["ui_config_snapshot_path"] = snapshot_path
            self.footer_bar.set_status_text(
                f"已生成界面配置，并同步到场景、分析、性能和路由正式配置：{start_time} -> {stop_time}；配置快照：{snapshot_path}"
            )
        self._show_config_sync_result(formal_config_results)
        print(f"[ui_main] 已生成界面配置: {ui_config_path}")
        return self.last_runtime_result

    def _show_config_sync_result(self, formal_config_results):
        """用一个汇总弹窗展示三个正式配置的独立同步结果。"""
        results = list(formal_config_results.values())
        failed_results = [result for result in results if result.get("status") == "failed"]
        synced_results = [result for result in results if result.get("status") != "failed"]

        if not failed_results:
            if results and all(result.get("status") == "unchanged" for result in results):
                message = "当前界面参数与正式配置一致，无需更新。"
            else:
                message = "界面参数已完成保存和同步。"
            QMessageBox.information(self, "参数配置成功", message)
            return

        message_lines = ["检测结果："]
        for result in failed_results:
            message_lines.append(f"{result['label']}：")
            message_lines.append(result.get("error") or "配置同步失败。")
            message_lines.append("")

        message_lines.append("未同步配置：")
        for result in failed_results:
            message_lines.append(f"{result['label']}本次涉及的全部参数")

        if synced_results:
            message_lines.append("")
            message_lines.append("已同步配置：")
            for result in synced_results:
                status_text = "无变化" if result.get("status") == "unchanged" else "成功"
                message_lines.append(f"{result['label']}（{status_text}）")

        message = "\n".join(message_lines).rstrip()
        if synced_results:
            show_warning_dialog(self, "参数配置部分成功", message)
        else:
            show_error_dialog(self, "正式配置同步失败", message)

    def _current_scenario_file_path(self):
        """根据正式场景配置定位当前 .sc 场景文件。"""
        project_root = Path(__file__).resolve().parents[2]
        config_path = project_root / "Config" / "scenario_config.py"
        if not config_path.exists():
            raise FileNotFoundError(f"场景配置文件不存在：\n{config_path}")

        namespace = {}
        try:
            exec(compile(config_path.read_text(encoding="utf-8"), str(config_path), "exec"), namespace)
        except Exception as exc:
            raise RuntimeError(f"无法读取场景配置文件：\n{config_path}\n\n{exc}") from exc

        scenario_config = namespace.get("SCENARIO_CONFIG", {})
        scenario_name = str(scenario_config.get("name", "")).strip()
        if not scenario_name:
            raise RuntimeError("场景配置中未找到 SCENARIO_CONFIG['name']。")
        return project_root / "Scenario_Create" / "scenarios" / f"{scenario_name}.sc"

    def _load_existing_scene(self):
        """加载当前工程已经生成的 STK 场景文件。"""
        if self.scene_creation_thread is not None and self.scene_creation_thread.isRunning():
            QMessageBox.warning(self, "场景构建正在运行", "当前场景构建正在执行，请等待完成后再加载已有场景。")
            return
        if self.scene_load_thread is not None and self.scene_load_thread.isRunning():
            return

        project_root = Path(__file__).resolve().parents[2]
        saved_scenario_dir = project_root / "Saved_Scenarios"
        default_scenario_dir = project_root / "Scenario_Create" / "scenarios"
        if saved_scenario_dir.exists():
            start_dir = saved_scenario_dir
        elif default_scenario_dir.exists():
            start_dir = default_scenario_dir
        else:
            start_dir = project_root
        selected_path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "选择要加载的 STK 场景文件",
            str(start_dir),
            "STK Scenario (*.sc);;All Files (*)",
        )
        if not selected_path:
            return

        scenario_path = Path(selected_path)
        if not scenario_path.exists():
            show_error_dialog(self, "加载已有场景失败", f"场景文件不存在：\n{scenario_path}")
            return


        load_scene_button = getattr(self.scenario_page, "load_scene_button", None)
        scene_button = getattr(self.scenario_page, "scene_button", None)
        if load_scene_button is not None:
            load_scene_button.setEnabled(False)
            load_scene_button.setText("加载中...")
        if scene_button is not None:
            scene_button.setEnabled(False)
        self.footer_bar.set_status_text("正在加载已有场景...")

        self.scene_load_progress_dialog = QProgressDialog("正在加载已有场景，请稍候...", "取消", 0, 0, self)
        self.scene_load_progress_dialog.setWindowTitle("加载已有场景进度")
        self.scene_load_progress_dialog.setWindowModality(Qt.WindowModal)
        self.scene_load_progress_dialog.setWindowFlags(
            self.scene_load_progress_dialog.windowFlags() & ~Qt.WindowContextHelpButtonHint
        )
        self.scene_load_progress_dialog.setMinimumWidth(400)
        self.scene_load_progress_dialog.setMinimumHeight(150)
        self.scene_load_progress_dialog.setAutoClose(False)
        self.scene_load_progress_dialog.setAutoReset(False)

        self.scene_load_thread = SceneLoadThread(scenario_path, self)
        self.scene_load_thread.progress_signal.connect(self._update_scene_load_log)
        self.scene_load_thread.finished_signal.connect(self._on_existing_scene_loaded)
        self.scene_load_progress_dialog.canceled.connect(self._cancel_existing_scene_load)
        self.scene_load_progress_dialog.show()
        self.scene_load_thread.start()

    def _update_scene_load_log(self, message):
        """输出已有场景加载进度。"""
        if self.scene_load_progress_dialog is not None:
            self.scene_load_progress_dialog.setLabelText(format_system_display_text(message))
        self.footer_bar.set_status_text(message)
        print(f"[scene_load] {message}")

    def _cancel_existing_scene_load(self):
        """取消正在执行的已有场景加载任务。"""
        if self.scene_load_progress_dialog is not None:
            self.scene_load_progress_dialog.setLabelText("正在取消加载...")
        if self.scene_load_thread is not None and self.scene_load_thread.isRunning():
            self.scene_load_thread.cancel()

    def _on_existing_scene_loaded(self, success, message):
        """恢复加载按钮，并反馈已有场景加载结果。"""
        if self.scene_load_progress_dialog is not None:
            self.scene_load_progress_dialog.close()
            self.scene_load_progress_dialog = None

        thread = self.scene_load_thread
        self.scene_load_thread = None
        if thread is not None:
            thread.deleteLater()

        load_scene_button = getattr(self.scenario_page, "load_scene_button", None)
        scene_button = getattr(self.scenario_page, "scene_button", None)
        if load_scene_button is not None:
            load_scene_button.setEnabled(True)
            load_scene_button.setText("加载已有场景")
        if scene_button is not None:
            scene_button.setEnabled(True)
        self.footer_bar.set_status_text(message)

        if success:
            QMessageBox.information(self, "加载已有场景成功", format_system_display_text(message))
        elif "已取消" in message:
            QMessageBox.information(self, "加载已有场景已取消", format_system_display_text(message))
        else:
            show_error_dialog(self, "加载已有场景失败", message)

    def _run_scene_creation(self):
        """沿用正式场景配置，并在后台执行场景构建脚本。"""
        if self.scene_creation_thread is not None and self.scene_creation_thread.isRunning():
            return
        if self.scene_load_thread is not None and self.scene_load_thread.isRunning():
            QMessageBox.warning(self, "加载已有场景正在运行", "当前正在加载已有场景，请等待完成后再启动场景构建。")
            return
        if self.end_to_end_analysis_thread is not None and self.end_to_end_analysis_thread.isRunning():
            QMessageBox.warning(self, "分析任务正在运行", "当前已有端到端性能评估正在执行，请等待完成后再启动场景构建。")
            return

        scenario_main_path = Path(__file__).resolve().parents[2] / "Scenario_Create" / "scenario_main.py"
        if not scenario_main_path.exists():
            show_error_dialog(self, "场景构建失败", f"场景构建脚本不存在：\n{scenario_main_path}")
            return

        scene_button = getattr(self.scenario_page, "scene_button", None)
        load_scene_button = getattr(self.scenario_page, "load_scene_button", None)
        if scene_button is not None:
            scene_button.setEnabled(False)
            scene_button.setText("场景构建中...")
        if load_scene_button is not None:
            load_scene_button.setEnabled(False)
        self.footer_bar.set_status_text("正在构建场景...")

        self.scene_progress_dialog = QProgressDialog("正在构建场景，请稍候...", "取消", 0, 0, self)
        self.scene_progress_dialog.setWindowTitle("场景构建进度")
        self.scene_progress_dialog.setWindowModality(Qt.WindowModal)
        self.scene_progress_dialog.setWindowFlags(self.scene_progress_dialog.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.scene_progress_dialog.setMinimumWidth(400)
        self.scene_progress_dialog.setMinimumHeight(150)

        self.scene_creation_thread = SceneCreationThread(scenario_main_path, self)
        self.scene_creation_thread.progress_signal.connect(self._update_scene_log)
        self.scene_creation_thread.finished_signal.connect(self._on_scene_creation_finished)
        self.scene_progress_dialog.canceled.connect(self._cancel_scene_creation)
        self.scene_progress_dialog.show()
        self.scene_creation_thread.start()

    def _cancel_scene_creation(self):
        """取消正在执行的场景构建任务。"""
        if self.scene_creation_thread is not None and self.scene_creation_thread.isRunning():
            self.scene_creation_thread.cancel()
            self.footer_bar.set_status_text("正在取消场景构建...")

    @staticmethod
    def _update_scene_log(message):
        """将场景构建脚本输出同步到终端。"""
        print(f"[scene_creation] {message}")

    def _on_scene_creation_finished(self, success, message):
        """恢复构建按钮，并向用户反馈场景构建结果。"""
        if self.scene_progress_dialog is not None:
            self.scene_progress_dialog.close()
            self.scene_progress_dialog = None

        thread = self.scene_creation_thread
        self.scene_creation_thread = None
        if thread is not None:
            thread.deleteLater()

        scene_button = getattr(self.scenario_page, "scene_button", None)
        load_scene_button = getattr(self.scenario_page, "load_scene_button", None)
        if scene_button is not None:
            scene_button.setEnabled(True)
            scene_button.setText("场景构建")
        if load_scene_button is not None:
            load_scene_button.setEnabled(True)
        self.footer_bar.set_status_text(message)

        if success:
            QMessageBox.information(self, "场景构建成功", "场景构建成功")
        else:
            show_warning_dialog(self, "场景构建失败", message)

    def _collect_ui_values(self):
        """统一收集当前界面参数。"""
        ui_values = self.scenario_page.get_runtime_values()
        ui_values["geo_systems"] = {
            system_key: page.get_runtime_values()
            for system_key, page in self.geo_pages.items()
        }
        ui_values["system4_leo"] = self.leo_page.get_runtime_values()
        if hasattr(self.performance_page, "set_link_quality_satellite_runtime_config"):
            self.performance_page.set_link_quality_satellite_runtime_config(
                ui_values["geo_systems"],
                ui_values["system4_leo"],
            )
        ui_values["terminal"] = (
            self.terminal_page.get_runtime_values()
            if hasattr(self.terminal_page, "get_runtime_values")
            else {}
        )
        ui_values["performance"] = self.performance_page.get_all_configs()
        self._sync_situation_end_to_end_nodes()
        ui_values["situation"] = self.situation_page.get_current_config()
        return ui_values

    def _write_ui_config(self, ui_values=None):
        """写入 UI 配置，并返回运行结果。"""
        ui_values = ui_values or self._collect_ui_values()
        # 默认参数设置：在原有“参数配置”入口按最终仿真时间生成轨迹，避免加载顺序影响结果。
        if self._use_default_trajectory_time:
            from .runtime.scenario_preset import sync_default_trajectories
            sync_default_trajectories(ui_values)
        self.last_runtime_result = self.runner.run(ui_values)
        return self.last_runtime_result

    def _try_write_ui_config(self, ui_values=None):
        """同步配置；失败时保留当前页面，便于继续修改参数。"""
        try:
            return self._write_ui_config(ui_values)
        except Exception as exc:
            self.footer_bar.set_status_text(f"参数配置失败：{exc}")
            show_error_dialog(
                self,
                "参数配置失败",
                "检测结果：\n"
                "界面配置文件写入失败。\n"
                f"错误信息：{exc}\n\n"
                "未同步配置：\n"
                "界面配置\n"
                "场景配置\n"
                "分析配置\n"
                "性能配置\n"
                "路由配置",
            )
            return None

    @staticmethod
    def _wrap_scroll(widget):
        """为页面内容包裹滚动区域，统一内页滚动行为。"""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(widget)
        return scroll
