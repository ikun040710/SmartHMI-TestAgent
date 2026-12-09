# -*- coding: utf-8 -*-
"""SSIM UI regression comparison and HSV color-state verification for HMI panels."""

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple
import cv2
import numpy as np
from skimage.metrics import structural_similarity

from vision.matcher import save_image_bgr


RoiBox = Tuple[int, int, int, int]  # (x, y, w, h)


@dataclass
class SsimResult:
    """Result of SSIM structural comparison between baseline and current HMI frame."""

    score: float
    passed: bool
    diff_regions: List[RoiBox]
    diff_image_path: Optional[str] = None


def crop_roi(bgr_img: np.ndarray, roi: Optional[RoiBox]) -> np.ndarray:
    """Crop an (x, y, w, h) region safely clamped to image boundaries."""
    if roi is None:
        return bgr_img
    x, y, w, h = roi
    img_h, img_w = bgr_img.shape[:2]
    x1 = max(0, int(x))
    y1 = max(0, int(y))
    x2 = min(img_w, int(x + w))
    y2 = min(img_h, int(y + h))
    if x2 <= x1 or y2 <= y1:
        raise ValueError(f"Invalid ROI {roi} for image size {(img_w, img_h)}")
    return bgr_img[y1:y2, x1:x2]


def compare_ssim(
    baseline_bgr: np.ndarray,
    current_bgr: np.ndarray,
    threshold: float = 0.95,
    roi: Optional[RoiBox] = None,
    min_contour_area: int = 25,
    save_diff_path: Optional[Path] = None,
) -> SsimResult:
    """Compute SSIM between baseline and current images and highlight changed regions."""
    base_crop = crop_roi(baseline_bgr, roi)
    curr_crop = crop_roi(current_bgr, roi)

    if base_crop.shape[:2] != curr_crop.shape[:2]:
        curr_crop = cv2.resize(
            curr_crop,
            (base_crop.shape[1], base_crop.shape[0]),
            interpolation=cv2.INTER_AREA,
        )

    base_gray = cv2.cvtColor(base_crop, cv2.COLOR_BGR2GRAY)
    curr_gray = cv2.cvtColor(curr_crop, cv2.COLOR_BGR2GRAY)

    score, diff_map = structural_similarity(base_gray, curr_gray, full=True)
    score = float(score)

    # Convert similarity map [0..1] into unsigned 8-bit difference intensity
    diff_u8 = np.clip((1.0 - diff_map) * 255.0, 0, 255).astype(np.uint8)
    _, thresh = cv2.threshold(diff_u8, 40, 255, cv2.THRESH_BINARY)
    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    diff_regions: List[RoiBox] = []
    for cnt in contours:
        if cv2.contourArea(cnt) >= min_contour_area:
            x, y, w, h = cv2.boundingRect(cnt)
            diff_regions.append((int(x), int(y), int(w), int(h)))

    passed = score >= threshold
    saved_path_str: Optional[str] = None

    if save_diff_path is not None:
        base_vis = base_crop.copy()
        curr_vis = curr_crop.copy()
        for rx, ry, rw, rh in diff_regions:
            cv2.rectangle(curr_vis, (rx, ry), (rx + rw, ry + rh), (0, 0, 255), 2)

        sep = np.full((base_vis.shape[0], 8, 3), 210, dtype=np.uint8)
        canvas = np.hstack([base_vis, sep, curr_vis])

        # Add clean top status banner sized cleanly to canvas width
        banner = np.full((32, canvas.shape[1], 3), 245, dtype=np.uint8)
        status_color = (0, 150, 0) if passed else (0, 0, 210)
        header = f"Baseline vs Current | SSIM={score:.4f} (thr={threshold:.2f}) | Diff={len(diff_regions)}"
        cv2.putText(banner, header, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.42, status_color, 1, cv2.LINE_AA)
        out_img = np.vstack([banner, canvas])

        save_image_bgr(save_diff_path, out_img)
        saved_path_str = str(save_diff_path)

    return SsimResult(
        score=score,
        passed=passed,
        diff_regions=diff_regions,
        diff_image_path=saved_path_str,
    )


def compute_hsv_color_ratio(
    bgr_img: np.ndarray,
    lower_hsv: Tuple[int, int, int],
    upper_hsv: Tuple[int, int, int],
    roi: Optional[RoiBox] = None,
) -> float:
    """Return fraction [0..1] of pixels inside ROI matching the given HSV bounds."""
    patch = crop_roi(bgr_img, roi)
    hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array(lower_hsv, dtype=np.uint8), np.array(upper_hsv, dtype=np.uint8))
    return float(np.count_nonzero(mask)) / float(mask.size)


def measure_tank_blue_ratio(screenshot_bgr: np.ndarray, roi: Optional[RoiBox] = None) -> float:
    """Measure blue liquid pixel ratio (#018ef5) inside the FUXA tank bar ROI."""
    return compute_hsv_color_ratio(
        screenshot_bgr,
        lower_hsv=(95, 120, 120),
        upper_hsv=(125, 255, 255),
        roi=roi,
    )


def measure_switch_green_ratio(screenshot_bgr: np.ndarray, roi: Optional[RoiBox] = None) -> float:
    """Measure active green pixel ratio (#0cc868) inside the FUXA switch ROI."""
    return compute_hsv_color_ratio(
        screenshot_bgr,
        lower_hsv=(55, 100, 100),
        upper_hsv=(90, 255, 255),
        roi=roi,
    )
