import pytest


def test_conversation_schemas_and_tool_log_model_are_registered():
    from src.core.base_model import Base
    from src.modules.conversation.model import Conversation, Message
    from src.modules.tool.model import ToolCallLog

    assert Conversation.__tablename__ == "conversations"
    assert Message.__tablename__ == "messages"
    assert ToolCallLog.__tablename__ == "tool_call_logs"
    assert {"conversations", "messages", "tool_call_logs"}.issubset(
        Base.metadata.tables
    )


def test_calculator_rejects_non_finite_and_huge_results():
    from src.modules.tool.builtins.calculator import calculate

    for expression in ("1e309", "1 / 0"):
        with pytest.raises(ValueError):
            calculate(expression)
