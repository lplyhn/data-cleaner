from io import BytesIO
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from data_cleaner.ai import ImageTextExtractor, NoopProofreader
from data_cleaner.ppt_tools import extract_pptx_text, process_pptx_to_markdown


class FakeImageTextExtractor(ImageTextExtractor):
    def extract_text(self, image_bytes: bytes, mime_type: str = "image/png") -> str:
        return "PPT 图片文字"


def make_png_bytes() -> BytesIO:
    stream = BytesIO()
    Image.new("RGB", (80, 30), color="white").save(stream, format="PNG")
    stream.seek(0)
    return stream


def make_pptx(path: Path, with_image: bool = False) -> None:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    textbox = slide.shapes.add_textbox(Inches(0.6), Inches(0.5), Inches(6), Inches(1))
    textbox.text_frame.text = "标题"
    body = slide.shapes.add_textbox(Inches(0.6), Inches(1.2), Inches(6), Inches(1))
    body.text_frame.text = "正文内容"
    table_shape = slide.shapes.add_table(2, 2, Inches(0.6), Inches(2), Inches(4), Inches(1))
    table = table_shape.table
    table.cell(0, 0).text = "列1"
    table.cell(0, 1).text = "列2"
    table.cell(1, 0).text = "甲"
    table.cell(1, 1).text = "乙"
    if with_image:
        slide.shapes.add_picture(make_png_bytes(), Inches(0.6), Inches(3.3), width=Inches(1))
    presentation.save(path)


def test_extract_pptx_text_reads_slide_text_and_table(tmp_path: Path) -> None:
    source = tmp_path / "deck.pptx"
    make_pptx(source)

    result = extract_pptx_text(source)

    assert result.slides == 1
    assert "幻灯片 1" in result.text
    assert "正文内容" in result.text
    assert "甲\t乙" in result.text


def test_process_pptx_to_markdown_appends_image_text(tmp_path: Path) -> None:
    source = tmp_path / "deck.pptx"
    markdown = tmp_path / "deck.md"
    make_pptx(source, with_image=True)

    result = process_pptx_to_markdown(
        source,
        markdown,
        NoopProofreader(),
        verify=True,
        image_text_extractor=FakeImageTextExtractor(),
    )

    text = markdown.read_text(encoding="utf-8")
    assert result.verification_ok is True
    assert result.image_texts == 1
    assert "| --- | --- |" in text
    assert "图片文字 1" in text
    assert "PPT 图片文字" in text
