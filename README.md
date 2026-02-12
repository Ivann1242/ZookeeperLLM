# SURE Project #3 — ZooKeeper Failure Analysis & LLM Root Cause Agent

本仓库包含 SURE Project #3 的完整交付内容：对 ZooKeeper 故障 ZOOKEEPER-3769 的手动分析、根因定位，以及一个基于 LLM 的自动根因分析 agent。

## 文件说明

| 文件 | 说明 |
|------|------|
| `REPORT.md` | 项目报告（故障总结、根因、修复方式、Agent 设计与质量对比） |
| `root_cause_agent.py` | LLM 编码 agent：输入 issue + 源码，输出可能根因（文件与行号） |
| `issue_zookeeper_3769.txt` | ZOOKEEPER-3769 的 issue 描述（症状与堆栈） |
| `source_buggy/` | 有问题的 3.5.7 源码片段（FastLeaderElection WorkerReceiver） |
| `requirements.txt` | Python 依赖（openai, python-dotenv） |

## 运行 LLM Agent

```bash
# 安装依赖
pip install -r requirements.txt

# 设置 OpenAI API Key 后运行
export OPENAI_API_KEY=sk-...
python root_cause_agent.py
```

可选参数：

- `--issue <path>`：issue 描述文件，默认 `issue_zookeeper_3769.txt`
- `--source <path>`：源码文件或目录，默认 `source_buggy`
- `--api-key <key>`：OpenAI API Key（也可用环境变量 `OPENAI_API_KEY`）
- `--no-llm`：不调用 API，仅打印“标准答案”和说明（可用于配合 Gemini CLI / Codex CLI 手动粘贴 prompt）

使用 **Gemini CLI 或 Codex CLI** 时：运行 `python root_cause_agent.py --no-llm`，根据脚本中的 prompt 结构自行在 CLI 中提交相同的问题与代码，即可得到可对比的根因分析结果。

## 参考链接

- [ZOOKEEPER-3769](https://issues.apache.org/jira/browse/ZOOKEEPER-3769)
- [GitHub PR #1300](https://github.com/apache/zookeeper/pull/1300)（master 分支修复）
- [GitHub PR #1305](https://github.com/apache/zookeeper/pull/1305)（3.5 分支修复）
