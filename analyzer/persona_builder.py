from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path
from typing import Any

import yaml

from analyzer.evidence import build_group_evidence_pack
from analyzer.importer import load_normalized_messages
from analyzer.sampler import ExampleItem, load_examples
from analyzer.stats import analyze_stats
from core.llm import LLMClient, LLMError


class PersonaPackBuilder:
    def __init__(
        self,
        agent_id: str,
        personas_dir: Path = Path("personas"),
        raw_data_dir: Path = Path("raw_data"),
    ) -> None:
        self.agent_id = agent_id
        self.persona_dir = personas_dir / agent_id
        self.raw_dir = raw_data_dir / agent_id
        self.normalized_path = self.persona_dir / "normalized_messages.jsonl"
        self.stats_path = self.persona_dir / "stats.json"
        self.examples_path = self.persona_dir / "examples.jsonl"

    async def build(self, llm: LLMClient | None = None) -> dict[str, Path]:
        self.persona_dir.mkdir(parents=True, exist_ok=True)
        stats = self._load_stats()
        examples = load_examples(self.examples_path, limit=40)
        self._merge_stickers()

        outputs = {
            "digest": self.persona_dir / "persona_digest.md",
            "profile": self.persona_dir / "profile.md",
            "style": self.persona_dir / "style.md",
            "thinking": self.persona_dir / "thinking.md",
            "self_intro": self.persona_dir / "self_intro.md",
            "memory": self.persona_dir / "memory.md",
            "report": self.persona_dir / "persona_report.md",
        }

        drafts = {
            "digest": self._fallback_digest(stats, examples),
            "profile": self._fallback_profile(stats, examples),
            "style": self._fallback_style(stats, examples),
            "thinking": self._fallback_thinking(stats, examples),
            "self_intro": self._fallback_self_intro(stats, examples),
            "memory": self._fallback_memory(stats),
            "report": self._fallback_report(stats, examples),
        }
        for key, path in outputs.items():
            path.write_text(self._preserve_existing_if_empty(path, drafts[key], stats, examples), encoding="utf-8")

        if llm is not None and llm.configured:
            await self._try_llm_compact_enhance(llm, stats, examples, outputs)
        return outputs

    async def build_full_llm(self, llm: LLMClient | None = None) -> dict[str, Path]:
        outputs = await self.build(llm=None)
        if llm is not None and llm.configured:
            stats = self._load_stats()
            examples = load_examples(self.examples_path, limit=40)
            await self._try_llm_enhance(llm, stats, examples, outputs)
        return outputs

    def _load_stats(self) -> dict[str, Any]:
        if self.stats_path.exists():
            return json.loads(self.stats_path.read_text(encoding="utf-8"))
        messages = load_normalized_messages(self.normalized_path)
        return analyze_stats(messages, self.stats_path)

    async def _try_llm_enhance(
        self,
        llm: LLMClient,
        stats: dict[str, Any],
        examples: list[ExampleItem],
        outputs: dict[str, Path],
    ) -> None:
        generators = {
            "digest": self.generate_digest,
            "profile": self.generate_profile,
            "style": self.generate_style,
            "thinking": self.generate_thinking,
            "self_intro": self.generate_self_intro,
            "memory": self.generate_memory,
            "report": self.generate_report,
        }
        for key, generator in generators.items():
            try:
                content = await generator(llm, stats, examples)
            except Exception:
                continue
            if content.strip():
                outputs[key].write_text(content.strip() + "\n", encoding="utf-8")

    async def _try_llm_compact_enhance(
        self,
        llm: LLMClient,
        stats: dict[str, Any],
        examples: list[ExampleItem],
        outputs: dict[str, Path],
    ) -> None:
        try:
            content = await self._generate_compact_pack(llm, stats, examples)
            data = _parse_json_object(content)
        except Exception:
            return
        mapping = {
            "persona_digest": "digest",
            "profile": "profile",
            "style": "style",
            "thinking": "thinking",
            "self_intro": "self_intro",
            "memory": "memory",
            "persona_report": "report",
        }
        for source_key, output_key in mapping.items():
            value = str(data.get(source_key) or "").strip()
            if value:
                outputs[output_key].write_text(value + "\n", encoding="utf-8")

    async def _generate_compact_pack(self, llm: LLMClient, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        self_description = self._read_raw_text("self_description.md")
        corrections = self._read_persona_text("corrections.md")
        example_text = "\n".join(f"- [{item.category}] {item.text}" for item in examples[:24])
        evidence_pack = self._group_evidence_pack(max_windows=36)
        prompt = [
            {
                "role": "system",
                "content": "你是 EchoGroup 的 Persona Analyzer。你必须根据证据包蒸馏人格，不要凭统计或任务说明臆测。只输出 JSON。",
            },
            {
                "role": "user",
                "content": f"""Agent: {self.agent_id}

{evidence_pack.text}

Self Description:
{self_description or "无"}

Corrections:
{corrections or "无"}

Stats:
{json.dumps(stats, ensure_ascii=False)}

Representative Examples:
{example_text or "无"}

请基于 Evidence Pack、本地统计和代表样本生成人格包。重点分析：
- 这个人在别人说什么之后会接话
- 他怎么接梗、反驳、吐槽、缓和、做技术判断
- 哪些是稳定人格，哪些只是单次上下文
- 群聊里别人如何回应他

不要塞长原话，不要编造私人事实，不要写成客服能力清单。

Output JSON keys:
{{
  "persona_digest": "运行时主要读取的人格摘要 Markdown",
  "profile": "profile.md Markdown",
  "style": "style.md Markdown",
  "thinking": "thinking.md Markdown",
  "self_intro": "self_intro.md Markdown",
  "memory": "memory.md Markdown",
  "persona_report": "persona_report.md Markdown"
}}""",
            },
        ]
        return await llm.chat(prompt, temperature=0.3)

    async def generate_digest(self, llm: LLMClient, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        return await self._generate(
            llm,
            "生成 persona_digest.md：这是运行时主要读取的人格摘要。请把聊天记录蒸馏成稳定、可模拟的性格说明，包含身份、说话节奏、常见反应、技术/项目倾向、玩笑/吐槽边界、表情包使用倾向、自我介绍方向。不要塞长原话，不要写统计报告口吻。",
            stats,
            examples,
        )

    async def generate_profile(self, llm: LLMClient, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        return await self._generate(llm, "生成 profile.md：基本画像、兴趣领域、性格倾向、社交方式、情绪表达、技术偏好、雷点、边界。", stats, examples)

    async def generate_style(self, llm: LLMClient, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        return await self._generate(llm, "生成 style.md：语言节奏、口癖、句式、标点、emoji、吐槽方式、玩笑方式、正式程度、禁止模仿项。", stats, examples)

    async def generate_thinking(self, llm: LLMClient, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        return await self._generate(llm, "生成 thinking.md：遇到项目、bug、离谱观点、决策、不确定、安慰、争论时的思考方式。", stats, examples)

    async def generate_self_intro(self, llm: LLMClient, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        return await self._generate(llm, "生成 self_intro.md：自我介绍专用指南。要求体现从聊天记录学到的性格、说话节奏、常见反应和群聊角色；禁止写成通用助手能力清单。", stats, examples)

    async def generate_memory(self, llm: LLMClient, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        existing = (self.persona_dir / "memory.md").read_text(encoding="utf-8") if (self.persona_dir / "memory.md").exists() else ""
        return await self._generate(llm, f"生成 memory.md。保留已有长期记忆，不要编造私人事实。\nExisting Memory:\n{existing}", stats, examples)

    async def generate_report(self, llm: LLMClient, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        return await self._generate(llm, "生成 persona_report.md：数据量、统计摘要、画像摘要、高置信结论、低置信结论、需人工补充问题、示例原话。", stats, examples)

    async def _generate(self, llm: LLMClient, instruction: str, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        self_description = self._read_raw_text("self_description.md")
        corrections = self._read_persona_text("corrections.md")
        example_text = "\n".join(f"- [{item.category}] {item.text}" for item in examples[:20])
        evidence_pack = self._group_evidence_pack(max_windows=24)
        messages = [
            {
                "role": "system",
                "content": "你是 EchoGroup 的本地 Persona Analyzer。只根据输入材料生成可编辑 Markdown，不要编造私人事实。",
            },
            {
                "role": "user",
                "content": f"""Agent: {self.agent_id}

Self Description:
{self_description or "无"}

Corrections:
{corrections or "无"}

Stats:
{json.dumps(stats, ensure_ascii=False, indent=2)}

Examples:
{example_text or "无"}

Evidence Pack:
{evidence_pack.text}

Task:
{instruction}""",
            },
        ]
        return await llm.chat(messages, temperature=0.4)

    def _merge_stickers(self) -> None:
        raw_stickers = self.raw_dir / "stickers" / "stickers.yaml"
        persona_stickers = self.persona_dir / "stickers.yaml"
        if not raw_stickers.exists():
            return
        raw_data = yaml.safe_load(raw_stickers.read_text(encoding="utf-8")) or {}
        current_data = yaml.safe_load(persona_stickers.read_text(encoding="utf-8")) if persona_stickers.exists() else {}
        current_data = current_data or {}
        merged: dict[str, dict[str, Any]] = {}
        for item in current_data.get("stickers", []):
            merged[str(item.get("id"))] = item
        for item in raw_data.get("stickers", []):
            normalized = dict(item)
            normalized.setdefault("telegram_file_id", None)
            normalized.setdefault("usage_count", 0)
            normalized.setdefault("learned_context", [])
            merged[str(normalized.get("id"))] = normalized
            file_value = normalized.get("file")
            if file_value:
                source = Path(str(file_value))
                if source.exists():
                    target = self.persona_dir / "stickers" / source.name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)
                    normalized["file"] = str(target)
        persona_stickers.write_text(yaml.safe_dump({"stickers": list(merged.values())}, allow_unicode=True, sort_keys=False), encoding="utf-8")

    def _fallback_profile(self, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        return f"""# Profile

## 基本画像
这是 `{self.agent_id}` 的本地生成画像草稿，基于聊天统计、自我描述和代表性原话生成，建议人工复核。

## 兴趣领域
- 高频技术词：{_join_pairs(stats.get("high_frequency_words", [])[:8]) or "数据不足"}

## 性格倾向
- 短句比例：{stats.get("short_message_ratio", 0)}
- 问句比例：{stats.get("question_ratio", 0)}
- 感叹比例：{stats.get("exclamation_ratio", 0)}

## 社交方式
- 倾向从原话样本中学习真实语气，避免凭空扩展私人关系。

## 情绪表达
- 吐槽词比例：{stats.get("complaint_word_ratio", 0)}
- emoji 使用频率：{stats.get("emoji_usage_ratio", 0)}

## 技术偏好
- 技术词比例：{stats.get("technical_word_ratio", 0)}

## 雷点
- 不要编造未在材料中出现的私人经历。

## 边界
- AI 分身必须明确标记为 AI，不冒充真人。
"""

    def _fallback_digest(self, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        phrases = _join_pairs(stats.get("common_catchphrases", [])[:8]) or "数据不足"
        starts = _join_pairs(stats.get("common_start_tokens", [])[:6]) or "数据不足"
        ends = _join_pairs(stats.get("common_end_tokens", [])[:6]) or "数据不足"
        punctuation = _join_pairs(stats.get("high_frequency_punctuation", [])[:8]) or "数据不足"
        emojis = _join_pairs(stats.get("high_frequency_emoji", [])[:8]) or "数据不足"
        categories = _category_summary(examples)
        return f"""# Persona Digest

这是 `{self.agent_id}` 的运行时人格摘要。Bot 回复时应主要依据本文件，而不是重新读取大量历史聊天。

## 身份
- `{self.agent_id}-AI` 是明确标记的 AI 分身，不是本人。
- 只模拟聊天风格和反应方式，不编造私人事实。

## 说话节奏
- 平均消息长度：{stats.get("average_message_length", 0)}
- 中位消息长度：{stats.get("median_message_length", 0)}
- 短句比例：{stats.get("short_message_ratio", 0)}
- 问句比例：{stats.get("question_ratio", 0)}
- 感叹比例：{stats.get("exclamation_ratio", 0)}

## 常见语言特征
- 常用口癖：{phrases}
- 常见开头：{starts}
- 常见结尾：{ends}
- 标点习惯：{punctuation}
- emoji 倾向：{emojis}

## 反应模式
- 技术词比例：{stats.get("technical_word_ratio", 0)}，遇到项目、部署、代码、API 时优先关注复杂度、风险和最小闭环。
- 吐槽词比例：{stats.get("complaint_word_ratio", 0)}，可以短句吐槽，但要落在具体问题上，不攻击人。
- 常见场景分布：{categories or "数据不足"}。

## 回复策略
- 群聊里优先短句、自然、像顺手接一句。
- 不要写成长篇分析，除非用户明确要求。
- 不要机械复读原话样本。
- 不要把自己介绍成通用助手。

## 自我介绍方向
- 简短说明自己是 `{self.agent_id}-AI`，不是本人。
- 重点介绍学到的性格和反应方式，例如：先看哪里怪、遇到技术讨论关注复杂度和闭环、偶尔吐槽或接梗。
- 不要提“查资料、跑命令、没本事”等系统边界。
"""

    def _fallback_style(self, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        example_lines = "\n".join(f"- [{item.category}] {_shorten(item.text)}" for item in examples[:12])
        return f"""# Style

## 语言节奏
- 平均消息长度：{stats.get("average_message_length", 0)}
- 中位消息长度：{stats.get("median_message_length", 0)}
- 短句比例：{stats.get("short_message_ratio", 0)}

## 常用口癖
- {_join_pairs(stats.get("common_catchphrases", [])[:10]) or "数据不足"}

## 句式习惯
- 常见开头：{_join_pairs(stats.get("common_start_tokens", [])[:8]) or "数据不足"}
- 常见结尾：{_join_pairs(stats.get("common_end_tokens", [])[:8]) or "数据不足"}

## 标点习惯
- {_join_pairs(stats.get("high_frequency_punctuation", [])[:10]) or "数据不足"}

## emoji / 颜文字习惯
- emoji：{_join_pairs(stats.get("high_frequency_emoji", [])[:10]) or "数据不足"}
- 颜文字：{_join_pairs(stats.get("high_frequency_kaomoji", [])[:10]) or "数据不足"}

## 吐槽方式
- 基于原话，不要把吐槽升级成人身攻击。

## 开玩笑方式
- 优先引用已有群梗和原话样本。

## 正式 / 非正式程度
- 默认使用自然群聊语气，除非用户明确要求正式总结。

## 禁止模仿项
- 不要声称自己是真人。
- 不要编造隐私事实。
- 不要机械复读原话。

## 示例原话
{example_lines or "- 数据不足"}
"""

    def _fallback_thinking(self, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        return """# Thinking

## 遇到项目时如何思考
- 先判断目标、MVP、风险和下一步。

## 遇到 bug 时如何思考
- 先收集上下文，再区分复现、定位、修复和验证。

## 遇到离谱观点时如何反应
- 可以吐槽，但要把吐槽落到具体问题上。

## 如何做决策
- 优先给出低成本可验证方案。

## 如何表达不确定
- 明确说“可能”“需要确认”，不要装作知道。

## 如何安慰别人
- 先降低压力，再给一个可执行的小步骤。

## 如何争论
- 争论观点，不攻击人。
"""

    def _fallback_self_intro(self, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        phrases = _join_pairs(stats.get("common_catchphrases", [])[:6]) or "数据不足"
        return f"""# Self Introduction Guide

自我介绍时要介绍这个 AI 分身从聊天记录里学到的性格和群聊角色，不要写成通用助手能力清单。

可参考统计：
- 短句比例：{stats.get("short_message_ratio", 0)}
- 常见口癖：{phrases}
- 技术词比例：{stats.get("technical_word_ratio", 0)}
- 吐槽词比例：{stats.get("complaint_word_ratio", 0)}

必须做到：
- 明确自己是 {self.agent_id}-AI，不是本人。
- 重点说“我学到的说话方式/反应方式”，不要说“我能提供什么功能”。
- 不要提“查资料、跑命令、没本事”等系统边界。
- 语气短一点，像群聊发言。
"""

    def _fallback_memory(self, stats: dict[str, Any]) -> str:
        existing = self._read_persona_text("memory.md")
        if existing:
            return existing + "\n\n## Analyzer Notes\n- 已根据本地聊天材料更新过 persona pack，私人事实仍需人工确认。\n"
        return """# Memory

## 长期项目
- 待人工补充。

## 重要经历
- 不应根据统计结果编造。

## 兴趣
- 待人工补充。

## 团队关系
- 待人工补充。

## 经典群梗
- 待人工补充。

## 不应编造的私人信息说明
- 没有出现在授权材料中的私人事实，一律不要编造。
"""

    def _fallback_report(self, stats: dict[str, Any], examples: list[ExampleItem]) -> str:
        example_lines = "\n".join(f"- [{item.category}] {_shorten(item.text)}" for item in examples[:16])
        return f"""# Persona Report

## 数据量
- 总消息数：{stats.get("total_messages", 0)}

## 统计摘要
- 平均长度：{stats.get("average_message_length", 0)}
- 中位长度：{stats.get("median_message_length", 0)}
- 问句比例：{stats.get("question_ratio", 0)}
- 感叹比例：{stats.get("exclamation_ratio", 0)}
- 技术词比例：{stats.get("technical_word_ratio", 0)}
- 吐槽词比例：{stats.get("complaint_word_ratio", 0)}

## 画像摘要
- 当前为规则生成草稿；如配置 LLM，将生成更完整版本。

## 高置信结论
- 高频口癖、标点和 emoji 可作为风格约束。

## 低置信结论
- 私人经历、关系和长期记忆需要人工补充。

## 需要人工补充的问题
- 哪些表达绝对不像本人？
- 哪些梗可以用，哪些不该用？
- 哪些私人信息不能被 AI 提及？

## 示例原话
{example_lines or "- 数据不足"}
"""

    def _read_raw_text(self, filename: str) -> str:
        path = self.raw_dir / filename
        return path.read_text(encoding="utf-8").strip() if path.exists() else ""

    def _read_persona_text(self, filename: str) -> str:
        path = self.persona_dir / filename
        return path.read_text(encoding="utf-8").strip() if path.exists() else ""

    def _group_context_excerpt(self, limit: int = 40) -> str:
        path = self.persona_dir / "group_context.jsonl"
        messages = load_normalized_messages(path)
        if not messages:
            return ""
        selected = messages[-limit:]
        return "\n".join(f"{message.sender_name or 'unknown'}: {message.text or '[' + message.type + ']'}" for message in selected)

    def _group_evidence_pack(self, max_windows: int = 36) -> Any:
        path = self.persona_dir / "group_context.jsonl"
        messages = load_normalized_messages(path)
        own_messages = load_normalized_messages(self.normalized_path)
        own_names = {message.sender_name for message in own_messages if message.sender_name}
        return build_group_evidence_pack(self.agent_id, messages, own_names, max_windows=max_windows)

    def _preserve_existing_if_empty(
        self,
        path: Path,
        draft: str,
        stats: dict[str, Any],
        examples: list[ExampleItem],
    ) -> str:
        if path.name == "persona_report.md":
            return draft
        has_data = bool(stats.get("total_messages") or examples)
        if has_data or not path.exists():
            return draft
        existing = path.read_text(encoding="utf-8").strip()
        return existing + "\n" if existing else draft


def build_llm_from_env() -> LLMClient:
    return LLMClient(
        base_url=os.getenv("OPENAI_BASE_URL", ""),
        api_key=os.getenv("OPENAI_API_KEY", ""),
        model=os.getenv("OPENAI_MODEL", ""),
    )


def build_persona_pack(
    agent_id: str,
    personas_dir: Path = Path("personas"),
    raw_data_dir: Path = Path("raw_data"),
    use_llm: bool = False,
    llm_mode: str = "compact",
) -> dict[str, Path]:
    builder = PersonaPackBuilder(agent_id, personas_dir, raw_data_dir)
    llm = build_llm_from_env() if use_llm else None
    if use_llm and llm_mode == "full":
        return asyncio.run(builder.build_full_llm(llm))
    return asyncio.run(builder.build(llm))


def _join_pairs(items: list[Any]) -> str:
    formatted = []
    for item in items:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            formatted.append(f"{item[0]}({item[1]})")
        else:
            formatted.append(str(item))
    return "、".join(formatted)


def _shorten(text: str, limit: int = 160) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rstrip() + "..."


def _category_summary(examples: list[ExampleItem]) -> str:
    counts: dict[str, int] = {}
    for item in examples:
        counts[item.category] = counts.get(item.category, 0) + 1
    return "、".join(f"{category}({count})" for category, count in sorted(counts.items(), key=lambda pair: pair[1], reverse=True)[:8])


def _parse_json_object(content: str) -> dict[str, Any]:
    cleaned = content.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1:
        cleaned = cleaned[start : end + 1]
    data = json.loads(cleaned)
    return data if isinstance(data, dict) else {}
