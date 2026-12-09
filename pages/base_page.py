# -*- coding: utf-8 -*-
"""BasePage encapsulating common Playwright interactions and logging."""

import logging
from pathlib import Path
from playwright.sync_api import Locator, Page, expect


class BasePage:
    """Base Page Object providing explicit waits, logging, and screenshot helpers."""

    def __init__(self, page: Page, timeout_ms: int = 10000):
        self.page = page
        self.timeout_ms = timeout_ms
        self.logger = logging.getLogger(self.__class__.__name__)
        self.page.set_default_timeout(timeout_ms)

    def open(self, url: str) -> None:
        """Navigate to the target URL and wait for DOM readiness."""
        self.logger.info("Navigating to %s", url)
        self.page.goto(url, wait_until="domcontentloaded")

    def locator(self, selector: str) -> Locator:
        """Return a Playwright Locator for the given CSS/SVG selector."""
        return self.page.locator(selector)

    def wait_visible(self, selector: str) -> Locator:
        """Explicitly wait until the element becomes visible."""
        loc = self.locator(selector)
        expect(loc).to_be_visible(timeout=self.timeout_ms)
        return loc

    def get_svg_text(self, selector: str) -> str:
        """Read textContent safely for both HTML and SVG elements."""
        loc = self.wait_visible(selector)
        return (loc.text_content() or "").strip()

    def take_screenshot(self, path: Path, full_page: bool = True) -> Path:
        """Capture and save a screenshot to disk."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self.page.screenshot(path=str(path), full_page=full_page)
        self.logger.info("Saved screenshot: %s", path)
        return path
