# OpenViking 本地部署

每台电脑使用独立的空知识库。安装脚本从 PyPI 安装 OpenViking 0.6.0，从本机 Ollama 获取模型。仓库只分发程序、模型定义和说明。没有导入、备份或同步个人记忆的步骤。

## 快速开始

准备 [uv](https://docs.astral.sh/uv/getting-started/installation/)、[Ollama](https://ollama.com/download) 和 Git。用拥有仓库权限的账号克隆，也可以在 GitHub 下载 ZIP 并解压。建议 16 GB 或以上内存，至少预留 10 GB 磁盘。已在 Apple Silicon Mac 上验证，Linux 和 Windows 尚未实测。

macOS 已有 Homebrew 时，可使用 `brew install uv ollama` 安装缺少的工具。其他系统请先按上面链接安装并确认终端能运行 `uv --version` 和 `ollama --version`。

```sh
git clone https://github.com/windanti1997/openviking-local.git
cd openviking-local
uv run --no-project --python 3.12 deploy.py start
```

第一次运行需下载依赖和约 4 GB 模型。已有本机 Ollama 时复用，未运行时尝试启动。看到 Studio 地址后，打开 [Studio](http://127.0.0.1:1933/studio/home)，以默认开发模式连接。终端保持运行，按 Ctrl+C 停止本次启动的服务。以后仍使用同一条 start 命令。

另开终端进入仓库，验证服务、向量维度与网关实际推理。

```sh
uv run --no-project --python 3.12 deploy.py check
```

## 模型及接口

| 用途 | 配置 |
| --- | --- |
| 向量 | `qwen3-embedding:0.6b`，1024 维 |
| 语言和视觉 | `qwen3-vl:4b-instruct`，用 Modelfile 创建 `openviking-qwen3-vl:4b-instruct`，上下文 32768 |
| Ollama | `http://127.0.0.1:11434` |
| OpenViking MCP | `http://127.0.0.1:1933/mcp` |
| 内置网关 | `http://127.0.0.1:1933/context/v1`，使用上面的本地模型别名和新生成的 gateway.key |

配置采用单并发、预读 1 条记忆，网关关闭整段对话采集。模型按需加载。普通会话仍采用 OpenViking 原生提取。MCP 的 remember 单条摘要走下面的只新增流程。

## 本机数据边界

默认运行目录为 `~/.local/share/openviking-local`，Windows 下的 `~` 表示当前用户目录。这里存放 data、ov.conf、gateway.key 和 venv。模型由 Ollama 自己管理。Git 只允许跟踪指定的分发文件。不要把运行目录放入 Git、云盘或共享目录，也不要强制添加被忽略的文件。每次安装都在目标电脑生成网关密钥，不要在命令、聊天或仓库中粘贴密钥。

OpenViking 使用本机开发模式，管理接口及 MCP 免密。仅在可信个人设备使用，不要对外开放或转发。连接云端 AI 客户端时，客户端可能将工具返回的内容发送给对应模型服务。安装不会自动配置客户端、上传对话、复制其他电脑的技能或继承其偏好。

## 可选客户端

Codex 可在本机服务启动后运行下列命令，重开会话后用 list 工具查看 viking://resources。

```sh
codex mcp add openviking --url http://127.0.0.1:1933/mcp
```

Claude Desktop 的 stdio 桥接示例见下方。将 openviking 条目合并进已有 mcpServers，替换为本机绝对路径，重启 Claude Desktop。Windows 的 Python 路径为 venv/Scripts/python.exe。

```json
{
  "mcpServers": {
    "openviking": {
      "command": "/absolute/path/to/.local/share/openviking-local/venv/bin/python",
      "args": ["/absolute/path/to/openviking-local/claude_mcp.py"]
    }
  }
}
```

客户端可用 find 检索，remember 提交单条用户摘要供后台保存。请在目标电脑自行决定是否启用自动记忆规则。

## 可选的 macOS 登录启动

先完成一次 start 和 check，停止前台实例后运行以下命令。它只写入当前用户的 LaunchAgent，下次登录生效。保留仓库原路径。不要同时启动第二个实例使用同一目录。

```sh
uv run --no-project --python 3.12 deploy.py autostart
```

默认启动文件为 `~/Library/LaunchAgents/local.openviking.deploy.1933.plist`。日志位于运行目录下的 server.log 和 server.err。取消登录启动时先退出已加载的该项，再将对应 plist 移出 LaunchAgents，保留运行目录。

## 故障排查

- 如果 1933 已被占用，先核对是否已有部署。新建隔离实例时给所有命令追加相同的 `--port 21933 --home /absolute/path/to/new-empty-dir`，客户端地址同步改端口，Claude 的 args 末尾加上 `"--port", "21933"`。
- 如果下载失败，先分别运行 `ollama pull qwen3-embedding:0.6b` 和 `ollama pull qwen3-vl:4b-instruct`。若日志出现 redirect target not allowed，请检查代理的 DNS 映射和官方仓库连通性，恢复正常解析后重试。请保留下载安全检查。
- `install` 只安装或补齐 Python 环境并生成配置，`serve` 使用已安装的环境启动。已有同名模型或配置有冲突时请先核对，脚本不会删除已有模型或重置数据库。
- Studio 的 buckets 在 0.6.0 中可能请求不支持的标签和摘要。studio_fix.py 只修补专用环境中已知哈希的两个前端文件，未知版本会跳过。

## MCP 短记忆的写入保护

使用本仓库的 start 或 serve 启动时，guarded_server.py 为 OpenViking 0.6.0 的 MCP remember 会话加载单进程适配器。已经由客户端归纳的短摘要直接写入并向量化，省去再次生成维护旧记忆的模型指令。更新已有安装前先备份数据，拉取新代码后重新启动服务。直接运行上游 openviking-server 会绕过适配器。

- 每次只传一条 role 为 user 的纯文本摘要，去除首尾空白后最多 2048 个字符。不要提交聊天记录、密钥或敏感信息。多条、非用户、跨身份、空内容和保留元数据标记会被拒绝。客户端需查看后台任务结果，提交成功不代表已经入库。
- 新记录位于本用户 memories/events 下。文件名取决于摘要内容。原生批量写入在锁内检查 if_absent，重复文本不重复写，同名不同内容会报错。保存后读回核对。既有记忆不做自动迁移、合并、改写或删除。语义相近但措辞不同的摘要可能各存一条。
- 限定于本地单用户部署的 MCP remember 提取流程。普通会话、手动编辑和其他写入接口仍按上游规则执行。这项保护不替代访问控制和备份。升级 OpenViking 前需要重新验证适配器。
- 运行 `uv run --no-project --python 3.12 test_guard.py` 检查输入限制、路径、去重和冲突处理。测试只使用合成数据，不连接已有服务。
