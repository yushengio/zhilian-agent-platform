import json


def reserve_request(budget: dict, request: dict) -> int:
    """发请求前保守预留输入字节数、协议余量和最大输出；不加载在线词表。"""
    payload = {
        key: request[key] for key in ("messages", "tools", "input") if key in request
    }
    output = int(request.get("max_tokens", 0))
    estimate = (
        len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) + 128 + output
    )
    if budget["reserved"] + estimate > budget["limit"]:
        raise RuntimeError("live 请求的保守预留量超过剩余额度，已在发送前拒绝")
    budget["reserved"] += estimate
    return estimate
