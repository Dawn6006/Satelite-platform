"""Validate and rebuild the target computer's STK comtypes wrappers."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime
import importlib
import msvcrt
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


RELEASE_ROOT = Path(__file__).resolve().parent
CACHE_ENVIRONMENT_NAME = "SATCOMM_COMTYPES_GEN_DIR"

# The target computer resolves these registered type libraries.  No STK
# installation path from the build computer is embedded in the release.
TYPE_LIBRARIES = (
    ("Windows stdole", "{00020430-0000-0000-C000-000000000046}", 2, 0),
    ("STK Utility", "{00DD7BD4-53D5-4870-996B-8ADB8AF904FA}", 1, 0),
    ("STK VGT", "{8B49F426-4BF0-49F7-A59B-93961D83CB5D}", 1, 0),
    ("STK Graphics", "{42D2781B-8A06-4DB2-9969-72D6ABF01A72}", 1, 0),
    ("STK Objects", "{D6A1725B-89FF-43A4-995B-7F055549F4EB}", 1, 0),
    ("STK UI Core", "{9B797FC6-9EF1-4779-9691-A85B091560A1}", 1, 0),
    ("STK UI Application", "{781C4C18-C2C9-4E16-B620-7B22BC8DE954}", 1, 0),
)

VALIDATION_CODE = (
    "from comtypes.gen import "
    "STKObjects, STKUtil, AgSTKGraphicsLib, AgSTKVgtLib, "
    "AgUiApplicationLib, AgUiCoreLib, stdole"
)


def _cache_dir_from_environment() -> Path:
    """Return the per-user cache selected by runtime ``sitecustomize``.

    Input:
        None.
    Return:
        Absolute cache path. Example: ``%LOCALAPPDATA%/.../comtypes/...``.
    Function:
        Ensures every platform subprocess uses the same target-machine cache.
    """
    cache_text = os.environ.get(CACHE_ENVIRONMENT_NAME, "")
    if not cache_text:
        bootstrap_error = os.environ.get(
            "SATCOMM_COMTYPES_BOOTSTRAP_ERROR",
            "sitecustomize did not configure the per-user COM cache.",
        )
        raise RuntimeError(bootstrap_error)
    return Path(cache_text).resolve()


def _log(message: str) -> None:
    """Append one message to the per-user bootstrap log.

    Input:
        message: Text to record. Example: ``"cache valid"``.
    Return:
        None.
    Function:
        Records first-run diagnostics without modifying application data.
    """
    try:
        cache_dir = _cache_dir_from_environment()
        log_path = cache_dir.parent / "bootstrap.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as stream:
            stream.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {message}\n")
    except OSError:
        pass


def _validate_in_clean_process() -> tuple[bool, str]:
    """Validate generated wrappers in a clean Python process.

    Input:
        None.
    Return:
        ``(valid, details)``. Example: ``(True, "")``.
    Function:
        Prevents a failed stale-module import from polluting regeneration.
    """
    completed = subprocess.run(
        [sys.executable, "-c", VALIDATION_CODE],
        cwd=str(RELEASE_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
        check=False,
    )
    details = (completed.stderr or completed.stdout or "").strip()
    return completed.returncode == 0, details


def _get_active_cache_dir() -> Path:
    """Confirm comtypes is attached to the configured per-user cache.

    Input:
        None.
    Return:
        Writable absolute cache path.
    Function:
        Detects sitecustomize or permissions failures before deleting anything.
    """
    import comtypes.client
    import comtypes.gen

    cache_dir = _cache_dir_from_environment()
    active_paths = [Path(path).resolve() for path in comtypes.gen.__path__]
    if cache_dir not in active_paths:
        raise RuntimeError("The per-user cache is not active in comtypes.gen.")
    if Path(comtypes.client.gen_dir).resolve() != cache_dir:
        raise RuntimeError("comtypes.client is not using the per-user cache.")
    cache_dir.mkdir(parents=True, exist_ok=True)
    probe = cache_dir / ".satcomm_write_test"
    probe.write_text("ok", encoding="ascii")
    probe.unlink()
    return cache_dir


@contextmanager
def _cache_lock(cache_dir: Path):
    """Serialize first-run cache generation across concurrent launches.

    Input:
        cache_dir: Product-specific cache directory.
    Return:
        Context manager yielding no value.
    Function:
        Uses a one-byte Windows file lock and times out after two minutes.
    """
    lock_path = cache_dir / ".prepare.lock"
    with lock_path.open("a+b") as lock_stream:
        lock_stream.seek(0, os.SEEK_END)
        if lock_stream.tell() == 0:
            lock_stream.write(b"0")
            lock_stream.flush()
        deadline = time.monotonic() + 120.0
        while True:
            try:
                lock_stream.seek(0)
                msvcrt.locking(lock_stream.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Timed out waiting for COM cache initialization.")
                time.sleep(0.25)
        try:
            yield
        finally:
            lock_stream.seek(0)
            msvcrt.locking(lock_stream.fileno(), msvcrt.LK_UNLCK, 1)


def _verify_registered_type_libraries() -> None:
    """Verify STK 11 COM registration without starting STK.

    Input:
        None.
    Return:
        None.
    Function:
        Loads registered type-library metadata before clearing an old cache.
    """
    import comtypes
    from comtypes import typeinfo

    comtypes.GUID.from_progid("STK11.Application")
    for _, libid, major, minor in TYPE_LIBRARIES:
        typeinfo.LoadRegTypeLib(comtypes.GUID(libid), major, minor, 0)


def _clear_generated_modules(cache_dir: Path) -> None:
    """Remove only this product's automatically generated wrappers.

    Input:
        cache_dir: Product cache directory.
    Return:
        None.
    Function:
        Preserves package/lock files and removes stale Python modules/bytecode.
    """
    for child in cache_dir.iterdir():
        if child.name in {"__init__.py", ".prepare.lock"}:
            continue
        if child.is_dir() and child.name == "__pycache__":
            shutil.rmtree(child)
        elif child.is_file() and child.suffix.lower() in {".py", ".pyc", ".pyo"}:
            child.unlink()
        elif child.is_file() and child.name == ".ready":
            child.unlink()
    importlib.invalidate_caches()


def _generate_target_wrappers(cache_dir: Path) -> None:
    """Generate required wrappers from target-machine registered libraries.

    Input:
        cache_dir: Product cache directory.
    Return:
        None.
    Function:
        Generates GUID/version/LCID-specific modules and friendly aliases.
    """
    import comtypes.client

    comtypes.client.gen_dir = str(cache_dir)
    for module_name in list(sys.modules):
        if module_name.startswith("comtypes.gen."):
            del sys.modules[module_name]
    for description, libid, major, minor in TYPE_LIBRARIES:
        _log(f"Generating {description}: {libid} {major}.{minor}")
        comtypes.client.GetModule((libid, major, minor, 0))


def rebuild() -> tuple[bool, str]:
    """Rebuild and validate the target-machine COM cache.

    Input:
        None.
    Return:
        ``(success, details)``. Example: ``(False, "STK not registered")``.
    Function:
        Locks, preflights, regenerates and then validates the complete cache.
    """
    try:
        cache_dir = _get_active_cache_dir()
        with _cache_lock(cache_dir):
            _verify_registered_type_libraries()
            _log(f"Rebuilding cache in {cache_dir}")
            _clear_generated_modules(cache_dir)
            _generate_target_wrappers(cache_dir)
            valid, details = _validate_in_clean_process()
            if not valid:
                return False, "Generated wrappers failed validation: " + details
            (cache_dir / ".ready").write_text(
                f"ready {datetime.now():%Y-%m-%d %H:%M:%S}\n",
                encoding="utf-8",
            )
        _log("Cache rebuild completed successfully")
        return True, "COM cache rebuilt successfully."
    except Exception as exception:
        details = f"{type(exception).__name__}: {exception}"
        _log("Cache rebuild failed: " + details)
        return False, details


def ensure() -> tuple[bool, str]:
    """Reuse a valid cache or rebuild it once under the generation lock.

    Input:
        None.
    Return:
        ``(success, details)``.
    Function:
        Handles first launch and later STK/Windows type-library updates.
    """
    valid, _ = _validate_in_clean_process()
    if valid:
        return True, "COM cache is valid."
    return rebuild()


def main() -> int:
    """Expose stable check/rebuild/ensure commands to EXE and CMD launchers.

    Input:
        One command-line flag: ``--check``, ``--rebuild`` or ``--ensure``.
    Return:
        Exit code 0 success, 10 rebuild required, or 1 failure.
    Function:
        Keeps release initialization separate from simulation business code.
    """
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--rebuild", action="store_true")
    mode.add_argument("--ensure", action="store_true")
    arguments = parser.parse_args()

    if arguments.check:
        valid, details = _validate_in_clean_process()
        if valid:
            print("COM cache is valid.")
            return 0
        _log("Cache validation requires rebuild: " + details)
        print(details)
        return 10

    success, details = rebuild() if arguments.rebuild else ensure()
    print(details)
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
