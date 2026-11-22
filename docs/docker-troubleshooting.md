# Docker 环境故障处理

先打开 Docker Desktop，等待 Linux 引擎就绪。在运行 AgentLab 的同一终端检查：

```powershell
docker info
docker image inspect python:3.13-slim --format '{{.Id}}'
```

仅在提示 No such image 时执行 docker pull python:3.13-slim。依赖镜像由受控构建流程创建，不把构建镜像缺失与引擎离线混为一谈。

新的错误分类：docker_cli_missing（安装或 PATH）、docker_engine_unavailable（引擎未启动或连接失败）、docker_access_denied（权限）、docker_image_missing（镜像缺失）、docker_inspect_timeout（检查超时）、docker_image_id_invalid（返回值不是完整 sha256）。错误保留截断及凭据脱敏的 Docker 原始原因和处理提示。

环境准备失败时，任务错误和执行 Trace 会记录具体原因，不再统一显示无法解析镜像 ID。缓存镜像检查遇到引擎离线或权限问题不会继续盲目构建。执行容器仍禁网、只读根目录，审批绑定仍使用完整不可变镜像 ID。

修好环境后重新提交已终态 FAILED 的任务；不要期待 resume 自动重跑终态。更新代码后重启 Gradio。当前机器已读到 Linux 引擎与基础镜像，不能据此声称原预约任务已经通过。
