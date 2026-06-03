from core.help_menu import build_help_text


def test_help_main_menu_lists_topics() -> None:
    text = build_help_text()

    assert "/help basic" in text
    assert "/help sim" in text
    assert "/auto_status" in text


def test_help_sim_topic_lists_simulation_commands() -> None:
    text = build_help_text("sim")

    assert "/whatif" in text
    assert "/pre_mortem" in text
    assert "--agents" in text


def test_help_chinese_alias() -> None:
    text = build_help_text("纠错")

    assert "/correct_last" in text
    assert "/rate_last" in text


def test_help_unknown_topic() -> None:
    text = build_help_text("nope")

    assert "没找到帮助主题" in text
    assert "basic / chat / sim" in text
