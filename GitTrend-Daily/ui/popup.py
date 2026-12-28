"""右下角通知卡片（轻量、不打扰）。

采用单卡片设计：卡片只展示首推项目、一句理由和推荐总数，
避免默认推荐 5 个项目时一次弹出多层窗口。完整列表在详情窗口中查看。
"""
import tkinter as tk

import customtkinter as ctk


def _get_work_area(widget):
    """返回 Windows 桌面可用区域（不含任务栏）；失败时退回整个屏幕。"""
    try:
        import ctypes
        from ctypes import wintypes

        rect = wintypes.RECT()
        # SPI_GETWORKAREA = 0x0030：获取主显示器去掉任务栏后的区域。
        ok = ctypes.windll.user32.SystemParametersInfoW(
            0x0030, 0, ctypes.byref(rect), 0
        )
        if ok:
            return rect.left, rect.top, rect.right, rect.bottom
    except Exception:
        pass
    return 0, 0, widget.winfo_screenwidth(), widget.winfo_screenheight()


def _shorten(text: str, limit: int) -> str:
    """折叠空白并截断过长文本，保证卡片不会被超长内容撑出屏幕。"""
    clean = " ".join(str(text or "").split())
    return clean if len(clean) <= limit else clean[: limit - 1] + "…"


class PopupCard(ctk.CTkToplevel):
    """轻量通知卡片，可自动消失或手动关闭。"""

    def __init__(self, master, repos_with_reason, on_detail,
                 auto_dismiss_ms: int = 15000,
                 title: str = "今日 GitHub 热门推荐",
                 action_text: str = "查看详情"):
        super().__init__(master)
        self.on_detail = on_detail
        self._timer = None
        self._card_width = 380

        # 无边框、置顶的小窗
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self._build_ui(title, list(repos_with_reason or []), action_text)
        self._place_bottom_right()

        # 自动消失
        if auto_dismiss_ms and auto_dismiss_ms > 0:
            self._timer = self.after(auto_dismiss_ms, self.dismiss)

    def _build_ui(self, title: str, items, action_text: str) -> None:
        content = ctk.CTkFrame(self, fg_color="transparent", width=self._card_width)
        content.pack(fill="both", expand=True)

        ctk.CTkLabel(
            content, text=title,
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(12, 6))

        if items:
            name, reason = items[0]
        else:
            name, reason = "暂无推荐", "点击查看详情或稍后手动刷新。"

        ctk.CTkLabel(
            content, text=_shorten(name, 80),
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(0, 3))
        ctk.CTkLabel(
            content, text=_shorten(reason, 170) or "值得关注",
            font=ctk.CTkFont(size=12), text_color="gray",
            wraplength=self._card_width - 32, justify="left", anchor="w",
        ).pack(fill="x", padx=16)

        if len(items) > 1:
            ctk.CTkLabel(
                content,
                text=f"今天共为你挑选了 {len(items)} 个项目，点击查看完整列表。",
                font=ctk.CTkFont(size=12), text_color="gray",
                wraplength=self._card_width - 32, justify="left", anchor="w",
            ).pack(fill="x", padx=16, pady=(6, 0))

        btn_row = ctk.CTkFrame(content, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(10, 12))
        ctk.CTkButton(btn_row, text="关闭", width=76,
                      command=self.dismiss).pack(side="right", padx=(6, 0))
        ctk.CTkButton(btn_row, text=action_text, width=100,
                      command=self._on_detail).pack(side="right")

    def _place_bottom_right(self) -> None:
        """先测量内容真实高度，再放到屏幕工作区的右下角。"""
        left, top, right, bottom = _get_work_area(self)
        max_width = max(280, right - left - 16)
        width = min(self._card_width, max_width)
        # 宽度固定后再让 Tk 计算高度，避免标签换行高度被固定 geometry 裁掉。
        self.geometry(f"{width}x10")
        self.update_idletasks()
        height = max(self.winfo_reqheight(), 1)
        height = min(height, max(120, bottom - top - 16))
        x = max(left + 8, right - width - 16)
        y = max(top + 8, bottom - height - 16)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _on_detail(self) -> None:
        callback = self.on_detail
        self.dismiss()
        if callback:
            callback()

    def dismiss(self) -> None:
        """取消定时器并销毁卡片；可安全地重复调用。"""
        self._cancel_timer()
        try:
            if self.winfo_exists():
                self.destroy()
        except tk.TclError:
            pass

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            try:
                self.after_cancel(self._timer)
            except tk.TclError:
                pass
            self._timer = None
