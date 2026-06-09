from __future__ import annotations

import io
import zipfile

from docx import Document
from PIL import Image
from pptx import Presentation
from pptx.util import Inches
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from data_cleaner.ai import ImageTextExtractor
from data_cleaner.web import create_app


def make_docx_bytes() -> bytes:
    stream = io.BytesIO()
    document = Document()
    document.add_heading("标题", level=1)
    document.add_paragraph("ＡＢＣ　测试")
    document.save(stream)
    stream.seek(0)
    return stream.read()


def make_docx_with_image_bytes() -> bytes:
    image_stream = io.BytesIO()
    Image.new("RGB", (80, 30), color="white").save(image_stream, format="PNG")
    image_stream.seek(0)

    stream = io.BytesIO()
    document = Document()
    document.add_paragraph("正文")
    document.add_picture(image_stream)
    document.save(stream)
    stream.seek(0)
    return stream.read()


def make_pdf_bytes() -> bytes:
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream, pagesize=letter)
    pdf.setFont("Helvetica", 10)
    for index, line in enumerate(["LEFT 01 alpha beta", "LEFT 02 gamma delta", "LEFT 03 eta theta"]):
        pdf.drawString(72, 730 - index * 18, line)
    for index, line in enumerate(["RIGHT 01 one two", "RIGHT 02 three four", "RIGHT 03 five six"]):
        pdf.drawString(330, 730 - index * 18, line)
    pdf.save()
    stream.seek(0)
    return stream.read()


def make_pptx_bytes(with_image: bool = False) -> bytes:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    textbox = slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(6), Inches(1))
    textbox.text_frame.text = "PPT 标题"
    body = slide.shapes.add_textbox(Inches(0.5), Inches(1.2), Inches(6), Inches(1))
    body.text_frame.text = "PPT 正文"
    if with_image:
        image_stream = io.BytesIO()
        Image.new("RGB", (80, 30), color="white").save(image_stream, format="PNG")
        image_stream.seek(0)
        slide.shapes.add_picture(image_stream, Inches(0.5), Inches(2), width=Inches(1))
    stream = io.BytesIO()
    presentation.save(stream)
    stream.seek(0)
    return stream.read()


class FakeOpenAIImageTextExtractor(ImageTextExtractor):
    def __init__(self, *args, **kwargs) -> None:
        pass

    def extract_text(self, image_bytes: bytes, mime_type: str = "image/png") -> str:
        return "网站图片文字"


def test_web_process_upload_returns_downloads() -> None:
    app = create_app()
    app.testing = True

    with app.test_client() as client:
        response = client.post(
            "/api/process",
            data={
                "files": (io.BytesIO(make_docx_bytes()), "demo.docx"),
                "verify": "true",
            },
            content_type="multipart/form-data",
        )

        assert response.status_code == 200
        payload = response.get_json()
        assert payload["ok"] is True
        assert payload["results"][0]["ok"] is True
        assert payload["results"][0]["verified"] is True
        assert payload["results"][0]["downloads"]["markdown"].endswith(".md")
        assert payload["archive"].endswith(".zip")


def test_web_process_pdf_upload_returns_markdown_download() -> None:
    app = create_app()
    app.testing = True

    with app.test_client() as client:
        response = client.post(
            "/api/process",
            data={
                "files": (io.BytesIO(make_pdf_bytes()), "columns.pdf"),
                "verify": "true",
            },
            content_type="multipart/form-data",
        )

        assert response.status_code == 200
        payload = response.get_json()
        result = payload["results"][0]
        assert result["ok"] is True
        assert result["type"] == "pdf"
        assert result["verified"] is True
        assert result["columns_detected"] == 2
        assert result["downloads"]["markdown"].endswith(".md")
        assert "docx" not in result["downloads"]


def test_web_process_docx_with_ocr_counts_image_text(monkeypatch) -> None:
    monkeypatch.setattr("data_cleaner.web.OpenAIImageTextExtractor", FakeOpenAIImageTextExtractor)
    app = create_app()
    app.testing = True

    with app.test_client() as client:
        response = client.post(
            "/api/process",
            data={
                "files": (io.BytesIO(make_docx_with_image_bytes()), "image.docx"),
                "verify": "true",
                "ocr": "true",
            },
            content_type="multipart/form-data",
        )

        assert response.status_code == 200
        payload = response.get_json()
        result = payload["results"][0]
        assert result["ok"] is True
        assert result["image_texts"] == 1
        assert result["verified"] is True


def test_web_process_docx_without_ocr_preserves_original_image() -> None:
    app = create_app()
    app.testing = True

    with app.test_client() as client:
        response = client.post(
            "/api/process",
            data={
                "files": (io.BytesIO(make_docx_with_image_bytes()), "image.docx"),
                "verify": "true",
            },
            content_type="multipart/form-data",
        )

        assert response.status_code == 200
        payload = response.get_json()
        result = payload["results"][0]
        assert result["ok"] is True
        assert result["image_texts"] == 0
        assert result["images"] == 1
        markdown = client.get(result["downloads"]["markdown"]).data.decode("utf-8")
        assert "![原图 1](assets/" in markdown
        archive_response = client.get(payload["archive"])
        with zipfile.ZipFile(io.BytesIO(archive_response.data)) as archive:
            assert any(name.startswith("assets/") and name.endswith(".png") for name in archive.namelist())


def test_web_process_pptx_with_ocr_counts_image_text(monkeypatch) -> None:
    monkeypatch.setattr("data_cleaner.web.OpenAIImageTextExtractor", FakeOpenAIImageTextExtractor)
    app = create_app()
    app.testing = True

    with app.test_client() as client:
        response = client.post(
            "/api/process",
            data={
                "files": (io.BytesIO(make_pptx_bytes(with_image=True)), "deck.pptx"),
                "verify": "true",
                "ocr": "true",
            },
            content_type="multipart/form-data",
        )

        assert response.status_code == 200
        payload = response.get_json()
        result = payload["results"][0]
        assert result["ok"] is True
        assert result["type"] == "pptx"
        assert result["slides"] == 1
        assert result["image_texts"] == 1
        assert result["verified"] is True


def test_web_process_pptx_without_ocr_preserves_original_image() -> None:
    app = create_app()
    app.testing = True

    with app.test_client() as client:
        response = client.post(
            "/api/process",
            data={
                "files": (io.BytesIO(make_pptx_bytes(with_image=True)), "deck.pptx"),
                "verify": "true",
            },
            content_type="multipart/form-data",
        )

        assert response.status_code == 200
        payload = response.get_json()
        result = payload["results"][0]
        assert result["ok"] is True
        assert result["image_texts"] == 0
        assert result["images"] == 1
        markdown = client.get(result["downloads"]["markdown"]).data.decode("utf-8")
        assert "![原图 1](assets/" in markdown


def test_web_preview_docx_returns_original_text() -> None:
    app = create_app()
    app.testing = True

    with app.test_client() as client:
        response = client.post(
            "/api/preview",
            data={
                "file": (io.BytesIO(make_docx_bytes()), "demo.docx"),
            },
            content_type="multipart/form-data",
        )

        assert response.status_code == 200
        payload = response.get_json()
        assert payload["ok"] is True
        assert payload["type"] == "docx"
        assert "ＡＢＣ　测试" in payload["text"]


def test_web_preview_pdf_returns_columns() -> None:
    app = create_app()
    app.testing = True

    with app.test_client() as client:
        response = client.post(
            "/api/preview",
            data={
                "file": (io.BytesIO(make_pdf_bytes()), "columns.pdf"),
            },
            content_type="multipart/form-data",
        )

        assert response.status_code == 200
        payload = response.get_json()
        assert payload["ok"] is True
        assert payload["type"] == "pdf"
        assert payload["pages"] == 1
        assert payload["columns_detected"] == 2
        assert "LEFT 01 alpha beta" in payload["text"]


def test_web_preview_pptx_returns_slide_text() -> None:
    app = create_app()
    app.testing = True

    with app.test_client() as client:
        response = client.post(
            "/api/preview",
            data={
                "file": (io.BytesIO(make_pptx_bytes()), "deck.pptx"),
            },
            content_type="multipart/form-data",
        )

        assert response.status_code == 200
        payload = response.get_json()
        assert payload["ok"] is True
        assert payload["type"] == "pptx"
        assert payload["slides"] == 1
        assert "PPT 正文" in payload["text"]


def test_web_rejects_missing_files() -> None:
    app = create_app()
    app.testing = True

    with app.test_client() as client:
        response = client.post("/api/process", data={})

        assert response.status_code == 400
        assert response.get_json()["ok"] is False


def test_web_settings_can_save_model_and_api_key(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DATA_CLEANER_CONFIG_PATH", str(tmp_path / "config.json"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("DATA_CLEANER_MODEL", raising=False)
    app = create_app()
    app.testing = True

    with app.test_client() as client:
        response = client.post(
            "/api/settings",
            json={
                "model": "gpt-test-model",
                "base_url": "https://example.test/v1/",
                "api_mode": "chat_completions",
                "api_key": "sk-test-1234567890",
            },
        )

        assert response.status_code == 200
        payload = response.get_json()
        assert payload["ok"] is True
        assert payload["model"] == "gpt-test-model"
        assert payload["base_url"] == "https://example.test/v1"
        assert payload["api_mode"] == "chat_completions"
        assert payload["api_key_configured"] is True
        assert payload["api_key_source"] == "config"
        assert payload["masked_api_key"] == "sk-t...7890"

        saved = client.get("/api/settings").get_json()
        assert saved["model"] == "gpt-test-model"
        assert saved["base_url"] == "https://example.test/v1"
        assert saved["api_mode"] == "chat_completions"
        assert saved["api_key_configured"] is True
