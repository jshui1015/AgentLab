# 通用任务入口

> **归档说明（2026-11-18）：** 本文保留阶段交付时的原始范围和结果，不再随当前代码更新。现行说明见 [文档索引](../README.md)。

> 文档核对：2026-11-17。历史记录/阶段基线：保留原范围、测试数字与结论，不代表当前系统能力上限或最新验收。当前入口、动态团队、模型选择、安全与恢复规则以架构总览及对应专题为准。
> 导航：[文档索引](../README.md) · [当前架构](../architecture.md) · [自定义团队](../custom-teams.md) · [模型切换](../llm-providers.md)。

系统将任务内容与执行循环分开。任务配置放在 `tasks/`，主程序加载配置、复制输入文件、运行 Agent，并在 `finish` 时调用注册验证器。

## 运行示例

```powershell
python src/cli/main.py --agent deepseek --task tasks/word_count.json
python src/cli/main.py --agent deepseek --task tasks/line_count.json
python src/cli/main.py --agent deepseek --task tasks/normalize_spaces.json
python src/cli/main.py --agent deepseek --task tasks/beijing_time.json
```

开发时可以把 `deepseek` 攑成 `mock` 或 `json-mock`，不会调用 API。

## 任务配置

```json
{
  "name": "line_count",
  "goal": "读取 input.txt，编写并执行 Python 脚本……",
  "inputs": {"input.txt": "fixtures/lines.txt"},
  "outputs": ["result.txt"],
  "validator": "line_count"
}
```

`inputs` 的键是 Agent 工作区中的文件名，值相对于任务配置文件。输入源、输入目标和输出只允许项目内安全路径；文档文件只允许 `.txt` 和 `.md`。工作区每次运行独立创建。

`validator` 只能选择后端注册的 `word_count`、`line_count`、`normalize_spaces` 或 `beijing_time`。任务配置不能指定任意验证代码。验证器读取本次工作区的输入和输出，自行计算期望结果。`beijing_time` 检查格式、UTC+08:00 时区和与验证时刻不超过 120 秒的误差。

## Agent 动作

当前允许：

- `read_file`：读取工作区中的文本文件。
- `write_file`：创建或更新工作区文件。
- `run_python`：在受限 Docker 容器内执行已有 Python 文件。
- `finish`：申请结束；主程序随后独立验收。

任务至少需要一次成功的 `run_python` 才能结束。动作格式和路径继续由后端校验。

## 增加任务

增加任务时，先添加任务 JSON 和 `.txt`/`.md` 输入。如果现有验证器不适用，在 `src/evaluation/validators.py` 中实现并注册固定验证器，再把名称加入任务加载器的允许列表。Mock 模式还需要在 `src/agents/mock.py` 中添加固定脚本；真实 DeepSeek 模式无需预写脚本。

新版动态任务可使用 `"validator": "agent"` 并声明 .py、.md、.txt 产物。参见 [通用 Agent 验收](../agent-verification.md)。
