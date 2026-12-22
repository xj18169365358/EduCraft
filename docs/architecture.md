# 系统架构

Windows 启动脚本准备 Python 虚拟环境和前端资源，启动仅监听回环地址的 FastAPI 服务。Vue 前端和 API 同源运行。SQLite 保存账号、来源、课标档案和各版教学设计，Alembic 在启动阶段运行增量迁移。

知识库以官方归档文件的 SHA-256 指纹标明版本，短引用保留物理页、印刷页或政策条款。FTS5 支持中文连续词，多词查询结合短词匹配；排序优先考虑条款主题和原文。定时检查记录文件变化，人工审核决定摘录状态及政策效力。

依据链与教案的每次保存形成版本。教案版本附带当时的课标关联和页码，当前来源检查发现变化时给出复核提示。并发提交使用版本号检查，旧版本不会覆盖新稿。

资料节选在独立进程中提取，具有文件类型、体积、包结构与运行时间限制。浏览器采用同源请求防护，API 鉴权与用户范围检查在服务端执行。Word 通过原生 OOXML 样式生成，PDF 通过本机中文字体排版并保留链接。

## HTTPS 教学工作区

普通教师仍可通过 `Start-EduCraft.cmd` 在回环地址启动。需要校内共享实例时，先在同一数据目录通过回环地址启动并建立管理员，然后停止服务。在部署机器上安装受客户端信任的 TLS 证书和私钥，为服务器配置明确域名，再启动单实例。

```powershell
.\.venv\Scripts\python.exe -m educraft.server --listen 0.0.0.0 --port 8443 --public-host educraft.school.example --tls-certificate C:\tls\educraft.pem --tls-key C:\tls\educraft-key.pem --data-dir C:\EduCraft-Data
```

远程浏览器用 `https://educraft.school.example:8443` 访问。服务在对外监听前要求数据库已有主账号，并根据允许的域名校验请求。HTTPS 登录使用 Secure、HttpOnly 与 SameSite 会话 Cookie。数据库使用同一台主机的本地磁盘，反向代理部署时如需转发 HTTP，请保持独立评估。校内访问范围由部署者通过网络访问控制设置。

## 构建 Windows 便携包

在 Windows x64 的 Python 3.13 开发环境中，可给发布脚本传入官方下载的嵌入式 ZIP 及其页面公布的 SHA-256。脚本校验文件、安装锁定的 Windows wheel、核对运行环境并生成带校验文件的便携 ZIP。Python 许可及依赖许可随包保存。[Python 3.13.15 官方发行页](https://www.python.org/downloads/release/python-31315/)

```powershell
.\.venv\Scripts\python.exe scripts\release.py v0.5.0 --embed-python C:\Downloads\python-3.13.15-embed-amd64.zip --runtime-sha256 d1f04d990aee1253d8569e8e5104e30fa9f5fa830899f14843448872d936a2cf
```
