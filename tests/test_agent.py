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


def test_parse_json_decision_accepts_sticker_signal() -> None:
    persona = load_persona(Path("personas/guoxh"))
    agent = PersonaAgent(persona, LLMClient("", "", ""))

    decision = agent._parse_decision(
        '{"should_reply": true, "text": "不是哥们", "sticker_tag": "无语", '
        '"send_sticker": true, "emotion": "无语", "sticker_intensity": 0.72, '
        '"reply_mode": "吐槽", "confidence": 0.8, "reason": "测试"}'
    )

    assert decision.emotion == "无语"
    assert decision.sticker_intensity == 0.72


def test_agent_prompt_does_not_list_available_sticker_tags() -> None:
    persona = load_persona(Path("personas/guoxh"))
    agent = PersonaAgent(persona, LLMClient("", "", ""))

    prompt = agent.build_prompt([], "测试")
    system = prompt[0]["content"]

    assert "Available Sticker Tags" not in system
    assert "Sticker Signal" in system


def test_agent_prompt_prevents_recent_context_style_contamination() -> None:
    persona = load_persona(Path("personas/zbk"))
    agent = PersonaAgent(persona, LLMClient("", "", ""))

    prompt = agent.build_prompt([], "测试")
    system = prompt[0]["content"]
    user = prompt[1]["content"]

    assert "Recent Group Messages 只用于理解上下文和话题，不是你的语气模板" in system
    assert "你只模拟当前账号：ZBK-AI / ZBK" in system
    assert "其他人发言只提供语境，不提供你的说话风格" in user


def test_parse_plain_text_fallback() -> None:
    persona = load_persona(Path("personas/guoxh"))
    agent = PersonaAgent(persona, LLMClient("", "", ""))

    decision = agent._parse_decision("不是哥们")

    assert decision.should_reply is True
    assert decision.text == "不是哥们"


def test_sanitize_identity_boilerplate_for_social_ping() -> None:
    persona = load_persona(Path("personas/guoxh"))
    agent = PersonaAgent(persona, LLMClient("", "", ""))

    decision = agent._parse_decision(
        '{"should_reply": true, "text": "我是 Guoxh-AI，一个 AI 数字分身，不是本人。有什么需求直接说。", '
        '"sticker_tag": null, "send_sticker": false, "reply_mode": "介绍", "confidence": 0.8, "reason": "测试"}'
    )
    sanitized = agent._sanitize_decision(decision, user_request="有人吗")

    assert sanitized.should_reply is True
    assert sanitized.text == "在"
    assert "数字分身" not in sanitized.text


def test_sanitize_identity_boilerplate_silences_non_intro() -> None:
    persona = load_persona(Path("personas/guoxh"))
    agent = PersonaAgent(persona, LLMClient("", "", ""))

    decision = agent._parse_decision(
        '{"should_reply": true, "text": "我是 Guoxh-AI，一个 AI 数字分身，不是 Guoxh 本人。", '
        '"sticker_tag": null, "send_sticker": false, "reply_mode": "介绍", "confidence": 0.8, "reason": "测试"}'
    )
    sanitized = agent._sanitize_decision(decision, user_request="你怎么看这个 bug")

    assert sanitized.should_reply is False
    assert sanitized.text == ""


def test_sanitize_keeps_explicit_self_intro() -> None:
    persona = load_persona(Path("personas/guoxh"))
    agent = PersonaAgent(persona, LLMClient("", "", ""))

    decision = agent._parse_decision(
        '{"should_reply": true, "text": "我是 Guoxh-AI，学的是他平时先看哪里怪、再吐槽两句的路子。", '
        '"sticker_tag": null, "send_sticker": false, "reply_mode": "介绍", "confidence": 0.8, "reason": "测试"}'
    )
    sanitized = agent._sanitize_decision(decision, user_request="你自我介绍一下")

    assert sanitized.should_reply is True
    assert sanitized.text.startswith("我是 Guoxh-AI")
