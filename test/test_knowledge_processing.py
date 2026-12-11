import io

import pytest
from docx import Document as DocxDocument
from pypdf import PdfWriter

from src.modules.knowledge.processing.chunker import chunk_text
from src.modules.knowledge.processing.parsers import clean_text, count_tokens, parse


def test_txt_parser_decodes_gbk_and_clean_text_removes_controls():
    parsed = parse("\u7b2c\u4e00\u884c\r\n\r\n\u7b2c\u4e8c\u884c".encode("gbk"), "txt")
    parsed += "\x00"
    assert clean_text(parsed) == "\u7b2c\u4e00\u884c\n\n\u7b2c\u4e8c\u884c"


def test_docx_parser_includes_paragraphs_and_table_rows():
    document = DocxDocument()
    document.add_paragraph("\u6b63\u6587")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "\u5217\u4e00"
    table.cell(0, 1).text = "\u5217\u4e8c"
    data = io.BytesIO()
    document.save(data)
    assert "\u6b63\u6587" in parse(data.getvalue(), "docx")
    assert "\u5217\u4e00 | \u5217\u4e8c" in parse(data.getvalue(), "docx")


def test_scanned_pdf_has_actionable_message():
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    data = io.BytesIO()
    writer.write(data)
    with pytest.raises(
        ValueError,
        match="\u672a\u80fd\u4ece PDF \u4e2d\u63d0\u53d6\u6587\u672c\uff0c\u53ef\u80fd\u662f\u626b\u63cf\u4ef6\uff0c\u6682\u4e0d\u652f\u6301 OCR",
    ):
        parse(data.getvalue(), "pdf")


def test_html_csv_markdown_and_text_pdf_parsers():
    assert "visible text" in parse(
        b"<script>hidden</script><p>visible text</p>", "html"
    )
    assert "name: Ada; age: 37" in parse(b"name,age\nAda,37\n", "csv")
    assert "\u6807\u9898" in parse("# \u6807\u9898".encode(), "md")


@pytest.mark.parametrize("method", ["fixed", "sentence", "paragraph"])
def test_chunk_methods_handle_empty_and_mixed_language(method):
    assert chunk_text(" \n\n ", method, 8, 2) == []
    chunks = chunk_text(
        "\u4e2d\u6587\u53e5\u5b50\u3002Mixed text! \u7b2c\u4e8c\u6bb5\uff1f",
        method,
        8,
        2,
    )
    assert chunks
    assert all(chunk.strip() for chunk in chunks)


def test_chunk_overlap_must_be_smaller_than_chunk_size():
    with pytest.raises(
        ValueError, match="chunk_overlap \u5fc5\u987b\u5c0f\u4e8e chunk_size"
    ):
        chunk_text("text", "fixed", 4, 4)


def test_fixed_chunker_splits_long_sentences_and_preserves_overlap():
    chunks = chunk_text(
        "\u7532\u4e59\u4e19\u4e01\u620a\u5df1\u5e9a\u8f9b\u58ec", "fixed", 5, 2
    )
    assert chunks == [
        "\u7532\u4e59\u4e19\u4e01\u620a",
        "\u4e01\u620a\u5df1\u5e9a\u8f9b",
        "\u5e9a\u8f9b\u58ec",
    ]


def test_token_counter_is_positive_estimate():
    assert count_tokens("\u667a\u94fe agent platform") >= 1


def test_embedding_cost_fits_usage_log_precision():
    from src.infra.embedding_client import _embedding_cost

    assert str(_embedding_cost(10188, 0.000125)) == "0.001274"
