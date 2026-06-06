from __future__ import annotations


HELP_TOPICS = {
    "main": """EchoGroup 帮助菜单

常用：
/help basic - 基础命令
/help chat - 多 AI 聊天
/help sim - 推演模拟
/help fun - 群梗/氛围/考古
/help feedback - 纠错和评分
/help examples - 示例用法

直接可用：
/agents 查看 AI 分身
/ask guoxh 问题
/ai_on 开启自动插话
/ai_off 关闭自动插话
/auto_status 查看自动聊天状态""",
    "basic": """基础命令

/ping 测试 bot 是否在线
/agents 查看当前加载的 AI 分身
/summary 总结最近 50 条群聊
/ask <agent_id> <问题> 指定某个 AI 回答

例：
/ask guoxh 你觉得这个架构哪里最危险""",
    "chat": """多 AI 聊天

/ai_mode 查看当前模式
/ai_mode single 单人回复
/ai_mode multi 多人回复
/ai_mode roundtable 圆桌模式
/ai_mode autonomous 自主接话模式

/roundtable <主题> 让所有 AI 讨论
/roundtable <主题> --rounds 3 指定轮数
/auto_chat <主题> 让 AI 自己聊一段
/stop_ai 停止当前 AI 连续对话
/auto_status 查看自动聊天状态
/reset_state confirm 重置运行态配置和手动编辑记录""",
    "sim": """推演模拟

/whatif <假设> 反事实推演
/forecast <时间或场景> 未来模拟
/decision <问题> 决策模拟
/pre_mortem <计划> 失败预演
/post_success <计划> 成功预演
/universe <设定> 平行宇宙模拟
/simulate_team <设定> 团队变化模拟
/alter_persona <agent_id> <修改> 临时人格参数模拟

参数：
--rounds 3 指定轮数
--agents guoxh,zbk 指定参与者
--short 输出短版
--full 输出完整版

/sim_status 查看模拟状态
/stop_sim 停止当前模拟""",
    "fun": """Group Memory Fun Pack

/jokes 显示当前群梗和热度
/add_joke <触发词> => <回应> 手动添加群梗
/remove_joke <序号或id> 删除误识别群梗
/edit_joke <序号或id> <触发词> => <回应> 修正群梗
/vibe 分析最近群聊氛围
/archaeology <关键词> 考古关键词第一次出现和高光片段
/top_moments 显示近期最有节目效果的消息

例：
/add_joke docker,11/16 => 又卡 11/16 了是吧
/remove_joke 3
/edit_joke 2 docker,11/16 => 又卡 11/16 了是吧
/archaeology docker""",
    "feedback": """纠错和评分

/correct_last <agent_id> <纠错内容>
纠正某个 AI 最近一次回复的风格，并写入 corrections.md

/correct <纠错内容>
引用某条 AI 回复后发送，纠正被引用的那一条回复

/rate_last <agent_id> <1-5>
给最近一次回复打还原度评分

例：
/correct_last guoxh 这不像我，我不会这么正式
/correct 这句不像 zbk，他不会这么说
/rate_last guoxh 4""",
    "examples": """示例用法

/ask guoxh 你觉得这个 bot 下一步该做什么
/ai_mode multi
有人吗

/roundtable 这个项目要不要重写 --rounds 3
/auto_chat 聊聊表情包系统

/decision 我们要不要重写架构
/pre_mortem EchoGroup 半年后失败了，原因是什么
/whatif 如果我们去年就开始做数字分身项目

/jokes
/vibe
/archaeology docker

/correct_last guoxh 这不像我，我不会这么正式
引用某条 AI 回复后：/correct 这句不像本人""",
}


ALIASES = {
    "start": "main",
    "menu": "main",
    "commands": "main",
    "基础": "basic",
    "基本": "basic",
    "聊天": "chat",
    "对话": "chat",
    "simulation": "sim",
    "simulate": "sim",
    "模拟": "sim",
    "推演": "sim",
    "fun": "fun",
    "梗": "fun",
    "群梗": "fun",
    "氛围": "fun",
    "考古": "fun",
    "纠错": "feedback",
    "反馈": "feedback",
    "评分": "feedback",
    "例子": "examples",
    "示例": "examples",
}


def build_help_text(topic: str | None = None) -> str:
    key = (topic or "main").strip().lower()
    key = ALIASES.get(key, key)
    if key in HELP_TOPICS:
        return HELP_TOPICS[key]
    return (
        f"没找到帮助主题：{topic}\n\n"
        "可用主题：basic / chat / sim / fun / feedback / examples\n"
        "输入 /help 查看总菜单。"
    )
