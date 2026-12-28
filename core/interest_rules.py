"""兴趣标签与项目之间的匹配规则。

推荐逻辑如果直接用 `"AI" in 描述` 判断，会把 Email、Tailwind 误判成 AI，
把 Django 误判成 Go。这里把规则集中起来：
- 编程语言按“语言字段完全相等”匹配；
- 英文关键词按“完整单词”匹配，避免子串误伤；
- 中文关键词直接做包含匹配。

以后想增加方向或关键词，只需要修改 INTEREST_RULES。
"""
import re
from typing import Dict, Set, Tuple


# 每个方向包含语言和关键词两类线索。规则尽量使用明确的技术词汇。
INTEREST_RULES: Dict[str, Dict[str, Set[str]]] = {
    "AI": {
        "languages": set(),
        "keywords": {
            "ai", "artificial intelligence", "machine learning", "deep learning",
            "llm", "large language model", "agent", "agentic", "chatbot",
            "rag", "retrieval-augmented generation", "inference", "fine-tuning",
            "transformer", "diffusion", "neural network", "gpt", "openai",
            "claude", "gemini", "llama", "mcp", "model context protocol",
            "computer vision", "nlp", "embedding", "generative",
            "人工智能", "机器学习", "大模型", "智能体",
        },
    },
    "Rust": {
        "languages": {"rust"},
        "keywords": {"rust", "rustc", "cargo"},
    },
    "Python": {
        "languages": {"python"},
        "keywords": {"python", "pypi", "django", "flask", "fastapi", "pandas", "numpy"},
    },
    "前端": {
        "languages": {"javascript", "typescript", "html", "css", "vue", "svelte"},
        "keywords": {
            "frontend", "front-end", "front end", "react", "vue", "svelte",
            "angular", "tailwind", "next.js", "nextjs", "nuxt", "vite",
            "webpack", "css", "ui component", "component library", "前端",
        },
    },
    "工具": {
        "languages": set(),
        "keywords": {
            "tool", "tooling", "cli", "command-line", "command line", "utility",
            "productivity", "editor", "plugin", "extension", "terminal",
            "automation", "devtools", "developer tool", "workflow",
            "工具", "插件", "命令行",
        },
    },
    "系统编程": {
        "languages": {"c", "c++", "rust", "zig", "assembly"},
        "keywords": {
            "operating system", "kernel", "driver", "compiler", "runtime",
            "filesystem", "file system", "bootloader", "hypervisor", "syscall",
            "low-level", "low level", "systems programming", "system programming",
            "memory allocator", "emulator", "virtual machine", "ebpf",
            "wasm", "webassembly", "操作系统", "内核", "编译器", "驱动程序",
        },
    },
    "Go": {
        "languages": {"go"},
        "keywords": {"golang"},
    },
    "数据库": {
        "languages": {"sql"},
        "keywords": {
            "database", "sql", "nosql", "dbms", "postgres", "postgresql",
            "sqlite", "mysql", "redis", "mongodb", "clickhouse", "duckdb",
            "storage engine", "query engine", "key-value", "vector database",
            "vector store", "oltp", "olap", "数据库",
        },
    },
}


def _normalize(text: str) -> str:
    return (text or "").lower()


def _contains_keyword(text: str, keyword: str) -> bool:
    """中文做包含匹配；英文用非字母数字边界匹配完整单词。"""
    keyword = _normalize(keyword)
    if not keyword:
        return False
    if any("\u4e00" <= ch <= "\u9fff" for ch in keyword):
        return keyword in text
    # 允许简单的英文复数：tool / tools、database / databases。
    # (?<![a-z0-9]) 和 (?![a-z0-9]) 保证不会把 ai 匹配到 email 中间。
    pattern = rf"(?<![a-z0-9]){re.escape(keyword)}s?(?![a-z0-9])"
    return re.search(pattern, text) is not None

def repo_matches_interest(repo, interest: str) -> bool:
    """判断一个 Repo 是否命中指定兴趣方向。"""
    rule = INTEREST_RULES.get(interest)
    if not rule:
        return False

    language = _normalize(getattr(repo, "language", "")).strip()
    if language in rule["languages"]:
        return True

    # 仓库所属用户名也可能碰巧含关键词，因此只匹配仓库短名和描述。
    full_name = getattr(repo, "name", "") or ""
    short_name = full_name.rsplit("/", 1)[-1]
    text = _normalize(f"{short_name} {getattr(repo, 'description', '')}")
    return any(_contains_keyword(text, keyword) for keyword in rule["keywords"])


def matching_labels(repo) -> Tuple[str, ...]:
    """返回这个项目命中的所有兴趣标签（保持配置顺序）。"""
    return tuple(
        label for label in INTEREST_RULES if repo_matches_interest(repo, label)
    )


def labels_in_text(text: str) -> Tuple[str, ...]:
    """从用户提问中识别兴趣标签，用于更新兴趣画像。

    只匹配词表中的关键词，不直接匹配 "Go" 这样的短词，避免把英文动词误判。
    """
    normalized = _normalize(text)
    if not normalized:
        return ()
    labels = []
    for label, rule in INTEREST_RULES.items():
        if any(_contains_keyword(normalized, kw) for kw in rule["keywords"]):
            labels.append(label)
    return tuple(labels)
