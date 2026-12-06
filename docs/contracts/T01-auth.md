# T01 已实现接口范围

2026-12-06。补充[02](../02-接口与数据契约.md)第1、2节；不生成或冒充T03完整OpenAPI/WS schema。

| 方法/路径 | 已实现行为 |
|---|---|
| GET /api/health | 匿名，仅返回 ready；MySQL与迁移版本不就绪503 |
| POST /api/auth/login | 严格JSON username/password，未知字段与类型422，错误口令统一401，同源Origin，账号和来源各5次失败/60秒窗口，超额429含Retry-After |
| GET /api/auth/me | user/csrfToken/expiresAt，固定8小时不续期；无效/过期401并清cookie |
| POST /api/auth/logout | 会话、Origin、X-CSRF-Token校验，事务撤销会话，204并清cookie |

cookie=session，Path=/、HttpOnly、SameSite=Strict；本机HTTP Secure=false，HTTPS配置必须true，production强制HTTPS配置。服务端存token哈希，CSRF按会话HMAC派生；不向日志/URL/localStorage写token。

所有错误使用 `{error:{code,message,requestId,details:{fields:[]}}}`，requestId为服务端UUID，响应头X-Request-ID相同；不回显输入口令、SQL或堆栈。字段错误为path/message。未来已知业务路径经过认证后返回501 NOT_IMPLEMENTED；管理写先校验admin，因此成员POST /api/categories为403、管理员为501。该路径没有实际新增类别能力。无关路径404。

新增501是T01范围说明所需的最小契约补充，避免空接口返回成功；非预期服务错误统一500 INTERNAL_ERROR，只记录requestId，不回显内部错误。权限和正常业务报文保持02不变。未来WS及注销关闭连接、其余业务接口与完整schema留待T03/T04，尚未实现。
