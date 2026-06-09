# 数据清洗机

先做 Word `.docx`、PDF `.pdf` 和 PPT `.pptx` 的本地清洗工具，覆盖四个阶段：

1. 统一 Word 格式：段前段后、行间距、字体、字号、字间距、半角/全角。
2. AI 校对：用 OpenAI Responses API 修改错别字、病句和用词不当。
3. 转换 Markdown：支持单文件转换和批量转换。
4. 文本校验：对比转换后的 Markdown 纯文本与源 Word 纯文本，发现差异会报错。

> 当前版本支持 `.docx`、`.pdf` 和 `.pptx`。旧版 `.doc` / `.ppt` 建议先用 Office 或 LibreOffice 转成新版格式。
> PDF 会按页面坐标进行分栏识别，优先按左栏到右栏的阅读顺序导出 Markdown。
> 网站版可勾选“识别图片中的文字”，用当前 AI 配置识别 Word/PPT 内嵌图片和 PDF 扫描页/图片页中的文字。

## 安装

```powershell
python -m pip install -e ".[dev]"
```

## 常用命令

检查环境：

```powershell
data-cleaner doctor
data-cleaner --json doctor
```

统一格式：

```powershell
data-cleaner normalize input.docx -o cleaned.docx
```

AI 校对：

```powershell
$env:OPENAI_API_KEY="你的 key"
data-cleaner proofread cleaned.docx -o proofread.docx
```

单文件转换为 Markdown，并校验文本：

```powershell
data-cleaner convert proofread.docx -o proofread.md --verify
```

批量处理目录：

```powershell
data-cleaner batch .\word文件夹 -o .\out --ai --verify
```

只校验已有文件：

```powershell
data-cleaner verify proofread.docx proofread.md
```

## AI 配置

- `OPENAI_API_KEY`：启用真实 AI 校对。
- `DATA_CLEANER_MODEL`：可选，默认 `gpt-4o-mini`。
- `OPENAI_BASE_URL`：可选，配置 OpenAI 兼容接口地址。
- `OPENAI_API_MODE`：可选，`auto`、`responses` 或 `chat_completions`。

AI 校对默认逐段处理，尽量保持 Word 段落结构。转换一致性校验以“处理后的 Word”为源文本，不与处理前原始文件对比。
图片文字识别需要模型支持视觉输入；识别结果会作为“图片文字”追加进 Markdown，并参与文本校验。
