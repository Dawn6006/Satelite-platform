# -*- coding: utf-8 -*-
"""系统1/2/3 GEO 试验页。"""

from pathlib import Path

from PyQt5.QtCore import Qt, QTimer, QLocale
from PyQt5.QtGui import QDoubleValidator
from PyQt5.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QGridLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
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
from Scenario_Create.input_validator import (
    validate_geo_tle_files,
    validate_pattern_file,
    validate_position_file,
)


class SystemGeoPage(QWidget):
    GEO_NAME_LABELS = {"system1": 1, "system2": 2, "system3": 0}
    SUBSECTION_LABEL_X = 15
    MAJOR_SUBSECTION_LABEL_X = -2
    SUBSECTION_ROW_HEIGHT = 30
    MODE_LEFT_MARGIN = 15
    GRID_LEFT_MARGIN = 15
    GEO_POSITION_GRID_LEFT_MARGIN = 40
    FIELD_LABEL_WIDTH = 122
    FIELD_INPUT_WIDTH = 138
    FIELD_CELL_WIDTH = 268
    FIELD_ROW_HEIGHT = 40
    OPTION_LEFT_WIDTH = 164
    def __init__(self, system_key, title_text, parent=None):
        super().__init__(parent)
        self.system_key = system_key
        self.title_text = title_text
        self.field_editors = {}
        self.range_field_editors = {}
        self.mode_radios = {}
        self.mode_values = {}
        self.import_file_paths = {}
        self.import_buttons = {}  # 默认参数设置：按文件字段保存对应的导入按钮。
        self._geo_longitude_cells = {}
        self._build_ui(title_text)
        if self.system_key in ("system1", "system2", "system3"):
            self._apply_system1_compact_layout()

    def _apply_system1_compact_layout(self):
        """Reuse the approved System1 presentation for all three GEO pages."""
        self.setObjectName("system1CompactGeoPage")
        self.setStyleSheet("""
            QWidget#system1CompactGeoPage QGroupBox {
                border: 1px solid #e1e8ed; border-radius: 4px;
                margin-top: 10px; padding: 0px;
                font-size: 20px;
            }
            QWidget#system1CompactGeoPage QGroupBox::title {
                font-size: 20px; padding: 0px 6px;
            }
            QWidget#system1CompactGeoPage QGroupBox#beamConfigGroup {
                margin-top: 8px; padding: 0px; font-size: 18px;
            }
            QWidget#system1CompactGeoPage QGroupBox#beamConfigGroup::title {
                subcontrol-origin: margin; subcontrol-position: top left;
                left: 12px; padding: 0px 6px; background-color: white;
                color: #2f80ed; font-size: 18px; font-weight: bold;
            }
            QWidget#system1CompactGeoPage QLabel[compactGeoField="true"] {
                font-size: 16px;
            }
            QWidget#system1CompactGeoPage QLineEdit[compactGeoInput="true"],
            QWidget#system1CompactGeoPage QComboBox[compactGeoInput="true"] {
                padding: 3px 8px; border-width: 1px;
                border-radius: 4px;
            }
            QWidget#system1CompactGeoPage QLabel#majorSubSectionTitle {
                color: #2f80ed; font-size: 18px; font-weight: bold;
                padding-top: 4px;
            }
            QWidget#system1CompactGeoPage QLabel#subSectionTitle,
            QWidget#system1CompactGeoPage QLabel#antennaNestedTitle {
                font-size: 16px; padding-top: 0px;
            }
            QWidget#system1CompactGeoPage QPushButton#importButton {
                padding: 4px 12px;
            }
        """)
        self.layout().setContentsMargins(16, 8, 16, 12)
        self.layout().setSpacing(10)
        for group in self.findChildren(QGroupBox):
            group.layout().setContentsMargins(12, 18, 12, 10)
            group.layout().setSpacing(8 if group.objectName() == "beamConfigGroup" else 10)

        for editor in self.field_editors.values():
            editor.setProperty("compactGeoInput", True)
            editor.setFixedHeight(32)
            cell = editor.parentWidget()
            row = cell.layout()
            label = row.itemAt(0).widget()
            label.setProperty("compactGeoField", True)
            label.setFixedSize(100, 34)
            label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            row.setSpacing(6)
            editor.style().unpolish(editor)
            editor.style().polish(editor)
            label.style().unpolish(label)
            label.style().polish(label)

        for grid in self.findChildren(QGridLayout):
            grid.setHorizontalSpacing(12)
            grid.setVerticalSpacing(8)
            for column in range(4):
                grid.setColumnMinimumWidth(column, 244)
                grid.setColumnStretch(column, 1)
            outer = grid.parentWidget().parentWidget().layout()
            left = 13 if outer.contentsMargins().left() == self.GEO_POSITION_GRID_LEFT_MARGIN else 0
            outer.setContentsMargins(left, 0, 0, 0)
            if outer.count() == 2 and outer.itemAt(1).spacerItem() is not None:
                outer.takeAt(1)
            outer.setStretch(0, 1)

        for key in ("ground_station_count", "ground_longitude_range_min"):
            host = self.field_editors[key].parentWidget().parentWidget()
            host.parentWidget().layout().setContentsMargins(13, 0, 0, 0)

        # Keep the original range editors; only group each endpoint pair visually.
        for start_editor, end_editor in self.range_field_editors.values():
            start_cell, end_cell = start_editor.parentWidget(), end_editor.parentWidget()
            grid = start_cell.parentWidget().layout()
            row, column, _rows, _columns = grid.getItemPosition(grid.indexOf(start_cell))
            grid.removeWidget(start_cell)
            grid.removeWidget(end_cell)
            pair = QWidget()
            pair.setObjectName("transparentPanel")
            pair_layout = QHBoxLayout(pair)
            pair_layout.setContentsMargins(0, 0, 0, 0)
            pair_layout.setSpacing(8)
            start_cell.setFixedWidth(244)
            end_label = end_cell.layout().itemAt(0).widget()
            end_label.setText("至")
            end_label.setFixedWidth(20)
            end_label.setAlignment(Qt.AlignCenter)
            end_cell.setFixedWidth(164)
            pair_layout.addWidget(start_cell)
            pair_layout.addWidget(end_cell)
            pair_layout.addStretch()
            grid.addWidget(pair, row, column, 1, 2)
            grid.setColumnMinimumWidth(column + 1, 0)

        for label in self.findChildren(QLabel):
            if label.objectName() == "majorSubSectionTitle":
                label.parentWidget().setFixedHeight(self.SUBSECTION_ROW_HEIGHT)
                label.setFixedHeight(self.SUBSECTION_ROW_HEIGHT)
            elif label.objectName() == "subSectionTitle":
                label.parentWidget().setFixedHeight(24)
                label.setFixedHeight(24)
            elif label.objectName() == "antennaNestedTitle":
                label.setFixedHeight(22)
        for button in self.findChildren(QPushButton):
            if button.objectName() == "importButton":
                button.setFixedHeight(34)
        for stack in self.findChildren(QStackedWidget):
            mode_layout = stack.parentWidget().layout()
            mode_layout.setSpacing(6)
            stack.currentChanged.connect(self._schedule_system1_stack_layout)
        self.field_editors["geo_satellite_count"].currentTextChanged.connect(
            self._schedule_system1_stack_layout
        )
        self._schedule_system1_stack_layout()

    def _schedule_system1_stack_layout(self, *_args):
        QTimer.singleShot(0, self._fit_system1_mode_stacks)

    def _fit_system1_mode_stacks(self):
        for stack in self.findChildren(QStackedWidget):
            current = stack.currentWidget()
            if current.layout() is not None:
                current.layout().activate()
            height = max(0, current.sizeHint().height(), current.minimumSizeHint().height())
            if stack.minimumHeight() != height or stack.maximumHeight() != height:
                stack.setFixedHeight(height)
        self.updateGeometry()

    def _build_ui(self, title_text):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.setSpacing(14)

        geo_section = SectionPanel("GEO卫星配置")
        geo_fields = [("geo_satellite_count", "卫星数量", "", None)]
        geo_section.body_layout.addWidget(self._sub_title("位置配置", major=True))
        geo_grid = self._build_parameter_grid(geo_fields)
        geo_grid.layout().setContentsMargins(self.GEO_POSITION_GRID_LEFT_MARGIN, 0, 0, 0)
        geo_section.body_layout.addWidget(geo_grid)
        self._geo_longitude_panel = self._build_parameter_grid([
            (f"geo_satellite{index}_longitude", f"卫星{index}经度", "0", "°")
            for index in range(1, 7)
        ])
        self._geo_longitude_panel.layout().setContentsMargins(
            self.GEO_POSITION_GRID_LEFT_MARGIN, 0, 0, 0
        )
        self._geo_longitude_cells = {
            f"geo_satellite{index}_longitude": self.field_editors[
                f"geo_satellite{index}_longitude"
            ].parentWidget()
            for index in range(1, 7)
        }
        geo_section.body_layout.addWidget(
            self._build_mode_block(
                mode_key="geo_position_mode",
                import_radio_text="导入星历文件",
                parameter_radio_text="参数配置",
                import_widget=self._build_import_panel(("geo_ephemeris_file", "导入星历文件")),
                parameter_widget=self._geo_longitude_panel,
                parameter_checked=True,
            )
        )
        self.field_editors["geo_satellite_count"].currentTextChanged.connect(
            self._update_geo_longitude_fields
        )
        self._update_geo_longitude_fields()

        geo_section.body_layout.addWidget(
            self._build_beam_config_card("业务波束配置", "business_beam", "business_antenna")
        )

        geo_section.body_layout.addWidget(
            self._build_beam_config_card("信令波束配置", "signaling_beam", "signaling_antenna")
        )

        layout.addWidget(geo_section)

        station_section = SectionPanel("地面站配置")
        station_section.body_layout.addWidget(
            self._build_parameter_grid(
                [
                    ("ground_station_count", "地面站数量", "", None),
                    ("ground_antenna_max_eirp", "最大EIRP", "", "dBW"),
                    ("ground_antenna_max_gt", "最大G/T", "", "dB/K"),
                    ("ground_antenna_beam_width", "阵列波束宽度", "", "°"),
                ]
            )
        )
        station_section.body_layout.addWidget(self._sub_title("位置配置", major=True))
        station_section.body_layout.addWidget(
            self._build_mode_block(
                mode_key="ground_position_mode",
                import_radio_text="导入位置文件",
                parameter_radio_text="参数配置",
                import_widget=self._build_import_panel(("ground_position_file", "导入位置文件")),
                parameter_widget=self._build_parameter_grid(
                    [
                        ("ground_longitude_range", "经度范围", "", "°"),
                        ("ground_latitude_range", "纬度范围", "", "°"),
                    ]
                ),
                parameter_checked=True,
            )
        )

        divider = QFrame()
        divider.setObjectName("beamSectionDivider")
        divider.setFrameShape(QFrame.HLine)
        divider.setFrameShadow(QFrame.Plain)
        station_section.body_layout.addWidget(divider)
        antenna_title = QLabel("天线配置")
        antenna_title.setObjectName("antennaNestedTitle")
        station_section.body_layout.addWidget(antenna_title)
        station_section.body_layout.addWidget(
            self._build_mode_block(
                mode_key="ground_antenna_mode",
                import_radio_text="导入天线pattern",
                parameter_radio_text="使用默认天线模型",
                import_widget=self._build_import_panel(
                    ("ground_antenna_pattern_file", "导入天线pattern"),
                ),
                parameter_widget=self._build_empty_panel(),
                parameter_mode_value="default",
            )
        )

        layout.addWidget(station_section)
        layout.addStretch()

    def _build_beam_grid(self, prefix):
        return self._build_parameter_grid(
            [
                (f"{prefix}_tx_beam_count", "发射波束数量", "", None),
                (f"{prefix}_rx_beam_count", "接收波束数量", "", None),
                (f"{prefix}_uplink_carrier_frequency", "上行载波频率", "", "GHz"),
                (f"{prefix}_downlink_carrier_frequency", "下行载波频率", "", "GHz"),
                (f"{prefix}_uplink_bandwidth", "上行带宽", "", "MHz"),
                (f"{prefix}_downlink_bandwidth", "下行带宽", "", "MHz"),
                (f"{prefix}_max_eirp", "最大EIRP", "", "dBW"),
                (f"{prefix}_max_gt", "最大G/T", "", "dB/K"),
                (f"{prefix}_beam_width", "阵列波束宽度", "", "°"),
                (f"{prefix}_beam_scan_range", "波束扫描范围", "", "°"),
            ]
        )

    def _build_beam_config_card(self, title_text, beam_prefix, antenna_prefix):
        """构建波束配置分组框，并在内部展示所属天线配置。"""
        card = QGroupBox(title_text)
        card.setObjectName("beamConfigGroup")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 20, 14, 12)
        layout.setSpacing(10)

        layout.addWidget(self._build_beam_grid(beam_prefix))

        divider = QFrame()
        divider.setObjectName("beamSectionDivider")
        divider.setFrameShape(QFrame.HLine)
        divider.setFrameShadow(QFrame.Plain)
        layout.addWidget(divider)

        antenna_title = QLabel("天线配置")
        antenna_title.setObjectName("antennaNestedTitle")
        antenna_title.setFixedHeight(self.SUBSECTION_ROW_HEIGHT)
        layout.addWidget(antenna_title)
        layout.addWidget(
            self._build_mode_block(
                mode_key=f"{antenna_prefix}_mode",
                import_radio_text="导入天线pattern",
                parameter_radio_text=(
                    "使用默认天线模型"
                    if self._uses_default_satellite_antenna_model(antenna_prefix)
                    else "参数配置"
                ),
                import_widget=self._build_import_panel(
                    (f"{antenna_prefix}_pattern_file", "导入天线pattern"),
                ),
                parameter_widget=(
                    self._build_empty_panel()
                    if self._uses_default_satellite_antenna_model(antenna_prefix)
                    else self._build_antenna_grid(antenna_prefix)
                ),
                parameter_checked=True,
                parameter_mode_value=(
                    "default"
                    if self._uses_default_satellite_antenna_model(antenna_prefix)
                    else "parameter"
                ),
            )
        )
        return card

    def _uses_default_satellite_antenna_model(self, antenna_prefix):
        return self.system_key in {"system1", "system2", "system3"} and antenna_prefix in {
            "business_antenna",
            "signaling_antenna",
        }

    @staticmethod
    def _build_empty_panel():
        container = QWidget()
        container.setObjectName("transparentPanel")
        return container

    def _build_mode_block(
        self,
        import_radio_text,
        parameter_radio_text,
        import_widget,
        parameter_widget,
        parameter_checked=True,
        mode_key=None,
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
        if mode_key:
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
        if mode_key:
            import_radio.toggled.connect(
                lambda checked, key=mode_key: self._set_mode_value(key, "import") if checked else None
            )
            parameter_radio.toggled.connect(
                lambda checked, key=mode_key, value=parameter_mode_value: (
                    self._set_mode_value(key, value) if checked else None
                )
            )
        return container

    def _build_import_panel(self, *button_specs):
        container = QWidget()
        container.setObjectName("transparentPanel")
        layout = QHBoxLayout(container)
        layout.setContentsMargins(self.MODE_LEFT_MARGIN, 0, 0, 0)
        layout.setSpacing(14 if len(button_specs) > 1 else 0)

        for button_spec in button_specs:
            if isinstance(button_spec, tuple):
                file_key, button_text = button_spec
            else:
                file_key, button_text = None, button_spec
            button = QPushButton(button_text)
            if file_key:  # 默认参数设置：用于回填文件提示，切换本页 TXT 时清除本页旧提示。
                self.import_buttons[file_key] = button
            button.setObjectName("importButton")
            if file_key == "ground_antenna_pattern_file":
                button.setProperty("groundAntennaPatternImport", True)
            button_width = 180 if button_text == "导入天线pattern" else (200 if len(button_specs) > 1 else 142)
            button.setFixedSize(button_width, 40)
            button.clicked.connect(
                lambda _checked=False, btn=button, text=button_text, key=file_key: self._handle_import_button_clicked(
                    btn, text, key
                )
            )
            layout.addWidget(button)
        layout.addStretch()
        return container

    def _handle_import_button_clicked(self, button, button_text, file_key=None):
        target_dir = self._import_target_dir_for_file_key(file_key)
        if file_key == "geo_ephemeris_file":
            system_number = self.system_key.replace("system", "")
            name_prefix = f"GEO_{self.GEO_NAME_LABELS[self.system_key]}"
            def validate_selection(paths):
                ordered_paths = validate_geo_tle_files(
                    paths, self._field_text("geo_satellite_count"), name_prefix, system_display_name(self.system_key)
                )
                paths[:] = [str(path) for path in ordered_paths]

            imported_files = select_scan_and_stage_files(
                self,
                f"{self.title_text} - {button_text}",
                target_dir=target_dir,
                replace_existing=True,
                file_filter="TLE Files (*.tle)",
                initial_dir=project_target_dir(
                    "Source_Files", "Ephemeris", "GEO_Satellite", f"System_{system_number}"
                ),
                selection_validator=validate_selection,
            )
            imported_paths = [item["imported_path"] for item in imported_files]
            if imported_paths:
                self.import_file_paths[file_key] = imported_paths
                button.setProperty("importedFilePaths", imported_paths)
                button.setToolTip(
                    f"已导入 {len(imported_paths)} 个文件到：\n{target_dir}\n"
                    + "\n".join(Path(path).name for path in imported_paths)
                )
                self._select_import_mode_for_file_key(file_key)
            return
        if file_key == "ground_position_file":
            system_number = self.system_key.replace("system", "")
            target_file_name = f"Ground_Stations_System{system_number}_Position.csv"
            imported_path = select_scan_and_stage_file(
                self,
                f"{self.title_text} - {button_text}",
                button=button,
                target_dir=target_dir,
                replace_existing=True,
                target_file_name=target_file_name,
                initial_dir=project_target_dir("Source_Files", "Ground_Facilities"),
                file_filter="CSV Files (*.csv)",
                file_validator=lambda path: validate_position_file(
                    path,
                    self._field_text("ground_station_count"),
                    f"{system_display_name(self.system_key)}地面站",
                    expected_file_name=target_file_name,
                ),
            )
            if imported_path:
                self.import_file_paths[file_key] = imported_path
                self._select_import_mode_for_file_key(file_key)
            return

        is_pattern_file = bool(file_key and file_key.endswith("_pattern_file"))
        imported_path = select_scan_and_stage_file(
            self,
            f"{self.title_text} - {button_text}",
            button=button,
            target_dir=target_dir,
            replace_existing=is_pattern_file,
            target_file_name="Pattern.csv" if is_pattern_file else None,
            file_validator=validate_pattern_file if is_pattern_file else None,
            file_filter=(
                "CSV Files (*.csv)" if file_key == "ground_antenna_pattern_file" else "All Files (*.*)"
            ),
        )
        if file_key and imported_path:
            self.import_file_paths[file_key] = imported_path
            self._select_import_mode_for_file_key(file_key)

    def _field_text(self, field_key):
        editor = self.field_editors.get(field_key)
        return self._editor_value(editor) if editor is not None else ""

    def _update_geo_longitude_fields(self, _text=None):
        count = int(self.field_editors["geo_satellite_count"].currentText())
        for index, cell in enumerate(self._geo_longitude_cells.values(), start=1):
            cell.setVisible(index <= count)
        self._geo_longitude_panel.updateGeometry()
        self.updateGeometry()

    def apply_geo_position_defaults(self, defaults):
        """Restore all six cached values before applying the saved count and mode."""
        for key in self._geo_longitude_cells:
            value = defaults.get(key)
            if value is not None:
                self.field_editors[key].setText(str(value))
        mode = defaults.get("geo_position_mode", "parameter")
        self.mode_radios["geo_position_mode"][mode].setChecked(True)

    def _import_target_dir_for_file_key(self, file_key):
        system_dir = self.system_key.replace("system", "System", 1)
        target_parts_by_key = {
            "geo_ephemeris_file": (
                "System", system_dir, "GEO_Satellite", "Ephemeris",
            ),
            "business_antenna_pattern_file": (
                "System",
                system_dir,
                "GEO_Satellite",
                "Business_Beam",
                "Antenna_Pattern",
            ),
            "signaling_antenna_pattern_file": (
                "System",
                system_dir,
                "GEO_Satellite",
                "Signaling_Beam",
                "Antenna_Pattern",
            ),
            "ground_antenna_pattern_file": (
                "System", system_dir, "Ground_Station", "Antenna_Pattern",
            ),
            "ground_position_file": (
                "System",
                system_dir,
                "Ground_Station",
                "Position",
            ),
        }
        target_parts = target_parts_by_key.get(file_key)
        if not target_parts:
            return None
        return input_files_target_dir(*target_parts)

    def _set_mode_value(self, mode_key, mode_value):
        self.mode_values[mode_key] = mode_value

    @staticmethod
    def _mode_key_for_import_file(file_key):
        if not file_key:
            return ""
        if file_key.endswith("_pattern_file"):
            return file_key[: -len("_pattern_file")] + "_mode"
        if file_key.endswith("_position_file"):
            return file_key[: -len("_position_file")] + "_position_mode"
        if file_key.endswith("_ephemeris_file"):
            return file_key[: -len("_ephemeris_file")] + "_position_mode"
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

    def _should_emit_mode_value(self, mode_key):
        return True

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

    def _build_antenna_grid(self, prefix):
        return self._build_parameter_grid(
            [
                (f"{prefix}_array_max_gain", "阵列最大增益", "", "dB"),
                (f"{prefix}_element_max_gain", "阵元最大增益", "", "dB"),
                (f"{prefix}_pitch_3db_beamwidth", "阵元俯仰面3dB波束宽度", "", "deg"),
                (f"{prefix}_azimuth_3db_beamwidth", "阵元方位面3dB波束宽度", "", "deg"),
                (f"{prefix}_horizontal_array_count", "天线横排方向上的阵元数量", "", None),
                (f"{prefix}_vertical_array_count", "天线纵列方向上的阵元数量", "", None),
                (f"{prefix}_max_attenuation", "阵元最大衰减", "", "dB"),
                (f"{prefix}_sidelobe_limit", "阵元旁瓣电平限制", "", "dB"),
                (f"{prefix}_beam_scan_range", "波束扫描范围", "", "°"),
            ]
        )

    def _sub_title(self, text, major=False):
        container = QWidget()
        container.setObjectName("fieldCell")
        container.setFixedHeight(self.SUBSECTION_ROW_HEIGHT)

        label = QLabel(text, container)
        label.setObjectName("majorSubSectionTitle" if major else "subSectionTitle")
        label.setFixedSize(260, self.SUBSECTION_ROW_HEIGHT)
        label.move(self.MAJOR_SUBSECTION_LABEL_X if major else self.SUBSECTION_LABEL_X, 0)
        return container

    def _build_parameter_grid(self, fields):
        container = QWidget()
        container.setObjectName("transparentPanel")
        outer_layout = QHBoxLayout(container)
        outer_layout.setContentsMargins(self.GRID_LEFT_MARGIN, 0, 0, 0)
        outer_layout.setSpacing(0)

        grid_host = QWidget()
        grid_host.setObjectName("transparentPanel")
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(14)

        for column in range(4):
            grid.setColumnMinimumWidth(column, self.FIELD_CELL_WIDTH)

        row = 0
        column = 0
        for field_key, label_text, value, unit_text in fields:
            is_range_field = self._is_long_lat_range_label(label_text)
            span = 2 if is_range_field else 1
            if column + span > 4:
                row += 1
                column = 0
            if is_range_field:
                start_cell, end_cell = self._build_range_field_cells(field_key, label_text, value, unit_text)
                grid.addWidget(start_cell, row, column)
                grid.addWidget(end_cell, row, column + 1)
            else:
                cell = self._build_field_cell(field_key, label_text, value, unit_text)
                grid.addWidget(cell, row, column)
            column += span

        outer_layout.addWidget(grid_host)
        outer_layout.addStretch()
        return container

    @staticmethod
    def _is_long_lat_range_label(label_text):
        return label_text in {"经度范围", "纬度范围"}

    @staticmethod
    def _split_range_value(value):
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

    def _build_range_field_cells(self, field_key, label_text, value, unit_text=None):
        start_value, end_value = self._split_range_value(value)
        start_editor = UnitLineEdit(start_value, unit_text=unit_text)
        end_editor = UnitLineEdit(end_value, unit_text=unit_text)
        start_editor.setFixedSize(self.FIELD_INPUT_WIDTH, 36)
        end_editor.setFixedSize(self.FIELD_INPUT_WIDTH, 36)
        self.field_editors[f"{field_key}_min"] = start_editor
        self.field_editors[f"{field_key}_max"] = end_editor
        self.range_field_editors[field_key] = (start_editor, end_editor)
        return (
            self._build_range_bound_field_cell(label_text, start_editor),
            self._build_range_bound_field_cell("", end_editor),
        )

    def _build_range_bound_field_cell(self, label_text, editor):
        cell = QWidget()
        cell.setObjectName("fieldCell")
        layout = QHBoxLayout(cell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        label = QLabel(label_text)
        label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        label.setWordWrap(True)
        label.setFixedSize(self.FIELD_LABEL_WIDTH, self.FIELD_ROW_HEIGHT)

        layout.addWidget(label)
        layout.addWidget(editor)
        layout.addStretch()
        return cell

    def _build_field_cell(self, field_key, label_text, value, unit_text=None):
        cell = QWidget()
        cell.setObjectName("fieldCell")
        layout = QHBoxLayout(cell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        label = QLabel(label_text)
        label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        label.setWordWrap(True)
        label.setFixedSize(self.FIELD_LABEL_WIDTH, self.FIELD_ROW_HEIGHT)

        if field_key == "geo_satellite_count":
            editor = QComboBox()
            options = [str(index) for index in range(7)]
            editor.addItems(options)
            selected_value = str(value or "").strip()
            if selected_value in options:
                editor.setCurrentText(selected_value)
        else:
            editor = UnitLineEdit(value, unit_text=unit_text)
            if field_key.startswith("ground_antenna_"):
                editor.setPlaceholderText("未配置")
            if field_key.startswith("geo_satellite") and field_key.endswith("_longitude"):
                # 仅GEO定点经度限制为0～360°，不改变地面经纬度输入规则。
                validator = QDoubleValidator(0.0, 360.0, 12, editor)
                validator.setNotation(QDoubleValidator.StandardNotation)
                validator.setLocale(QLocale.c())
                editor.setValidator(validator)
                editor.setToolTip("定点经度0～360°，向东量取；西经W°请输入360-W（如西经120°输入240°）。360°等同0°。")
        editor.setFixedSize(self.FIELD_INPUT_WIDTH, 36)
        self.field_editors[field_key] = editor

        layout.addWidget(label)
        layout.addWidget(editor)
        layout.addStretch()
        return cell

    def get_runtime_values(self):
        """返回当前 GEO 页面参数。"""
        range_editor_keys = {
            f"{key}_{bound}"
            for key in self.range_field_editors
            for bound in ("min", "max")
        }
        values = {
            key: self._editor_value(editor)
            for key, editor in self.field_editors.items()
            if key not in range_editor_keys
        }
        for key, (start_editor, end_editor) in self.range_field_editors.items():
            values[key] = {
                "min": start_editor.text().strip(),
                "max": end_editor.text().strip(),
            }
        for mode_key in self.mode_radios:
            if not self._should_emit_mode_value(mode_key):
                continue
            values[mode_key] = self._selected_mode(mode_key)
        values.update(
            {
                key: self._project_relative_import_value(file_path)
                for key, file_path in self.import_file_paths.items()
                if self._should_emit_import_file_path(key)
            }
        )
        count = int(values["geo_satellite_count"])
        for index, key in enumerate(self._geo_longitude_cells, start=1):
            if values["geo_position_mode"] != "parameter" or index > count:
                values.pop(key, None)
        # 本函数只收集原始输入；setText/旧配置绕过校验器的情况由mapper复核，
        # 通过现有配置错误对话框报告，不能在Qt信号的收集阶段抛出未捕获异常。
        return values

    @staticmethod
    def _editor_value(editor):
        if isinstance(editor, QComboBox):
            return editor.currentText().strip()
        return editor.text().strip()
