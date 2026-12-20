# -*- coding: utf-8 -*-
"""标准界面运行入口，负责串起配置生成和正式配置同步流程。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .analysis_config_mapper import AnalysisConfigMapper
from .config_mapping_utils import _stage_bytes, commit_prepared_writes
from .performance_config_mapper import PerformanceConfigMapper
from .routing_config_mapper import RoutingConfigMapper
from .scenario_config_mapper import ScenarioConfigMapper
from .ui_config_generator import UIConfigGenerator


class UIRunner:
    """将界面参数写入 UI 配置层，并同步到工程正式配置。"""

    def __init__(self, python_ui_dir: Path | None = None, ui_config_dir: Path | None = None):
        self.python_ui_dir = python_ui_dir or Path(__file__).resolve().parents[2]
        self.ui_config_dir = ui_config_dir or (self.python_ui_dir / "ui_config")
        project_root = self.python_ui_dir.parent
        self.generator = UIConfigGenerator(project_root=project_root)
        self.config_mappers = (
            ("scenario", "场景配置", ScenarioConfigMapper(project_root)),
            ("analysis", "分析配置", AnalysisConfigMapper(project_root)),
            ("performance", "性能配置", PerformanceConfigMapper(project_root)),
            ("routing", "路由配置", RoutingConfigMapper(project_root)),
        )

    def run(self, ui_values: Dict[str, Any]) -> Dict[str, Any]:
        """
        执行标准配置同步链路。

        返回：
        - ui_config_path
        - formal_config_paths
        """
        ui_config_path = self.ui_config_dir / "ui_config.py"

        self.generator.write_ui_config(ui_values, ui_config_path)
        formal_config_paths = {}
        formal_config_results = {}
        joint_mappers = tuple(
            item for item in self.config_mappers if item[0] in {"scenario", "analysis"}
        )
        self._sync_scene_analysis_configs(
            ui_config_path, joint_mappers, formal_config_paths, formal_config_results
        )
        for mapper_key, mapper_label, mapper in self.config_mappers:
            if mapper_key in {"scenario", "analysis"}:
                continue
            config_path = mapper.project_root / mapper.CONFIG_RELATIVE_PATH
            try:
                prepared_write = mapper.prepare_sync_from_ui_config(ui_config_path)
                original_content = prepared_write.path.read_text(encoding="utf-8")
                changed = prepared_write.content != original_content
                if changed:
                    commit_prepared_writes([prepared_write])
                mapper._load_module(
                    prepared_write.path,
                    f"{mapper.UI_MODULE_NAME}_{mapper_key}_verified",
                )
                status = "success" if changed else "unchanged"
                formal_config_paths[prepared_write.result_path_key] = prepared_write.path
                formal_config_results[mapper_key] = {
                    "label": mapper_label,
                    "status": status,
                    "config_path": prepared_write.path,
                    "error": "",
                }
            except Exception as exc:
                formal_config_results[mapper_key] = {
                    "label": mapper_label,
                    "status": "failed",
                    "config_path": config_path,
                    "error": str(exc),
                    "error_type": type(exc).__name__,
                }

        return {
            "ui_config_path": ui_config_path,
            "formal_config_paths": formal_config_paths,
            "formal_config_results": formal_config_results,
        }

    @staticmethod
    def _sync_scene_analysis_configs(ui_config_path, mappers, config_paths, results):
        """Validate both configs before committing either formal file."""
        prepared = {}
        errors = []
        for key, label, mapper in mappers:
            try:
                write = mapper.prepare_sync_from_ui_config(ui_config_path)
                changed = write.content != write.path.read_text(encoding="utf-8")
                # Check generated modules using disposable siblings, not formal files.
                if changed:
                    check_path = _stage_bytes(write.path, write.content.encode("utf-8"))
                    try:
                        mapper._load_module(check_path, f"{mapper.UI_MODULE_NAME}_{key}_verified")
                    finally:
                        check_path.unlink(missing_ok=True)
                else:
                    mapper._load_module(write.path, f"{mapper.UI_MODULE_NAME}_{key}_verified")
                prepared[key] = (write, changed)
            except Exception as exc:
                errors.append((label, exc))

        if errors:
            error = errors[0][1]
            message = "场景配置与分析配置需联合保存，本次两份正式配置均未写入。\n" + "\n".join(
                f"{label}：{exc}" for label, exc in errors
            )
        else:
            try:
                changed_writes = [write for write, changed in prepared.values() if changed]
                if changed_writes:
                    commit_prepared_writes(changed_writes)
            except Exception as exc:
                error = exc
                message = f"场景配置与分析配置联合写入失败：\n{exc}"
            else:
                for key, label, _mapper in mappers:
                    write, changed = prepared[key]
                    config_paths[write.result_path_key] = write.path
                    results[key] = {
                        "label": label,
                        "status": "success" if changed else "unchanged",
                        "config_path": write.path,
                        "error": "",
                    }
                return

        for key, label, mapper in mappers:
            results[key] = {
                "label": label,
                "status": "failed",
                "config_path": mapper.project_root / mapper.CONFIG_RELATIVE_PATH,
                "error": message,
                "error_type": type(error).__name__,
            }
