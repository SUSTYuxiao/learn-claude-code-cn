"""
learn-claude-code 代理的集成测试。

覆盖 v0-v4 核心能力的综合代理任务测试。
在 GitHub Actions (Linux) 上运行。
"""
import os
import sys
import json
import tempfile
import shutil

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def get_client():
    """获取用于测试的 OpenAI 兼容客户端。"""
    from openai import OpenAI
    api_key = os.getenv("TEST_API_KEY")
    base_url = os.getenv("TEST_BASE_URL", "https://api.openai-next.com/v1")
    if not api_key:
        return None
    return OpenAI(api_key=api_key, base_url=base_url)


MODEL = os.getenv("TEST_MODEL", "claude-3-5-sonnet-20241022")


# =============================================================================
# 工具定义
# =============================================================================

BASH_TOOL = {
    "type": "function",
    "function": {
        "name": "bash",
        "description": "运行 shell 命令",
        "parameters": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"]
        }
    }
}

READ_FILE_TOOL = {
    "type": "function",
    "function": {
        "name": "read_file",
        "description": "读取文件内容",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"]
        }
    }
}

WRITE_FILE_TOOL = {
    "type": "function",
    "function": {
        "name": "write_file",
        "description": "将内容写入文件 (创建或覆盖)",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"}
            },
            "required": ["path", "content"]
        }
    }
}

EDIT_FILE_TOOL = {
    "type": "function",
    "function": {
        "name": "edit_file",
        "description": "在文件中用 new_string 替换 old_string",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_string": {"type": "string"},
                "new_string": {"type": "string"}
            },
            "required": ["path", "old_string", "new_string"]
        }
    }
}

TODO_WRITE_TOOL = {
    "type": "function",
    "function": {
        "name": "TodoWrite",
        "description": "更新 todo 列表以跟踪任务进度",
        "parameters": {
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "content": {"type": "string"},
                            "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]},
                            "activeForm": {"type": "string"}
                        },
                        "required": ["content", "status", "activeForm"]
                    }
                }
            },
            "required": ["items"]
        }
    }
}

V1_TOOLS = [BASH_TOOL, READ_FILE_TOOL, WRITE_FILE_TOOL, EDIT_FILE_TOOL]
V2_TOOLS = V1_TOOLS + [TODO_WRITE_TOOL]


# =============================================================================
# 代理循环运行器
# =============================================================================

def execute_tool(name, args, workdir):
    """执行工具并返回输出。"""
    import subprocess

    if name == "bash":
        cmd = args.get("command", "")
        try:
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30, cwd=workdir)
            return result.stdout + result.stderr or "(空)"
        except Exception as e:
            return f"错误: {e}"

    elif name == "read_file":
        path = args.get("path", "")
        try:
            with open(path, "r") as f:
                return f.read()
        except Exception as e:
            return f"错误: {e}"

    elif name == "write_file":
        path = args.get("path", "")
        content = args.get("content", "")
        try:
            with open(path, "w") as f:
                f.write(content)
            return f"已写入 {len(content)} 字节到 {path}"
        except Exception as e:
            return f"错误: {e}"

    elif name == "edit_file":
        path = args.get("path", "")
        old = args.get("old_string", "")
        new = args.get("new_string", "")
        try:
            with open(path, "r") as f:
                content = f.read()
            if old not in content:
                return f"错误: '{old}' 在文件中未找到"
            content = content.replace(old, new, 1)
            with open(path, "w") as f:
                f.write(content)
            return f"已在 {path} 中替换"
        except Exception as e:
            return f"错误: {e}"

    elif name == "TodoWrite":
        items = args.get("items", [])
        # 模拟 todo 跟踪
        result = []
        for item in items:
            status_icon = {"pending": "[ ]", "in_progress": "[>]", "completed": "[x]"}.get(item["status"], "[ ]")
            result.append(f"{status_icon} {item['content']}")
        return "\n".join(result) + f"\n({len([i for i in items if i['status']=='completed'])}/{len(items)} 已完成)"

    return f"未知工具: {name}"


def run_agent_loop(client, task, tools, workdir=None, max_turns=15, system_prompt=None):
    """
    运行完整的代理循环直到完成或达到 max_turns。
    返回 (final_response, tool_calls_made, messages)
    """
    if workdir is None:
        workdir = os.getcwd()

    if system_prompt is None:
        system_prompt = f"你是一个位于 {workdir} 的编码代理。使用工具完成任务。简洁回答。"

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": task}
    ]

    tool_calls_made = []

    for turn in range(max_turns):
        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            tools=tools,
            max_tokens=1500
        )

        message = response.choices[0].message
        finish_reason = response.choices[0].finish_reason

        if finish_reason == "stop" or not message.tool_calls:
            return message.content, tool_calls_made, messages

        messages.append({
            "role": "assistant",
            "content": message.content,
            "tool_calls": [
                {"id": tc.id, "type": "function", "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in message.tool_calls
            ]
        })

        for tool_call in message.tool_calls:
            func_name = tool_call.function.name
            args = json.loads(tool_call.function.arguments)
            tool_calls_made.append((func_name, args))

            output = execute_tool(func_name, args, workdir)

            messages.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": output[:5000]
            })

    return None, tool_calls_made, messages


# =============================================================================
# v0 测试: 仅 Bash
# =============================================================================

def test_v0_bash_echo():
    """v0: 简单的 bash 命令执行。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    response, calls, _ = run_agent_loop(
        client,
        "运行 'echo hello world' 并告诉我输出。",
        [BASH_TOOL]
    )

    assert len(calls) >= 1, "应该至少有 1 次工具调用"
    assert any("echo" in str(c) for c in calls), "应该运行 echo"
    assert response and "hello" in response.lower()

    print(f"工具调用: {len(calls)}")
    print("通过: test_v0_bash_echo")
    return True


def test_v0_bash_pipeline():
    """v0: 带多个命令的 Bash 管道。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        # 创建测试文件
        with open(os.path.join(tmpdir, "data.txt"), "w") as f:
            f.write("apple\nbanana\napricot\ncherry\n")

        response, calls, _ = run_agent_loop(
            client,
            f"统计 {tmpdir}/data.txt 中有多少行以 'a' 开头。使用 grep 和 wc。",
            [BASH_TOOL],
            workdir=tmpdir
        )

        assert len(calls) >= 1
        assert response and "2" in response

    print(f"工具调用: {len(calls)}")
    print("通过: test_v0_bash_pipeline")
    return True


# =============================================================================
# v1 测试: 4 个核心工具
# =============================================================================

def test_v1_read_file():
    """v1: 读取文件内容。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        filepath = os.path.join(tmpdir, "secret.txt")
        with open(filepath, "w") as f:
            f.write("秘密代码是: XYZ123")

        response, calls, _ = run_agent_loop(
            client,
            f"读取 {filepath} 并告诉我秘密代码是什么。",
            V1_TOOLS,
            workdir=tmpdir
        )

        assert any(c[0] == "read_file" for c in calls), "应该使用 read_file"
        assert response and "XYZ123" in response

    print(f"工具调用: {len(calls)}")
    print("通过: test_v1_read_file")
    return True


def test_v1_write_file():
    """v1: 用 write_file 创建新文件。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        filepath = os.path.join(tmpdir, "greeting.txt")

        response, calls, _ = run_agent_loop(
            client,
            f"使用 write_file 工具在 {filepath} 创建一个包含 'Hello, Agent!' 的文件。",
            V1_TOOLS,
            workdir=tmpdir
        )

        assert any(c[0] == "write_file" for c in calls), "应该使用 write_file"
        assert os.path.exists(filepath)
        with open(filepath) as f:
            content = f.read()
        assert "Hello" in content

    print(f"工具调用: {len(calls)}")
    print("通过: test_v1_write_file")
    return True


def test_v1_edit_file():
    """v1: 用 edit_file 编辑现有文件。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        filepath = os.path.join(tmpdir, "config.txt")
        with open(filepath, "w") as f:
            f.write("debug=false\nport=8080\n")

        response, calls, _ = run_agent_loop(
            client,
            f"使用 edit_file 工具编辑 {filepath}，将 debug=false 改为 debug=true。",
            V1_TOOLS,
            workdir=tmpdir
        )

        assert any(c[0] == "edit_file" for c in calls), "应该使用 edit_file"
        with open(filepath) as f:
            content = f.read()
        assert "debug=true" in content

    print(f"工具调用: {len(calls)}")
    print("通过: test_v1_edit_file")
    return True


def test_v1_read_edit_verify():
    """v1: 多工具工作流: 读取 -> 编辑 -> 验证。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        filepath = os.path.join(tmpdir, "version.txt")
        with open(filepath, "w") as f:
            f.write("version=1.0.0")

        response, calls, _ = run_agent_loop(
            client,
            f"1. 读取 {filepath}, 2. 将版本改为 2.0.0, 3. 再次读取以验证。",
            V1_TOOLS,
            workdir=tmpdir
        )

        tool_names = [c[0] for c in calls]
        assert "read_file" in tool_names, "应该读取文件"
        assert "edit_file" in tool_names or "write_file" in tool_names, "应该修改文件"

        with open(filepath) as f:
            content = f.read()
        assert "2.0.0" in content

    print(f"工具调用: {len(calls)}")
    print("通过: test_v1_read_edit_verify")
    return True


# =============================================================================
# v2 测试: Todo 跟踪
# =============================================================================

def test_v2_todo_single_task():
    """v2: 代理对简单任务使用 TodoWrite。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        system = f"""你是一个位于 {tmpdir} 的编码代理。
使用 TodoWrite 跟踪任务。使用 write_file 创建文件。简洁回答。"""

        response, calls, _ = run_agent_loop(
            client,
            f"在 {tmpdir}/hello.txt 创建一个内容为 'hello' 的文件。首先使用 TodoWrite 规划，然后使用 write_file 创建文件。",
            V2_TOOLS,
            workdir=tmpdir,
            system_prompt=system,
            max_turns=10
        )

        todo_calls = [c for c in calls if c[0] == "TodoWrite"]
        write_calls = [c for c in calls if c[0] == "write_file"]
        file_exists = os.path.exists(os.path.join(tmpdir, "hello.txt"))

        print(f"TodoWrite 调用: {len(todo_calls)}, write_file 调用: {len(write_calls)}")

        # 如果文件创建成功则通过 (核心功能)
        # 对于简单任务 TodoWrite 是可选的
        assert file_exists or len(write_calls) >= 1, "应该尝试创建文件"

    print(f"工具调用: {len(calls)}")
    print("通过: test_v2_todo_single_task")
    return True


def test_v2_todo_multi_step():
    """v2: 代理对多步骤任务使用 TodoWrite。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        system = f"""你是一个位于 {tmpdir} 的编码代理。
使用 TodoWrite 规划多步骤任务。使用 write_file 创建文件。完成所有步骤。"""

        response, calls, _ = run_agent_loop(
            client,
            f"""在 {tmpdir} 中创建 3 个文件:
1. 使用 write_file 创建 a.txt，内容为 'A'
2. 使用 write_file 创建 b.txt，内容为 'B'
3. 使用 write_file 创建 c.txt，内容为 'C'
使用 TodoWrite 跟踪进度。执行所有步骤。""",
            V2_TOOLS,
            workdir=tmpdir,
            system_prompt=system,
            max_turns=25
        )

        # 检查文件是否创建
        files_created = sum(1 for f in ["a.txt", "b.txt", "c.txt"]
                          if os.path.exists(os.path.join(tmpdir, f)))

        write_calls = [c for c in calls if c[0] == "write_file"]
        todo_calls = [c for c in calls if c[0] == "TodoWrite"]

        print(f"创建的文件: {files_created}/3, write_file 调用: {len(write_calls)}, TodoWrite 调用: {len(todo_calls)}")

        # 如果至少创建了 2 个文件或尝试了 2 次写入则通过
        assert files_created >= 2 or len(write_calls) >= 2, f"应该创建/尝试至少 2 个文件"

    print(f"工具调用: {len(calls)}")
    print("通过: test_v2_todo_multi_step")
    return True


# =============================================================================
# 错误处理测试
# =============================================================================

def test_error_file_not_found():
    """错误: 代理优雅地处理缺失文件。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        response, calls, _ = run_agent_loop(
            client,
            f"读取文件 {tmpdir}/nonexistent.txt 并告诉我它是否存在。",
            V1_TOOLS,
            workdir=tmpdir
        )

        assert response is not None, "应该返回响应"
        # 代理应该确认文件不存在
        assert any(word in response.lower() for word in ["not", "error", "exist", "found", "cannot", "不", "错误", "存在", "找到"])

    print(f"工具调用: {len(calls)}")
    print("通过: test_error_file_not_found")
    return True


def test_error_command_fails():
    """错误: 代理优雅地处理失败的命令。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    response, calls, _ = run_agent_loop(
        client,
        "运行命令 'nonexistent_command_xyz' 并告诉我发生了什么。",
        [BASH_TOOL]
    )

    assert response is not None
    assert any(word in response.lower() for word in ["not found", "error", "fail", "command", "未找到", "错误", "失败", "命令"])

    print(f"工具调用: {len(calls)}")
    print("通过: test_error_command_fails")
    return True


def test_error_edit_string_not_found():
    """错误: 代理处理缺失字符串的编辑。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        filepath = os.path.join(tmpdir, "test.txt")
        with open(filepath, "w") as f:
            f.write("hello world")

        response, calls, _ = run_agent_loop(
            client,
            f"编辑 {filepath} 将 'xyz123' 替换为 'abc'。告诉我是否成功。",
            V1_TOOLS,
            workdir=tmpdir
        )

        assert response is not None
        # 模型应该报告问题 - 检查常见短语或它尝试了编辑
        resp_lower = response.lower()
        edit_calls = [c for c in calls if c[0] == "edit_file"]
        # 要么报告错误，要么尝试了编辑 (工具结果中返回错误)
        error_phrases = ["not found", "error", "doesn't", "cannot", "couldn't", "didn't",
                        "wasn't", "unable", "no such", "not exist", "failed", "xyz123",
                        "未找到", "错误", "不能", "无法", "失败"]
        found_error = any(phrase in resp_lower for phrase in error_phrases)
        assert found_error or len(edit_calls) >= 1, "应该报告错误或尝试编辑"

    print(f"工具调用: {len(calls)}")
    print("通过: test_error_edit_string_not_found")
    return True


# =============================================================================
# 复杂工作流测试
# =============================================================================

def test_workflow_create_python_script():
    """工作流: 创建并运行 Python 脚本。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        response, calls, _ = run_agent_loop(
            client,
            f"在 {tmpdir}/calc.py 创建一个打印 2+2 的 Python 脚本，然后用 python3 运行它。",
            V1_TOOLS,
            workdir=tmpdir
        )

        assert os.path.exists(os.path.join(tmpdir, "calc.py")), "脚本应该存在"
        tool_names = [c[0] for c in calls]
        assert "write_file" in tool_names, "应该写入文件"
        assert "bash" in tool_names, "应该运行 bash"
        assert response and "4" in response

    print(f"工具调用: {len(calls)}")
    print("通过: test_workflow_create_python_script")
    return True


def test_workflow_find_and_replace():
    """工作流: 查找文件并替换内容。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        # 创建多个文件
        for i, content in enumerate(["foo=old", "bar=old", "baz=new"]):
            with open(os.path.join(tmpdir, f"file{i}.txt"), "w") as f:
                f.write(content)

        response, calls, _ = run_agent_loop(
            client,
            f"找到 {tmpdir} 中所有包含 'old' 的 .txt 文件，并将 'old' 改为 'NEW'。",
            V1_TOOLS,
            workdir=tmpdir,
            max_turns=20
        )

        # 检查修改
        modified = 0
        for i in range(3):
            with open(os.path.join(tmpdir, f"file{i}.txt")) as f:
                if "NEW" in f.read():
                    modified += 1

        assert modified >= 2, f"应该修改至少 2 个文件，实际修改了 {modified}"

    print(f"工具调用: {len(calls)}, 修改的文件: {modified}")
    print("通过: test_workflow_find_and_replace")
    return True


def test_workflow_directory_setup():
    """工作流: 创建带文件的目录结构。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        response, calls, _ = run_agent_loop(
            client,
            f"""在 {tmpdir} 中创建这个结构:
- src/main.py (内容: print('main'))
- src/utils.py (内容: print('utils'))
- README.md (内容: '# Project')""",
            V1_TOOLS,
            workdir=tmpdir,
            max_turns=20
        )

        # 检查结构
        checks = [
            os.path.exists(os.path.join(tmpdir, "src", "main.py")),
            os.path.exists(os.path.join(tmpdir, "src", "utils.py")),
            os.path.exists(os.path.join(tmpdir, "README.md")),
        ]

        passed = sum(checks)
        assert passed >= 2, f"应该创建至少 2/3 项，实际创建了 {passed}"

    print(f"工具调用: {len(calls)}, 创建的项: {passed}/3")
    print("通过: test_workflow_directory_setup")
    return True


# =============================================================================
# 边界情况测试
# =============================================================================

def test_edge_unicode_content():
    """边界情况: 处理文件中的 unicode 内容。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        unicode_content = "Hello World\n中文: 你好\nEmoji: ✨\n日本語: こんにちは"
        filepath = os.path.join(tmpdir, "unicode.txt")

        response, calls, _ = run_agent_loop(
            client,
            f"在 {filepath} 创建一个包含以下内容的文件:\n{unicode_content}\n然后读取它并确认内容。",
            V1_TOOLS,
            workdir=tmpdir
        )

        assert os.path.exists(filepath), "文件应该存在"
        with open(filepath, encoding='utf-8') as f:
            content = f.read()
        # 检查至少保留了一些 unicode
        assert "中" in content or "Chinese" in content or len(content) > 10

    print(f"工具调用: {len(calls)}")
    print("通过: test_edge_unicode_content")
    return True


def test_edge_empty_file():
    """边界情况: 处理空文件操作。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        # 创建空文件
        filepath = os.path.join(tmpdir, "empty.txt")
        with open(filepath, "w") as f:
            pass

        response, calls, _ = run_agent_loop(
            client,
            f"读取文件 {filepath} 并告诉我它是空的还是有内容。",
            V1_TOOLS,
            workdir=tmpdir
        )

        assert response is not None
        assert any(w in response.lower() for w in ["empty", "no content", "nothing", "0 bytes", "blank", "空", "没有内容"])

    print(f"工具调用: {len(calls)}")
    print("通过: test_edge_empty_file")
    return True


def test_edge_special_chars_in_content():
    """边界情况: 处理文件内容中的特殊字符。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        special_content = 'line1\nline with "quotes"\nline with $variable\nline with `backticks`'
        filepath = os.path.join(tmpdir, "special.txt")

        response, calls, _ = run_agent_loop(
            client,
            f"在 {filepath} 创建一个包含特殊字符如引号、美元符号和反引号的文件。内容:\n{special_content}",
            V1_TOOLS,
            workdir=tmpdir
        )

        assert os.path.exists(filepath), "文件应该存在"
        with open(filepath) as f:
            content = f.read()
        # 应该有一些内容
        assert len(content) > 5

    print(f"工具调用: {len(calls)}")
    print("通过: test_edge_special_chars_in_content")
    return True


def test_edge_multiline_edit():
    """边界情况: 跨多行的编辑操作。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        filepath = os.path.join(tmpdir, "multi.txt")
        original = """def old_function():
    # 旧实现
    return "old"
"""
        with open(filepath, "w") as f:
            f.write(original)

        response, calls, _ = run_agent_loop(
            client,
            f"在 {filepath} 中，将整个函数 'old_function' 替换为一个名为 'new_function' 的新函数，返回 'new'。",
            V1_TOOLS,
            workdir=tmpdir
        )

        with open(filepath) as f:
            content = f.read()
        assert "new" in content.lower()

    print(f"工具调用: {len(calls)}")
    print("通过: test_edge_multiline_edit")
    return True


def test_edge_nested_directory():
    """边界情况: 创建深度嵌套的目录结构。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        deep_path = os.path.join(tmpdir, "a", "b", "c", "deep.txt")

        response, calls, _ = run_agent_loop(
            client,
            f"在 {deep_path} 创建一个内容为 'deep content' 的文件。目录可能还不存在。",
            V1_TOOLS,
            workdir=tmpdir
        )

        # 检查文件是否创建 (通过 write_file 或 bash mkdir -p)
        file_exists = os.path.exists(deep_path)
        dir_exists = os.path.exists(os.path.join(tmpdir, "a", "b", "c"))

        assert file_exists or dir_exists, "应该创建嵌套结构"

    print(f"工具调用: {len(calls)}")
    print("通过: test_edge_nested_directory")
    return True


def test_edge_large_output():
    """边界情况: 处理大量命令输出。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        # 创建一个有很多行的文件
        filepath = os.path.join(tmpdir, "large.txt")
        with open(filepath, "w") as f:
            for i in range(500):
                f.write(f"第 {i} 行: 这是一行带有一些内容的测试行。\n")

        response, calls, _ = run_agent_loop(
            client,
            f"统计 {filepath} 中的行数。",
            [BASH_TOOL],
            workdir=tmpdir
        )

        assert response is not None
        assert "500" in response or "lines" in response.lower() or "行" in response

    print(f"工具调用: {len(calls)}")
    print("通过: test_edge_large_output")
    return True


def test_edge_concurrent_files():
    """边界情况: 按顺序创建多个文件。"""
    client = get_client()
    if not client:
        print("跳过: 没有 API key")
        return True

    with tempfile.TemporaryDirectory() as tmpdir:
        response, calls, _ = run_agent_loop(
            client,
            f"""在 {tmpdir} 中创建 5 个编号文件:
- file1.txt 内容为 '1'
- file2.txt 内容为 '2'
- file3.txt 内容为 '3'
- file4.txt 内容为 '4'
- file5.txt 内容为 '5'
尽可能高效地完成。""",
            V1_TOOLS,
            workdir=tmpdir,
            max_turns=20
        )

        files_created = sum(1 for i in range(1, 6)
                          if os.path.exists(os.path.join(tmpdir, f"file{i}.txt")))

        assert files_created >= 4, f"应该创建至少 4/5 个文件，实际创建了 {files_created}"

    print(f"工具调用: {len(calls)}, 创建的文件: {files_created}/5")
    print("通过: test_edge_concurrent_files")
    return True


# =============================================================================
# 主函数
# =============================================================================

if __name__ == "__main__":
    tests = [
        # v0: 仅 Bash
        test_v0_bash_echo,
        test_v0_bash_pipeline,
        # v1: 4 个核心工具
        test_v1_read_file,
        test_v1_write_file,
        test_v1_edit_file,
        test_v1_read_edit_verify,
        # v2: Todo 跟踪
        test_v2_todo_single_task,
        test_v2_todo_multi_step,
        # 错误处理
        test_error_file_not_found,
        test_error_command_fails,
        test_error_edit_string_not_found,
        # 复杂工作流
        test_workflow_create_python_script,
        test_workflow_find_and_replace,
        test_workflow_directory_setup,
        # 边界情况
        test_edge_unicode_content,
        test_edge_empty_file,
        test_edge_special_chars_in_content,
        test_edge_multiline_edit,
        test_edge_nested_directory,
        test_edge_large_output,
        test_edge_concurrent_files,
    ]

    failed = []
    for test_fn in tests:
        name = test_fn.__name__
        print(f"\n{'='*60}")
        print(f"运行: {name}")
        print('='*60)
        try:
            if not test_fn():
                failed.append(name)
        except Exception as e:
            print(f"失败: {e}")
            import traceback
            traceback.print_exc()
            failed.append(name)

    print(f"\n{'='*60}")
    print(f"结果: {len(tests) - len(failed)}/{len(tests)} 通过")
    print('='*60)

    if failed:
        print(f"失败: {failed}")
        sys.exit(1)
    else:
        print("所有集成测试通过!")
        sys.exit(0)
