"""Worked examples of observable goals, tasks and criteria. These are design suggestions."""

from collections import Counter
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from .knowledge_models import KnowledgePassage


class Example(NamedTuple):
    goal: str
    activities: dict[str, str]
    task: str
    criterion: str
    sources: tuple[str, ...]


EXAMPLES = {
    "summer-quatrain": [
        Example("正确、流利地诵读，读出自己的理解。",
                {"reading": "比较两遍诵读", "evidence": "对照与重读"},
                "选择一句诗，比较两种读法，再读给同伴听。",
                "读音准确，停顿连贯，能说明自己为什么选择这样的重音或停顿。",
                ("chinese-2022:reading-aloud",)),
        Example("依据一个词句解释诗意与朗读处理的联系。",
                {"reading": "离堂核对", "evidence": "提交与反馈"},
                "在卡片上写下所选词句、自己的理解和读法，也可口述。",
                "所引词句能在诗中找到，解释与读法相符。接受有文本依据的不同理解。",
                ("chinese-2022:poetry",)),
    ],
    "linear-equation": [
        Example("用未知数和方程表示票价问题中的等量关系。",
                {"context": "由等量关系列式", "balance": "把图示转为符号"},
                "写出三张同价票加一次服务费 6 元共 36 元的等量关系，说明各项含义。",
                "设每张票价为 x 元，列出 3x + 6 = 36 或等价方程，能解释服务费只计一次。",
                ("math-2022:equation-meaning",)),
        Example("用等式的性质解释一次等价变形。",
                {"context": "求解与双重检验", "balance": "解释、回代、检验"},
                "求解票价方程并解释从 3x + 6 = 36 到 3x = 30 的根据。",
                "能说明两边同时减去 6 仍相等，求得每张票价 10 元。",
                ("math-2022:linear-equation",)),
        Example("回代检验，并解释答案在新情境中是否合理。",
                {"context": "独立迁移", "balance": "迁移到新题"},
                "四盒同价物品加包装费 4 元共 28 元。求每盒价格并回代检验。",
                "写出 4 × 6 + 4 = 28，说明 6 元是每盒价格，四盒与包装费合计符合题意。",
                ("math-2022:equation-check",)),
    ],
    "directions": [
        Example("用英语问清目的地并给出两步指令。",
                {"map": "互补地图交换", "roleplay": "三人轮换练习"},
                "轮流问路与指路，记录同伴在哪一步需要追问。",
                "能说清地点和两个方向动作，遇到歧义能澄清或修正。",
                ("english-2022:english-language",)),
        Example("根据同伴画出的路线检查指令。",
                {"map": "换图独立检验", "roleplay": "新路线表达"},
                "在新图上圈出听到的目的地并与指路者核对。",
                "能指出决定转向的一条指令，终点有偏差时能说明需要修改之处。",
                ("english-2022:english-language", "english-2022:english-assessment")),
    ],
    "neighborhood-map": [
        Example("用图上的两条信息比较步行路线。",
                {"map-reading": "比较两条路线", "map-redesign": "绘制并交流路线"},
                "标记两条路线，结合图例或比例尺说明差别。",
                "能在图上定位两项依据，区分已知信息与还需查证的条件。",
                ("geography-2022:integrated-thinking",)),
        Example("根据使用者需求调整路线并说明取舍。",
                {"map-reading": "提交独立建议", "map-redesign": "解释改动"},
                "改换使用者条件，说明原方案是否需要调整。",
                "选择与需求相符，能用图上信息解释一项保留或改动的理由。",
                ("geography-2022:human-environment", "geography-2022:integrated-thinking")),
    ],
    "paper-bridge": [
        Example("设计可比较的测试并记录两次承载数量。",
                {"compare": "重复测试", "redesign": "测试与修改"},
                "提交两种纸桥的图样和每次测试的原始记录。",
                "写出一个改变的条件、两个相同的条件和两次承载数量，保留异常数据。",
                ("science-2022:inquiry",)),
        Example("用实测记录解释改进方案。",
                {"compare": "从记录到解释", "redesign": "用证据说明改进"},
                "对照两组数据说明一处改动，并提出还要检验的问题。",
                "结论能由记录支持，未观察到提升时也如实说明并提出下一次测试条件。",
                ("science-2022:inquiry",)),
    ],
}


def worked_alignments(db: Session, key: str, path: str, evidence: dict) -> list[dict]:
    ids = {item["passage"]["id"] for item in evidence["references"]}
    lookup = dict(db.execute(select(KnowledgePassage.entry_key, KnowledgePassage.id)
                             .where(KnowledgePassage.id.in_(ids))).all())
    return [
        {"goal": item.goal, "activity": item.activities[path], "task": item.task, "criterion": item.criterion,
         "passage_ids": [lookup["official:" + source] for source in item.sources if "official:" + source in lookup]}
        for item in EXAMPLES[key]
    ]


def pending_reviews(before: dict, after: dict, previous: list[int]) -> list[int]:
    """Carry review requests across autosaves, including rows moved by a deletion."""
    pending = []
    context_changed = any(before[k] != after[k] for k in ("goals", "assessment", "grade", "school_system"))
    for i, row in enumerate(after["alignments"]):
        if not row["passage_ids"]:
            continue
        same = [j for j, old in enumerate(before["alignments"]) if old == row]
        activity = row["activity"]
        old_steps = [step for step in before["activities"] if step["name"] == activity]
        new_steps = [step for step in after["activities"] if step["name"] == activity]
        if same:
            changed = any(j in previous for j in same) or old_steps != new_steps
        else:
            changed = any(set(old["passage_ids"]).intersection(row["passage_ids"])
                          for old in before["alignments"])
        if changed or (same and context_changed):
            pending.append(i)
    return pending


def check_alignments(data: dict, evidence: dict) -> list[dict]:
    activities = Counter(step["name"] for step in data["activities"] if step["name"])
    links = {}
    for index, ref in enumerate(evidence["references"]):
        links.setdefault(ref["passage"]["id"], []).append(index)
    results = []
    for row in data["alignments"]:
        warnings = []
        if not all((row["goal"], row["task"], row["criterion"])):
            warnings.append("请补齐目标、评价任务和达成判据。")
        if not activities[row["activity"]]:
            warnings.append("找不到对应活动，请选择当前课堂环节。")
        elif activities[row["activity"]] > 1:
            warnings.append("课堂环节重名，请为活动分别命名后重新关联。")
        indexes = []
        for pid in row["passage_ids"]:
            candidates = links.get(pid, [])
            if not candidates:
                warnings.append("所选摘录已不在本教案中，请重新关联。")
                continue
            # One passage may support several uses. Prefer its goal-specific rationale.
            position = next((i for i in candidates if "教学目标" in evidence["references"][i]["use"]), candidates[0])
            indexes.append(position)
            ref = evidence["references"][position]
            if ref["status"] != "verified" or ref.get("access") == "unavailable":
                warnings.append("关联原文需要复核，请检查版本、效力或可访问性。")
        if not indexes:
            warnings.append("该目标暂无直接原文依据。")
        if len(results) in evidence.get("pending_goals", []):
            warnings.append("目标、活动或评价有改动，请重新核对与原文的关系。")
        results.append({"references": indexes, "warnings": list(dict.fromkeys(warnings))})
    return results
