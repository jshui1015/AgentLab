# Mock Agent 的第一条执行链

> **归档说明（2026-11-18）：** 本文保留阶段交付时的原始范围和结果，不再随当前代码更新。现行说明见 [文档索引](../README.md)。

> 文档核对：2026-11-17。历史记录/阶段基线：保留原范围、测试数字与结论，不代表当前系统能力上限或最新验收。当前入口、动态团队、模型选择、安全与恢复规则以架构总览及对应专题为准。
> 导航：[文档索引](../README.md) · [当前架构](../architecture.md) · [自定义团队](../custom-teams.md) · [模型切换](../llm-providers.md)。

本阶段仅使用 Python 标准库和本机 Docker，不需要安装额外 Python 包或配置模型密钥。
这是固定词频任务的开发用例，Mock Agent 不理解任意用户目标，也没有调用大模型。

## 运行

在项目目录中激活已有 Conda 环境后执行：

```powershell
conda activate agentlab
python src/cli/main.py
python -m unittest discover -s tests -v
```

每次 CLI 运行会创建 `runs/<任务ID>/`，其中包括生成的 `word_count.py`、容器产生的 `result.md` 和主程序记录的 `run.json`。原有 `runs/smoke/` 不会参与验收。

## 阅读代码的顺序

1. `src/orchestration/models.py`：Task 保存目标、工作目录和状态；Action 保存动作名称与参数；ToolResult 统一返回成功、输出、错误和耗时。
2. `src/agents/mock.py`：`next_action(task, last_result)` 依次返回 write_file、run_python、finish。Agent 只提出动作，不直接执行工具。
3. `src/tools/files.py`：文件工具将相对路径限制在指定工作目录内，统一使用 UTF-8。
4. `src/sandbox/runner.py`：通过 Docker CLI 执行脚本，设置网络、资源和运行时间限制。超时时按本次容器的唯一名称强制清理，并在清理失败时报告名称。
5. `src/cli/main.py`：`run_demo()` 向 Agent 请求动作，交给 `execute_action()` 校验和执行，将 ToolResult 反馈到下一轮。失败立即终止，最多执行六轮。

## 完成判定

finish 只表示 Agent 申请结束。主程序会读取本次任务的 result.md，并与当前词频用例的完整预期内容比较。符合预期才将状态改为 SUCCEEDED；报告缺失、内容错误、工具失败或动作次数耗尽均记为 FAILED。

run.json 保存动作顺序、工具输出、错误、耗时和最终状态。这里还不是完整事件数据库，也没有断点恢复或多 Agent 协作。

## 测试范围

test_smoke.py 在临时目录中启动真实 Docker 容器，检查报告和三个动作的执行记录。test_runtime.py 验证文件路径限制、UTF-8、无效动作、错误报告、执行失败和次数限制。超时清理分支使用模拟的 Docker 调用测试；该测试本身不证明真实 Docker 在所有故障情况下都能完成清理。

## 下一次替换的位置

真实 DeepSeek 已通过 JsonAgent 和 DeepSeekClient 接入，见 [DeepSeek 使用说明](../deepseek.md)。课程真实运行使用 [HKGAI](../hkgai.md)。先继续使用同一个词频验收用例；支持任意目标时，再将固定的验收逻辑提取为按任务选择的验证器。
