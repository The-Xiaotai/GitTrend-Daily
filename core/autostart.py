"""开机自启动（通过 Windows 启动文件夹实现）。

原理：在用户启动文件夹里放一个 .vbs 脚本，由它调用 pythonw.exe
（无控制台窗口）启动 main.py。不需要管理员权限，也方便手动删除。

两个容易踩的坑：
1. python.exe 要替换成同目录下的 pythonw.exe，不能用字符串截取“猜”路径。
2. 脚本含中文路径时必须使用 UTF-16 带 BOM，Windows Script Host 才能正确读取。
"""
import os
import sys

from . import config

SCRIPT_NAME = "GitTrend-Daily.vbs"


def _startup_dir() -> str:
    """返回当前用户的 Windows 启动文件夹路径。"""
    appdata = os.environ.get("APPDATA", "")
    return os.path.join(
        appdata, "Microsoft", "Windows", "Start Menu", "Programs", "Startup"
    )


def _script_path() -> str:
    return os.path.join(_startup_dir(), SCRIPT_NAME)


def _pythonw_path() -> str:
    """找到无控制台窗口的启动程序。

    源码运行时 Python 通常同时提供 python.exe / pythonw.exe；
    打包后则直接启动 EXE，不能再去找 pythonw.exe。
    """
    exe = os.path.abspath(sys.executable)
    if getattr(sys, "frozen", False):
        return exe
    folder, filename = os.path.split(exe)
    if filename.lower() == "python.exe":
        return os.path.join(folder, "pythonw.exe")
    return exe


def is_enabled() -> bool:
    """启动脚本存在，就认为开机自启动已开启。"""
    return os.path.isfile(_script_path())


def _vbs_string(value: str) -> str:
    """生成 VBScript 字符串字面量（内部双引号需要写成两个）。"""
    return '"' + str(value).replace('"', '""') + '"'


def _quoted_expr(value: str) -> str:
    """生成运行时带双引号的表达式，便于 VBScript 安全处理空格和中文。"""
    return f"q & {_vbs_string(value)} & q"


def _build_script(pythonw: str, main_py: str = "") -> str:
    """拼出启动脚本内容，单独封装便于测试。"""
    command = _quoted_expr(pythonw)
    if main_py:
        command += " & \" \" & " + _quoted_expr(main_py)

    # 用 Chr(34) 表示双引号，避免多层转义。WindowStyle 0 表示隐藏窗口。
    return (
        'Set ws = CreateObject("WScript.Shell")\r\n'
        "q = Chr(34)\r\n"
        f"ws.CurrentDirectory = {_vbs_string(config.BASE_DIR)}\r\n"
        f"ws.Run {command}, 0, False\r\n"
    )


def enable() -> None:
    """写入 UTF-16（带 BOM）的 .vbs 启动脚本，并先写临时文件再替换。"""
    startup_dir = _startup_dir()
    if not os.path.isdir(startup_dir):
        raise OSError(f"未找到启动文件夹：{startup_dir}")

    pythonw = _pythonw_path()
    if not os.path.isfile(pythonw):
        raise OSError(f"未找到无窗口启动程序：{pythonw}")

    main_py = ""
    if not getattr(sys, "frozen", False):
        main_py = os.path.join(config.BASE_DIR, "main.py")
        if not os.path.isfile(main_py):
            raise OSError(f"未找到程序入口：{main_py}")

    content = _build_script(pythonw, main_py)
    path = _script_path()
    temp_path = path + ".tmp"
    try:
        # encoding="utf-16" 会自动写入 BOM，WSH 才能识别其中的中文路径。
        with open(temp_path, "w", encoding="utf-16", newline="") as f:
            f.write(content)
        os.replace(temp_path, path)
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


def disable() -> None:
    """关闭自启动：删除 .vbs 脚本。已经不存在时忽略。"""
    path = _script_path()
    if os.path.exists(path):
        os.remove(path)
