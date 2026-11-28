import math
import re


class FakeMilvus:
    def __init__(self):
        self.collections = {}
        self.dimensions = {}

    async def ensure_collection(self, kb_id, dim):
        self.collections.setdefault(kb_id, {})
        self.dimensions[kb_id] = dim

    async def drop_collection(self, kb_id):
        self.collections.pop(kb_id, None)
        self.dimensions.pop(kb_id, None)

    async def upsert_segments(self, kb_id, rows):
        self.collections.setdefault(kb_id, {})
        for row in rows:
            self.collections[kb_id][row["segment_id"]] = dict(row)

    async def delete_by_segment_ids(self, kb_id, ids):
        rows = self.collections.get(kb_id, {})
        for segment_id in ids:
            rows.pop(segment_id, None)

    async def delete_by_document(self, kb_id, document_id):
        rows = self.collections.get(kb_id, {})
        for segment_id in [
            sid for sid, row in rows.items() if row["document_id"] == document_id
        ]:
            rows.pop(segment_id, None)

    async def search_dense(self, kb_id, vector, limit):
        rows = self.collections.get(kb_id, {}).values()
        ranked = []
        for row in rows:
            left = row["dense"]
            dot = sum(a * b for a, b in zip(left, vector))
            norm = (
                math.sqrt(sum(a * a for a in left) * sum(b * b for b in vector)) or 1.0
            )
            ranked.append(
                {"id": row["segment_id"], "distance": dot / norm, "entity": row}
            )
        return sorted(ranked, key=lambda hit: hit["distance"], reverse=True)[:limit]

    async def search_sparse(self, kb_id, query, limit):
        terms = set(re.findall(r"\w", query.lower()))
        ranked = []
        for row in self.collections.get(kb_id, {}).values():
            content_terms = set(re.findall(r"\w", row["content"].lower()))
            score = len(terms & content_terms)
            if score:
                ranked.append(
                    {"id": row["segment_id"], "distance": float(score), "entity": row}
                )
        return sorted(ranked, key=lambda hit: hit["distance"], reverse=True)[:limit]
