# -*- coding: utf-8 -*-
"""文件安全扫描模块"""
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from typing import Optional


CLEAN = "clean"
INFECTED = "infected"
ERROR = "error"
UNAVAILABLE = "unavailable"


@dataclass
class ScanResult:
    """ClamAV 文件扫描结果。"""

    status: str
    message: str
    return_code: Optional[int] = None
    output: str = ""

    @property
    def is_clean(self):
        return self.status == CLEAN


class FileScanner:
    """使用随盘 ClamAV 的文件安全扫描器。"""

    def __init__(self):
        ui_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        engine_dir = os.path.join(ui_dir, "file_security_scan", "clamav_engine")

        self.scan_program_dir = os.path.join(engine_dir, "scan_program")
        self.virus_database_dir = os.path.join(engine_dir, "virus_database")
        self.clamscan_path = os.path.join(self.scan_program_dir, "clamscan.exe")

    def _needs_ascii_scan_copy(self, file_path):
        try:
            file_path.encode("ascii")
            return False
        except UnicodeEncodeError:
            return True

    def _copy_to_ascii_temp_file(self, file_path, temp_dir):
        _, extension = os.path.splitext(file_path)
        temp_file_path = os.path.join(temp_dir, "scan_target" + extension)
        shutil.copy2(file_path, temp_file_path)
        return temp_file_path

    def scan_file_detail(self, file_path):
        """
        扫描文件并返回详细状态。

        Args:
            file_path: 文件路径

        Returns:
            ScanResult: clean / infected / error / unavailable
        """
        if not os.path.exists(self.clamscan_path):
            return ScanResult(
                UNAVAILABLE,
                "未找到随盘文件安全扫描程序 clamscan.exe。",
            )

        if not os.path.isdir(self.virus_database_dir):
            return ScanResult(
                UNAVAILABLE,
                "未找到 ClamAV 病毒库目录 virus_database。",
            )

        required_databases = ("main.cvd", "daily.cvd", "bytecode.cvd")
        missing_databases = [
            name
            for name in required_databases
            if not os.path.exists(os.path.join(self.virus_database_dir, name))
        ]
        if missing_databases:
            return ScanResult(
                UNAVAILABLE,
                "ClamAV 病毒库文件缺失：" + "、".join(missing_databases),
            )

        temp_dir = None
        scan_path = file_path

        try:
            if self._needs_ascii_scan_copy(file_path):
                temp_dir = tempfile.TemporaryDirectory(prefix="clamav_scan_")
                scan_path = self._copy_to_ascii_temp_file(file_path, temp_dir.name)

            result = subprocess.run(
                [
                    self.clamscan_path,
                    "--database",
                    self.virus_database_dir,
                    "--no-summary",
                    scan_path,
                ],
                cwd=self.scan_program_dir,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            return ScanResult(ERROR, "文件安全扫描超时。")
        except Exception as exc:
            return ScanResult(ERROR, f"文件安全扫描运行失败：{exc}")
        finally:
            if temp_dir is not None:
                temp_dir.cleanup()

        output = "\n".join(
            part.strip()
            for part in (result.stdout, result.stderr)
            if part and part.strip()
        )

        if result.returncode == 0:
            return ScanResult(CLEAN, "文件安全扫描通过。", result.returncode, output)

        if result.returncode == 1:
            return ScanResult(
                INFECTED,
                "检测到病毒或可疑威胁。",
                result.returncode,
                output,
            )

        return ScanResult(
            ERROR,
            "文件安全扫描运行出错，无法确认该文件安全。",
            result.returncode,
            output,
        )

    def scan_file(self, file_path):
        """
        扫描文件是否安全。

        Args:
            file_path: 文件路径

        Returns:
            bool: True 表示安全，False 表示不允许导入
        """
        return self.scan_file_detail(file_path).is_clean

    def scan_files(self, file_paths):
        """
        批量扫描文件。

        Args:
            file_paths: 文件路径列表

        Returns:
            list: 安全的文件路径列表
        """
        safe_files = []
        for file_path in file_paths:
            if self.scan_file(file_path):
                safe_files.append(file_path)
        return safe_files
