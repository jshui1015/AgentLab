# 运行可靠性优化与验收（2026-12-04）

本轮修改位于 `runtime-reliability`，基于冻结提交 `5ecd262`。不改写历史失败运行，不取消审批，也不自动增加返工预算。

## 已实现

1. **逐项缺陷闭环**：检查点及 graph.json 保存 defect_ledger；每项有稳定 ID、复现命令、预期/实际、文件、首次与最近失败轮次、失败历史、文件所有者及返工轮次。状态为 OPEN、AWAITING_RETEST、UNVERIFIED、RESOLVED。运行时没有成功测试证据就不能将执行类缺陷标为解决；原报告指明 test_*.py 时，其他测试的通过不能替代它。所有缺陷归属和下游失效仍由调度器控制。
2. **最终交付包完整性**：最终独立审核前检查 Python 语法、明确可识别的本地导入、模板继承/包含、静态资源引用；发布时对真正要交付的文件集合再次检查。缺陷指向引用缺失文件的生产者。动态路径、动态导入及第三方包是否可用仍需实际容器测试，静态分析不声称覆盖它们。
3. **外部行为验收**：新增通用、声明式本机 HTTP 检查器，不执行模型生成的断言代码。正式运行模块保存固定 workshop_standard_http 规则，覆盖注册、重复拒绝、两个候补的先后顺序、取消、递补和跨进程重启持久化。任务 JSON 的 behavior_check 可显式设为 workshop_standard_http；最终 QA 调用禁网 Docker 检查，失败会推翻模型通过结论。该 profile 绑定参考注册应用的路由与模拟数据，不会自动套用到任意网站。其他应用应新增固定规则或使用原有独立测试。
4. **部署声明**：Graph 计划可输出 deployment 对象。运行时校验 framework、entry、port、health_path、data_directory；入口必须是已声明交付文件，框架限受支持适配器，健康检查不可外跳，数据路径限 /data。元数据与部署记录保存配置。未声明的旧运行保留兼容识别；Web 任务不再因短流程绕过部署规划。数据目录通过 AGENTLAB_DATA_DIR 暴露，应用需实际使用该变量。
5. **自然语言控制**：常用表达仍走快速路径；其他与应用生命周期有关的表达调用配置模型输出严格 JSON。模型只能选择动作和 current/ambiguous，不能指定命令、URL 或运行 ID；有歧义就询问，不执行。需求澄清及功能开发请求保留正常路由。群聊重复消息仍不会重复执行控制动作。
6. **统一回归**：scripts/check_reliability.py 提供 Docker 预检、core/all 两套入口和 JSON 报告。完整回归缺 Docker 时报告 BLOCKED 并退出，不把未运行项算成功。修复 Windows 换行导致的基准哈希和上传字节断言；受宿主权限限制的符号链接/Unix 模式变更检查明确列为跳过，不能当作安全验证已完成。

## 配置示例

Graph 规划顶层（不是任意 shell 命令）：

```json
{"deployment":{"framework":"python_http","entry":"app.py","port":8093,"health_path":"/health","data_directory":"/data"},"subtasks":["此处为原有合法节点对象"]}
```

上例只展示部署字段；subtasks 仍须使用完整、合法的节点结构。

```powershell
python scripts/check_reliability.py --suite core
python scripts/check_reliability.py --suite all
```

## 验收证据

- 完整回归：612 项，600 通过、12 项平台能力跳过、0 失败/错误，见 evidence/reliability-full.json。后续新增边界检查的核心回归为 58 项全部通过，见 evidence/reliability-core.json。
- 固定外部检查：13/13，在禁网 Docker 中从最终包启动并重启进程，见 evidence/reliability-workshop-docker.json。
- 真实浏览器：独立测试容器中填写会员表单、注册并确认 2/4→3/4，取消后恢复 2/4，见 evidence/reliability-browser.json。当前这是已执行的浏览器验收案例，不是所有交互界面的通用自动浏览器适配器。
- 真实 DeepSeek：三个非固定控制表达正确识别，见 evidence/reliability-control-deepseek.json。
- 真实自然语言任务：f3c931759f194c079e33cb1a22e8ed50 验收成功并自动启动；第二次 21864d2cebf24924b24b39576992c312 通过模型规划产生显式部署配置，独立 QA 后自动部署，/health 返回 200 和 status=ok。见 evidence/reliability-natural-language-result.json 与 evidence/reliability-declared-deployment-real.json。原始会话证据保留了审批暂停，中间的受限 QA 由编码助手逐份核对后批准，不能称为零人工介入。

不能据此承诺任意未来任务不再失败；固定业务 profile 需要匹配接口，动态依赖仍依赖执行验收，平台能力跳过项还需在支持相应能力的环境补跑。

后续新增的授权复用、CLI/浏览器可复跑验收及升级回退见 [运行优化说明](runtime-optimization.md)；以上数字为原阶段记录，最新回归以新报告为准。
