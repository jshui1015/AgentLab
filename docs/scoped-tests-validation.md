# 常规测试审批与独立评分

## 审批

仅测试入口、无可写交付输出、实际 DockerRunner 的只读快照可启用受限测试策略。新增 sqlite3 的常用接口与 Flask 测试客户端所需导入，不会使普通脚本直接免审。

运行时限制 SQLite 连接为 :memory: 或容器 /tmp 下路径；拒绝 SQLite URI 和扩展加载。环境访问需要字面量 DATABASE、DATABASE_PATH、TESTING 或以 _DB 结尾的应用配置键。数据库环境值也必须是 :memory: 或 /tmp 路径。PYTHONPATH、动态键、整个环境对象传递仍需审查。

源码只读、禁网、资源限制与快照摘要绑定保持生效。新增包从镜像安装目录加载，不执行 site hooks 或 .pth。Shell、任意进程、网络访问等仍不获自动授权；不符合规则的测试继续审批。运行时检查失败会返回明确错误，而非扩大授权。

## 独立验证

Graph 报告、CLI 运行结果和 Execution details 摘要分别记录 workflow_status 与 artifact_validation。没有独立检查时是 UNVERIFIED，不把流程成功当成客观产物正确。既有固定 CLI、HTTP 和仪表盘检查及声明的浏览器计划保留原有最终验收否决权。

固定 CLI 评分扩展了 Unicode 清理、单值及小数统计边界，记录 scoring_version、通过数和总数。浏览器计划新增输入值与本地 URL 路径断言，结合图表变化及精确文本断言，验证真实交互。模型制定的浏览器计划仍属于配置检查，不等同于教师固定答案；报告明确只覆盖已配置检查。

## 验证与边界

真实禁网 Docker 正例：临时 SQLite + 受限环境变量 + Flask test_client 无审批执行。反例：越界数据库和 URI 被拒绝；危险环境变量及 SQLite 扩展仍触发审查。真实 Chromium 正反例：日期值、图表数值与变化断言通过；静态错误图表失败。

全量报告：evidence/scoped-tests-validation-regression.json。本次未声称重跑所有真实 DeepSeek Mid_Test，也未为任意应用自动生成完备的外部答案。

最终验证：全量 654 项中 641 项通过、12 项平台跳过、1 项摘要显示兼容问题；修复显示后，18 项相关 UI、评分和真实 Docker/Chromium 检查全部通过。保留原全量报告，最终汇总见 evidence/scoped-tests-validation-summary.json。
