# 本机 Agent 悬浮球

工作台右下角的悬浮球检测本机正在运行哪些 Agent，并显示工作中的会话数。点击悬浮球展开列表；面板最多显示当前运行的 Agent，没有运行时显示「未检测到支持的 Agent」。

## 支持的 Agent

会话状态可判定（读取本机会话记录中的生命周期标记或最近会话状态）：

| Agent | 本机来源 |
| --- | --- |
| Codex | `~/.codex/sessions`（可用 `CODEX_HOME`）的 `rollout-*.jsonl` |
| DeepSeek Harness | `~/.dsh/sessions` 的 `session.v4.jsonl.zstd` |
| Claude Code | `~/.claude/projects`（可用 `CLAUDE_CONFIG_DIR`）的 `*.jsonl`，排除 `subagents` |
| opencode | `~/.local/share/opencode/opencode.db`（可用 `XDG_DATA_HOME`、`OPENCODE_DB`）的 SQLite 会话状态 |
| Pi | `~/.pi/agent/sessions` 与 `~/.pi/sessions`（可用 `PI_CODING_AGENT_DIR`）的 `*.jsonl` |
| Gemini CLI | `~/.gemini/tmp` 的 `session-*.jsonl` |
| Kilo Code | `~/.local/share/kilo/kilo.db`（可用 `XDG_DATA_HOME`、`KILO_DB`），与 opencode 共用检测方式 |
| WorkBuddy | `~/.workbuddy/projects`、`~/.workbuddy-ai/projects`（可用 `WORKBUDDY_CONFIG_DIR`、`WORKBUDDY_AI_CONFIG_DIR`），同时识别 WorkBuddy 与 WorkBuddy AI 的进程 |
| CodeBuddy | `~/.codebuddy/projects`（可用 `CODEBUDDY_CONFIG_DIR`）；WorkBuddy 启动的子进程不会重复计入 CodeBuddy |

目前只检测到进程、无法确认工作状态的 Agent：

豆包工作、Cursor、GitHub Copilot CLI、Qwen Code、Kimi CLI、Cline、Qoder、Antigravity、Amp、Kiro、Trae、Windsurf、ZCode。

这些 Agent 运行时显示为「运行中 · 状态未知」，不会猜测会话数。豆包工作的推理在云端，本机只执行工具，因此暂不读取其会话内容。

## 判定方式

- 只有检测到对应进程时才扫描该 Agent 的本地数据；进程退出后不保留旧行。
- 文件型 Agent 读取上次偏移之后的新行。最近一条生命周期记录表示空闲时不算工作；未知状态会显示为状态未知。
- opencode / Kilo Code 使用只读 SQLite 连接（`mode=ro`），不修改应用数据。最新消息处于用户输入或未完成的助手步骤时算工作；权限等待等无法可靠判断的状态保留为未知。
- 最近活动超过 15 分钟不再计为工作。文件读取和解析失败时不影响其他 Agent。
- 进程名的大小写不敏感；Node 包装器通过命令行标记识别。只读取本地进程与会话元数据，不读取对话正文用于界面展示，也不联网。

## 已知限制

- WSL、远程开发容器、SSH 或其它机器上的 Agent 不在本机进程中，不可见。
- 进程型 Agent 只确认它在运行；没有稳定本地状态源的客户端无法显示真实工作状态。
- 各客户端会更新会话格式。格式变化或数据被占用时，该 Agent 会显示状态未知而不是报错。
- 首次接入只验证了 Codex、DeepSeek Harness、Claude Code、opencode、Pi、Gemini CLI、WorkBuddy、CodeBuddy、Kilo Code 的解析逻辑（自动化测试覆盖前六类文件/SQLite 样例），以及本机 DeepSeek Harness 活跃会话和豆包工作进程检测；其余客户端未逐一真机验证。

## 相关文件

- [检测脚本](../src/scripts/agent_links.py) 与 [接口](../src/scripts/review_web.py)
- [悬浮球前端](../src/web/review/agent-links.js)、[样式](../src/web/review/agent-links.css) 和 [图标](../src/web/review/)
- [自动化测试](../tests/test_agent_links.py)
