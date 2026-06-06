from adapters.telegram_adapter import (
    combine_fragment_messages,
    _fragment_request_note,
    _fragment_wait_seconds,
    _recent_with_combined_message,
    _should_wait_for_more_fragments,
    _trim_fragment_messages,
)
from core.message import UnifiedMessage


def test_combine_cjk_fragments_without_spaces() -> None:
    messages = [
        UnifiedMessage(id="1", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="我"),
        UnifiedMessage(id="2", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="觉得"),
        UnifiedMessage(id="3", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="有点怪"),
    ]

    combined = combine_fragment_messages(messages)

    assert combined.id == "3:fragment"
    assert combined.text == "我觉得有点怪"
    assert combined.raw["source_message_ids"] == ["1", "2", "3"]


def test_combine_mixed_fragments_with_spaces() -> None:
    messages = [
        UnifiedMessage(id="1", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="docker"),
        UnifiedMessage(id="2", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="卡"),
        UnifiedMessage(id="3", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="11/16"),
    ]

    combined = combine_fragment_messages(messages)

    assert combined.text == "docker 卡 11/16"


def test_recent_context_replaces_source_fragments() -> None:
    before = UnifiedMessage(id="0", platform="telegram", chat_id="c1", sender_id="u2", sender_name="Other", text="前文")
    fragments = [
        UnifiedMessage(id="1", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="我"),
        UnifiedMessage(id="2", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="觉得"),
    ]
    combined = combine_fragment_messages(fragments)

    recent = _recent_with_combined_message([before, *fragments], fragments, combined)

    assert [message.id for message in recent] == ["0", "2:fragment"]
    assert recent[-1].compact_line() == "User: 我觉得"


def test_recent_context_does_not_duplicate_persisted_combined_message() -> None:
    fragments = [
        UnifiedMessage(id="1", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="我"),
        UnifiedMessage(id="2", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="觉得"),
    ]
    combined = combine_fragment_messages(fragments)

    recent = _recent_with_combined_message([combined], fragments, combined)

    assert [message.id for message in recent] == ["2:fragment"]


def test_fragment_request_note_disables_hot_jokes_for_readability_question() -> None:
    fragments = [
        UnifiedMessage(id="1", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="我"),
        UnifiedMessage(id="2", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="这"),
        UnifiedMessage(id="3", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="样"),
        UnifiedMessage(id="4", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="说话"),
        UnifiedMessage(id="5", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="有人"),
        UnifiedMessage(id="6", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="能看懂"),
        UnifiedMessage(id="7", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="吗"),
    ]
    combined = combine_fragment_messages(fragments)

    note = _fragment_request_note(combined)

    assert "[NO_HOT_JOKES]" in note
    assert "我这样说话有人能看懂吗" in note
    assert "请直接短答" in note
    assert "不要转移到表情包、图片或别的群梗" in note


def test_trim_fragment_messages_keeps_recent_without_forcing_flush() -> None:
    messages = [
        UnifiedMessage(id=str(index), platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text=str(index))
        for index in range(5)
    ]

    trimmed = _trim_fragment_messages(messages, max_messages=3)

    assert [message.id for message in trimmed] == ["2", "3", "4"]


def test_short_single_character_fragments_wait_longer() -> None:
    messages = [
        UnifiedMessage(id="1", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="我"),
    ]

    assert _fragment_wait_seconds(messages, base_wait_seconds=2.0) == 5.0
    assert _should_wait_for_more_fragments(messages, wait_extensions=0) is True


def test_complete_fragment_question_does_not_extend_wait() -> None:
    messages = [
        UnifiedMessage(id="1", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="我"),
        UnifiedMessage(id="2", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="这"),
        UnifiedMessage(id="3", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="样"),
        UnifiedMessage(id="4", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="说话"),
        UnifiedMessage(id="5", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="有人"),
        UnifiedMessage(id="6", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="能看懂"),
        UnifiedMessage(id="7", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="吗"),
    ]

    assert _should_wait_for_more_fragments(messages, wait_extensions=0) is False


def test_fragment_wait_extension_is_bounded() -> None:
    messages = [
        UnifiedMessage(id="1", platform="telegram", chat_id="c1", sender_id="u1", sender_name="User", text="我"),
    ]

    assert _should_wait_for_more_fragments(messages, wait_extensions=2) is False
