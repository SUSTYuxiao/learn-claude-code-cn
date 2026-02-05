# 为什么要做浏览器 Agent

## 核心洞察

Claude Code CLI 的强大不在于 bash 命令，而在于：

> **模型自主理解意图 → 调用工具 → 规划任务 → 迭代执行**

这个 Agent Loop 才是核心。bash 只是 CLI 环境下的"万能工具"，但它不是必需的。

## CLI 的能力拆解

```
CLI Agent 能力
├── 🧠 核心能力 (与环境无关)
│   ├── Agent Loop - 工具调用循环
│   ├── 意图理解 - 模型自主决策
│   ├── TodoWrite - 结构化规划
│   ├── Sub-agent - 任务分解
│   └── Skills - 知识外部化
│
└── 🔧 环境能力 (依赖 CLI)
    └── bash - 文件操作、搜索、外部服务...
```

关键发现：**核心能力占 90%，且与运行环境无关**。

## bash 的本质

bash 看似无所不能，但它的能力可以拆解：

| bash 用途 | 本质 | 浏览器替代 |
|-----------|------|------------|
| `cat/echo` | 文件读写 | IndexedDB |
| `grep/find` | 搜索 | 全文搜索 |
| `curl` | 网络请求 | fetch / MCP |
| `npm/git` | 外部服务 | MCP Server |

**bash 是 CLI 的"瑞士军刀"，但浏览器有自己的工具箱。**

## 浏览器的机会

```
浏览器环境
├── ❌ 不能做
│   └── 执行任意 shell 命令
│
└── ✅ 完全可以做
    ├── Agent Loop (纯逻辑)
    ├── 意图理解 (模型能力)
    ├── TodoWrite (纯逻辑)
    ├── Sub-agent (纯逻辑)
    ├── Skills (静态资源)
    ├── 文件存储 (IndexedDB)
    ├── 搜索 (内置/MCP)
    └── 外部服务 (远程 MCP)
```

**绕过 bash 这个"不太需要"的能力后，其他模块都有浏览器解决方案。**

## 这意味着什么

### 不依赖 CLI 和文件系统

传统思路：
```
用户 → 浏览器 → 后端 → CLI Agent → 文件系统
                  ↑
            重度依赖后端
```

新思路：
```
用户 → 浏览器 Agent → IndexedDB / MCP
              ↑
        纯前端，轻量后端
```

### 浏览器也能拥有 Agentic 能力

- **执行 Skills** - 加载领域知识，完成专业任务
- **结构化规划** - TodoWrite 跟踪多步骤工作
- **任务分解** - Sub-agent 处理复杂问题
- **工具调用** - 模型自主选择和执行工具
- **外部能力** - 通过 MCP 连接远程服务

## 目标场景

浏览器 Agent 适合：

| 场景 | 说明 |
|------|------|
| 知识问答 | 加载 Skill，回答专业问题 |
| 文档处理 | 分析、总结、生成文档 |
| 数据分析 | 处理用户上传的数据 |
| 工作流自动化 | 多步骤任务规划和执行 |
| 轻量开发辅助 | 代码审查、生成、解释 |

不适合：
- 需要执行任意 shell 命令
- 需要访问本地文件系统
- 需要长时间运行的任务

## 设计原则

### 1. 接口对齐文件系统

CLI 的简洁来自"一切皆文件"。浏览器版本保持相同的接口抽象：

```typescript
// 统一接口，底层实现不同
interface VirtualFS {
  read(path: string): Promise<string>;
  write(path: string, content: string): Promise<void>;
  search(pattern: string): Promise<Result[]>;
}
```

### 2. 核心能力完全复刻

Agent Loop、TodoWrite、Sub-agent、Skills —— 这些核心能力 100% 移植。

### 3. 环境能力用浏览器方案替代

- 文件存储 → IndexedDB
- 外部服务 → 远程 MCP
- 状态管理 → Valtio

## 最终愿景

```typescript
import { Agent } from 'browser-agent';

const agent = new Agent({
  model: 'claude-sonnet-4-5-20250929',
  skills: ['code-review', 'data-analysis'],
  mcp: ['https://search.example.com/mcp'],
});

// 浏览器中，模型自主理解、规划、执行
const result = await agent.chat("分析这份报告并给出改进建议", {
  onTodoUpdate: (todos) => renderProgress(todos),
  onText: (text) => streamToUI(text),
});
```

**不依赖 CLI，不依赖文件系统，浏览器也能拥有真正的 Agentic 能力。**
