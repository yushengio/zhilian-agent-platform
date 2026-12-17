from src.core.exceptions import BizException

MODEL_SNAPSHOT_KEY = "_model_snapshot"


def snapshot_config(
    config: dict | None, model_id: int | None, *, source="published"
) -> dict:
    """元数据使用版本JSON专属键，不进入Agent草稿配置或包含密钥。"""
    return {
        **(config or {}),
        MODEL_SNAPSHOT_KEY: {"model_id": model_id, "source": source},
    }


def read_snapshot(config: dict | None, legacy_model_id: int | None):
    values = dict(config or {})
    snapshot = values.pop(MODEL_SNAPSHOT_KEY, None)
    if snapshot is None:
        return values, legacy_model_id, "legacy_unknown"
    if not isinstance(snapshot, dict):
        raise BizException(code=45009, message="版本模型快照无效，请重新发布")
    model_id = snapshot.get("model_id")
    if model_id is not None and (type(model_id) is not int or model_id <= 0):
        raise BizException(code=45009, message="版本模型快照无效，请重新发布")
    return values, model_id, snapshot.get("source", "published")
