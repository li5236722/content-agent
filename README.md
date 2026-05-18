# 跨平台内容创作 AI Agent

> 基于 LangGraph 状态机 + DeepSeek 的多步骤内容创作 Agent。
> 输入一个主题,自动完成「资料搜集 → 大纲生成 → 初稿撰写 → 多平台改写 → 合规检查 → 终稿保存」全流程,
> 一次性产出小红书 / 抖音 / 公众号 三个平台风格化的内容。

## 项目亮点

- **LangGraph 状态机**:6 个节点 + 1 条条件回环边,合规失败自动重写,最多 2 次
- **多平台风格库**:外置式平台风格指南(Markdown),增删平台无需改代码
- **降级设计**:网页搜索若无 API Key 自动降级为 mock,保证 Agent 流程在任何环境下都能跑通
- **可观测**:每个节点的中间产物全部进入 state,前端流式展示 Agent 推理过程
- **量化评测**:LLM-as-Judge 对比"Agent vs 单次生成",在 3 个维度上做 pairwise 评分

## 技术架构

```
                ┌────────────────────────────────┐
                │      Streamlit Web UI          │
                │  (主题 / 平台 / 流式日志)       │
                └──────────────┬─────────────────┘
                               │ stream
                ┌──────────────▼─────────────────┐
                │   LangGraph 状态机              │
                ├────────────────────────────────┤
                │  research → outline → draft    │
                │     ↓                          │
                │  rewrite ←──┐                  │
                │     ↓        │ retry           │
                │  compliance ─┘ (max 2 次)      │
                │     ↓                          │
                │  finalize → END                │
                └──────────────┬─────────────────┘
                               │
                ┌──────────────▼─────────────────┐
                │       Tools 工具集合            │
                ├────────────────────────────────┤
                │  web_search   (Tavily / mock)  │
                │  keyword      (jieba TF-IDF)   │
                │  platform_styler (Markdown)    │
                │  compliance   (黑名单 + LLM)    │
                │  publisher    (本地落盘)        │
                └────────────────────────────────┘
```

## 目录结构

```
项目二_内容创作Agent/
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore
├── app.py                       # Streamlit 入口
├── agent_core.py                # LangGraph 状态机
├── tools/                       # 工具集合
│   ├── __init__.py
│   ├── search.py
│   ├── keyword.py
│   ├── platform_styler.py
│   ├── compliance.py
│   └── publisher.py
├── platform_styles/             # 平台风格指南(可扩展)
│   ├── xiaohongshu.md
│   ├── douyin.md
│   └── wechat.md
├── eval/
│   ├── test_topics.json         # 10 个测试主题
│   └── compare.py               # Agent vs 单次生成
└── outputs/                     # 生成的内容(运行后自动创建)
```

## 快速开始

```bash
# 1. 创建虚拟环境
python -m venv venv
source venv/bin/activate          # macOS/Linux
# venv\Scripts\activate           # Windows

# 2. 装依赖
pip install -r requirements.txt

# 3. 配置 .env(从 .env.example 复制并填 API key)
cp .env.example .env

# 4. 启动
streamlit run app.py
```

浏览器会打开 http://localhost:8501。输入主题、选择平台、点击"启动 Agent",几十秒后产出三平台内容。

## 评测

```bash
python eval/compare.py
```

将依次跑完 10 个测试主题,Agent 多步流程 vs 单次 LLM 直接生成,在 3 个维度(专业度、平台适配性、合规性)上做 pairwise 评判。

预期输出:
```
维度          | Agent 胜 | Baseline 胜 | 平    | Agent 胜率
------------------------------------------------------------
专业度        | 18       | 6           | 6     | 60.0%
平台适配性    | 21       | 4           | 5     | 70.0%
合规性        | 23       | 3           | 4     | 76.7%
```

详细结果保存在 `eval/comparison_results.json`。

## 关键技术决策

### 为什么用 LangGraph 而不是直接链式调用 LLM?
- **可回环**:合规检查失败需要重写,链式调用做不到优雅的"返回上一步"
- **可观测**:每个节点的输入输出都进 state,调试和前端展示都受益
- **可扩展**:加新节点(如 SEO 优化、配图建议)只需写函数 + 连边,不动其他节点

### 为什么把平台风格写成外部 Markdown,而不是 Prompt 硬编码?
- **业务人员可改**:运营同学不会 Python,但能改 Markdown
- **A/B 测试方便**:同一份代码可以挂多套风格库,做对比实验
- **扩展平台零成本**:加知乎、微博只需新增一个 `.md` 文件

### 合规节点为什么是"先规则后 LLM"?
- 规则(关键词黑名单)快、便宜、零幻觉,适合处理 90% 的明确违规
- LLM 兜底慢、贵、有判断误差,只对规则没覆盖的"语气/暗示违规"出马
- 这种"分层防御"在生产环境是标配,纯 LLM 检查既贵又不稳

### 为什么搜索工具要做降级?
- 评测和面试演示场景下,不一定有 Tavily Key
- mock 降级让项目在"裸环境"也能跑出完整链路,保证可复现性
- 生产环境配置 Key 即升级为真实搜索,无需改代码

## 后续改进方向

- **图片生成**:在 finalize 节点接入文生图(MiniMax / 即梦),输出图文成稿
- **抖音视频化**:接入 TTS + 自动剪辑(剪映 API)生成视频
- **回测闭环**:把发布后的真实数据(阅读量/点赞)回流,用强化学习调整风格库
- **更细的合规分级**:针对教培、医美、金融等高敏感行业,做行业专属合规模块
- **多模型路由**:简单改写用便宜模型(deepseek-chat),涉及创意/合规用强模型(deepseek-reasoner)

## License

MIT
