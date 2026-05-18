"""
内容创作 Agent —— LangGraph 状态机核心

状态机流程:
    START
      │
      ▼
    research_node    ← 调用 web_search,搜集主题相关资料
      │
      ▼
    outline_node     ← LLM 基于资料生成结构化大纲
      │
      ▼
    draft_node       ← LLM 写出初稿(中性、不带平台特色)
      │
      ▼
    rewrite_node     ← 对每个目标平台,调用 platform_styler 生成适配版本
      │
      ▼
    compliance_node  ← 对每个平台版本做合规检查
      │
   ┌──┴───────┐
   │          │
不合规        合规
   │          │
   ▼          ▼
rewrite       finalize_node ← 提取关键词、生成标签、保存到 outputs/
(最多重试       │
 2 次)         ▼
              END

设计思考:
- 单次 LLM 直接生成 vs. 多步 Agent:多步 Agent 在"专业度、平台适配、合规性"三个维度上
  显著好于单次生成(评测脚本可验证),但代价是 5-8 倍的 token 消耗和延迟。
- 合规回环:用条件边实现"违规则重写",最多重试 2 次,避免死循环。
- 状态保留:每个节点的中间产物都进入 state,前端可流式展示进度。
"""

import os
from typing import TypedDict, List, Dict, Any, Optional, Annotated
from pathlib import Path

from openai import OpenAI
from langgraph.graph import StateGraph, START, END

from tools import (
    web_search,
    extract_keywords,
    load_platform_style,
    check_compliance,
    publish_content,
)
from tools.platform_styler import get_platform_meta


# ==================== 配置 ====================

LLM_MODEL = os.environ.get("LLM_MODEL", "deepseek-chat")
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1")
MAX_COMPLIANCE_RETRY = 2


def _get_llm_client() -> OpenAI:
    api_key = (
        os.environ.get("LLM_API_KEY")
        or os.environ.get("DEEPSEEK_API_KEY")
        or os.environ.get("XAI_API_KEY")
    )
    if not api_key:
        raise ValueError("未配置 LLM API Key,请在 .env 文件中设置 LLM_API_KEY")
    return OpenAI(api_key=api_key, base_url=LLM_BASE_URL)


def _call_llm(messages: List[Dict[str, str]], temperature: float = 0.7, max_tokens: int = 1200) -> str:
    """统一的 LLM 调用入口。"""
    client = _get_llm_client()
    response = client.chat.completions.create(
        model=LLM_MODEL,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    return response.choices[0].message.content.strip()


# ==================== State 定义 ====================

class AgentState(TypedDict, total=False):
    # 输入
    topic: str
    platforms: List[str]

    # 中间产物
    research: List[Dict[str, str]]          # web_search 结果
    keywords: List[str]                      # 关键词提取
    outline: str                             # 大纲
    draft: str                               # 通用初稿
    platform_versions: Dict[str, str]        # 平台 -> 改写后的正文
    compliance_results: Dict[str, Dict]      # 平台 -> 合规检查结果
    retry_count: Dict[str, int]              # 平台 -> 重试次数

    # 终稿
    final_outputs: Dict[str, Dict]           # 平台 -> {title, content, hashtags, file_path}

    # 日志
    logs: List[Dict[str, Any]]               # 每步的执行日志,供前端展示


# ==================== 节点函数 ====================

def _log(state: AgentState, step: str, message: str, data: Any = None):
    """追加日志。"""
    if "logs" not in state:
        state["logs"] = []
    entry = {"step": step, "message": message}
    if data is not None:
        entry["data"] = data
    state["logs"].append(entry)


def research_node(state: AgentState) -> AgentState:
    """节点 1:搜索 + 关键词提取。"""
    topic = state["topic"]
    _log(state, "research", f"开始搜索主题: {topic}")

    results = web_search(topic, max_results=5)
    state["research"] = results

    # 把搜索 snippet 拼起来做关键词提取
    all_text = " ".join(r["snippet"] for r in results)
    state["keywords"] = extract_keywords(all_text, top_k=10)

    _log(state, "research", f"搜集到 {len(results)} 条资料,提取关键词: {state['keywords']}")
    return state


def outline_node(state: AgentState) -> AgentState:
    """节点 2:基于搜索结果生成大纲。"""
    topic = state["topic"]
    research = state["research"]
    keywords = state["keywords"]

    _log(state, "outline", "正在生成内容大纲...")

    research_text = "\n".join(f"- {r['title']}: {r['snippet']}" for r in research[:5])

    prompt = f"""你是一位资深内容策划师。请根据以下资料,为主题「{topic}」设计一份内容大纲。

参考资料:
{research_text}

关键词:{', '.join(keywords)}

要求:
1. 大纲包含 1 个引子 + 3-5 个核心要点 + 1 个收尾
2. 每个要点用一句话概括,可以带数字或具体描述
3. 整体逻辑清晰,适合改写成中长篇内容
4. 直接输出大纲,不要解释

输出格式(Markdown):
# 主题:xxx
## 引子
- 一句话场景或痛点

## 核心要点
1. 要点 1: xxx
2. 要点 2: xxx
...

## 结尾
- 一句话收束"""

    outline = _call_llm([{"role": "user", "content": prompt}], temperature=0.6)
    state["outline"] = outline

    _log(state, "outline", "大纲完成", data=outline[:200] + "...")
    return state


def draft_node(state: AgentState) -> AgentState:
    """节点 3:基于大纲写出通用初稿。"""
    topic = state["topic"]
    outline = state["outline"]

    _log(state, "draft", "正在撰写通用初稿...")

    prompt = f"""根据以下大纲,撰写一篇约 600 字的中性通用稿件,主题:{topic}

大纲:
{outline}

要求:
1. 信息密度高,有具体数字、案例或方法
2. 不带任何平台风格(暂时通用)
3. 不要标题党,陈述事实即可
4. 段落短,3-5 行一段
5. 直接输出正文,不要标题"""

    draft = _call_llm([{"role": "user", "content": prompt}], temperature=0.7, max_tokens=1500)
    state["draft"] = draft

    _log(state, "draft", f"初稿完成({len(draft)} 字)")
    return state


def rewrite_node(state: AgentState) -> AgentState:
    """节点 4:对每个目标平台改写。"""
    topic = state["topic"]
    draft = state["draft"]
    platforms = state["platforms"]

    if "platform_versions" not in state:
        state["platform_versions"] = {}
    if "retry_count" not in state:
        state["retry_count"] = {p: 0 for p in platforms}

    for platform in platforms:
        # 已通过合规的不重写
        if state.get("compliance_results", {}).get(platform, {}).get("passed"):
            continue

        meta = get_platform_meta(platform)
        retry = state["retry_count"].get(platform, 0)

        _log(state, "rewrite", f"正在改写为 {meta['name']} 风格...(第 {retry + 1} 次)")

        try:
            style_guide = load_platform_style(platform)
        except ValueError as e:
            _log(state, "rewrite", f"× {platform}: {e}")
            continue

        # 如果是合规重试,加上前一次的失败原因
        compliance_note = ""
        if retry > 0:
            prev_issues = state["compliance_results"].get(platform, {}).get("issues", [])
            compliance_note = "\n\n注意:上一版本存在合规问题,请重点规避:" + "; ".join(
                f"「{i.get('word', '')}」({i.get('reason', '')})" for i in prev_issues
            )

        prompt = f"""你是 {meta['name']} 平台的资深创作者。请把下面这篇通用稿件,
改写成完全符合 {meta['name']} 风格的版本。

主题:{topic}

通用稿件:
---
{draft}
---

平台风格指南:
---
{style_guide}
---
{compliance_note}

直接输出改写后的内容,不要解释。第一行必须是标题(不带 # 号)。"""

        rewritten = _call_llm([{"role": "user", "content": prompt}], temperature=0.8, max_tokens=1500)
        state["platform_versions"][platform] = rewritten

        _log(state, "rewrite", f"✓ {meta['name']} 改写完成({len(rewritten)} 字)")

    return state


def compliance_node(state: AgentState) -> AgentState:
    """节点 5:对每个平台版本做合规检查。"""
    if "compliance_results" not in state:
        state["compliance_results"] = {}

    for platform, content in state["platform_versions"].items():
        # 已通过的不重复检查
        if state["compliance_results"].get(platform, {}).get("passed"):
            continue

        meta = get_platform_meta(platform)
        _log(state, "compliance", f"正在检查 {meta['name']} 版本合规性...")

        result = check_compliance(content, strict=True)
        state["compliance_results"][platform] = result

        if result["passed"]:
            _log(state, "compliance", f"✓ {meta['name']}: 合规通过")
            if result["warnings"]:
                _log(state, "compliance", f"  警告: {len(result['warnings'])} 项(不阻塞)")
        else:
            _log(state, "compliance", f"× {meta['name']}: 发现 {len(result['issues'])} 个问题")
            # 累加重试次数
            state["retry_count"][platform] = state["retry_count"].get(platform, 0) + 1

    return state


def should_continue(state: AgentState) -> str:
    """条件边:决定 compliance 后走 rewrite 还是 finalize。"""
    needs_rewrite = []
    for platform, result in state.get("compliance_results", {}).items():
        if not result["passed"]:
            if state["retry_count"].get(platform, 0) < MAX_COMPLIANCE_RETRY:
                needs_rewrite.append(platform)

    if needs_rewrite:
        return "rewrite"
    return "finalize"


def finalize_node(state: AgentState) -> AgentState:
    """节点 6:终稿处理(标题/hashtag/保存)。"""
    _log(state, "finalize", "进入终稿处理...")

    if "final_outputs" not in state:
        state["final_outputs"] = {}

    for platform, content in state["platform_versions"].items():
        meta = get_platform_meta(platform)

        # 提取第一行作为标题,其余作为正文
        lines = content.strip().split("\n", 1)
        title = lines[0].strip()
        body = lines[1].strip() if len(lines) > 1 else ""

        # 用关键词作 hashtag
        hashtags = state.get("keywords", [])[:5]

        # 保存到本地
        file_path = publish_content(
            platform=platform,
            topic=state["topic"],
            content=body,
            title=title,
            hashtags=hashtags,
        )

        state["final_outputs"][platform] = {
            "title": title,
            "content": body,
            "hashtags": hashtags,
            "file_path": file_path,
            "compliance_passed": state["compliance_results"].get(platform, {}).get("passed", False),
        }

        _log(state, "finalize", f"✓ {meta['name']} 已保存: {Path(file_path).name}")

    _log(state, "finalize", "全部完成")
    return state


# ==================== Graph 构建 ====================

def build_agent():
    """构建并编译 LangGraph 状态机。"""
    workflow = StateGraph(AgentState)

    workflow.add_node("research", research_node)
    workflow.add_node("outline", outline_node)
    workflow.add_node("draft", draft_node)
    workflow.add_node("rewrite", rewrite_node)
    workflow.add_node("compliance", compliance_node)
    workflow.add_node("finalize", finalize_node)

    workflow.add_edge(START, "research")
    workflow.add_edge("research", "outline")
    workflow.add_edge("outline", "draft")
    workflow.add_edge("draft", "rewrite")
    workflow.add_edge("rewrite", "compliance")
    workflow.add_conditional_edges(
        "compliance",
        should_continue,
        {"rewrite": "rewrite", "finalize": "finalize"},
    )
    workflow.add_edge("finalize", END)

    return workflow.compile()


# ==================== CLI 测试 ====================

if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()

    agent = build_agent()

    initial_state: AgentState = {
        "topic": "30 岁前必须养成的 5 个理财习惯",
        "platforms": ["xiaohongshu", "douyin", "wechat"],
    }

    print("启动 Agent...\n")
    final_state = agent.invoke(initial_state)

    print("\n" + "=" * 60)
    print("执行日志:")
    print("=" * 60)
    for log in final_state["logs"]:
        print(f"[{log['step']:12s}] {log['message']}")

    print("\n" + "=" * 60)
    print("终稿:")
    print("=" * 60)
    for platform, output in final_state["final_outputs"].items():
        meta = get_platform_meta(platform)
        print(f"\n--- {meta['name']} ---")
        print(f"标题: {output['title']}")
        print(f"正文:\n{output['content'][:300]}...")
        print(f"标签: {output['hashtags']}")
        print(f"保存到: {output['file_path']}")
