from core.message import MessageType, UnifiedMessage


def test_unified_message_compact_line_for_text() -> None:
    message = UnifiedMessage(
        platform="telegram",
        chat_id="1",
        sender_id="2",
        sender_name="Alice",
        type=MessageType.TEXT,
        text="hello",
    )

    assert message.compact_line() == "Alice: hello"


def test_unified_message_compact_line_for_media() -> None:
    message = UnifiedMessage(
        platform="telegram",
        chat_id="1",
        sender_id="2",
        sender_name="Alice",
        type=MessageType.STICKER,
    )

    assert message.compact_line() == "Alice: [sticker]"
