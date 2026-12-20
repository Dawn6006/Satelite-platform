# -*- coding: utf-8 -*-
"""性能评估页，按评估子页面组织参数入口。"""

import os
import re
import types
from decimal import Decimal, InvalidOperation

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from Performance_Analysis.link_demodulation_reader import validate_link_demodulation_workbook
from Result_Display.Performance_Results.system_display_names import system_display_name
from Simulation_Analysis.algorithms.bandwidth_allocation import validate_link_capacity_workbook

from ..components import SectionPanel, TabHeader, UnitLineEdit
from ..components.message_dialog import show_warning_dialog
from ..components.workbook_preview_dialog import show_system_workbook_preview
from ..runtime.link_capacity_parser import parse_link_capacity_modulation_coding_files
from .secure_import import (
    input_files_target_dir,
    project_relative_path,
    project_target_dir,
    resolve_project_path,
    select_scan_and_stage_file,
    select_scan_and_stage_files,
)


SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH = 122
SIMULATION_ANALYSIS_FIELD_INPUT_WIDTH = 138
PERFORMANCE_FIELD_HORIZONTAL_SPACING = 8
SIMULATION_ANALYSIS_FIELD_CELL_WIDTH = (
    SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH
    + PERFORMANCE_FIELD_HORIZONTAL_SPACING
    + SIMULATION_ANALYSIS_FIELD_INPUT_WIDTH
)
END_TO_END_FIELD_LABEL_WIDTH = SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH
END_TO_END_FIELD_INPUT_WIDTH = SIMULATION_ANALYSIS_FIELD_INPUT_WIDTH
PERFORMANCE_GRID_LEFT_MARGIN = 15
PERFORMANCE_GRID_HORIZONTAL_SPACING = 18
PERFORMANCE_GRID_VERTICAL_SPACING = 14
PERFORMANCE_SUBSECTION_LABEL_X = 15
PERFORMANCE_MAJOR_SUBSECTION_LABEL_X = -2
PERFORMANCE_SUBSECTION_ROW_HEIGHT = 30
PERFORMANCE_FIELD_ROW_HEIGHT = 44
SYSTEM_FILE_IMPORT_BUTTON_WIDTH = 200
SYSTEM_FILE_IMPORT_BUTTON_HEIGHT = 40
SYSTEM_FILE_IMPORT_ROW_TOP_MARGIN = 4
SYSTEM_FILE_IMPORT_ROW_BOTTOM_MARGIN = 24
LINK_CAPACITY_FILE_SUFFIXES = {".xls"}
LINK_DEMODULATION_FILE_SUFFIXES = {".xls", ".xlsx", ".xlsm"}
SYSTEM_TABLE_FILE_SUFFIXES = (
    LINK_CAPACITY_FILE_SUFFIXES | LINK_DEMODULATION_FILE_SUFFIXES
)
LINK_CAPACITY_FILE_FILTER = "Excel 97-2003 文件 (*.xls)"
LINK_DEMODULATION_FILE_FILTER = "Excel 文件 (*.xls *.xlsx *.xlsm)"
SYSTEM_FILE_IMPORT_SECTION_SPECS = [
    (
        "传输能力",
        "link_capacity_files",
        [
            ("system1_link_capacity_file", f"{system_display_name('system1')}文件导入", f"选择{system_display_name('system1')}链路能力文件"),
            ("system2_link_capacity_file", f"{system_display_name('system2')}文件导入", f"选择{system_display_name('system2')}链路能力文件"),
            ("system3_link_capacity_file", f"{system_display_name('system3')}文件导入", f"选择{system_display_name('system3')}链路能力文件"),
            ("system4_link_capacity_file", f"{system_display_name('system4')}文件导入", f"选择{system_display_name('system4')}链路能力文件"),
        ],
    ),
    (
        "链路解调能力",
        "link_demodulation_files",
        [
            ("system1_link_demodulation_file", f"{system_display_name('system1')}文件导入", f"选择{system_display_name('system1')}链路解调能力文件"),
            ("system2_link_demodulation_file", f"{system_display_name('system2')}文件导入", f"选择{system_display_name('system2')}链路解调能力文件"),
            ("system3_link_demodulation_file", f"{system_display_name('system3')}文件导入", f"选择{system_display_name('system3')}链路解调能力文件"),
            ("system4_link_demodulation_file", f"{system_display_name('system4')}文件导入", f"选择{system_display_name('system4')}链路解调能力文件"),
        ],
    ),
]
PYTHON_UI_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PROJECT_ROOT = os.path.dirname(PYTHON_UI_DIR)
UI_CONFIG_PATH = os.path.join(PYTHON_UI_DIR, "ui_config", "ui_config.py")
POSITION_OUTPUT_DIR = os.path.join(PROJECT_ROOT, "Output_Files", "Position")
DEFAULT_FLYING_TERMINAL_ID = "Flying_Terminal_0"
LINK_QUALITY_METRIC_OPTIONS = [
    "带宽",
    "信息速率",
    "系统支持最大信息速率",
    "链路余量",
    "误码率",
    # todo start: stk - 链路质量单程传播时延
    "传输时延",
    # todo end: stk - 链路质量单程传播时延
    "通信连续性/建链时间",
    "动态适应性",
]
LINK_QUALITY_FLYING_TERMINAL_LABEL = "飞行终端"
LINK_QUALITY_FIXED_TERMINAL_LABEL = "固定终端"
END_TO_END_GROUND_STATION_LABEL = "地面站"
END_TO_END_TTC_STATION_LABEL = "测控站"
END_TO_END_SATELLITE_LABEL = "卫星"
END_TO_END_SENDER_TYPE_OPTIONS = (
    (LINK_QUALITY_FLYING_TERMINAL_LABEL, "flying_terminal"),
    (LINK_QUALITY_FIXED_TERMINAL_LABEL, "fixed_terminal"),
    (END_TO_END_GROUND_STATION_LABEL, "ground_station"),
    (END_TO_END_TTC_STATION_LABEL, "ttc_station"),
    (END_TO_END_SATELLITE_LABEL, "satellite"),
)
END_TO_END_RECEIVER_TYPE_OPTIONS = (
    (LINK_QUALITY_FLYING_TERMINAL_LABEL, "flying_terminal"),
    (LINK_QUALITY_FIXED_TERMINAL_LABEL, "fixed_terminal"),
    (END_TO_END_GROUND_STATION_LABEL, "ground_station"),
    (END_TO_END_TTC_STATION_LABEL, "ttc_station"),
)
END_TO_END_RESULT_METRIC_OPTIONS = ("时延", "最优路径", "接入最大速率")
END_TO_END_TERMINAL_COUNT_LABELS = {
    "flying_terminal": LINK_QUALITY_FLYING_TERMINAL_LABEL,
    "fixed_terminal": LINK_QUALITY_FIXED_TERMINAL_LABEL,
    "ttc_station": END_TO_END_TTC_STATION_LABEL,
}
END_TO_END_POSITION_DIRS = {
    "ground_station": ("GroundStation",),
    "ttc_station": ("TTC_Station",),
    "satellite": ("GEO_Satellite", "LEO_Polar_Satellite", "LEO_Tilted_Satellite"),
}


def _load_ui_config_module():
    if not os.path.exists(UI_CONFIG_PATH):
        return None
    module = types.ModuleType("ui_config_for_performance_page")
    module.__file__ = UI_CONFIG_PATH
    with open(UI_CONFIG_PATH, "r", encoding="utf-8") as handle:
        source = handle.read()
    exec(compile(source, UI_CONFIG_PATH, "exec"), module.__dict__)
    return module


def _project_relative_path(file_path):
    """Convert files inside the project to paths relative to the project root."""
    return project_relative_path(file_path)


def _positive_int(value):
    if value is None or isinstance(value, bool):
        return 0
    try:
        text = str(value).strip()
        if not text:
            return 0
        count = int(float(text))
    except (TypeError, ValueError):
        return 0
    return max(count, 0)


def _flying_terminal_ids_from_ui_config(preferred_id=""):
    """Build Flying_Terminal options from Python_UI/ui_config/ui_config.py."""
    module = _load_ui_config_module()
    if module is not None:
        terminal_config = getattr(module, "TERMINAL_CONFIG", {}) or {}
        if isinstance(terminal_config, dict):
            mobile_terminals = terminal_config.get("mobile_terminals", {}) or {}
            if isinstance(mobile_terminals, dict):
                count = _positive_int(mobile_terminals.get("count"))
                if count > 0:
                    return [f"Flying_Terminal_{index}" for index in range(count)]
    return [DEFAULT_FLYING_TERMINAL_ID]


def _terminal_counts_from_ui_config():
    """Read terminal counts from Python_UI/ui_config/ui_config.py."""
    module = _load_ui_config_module()
    if module is None:
        return {}
    terminal_config = getattr(module, "TERMINAL_CONFIG", {}) or {}
    if not isinstance(terminal_config, dict):
        return {}

    mobile_terminals = terminal_config.get("mobile_terminals", {}) or {}
    fixed_terminals = terminal_config.get("fixed_terminals", {}) or {}
    ttc_stations = terminal_config.get("ttc_stations", {}) or {}
    return {
        LINK_QUALITY_FLYING_TERMINAL_LABEL: _positive_int(
            mobile_terminals.get("count") if isinstance(mobile_terminals, dict) else None
        ),
        LINK_QUALITY_FIXED_TERMINAL_LABEL: _positive_int(
            fixed_terminals.get("count") if isinstance(fixed_terminals, dict) else None
        ),
        END_TO_END_TTC_STATION_LABEL: _positive_int(
            ttc_stations.get("count") if isinstance(ttc_stations, dict) else None
        ),
    }


def _terminal_counts_from_runtime_config(config):
    """Read terminal counts directly from the terminal page runtime dictionary."""
    if not isinstance(config, dict):
        return {}
    return {
        LINK_QUALITY_FLYING_TERMINAL_LABEL: _positive_int(config.get("flying_terminal_count")),
        LINK_QUALITY_FIXED_TERMINAL_LABEL: _positive_int(config.get("fixed_terminal_count")),
        END_TO_END_TTC_STATION_LABEL: _positive_int(config.get("ttc_station_count")),
    }


def _link_quality_user_type_options(terminal_counts):
    options = []
    if _positive_int(terminal_counts.get(LINK_QUALITY_FIXED_TERMINAL_LABEL)) > 0:
        options.append(LINK_QUALITY_FIXED_TERMINAL_LABEL)
    if _positive_int(terminal_counts.get(LINK_QUALITY_FLYING_TERMINAL_LABEL)) > 0:
        options.append(LINK_QUALITY_FLYING_TERMINAL_LABEL)
    if _positive_int(terminal_counts.get(END_TO_END_TTC_STATION_LABEL)) > 0:
        options.append(END_TO_END_TTC_STATION_LABEL)
    return options


def _link_quality_user_id_options(terminal_counts, user_type):
    count = _positive_int(terminal_counts.get(user_type))
    return [str(index) for index in range(count)]


MODULATION_FIELD_SHEET_KEYS = {
    "uplink_service_modulation": "service_uplink",
    "downlink_service_modulation": "service_downlink",
    "uplink_signaling_modulation": "signaling_uplink",
    "downlink_signaling_modulation": "signaling_downlink",
}

MCS_DISABLED_COMBOBOX_STYLE = """
QComboBox:disabled {
    background-color: #e9edf2;
    border: 2px solid #c5ced8;
    color: #5b6875;
}
QComboBox::drop-down:disabled {
    background-color: #dee5ec;
    border-left: 1px solid #c5ced8;
}
"""


def _is_modulation_config_key(config_key):
    return config_key in MODULATION_FIELD_SHEET_KEYS


def _modulation_field_kind(config_key):
    return "combo" if _is_modulation_config_key(config_key) else "line_edit"


def _ordered_link_capacity_system_keys(options):
    ordered_keys = [f"system{system_number}" for system_number in range(1, 5)]
    return ordered_keys + [key for key in options.keys() if key not in ordered_keys]


def _enabled_satellite_system_keys_from_ui_config():
    """Return systems that currently contain at least one configured satellite."""
    module = _load_ui_config_module()
    if module is None:
        return []

    enabled_system_keys = []
    for system_number in range(1, 4):
        system_config = getattr(module, f"SYSTEM{system_number}_CONFIG", {}) or {}
        if isinstance(system_config, dict) and _positive_int(
            system_config.get("geo_satellite_count")
        ) > 0:
            enabled_system_keys.append(f"system{system_number}")

    system4_config = getattr(module, "SYSTEM4_CONFIG", {}) or {}
    if isinstance(system4_config, dict):
        polar_enabled = (
            _positive_int(system4_config.get("polar_orbit_plane_count")) > 0
            and _positive_int(system4_config.get("polar_satellite_count")) > 0
        )
        tilted_enabled = (
            _positive_int(system4_config.get("tilted_orbit_plane_count")) > 0
            and _positive_int(system4_config.get("tilted_satellite_count")) > 0
        )
        if polar_enabled or tilted_enabled:
            enabled_system_keys.append("system4")
    return enabled_system_keys


def _single_enabled_link_capacity_system_key():
    """Return the only enabled satellite system, or None for zero/multiple systems."""
    enabled_system_keys = _enabled_satellite_system_keys_from_ui_config()
    return enabled_system_keys[0] if len(enabled_system_keys) == 1 else None


def _modulation_options_for_config_key(options, config_key, system_key=None):
    sheet_key = MODULATION_FIELD_SHEET_KEYS.get(config_key)
    if not sheet_key or not system_key or not isinstance(options, dict):
        return [""]

    values = [""]
    seen = {""}
    system_options = options.get(system_key, {})
    if not isinstance(system_options, dict):
        return values

    sheet_options = system_options.get(sheet_key, {})
    if not isinstance(sheet_options, dict):
        return values

    for option in sheet_options.get("modulation_coding", []) or []:
        option_text = str(option).strip()
        if not option_text or option_text in seen:
            continue
        values.append(option_text)
        seen.add(option_text)
    return values


def _set_combo_items(combo, options, selected_text=""):
    selected_text = str(selected_text or combo.currentText() or "").strip()
    combo.blockSignals(True)
    combo.clear()
    combo.addItems(options or [""])
    if selected_text:
        index = combo.findText(selected_text)
        if index < 0:
            combo.addItem(selected_text)
            index = combo.findText(selected_text)
        combo.setCurrentIndex(index)
    combo.blockSignals(False)


def _set_combo_options(combo, options, selected_text=""):
    selected_text = str(selected_text or "").strip()
    normalized_options = [str(option) for option in (options or [])]
    if not normalized_options:
        normalized_options = [""]

    combo.blockSignals(True)
    combo.clear()
    combo.addItems(normalized_options)
    index = combo.findText(selected_text) if selected_text else 0
    combo.setCurrentIndex(index if index >= 0 else 0)
    combo.blockSignals(False)


def _set_combo_value_options(combo, options, selected_value="", allow_missing_selected=True):
    selected_value = str(selected_value or "").strip()
    normalized_options = []
    for option in options or []:
        if isinstance(option, (list, tuple)) and len(option) >= 2:
            display_text = str(option[0])
            value = str(option[1])
        else:
            display_text = str(option)
            value = display_text
        normalized_options.append((display_text, value))

    if not normalized_options:
        normalized_options = [("", "")]

    combo.blockSignals(True)
    combo.clear()

    selected_index = 0
    selected_found = False
    for index, (display_text, value) in enumerate(normalized_options):
        combo.addItem(display_text, value)
        if selected_value and value == selected_value:
            selected_index = index
            selected_found = True

    if selected_value and not selected_found and allow_missing_selected:
        combo.addItem(selected_value, selected_value)
        selected_index = combo.count() - 1

    combo.setCurrentIndex(selected_index)
    combo.blockSignals(False)


def _combo_current_value(combo):
    value = combo.currentData()
    if value is None:
        value = combo.currentText()
    return str(value or "").strip()


def _set_editor_text(editor, value):
    value = "" if value is None else str(value)
    if isinstance(editor, QComboBox):
        _set_combo_items(editor, [editor.itemText(index) for index in range(editor.count())] or [""], value)
    else:
        editor.setText(value)


def _editor_text(editor):
    if isinstance(editor, QComboBox):
        return editor.currentText().strip()
    return editor.text().strip()


def _end_to_end_terminal_id_options(terminal_counts, node_type):
    node_type = str(node_type or "").strip()
    label = END_TO_END_TERMINAL_COUNT_LABELS.get(node_type)
    count = _positive_int(terminal_counts.get(label)) if label else 0
    if count <= 0:
        return []

    if node_type == "flying_terminal":
        prefix = "Flying_Terminal"
    elif node_type == "fixed_terminal":
        prefix = "Fixed_Terminal"
    elif node_type == "ttc_station":
        prefix = "TTC_Station"
    else:
        return []

    return [f"{prefix}_{index}" for index in range(count)]


def _natural_sort_key(value):
    parts = re.split(r"(\d+)", str(value))
    return [int(part) if part.isdigit() else part.lower() for part in parts]


def _end_to_end_position_node_ids(node_type):
    node_ids = []
    seen = set()
    for directory_name in END_TO_END_POSITION_DIRS.get(str(node_type or "").strip(), ()):
        directory_path = os.path.join(POSITION_OUTPUT_DIR, directory_name)
        if not os.path.isdir(directory_path):
            continue
        for file_name in sorted(os.listdir(directory_path), key=_natural_sort_key):
            if not file_name.lower().endswith(".csv"):
                continue
            node_id = os.path.splitext(file_name)[0].strip()
            if not node_id or node_id in seen:
                continue
            node_ids.append(node_id)
            seen.add(node_id)
    return sorted(node_ids, key=_natural_sort_key)


def _end_to_end_node_id_matches_type(node_id, node_type):
    node_id = str(node_id or "").strip()
    node_type = str(node_type or "").strip()
    if not node_id or not node_type:
        return False
    if node_type == "flying_terminal":
        return node_id.startswith("Flying_Terminal")
    if node_type == "fixed_terminal":
        return node_id.startswith("Fixed_Terminal")
    if node_type == "ground_station":
        return node_id.startswith("GroundStation")
    if node_type == "ttc_station":
        return node_id.startswith("TTC_Station")
    if node_type == "satellite":
        return node_id.startswith(("LEO_", "GEO_"))
    return False


def _end_to_end_node_id_options(node_type, terminal_counts, preferred_id=""):
    node_type = str(node_type or "").strip()
    preferred_id = str(preferred_id or "").strip()

    if node_type in END_TO_END_TERMINAL_COUNT_LABELS:
        node_ids = _end_to_end_terminal_id_options(terminal_counts, node_type)
        if not node_ids:
            node_ids = _end_to_end_terminal_id_options(_terminal_counts_from_ui_config(), node_type)
    else:
        node_ids = _end_to_end_position_node_ids(node_type)

    if (
        preferred_id
        and preferred_id not in node_ids
        and _end_to_end_node_id_matches_type(preferred_id, node_type)
    ):
        node_ids = list(node_ids) + [preferred_id]
    return node_ids


ACCESS_HANDOVER_SECTION_SPEC = {
    "title": "接入与切换",
    "fields": [
        {
            "kind": "combo",
            "attr_name": "access_strategy_combo",
            # todo start: 剩余服务时长切换 - 补充界面切换策略选项
            # 作用：系统通用配置页提供两种切换策略，供后续写入 analysis_config.py。
            "label_text": "接入策略",
            "options": ["", "仰角", "剩余服务时长"],
            # todo end: 剩余服务时长切换 - 补充界面切换策略选项
        },
        {
            "kind": "line_edit",
        "attr_name": "handover_threshold_edit",
        "label_text": "切换门限",
        "value": "",
    },
    ],
}


SIMULATION_ANALYSIS_SECTION_SPECS = [
    {
        "title": "信道传播特性",
        "fields": [
            {
                "kind": "line_edit",
                "attr_name": "atmospheric_loss_edit",
                "label_text": "大气损耗",
                "value": "",
                "unit_text": "dB",
            },
            {
                "kind": "line_edit",
                "attr_name": "rain_attenuation_edit",
                "label_text": "降雨衰减",
                "value": "",
                "unit_text": "dB",
            },
            {
                "kind": "line_edit",
                "attr_name": "shadow_fading_edit",
                "label_text": "阴影衰落",
                "value": "",
                "unit_text": "dB",
            },
            {
                "kind": "line_edit",
                "attr_name": "scintillation_loss_edit",
                "label_text": "闪烁损失",
                "value": "",
                "unit_text": "dB",
            },
        ],
    },
    {
        "title": "姿态与跟踪误差",
        "fields": [
            {
                "kind": "line_edit",
                "attr_name": "tracking_accuracy",
                "label_text": "跟踪精度",
                "value": "",
                "unit_text": "°",
            },
            {
                "kind": "line_edit",
                "attr_name": "attitude_control_deviation",
                "label_text": "姿态控制偏差",
                "value": "",
                "unit_text": "°",
            },
        ],
    },
]


class _AnalysisSection(SectionPanel):
    """性能评估子页面基类，负责表单骨架和开始分析按钮。"""

    config_committed = pyqtSignal(dict)
    ACTION_BUTTON_WIDTH = 132
    SHOW_RESULT_USER_FIELDS = True

    def __init__(self, title, default_config, parent=None):
        super().__init__(title, parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self._default_config = dict(default_config)
        self._start_time = self._default_config.get("start_time", "")
        self._stop_time = self._default_config.get("stop_time", "")
        self._build_section()
        self.set_config(self._default_config)

    def _apply_compact_field_layout(self, columns=4, label_width=122, input_width=None):
        """Spread parameter columns without touching result/download button rows."""
        self.setProperty("compactAlignedSection", True)
        self.setStyleSheet("""
            QGroupBox[compactAlignedSection="true"] {
                font-size: 20px; border-radius: 4px;
            }
            QGroupBox[compactAlignedSection="true"]::title {
                font-size: 20px;
            }
            QGroupBox[compactAlignedSection="true"] QLabel[compactAlignedField="true"] {
                font-size: 16px;
            }
            QGroupBox[compactAlignedSection="true"] QLineEdit[compactAlignedInput="true"],
            QGroupBox[compactAlignedSection="true"] QComboBox[compactAlignedInput="true"] {
                padding: 3px 8px; border-width: 1px;
                border-radius: 4px;
            }
        """)
        # Nonbreaking trailing spaces offset only the right-aligned first line.
        wrapped_labels = {
            "接入链路信号质量权重:": "接入链路\u00a0\u00a0\n信号质量权重:",
            "终端对星最低几何仰角：": "终端对星\u00a0\u00a0\u00a0\u00a0\n最低几何仰角：",
        }
        grids = []
        field_width = 0
        for grid in self.findChildren(QGridLayout):
            cells = [grid.itemAt(index).widget() for index in range(grid.count())]
            if not cells or any(cell is None or cell.objectName() != "fieldCell" for cell in cells):
                continue
            grids.append((grid, cells))
            for cell in cells:
                row = cell.layout()
                if row.count() < 2 or not isinstance(row.itemAt(0).widget(), QLabel):
                    continue
                label, editor = row.itemAt(0).widget(), row.itemAt(1).widget()
                if not isinstance(editor, (QLineEdit, QComboBox)):
                    continue
                width = input_width if input_width is not None else editor.width()
                field_width = max(field_width, label_width + 6 + width)
                label.setProperty("compactAlignedField", True)
                label.setFixedSize(label_width, PERFORMANCE_FIELD_ROW_HEIGHT)
                label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if label.text() in wrapped_labels:
                    label.setText(wrapped_labels[label.text()])
                editor.setProperty("compactAlignedInput", True)
                editor.setFixedSize(width, 32)
                row.setSpacing(6)
                for widget in (label, editor):
                    widget.style().unpolish(widget)
                    widget.style().polish(widget)
        for grid, cells in grids:
            grid.setHorizontalSpacing(12)
            for column in range(4):
                grid.setColumnMinimumWidth(column, field_width if column < columns else 0)
                grid.setColumnStretch(column, 1 if column < columns else 0)
            for cell in cells:
                cell.setMinimumWidth(field_width)
                cell.setMaximumWidth(16777215)
            for column in range(columns):
                if grid.itemAtPosition(0, column) is None:
                    placeholder = QWidget()
                    placeholder.setObjectName("transparentPanel")
                    placeholder.setFixedHeight(0)
                    grid.addWidget(placeholder, 0, column)
            outer = grid.parentWidget().parentWidget().layout()
            for index in reversed(range(outer.count())):
                if outer.itemAt(index).spacerItem() is not None:
                    outer.takeAt(index)
            outer.setStretch(0, 1)

    def _build_section(self):
        self._build_fields()
        self._append_result_controls()

    def _append_result_controls(self):
        self.body_layout.addWidget(self._build_result_display_module())
        self.body_layout.addLayout(self._build_action_row())

    def _build_fields(self):
        raise NotImplementedError

    def _build_subsection_title(self, title, major=True):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedHeight(PERFORMANCE_SUBSECTION_ROW_HEIGHT)

        label = QLabel(title, container)
        label.setObjectName("majorSubSectionTitle" if major else "subSectionTitle")
        label.setFixedSize(260, PERFORMANCE_SUBSECTION_ROW_HEIGHT)
        label.move(PERFORMANCE_MAJOR_SUBSECTION_LABEL_X if major else PERFORMANCE_SUBSECTION_LABEL_X, 0)
        return container

    def _build_widget_grid(self, cells):
        container = QWidget()
        container.setObjectName("transparentPanel")
        outer_layout = QHBoxLayout(container)
        outer_layout.setContentsMargins(PERFORMANCE_GRID_LEFT_MARGIN, 0, 0, 0)
        outer_layout.setSpacing(0)

        grid_host = QWidget()
        grid_host.setObjectName("transparentPanel")
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(PERFORMANCE_GRID_HORIZONTAL_SPACING)
        grid.setVerticalSpacing(PERFORMANCE_GRID_VERTICAL_SPACING)

        for column in range(4):
            grid.setColumnMinimumWidth(column, SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)

        for index, cell in enumerate(cells):
            row = index // 4
            column = index % 4
            grid.addWidget(cell, row, column)

        outer_layout.addWidget(grid_host)
        outer_layout.addStretch()
        return container

    def _build_action_row(self):
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(18)
        layout.addStretch()

        self.action_button = self._build_action_button("开始分析")
        self.action_button.clicked.connect(self._emit_current_config)
        layout.addWidget(self.action_button)
        return layout

    def _build_action_button(self, button_text):
        button = QPushButton(button_text)
        button.setMinimumSize(self.ACTION_BUTTON_WIDTH, 38)
        return button

    def _build_result_display_module(self):
        container = QWidget()
        container.setObjectName("transparentPanel")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        layout.addWidget(self._build_subsection_title("结果展示", major=True))

        if self.SHOW_RESULT_USER_FIELDS:
            layout.addWidget(
                self._build_widget_grid(
                    [
                        self._build_result_display_field_cell("用户类型：", "result_user_type_edit"),
                        self._build_result_display_field_cell("用户ID：", "result_user_id_edit"),
                    ]
                )
            )

        action_layout = QHBoxLayout()
        action_layout.setContentsMargins(PERFORMANCE_GRID_LEFT_MARGIN, 0, 0, 0)
        action_layout.setSpacing(18)
        self.export_button = self._build_action_button("结果展示")
        action_layout.addWidget(self.export_button)
        action_layout.addStretch()
        layout.addLayout(action_layout)

        return container

    def _build_result_display_field_cell(self, label_text, attr_name):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedWidth(SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(PERFORMANCE_FIELD_HORIZONTAL_SPACING)

        label = QLabel(label_text)
        label.setFixedSize(SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH, 40)
        label.setWordWrap(True)
        layout.addWidget(label)

        editor = UnitLineEdit()
        editor.setFixedSize(SIMULATION_ANALYSIS_FIELD_INPUT_WIDTH, 36)
        setattr(self, attr_name, editor)
        layout.addWidget(editor)
        layout.addStretch()
        return container

    def _apply_result_display_config(self, config):
        if hasattr(self, "result_user_type_edit"):
            self.result_user_type_edit.setText(config.get("result_user_type", config.get("user_type", "")))
        if hasattr(self, "result_user_id_edit"):
            self.result_user_id_edit.setText(config.get("result_user_id", config.get("user_id", "")))

    def _get_result_display_config(self):
        if not hasattr(self, "result_user_type_edit") or not hasattr(self, "result_user_id_edit"):
            return {}
        return {
            "result_user_type": self.result_user_type_edit.text().strip(),
            "result_user_id": self.result_user_id_edit.text().strip(),
        }

    def _build_text_field_cell(self, label_text, attr_name, unit_text=None, read_only=False):
        container = QWidget()
        container.setObjectName("fieldCell")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        label = QLabel(label_text)
        layout.addWidget(label)

        editor = UnitLineEdit(unit_text=unit_text)
        editor.setMinimumHeight(36)
        editor.setReadOnly(read_only)
        setattr(self, attr_name, editor)
        layout.addWidget(editor)
        return container

    def _build_button_group_cell(self, label_text, attr_name, options, min_width=112):
        container = QWidget()
        container.setObjectName("fieldCell")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        label = QLabel(label_text)
        layout.addWidget(label)

        button_row = QWidget()
        button_row.setObjectName("transparentPanel")
        row_layout = QHBoxLayout(button_row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(10)

        group = QButtonGroup(self)
        group.setExclusive(True)
        buttons = {}
        for index, text in enumerate(options):
            button = QPushButton(text)
            button.setCheckable(True)
            button.setMinimumSize(min_width, 36)
            buttons[text] = button
            group.addButton(button, index)
            row_layout.addWidget(button)
        row_layout.addStretch()

        setattr(self, f"{attr_name}_buttons", buttons)
        setattr(self, f"{attr_name}_group", group)
        layout.addWidget(button_row)
        return container

    def _build_static_value_cell(self, label_text, value_text):
        container = QWidget()
        container.setObjectName("fieldCell")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        label = QLabel(label_text)
        layout.addWidget(label)

        value = QLabel(value_text)
        value.setObjectName("subSectionTitle")
        value.setWordWrap(True)
        layout.addWidget(value)
        layout.addStretch()
        return container

    def _emit_current_config(self):
        self.config_committed.emit(self.get_current_config())

    def _select_button(self, attr_name, value, fallback):
        buttons = getattr(self, f"{attr_name}_buttons")
        target = buttons.get(value) or buttons.get(fallback) or next(iter(buttons.values()))
        target.setChecked(True)

    def _selected_button_text(self, attr_name, fallback):
        buttons = getattr(self, f"{attr_name}_buttons")
        for text, button in buttons.items():
            if button.isChecked():
                return text
        return fallback

    def set_time_range(self, start_time, stop_time):
        self._start_time = start_time
        self._stop_time = stop_time

    def set_config(self, config):
        raise NotImplementedError

    def get_current_config(self):
        raise NotImplementedError


class _SystemCommonSection(_AnalysisSection):
    """系统通用配置子页面。"""

    DEFAULT_CONFIG = {
        "analysis_scope": "全部系统",
        "terminal_scope": "全部终端",
        "time_source": "场景构建页",
        "start_time": "01 Jan 2025 00:00:00.000",
        "stop_time": "01 Jan 2025 00:15:00.000",
        "access_handover_strategy": "仰角",
        "handover_threshold": "",
        "tracking_accuracy": "",
        "attitude_control_deviation": "",
    }

    def __init__(self, parent=None):
        super().__init__("系统通用配置", self.DEFAULT_CONFIG, parent)
        self._apply_compact_layout()

    def _apply_compact_layout(self):
        """Align the existing workbook buttons and fields on four shared tracks."""
        self.setObjectName("compactSystemCommonSection")
        self.setStyleSheet("""
            QGroupBox#compactSystemCommonSection {
                border: 1px solid #e1e8ed; border-radius: 4px;
                margin-top: 10px; padding: 0px; font-size: 20px;
            }
            QGroupBox#compactSystemCommonSection::title {
                font-size: 20px; padding: 0px 6px;
            }
            QGroupBox#compactSystemCommonSection QLabel#majorSubSectionTitle {
                color: #2f80ed; font-size: 18px; font-weight: bold;
                padding-top: 4px;
            }
            QGroupBox#compactSystemCommonSection QLabel[compactCommonField="true"] {
                font-size: 16px;
            }
            QGroupBox#compactSystemCommonSection QLineEdit,
            QGroupBox#compactSystemCommonSection QComboBox {
                padding: 3px 8px; border-width: 1px;
                border-radius: 4px;
            }
            QGroupBox#compactSystemCommonSection QPushButton#importButton {
                border: 2px solid #e1e8ed; border-radius: 4px;
                padding: 4px 12px; min-width: 196px; max-width: 196px;
                min-height: 22px; max-height: 22px;
            }
            QGroupBox#compactSystemCommonSection QPushButton[compactCommonAction="true"] {
                font-size: 13px; padding: 6px 12px; border-width: 1px;
                border-radius: 4px; min-height: 20px; max-height: 20px;
            }
        """)
        self.body_layout.setContentsMargins(12, 18, 12, 10)
        self.body_layout.setSpacing(10)
        for label in self.findChildren(QLabel, "majorSubSectionTitle"):
            label.parentWidget().setFixedHeight(PERFORMANCE_SUBSECTION_ROW_HEIGHT)
            label.setFixedHeight(PERFORMANCE_SUBSECTION_ROW_HEIGHT)

        for grid in self.findChildren(QGridLayout):
            grid.setHorizontalSpacing(12)
            grid.setVerticalSpacing(8)
            for column in range(4):
                grid.setColumnMinimumWidth(column, 248)
                grid.setColumnStretch(column, 1)
            outer = grid.parentWidget().parentWidget().layout()
            outer.setContentsMargins(13, 0, 0, 0)
            if outer.count() == 2 and outer.itemAt(1).spacerItem() is not None:
                outer.takeAt(1)
            outer.setStretch(0, 1)
            for index in range(grid.count()):
                cell = grid.itemAt(index).widget()
                cell.setMinimumWidth(248)
                cell.setMaximumWidth(16777215)
                row = cell.layout()
                row.setSpacing(6)
                label, editor = row.itemAt(0).widget(), row.itemAt(1).widget()
                label.setProperty("compactCommonField", True)
                label.setFixedSize(100, 34)
                label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                editor.setFixedSize(138, 32)
                for widget in (label, editor):
                    widget.style().unpolish(widget)
                    widget.style().polish(widget)
            for column in range(4):
                if grid.itemAtPosition(0, column) is None:
                    placeholder = QWidget()
                    placeholder.setObjectName("transparentPanel")
                    placeholder.setFixedHeight(0)
                    grid.addWidget(placeholder, 0, column)

        button_width = 224
        left_margin = 67
        for _title, _group_key, file_specs in SYSTEM_FILE_IMPORT_SECTION_SPECS:
            first_button = self._system_file_view_buttons[file_specs[0][0]]
            container = first_button.parentWidget().parentWidget()
            container.setMinimumHeight(76)
            row = container.layout()
            row.setContentsMargins(13, 0, 0, 0)
            row.setSpacing(12)
            if row.itemAt(row.count() - 1).spacerItem() is not None:
                row.takeAt(row.count() - 1)
            for column, (file_key, _button_text, _dialog_title) in enumerate(file_specs):
                column_widget = self._system_file_view_buttons[file_key].parentWidget()
                column_widget.setMinimumWidth(left_margin + button_width)
                column_layout = column_widget.layout()
                column_layout.setContentsMargins(left_margin, 0, 0, 0)
                column_layout.setSpacing(8)
                column_layout.setAlignment(Qt.AlignLeft | Qt.AlignTop)
                row.setStretch(column, 1)
                for button in (self._system_file_view_buttons[file_key], self._system_file_buttons[file_key]):
                    button.setFixedSize(button_width, 34)
        self.action_button.setMinimumSize(142, 34)
        self.action_button.setProperty("compactCommonAction", True)
        self.action_button.style().unpolish(self.action_button)
        self.action_button.style().polish(self.action_button)

    def _build_section(self):
        self._simulation_config = {}
        self._system_file_paths = {}
        self._system_file_buttons = {}
        self._system_file_view_buttons = {}
        self._link_capacity_modulation_coding_options = {}
        self._link_capacity_options_dirty = True
        for title, _group_key, file_specs in SYSTEM_FILE_IMPORT_SECTION_SPECS:
            self.body_layout.addWidget(self._build_subsection_title(title, major=True))
            self.body_layout.addWidget(self._build_system_file_import_row(file_specs))
        self.body_layout.addWidget(self._build_subsection_title(ACCESS_HANDOVER_SECTION_SPEC["title"], major=True))
        self.body_layout.addWidget(self._build_analysis_parameter_grid(ACCESS_HANDOVER_SECTION_SPEC["fields"]))
        for section_spec in SIMULATION_ANALYSIS_SECTION_SPECS:
            self.body_layout.addWidget(self._build_subsection_title(section_spec["title"], major=True))
            self.body_layout.addWidget(self._build_analysis_parameter_grid(section_spec["fields"]))
        self.body_layout.addStretch()
        self.body_layout.addLayout(self._build_action_row())

    def _build_action_row(self):
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(10)
        layout.addStretch()

        self.action_button = QPushButton("参数配置")
        self.action_button.setMinimumSize(self.ACTION_BUTTON_WIDTH, 38)
        self.action_button.clicked.connect(self._emit_current_config)
        layout.addWidget(self.action_button)
        return layout

    def _build_system_file_import_row(self, file_specs):
        container = QWidget()
        container.setObjectName("transparentPanel")
        container.setMinimumHeight(
            SYSTEM_FILE_IMPORT_BUTTON_HEIGHT * 2
            + PERFORMANCE_GRID_VERTICAL_SPACING
            + SYSTEM_FILE_IMPORT_ROW_TOP_MARGIN
            + SYSTEM_FILE_IMPORT_ROW_BOTTOM_MARGIN
        )
        layout = QHBoxLayout(container)
        layout.setContentsMargins(
            PERFORMANCE_GRID_LEFT_MARGIN,
            SYSTEM_FILE_IMPORT_ROW_TOP_MARGIN,
            0,
            SYSTEM_FILE_IMPORT_ROW_BOTTOM_MARGIN,
        )
        layout.setSpacing(PERFORMANCE_GRID_HORIZONTAL_SPACING)

        for file_key, button_text, dialog_title in file_specs:
            system_label = button_text.replace("文件导入", "")
            column = QWidget()
            column.setObjectName("transparentPanel")
            column_layout = QVBoxLayout(column)
            column_layout.setContentsMargins(0, 0, 0, 0)
            column_layout.setSpacing(PERFORMANCE_GRID_VERTICAL_SPACING)
            view_button = QPushButton(system_label + "查看")
            view_button.setObjectName("importButton")
            view_button.setFixedSize(SYSTEM_FILE_IMPORT_BUTTON_WIDTH, SYSTEM_FILE_IMPORT_BUTTON_HEIGHT)
            table_label = "传输能力" if file_key.endswith("_link_capacity_file") else "链路解调能力"
            view_button.setToolTip(f"查看{system_label}{table_label}文件")
            self._system_file_view_buttons[file_key] = view_button
            view_button.clicked.connect(
                lambda _checked=False, key=file_key, title=f"{system_label}{table_label}文件查看": (
                    show_system_workbook_preview(self, PROJECT_ROOT, key, title)
                )
            )
            column_layout.addWidget(view_button)
            button = QPushButton(system_label + "导入/更新")
            button.setObjectName("importButton")
            button.setFixedSize(SYSTEM_FILE_IMPORT_BUTTON_WIDTH, SYSTEM_FILE_IMPORT_BUTTON_HEIGHT)
            self._system_file_buttons[file_key] = button
            button.clicked.connect(
                lambda _checked=False, key=file_key, title=dialog_title: self._select_system_file(key, title)
            )
            column_layout.addWidget(button)
            layout.addWidget(column)
        layout.addStretch()
        return container

    def _select_system_file(self, file_key, dialog_title):
        button = self.sender()
        is_capacity_file = file_key.endswith("_link_capacity_file")
        file_filter = LINK_CAPACITY_FILE_FILTER if is_capacity_file else LINK_DEMODULATION_FILE_FILTER
        file_validator = (
            validate_link_capacity_workbook if is_capacity_file else validate_link_demodulation_workbook
        )
        imported_path = select_scan_and_stage_file(
            self,
            dialog_title,
            button=button,
            target_dir=self._system_file_target_dir(file_key),
            replace_existing=True,
            file_filter=file_filter,
            file_validator=file_validator,
            # Each system directory contains one workbook, so the source name
            # does not identify the system and is preserved as-is.
            target_file_name=None,
        )
        if not imported_path:
            return
        self._system_file_paths[file_key] = imported_path
        self._update_system_file_button(file_key, imported_path)
        if is_capacity_file:
            self._link_capacity_options_dirty = True
            self._refresh_link_capacity_modulation_coding_options(force=True)

    def _refresh_link_capacity_modulation_coding_options(self, force=False):
        if not force and not self._link_capacity_options_dirty:
            return self._link_capacity_modulation_coding_options

        link_capacity_file_paths = {
            file_key: resolve_project_path(file_path)
            for file_key, file_path in self._system_file_paths.items()
            if file_key.endswith("_link_capacity_file") and file_path
        }
        self._link_capacity_modulation_coding_options = parse_link_capacity_modulation_coding_files(
            link_capacity_file_paths
        )
        self._link_capacity_options_dirty = False
        return self._link_capacity_modulation_coding_options

    def get_link_capacity_modulation_coding_options(self):
        return self._refresh_link_capacity_modulation_coding_options()

    def _discover_existing_system_files(self):
        for _title, _group_key, file_specs in SYSTEM_FILE_IMPORT_SECTION_SPECS:
            for file_key, _button_text, _dialog_title in file_specs:
                target_dir = self._system_file_target_dir(file_key)
                allowed_suffixes = (
                    LINK_CAPACITY_FILE_SUFFIXES
                    if file_key.endswith("_link_capacity_file")
                    else LINK_DEMODULATION_FILE_SUFFIXES
                )
                table_path = self._find_existing_table_file(
                    target_dir,
                    allowed_suffixes=allowed_suffixes,
                )
                if not table_path:
                    self._system_file_paths[file_key] = ""
                    button = self._system_file_buttons.get(file_key)
                    if button is not None:
                        button.setProperty("importedFilePath", "")
                        button.setToolTip("")
                    continue
                self._system_file_paths[file_key] = table_path
                self._update_system_file_button(file_key, table_path)

        self._link_capacity_options_dirty = True
        self._refresh_link_capacity_modulation_coding_options(force=True)

    @staticmethod
    def _find_existing_table_file(target_dir, allowed_suffixes=None):
        if not target_dir or not os.path.isdir(target_dir):
            return ""

        allowed_suffixes = set(allowed_suffixes or SYSTEM_TABLE_FILE_SUFFIXES)
        candidates = []
        for file_name in os.listdir(target_dir):
            file_path = os.path.join(target_dir, file_name)
            if not os.path.isfile(file_path) or file_name.startswith("~$"):
                continue
            if os.path.splitext(file_name)[1].lower() not in allowed_suffixes:
                continue
            candidates.append(file_path)

        if not candidates:
            return ""
        candidates.sort(
            key=lambda path: (os.path.getmtime(path), os.path.basename(path).lower()),
            reverse=True,
        )
        return candidates[0]

    def _update_system_file_button(self, file_key, file_path):
        button = self._system_file_buttons.get(file_key)
        if button is None or not file_path:
            return
        button.setProperty("importedFilePath", file_path)
        button.setToolTip("已读取文件：{0}".format(file_path))

    @staticmethod
    def _system_file_target_dir(file_key):
        for system_number in range(1, 5):
            system_name = f"System{system_number}"
            if file_key == f"system{system_number}_link_capacity_file":
                return input_files_target_dir("System", system_name, "Link_Capacity")
            if file_key == f"system{system_number}_link_demodulation_file":
                return input_files_target_dir("System", system_name, "Link_Demodulation")
        return None

    def _build_analysis_parameter_grid(self, field_specs):
        container = QWidget()
        container.setObjectName("transparentPanel")
        outer_layout = QHBoxLayout(container)
        outer_layout.setContentsMargins(PERFORMANCE_GRID_LEFT_MARGIN, 0, 0, 0)
        outer_layout.setSpacing(0)

        inner = QWidget()
        inner.setObjectName("transparentPanel")
        inner_layout = QGridLayout(inner)
        inner_layout.setContentsMargins(0, 0, 0, 0)
        inner_layout.setHorizontalSpacing(PERFORMANCE_GRID_HORIZONTAL_SPACING)
        inner_layout.setVerticalSpacing(PERFORMANCE_GRID_VERTICAL_SPACING)

        for column in range(4):
            inner_layout.setColumnMinimumWidth(column, SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)

        for index, field_spec in enumerate(field_specs):
            cell = QWidget()
            cell.setObjectName("fieldCell")
            cell.setFixedWidth(SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)
            cell_layout = QHBoxLayout(cell)
            cell_layout.setContentsMargins(0, 0, 0, 0)
            cell_layout.setSpacing(PERFORMANCE_FIELD_HORIZONTAL_SPACING)

            label = QLabel(field_spec["label_text"])
            label.setFixedSize(SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH, 40)
            label.setWordWrap(True)
            cell_layout.addWidget(label)

            if field_spec["kind"] == "combo":
                editor = QComboBox()
                editor.addItems(field_spec["options"])
            else:
                editor = UnitLineEdit(field_spec["value"], unit_text=field_spec.get("unit_text"))
            editor.setFixedSize(SIMULATION_ANALYSIS_FIELD_INPUT_WIDTH, 36)
            cell_layout.addWidget(editor)
            cell_layout.addStretch()

            row = index // 4
            column = index % 4
            inner_layout.addWidget(cell, row, column)
            setattr(self, field_spec["attr_name"], editor)

        outer_layout.addWidget(inner)
        outer_layout.addStretch()
        return container

    def _build_fields(self):
        pass

    def set_config(self, config):
        self._system_file_paths = {}
        self._link_capacity_modulation_coding_options = dict(
            config.get("link_capacity_modulation_coding_options", {}) or {}
        )
        self._link_capacity_options_dirty = True
        for _title, group_key, file_specs in SYSTEM_FILE_IMPORT_SECTION_SPECS:
            group_files = config.get(group_key, {})
            if isinstance(group_files, dict):
                self._system_file_paths.update(
                    {
                        key: resolve_project_path(group_files.get(key, ""))
                        for key, _text, _dialog in file_specs
                        if group_files.get(key, "")
                    }
                )
            for file_key, _text, _dialog in file_specs:
                if config.get(file_key):
                    self._system_file_paths[file_key] = resolve_project_path(config[file_key])
        access_handover = config.get("access_handover", {}) or {}
        access_strategy = config.get(
            "access_handover_strategy",
            config.get("access_strategy_combo", access_handover.get("strategy", "")),
        )
        access_strategy_index = self.access_strategy_combo.findText(access_strategy)
        if access_strategy_index >= 0:
            self.access_strategy_combo.setCurrentIndex(access_strategy_index)
        self.handover_threshold_edit.setText(
            config.get(
                "handover_threshold",
                config.get("handover_threshold_edit", access_handover.get("handover_threshold", "")),
            )
        )
        for section_spec in SIMULATION_ANALYSIS_SECTION_SPECS:
            for field_spec in section_spec["fields"]:
                editor = getattr(self, field_spec["attr_name"], None)
                if editor is None:
                    continue
                if isinstance(editor, QComboBox):
                    value = config.get(field_spec["attr_name"])
                    if value:
                        index = editor.findText(value)
                        if index >= 0:
                            editor.setCurrentIndex(index)
                else:
                    value = config.get(field_spec["attr_name"], field_spec["value"])
                    editor.setText(value)
        self.set_time_range(
            config.get("start_time", self.DEFAULT_CONFIG["start_time"]),
            config.get("stop_time", self.DEFAULT_CONFIG["stop_time"]),
        )
        self._discover_existing_system_files()

    def get_current_config(self):
        # Refresh directory-backed paths before saving so externally replaced
        # workbooks cannot leave stale file names in ui_config.py.
        self._discover_existing_system_files()
        config = {
            "access_handover_strategy": self.access_strategy_combo.currentText().strip(),
            "handover_threshold": self.handover_threshold_edit.text().strip(),
        }
        for section_spec in SIMULATION_ANALYSIS_SECTION_SPECS:
            for field_spec in section_spec["fields"]:
                editor = getattr(self, field_spec["attr_name"])
                if isinstance(editor, QComboBox):
                    value = editor.currentText()
                else:
                    value = editor.text().strip()
                config[field_spec["attr_name"]] = value
        for _title, group_key, file_specs in SYSTEM_FILE_IMPORT_SECTION_SPECS:
            grouped_paths = {}
            for file_key, _text, _dialog in file_specs:
                file_path = self._system_file_paths.get(file_key, "")
                grouped_paths[file_key] = project_relative_path(file_path)
            config[group_key] = grouped_paths
        config["link_capacity_modulation_coding_options"] = self.get_link_capacity_modulation_coding_options()
        self._simulation_config = dict(config)
        return config


class _LinkQualitySection(_AnalysisSection):
    """链路质量评估子页面。"""

    DEFAULT_CONFIG = {
        "uplink_service_rate": "",
        "downlink_service_rate": "",
        "uplink_signaling_rate": "",
        "downlink_signaling_rate": "",
        "uplink_service_modulation": "",
        "downlink_service_modulation": "",
        "uplink_signaling_modulation": "",
        "downlink_signaling_modulation": "",
        "result_metric_selection": "",
        "start_time": "01 Jan 2025 00:00:00.000",
        "stop_time": "01 Jan 2025 00:15:00.000",
    }

    REQUIRED_INFORMATION_RATE_FIELDS = [
        ("上行业务速率", "uplink_service_rate_edit", "uplink_service_rate", "kbps"),
        ("下行业务速率", "downlink_service_rate_edit", "downlink_service_rate", "kbps"),
        ("上行信令速率", "uplink_signaling_rate_edit", "uplink_signaling_rate", "kbps"),
        ("下行信令速率", "downlink_signaling_rate_edit", "downlink_signaling_rate", "kbps"),
        ("上行业务调制方式", "uplink_service_modulation_edit", "uplink_service_modulation", None),
        ("下行业务调制方式", "downlink_service_modulation_edit", "downlink_service_modulation", None),
        ("上行信令调制方式", "uplink_signaling_modulation_edit", "uplink_signaling_modulation", None),
        ("下行信令调制方式", "downlink_signaling_modulation_edit", "downlink_signaling_modulation", None),
    ]

    def __init__(self, parent=None):
        self._link_capacity_modulation_coding_options = {}
        self._terminal_counts = {}
        self._enabled_satellite_system_keys = None
        super().__init__("链路质量评估", self.DEFAULT_CONFIG, parent)
        self.result_user_type_combo.currentTextChanged.connect(
            lambda _text: self._refresh_result_user_id_options()
        )
        self.refresh_dynamic_options()

        self._apply_compact_layout()

    def _apply_compact_layout(self):
        """Align the fields without moving or restyling the two result buttons."""
        self.setObjectName("compactLinkQualitySection")
        self.setStyleSheet("""
            QGroupBox#compactLinkQualitySection {
                font-size: 20px; border-radius: 4px;
            }
            QGroupBox#compactLinkQualitySection::title {
                font-size: 20px;
            }
            QGroupBox#compactLinkQualitySection QLabel[compactLinkField="true"] {
                font-size: 16px;
            }
            QGroupBox#compactLinkQualitySection QLineEdit[compactLinkInput="true"],
            QGroupBox#compactLinkQualitySection QComboBox[compactLinkInput="true"] {
                padding: 3px 8px; border-width: 1px;
                border-radius: 4px;
            }
        """)
        for grid in self.findChildren(QGridLayout):
            grid.setHorizontalSpacing(12)
            for column in range(4):
                grid.setColumnMinimumWidth(column, 266)
                grid.setColumnStretch(column, 1)
            outer = grid.parentWidget().parentWidget().layout()
            if outer.count() == 2 and outer.itemAt(1).spacerItem() is not None:
                outer.takeAt(1)
            outer.setStretch(0, 1)
            for index in range(grid.count()):
                cell = grid.itemAt(index).widget()
                cell.setMinimumWidth(266)
                cell.setMaximumWidth(16777215)
                row = cell.layout()
                row.setSpacing(6)
                label, editor = row.itemAt(0).widget(), row.itemAt(1).widget()
                label.setProperty("compactLinkField", True)
                label.setFixedSize(SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH, PERFORMANCE_FIELD_ROW_HEIGHT)
                label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                editor.setProperty("compactLinkInput", True)
                editor.setFixedSize(138, 32)
                for widget in (label, editor):
                    widget.style().unpolish(widget)
                    widget.style().polish(widget)
                if editor is self.result_metric_selection_combo:
                    metrics = editor.fontMetrics()
                    text_width = max(metrics.horizontalAdvance(text) for text in LINK_QUALITY_METRIC_OPTIONS)
                    width = max(138, text_width + 56)
                    editor.setFixedWidth(width)
                    cell.setMinimumWidth(SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH + row.spacing() + width)
            if grid.count() < 4:
                for column in range(4):
                    if grid.itemAtPosition(0, column) is None:
                        placeholder = QWidget()
                        placeholder.setObjectName("transparentPanel")
                        placeholder.setFixedHeight(0)
                        grid.addWidget(placeholder, 0, column)

    def _build_result_display_module(self):
        container = QWidget()
        container.setObjectName("transparentPanel")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        layout.addWidget(self._build_subsection_title("结果展示", major=True))
        layout.addWidget(
            self._build_widget_grid(
                [
                    self._build_result_display_combo_cell(
                        "指标选择：",
                        "result_metric_selection_combo",
                        LINK_QUALITY_METRIC_OPTIONS,
                    ),
                    self._build_result_display_combo_cell(
                        "用户类型：",
                        "result_user_type_combo",
                        [],
                    ),
                    self._build_result_display_combo_cell(
                        "用户ID：",
                        "result_user_id_combo",
                        [],
                    ),
                ]
            )
        )

        action_layout = QHBoxLayout()
        action_layout.setContentsMargins(PERFORMANCE_GRID_LEFT_MARGIN, 0, 0, 0)
        action_layout.setSpacing(18)
        self.export_button = QPushButton("结果展示")
        self.export_button.setMinimumSize(self.ACTION_BUTTON_WIDTH, 38)
        action_layout.addWidget(self.export_button)
        self.batch_download_button = QPushButton("链路质量评估仿真结果图批量下载")
        self.batch_download_button.setMinimumSize(self.ACTION_BUTTON_WIDTH, 38)
        self.batch_download_button.setEnabled(False)
        self.batch_download_button.setStyleSheet(
            "QPushButton:disabled { color: #9aa5b1; background-color: #f4f6f8; }"
        )
        self.batch_download_button.setToolTip("请先成功完成一次链路质量评估。")
        action_layout.addWidget(self.batch_download_button)
        action_layout.addStretch()
        layout.addLayout(action_layout)

        return container

    def _build_result_display_combo_cell(self, label_text, attr_name, options):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedWidth(SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(PERFORMANCE_FIELD_HORIZONTAL_SPACING)

        label = QLabel(label_text)
        label.setFixedSize(SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH, 40)
        label.setWordWrap(True)
        layout.addWidget(label)

        combo = QComboBox()
        combo.addItems(options)
        combo.setFixedSize(SIMULATION_ANALYSIS_FIELD_INPUT_WIDTH, 36)
        setattr(self, attr_name, combo)
        layout.addWidget(combo)
        layout.addStretch()
        return container

    def _build_access_field_cell(self, field_spec):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedWidth(SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(PERFORMANCE_FIELD_HORIZONTAL_SPACING)

        label = QLabel(field_spec["label_text"])
        label.setFixedSize(SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH, 40)
        label.setWordWrap(True)
        layout.addWidget(label)

        if field_spec["kind"] == "combo":
            editor = QComboBox()
            editor.addItems(field_spec["options"])
        else:
            editor = UnitLineEdit(field_spec["value"], unit_text=field_spec.get("unit_text"))
        editor.setFixedSize(SIMULATION_ANALYSIS_FIELD_INPUT_WIDTH, 36)
        layout.addWidget(editor)
        layout.addStretch()

        setattr(self, field_spec["attr_name"], editor)
        return container

    def _build_fields(self):
        active_system_key = _single_enabled_link_capacity_system_key()
        self.body_layout.addWidget(self._build_subsection_title("终端所需信息速率", major=True))
        self.body_layout.addWidget(
            self._build_widget_grid(
                [
                    self._build_access_field_cell(
                        {
                            "kind": _modulation_field_kind(config_key),
                            "attr_name": attr_name,
                            "label_text": label_text,
                            "value": self.DEFAULT_CONFIG[config_key],
                            "unit_text": unit_text,
                            "options": _modulation_options_for_config_key(
                                self._link_capacity_modulation_coding_options,
                                config_key,
                                active_system_key,
                            ),
                        }
                    )
                    for label_text, attr_name, config_key, unit_text in self.REQUIRED_INFORMATION_RATE_FIELDS
                ]
            )
        )

    def set_link_capacity_modulation_coding_options(self, options):
        self._link_capacity_modulation_coding_options = dict(options or {})
        self._refresh_modulation_combos()

    def set_enabled_satellite_system_keys(self, enabled_system_keys):
        """Refresh the four MCS selectors from the currently enabled systems."""
        self._enabled_satellite_system_keys = tuple(enabled_system_keys or ())
        self._refresh_modulation_combos()

    def _current_enabled_satellite_system_keys(self):
        if self._enabled_satellite_system_keys is not None:
            return self._enabled_satellite_system_keys
        return tuple(_enabled_satellite_system_keys_from_ui_config())

    def _active_link_capacity_system_key(self):
        enabled_system_keys = self._current_enabled_satellite_system_keys()
        return enabled_system_keys[0] if len(enabled_system_keys) == 1 else None

    def _refresh_modulation_combos(self):
        active_system_key = self._active_link_capacity_system_key()
        for _label_text, attr_name, config_key, _unit_text in self.REQUIRED_INFORMATION_RATE_FIELDS:
            if not _is_modulation_config_key(config_key):
                continue
            editor = getattr(self, attr_name, None)
            if isinstance(editor, QComboBox):
                if active_system_key is None:
                    _set_combo_options(editor, [""], "")
                    editor.setEnabled(False)
                    editor.setStyleSheet(MCS_DISABLED_COMBOBOX_STYLE)
                    continue
                options = _modulation_options_for_config_key(
                    self._link_capacity_modulation_coding_options,
                    config_key,
                    active_system_key,
                )
                selected_text = editor.currentText().strip()
                _set_combo_items(
                    editor,
                    options,
                    selected_text if selected_text in options else "",
                )
                is_enabled = len(options) > 1
                editor.setEnabled(is_enabled)
                editor.setStyleSheet("" if is_enabled else MCS_DISABLED_COMBOBOX_STYLE)

    def set_terminal_runtime_config(self, terminal_config):
        self._terminal_counts = _terminal_counts_from_runtime_config(terminal_config)
        self._refresh_result_display_terminal_options(
            selected_user_type=self.result_user_type_combo.currentText(),
            selected_user_id=self.result_user_id_combo.currentText(),
        )

    def refresh_dynamic_options(self):
        if not self._terminal_counts:
            self._terminal_counts = _terminal_counts_from_ui_config()
        self._refresh_result_display_terminal_options(
            selected_user_type=self.result_user_type_combo.currentText(),
            selected_user_id=self.result_user_id_combo.currentText(),
        )
        self._refresh_modulation_combos()

    def _refresh_result_display_terminal_options(self, selected_user_type="", selected_user_id=""):
        user_type_options = _link_quality_user_type_options(self._terminal_counts)
        _set_combo_options(self.result_user_type_combo, user_type_options, selected_user_type)
        self._refresh_result_user_id_options(selected_user_id)

    def _refresh_result_user_id_options(self, selected_user_id=""):
        user_type = self.result_user_type_combo.currentText()
        user_id_options = _link_quality_user_id_options(self._terminal_counts, user_type)
        _set_combo_options(self.result_user_id_combo, user_id_options, selected_user_id)

    def get_batch_export_users(self):
        return [
            (self.result_user_type_combo.itemText(index), user_id)
            for index in range(self.result_user_type_combo.count())
            for user_id in _link_quality_user_id_options(
                self._terminal_counts, self.result_user_type_combo.itemText(index)
            )
        ]

    def set_config(self, config):
        self._link_capacity_modulation_coding_options = dict(
            config.get("link_capacity_modulation_coding_options", {}) or {}
        )
        self._refresh_modulation_combos()
        for _label_text, attr_name, config_key, unit_text in self.REQUIRED_INFORMATION_RATE_FIELDS:
            value = config.get(config_key, self.DEFAULT_CONFIG[config_key])
            if unit_text == "kbps":
                value = self._bps_to_display_rate(value)
            _set_editor_text(getattr(self, attr_name), value)
        self._refresh_modulation_combos()
        self._apply_result_display_config(config)
        self.set_time_range(
            config.get("start_time", self.DEFAULT_CONFIG["start_time"]),
            config.get("stop_time", self.DEFAULT_CONFIG["stop_time"]),
        )

    def _apply_result_display_config(self, config):
        _set_combo_options(
            self.result_metric_selection_combo,
            LINK_QUALITY_METRIC_OPTIONS,
            config.get(
                "result_metric_selection",
                config.get("metric_selection", self.DEFAULT_CONFIG["result_metric_selection"]),
            ),
        )
        self._refresh_result_display_terminal_options(
            selected_user_type=config.get("result_user_type", config.get("user_type", "")),
            selected_user_id=config.get("result_user_id", config.get("user_id", "")),
        )

    def _get_result_display_config(self):
        return {
            "result_metric_selection": self.result_metric_selection_combo.currentText().strip(),
            "result_user_type": self.result_user_type_combo.currentText().strip(),
            "result_user_id": self.result_user_id_combo.currentText().strip(),
        }

    @staticmethod
    def _bps_to_display_rate(value):
        if value in (None, ""):
            return ""
        try:
            rate = Decimal(str(value)) / 1000
            return format(rate.normalize(), "f") if rate.is_finite() else str(value)
        except InvalidOperation:
            return str(value)

    @staticmethod
    def _display_rate_to_bps(value):
        text = str(value or "").strip()
        if not text:
            return ""
        try:
            rate = Decimal(text) * 1000
            return format(rate.normalize(), "f") if rate.is_finite() else text
        except InvalidOperation:
            return text

    def get_current_config(self):
        enabled_system_keys = self._current_enabled_satellite_system_keys()
        active_system_key = (
            enabled_system_keys[0]
            if len(enabled_system_keys) == 1
            else None
        )
        modulation_values = {
            config_key: (
                _editor_text(getattr(self, attr_name))
                if active_system_key
                else None
            )
            for _label_text, attr_name, config_key, _unit_text
            in self.REQUIRED_INFORMATION_RATE_FIELDS
            if _is_modulation_config_key(config_key)
        }
        return {
            "uplink_service_rate": self._display_rate_to_bps(self.uplink_service_rate_edit.text()),
            "downlink_service_rate": self._display_rate_to_bps(self.downlink_service_rate_edit.text()),
            "uplink_signaling_rate": self._display_rate_to_bps(self.uplink_signaling_rate_edit.text()),
            "downlink_signaling_rate": self._display_rate_to_bps(self.downlink_signaling_rate_edit.text()),
            **modulation_values,
            "enabled_satellite_system_count": len(enabled_system_keys),
            "enabled_satellite_system_keys": enabled_system_keys,
            "link_capacity_modulation_coding_options": dict(self._link_capacity_modulation_coding_options),
            **self._get_result_display_config(),
        }


class _EndToEndSection(_AnalysisSection):
    """端到端性能评估子页面。"""

    SHOW_RESULT_USER_FIELDS = False

    DEFAULT_CONFIG = {
        "sender_node_type": "",
        "sender_node_id": "",
        "receiver_node_type": "",
        "receiver_node_id": "",
        "max_isl_hops": "1",
        "delay_weight": "0.50",
        "snr_weight": "0.20",
        "elevation_weight": "0.30",
        "result_metric_selection": "时延",
        "start_time": "01 Jan 2025 00:00:00.000",
        "stop_time": "01 Jan 2025 00:15:00.000",
    }

    def __init__(self, parent=None):
        self._terminal_counts = {}
        super().__init__("端到端性能评估", self.DEFAULT_CONFIG, parent)
        self.sender_node_type_combo.currentIndexChanged.connect(
            lambda _index: self._refresh_sender_node_id_options()
        )
        self.receiver_node_type_combo.currentIndexChanged.connect(
            lambda _index: self._refresh_receiver_node_id_options()
        )
        self._refresh_node_selector_options()
        self._apply_compact_field_layout(label_width=136)

    def _build_action_row(self):
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(18)
        layout.addStretch()

        self.action_button = QPushButton("开始分析")
        self.action_button.setMinimumSize(self.ACTION_BUTTON_WIDTH, 38)
        self.action_button.clicked.connect(self._emit_current_config)
        layout.addWidget(self.action_button)
        return layout

    def _build_result_display_module(self):
        container = QWidget()
        container.setObjectName("transparentPanel")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        layout.addWidget(self._build_subsection_title("结果展示", major=True))
        layout.addWidget(
            self._build_widget_grid(
                [
                    self._build_inline_combo_field_cell("指标选择:", "result_metric_selection_combo"),
                ]
            )
        )
        _set_combo_options(
            self.result_metric_selection_combo,
            END_TO_END_RESULT_METRIC_OPTIONS,
            self.DEFAULT_CONFIG["result_metric_selection"],
        )

        action_layout = QHBoxLayout()
        action_layout.setContentsMargins(PERFORMANCE_GRID_LEFT_MARGIN, 0, 0, 0)
        action_layout.setSpacing(18)
        self.export_button = QPushButton("结果展示")
        self.export_button.setMinimumSize(self.ACTION_BUTTON_WIDTH, 38)
        action_layout.addWidget(self.export_button)
        self.batch_download_button = QPushButton("端到端性能评估仿真结果图批量下载")
        self.batch_download_button.setMinimumSize(self.ACTION_BUTTON_WIDTH, 38)
        self.batch_download_button.setEnabled(False)
        self.batch_download_button.setStyleSheet(
            "QPushButton:disabled { color: #9aa5b1; background-color: #f4f6f8; }"
        )
        self.batch_download_button.setToolTip("请先完成端到端分析并生成本次时延图和最优路径表。")
        action_layout.addWidget(self.batch_download_button)
        action_layout.addStretch()
        layout.addLayout(action_layout)

        return container

    def _build_inline_combo_field_cell(self, label_text, attr_name):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedWidth(SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(PERFORMANCE_FIELD_HORIZONTAL_SPACING)

        label = QLabel(label_text)
        label.setFixedSize(END_TO_END_FIELD_LABEL_WIDTH, 40)
        label.setWordWrap(True)
        layout.addWidget(label)

        editor = QComboBox()
        editor.setObjectName("formComboBox")
        editor.setFixedSize(END_TO_END_FIELD_INPUT_WIDTH, 36)
        if attr_name in (
            "sender_node_type_combo",
            "sender_node_id_combo",
            "receiver_node_type_combo",
            "receiver_node_id_combo",
        ):
            editor.setFixedHeight(40)
            editor.setStyleSheet(
                "QComboBox { padding-top: 2px; padding-bottom: 6px; }"
                "QComboBox::drop-down { border: none; width: 26px; background: transparent; }"
            )
        setattr(self, attr_name, editor)
        layout.addWidget(editor)
        layout.addStretch()
        return container

    def _build_inline_text_field_cell(self, label_text, attr_name, unit_text=None):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedWidth(SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(PERFORMANCE_FIELD_HORIZONTAL_SPACING)

        label = QLabel(label_text)
        label.setFixedSize(END_TO_END_FIELD_LABEL_WIDTH, 40)
        label.setWordWrap(True)
        layout.addWidget(label)

        editor = UnitLineEdit(unit_text=unit_text)
        editor.setFixedSize(END_TO_END_FIELD_INPUT_WIDTH, 36)
        setattr(self, attr_name, editor)
        layout.addWidget(editor)
        layout.addStretch()
        return container

    def _build_access_field_cell(self, field_spec):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedWidth(SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(PERFORMANCE_FIELD_HORIZONTAL_SPACING)

        label = QLabel(field_spec["label_text"])
        label.setFixedSize(END_TO_END_FIELD_LABEL_WIDTH, 40)
        label.setWordWrap(True)
        layout.addWidget(label)

        if field_spec["kind"] == "combo":
            editor = QComboBox()
            editor.addItems(field_spec["options"])
            editor.setObjectName("formComboBox")
            editor.setFixedSize(END_TO_END_FIELD_INPUT_WIDTH, 36)
        else:
            editor = UnitLineEdit(field_spec.get("value", ""), field_spec.get("unit_text", ""))
            editor.setFixedSize(END_TO_END_FIELD_INPUT_WIDTH, 36)

        setattr(self, field_spec["attr_name"], editor)
        layout.addWidget(editor)
        layout.addStretch()
        return container

    def _build_fields(self):
        self.body_layout.addWidget(
            self._build_widget_grid(
                [
                    self._build_inline_combo_field_cell("发送节点类型:", "sender_node_type_combo"),
                    self._build_inline_combo_field_cell("发送节点ID:", "sender_node_id_combo"),
                    self._build_inline_combo_field_cell("接收节点类型:", "receiver_node_type_combo"),
                    self._build_inline_combo_field_cell("接收节点ID:", "receiver_node_id_combo"),
                ]
            )
        )

        self.body_layout.addWidget(self._build_subsection_title("路径选择策略", major=True))
        self.body_layout.addWidget(
            self._build_widget_grid(
                [
                    self._build_inline_text_field_cell("星间最大跳数:", "max_isl_hops_edit"),
                    self._build_inline_text_field_cell("传输时延权重:", "delay_weight_edit"),
                    self._build_inline_text_field_cell("接入链路信号质量权重:", "snr_weight_edit"),
                    self._build_inline_text_field_cell("链路几何仰角权重:", "elevation_weight_edit"),
                ]
            )
        )

    def set_terminal_runtime_config(self, terminal_config):
        self._terminal_counts = _terminal_counts_from_runtime_config(terminal_config)
        self._refresh_node_selector_options(
            sender_type=_combo_current_value(self.sender_node_type_combo),
            sender_id=_combo_current_value(self.sender_node_id_combo),
            receiver_type=_combo_current_value(self.receiver_node_type_combo),
            receiver_id=_combo_current_value(self.receiver_node_id_combo),
        )

    def refresh_dynamic_options(self):
        if not self._terminal_counts:
            self._terminal_counts = _terminal_counts_from_ui_config()
        self._refresh_node_selector_options(
            sender_type=_combo_current_value(self.sender_node_type_combo),
            sender_id=_combo_current_value(self.sender_node_id_combo),
            receiver_type=_combo_current_value(self.receiver_node_type_combo),
            receiver_id=_combo_current_value(self.receiver_node_id_combo),
        )

    def _refresh_sender_node_type_options(self, selected_value=""):
        _set_combo_value_options(
            self.sender_node_type_combo,
            END_TO_END_SENDER_TYPE_OPTIONS,
            selected_value or _combo_current_value(self.sender_node_type_combo),
        )

    def _refresh_receiver_node_type_options(self, selected_value=""):
        _set_combo_value_options(
            self.receiver_node_type_combo,
            END_TO_END_RECEIVER_TYPE_OPTIONS,
            selected_value or _combo_current_value(self.receiver_node_type_combo),
        )

    def _refresh_sender_node_id_options(self, selected_value=""):
        sender_node_type = _combo_current_value(self.sender_node_type_combo)
        node_ids = _end_to_end_node_id_options(
            sender_node_type,
            self._terminal_counts,
            selected_value or _combo_current_value(self.sender_node_id_combo),
        )
        _set_combo_value_options(
            self.sender_node_id_combo,
            [(node_id, node_id) for node_id in node_ids],
            selected_value or _combo_current_value(self.sender_node_id_combo),
            allow_missing_selected=False,
        )

    def _refresh_receiver_node_id_options(self, selected_value=""):
        receiver_node_type = _combo_current_value(self.receiver_node_type_combo)
        node_ids = _end_to_end_node_id_options(
            receiver_node_type,
            self._terminal_counts,
            selected_value or _combo_current_value(self.receiver_node_id_combo),
        )
        _set_combo_value_options(
            self.receiver_node_id_combo,
            [(node_id, node_id) for node_id in node_ids],
            selected_value or _combo_current_value(self.receiver_node_id_combo),
            allow_missing_selected=False,
        )

    def _refresh_node_selector_options(self, sender_type="", sender_id="", receiver_type="", receiver_id=""):
        self._refresh_sender_node_type_options(selected_value=sender_type)
        self._refresh_receiver_node_type_options(selected_value=receiver_type)
        self._refresh_sender_node_id_options(selected_value=sender_id)
        self._refresh_receiver_node_id_options(selected_value=receiver_id)

    def set_config(self, config):
        nodes = config.get("nodes", {}) or {}
        strategy = config.get("path_selection_strategy", config.get("routing_strategy", {})) or {}
        sender_node_type = config.get(
            "sender_node_type",
            nodes.get("sender_node_type", config.get("sender_type", self.DEFAULT_CONFIG["sender_node_type"])),
        )
        sender_node_id = config.get(
            "sender_node_id",
            nodes.get("sender_node_id", config.get("sender_id", self.DEFAULT_CONFIG["sender_node_id"])),
        )
        receiver_node_type = config.get(
            "receiver_node_type",
            nodes.get("receiver_node_type", config.get("receiver_type", self.DEFAULT_CONFIG["receiver_node_type"])),
        )
        receiver_node_id = config.get(
            "receiver_node_id",
            nodes.get("receiver_node_id", config.get("receiver_id", self.DEFAULT_CONFIG["receiver_node_id"])),
        )
        self._refresh_node_selector_options(
            sender_type=sender_node_type,
            sender_id=sender_node_id,
            receiver_type=receiver_node_type,
            receiver_id=receiver_node_id,
        )
        _set_editor_text(
            self.max_isl_hops_edit,
            config.get(
                "max_isl_hops",
                strategy.get("max_isl_hops", self.DEFAULT_CONFIG["max_isl_hops"]),
            ),
        )
        _set_editor_text(
            self.delay_weight_edit,
            config.get(
                "delay_weight",
                strategy.get(
                    "delay_weight",
                    config.get(
                        "route_transmission_delay_weight",
                        self.DEFAULT_CONFIG["delay_weight"],
                    ),
                ),
            ),
        )
        _set_editor_text(
            self.snr_weight_edit,
            config.get(
                "snr_weight",
                strategy.get("snr_weight", self.DEFAULT_CONFIG["snr_weight"]),
            ),
        )
        _set_editor_text(
            self.elevation_weight_edit,
            config.get(
                "elevation_weight",
                strategy.get("elevation_weight", self.DEFAULT_CONFIG["elevation_weight"]),
            ),
        )
        self._apply_result_display_config(config)
        self.set_time_range(
            config.get("start_time", self.DEFAULT_CONFIG["start_time"]),
            config.get("stop_time", self.DEFAULT_CONFIG["stop_time"]),
        )

    def _apply_result_display_config(self, config):
        super()._apply_result_display_config(config)
        result_display = config.get("result_display", {}) or {}
        selected_metric = result_display.get(
            "metric_selection",
            config.get(
                "result_metric_selection",
                config.get("metric_selection", self.DEFAULT_CONFIG["result_metric_selection"]),
            ),
        )
        if hasattr(self, "result_metric_selection_edit"):
            self.result_metric_selection_edit.setText(selected_metric)
        if hasattr(self, "result_metric_selection_combo"):
            _set_combo_options(
                self.result_metric_selection_combo,
                END_TO_END_RESULT_METRIC_OPTIONS,
                selected_metric,
            )

    def _get_result_display_config(self):
        config = super()._get_result_display_config()
        if hasattr(self, "result_metric_selection_edit"):
            config["result_metric_selection"] = self.result_metric_selection_edit.text().strip()
        if hasattr(self, "result_metric_selection_combo"):
            config["result_metric_selection"] = self.result_metric_selection_combo.currentText().strip()
        return config

    def get_current_config(self):
        sender_node_type = _combo_current_value(self.sender_node_type_combo)
        sender_node_id = _combo_current_value(self.sender_node_id_combo)
        receiver_node_type = _combo_current_value(self.receiver_node_type_combo)
        receiver_node_id = _combo_current_value(self.receiver_node_id_combo)
        return {
            "sender_node_type": sender_node_type,
            "sender_node_id": sender_node_id,
            "receiver_node_type": receiver_node_type,
            "receiver_node_id": receiver_node_id,
            "max_isl_hops": self.max_isl_hops_edit.text().strip(),
            "delay_weight": self.delay_weight_edit.text().strip(),
            "snr_weight": self.snr_weight_edit.text().strip(),
            "elevation_weight": self.elevation_weight_edit.text().strip(),
            **self._get_result_display_config(),
        }


class _CoverageSection(_AnalysisSection):
    """覆盖性能评估子页面。"""

    region_analysis_requested = pyqtSignal(dict)
    route_visibility_analysis_requested = pyqtSignal(dict)
    SHOW_RESULT_USER_FIELDS = False

    DEFAULT_CONFIG = {
        "target_scope": "区域与航线",
        "coverage_metric": "覆盖性能",
        "region_range": "",
        "longitude_range": "",
        "latitude_range": "",
        "grid_resolution_deg": "1.0",
        "mobile_terminal_id": "",
        "min_elevation_angle": "10.0",
        "start_time": "01 Jan 2025 00:00:00.000",
        "stop_time": "01 Jan 2025 00:15:00.000",
    }

    def __init__(self, parent=None):
        self.analysis_action_buttons = []
        super().__init__("覆盖性能评估", self.DEFAULT_CONFIG, parent)
        self._apply_compact_field_layout(input_width=136)

    def _append_result_controls(self):
        self.body_layout.addWidget(self._build_result_display_module())

    def _build_result_display_module(self):
        container = QWidget()
        container.setObjectName("transparentPanel")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        layout.addWidget(self._build_subsection_title("结果展示", major=True))

        action_layout = QGridLayout()
        action_layout.setContentsMargins(PERFORMANCE_GRID_LEFT_MARGIN, 0, 0, 0)
        action_layout.setHorizontalSpacing(18)
        action_layout.setVerticalSpacing(12)
        action_layout.setColumnStretch(2, 1)
        self.region_coverage_result_button = self._build_action_button("区域覆盖性结果展示")
        self.route_visibility_result_button = self._build_action_button("航线可见性结果展示")
        self.region_coverage_download_button = self._build_action_button("区域覆盖性评估仿真结果图批量下载")
        self.route_visibility_download_button = self._build_action_button("航线可见性评估仿真结果图批量下载")
        for button in (self.region_coverage_download_button, self.route_visibility_download_button):
            button.setEnabled(False)
            button.setStyleSheet("QPushButton:disabled { color: #9aa5b1; background-color: #f4f6f8; }")
            button.setToolTip("请先完成对应分析并生成本次PNG结果。")
        action_layout.addWidget(self.region_coverage_result_button, 0, 0)
        action_layout.addWidget(self.region_coverage_download_button, 0, 1)
        action_layout.addWidget(self.route_visibility_result_button, 1, 0)
        action_layout.addWidget(self.route_visibility_download_button, 1, 1)

        self.result_export_buttons = [
            ("coverage_region", self.region_coverage_result_button),
            ("coverage_route_visibility", self.route_visibility_result_button),
        ]
        self.batch_download_buttons = [
            ("coverage_region", self.region_coverage_download_button),
            ("coverage_route_visibility", self.route_visibility_download_button),
        ]
        layout.addLayout(action_layout)
        return container

    def _build_inline_text_field_cell(self, label_text, attr_name, hint_text=None):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedWidth(SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(PERFORMANCE_FIELD_HORIZONTAL_SPACING)

        label = QLabel(label_text)
        label.setFixedSize(SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH, PERFORMANCE_FIELD_ROW_HEIGHT)
        label.setWordWrap(True)
        layout.addWidget(label)

        editor = UnitLineEdit()
        editor.setFixedSize(SIMULATION_ANALYSIS_FIELD_INPUT_WIDTH, 36)
        setattr(self, attr_name, editor)
        layout.addWidget(editor)

        if hint_text:
            hint = QLabel(hint_text)
            layout.addWidget(hint)

        layout.addStretch()
        return container

    def _build_inline_combo_field_cell(self, label_text, attr_name):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedWidth(SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(PERFORMANCE_FIELD_HORIZONTAL_SPACING)

        label = QLabel(label_text)
        label.setFixedSize(SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH, PERFORMANCE_FIELD_ROW_HEIGHT)
        label.setWordWrap(True)
        layout.addWidget(label)

        editor = QComboBox()
        editor.setObjectName("formComboBox")
        editor.setFixedSize(SIMULATION_ANALYSIS_FIELD_INPUT_WIDTH, 36)
        setattr(self, attr_name, editor)
        layout.addWidget(editor)
        layout.addStretch()
        return container

    def _build_inline_range_field_cell(self, label_text, attr_name):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedWidth(SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(PERFORMANCE_FIELD_HORIZONTAL_SPACING)

        label = QLabel(label_text)
        label.setFixedSize(SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH, PERFORMANCE_FIELD_ROW_HEIGHT)
        label.setWordWrap(True)
        layout.addWidget(label)

        editor = UnitLineEdit(unit_text="°")
        editor.setFixedSize(SIMULATION_ANALYSIS_FIELD_INPUT_WIDTH, 36)
        setattr(self, attr_name, editor)
        layout.addWidget(editor)
        layout.addStretch()
        return container

    def _build_region_range_field_cell(self):
        container = QWidget()
        container.setObjectName("fieldCell")
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        layout.addWidget(self._build_inline_range_field_cell("经度范围：", "longitude_range_min_edit"))
        layout.addWidget(self._build_inline_range_field_cell("", "longitude_range_max_edit"))
        layout.addWidget(self._build_inline_range_field_cell("纬度范围：", "latitude_range_min_edit"))
        layout.addWidget(self._build_inline_range_field_cell("", "latitude_range_max_edit"))

        layout.addStretch()
        return container

    def _build_widget_grid_with_action(self, cells, button_attr_name, button_slot, button_text):
        container = QWidget()
        container.setObjectName("transparentPanel")
        outer_layout = QHBoxLayout(container)
        outer_layout.setContentsMargins(PERFORMANCE_GRID_LEFT_MARGIN, 0, 0, 0)
        outer_layout.setSpacing(18)

        grid_host = QWidget()
        grid_host.setObjectName("transparentPanel")
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(PERFORMANCE_GRID_HORIZONTAL_SPACING)
        grid.setVerticalSpacing(PERFORMANCE_GRID_VERTICAL_SPACING)

        for column in range(4):
            grid.setColumnMinimumWidth(column, SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)

        for index, cell in enumerate(cells):
            row = index // 4
            column = index % 4
            grid.addWidget(cell, row, column)

        action_button = self._build_action_button(button_text)
        action_button.clicked.connect(button_slot)
        setattr(self, button_attr_name, action_button)

        outer_layout.addWidget(grid_host)
        outer_layout.addStretch()
        outer_layout.addWidget(action_button)
        return container

    def _build_fields(self):
        self.body_layout.addWidget(self._build_subsection_title("区域覆盖性分析", major=True))
        self.body_layout.addWidget(
            self._build_widget_grid_with_action(
                [
                    self._build_inline_range_field_cell("经度范围：", "longitude_range_min_edit"),
                    self._build_inline_range_field_cell("", "longitude_range_max_edit"),
                    self._build_inline_range_field_cell("纬度范围：", "latitude_range_min_edit"),
                    self._build_inline_range_field_cell("", "latitude_range_max_edit"),
                    self._build_inline_range_field_cell("网格分辨率：", "grid_resolution_edit"),
                ],
                "region_analysis_button",
                self._emit_region_analysis_config,
                "覆盖性分析",
            )
        )

        self.body_layout.addWidget(self._build_subsection_title("航线可见性分析", major=True))
        self.body_layout.addWidget(
            self._build_widget_grid_with_action(
                [
                    self._build_inline_combo_field_cell("可移动终端ID：", "mobile_terminal_id_combo"),
                    self._build_inline_range_field_cell("终端对星最低几何仰角：", "min_elevation_angle_edit"),
                ],
                "route_visibility_analysis_button",
                self._emit_route_visibility_analysis_config,
                "可见性分析",
            )
        )
        self.analysis_action_buttons = [
            ("coverage_region", self.region_analysis_button),
            ("coverage_route_visibility", self.route_visibility_analysis_button),
        ]

    def _emit_region_analysis_config(self):
        self.region_analysis_requested.emit(self.get_current_config())

    def _emit_route_visibility_analysis_config(self):
        self.route_visibility_analysis_requested.emit(self.get_current_config())

    def refresh_dynamic_options(self):
        self._refresh_mobile_terminal_id_options(self.mobile_terminal_id_combo.currentText())

    def _refresh_mobile_terminal_id_options(self, selected_id=""):
        selected_id = str(selected_id or "").strip()
        terminal_ids = _flying_terminal_ids_from_ui_config(selected_id)
        current_text = self.mobile_terminal_id_combo.currentText()
        selected_id = selected_id or current_text
        self.mobile_terminal_id_combo.clear()
        self.mobile_terminal_id_combo.addItems(terminal_ids)
        index = self.mobile_terminal_id_combo.findText(selected_id) if selected_id else 0
        if index < 0 and terminal_ids:
            index = 0
        if index >= 0:
            self.mobile_terminal_id_combo.setCurrentIndex(index)

    @staticmethod
    def _split_range_pair(value):
        if isinstance(value, (list, tuple)):
            parts = [str(item) for item in value]
        else:
            parts = [item.strip() for item in str(value or "").replace("，", ",").split(",")]
        parts = [item for item in parts if item]
        if not parts:
            return "", ""
        if len(parts) == 1:
            return parts[0], ""
        return parts[0], parts[1]

    @staticmethod
    def _join_range_pair(start_value, end_value):
        values = [start_value.strip(), end_value.strip()]
        return ",".join([value for value in values if value])

    def set_config(self, config):
        longitude_range = config.get("longitude_range", "")
        latitude_range = config.get("latitude_range", "")
        if isinstance(longitude_range, dict):
            longitude_range = ",".join(
                str(value)
                for value in (longitude_range.get("min", ""), longitude_range.get("max", ""))
                if value not in ("", None)
            )
        if isinstance(latitude_range, dict):
            latitude_range = ",".join(
                str(value)
                for value in (latitude_range.get("min", ""), latitude_range.get("max", ""))
                if value not in ("", None)
            )
        if not longitude_range and not latitude_range:
            region_values = config.get("region_range_values")
            if region_values is None:
                legacy_region_range = config.get("region_range", self.DEFAULT_CONFIG["region_range"])
                if isinstance(legacy_region_range, dict):
                    longitude_range = legacy_region_range.get("longitude_range", "")
                    latitude_range = legacy_region_range.get("latitude_range", "")
                    region_values = None
                elif isinstance(legacy_region_range, (list, tuple)):
                    region_values = list(legacy_region_range)
                elif isinstance(legacy_region_range, str) and legacy_region_range:
                    region_values = [item.strip() for item in legacy_region_range.replace("，", ",").split(",")]
            if region_values:
                region_values = [str(value) for value in region_values]
                if len(region_values) >= 4:
                    longitude_range = ",".join(region_values[:2])
                    latitude_range = ",".join(region_values[2:4])
                elif len(region_values) >= 2:
                    longitude_range = region_values[0]
                    latitude_range = region_values[1]
        longitude_min, longitude_max = self._split_range_pair(longitude_range)
        latitude_min, latitude_max = self._split_range_pair(latitude_range)
        longitude_min = config.get("longitude_range_min", longitude_min)
        longitude_max = config.get("longitude_range_max", longitude_max)
        latitude_min = config.get("latitude_range_min", latitude_min)
        latitude_max = config.get("latitude_range_max", latitude_max)
        self.longitude_range_min_edit.setText(str(longitude_min))
        self.longitude_range_max_edit.setText(str(longitude_max))
        self.latitude_range_min_edit.setText(str(latitude_min))
        self.latitude_range_max_edit.setText(str(latitude_max))
        grid_resolution = config.get(
            "grid_resolution_deg",
            config.get("grid_resolution", self.DEFAULT_CONFIG["grid_resolution_deg"]),
        )
        if grid_resolution in ("", None):
            grid_resolution = self.DEFAULT_CONFIG["grid_resolution_deg"]
        self.grid_resolution_edit.setText(str(grid_resolution))
        route_visibility = config.get("route_visibility", {})
        if not isinstance(route_visibility, dict):
            route_visibility = {}
        mobile_terminal_id = config.get(
            "mobile_terminal_id",
            route_visibility.get("mobile_terminal_id", self.DEFAULT_CONFIG["mobile_terminal_id"]),
        )
        self._refresh_mobile_terminal_id_options(
            mobile_terminal_id
        )
        min_elevation_angle = config.get(
            "min_elevation_angle",
            config.get(
                "min_elevation_angle_deg",
                route_visibility.get("min_elevation_angle_deg", self.DEFAULT_CONFIG["min_elevation_angle"]),
            ),
        )
        if min_elevation_angle in ("", None):
            min_elevation_angle = self.DEFAULT_CONFIG["min_elevation_angle"]
        self.min_elevation_angle_edit.setText(str(min_elevation_angle))
        self._apply_result_display_config(config)
        self.set_time_range(
            config.get("start_time", self.DEFAULT_CONFIG["start_time"]),
            config.get("stop_time", self.DEFAULT_CONFIG["stop_time"]),
        )

    def get_current_config(self):
        longitude_min = self.longitude_range_min_edit.text().strip()
        longitude_max = self.longitude_range_max_edit.text().strip()
        latitude_min = self.latitude_range_min_edit.text().strip()
        latitude_max = self.latitude_range_max_edit.text().strip()
        return {
            "longitude_range_min": longitude_min,
            "longitude_range_max": longitude_max,
            "latitude_range_min": latitude_min,
            "latitude_range_max": latitude_max,
            "grid_resolution_deg": self.grid_resolution_edit.text().strip(),
            "mobile_terminal_id": self.mobile_terminal_id_combo.currentText().strip(),
            "min_elevation_angle": self.min_elevation_angle_edit.text().strip(),
        }


class _AntennaPatternSection(_AnalysisSection):
    """天线方向图评估子页面。"""

    SHOW_RESULT_USER_FIELDS = False
    TRAJECTORY_FILE_NAME_PATTERN = re.compile(
        r"^Flying_Terminal_(0|[1-9]\d*)\.csv$"
    )
    TRAJECTORY_IMPORT_DIR = input_files_target_dir(
        "Performance_Evaluation",
        "Antenna_Pattern_Evaluation",
        "Import_File",
    )

    DEFAULT_CONFIG = {
        "cn0": "10.0",
        "output_angle_step": "1.0",
        "trajectory_attitude_files": [],
        "start_time": "01 Jan 2025 00:00:00.000",
        "stop_time": "01 Jan 2025 00:15:00.000",
    }

    def __init__(self, parent=None):
        self._trajectory_attitude_files = []
        self._enabled_system_keys = ()
        super().__init__("天线方向图评估", self.DEFAULT_CONFIG, parent)
        self._apply_compact_field_layout(columns=3)

    def _build_result_display_module(self):
        container = QWidget()
        container.setObjectName("transparentPanel")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(self._build_subsection_title("结果展示", major=True))
        action_layout = QHBoxLayout()
        action_layout.setContentsMargins(PERFORMANCE_GRID_LEFT_MARGIN, 0, 0, 0)
        action_layout.setSpacing(18)
        self.export_button = self._build_action_button("结果展示")
        action_layout.addWidget(self.export_button)
        self.batch_download_button = self._build_action_button("天线方向图评估仿真结果图批量下载")
        self.batch_download_button.setEnabled(False)
        self.batch_download_button.setStyleSheet(
            "QPushButton:disabled { color: #9aa5b1; background-color: #f4f6f8; }"
        )
        self.batch_download_button.setToolTip("请先成功完成本次天线方向图评估。")
        action_layout.addWidget(self.batch_download_button)
        action_layout.addStretch()
        layout.addLayout(action_layout)
        return container

    def _build_inline_text_field_cell(
        self,
        label_text,
        attr_name,
        unit_text=None,
        read_only=False,
        input_width=SIMULATION_ANALYSIS_FIELD_INPUT_WIDTH,
    ):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedWidth(
            SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH
            + PERFORMANCE_FIELD_HORIZONTAL_SPACING
            + input_width
        )
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(PERFORMANCE_FIELD_HORIZONTAL_SPACING)

        label = QLabel(label_text)
        label.setFixedSize(SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH, 40)
        label.setWordWrap(True)
        layout.addWidget(label)

        editor = UnitLineEdit(unit_text=unit_text)
        editor.setFixedSize(input_width, 36)
        editor.setReadOnly(read_only)
        setattr(self, attr_name, editor)
        layout.addWidget(editor)
        layout.addStretch()
        return container

    @staticmethod
    def _system_status_text(enabled_system_keys):
        labels = [system_display_name(key) for key in enabled_system_keys]
        if not labels:
            return "未检测到已启用系统"
        if len(labels) == 1:
            return labels[0]
        return "多系统场景（{}）".format("、".join(labels))

    def refresh_dynamic_options(self):
        """刷新当前已保存场景对应的天线方向图评估系统状态。"""
        self._enabled_system_keys = tuple(
            _enabled_satellite_system_keys_from_ui_config()
        )
        status_text = self._system_status_text(self._enabled_system_keys)
        self.current_system_edit.setText(status_text)
        self.current_system_edit.setToolTip(status_text)

    def _build_import_button_cell(self):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedWidth(SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(PERFORMANCE_FIELD_HORIZONTAL_SPACING)

        self.trajectory_attitude_file_button = QPushButton("导入文件")
        self.trajectory_attitude_file_button.setObjectName("importButton")
        self.trajectory_attitude_file_button.setFixedSize(180, 40)
        self.trajectory_attitude_file_button.clicked.connect(
            self._import_trajectory_attitude_files
        )
        layout.addWidget(self.trajectory_attitude_file_button)
        layout.addStretch()
        return container

    def _build_output_angle_step_cell(self):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedWidth(SIMULATION_ANALYSIS_FIELD_CELL_WIDTH)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(PERFORMANCE_FIELD_HORIZONTAL_SPACING)

        label = QLabel("方向图间隔：")
        label.setFixedSize(SIMULATION_ANALYSIS_FIELD_LABEL_WIDTH, 40)
        layout.addWidget(label)

        self.output_angle_step_combo = QComboBox()
        self.output_angle_step_combo.setObjectName("formComboBox")
        self.output_angle_step_combo.setFixedSize(SIMULATION_ANALYSIS_FIELD_INPUT_WIDTH, 36)
        self.output_angle_step_combo.addItems(["1.0", "0.5"])
        layout.addWidget(self.output_angle_step_combo)
        layout.addStretch()
        return container

    def _build_fields(self):
        self.body_layout.addWidget(
            self._build_widget_grid(
                [
                    self._build_inline_text_field_cell(
                        "当前评估系统：",
                        "current_system_edit",
                        read_only=True,
                        input_width=220,
                    ),
                    self._build_inline_text_field_cell("目标C/N₀：", "cn0_edit", "dB"),
                    self._build_output_angle_step_cell(),
                ]
            )
        )
        self.body_layout.addWidget(self._build_subsection_title("轨迹与姿态", major=True))
        self.body_layout.addWidget(self._build_widget_grid([self._build_import_button_cell()]))

    @classmethod
    def _validate_trajectory_attitude_file_selection(cls, file_paths):
        """检查本次选择的文件能否组成连续的飞行终端集合。"""
        file_entries = []
        invalid_file_names = []

        for file_path in file_paths:
            file_name = os.path.basename(file_path)
            match = cls.TRAJECTORY_FILE_NAME_PATTERN.fullmatch(file_name)
            if match is None:
                invalid_file_names.append(file_name)
                continue
            file_entries.append((int(match.group(1)), file_name))

        if invalid_file_names:
            raise ValueError(
                "轨迹与姿态文件必须严格命名为 "
                "Flying_Terminal_0.csv、Flying_Terminal_1.csv，依次类推。\n\n"
                "不符合要求的文件：\n{}".format("\n".join(invalid_file_names))
            )

        terminal_indexes = [item[0] for item in file_entries]
        duplicate_indexes = sorted(
            {
                terminal_index
                for terminal_index in terminal_indexes
                if terminal_indexes.count(terminal_index) > 1
            }
        )
        if duplicate_indexes:
            raise ValueError(
                "本次选择中存在重复的终端编号：{}。".format(
                    ", ".join(str(index) for index in duplicate_indexes)
                )
            )

        sorted_indexes = sorted(terminal_indexes)
        expected_indexes = list(range(len(sorted_indexes)))
        if sorted_indexes != expected_indexes:
            required_indexes = list(range(sorted_indexes[-1] + 1))
            missing_indexes = sorted(set(required_indexes) - set(sorted_indexes))
            raise ValueError(
                "终端文件编号必须从 0 开始并且连续。\n\n"
                "当前编号：{}\n"
                "缺少编号：{}".format(
                    ", ".join(str(index) for index in sorted_indexes),
                    ", ".join(str(index) for index in missing_indexes) or "无",
                )
            )

    def _import_trajectory_attitude_files(self):
        """选择本次全部轨迹文件，并在校验通过后整批替换旧文件。"""
        imported_files = select_scan_and_stage_files(
            self,
            "选择轨迹与姿态文件",
            target_dir=self.TRAJECTORY_IMPORT_DIR,
            replace_existing=True,
            file_filter="CSV 文件 (*.csv)",
            selection_validator=self._validate_trajectory_attitude_file_selection,
        )
        if not imported_files:
            return

        self._sync_trajectory_attitude_files_with_import_dir()

    def _sync_trajectory_attitude_files_with_import_dir(self):
        """始终以固定导入目录中的实际文件作为界面运行状态。"""
        os.makedirs(self.TRAJECTORY_IMPORT_DIR, exist_ok=True)

        synchronized_items = []
        for file_name in os.listdir(self.TRAJECTORY_IMPORT_DIR):
            absolute_path = os.path.abspath(
                os.path.join(self.TRAJECTORY_IMPORT_DIR, file_name)
            )
            if not os.path.isfile(absolute_path):
                continue
            match = self.TRAJECTORY_FILE_NAME_PATTERN.fullmatch(file_name)
            synchronized_items.append(
                {
                    "file_name": file_name,
                    "file_path": _project_relative_path(absolute_path),
                    "terminal_index": int(match.group(1)) if match else None,
                }
            )

        synchronized_items.sort(
            key=lambda item: (
                item["terminal_index"] is None,
                item["terminal_index"] if item["terminal_index"] is not None else 0,
                item["file_name"].lower(),
            )
        )

        self._trajectory_attitude_files = synchronized_items
        if hasattr(self, "trajectory_attitude_file_button"):
            file_names = [item["file_name"] for item in synchronized_items]
            tooltip = "\n".join(file_names) if file_names else "尚未导入轨迹与姿态文件"
            self.trajectory_attitude_file_button.setToolTip(tooltip)

    def set_config(self, config):
        self.cn0_edit.setText(
            str(config.get("cn0", config.get("cn0_db_hz", self.DEFAULT_CONFIG["cn0"])))
        )
        self.output_angle_step_combo.setCurrentText(
            str(
                config.get(
                    "output_angle_step",
                    config.get(
                        "output_angle_step_deg",
                        self.DEFAULT_CONFIG["output_angle_step"],
                    ),
                )
            )
        )
        self.refresh_dynamic_options()
        self._sync_trajectory_attitude_files_with_import_dir()
        self._apply_result_display_config(config)
        self.set_time_range(
            config.get("start_time", self.DEFAULT_CONFIG["start_time"]),
            config.get("stop_time", self.DEFAULT_CONFIG["stop_time"]),
        )

    def get_current_config(self):
        self.refresh_dynamic_options()
        self._sync_trajectory_attitude_files_with_import_dir()
        trajectory_attitude_files = [
            item["file_path"]
            for item in self._trajectory_attitude_files
        ]
        return {
            "cn0": self.cn0_edit.text().strip(),
            "output_angle_step": self.output_angle_step_combo.currentText(),
            "trajectory_attitude_files": trajectory_attitude_files,
            "_enabled_system_keys": list(self._enabled_system_keys),
        }


class PerformancePage(QWidget):
    """性能评估页，提供与场景设定页一致的页内子页面切换。"""

    config_committed = pyqtSignal(str, dict)
    result_export_requested = pyqtSignal(str)
    batch_export_requested = pyqtSignal(str)

    SUBPAGE_SPECS = [
        ("system_common", "系统通用配置", _SystemCommonSection),
        ("link_quality", "链路质量评估", _LinkQualitySection),
        ("end_to_end", "端到端性能评估", _EndToEndSection),
        ("coverage", "覆盖性能评估", _CoverageSection),
        ("antenna_pattern", "天线方向图评估", _AntennaPatternSection),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sections = {}
        self._build_ui()
        self._connect_signals()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        secondary_group = QWidget()
        secondary_group_layout = QVBoxLayout(secondary_group)
        secondary_group_layout.setContentsMargins(16, 0, 16, 0)
        secondary_group_layout.setSpacing(4)

        self.secondary_tabs = TabHeader(
            [label for _key, label, _factory in self.SUBPAGE_SPECS],
            active_index=0,
            button_size=(0, 30),
            equal_width=True,
            layout_margins=(0, 0, 0, 0),
            spacing=8,
            button_font_size=15,
            button_object_name="performanceSubpageNavButton",
        )
        secondary_group_layout.addWidget(self.secondary_tabs)
        layout.addWidget(secondary_group)

        content_area = QWidget()
        content_area.setObjectName("performanceContentArea")
        content_layout = QVBoxLayout(content_area)
        content_layout.setContentsMargins(16, 12, 16, 16)
        content_layout.setSpacing(14)

        self.sub_pages = QStackedWidget()
        self.sub_pages.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self.secondary_tabs.current_changed.connect(self._switch_sub_page)

        self.sections = {
            section_key: section_factory(self)
            for section_key, _label, section_factory in self.SUBPAGE_SPECS
        }
        for section_key, _label, _factory in self.SUBPAGE_SPECS:
            self.sub_pages.addWidget(self.sections[section_key])
        self._sync_link_capacity_modulation_coding_options()
        self._refresh_sub_page_height()
        content_layout.addWidget(self.sub_pages)

        self.bottom_fill = QWidget()
        self.bottom_fill.setObjectName("performanceBottomFill")
        content_layout.addWidget(self.bottom_fill, 1)

        layout.addWidget(content_area, 1)

    def _connect_signals(self):
        for section_key, section in self.sections.items():
            section.config_committed.connect(
                lambda config, key=section_key: self._emit_section_config(key, config)
            )
            if hasattr(section, "region_analysis_requested"):
                section.region_analysis_requested.connect(
                    lambda config: self._emit_section_config("coverage_region", config)
                )
            if hasattr(section, "route_visibility_analysis_requested"):
                section.route_visibility_analysis_requested.connect(
                    lambda config: self._emit_section_config("coverage_route_visibility", config)
                )
            if hasattr(section, "export_button"):
                section.export_button.clicked.connect(
                    lambda _checked=False, key=section_key: self.result_export_requested.emit(key)
                )
            if hasattr(section, "batch_download_button"):
                section.batch_download_button.clicked.connect(
                    lambda _checked=False, key=section_key: self.batch_export_requested.emit(key)
                )
            for result_key, button in getattr(section, "batch_download_buttons", []):
                button.clicked.connect(
                    lambda _checked=False, key=result_key: self.batch_export_requested.emit(key)
                )
            for result_key, button in getattr(section, "result_export_buttons", []):
                button.clicked.connect(
                    lambda _checked=False, key=result_key: self.result_export_requested.emit(key)
                )

    def _switch_sub_page(self, index):
        self.sub_pages.setCurrentIndex(index)
        current_page = self.sub_pages.currentWidget()
        if current_page is not None and hasattr(current_page, "refresh_dynamic_options"):
            current_page.refresh_dynamic_options()
        if 0 <= index < len(self.SUBPAGE_SPECS):
            section_key = self.SUBPAGE_SPECS[index][0]
            if section_key == "link_quality":
                self._sync_link_capacity_modulation_coding_options()
        self._refresh_sub_page_height()

    def _refresh_sub_page_height(self):
        current_page = self.sub_pages.currentWidget()
        if current_page is None:
            return
        self.sub_pages.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Maximum)
        self.sub_pages.setFixedHeight(current_page.sizeHint().height())

    def _sync_link_capacity_modulation_coding_options(self):
        system_common = self.sections.get("system_common")
        if system_common is None or not hasattr(system_common, "get_link_capacity_modulation_coding_options"):
            return {}
        options = system_common.get_link_capacity_modulation_coding_options()
        for section_key in ("link_quality",):
            section = self.sections.get(section_key)
            if section is not None and hasattr(section, "set_link_capacity_modulation_coding_options"):
                section.set_link_capacity_modulation_coding_options(options)
        return options

    def set_terminal_runtime_config(self, terminal_config):
        for section_key in ("link_quality", "end_to_end"):
            section = self.sections.get(section_key)
            if section is not None and hasattr(section, "set_terminal_runtime_config"):
                section.set_terminal_runtime_config(terminal_config)

    def set_link_quality_satellite_runtime_config(self, geo_systems, system4_config):
        """Pass the currently enabled satellite systems to the link-quality page."""
        geo_systems = geo_systems or {}
        enabled_system_keys = []
        for system_number in range(1, 4):
            system_key = f"system{system_number}"
            system_config = geo_systems.get(system_key, {}) or {}
            if isinstance(system_config, dict) and _positive_int(
                system_config.get("geo_satellite_count")
            ) > 0:
                enabled_system_keys.append(system_key)

        system4_config = system4_config or {}
        if isinstance(system4_config, dict):
            polar_enabled = (
                _positive_int(system4_config.get("polar_orbit_plane_count")) > 0
                and _positive_int(system4_config.get("polar_satellite_count")) > 0
            )
            tilted_enabled = (
                _positive_int(system4_config.get("tilted_orbit_plane_count")) > 0
                and _positive_int(system4_config.get("tilted_satellite_count")) > 0
            )
            if polar_enabled or tilted_enabled:
                enabled_system_keys.append("system4")

        link_quality = self.sections.get("link_quality")
        if (
            link_quality is not None
            and hasattr(link_quality, "set_enabled_satellite_system_keys")
        ):
            link_quality.set_enabled_satellite_system_keys(enabled_system_keys)

    def _emit_section_config(self, section_key, config):
        if section_key == "link_quality":
            config = dict(config)
            config.update(self._get_shared_access_handover_config())
        self.config_committed.emit(section_key, config)

    def _get_shared_access_handover_config(self):
        system_common = self.sections.get("system_common")
        if system_common is None:
            return {"access_handover_strategy": "", "handover_threshold": ""}
        config = system_common.get_current_config()
        return {
            "access_handover_strategy": config.get("access_handover_strategy", ""),
            "handover_threshold": config.get("handover_threshold", ""),
        }

    def get_all_configs(self):
        """返回性能评估页内所有子页面的当前配置。"""
        self._sync_link_capacity_modulation_coding_options()
        configs = {
            section_key: section.get_current_config()
            for section_key, section in self.sections.items()
        }
        shared_access_handover = self._get_shared_access_handover_config()
        for section_key in ("link_quality",):
            configs[section_key].update(shared_access_handover)
        return configs
