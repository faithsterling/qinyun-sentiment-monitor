# 开发、测试与部署操作手册

## 1. 本地开发

后端依赖位于项目 `.venv`，前端依赖位于 `app/node_modules`。

### 启动后端

```bash
.venv/Scripts/python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

未配置ECHO 舆情研判模型真实接口环境变量时，本地开发使用明确标记的模拟模型；生产环境禁止这种配置。

本地首次初始化账号仅用于开发：

- 超级管理员：`admin` / `Admin@12345`
- 普通管理员：`operator` / `Operator@12345`

生产密码由 `.env` 独立配置，首次登录后必须修改，不能沿用上述开发密码。

### 启动前端

```bash
cd app
npm run dev -- --host 0.0.0.0 --port 7100
```

### 构建前端

```bash
cd app
npm run build
```

### 核心自动化验收

先启动后端，再执行：

```bash
.venv/Scripts/python e2e_api_test.py
```

测试覆盖真实登录、角色权限、推送验签、关键词交集、事件幂等、模型判断、手动建议、标签归档、作者回溯、外部平台直接入列、风险版本、站内信、报告、Word、CSV 和看板。

测试会写入本地数据库，不要直接对生产库执行。生产验收使用独立测试数据窗口和受控联调流程。

## 2. 部署文件

- `docker-compose.yml`：PostgreSQL、后端 API、前端 Nginx；
- `backend/Dockerfile`：后端镜像；
- `deploy/nginx.Dockerfile`：前端构建和 Nginx 镜像；
- `deploy/nginx.conf`：静态页面、反向代理和基础安全响应头；
- `.env.example`：生产环境变量模板，不含真实密钥；
- `deploy/backup.sh` / `deploy/restore.sh`：数据库备份和人工确认恢复。

应用默认只监听 `127.0.0.1:18080`，由新增宝塔站点反向代理，不直接暴露后端和数据库端口。

## 3. 接续修改纪律

1. 先读 `docs/iteration-guide.md`、`docs/decisions.md` 和 `docs/api.md`；
2. 不改变双渠道模型处理边界和手动建议触发规则；
3. 新增数据库字段时同时更新 `models.py`、轻量迁移和 `docs/data-model.md`；
4. 修改接口时同步更新 `docs/api.md` 和 Word 接口文档；
5. 修改模型规则时更新模型预处理策略版本并验证异常返回；
6. 每次交付前运行自动化验收、前端构建和真实浏览器主流程；
7. 不在源码、日志、文档或压缩包中写入真实密钥、`.env` 和本地数据库。
