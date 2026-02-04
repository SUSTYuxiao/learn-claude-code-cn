"""
learn-claude-code 代理的单元测试。

这些测试不需要 API 调用 - 它们验证代码结构和逻辑。
"""
import os
import sys
import importlib.util

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# =============================================================================
# 导入测试
# =============================================================================

def test_imports():
    """测试所有代理模块可以被导入。"""
    agents = [
        "v0_bash_agent",
        "v0_bash_agent_mini",
        "v1_basic_agent",
        "v2_todo_agent",
        "v3_subagent",
        "v4_skills_agent"
    ]

    for agent in agents:
        spec = importlib.util.find_spec(agent)
        assert spec is not None, f"找不到 {agent}"
        print(f"  找到: {agent}")

    print("通过: test_imports")
    return True


# =============================================================================
# TodoManager 测试
# =============================================================================

def test_todo_manager_basic():
    """测试 TodoManager 基本操作。"""
    from v2_todo_agent import TodoManager

    tm = TodoManager()

    # 测试有效更新
    result = tm.update([
        {"content": "任务 1", "status": "pending", "activeForm": "正在做任务 1"},
        {"content": "任务 2", "status": "in_progress", "activeForm": "正在做任务 2"},
    ])

    assert "任务 1" in result
    assert "任务 2" in result
    assert len(tm.items) == 2

    print("通过: test_todo_manager_basic")
    return True


def test_todo_manager_constraints():
    """测试 TodoManager 强制约束。"""
    from v2_todo_agent import TodoManager

    tm = TodoManager()

    # 测试: 只允许一个 in_progress (应该抛出异常或返回错误)
    try:
        result = tm.update([
            {"content": "任务 1", "status": "in_progress", "activeForm": "正在做 1"},
            {"content": "任务 2", "status": "in_progress", "activeForm": "正在做 2"},
        ])
        # 如果没有异常，检查结果是否包含错误
        assert "Error" in result or "error" in result.lower() or "错误" in result
    except ValueError as e:
        # 预期会抛出异常 - 约束被强制执行
        assert "in_progress" in str(e).lower()

    # 测试: 最多 20 项
    tm2 = TodoManager()
    many_items = [{"content": f"任务 {i}", "status": "pending", "activeForm": f"正在做 {i}"} for i in range(25)]
    try:
        tm2.update(many_items)
    except ValueError:
        pass  # 异常是可以的
    assert len(tm2.items) <= 20

    print("通过: test_todo_manager_constraints")
    return True


# =============================================================================
# 提醒测试
# =============================================================================

def test_reminder_constants():
    """测试提醒常量定义正确。"""
    from v2_todo_agent import INITIAL_REMINDER, NAG_REMINDER

    assert "<reminder>" in INITIAL_REMINDER
    assert "</reminder>" in INITIAL_REMINDER
    assert "<reminder>" in NAG_REMINDER
    assert "</reminder>" in NAG_REMINDER
    assert "todo" in NAG_REMINDER.lower() or "Todo" in NAG_REMINDER

    print("通过: test_reminder_constants")
    return True


def test_nag_reminder_in_agent_loop():
    """测试 NAG_REMINDER 注入在 agent_loop 内部。"""
    import inspect
    from v2_todo_agent import agent_loop, NAG_REMINDER

    source = inspect.getsource(agent_loop)

    # NAG_REMINDER 应该在 agent_loop 中被引用
    assert "NAG_REMINDER" in source, "NAG_REMINDER 应该在 agent_loop 中"
    assert "rounds_without_todo" in source, "rounds_without_todo 检查应该在 agent_loop 中"
    assert "results.insert" in source or "results.append" in source, "应该注入到 results 中"

    print("通过: test_nag_reminder_in_agent_loop")
    return True


# =============================================================================
# 配置测试
# =============================================================================

def test_env_config():
    """测试环境变量配置。"""
    # 保存原始值
    orig_model = os.environ.get("MODEL_ID")
    orig_base = os.environ.get("ANTHROPIC_BASE_URL")

    try:
        # 设置测试值
        os.environ["MODEL_ID"] = "test-model-123"
        os.environ["ANTHROPIC_BASE_URL"] = "https://test.example.com"

        # 重新导入以获取新的环境变量
        import importlib
        import v1_basic_agent
        importlib.reload(v1_basic_agent)

        assert v1_basic_agent.MODEL == "test-model-123", f"MODEL 应该是 test-model-123，实际是 {v1_basic_agent.MODEL}"

        print("通过: test_env_config")
        return True

    finally:
        # 恢复原始值
        if orig_model:
            os.environ["MODEL_ID"] = orig_model
        else:
            os.environ.pop("MODEL_ID", None)
        if orig_base:
            os.environ["ANTHROPIC_BASE_URL"] = orig_base
        else:
            os.environ.pop("ANTHROPIC_BASE_URL", None)


def test_default_model():
    """测试未设置环境变量时的默认模型。"""
    orig = os.environ.pop("MODEL_ID", None)

    try:
        import importlib
        import v1_basic_agent
        importlib.reload(v1_basic_agent)

        assert "claude" in v1_basic_agent.MODEL.lower(), f"默认模型应该包含 'claude': {v1_basic_agent.MODEL}"

        print("通过: test_default_model")
        return True

    finally:
        if orig:
            os.environ["MODEL_ID"] = orig


# =============================================================================
# 工具模式测试
# =============================================================================

def test_tool_schemas():
    """测试工具模式有效。"""
    from v1_basic_agent import TOOLS

    required_tools = {"bash", "read_file", "write_file", "edit_file"}
    tool_names = {t["name"] for t in TOOLS}

    assert required_tools.issubset(tool_names), f"缺少工具: {required_tools - tool_names}"

    for tool in TOOLS:
        assert "name" in tool
        assert "description" in tool
        assert "input_schema" in tool
        assert tool["input_schema"].get("type") == "object"

    print("通过: test_tool_schemas")
    return True


# =============================================================================
# TodoManager 边界情况测试
# =============================================================================

def test_todo_manager_empty_list():
    """测试 TodoManager 处理空列表。"""
    from v2_todo_agent import TodoManager

    tm = TodoManager()
    result = tm.update([])

    assert "没有 todo" in result or "No todos" in result or len(tm.items) == 0
    print("通过: test_todo_manager_empty_list")
    return True


def test_todo_manager_status_transitions():
    """测试 TodoManager 状态转换。"""
    from v2_todo_agent import TodoManager

    tm = TodoManager()

    # 从 pending 开始
    tm.update([{"content": "任务", "status": "pending", "activeForm": "正在做任务"}])
    assert tm.items[0]["status"] == "pending"

    # 转到 in_progress
    tm.update([{"content": "任务", "status": "in_progress", "activeForm": "正在做任务"}])
    assert tm.items[0]["status"] == "in_progress"

    # 完成
    tm.update([{"content": "任务", "status": "completed", "activeForm": "正在做任务"}])
    assert tm.items[0]["status"] == "completed"

    print("通过: test_todo_manager_status_transitions")
    return True


def test_todo_manager_missing_fields():
    """测试 TodoManager 拒绝缺少字段的项。"""
    from v2_todo_agent import TodoManager

    tm = TodoManager()

    # 缺少 content
    try:
        tm.update([{"status": "pending", "activeForm": "正在做"}])
        assert False, "应该拒绝缺少 content"
    except ValueError:
        pass

    # 缺少 activeForm
    try:
        tm.update([{"content": "任务", "status": "pending"}])
        assert False, "应该拒绝缺少 activeForm"
    except ValueError:
        pass

    print("通过: test_todo_manager_missing_fields")
    return True


def test_todo_manager_invalid_status():
    """测试 TodoManager 拒绝无效的状态值。"""
    from v2_todo_agent import TodoManager

    tm = TodoManager()

    try:
        tm.update([{"content": "任务", "status": "invalid", "activeForm": "正在做"}])
        assert False, "应该拒绝无效状态"
    except ValueError as e:
        assert "status" in str(e).lower() or "状态" in str(e)

    print("通过: test_todo_manager_invalid_status")
    return True


def test_todo_manager_render_format():
    """测试 TodoManager 渲染格式。"""
    from v2_todo_agent import TodoManager

    tm = TodoManager()
    tm.update([
        {"content": "任务 A", "status": "completed", "activeForm": "A"},
        {"content": "任务 B", "status": "in_progress", "activeForm": "B"},
        {"content": "任务 C", "status": "pending", "activeForm": "C"},
    ])

    result = tm.render()
    assert "[x] 任务 A" in result
    assert "[>] 任务 B" in result
    assert "[ ] 任务 C" in result
    assert "1/3" in result  # 格式可能不同: "完成" 或 "done"

    print("通过: test_todo_manager_render_format")
    return True


# =============================================================================
# v3 代理类型注册表测试
# =============================================================================

def test_v3_agent_types_structure():
    """测试 v3 AGENT_TYPES 结构。"""
    from v3_subagent import AGENT_TYPES

    required_types = {"explore", "code", "plan"}
    assert set(AGENT_TYPES.keys()) == required_types

    for name, config in AGENT_TYPES.items():
        assert "description" in config, f"{name} 缺少 description"
        assert "tools" in config, f"{name} 缺少 tools"
        assert "prompt" in config, f"{name} 缺少 prompt"

    print("通过: test_v3_agent_types_structure")
    return True


def test_v3_get_tools_for_agent():
    """测试 v3 get_tools_for_agent 正确过滤。"""
    from v3_subagent import get_tools_for_agent, BASE_TOOLS

    # explore: 只读
    explore_tools = get_tools_for_agent("explore")
    explore_names = {t["name"] for t in explore_tools}
    assert "bash" in explore_names
    assert "read_file" in explore_names
    assert "write_file" not in explore_names
    assert "edit_file" not in explore_names

    # code: 所有基础工具
    code_tools = get_tools_for_agent("code")
    assert len(code_tools) == len(BASE_TOOLS)

    # plan: 只读
    plan_tools = get_tools_for_agent("plan")
    plan_names = {t["name"] for t in plan_tools}
    assert "write_file" not in plan_names

    print("通过: test_v3_get_tools_for_agent")
    return True


def test_v3_get_agent_descriptions():
    """测试 v3 get_agent_descriptions 输出。"""
    from v3_subagent import get_agent_descriptions

    desc = get_agent_descriptions()
    assert "explore" in desc
    assert "code" in desc
    assert "plan" in desc
    assert "只读" in desc or "read" in desc.lower()

    print("通过: test_v3_get_agent_descriptions")
    return True


def test_v3_task_tool_schema():
    """测试 v3 Task 工具模式。"""
    from v3_subagent import TASK_TOOL, AGENT_TYPES

    assert TASK_TOOL["name"] == "Task"
    schema = TASK_TOOL["input_schema"]
    assert "description" in schema["properties"]
    assert "prompt" in schema["properties"]
    assert "agent_type" in schema["properties"]
    assert set(schema["properties"]["agent_type"]["enum"]) == set(AGENT_TYPES.keys())

    print("通过: test_v3_task_tool_schema")
    return True


# =============================================================================
# v4 SkillLoader 测试
# =============================================================================

def test_v4_skill_loader_init():
    """测试 v4 SkillLoader 初始化。"""
    from v4_skills_agent import SkillLoader
    from pathlib import Path
    import tempfile

    with tempfile.TemporaryDirectory() as tmpdir:
        # 空的 skills 目录
        loader = SkillLoader(Path(tmpdir))
        assert len(loader.skills) == 0

    print("通过: test_v4_skill_loader_init")
    return True


def test_v4_skill_loader_parse_valid():
    """测试 v4 SkillLoader 解析有效的 SKILL.md。"""
    from v4_skills_agent import SkillLoader
    from pathlib import Path
    import tempfile

    with tempfile.TemporaryDirectory() as tmpdir:
        skill_dir = Path(tmpdir) / "test-skill"
        skill_dir.mkdir()

        skill_md = skill_dir / "SKILL.md"
        skill_md.write_text("""---
name: test
description: 用于测试的测试 skill
---

# 测试 Skill

这是正文内容。
""")

        loader = SkillLoader(Path(tmpdir))
        assert "test" in loader.skills
        assert loader.skills["test"]["description"] == "用于测试的测试 skill"
        assert "正文内容" in loader.skills["test"]["body"]

    print("通过: test_v4_skill_loader_parse_valid")
    return True


def test_v4_skill_loader_parse_invalid():
    """测试 v4 SkillLoader 拒绝无效的 SKILL.md。"""
    from v4_skills_agent import SkillLoader
    from pathlib import Path
    import tempfile

    with tempfile.TemporaryDirectory() as tmpdir:
        skill_dir = Path(tmpdir) / "bad-skill"
        skill_dir.mkdir()

        # 缺少 frontmatter
        skill_md = skill_dir / "SKILL.md"
        skill_md.write_text("# 没有 frontmatter\n\n只有内容。")

        loader = SkillLoader(Path(tmpdir))
        assert "bad-skill" not in loader.skills

    print("通过: test_v4_skill_loader_parse_invalid")
    return True


def test_v4_skill_loader_get_content():
    """测试 v4 SkillLoader get_skill_content。"""
    from v4_skills_agent import SkillLoader
    from pathlib import Path
    import tempfile

    with tempfile.TemporaryDirectory() as tmpdir:
        skill_dir = Path(tmpdir) / "demo"
        skill_dir.mkdir()

        (skill_dir / "SKILL.md").write_text("""---
name: demo
description: 演示 skill
---

# 演示指令

步骤 1: 做这个
步骤 2: 做那个
""")

        # 添加资源
        scripts_dir = skill_dir / "scripts"
        scripts_dir.mkdir()
        (scripts_dir / "helper.sh").write_text("#!/bin/bash\necho hello")

        loader = SkillLoader(Path(tmpdir))

        content = loader.get_skill_content("demo")
        assert content is not None
        assert "演示指令" in content
        assert "helper.sh" in content  # 列出的资源

        # 不存在的 skill
        assert loader.get_skill_content("nonexistent") is None

    print("通过: test_v4_skill_loader_get_content")
    return True


def test_v4_skill_loader_list_skills():
    """测试 v4 SkillLoader list_skills。"""
    from v4_skills_agent import SkillLoader
    from pathlib import Path
    import tempfile

    with tempfile.TemporaryDirectory() as tmpdir:
        # 创建两个 skills
        for name in ["alpha", "beta"]:
            skill_dir = Path(tmpdir) / name
            skill_dir.mkdir()
            (skill_dir / "SKILL.md").write_text(f"""---
name: {name}
description: {name} skill
---

{name} 的内容
""")

        loader = SkillLoader(Path(tmpdir))
        skills = loader.list_skills()
        assert "alpha" in skills
        assert "beta" in skills
        assert len(skills) == 2

    print("通过: test_v4_skill_loader_list_skills")
    return True


def test_v4_skill_tool_schema():
    """测试 v4 Skill 工具模式。"""
    from v4_skills_agent import SKILL_TOOL

    assert SKILL_TOOL["name"] == "Skill"
    schema = SKILL_TOOL["input_schema"]
    assert "skill" in schema["properties"]
    assert "skill" in schema["required"]

    print("通过: test_v4_skill_tool_schema")
    return True


# =============================================================================
# 路径安全测试
# =============================================================================

def test_v3_safe_path():
    """测试 v3 safe_path 防止路径遍历。"""
    from v3_subagent import safe_path, WORKDIR

    # 有效路径
    p = safe_path("test.txt")
    assert str(p).startswith(str(WORKDIR))

    # 路径遍历尝试
    try:
        safe_path("../../../etc/passwd")
        assert False, "应该拒绝路径遍历"
    except ValueError as e:
        assert "escape" in str(e).lower() or "逃逸" in str(e)

    print("通过: test_v3_safe_path")
    return True


# =============================================================================
# 配置测试 (扩展)
# =============================================================================

def test_base_url_config():
    """测试 ANTHROPIC_BASE_URL 配置。"""
    orig = os.environ.get("ANTHROPIC_BASE_URL")

    try:
        os.environ["ANTHROPIC_BASE_URL"] = "https://custom.api.com"

        import importlib
        import v1_basic_agent
        importlib.reload(v1_basic_agent)

        # 检查客户端已创建 (不容易验证 base_url 而不 mock)
        assert v1_basic_agent.client is not None

        print("通过: test_base_url_config")
        return True

    finally:
        if orig:
            os.environ["ANTHROPIC_BASE_URL"] = orig
        else:
            os.environ.pop("ANTHROPIC_BASE_URL", None)


# =============================================================================
# 主函数
# =============================================================================

if __name__ == "__main__":
    tests = [
        # 基础测试
        test_imports,
        test_todo_manager_basic,
        test_todo_manager_constraints,
        test_reminder_constants,
        test_nag_reminder_in_agent_loop,
        test_env_config,
        test_default_model,
        test_tool_schemas,
        # TodoManager 边界情况
        test_todo_manager_empty_list,
        test_todo_manager_status_transitions,
        test_todo_manager_missing_fields,
        test_todo_manager_invalid_status,
        test_todo_manager_render_format,
        # v3 测试
        test_v3_agent_types_structure,
        test_v3_get_tools_for_agent,
        test_v3_get_agent_descriptions,
        test_v3_task_tool_schema,
        # v4 测试
        test_v4_skill_loader_init,
        test_v4_skill_loader_parse_valid,
        test_v4_skill_loader_parse_invalid,
        test_v4_skill_loader_get_content,
        test_v4_skill_loader_list_skills,
        test_v4_skill_tool_schema,
        # 安全测试
        test_v3_safe_path,
        # 配置测试
        test_base_url_config,
    ]

    failed = []
    for test_fn in tests:
        name = test_fn.__name__
        print(f"\n{'='*50}")
        print(f"运行: {name}")
        print('='*50)
        try:
            if not test_fn():
                failed.append(name)
        except Exception as e:
            print(f"失败: {e}")
            import traceback
            traceback.print_exc()
            failed.append(name)

    print(f"\n{'='*50}")
    print(f"结果: {len(tests) - len(failed)}/{len(tests)} 通过")
    print('='*50)

    if failed:
        print(f"失败: {failed}")
        sys.exit(1)
    else:
        print("所有单元测试通过!")
        sys.exit(0)
