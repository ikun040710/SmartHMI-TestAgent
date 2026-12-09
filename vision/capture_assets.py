# -*- coding: utf-8 -*-
"""Capture OpenCV template icons, SSIM baseline screenshot, and ROI bounds from live FUXA HMI."""

import json
from pathlib import Path
from playwright.sync_api import sync_playwright
import yaml

from pages.hmi_panel_page import HmiPanelPage
from vision.anomaly_detector import crop_roi
from vision.matcher import bytes_to_bgr, save_image_bgr


PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config" / "settings.yaml"
DATA_DIR = PROJECT_ROOT / "data"
TEMPLATES_DIR = DATA_DIR / "templates"
BASELINES_DIR = DATA_DIR / "baselines"
ROIS_JSON = DATA_DIR / "vision_rois.json"


def _to_int_box(box: dict, pad: int = 0) -> tuple[int, int, int, int]:
    return (
        max(0, int(round(box["x"])) - pad),
        max(0, int(round(box["y"])) - pad),
        int(round(box["width"])) + pad * 2,
        int(round(box["height"])) + pad * 2,
    )


def capture_assets() -> None:
    """Launch FUXA in Playwright, capture switch templates, 50% tank baseline, and ROI coordinates."""
    settings = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    viewport = settings.get("viewport", {"width": 1280, "height": 800})
    base_url = settings["base_url"]

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chromium", headless=True)
        context = browser.new_context(viewport=viewport)
        page = context.new_page()
        panel = HmiPanelPage(page, base_url=base_url, timeout_ms=settings.get("default_timeout_ms", 10000))
        panel.open_runtime()

        # 1. Put HMI into clean baseline state: switch OFF, slider 50%
        panel.set_pump_switch(False)
        panel.set_slider_level(50, tolerance=2.0)
        panel.wait_for_gauge_near(50, tolerance=3.0)
        page.wait_for_timeout(400)

        shot_off = bytes_to_bgr(page.screenshot(full_page=False))

        sw_box = panel.wait_visible(panel.PUMP_SWITCH).bounding_box()
        bar_outer_box = panel.wait_visible("#GXP_9f8d1f8d-20d448dd").bounding_box()
        val_box = panel.wait_visible(panel.TANK_VALUE).bounding_box()
        if not (sw_box and bar_outer_box and val_box):
            raise RuntimeError("Failed to read bounding boxes from FUXA")

        switch_roi = _to_int_box(sw_box, pad=2)
        tank_bar_roi = _to_int_box(bar_outer_box, pad=2)

        # Build a clean tank panel ROI covering both liquid bar and numeric readout (excluding ticking chart)
        min_x = int(round(min(bar_outer_box["x"], val_box["x"]))) - 60
        min_y = int(round(min(bar_outer_box["y"], val_box["y"]))) - 35
        max_x = int(round(max(bar_outer_box["x"] + bar_outer_box["width"], val_box["x"] + val_box["width"]))) + 95
        max_y = int(round(max(bar_outer_box["y"] + bar_outer_box["height"], val_box["y"] + val_box["height"]))) + 35
        tank_roi = (max(0, min_x), max(0, min_y), max_x - max(0, min_x), max_y - max(0, min_y))

        save_image_bgr(TEMPLATES_DIR / "switch_off.png", crop_roi(shot_off, switch_roi))
        save_image_bgr(BASELINES_DIR / "hmi_tank_50.png", crop_roi(shot_off, tank_roi))

        # 2. Capture switch ON template, then restore OFF
        panel.set_pump_switch(True)
        page.wait_for_timeout(400)
        shot_on = bytes_to_bgr(page.screenshot(full_page=False))
        save_image_bgr(TEMPLATES_DIR / "switch_on.png", crop_roi(shot_on, switch_roi))
        panel.set_pump_switch(False)

        rois = {
            "viewport": viewport,
            "switch_roi": list(switch_roi),
            "tank_bar_roi": list(tank_bar_roi),
            "tank_roi": list(tank_roi),
        }
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ROIS_JSON.write_text(json.dumps(rois, indent=2), encoding="utf-8")
        print("Captured Stage 3 vision assets:", rois)
        browser.close()


if __name__ == "__main__":
    capture_assets()
