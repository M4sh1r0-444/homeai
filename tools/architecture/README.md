# T02 图源验证

隔离文档工具，不属于产品运行依赖。`npm ci` 后运行 `node verify.mjs`；使用已安装的Chrome与固定Mermaid版本解析和渲染 `docs/diagrams/T02-*.mmd`。解析失败退出非零，SVG交付到 `docs/diagrams/rendered/`，截图和结果到 `docs/test-reports/evidence/`。临时Vite仅监听127.0.0.1:5180，退出时关闭；不连接数据库。
