"""GitTrend-Daily 程序入口与界面调度。

职责：
1. 初始化存储、AI、兴趣画像、推荐器和后台刷新服务；
2. 启动托盘线程与 schedule 定时线程；
3. 通过队列把后台线程的结果交回唯一的 Tk 主线程。

线程模型（本项目最重要的约定）：
- 主线程：唯一创建 Tk 窗口和修改控件的线程；
- 托盘线程：只负责显示图标，菜单动作全部 post_ui(...) 投递回主线程；
- 定时线程：到点只发起刷新请求，不碰界面；
- 刷新/AI 线程：由 RefreshService 管理，完成后把事件放进 ui_queue。
"""
import datetime
import queue
import threading
import traceback

import customtkinter as ctk
import schedule

from core import autostart, config
from core.ai_client import AIClient
from core.recommender import Recommender
from core.refresh_service import RefreshService
from core.storage import Storage
from core.user_profile import UserProfile
from ui.main_window import MainWindow
from ui.onboarding import OnboardingWindow
from ui.popup import PopupCard
from ui.settings import SettingsWindow
from ui.tray import Tray

QUEUE_POLL_MS = 100
SCHEDULER_POLL_SECONDS = 30
POPUP_DISMISS_MS = 15000
ERROR_POPUP_MS = 12000


class Application:
    def __init__(self):
        config.ensure_dirs()
        self.storage = Storage()
        self.profile = UserProfile(self.storage)
        self.ai = self._build_ai()
        self.recommender = Recommender(self.storage, self.ai, self.profile)

        # 整个程序唯一的 Tk 根窗口，平时隐藏，所有窗口都是它的 Toplevel。
        self.root = ctk.CTk()
        self.root.withdraw()

        self.ui_queue = queue.Queue()
        self.main_window = None
        self.settings_window = None
        self.onboarding_window = None
        self.tray = None
        self._popup = None

        self._state_lock = threading.RLock()
        # schedule 的任务表本身不是线程安全的：保存设置时会修改任务表，
        # 定时线程同时会执行 run_pending()，所以两边都先用同一把锁保护。
        self._schedule_lock = threading.RLock()
        self._closing = False
        self._shutdown_done = False

        self._scheduler_started = False
        self._scheduler_stop = threading.Event()
        self._scheduler_thread = None

        self.refresher = RefreshService(
            self.storage,
            self.profile,
            self.recommender,
            get_ai=lambda: self.ai,
            on_event=self._on_refresh_event,
        )

    # ---------- AI ----------
    def _build_ai(self) -> AIClient:
        return AIClient(
            api_key=self.storage.get_setting("api_key", ""),
            base_url=self.storage.get_setting("base_url", config.DEFAULT_BASE_URL),
            model=self.storage.get_setting("model", config.DEFAULT_MODEL),
        )

    def refresh_ai(self) -> None:
        """设置变化后重建 AI 客户端。旧的后台请求由刷新版本号自动作废。"""
        self.ai = self._build_ai()
        self.recommender.ai = self.ai

    # ---------- 启动与调度 ----------
    def run(self) -> None:
        # 1. 托盘线程
        self.tray = Tray(self)
        threading.Thread(
            target=self._run_tray, name="gtd-tray", daemon=True
        ).start()

        # 2. 每日定时任务
        self._start_scheduler()

        # 3. 首次运行先选兴趣；选完/跳过后再开始第一次刷新，避免竞态。
        if not self.storage.get_setting("onboarding_done", False):
            self.root.after(200, self.show_onboarding)
        else:
            self.refresh(force=False, notify=True)

        # 4. 主循环与 UI 消息轮询
        self.root.after(QUEUE_POLL_MS, self._poll_queue)
        try:
            self.root.mainloop()
        finally:
            self._begin_shutdown()

    def _run_tray(self) -> None:
        try:
            self.tray.run()
        except Exception as exc:  # noqa: BLE001 —— 托盘启动失败时给出可见提示
            self.post_ui(self._notify_error, f"系统托盘启动失败：{exc}")

    def _start_scheduler(self) -> bool:
        """配置每日抓取时间；先创建新任务，成功后再取消旧任务。"""
        if self._closing:
            return False
        try:
            fetch_time = config.validate_fetch_time(
                self.storage.get_setting("fetch_time", config.DEFAULT_FETCH_TIME)
            )
        except ValueError:
            # 旧数据损坏时自动修回默认时间，而不是让定时线程崩溃。
            fetch_time = config.DEFAULT_FETCH_TIME
            self.storage.set_setting("fetch_time", fetch_time)

        with self._schedule_lock:
            old_jobs = list(schedule.get_jobs("daily_fetch"))
            try:
                (
                    schedule.every().day.at(fetch_time)
                    .do(self._scheduled_fetch).tag("daily_fetch")
                )
            except Exception as exc:  # schedule 对时间参数可能抛出 ScheduleValueError
                self._notify_error(f"设置每日抓取时间失败：{exc}")
                return False
            for job in old_jobs:
                schedule.cancel_job(job)

        if not self._scheduler_started:
            self._scheduler_stop.clear()
            self._scheduler_started = True
            self._scheduler_thread = threading.Thread(
                target=self._scheduler_loop, name="gtd-scheduler", daemon=True
            )
            self._scheduler_thread.start()
        return True

    def _scheduler_loop(self) -> None:
        while not self._scheduler_stop.is_set():
            try:
                with self._schedule_lock:
                    schedule.run_pending()
            except Exception as exc:  # noqa: BLE001 —— 定时线程不能静默退出
                self.post_ui(self._notify_error, f"定时任务执行失败：{exc}")
            # 用 Event.wait 等待，退出时可以立刻被唤醒。
            if self._scheduler_stop.wait(SCHEDULER_POLL_SECONDS):
                break

    def _scheduled_fetch(self) -> None:
        if not self._closing:
            self.refresh(force=True, notify=True)

    # ---------- 数据刷新 ----------
    def refresh(self, force: bool = False, notify: bool = True) -> int:
        """发起一次后台刷新；返回版本号。线程安全。"""
        if self._closing:
            return 0
        return self.refresher.request(force=force, notify=notify)

    def _on_refresh_event(self, kind: str, generation: int, payload, notify: bool) -> None:
        """由刷新线程调用，只把事件放入队列，不直接碰界面。"""
        self._enqueue(("refresh", kind, generation, payload, notify))

    def _handle_refresh(self, kind: str, generation: int, payload, notify: bool) -> None:
        if self._closing or not self.refresher.is_current(generation):
            return
        if kind == "refresh_error":
            self._notify_error(str(payload))
            return

        # 主窗口只有可见时才主动刷新，避免隐藏状态下误发 AI 总结请求。
        if self._window_alive(self.main_window) and self.main_window.winfo_viewable():
            self.main_window.refresh_view(mark_viewed=True)
        if notify:
            self._maybe_show_popup(payload)

    # ---------- 后台线程 -> 主线程 的消息队列 ----------
    def _enqueue(self, item) -> bool:
        with self._state_lock:
            if self._closing:
                return False
        self.ui_queue.put(item)
        return True

    def post_ui(self, fn, *args, **kwargs) -> bool:
        """供任何线程调用：把函数和参数投递到 Tk 主线程执行。"""
        return self._enqueue(("ui", fn, args, kwargs))

    def _poll_queue(self) -> None:
        """在主线程消费队列；单个回调出错不能中断后续轮询。"""
        if self._closing:
            return
        try:
            while True:
                item = self.ui_queue.get_nowait()
                try:
                    if item[0] == "refresh":
                        _, kind, generation, payload, notify = item
                        self._handle_refresh(kind, generation, payload, notify)
                    else:
                        _, fn, args, kwargs = item
                        fn(*args, **kwargs)
                except Exception as exc:  # noqa: BLE001
                    traceback.print_exc()
                    try:
                        self._notify_error(f"界面更新失败：{exc}")
                    except Exception:
                        traceback.print_exc()
        except queue.Empty:
            pass
        finally:
            if not self._closing:
                try:
                    self.root.after(QUEUE_POLL_MS, self._poll_queue)
                except Exception:
                    traceback.print_exc()

    # ---------- 弹窗 ----------
    def _show_popup(self, items, on_detail, title: str = "今日 GitHub 热门推荐",
                    action_text: str = "查看详情", auto_dismiss_ms: int = POPUP_DISMISS_MS) -> None:
        if self._closing:
            return
        if self._popup is not None:
            try:
                self._popup.dismiss()
            except Exception:
                pass
        self._popup = PopupCard(
            self.root,
            items,
            on_detail=on_detail,
            auto_dismiss_ms=auto_dismiss_ms,
            title=title,
            action_text=action_text,
        )

    def _maybe_show_popup(self, repos) -> None:
        """每天最多弹一次推荐摘要；首次引导未完成时不提前弹。"""
        if not repos:
            return
        if not self.storage.get_setting("onboarding_done", False):
            return
        today = datetime.date.today().isoformat()
        if self.storage.get_setting("last_popup_date", "") == today:
            return
        items = [(r.name, r.reason) for r in repos]
        self._show_popup(items, on_detail=self.show_main_window)
        self.storage.set_setting("last_popup_date", today)

    def _notify_error(self, message: str) -> None:
        """错误也用轻量卡片提示，不打断后台运行。"""
        self._show_popup(
            [("操作未完成", message)],
            on_detail=self.show_settings,
            title="GitTrend-Daily 提示",
            action_text="打开设置",
            auto_dismiss_ms=ERROR_POPUP_MS,
        )

    # ---------- 窗口管理（全部在主线程调用） ----------
    @staticmethod
    def _window_alive(window) -> bool:
        if window is None:
            return False
        try:
            return bool(window.winfo_exists())
        except Exception:
            return False

    def show_main_window(self) -> None:
        if self._closing:
            return
        if not self._window_alive(self.main_window):
            self.main_window = MainWindow(self.root, self)
        self.main_window.deiconify()
        self.main_window.lift()
        self.main_window.focus_force()
        # 用户真正打开详情窗口时，才记录对当前推荐项目的“查看详情”弱信号。
        self.main_window.refresh_view(mark_viewed=True)

    def show_settings(self) -> None:
        if self._closing:
            return
        if self._window_alive(self.settings_window):
            self.settings_window.lift()
            self.settings_window.focus_force()
            return
        self.settings_window = SettingsWindow(
            self.root, self.storage, on_save=self._on_settings_saved
        )
        self.settings_window.lift()
        self.settings_window.focus_force()

    def show_onboarding(self) -> None:
        if self._closing:
            return
        if self.storage.get_setting("onboarding_done", False):
            return
        if self._window_alive(self.onboarding_window):
            self.onboarding_window.lift()
            self.onboarding_window.focus_force()
            return
        self.onboarding_window = OnboardingWindow(
            self.root, self.profile, on_done=self._on_onboarding_done
        )
        self.onboarding_window.lift()
        self.onboarding_window.focus_force()

    def _on_onboarding_done(self) -> None:
        self.onboarding_window = None
        if self._closing:
            return
        self.storage.set_setting("onboarding_done", True)
        # 选择或跳过之后立刻按最新兴趣重新抓取/推荐并弹一次通知。
        self.refresh(force=False, notify=True)

    def _sync_settings_autostart(self, enabled: bool) -> None:
        if self._window_alive(self.settings_window):
            try:
                self.settings_window.set_autostart_state(enabled)
            except Exception:
                pass

    def _on_settings_saved(self, values: dict, refresh_after: bool = False) -> bool:
        """设置页点击保存时调用；校验失败或自启动失败时返回 False。"""
        try:
            top = config.validate_recommend_count(values.get("top_count"), "总榜数量")
            interest = config.validate_recommend_count(
                values.get("interest_count"), "兴趣数量"
            )
            fetch_time = config.validate_fetch_time(values.get("fetch_time"))
            base_url = config.validate_base_url(values.get("base_url"))
        except (ValueError, TypeError) as exc:
            self._notify_error(f"设置无法保存：{exc}")
            return False

        desired_autostart = bool(values.get("autostart", False))
        if desired_autostart != autostart.is_enabled():
            if not self._set_autostart(desired_autostart):
                return False

        # 自启动状态保存系统真实结果，而不是仅保存复选框的值。
        self.storage.set_setting("api_key", str(values.get("api_key", "")).strip())
        self.storage.set_setting("base_url", base_url)
        self.storage.set_setting(
            "model", str(values.get("model", "")).strip() or config.DEFAULT_MODEL
        )
        self.storage.set_setting("top_count", top)
        self.storage.set_setting("interest_count", interest)
        self.storage.set_setting("fetch_time", fetch_time)
        self.profile.set_interests(values.get("interests") or [])
        self.storage.set_setting("autostart", autostart.is_enabled())
        self._sync_settings_autostart(autostart.is_enabled())

        self.refresh_ai()
        if not self._start_scheduler():
            return False

        # AI 配置或兴趣变化后，若详情窗口可见则立刻更新总结与项目列表。
        if self._window_alive(self.main_window) and self.main_window.winfo_viewable():
            self.main_window.refresh_view(mark_viewed=True)
        # “保存”复用当天缓存重新推荐；“保存并刷新”强制重新访问 GitHub。
        self.refresh(force=bool(refresh_after), notify=False)
        return True

    # ---------- 开机自启动 ----------
    def autostart_enabled(self) -> bool:
        # 可能由托盘线程的 checked 回调调用，只读文件系统，不操作 Tk。
        return autostart.is_enabled()

    def toggle_autostart(self) -> None:
        if self._closing:
            return
        self._set_autostart(not autostart.is_enabled())

    def _set_autostart(self, enabled: bool) -> bool:
        try:
            if enabled:
                autostart.enable()
            else:
                autostart.disable()
        except OSError as exc:
            self._notify_error(f"设置自启动失败：{exc}")
            return False
        actual = autostart.is_enabled()
        if actual != enabled:
            self._notify_error("设置自启动失败：启动脚本状态没有更新，请检查启动文件夹权限。")
            return False
        self.storage.set_setting("autostart", actual)
        self._sync_settings_autostart(actual)
        return True

    # ---------- 退出 ----------
    def _destroy_windows(self) -> None:
        if self._popup is not None:
            try:
                self._popup.dismiss()
            except Exception:
                pass
            self._popup = None
        for attr in ("main_window", "settings_window", "onboarding_window"):
            window = getattr(self, attr, None)
            if self._window_alive(window):
                try:
                    window.destroy()
                except Exception:
                    pass
            setattr(self, attr, None)

    def _begin_shutdown(self) -> bool:
        """停止接收后台结果并释放资源；可重复调用。

        self.refresher.close() 返回时，所有仍在运行的刷新线程都不会再访问数据库
        或发出新事件，因此随后关闭 SQLite 是安全的。
        """
        with self._state_lock:
            if self._shutdown_done:
                return False
            self._shutdown_done = True
            self._closing = True

        self.refresher.close()
        self._scheduler_stop.set()
        with self._schedule_lock:
            try:
                schedule.clear("daily_fetch")
            except Exception:
                pass
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
        self._destroy_windows()
        try:
            self.storage.close()
        except Exception:
            traceback.print_exc()
        return True

    def quit(self) -> None:
        """在主线程调用：先清理资源，再结束 Tk 主循环。"""
        self._begin_shutdown()
        try:
            self.root.quit()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass


def main() -> None:
    ctk.set_appearance_mode("system")
    ctk.set_default_color_theme("blue")
    Application().run()


if __name__ == "__main__":
    main()
