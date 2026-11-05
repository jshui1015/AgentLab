# 动态任务图 v1

运行：`python -m src.cli.graph --task tasks/word_count.json`。仅使用HKGAI，读取现有.env，运行会消耗模型额度并调用Docker。

Supervisor返回可变长度subtasks数组（最多8项），字段为id、goal、capability、dependencies、acceptance_criteria。所需能力由注册表映射到Agent，不接受模型指定执行器或代码路径。运行前检查完整图，拒绝重复ID、缺失或重复依赖、自依赖、循环、未知能力和超预算计划。

调度器按依赖选择READY任务，逐个执行；依赖失败会取消下游，但独立分支仍继续。每个处理器只收到直接依赖的结果。状态事件、每项结果及整体耗时写入graph.json。最终Verifier必须汇聚所有节点，并同时通过规则验收；非法图在执行任何节点前拒绝。

Researcher当前只能分析给定文本，没有联网搜索；Coder执行完整原任务并生成产物；Verifier只读声明的输出。每个Coder子任务新建模型上下文。动态入口每节点执行一次，Coder内部最多6个动作可修复工具错误；暂未把原team入口的Verifier反馈返工迁移到任务图（需定义下游失效和重执行规则）。原team入口继续支持两轮返工。

此版本为顺序DAG调度，不提供并发、任意模型消息动作、主动委派、协商或每Agent沙箱。CLI通过受控直接依赖结果交接上下文，尚未接入MessageRouter事件；消息路由模块保持独立可用。验收条件供模型使用，硬性成功仍由既有注册验证器保证。

测试：`python -m unittest discover -s tests -p test_scheduler.py -v`，离线、不调用Docker或模型。
