"""Read uploaded receipts on the station server without a provider account."""

import io
from contextlib import closing
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
from threading import Lock
from unicodedata import normalize

MAX_IMAGE_SIDE = 1800
MAX_IMAGE_PIXELS = 24_000_000
MAX_PDF_PAGES = 10
MAX_SCANNED_PAGES = 4
MAX_TEXT_LENGTH = 30_000
_READ_LOCK = Lock()  # PDFium is not thread-safe. Bound concurrent image recognition as well.


class DocumentReadError(ValueError):
    """A file could not be read."""


class DocumentReaderBusy(RuntimeError):
    """The server is already reading a file."""


def available():
    return all(find_spec(package) is not None for package in ("PIL", "pypdfium2", "rapidocr", "onnxruntime"))


@lru_cache(maxsize=1)
def _engine():
    import rapidocr

    models = Path(rapidocr.__file__).parent / "models"
    paths = {
        "Det.model_path": models / "PP-OCRv6_det_small.onnx",
        "Rec.model_path": models / "PP-OCRv6_rec_small.onnx",
        "Cls.model_path": models / "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
    }
    if not all(path.is_file() for path in paths.values()):
        raise DocumentReadError("The document reader could not load. Paste the text or enter the figures manually.")
    return rapidocr.RapidOCR(params={
        **{key: str(path) for key, path in paths.items()},
        "EngineConfig.onnxruntime.intra_op_num_threads": 1,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        "Det.limit_type": "max",
        "Det.limit_side_len": 960,
        "Rec.rec_batch_num": 2,
        "Global.log_level": "warning",
    })


def _image_text(image):
    result = _engine()(image)
    if result.boxes is None or not result.txts:
        return ""

    # Keep values on the same line as their labels when OCR splits them into boxes.
    parts = []
    for box, text in zip(result.boxes, result.txts):
        top, bottom = min(box[:, 1]), max(box[:, 1])
        parts.append(((top + bottom) / 2, min(box[:, 0]), bottom - top, text))
    lines = []
    for y, x, height, text in sorted(parts):
        if lines and abs(y - lines[-1][0]) <= min(height, lines[-1][1]) * 0.45:
            lines[-1][2].append((x, text))
        else:
            lines.append((y, height, [(x, text)]))
    return "\n".join(" ".join(text for _, text in sorted(words)) for _, _, words in lines)


def _photo_text(raw):
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(raw)) as photo:
            if photo.width * photo.height > MAX_IMAGE_PIXELS:
                raise DocumentReadError("This photo is too large. Crop it to the document and try again.")
            photo.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
            image = ImageOps.exif_transpose(photo).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise DocumentReadError("This photo could not be opened. Choose another PNG, JPG or WebP.") from error
    try:
        return _image_text(image)
    finally:
        image.close()


def _pdf_text(raw):
    import pypdfium2 as pdfium

    pages = []
    scanned = 0
    try:
        with pdfium.PdfDocument(raw) as pdf:
            if len(pdf) > MAX_PDF_PAGES:
                raise DocumentReadError(f"Choose a PDF with up to {MAX_PDF_PAGES} pages.")
            for index in range(len(pdf)):
                with closing(pdf[index]) as page:
                    with closing(page.get_textpage()) as text_page:
                        content = text_page.get_text_bounded().strip()
                    if not content:
                        scanned += 1
                        if scanned > MAX_SCANNED_PAGES:
                            raise DocumentReadError(f"Choose a PDF with up to {MAX_SCANNED_PAGES} scanned pages.")
                        width, height = page.get_size()
                        scale = min(2.5, MAX_IMAGE_SIDE / max(width, height))
                        with closing(page.render(scale=scale)) as bitmap:
                            with bitmap.to_pil() as rendered, rendered.convert("RGB") as image:
                                content = _image_text(image)
                    pages.append(content)
    except pdfium.PdfiumError as error:
        raise DocumentReadError("This PDF could not be opened. Choose an unlocked, readable PDF.") from error
    return "\n".join(pages)


def read_document(raw, mime):
    if not _READ_LOCK.acquire(blocking=False):
        raise DocumentReaderBusy("The app is reading another file. Try again in a moment.")
    try:
        text = _pdf_text(raw) if mime == "application/pdf" else _photo_text(raw)
    finally:
        _READ_LOCK.release()

    text = normalize("NFKC", text).replace("\x00", "").strip()
    if not any(letter.isalnum() for letter in text):
        raise DocumentReadError("No readable text was found. Try a clearer file or paste the document text.")
    return text[:MAX_TEXT_LENGTH]
