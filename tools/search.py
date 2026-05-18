"""
工具 1:网页搜索

策略:
- 如果配置了 TAVILY_API_KEY,使用 Tavily(LangChain 生态最常用的搜索引擎)
- 否则降级为 mock,返回主题相关的"假装搜索结果",仍能保证 Agent 流程跑通
"""

import os
from typing import List, Dict


def web_search(query: str, max_results: int = 5) -> List[Dict[str, str]]:
    """搜索网页,返回 [{title, url, snippet}, ...]"""
    tavily_key = os.environ.get("TAVILY_API_KEY")

    if tavily_key:
        return _search_with_tavily(query, max_results, tavily_key)
    else:
        return _mock_search(query, max_results)


def _search_with_tavily(query: str, max_results: int, api_key: str) -> List[Dict[str, str]]:
    """调用 Tavily 真实搜索接口。"""
    try:
        from tavily import TavilyClient
        client = TavilyClient(api_key=api_key)
        result = client.search(query=query, max_results=max_results, include_answer=False)
        return [
            {
                "title": r.get("title", ""),
                "url": r.get("url", ""),
                "snippet": r.get("content", "")[:300],
            }
            for r in result.get("results", [])
        ]
    except Exception as e:
        # 真实搜索失败时降级为 mock
        return _mock_search(query, max_results, error_note=f"Tavily 调用失败,降级为 mock: {e}")


def _mock_search(query: str, max_results: int, error_note: str = "") -> List[Dict[str, str]]:
    """
    Mock 搜索:返回基于关键词的模板结果,确保下游 Agent 流程能继续。
    生产环境应配置 TAVILY_API_KEY 启用真实搜索。
    """
    mock_results = [
        {
            "title": f"{query} —— 行业观察",
            "url": "https://example.com/article1",
            "snippet": f"关于「{query}」的综合分析:近期相关话题热度持续上升,核心关注点包括用户痛点、市场规模、典型案例等。本文从多个维度展开讨论。",
        },
        {
            "title": f"如何看待{query}的发展趋势",
            "url": "https://example.com/article2",
            "snippet": f"专家观点:{query}正在经历快速演变,主要驱动力包括技术进步、政策支持与消费者认知提升。预计未来 3-5 年将持续增长。",
        },
        {
            "title": f"{query}相关:用户调研报告",
            "url": "https://example.com/article3",
            "snippet": f"针对{query}的 1000 份用户问卷显示:72% 受访者表示有相关需求,主要场景集中在日常使用与高频应用环节,购买决策影响因素包括价格、口碑与品牌信任度。",
        },
        {
            "title": f"专家解读:{query}的常见误区",
            "url": "https://example.com/article4",
            "snippet": f"业内从业者指出,公众对{query}存在几个常见误解:1)认为门槛过高;2)忽视长期价值;3)缺乏系统化方案。本文逐一澄清。",
        },
        {
            "title": f"案例分析:{query}的成功实践",
            "url": "https://example.com/article5",
            "snippet": f"通过 3 个真实案例展示{query}的落地实践:某用户在 90 天内实现目标,核心方法包括拆解步骤、量化指标、持续迭代。",
        },
    ]
    results = mock_results[:max_results]
    if error_note:
        results[0]["snippet"] = f"[{error_note}] " + results[0]["snippet"]
    return results
