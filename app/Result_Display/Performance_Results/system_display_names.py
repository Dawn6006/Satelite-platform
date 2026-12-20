# -*- coding: utf-8 -*-
"""Display names for the four satellite systems."""

import re


SYSTEM_DISPLAY_NAMES = {
    "system1": "ggkd系统",
    "system2": "ggkgr系统",
    "system3": "tlzj系统",
    "system4": "dgxw系统",
}

_SYSTEM_KEYS_BY_ID = {"WB1": "system1", "WB2": "system2", "REL": "system3", "XW": "system4"}
_LEGACY_LABEL = re.compile(
    r"(?<![/\\])系统([1-4])(?![0-9/\\]|\.[A-Za-z0-9])"
    r"|(?<![A-Za-z0-9_./\\])(?:系统[ \t]+)?[Ss]ystem([1-4])"
    r"(?![A-Za-z0-9_/\\]|\.(?!(?:ephemeris_dir|tle_files|longitudes|eccentricity|inclination)\b))"
)


def system_display_name(key):
    """Look up a label given a UI key or a result-data system ID."""
    key = str(key)
    return SYSTEM_DISPLAY_NAMES.get(_SYSTEM_KEYS_BY_ID.get(key, key.lower()), key)


def format_system_display_text(text):
    """Rename legacy labels in displayed messages while preserving path segments."""
    return _LEGACY_LABEL.sub(
        lambda match: system_display_name(f"system{match.group(1) or match.group(2)}"),
        str(text),
    )
