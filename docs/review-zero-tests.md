# 常规测试审批与零测试验收修复（2026-12-05）

本次根据真实软件组运行 6646dd8c410949d29391a572120c802f 和 e977d2612702489eb45f86f489e4dc05 中的五次审批完善通用受限测试规则，未修改业务交付源码。

## 审批规则

只读源码、禁网 Docker、无交付输出写入的测试入口继续使用运行时审计。新增 contextmanager、mkdtemp、Flask render_template_string、字面量应用环境键的 pop 恢复，以及明确 test_client 对象的 __exit__ 清理。HOST/PORT 可读取，不能借此写入任意环境变量。

importlib.reload 仅支持静态导入的快照本地模块，且运行时再次检查模块文件位于 /workspace；重载标准库仍需审批。数据库仍限 :memory: 或 /tmp，扩展和越界操作仍被拒绝。新规则不意味着任意 pytest 插件或动态加载可以自动执行。

## 零测试防护

1. 直接执行仅声明 test_* 函数、没有已知运行器的入口，反馈要求正确执行测试。
2. unittest.loadTestsFromModule 加载仅包含 pytest 风格函数的本地模块时，返回 REVISE_TEST；必须改用匹配的框架或重写测试再执行。
3. 受限测试运行器拒绝 TextTestRunner 运行空套件，返回 ZERO_TESTS_COLLECTED。测试导入后没有收集到用例不算通过。

这是对已知静态模式及标准 unittest 运行器的保护，不是对任意自定义测试框架的覆盖证明。

## 真实验证

- 原 Task2 的开发脚本通过真实 ToolExecutor 重放：18 项通过、0 条审批。
- 原 Task2 的 QA 脚本重放：19 项通过，并复跑交付的 18 项；0 条审批。
- 新真实 DeepSeek Flash 运行：9d64c1f4fd0e4b5d844e9aff46105883。模型收到夹具错误后改写测试，实际执行 2 项通过，未审批、未修改业务源码。
- 错误使用 unittest 加载 pytest、空套件、重载标准库均有反例覆盖。

证据：evidence/review-zero-real-snapshot-replay.json、evidence/review-zero-real-deepseek.json、evidence/review-zero-regression.json。未声称本次重新生成并跑完全部 Mid_Test；真实旧快照重放和新的真实模型短链分别记录。

直接零测试真实 API 复测：785ea63b0b2c4a7cbf0c2805318c9247。错误 loadTestsFromModule 先被 REVISE_TEST 拦下，DeepSeek 改写为有效 unittest，实际执行 2 项通过，未审批、业务源码未改。证据：evidence/review-zero-real-deepseek-zero-case.json。

全量回归：657 项，644 通过、13 跳过，0 失败、0 错误；耗时 323.63 秒。受限 Docker 正反例另有显式启用的专项执行记录。
