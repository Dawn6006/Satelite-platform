# -*- coding: utf-8 -*-
"""Map performance UI page dictionaries into performance script scalars."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .config_mapping_utils import (
    DeclarativeConfigMapper,
    PreparedConfigWrite,
    commit_prepared_writes,
    field,
)


class PerformanceConfigMapper(DeclarativeConfigMapper):
    """
    Synchronize Performance_Analysis script inputs.

    ui_config.py keeps page-shaped dictionaries. performance_config.py keeps only
    script-facing scalar values with page-specific prefixes.
    """

    CONFIG_RELATIVE_PATH = "Performance_Analysis/performance_config.py"
    RESULT_PATH_KEY = "performance_config_path"
    UI_MODULE_NAME = "performance_ui_config_runtime"

    COVERAGE_REGION_FIELD_MAPPINGS = (
        field("COVERAGE_PERFORMANCE_CONFIG.latitude_range.min", "COVERAGE_MIN_LATITUDE", "float", allow_empty=True),
        field("COVERAGE_PERFORMANCE_CONFIG.latitude_range.max", "COVERAGE_MAX_LATITUDE", "float", allow_empty=True),
        field("COVERAGE_PERFORMANCE_CONFIG.longitude_range.min", "COVERAGE_MIN_LONGITUDE", "float", allow_empty=True),
        field("COVERAGE_PERFORMANCE_CONFIG.longitude_range.max", "COVERAGE_MAX_LONGITUDE", "float", allow_empty=True),
        field("COVERAGE_PERFORMANCE_CONFIG.grid_resolution_deg", "COVERAGE_RESOLUTION", "float", allow_empty=True),
    )

    COVERAGE_ROUTE_VISIBILITY_FIELD_MAPPINGS = (
        field("COVERAGE_PERFORMANCE_CONFIG.route_visibility.mobile_terminal_id", "ACCESS_TERMINAL_ID", allow_empty=True),
        field(
            "COVERAGE_PERFORMANCE_CONFIG.route_visibility.min_elevation_angle_deg",
            "MIN_ELEVATION_ANGLE",
            "float",
            allow_empty=True,
            optional=True,
        ),
    )

    COVERAGE_FIELD_MAPPINGS = COVERAGE_REGION_FIELD_MAPPINGS + COVERAGE_ROUTE_VISIBILITY_FIELD_MAPPINGS

    ANTENNA_PATTERN_FIELD_MAPPINGS = (
        field("ANTENNA_PATTERN_CONFIG.cn0_db_hz", "ANTENNA_PATTERN_CN0_DB_HZ", "float", allow_empty=True),
        field(
            "ANTENNA_PATTERN_CONFIG.output_angle_step_deg",
            "ANTENNA_PATTERN_OUTPUT_ANGLE_STEP_DEG",
            "float",
            allow_empty=True,
        ),
    )

    FIELD_MAPPINGS = COVERAGE_FIELD_MAPPINGS + ANTENNA_PATTERN_FIELD_MAPPINGS

    SECTION_FIELD_MAPPINGS = {
        "coverage": COVERAGE_FIELD_MAPPINGS,
        "coverage_region": COVERAGE_REGION_FIELD_MAPPINGS,
        "coverage_route_visibility": COVERAGE_ROUTE_VISIBILITY_FIELD_MAPPINGS,
        "antenna_pattern": ANTENNA_PATTERN_FIELD_MAPPINGS,
    }

    def sync_section_from_ui_config(self, section_key: str, ui_config_path: Path) -> Dict[str, Path]:
        """Synchronize one performance page into script-facing scalar config."""
        prepared_write = self.prepare_section_sync_from_ui_config(section_key, ui_config_path)
        commit_prepared_writes([prepared_write])
        return {prepared_write.result_path_key: prepared_write.path}

    def prepare_section_sync_from_ui_config(self, section_key: str, ui_config_path: Path) -> PreparedConfigWrite:
        """Build one-page performance config updates without touching other config files."""
        if section_key not in self.SECTION_FIELD_MAPPINGS:
            raise KeyError(f"Unsupported performance section: {section_key}")

        config_path = self.project_root / self.CONFIG_RELATIVE_PATH
        self._validate_unique_top_level_assignments(config_path)
        ui_module = self._load_module(ui_config_path, f"{self.UI_MODULE_NAME}_{section_key}")
        formal_module = self._load_module(config_path, f"{self.UI_MODULE_NAME}_{section_key}_formal")
        updates: Dict[str, Any] = {}

        for mapping in self.SECTION_FIELD_MAPPINGS[section_key]:
            self._apply_field_mapping(updates, formal_module, ui_module, mapping)

        self.validate_updates(updates, ui_module, formal_module)
        content = self._render_assignments(config_path, updates)
        self._validate_rendered_content(config_path, content)
        return PreparedConfigWrite(
            path=config_path,
            content=content,
            result_path_key=self.RESULT_PATH_KEY,
        )
