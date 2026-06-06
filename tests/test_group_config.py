from core.group_config import GroupConfig, load_group_config


def test_group_config_parses_string_values() -> None:
    config = GroupConfig.from_mapping(
        {
            "auto_reply_enabled": "false",
            "allow_ai_to_reply_to_ai": "0",
            "max_agents_per_user_message": "2",
            "min_delay_between_ai_messages": "0.25",
        }
    )

    assert config.auto_reply_enabled is False
    assert config.allow_ai_to_reply_to_ai is False
    assert config.max_agents_per_user_message == 2
    assert config.min_delay_between_ai_messages == 0.25


def test_group_config_ignores_invalid_values() -> None:
    config = GroupConfig.from_mapping(
        {
            "max_ai_chain_depth": "not-a-number",
            "fragment_wait_seconds": "",
        }
    )

    assert config.max_ai_chain_depth == 4
    assert config.fragment_wait_seconds == 2.0


def test_load_group_config_uses_same_coercion(tmp_path) -> None:
    path = tmp_path / "group_config.yaml"
    path.write_text(
        "\n".join(
            [
                "auto_reply_enabled: 'false'",
                "allow_ai_to_reply_to_ai: 'no'",
                "max_fragment_messages: '12'",
            ]
        ),
        encoding="utf-8",
    )

    config = load_group_config(path)

    assert config.auto_reply_enabled is False
    assert config.allow_ai_to_reply_to_ai is False
    assert config.max_fragment_messages == 12
