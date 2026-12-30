import pytest
from docx import Document
from reportlab.pdfgen import canvas

from manisha.core.documents import DocumentTools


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


def test_read_docx_extracts_paragraphs_and_table_rows(tmp_path):
    source = tmp_path / "report.docx"
    document = Document()
    document.add_paragraph("Daily warehouse report")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "SKU"
    table.cell(0, 1).text = "Quantity"
    document.save(source)

    result = DocumentTools.read_docx(source)

    assert result["blocks"][0] == {
        "type": "paragraph", "text": "Daily warehouse report",
    }
    assert any(
        item["type"] == "table_row" and item["text"] == "SKU | Quantity"
        for item in result["blocks"]
    )


def test_create_docx_writes_content_without_overwriting(tmp_path):
    destination = tmp_path / "MANISHA_Report.docx"

    result = DocumentTools.create_docx(
        destination, "Warehouse Report", ["Orders packed: 120", "Pending: 8"],
    )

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
        DocumentTools.create_docx(
            tmp_path / "too_large.docx", "Title", ["x" * 50_001],
        )
