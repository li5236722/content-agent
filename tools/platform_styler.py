"""
工具 3:平台风格库加载器

读取 platform_styles/*.md,把规则注入 Prompt
"""

from pathlib import Path
from typing import Dict, List


_STYLES_DIR = Path(__file__).resolve().parent.parent / "platform_styles"


def list_platforms() -> List[str]:
    """列出支持的平台。"""
    if not _STYLES_DIR.exists():
        return []
    return sorted(p.stem for p in _STYLES_DIR.glob("*.md"))


def load_platform_style(platform: str) -> str:
    """读取指定平台的风格指南,返回 Markdown 文本(供 Prompt 使用)。"""
    path = _STYLES_DIR / f"{platform}.md"
    if not path.exists():
        available = list_platforms()
        raise ValueError(f"未找到平台 '{platform}' 的风格指南。可用平台: {available}")
    return path.read_text(encoding="utf-8")


def get_platform_meta(platform: str) -> Dict[str, str]:
    """返回平台的元信息(中文名、用途)。"""
    META = {
        "xiaohongshu": {"name": "小红书", "use": "种草、生活方式、消费决策"},
        "douyin": {"name": "抖音", "use": "短视频脚本、强钩子开头"},
        "wechat": {"name": "微信公众号", "use": "深度长文、品牌建设"},
        "zhihu": {"name": "知乎", "use": "专业回答、行业分析"},
    }
    return META.get(platform, {"name": platform, "use": "通用"})
