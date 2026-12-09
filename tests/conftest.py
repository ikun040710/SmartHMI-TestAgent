# -*- coding: utf-8 -*-
"""Pytest fixtures and failure-capture hook (screenshot + logs + structured JSON)."""

import json
import re
from datetime import datetime
from pathlib import Path
import pytest
import yaml

from pages.hmi_panel_page import HmiPanelPage


PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config" / "settings.yaml"


def _sanitize_nodeid(nodeid: str) -> str:
    """Convert pytest nodeid into a Windows-safe filename stem."""
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", nodeid).strip("_")


@pytest.fixture(scope="session")
def settings() -> dict:
    """Load global test settings from config/settings.yaml."""
    with CONFIG_PATH.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args, settings):
    """Apply consistent desktop viewport across all Playwright browser contexts."""
    return {
        **browser_context_args,
        "viewport": settings.get("viewport", {"width": 1280, "height": 800}),
    }


@pytest.fixture
def hmi_page(page, settings, request) -> HmiPanelPage:
    """Open live FUXA HMI panel and record console/pageerror streams on the test node."""
    console_logs = []
    page_errors = []

    def _on_console(msg):
        console_logs.append({"type": msg.type, "text": msg.text})

    def _on_pageerror(err):
        page_errors.append(str(err))

    page.on("console", _on_console)
    page.on("pageerror", _on_pageerror)

    request.node._hmi_console_logs = console_logs
    request.node._hmi_page_errors = page_errors

    panel = HmiPanelPage(
        page=page,
        base_url=settings["base_url"],
        timeout_ms=settings.get("default_timeout_ms", 10000),
    )
    panel.open_runtime()
    yield panel


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """On test call failure, automatically save screenshot + logs + traceback JSON for AI diagnosis."""
    outcome = yield
    rep = outcome.get_result()

    if rep.when != "call" or not rep.failed:
        return

    page = item.funcargs.get("page")
    if page is None and "hmi_page" in item.funcargs:
        page = item.funcargs["hmi_page"].page

    settings = item.funcargs.get("settings") or {}
    artifacts_dir = PROJECT_ROOT / settings.get("artifacts_dir", "artifacts")
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    stem = _sanitize_nodeid(item.nodeid)
    screenshot_path = artifacts_dir / f"{stem}_fail.png"
    json_path = artifacts_dir / f"{stem}_fail.json"

    if page is not None:
        try:
            page.screenshot(path=str(screenshot_path), full_page=True)
        except Exception as exc:
            screenshot_path = Path(f"CAPTURE_FAILED: {exc}")

    diagnostic_payload = {
        "test_name": item.nodeid,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "url": page.url if page is not None else "",
        "screenshot_path": str(screenshot_path),
        "console_logs": getattr(item, "_hmi_console_logs", []),
        "page_errors": getattr(item, "_hmi_page_errors", []),
        "traceback": rep.longreprtext,
    }
    json_path.write_text(json.dumps(diagnostic_payload, ensure_ascii=False, indent=2), encoding="utf-8")
