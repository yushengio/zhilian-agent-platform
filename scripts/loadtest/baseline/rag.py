"""手写E2最小词项检索；范围仅为本地上传合成语料。"""

import json
import re


def terms(text):
    return set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", text.lower()))


async def ingest(store, text):
    chunks = [text[i : i + 400] for i in range(0, len(text), 400)]
    await store.run(
        lambda db: db.executemany(
            "INSERT INTO knowledge(content) VALUES(?)", [(chunk,) for chunk in chunks]
        )
    )
    return len(chunks)


async def retrieve(store, query, cid):
    rows = await store.run(
        lambda db: [
            row["content"] for row in db.execute("SELECT content FROM knowledge")
        ]
    )
    query_terms = terms(query)
    ranked = sorted(
        ((len(query_terms & terms(content)), content) for content in rows), reverse=True
    )
    result = [content for score, content in ranked[:3] if score > 0]
    await store.run(
        lambda db: db.execute(
            "UPDATE conversations SET retrieved=? WHERE id=?",
            (json.dumps(result, ensure_ascii=False), cid),
        )
    )
    return result
