from data_cleaner.markdown import markdown_to_plain_text
from data_cleaner.text import compare_texts, normalize_text_characters


def test_normalize_text_characters_converts_fullwidth_ascii() -> None:
    assert normalize_text_characters("ＡＢＣ１２３，　test") == "ABC123, test"


def test_markdown_to_plain_text_removes_our_markdown_markers() -> None:
    markdown = "# 标题\n\n- 第一项\n\n| A | B |\n| --- | --- |\n| 甲 | 乙 |"
    assert markdown_to_plain_text(markdown) == "标题\n\n第一项\n\nA\tB\n甲\t乙"


def test_markdown_to_plain_text_keeps_escaped_literal_number_prefix() -> None:
    assert markdown_to_plain_text(r"1\. 形象类比(开车)") == "1. 形象类比(开车)"


def test_compare_texts_reports_first_difference() -> None:
    ok, message = compare_texts("第一行\n第二行", "第一行\n第2行")
    assert not ok
    assert "第 2 行不同" in message
