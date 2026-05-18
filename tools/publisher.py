"""
工具 5:内容发布

注意:
本项目不真实调用第三方平台 API(微信公众号/小红书/抖音的官方 API 都需要企业认证)。
此工具的发布操作 = 保存到本地 outputs/ 目录,文件名格式:
    YYYYMMDD_HHMMSS_平台_主题.md

生产环境可在此处接入官方 OpenAPI(如微信公众号草稿箱接口、抖音开放平台)。
"""

from pathlib import Path
from datetime import datetime
import re


_OUTPUTS_DIR = Path(__file__).resolve().parent.parent / "outputs"


def publish_content(platform: str, topic: str, content: str, title: str = "", hashtags: list = None) -> str:
    """
    保存内容到本地 outputs/ 目录,返回文件路径。
    """
    _OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    # 清理主题中的特殊字符,避免文件名问题
    safe_topic = re.sub(r"[^\w一-龥-]", "_", topic)[:30]
    filename = f"{timestamp}_{platform}_{safe_topic}.md"
    file_path = _OUTPUTS_DIR / filename

    body_parts = [
        f"# {title or topic}",
        "",
        f"> 平台: {platform}  |  发布时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        content,
    ]
    if hashtags:
        body_parts.extend(["", "---", "", "Tags: " + " ".join(f"#{t}" for t in hashtags)])

    file_path.write_text("\n".join(body_parts), encoding="utf-8")
    return str(file_path)
