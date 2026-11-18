# Memory Lab：网页中的新记忆过程

后续在 memory-ab-v1 上完成的 24 对真实量化结果、总览图、逐题矩阵及 CSV，见 [2026-11-18 真实对照报告](evidence/memory-ab-real-20261118/README.md)。下文的单个词频演示为较早的独立烟雾测试，不与该批结果混算。

本功能在分支 `codex/role3-memory-v1` 的原 Gradio 页面内，不是单独的模拟网页。两种对照都通过 `src.application.runs.start_run` 和真实 Graph／文件工具／检查点；区别是响应由离线脚本或 DeepSeek 生成。

## 启动与操作

```bash
python3.13 -m venv .venv
.venv/bin/pip install -r requirements-ui.txt
GRADIO_SERVER_PORT=7861 .venv/bin/python -m src.ui.gradio_app
```

打开 http://127.0.0.1:7861 ，点击默认折叠的 **Memory Lab** 展开，再按以下英文控件操作：

1. 在**Example Experience (This Experiment Only)**填入新记忆。它标记为人工提供、未经验证，不伪装成以前真实任务学到的经验。
2. 选择**Offline Script** 或 **DeepSeek Test**，点击**Run Memory Comparison**。离线模式不调用 API，也不故意制造基线失败。
3. 观察保存初始快照、关闭组、开启组三个阶段；查看成功子任务、执行次数、命中数、经验写回和耗时。
4. 下方显示记忆来源、各 Agent 的检索结果，以及检索→注入→动作→写回事件。**Experiment Records and Outputs**保留实际报告、验收指标和脱敏请求统计。
5. 粘贴实验 ID 并点击**Load Saved Comparison (No API Calls)**，可以回放两组已有结果。下面的**Existing Run ID**用于单个运行的记忆过程；暂停后在原任务面板回答／审批并恢复，再刷新过程。

每次实验位于 `runs/memory-lab/<study_id>/`，任务配置位于 `tasks/generated/memory-lab/<study_id>/`，均被 Git 忽略。`initial.sqlite` 在运行前计算 SHA-256，off/on 各自使用副本，后续写入互不污染。关闭组完全跳过记忆读写。

## 测试专用 DeepSeek 配置

复制 `.env.example` 中的 `NLP_TEST_*` 段到本地 `.env`，设置名称、tracking ID、base URL、model 和 API key。用户提供的完整信息已保存在本机忽略的 `.env`（权限 0600），不提交到 Git。普通 `load_settings` 不读取这组密钥；只有显式的真实测试入口及带 `test_profile` 的测试运行恢复会读取它。tracking ID 仅本地保存，不当作 API 认证字段发送。

目前账户返回的测试模型是 `deepseek-flash`。每组共享最多 12 次 HTTP 请求、每次最多 2048 输出 token，包含底层重试；达到上限即停止。恢复一次暂停的测试运行会创建新的有界请求预算，不是整条跨恢复链的永久总额度。普通单元测试使用模拟响应，不消耗真实 API。

## 本机验证结果（2026-11-18）

- 全量 485 项通过，包括 21 项后端、12 项运行时／网页业务、3 项测试配置与预算，以及 3 项真实 Docker 烟雾。原始日志见 [role3-memory-runtime-tests.log](evidence/role3-memory-runtime-tests.log)。
- 浏览器实际填写新记忆并运行离线对照，两组成功；开启组命中 1 条、写回 4 条，脚本模型调用真实 API 为 0。证据见 [网页验证记录](evidence/role3-memory-ui.json)。
- 浏览器加载已保存的 DeepSeek 真实对照，展示两组结果与过程，回放不调用 API。截图见 [网页截图](evidence/role3-memory-ui.png)。

最新真实实验 ID：`40064b0ab5aa4ff7b013f250e0ea4ba4`。本机可直接粘贴回放；其他机器需要自行重跑或复制该实验目录，Git 中仅包含脱敏证据。

| 记忆 | 状态 | 成功子任务 | 执行次数 | 命中 | 写回 | 活跃耗时 | HTTP 请求 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| off | SUCCEEDED | 2 | 2 | 0 | 0 | 19.874s | 8 |
| on | SUCCEEDED | 2 | 2 | 1 | 4 | 21.042s | 8 |

两组使用同一模型、输入、初始记忆快照、单线程、0 次返工和相同请求上限，测试目标明确限制一个 Coder 和一个最终 Verifier。实际报告都计算出总数 3、agent=2、memory=1，并经过独立模型验收。原始配对结果见 [role3-memory-real-comparison.json](evidence/role3-memory-real-comparison.json)。

开发过程另有三轮真实尝试：精确验收条件映射失败、规划缺字段／Researcher 声明产物失败、节点拆分过多导致开启组预算耗尽。分别保存在 `role3-memory-real-initial-failure.json`、`role3-memory-real-second-failure.json` 和 `role3-memory-real-budget-failure.json`。随后补充规划提示、英文词频主题匹配及受控任务约束。四轮共 44 次 Chat Completions 请求；另有 1 次模型列表查询，不把失败尝试隐藏成成功结果。

这验证了记忆链路和有界真实模型测试，未证明质量或速度提高：两组都成功，开启组本次略慢。记忆可能未被模型因果地使用，事件只能证明上下文和动作确实出现。当前经验总结使用动作模板与验收反馈；课程 HKGAI、多任务多次复跑、未见数据集及独立岗位 4 复核仍待完成。
