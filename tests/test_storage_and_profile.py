"""SQLite 存储与兴趣画像的离线测试（使用内存数据库，不写入用户数据）。"""
import unittest

from tests import _support  # noqa: F401
from core.scraper import Repo
from core.storage import Storage
from core.user_profile import UserProfile


def sample_repo(name="demo/rust-cli", language="Rust"):
    return Repo(
        name=name,
        description="A fast command line tool written in Rust.",
        language=language,
        stars_this_week=1200,
        url=f"https://github.com/{name}",
    )


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.storage = Storage(":memory:")
        self.addCleanup(self.storage.close)

    def test_settings_and_interests_roundtrip(self):
        self.assertEqual(self.storage.get_setting("missing", "default"), "default")
        self.storage.set_setting("top_count", 4)
        self.storage.set_interests(["AI", "Rust"])
        self.assertEqual(self.storage.get_setting("top_count"), 4)
        self.assertEqual(self.storage.get_interests(), ["AI", "Rust"])

    def test_save_and_load_repos(self):
        repos = [
            Repo(
                name="demo/rust-cli",
                description="CLI tool",
                language="Rust",
                stars_this_week=1200,
                url="https://github.com/demo/rust-cli",
                reason="值得关注",
            )
        ]
        self.storage.save_repos("2026-12-28", repos, fetched_at="2026-12-28T09:00:00")
        loaded = self.storage.load_repos("2026-12-28")
        self.assertEqual(loaded[0]["name"], "demo/rust-cli")
        self.assertEqual(loaded[0]["reason"], "值得关注")
        self.assertIsNone(self.storage.load_repos("2026-12-29"))

    def test_unique_like_is_only_recorded_once(self):
        self.assertTrue(self.storage.record_action("demo/rust-cli", "like", unique=True))
        self.assertFalse(self.storage.record_action("demo/rust-cli", "like", unique=True))
        self.assertTrue(self.storage.has_action("demo/rust-cli", "like"))
        self.assertEqual(self.storage.action_stats()["demo/rust-cli"]["like"], 1)

    def test_closed_storage_rejects_operations(self):
        storage = Storage(":memory:")
        storage.close()
        storage.close()  # 重复关闭不应报错
        with self.assertRaises(Exception):
            storage.get_setting("top_count")


class UserProfileTests(unittest.TestCase):
    def setUp(self):
        self.storage = Storage(":memory:")
        self.addCleanup(self.storage.close)
        self.profile = UserProfile(self.storage)

    def test_interests_are_filtered_ordered_and_deduplicated(self):
        self.profile.set_interests(["Rust", "AI", "Rust", "unknown", 42])
        expected = [label for label in ("AI", "Rust")]
        self.assertEqual(self.profile.get_interests(), expected)

    def test_mark_interested_updates_weights_only_once(self):
        repo = sample_repo()
        self.profile.set_interests(["Python"])
        before = self.profile.weights()
        self.assertNotIn("Rust", before)

        self.assertTrue(self.profile.mark_interested(repo))
        after = self.profile.weights()
        self.assertGreaterEqual(after.get("Rust", 0), 3.0)
        self.assertTrue(self.profile.is_interested(repo.name))

        self.assertFalse(self.profile.mark_interested(repo))
        self.assertEqual(self.profile.weights(), after)

    def test_question_about_repo_and_topic_updates_profile(self):
        repo = sample_repo()
        mentioned = self.profile.record_question(
            "请比较 rust-cli 和其他 Rust 项目",
            repos=[repo],
        )
        self.assertEqual(mentioned, [repo.name])
        self.assertTrue(self.profile.storage.has_action(repo.name, "ask"))
        self.assertGreaterEqual(self.profile.weights().get("Rust", 0), 3.0)

    def test_summary_is_trimmed_limited_and_ignores_non_text(self):
        self.profile.set_summary("  测试兴趣摘要  ")
        self.assertEqual(self.profile.get_summary(), "测试兴趣摘要")
        self.profile.set_summary("x" * 2000)
        self.assertEqual(len(self.profile.get_summary()), 1500)
        self.profile.set_summary(None)
        self.assertEqual(self.profile.get_summary(), "x" * 1500)

    def test_invalid_action_is_rejected(self):
        with self.assertRaises(ValueError):
            self.profile.record_repo(sample_repo(), "not-an-action")


if __name__ == "__main__":
    unittest.main()
