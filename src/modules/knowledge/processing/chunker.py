import re

_SENTENCE_SPLIT = re.compile(r"(?<=[。！？!?])|(?<=\.)(?=\s|$)|\n+")
_BOUNDARIES = re.compile(r"[。！？!?\n]|\.(?=\s|$)")


def _validate(chunk_size: int, chunk_overlap: int) -> None:
    if chunk_size <= 0:
        raise ValueError("chunk_size \u5fc5\u987b\u5927\u4e8e 0")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap \u5fc5\u987b\u5c0f\u4e8e chunk_size")


def _fixed_chunks(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            boundaries = [match.start() for match in _BOUNDARIES.finditer(text, start + chunk_size // 2, end)]
            boundary = max(boundaries, default=-1)
            if boundary >= start:
                end = boundary + 1
        # 固定窗口落在数字内部时回退到完整数字之前，避免把小数切碎。
        if end < len(text) and text[end - 1].isdigit() and (text[end].isdigit() or text[end] == "."):
            number_start = end - 1
            while number_start > start and (text[number_start - 1].isdigit() or text[number_start - 1] == "."):
                number_start -= 1
            if number_start > start:
                end = number_start
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(start + 1, end - chunk_overlap)
    return chunks


def _sentences(text: str) -> list[str]:
    return [
        sentence for sentence in _SENTENCE_SPLIT.split(text) if sentence.strip()
    ]


def _sentence_chunks(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    sentences = _sentences(text)
    chunks: list[str] = []
    pending: list[str] = []
    for sentence in sentences:
        if len(sentence) > chunk_size:
            if pending:
                chunks.append("".join(pending))
                pending = []
            chunks.extend(_fixed_chunks(sentence, chunk_size, chunk_overlap))
            continue
        if pending and len("".join(pending)) + len(sentence) > chunk_size:
            chunks.append("".join(pending))
            overlap: list[str] = []
            overlap_length = 0
            for previous in reversed(pending):
                if overlap_length + len(previous) > chunk_overlap:
                    break
                overlap.insert(0, previous)
                overlap_length += len(previous)
            pending = overlap
        pending.append(sentence)
    if pending:
        chunks.append("".join(pending))
    return [chunk.strip() for chunk in chunks if chunk.strip()]


def chunk_text(
    text: str, method: str, chunk_size: int, chunk_overlap: int
) -> list[str]:
    _validate(chunk_size, chunk_overlap)
    text = text.strip()
    if not text:
        return []
    if method == "fixed":
        return _fixed_chunks(text, chunk_size, chunk_overlap)
    if method == "sentence":
        return _sentence_chunks(text, chunk_size, chunk_overlap)
    if method == "paragraph":
        paragraphs = [
            part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()
        ]
        groups: list[str] = []
        pending = ""
        for paragraph in paragraphs:
            if len(paragraph) > chunk_size:
                if pending:
                    groups.append(pending)
                    pending = ""
                groups.extend(_sentence_chunks(paragraph, chunk_size, chunk_overlap))
            elif pending and len(pending) + 2 + len(paragraph) > chunk_size:
                groups.append(pending)
                pending = paragraph
            else:
                pending = f"{pending}\n\n{paragraph}" if pending else paragraph
        if pending:
            groups.append(pending)
        return groups
    raise ValueError(f"\u4e0d\u652f\u6301\u7684\u5206\u5757\u65b9\u5f0f: {method}")
