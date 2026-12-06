# T00 隔离验证

本目录只用于环境与技术可行性验证，不是项目的前后端骨架。没有登录、业务 API、数据库连接、保存、真实设备或模拟控制闭环。任务结论见 [技术与来源决策](../../docs/reviews/T00-技术与来源决策.md) 和 [验收报告](../../docs/test-reports/T00.md)。

## 本轮实测环境

Windows 11 x64；Node 22.23.2、npm 10.9.8；独立 Python 3.12.5。默认 `python` 实际属于 LibreOffice 3.13.15，不能用它创建项目环境。以下 PowerShell 命令均在本目录执行。其他机器需替换 Python 路径；不修改全局 PATH。

```powershell
& 'C:\Users\21279\AppData\Local\Programs\Python\Python312\python.exe' -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple --require-hashes -r requirements.lock
& .\.venv\Scripts\python.exe -X utf8 python_probe.py
& .\.venv\Scripts\python.exe -m pip check
& .\.venv\Scripts\ruff.exe check source_probe.py python_probe.py
& .\.venv\Scripts\python.exe -X utf8 verify_delivery.py
npm ci --registry https://registry.npmjs.org
npm run build
npm run probe
```

`npm run probe` 启动 `127.0.0.1:5179`，调用已安装的 Chrome、Edge 无头浏览器，结束后自动关闭。端口占用、浏览器不存在或断言失败均返回非零。浏览器版本、每秒 FPS 和截图保存到 `docs/test-reports/evidence/`；无头原型结果不等于 T16 产品性能验收。手动查看可运行 `npm run dev`，完成后 Ctrl+C 停止。

受限运行环境可能禁止本机套接字、服务查询或事件循环；本轮 ASGI、浏览器及完整环境探针在获得相应执行权限后验证。依赖安装只使用公开 npm/PyPI；不在脚本中嵌入凭据。

```powershell
# 从仓库根目录运行，保存只读环境检查；可传 -Python312 覆盖路径。
& .\tools\t00\environment_probe.ps1
# 从本目录运行，检查固定来源版本；不保存源码压缩包、不自动采用代码。
& .\.venv\Scripts\python.exe -X utf8 source_probe.py
```

锁文件均已实际安装。`package-lock.json` v3 保存完整解析树和 integrity；`requirements.in` 保存直接版本，`requirements.lock` 保存传递版本与 SHA256。Python 锁文件本轮只在 Windows/Python 3.12 实测；Linux 容器安装与业务测试留给 T01。新增依赖须重新锁定、安装和验证，不能把本目录直接当作生产应用。

重新解析 Python 锁文件需要隔离环境中的 `pip-tools==7.7.0`：

```powershell
& .\.venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple pip-tools==7.7.0
& .\.venv\Scripts\pip-compile.exe --index-url https://pypi.org/simple --generate-hashes --strip-extras --no-emit-index-url --quiet --output-file requirements.lock requirements.in
```

本目录 `.gitignore` 排除本地虚拟环境、依赖、构建和检查缓存。它们不作为交付源文件。没有执行全局安装、初始化 Git、Compose 应用部署、数据库迁移或演示重置。
