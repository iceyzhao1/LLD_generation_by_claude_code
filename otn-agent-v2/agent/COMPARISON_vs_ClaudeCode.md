# otn-agent-v2 vs Claude Code — 差距分析

> 记录于 2026-02-28

---

## 1. 定位：通用 vs 领域专用

| | **Claude Code** | **otn-agent-v2** |
|---|---|---|
| 适用范围 | 任意软件工程任务 | 仅 OTN 割接方案 |
| 技能获取 | 模型本身的知识 | SKILL.md + references/ 注入 |
| 扩展方式 | MCP 服务器、Hooks | 新增 SKILL.md 目录 |

---

## 2. 工具体系：丰富 vs 精简

Claude Code 拥有 **~15 个工具**：

- `Bash`（任意 shell 命令）
- `Read / Write / Edit`（文件精确编辑，Edit 只发 diff）
- `Glob / Grep`（代码搜索）
- `WebSearch / WebFetch`（联网）
- `Task`（派生子 Agent）

otn-agent-v2 只有 **6 个工具**，全部面向 skill 流程：

```
list_skills / load_reference / run_script / read_file / list_dir / write_file
```

**最大差距**：

| 缺失能力 | 影响 |
|---|---|
| 无 `Bash` | 无法执行任意命令，只能跑预定义脚本 |
| 无代码搜索（Glob/Grep） | 无法在代码库中定位内容 |
| 无联网（WebSearch/WebFetch） | 无法获取外部信息 |
| 无文件精确编辑 | 只能整体覆写，无法只改某几行 |

---

## 3. 执行模型：自由 vs 管道

```
Claude Code:    用户输入 → LLM 自由决策工具调用序列 → 结果
otn-agent-v2:  用户输入 → 生成 WorkflowPlan → 逐步审批 → 执行
```

- **Claude Code**：LLM 随时决定"下一步干什么"，灵活但不可预测。
- **otn-agent-v2**：强制先生成 WorkflowPlan，用户确认后才执行。
  - 优点：执行流程透明、可审批
  - 缺点：执行中途无法动态调整计划，遇到计划外情况只能失败

---

## 4. 多 Agent / 并行

Claude Code 有 `Task` 工具，可以**派生子 Agent 并行执行**（例如同时搜索多个文件、同时运行测试）。

otn-agent-v2 是**单线程顺序执行**，没有并行能力。

---

## 5. 上下文管理

| | Claude Code | otn-agent-v2 |
|---|---|---|
| 上下文压缩 | 自动压缩历史消息，防止超限 | 完整 history 无限增长，长会话有超限风险 |
| 跨会话记忆 | MEMORY.md 持久化到磁盘 | 服务重启后全部清空 |
| 项目指令 | CLAUDE.md 自动加载 | SKILL.md 按需注入 |

---

## 6. 权限模型：相似但粒度不同

两者都有权限分级，但实现粒度不同：

| | Claude Code | otn-agent-v2 |
|---|---|---|
| 控制粒度 | 按**工具**（每条 Bash 命令单独审批） | 按**操作类型**（read/execute/write/admin） |
| 灵活性 | 高，可对单次调用单独放行 | 较粗，同类操作统一处理 |

---

## 7. 流式输出 & 交互体验

| | Claude Code | otn-agent-v2 |
|---|---|---|
| 输出方式 | 流式（字逐个出现） | 阻塞式（等 LLM 全部返回后才响应） |
| 等待感 | 低，实时可见进度 | 高，长文本时明显卡顿 |
| 界面 | CLI（终端） | Web UI（Vue.js） |

---

## 8. 上下文压缩手段全景

### Claude Code 的做法：Compaction

#### 触发时机
- **自动触发**：上下文使用达到约 **83.5%**（200K 窗口下约 167K token），留出 ~33K buffer 用于压缩过程本身
- **手动触发**：用户随时执行 `/compact`
- **环境变量控制**：`CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=75` 可自定义阈值（1-100）

#### 压缩流程
```
1. 分析整段对话历史，识别关键信息
2. 注入一条 summarization prompt
3. 让模型生成 <summary>...</summary> 格式的摘要
4. 清空旧历史，以摘要作为新的对话起点
5. 无缝继续——用户无需重新解释背景
```

#### 局限性
- 摘要必然丢失细节：精确的变量名、早期报错信息、微妙的决策过程
- 长会话可能**摘要套摘要**（二次压缩信息损失加倍）
- 社区建议：不要等自动触发，提前 `/compact` 或 `/clear` 更安全

---

### 其他上下文压缩手段

#### 方法一：滑动窗口截断（Sliding Window / Truncation）
最简单的方法——丢弃最旧的消息，只保留最近 N 轮。
```
[turn1, turn2, turn3, turn4, turn5]  →  [turn3, turn4, turn5]
```
- **优点**：零成本，实现极简
- **缺点**：硬性丢失信息，用户突然"失忆"

#### 方法二：层级记忆（Hierarchical Memory）
不同"时间距离"的信息用不同方式存储：
```
短期（逐字保留）  ←→  中期（摘要）  ←→  长期（向量检索）
    最近 10 轮             近期会话              历史知识库
```
检索时按需从三层拼凑上下文，适合超长会话。

#### 方法三：RAG（检索增强生成）
不把知识塞进 context，存入向量数据库，需要时再查。
- otn-agent-v2 的 `load_reference` 是轻量 RAG 的变体
- 完整 RAG 可支持海量知识而不占用 context

#### 方法四：KV Cache 压缩（推理层）
在模型推理引擎层压缩注意力的键值缓存，对用户透明：

| 技术 | 思路 |
|---|---|
| **StreamingLLM** | 只保留最初几个 token（锚点）+ 最近窗口的 KV |
| **H2O / SnapKV** | 按注意力得分淘汰"不重要"的 KV |
| **ChunkKV** | 以语义块为单位压缩，而非逐 token |
| **INT8 量化** | KV 值从 FP16 压成 INT8，显存减半 |

#### 方法五：Prefix Caching（前缀缓存）
对固定的系统提示（如 SKILL.md），**只计算一次 KV**，后续复用：
```
System Prompt（一次性计算并缓存）
+ 动态对话（每次计算）
```
Claude API 原生支持 Prompt Caching，命中时 token 成本降低 90%。

#### 方法六：结构化外部记忆
把关键结论**主动写到文件**，需要时再读入，不依赖模型"记住"：
```
对话过程 → Agent 主动写入 memory.md → 新会话读取 → 恢复状态
```
Claude Code 的 MEMORY.md 即采用此思路。

---

### 对 otn-agent-v2 的落地建议

| 手段 | 难度 | 适合场景 |
|---|---|---|
| Compaction 式摘要 | 中 | 长对话中期自动触发，替换旧 history |
| 结构化字段抽取 | 低 | 已确认字段存入 `session.collected_fields`，不放进 history 原文 |
| Prefix Caching | 低 | SKILL.md 内容固定，非常适合缓存，直接省 token |
| 外部记忆文件 | 低 | 会话结束时把已收集信息写文件，重启后恢复 |
| RAG | 高 | 知识库扩大后，将 references/ 改为向量检索 |

**最容易落地的一步**：把已确认字段从 `history` 里抽出，只把**摘要行**放进 context，而不是整段用户对话原文。这一改动不需要引入任何新依赖，即可显著减少每轮 token 消耗。

---

## 9. 核心差距总结

```
Claude Code   = 通用工具箱 + 自由 LLM 决策 + 多 Agent 并行 + 流式 + 跨会话记忆
otn-agent-v2  = 领域工具集 + WorkflowPlan 管道 + 单线程   + 阻塞 + 会话内记忆
```

### otn-agent-v2 的优势

- 执行流程透明，用户可逐步审批
- 领域知识通过 SKILL.md 结构化注入，易于维护
- 有 Web UI，面向非技术用户更友好
- 权限模型内建，安全边界明确

### 主要差距（按优先级排序）

| 优先级 | 差距 | 说明 |
|---|---|---|
| P0 | **无任意命令执行**（Bash 缺失） | 只能跑预定义脚本，灵活性极低 |
| P1 | **无动态规划调整** | 执行中途不能修改 Plan，容错差 |
| P2 | **context 无压缩策略** | 长会话会触发 token 超限 |
| P3 | **无跨会话持久化** | 服务重启后历史全失 |
| P4 | **无流式输出** | 响应慢，体验差 |
| P5 | **无多 Agent 并行** | 无法并发执行多个子任务 |
