from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .ai import NoopProofreader, OpenAIProofreader
from .docx_tools import (
    FormatOptions,
    convert_docx_to_markdown,
    normalize_docx,
    proofread_docx,
    verify_docx_markdown,
)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = args.func(args)
    except Exception as error:
        if args.json:
            print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        else:
            print(f"错误：{error}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"ok": True, **result}, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="data-cleaner", description="数据清洗机 Word 工具")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor = subparsers.add_parser("doctor", help="检查运行环境")
    doctor.set_defaults(func=cmd_doctor)

    normalize = subparsers.add_parser("normalize", help="统一 Word 格式")
    normalize.add_argument("input", type=Path)
    normalize.add_argument("-o", "--output", type=Path, required=True)
    add_format_args(normalize)
    normalize.set_defaults(func=cmd_normalize)

    proofread = subparsers.add_parser("proofread", help="AI 校对 Word 文本")
    proofread.add_argument("input", type=Path)
    proofread.add_argument("-o", "--output", type=Path, required=True)
    proofread.add_argument("--model", default=None)
    proofread.add_argument("--noop", action="store_true", help="不调用 AI，仅复制文本结构")
    proofread.set_defaults(func=cmd_proofread)

    convert = subparsers.add_parser("convert", help="Word 转 Markdown")
    convert.add_argument("input", type=Path)
    convert.add_argument("-o", "--output", type=Path, required=True)
    convert.add_argument("--verify", action="store_true")
    convert.set_defaults(func=cmd_convert)

    batch = subparsers.add_parser("batch", help="批量统一格式、校对、转换")
    batch.add_argument("input_dir", type=Path)
    batch.add_argument("-o", "--output-dir", type=Path, required=True)
    batch.add_argument("--ai", action="store_true", help="启用 AI 校对")
    batch.add_argument("--verify", action="store_true")
    batch.add_argument("--model", default=None)
    add_format_args(batch)
    batch.set_defaults(func=cmd_batch)

    verify = subparsers.add_parser("verify", help="校验 Word 与 Markdown 文本一致")
    verify.add_argument("docx", type=Path)
    verify.add_argument("markdown", type=Path)
    verify.set_defaults(func=cmd_verify)

    serve = subparsers.add_parser("serve", help="启动本地网站")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.set_defaults(func=cmd_serve)

    return parser


def add_format_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--font", default="宋体")
    parser.add_argument("--font-size", type=float, default=12)
    parser.add_argument("--space-before", type=float, default=0)
    parser.add_argument("--space-after", type=float, default=0)
    parser.add_argument("--line-spacing", type=float, default=1.5)
    parser.add_argument("--char-spacing", type=int, default=0, help="字间距，单位 twips")
    parser.add_argument("--width", choices=["half", "keep"], default="half", help="半角/全角处理")


def cmd_doctor(args: argparse.Namespace) -> dict:
    result = {
        "version": __version__,
        "python": sys.version.split()[0],
        "openai_key": bool(os.environ.get("OPENAI_API_KEY")),
        "model": os.environ.get("DATA_CLEANER_MODEL", "gpt-4o-mini"),
        "docx_supported": True,
    }
    if not args.json:
        print(f"数据清洗机 {result['version']}")
        print(f"Python: {result['python']}")
        print(f"OpenAI Key: {'已配置' if result['openai_key'] else '未配置'}")
        print("Word: 支持 .docx")
    return result


def cmd_normalize(args: argparse.Namespace) -> dict:
    output = normalize_docx(args.input, args.output, _format_options(args))
    if not args.json:
        print(f"已统一格式：{output}")
    return {"output": str(output)}


def cmd_proofread(args: argparse.Namespace) -> dict:
    proofreader = NoopProofreader() if args.noop else OpenAIProofreader(model=args.model)
    changes = proofread_docx(args.input, args.output, proofreader)
    if not args.json:
        print(f"已校对：{args.output}")
        print(f"修改数：{len(changes)}")
    return {"output": str(args.output), "changes": changes}


def cmd_convert(args: argparse.Namespace) -> dict:
    output = convert_docx_to_markdown(args.input, args.output)
    result = {"output": str(output)}
    if args.verify:
        verification = verify_docx_markdown(args.input, output)
        result["verified"] = verification.ok
        result["verification_message"] = verification.message
        if not verification.ok:
            raise RuntimeError(verification.message)
    if not args.json:
        print(f"已转换：{output}")
        if args.verify:
            print("文本校验：一致")
    return result


def cmd_batch(args: argparse.Namespace) -> dict:
    inputs = sorted(args.input_dir.rglob("*.docx"))
    if not inputs:
        raise RuntimeError("没有找到 .docx 文件")

    proofreader = OpenAIProofreader(model=args.model) if args.ai else NoopProofreader()
    outputs: list[dict[str, object]] = []
    for input_path in inputs:
        relative = input_path.relative_to(args.input_dir)
        stem = args.output_dir / relative.with_suffix("")
        normalized_path = stem.with_name(stem.name + ".normalized.docx")
        proofread_path = stem.with_name(stem.name + ".proofread.docx")
        markdown_path = stem.with_suffix(".md")

        normalize_docx(input_path, normalized_path, _format_options(args))
        changes = proofread_docx(normalized_path, proofread_path, proofreader)
        convert_docx_to_markdown(proofread_path, markdown_path)

        item: dict[str, object] = {
            "input": str(input_path),
            "normalized": str(normalized_path),
            "proofread": str(proofread_path),
            "markdown": str(markdown_path),
            "changes": len(changes),
        }
        if args.verify:
            verification = verify_docx_markdown(proofread_path, markdown_path)
            item["verified"] = verification.ok
            item["verification_message"] = verification.message
            if not verification.ok:
                raise RuntimeError(f"{input_path}: {verification.message}")
        outputs.append(item)
        if not args.json:
            print(f"完成：{input_path} -> {markdown_path}")

    return {"count": len(outputs), "outputs": outputs}


def cmd_verify(args: argparse.Namespace) -> dict:
    verification = verify_docx_markdown(args.docx, args.markdown)
    if not verification.ok:
        raise RuntimeError(verification.message)
    if not args.json:
        print("文本校验：一致")
    return {"verified": True, "message": verification.message}


def cmd_serve(args: argparse.Namespace) -> dict:
    from .web import create_app

    if not args.json:
        print(f"数据清洗机网站：http://{args.host}:{args.port}")
    create_app().run(host=args.host, port=args.port, debug=False)
    return {"url": f"http://{args.host}:{args.port}"}


def _format_options(args: argparse.Namespace) -> FormatOptions:
    return FormatOptions(
        font_name=args.font,
        font_size_pt=args.font_size,
        space_before_pt=args.space_before,
        space_after_pt=args.space_after,
        line_spacing=args.line_spacing,
        character_spacing_twips=args.char_spacing,
        width=args.width,
    )


if __name__ == "__main__":
    raise SystemExit(main())
