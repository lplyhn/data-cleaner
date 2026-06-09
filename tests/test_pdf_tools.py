from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

from data_cleaner.ai import ImageTextExtractor, NoopProofreader
from data_cleaner.pdf_tools import extract_pdf_text, process_pdf_to_markdown


def make_two_column_pdf(path: Path) -> None:
    pdf = canvas.Canvas(str(path), pagesize=letter)
    pdf.setFont("Helvetica", 10)
    left_lines = [
        "LEFT 01 alpha beta",
        "LEFT 02 gamma delta",
        "LEFT 03 epsilon zeta",
        "LEFT 04 eta theta",
    ]
    right_lines = [
        "RIGHT 01 one two",
        "RIGHT 02 three four",
        "RIGHT 03 five six",
        "RIGHT 04 seven eight",
    ]
    y = 730
    for line in left_lines:
        pdf.drawString(72, y, line)
        y -= 18
    y = 730
    for line in right_lines:
        pdf.drawString(330, y, line)
        y -= 18
    pdf.save()


def make_table_pdf(path: Path) -> None:
    document = SimpleDocTemplate(str(path), pagesize=letter)
    table = Table([["A", "B"], ["1", "2"]])
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 1, colors.black),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    document.build([table])


class FakeImageTextExtractor(ImageTextExtractor):
    def extract_text(self, image_bytes: bytes, mime_type: str = "image/png") -> str:
        return "PDF 图片文字"


def test_extract_pdf_text_reads_left_column_before_right_column(tmp_path: Path) -> None:
    pdf_path = tmp_path / "columns.pdf"
    make_two_column_pdf(pdf_path)

    result = extract_pdf_text(pdf_path)

    assert result.columns_detected == 2
    assert result.text.index("LEFT 04 eta theta") < result.text.index("RIGHT 01 one two")


def test_process_pdf_to_markdown_verifies_extracted_text(tmp_path: Path) -> None:
    pdf_path = tmp_path / "columns.pdf"
    markdown_path = tmp_path / "columns.md"
    make_two_column_pdf(pdf_path)

    result = process_pdf_to_markdown(pdf_path, markdown_path, NoopProofreader(), verify=True)

    assert result.verification_ok is True
    assert result.columns_detected == 2
    assert "LEFT 01 alpha beta" in markdown_path.read_text(encoding="utf-8")


def test_process_pdf_to_markdown_preserves_tables(tmp_path: Path) -> None:
    pdf_path = tmp_path / "table.pdf"
    markdown_path = tmp_path / "table.md"
    make_table_pdf(pdf_path)

    result = process_pdf_to_markdown(pdf_path, markdown_path, NoopProofreader(), verify=True)

    markdown = markdown_path.read_text(encoding="utf-8")
    assert result.verification_ok is True
    assert "| A | B |" in markdown
    assert "| --- | --- |" in markdown
    assert "| 1 | 2 |" in markdown


def test_process_pdf_to_markdown_appends_image_text(tmp_path: Path) -> None:
    pdf_path = tmp_path / "columns.pdf"
    markdown_path = tmp_path / "columns.md"
    make_two_column_pdf(pdf_path)

    result = process_pdf_to_markdown(
        pdf_path,
        markdown_path,
        NoopProofreader(),
        verify=True,
        image_text_extractor=FakeImageTextExtractor(),
    )

    markdown = markdown_path.read_text(encoding="utf-8")
    assert result.verification_ok is True
    assert "图片文字 1" in markdown
    assert "PDF 图片文字" in markdown
