#!/usr/bin/env python
"""
v0_bash_agent.py - Mini Claude Code: Bash 就是一切 (~50 行核心代码)

核心理念: "Bash 就是一切"
======================================
这是编码代理的终极简化版本。在构建了 v1-v3 之后，
我们要问：代理的本质是什么？

答案：一个工具 (bash) + 一个循环 = 完整的代理能力。

为什么 Bash 就够了：
------------------
Unix 哲学说一切皆文件，一切皆可管道。
Bash 是通往这个世界的大门：

    | 你需要        | Bash 命令                              |
    |---------------|----------------------------------------|
    | 读取文件      | cat, head, tail, grep                  |
    | 写入文件      | echo '...' > file, cat << 'EOF' > file |
    | 搜索          | find, grep, rg, ls                     |
    | 执行          | python, npm, make, 任何命令            |
    | **子代理**    | python v0_bash_agent.py "任务"         |

最后一行是关键洞察：通过 bash 调用自身实现子代理！
不需要 Task 工具，不需要代理注册表 - 只需通过进程派生实现递归。

子代理工作原理：
------------------
    主代理
      |-- bash: python v0_bash_agent.py "分析架构"
           |-- 子代理 (隔离的进程，全新的历史记录)
                |-- bash: find . -name "*.py"
                |-- bash: cat src/main.py
                |-- 通过 stdout 返回摘要

进程隔离 = 上下文隔离：
- 子进程有自己的 history=[]
- 父进程捕获 stdout 作为工具结果
- 递归调用支持无限嵌套

用法：
    # 交互模式
    python v0_bash_agent.py

    # 子代理模式 (被父代理调用或直接调用)
    python v0_bash_agent.py "探索 src/ 并总结"
"""

from anthropic import Anthropic
from dotenv import load_dotenv
import subprocess
import sys
import os

load_dotenv(override=True)

# 初始化 Anthropic 客户端 (使用 ANTHROPIC_API_KEY 和 ANTHROPIC_BASE_URL 环境变量)
client = Anthropic(base_url=os.getenv("ANTHROPIC_BASE_URL"))
MODEL = os.getenv("MODEL_ID", "claude-sonnet-4-5-20250929")

# 唯一一个能做所有事情的工具
# 注意描述如何教会模型常见模式以及如何派生子代理
TOOL = [{
    "name": "bash",
    "description": """执行 shell 命令。常见模式：
- 读取: cat/head/tail, grep/find/rg/ls, wc -l
- 写入: echo 'content' > file, sed -i 's/old/new/g' file
- 子代理: python v0_bash_agent.py '任务描述' (派生隔离的代理，返回摘要)""",
    "input_schema": {
        "type": "object",
        "properties": {"command": {"type": "string"}},
        "required": ["command"]
    }
}]

# 系统提示词教会模型如何有效使用 bash
# 注意子代理指导 - 这是我们获得层级任务分解的方式
SYSTEM = f"""你是一个位于 {os.getcwd()} 的 CLI 代理。使用 bash 命令解决问题。

规则：
- 优先使用工具而非文字说明。先行动，之后简要解释。
- 读取文件: cat, grep, find, rg, ls, head, tail
- 写入文件: echo '...' > file, sed -i, 或 cat << 'EOF' > file
- 子代理: 对于复杂的子任务，派生一个子代理以保持上下文清洁：
  python v0_bash_agent.py "探索 src/ 并总结架构"

何时使用子代理：
- 任务需要读取多个文件 (隔离探索过程)
- 任务是独立且自包含的
- 你想避免用中间细节污染当前对话

子代理在隔离环境中运行，只返回最终摘要。"""


def chat(prompt, history=None):
    """
    完整的代理循环在一个函数中。

    这是所有编码代理共享的核心模式：
        while not done:
            response = model(messages, tools)
            if no tool calls: return
            execute tools, append results

    参数：
        prompt: 用户的请求
        history: 对话历史 (可变，在交互模式下跨调用共享)

    返回：
        模型的最终文本响应
    """
    if history is None:
        history = []

    history.append({"role": "user", "content": prompt})

    while True:
        # 1. 调用模型并传入工具
        response = client.messages.create(
            model=MODEL,
            system=SYSTEM,
            messages=history,
            tools=TOOL,
            max_tokens=8000
        )

        # 2. 构建助手消息内容 (保留文本和 tool_use 块)
        content = []
        for block in response.content:
            if hasattr(block, "text"):
                content.append({"type": "text", "text": block.text})
            elif block.type == "tool_use":
                content.append({
                    "type": "tool_use",
                    "id": block.id,
                    "name": block.name,
                    "input": block.input
                })
        history.append({"role": "assistant", "content": content})

        # 3. 如果模型没有调用工具，任务完成
        if response.stop_reason != "tool_use":
            return "".join(b.text for b in response.content if hasattr(b, "text"))

        # 4. 执行每个工具调用并收集结果
        results = []
        for block in response.content:
            if block.type == "tool_use":
                cmd = block.input["command"]
                print(f"\033[33m$ {cmd}\033[0m")  # 黄色显示命令

                try:
                    out = subprocess.run(
                        cmd,
                        shell=True,
                        capture_output=True,
                        text=True,
                        timeout=300,
                        cwd=os.getcwd()
                    )
                    output = out.stdout + out.stderr
                except subprocess.TimeoutExpired:
                    output = "(300秒后超时)"

                print(output or "(空)")
                results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": output[:50000]  # 截断过长的输出
                })

        # 5. 追加结果并继续循环
        history.append({"role": "user", "content": results})


if __name__ == "__main__":
    if len(sys.argv) > 1:
        # 子代理模式：执行任务并打印结果
        # 这是父代理通过 bash 派生子代理的方式
        print(chat(sys.argv[1]))
    else:
        # 交互式 REPL 模式
        history = []
        while True:
            try:
                query = input("\033[36m>> \033[0m")  # 青色提示符
            except (EOFError, KeyboardInterrupt):
                break
            if query in ("q", "exit", ""):
                break
            print(chat(query, history))
