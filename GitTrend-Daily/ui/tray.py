"""系统托盘图标与菜单。"""
import pystray
from PIL import Image, ImageDraw


def _create_image():
    """在内存中画一个简单的上升趋势图标（无需额外图片文件）。"""
    size = 64
    img = Image.new("RGB", (size, size), (36, 41, 46))  # GitHub 深色背景
    draw = ImageDraw.Draw(img)
    # 画一条上升的折线
    points = [(8, 48), (22, 38), (32, 44), (46, 24), (56, 14)]
    draw.line(points, fill=(255, 255, 255), width=5)
    for p in points:
        draw.ellipse([p[0] - 4, p[1] - 4, p[0] + 4, p[1] + 4], fill=(255, 255, 255))
    return img


class Tray:
    """托盘控制器，负责创建图标和菜单。

    注意：pystray 的菜单回调运行在托盘线程，不能直接操作 Tk 窗口。
    所以这里所有动作都通过 app.post_ui(...) 投递到主线程执行。
    """

    def __init__(self, app):
        self.app = app
        menu = pystray.Menu(
            pystray.MenuItem("打开主窗口", self._on_open, default=True),
            pystray.MenuItem("立即刷新", self._on_refresh),
            pystray.MenuItem("设置", self._on_settings),
            pystray.MenuItem(
                "开机自启动",
                self._on_toggle_autostart,
                # checked 用回调动态反映当前状态
                checked=lambda item: self.app.autostart_enabled(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出", self._on_quit),
        )
        self.icon = pystray.Icon("GitTrend-Daily", _create_image(), "GitTrend-Daily", menu)

    def run(self) -> None:
        """阻塞运行托盘（一般在独立线程中调用）。"""
        self.icon.run()

    def stop(self) -> None:
        self.icon.stop()

    def _post(self, fn, *args, **kwargs) -> None:
        """把托盘线程里的动作安全地交给 Tk 主线程。"""
        self.app.post_ui(fn, *args, **kwargs)

    # pystray 回调固定签名：(icon, item)，这里用不到，用下划线忽略
    def _on_open(self, icon, item):
        self._post(self.app.show_main_window)

    def _on_refresh(self, icon, item):
        self._post(self.app.refresh, force=True, notify=True)

    def _on_settings(self, icon, item):
        self._post(self.app.show_settings)

    def _on_toggle_autostart(self, icon, item):
        self._post(self.app.toggle_autostart)

    def _on_quit(self, icon, item):
        self._post(self.app.quit)
