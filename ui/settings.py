"""设置窗口：API 配置、推荐数量、兴趣标签、自启动和抓取时间。

界面层只负责“收集表单 + 校验”。真正写数据库、重建 AI 客户端、
重设定时任务由 Application.on_save 完成，这样逻辑更容易测试和维护。
"""
import customtkinter as ctk

from core import autostart, config


class SettingsWindow(ctk.CTkToplevel):
    def __init__(self, master, storage, on_save):
        super().__init__(master)
        self.storage = storage
        self.on_save = on_save
        self.interest_vars = {}

        self.title("设置")
        self.geometry("560x720")
        self.minsize(520, 620)
        self._build_ui()
        self._load_values()

    # ---------- 构建界面 ----------
    def _section_title(self, text: str, top_pad: int = 14) -> None:
        ctk.CTkLabel(
            self, text=text, font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(anchor="w", padx=24, pady=(top_pad, 2))

    def _build_ui(self) -> None:
        self._section_title("AI 配置", 12)
        ctk.CTkLabel(
            self, text="DeepSeek API Key（留空则只使用本地推荐，不调用 AI）",
            text_color="gray",
        ).pack(anchor="w", padx=24)
        self.api_key_entry = ctk.CTkEntry(self, show="*")
        self.api_key_entry.pack(fill="x", padx=24, pady=(3, 5))

        ctk.CTkLabel(
            self, text="Base URL（默认 DeepSeek，也可填写其他 OpenAI 兼容服务）",
            text_color="gray",
        ).pack(
            anchor="w", padx=24
        )
        self.base_url_entry = ctk.CTkEntry(self)
        self.base_url_entry.pack(fill="x", padx=24, pady=(3, 5))

        ctk.CTkLabel(
            self, text="模型名称（DeepSeek 默认使用 deepseek-flash）", text_color="gray"
        ).pack(anchor="w", padx=24)
        self.model_entry = ctk.CTkEntry(self)
        self.model_entry.pack(fill="x", padx=24, pady=(3, 5))

        # ---------- 推荐配置 ----------
        self._section_title("推荐配置")
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(anchor="w", padx=24, pady=4)
        ctk.CTkLabel(row, text="总榜前 N 名：").pack(side="left")
        self.top_entry = ctk.CTkEntry(row, width=64)
        self.top_entry.pack(side="left", padx=(0, 16))
        ctk.CTkLabel(row, text="兴趣方向项目数：").pack(side="left")
        self.interest_entry = ctk.CTkEntry(row, width=64)
        self.interest_entry.pack(side="left")
        ctk.CTkLabel(
            self,
            text=(
                f"每项可填 0~{config.MAX_RECOMMEND_COUNT}；总数 = N + M。"
                "符合条件的兴趣项目不足时，会按榜单顺序补足。"
            ),
            text_color="gray", justify="left", anchor="w",
        ).pack(fill="x", padx=24)

        # ---------- 兴趣方向 ----------
        self._section_title("兴趣方向（可多选，也可以全不选）")
        grid = ctk.CTkFrame(self, fg_color="transparent")
        grid.pack(fill="x", padx=24, pady=3)
        options = config.INTEREST_OPTIONS
        for index, option in enumerate(options):
            var = ctk.BooleanVar(value=False)
            checkbox = ctk.CTkCheckBox(grid, text=option, variable=var, width=110)
            checkbox.grid(row=index // 4, column=index % 4, sticky="w", padx=4, pady=4)
            self.interest_vars[option] = var

        # ---------- 其他 ----------
        self._section_title("其他")
        self.autostart_var = ctk.BooleanVar(value=False)
        self.autostart_check = ctk.CTkCheckBox(
            self, text="开机自启动", variable=self.autostart_var,
        )
        self.autostart_check.pack(anchor="w", padx=24, pady=(3, 5))
        time_row = ctk.CTkFrame(self, fg_color="transparent")
        time_row.pack(anchor="w", padx=24, pady=2)
        ctk.CTkLabel(time_row, text="每天抓取时间（HH:MM）：").pack(side="left")
        self.time_entry = ctk.CTkEntry(time_row, width=96)
        self.time_entry.pack(side="left")
        ctk.CTkLabel(
            self, text="提示：API Key 只保存在本机 data/gittrend.db 中，请勿分享该文件。",
            text_color="gray",
        ).pack(anchor="w", padx=24, pady=(3, 0))

        # 校验失败时在窗口内提示，不关闭窗口、不保存。
        self.error_label = ctk.CTkLabel(
            self, text="", text_color="#e5534b", justify="left", anchor="w",
            wraplength=500,
        )
        self.error_label.pack(fill="x", padx=24, pady=(5, 0))

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(pady=(6, 12))
        ctk.CTkButton(btns, text="取消", width=86, fg_color="gray",
                      command=self.destroy).pack(side="left", padx=6)
        ctk.CTkButton(btns, text="保存", width=92,
                      command=lambda: self._save(False)).pack(side="left", padx=6)
        ctk.CTkButton(btns, text="保存并刷新", width=120,
                      command=lambda: self._save(True)).pack(side="left", padx=6)

    # ---------- 读取与校验 ----------
    def _load_values(self) -> None:
        def text_setting(key: str, default: str) -> str:
            """旧数据库里可能有 null、数字等脏值，只把字符串填进输入框。"""
            value = self.storage.get_setting(key, default)
            return value.strip() if isinstance(value, str) else default

        self.api_key_entry.insert(0, text_setting("api_key", ""))
        self.base_url_entry.insert(
            0, text_setting("base_url", config.DEFAULT_BASE_URL) or config.DEFAULT_BASE_URL
        )
        self.model_entry.insert(
            0, text_setting("model", config.DEFAULT_MODEL) or config.DEFAULT_MODEL
        )
        top, interest = config.normalize_recommend_counts(
            self.storage.get_setting("top_count", config.DEFAULT_TOP_COUNT),
            self.storage.get_setting("interest_count", config.DEFAULT_INTEREST_COUNT),
        )
        self.top_entry.insert(0, str(top))
        self.interest_entry.insert(0, str(interest))
        try:
            fetch_time = config.validate_fetch_time(
                self.storage.get_setting("fetch_time", config.DEFAULT_FETCH_TIME)
            )
        except ValueError:
            fetch_time = config.DEFAULT_FETCH_TIME
        self.time_entry.insert(0, fetch_time)

        raw_interests = self.storage.get_interests()
        selected = (
            {item for item in raw_interests if isinstance(item, str)}
            if isinstance(raw_interests, list) else set()
        )
        for option, var in self.interest_vars.items():
            var.set(option in selected)
        # 以真实启动脚本是否存在为准，避免数据库与系统状态不一致。
        self.autostart_var.set(bool(autostart.is_enabled()))

    def set_autostart_state(self, enabled: bool) -> None:
        """托盘切换自启动后，同步已经打开的设置窗口中的复选框。"""
        self.autostart_var.set(bool(enabled))

    def _collect_values(self) -> dict:
        top = config.validate_recommend_count(self.top_entry.get(), "总榜数量")
        interest = config.validate_recommend_count(
            self.interest_entry.get(), "兴趣数量"
        )
        fetch_time = config.validate_fetch_time(self.time_entry.get())
        base_url = config.validate_base_url(self.base_url_entry.get())
        model = self.model_entry.get().strip() or config.DEFAULT_MODEL
        return {
            "api_key": self.api_key_entry.get().strip(),
            "base_url": base_url,
            "model": model,
            "top_count": top,
            "interest_count": interest,
            "fetch_time": fetch_time,
            "interests": [
                option for option, var in self.interest_vars.items() if var.get()
            ],
            "autostart": bool(self.autostart_var.get()),
        }

    def _save(self, refresh_after: bool) -> None:
        try:
            values = self._collect_values()
        except ValueError as exc:
            self.error_label.configure(text=f"无法保存：{exc}")
            return
        self.error_label.configure(text="")
        if self.on_save(values, refresh_after):
            self.destroy()
