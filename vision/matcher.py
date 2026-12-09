# -*- coding: utf-8 -*-
"""DOM-free UI element matching using CLAHE contrast enhancement and OpenCV template matching."""

from dataclasses import dataclass
from pathlib import Path
from typing import Tuple
import cv2
import numpy as np


@dataclass
class MatchResult:
    """Result of OpenCV template matching against a screenshot."""

    found: bool
    score: float
    center_x: int
    center_y: int
    bbox: Tuple[int, int, int, int]
    scale: float = 1.0


def bytes_to_bgr(img_bytes: bytes) -> np.ndarray:
    """Decode raw PNG/JPEG screenshot bytes into an OpenCV BGR image."""
    arr = np.frombuffer(img_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Failed to decode image bytes into BGR array")
    return img


def load_image_bgr(path: Path) -> np.ndarray:
    """Load an image file safely on Windows Unicode paths."""
    raw = np.fromfile(str(path), dtype=np.uint8)
    img = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"Could not read image at {path}")
    return img


def save_image_bgr(path: Path, bgr_img: np.ndarray) -> Path:
    """Encode and write a BGR image safely on Windows Unicode paths."""
    path.parent.mkdir(parents=True, exist_ok=True)
    ext = path.suffix or ".png"
    ok, buf = cv2.imencode(ext, bgr_img)
    if not ok:
        raise RuntimeError(f"Failed to encode image for {path}")
    path.write_bytes(buf.tobytes())
    return path


def preprocess_clahe(
    bgr_img: np.ndarray,
    clip_limit: float = 2.0,
    tile_grid_size: Tuple[int, int] = (8, 8),
) -> np.ndarray:
    """Convert BGR image to grayscale and apply CLAHE local contrast enhancement."""
    gray = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=tile_grid_size)
    return clahe.apply(gray)


def locate_template(
    screenshot_bgr: np.ndarray,
    template_bgr: np.ndarray,
    threshold: float = 0.80,
    use_clahe: bool = False,
    scales: Tuple[float, ...] = (1.0,),
    save_debug_path: Path | None = None,
) -> MatchResult:
    """Locate template_bgr inside screenshot_bgr via normalized cross-correlation.

    Keep use_clahe=False for crisp digital screenshots; enable use_clahe=True for
    low-contrast or camera-captured industrial HMI displays.
    """
    src = preprocess_clahe(screenshot_bgr) if use_clahe else cv2.cvtColor(screenshot_bgr, cv2.COLOR_BGR2GRAY)
    tpl_base = preprocess_clahe(template_bgr) if use_clahe else cv2.cvtColor(template_bgr, cv2.COLOR_BGR2GRAY)

    src_h, src_w = src.shape[:2]
    best_score = -1.0
    best_bbox = (0, 0, 0, 0)
    best_scale = 1.0

    for scale in scales:
        if scale == 1.0:
            tpl = tpl_base
        else:
            new_w = max(4, int(round(tpl_base.shape[1] * scale)))
            new_h = max(4, int(round(tpl_base.shape[0] * scale)))
            tpl = cv2.resize(tpl_base, (new_w, new_h), interpolation=cv2.INTER_AREA)

        th, tw = tpl.shape[:2]
        if th > src_h or tw > src_w:
            continue

        res = cv2.matchTemplate(src, tpl, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        if max_val > best_score:
            best_score = float(max_val)
            best_bbox = (int(max_loc[0]), int(max_loc[1]), int(tw), int(th))
            best_scale = float(scale)

    x, y, w, h = best_bbox
    cx = x + w // 2
    cy = y + h // 2
    found = best_score >= threshold and w > 0 and h > 0

    if save_debug_path is not None:
        vis = screenshot_bgr.copy()
        color = (0, 180, 0) if found else (0, 0, 220)
        if w > 0 and h > 0:
            cv2.rectangle(vis, (x, y), (x + w, y + h), color, 2)
            cv2.circle(vis, (cx, cy), 4, (0, 0, 255), -1)
        label = f"Match={best_score:.3f} ({'OK' if found else 'MISS'})"
        cv2.putText(vis, label, (max(10, x), max(24, y - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
        save_image_bgr(save_debug_path, vis)

    return MatchResult(
        found=found,
        score=best_score,
        center_x=cx,
        center_y=cy,
        bbox=best_bbox,
        scale=best_scale,
    )
