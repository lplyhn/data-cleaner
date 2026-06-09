from data_cleaner.markdown import markdown_to_plain_text, tabular_text_to_markdown


def test_tabular_text_to_markdown_preserves_table_shape() -> None:
    markdown = tabular_text_to_markdown("A\tB\n1\t2\n\nplain text")

    assert "| A | B |" in markdown
    assert "| --- | --- |" in markdown
    assert "| 1 | 2 |" in markdown
    assert markdown_to_plain_text(markdown) == "A\tB\n1\t2\n\nplain text"
