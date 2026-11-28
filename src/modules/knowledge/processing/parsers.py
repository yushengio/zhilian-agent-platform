import csv
import io
import unicodedata

from bs4 import BeautifulSoup
from charset_normalizer import from_bytes
from docx import Document as DocxDocument
from pypdf import PdfReader

SUPPORTED_FILE_TYPES = {"pdf", "docx", "md", "txt", "html", "csv"}


def parse(file_bytes: bytes, file_type: str) -> str:
    file_type = file_type.lower().lstrip(".")
    if file_type in {"txt", "md"}:
        match = from_bytes(file_bytes).best()
        if match is None:
            return file_bytes.decode("utf-8", errors="replace")
        if match.encoding.lower().startswith("utf_16") and not file_bytes.startswith(
            (b"\xff\xfe", b"\xfe\xff")
        ):
            has_utf16_nulls = b"\x00" in file_bytes[::2] or b"\x00" in file_bytes[1::2]
            if not has_utf16_nulls:
                try:
                    return file_bytes.decode("gb18030")
                except UnicodeDecodeError:
                    pass
        return str(match)
    if file_type == "pdf":
        text = "\n".join(
            (page.extract_text() or "")
            for page in PdfReader(io.BytesIO(file_bytes)).pages
        )
        if not text.strip():
            raise ValueError(
                "\u672a\u80fd\u4ece PDF \u4e2d\u63d0\u53d6\u6587\u672c\uff0c\u53ef\u80fd\u662f\u626b\u63cf\u4ef6\uff0c\u6682\u4e0d\u652f\u6301 OCR"
            )
        return text
    if file_type == "docx":
        document = DocxDocument(io.BytesIO(file_bytes))
        parts = [
            paragraph.text
            for paragraph in document.paragraphs
            if paragraph.text.strip()
        ]
        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                if any(cells):
                    parts.append(" | ".join(cells))
        return "\n".join(parts)
    if file_type == "html":
        soup = BeautifulSoup(file_bytes, "html.parser")
        for node in soup(["script", "style"]):
            node.decompose()
        return soup.get_text("\n")
    if file_type == "csv":
        rows = csv.DictReader(
            io.StringIO(file_bytes.decode("utf-8-sig", errors="replace"))
        )
        return "\n".join(
            "; ".join(
                f"{name}: {value or ''}"
                for name, value in row.items()
                if name is not None
            )
            for row in rows
        )
    raise ValueError(f"\u4e0d\u652f\u6301\u7684\u6587\u4ef6\u7c7b\u578b: {file_type}")


def clean_text(text: str) -> str:
    text = "".join(
        char
        for char in text
        if char in "\n\t" or not unicodedata.category(char).startswith("C")
    )
    lines = [
        line.strip()
        for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    ]
    result: list[str] = []
    for line in lines:
        if line:
            result.append(line)
        elif result and result[-1] != "":
            result.append("")
    return "\n".join(result).strip()


def count_tokens(text: str) -> int:
    """Token count is an estimate because the model tokenizer may differ from cl100k_base."""
    import tiktoken

    return max(1, len(tiktoken.get_encoding("cl100k_base").encode(text))) if text else 0
