# Gradio interface

> 文档核对：2026-11-18。界面共享 application；支持普通聊天、角色导入与持久群聊、输入上传、人工请求、实时活动和工作区预览。不要仅凭应用层测试宣称浏览器交互已验收。
> 导航：[文档索引](README.md) · [当前架构](architecture.md) · [自定义团队](custom-teams.md) · [模型切换](llm-providers.md)。

From the repository root:

```bash
python -m pip install -r requirements-ui.txt
python -m src.ui.gradio_app
```

Open the local address printed at startup. The default is `http://127.0.0.1:7860`. Set `GRADIO_SERVER_PORT` to use another port. The service binds to localhost. Configure HKGAI or DeepSeek via LLM_PROVIDER, and Docker, using the [README](../README.md). See [custom teams](custom-teams.md) for roster import and team-size limits.

## 本机使用与分享

- 在 Mac 上双击项目根目录的 **AgentLab.app**。首次打开时按提示安装依赖。左侧 **Environment** 会检查 Python、Gradio、模型配置、Docker 和镜像。检查不会调用模型，配置状态也不能证明密钥可用。镜像缺失时可点击 **Download missing images**。
- 打开 **Recent chats** 中的历史任务，无需重新配置模型密钥。右侧 **Team & replay** 按实际执行记录展示角色、节点、尝试次数、依赖和可用的模型用量。时间轴可播放、暂停、单步查看和拖动定位。播放按事件逐条前进，时间戳表示原始耗时，不会重新执行任务。
- **Run report** 可下载离线 HTML 报告，包含执行和验收状态、角色与事件，不包含原始对话或文件内容。**Verified ZIP** 仅在验收通过且文件能与保存的版本核对时提供，内含报告和最终输出。旧记录证据不足时可在工作区逐个复核文件。分享前请检查内容。
- **Workspace** 中可打开已验收的输出文件夹，或在 Finder 和 Windows 资源管理器中定位所选文件。**Applications** 按任务版本列出保存过的部署，选择后检查当前状态。启动、停止、重启只作用于所选版本。网页地址仅供运行 AgentLab 的这台电脑访问。
- **Execution details** 区分工作流与交付验收。实际等待时间合并重叠的审批、问答和暂停区间，单项请求等待之和另列，不含普通暂停。

## 历史报告与多 Agent 对话导出

在页面顶部展开 **Test reports**，按集合或验收状态筛选，也可以输入题名、运行 ID 或归档文件名。选择一条记录即可预览，点击 **Download report** 下载离线 HTML。**Refresh reports** 会重新扫描项目。报告覆盖 FinalTest、Mid_Test、其他评估文档以及本机已结束的任务。

- **Verified** 表示有通过交付验收的记录。**Execution only** 表示工作流已执行完成，但没有交付验收通过的记录。
- **Missing** 表示该题没有归档报告，结果未知。**Reference** 表示汇总资料，具体结论见正文。

在运行 AgentLab 的电脑上，从 **Recent chats** 选中普通聊天或团队群聊，展开聊天区下方的 **Export conversation**，点击 **Prepare export**，再点击 **Download conversation ZIP**。解压后用浏览器打开 `conversation.html`，或读取结构化的 `conversation.json`。

导出包含本机已保存的消息、任务回执、关联运行的审批和澄清问答。默认勾选 **Include agent coordination and reviews**，会加入各轮任务分派、接单或拒绝、求助与回复、返工及审核反馈。取消勾选后重新生成即可省略这部分。任务仍在运行时，导出仅包含当时已保存的记录。关联记录不可读时会有提示。单独的归档报告无法还原原始对话。

导出会遮盖常见凭据，排除私聊、无关定向消息、系统提示、工具原始载荷和附件文件。正文仍可能包含个人或业务信息，请在分享前检查两个文件。浏览和导出无需调用模型。

## Chat, tasks, and workspace

- Start a new chat or select an earlier chat in the scrollable **Recent chats** list. Deleting a chat removes its conversation history. Its task runs and deliverables are retained.
- Write a task in plain language. The status above the conversation and the **Live activity** panel show runtime progress.
- Use **Pending requests** to answer a clarification or approve or reject an action. Rejection reasons are optional. A submitted decision resumes execution when the checkpoint permits it.
- Open an accepted file from the response or from **Workspace**. The workspace distinguishes inputs, drafts, approval snapshots, and verified files. Preview is limited to files associated with the current run.

## Memory Lab

Expand **Memory Lab** to run an isolated memory-on/off comparison. Choose **Offline Script** to use scripted model responses or **DeepSeek Test** to use the local test profile. Saved comparisons can be replayed using **Load Saved Comparison (No API Calls)**. Natural-language Graph tasks use memory by default. Regular questions continue to use conversation context.

## Attach an input file

Select **Upload files** beneath the message box. Attach up to eight UTF-8 `.txt` or `.md` files, each at most 1 MiB and together at most 4 MiB. Remove unwanted files before sending. File names must be unique within the message.

For a sales file, try: “Summarize sales by category and save report.md.” The task uses a frozen input copy, including after resume. Open **Workspace** to inspect the input and the verified report.

## Verification

Run `python -m unittest tests.test_ui_workspace tests.test_uploads -v` for workspace and upload checks. Browser interaction and real HKGAI runs can be verified separately.


## Role Initialization

Select **New chat**, then choose **Default roles** or **Custom roles** in
**Role Initialization**. With custom roles, choose **Saved settings** and select
**Start chat with settings**, or upload a role Markdown or team JSON file and
select **Import roles and start chat**. A new team chat starts with its own
message history and linked runs. Open earlier custom-role conversations from
**Recent chats**, alongside conversations with the default roles.

Describe a follow-up in the team chat. AgentLab identifies the intent from
your current message and matches it locally to a previously verified delivery.
If several deliveries could match, include the project or filename in the task. The task panel handles question
responses, approvals and results. Choose **New chat** or a saved personal chat
to switch back to the default team.
