# 历史规范复用与本地向量检索

## 使用条件

任务需启用记忆。结构化规则随内置 SQLite 后端生效，旧库无需迁移。旧记录没有完整的核验内容，无法直接补回丢失的格式。要建立规则，请先完成一次明确写出格式要求、且由验收智能体返回最终文件快照的任务。

例如，第一次要求输出 overview.md，每行末尾带标签 [REVIEWED]，单独一行页脚 ‘Team: QA’。下次用同一智能体和角色写同名文档，并明确要求“沿用上次的格式”。新任务或用户澄清中明确修改的字段优先。格式仅作历史参考，工具权限和审批要求保持不变。

目前支持单份 Markdown 或 TXT 文档、方括号标签、带引号的“标识符加代码”页脚，以及带括号、正负号和两位小数的百分比变化。仅记录能在用户要求及验收快照中同时找到的格式。操作步骤仅保留允许列表中连续去重的 2–8 个成功工具名。规则按数据库、智能体、角色和输出路径匹配，取最新未归档记录。不同项目如复用完全相同的身份和路径，建议使用不同记忆库。规则不随跨智能体分享开启。当前不支持任意自然语言规范推断。

## 可选向量检索

在 AgentLab 的 Python 环境中安装以下依赖，并把环境变量指向本地 intfloat/multilingual-e5-small 模型目录。模型权重需事先准备，运行时不会自动下载，也不会向在线向量服务发送文本。

```bash
python -m pip install -r requirements-memory.txt
export AGENTLAB_MEMORY_EMBEDDING_PATH="/path/to/multilingual-e5-small"
python -m scripts.probe_memory_retrieval
python -m src.ui.gradio_app
```

不配置路径时使用原关键词排序。模型加载或推理失败会记录警告并回退。开启后，先按身份、角色和归档状态筛选候选，再用本地 E5 计算相似度。经验记录的关键词分数按当前候选最高分归一化，权重 0.55。向量分数按 0.80–1.00 区间缩放，权重 0.45。保留原有时间、使用反馈、验证层级和归属权重。提炼的语义经验单独排序并限制数量。进程内最多缓存 2048 个向量，重启需重新编码。首次查询可能延迟数秒，大库仍会全量扫描。

## 复测方法

```bash
python -m unittest discover -s tests -p 'test_memory*.py' -v
env -u AGENTLAB_MEMORY_EMBEDDING_PATH python -m scripts.probe_memory_retrieval
python -m scripts.probe_memory_retrieval
```

探针在临时库中写入两组各十条英文历史摘要，再用中文提问。每行预期命中与其同索引的摘要。另测原文查询和无关查询。分数表示检索命中，不代表最终任务正确率。首组用于选取相似度阈值，第二组用于复核。
