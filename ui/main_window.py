"""主窗口（程序自有详情窗口）：推荐列表、AI 主题总结和多轮提问。

线程规则：
- 所有 tkinter 控件只在本窗口所在的主线程中修改；
- AI 总结、AI 回答都放到后台线程，完成后用 app.post_ui(...) 回到主线程；
- 每个请求带“版本号/请求编号”，过期的后台结果直接丢弃，避免旧答案覆盖新内容。
"""
import datetime
import threading
import webbrowser

import customtkinter as ctk

from core.scraper import Repo


class MainWindow(ctk.CTkToplevel):
    MAX_HISTORY_MESSAGES = 12  # 最多把最近 6 轮问答发给 AI，控制上下文长度

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.title("GitTrend-Daily")
        self.geometry("920x700")
        self.minsize(780, 560)

        # 聊天只保存真正成功的 user / assistant 消息，错误提示不进入历史。
        self.chat_history = []
        self._chat_busy = False
        self._chat_request_id = 0
        self._chat_generation = 0
        self._current_repos = []
        self._data_signature = None
        self._viewed_repos = set()

        # AI 主题总结的缓存与请求版本。
        self._summary_signature = None
        self._summary_ai = None
        self._summary_generation = 0
        self._summary_text = None
        self._summary_loading = False

        self._build_ui()
        # 关闭窗口 = 隐藏到托盘，而不是退出程序。
        self.protocol("WM_DELETE_WINDOW", self.withdraw)

    # ---------- 界面构建 ----------
    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2)
        self.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(self)
        left.grid(row=0, column=0, sticky="nsew", padx=(10, 5), pady=10)
        self._build_left(left)

        right = ctk.CTkFrame(self)
        right.grid(row=0, column=1, sticky="nsew", padx=(5, 10), pady=10)
        self._build_right(right)

    def _build_left(self, parent) -> None:
        header = ctk.CTkFrame(parent, fg_color="transparent")
        header.pack(fill="x", padx=10, pady=(10, 4))
        ctk.CTkLabel(
            header, text="今日推荐", font=ctk.CTkFont(size=16, weight="bold")
        ).pack(side="left")
        ctk.CTkButton(
            header, text="刷新", width=70,
            command=lambda: self.app.refresh(force=True, notify=False),
        ).pack(side="right")

        self.list_frame = ctk.CTkScrollableFrame(parent)
        self.list_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    def _build_right(self, parent) -> None:
        summary_header = ctk.CTkFrame(parent, fg_color="transparent")
        summary_header.pack(fill="x", padx=10, pady=(10, 4))
        ctk.CTkLabel(
            summary_header, text="AI 主题总结",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(side="left")
        self.summary_retry_button = ctk.CTkButton(
            summary_header, text="重试", width=50, height=24,
            command=self._retry_summary,
        )
        self.summary_retry_button.pack(side="right")

        self.summary_box = ctk.CTkTextbox(parent, height=150, wrap="word")
        self.summary_box.pack(fill="x", padx=10, pady=(0, 8))
        self.summary_box.configure(state="disabled")

        ctk.CTkLabel(
            parent, text="多轮提问", font=ctk.CTkFont(size=15, weight="bold")
        ).pack(anchor="w", padx=10, pady=4)
        self.chat_box = ctk.CTkTextbox(parent, wrap="word")
        self.chat_box.pack(fill="both", expand=True, padx=10, pady=4)
        self.chat_box.configure(state="disabled")

        input_row = ctk.CTkFrame(parent, fg_color="transparent")
        input_row.pack(fill="x", padx=10, pady=(4, 10))
        self.input_entry = ctk.CTkEntry(
            input_row, placeholder_text="输入你的问题，回车发送"
        )
        self.input_entry.pack(side="left", fill="x", expand=True)
        self.input_entry.bind("<Return>", lambda event: self._send_question())
        self.send_button = ctk.CTkButton(
            input_row, text="发送", width=76, command=self._send_question
        )
        self.send_button.pack(side="left", padx=(6, 0))
        self._set_chat_enabled(False)

    # ---------- 渲染今日推荐 ----------
    @staticmethod
    def _content_signature(repos):
        """只由项目内容组成的签名；推荐理由变化不必重新请求主题总结。"""
        return tuple(
            (r.name, r.description, r.language, r.stars_this_week, r.url)
            for r in repos
        )

    def refresh_view(self, mark_viewed: bool = False) -> None:
        """从存储读取今日推荐并渲染。mark_viewed=True 表示窗口确实对用户可见。"""
        today = datetime.date.today().isoformat()
        data = self.app.storage.load_repos(today)
        repos = []
        if isinstance(data, list):
            for item in data:
                try:
                    repos.append(Repo.from_dict(item))
                except (TypeError, ValueError, KeyError):
                    continue

        self._current_repos = repos
        signature = self._content_signature(repos)
        # 推荐内容变化时，旧聊天上下文不再适用，开启一轮新的对话。
        if self._data_signature is not None and signature != self._data_signature:
            self._reset_chat("今日推荐已更新，已开始一轮新的对话。")
        self._data_signature = signature

        self._render_repos(repos, mark_viewed)
        self._refresh_summary(repos)
        if not self._chat_busy:
            self._set_chat_enabled(bool(repos))

    def _render_repos(self, repos, mark_viewed: bool) -> None:
        for widget in self.list_frame.winfo_children():
            widget.destroy()
        if not repos:
            ctk.CTkLabel(
                self.list_frame, text="暂无数据，点击右上角「刷新」抓取。",
                text_color="gray",
            ).pack(pady=20)
            return
        for repo in repos:
            self._add_repo_card(repo)
            if mark_viewed and repo.name not in self._viewed_repos:
                self._viewed_repos.add(repo.name)
                self.app.profile.record_view(repo)

    def _add_repo_card(self, repo) -> None:
        card = ctk.CTkFrame(self.list_frame)
        card.pack(fill="x", padx=6, pady=4)

        name_row = ctk.CTkFrame(card, fg_color="transparent")
        name_row.pack(fill="x", padx=8, pady=(6, 0))
        ctk.CTkLabel(
            name_row, text=repo.name, font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(side="left")
        ctk.CTkLabel(
            name_row, text=f"⭐ {repo.stars_this_week}", text_color="orange",
        ).pack(side="right")

        ctk.CTkLabel(
            card, text=f"语言：{repo.language}", text_color="gray", anchor="w",
        ).pack(fill="x", padx=8)
        ctk.CTkLabel(
            card, text=repo.description or "（无描述）",
            justify="left", anchor="w", wraplength=420,
        ).pack(fill="x", padx=8, pady=2)
        ctk.CTkLabel(
            card, text="💡 " + (repo.reason or "值得关注"),
            text_color="#58a6ff", justify="left", anchor="w", wraplength=420,
        ).pack(fill="x", padx=8, pady=(2, 4))

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.pack(fill="x", padx=8, pady=(0, 6))
        liked = self.app.profile.is_interested(repo.name)
        like_button = ctk.CTkButton(
            btn_row, text="已感兴趣" if liked else "感兴趣", width=88,
            fg_color="#2ea043", state="disabled" if liked else "normal",
        )
        # 先创建按钮，再绑定回调，这样才能把按钮自身传给 _mark_like 更新状态。
        like_button.configure(
            command=lambda r=repo, b=like_button: self._mark_like(r, b)
        )
        like_button.pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            btn_row, text="打开网页", width=90, fg_color="gray",
            command=lambda r=repo: self._open_url(r),
        ).pack(side="left")

    # ---------- 行为记录 ----------
    def _mark_like(self, repo, button) -> None:
        added = self.app.profile.mark_interested(repo)
        # 不论本次是否新增，都把按钮更新成已完成状态，避免重复点击。
        if added or self.app.profile.is_interested(repo.name):
            button.configure(text="已感兴趣", state="disabled")

    def _open_url(self, repo) -> None:
        self.app.profile.record_repo(repo, "open")
        webbrowser.open(repo.url)

    # ---------- AI 主题总结（带缓存和版本保护） ----------
    def _refresh_summary(self, repos) -> None:
        ai = self.app.ai
        signature = self._content_signature(repos)
        if signature != self._summary_signature or ai is not self._summary_ai:
            self._summary_signature = signature
            self._summary_ai = ai
            self._summary_generation += 1
            self._summary_text = None
            self._summary_loading = False
        self._render_summary(repos)

    def _render_summary(self, repos) -> None:
        if not repos:
            self._summary_loading = False
            self._write_summary("暂无数据。")
            return
        ai = self.app.ai
        if not ai.available:
            self._summary_loading = False
            self._write_summary("未配置 API Key，无法生成主题总结。请前往设置页填写。")
            return
        if self._summary_text is not None:
            self._write_summary(self._summary_text)
            return
        if self._summary_loading:
            self._write_summary("正在生成主题总结…")
            return

        self._summary_loading = True
        self._write_summary("正在生成主题总结…")
        generation = self._summary_generation
        signature = self._summary_signature
        repos_snapshot = list(repos)
        threading.Thread(
            target=self._load_summary,
            args=(ai, repos_snapshot, generation, signature),
            name="gtd-topic-summary",
            daemon=True,
        ).start()

    def _load_summary(self, ai, repos, generation, signature) -> None:
        try:
            text = ai.summarize_topics(repos)
        except Exception as exc:
            text = f"生成总结失败：{exc}"
        self.app.post_ui(self._set_summary, generation, signature, text)

    def _set_summary(self, generation, signature, text) -> None:
        # 数据或 AI 设置已经变化时，丢弃旧请求的结果。
        if generation != self._summary_generation or signature != self._summary_signature:
            return
        self._summary_loading = False
        self._summary_text = text
        self._write_summary(text)

    def _retry_summary(self) -> None:
        if self._summary_loading or not self._current_repos:
            return
        self._summary_generation += 1
        self._summary_text = None
        self._summary_loading = False
        self._render_summary(self._current_repos)

    def _write_summary(self, text: str) -> None:
        self.summary_box.configure(state="normal")
        self.summary_box.delete("1.0", "end")
        self.summary_box.insert("1.0", text)
        self.summary_box.configure(state="disabled")

    # ---------- 多轮提问 ----------
    def _set_chat_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        self.input_entry.configure(state=state)
        self.send_button.configure(state=state, text="发送" if enabled else "思考中…")

    def _reset_chat(self, message: str = "") -> None:
        """丢弃旧对话和仍在路上的旧回答，开始新一轮会话。"""
        self._chat_generation += 1
        self._chat_request_id += 1
        self._chat_busy = False
        self.chat_history = []
        self._write_chat(message)
        self._set_chat_enabled(bool(self._current_repos))

    def _send_question(self) -> None:
        if self._chat_busy or not self._current_repos:
            return
        question = self.input_entry.get().strip()
        if not question:
            return
        self.input_entry.delete(0, "end")

        # 问到具体项目/技术方向时，会更新行为画像；没配 Key 也能记录兴趣。
        self.app.profile.record_question(question, self._current_repos)
        ai = self.app.ai
        if not ai.available:
            self._display_chat("你", question)
            self._display_chat("系统", "尚未配置 API Key，请前往设置页填写后重试。")
            return

        history = list(self.chat_history[-self.MAX_HISTORY_MESSAGES:])
        context = self._build_context(self._current_repos)
        self._append_chat("你", question, remember=True)
        self._chat_busy = True
        self._chat_request_id += 1
        request_id = self._chat_request_id
        generation = self._chat_generation
        self._set_chat_enabled(False)

        try:
            threading.Thread(
                target=self._answer,
                args=(ai, question, context, history, generation, request_id),
                name="gtd-chat-answer",
                daemon=True,
            ).start()
        except RuntimeError as exc:
            if self.chat_history and self.chat_history[-1].get("role") == "user":
                self.chat_history.pop()
            self._chat_busy = False
            self._set_chat_enabled(True)
            self._display_chat("系统", f"无法发送问题：{exc}")

    def _answer(self, ai, question, context, history, generation, request_id) -> None:
        try:
            answer = ai.answer_question(question, context, history)
            ok = True
        except Exception as exc:
            answer = str(exc)
            ok = False
        self.app.post_ui(
            self._on_answer, generation, request_id, ok, answer
        )

    def _on_answer(self, generation, request_id, ok, text) -> None:
        # 数据刷新或重置后，旧请求结果直接忽略。
        if generation != self._chat_generation or request_id != self._chat_request_id:
            return
        if ok:
            self._append_chat("助手", text, remember=True)
        else:
            # 失败提示只显示，不进入 chat_history，避免污染后续多轮上下文。
            self._display_chat("助手（请求失败）", text)
        self._chat_busy = False
        self._set_chat_enabled(bool(self._current_repos))
        try:
            self.input_entry.focus_set()
        except Exception:
            pass

    def _append_chat(self, who: str, text: str, remember: bool) -> None:
        if remember:
            role = "user" if who == "你" else "assistant"
            self.chat_history.append({"role": role, "content": text})
        self._display_chat(who, text)

    def _display_chat(self, who: str, text: str) -> None:
        self.chat_box.configure(state="normal")
        self.chat_box.insert("end", f"{who}：{text}\n\n")
        self.chat_box.see("end")
        self.chat_box.configure(state="disabled")

    def _write_chat(self, text: str) -> None:
        self.chat_box.configure(state="normal")
        self.chat_box.delete("1.0", "end")
        if text:
            self.chat_box.insert("1.0", f"系统：{text}\n\n")
        self.chat_box.configure(state="disabled")

    def _build_context(self, repos) -> str:
        """把推荐项目的完整信息作为提问背景，而不仅是名称和描述。"""
        if not repos:
            return "暂无数据。"
        lines = []
        for index, repo in enumerate(repos, 1):
            lines.append(
                f"{index}. {repo.name}\n"
                f"   链接：{repo.url}\n"
                f"   语言：{repo.language}；本周新增 star：{repo.stars_this_week}\n"
                f"   描述：{repo.description or '（无描述）'}\n"
                f"   推荐理由：{repo.reason or '（无）'}"
            )
        return "\n".join(lines)
