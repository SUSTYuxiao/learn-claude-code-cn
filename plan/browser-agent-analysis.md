# 浏览器环境 Agentic 能力分析

## 目标

将 CLI Agent 的核心能力封装为 npm 包，在浏览器环境中实现类似的 agentic 体验：
- 实时查看执行过程
- 模型自主理解意图、调用工具、规划任务
- 最终获取结构化结果

---

## 一、CLI Agent 的核心能力清单

基于 Claude Code CLI 和本项目代码分析，agentic 系统需要以下能力：

### 1. 核心循环 (Agent Loop)

| 能力 | CLI 实现 | 浏览器可行性 |
|------|----------|--------------|
| 工具调用循环 | `while stop_reason == "tool_use"` | ✅ 完全可行 |
| 消息历史管理 | `messages: list` 累积 | ✅ 内存/Storage |
| 流式输出 | stdout 打印 | ✅ SSE/WebSocket/回调 |
| 中断/恢复 | h2A 队列 | ✅ Valtio proxy state 管理 |

### 2. 工具系统 (Tools)

| 工具类型 | CLI 实现 | 浏览器替代方案 |
|----------|----------|----------------|
| `bash` | subprocess.run | ❌ 不需要，用工具组合 + MCP 替代 |
| `read_file` | Path.read_text | ✅ IndexedDB 存储 |
| `write_file` | Path.write_text | ✅ IndexedDB 存储 |
| `edit_file` | 字符串替换 | ✅ 纯逻辑，完全可行 |
| `search` | grep/find | ✅ IndexedDB 全文搜索 或 MCP |
| `web_search` | HTTP 请求 | ✅ MCP Server |
| `fetch_url` | HTTP 请求 | ✅ MCP Server |

### 3. 规划系统 (Planning)

| 能力 | CLI 实现 | 浏览器可行性 |
|------|----------|--------------|
| TodoWrite | TodoManager 类 | ✅ 完全可行 |
| 软提醒注入 | NAG_REMINDER | ✅ 完全可行 |
| 进度追踪 | rounds_without_todo | ✅ 完全可行 |
| 可见计划 | 渲染为文本 | ✅ 可渲染为 UI 组件 |

### 4. 子代理系统 (Sub-agents)

| 能力 | CLI 实现 | 浏览器可行性 |
|------|----------|--------------|
| 上下文隔离 | 新的 messages 列表 | ✅ 完全可行 |
| 代理类型注册 | AGENT_TYPES 字典 | ✅ 完全可行 |
| 工具过滤 | get_tools_for_agent | ✅ 完全可行 |
| 递归限制 | 子代理不能派生子代理 | ✅ 完全可行 |

### 5. Skills 系统 (Knowledge)

| 能力 | CLI 实现 | 浏览器可行性 |
|------|----------|--------------|
| Skill 加载 | SKILL.md 解析 | ✅ 静态资源 + list/cat API |
| 渐进式披露 | 元数据 → 正文 → 资源 | ✅ 完全可行 |
| 缓存友好注入 | tool_result 而非 system | ✅ 完全可行 |

#### 浏览器 Skills 实现方案

**静态资源结构** (打包时内置):
```
public/skills/
├── manifest.json          # 所有 skill 的元数据索引
├── code-review/
│   ├── meta.json          # { name, description }
│   └── content.md         # SKILL.md 正文
├── pdf/
│   ├── meta.json
│   └── content.md
└── ...
```

**manifest.json** (构建时自动生成):
```json
{
  "skills": [
    { "id": "code-review", "name": "code-review", "description": "代码审查..." },
    { "id": "pdf", "name": "pdf", "description": "PDF 处理..." }
  ]
}
```

**SkillLoader API**:
```typescript
class SkillLoader {
  // 获取所有 skill 元数据 (第 1 层，启动时加载)
  async list(): Promise<SkillMeta[]>;
  
  // 获取 skill 目录树 (可选，用于展示资源)
  async tree(skillId: string): Promise<FileTree>;
  
  // 获取 skill 内容 (第 2 层，按需加载)
  async cat(skillId: string, file?: string): Promise<string>;
}

// 使用示例
const loader = new SkillLoader('/skills');
const skills = await loader.list();           // 获取所有元数据
const content = await loader.cat('pdf');      // 获取 pdf skill 正文
const script = await loader.cat('pdf', 'scripts/extract.py');  // 获取资源
```

**渐进式加载流程**:
```
启动时: list() → 只加载 manifest.json (~100 tokens/skill)
触发时: cat(skillId) → 加载完整 content.md (~2000 tokens)
按需时: cat(skillId, 'scripts/xxx') → 加载具体资源
```

---

## 二、核心设计原则：文件系统抽象

### CLI 的简洁之道

CLI 版本之所以简洁，是因为**一切皆文件**：

```
Skills   → 文件系统 (SKILL.md)
存储     → 文件系统 (read/write_file)
搜索     → 文件系统 (grep/find)
配置     → 文件系统 (CLAUDE.md)
```

文件系统是 Unix 哲学的核心，CLI 充分利用了这一点。

### 浏览器的设计原则

**接口对齐文件系统，实现用浏览器方案**

```
┌─────────────────────────────────────────────────────┐
│                    统一接口层                        │
│   read(path) / write(path) / list(dir) / search()  │
├─────────────────────────────────────────────────────┤
│         CLI 实现          │      浏览器实现          │
│   ─────────────────────   │   ─────────────────────  │
│   Path.read_text()        │   IndexedDB.get()       │
│   Path.write_text()       │   IndexedDB.put()       │
│   os.listdir()            │   IndexedDB.keys()      │
│   grep/find               │   全文搜索 / MCP        │
│   SKILL.md 文件           │   静态资源 fetch        │
└─────────────────────────────────────────────────────┘
```

### 为什么这样设计

1. **思想一致性** - 保持与 CLI 相同的心智模型
2. **接口优雅** - 对上层代码透明，无需关心底层实现
3. **可替换性** - 未来可以切换到 File System Access API 或后端存储
4. **代码复用** - Skills、工具定义等逻辑可以跨平台共享

### 接口示例

```typescript
// 统一的文件系统接口
interface VirtualFS {
  read(path: string): Promise<string>;
  write(path: string, content: string): Promise<void>;
  list(dir: string): Promise<string[]>;
  exists(path: string): Promise<boolean>;
  search(pattern: string, dir?: string): Promise<SearchResult[]>;
}

// 浏览器实现
class BrowserFS implements VirtualFS {
  private db: IndexedDB;
  private skills: SkillLoader;  // 静态资源
  
  async read(path: string): Promise<string> {
    // skills/ 开头 → 静态资源
    if (path.startsWith('skills/')) {
      return this.skills.cat(path);
    }
    // 其他 → IndexedDB
    return this.db.get(path);
  }
}

// CLI 实现 (对比)
class NodeFS implements VirtualFS {
  async read(path: string): Promise<string> {
    return fs.readFile(path, 'utf-8');
  }
}
```

### 这意味着什么

- **Skill 工具**：调用 `fs.read('skills/pdf/content.md')` 而不是特殊 API
- **存储工具**：调用 `fs.write('data/notes.txt', content)` 而不是 IndexedDB API
- **搜索工具**：调用 `fs.search('TODO', 'src/')` 而不是特定实现

上层代码完全不知道底层是文件系统还是 IndexedDB，保持了优雅和一致。

---

## 三、本项目已实现的功能

```
v0: bash 工具 + 基础循环
v1: 4 个核心工具 (bash, read_file, write_file, edit_file)
v2: + TodoWrite 规划系统
v3: + Task 子代理系统
v4: + Skill 知识外部化
```

### 核心代码结构

```python
# 代理循环 (所有版本共享)
def agent_loop(messages):
    while True:
        response = client.messages.create(...)
        if response.stop_reason != "tool_use":
            return messages
        results = [execute_tool(tc) for tc in tool_calls]
        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": results})
```

### 关键设计模式

1. **模型即代理**：不做显式意图识别，让模型自己决定
2. **工具即能力**：通过 JSON Schema 定义工具，模型自动选择
3. **约束即赋能**：Todo 的限制（最多 20 项、只能一个进行中）反而提高可靠性
4. **知识外部化**：Skill 内容通过 tool_result 注入，保持缓存友好

---

## 三、浏览器环境的挑战与方案

### 挑战 1: 文件系统访问

**CLI**: 直接读写本地文件
**浏览器方案**:

| 方案 | 优点 | 缺点 |
|------|------|------|
| IndexedDB | 纯前端，无需后端 | 无法访问真实文件 |
| File System Access API | 可访问本地文件 | 需要用户授权，兼容性有限 |
| 后端代理 API | 完整文件访问 | 需要部署后端 |
| WebContainer (StackBlitz) | 完整 Node.js 环境 | 复杂，资源消耗大 |

**推荐**: 抽象 `FileSystem` 接口，支持多种实现

```typescript
interface FileSystem {
  read(path: string): Promise<string>;
  write(path: string, content: string): Promise<void>;
  list(dir: string): Promise<string[]>;
}

// 实现
class IndexedDBFileSystem implements FileSystem { ... }
class APIFileSystem implements FileSystem { ... }
class MemoryFileSystem implements FileSystem { ... }
```

### 挑战 2: Shell 命令执行 → 不需要！

**CLI 需要 bash 的原因**：
- 处理"任意"任务，需要万能接口
- `bash` 是能力无上限的工具（能做任何事）

**浏览器不需要 bash 的原因**：
- 浏览器场景更聚焦，可以用精确工具组合替代
- bash 的能力可以拆解为：文件操作 + 搜索 + 外部服务调用
- 每个能力都有更好的浏览器原生方案

**替代方案**：

```
CLI bash 能力          →  浏览器替代
─────────────────────────────────────
文件读写 (cat, echo)   →  IndexedDB / FileSystem 接口
搜索 (grep, find)      →  内置 search 工具 / MCP
网络请求 (curl)        →  fetch / MCP
外部服务 (npm, git)    →  MCP Server 调用
```

**结论**: 浏览器版本**完全不需要 bash**，用工具组合 + MCP 替代

### 挑战 3: API 调用 (CORS)

**CLI**: 直接调用 Anthropic/OpenAI API
**浏览器方案**:

| 方案 | 说明 |
|------|------|
| 后端代理 | 前端 → 你的后端 → OpenAI |
| Edge Function | Vercel/Cloudflare Workers |
| 直接调用 | 仅限支持 CORS 的 API |

**推荐**: 后端代理是最通用的方案

### 挑战 4: 流式输出

**CLI**: 直接 print 到 stdout
**浏览器方案**:

```typescript
// 回调方式
type StreamCallback = (event: AgentEvent) => void;

interface AgentEvent {
  type: 'text' | 'tool_call' | 'tool_result' | 'todo_update' | 'done';
  data: any;
}

// 使用
agent.chat("重构代码", (event) => {
  if (event.type === 'text') updateUI(event.data);
  if (event.type === 'todo_update') updateTodoList(event.data);
});
```

---

## 四、MCP 集成方案

### MCP 传输协议

MCP 支持三种传输方式：

| 传输方式 | 适用场景 | 浏览器支持 |
|----------|----------|------------|
| **stdio** | 本地进程通信 | ❌ 不支持 |
| **SSE** (已废弃) | HTTP + Server-Sent Events | ⚠️ 已废弃 |
| **Streamable HTTP** | 新标准，双向 HTTP | ✅ 浏览器原生支持 |

**结论**: 浏览器只能调用**远程 MCP Server**，使用 Streamable HTTP 协议。

### 浏览器 MCP 架构

```
┌─────────────────────────────────────────────────┐
│                   浏览器                         │
│  ┌─────────────┐    ┌─────────────────────────┐ │
│  │ Agent Core  │───→│ MCP Client              │ │
│  │ - Loop      │    │ - Streamable HTTP       │ │
│  │ - Todo      │    │ - JSON-RPC 2.0          │ │
│  │ - SubAgent  │    └──────────┬──────────────┘ │
│  └─────────────┘               │                │
└────────────────────────────────┼────────────────┘
                                 │ HTTPS
                    ┌────────────┴────────────┐
                    ▼                         ▼
            ┌──────────────┐          ┌──────────────┐
            │ Remote MCP   │          │ Remote MCP   │
            │ Server A     │          │ Server B     │
            │ (搜索服务)    │          │ (知识库)     │
            └──────────────┘          └──────────────┘
```

### MCP Client 实现

```typescript
class MCPClient {
  private servers: Map<string, MCPConnection> = new Map();
  
  /**
   * 连接远程 MCP Server
   * 使用 Streamable HTTP 协议
   */
  async connect(url: string): Promise<void> {
    const connection = new MCPConnection(url);
    await connection.initialize();
    this.servers.set(url, connection);
  }
  
  /**
   * 发现所有已连接 Server 的工具
   * 返回统一的工具列表供 Agent 使用
   */
  async discoverTools(): Promise<Tool[]> {
    const tools: Tool[] = [];
    for (const [url, conn] of this.servers) {
      const serverTools = await conn.listTools();
      tools.push(...serverTools.map(t => ({
        ...t,
        _mcpServer: url,  // 标记来源
      })));
    }
    return tools;
  }
  
  /**
   * 调用 MCP 工具
   * 自动路由到正确的 Server
   */
  async callTool(name: string, args: any): Promise<any> {
    const tool = this.findTool(name);
    const conn = this.servers.get(tool._mcpServer);
    return conn.callTool(name, args);
  }
}

class MCPConnection {
  constructor(private url: string) {}
  
  /**
   * Streamable HTTP: 单一端点，双向通信
   * POST /mcp with JSON-RPC 2.0
   */
  async request(method: string, params?: any): Promise<any> {
    const response = await fetch(this.url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        jsonrpc: '2.0',
        id: crypto.randomUUID(),
        method,
        params,
      }),
    });
    const result = await response.json();
    return result.result;
  }
  
  async initialize() { return this.request('initialize'); }
  async listTools() { return this.request('tools/list'); }
  async callTool(name: string, args: any) {
    return this.request('tools/call', { name, arguments: args });
  }
}
```

### 本地 MCP vs 远程 MCP

| 对比 | CLI (本地 MCP) | 浏览器 (远程 MCP) |
|------|----------------|-------------------|
| 传输 | stdio 进程通信 | Streamable HTTP |
| 延迟 | 极低 (~1ms) | 网络延迟 (~100ms) |
| 安全 | 本地沙箱 | HTTPS + 认证 |
| 部署 | 本地安装 | 云端部署 |
| 能力 | 可访问本地资源 | 只能访问远程服务 |

### 常见远程 MCP Server 示例

```typescript
// 连接多个远程 MCP Server
const mcp = new MCPClient();

// 搜索服务
await mcp.connect('https://search-mcp.example.com/mcp');

// 知识库服务  
await mcp.connect('https://knowledge-mcp.example.com/mcp');

// 自建服务 (部署在 Vercel/Cloudflare)
await mcp.connect('https://my-mcp.vercel.app/api/mcp');

// 发现所有工具
const tools = await mcp.discoverTools();
// → [web_search, query_knowledge, ...]
```

### 工具来源分层

```typescript
// 第 1 层：内置工具 (纯前端)
const builtinTools = {
  todoWrite: { ... },      // 规划
  skill: { ... },          // 知识加载
  task: { ... },           // 子代理
};

// 第 2 层：存储工具 (IndexedDB)
const storageTools = {
  readFile: { ... },       // 读取
  writeFile: { ... },      // 写入
  listFiles: { ... },      // 列表
  searchFiles: { ... },    // 搜索
};

// 第 3 层：MCP 工具 (动态发现)
const mcpTools = await mcpClient.discoverTools([
  'https://search-mcp.example.com',
  'https://knowledge-mcp.example.com',
]);

// 合并所有工具
const allTools = [
  ...builtinTools,
  ...storageTools,
  ...mcpTools,  // 动态加载的外部能力
];
```

### MCP 的优势

| 对比 | bash 方式 | MCP 方式 |
|------|-----------|----------|
| 能力边界 | 无限但不可控 | 明确定义 |
| 安全性 | 需要沙箱 | 天然隔离 |
| 可发现性 | 模型需要猜测 | 自动发现工具 schema |
| 扩展性 | 依赖本地环境 | 远程服务，随时扩展 |
| 浏览器兼容 | ❌ | ✅ |

### 典型 MCP Server 示例

```typescript
// 搜索 MCP Server
{
  name: "web_search",
  description: "搜索互联网获取最新信息",
  inputSchema: {
    type: "object",
    properties: {
      query: { type: "string", description: "搜索关键词" }
    }
  }
}

// 知识库 MCP Server
{
  name: "query_knowledge",
  description: "查询内部知识库",
  inputSchema: {
    type: "object",
    properties: {
      question: { type: "string" },
      collection: { type: "string", enum: ["docs", "code", "faq"] }
    }
  }
}
```

---

## 五、npm 包设计方案

### 包名建议

```
@anthropic-agent/core  或  browser-agent-loop
```

### 核心 API 设计

```typescript
import { Agent, TodoManager, SkillLoader, MCPClient } from 'browser-agent';

// 创建 MCP 客户端 (可选)
const mcp = new MCPClient();
await mcp.connect([
  'https://search-mcp.example.com',
  'https://knowledge-mcp.example.com',
]);

// 创建代理
const agent = new Agent({
  // API 配置
  apiKey: 'sk-...',
  baseUrl: '/api/proxy',  // 后端代理
  model: 'claude-sonnet-4-5-20250929',
  
  // 工具配置 (分层)
  tools: {
    builtin: true,                    // 内置: todoWrite, skill, task
    storage: new IndexedDBStorage(),  // 存储: readFile, writeFile, etc.
    mcp: mcp,                         // MCP: 动态发现的外部工具
    custom: [                         // 自定义工具
      {
        name: 'analyze_sentiment',
        description: '分析文本情感',
        inputSchema: { ... },
        execute: async (args) => { ... }
      }
    ]
  },
  
  // 可选：Skills
  skills: await SkillLoader.fromURL('/skills.json'),
  
  // 可选：子代理配置
  subAgents: {
    explore: { tools: ['search', 'readFile'], prompt: '...' },
    plan: { tools: ['todoWrite'], prompt: '...' }
  }
});

// 执行对话（流式）
const result = await agent.chat("分析这段代码并给出改进建议", {
  onText: (text) => console.log(text),
  onToolCall: (name, args) => console.log(`调用工具: ${name}`),
  onTodoUpdate: (todos) => renderTodoList(todos),
  onSubAgent: (type, status) => console.log(`子代理 ${type}: ${status}`)
});

console.log(result.finalText);
console.log(result.todos);
console.log(result.toolCalls);
```

### 模块结构

```
browser-agent/
├── src/
│   ├── core/
│   │   ├── agent.ts          # 主代理类
│   │   ├── loop.ts           # 代理循环
│   │   └── types.ts          # 类型定义
│   ├── tools/
│   │   ├── builtin.ts        # 内置工具 (TodoWrite, Skill, Task)
│   │   ├── interface.ts      # 工具接口
│   │   └── registry.ts       # 工具注册表
│   ├── planning/
│   │   ├── todo-manager.ts   # Todo 管理
│   │   └── reminder.ts       # 软提醒系统
│   ├── subagent/
│   │   ├── registry.ts       # 代理类型注册
│   │   └── executor.ts       # 子代理执行
│   ├── skills/
│   │   ├── loader.ts         # Skill 加载器
│   │   └── parser.ts         # SKILL.md 解析
│   ├── storage/
│   │   ├── interface.ts      # 存储接口
│   │   ├── memory.ts         # 内存存储
│   │   └── indexeddb.ts      # IndexedDB 存储
│   ├── mcp/
│   │   ├── client.ts         # MCP 客户端
│   │   ├── discovery.ts      # 工具发现
│   │   └── transport.ts      # HTTP/WebSocket 传输
│   └── index.ts              # 导出
├── package.json
└── README.md
```

---

## 六、功能优先级

### P0 - 核心 (MVP)

- [ ] Agent Loop 核心循环
- [ ] 消息历史管理
- [ ] 工具调用机制
- [ ] 流式输出回调
- [ ] TodoWrite 规划工具

### P1 - 增强

- [ ] 子代理系统 (Task 工具)
- [ ] Skill 加载系统
- [ ] 软提醒注入
- [ ] 内存存储实现

### P2 - 扩展

- [ ] IndexedDB 存储
- [ ] 自定义工具注册
- [ ] 上下文压缩 (Compressor)
- [ ] 会话持久化

### P3 - 高级

- [ ] File System Access API 支持
- [ ] WebContainer 集成
- [ ] 多模型支持 (OpenAI, Gemini)
- [ ] 插件系统

---

## 七、与 CLI 的能力对比

| 能力 | CLI | 浏览器 npm 包 | 差异说明 |
|------|-----|---------------|----------|
| 代理循环 | ✅ | ✅ | 完全一致 |
| 意图识别 | ✅ 模型自主 | ✅ 模型自主 | 完全一致 |
| TodoWrite | ✅ | ✅ | 完全一致 |
| 子代理 | ✅ | ✅ | 完全一致 |
| Skills | ✅ | ✅ | 静态资源 + list/cat API |
| 文件读写 | ✅ 本地文件 | ✅ IndexedDB | 存储抽象 |
| Bash 执行 | ✅ | ❌ 不需要 | 用工具组合 + MCP 替代 |
| 流式输出 | ✅ stdout | ✅ 回调/事件 | 形式不同，效果一致 |
| 实时干预 | ✅ h2A 队列 | ✅ Valtio | proxy state 管理 |
| MCP | ✅ stdio 本地 | ✅ HTTP 远程 | 只支持远程 MCP Server |

---

## 八、下一步行动

基于讨论，MVP 范围已明确：

1. **不需要 bash** - 用工具组合 + MCP 替代
2. **文件系统用 IndexedDB** - 纯前端实现
3. **状态管理用 Valtio** - 支持中断/恢复
4. **Skills 用静态资源** - list/cat API 渐进加载
5. **MCP 只支持远程** - Streamable HTTP 协议

### 开发顺序

```
Phase 1: 核心循环
├── Agent Loop + 消息历史
├── 工具调用机制
├── 流式输出回调
└── Valtio 状态管理

Phase 2: 内置工具
├── TodoWrite 规划
├── Skill 加载 (list/cat)
└── Task 子代理

Phase 3: 存储 & MCP
├── IndexedDB 文件存储
├── MCP Client (Streamable HTTP)
└── 工具动态发现
```

---

## 参考资源

- 本项目 Python 实现: `v1_basic_agent.py` ~ `v4_skills_agent.py`
- Claude Code 架构分析: [PromptLayer Blog](https://blog.promptlayer.com/claude-code-behind-the-scenes-of-the-master-agent-loop/)
- TodoWrite 最佳实践: [The Checklist Manifesto for AI](https://mariogiancini.com/the-checklist-manifesto-for-ai-commands-using-todowrite-in-claude-åcode)
