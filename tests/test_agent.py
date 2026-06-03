from pathlib import Path

from core.agent import PersonaAgent
from core.llm import LLMClient
from core.persona import load_persona


def test_parse_json_decision() -> None:
    persona = load_persona(Path("personas/guoxh"))
    agent = PersonaAgent(persona, LLMClient("", "", ""))

    decision = agent._parse_decision(
        '{"should_reply": true, "text": "先别上强度", "sticker_tag": null, '
        '"reply_mode": "分析", "confidence": 0.8, "reason": "测试"}'
    )

    assert decision.should_reply is True
    assert decision.text == "先别上强度"


def test_parse_json_decision_enables_sticker_for_legacy_tag() -> None:
    persona = load_persona(Path("personas/guoxh"))
    agent = PersonaAgent(persona, LLMClient("", "", ""))

    decision = agent._parse_decision(
        '{"should_reply": true, "text": "不是哥们", "sticker_tag": "无语", '
        '"reply_mode": "吐槽", "confidence": 0.8, "reason": "测试"}'
    )

    assert decision.send_sticker is True


def test_parse_plain_text_fallback() -> None:
    persona = load_persona(Path("personas/guoxh"))
    agent = PersonaAgent(persona, LLMClient("", "", ""))

    decision = agent._parse_decision("不是哥们")

    assert decision.should_reply is True
    assert decision.text == "不是哥们"
