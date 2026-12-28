"""首次使用的兴趣选择界面。"""
import customtkinter as ctk

from core.user_profile import UserProfile


class OnboardingWindow(ctk.CTkToplevel):
    def __init__(self, master, profile: UserProfile, on_done):
        super().__init__(master)
        self.profile = profile
        self.on_done = on_done
        self.checkboxes = {}
        self._finished = False

        self.title("选择你感兴趣的方向")
        self.geometry("460x420")
        self.resizable(False, False)

        self._build_ui()
        # 点右上角关闭等于「跳过」
        self.protocol("WM_DELETE_WINDOW", self._skip)

    def _build_ui(self) -> None:
        ctk.CTkLabel(
            self, text="欢迎使用 GitTrend-Daily 👋",
            font=ctk.CTkFont(size=18, weight="bold"),
        ).pack(pady=(24, 6))
        ctk.CTkLabel(
            self, text="勾选你感兴趣的方向，我们会据此推荐项目（可跳过）",
            text_color="gray",
        ).pack(pady=(0, 12))

        grid = ctk.CTkFrame(self, fg_color="transparent")
        grid.pack(padx=20, pady=4)
        options = UserProfile.interest_options()
        for i, opt in enumerate(options):
            var = ctk.BooleanVar(value=False)
            cb = ctk.CTkCheckBox(grid, text=opt, variable=var)
            cb.grid(row=i // 2, column=i % 2, sticky="w", padx=10, pady=6)
            self.checkboxes[opt] = var

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(pady=16)
        ctk.CTkButton(btns, text="跳过", width=100, fg_color="gray",
                      command=self._skip).pack(side="left", padx=8)
        ctk.CTkButton(btns, text="开始使用", width=120,
                      command=self._save).pack(side="left", padx=8)

    def _selected(self):
        return [opt for opt, var in self.checkboxes.items() if var.get()]

    def _save(self) -> None:
        self.profile.set_interests(self._selected())
        self._finish()

    def _skip(self) -> None:
        self._finish()

    def _finish(self) -> None:
        # 保存和点击右上角可能连续触发，确保 on_done 只执行一次。
        if self._finished:
            return
        self._finished = True
        self.destroy()
        if self.on_done:
            self.on_done()
