"""测试辅助：把项目根目录加入导入路径，并为缺少第三方包的环境提供占位模块。

正常安装 requirements.txt 后会直接使用真正的 requests 和 beautifulsoup4。
这里只在没有安装时提供最小占位，让纯逻辑测试仍然可以运行；
涉及网络的测试全部用假响应替换 requests.post，不会访问真实服务。
"""
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _install_optional_stubs() -> None:
    try:
        import requests  # noqa: F401
    except ModuleNotFoundError:
        requests_stub = types.ModuleType("requests")

        class RequestException(Exception):
            """测试占位用的请求异常基类。"""

        class HTTPError(RequestException):
            """测试占位用的 HTTP 异常。"""

        def _unexpected_post(*args, **kwargs):
            raise AssertionError("测试中应使用 unittest.mock 替换 requests.post")

        requests_stub.RequestException = RequestException
        requests_stub.HTTPError = HTTPError
        requests_stub.post = _unexpected_post
        requests_stub.get = _unexpected_post
        requests_stub.exceptions = types.SimpleNamespace(
            RequestException=RequestException,
            HTTPError=HTTPError,
        )
        sys.modules["requests"] = requests_stub

    try:
        import bs4  # noqa: F401
    except ModuleNotFoundError:
        bs4_stub = types.ModuleType("bs4")
        bs4_stub.BeautifulSoup = object
        sys.modules["bs4"] = bs4_stub


_install_optional_stubs()
