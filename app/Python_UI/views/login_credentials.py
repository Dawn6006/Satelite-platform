"""Persistent credentials for the local application login."""

import hashlib
import hmac
import json
import os
import tempfile
from pathlib import Path


LEGACY_USERNAME = "437"
LEGACY_PASSWORD_SHA256 = "0ef962215cc055786d516355238a80dacc204ecf9b160d0a252190bf5c0cc370"
ITERATIONS = 300_000


class CredentialError(Exception):
    """Credential data could not be read or saved."""


class InvalidCredentials(CredentialError):
    """The supplied current username or password is incorrect."""


class CredentialStore:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else (
            Path(__file__).resolve().parents[2] / "Config" / "login_credentials.json"
        )
        self.initialized_path = self.path.with_suffix(".initialized")

    def _read(self):
        if not self.path.exists():
            if self.initialized_path.exists():
                raise CredentialError("账号配置文件缺失，请恢复该文件后重试。")
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("version") != 1:
                raise ValueError("unsupported credential format")
            if not isinstance(data.get("username"), str) or not data["username"]:
                raise ValueError("missing username")
            if data.get("algorithm") != "pbkdf2_sha256":
                raise ValueError("unsupported password algorithm")
            if not isinstance(data.get("iterations"), int) or not 100_000 <= data["iterations"] <= 2_000_000:
                raise ValueError("invalid iteration count")
            if len(bytes.fromhex(data["salt"])) != 16 or len(bytes.fromhex(data["digest"])) != 32:
                raise ValueError("invalid password digest")
            return data
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CredentialError("账号配置文件无法读取或已损坏。") from exc

    def username(self):
        data = self._read()
        return data["username"] if data is not None else LEGACY_USERNAME

    def verify(self, username, password):
        data = self._read()
        if data is None:
            username_ok = hmac.compare_digest(username, LEGACY_USERNAME)
            digest = hashlib.sha256(password.encode("utf-8")).hexdigest()
            password_ok = hmac.compare_digest(digest, LEGACY_PASSWORD_SHA256)
        else:
            username_ok = hmac.compare_digest(username, data["username"])
            digest = hashlib.pbkdf2_hmac(
                "sha256", password.encode("utf-8"), bytes.fromhex(data["salt"]), data["iterations"]
            )
            password_ok = hmac.compare_digest(digest, bytes.fromhex(data["digest"]))
        return username_ok and password_ok

    def change(self, current_username, current_password, new_username, new_password=""):
        if not self.verify(current_username.strip(), current_password):
            raise InvalidCredentials("当前用户名或密码错误。")
        new_username = new_username.strip()
        if not new_username or len(new_username) > 128:
            raise CredentialError("新用户名不能为空，且不能超过128个字符。")
        if new_password and len(new_password) < 8:
            raise CredentialError("新密码至少需要8个字符。")
        password = new_password if new_password else current_password
        salt = os.urandom(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
        data = {
            "version": 1,
            "username": new_username,
            "algorithm": "pbkdf2_sha256",
            "iterations": ITERATIONS,
            "salt": salt.hex(),
            "digest": digest.hex(),
        }
        temp_path = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.path.parent,
                prefix=".login_credentials_", suffix=".tmp", delete=False,
            ) as handle:
                temp_path = Path(handle.name)
                json.dump(data, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, self.path)
            self.initialized_path.touch(exist_ok=True)
        except OSError as exc:
            raise CredentialError("账号配置保存不完整，请检查项目目录并重新登录确认。") from exc
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
