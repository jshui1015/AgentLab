# 记忆开关量化测试集 memory-ab-v1

这是 AgentLab 岗位 3 的原创合成诊断集：**8 个训练样例、24 个测试样例、8 条人工整理的训练经验**。它测量记忆对按规则处理文本的正确性与效率的影响，不预设 on 比 off 好，也不是老师发布的 Mid_Test 或隐藏评测集。

## 数据内容

| 家族 | 训练／测试 | 测试边界 | 标准输出字段 |
| --- | --- | --- | --- |
| `word_frequency` 词频统计 | 2／6 | Unicode NFKC、casefold、组合重音、弯引号、数字、下划线、停用词、计数并列 | total_tokens、unique_tokens、frequencies、top3 |
| `sentiment` 按规则情感判断 | 2／6 | 一次性否定、连续否定、中性词、标点重置、but 转折、空句及词典外词 | scores、labels、distribution |
| `deduplication` 文本去重 | 2／6 | 相同词集合但不同顺序、重复词、Unicode 等价、空文档、规范 ID | canonical_ids、clusters、duplicate_count |
| `retrieval` 词项检索排序 | 2／6 | 查询去重、文档重复词、ID 并列、Unicode、零分文档、k=0 | ranked_ids、overlap_scores |

每家族含 1 个简单 control 和 5 个 boundary，共 **4 个对照项、20 个边界项**。情感任务使用明确的人工规则，不把它当作真实情感理解能力的自然语言基准；检索是确定性词项打分，不是语义检索。

- [test.jsonl](test.jsonl)：24 个测试题，包含 ID、家族、难点和原始输入。
- [contracts.json](contracts.json)：完整规则和输出格式，两组获得相同内容。
- [gold.json](gold.json)：独立评分用答案键，**不复制到 Agent 工作区**。
- [train.jsonl](train.jsonl)、[train_gold.json](train_gold.json)：独立的训练示例及参考输出。
- [seeds.json](seeds.json)：只指向训练 ID 的通用检查经验；不含测试输入、测试答案或观测到的真实模型失败。
- [manifest.json](manifest.json)：版本、来源、样例数量和各数据文件 SHA-256。

数据是公开诊断集，答案公开便于检查；“不泄漏答案”指运行器只向 Agent 提供当前 `input.txt` 和 `contract.md`，不提供 gold、参考实现或训练文件。训练与测试输入不重复。记忆经验属于人工整理的 warm-start 条件，不能将其称为模型自行学会的经验。

## 从仓库根目录开始

先做离线检查，不调用 API：

```bash
python3.13 scripts/build_memory_benchmark.py --check
python3.13 scripts/run_memory_benchmark.py --validate

# 默认只是展示配对安排及最大请求／token 上限
python3.13 scripts/run_memory_benchmark.py --max-cases 4 --repeats 3

# 导出适配现有 CLI/Graph 的任务文件和输入，不包含答案键
python3.13 scripts/run_memory_benchmark.py --export-tasks --max-cases 24
```

导出的任务位于忽略的 `tasks/generated/memory-ab/<id>/`。手动逐个运行可以检查任务是否可执行；**正式 on/off 比较使用下面的批跑器**，它负责给两组提供一致的初始记忆快照和独立副本。

真实测试使用本地 `.env` 的 `NLP_TEST_*` 配置，不在命令行传密钥。只有加 `--execute` 才调用 API，且必须给出能覆盖计划的 `--max-http-calls`。无需修改普通聊天配置。

```bash
# 快速检查：每家族1题、每题1次、两组，共8个运行，最多96次HTTP请求
python3.13 scripts/run_memory_benchmark.py --execute \
  --max-cases 4 --repeats 1 --max-http-calls 96

# 正式诊断建议：24题×3次×on/off，共144个运行，最多1728次HTTP请求
python3.13 scripts/run_memory_benchmark.py --execute \
  --max-cases 24 --repeats 3 --max-http-calls 1728

# 单个家族：6题×3次×两组，最多432次HTTP请求
python3.13 scripts/run_memory_benchmark.py --execute \
  --family sentiment --max-cases 6 --repeats 3 --max-http-calls 432
```

`--max-http-calls` 是预先核对的**最坏情况上限**，不是需要用满的配额。每次运行默认最多 12 个 HTTP 请求、每次 2048 个输出 token，底层重试也计入；全量计划输出 token 上限为 3,538,944。先看默认计划，再按时间和额度选子集。数据初次交付只做离线验证；后续经用户要求已完成 **24题×1次×双组** 的 DeepSeek 首轮，450 次 HTTP（上限576），详见 [真实结果和图表](../../../docs/evidence/memory-ab-real-20261118/README.md)。尚未执行上面的24题×3次计划。

## 公平对照条件

1. 固定数据版本、模型、温度 0.2、团队（Supervisor/Coder/Verifier）、单线程、返工上限 1、请求和输出 token 预算。使用内置 `src.memory`；若环境配置了其他 provider，先停止并报错，避免绕过快照隔离。
2. 同一个 case/repeat 的两组接收完全相同的输入与规则。记忆开启是唯一有意改变的实验条件；记录实际规划，允许记忆影响规划，但图的执行预算相同。
3. 一个训练经验库先冻结并记录 SHA-256；**每一题、每一次、每一组都使用独立副本**。测试时产生的新经验不流入下一题，也不流入另一个重复轮次，避免测试答案污染。
4. 固定调度 seed 只影响题目顺序；同题 on/off 相邻，先后顺序交替。API 不接收随机 seed，也没有声称响应完全可复现。
5. Agent 只获得当前输入与规则、自己的私有记忆；工具仅读写当前任务文件。由宿主评分器在运行后读取答案键，模型 Verifier 不能看到它。
6. 保存所有失败和等待状态；不自动重跑到通过，不自动批准人工请求。输出目录必须是新目录，避免重复消耗 API 或覆盖证据。

当前实验测量 **冻结训练经验的迁移价值**，没有测试持续进化。以后若测试先训练再评估，应另立版本、只用训练轨迹生成记忆，并继续隔离测试任务。

## 量化指标和解读

| 指标 | 计算方法 | 用途 |
| --- | --- | --- |
| 客观完全正确率 `objective_exact_rate` | 与答案键严格相同的终态结果数／终态与启动错误总数 | 主要质量指标；不是模型自评 |
| 平均字段正确率 `mean_field_score` | 每题完全正确的顶层字段数／输出与答案顶层字段并集大小，再按题平均 | 部分正确程度；不是 token 级准确率 |
| Graph 成功率 `graph_success_rate` | Graph 标为 SUCCEEDED 的次数／同一分母 | 与客观正确率并列查看 |
| 错误放行 `false_accepts` | Graph 成功但客观答案不正确的次数 | 检查独立模型验收是否可靠 |
| 配对增益 | 同题同轮 on 完全正确率减 off，乘 100，单位百分点 | 同时给出 on 赢／off 赢／平局及完整配对数 |
| 效率 | 平均返工、执行次数、子任务完成率、活跃秒数及标准差；另列正确结果平均耗时 | 避免把快速失败理解为效率提升 |
| 请求与 token | 实际 HTTP 请求与服务报告的输入／输出 token | 包含失败请求和重试；服务未返回的 usage 无法补算 |
| 记忆过程 | 命中、同家族训练经验命中、写回、错误及 off 无读写检查 | 命中不等于有效使用，也不等于质量提升 |

JSON 必须为单个对象：禁止代码围栏、重复键、NaN、额外字段；整数不能被布尔值或字符串冒充。对象键顺序不计分，数组顺序按合同检查。失败／启动错误保留并计入终态分母；等待审批／人工及 UNKNOWN 单列，暂不放入终态成功率分母。只在两组均终结时计算配对差，并报告未完成配对数。不同组等待比例不同会影响解读，不能只展示成功结果。

按 family 和 control/boundary 分组报告，检查收益是否只来自某一类，也检查负迁移。单次结果或这套小型公开数据不能证明普遍改进；3 次重复仍主要提供描述性比较，当前脚本不输出显著性检验或因果结论。

## 产物

每次实验保存到忽略的 `runs/memory-benchmark/<id>/`：

- `config.json`：代码提交、工作区是否有未提交变更、模型、数据 manifest、完整配对计划、初始快照哈希。正式对比应使用已提交且干净的同一版本。
- `records.json`：每次运行 ID、实际输出、客观评分、请求统计、脱敏记忆轨迹、失败类别。
- `summary.json`：两组总表、配对输赢与差值、按家族／难度分组。
- `results.csv`：每个 case/repeat/mode 一行，可导入 Excel 作图。
- `progress.json`：开始调用前保存状态，并在分配 run_id 时更新；中断后用于人工核查。
- `initial.sqlite` 与独立的 `memory-*.sqlite`：可复核初始条件和写入隔离。

每次运行结束即保存 records 和 summary；CSV 在整批完成后写入。中断不自动续跑，保留已有记录和 in-flight run_id。已有 run_id 可在 Gradio 的“查看记忆过程”中查询。API key、tracking ID、授权头均不进入上述结果。

本版本通过 12 项新增测试与完整回归；原始验证记录见 [数据集验收](../../../docs/evidence/role3-memory-benchmark-validation.json)。离线测试中使用参考算法的模拟响应只验证链路，不能当作真实模型得分或记忆提升证据。
