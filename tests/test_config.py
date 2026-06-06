from echogroup.config import load_config


def test_load_config_coerces_runtime_values(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ECHOGROUP_ENV", "development")
    config_path = tmp_path / "config.yaml"
    env_path = tmp_path / ".env"
    config_path.write_text(
        "\n".join(
            [
                "runtime:",
                "  auto_reply_enabled: 'false'",
                "  allow_ai_to_reply_to_ai: '0'",
                "  max_ai_chain_depth: bad",
                "  fragment_wait_seconds: '0.75'",
            ]
        ),
        encoding="utf-8",
    )

    config = load_config(config_path=config_path, env_file=env_path)

    assert config.runtime.auto_reply_enabled is False
    assert config.runtime.allow_ai_to_reply_to_ai is False
    assert config.runtime.max_ai_chain_depth == 4
    assert config.runtime.fragment_wait_seconds == 0.75
