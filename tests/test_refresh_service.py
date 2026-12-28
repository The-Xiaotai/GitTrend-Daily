"""后台刷新流程的离线测试：用假的抓取函数和假 AI，不访问网络。"""
import datetime
import threading
import unittest

from tests import _support  # noqa: F401
from core.recommender import Recommender
from core.refresh_service import RefreshService
from core.scraper import ScraperError
from core.storage import Storage
from core.user_profile import UserProfile
from tests.test_recommender import sample_repos


class FakeAI:
    available = True

    def generate_reason(self, repo, profile_summary=""):
        return f"推荐理由：{repo.name}"

    def summarize_interest_profile(self, snapshot):
        return "测试生成的兴趣摘要"


class FailingReasonAI(FakeAI):
    def generate_reason(self, repo, profile_summary=""):
        raise RuntimeError("模拟推荐理由失败")

    def summarize_interest_profile(self, snapshot):
        raise RuntimeError("模拟兴趣摘要失败")


class RefreshServiceTests(unittest.TestCase):
    def setUp(self):
        self.storage = Storage(":memory:")
        self.addCleanup(self.storage.close)
        self.profile = UserProfile(self.storage)
        self.profile.set_interests(["AI", "Python"])
        self.events = []
        self.done = threading.Event()

    def _on_event(self, event_type, generation, data, notify):
        self.events.append((event_type, generation, data, notify))
        if event_type in ("refresh_done", "refresh_error"):
            self.done.set()

    def _make_service(self, ai, fetch):
        service = RefreshService(
            self.storage,
            self.profile,
            Recommender(self.storage, ai_client=ai, profile=self.profile),
            lambda: ai,
            self._on_event,
            fetch=fetch,
        )
        self.addCleanup(service.close)
        return service

    def test_successful_refresh_saves_recommendations_reasons_and_summary(self):
        ai = FakeAI()
        service = self._make_service(ai, lambda **kwargs: sample_repos())
        generation = service.request(force=True, notify=True, use_cache=False)
        self.assertTrue(self.done.wait(timeout=5), "后台刷新没有在 5 秒内结束")

        self.assertEqual(len(self.events), 1)
        event_type, event_generation, recs, notify = self.events[0]
        self.assertEqual(event_type, "refresh_done")
        self.assertEqual(event_generation, generation)
        self.assertTrue(notify)
        self.assertEqual(len(recs), 5)
        self.assertTrue(all(repo.reason == f"推荐理由：{repo.name}" for repo in recs))

        saved = self.storage.load_repos(datetime.date.today().isoformat())
        self.assertEqual([item["name"] for item in saved], [repo.name for repo in recs])
        self.assertEqual(self.profile.get_summary(), "测试生成的兴趣摘要")

    def test_ai_failure_keeps_local_reasons_and_old_summary(self):
        self.profile.set_summary("旧兴趣摘要")
        ai = FailingReasonAI()
        service = self._make_service(ai, lambda **kwargs: sample_repos())
        service.request(force=True, notify=False, use_cache=False)
        self.assertTrue(self.done.wait(timeout=5), "后台刷新没有在 5 秒内结束")

        event_type, _, recs, _ = self.events[0]
        self.assertEqual(event_type, "refresh_done")
        self.assertEqual(len(recs), 5)
        self.assertTrue(all("star" in repo.reason for repo in recs))
        self.assertEqual(self.profile.get_summary(), "旧兴趣摘要")

    def test_scraper_error_is_reported_as_refresh_error(self):
        def failing_fetch(**kwargs):
            raise ScraperError("模拟抓取失败")

        service = self._make_service(FakeAI(), failing_fetch)
        service.request(notify=True)
        self.assertTrue(self.done.wait(timeout=5), "后台刷新没有在 5 秒内结束")

        event_type, _, message, notify = self.events[0]
        self.assertEqual(event_type, "refresh_error")
        self.assertIn("模拟抓取失败", message)
        self.assertTrue(notify)


if __name__ == "__main__":
    unittest.main()
