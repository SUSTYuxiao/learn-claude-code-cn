#!/usr/bin/env python3
"""
v4_skills_agent.py - Mini Claude Code: Skills 机制 (~550 行)

核心理念: "知识外部化"
============================================
v3 给了我们用于任务分解的子代理。但有一个更深层的问题：

    模型如何知道如何处理特定领域的任务？

- 处理 PDF？它需要知道 pdftotext vs PyMuPDF
- 构建 MCP 服务器？它需要协议规范和最佳实践
- 代码审查？它需要系统的检查清单

这些知识不是工具 - 它是专业知识。Skills 通过让
模型按需加载领域知识来解决这个问题。

范式转变：知识外部化
--------------------------------------------
传统 AI：知识锁定在模型参数中
  - 教授新技能：收集数据 -> 训练 -> 部署
  - 成本：$10K-$1M+，时间线：数周
  - 需要 ML 专业知识，GPU 集群

Skills：知识存储在可编辑文件中
  - 教授新技能：写一个 SKILL.md 文件
  - 成本：免费，时间线：几分钟
  - 任何人都可以做

就像附加一个热插拔的 LoRA 适配器而无需任何训练！

工具 vs Skills：
---------------
    | 概念      | 是什么                  | 示例                      |
    |-----------|-------------------------|---------------------------|
    | **工具**  | 模型能做什么            | bash, read_file, write    |
    | **Skill** | 模型知道如何做          | PDF 处理, MCP 开发        |

工具是能力。Skills 是知识。

渐进式披露：
----------------------
    第 1 层：元数据 (始终加载)           ~100 tokens/skill
             仅名称 + 描述

    第 2 层：SKILL.md 正文 (触发时)      ~2000 tokens
             详细指令

    第 3 层：资源 (按需)                 无限制
             scripts/, references/, assets/

这保持上下文精简同时允许任意深度。

SKILL.md 标准：
-----------------
    skills/
    |-- pdf/
    |   |-- SKILL.md          # 必需：YAML frontmatter + Markdown 正文
    |-- mcp-builder/
    |   |-- SKILL.md
    |   |-- references/       # 可选：文档，规范
    |-- code-review/
        |-- SKILL.md
        |-- scripts/          # 可选：辅助脚本

缓存保留注入：
--------------------------
关键洞察：Skill 内容进入 tool_result (用户消息)，
而不是系统提示词。这保留了提示词缓存！

    错误：每次编辑系统提示词 (缓存失效，20-50 倍成本)
    正确：将 skill 作为工具结果追加 (前缀不变，缓存命中)

这是生产环境 Claude Code 的工作方式 - 以及为什么它成本效益高。

用法：
    python v4_skills_agent.py
"""

import os
import re
import subprocess
import sys
import time
from pathlib import Path

from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv(override=True)


# =============================================================================
# 配置
# =============================================================================

WORKDIR = Path.cwd()
SKILLS_DIR = WORKDIR / "skills"

client = Anthropic(base_url=os.getenv("ANTHROPIC_BASE_URL"))
MODEL = os.getenv("MODEL_ID", "claude-sonnet-4-5-20250929")


# =============================================================================
# SkillLoader - v4 的核心新增
# =============================================================================

class SkillLoader:
    """
    从 SKILL.md 文件加载和管理 skills。

    一个 skill 是一个包含以下内容的文件夹：
    - SKILL.md (必需)：YAML frontmatter + markdown 指令
    - scripts/ (可选)：模型可以运行的辅助脚本
    - references/ (可选)：额外的文档
    - assets/ (可选)：模板，输出文件

    SKILL.md 格式：
    ----------------
        ---
        name: pdf
        description: 处理 PDF 文件。在读取、创建或合并 PDF 时使用。
        ---

        # PDF 处理 Skill

        ## 读取 PDF

        使用 pdftotext 快速提取：
        ```bash
        pdftotext input.pdf -
        ```
        ...

    YAML frontmatter 提供元数据 (name, description)。
    markdown 正文提供详细指令。
    """

    def __init__(self, skills_dir: Path):
        self.skills_dir = skills_dir
        self.skills = {}
        self.load_skills()

    def parse_skill_md(self, path: Path) -> dict:
        """
        解析 SKILL.md 文件为元数据和正文。

        返回包含以下内容的字典：name, description, body, path, dir
        如果文件不匹配格式则返回 None。
        """
        content = path.read_text()

        # 匹配 --- 标记之间的 YAML frontmatter
        match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", content, re.DOTALL)
        if not match:
            return None

        frontmatter, body = match.groups()

        # 解析类 YAML 的 frontmatter (简单的 key: value)
        metadata = {}
        for line in frontmatter.strip().split("\n"):
            if ":" in line:
                key, value = line.split(":", 1)
                metadata[key.strip()] = value.strip().strip("\"'")

        # 要求 name 和 description
        if "name" not in metadata or "description" not in metadata:
            return None

        return {
            "name": metadata["name"],
            "description": metadata["description"],
            "body": body.strip(),
            "path": path,
            "dir": path.parent,
        }

    def load_skills(self):
        """
        扫描 skills 目录并加载所有有效的 SKILL.md 文件。

        启动时只加载元数据 - 正文按需加载。
        这保持初始上下文精简。
        """
        if not self.skills_dir.exists():
            return

        for skill_dir in self.skills_dir.iterdir():
            if not skill_dir.is_dir():
                continue

            skill_md = skill_dir / "SKILL.md"
            if not skill_md.exists():
                continue

            skill = self.parse_skill_md(skill_md)
            if skill:
                self.skills[skill["name"]] = skill

    def get_descriptions(self) -> str:
        """
        为系统提示词生成 skill 描述。

        这是第 1 层 - 只有名称和描述，每个 skill 约 100 tokens。
        完整内容 (第 2 层) 只在调用 Skill 工具时加载。
        """
        if not self.skills:
            return "(没有可用的 skills)"

        return "\n".join(
            f"- {name}: {skill['description']}"
            for name, skill in self.skills.items()
        )

    def get_skill_content(self, name: str) -> str:
        """
        获取用于注入的完整 skill 内容。

        这是第 2 层 - 完整的 SKILL.md 正文，加上任何可用的
        资源 (第 3 层提示)。

        如果 skill 未找到则返回 None。
        """
        if name not in self.skills:
            return None

        skill = self.skills[name]
        content = f"# Skill: {skill['name']}\n\n{skill['body']}"

        # 列出可用资源 (第 3 层提示)
        resources = []
        for folder, label in [
            ("scripts", "脚本"),
            ("references", "参考资料"),
            ("assets", "资源")
        ]:
            folder_path = skill["dir"] / folder
            if folder_path.exists():
                files = list(folder_path.glob("*"))
                if files:
                    resources.append(f"{label}: {', '.join(f.name for f in files)}")

        if resources:
            content += f"\n\n**{skill['dir']} 中的可用资源：**\n"
            content += "\n".join(f"- {r}" for r in resources)

        return content

    def list_skills(self) -> list:
        """返回可用 skill 名称列表。"""
        return list(self.skills.keys())


# 全局 skill 加载器实例
SKILLS = SkillLoader(SKILLS_DIR)


# =============================================================================
# 代理类型注册表 (来自 v3)
# =============================================================================

AGENT_TYPES = {
    "explore": {
        "description": "用于探索代码、查找文件、搜索的只读代理",
        "tools": ["bash", "read_file"],
        "prompt": "你是一个探索代理。搜索和分析，但永远不要修改文件。返回简洁的摘要。",
    },
    "code": {
        "description": "用于实现功能和修复 bug 的完整代理",
        "tools": "*",
        "prompt": "你是一个编码代理。高效地实现请求的更改。",
    },
    "plan": {
        "description": "用于设计实现策略的规划代理",
        "tools": ["bash", "read_file"],
        "prompt": "你是一个规划代理。分析代码库并输出编号的实现计划。不要进行更改。",
    },
}


def get_agent_descriptions() -> str:
    """为系统提示词生成代理类型描述。"""
    return "\n".join(
        f"- {name}: {cfg['description']}"
        for name, cfg in AGENT_TYPES.items()
    )


# =============================================================================
# TodoManager (来自 v2)
# =============================================================================

class TodoManager:
    """带约束的任务列表管理器。详见 v2。"""

    def __init__(self):
        self.items = []

    def update(self, items: list) -> str:
        validated = []
        in_progress = 0

        for i, item in enumerate(items):
            content = str(item.get("content", "")).strip()
            status = str(item.get("status", "pending")).lower()
            active = str(item.get("activeForm", "")).strip()

            if not content or not active:
                raise ValueError(f"项 {i}: content 和 activeForm 必填")
            if status not in ("pending", "in_progress", "completed"):
                raise ValueError(f"项 {i}: 无效状态")
            if status == "in_progress":
                in_progress += 1

            validated.append({
                "content": content,
                "status": status,
                "activeForm": active
            })

        if in_progress > 1:
            raise ValueError("只能有一个任务处于 in_progress 状态")

        self.items = validated[:20]
        return self.render()

    def render(self) -> str:
        if not self.items:
            return "没有 todo。"
        lines = []
        for t in self.items:
            mark = "[x]" if t["status"] == "completed" else \
                   "[>]" if t["status"] == "in_progress" else "[ ]"
            lines.append(f"{mark} {t['content']}")
        done = sum(1 for t in self.items if t["status"] == "completed")
        return "\n".join(lines) + f"\n({done}/{len(self.items)} 完成)"


TODO = TodoManager()


# =============================================================================
# 系统提示词 - 为 v4 更新
# =============================================================================

SYSTEM = f"""你是一个位于 {WORKDIR} 的编码代理。

循环：规划 -> 使用工具行动 -> 报告。

**可用 Skills** (当任务匹配时用 Skill 工具调用)：
{SKILLS.get_descriptions()}

**可用子代理** (用 Task 工具调用专注的子任务)：
{get_agent_descriptions()}

规则：
- 当任务匹配 skill 描述时立即使用 Skill 工具
- 对需要专注探索或实现的子任务使用 Task 工具
- 使用 TodoWrite 跟踪多步骤工作
- 优先使用工具而非文字说明。行动，而不只是解释。
- 完成后，总结发生了什么变化。"""


# =============================================================================
# 工具定义
# =============================================================================

BASE_TOOLS = [
    {
        "name": "bash",
        "description": "运行 shell 命令。",
        "input_schema": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    },
    {
        "name": "read_file",
        "description": "读取文件内容。",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "limit": {"type": "integer"}
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "写入文件。",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"}
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "edit_file",
        "description": "替换文件中的文本。",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_text": {"type": "string"},
                "new_text": {"type": "string"},
            },
            "required": ["path", "old_text", "new_text"],
        },
    },
    {
        "name": "TodoWrite",
        "description": "更新任务列表。",
        "input_schema": {
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "content": {"type": "string"},
                            "status": {
                                "type": "string",
                                "enum": ["pending", "in_progress", "completed"]
                            },
                            "activeForm": {"type": "string"},
                        },
                        "required": ["content", "status", "activeForm"],
                    },
                }
            },
            "required": ["items"],
        },
    },
]

# Task 工具 (来自 v3)
TASK_TOOL = {
    "name": "Task",
    "description": f"为专注的子任务派生一个子代理。\n\n代理类型：\n{get_agent_descriptions()}",
    "input_schema": {
        "type": "object",
        "properties": {
            "description": {
                "type": "string",
                "description": "简短的任务描述 (3-5 个词)"
            },
            "prompt": {
                "type": "string",
                "description": "给子代理的详细指令"
            },
            "agent_type": {
                "type": "string",
                "enum": list(AGENT_TYPES.keys())
            },
        },
        "required": ["description", "prompt", "agent_type"],
    },
}

# v4 新增: Skill 工具
SKILL_TOOL = {
    "name": "Skill",
    "description": f"""加载一个 skill 以获得任务的专业知识。

可用 skills：
{SKILLS.get_descriptions()}

何时使用：
- 当用户任务匹配 skill 描述时立即使用
- 在尝试特定领域工作 (PDF, MCP 等) 之前

skill 内容将被注入到对话中，给你
详细的指令和资源访问。""",
    "input_schema": {
        "type": "object",
        "properties": {
            "skill": {
                "type": "string",
                "description": "要加载的 skill 名称"
            }
        },
        "required": ["skill"],
    },
}

ALL_TOOLS = BASE_TOOLS + [TASK_TOOL, SKILL_TOOL]


def get_tools_for_agent(agent_type: str) -> list:
    """根据代理类型过滤工具。"""
    allowed = AGENT_TYPES.get(agent_type, {}).get("tools", "*")
    if allowed == "*":
        return BASE_TOOLS
    return [t for t in BASE_TOOLS if t["name"] in allowed]


# =============================================================================
# 工具实现
# =============================================================================

def safe_path(p: str) -> Path:
    """确保路径保持在工作区内。"""
    path = (WORKDIR / p).resolve()
    if not path.is_relative_to(WORKDIR):
        raise ValueError(f"路径逃逸出工作区: {p}")
    return path


def run_bash(cmd: str) -> str:
    """执行 shell 命令。"""
    if any(d in cmd for d in ["rm -rf /", "sudo", "shutdown"]):
        return "错误: 危险命令"
    try:
        r = subprocess.run(
            cmd, shell=True, cwd=WORKDIR,
            capture_output=True, text=True, timeout=60
        )
        return ((r.stdout + r.stderr).strip() or "(无输出)")[:50000]
    except Exception as e:
        return f"错误: {e}"


def run_read(path: str, limit: int = None) -> str:
    """读取文件内容。"""
    try:
        lines = safe_path(path).read_text().splitlines()
        if limit:
            lines = lines[:limit]
        return "\n".join(lines)[:50000]
    except Exception as e:
        return f"错误: {e}"


def run_write(path: str, content: str) -> str:
    """将内容写入文件。"""
    try:
        fp = safe_path(path)
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content)
        return f"已写入 {len(content)} 字节到 {path}"
    except Exception as e:
        return f"错误: {e}"


def run_edit(path: str, old_text: str, new_text: str) -> str:
    """替换文件中的精确文本。"""
    try:
        fp = safe_path(path)
        text = fp.read_text()
        if old_text not in text:
            return f"错误: 在 {path} 中未找到文本"
        fp.write_text(text.replace(old_text, new_text, 1))
        return f"已编辑 {path}"
    except Exception as e:
        return f"错误: {e}"


def run_todo(items: list) -> str:
    """更新 todo 列表。"""
    try:
        return TODO.update(items)
    except Exception as e:
        return f"错误: {e}"


def run_skill(skill_name: str) -> str:
    """
    加载一个 skill 并注入到对话中。

    这是关键机制：
    1. 获取 skill 内容 (SKILL.md 正文 + 资源提示)
    2. 用 <skill-loaded> 标签包装返回
    3. 模型作为 tool_result (用户消息) 接收
    4. 模型现在"知道"如何完成任务

    为什么用 tool_result 而不是系统提示词？
    - 系统提示词更改会使缓存失效 (20-50 倍成本增加)
    - 工具结果追加到末尾 (前缀不变，缓存命中)

    这是生产系统保持成本效益的方式。
    """
    content = SKILLS.get_skill_content(skill_name)

    if content is None:
        available = ", ".join(SKILLS.list_skills()) or "无"
        return f"错误: 未知 skill '{skill_name}'。可用: {available}"

    # 用标签包装以便模型知道这是 skill 内容
    return f"""<skill-loaded name="{skill_name}">
{content}
</skill-loaded>

按照上面 skill 中的指令完成用户的任务。"""


def run_task(description: str, prompt: str, agent_type: str) -> str:
    """执行子代理任务 (来自 v3)。详见 v3。"""
    if agent_type not in AGENT_TYPES:
        return f"错误: 未知代理类型 '{agent_type}'"

    config = AGENT_TYPES[agent_type]
    sub_system = f"""你是一个位于 {WORKDIR} 的 {agent_type} 子代理。

{config["prompt"]}

完成任务并返回清晰、简洁的摘要。"""

    sub_tools = get_tools_for_agent(agent_type)
    sub_messages = [{"role": "user", "content": prompt}]

    print(f"  [{agent_type}] {description}")
    start = time.time()
    tool_count = 0

    while True:
        response = client.messages.create(
            model=MODEL,
            system=sub_system,
            messages=sub_messages,
            tools=sub_tools,
            max_tokens=8000,
        )

        if response.stop_reason != "tool_use":
            break

        tool_calls = [b for b in response.content if b.type == "tool_use"]
        results = []

        for tc in tool_calls:
            tool_count += 1
            output = execute_tool(tc.name, tc.input)
            results.append({
                "type": "tool_result",
                "tool_use_id": tc.id,
                "content": output
            })

            elapsed = time.time() - start
            sys.stdout.write(
                f"\r  [{agent_type}] {description} ... {tool_count} 个工具, {elapsed:.1f}秒"
            )
            sys.stdout.flush()

        sub_messages.append({"role": "assistant", "content": response.content})
        sub_messages.append({"role": "user", "content": results})

    elapsed = time.time() - start
    sys.stdout.write(
        f"\r  [{agent_type}] {description} - 完成 ({tool_count} 个工具, {elapsed:.1f}秒)\n"
    )

    for block in response.content:
        if hasattr(block, "text"):
            return block.text

    return "(子代理没有返回文本)"


def execute_tool(name: str, args: dict) -> str:
    """将工具调用分派到实现。"""
    if name == "bash":
        return run_bash(args["command"])
    if name == "read_file":
        return run_read(args["path"], args.get("limit"))
    if name == "write_file":
        return run_write(args["path"], args["content"])
    if name == "edit_file":
        return run_edit(args["path"], args["old_text"], args["new_text"])
    if name == "TodoWrite":
        return run_todo(args["items"])
    if name == "Task":
        return run_task(args["description"], args["prompt"], args["agent_type"])
    if name == "Skill":
        return run_skill(args["skill"])
    return f"未知工具: {name}"


# =============================================================================
# 主代理循环
# =============================================================================

def agent_loop(messages: list) -> list:
    """
    带 skills 支持的主代理循环。

    与 v3 相同的模式，但现在有 Skill 工具。
    当模型加载一个 skill 时，它接收领域知识。
    """
    while True:
        response = client.messages.create(
            model=MODEL,
            system=SYSTEM,
            messages=messages,
            tools=ALL_TOOLS,
            max_tokens=8000,
        )

        tool_calls = []
        for block in response.content:
            if hasattr(block, "text"):
                print(block.text)
            if block.type == "tool_use":
                tool_calls.append(block)

        if response.stop_reason != "tool_use":
            messages.append({"role": "assistant", "content": response.content})
            return messages

        results = []
        for tc in tool_calls:
            # 不同工具类型的特殊显示
            if tc.name == "Task":
                print(f"\n> Task: {tc.input.get('description', '子任务')}")
            elif tc.name == "Skill":
                print(f"\n> 加载 skill: {tc.input.get('skill', '?')}")
            else:
                print(f"\n> {tc.name}")

            output = execute_tool(tc.name, tc.input)

            # Skill 工具显示摘要，不是完整内容
            if tc.name == "Skill":
                print(f"  Skill 已加载 ({len(output)} 字符)")
            elif tc.name != "Task":
                preview = output[:200] + "..." if len(output) > 200 else output
                print(f"  {preview}")

            results.append({
                "type": "tool_result",
                "tool_use_id": tc.id,
                "content": output
            })

        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": results})


# =============================================================================
# 主 REPL
# =============================================================================

def main():
    print(f"Mini Claude Code v4 (带 Skills) - {WORKDIR}")
    print(f"Skills: {', '.join(SKILLS.list_skills()) or '无'}")
    print(f"代理类型: {', '.join(AGENT_TYPES.keys())}")
    print("输入 'exit' 退出。\n")

    history = []

    while True:
        try:
            user_input = input("你: ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not user_input or user_input.lower() in ("exit", "quit", "q"):
            break

        history.append({"role": "user", "content": user_input})

        try:
            agent_loop(history)
        except Exception as e:
            print(f"错误: {e}")

        print()


if __name__ == "__main__":
    main()
