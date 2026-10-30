# 个人界面偏好接口（2026-10-26）

前缀 `/api/gallery`。这是普通登录用户可用的个人界面设置，与 `/me/upload-preferences` 的上传默认值分开保存、分别计版本；无需管理员权限，不修改站点品牌语言、站点时区或其他账号。沿用现有登录会话与写请求 CSRF 规则。

- `GET /me/interface-preferences` → `{version:number,values:{locale:"zh-CN"|"zh-TW"|"en",theme:"light"|"dark"}}`。未保存过的账号返回 `version:0`、`values:{locale:"zh-CN",theme:"light"}`。
- `PATCH /me/interface-preferences` 收完整对象 `{version,values:{locale,theme}}`，成功回同一 GET 形状。仅接受上述枚举值和整数版本；服务器用版本阻止过期标签页覆盖。首次保存须带版本 0，随后每次成功保存版本递增。
- 访客无此服务端偏好接口，GET/PATCH 均返回 401。前端可将访客选择保存在浏览器本地；登录、切换账号和重新登录后须读取当前账号的 GET 响应，不沿用上一个账号或访客的值。登出后可恢复访客本地选择。服务端保存失败时须显示错误，不宣称已持久化。

接口错误沿用 `{error:string}`，本接口的受控错误另附稳定 `errorCode`，供三语言资源映射：`INTERFACE_PREFERENCES_INVALID_PAYLOAD`（400，要求完整版本和值）、`INTERFACE_PREFERENCES_INVALID_LOCALE`（400）、`INTERFACE_PREFERENCES_INVALID_THEME`（400）、`INTERFACE_PREFERENCES_VERSION_CONFLICT`（409）。其余既有 API 错误仍可按 HTTP 状态及固定错误处理，不翻译用户自定义内容。此接口返回值是用户选择，不负责翻译前端文案；前端用可维护翻译资源处理固定 UI 文案、确认、辅助标签和日期数字格式，不能全 DOM 替换。
