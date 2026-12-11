# 接口与适配器说明

版本：v1.1（与当前代码一致）

## 1. 通用约定

- 后端前缀：`/api`；鲨鱼和外部平台接入同时提供 `/api/v1` 别名。
- 请求与响应默认使用 `application/json; charset=utf-8`。
- 时间格式建议：`YYYY-MM-DD HH:mm:ss`。
- 后台接口使用登录令牌：`Authorization: Bearer <access_token>`。
- 数据推送使用各自独立的访问令牌，不与登录令牌混用。
- 所有原始报文均保存在 `source_items.raw_payload`，扩展字段不会覆盖内部业务规则。

## 2. 登录与账号

### 2.1 登录

`POST /api/auth/login`

```json
{
  "username": "系统分配账号",
  "password": "账号密码"
}
```

成功返回 `access_token`、有效期和用户角色。密码错误统一返回“账号或密码错误”，不暴露账号是否存在。会话有效期为 12 小时。

### 2.2 当前账号与退出

- `GET /api/auth/me`：读取当前登录账号；
- `POST /api/auth/logout`：注销当前会话；
- `POST /api/auth/change-password`：修改密码，参数为 `old_password`、`new_password`。

新密码至少 10 位且同时包含字母和数字。修改后其他会话失效，并返回新的访问令牌。

### 2.3 角色

- `superadmin`：全部功能、账号、标签、风险规则及日志管理；
- `operator`：查看、检索、处理舆情、生成建议、归档、报告和修改本人密码，不可管理账号、风险规则、业务标签及平台开关。

后台不再信任前端提交的角色请求头，权限以服务端会话为准。

## 3. 鲨鱼阅读推送

### 3.1 地址

- `POST /api/ingest/shark`
- `POST /api/v1/ingest/shark`

### 3.2 请求头

```text
Authorization: Bearer <SHARK_ACCESS_TOKEN>
Content-Type: application/json
```

令牌由本系统生成并提供给鲨鱼阅读开发方，不写入前端、代码仓库或交付文档。

### 3.3 推荐外层结构

```json
{
  "event_id": "shark-event-unique-id",
  "event_type": "create",
  "occurred_at": "2026-12-09 16:00:00",
  "payload": {
    "unique_id": "shark-content-unique-id",
    "content_type": "post",
    "title": "可选标题",
    "content": "帖子或评论正文",
    "url": "可选原文链接",
    "author_id": "外部用户ID",
    "nickname": "可选昵称",
    "user_level": "可选用户等级",
    "note": "可选用户备注",
    "publish_time": "2026-12-09 16:00:00"
  }
}
```

也兼容直接将业务字段放在请求最外层。`unique_id` 与 `source_unique_id` 均可作为内容唯一标识。

### 3.4 字段规则

| 字段 | 必填 | 说明 |
|---|---|---|
| `event_id` | 建议 | 事件唯一 ID；重复事件直接返回 `duplicate`，不重复判别 |
| `event_type` | 否 | `create`、`update`、`delete`，兼容“删除” |
| `unique_id` | 是 | 帖子或评论的外部唯一标识 |
| `content` | 是 | 正文；更新时仍保留原始报文 |
| `content_type` | 否 | `post`、`comment`、`repost` |
| `author_id` | 否 | 用于重点关注和历史舆情回溯 |
| `publish_time` | 否 | 来源发布时间；接收时间由本系统记录 |
| `user_info` | 否 | 扩展作者信息，原样保留 |

### 3.5 处理流程

1. 验证独立推送令牌；
2. 按 `event_id + shark` 做事件幂等；
3. 保存或更新来源内容、作者和原始 JSON；
4. 匹配已启用方案，方案内全部关键词同时命中才算交集命中；
5. 一条来源内容只调用一次ECHO 舆情研判模型，命中多个方案时记录命中数量并保留首个方案归属；
6. ECHO 舆情研判模型判断是否舆情及等级，保存模型预处理策略版本和风险配置版本；
7. 舆情进入列表，并按方案配置生成站内信；
8. 只有人工点击“生成处理策略”时才另行生成 2–3 条建议。

重复推送不会重新计算模型，也不会覆盖人工处理结果。更新报文保存新原始内容但不自动重算历史舆情；删除报文将已有记录转为“已忽略”并保留历史。

### 3.6 响应示例

```json
{
  "code": 0,
  "message": "accepted",
  "event_id": "shark-event-unique-id",
  "source_item_id": 1001,
  "matched_count": 1,
  "sentiments": [
    {
      "sentiment_id": 2001,
      "is_sentiment": true,
      "risk_level": "严重负面",
      "status": "待处理",
      "advices": []
    }
  ]
}
```

`matched_count` 表示命中的方案数量，不是模型建议数量。未命中时返回空 `sentiments`，不表示推送失败。

## 4. 外部平台适配器

### 4.1 当前边界

本期不主动调用外部平台真实接口，只保留统一接收入口、字段兼容和原始 JSON 存储。平台开关默认关闭且不可操作。设置 `GRAVITY_ADAPTER_ENABLED=true` 并完成真实适配后，才允许启用对应平台。

### 4.2 接收入口

- `POST /api/ingest/gravity`
- `POST /api/v1/ingest/gravity`

使用独立的 `GRAVITY_ACCESS_TOKEN`。该接口是适配器内部写入端点，不是无鉴权的公网采集入口。

### 4.3 业务规则

- 外部平台是聚合数据平台，返回的信息统一纳入舆情展示与处置；
- 外部平台启用后的信息统一进入列表和处置流程；
- 所有启用来源的信息直接进入统一列表；
- 保留 `platform`、`platform_name`、`feature`、`user_info`、`origin` 等扩展字段；
- 人工点击后才调用ECHO 舆情研判模型生成文本建议。

## 5. 方案、舆情与处置

- `GET/POST /api/schemes`：方案列表和创建；
- `PUT/DELETE /api/schemes/{id}`：修改和删除；已有历史的方案只能停用；
- `GET /api/sentiments`：支持关键词、风险、状态、方案、来源、标签和时间筛选；
- `GET /api/sentiments/export`：按同样条件导出 UTF-8 CSV；
- `GET /api/sentiments/{id}`：详情；
- `POST /api/sentiments/{id}/advice`：手动生成建议；传 `force:true` 可重新生成；
- `POST /api/sentiments/{id}/risk`：人工复核风险等级；
- `POST /api/sentiments/{id}/status`：状态变更；归档必须传有效 `tag_ids`，误报必须传 `confirm:true`；
- `PUT /api/authors/{id}/focus`：重点关注；
- `GET /api/authors/{id}/sentiments`：作者历史舆情。

## 6. 站内信、看板和报告

- `GET /api/notifications`：站内信及未读数；
- `POST /api/notifications/{id}/read`：单条已读；
- `POST /api/notifications/read-all`：全部已读；
- `GET /api/dashboard?range=24h|7d|30d`：真实统计、趋势、热词和模型状态，也支持 `start`、`end`、`scheme_id`；
- `GET/POST /api/reports`：报告列表和创建；
- `GET /api/reports/{id}`：按窗口与方案在线预览；
- `GET /api/reports/{id}/download`：下载相同统计范围的 Word 报告。

后台每 5 分钟检查一次周期报告。固定时间窗口只生成一次；滚动窗口按每天、每周、每月生成。`不生成` 不创建周期任务。

## 7. 模型异常

ECHO 舆情研判模型真实接口配置存在时，接口超时、HTTP 错误、无效 JSON、未知风险等级或建议数量不符合要求都会返回 502，并记录失败调用。系统不会把模拟结果冒充真实结果。鲨鱼推送失败可沿用原 `event_id` 重试；建议生成失败可稍后重新点击。
