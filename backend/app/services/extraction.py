"""Document text-extraction engine (genuine, content-based — never mocked).

Given the *bytes* of an uploaded file, this returns the real text contained in
it, using the right extractor for the detected format:

* text-based PDF  → ``pypdf`` (embedded text layer, page by page)
* scanned pages   → ``pymupdf`` renders the page → Tesseract OCR (hybrid PDFs
                    OCR only the pages that have no text layer)
* DOCX            → ``python-docx`` (paragraphs + tables)
* XLSX            → ``openpyxl`` (cells, row structure preserved)
* XLS (legacy)    → ``xlrd`` when installed; otherwise rejected with a clear message
* CSV / TSV / TXT → decoded directly (CSV/TSV rows preserved)
* images          → Tesseract OCR (multi-page TIFF/GIF frames each OCR'd)

Design guarantees (spec sections 3, 14 and TASKS "real extraction"):
  * The container type is detected from **magic bytes**, not the filename or the
    client-supplied MIME type (which are never trusted). The extension must also
    agree with the content.
  * Every optional dependency is imported lazily and guarded. If a required
    library or the Tesseract binary is missing, the result is an explicit
    ``needs_manual_review`` / ``failed`` status — **no fabricated text** is ever
    returned.
  * Different file contents always produce different output; nothing is cached
    or hard-coded.
"""
from __future__ import annotations

import csv
import importlib.util
import io
import zipfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from app.services import ocr_service
from app.utils.logging import get_logger

logger = get_logger(__name__)

# --------------------------------------------------------------------------- #
# Formats
# --------------------------------------------------------------------------- #
IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "tiff", "tif", "bmp", "webp", "gif"}

# Extension → the container its bytes must actually contain.
_EXPECTED_CONTAINER: Dict[str, str] = {
    "pdf": "pdf", "docx": "docx", "xlsx": "xlsx", "xls": "xls",
    "csv": "text", "tsv": "text", "txt": "text",
    **{ext: "image" for ext in IMAGE_EXTENSIONS},
}

# Groups the UI shows so users know what each format needs.
FORMAT_GROUPS = (
    {"key": "pdf", "label": "PDF (text or scanned, multi-page)", "extensions": ["pdf"], "needs_ocr_for_scans": True},
    {"key": "image", "label": "Images (PNG, JPG/JPEG, TIFF incl. multi-page, BMP, WEBP, GIF)",
     "extensions": sorted(IMAGE_EXTENSIONS), "needs_ocr": True},
    {"key": "word", "label": "Word (DOCX)", "extensions": ["docx"]},
    {"key": "excel", "label": "Excel (XLSX; XLS when supported)", "extensions": ["xlsx", "xls"]},
    {"key": "text", "label": "CSV / TSV / plain text", "extensions": ["csv", "tsv", "txt"]},
)

# Status taxonomy (honest, never fabricated):
STATUS_EXTRACTED = "extracted"
STATUS_PARTIAL = "partial"
STATUS_MANUAL = "needs_manual_review"
STATUS_UNSUPPORTED = "unsupported"
STATUS_EMPTY = "empty"
STATUS_FAILED = "failed"

_MAX_OCR_PAGES = 15  # bound OCR work for very large scanned PDFs
_MIN_MEANINGFUL_CHARS = 8
_MIN_PAGE_TEXT_CHARS = 20  # below this a PDF page is treated as image-only


def _has(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def available_extensions() -> set:
    """Extensions this installation can genuinely process right now.

    PDF/DOCX/XLSX need their pure-Python libraries; legacy ``.xls`` needs
    ``xlrd``. Images are accepted whenever Pillow is present — without the
    Tesseract engine they are honestly marked for manual review (the UI says so).
    """
    exts = {"csv", "tsv", "txt"}
    if _has("pypdf"):
        exts.add("pdf")
    if _has("docx"):
        exts.add("docx")
    if _has("openpyxl"):
        exts.add("xlsx")
    if _has("xlrd"):
        exts.add("xls")
    if _has("PIL"):
        exts |= IMAGE_EXTENSIONS
    return exts


def capabilities() -> dict:
    """What the pipeline can do in this environment (for the UI + docs)."""
    return {
        "ocr_available": ocr_service.tesseract_available(),
        "scanned_pdf_ocr": ocr_service.tesseract_available() and _has("fitz"),
        "xls_supported": _has("xlrd"),
    }


def expected_container(ext: str) -> Optional[str]:
    return _EXPECTED_CONTAINER.get((ext or "").lower())


@dataclass
class ExtractionResult:
    text: str = ""
    pages: List[str] = field(default_factory=list)     # one entry per page/sheet
    rows: List[List[str]] = field(default_factory=list)  # tabular cells (CSV/XLSX)
    engine: str = "none"          # pypdf | pypdf+tesseract | pymupdf+tesseract | python-docx | openpyxl | xlrd | plaintext | tesseract
    status: str = STATUS_FAILED
    container: str = "unknown"    # pdf | docx | xlsx | xls | image | text | legacy_office | unknown
    confidence: Optional[float] = None  # OCR mean confidence (0..1) when OCR used — internal only
    char_count: int = 0
    page_count: int = 0
    ocr_pages: int = 0            # pages that were OCR'd
    unread_pages: int = 0         # pages with no text that could not be OCR'd
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.status in (STATUS_EXTRACTED, STATUS_PARTIAL)

    def source_meta(self) -> dict:
        """JSON-safe provenance to store (NEVER the raw text itself)."""
        return {
            "engine": self.engine,
            "status": self.status,
            "container": self.container,
            "char_count": self.char_count,
            "page_count": self.page_count,
            "ocr_pages": self.ocr_pages,
            "unread_pages": self.unread_pages,
            "error": self.error,
        }


def _meaningful(text: str) -> bool:
    return len("".join(ch for ch in (text or "") if ch.isalnum())) >= _MIN_MEANINGFUL_CHARS


def ext_of(filename: Optional[str]) -> str:
    name = (filename or "").strip().lower()
    return name.rsplit(".", 1)[-1] if "." in name else ""


# --------------------------------------------------------------------------- #
# Container detection (magic bytes first)
# --------------------------------------------------------------------------- #
def sniff_container(content: bytes, filename: Optional[str] = None) -> str:
    """Detect the real container of ``content`` from its signature bytes."""
    if not content:
        return "unknown"
    head = content[:16]

    if head[:4] == b"%PDF" or content[:1024].lstrip()[:5] == b"%PDF-":
        return "pdf"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image"
    if head[:3] == b"\xff\xd8\xff":
        return "image"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image"
    if head[:2] == b"BM" and len(content) > 26 and content[6:10] == b"\x00\x00\x00\x00":
        return "image"  # BMP (reserved header bytes are zero — "BMW invoice.txt" is not a bitmap)
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "image"  # TIFF
    if head[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image"
    if head[:4] == b"PK\x03\x04":  # ZIP container: docx / xlsx (or plain zip)
        return _sniff_zip(content)
    if head[:4] == b"\xd0\xcf\x11\xe0":  # legacy OLE compound file (.doc/.xls)
        if ext_of(filename) == "xls" and _has("xlrd"):
            return "xls"
        return "legacy_office"

    # No binary signature — treat as text only if it decodes cleanly.
    if _looks_like_text(content):
        return "text"
    return "unknown"


def _sniff_zip(content: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            names = set(zf.namelist())
            if "word/document.xml" in names:
                return "docx"
            if "xl/workbook.xml" in names:
                return "xlsx"
            if any(n.startswith("ppt/") for n in names):
                return "pptx"
    except Exception:  # noqa: BLE001 - not a readable zip
        return "unknown"
    return "unknown"


def _looks_like_text(content: bytes) -> bool:
    """Accept text only when it decodes and is overwhelmingly printable."""
    sample = content[:8192]
    if b"\x00" in sample:
        return False
    try:
        decoded = sample.decode("utf-8")
    except UnicodeDecodeError as exc:
        # A multi-byte char cut at the sample boundary is fine; anything else is binary-ish.
        if exc.start < len(sample) - 4:
            decoded = sample.decode("latin-1")
        else:
            decoded = sample[: exc.start].decode("utf-8", errors="ignore")
    if not decoded:
        return False
    printable = sum(1 for ch in decoded if ch.isprintable() or ch in "\r\n\t")
    return printable / len(decoded) >= 0.95


def _decode(content: bytes) -> str:
    for codec in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return content.decode(codec)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- #
# Structural probe — run at upload time so corrupt files are rejected early
# --------------------------------------------------------------------------- #
def probe(content: bytes, container: str) -> Optional[str]:
    """Return a user-facing error if the file is structurally unreadable, else None.

    This parses the container's structure only (it never executes anything in
    the file). Missing optional libraries are not treated as corruption.
    """
    try:
        if container == "pdf" and _has("pypdf"):
            from pypdf import PdfReader  # noqa: WPS433

            reader = PdfReader(io.BytesIO(content))
            if reader.is_encrypted:
                try:
                    if not reader.decrypt(""):
                        return "This PDF is password-protected. Remove the password and upload again."
                except Exception:  # noqa: BLE001
                    return "This PDF is password-protected. Remove the password and upload again."
            if len(reader.pages) == 0:
                return "The PDF has no pages."
        elif container in ("docx", "xlsx"):
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                bad = zf.testzip()
                if bad is not None:
                    return "The file appears to be corrupted (damaged archive member)."
        elif container == "image" and _has("PIL"):
            from PIL import Image  # noqa: WPS433

            with Image.open(io.BytesIO(content)) as img:
                img.verify()
    except Exception:  # noqa: BLE001 - any parse failure = unreadable file
        return "The file appears to be corrupted or is not a valid document of its type."
    return None


# --------------------------------------------------------------------------- #
# Per-container extractors
# --------------------------------------------------------------------------- #
def _finish(res: ExtractionResult, empty_msg: str) -> ExtractionResult:
    res.text = res.text.strip()
    res.char_count = len(res.text)
    if _meaningful(res.text):
        res.status = STATUS_EXTRACTED
    else:
        res.status = STATUS_EMPTY
        res.error = empty_msg
    return res


def _extract_pdf(content: bytes) -> ExtractionResult:
    res = ExtractionResult(container="pdf")
    try:
        from pypdf import PdfReader  # noqa: WPS433
    except Exception:  # noqa: BLE001
        res.status = STATUS_MANUAL
        res.error = "pypdf is not installed; cannot read PDF text."
        return res
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted and not reader.decrypt(""):
            res.status = STATUS_FAILED
            res.error = "This PDF is password-protected. Remove the password and upload again."
            return res
        pages = [(page.extract_text() or "") for page in reader.pages]
    except Exception as exc:  # noqa: BLE001 - corrupt/encrypted PDF
        res.status = STATUS_FAILED
        res.error = f"Could not read PDF ({type(exc).__name__}); the file may be corrupted."
        return res

    res.page_count = len(pages)
    if res.page_count == 0:
        res.status = STATUS_EMPTY
        res.error = "The PDF has no pages."
        return res

    image_only = [i for i, t in enumerate(pages) if len(t.strip()) < _MIN_PAGE_TEXT_CHARS]
    res.engine = "pypdf"
    if image_only:
        pages = _ocr_pdf_pages(content, pages, image_only, res)

    res.pages = pages
    res.text = "\n".join(p for p in pages if p.strip())
    res.char_count = len(res.text.strip())
    if not _meaningful(res.text):
        res.text = ""
        res.status = STATUS_MANUAL if res.unread_pages else STATUS_EMPTY
        res.error = res.error or "The PDF contains no readable text."
        return res
    res.text = res.text.strip()
    if res.unread_pages:
        res.status = STATUS_PARTIAL
        res.error = (
            f"{res.unread_pages} of {res.page_count} page(s) are scanned images that could not "
            "be OCR'd here; their content was not extracted."
        )
    else:
        res.status = STATUS_EXTRACTED
    return res


def _ocr_pdf_pages(content: bytes, pages: List[str], targets: List[int], res: ExtractionResult) -> List[str]:
    """OCR the image-only pages of a PDF in place; record what could not be read."""
    try:
        import fitz  # PyMuPDF  # noqa: WPS433
        from PIL import Image  # noqa: WPS433
    except Exception:  # noqa: BLE001
        res.unread_pages = len(targets)
        res.error = "Scanned PDF pages need pymupdf + Pillow for OCR, which are not installed."
        return pages
    if not ocr_service.tesseract_available():
        res.unread_pages = len(targets)
        res.error = "Scanned PDF pages need the Tesseract OCR engine, which is not installed."
        return pages

    out = list(pages)
    try:
        doc = fitz.open(stream=content, filetype="pdf")
        to_ocr = targets[:_MAX_OCR_PAGES]
        images = []
        for idx in to_ocr:
            pix = doc[idx].get_pixmap(dpi=200)
            images.append(Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB"))
        texts, conf = ocr_service.ocr_pdf_pages(images, keep_pages=True)
        doc.close()
    except Exception as exc:  # noqa: BLE001
        res.unread_pages = len(targets)
        res.error = f"Scanned-PDF OCR failed ({type(exc).__name__})."
        return pages

    read = 0
    for idx, text in zip(to_ocr, texts):
        if _meaningful(text):
            out[idx] = text
            read += 1
    res.ocr_pages = read
    res.unread_pages = len(targets) - read
    res.confidence = conf
    res.engine = "pymupdf+tesseract" if read == len(pages) else "pypdf+tesseract"
    return out


def _extract_docx(content: bytes) -> ExtractionResult:
    res = ExtractionResult(container="docx", engine="python-docx", page_count=1)
    try:
        import docx  # python-docx  # noqa: WPS433
    except Exception:  # noqa: BLE001
        res.status = STATUS_MANUAL
        res.error = "python-docx is not installed; cannot read DOCX."
        return res
    try:
        document = docx.Document(io.BytesIO(content))
        lines = [p.text for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells]
                if any(cells):
                    lines.append(" | ".join(cells))
                    res.rows.append(cells)
    except Exception as exc:  # noqa: BLE001
        res.status = STATUS_FAILED
        res.error = f"Could not read DOCX ({type(exc).__name__}); the file may be corrupted."
        return res
    res.text = "\n".join(lines)
    res.pages = [res.text]
    return _finish(res, "The document contains no readable text.")


def _cell(value) -> str:
    if value is None:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _extract_xlsx(content: bytes) -> ExtractionResult:
    res = ExtractionResult(container="xlsx", engine="openpyxl")
    try:
        import openpyxl  # noqa: WPS433
    except Exception:  # noqa: BLE001
        res.status = STATUS_MANUAL
        res.error = "openpyxl is not installed; cannot read Excel files."
        return res
    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        for ws in wb.worksheets:
            sheet_lines = []
            for row in ws.iter_rows(values_only=True):
                cells = [_cell(c) for c in row]
                if any(cells):
                    res.rows.append(cells)
                    sheet_lines.append(" | ".join(c for c in cells if c))
            res.pages.append("\n".join(sheet_lines))
        res.page_count = len(wb.worksheets)
        wb.close()
    except Exception as exc:  # noqa: BLE001
        res.status = STATUS_FAILED
        res.error = f"Could not read Excel file ({type(exc).__name__}); the file may be corrupted."
        return res
    res.text = "\n".join(p for p in res.pages if p)
    return _finish(res, "The spreadsheet contains no readable cells.")


def _extract_xls(content: bytes) -> ExtractionResult:
    res = ExtractionResult(container="xls", engine="xlrd")
    try:
        import xlrd  # noqa: WPS433
    except Exception:  # noqa: BLE001
        res.status = STATUS_UNSUPPORTED
        res.error = "Legacy .xls needs the xlrd library. Save the file as .xlsx and upload again."
        return res
    try:
        book = xlrd.open_workbook(file_contents=content)
        for sheet in book.sheets():
            sheet_lines = []
            for r in range(sheet.nrows):
                cells = []
                for c in range(sheet.ncols):
                    cell = sheet.cell(r, c)
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        value = xlrd.xldate.xldate_as_datetime(cell.value, book.datemode)
                    else:
                        value = cell.value
                    cells.append(_cell(value))
                if any(cells):
                    res.rows.append(cells)
                    sheet_lines.append(" | ".join(c for c in cells if c))
            res.pages.append("\n".join(sheet_lines))
        res.page_count = book.nsheets
    except Exception as exc:  # noqa: BLE001
        res.status = STATUS_FAILED
        res.error = f"Could not read Excel file ({type(exc).__name__}); the file may be corrupted."
        return res
    res.text = "\n".join(p for p in res.pages if p)
    return _finish(res, "The spreadsheet contains no readable cells.")


def _extract_text(content: bytes, filename: Optional[str]) -> ExtractionResult:
    res = ExtractionResult(container="text", engine="plaintext", page_count=1)
    text = _decode(content)
    ext = ext_of(filename)
    if ext in ("csv", "tsv"):
        try:
            delimiter = "\t" if ext == "tsv" else ","
            res.rows = [
                [c.strip() for c in r]
                for r in csv.reader(io.StringIO(text), delimiter=delimiter)
                if any(c.strip() for c in r)
            ]
        except Exception:  # noqa: BLE001 - malformed CSV: keep the plain text only
            res.rows = []
    res.text = text
    # Tabular files keep one entry per row so field sources can cite the row.
    res.pages = [", ".join(r) for r in res.rows] if res.rows else [text.strip()]
    return _finish(res, "The file is empty or contains no readable text.")


def _extract_image(content: bytes) -> ExtractionResult:
    res = ExtractionResult(container="image", engine="tesseract")
    try:
        frames = ocr_service.image_frames(content)
    except Exception as exc:  # noqa: BLE001 - unreadable image
        res.status = STATUS_FAILED
        res.error = f"Could not read the image ({type(exc).__name__}); the file may be corrupted."
        return res
    res.page_count = len(frames)
    if not ocr_service.tesseract_available():
        res.status = STATUS_MANUAL
        res.unread_pages = len(frames)
        res.error = (
            "Image OCR requires the Tesseract engine, which is not installed. "
            "Install it to extract text from images; manual review required for now."
        )
        return res
    try:
        texts, conf = ocr_service.ocr_pdf_pages(frames, keep_pages=True)
    except ocr_service.TesseractUnavailable as exc:
        res.status = STATUS_MANUAL
        res.error = str(exc)
        return res
    except Exception as exc:  # noqa: BLE001
        res.status = STATUS_FAILED
        res.error = f"Could not OCR image ({type(exc).__name__})."
        return res
    res.pages = texts
    res.confidence = conf
    res.ocr_pages = sum(1 for t in texts if _meaningful(t))
    res.unread_pages = len(texts) - res.ocr_pages
    res.text = "\n".join(t for t in texts if t.strip()).strip()
    res.char_count = len(res.text)
    if not _meaningful(res.text):
        res.text = ""
        res.status = STATUS_MANUAL
        res.error = "The image produced no readable text; manual review required."
    elif res.unread_pages:
        res.status = STATUS_PARTIAL
        res.error = f"{res.unread_pages} of {len(texts)} image page(s) produced no readable text."
    else:
        res.status = STATUS_EXTRACTED
    return res


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def extract(content: bytes, filename: Optional[str] = None) -> ExtractionResult:
    """Extract real text from ``content``. Never raises; honest status always."""
    if not content:
        return ExtractionResult(status=STATUS_EMPTY, error="The file is empty.")

    container = sniff_container(content, filename)
    try:
        if container == "pdf":
            return _extract_pdf(content)
        if container == "docx":
            return _extract_docx(content)
        if container == "xlsx":
            return _extract_xlsx(content)
        if container == "xls":
            return _extract_xls(content)
        if container == "image":
            return _extract_image(content)
        if container == "text":
            return _extract_text(content, filename)
        if container == "legacy_office":
            return ExtractionResult(
                container=container,
                status=STATUS_UNSUPPORTED,
                error="Legacy .doc/.xls is not supported here. Please upload PDF, DOCX or XLSX.",
            )
        return ExtractionResult(
            container=container,
            status=STATUS_UNSUPPORTED,
            error="Unsupported or unrecognised file type.",
        )
    except Exception as exc:  # noqa: BLE001 - last-resort safety net
        logger.warning("Extraction crashed on %s: %s", container, type(exc).__name__)
        return ExtractionResult(
            container=container, status=STATUS_FAILED,
            error=f"Extraction failed ({type(exc).__name__}).",
        )
