# -*- coding: utf-8 -*-
"""Page Object for the FUXA MainView HMI runtime panel."""

import re
import time
from pages.base_page import BasePage


class HmiPanelPage(BasePage):
    """Encapsulates locators and domain actions for the FUXA industrial HMI panel."""

    # Live DOM/SVG selectors verified on FUXA MainView
    TANK_VALUE = "#VAL_e4e0f91a-cd774967"
    TANK_PROGRESS_BARS = "#GXP_9f8d1f8d-20d448dd rect"
    PUMP_SWITCH = "#HXT_66b852d7-62ce4fcc"
    PUMP_SWITCH_TOGGLE = "#HXT_66b852d7-62ce4fcc .toggle-button"
    SLIDER_TRACK = "#SLI_6b54f2a5-714a4ae1 .noUi-target"
    SLIDER_HANDLE = "#SLI_6b54f2a5-714a4ae1 .noUi-handle"
    GAUGE_VALUE = "#BAG_e6690f03-af38495a .mygauge-value"
    VALVE_SHAPE = "#SHE_c9779147-3bcf4800"
    PIPE_1_CONTENT = "#cPIE_b07cc906-701342fb"
    PUMP_FAN = "#SHE_32d0bfaf-9db147c1"

    def __init__(self, page, base_url: str = "http://localhost:1881", timeout_ms: int = 10000):
        super().__init__(page, timeout_ms=timeout_ms)
        self.base_url = base_url.rstrip("/")

    def open_runtime(self) -> "HmiPanelPage":
        """Open FUXA runtime view and wait until live telemetry replaces '##'."""
        self.open(self.base_url)
        self.wait_for_live_telemetry()
        return self

    def wait_for_live_telemetry(self) -> None:
        """Explicitly wait for SVG telemetry, gauge, and noUiSlider hydration to finish."""
        self.wait_visible(self.TANK_VALUE)
        self.page.wait_for_function(
            """([valSel, gaugeSel, handleSel]) => {
                const vEl = document.querySelector(valSel);
                const gEl = document.querySelector(gaugeSel);
                const hEl = document.querySelector(handleSel);
                if (!vEl || !gEl || !hEl) return false;
                const vTxt = (vEl.textContent || '').trim();
                const gTxt = (gEl.textContent || '').trim();
                const aria = hEl.getAttribute('aria-valuenow');
                return (
                    vTxt.length > 0 && !vTxt.includes('#') && !Number.isNaN(parseFloat(vTxt)) &&
                    gTxt.length > 0 && !Number.isNaN(parseFloat(gTxt)) &&
                    aria !== null
                );
            }""",
            arg=[self.TANK_VALUE, self.GAUGE_VALUE, self.SLIDER_HANDLE],
            timeout=self.timeout_ms,
        )
        # Allow Angular Socket.IO bindings inside foreignObject controls to settle
        self.page.wait_for_timeout(500)

    def get_tank_value(self) -> float:
        """Return the current numeric tank level displayed on the HMI."""
        raw = self.get_svg_text(self.TANK_VALUE)
        match = re.search(r"-?\d+(?:\.\d+)?", raw)
        if not match:
            raise ValueError(f"Tank readout is not numeric: {raw!r}")
        return float(match.group(0))

    def get_gauge_value(self) -> float:
        """Return the current numeric value displayed inside the circular gauge."""
        loc = self.wait_visible(self.GAUGE_VALUE)
        raw = (loc.text_content() or "").strip()
        match = re.search(r"-?\d+(?:\.\d+)?", raw)
        if not match:
            raise ValueError(f"Gauge readout is not numeric: {raw!r}")
        return float(match.group(0))

    def get_tank_bar_height(self) -> float:
        """Return the SVG fill rectangle height of the tank progress bar."""
        fill_rect = self.locator(self.TANK_PROGRESS_BARS).nth(1)
        height_attr = fill_rect.get_attribute("height")
        if height_attr is None:
            raise ValueError("Tank fill bar height attribute is missing")
        return float(height_attr)

    def is_pump_switch_on(self) -> bool:
        """Return True when the pump switch toggle has the 'active' CSS class."""
        cls = self.wait_visible(self.PUMP_SWITCH_TOGGLE).get_attribute("class") or ""
        return "active" in cls.split()

    def set_pump_switch(self, turn_on: bool) -> None:
        """Set the pump switch to the desired boolean state and wait for state update."""
        if self.is_pump_switch_on() == turn_on:
            return
        box = self.wait_visible(self.PUMP_SWITCH).bounding_box()
        if not box:
            raise RuntimeError("Pump switch bounding box unavailable")
        self.logger.info("Clicking pump switch -> target=%s", "ON" if turn_on else "OFF")
        self.page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

        self.page.wait_for_function(
            """([sel, expected]) => {
                const el = document.querySelector(sel);
                if (!el) return false;
                const isOn = el.className.split(/\\s+/).includes('active');
                return isOn === expected;
            }""",
            arg=[self.PUMP_SWITCH_TOGGLE, turn_on],
            timeout=self.timeout_ms,
        )

    def is_valve_active(self) -> bool:
        """Return True when the valve SVG fill changes to the active dark color (#595959ff)."""
        fill = (self.wait_visible(self.VALVE_SHAPE).get_attribute("fill") or "").lower()
        return fill == "#595959ff"

    def is_pipe_flowing(self) -> bool:
        """Return True when pipe flow animation dash style is visible ('display: unset')."""
        style = (self.locator(self.PIPE_1_CONTENT).get_attribute("style") or "").lower()
        return "display: unset" in style or "display:unset" in style

    def is_pump_rotating(self) -> bool:
        """Return True when the pump impeller SVG group has an active rotation transform."""
        transform = self.locator(self.PUMP_FAN).get_attribute("transform") or ""
        return "matrix(" in transform or "rotate(" in transform

    def set_slider_level(self, target_percent: int, tolerance: float = 3.0) -> float:
        """Click the vertical noUiSlider track to target_percent (0..100) and return synced tank value."""
        if not 0 <= target_percent <= 100:
            raise ValueError(f"target_percent must be 0..100, got {target_percent}")

        track_box = self.wait_visible(self.SLIDER_TRACK).bounding_box()
        if not track_box:
            raise RuntimeError("Slider bounding box unavailable")

        # Vertical rtl slider: top = 100%, bottom = 0%. Clamp 1px inside track edges so click always hits.
        raw_y = track_box["y"] + track_box["height"] * (1.0 - target_percent / 100.0)
        target_y = max(track_box["y"] + 1.0, min(track_box["y"] + track_box["height"] - 1.0, raw_y))
        track_cx = track_box["x"] + track_box["width"] / 2

        self.logger.info("Clicking slider track for %d%% (y=%.1f)", target_percent, target_y)
        handle = self.locator(self.SLIDER_HANDLE)
        for attempt in range(2):
            self.page.mouse.click(track_cx, target_y)
            self.page.wait_for_timeout(200)
            aria_now = handle.get_attribute("aria-valuenow")
            if aria_now is not None and abs(float(aria_now) - target_percent) <= max(tolerance, 3.0):
                break
            if attempt == 0:
                self.logger.info("Slider handle not synced yet (aria=%s), retrying click", aria_now)
                self.page.wait_for_timeout(300)

        # At exact 0%/100% boundaries, step 1 tick with keyboard arrows after focusing handle
        if target_percent == 0:
            handle.press("ArrowDown")
        elif target_percent == 100:
            handle.press("ArrowUp")

        # Poll explicitly until FUXA server polling reflects the updated tank value
        deadline = time.monotonic() + (self.timeout_ms / 1000.0)
        last_val = self.get_tank_value()
        while time.monotonic() < deadline:
            last_val = self.get_tank_value()
            if abs(last_val - target_percent) <= tolerance:
                return last_val
            self.page.wait_for_timeout(150)

        return last_val

    def wait_for_gauge_near(self, target_percent: float, tolerance: float = 5.0) -> float:
        """Wait for the animated circular gauge to settle near target_percent."""
        deadline = time.monotonic() + (self.timeout_ms / 1000.0)
        last_val = self.get_gauge_value()
        while time.monotonic() < deadline:
            last_val = self.get_gauge_value()
            if abs(last_val - target_percent) <= tolerance:
                return last_val
            self.page.wait_for_timeout(150)
        return last_val
