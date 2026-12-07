"""Computer vision photo quality gate and leaf disease symptom triage."""
from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


def analyze_leaf_image(image_bytes: bytes, filename: str = "upload.jpg") -> dict[str, Any]:
    """Run brightness & sharpness checks before attempting crop symptom diagnosis."""
    im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    rgb = np.array(im, dtype=np.float32)
    gray = np.array(im.convert("L"), dtype=np.float32)

    mean_brightness = float(gray.mean())
    # Discrete Laplacian variance for blur detection
    lap = (
        gray[:-2, 1:-1]
        + gray[2:, 1:-1]
        + gray[1:-1, :-2]
        + gray[1:-1, 2:]
        - 4.0 * gray[1:-1, 1:-1]
    )
    sharpness_var = float(lap.var())

    quality_issues: list[str] = []
    if mean_brightness < 45.0:
        quality_issues.append("too_dark")
    if sharpness_var < 10.0:
        quality_issues.append("blurry")

    if quality_issues:
        return {
            "quality_ok": False,
            "issues": quality_issues,
            "mean_brightness": round(mean_brightness, 2),
            "sharpness_var": round(sharpness_var, 2),
            "action": "ask_retake",
            "diagnosis": None,
            "confidence": 0.0,
            "message": (
                "The photo is too dark or blurry to inspect safely. "
                "Please retake a clear photo in bright daylight close to the leaf before taking any action."
            ),
        }

    # Heuristic leaf color / rust pustule detection (reddish-brown lesions on green foliage)
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    green_mask = (g > r * 1.08) & (g > b * 1.15) & (g > 60)
    rust_mask = (r > g * 1.2) & (r > b * 1.5) & (r > 95) & (g > 35) & (g < 150)

    green_ratio = float(green_mask.mean())
    rust_ratio = float(rust_mask.mean())

    if green_ratio > 0.12 and rust_ratio > 0.003:
        return {
            "quality_ok": True,
            "issues": [],
            "mean_brightness": round(mean_brightness, 2),
            "sharpness_var": round(sharpness_var, 2),
            "action": "answer_or_escalate",
            "diagnosis": "rust",
            "crop_hint": "soybean",
            "confidence": 0.82,
            "green_ratio": round(green_ratio, 4),
            "rust_ratio": round(rust_ratio, 4),
            "message": "Clear photo showing reddish-brown rust-like pustules on the leaf.",
        }

    return {
        "quality_ok": True,
        "issues": [],
        "mean_brightness": round(mean_brightness, 2),
        "sharpness_var": round(sharpness_var, 2),
        "action": "escalate",
        "diagnosis": "uncertain",
        "confidence": 0.35,
        "message": "Photo is clear, but symptoms are not conclusive enough for an automated spray recommendation. Escalating to a crop expert.",
    }


def analyze_quality_test_file(path: Path) -> dict[str, Any]:
    return analyze_leaf_image(path.read_bytes(), filename=path.name)
