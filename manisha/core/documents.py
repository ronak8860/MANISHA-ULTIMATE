"""Bounded PDF/DOCX reading and non-overwriting PDF/DOCX creation tools."""
from pathlib import Path
from xml.sax.saxutils import escape
from io import BytesIO
import zipfile

MAX_OCR_IMAGES = 20
MAX_OCR_IMAGE_BYTES = 10 * 1024 * 1024
MAX_OCR_PIXELS = 20_000_000

MAX_SOURCE_BYTES = 20 * 1024 * 1024
MAX_TEXT_CHARS = 50_000
MAX_DOCX_ARCHIVE_ENTRIES = 2_000
MAX_DOCX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024


class DocumentTools:
    """Read local office documents and create new reports without overwrites."""

    @staticmethod
    def _reject_symlink_components(path):
        """Reject symlinks in every existing path component before resolving."""
        candidate = Path(path).expanduser()
        if not candidate.is_absolute():
            candidate = Path.cwd() / candidate
        current = Path(candidate.anchor)
        for part in candidate.parts[1:]:
            current = current / part
            if current.is_symlink():
                raise ValueError("Document paths cannot contain a symbolic link.")

    @staticmethod
    def _source(path, suffix):
        DocumentTools._reject_symlink_components(path)
        source = Path(path).expanduser().resolve()
        if not source.is_file():
            raise FileNotFoundError("The selected document does not exist.")
        if source.suffix.casefold() != suffix:
            raise ValueError(f"Only {suffix} documents are supported by this operation.")
        if source.stat().st_size > MAX_SOURCE_BYTES:
            raise ValueError("The selected document exceeds the 20 MB safety limit.")
        return source

    @staticmethod
    def _output_path(path, suffix):
        DocumentTools._reject_symlink_components(path)
        target = Path(path).expanduser().resolve()
        if target.suffix.casefold() != suffix:
            raise ValueError(f"The output filename must end in {suffix}.")
        if not target.parent.is_dir():
            raise ValueError("The destination folder must already exist.")
        return target

    @staticmethod
    def _validate_docx_archive(source):
        """Reject oversized, encrypted, malformed or path-traversal DOCX packages."""
        try:
            with zipfile.ZipFile(source) as archive:
                entries = archive.infolist()
                if len(entries) > MAX_DOCX_ARCHIVE_ENTRIES:
                    raise ValueError("The Word document contains too many files.")
                expanded = 0
                for entry in entries:
                    name = entry.filename.replace(chr(92), "/")
                    parts = name.split("/")
                    if name.startswith("/") or ".." in parts or (parts and ":" in parts[0]):
                        raise ValueError("The Word document contains an unsafe archive path.")
                    if entry.flag_bits & 0x1:
                        raise ValueError("Encrypted Word documents are not supported.")
                    expanded += entry.file_size
                    if expanded > MAX_DOCX_UNCOMPRESSED_BYTES:
                        raise ValueError("The Word document exceeds the uncompressed archive safety limit.")
        except zipfile.BadZipFile as exc:
            raise ValueError("The Word document archive is invalid or damaged.") from exc

    @staticmethod
    def _text_limit(max_chars):
        if isinstance(max_chars, bool) or not isinstance(max_chars, int):
            raise ValueError("Text limit must be an integer.")
        if not 1 <= max_chars <= MAX_TEXT_CHARS:
            raise ValueError(f"Text limit must be between 1 and {MAX_TEXT_CHARS} characters.")
        return max_chars

    @staticmethod
    def read_pdf(path, max_pages=20, max_chars=MAX_TEXT_CHARS, *, ocr=False, ocr_language="eng"):
        """Extract bounded PDF text; optionally OCR embedded scan images with Tesseract."""
        if isinstance(max_pages, bool) or not isinstance(max_pages, int) or not 1 <= max_pages <= 100:
            raise ValueError("PDF page limit must be between 1 and 100.")
        max_chars = DocumentTools._text_limit(max_chars)
        if not isinstance(ocr, bool):
            raise ValueError("OCR option must be true or false.")
        if ocr_language not in {"eng", "hin", "eng+hin"}:
            raise ValueError("OCR language must be eng, hin or eng+hin.")
        source = DocumentTools._source(path, ".pdf")
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(source), strict=False)
            if reader.is_encrypted:
                raise ValueError("Encrypted PDFs are not supported.")
            page_count = len(reader.pages)
            selected = min(page_count, max_pages)
            sections = []
            total = 0
            ocr_images_used = 0
            ocr_performed = False
            ocr_status = "not_requested" if not ocr else "not_needed"
            for index in range(selected):
                page = reader.pages[index]
                page_text = page.extract_text() or ""
                if ocr and not page_text.strip() and total < max_chars and ocr_images_used < MAX_OCR_IMAGES:
                    try:
                        import pytesseract
                        from PIL import Image, ImageOps
                        for embedded in page.images:
                            if ocr_images_used >= MAX_OCR_IMAGES:
                                break
                            image_bytes = embedded.data
                            if not image_bytes or len(image_bytes) > MAX_OCR_IMAGE_BYTES:
                                continue
                            with Image.open(BytesIO(image_bytes)) as opened:
                                if opened.width * opened.height > MAX_OCR_PIXELS:
                                    scale = (MAX_OCR_PIXELS / (opened.width * opened.height)) ** 0.5
                                    opened = opened.resize((max(1, int(opened.width * scale)), max(1, int(opened.height * scale))))
                                image = ImageOps.exif_transpose(opened).convert("RGB")
                                recognized = pytesseract.image_to_string(image, lang=ocr_language)
                            ocr_images_used += 1
                            ocr_performed = True
                            if recognized and recognized.strip():
                                page_text += recognized
                                ocr_status = "completed"
                                break
                        if not page_text.strip() and ocr_status != "completed":
                            ocr_status = "no_text_found"
                    except ImportError:
                        ocr_status = "unavailable"
                    except Exception as exc:
                        error_name = exc.__class__.__name__
                        error_text = str(exc).casefold()
                        if error_name == "TesseractNotFoundError":
                            ocr_status = "engine_unavailable"
                        elif "traineddata" in error_text or "error opening data file" in error_text:
                            ocr_status = "language_data_unavailable"
                        else:
                            ocr_status = "failed"
                remaining = max_chars - total
                if remaining <= 0:
                    break
                page_text = page_text[:remaining]
                sections.append({"page": index + 1, "text": page_text})
                total += len(page_text)
            has_extractable_text = any(item["text"].strip() for item in sections)
            return {
                "file_name": source.name,
                "page_count": page_count,
                "pages_read": len(sections),
                "truncated": page_count > selected or total >= max_chars,
                "ocr_required": bool(sections) and not has_extractable_text,
                "ocr_performed": ocr_performed,
                "ocr_status": ocr_status,
                "pages": sections,
            }
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("The PDF could not be read. It may be damaged or unsupported.") from exc

    @staticmethod
    def read_docx(path, max_chars=MAX_TEXT_CHARS):
        """Extract paragraphs and table text from a bounded-size DOCX file."""
        source = DocumentTools._source(path, ".docx")
        max_chars = DocumentTools._text_limit(max_chars)
        DocumentTools._validate_docx_archive(source)
        try:
            from docx import Document
            document = Document(str(source))
            blocks = []
            total = 0
            for paragraph in document.paragraphs:
                value = paragraph.text.strip()
                if value:
                    remaining = max_chars - total
                    if remaining <= 0:
                        break
                    value = value[:remaining]
                    blocks.append({"type": "paragraph", "text": value})
                    total += len(value)
            if total < max_chars:
                for table_index, table in enumerate(document.tables, start=1):
                    for row in table.rows:
                        value = " | ".join(cell.text.strip() for cell in row.cells)
                        if not value.strip():
                            continue
                        remaining = max_chars - total
                        if remaining <= 0:
                            break
                        value = value[:remaining]
                        blocks.append({"type": "table_row", "table": table_index, "text": value})
                        total += len(value)
                    if total >= max_chars:
                        break
            return {
                "file_name": source.name, "blocks": blocks,
                "characters_read": total, "truncated": total >= max_chars,
            }
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("The Word document could not be read or is damaged.") from exc

    @staticmethod
    def create_pdf(destination, title, paragraphs):
        """Create a simple searchable PDF report at a new exact path."""
        target = DocumentTools._output_path(destination, ".pdf")
        if not isinstance(title, str) or len(title) > 300:
            raise ValueError("Document title must be text of at most 300 characters.")
        if not isinstance(paragraphs, list) or len(paragraphs) > 200:
            raise ValueError("Document content must be a list of at most 200 paragraphs.")
        if any(not isinstance(item, str) for item in paragraphs):
            raise ValueError("Every document paragraph must be text.")
        if sum(len(item) for item in paragraphs) + len(title) > MAX_TEXT_CHARS:
            raise ValueError("Document content exceeds the 50,000 character safety limit.")
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        created = False
        try:
            with target.open("xb") as output:
                created = True
                pdf = SimpleDocTemplate(output, pagesize=A4, title=title[:300])
                styles = getSampleStyleSheet()
                story = []
                if title.strip():
                    story.append(Paragraph(escape(title.strip()), styles["Title"]))
                    story.append(Spacer(1, 12))
                for item in paragraphs:
                    story.append(Paragraph(escape(item).replace("\n", "<br/>"), styles["BodyText"]))
                    story.append(Spacer(1, 6))
                pdf.build(story)
        except Exception:
            if created:
                try:
                    target.unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        return {"path": str(target), "size_bytes": target.stat().st_size}

    @staticmethod
    def create_docx(destination, title, paragraphs):
        """Create a new DOCX at an exact destination; never overwrite an existing file."""
        target = DocumentTools._output_path(destination, ".docx")
        if not isinstance(title, str) or len(title) > 300:
            raise ValueError("Document title must be text of at most 300 characters.")
        if not isinstance(paragraphs, list) or len(paragraphs) > 200:
            raise ValueError("Document content must be a list of at most 200 paragraphs.")
        if any(not isinstance(item, str) for item in paragraphs):
            raise ValueError("Every document paragraph must be text.")
        if sum(len(item) for item in paragraphs) > MAX_TEXT_CHARS:
            raise ValueError("Document content exceeds the 50,000 character safety limit.")
        from docx import Document
        document = Document()
        if title.strip():
            document.add_heading(title.strip(), level=1)
        for paragraph in paragraphs:
            document.add_paragraph(paragraph)
        created = False
        try:
            with target.open("xb") as output:
                created = True
                document.save(output)
        except Exception:
            if created:
                try:
                    target.unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        return {"path": str(target), "size_bytes": target.stat().st_size}
