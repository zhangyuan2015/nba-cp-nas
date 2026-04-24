# nba-cp-nas (single container)

这是一个单容器部署的服务：

- `FastAPI` 提供 HTTP 接口
- 内置后台 worker 轮询 `MariaDB jobs` 表
- 按 `聚合页 -> weibo 链接 -> yt-dlp 下载 -> 复制到 NAS 挂载目录` 执行
- 镜像内包含 `ffmpeg`

## 1. 准备

1. 创建 MariaDB 库：

```sql
CREATE DATABASE IF NOT EXISTS nba_cp_nas CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

2. 准备微博 Cookie 文件（可选但强烈建议）：

```bash
mkdir -p secrets
printf '%s\n' 'SUB=...; SINAGLOBAL=...; ...' > secrets/weibo.cookie
chmod 600 secrets/weibo.cookie
```

3. 确保 NAS 已由宿主机挂载，例如：

- 宿主机路径：`/home/nas/temp`
- 容器映射到：`/home/nas/temp`

## 2. 启动

```bash
cp .env.example .env
# 修改 .env 里的 DATABASE_URL 等配置
docker compose up -d --build
```

## 3. 接口

- 健康检查：`GET /health`
- 创建任务：`POST /jobs`
- 查询任务：`GET /jobs/{id}`
- 查询日志：`GET /jobs/{id}/logs`

### 创建任务示例

```bash
curl -X POST 'http://127.0.0.1:8080/jobs' \
  -H 'Content-Type: application/json' \
  -d '{
    "page_url": "https://www.98zhibo.com/nbalx/745386.html",
    "max_attempts": 2
  }'
```

### 查询任务示例

```bash
curl 'http://127.0.0.1:8080/jobs/1'
curl 'http://127.0.0.1:8080/jobs/1/logs'
```

## 4. 目录约定

- 容器下载目录：`/app/data/downloads`
- NAS 挂载目录：`/home/nas/temp`
- NAS 目标子目录：`$NAS_SUBDIR/<title>-job<id>`

## 5. 说明

- API 和 worker 在同一个容器、同一个进程中运行，`uvicorn --workers=1` 必须保持为 1。
- worker 自动重试失败任务（直到 `max_attempts`）。
- 如果某些 weibo 链接失败，但至少成功下载 1 条视频，任务会标记为 `success`，并在 `error_text` 记录部分失败信息。
