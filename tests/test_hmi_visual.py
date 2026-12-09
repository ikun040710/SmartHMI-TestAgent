# -*- coding: utf-8 -*-
"""Stage 3 OpenCV DOM-free visual matching, HSV state check, SSIM regression, and debounce tests."""

import json
from pathlib import Path
import pytest

from vision.anomaly_detector import (
    compare_ssim,
    crop_roi,
    measure_switch_green_ratio,
    measure_tank_blue_ratio,
)
from vision.debounce import confirm_consecutive_frames
from vision.matcher import bytes_to_bgr, load_image_bgr, locate_template


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"
ROIS_JSON = DATA_DIR / "vision_rois.json"


@pytest.fixture(scope="module")
def vision_rois() -> dict:
    """Load pre-captured HMI ROI coordinates from data/vision_rois.json."""
    return json.loads(ROIS_JSON.read_text(encoding="utf-8"))


@pytest.mark.visual
def test_visual_template_match_and_click_switch(hmi_page, vision_rois):
    """Locate the OFF switch via CLAHE + template matching (0 DOM selectors), click it, and debounce green state."""
    hmi_page.set_pump_switch(False)
    hmi_page.page.wait_for_timeout(350)

    screenshot_bgr = bytes_to_bgr(hmi_page.page.screenshot(full_page=False))
    template_off = load_image_bgr(DATA_DIR / "templates" / "switch_off.png")

    match = locate_template(
        screenshot_bgr,
        template_off,
        threshold=0.80,
        use_clahe=False,
        save_debug_path=ARTIFACTS_DIR / "visual_switch_match.png",
    )
    assert match.found, f"Template match failed: score={match.score:.3f}"
    assert match.score >= 0.80

    # Pure coordinate click without any DOM selector!
    hmi_page.page.mouse.click(match.center_x, match.center_y)

    switch_roi = tuple(vision_rois["switch_roi"])
    debounced = confirm_consecutive_frames(
        sample_fn=lambda: measure_switch_green_ratio(
            bytes_to_bgr(hmi_page.page.screenshot(full_page=False)),
            roi=switch_roi,
        ),
        predicate=lambda ratio: ratio > 0.08,
        required_consecutive=3,
        max_attempts=8,
        interval_ms=200,
        wait_fn=hmi_page.page.wait_for_timeout,
    )
    assert debounced.confirmed, (
        f"Switch visual green state not confirmed: values={debounced.values}"
    )
    assert hmi_page.is_pump_switch_on(), "DOM state did not reflect visual switch click"

    # Restore clean baseline
    hmi_page.set_pump_switch(False)


@pytest.mark.visual
def test_visual_tank_blue_level_increases_with_slider(hmi_page, vision_rois):
    """Verify via OpenCV HSV color ratio + 3-frame debounce that liquid rises visually from 20% to 80%."""
    tank_bar_roi = tuple(vision_rois["tank_bar_roi"])

    hmi_page.set_slider_level(20, tolerance=3.0)
    low_res = confirm_consecutive_frames(
        sample_fn=lambda: measure_tank_blue_ratio(
            bytes_to_bgr(hmi_page.page.screenshot(full_page=False)),
            roi=tank_bar_roi,
        ),
        predicate=lambda r: 0.05 <= r <= 0.40,
        required_consecutive=3,
        max_attempts=6,
        interval_ms=200,
        wait_fn=hmi_page.page.wait_for_timeout,
    )

    hmi_page.set_slider_level(80, tolerance=3.0)
    high_res = confirm_consecutive_frames(
        sample_fn=lambda: measure_tank_blue_ratio(
            bytes_to_bgr(hmi_page.page.screenshot(full_page=False)),
            roi=tank_bar_roi,
        ),
        predicate=lambda r: r >= 0.55,
        required_consecutive=3,
        max_attempts=6,
        interval_ms=200,
        wait_fn=hmi_page.page.wait_for_timeout,
    )

    assert low_res.confirmed, f"Low tank visual ratio unstable: {low_res.values}"
    assert high_res.confirmed, f"High tank visual ratio unstable: {high_res.values}"
    assert high_res.median_value > low_res.median_value * 2.5, (
        f"Expected blue liquid ratio to rise >2.5x: low={low_res.median_value:.3f}, high={high_res.median_value:.3f}"
    )


@pytest.mark.visual
def test_visual_ssim_baseline_passes_at_normal_state(hmi_page, vision_rois):
    """Confirm SSIM >= 0.95 across 3 consecutive debounced frames when HMI matches 50% baseline."""
    hmi_page.set_pump_switch(False)
    hmi_page.set_slider_level(50, tolerance=2.0)
    hmi_page.wait_for_gauge_near(50, tolerance=3.0)

    baseline = load_image_bgr(DATA_DIR / "baselines" / "hmi_tank_50.png")
    tank_roi = tuple(vision_rois["tank_roi"])

    debounced = confirm_consecutive_frames(
        sample_fn=lambda: compare_ssim(
            baseline,
            crop_roi(bytes_to_bgr(hmi_page.page.screenshot(full_page=False)), tank_roi),
            threshold=0.985,
        ).score,
        predicate=lambda s: s >= 0.985,
        required_consecutive=3,
        max_attempts=6,
        interval_ms=200,
        wait_fn=hmi_page.page.wait_for_timeout,
    )
    assert debounced.confirmed, f"SSIM baseline failed debounce check: {debounced.values}"
    assert debounced.median_value >= 0.985


@pytest.mark.visual
def test_visual_ssim_detects_ui_anomaly_and_draws_diff(hmi_page, vision_rois):
    """Verify SSIM detector flags a visual mismatch (85% vs 50% baseline) and saves red diff contours."""
    hmi_page.set_slider_level(85, tolerance=3.0)
    hmi_page.wait_for_gauge_near(85, tolerance=5.0)

    baseline = load_image_bgr(DATA_DIR / "baselines" / "hmi_tank_50.png")
    current_full = bytes_to_bgr(hmi_page.page.screenshot(full_page=False))
    tank_roi = tuple(vision_rois["tank_roi"])
    current_roi = crop_roi(current_full, tank_roi)

    diff_path = ARTIFACTS_DIR / "visual_ssim_anomaly_diff.png"
    res = compare_ssim(
        baseline,
        current_roi,
        threshold=0.985,
        save_diff_path=diff_path,
    )

    assert not res.passed, f"Expected SSIM anomaly below 0.985, got {res.score:.4f}"
    assert res.score < 0.985
    assert len(res.diff_regions) >= 1, "Expected at least 1 highlighted diff contour"
    assert diff_path.exists(), f"Diff visualization not saved: {diff_path}"
