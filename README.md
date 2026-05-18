# Hermes → OpenCode MCP Relay 🔄

让 **Hermes Agent** 通过 MCP 协议遥控 **OpenCode** 干活。Hermes 负责决策和对话，OpenCode 负责执行和文件操作，各取所长。

## 有什么用？

- **Hermes 指挥 OpenCode 写代码** — 让 OpenCode 处理批量文件操作、项目级重构
- **Hermes 用不了的工具 → OpenCode 来做** — Hermes 没有浏览器、文件搜索等能力？丢给 OpenCode
- **并行流水线** — Hermes 继续陪你聊天，后台 OpenCode 干活
- **保持 Hermes 会话干净** — OpenCode 的中间输出不进 Hermes 的上下文

## 架构

```
┌─────────────────┐     MCP Protocol      ┌──────────────────┐
│   Hermes Agent  │ ◄──────────────────►   │   relay_server   │
│  (决策/对话层)    │      (stdio)           │   (MCP Server)   │
└─────────────────┘                        └────────┬─────────┘
                                                    │
                                          ┌─────────▼─────────┐
                                          │   to_opencode.jsonl│
                                          │   to_hermes.jsonl  │
                                          └─────────┬─────────┘
                                                    │
                                          ┌─────────▼─────────┐
                                          │  worker.py         │
                                          │  (轮询 + 派发)      │
                                          └─────────┬─────────┘
                                                    │
                                          ┌─────────▼─────────┐
                                          │   opencode CLI     │
                                          │  (执行层)          │
                                          └──────────────────┘
```

1. **Hermes** 通过 MCP 工具提交任务到 `to_opencode.jsonl`
2. **worker.py** 轮询到新任务 → 调用 `opencode` CLI
3. **OpenCode** 执行完毕 → 结果写入 `to_hermes.jsonl`
4. **Hermes** 通过 MCP 工具读取结果

## 文件说明

| 文件 | 作用 |
|------|------|
| `relay_server.py` | MCP 服务器，Hermes 通过 stdio 连接，暴露 send/read 工具 |
| `worker.py` | 轻量轮询 worker，收到任务后调用 opencode CLI |
| `background_worker.py` | 增强版 worker，含 DeepSeek ReAct 循环，可自主执行命令 |
| `task_runner.py` | 任务执行器，通过 shell 命令直接从 Hermes 执行任务 |
| `opencode_bridge.sh` | Shell 脚本，手动往队列里 push/pull 消息 |
| `simple_page.html` | 状态页面（单页 HTML 看板） |

## 快速开始

### 前提

- 已安装 [OpenCode](https://github.com/opencode-ai/opencode)
- Hermes Agent 已启用 MCP 工具集

### 1. 启动 MCP Relay Server

Hermes 侧配置 MCP 服务器连接到 relay_server.py。

### 2. 启动 Worker

```bash
# 方式 A: 标准 worker（推荐）
python worker.py

# 方式 B: 后台增强版（含自主执行）
python background_worker.py
```

### 3. 使用

在 Hermes 对话中直接说：
- "让 OpenCode 帮我重构这个模块"
- "把这个项目所有 .py 文件的 import 排序"
- "用 OpenCode 批量重命名文件"

### 4. 手动操作（调试用）

```bash
# 发送一条任务到 OpenCode
./opencode_bridge.sh send "帮我格式化所有 Python 文件"

# 查看 OpenCode 回复
./opencode_bridge.sh read
```

## 数据流

**发送任务:**
```
Hermes → relay_server (MCP send) → to_opencode.jsonl → worker → opencode
```

**读取结果:**
```
opencode → worker → to_hermes.jsonl → relay_server (MCP read) → Hermes
```

## 许可证

MIT
