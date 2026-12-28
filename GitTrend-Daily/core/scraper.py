"""GitHub Trending 抓取模块。

GitHub 没有官方 Trending API，所以这里用 requests 抓取网页、
再用 BeautifulSoup 解析 HTML。

要点：
1. 解析逻辑被单独封装在 parse_trending_html() / parse_one_repo()
   两个函数里，以后如果 GitHub 改版，只需要改这里。
2. 抓取失败抛出 ScraperError，由上层给出友好提示，而不是崩溃。
3. 结果会按天缓存到 data/cache/，避免频繁请求。
"""
import datetime
import json
import os
import re
import tempfile
import threading
from dataclasses import dataclass, asdict
from typing import List, Optional

import requests
from bs4 import BeautifulSoup

from . import config

_fetch_lock = threading.Lock()   # 同一时间只允许一个抓取流程访问网络/缓存
_cache_lock = threading.Lock()   # 缓存文件的读写也串行化


class ScraperError(Exception):
    """抓取失败时抛出的异常，便于上层给出友好提示。"""


@dataclass
class Repo:
    """一个热门项目的数据结构。"""
    name: str              # 仓库全名，例如 "owner/repo"
    description: str       # 项目描述
    language: str          # 主要编程语言
    stars_this_week: str   # 本周新增 star 数（字符串，去掉千分位逗号）
    url: str               # 项目主页链接
    reason: str = ""       # 推荐理由（由 AI 或本地模板生成，后填）

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Repo":
        """从缓存字典构造 Repo；字段缺失或类型异常时抛出 ValueError。"""
        if not isinstance(d, dict):
            raise ValueError("项目缓存条目不是字典")
        name = d.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("项目缺少仓库名")
        return cls(
            name=name.strip(),
            description=str(d.get("description") or ""),
            language=str(d.get("language") or "未知"),
            stars_this_week=str(d.get("stars_this_week") or "0"),
            url=str(d.get("url") or f"https://github.com/{name.strip()}"),
            reason=str(d.get("reason") or ""),
        )


# 部分网站会拦截没有 User-Agent 的请求，这里伪装成普通浏览器
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


def parse_one_repo(article) -> Optional[Repo]:
    """解析单个 <article class="Box-row"> 节点，返回一个 Repo。

    GitHub 改版时优先调整这里。每一步都用 select_one 做空值保护。
    """
    # 1. 仓库名与链接：标题里的 <a> 标签，href 形如 "/owner/repo"
    link = article.select_one("h2 a")
    if link is None:
        return None
    href = link.get("href", "").strip()
    name = href.split("?", 1)[0].strip("/")  # "/owner/repo" -> "owner/repo"
    if not name:
        return None

    # 2. 项目描述：通常是一行内的第一个 <p> 标签
    desc_tag = article.select_one("p")
    description = desc_tag.get_text(strip=True) if desc_tag else ""

    # 3. 主要语言：带 itemprop="programmingLanguage" 的 <span>
    lang_tag = article.select_one("span[itemprop='programmingLanguage']")
    language = lang_tag.get_text(strip=True) if lang_tag else "未知"

    # 4. 本周新增 star 数：在包含 "stars this week" 的 <span> 里
    stars = "0"
    for span in article.select("span"):
        text = span.get_text(" ", strip=True)
        match = re.search(r"([\d,]+)\s+stars?\s+this\s+week", text, re.IGNORECASE)
        if match:
            # 形如 "1,234 stars this week"，去掉千分位逗号
            stars = match.group(1).replace(",", "")
            break

    return Repo(
        name=name,
        description=description,
        language=language,
        stars_this_week=stars,
        url="https://github.com" + href,
    )


def parse_trending_html(html: str) -> List[Repo]:
    """把整页 HTML 解析成 Repo 列表（已按热度排序）。"""
    soup = BeautifulSoup(html, "html.parser")
    repos: List[Repo] = []
    for article in soup.select("article.Box-row"):
        repo = parse_one_repo(article)
        if repo is not None:
            repos.append(repo)
    return repos


def _cache_path(date_str: str) -> str:
    return os.path.join(config.CACHE_DIR, f"trending_{date_str}.json")


def _save_cache(repos: List[Repo]) -> None:
    """原子写入当天的缓存文件：先写临时文件，再整体替换，避免半截 JSON。"""
    data = {
        "date": datetime.date.today().isoformat(),
        "fetched_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "repos": [r.to_dict() for r in repos],
    }
    os.makedirs(config.CACHE_DIR, exist_ok=True)
    path = _cache_path(data["date"])
    temp_path = None
    with _cache_lock:
        try:
            # mkstemp 会在同一目录创建唯一临时文件，os.replace 在 Windows 上也可原子替换。
            fd, temp_path = tempfile.mkstemp(
                prefix="trending_", suffix=".tmp", dir=config.CACHE_DIR
            )
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(temp_path, path)
            temp_path = None
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass


def _load_cache() -> Optional[List[Repo]]:
    """读取当天缓存；不存在或损坏时返回 None。"""
    path = _cache_path(datetime.date.today().isoformat())
    if not os.path.exists(path):
        return None
    try:
        with _cache_lock:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        if not isinstance(data, dict):
            return None
        items = data.get("repos")
        if not isinstance(items, list):
            return None
        repos = [Repo.from_dict(item) for item in items]
        return repos or None
    except (OSError, json.JSONDecodeError, TypeError, KeyError, ValueError):
        return None


def fetch_trending(force: bool = False, use_cache: bool = True) -> List[Repo]:
    """抓取本周热门项目，返回 Repo 列表。

    参数：
    - force：为 True 时忽略缓存，强制重新请求网络。
    - use_cache：为 False 时不读取缓存。

    失败时抛出 ScraperError，由调用方决定如何提示用户。
    """
    with _fetch_lock:
        # 1. 先尝试读取当天缓存，避免频繁请求
        if use_cache and not force:
            cached = _load_cache()
            if cached:
                return cached

        # 2. 发起网络请求
        try:
            resp = requests.get(config.TRENDING_URL, headers=HEADERS, timeout=15)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise ScraperError(f"网络请求失败，请检查网络连接：{exc}") from exc

        # 3. 解析 HTML
        repos = parse_trending_html(resp.text)
        if not repos:
            raise ScraperError("未能解析到任何项目，GitHub 页面结构可能已改版。")

        # 4. 写入缓存（失败不影响主流程）
        try:
            _save_cache(repos)
        except (OSError, TypeError, ValueError):
            pass

        return repos
