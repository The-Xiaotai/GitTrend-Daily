# 参与贡献

感谢你愿意改进 GitTrend-Daily！这是一个面向 Python 初学者的桌面项目，欢迎提交
Bug 反馈、文档改进、界面优化和小而清晰的功能。

## 开始之前

- 使用 Windows + Python 3.11 或 3.12。
- 先搜索已有的 Issue，避免重复反馈。
- 不要在任何 Issue、Pull Request、截图或测试代码中粘贴真实的 API Key、
  数据库文件或私人聊天记录。需要演示时请使用 `sk-xxxxxxxx` 这类假数据。
- 提交代码前请先安装依赖并运行测试：

  ```powershell
  python -m venv .venv
  .\.venv\Scripts\Activate.ps1
  python -m pip install -r requirements.txt
  python -m unittest discover -s tests -v
  ```

  如果 PowerShell 阻止激活脚本，可以临时执行
  `Set-ExecutionPolicy -Scope Process Bypass`，或者直接使用
  `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`。

## 报告 Bug

请使用 Issue 模板，尽量提供以下信息：

- Windows 版本和 Python 版本；
- 复现步骤、预期结果和实际结果；
- 错误提示或截图（请先遮住 API Key、用户名、仓库私有信息）；
- 如果问题和抓取有关，请说明当时能否正常访问 GitHub Trending。

## 提交代码

1. 先 Fork 仓库并创建独立分支，例如 `fix/tray-startup` 或 `docs/readme`。
2. 每个 Pull Request 尽量只解决一个问题，避免混入无关的大规模格式化。
3. 保持项目现有的模块划分：
   - `core/` 不依赖界面库；
   - 界面代码放在 `ui/`；
   - 后台线程不直接操作 tkinter 控件，通过 `Application.post_ui` 投递到主线程。
4. 新增或修改核心逻辑时，请同步补充 `tests/` 下的离线测试。测试不得访问真实网络、
   真实 AI 接口，也不得写入真实用户数据。
5. 保持中文注释简洁、解释“为什么”，变量和函数使用清晰的小写英文命名。
6. 更新 README 中受影响的说明，并在 Pull Request 中写明修改内容和测试结果。

## 代码风格

- 4 个空格缩进，UTF-8 编码，文件末尾保留一个换行。
- Python 代码遵循 PEP 8 的基本要求；没有引入额外的格式化工具依赖。
- 面向用户的界面文字和错误提示使用中文，便于目标用户理解。
- 不要在代码中硬编码 API Key、个人路径、邮箱或其他隐私信息。

## 行为准则

请友善、耐心地讨论问题，尊重不同经验水平的贡献者。不接受人身攻击、骚扰、
歧视，以及公开他人密钥或隐私信息的行为。维护者可以对违反准则的内容进行编辑或删除。

## 许可证

提交贡献即表示你同意你的贡献按照本项目的 [MIT License](LICENSE) 发布。
