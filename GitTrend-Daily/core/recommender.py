"""推荐逻辑。

默认规则：总榜前 N 名 + 兴趣/行为画像相关的 M 个。
如果符合条件的项目不足，就按榜单顺序补足到 N+M（去重），
因此默认总会尽量给出 5 个项目，而不是在用户跳过兴趣选择时只剩 3 个。
"""
from typing import Dict, List, Optional

from . import config, interest_rules
from .ai_client import AIClient
from .user_profile import UserProfile

_UNSET = object()


class Recommender:
    def __init__(self, storage, ai_client: AIClient = None, profile: UserProfile = None):
        self.storage = storage
        self.ai = ai_client
        self.profile = profile or UserProfile(storage)

    def _counts(self) -> tuple[int, int]:
        """读取配置；即使数据库里有旧版写入的非法值，也退回默认值。"""
        top_value = self.storage.get_setting("top_count", config.DEFAULT_TOP_COUNT)
        interest_value = self.storage.get_setting(
            "interest_count", config.DEFAULT_INTEREST_COUNT
        )
        return config.normalize_recommend_counts(top_value, interest_value)

    def _interests(self) -> List[str]:
        return self.profile.get_interests()

    def _matches_interest(self, repo, interests: List[str]) -> bool:
        """判断项目是否命中给定方向中的任意一个。"""
        return any(interest_rules.repo_matches_interest(repo, label) for label in interests)

    def recommend(self, repos, weights: Optional[Dict[str, float]] = None) -> List:
        """从全部热门项目中挑选推荐列表。

        权重来自 UserProfile：显式兴趣 + 点击/提问等行为。
        weights 可由调用方传入快照，避免后台线程反复读取数据库。
        """
        if not repos:
            return []

        top_count, interest_count = self._counts()
        if weights is None:
            weights = self.profile.weights()

        # 先按仓库名去重，保持 GitHub 榜单原有顺序。
        unique = []
        seen_names = set()
        for repo in repos:
            if not repo.name or repo.name in seen_names:
                continue
            unique.append(repo)
            seen_names.add(repo.name)

        target_total = min(len(unique), top_count + interest_count)
        result = []
        selected = set()

        # 1. 总榜前 N 名
        for repo in unique[:top_count]:
            result.append(repo)
            selected.add(repo.name)

        # 2. 兴趣方向：在剩余项目里按画像得分选出前 M 个。
        #    得分相同则保持榜单顺序（index 越小越靠前）。
        if interest_count > 0 and weights:
            scored = []
            for index, repo in enumerate(unique[top_count:]):
                labels = interest_rules.matching_labels(repo)
                score = sum(weights.get(label, 0.0) for label in labels)
                if score > 0:
                    scored.append((-score, index, repo))
            scored.sort(key=lambda item: (item[0], item[1]))
            for _, _, repo in scored[:interest_count]:
                result.append(repo)
                selected.add(repo.name)

        # 3. 不足 N+M 时，用榜单后续项目补齐，保证安静地给出完整推荐。
        for repo in unique:
            if len(result) >= target_total:
                break
            if repo.name not in selected:
                result.append(repo)
                selected.add(repo.name)

        return result

    def local_reason(self, repo, weights: Optional[Dict[str, float]] = None) -> str:
        """不调用 AI 的兜底推荐理由。"""
        if weights is None:
            weights = self.profile.weights()
        matched = [
            label
            for label in interest_rules.matching_labels(repo)
            if weights.get(label, 0.0) > 0
        ]
        prefix = f"命中你的兴趣：{'、'.join(matched[:2])}。" if matched else ""
        return (
            f"{prefix}{repo.name} 本周新增 {repo.stars_this_week} 个 star，"
            f"主要使用 {repo.language}，值得关注。"
        )

    def reason_for(self, repo, weights: Optional[Dict[str, float]] = None,
                   profile_summary: Optional[str] = None, ai_client=_UNSET) -> str:
        """生成推荐理由：优先用 AI，失败时退回本地模板。

        ai_client 可以显式传入（允许为 None），这样后台任务会使用创建时
        捕获的客户端，不会在设置更新后被半路替换。
        """
        ai = self.ai if ai_client is _UNSET else ai_client
        if ai is not None and ai.available:
            try:
                return ai.generate_reason(repo, profile_summary=profile_summary or "")
            except Exception:
                pass  # AI 失败不影响推荐流程，走下面的本地兜底模板
        return self.local_reason(repo, weights)
