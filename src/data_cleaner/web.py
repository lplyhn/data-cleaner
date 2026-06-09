from __future__ import annotations

import os
import re
import tempfile
import uuid
import zipfile
from importlib.resources import files
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, request, send_file, send_from_directory

from .ai import ImageTextExtractor, NoopProofreader, OpenAIImageTextExtractor, OpenAIProofreader
from .config import get_ai_settings, mask_api_key, save_ai_settings
from .docx_tools import (
    FormatOptions,
    convert_docx_to_markdown,
    docx_source_text_with_images,
    docx_to_markdown,
    extract_docx_image_assets,
    extract_docx_text,
    extract_docx_image_texts,
    normalize_docx,
    proofread_docx,
    verify_docx_markdown,
)
from .pdf_tools import extract_pdf_text, process_pdf_to_markdown
from .ppt_tools import extract_pptx_text, process_pptx_to_markdown
from .markdown import markdown_to_plain_text
from .text import compare_texts

JOBS: dict[str, Path] = {}
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+")


def create_app() -> Flask:
    app = Flask(__name__)
    asset_root = files("data_cleaner").joinpath("web_assets")

    @app.get("/")
    def index():
        return send_file(asset_root.joinpath("index.html"))

    @app.get("/assets/<path:name>")
    def assets(name: str):
        return send_file(asset_root.joinpath(name))

    @app.get("/api/doctor")
    def doctor():
        settings = get_ai_settings()
        return jsonify(
            {
                "ok": True,
                "openai_key": bool(settings.api_key),
                "api_key_source": settings.api_key_source,
                "model": settings.model,
                "base_url": settings.base_url,
                "api_mode": settings.api_mode,
            }
        )

    @app.get("/api/settings")
    def get_settings():
        settings = get_ai_settings()
        return jsonify(
            {
                "ok": True,
                "model": settings.model,
                "base_url": settings.base_url,
                "api_mode": settings.api_mode,
                "api_key_configured": bool(settings.api_key),
                "api_key_source": settings.api_key_source,
                "masked_api_key": mask_api_key(settings.api_key),
            }
        )

    @app.post("/api/settings")
    def update_settings():
        payload = request.get_json(silent=True) or {}
        settings = save_ai_settings(
            model=payload.get("model"),
            api_key=payload.get("api_key"),
            base_url=payload.get("base_url"),
            api_mode=payload.get("api_mode"),
            clear_api_key=bool(payload.get("clear_api_key")),
        )
        return jsonify(
            {
                "ok": True,
                "model": settings.model,
                "base_url": settings.base_url,
                "api_mode": settings.api_mode,
                "api_key_configured": bool(settings.api_key),
                "api_key_source": settings.api_key_source,
                "masked_api_key": mask_api_key(settings.api_key),
            }
        )

    @app.post("/api/preview")
    def preview():
        uploaded = request.files.get("file")
        if uploaded is None:
            return jsonify({"ok": False, "error": "请选择一个 .docx、.pdf 或 .pptx 文件"}), 400

        original_name = _safe_filename(uploaded.filename or "document")
        suffix = Path(original_name).suffix.lower()
        if suffix not in {".docx", ".pdf", ".pptx"}:
            return jsonify({"ok": False, "error": "当前只支持预览 .docx、.pdf 和 .pptx"}), 400

        with tempfile.TemporaryDirectory(prefix="data-cleaner-preview-") as temp_dir:
            input_path = Path(temp_dir) / original_name
            uploaded.save(input_path)
            if suffix == ".docx":
                text = extract_docx_text(input_path)
                return jsonify({
                    "ok": True,
                    "input": original_name,
                    "type": "docx",
                    "text": text,
                    "columns_detected": None,
                })
            if suffix == ".pptx":
                extraction = extract_pptx_text(input_path)
                return jsonify({
                    "ok": True,
                    "input": original_name,
                    "type": "pptx",
                    "text": extraction.text,
                    "slides": extraction.slides,
                    "columns_detected": None,
                })
            extraction = extract_pdf_text(input_path)
            return jsonify({
                "ok": True,
                "input": original_name,
                "type": "pdf",
                "text": extraction.text,
                "columns_detected": extraction.columns_detected,
                "pages": extraction.pages,
            })

    @app.post("/api/process")
    def process():
        uploaded_files = request.files.getlist("files")
        if not uploaded_files:
            return jsonify({"ok": False, "error": "请选择至少一个 .docx、.pdf 或 .pptx 文件"}), 400

        options = _format_options(request.form)
        use_ai = request.form.get("ai") == "true"
        use_ocr = request.form.get("ocr") == "true"
        verify = request.form.get("verify", "true") == "true"
        ai_settings = get_ai_settings(
            model_override=request.form.get("model") or None,
            base_url_override=request.form.get("base_url") or None,
            api_mode_override=request.form.get("api_mode") or None,
        )
        proofreader = (
            OpenAIProofreader(
                api_key=ai_settings.api_key,
                model=ai_settings.model,
                base_url=ai_settings.base_url,
                api_mode=ai_settings.api_mode,
            )
            if use_ai
            else NoopProofreader()
        )
        image_text_extractor = (
            OpenAIImageTextExtractor(
                api_key=ai_settings.api_key,
                model=ai_settings.model,
                base_url=ai_settings.base_url,
            )
            if use_ocr
            else None
        )

        job_id = uuid.uuid4().hex
        job_dir = Path(tempfile.mkdtemp(prefix=f"data-cleaner-{job_id}-"))
        JOBS[job_id] = job_dir

        results: list[dict[str, Any]] = []
        for uploaded in uploaded_files:
            original_name = _safe_filename(uploaded.filename or "document.docx")
            suffix = Path(original_name).suffix.lower()
            if suffix not in {".docx", ".pdf", ".pptx"}:
                results.append({"input": original_name, "ok": False, "error": "当前只支持 .docx、.pdf 和 .pptx"})
                continue

            input_path = job_dir / "input" / original_name
            output_stem = job_dir / "output" / Path(original_name).stem
            input_path.parent.mkdir(parents=True, exist_ok=True)
            uploaded.save(input_path)

            try:
                if suffix == ".docx":
                    results.append(_process_docx(
                        input_path=input_path,
                        output_stem=output_stem,
                        options=options,
                        proofreader=proofreader,
                        image_text_extractor=image_text_extractor,
                        verify=verify,
                        job_id=job_id,
                        original_name=original_name,
                    ))
                elif suffix == ".pdf":
                    results.append(_process_pdf(
                        input_path=input_path,
                        output_stem=output_stem,
                        proofreader=proofreader,
                        image_text_extractor=image_text_extractor,
                        verify=verify,
                        job_id=job_id,
                        original_name=original_name,
                    ))
                else:
                    results.append(_process_pptx(
                        input_path=input_path,
                        output_stem=output_stem,
                        proofreader=proofreader,
                        image_text_extractor=image_text_extractor,
                        verify=verify,
                        job_id=job_id,
                        original_name=original_name,
                    ))
            except Exception as error:
                results.append({"input": original_name, "ok": False, "error": str(error)})

        archive_path = _build_archive(job_dir)
        return jsonify(
            {
                "ok": True,
                "job_id": job_id,
                "results": results,
                "archive": f"/download/{job_id}/{archive_path.name}",
            }
        )

    @app.get("/download/<job_id>/<path:name>")
    def download(job_id: str, name: str):
        job_dir = JOBS.get(job_id)
        if job_dir is None:
            return jsonify({"ok": False, "error": "任务不存在或已过期"}), 404
        return send_from_directory(job_dir / "output", name, as_attachment=True)

    return app


def _process_docx(
    input_path: Path,
    output_stem: Path,
    options: FormatOptions,
    proofreader,
    image_text_extractor: ImageTextExtractor | None,
    verify: bool,
    job_id: str,
    original_name: str,
) -> dict[str, Any]:
    normalized_path = output_stem.with_name(output_stem.name + ".cleaned.docx")
    proofread_path = output_stem.with_name(output_stem.name + ".proofread.docx")
    markdown_path = output_stem.with_suffix(".md")
    image_asset_dir = output_stem.parent / "assets"

    normalize_docx(input_path, normalized_path, options)
    changes = proofread_docx(normalized_path, proofread_path, proofreader)
    image_assets = extract_docx_image_assets(proofread_path, image_asset_dir, output_stem.name)
    image_texts: list[str] = []
    if image_text_extractor is not None:
        image_texts = extract_docx_image_texts(proofread_path, image_text_extractor)
        image_texts, image_changes = _proofread_image_texts(image_texts, proofreader)
        changes.extend(image_changes)

    if image_texts or image_assets:
        markdown = docx_to_markdown(proofread_path, image_texts=image_texts, image_assets=image_assets)
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_path.write_text(markdown, encoding="utf-8")
    else:
        convert_docx_to_markdown(proofread_path, markdown_path)

    verified = None
    verification_message = ""
    if verify:
        if image_texts:
            source_text = docx_source_text_with_images(proofread_path, image_texts)
            markdown_text = markdown_to_plain_text(markdown_path.read_text(encoding="utf-8"))
            verified, message = compare_texts(source_text, markdown_text)
            verification_message = message or "文本一致"
        else:
            verification = verify_docx_markdown(proofread_path, markdown_path)
            verified = verification.ok
            verification_message = verification.message
        if not verified:
            raise RuntimeError(verification_message)

    return {
        "input": original_name,
        "type": "docx",
        "ok": True,
        "changes": len(changes),
        "image_texts": len(image_texts),
        "images": len(image_assets),
        "verified": verified,
        "verification_message": verification_message,
        "downloads": {
            "markdown": f"/download/{job_id}/{markdown_path.name}",
            "docx": f"/download/{job_id}/{proofread_path.name}",
        },
    }


def _process_pdf(
    input_path: Path,
    output_stem: Path,
    proofreader,
    image_text_extractor: ImageTextExtractor | None,
    verify: bool,
    job_id: str,
    original_name: str,
) -> dict[str, Any]:
    markdown_path = output_stem.with_suffix(".md")
    image_asset_dir = output_stem.parent / "assets"
    result = process_pdf_to_markdown(
        input_path,
        markdown_path,
        proofreader,
        verify=verify,
        image_text_extractor=image_text_extractor,
        image_output_dir=image_asset_dir,
        image_filename_prefix=output_stem.name,
    )
    if result.verification_ok is False:
        raise RuntimeError(result.verification_message)

    return {
        "input": original_name,
        "type": "pdf",
        "ok": True,
        "changes": len(result.changes),
        "image_texts": len(result.extracted_text.split("图片文字 ")) - 1,
        "images": result.images,
        "verified": result.verification_ok,
        "verification_message": result.verification_message,
        "columns_detected": result.columns_detected,
        "downloads": {
            "markdown": f"/download/{job_id}/{markdown_path.name}",
        },
    }


def _process_pptx(
    input_path: Path,
    output_stem: Path,
    proofreader,
    image_text_extractor: ImageTextExtractor | None,
    verify: bool,
    job_id: str,
    original_name: str,
) -> dict[str, Any]:
    markdown_path = output_stem.with_suffix(".md")
    image_asset_dir = output_stem.parent / "assets"
    result = process_pptx_to_markdown(
        input_path,
        markdown_path,
        proofreader,
        verify=verify,
        image_text_extractor=image_text_extractor,
        image_output_dir=image_asset_dir,
        image_filename_prefix=output_stem.name,
    )
    if result.verification_ok is False:
        raise RuntimeError(result.verification_message)

    return {
        "input": original_name,
        "type": "pptx",
        "ok": True,
        "changes": len(result.changes),
        "image_texts": result.image_texts,
        "images": result.images,
        "verified": result.verification_ok,
        "verification_message": result.verification_message,
        "slides": result.slides,
        "downloads": {
            "markdown": f"/download/{job_id}/{markdown_path.name}",
        },
    }


def _proofread_image_texts(image_texts: list[str], proofreader) -> tuple[list[str], list[str]]:
    corrected: list[str] = []
    changes: list[str] = []
    for text in image_texts:
        result = proofreader.proofread(text)
        corrected.append(result.corrected_text)
        if result.corrected_text != text:
            changes.extend(result.changes or [f"{text} -> {result.corrected_text}"])
    return corrected, changes


def _format_options(form) -> FormatOptions:
    return FormatOptions(
        font_name=form.get("font", "宋体"),
        font_size_pt=_float(form.get("font_size"), 12),
        space_before_pt=_float(form.get("space_before"), 0),
        space_after_pt=_float(form.get("space_after"), 0),
        line_spacing=_float(form.get("line_spacing"), 1.5),
        character_spacing_twips=int(form.get("char_spacing") or 0),
        width=form.get("width", "half"),
    )


def _float(value: str | None, default: float) -> float:
    if value in (None, ""):
        return default
    return float(value)


def _safe_filename(name: str) -> str:
    cleaned = SAFE_NAME_RE.sub("_", Path(name).name).strip("._")
    return cleaned or "document.docx"


def _build_archive(job_dir: Path) -> Path:
    output_dir = job_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    archive_path = output_dir / "data-cleaner-results.zip"
    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in output_dir.rglob("*"):
            if path == archive_path or not path.is_file():
                continue
            archive.write(path, arcname=path.relative_to(output_dir).as_posix())
    return archive_path


def main() -> None:
    port = int(os.environ.get("DATA_CLEANER_PORT", "8765"))
    create_app().run(host="127.0.0.1", port=port, debug=False)


if __name__ == "__main__":
    main()
