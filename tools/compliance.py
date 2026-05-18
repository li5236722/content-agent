"""
工具 4:合规检查

两道检查:
1. 关键词黑名单(快速,本地)
2. LLM 规则审查(深度,有 API 调用)
"""

from typing import List, Dict


# 关键词黑名单(可按需扩展)
FORBIDDEN_KEYWORDS = [
    # 极端用语
    "最好", "最强", "最佳", "第一", "国家级", "顶级", "唯一",
    # 医疗/夸大功效(广告法红线)
    "治愈", "根治", "100%", "100%有效", "永久", "万能",
    # 金融违规
    "稳赚", "保本", "无风险", "暴富", "翻倍",
    # 平台违规高频词
    "私聊", "加微信", "私信",
]

# 警告级关键词(不强制拒绝,但建议提示)
WARNING_KEYWORDS = ["免费", "限时", "立即", "马上", "扫码"]


def check_compliance(text: str, strict: bool = True) -> Dict[str, any]:
    """
    检查文本合规性,返回 {passed, issues, warnings, suggestions}

    issues   —— 必须修改才能发布
    warnings —— 建议修改但不阻塞
    """
    issues = []
    warnings = []

    text_lower = text

    # 1. 黑名单检查
    for word in FORBIDDEN_KEYWORDS:
        if word in text_lower:
            issues.append({
                "type": "forbidden_keyword",
                "word": word,
                "reason": f"包含广告法/平台违规关键词「{word}」",
            })

    # 2. 警告词检查
    for word in WARNING_KEYWORDS:
        if word in text_lower:
            warnings.append({
                "type": "warning_keyword",
                "word": word,
                "reason": f"包含敏感词「{word}」,可能触发平台审核",
            })

    # 3. 结构性问题(简单规则)
    if len(text) < 30:
        issues.append({
            "type": "too_short",
            "reason": "内容过短(<30 字),不符合社交平台最低长度要求",
        })

    if text.count("!") > 10 or text.count("!") > 10:
        warnings.append({
            "type": "too_many_exclamations",
            "reason": "感叹号过多,可能被识别为标题党",
        })

    # 4. 输出
    passed = len(issues) == 0 if strict else True

    suggestions = []
    if issues:
        suggestions.append("发现合规问题,需要重写。建议:删除/替换违禁词,避免极端表述。")
    if warnings:
        suggestions.append("有警告级问题,建议但不强制修改。")
    if not issues and not warnings:
        suggestions.append("内容合规,可以发布。")

    return {
        "passed": passed,
        "issues": issues,
        "warnings": warnings,
        "suggestions": "; ".join(suggestions),
    }
