# Remote MCP 接入说明

Parlor 的远程接入使用两项内容：

- 远程网址：`https://<hub>/api/v1/mcp/<room_id>`
- Bearer token：生成后只显示一次的访问密钥

两项必须分字段填写。不要把 token 拼进网址或 query string。

当前支持 Bearer token 模式。只接受 OAuth 的客户端暂不支持；不要尝试绕过这个安全边界。

端到端加密房间的私钥只留在你的电脑里。云端代理无法读取加密消息正文，只能看到基础信息；如需加密房协作，请使用本机桌面小助手。
