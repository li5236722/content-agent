"""
工具 2:关键词提取

策略:jieba 分词 + TF-IDF 抽取核心关键词
用途:供 Agent 在改写阶段选择平台标签、hashtag、SEO 关键词
"""

from typing import List
import jieba.analyse


def extract_keywords(text: str, top_k: int = 10) -> List[str]:
    """从文本中抽取 top_k 个关键词(按 TF-IDF 排序)。"""
    if not text or not text.strip():
        return []
    # allowPOS 限制词性:n=名词, vn=动名词, v=动词, eng=英文(常见于品牌)
    keywords = jieba.analyse.extract_tags(
        text,
        topK=top_k,
        withWeight=False,
        allowPOS=("n", "nr", "ns", "nt", "nz", "vn", "v", "eng"),
    )
    return list(keywords)
