"""推荐规则的离线测试：总榜、兴趣匹配、补齐数量与兜底理由。"""
import unittest

from tests import _support  # noqa: F401
from core.recommender import Recommender
from core.scraper import Repo
from core.storage import Storage
from core.user_profile import UserProfile


def make_repo(name, description, language="Python", stars=1000):
    return Repo(
        name=name,
        description=description,
        language=language,
        stars_this_week=stars,
        url=f"https://github.com/{name}",
    )


def sample_repos():
    return [
        make_repo("top/one", "A Python toolkit", stars=9000),
        make_repo("top/two", "A Rust runtime", language="Rust", stars=8000),
        make_repo("top/three", "An AI agent framework", stars=7000),
        make_repo("demo/ai-python", "AI assistant for Python developers", stars=5000),
        make_repo("demo/rust-cli", "A fast Rust command line tool", language="Rust", stars=4000),
        make_repo("demo/frontend", "React components for frontend apps", language="TypeScript", stars=3000),
        make_repo("demo/extra", "Database migration helper", stars=2000),
    ]


class RecommenderTests(unittest.TestCase):
    def setUp(self):
        self.storage = Storage(":memory:")
        self.addCleanup(self.storage.close)
        self.profile = UserProfile(self.storage)

    def test_default_is_top_three_plus_interest_and_fills_to_five(self):
        self.profile.set_interests(["AI", "Python"])
        recommender = Recommender(self.storage, ai_client=None, profile=self.profile)
        recs = recommender.recommend(sample_repos())
        names = [repo.name for repo in recs]
        self.assertEqual(len(recs), 5)
        self.assertEqual(names[:3], ["top/one", "top/two", "top/three"])
        self.assertEqual(names[3], "demo/ai-python")
        self.assertEqual(len(names), len(set(names)))

    def test_skipped_interests_still_returns_five_unique_projects(self):
        recommender = Recommender(self.storage, ai_client=None, profile=self.profile)
        repos = sample_repos()
        recs = recommender.recommend(repos)
        names = [repo.name for repo in recs]
        self.assertEqual(names, [repo.name for repo in repos[:5]])

    def test_custom_counts_and_interest_selection(self):
        self.storage.set_setting("top_count", 1)
        self.storage.set_setting("interest_count", 1)
        self.profile.set_interests(["AI"])
        recommender = Recommender(self.storage, ai_client=None, profile=self.profile)
        recs = recommender.recommend(sample_repos())
        self.assertEqual([repo.name for repo in recs], ["top/one", "top/three"])

    def test_zero_counts_return_no_recommendations(self):
        self.storage.set_setting("top_count", 0)
        self.storage.set_setting("interest_count", 0)
        recommender = Recommender(self.storage, ai_client=None, profile=self.profile)
        self.assertEqual(recommender.recommend(sample_repos()), [])

    def test_local_reason_mentions_matched_interest_and_stars(self):
        self.profile.set_interests(["Rust"])
        recommender = Recommender(self.storage, ai_client=None, profile=self.profile)
        repo = sample_repos()[4]
        reason = recommender.reason_for(repo)
        self.assertIn("Rust", reason)
        self.assertIn(str(repo.stars_this_week), reason)

    def test_ai_reason_falls_back_when_ai_raises(self):
        class FailingAI:
            available = True

            def generate_reason(self, repo, profile_summary=""):
                raise RuntimeError("模拟接口失败")

        recommender = Recommender(self.storage, ai_client=FailingAI(), profile=self.profile)
        repo = sample_repos()[0]
        reason = recommender.reason_for(repo)
        self.assertIn(repo.name, reason)
        self.assertIn("star", reason)


if __name__ == "__main__":
    unittest.main()
