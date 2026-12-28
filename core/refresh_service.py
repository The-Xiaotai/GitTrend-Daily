"""后台刷新服务（不依赖任何界面库，便于单独测试）。

一次刷新会：抓取榜单 → 生成推荐 → 生成推荐理由 → 更新 AI 兴趣摘要 → 保存。
所有耗时的网络/AI 操作都在后台线程执行，结果交给 on_event 回调。

两个并发保护：
- _refresh_lock：同一时间只执行一次完整刷新，后发起的请求等待前面的结束；
- _generation：每次请求递增版本号，旧版本在每一步检查后主动退出，
  保证最后发起的那次刷新结果生效，不会被较早返回的结果覆盖。
"""
import datetime
import threading

from . import scraper


class RefreshService:
    def __init__(self, storage, profile, recommender, get_ai, on_event, fetch=None):
        self.storage = storage
        self.profile = profile
        self.recommender = recommender
        self._get_ai = get_ai
        self._on_event = on_event
        self._fetch = fetch or scraper.fetch_trending

        self._lock = threading.RLock()
        self._refresh_lock = threading.Lock()
        self._generation = 0
        self._closed = False

    def request(self, force: bool = False, notify: bool = True,
                use_cache: bool = True) -> int:
        """发起刷新并立即返回版本号；0 表示服务已关闭。"""
        with self._lock:
            if self._closed:
                return 0
            self._generation += 1
            generation = self._generation

        thread = threading.Thread(
            target=self._run,
            args=(generation, force, notify, use_cache),
            name=f"gtd-refresh-{generation}",
            daemon=True,
        )
        try:
            thread.start()
        except RuntimeError as exc:
            self._emit_error(generation, f"无法启动刷新线程：{exc}", notify)
        return generation

    def is_current(self, generation: int) -> bool:
        """指定版本是否仍是当前有效版本。"""
        with self._lock:
            return not self._closed and generation == self._generation

    def close(self) -> None:
        """停止接收结果。所有数据库访问都在 _lock 内，返回后即可安全关闭数据库。"""
        with self._lock:
            self._closed = True
            self._generation += 1

    def _emit_error(self, generation: int, message: str, notify: bool) -> None:
        with self._lock:
            if self._closed or generation != self._generation:
                return
            callback = self._on_event
        callback("refresh_error", generation, message, notify)

    def _emit_done(self, generation: int, repos, notify: bool) -> None:
        with self._lock:
            if self._closed or generation != self._generation:
                return
            callback = self._on_event
        callback("refresh_done", generation, repos, notify)

    def _run(self, generation: int, force: bool, notify: bool,
             use_cache: bool) -> None:
        try:
            with self._refresh_lock:
                if not self.is_current(generation):
                    return

                try:
                    repos = self._fetch(force=force, use_cache=use_cache)
                except scraper.ScraperError as exc:
                    self._emit_error(generation, str(exc), notify)
                    return

                # 推荐、读取画像和读取 AI 配置都很快，放在状态锁内完成快照。
                with self._lock:
                    if self._closed or generation != self._generation:
                        return
                    recs = self.recommender.recommend(repos)
                    weights = self.profile.weights()
                    profile_summary = self.profile.get_summary()
                    ai = self._get_ai() if self._get_ai else None

                # AI 生成推荐理由可能较慢，不占用状态锁；但每一步前检查版本。
                for repo in recs:
                    if not self.is_current(generation):
                        return
                    repo.reason = self.recommender.reason_for(
                        repo,
                        weights=weights,
                        profile_summary=profile_summary,
                        ai_client=ai,
                    )

                # 用最新的行为权重让 AI 更新语义层的兴趣摘要。
                # 失败时保留旧摘要，不影响推荐保存。
                updated_summary = None
                if ai is not None and ai.available:
                    with self._lock:
                        if self._closed or generation != self._generation:
                            return
                        snapshot = self.profile.ai_snapshot()
                    if self.is_current(generation):
                        try:
                            updated_summary = ai.summarize_interest_profile(snapshot)
                        except Exception:
                            updated_summary = None

                with self._lock:
                    if self._closed or generation != self._generation:
                        return
                    today = datetime.date.today().isoformat()
                    self.storage.save_repos(today, recs)
                    if updated_summary:
                        self.profile.set_summary(updated_summary)

                self._emit_done(generation, recs, notify)
        except Exception as exc:  # noqa: BLE001 —— 后台线程必须兜底，避免无提示退出
            self._emit_error(generation, f"未知错误：{exc}", notify)
