"""Real OCR via Tesseract (``pytesseract`` + ``Pillow``).

This module performs genuine optical character recognition on images and the
rasterised pages of scanned PDFs. There is **no mock** and no fabricated text:
if the Tesseract engine is not available, callers receive a clear
``TesseractUnavailable`` error and the document is marked ``needs_manual_review``
rather than being given invented contents.

The native Tesseract binary must be installed separately (e.g. on Windows:
``winget install UB-Mannheim.TesseractOCR``). The Python ``pytesseract`` wrapper
is a thin bridge to that binary. We auto-detect the binary on PATH, via the
``TESSERACT_CMD`` environment variable, and in the common Windows install
locations.

Output keeps the document's **line structure** (Tesseract block/paragraph/line
numbers are preserved), because the field extractor reads ``Label: value``
pairs line by line. Joining every word onto one line would make a scanned
receipt unreadable to it.

Privacy (spec section 14): raw images are processed transiently only. This
module never persists an image; the KYC pipeline extracts, masks and purges.
"""
from __future__ import annotations

import os
import shutil
from typing import List, Optional, Tuple

from app.utils.logging import get_logger

logger = get_logger(__name__)


class TesseractUnavailable(RuntimeError):
    """Raised when image OCR is requested but the Tesseract engine is missing."""


_WINDOWS_CANDIDATES = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
)

# Bound OCR work: very large frames are downscaled, tiny ones upscaled.
_MAX_SIDE = 4000
_MIN_SIDE = 1000
MAX_FRAMES = 15

_tesseract_cmd: Optional[str] = None
_checked = False


def _locate_binary() -> Optional[str]:
    """Find the Tesseract executable on PATH, via env var, or in known install dirs."""
    env = os.environ.get("TESSERACT_CMD")
    if env and os.path.exists(env):
        return env
    found = shutil.which("tesseract")
    if found:
        return found
    for candidate in _WINDOWS_CANDIDATES:
        if os.path.exists(candidate):
            return candidate
    return None


def _configure() -> bool:
    """Locate the binary and point pytesseract at it. Cached after first call."""
    global _tesseract_cmd, _checked
    if _checked:
        return _tesseract_cmd is not None
    _checked = True
    try:
        import pytesseract  # noqa: WPS433 (optional dependency)
    except Exception:  # noqa: BLE001 - pytesseract not installed
        logger.info("pytesseract not installed; image OCR disabled.")
        _tesseract_cmd = None
        return False
    binary = _locate_binary()
    if binary:
        pytesseract.pytesseract.tesseract_cmd = binary
        _tesseract_cmd = binary
        logger.info("Tesseract OCR engine located.")
        return True
    logger.info("Tesseract binary not found; image OCR will report manual review.")
    _tesseract_cmd = None
    return False


def tesseract_available() -> bool:
    """True if real image OCR can run (pytesseract installed + binary found)."""
    return _configure()


def _prepare(image):
    """Grayscale + autocontrast + resize into Tesseract's comfortable range."""
    from PIL import ImageOps  # noqa: WPS433

    img = image.convert("L")
    img = ImageOps.autocontrast(img)
    w, h = img.size
    longest = max(w, h) or 1
    if longest > _MAX_SIDE:
        scale = _MAX_SIDE / longest
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))))
    elif longest < _MIN_SIDE:
        scale = min(3.0, _MIN_SIDE / longest)
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))))
    return img


def lines_from_data(data: dict) -> Tuple[str, float]:
    """Rebuild line-structured text + mean confidence from ``image_to_data`` output.

    Words are grouped by Tesseract's (block, paragraph, line) numbers so each
    printed line stays on its own line; blank paragraphs become line breaks.
    Pure function — unit-testable without the Tesseract binary.
    """
    words = data.get("text", []) or []
    n = len(words)
    blocks = data.get("block_num", [0] * n)
    pars = data.get("par_num", [0] * n)
    line_nums = data.get("line_num", [0] * n)
    confs_raw = data.get("conf", [-1] * n)

    lines: List[str] = []
    current_key = None
    current: List[str] = []
    confs: List[float] = []
    for i in range(n):
        word = (words[i] or "").strip()
        if not word:
            continue
        key = (blocks[i], pars[i], line_nums[i])
        if key != current_key and current:
            lines.append(" ".join(current))
            current = []
        current_key = key
        current.append(word)
        try:
            c = float(confs_raw[i])
        except (TypeError, ValueError):
            c = -1.0
        if c >= 0:
            confs.append(c)
    if current:
        lines.append(" ".join(current))
    confidence = (sum(confs) / len(confs) / 100.0) if confs else 0.0
    return "\n".join(lines), round(confidence, 3)


def ocr_image(image) -> Tuple[str, float]:
    """OCR a single ``PIL.Image`` → ``(text, confidence)``.

    ``confidence`` is the mean per-word confidence Tesseract reports (0..1). It
    is an internal diagnostic only and is never shown in the user metadata view.
    Raises :class:`TesseractUnavailable` if the engine is missing — callers must
    treat that as a manual-review outcome, never as empty/placeholder text.
    """
    if not _configure():
        raise TesseractUnavailable(
            "Tesseract OCR engine is not installed. Install it to enable image/scanned "
            "document extraction (e.g. 'winget install UB-Mannheim.TesseractOCR')."
        )
    import pytesseract  # noqa: WPS433

    data = pytesseract.image_to_data(
        _prepare(image), output_type=pytesseract.Output.DICT, config="--psm 3"
    )
    return lines_from_data(data)


def image_frames(content: bytes) -> List:
    """Decode image bytes into RGB frames (multi-page TIFF/GIF → several frames)."""
    from io import BytesIO

    from PIL import Image, ImageSequence  # noqa: WPS433

    frames = []
    with Image.open(BytesIO(content)) as img:
        for frame in ImageSequence.Iterator(img):
            frames.append(frame.convert("RGB"))
            if len(frames) >= MAX_FRAMES:
                break
    return frames


def ocr_image_bytes(content: bytes) -> Tuple[List[str], float]:
    """OCR raw image bytes → ``(per-frame texts, mean confidence)``."""
    return ocr_pdf_pages(image_frames(content), keep_pages=True)


def ocr_pdf_pages(images: List, keep_pages: bool = False):
    """OCR a list of ``PIL.Image`` pages.

    Returns ``(combined_text, mean_confidence)`` by default, or
    ``(page_texts, mean_confidence)`` with ``keep_pages=True`` (one entry per
    page, empty string for a page that produced no text).
    """
    texts: List[str] = []
    confs: List[float] = []
    for img in images:
        text, conf = ocr_image(img)
        texts.append(text)
        if text.strip():
            confs.append(conf)
    mean_conf = round(sum(confs) / len(confs), 3) if confs else 0.0
    if keep_pages:
        return texts, mean_conf
    return "\n".join(t for t in texts if t.strip()), mean_conf
