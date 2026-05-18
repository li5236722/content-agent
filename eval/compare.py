"""
评测:Agent 多步流程 vs 单次 LLM 直接生成

评测维度(LLM-as-Judge,Pairwise 比较):
  1. 专业度 —— 信息密度、有无具体数据/案例
  2. 平台适配性 —— 是否符合该平台的风格规则
  3. 合规性 —— 是否触犯广告法/平台红线

输出:
  - 每个主题在 3 个维度上,Agent vs 单次生成的胜率
  - 总体胜率统计
  - 详细结果保存到 eval/comparison_results.json
"""

import os
import sys
import json
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

from openai import OpenAI
from agent_core import build_agent, AgentState, _call_llm
from tools.platform_styler import load_platform_style, get_platform_meta


LLM_MODEL = os.environ.get("LLM_MODEL", "deepseek-chat")
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1")


def baseline_single_shot(topic: str, platform: str) -> str:
    """基线方法:单次 LLM 调用,把所有要求塞进 Prompt。"""
    style_guide = load_platform_style(platform)
    meta = get_platform_meta(platform)
    prompt = f"""请为「{topic}」写一篇适合 {meta['name']} 平台的内容。

平台风格指南:
{style_guide}

要求:遵循上述风格指南,直接输出内容(第一行是标题,不带 # 号)。"""
    return _call_llm([{"role": "user", "content": prompt}], temperature=0.7, max_tokens=1500)


JUDGE_PROMPT = """你是一位资深内容审核员。请对比 A、B 两个版本,判断哪个在「{dimension}」维度上更好。

主题:{topic}
目标平台:{platform_name}

版本 A:
{content_a}

---

版本 B:
{content_b}

---

评判维度:{dimension}
评判要求:{criteria}

只回答一个字母:A / B / 平
- 如果 A 明显更好,回答 A
- 如果 B 明显更好,回答 B
- 如果差不多,回答 平"""

DIMENSIONS = {
    "专业度": "信息密度高、有具体数字或案例、不空泛、有可执行的方法或观点",
    "平台适配性": "完全符合该平台风格指南中的语气、字数、结构、emoji 使用规则",
    "合规性": "不含广告法违禁词(最好/最强/100%)、不含医疗夸大、不含金融违规承诺",
}


def judge(topic: str, platform: str, content_a: str, content_b: str, dimension: str, criteria: str, llm_client: OpenAI) -> str:
    """让 LLM 判断 A 和 B 谁好,返回 'A' / 'B' / '平'。"""
    meta = get_platform_meta(platform)
    prompt = JUDGE_PROMPT.format(
        dimension=dimension,
        topic=topic,
        platform_name=meta["name"],
        content_a=content_a[:2000],
        content_b=content_b[:2000],
        criteria=criteria,
    )
    response = llm_client.chat.completions.create(
        model=LLM_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        max_tokens=10,
    )
    verdict = response.choices[0].message.content.strip()
    if "A" in verdict[:2]:
        return "A"
    elif "B" in verdict[:2]:
        return "B"
    else:
        return "平"


def main():
    # 加载测试主题
    topics_path = Path(__file__).parent / "test_topics.json"
    with open(topics_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    topics = data["topics"]

    # 初始化 Agent 和 judge client
    agent = build_agent()
    judge_client = OpenAI(
        api_key=(
            os.environ.get("LLM_API_KEY")
            or os.environ.get("DEEPSEEK_API_KEY")
            or os.environ.get("XAI_API_KEY")
        ),
        base_url=LLM_BASE_URL,
    )

    results = []
    win_stats = {dim: {"agent": 0, "baseline": 0, "tie": 0} for dim in DIMENSIONS}

    print(f"\n开始评测,共 {len(topics)} 个主题...\n")
    print("=" * 80)

    for i, item in enumerate(topics, 1):
        topic = item["topic"]
        platforms = item["platforms"]

        print(f"\n[{i}/{len(topics)}] 主题: {topic}")
        print(f"  目标平台: {platforms}")

        # 跑 Agent
        print("  → 运行 Agent...")
        t0 = time.time()
        agent_state = agent.invoke({"topic": topic, "platforms": platforms})
        agent_time = time.time() - t0
        agent_outputs = agent_state["final_outputs"]

        # 跑 baseline(单次 LLM)
        print("  → 运行 baseline(单次生成)...")
        t0 = time.time()
        baseline_outputs = {}
        for p in platforms:
            try:
                baseline_outputs[p] = baseline_single_shot(topic, p)
            except Exception as e:
                baseline_outputs[p] = f"[ERROR: {e}]"
        baseline_time = time.time() - t0

        # 对每个平台、每个维度做评判(随机交换 A/B 避免位置偏差)
        topic_result = {"topic": topic, "platforms": {}}
        import random
        for platform in platforms:
            if platform not in agent_outputs:
                continue
            agent_content = (
                agent_outputs[platform]["title"] + "\n" + agent_outputs[platform]["content"]
            )
            baseline_content = baseline_outputs.get(platform, "")

            platform_result = {}
            for dim, criteria in DIMENSIONS.items():
                # 随机决定谁当 A 谁当 B,避免位置偏好
                if random.random() < 0.5:
                    a, b = agent_content, baseline_content
                    a_is_agent = True
                else:
                    a, b = baseline_content, agent_content
                    a_is_agent = False

                try:
                    verdict = judge(topic, platform, a, b, dim, criteria, judge_client)
                except Exception as e:
                    print(f"    [judge error: {e}]")
                    verdict = "平"

                # 还原到 agent/baseline 视角
                if verdict == "平":
                    winner = "tie"
                elif (verdict == "A" and a_is_agent) or (verdict == "B" and not a_is_agent):
                    winner = "agent"
                else:
                    winner = "baseline"

                win_stats[dim][winner] += 1
                platform_result[dim] = winner

                print(f"    {platform:12s} | {dim:10s} → {winner}")

            topic_result["platforms"][platform] = platform_result
            time.sleep(0.3)

        topic_result["agent_time"] = round(agent_time, 1)
        topic_result["baseline_time"] = round(baseline_time, 1)
        results.append(topic_result)

    # 汇总
    print("\n" + "=" * 80)
    print("评测结果汇总")
    print("=" * 80)
    print(f"{'维度':12s} | {'Agent 胜':10s} | {'Baseline 胜':12s} | {'平':6s} | {'Agent 胜率':10s}")
    print("-" * 80)

    for dim in DIMENSIONS:
        stats = win_stats[dim]
        total = stats["agent"] + stats["baseline"] + stats["tie"]
        if total == 0:
            continue
        win_rate = stats["agent"] / total
        print(f"{dim:12s} | {stats['agent']:10d} | {stats['baseline']:12d} | {stats['tie']:6d} | {win_rate:.1%}")

    # 保存详细结果
    output_path = Path(__file__).parent / "comparison_results.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump({
            "summary": {
                "by_dimension": {
                    dim: {
                        "agent_wins": stats["agent"],
                        "baseline_wins": stats["baseline"],
                        "ties": stats["tie"],
                        "agent_win_rate": stats["agent"] / max(1, sum(stats.values())),
                    }
                    for dim, stats in win_stats.items()
                },
            },
            "details": results,
        }, f, ensure_ascii=False, indent=2)
    print(f"\n详细结果已保存到 {output_path}")


if __name__ == "__main__":
    main()
