"""用户兴趣画像：把“勾选的兴趣”和“实际行为”合成为推荐权重。

权重组成：
- 用户明确勾选的方向：基础权重 1.0；
- 用户点击「感兴趣」：相关方向 +3.0（同一项目只加一次）；
- 打开项目网页：+1.0；
- 详情窗口展示项目：+0.25；
- 提问/深挖：相关方向 +1.5。

学习到的权重保存在 settings 表的 learned_interest_weights 中。
另外，AI 会生成一段简短的兴趣摘要，保存在 interest_summary 中，
供下一次生成推荐理由时参考。数值排序不依赖 AI 返回的 JSON，更稳定。
"""
import re
from typing import Dict, Iterable, List

from . import config, interest_rules

EXPLICIT_WEIGHT = 1.0
MAX_LEARNED_WEIGHT = 12.0
ACTION_WEIGHTS = {
    "like": 3.0,
    "open": 1.0,
    "ask": 1.5,
    "view": 0.25,
}
LEARNED_WEIGHTS_KEY = "learned_interest_weights"
SUMMARY_KEY = "interest_summary"


class UserProfile:
    def __init__(self, storage):
        self.storage = storage

    # ---------- 显式兴趣 ----------
    def get_interests(self) -> List[str]:
        """返回经过清洗、去重并保持选项顺序的兴趣标签。"""
        raw = self.storage.get_interests()
        if not isinstance(raw, list):
            return []
        selected = set()
        for item in raw:
            if isinstance(item, str) and item in config.INTEREST_OPTIONS:
                selected.add(item)
        return [label for label in config.INTEREST_OPTIONS if label in selected]

    def set_interests(self, interests: Iterable[str]) -> None:
        """只保存受支持的标签，并自动去重。"""
        selected = set()
        for item in interests or []:
            if isinstance(item, str) and item in config.INTEREST_OPTIONS:
                selected.add(item)
        ordered = [label for label in config.INTEREST_OPTIONS if label in selected]
        self.storage.set_interests(ordered)

    # ---------- 行为与学习权重 ----------
    def _load_learned_weights(self) -> Dict[str, float]:
        raw = self.storage.get_setting(LEARNED_WEIGHTS_KEY, {})
        if not isinstance(raw, dict):
            return {}
        result: Dict[str, float] = {}
        for label, value in raw.items():
            if label not in config.INTEREST_OPTIONS or isinstance(value, bool):
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if number > 0:
                result[label] = min(number, MAX_LEARNED_WEIGHT)
        return result

    def _add_weights(self, labels: Iterable[str], delta: float) -> None:
        """给命中的方向增加学习权重，并限制最大值防止无限增长。"""
        learned = self._load_learned_weights()
        changed = False
        for label in labels:
            if label not in config.INTEREST_OPTIONS or delta <= 0:
                continue
            learned[label] = min(MAX_LEARNED_WEIGHT, learned.get(label, 0.0) + delta)
            changed = True
        if changed:
            self.storage.set_setting(LEARNED_WEIGHTS_KEY, learned)

    def weights(self) -> Dict[str, float]:
        """返回推荐器使用的总权重：显式兴趣 + 行为学习。"""
        learned = self._load_learned_weights()
        result: Dict[str, float] = {}
        for label in self.get_interests():
            result[label] = EXPLICIT_WEIGHT
        for label, value in learned.items():
            result[label] = result.get(label, 0.0) + value
        return result

    def record_repo(self, repo, action: str) -> bool:
        """记录一次与具体项目相关的行为，并更新兴趣权重。

        返回值表示是否新增了行为记录。「感兴趣」使用唯一记录，
        所以重复点击不会重复增加权重。
        """
        if action not in ACTION_WEIGHTS:
            raise ValueError(f"不支持的行为类型：{action}")
        added = self.storage.record_action(repo.name, action, unique=(action == "like"))
        if added:
            labels = interest_rules.matching_labels(repo)
            self._add_weights(labels, ACTION_WEIGHTS[action])
        return added

    def mark_interested(self, repo) -> bool:
        """标记“感兴趣”；已经标记过时返回 False。"""
        return self.record_repo(repo, "like")

    def is_interested(self, repo_name: str) -> bool:
        return self.storage.has_action(repo_name, "like")

    def record_view(self, repo) -> bool:
        """记录用户看到了某个推荐项目的详情卡片，属于弱信号。"""
        return self.record_repo(repo, "view")

    def record_question(self, question: str, repos=()) -> List[str]:
        """记录提问，并把问题中提到的项目/兴趣词转成画像信号。"""
        question = (question or "").strip()
        if not question:
            return []
        self.storage.record_action("__chat__", "ask")

        mentioned: List[str] = []
        lower_question = question.lower()
        for repo in repos:
            full_name = repo.name.lower()
            short_name = full_name.rsplit("/", 1)[-1]
            pattern = rf"(?<![a-z0-9_-]){re.escape(short_name)}(?![a-z0-9_-])"
            if full_name in lower_question or (
                len(short_name) >= 3 and re.search(pattern, lower_question)
            ):
                if self.record_repo(repo, "ask"):
                    mentioned.append(repo.name)

        # 即使没有点名项目，直接讨论某个技术方向也说明用户对它感兴趣。
        self._add_weights(interest_rules.labels_in_text(question), ACTION_WEIGHTS["ask"])
        return mentioned

    def record(self, repo_name: str, action: str) -> bool:
        """只记录行为、不更新权重的底层接口（保留给调试或未来扩展）。"""
        return self.storage.record_action(repo_name, action)

    def stats(self) -> dict:
        """返回按项目统计的原始行为计数。"""
        return self.storage.action_stats()

    # ---------- AI 兴趣摘要 ----------
    def get_summary(self) -> str:
        value = self.storage.get_setting(SUMMARY_KEY, "")
        return value.strip() if isinstance(value, str) else ""

    def set_summary(self, text: str) -> None:
        if not isinstance(text, str):
            return
        clean = text.strip()
        if clean:
            self.storage.set_setting(SUMMARY_KEY, clean[:1500])

    def ai_snapshot(self) -> dict:
        """整理一份紧凑的数据交给 AI 生成兴趣摘要，不包含 API Key 等敏感信息。"""
        stats = self.storage.action_stats()
        # 只取最近/最活跃的一部分项目，避免画像提示词无限增长。
        active = sorted(
            ((name, counts) for name, counts in stats.items() if name != "__chat__"),
            key=lambda item: sum(item[1].values()),
            reverse=True,
        )[:30]
        return {
            "interests": self.get_interests(),
            "weights": {k: round(v, 2) for k, v in self.weights().items()},
            "active_repos": {name: counts for name, counts in active},
        }

    @staticmethod
    def interest_options() -> List[str]:
        """返回可选的兴趣方向标签。"""
        return list(config.INTEREST_OPTIONS)
