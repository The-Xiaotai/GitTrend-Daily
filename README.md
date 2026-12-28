# GitTrend-Daily

> 每天花 1 分钟，看 GitHub 上真正值得你关注的开源项目。

一个安静的 Windows 桌面工具：开机后常驻系统托盘，每天自动抓取 GitHub 本周热门项目，
抓取仓库名、描述、主要语言、本周新增 Star 和项目链接，再结合你的兴趣方向做个性化推荐——
默认展示总榜前 3 名 + 你感兴趣方向的 2 个项目。感兴趣的项目，可以在程序自带的详情窗口里
标记、打开，并针对当天榜单进行多轮提问。

AI 能力默认使用 DeepSeek API（OpenAI 兼容格式），支持自定义 base_url 和模型，用于生成主题总结、
推荐理由、回答追问，并持续更新你的兴趣画像；没有填写 Key 时会友好提示，绝不私自调用接口。
右下角每天弹出一次轻量通知卡片，可自动消失或手动关闭，安静不打扰。

> 面向初学者：代码结构清晰、模块化，关键位置都有中文注释，适合作为 Python + GUI 的学习参考。

> 项目采用 [MIT License](LICENSE) 开源，欢迎提交 Issue 和 Pull Request。

## 功能

- 开机自启动 + 系统托盘（启动后最小化到托盘，不弹主窗口）
- 每日定时抓取 [github.com/trending?since=weekly](https://github.com/trending?since=weekly)
  - 抓取内容：仓库名、描述、主要语言、本周新增 star、项目链接
- 个性化推荐：总榜前 N 名 + 兴趣方向相关项目（数量可配置）
- 右下角轻量通知卡片（可自动消失 / 手动关闭，可跳详情）
- 程序自带详情窗口：项目列表 + AI 主题总结 + 多轮提问（聊天式）
- AI 能力默认使用 DeepSeek API（OpenAI 兼容格式），支持自定义 base_url 和模型
- 设置页：API Key / base_url / 模型、推荐数量、自启动、抓取时间、「立即刷新」

### 推荐与通知规则

- 默认推荐 **总榜前 3 名 + 兴趣方向 2 个**，共 5 个；总榜数量、兴趣数量都可以在设置页改为 0~20。
- 符合兴趣的项目不足时，按榜单顺序补齐到「N + M」（已经出现过的项目不重复）；
  没有选择兴趣时同样会得到完整的 5 个推荐。
- 兴趣画像由两部分组成：你勾选的方向，以及点击「感兴趣」、打开网页、在详情窗口查看、
  针对项目或技术词提问所累积的权重。下次刷新时，AI 还会据此生成一段简短的兴趣摘要，
  用于之后的推荐理由。
- 每日通知采用**一张轻量卡片**：展示首推项目、一句推荐理由和推荐总数，默认 15 秒后自动消失，
  也可以点击「查看详情」或「关闭」。同一天只自动弹一次；完整推荐列表在程序自己的详情窗口中。

## 环境要求

- Windows
- Python 3.11 或 3.12（推荐使用 venv 虚拟环境）

## 安装与运行

在 PowerShell 中执行：

```powershell
# 1. 创建并激活虚拟环境
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. 安装依赖
python -m pip install -r requirements.txt

# 3. 运行
python main.py
```

如果 PowerShell 不允许执行激活脚本，可以先运行 `Set-ExecutionPolicy -Scope Process Bypass`，
或者跳过激活步骤，直接使用 `.\.venv\Scripts\python.exe` 执行后面的命令。

首次运行会弹出兴趣选择界面（可跳过），然后程序缩到系统托盘。

## 配置 API Key

程序不内置任何 Key，默认使用 DeepSeek 官方 API。请先在
[DeepSeek 开放平台](https://platform.deepseek.com/api_keys) 创建你自己的 API Key，
再到托盘菜单 →「设置」填写：

- **API Key**：你自己的 DeepSeek API Key
- **Base URL**：默认 `https://api.deepseek.com`
- **模型名称**：默认 `deepseek-flash`（官方当前推荐的模型名）

DeepSeek 的接口格式与 OpenAI 兼容，因此也支持其他兼容服务：把 Base URL 和模型名称改成
对应服务商提供的值即可（例如 Ollama 的本地地址）。如果之前已经保存过旧的默认值
`https://api.openai.com/v1` / `gpt-4o-mini`，请在设置页把这两项更新为 DeepSeek 的值，
或清空 Base URL 和模型名称后再保存（留空会自动恢复默认值）。

为了减少等待时间和不必要的 token 消耗，程序直连 DeepSeek 官方接口时会关闭思考模式
（`thinking: {"type": "disabled"}`），适合主题总结、推荐理由和多轮问答这些轻量任务。

没填 Key 时，程序会提示去设置页填写，不会偷偷调用任何接口。

**API Key 的安全提示**：Key 会以明文保存在本机 SQLite 数据库的 `settings` 表中，没有加密。
请不要把数据库文件或截图发给别人，也不要把 `data/` 下的运行数据提交到 Git。

## 开机自启动

通过 Windows「启动文件夹」实现（无需管理员权限）。在托盘菜单或设置页里勾选/取消即可，
也可手动删除 `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\GitTrend-Daily.vbs`。

启动脚本会记录当前程序目录和 Python 路径。如果移动了项目文件夹、虚拟环境或打包后的 EXE，
请先在托盘菜单中关闭再重新开启一次开机自启动。

## 数据保存在哪里

- **源码运行**：项目目录下的 `data/gittrend.db`（设置、兴趣、行为、每日推荐）和
  `data/cache/trending_YYYY-MM-DD.json`（当日抓取缓存）。
- **PyInstaller 打包运行**：`%LOCALAPPDATA%\GitTrend-Daily\data\` 下的同名文件。
- 想使用单独的便携数据目录，可以在启动前设置环境变量 `GITTREND_DATA_DIR`。
- 删除数据库会重置设置、兴趣画像和缓存（包括已填写的 API Key），操作前请先备份。

## 项目结构

```
GitTrend-Daily/
├── main.py               # 入口：初始化、线程调度、托盘/窗口协调
├── core/                 # 核心逻辑（与界面无关）
│   ├── config.py         # 全局常量与路径
│   ├── storage.py        # SQLite 数据存储
│   ├── scraper.py        # 抓取 GitHub Trending（requests + BeautifulSoup）
│   ├── ai_client.py      # DeepSeek / OpenAI 兼容接口封装
│   ├── recommender.py    # 推荐逻辑
│   ├── user_profile.py   # 用户兴趣画像
│   ├── interest_rules.py # 兴趣方向与仓库关键词匹配规则
│   ├── refresh_service.py # 后台刷新：抓取→推荐→理由→画像摘要→保存
│   └── autostart.py      # 开机自启动（启动文件夹）
├── ui/                   # 界面（CustomTkinter / pystray）
│   ├── tray.py           # 系统托盘
│   ├── popup.py          # 右下角通知卡片
│   ├── main_window.py    # 主窗口（项目列表 + 总结 + 聊天）
│   ├── settings.py       # 设置页
│   └── onboarding.py     # 首次兴趣选择
├── tests/                # 离线测试（模拟抓取与 AI，不访问网络、不写真实数据）
├── .github/              # Issue / PR 模板和 GitHub Actions 测试工作流
├── data/                 # 运行期生成：数据库与缓存（不入库）
├── assets/               # 资源目录
├── requirements.txt
├── CONTRIBUTING.md       # 参与贡献指南
├── SECURITY.md           # 安全问题报告与数据安全说明
├── LICENSE               # MIT 许可证
└── README.md
```

## 线程模型（初学者可重点看 main.py）

- **主线程**：tkinter 事件循环，所有窗口、弹窗都在这里。
- **托盘线程**：pystray 在独立线程运行。
- **定时任务线程**：`schedule` 循环，到点触发抓取。
- **刷新/AI 线程**：抓取、生成推荐理由、主题总结和问答都在后台完成；每次请求带版本号，
  过期的结果会被丢弃，不会覆盖较新的推荐或聊天回答。

后台线程不直接操作界面，而是通过 `queue.Queue` 把任务投递回主线程（见 `Application.post_ui` / `_poll_queue`），
避免 tkinter 线程安全问题。

## 开发与测试

安装依赖后，在项目根目录运行离线测试：

```powershell
python -m unittest discover -s tests -v
```

测试覆盖配置校验、AI 请求格式与错误处理、SQLite 存储、兴趣画像、推荐规则和后台刷新流程。
测试使用内存数据库、假响应和假 AI，不会访问 GitHub 或真实 AI 接口，也不需要填写 API Key。
仓库已配置 GitHub Actions，在 Windows + Python 3.11 / 3.12 上自动运行同一套测试。

欢迎参与改进！提交代码前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 抓取失败怎么办

抓取逻辑封装在 `core/scraper.py` 的 `parse_trending_html()` / `parse_one_repo()`。
如果 GitHub 改版导致解析不到项目，程序会弹出友好提示而不是崩溃，只需修改这两个函数即可。

## 常见问题

- **托盘图标不显示**：确认 `pystray`、`Pillow` 已安装；部分精简版 Windows 可能需重启资源管理器。
- **AI 返回报错**：确认使用了 DeepSeek 的 API Key，base_url 为 `https://api.deepseek.com`，
  模型名为 `deepseek-flash`（或你在 DeepSeek 控制台确认可用的模型），并检查账户余额与网络。
- **开机自启动没生效**：确认启动文件夹里生成了 `GitTrend-Daily.vbs`，且项目、venv 或 EXE 的路径没有移动；
  移动后重新开关一次自启动即可。

## 打包为 EXE（可选）

```bash
python -m pip install pyinstaller
python -m PyInstaller --noconsole --name GitTrend-Daily --collect-all customtkinter main.py
```

运行数据会自动写到 `%LOCALAPPDATA%\GitTrend-Daily\data`，不需要把 `data/` 放到 EXE 旁边。
打包后的开机自启动会直接启动 EXE，不再依赖 `pythonw.exe`。PyInstaller 打包涉及依赖数据文件，
首次操作请对照 CustomTkinter 的打包说明；源码运行不需要这一步。

## 给初学者的阅读顺序

1. `core/config.py` → `core/storage.py`：先看常量和 SQLite 读写。
2. `core/scraper.py` → `core/recommender.py` → `core/user_profile.py`：理解数据如何变成推荐。
3. `core/refresh_service.py`：看后台任务怎样安全地更新数据。
4. `main.py`：最后看线程、队列和窗口如何协作。

项目中的 `core/` 不依赖界面库，可以单独阅读和测试；修改兴趣关键词时只需编辑
`core/interest_rules.py`，修改推荐数量上限时编辑 `core/config.py`。

## 参与贡献

欢迎反馈 Bug、改进文档或提交小功能。开始之前请先阅读：

- [CONTRIBUTING.md](CONTRIBUTING.md)：开发环境、代码约定和 Pull Request 流程；
- [SECURITY.md](SECURITY.md)：如何私密报告安全问题，以及 API Key 在本地如何保存。

请不要在 Issue、Pull Request、截图或日志中公开 API Key、数据库文件或其他隐私信息。

## 免责声明

本项目是个人学习与技术交流项目，与 GitHub、DeepSeek 官方没有关联。
GitHub Trending 页面结构、第三方 AI 接口和可用模型都可能随时变化；请遵守相关网站和
API 服务的使用条款，并自行评估第三方兼容服务的隐私政策与费用。

## 许可证

本项目基于 [MIT License](LICENSE) 开源，Copyright (c) 2026 GitTrend-Daily contributors。
