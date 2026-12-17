from src.core.exceptions import BizException


def safe_filename(value: str | None) -> str:
    name = (value or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not name.strip() or name in {".", ".."} or "\x00" in name or len(name) > 255:
        raise BizException(code=43002, message="文件名不能为空且长度不能超过255字符")
    return name


async def read_upload(file, limit_bytes: int, content_length: str | None = None) -> bytes:
    # Content-Length 包含 multipart 开销，只作快速拒绝；实际流累计才是硬限制。
    try:
        if content_length and int(content_length) > limit_bytes + 65536:
            raise BizException(code=43014, message="文件超过上传大小限制")
    except ValueError:
        pass
    chunks = []
    total = 0
    while chunk := await file.read(65536):
        total += len(chunk)
        if total > limit_bytes:
            raise BizException(code=43014, message="文件超过上传大小限制")
        chunks.append(chunk)
    return b"".join(chunks)
