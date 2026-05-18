"""
Streamlit 前端 —— 内容创作 AI Agent 演示

启动:streamlit run app.py
"""

import os
import time
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from agent_core import build_agent, AgentState
from tools.platform_styler import get_platform_meta, list_platforms


# ==================== 页面配置 ====================

st.set_page_config(
    page_title="跨平台内容创作 AI Agent",
    page_icon="✍️",
    layout="wide",
)


# ==================== 校验 ====================

if not any(os.environ.get(k) for k in ("LLM_API_KEY", "DEEPSEEK_API_KEY", "XAI_API_KEY")):
    st.error("⚠️ 未配置 LLM API Key")
    st.markdown(
        "请在项目根目录创建 `.env` 文件:\n"
        "```\n"
        "LLM_API_KEY=sk-xxxxxxxxx\n"
        "LLM_BASE_URL=https://api.deepseek.com/v1\n"
        "LLM_MODEL=deepseek-chat\n"
        "```"
    )
    st.stop()


# ==================== 初始化 Agent(缓存) ====================

@st.cache_resource
def get_agent():
    return build_agent()


agent = get_agent()


# ==================== 左侧:输入区 ====================

with st.sidebar:
    st.title("✍️ 内容生成器")
    st.caption("基于 LangGraph 状态机 + DeepSeek")

    topic = st.text_area(
        "主题/选题",
        value="30 岁前必须养成的 5 个理财习惯",
        height=80,
        help="一句话描述你想写什么。越具体越好。",
    )

    available = list_platforms()
    if not available:
        st.error("⚠️ 未找到平台风格指南")
        st.stop()

    platforms = st.multiselect(
        "目标平台(可多选)",
        options=available,
        default=available,
        format_func=lambda x: f"{get_platform_meta(x)['name']}",
    )

    st.divider()

    run = st.button(
        "🚀 启动 Agent",
        type="primary",
        use_container_width=True,
        disabled=not (topic.strip() and platforms),
    )

    st.divider()
    st.caption("**Agent 流程**")
    st.markdown(
        "1. 🔍 资料搜集  \n"
        "2. 📋 大纲生成  \n"
        "3. ✏️ 初稿撰写  \n"
        "4. 🎨 多平台改写  \n"
        "5. ⚖️ 合规检查(可回环)  \n"
        "6. 📦 终稿保存"
    )


# ==================== 主区:执行 + 展示 ====================

st.title("跨平台内容创作 AI Agent")
st.caption(
    "输入一个主题,Agent 会自动完成"
    "「资料搜集 → 大纲 → 初稿 → 多平台改写 → 合规检查 → 终稿」全流程"
)

if "history" not in st.session_state:
    st.session_state.history = []

if run:
    initial_state: AgentState = {
        "topic": topic.strip(),
        "platforms": platforms,
    }

    progress_box = st.container()
    with progress_box:
        st.subheader("⚙️ 执行进度")
        log_placeholder = st.empty()

    final_state = None
    logs_so_far = []

    try:
        with st.spinner("Agent 运行中..."):
            # LangGraph 支持 stream 模式,可以逐节点回调
            for event in agent.stream(initial_state):
                # event = {node_name: state_after_node}
                for node_name, state in event.items():
                    if state.get("logs"):
                        logs_so_far = state["logs"]
                        # 实时更新日志展示
                        log_text = "\n".join(
                            f"`[{log['step']:10s}]` {log['message']}"
                            for log in logs_so_far
                        )
                        log_placeholder.markdown(log_text)
                    final_state = state

        st.success(f"✅ Agent 执行完成,共 {len(logs_so_far)} 个步骤")
    except Exception as e:
        st.error(f"❌ 执行出错: {e}")
        st.stop()

    if final_state and final_state.get("final_outputs"):
        st.divider()
        st.subheader("📦 最终产出")

        # 大纲(可折叠)
        with st.expander("📋 查看大纲"):
            st.markdown(final_state.get("outline", "(无)"))

        # 初稿(可折叠)
        with st.expander("✏️ 查看通用初稿"):
            st.markdown(final_state.get("draft", "(无)"))

        # 多平台 tab
        tabs = st.tabs([
            f"{get_platform_meta(p)['name']}"
            for p in final_state["platforms"]
        ])

        for tab, platform in zip(tabs, final_state["platforms"]):
            with tab:
                output = final_state["final_outputs"].get(platform)
                if not output:
                    st.warning("该平台未生成内容")
                    continue

                # 合规状态
                if output["compliance_passed"]:
                    st.success("✓ 合规检查通过")
                else:
                    st.warning("⚠️ 合规检查未完全通过(已达重试上限)")

                col1, col2 = st.columns([3, 1])
                with col1:
                    st.markdown(f"### {output['title']}")
                    st.markdown(output["content"])
                    if output["hashtags"]:
                        st.caption("标签:" + " ".join(f"`#{h}`" for h in output["hashtags"]))
                with col2:
                    st.caption("📊 统计")
                    st.metric("字数", len(output["content"]))
                    st.metric("标签数", len(output["hashtags"]))
                    st.code(Path(output["file_path"]).name, language="text")

        # 加入历史
        st.session_state.history.append({
            "topic": topic,
            "platforms": platforms,
            "timestamp": time.strftime("%H:%M:%S"),
            "final_outputs": final_state["final_outputs"],
        })

# ==================== 历史记录 ====================

if st.session_state.history and not run:
    st.divider()
    st.subheader("📚 本次会话历史")
    for i, h in enumerate(reversed(st.session_state.history[-5:]), 1):
        with st.expander(f"{h['timestamp']} - {h['topic']}"):
            for p, o in h["final_outputs"].items():
                meta = get_platform_meta(p)
                st.markdown(f"**{meta['name']}**: {o['title']}")
                st.caption(f"保存到: `{Path(o['file_path']).name}`")
