# -*- coding: utf-8 -*-
"""Stage 2 Pytest + Playwright E2E and boundary tests for FUXA HMI panel."""

import pytest


@pytest.mark.smoke
def test_hmi_loads_with_live_telemetry(hmi_page, request):
    """Verify FUXA loads cleanly without JS errors and displays live numeric telemetry (not ##.##)."""
    tank_val = hmi_page.get_tank_value()
    gauge_val = hmi_page.get_gauge_value()
    page_errors = getattr(request.node, "_hmi_page_errors", [])

    assert not page_errors, f"Unexpected browser JS errors: {page_errors}"
    assert 0.0 <= tank_val <= 100.0, f"Tank value out of range: {tank_val}"
    assert 0.0 <= gauge_val <= 100.0, f"Gauge value out of range: {gauge_val}"


@pytest.mark.e2e
def test_pump_switch_controls_valve_and_pipes(hmi_page):
    """Verify toggling the pump switch ON/OFF drives the valve color, pipe flow, and impeller rotation."""
    # Ensure clean OFF baseline first
    hmi_page.set_pump_switch(False)
    hmi_page.page.wait_for_timeout(400)
    assert not hmi_page.is_pump_switch_on()
    assert not hmi_page.is_valve_active()

    # Turn ON and verify linked industrial components activate
    hmi_page.set_pump_switch(True)
    hmi_page.page.wait_for_timeout(500)
    assert hmi_page.is_pump_switch_on()
    assert hmi_page.is_valve_active(), "Valve did not switch to active color (#595959ff)"
    assert hmi_page.is_pipe_flowing(), "Pipe flow animation did not start"
    assert hmi_page.is_pump_rotating(), "Pump impeller did not start rotating"

    # Turn OFF and verify linked components deactivate
    hmi_page.set_pump_switch(False)
    hmi_page.page.wait_for_timeout(500)
    assert not hmi_page.is_pump_switch_on()
    assert not hmi_page.is_valve_active(), "Valve did not return to inactive state"


@pytest.mark.e2e
@pytest.mark.parametrize("target_level", [20, 50, 80])
def test_slider_updates_tank_and_gauge(hmi_page, target_level):
    """Data-driven test: verify dragging slider updates tank readout, fill bar, and circular gauge."""
    actual_tank = hmi_page.set_slider_level(target_level, tolerance=3.0)
    actual_gauge = hmi_page.wait_for_gauge_near(target_level, tolerance=5.0)
    bar_height = hmi_page.get_tank_bar_height()

    assert abs(actual_tank - target_level) <= 3.0, (
        f"Expected tank near {target_level}, got {actual_tank}"
    )
    assert abs(actual_gauge - target_level) <= 5.0, (
        f"Expected gauge near {target_level}, got {actual_gauge}"
    )
    assert bar_height > 0, f"Tank fill bar height should be positive at {target_level}%, got {bar_height}"


@pytest.mark.boundary
@pytest.mark.parametrize("boundary_level", [0, 100])
def test_slider_boundary_values(hmi_page, boundary_level, request):
    """Boundary test: verify 0% minimum and 100% maximum slider extremes work without JS errors."""
    actual_tank = hmi_page.set_slider_level(boundary_level, tolerance=1.0)
    actual_gauge = hmi_page.wait_for_gauge_near(boundary_level, tolerance=3.0)
    bar_height = hmi_page.get_tank_bar_height()
    page_errors = getattr(request.node, "_hmi_page_errors", [])

    assert abs(actual_tank - boundary_level) <= 1.0, (
        f"Boundary {boundary_level}% failed: tank={actual_tank}"
    )
    assert abs(actual_gauge - boundary_level) <= 3.0, (
        f"Boundary {boundary_level}% failed: gauge={actual_gauge}"
    )
    if boundary_level == 0:
        assert bar_height == pytest.approx(0.0, abs=1.5)
    else:
        assert bar_height > 140.0
    assert not page_errors, f"Unexpected JS errors at boundary {boundary_level}%: {page_errors}"
