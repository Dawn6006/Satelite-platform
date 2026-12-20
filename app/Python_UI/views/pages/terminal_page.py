# -*- coding: utf-8 -*-
"""终端配置静态原型页。"""

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QButtonGroup,
    # todo start: stk - 节点配置分组框
    QGroupBox,
    QGridLayout,
    # todo end: stk - 节点配置分组框
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from Result_Display.Performance_Results.system_display_names import system_display_name

from ..components import SectionPanel, UnitLineEdit
from .secure_import import (
    input_files_target_dir,
    project_target_dir,
    project_relative_path,
    select_scan_and_stage_file,
    select_scan_and_stage_files,
)
from Scenario_Create.convert_17col_csv_to_stk import convert_all_17col_csv_to_stk
from Scenario_Create.input_validator import (
    validate_flying_trajectory_files,
    validate_pattern_file,
    validate_position_file,
)


class TerminalPage(QWidget):
    MODE_LEFT_MARGIN = 15
    SUBSECTION_LABEL_X = 15
    SUBSECTION_ROW_HEIGHT = 30
    GRID_LEFT_MARGIN = 15
    FIELD_LABEL_WIDTH = 122
    FIELD_INPUT_WIDTH = 138
    FIELD_CELL_WIDTH = 268
    FIELD_ROW_HEIGHT = 40
    OPTION_LEFT_WIDTH = 164

    def __init__(self, parent=None):
        super().__init__(parent)
        self.field_editors = {}
        self.mode_radios = {}
        self.mode_values = {}
        self.import_file_paths = {}
        self.import_buttons = {}  # 默认参数设置：按文件字段保存对应的导入按钮。
        self._build_ui()
        self._apply_compact_layout()

    def _apply_compact_layout(self):
        """Keep the existing controls and connections while compacting the page."""
        self.setObjectName("compactTerminalPage")
        self.setStyleSheet("""
            QWidget#compactTerminalPage QGroupBox {
                border: 1px solid #e1e8ed; border-radius: 4px;
                margin-top: 10px; padding: 0px; font-size: 20px;
            }
            QWidget#compactTerminalPage QGroupBox::title {
                font-size: 20px; padding: 0px 6px;
            }
            QWidget#compactTerminalPage QGroupBox#beamConfigGroup {
                margin-top: 8px; padding: 0px; font-size: 18px;
            }
            QWidget#compactTerminalPage QGroupBox#beamConfigGroup::title {
                subcontrol-origin: margin; subcontrol-position: top left;
                left: 12px; padding: 0px 6px; background-color: white;
                color: #2f80ed; font-size: 18px; font-weight: bold;
            }
            QWidget#compactTerminalPage QWidget#terminalBeamPanel {
                background-color: white; border: 1px solid #e1e8ed;
                border-radius: 4px;
            }
            QWidget#compactTerminalPage QLabel[compactTerminalField="true"] {
                font-size: 16px;
            }
            QWidget#compactTerminalPage QLineEdit[compactTerminalInput="true"] {
                font-size: 16px; padding: 3px 8px; border-width: 1px;
                border-radius: 4px;
            }
            QWidget#compactTerminalPage QLabel#majorSubSectionTitle {
                color: #2f80ed; font-size: 18px; font-weight: bold;
                padding-top: 4px;
            }
            QWidget#compactTerminalPage QLabel#subSectionTitle {
                font-size: 16px; padding-top: 0px;
            }
            QWidget#compactTerminalPage QPushButton#importButton {
                padding: 4px 12px;
            }
        """)
        self.layout().setContentsMargins(16, 8, 16, 12)
        self.layout().setSpacing(10)
        for group in self.findChildren(QGroupBox):
            group.layout().setContentsMargins(12, 18, 12, 10)
            group.layout().setSpacing(8 if group.objectName() == "beamConfigGroup" else 10)

        rows = {}
        for key, editor in self.field_editors.items():
            antenna_field = key.startswith("system") and "_antenna_" in key
            label_width = 70 if antenna_field else 100
            input_width = 138
            if antenna_field:
                input_width = 120 if key.endswith(("_max_eirp", "_max_gt")) else 90
            editor.setProperty("compactTerminalInput", True)
            editor.setFixedSize(input_width, 32)
            cell = editor.parentWidget()
            cell.setMinimumWidth(label_width + 6 + input_width)
            cell.setMaximumWidth(16777215)
            cell.layout().setSpacing(6)
            cell.layout().addStretch()
            label = cell.layout().itemAt(0).widget()
            label.setProperty("compactTerminalField", True)
            label.setFixedSize(label_width, 34)
            label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            for widget in (editor, label):
                widget.style().unpolish(widget)
                widget.style().polish(widget)
            row_host = cell.parentWidget()
            rows[row_host] = antenna_field

        for row_host, antenna_fields in rows.items():
            row_layout = row_host.layout()
            row_layout.setSpacing(8 if antenna_fields else 12)
            for index in reversed(range(row_layout.count())):
                if row_layout.itemAt(index).spacerItem() is not None:
                    row_layout.takeAt(index)
                else:
                    row_layout.setStretch(index, 1)
            grid_host = row_host.parentWidget()
            grid_host.layout().setSpacing(8)
            outer = grid_host.parentWidget().layout()
            outer.setContentsMargins(0 if antenna_fields else 13, 0, 0, 0)
            if outer.count() == 2 and outer.itemAt(1).spacerItem() is not None:
                outer.takeAt(1)
            outer.setStretch(0, 1)

        for axis in ("longitude", "latitude"):
            start = self.field_editors[f"fixed_{axis}_range_min"].parentWidget()
            end = self.field_editors[f"fixed_{axis}_range_max"].parentWidget()
            row = start.parentWidget().layout()
            index = row.indexOf(start)
            row.removeWidget(start)
            row.removeWidget(end)
            pair = QWidget()
            pair.setObjectName("transparentPanel")
            pair_layout = QHBoxLayout(pair)
            pair_layout.setContentsMargins(0, 0, 0, 0)
            pair_layout.setSpacing(8)
            start.setFixedWidth(244)
            end.setFixedWidth(164)
            end_label = end.layout().itemAt(0).widget()
            end_label.setText("至")
            end_label.setFixedWidth(20)
            end_label.setAlignment(Qt.AlignCenter)
            pair_layout.addWidget(start)
            pair_layout.addWidget(end)
            pair_layout.addStretch()
            row.insertWidget(index, pair, 1)

        # Reparent the four existing antenna sections; their editors and signals remain intact.
        antenna_grid_host = QWidget()
        antenna_grid_host.setObjectName("transparentPanel")
        antenna_grid = QGridLayout(antenna_grid_host)
        antenna_grid.setContentsMargins(0, 0, 0, 0)
        antenna_grid.setSpacing(12)
        for column in range(2):
            antenna_grid.setColumnStretch(column, 1)
        for number in range(1, 5):
            radio = self.mode_radios[f"system{number}_antenna_mode"]["import"]
            panel = radio.parentWidget().parentWidget().parentWidget()
            source_layout = panel.parentWidget().layout()
            index = source_layout.indexOf(panel)
            source_layout.removeWidget(panel)
            if number == 1:
                source_layout.insertWidget(index, antenna_grid_host)
            panel.setObjectName("terminalBeamPanel")
            panel.layout().setContentsMargins(12, 8, 12, 10)
            panel.layout().setSpacing(8)
            antenna_grid.addWidget(panel, (number - 1) // 2, (number - 1) % 2)

        for label in self.findChildren(QLabel):
            if label.objectName() == "majorSubSectionTitle":
                label.parentWidget().setFixedHeight(self.SUBSECTION_ROW_HEIGHT)
                label.setFixedHeight(self.SUBSECTION_ROW_HEIGHT)
            elif label.objectName() == "subSectionTitle":
                label.parentWidget().setFixedHeight(22)
                label.setFixedHeight(22)
        for button in self.findChildren(QPushButton):
            if button.objectName() == "importButton":
                button.setFixedHeight(34)
        for stack in self.findChildren(QStackedWidget):
            stack.parentWidget().layout().setSpacing(6)
            stack.currentChanged.connect(self._schedule_compact_stack_layout)
        self._schedule_compact_stack_layout()

    def _schedule_compact_stack_layout(self, *_args):
        QTimer.singleShot(0, self._fit_compact_mode_stacks)

    def _fit_compact_mode_stacks(self):
        for stack in self.findChildren(QStackedWidget):
            current = stack.currentWidget()
            if current.layout() is not None:
                current.layout().activate()
            height = max(0, current.sizeHint().height(), current.minimumSizeHint().height())
            if stack.minimumHeight() != height or stack.maximumHeight() != height:
                stack.setFixedHeight(height)
        self.updateGeometry()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.setSpacing(14)

        section = SectionPanel("节点配置")
        section.body_layout.addWidget(self._sub_title("节点数量", major=True))
        section.body_layout.addWidget(
            self._build_parameter_grid(
                [
                    ("fixed_terminal_count", "固定节点数量", "", None),
                    ("flying_terminal_count", "飞行节点数量", "", None),
                    ("ttc_station_count", "测控站数量", "", None),
                ]
            )
        )

        # todo start: stk - 飞行节点导入分组框
        flying_group = self._build_trajectory_group("飞行节点位置配置")
        section.body_layout.addWidget(flying_group)
        # todo end: stk - 飞行节点导入分组框
        flying_group.layout().addWidget(
            self._build_import_only_mode_block(
                mode_key="flying_position_mode",
                import_radio_text="导入轨迹文件",
                parameter_radio_text="参数配置",
                import_widget=self._build_import_panel(
                    ("flying_trajectory_file", "导入轨迹文件"),
                ),
                parameter_widget=self._build_parameter_rows(
                    [
                        [
                            ("flying_start_longitude", "起始位置经度", "", "°"),
                            ("flying_start_latitude", "起始位置纬度", "", "°"),
                            ("flying_start_altitude", "起始位置高度", "", "m"),
                        ],
                        [
                            ("flying_target_longitude", "目标位置经度", "", "°"),
                            ("flying_target_latitude", "目标位置纬度", "", "°"),
                            ("flying_target_altitude", "目标位置高度", "", "m"),
                        ],
                        [
                            ("flying_speed", "速度", "", "m/s"),
                            ("flying_acceleration", "加速度", "", "m/s²"),
                        ],
                    ]
                ),
            )
        )

        fixed_group = self._build_trajectory_group("固定节点位置配置")
        section.body_layout.addWidget(fixed_group)
        fixed_group.layout().addWidget(
            self._build_mode_block(
                mode_key="fixed_position_mode",
                import_radio_text="导入位置文件",
                parameter_radio_text="参数配置",
                import_widget=self._build_import_panel(
                    ("fixed_trajectory_file", "导入位置文件"),
                ),
                parameter_widget=self._build_parameter_grid(
                    [
                        ("fixed_longitude_range_min", "经度范围", "", "°"),
                        ("fixed_longitude_range_max", "", "", "°"),
                        ("fixed_latitude_range_min", "纬度范围", "", "°"),
                        ("fixed_latitude_range_max", "", "", "°"),
                    ]
                ),
            )
        )

        # todo start: stk - 测控站导入分组框
        ttc_group = self._build_trajectory_group("测控站位置配置")
        section.body_layout.addWidget(ttc_group)
        # todo end: stk - 测控站导入分组框
        ttc_group.layout().addWidget(
            self._build_import_panel(
                ("ttc_position_file", "导入位置文件"),
            )
        )

        # todo start: stk - 三类节点独立波束扫描范围
        scan_group = self._build_trajectory_group("波束扫描范围")
        scan_group.layout().addWidget(self._build_parameter_grid([
            ("fixed_beam_scan_range", "固定节点", "", "°"),
            ("flying_beam_scan_range", "飞行节点", "", "°"),
            ("ttc_beam_scan_range", "测控站", "", "°"),
        ]))
        section.body_layout.addWidget(scan_group)
        # todo end: stk - 三类节点独立波束扫描范围

        for system_number in range(1, 5):
            section.body_layout.addWidget(self._build_system_antenna_section(system_number))

        layout.addWidget(section)
        layout.addStretch()

    # todo start: stk - 复用现有波束分组样式
    @staticmethod
    def _build_trajectory_group(title_text):
        group = QGroupBox(title_text)
        group.setObjectName("beamConfigGroup")
        layout = QVBoxLayout(group)
        layout.setContentsMargins(14, 20, 14, 12)
        layout.setSpacing(10)
        return group
    # todo end: stk - 复用现有波束分组样式

    def _build_system_antenna_section(self, system_number):
        prefix = f"system{system_number}_antenna"
        return self._build_system_beam_section(system_number)

    def _build_system_beam_section(self, system_number):
        prefix = f"system{system_number}_antenna"
        container = QWidget()
        container.setObjectName("transparentPanel")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        system_label = system_display_name(f"system{system_number}")
        layout.addWidget(self._sub_title(f"终端波束配置（{system_label}）", major=True))
        layout.addWidget(
            self._build_parameter_grid(
                [
                    (f"{prefix}_max_eirp", "最大EIRP", "", "dBW"),
                    (f"{prefix}_max_gt", "最大G/T", "", "dB/K"),
                    (f"{prefix}_beam_width", "波束宽度", "", "°"),
                    # todo start: stk - 扫描范围已移至公共模块
                    # todo end: stk - 扫描范围已移至公共模块
                ]
            )
        )
        layout.addWidget(self._sub_title("天线配置", major=False))
        layout.addWidget(
            self._build_mode_block(
                mode_key=f"{prefix}_mode",
                import_radio_text="导入天线pattern",
                parameter_radio_text="使用默认天线模型",
                import_widget=self._build_import_panel(
                    (f"{prefix}_pattern_file", "导入天线pattern"),
                ),
                parameter_widget=self._build_empty_panel(),
                parameter_checked=True,
                parameter_mode_value="default",
            )
        )
        return container

    @staticmethod
    def _build_empty_panel():
        container = QWidget()
        container.setObjectName("transparentPanel")
        return container

    def _build_mode_block(
        self,
        mode_key,
        import_radio_text,
        parameter_radio_text,
        import_widget,
        parameter_widget,
        parameter_checked=True,
        parameter_mode_value="parameter",
    ):
        container = QWidget()
        container.setObjectName("transparentPanel")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        radio_row = QWidget()
        radio_row.setObjectName("transparentPanel")
        radio_layout = QHBoxLayout(radio_row)
        radio_layout.setContentsMargins(self.MODE_LEFT_MARGIN, 2, 0, 2)
        radio_layout.setSpacing(32)
        radio_layout.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        import_radio = QRadioButton(import_radio_text)
        parameter_radio = QRadioButton(parameter_radio_text)
        import_radio.setFixedWidth(self.OPTION_LEFT_WIDTH)
        import_radio.setChecked(not parameter_checked)
        parameter_radio.setChecked(parameter_checked)
        mode_group = QButtonGroup(self)
        mode_group.setExclusive(True)
        mode_group.addButton(import_radio, 0)
        mode_group.addButton(parameter_radio, 1)
        self.mode_radios[mode_key] = {
            "import": import_radio,
            "parameter": parameter_radio,
            "parameter_mode_value": parameter_mode_value,
            "group": mode_group,
        }
        self.mode_values[mode_key] = parameter_mode_value if parameter_checked else "import"

        radio_layout.addWidget(import_radio, 0, Qt.AlignVCenter)
        radio_layout.addWidget(parameter_radio, 0, Qt.AlignVCenter)
        radio_layout.addStretch()
        layout.addWidget(radio_row)

        content_stack = QStackedWidget()
        content_stack.setObjectName("transparentPanel")
        content_stack.addWidget(import_widget)
        content_stack.addWidget(parameter_widget)
        content_stack.setCurrentIndex(1 if parameter_checked else 0)
        layout.addWidget(content_stack)

        import_radio.toggled.connect(
            lambda checked, stack=content_stack: stack.setCurrentIndex(0 if checked else 1)
        )
        import_radio.toggled.connect(
            lambda checked, key=mode_key: self._set_mode_value(key, "import") if checked else None
        )
        parameter_radio.toggled.connect(
            lambda checked, key=mode_key, value=parameter_mode_value: (
                self._set_mode_value(key, value) if checked else None
            )
        )
        return container

    # todo start: stk - 飞行终端仅文件导入，保留原字段和校验流程
    def _build_import_only_mode_block(self, **kwargs):
        container = self._build_mode_block(parameter_checked=False, **kwargs)
        radio_row = self.mode_radios[kwargs["mode_key"]]["import"].parentWidget()
        radio_row.hide()
        container.findChild(QStackedWidget).setFixedHeight(
            kwargs["import_widget"].sizeHint().height()
        )
        return container
    # todo end: stk - 飞行终端仅文件导入，保留原字段和校验流程

    def _build_import_panel(self, *button_specs):
        container = QWidget()
        container.setObjectName("transparentPanel")
        layout = QHBoxLayout(container)
        layout.setContentsMargins(self.MODE_LEFT_MARGIN, 0, 0, 0)
        layout.setSpacing(14 if len(button_specs) > 1 else 0)

        for file_key, button_text in button_specs:
            button = QPushButton(button_text)
            if file_key:  # 默认参数设置：用于回填文件提示，切换本页 TXT 时清除本页旧提示。
                self.import_buttons[file_key] = button
            button.setObjectName("importButton")
            button_width = 180 if button_text == "导入天线pattern" else (200 if len(button_specs) > 1 else 142)
            button.setFixedSize(button_width, 40)
            button.clicked.connect(
                lambda _checked=False, btn=button, key=file_key, text=button_text: self._handle_import_button_clicked(
                    btn, key, text
                )
            )
            layout.addWidget(button)
        layout.addStretch()
        return container

    def _handle_import_button_clicked(self, button, file_key, button_text):
        if file_key == "flying_trajectory_file":
            self._handle_flying_trajectory_import(button, file_key, button_text)
            return

        target_dir = self._import_target_dir_for_file_key(file_key)
        target_file_name = None
        initial_dir = ""
        file_validator = None
        replace_existing = file_key == "ttc_position_file"
        file_filter = "All Files (*.*)"

        if file_key == "fixed_trajectory_file":
            target_file_name = "Ground_Terminals_Position.csv"
            initial_dir = project_target_dir("Source_Files", "Ground_Facilities")
            replace_existing = True
            file_filter = "CSV Files (*.csv)"
            file_validator = lambda path: validate_position_file(
                path,
                self._field_text("fixed_terminal_count"),
                "固定节点",
                expected_file_name=target_file_name,
            )
        elif file_key == "ttc_position_file":
            target_file_name = "TTC_Stations_Position.csv"
            initial_dir = project_target_dir("Source_Files", "TTC_Station")
            file_filter = "CSV Files (*.csv)"
            file_validator = lambda path: validate_position_file(
                path,
                self._field_text("ttc_station_count"),
                "测控站",
                expected_file_name=target_file_name,
            )
        elif file_key.endswith("_pattern_file"):
            target_file_name = "Pattern.csv"
            replace_existing = True
            file_validator = validate_pattern_file

        imported_path = select_scan_and_stage_file(
            self,
            f"节点配置 - {button_text}",
            button=button,
            target_dir=target_dir,
            replace_existing=replace_existing,
            target_file_name=target_file_name,
            initial_dir=initial_dir,
            file_filter=file_filter,
            file_validator=file_validator,
        )
        if imported_path:
            self.import_file_paths[file_key] = imported_path
            self._select_import_mode_for_file_key(file_key)

    def _handle_flying_trajectory_import(self, button, file_key, button_text):
        source_dir = project_target_dir(
            "Source_Files", "Flying_Terminal", "Trajectory"
        )
        trajectory_csv_dir = input_files_target_dir(
            "Terminal", "Flying_Terminal", "Trajectory"
        )
        imported_files = select_scan_and_stage_files(
            self,
            f"节点配置 - {button_text}",
            target_dir=trajectory_csv_dir,
            replace_existing=True,
            file_filter="CSV Files (*.csv);;All Files (*.*)",
            initial_dir=source_dir,
            selection_validator=lambda paths: validate_flying_trajectory_files(
                paths,
                self._field_text("flying_terminal_count"),
            ),
        )
        if not imported_files:
            return

        ephemeris_dir = input_files_target_dir(
            "Terminal",
            "Flying_Terminal",
            "Flying_Terminal_Ephemeris",
        )
        attitude_dir = input_files_target_dir(
            "Terminal",
            "Flying_Terminal",
            "Flying_Terminal_Attitude",
        )
        try:
            generated_pairs = convert_all_17col_csv_to_stk(
                csv_dir=trajectory_csv_dir,
                ephemeris_dir=ephemeris_dir,
                attitude_dir=attitude_dir,
            )
        except (KeyError, TypeError, ValueError, OSError) as error:
            QMessageBox.warning(
                self,
                "轨迹转换失败",
                "飞行节点 CSV 已导入，但转换为 STK .e/.a 文件时失败。"
                f"\n请检查 CSV 是否为 17 列轨迹格式。\n\n{error}",
            )
            return

        imported_paths = [
            item["imported_path"]
            for item in imported_files
            if item.get("imported_path")
        ]
        self.import_file_paths[file_key] = imported_paths
        if button is not None:
            button.setProperty("importedFilePath", imported_paths)
            button.setToolTip(
                "已导入并转换飞行节点轨迹与姿态文件：\n"
                + "\n".join(
                    f"{project_relative_path(ephemeris_path)}\n{project_relative_path(attitude_path)}"
                    for ephemeris_path, attitude_path in generated_pairs
                )
            )
        QMessageBox.information(
            self,
            "轨迹转换成功",
            f"已导入 {len(imported_paths)} 个 CSV 文件，并生成 "
            f"{len(generated_pairs)} 组 STK .e/.a 文件。",
        )
        self._select_import_mode_for_file_key(file_key)

    def _import_target_dir_for_file_key(self, file_key):
        if file_key == "flying_trajectory_file":
            return project_target_dir("Source_Files", "Flying_Terminal", "Trajectory")
        if file_key == "fixed_trajectory_file":
            return input_files_target_dir("Terminal", "Fixed_Terminal")
        if file_key == "ttc_position_file":
            return input_files_target_dir("Terminal", "TTC_Station")
        for system_number in range(1, 5):
            if file_key == f"system{system_number}_antenna_pattern_file":
                return input_files_target_dir(
                    "Terminal",
                    "Antenna_Pattern",
                    f"System{system_number}",
                )
        return None

    def _field_text(self, field_key):
        editor = self.field_editors.get(field_key)
        return editor.text().strip() if editor is not None else ""

    def _set_mode_value(self, mode_key, mode_value):
        self.mode_values[mode_key] = mode_value

    @staticmethod
    def _mode_key_for_import_file(file_key):
        if not file_key:
            return ""
        if file_key.endswith("_pattern_file"):
            return file_key[: -len("_pattern_file")] + "_mode"
        if file_key.endswith("_trajectory_file"):
            return file_key[: -len("_trajectory_file")] + "_position_mode"
        return ""

    def _select_import_mode_for_file_key(self, file_key):
        mode_key = self._mode_key_for_import_file(file_key)
        radios = self.mode_radios.get(mode_key)
        if not radios:
            return
        radios["import"].setChecked(True)
        self.mode_values[mode_key] = "import"

    def _selected_mode(self, mode_key):
        radios = self.mode_radios.get(mode_key, {})
        checked_button = radios.get("group").checkedButton() if radios.get("group") else None
        if checked_button is radios.get("import"):
            return "import"
        if checked_button is radios.get("parameter"):
            return radios.get("parameter_mode_value", "parameter")
        return self.mode_values.get(mode_key, radios.get("parameter_mode_value", "parameter"))

    def _should_emit_import_file_path(self, file_key):
        mode_key = self._mode_key_for_import_file(file_key)
        if mode_key in self.mode_radios:
            return self._selected_mode(mode_key) == "import"
        return True

    @staticmethod
    def _project_relative_import_value(file_path):
        if isinstance(file_path, (list, tuple)):
            return [
                project_relative_path(path)
                for path in file_path
                if path
            ]
        return project_relative_path(file_path)

    def _sub_title(self, text, major=False):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedHeight(self.SUBSECTION_ROW_HEIGHT)

        layout = QHBoxLayout(container)
        layout.setContentsMargins(0 if major else self.SUBSECTION_LABEL_X, 0, 0, 0)
        label = QLabel(text)
        label.setObjectName("majorSubSectionTitle" if major else "subSectionTitle")
        layout.addWidget(label)
        return container

    def _build_parameter_grid(self, fields):
        container = QWidget()
        container.setObjectName("transparentPanel")
        outer_layout = QHBoxLayout(container)
        outer_layout.setContentsMargins(self.GRID_LEFT_MARGIN, 0, 0, 0)
        outer_layout.setSpacing(0)

        grid_host = QWidget()
        grid_host.setObjectName("transparentPanel")
        grid_layout = QVBoxLayout(grid_host)
        grid_layout.setContentsMargins(0, 0, 0, 0)
        grid_layout.setSpacing(14)

        row_container = None
        row_layout = None
        row_span = 0
        for index, (field_key, label_text, value, unit_text) in enumerate(fields):
            if row_layout is None or row_span + 1 > 4:
                row_container = QWidget()
                row_container.setObjectName("transparentPanel")
                row_layout = QHBoxLayout(row_container)
                row_layout.setContentsMargins(0, 0, 0, 0)
                row_layout.setSpacing(18)
                grid_layout.addWidget(row_container)
                row_span = 0

            row_layout.addWidget(self._build_field_cell(field_key, label_text, value, unit_text))
            row_span += 1

            if row_span >= 4 or index == len(fields) - 1:
                row_layout.addStretch()

        outer_layout.addWidget(grid_host)
        outer_layout.addStretch()
        return container

    def _build_parameter_rows(self, rows):
        container = QWidget()
        container.setObjectName("transparentPanel")
        outer_layout = QHBoxLayout(container)
        outer_layout.setContentsMargins(self.GRID_LEFT_MARGIN, 0, 0, 0)
        outer_layout.setSpacing(0)

        grid_host = QWidget()
        grid_host.setObjectName("transparentPanel")
        grid_layout = QVBoxLayout(grid_host)
        grid_layout.setContentsMargins(0, 0, 0, 0)
        grid_layout.setSpacing(14)

        for fields in rows:
            row_container = QWidget()
            row_container.setObjectName("transparentPanel")
            row_layout = QHBoxLayout(row_container)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(18)
            for field_key, label_text, value, unit_text in fields:
                row_layout.addWidget(self._build_field_cell(field_key, label_text, value, unit_text))
            row_layout.addStretch()
            grid_layout.addWidget(row_container)

        outer_layout.addWidget(grid_host)
        outer_layout.addStretch()
        return container

    def _build_field_cell(self, field_key, label_text, value, unit_text=None):
        cell = QWidget()
        cell.setObjectName("fieldCell")
        cell.setFixedWidth(self.FIELD_CELL_WIDTH)

        layout = QHBoxLayout(cell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        label = QLabel(label_text)
        label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        label.setWordWrap(True)
        label.setFixedSize(self.FIELD_LABEL_WIDTH, self.FIELD_ROW_HEIGHT)

        editor = UnitLineEdit(value, unit_text=unit_text)
        editor.setFixedSize(self.FIELD_INPUT_WIDTH, 36)
        self.field_editors[field_key] = editor

        layout.addWidget(label)
        layout.addWidget(editor)
        return cell

    def get_runtime_values(self):
        """返回当前终端配置页参数。"""
        values = {key: editor.text().strip() for key, editor in self.field_editors.items()}
        # todo start: stk - 飞行节点扫描范围兼容原四系统天线字段
        values["system1_antenna_beam_scan_range"] = values["flying_beam_scan_range"]
        for system_number in range(2, 5):
            values[f"system{system_number}_antenna_beam_scan_range"] = values[
                "system1_antenna_beam_scan_range"
            ]
        # todo end: stk - 飞行节点扫描范围兼容原四系统天线字段
        # 默认参数设置：四组终端天线也要提交实际模式，避免导入方向图后仍按默认模型计算。
        for mode_key in self.mode_radios:
            values[mode_key] = self._selected_mode(mode_key)
        values.update(
            {
                key: self._project_relative_import_value(file_path)
                for key, file_path in self.import_file_paths.items()
                if self._should_emit_import_file_path(key)
            }
        )
        return values
