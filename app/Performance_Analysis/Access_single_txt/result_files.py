"""Publish a small generated result set with rollback on ordinary I/O errors."""

import os
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def inherit_output_permissions(path):
    """Make a staged file inherit its published directory's Windows ACL.

    TemporaryDirectory uses a private ACL on Windows.  os.replace preserves
    that ACL, which otherwise leaves exported CSV, TXT and PNG files unreadable
    by Explorer even when the output directory is accessible.
    """
    if sys.platform != "win32":
        return
    result = subprocess.run(
        ["icacls", str(path), "/reset"],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if result.returncode:
        details = (result.stderr or result.stdout).strip()
        raise OSError("Cannot restore inherited output permissions for {}: {}".format(path, details))


def publish_files(replacements, obsolete=()):
    destinations = list(replacements.values())
    if len(set(destinations)) != len(destinations):
        raise ValueError("Duplicate output destinations")
    obsolete = set(obsolete) - set(destinations)
    affected = destinations + sorted(obsolete)
    if not affected:
        return
    recovery = Path(tempfile.mkdtemp(prefix=".result-backup-", dir=str(affected[0].parent)))
    backups = {}
    changed = []
    keep_recovery = False
    try:
        for index, path in enumerate(affected):
            if path.exists():
                if not path.is_file():
                    raise ValueError("Output is not a regular file: {}".format(path))
                backup = recovery / str(index)
                shutil.copy2(path, backup)
                backups[path] = backup
        (recovery / 'manifest.json').write_text(json.dumps(
            {str(path): backup.name for path, backup in backups.items()},
            indent=2, ensure_ascii=False), encoding='utf-8')
        for staged, destination in replacements.items():
            os.replace(staged, destination)
            changed.append(destination)
            inherit_output_permissions(destination)
        for path in obsolete:
            if path.is_file():
                path.unlink()
                changed.append(path)
    except BaseException:
        errors = []
        for path in reversed(changed):
            try:
                if path in backups:
                    shutil.copy2(backups[path], path)
                    inherit_output_permissions(path)
                else:
                    path.unlink()
            except Exception as exc:
                errors.append("{}: {}".format(path, exc))
        if errors:
            keep_recovery = True
            raise RuntimeError("Output rollback failed; backups retained at {}: {}".format(
                recovery, "; ".join(errors)))
        raise
    finally:
        if not keep_recovery:
            if recovery.resolve().parent != affected[0].parent.resolve():
                raise RuntimeError("Unexpected result backup directory: {}".format(recovery))
            shutil.rmtree(recovery)
