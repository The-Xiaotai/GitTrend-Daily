"""配置与输入校验的测试。"""
import unittest

from tests import _support  # noqa: F401  确保项目根目录在 sys.path 中
from core import config


class ConfigTests(unittest.TestCase):
    def test_default_ai_uses_deepseek_flash(self):
        self.assertEqual(config.DEFAULT_BASE_URL, "https://api.deepseek.com")
        self.assertEqual(config.DEFAULT_MODEL, "deepseek-flash")

    def test_recommend_count_accepts_boundaries(self):
        self.assertEqual(config.validate_recommend_count("0"), 0)
        self.assertEqual(config.validate_recommend_count(" 20 "), 20)

    def test_recommend_count_rejects_invalid_values(self):
        for value in ("-1", "21", "abc", "", "1.5", True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    config.validate_recommend_count(value)

    def test_invalid_stored_counts_fall_back_to_defaults(self):
        self.assertEqual(
            config.normalize_recommend_counts("oops", "99"),
            (config.DEFAULT_TOP_COUNT, config.DEFAULT_INTEREST_COUNT),
        )
        self.assertEqual(config.normalize_recommend_counts("1", "4"), (1, 4))

    def test_fetch_time_must_be_24_hour_format(self):
        self.assertEqual(config.validate_fetch_time(" 09:05 "), "09:05")
        self.assertEqual(config.validate_fetch_time("23:59"), "23:59")
        for value in ("9:00", "24:00", "12:60", "", None, "ab:cd"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    config.validate_fetch_time(value)

    def test_base_url_validation_and_normalization(self):
        self.assertEqual(config.validate_base_url(""), config.DEFAULT_BASE_URL)
        self.assertEqual(config.validate_base_url(None), config.DEFAULT_BASE_URL)
        self.assertEqual(
            config.validate_base_url(" https://api.example.com/v1/ "),
            "https://api.example.com/v1",
        )
        for value in ("api.example.com", "ftp://api.example.com", "https://"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    config.validate_base_url(value)


if __name__ == "__main__":
    unittest.main()
