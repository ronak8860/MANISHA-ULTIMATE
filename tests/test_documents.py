import pytest
from docx import Document
from reportlab.pdfgen import canvas
from PIL import Image
from pypdf import PdfReader

from manisha.core.documents import DocumentTools
from manisha.core.document_tools import register_document_tools
from manisha.core.tool_registry import ToolRegistry


def _make_pdf(path, lines):
    pdf = canvas.Canvas(str(path))
    y = 780
    for line in lines:
        pdf.drawString(40, y, line)
        y -= 20
    pdf.save()


def test_read_pdf_extracts_text_and_reports_page_bounds(tmp_path):
    source = tmp_path / "report.pdf"
    _make_pdf(source, ["Warehouse report", "Orders packed: 120"])
    result = DocumentTools.read_pdf(source, max_pages=1)
    assert result["file_name"] == "report.pdf"
    assert result["page_count"] == 1
    assert result["pages_read"] == 1
    assert "Warehouse report" in result["pages"][0]["text"]
    assert result["ocr_required"] is False


def test_read_pdf_marks_image_only_scans_as_needing_ocr(tmp_path):
    source = tmp_path / "scan.pdf"
    image_path = tmp_path / "scan.png"
    Image.new("RGB", (40, 40), "white").save(image_path)
    pdf = canvas.Canvas(str(source))
    pdf.drawImage(str(image_path), 40, 700, width=40, height=40)
    pdf.save()
    result = DocumentTools.read_pdf(source)
    assert result["ocr_required"] is True
    assert result["pages"][0]["text"] == ""


def test_create_pdf_writes_new_report_without_overwriting(tmp_path):
    destination = tmp_path / "MANISHA_Report.pdf"
    result = DocumentTools.create_pdf(
        destination, "Warehouse Report", ["Orders packed: 120", "Pending: 8"]
    )
    assert result["path"] == str(destination.resolve())
    reader = PdfReader(str(destination))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Warehouse Report" in text
    assert "Orders packed: 120" in text
    with pytest.raises(FileExistsError):
        DocumentTools.create_pdf(destination, "Changed", ["Do not overwrite"])


def test_read_docx_extracts_paragraphs_and_table_rows(tmp_path):
    source = tmp_path / "report.docx"
    document = Document()
    document.add_paragraph("Daily warehouse report")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "SKU"
    table.cell(0, 1).text = "Quantity"
    document.save(source)
    result = DocumentTools.read_docx(source)
    assert result["blocks"][0] == {"type": "paragraph", "text": "Daily warehouse report"}
    assert any(item["type"] == "table_row" and item["text"] == "SKU | Quantity" for item in result["blocks"])


def test_create_docx_writes_content_without_overwriting(tmp_path):
    destination = tmp_path / "MANISHA_Report.docx"
    result = DocumentTools.create_docx(destination, "Warehouse Report", ["Orders packed: 120", "Pending: 8"])
    assert result["path"] == str(destination.resolve())
    reopened = Document(destination)
    assert reopened.paragraphs[0].text == "Warehouse Report"
    assert reopened.paragraphs[1].text == "Orders packed: 120"
    with pytest.raises(FileExistsError):
        DocumentTools.create_docx(destination, "Changed", ["Do not overwrite"])


def test_document_tools_enforce_size_extension_and_content_limits(tmp_path):
    wrong_type = tmp_path / "notes.txt"
    wrong_type.write_text("not a pdf", encoding="utf-8")
    with pytest.raises(ValueError, match="Only .pdf"):
        DocumentTools.read_pdf(wrong_type)
    with pytest.raises(ValueError, match="page limit"):
        DocumentTools.read_pdf(tmp_path / "missing.pdf", max_pages=0)
    with pytest.raises(ValueError, match="50,000"):
        DocumentTools.create_docx(tmp_path / "too_large.docx", "Title", ["x" * 50_001])
    with pytest.raises(ValueError, match="50,000"):
        DocumentTools.create_pdf(tmp_path / "too_large.pdf", "Title", ["x" * 50_001])


def test_document_tools_require_exact_user_supplied_paths(tmp_path):
    source = tmp_path / "private.docx"
    document = Document()
    document.add_paragraph("User supplied document")
    document.save(source)
    registry = ToolRegistry()
    register_document_tools(registry, user_request=f"Read this file: {source}")
    result = registry.call("documents.read_docx", {"path": str(source)}, autonomy_level=1)
    assert result["status"] == "success"
    restricted = ToolRegistry()
    register_document_tools(restricted, user_request="Read my document")
    with pytest.raises(ValueError, match="exactly in the user's request"):
        restricted.call("documents.read_docx", {"path": str(source)}, autonomy_level=1)


def test_read_pdf_runs_local_ocr_for_embedded_scan_images(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace

    source = tmp_path / "ocr_scan.pdf"
    image_path = tmp_path / "ocr_scan.png"
    Image.new("RGB", (60, 60), "white").save(image_path)
    pdf = canvas.Canvas(str(source))
    pdf.drawImage(str(image_path), 40, 700, width=60, height=60)
    pdf.save()
    monkeypatch.setitem(sys.modules, "pytesseract", SimpleNamespace(
        image_to_string=lambda image, lang: "Invoice total: 450"
    ))

    result = DocumentTools.read_pdf(source, ocr=True, ocr_language="eng")

    assert result["ocr_performed"] is True
    assert result["ocr_status"] == "completed"
    assert result["ocr_required"] is False
    assert "Invoice total: 450" in result["pages"][0]["text"]


def test_read_pdf_reports_missing_local_ocr_engine_without_crashing(tmp_path, monkeypatch):
    import sys

    source = tmp_path / "ocr_unavailable.pdf"
    image_path = tmp_path / "ocr_unavailable.png"
    Image.new("RGB", (40, 40), "white").save(image_path)
    pdf = canvas.Canvas(str(source))
    pdf.drawImage(str(image_path), 40, 700, width=40, height=40)
    pdf.save()
    monkeypatch.setitem(sys.modules, "pytesseract", None)

    result = DocumentTools.read_pdf(source, ocr=True)

    assert result["ocr_status"] == "unavailable"
    assert result["ocr_required"] is True
    assert result["ocr_performed"] is False


def test_read_pdf_rejects_unsupported_ocr_language(tmp_path):
    source = tmp_path / "language.pdf"
    _make_pdf(source, ["Text"])
    with pytest.raises(ValueError, match="OCR language"):
        DocumentTools.read_pdf(source, ocr=True, ocr_language="fra")


def _make_symlink_or_skip(link, target):
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links are unavailable in this environment.")


def test_document_readers_reject_symlink_sources(tmp_path):
    pdf_target = tmp_path / "real.pdf"
    _make_pdf(pdf_target, ["private"])
    pdf_link = tmp_path / "linked.pdf"
    _make_symlink_or_skip(pdf_link, pdf_target)
    with pytest.raises(ValueError, match="symbolic link"):
        DocumentTools.read_pdf(pdf_link)

    docx_target = tmp_path / "real.docx"
    Document().save(docx_target)
    docx_link = tmp_path / "linked.docx"
    _make_symlink_or_skip(docx_link, docx_target)
    with pytest.raises(ValueError, match="symbolic link"):
        DocumentTools.read_docx(docx_link)


@pytest.mark.parametrize("creator,suffix", [
    (DocumentTools.create_pdf, ".pdf"),
    (DocumentTools.create_docx, ".docx"),
])
def test_document_creators_reject_symlink_destinations(tmp_path, creator, suffix):
    real_target = tmp_path / ("real" + suffix)
    link = tmp_path / ("linked" + suffix)
    _make_symlink_or_skip(link, real_target)
    with pytest.raises(ValueError, match="symbolic link"):
        creator(link, "Title", ["Content"])
    assert not real_target.exists()


def test_read_docx_rejects_excessive_uncompressed_archive_size(tmp_path, monkeypatch):
    import zipfile
    import manisha.core.documents as documents_module

    source = tmp_path / "expanded.docx"
    with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "x" * 4096)
    monkeypatch.setattr(documents_module, "MAX_DOCX_UNCOMPRESSED_BYTES", 1024)
    with pytest.raises(ValueError, match="uncompressed"):
        DocumentTools.read_docx(source)


def test_read_docx_rejects_too_many_archive_entries(tmp_path, monkeypatch):
    import zipfile
    import manisha.core.documents as documents_module

    source = tmp_path / "many_entries.docx"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("word/document.xml", "<document/>")
        archive.writestr("word/styles.xml", "<styles/>")
    monkeypatch.setattr(documents_module, "MAX_DOCX_ARCHIVE_ENTRIES", 1)
    with pytest.raises(ValueError, match="too many files"):
        DocumentTools.read_docx(source)


def test_read_pdf_reports_missing_tesseract_binary(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace

    source = tmp_path / "engine_missing.pdf"
    image_path = tmp_path / "engine_missing.png"
    Image.new("RGB", (40, 40), "white").save(image_path)
    pdf = canvas.Canvas(str(source))
    pdf.drawImage(str(image_path), 40, 700, width=40, height=40)
    pdf.save()

    class TesseractNotFoundError(RuntimeError):
        pass

    fake = SimpleNamespace(
        image_to_string=lambda image, lang: (_ for _ in ()).throw(TesseractNotFoundError("binary missing")),
        TesseractNotFoundError=TesseractNotFoundError,
    )
    monkeypatch.setitem(sys.modules, "pytesseract", fake)
    result = DocumentTools.read_pdf(source, ocr=True)
    assert result["ocr_status"] == "engine_unavailable"
    assert result["ocr_required"] is True


def test_read_pdf_reports_missing_hindi_language_data(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace

    source = tmp_path / "hindi_data_missing.pdf"
    image_path = tmp_path / "hindi_data_missing.png"
    Image.new("RGB", (40, 40), "white").save(image_path)
    pdf = canvas.Canvas(str(source))
    pdf.drawImage(str(image_path), 40, 700, width=40, height=40)
    pdf.save()
    fake = SimpleNamespace(
        image_to_string=lambda image, lang: (_ for _ in ()).throw(
            RuntimeError("Error opening data file /tessdata/hin.traineddata")
        )
    )
    monkeypatch.setitem(sys.modules, "pytesseract", fake)
    result = DocumentTools.read_pdf(source, ocr=True, ocr_language="hin")
    assert result["ocr_status"] == "language_data_unavailable"
