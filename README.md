# 高项刷题

基于《信息系统项目管理师 2027 章节分类练习与解析》扫描版 PDF 制作的手机端刷题网站。题库共 **26 章、2088 题**，含答案、解析和 11 道图表题的原始配图。

适合部署在家庭 NAS（已在飞牛 fnOS 的 Docker Compose 方式下准备好配置），也支持本地直接运行。

## 功能

- **账号登录**：预设 1 个管理员、2 个普通学员账号，账号密码集中放在 `.env`
- **分章节练习**：按 26 章组织，支持顺序练习、随机练习
- **即时判题**：选择选项后立即显示对错、正确答案和解析
- **错题本**：答错自动收录，答对自动移出；支持全部/按章重练、手动移除
- **管理员题库管理**：搜索、按章筛选、分页、新增、编辑、删除题目
- **图表题配图**：11 道依赖原书图/表的题目内置裁剪配图，不会泄露答案区域
- **移动端优先**：适配手机屏幕和安全区域，支持深色模式
- **极简架构**：Flask + SQLite + 原生 HTML/CSS/JS，无前端构建步骤，单个 Docker 容器

## 技术架构

```
浏览器（手机/桌面）
   │  HTML + CSS + 原生 JS（Flask 静态资源）
   ▼
Flask / Gunicorn
   │  SQLite（会话、用户、题目、答题记录、错题本）
   ▼
./appdata/quiz.db        ← Docker 持久化目录
   ▲
server/seed/questions.json（首次启动自动导入）
```

数据表：

- `users` 用户（密码哈希使用 PBKDF2）
- `chapters` 章节
- `questions` 题目（A-D 选项、答案、解析、配图）
- `attempts` 每次答题记录
- `wrong_questions` 每个用户的错题本

## 目录结构

```
.
├── docker-compose.yml          # 飞牛 NAS / 通用 Docker Compose 部署
├── .env                        # 账号密码、SECRET_KEY（已被 gitignore）
├── .env.example                # 环境变量模板
├── server/
│   ├── app.py                  # Flask 应用与 API
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── seed/questions.json     # 2088 道题库（构建镜像时打入）
│   └── static/                 # 前端页面、样式、脚本、11 张配图
├── data/
│   └── corrections.json        # 人工校正（选项、答案、配图题题干）
└── tools/                      # 题库解析工具（macOS OCR，可选）
```

## 本地运行

要求：Python 3.9+。

```bash
cd rkgx

# 1. 准备环境变量
cp .env.example .env
# 编辑 .env：修改三个账号密码，并生成 SECRET_KEY：
python3 -c "import secrets; print(secrets.token_hex(32))"

# 2. 安装依赖并启动
python3 -m venv .venv
.venv/bin/pip install -r server/requirements.txt
.venv/bin/python server/app.py
```

打开 <http://127.0.0.1:8090>。

默认账号在 `.env` 中：

| 角色 | 用户名 | 密码 |
| --- | --- | --- |
| 管理员 | `admin` | 见 `.env` 的 `ADMIN_PASSWORD` |
| 普通学员 1 | `user1` | 见 `.env` 的 `USER1_PASSWORD` |
| 普通学员 2 | `user2` | 见 `.env` 的 `USER2_PASSWORD` |

> 修改 `.env` 中的密码后重启应用即可生效（启动时会按环境变量更新用户密码）；Docker 部署下需要 `docker compose up -d --force-recreate` 才会重新读取 `.env`。

## 部署到飞牛 NAS

推荐使用 fnOS 的 Docker Compose：

1. 将本项目目录上传到 NAS，例如 `/vol1/1000/docker/rkgx`。不需要上传原始 PDF 和 `data/pages/`、`data/samples/`、`.venv/`。
2. 在目录中准备 `.env`（从 `.env.example` 复制），至少修改：
   - `SECRET_KEY`：随机长字符串
   - `ADMIN_PASSWORD`、`USER1_PASSWORD`、`USER2_PASSWORD`
   - `APP_PORT`：宿主机端口，默认 `8090`
3. 通过 fnOS「Docker → Compose → 新建项目」选择本目录的 `docker-compose.yml`；或在 NAS SSH 中执行：

   ```bash
   cd /vol1/1000/docker/rkgx
   docker compose up -d --build
   ```

4. 浏览器访问 `http://NAS的IP:8090`，用 `.env` 中的账号登录。
5. 常用命令：

   ```bash
   docker compose logs -f              # 查看日志
   docker compose restart             # 重启
   docker compose up -d --force-recreate  # 修改 .env 后重建容器
   docker compose down                # 停止并删除容器（数据保留在 ./appdata）
   ```

容器内固定监听 8090，宿主机端口由 `.env` 的 `APP_PORT` 决定。`./appdata` 会挂载为 `/data`，SQLite 数据库保存在 `./appdata/quiz.db`。

## 数据备份与题库重置

**备份**：停止容器后复制整个 `appdata/` 目录即可：

```bash
docker compose stop
cp -a appdata appdata-backup-$(date +%F)
docker compose start
```

**重新导入题库**（会清空答题记录、错题本和管理员对题目的修改）：

```bash
# 1. 在 .env 中临时添加
RESEED_QUESTIONS=1

# 2. 重建容器使环境变量生效
docker compose up -d --force-recreate

# 3. 看到日志「已导入 2088 道题目」后，从 .env 删除 RESEED_QUESTIONS，再重建一次
docker compose up -d --force-recreate
```

题库源文件为 `server/seed/questions.json`。

## 题库解析流程（可选，macOS）

原始 PDF 为 582 页扫描件。解析链路：PDF → Vision OCR → 文本结构化 → 人工校正 → `server/seed/questions.json`。

```bash
# 编译 OCR / 页面渲染工具（仅 macOS，依赖系统 Vision 框架）
swiftc -O tools/ocr.swift -o tools/ocr
swiftc -O tools/render.swift -o tools/render
swiftc -O tools/rendercrop.swift -o tools/rendercrop

# 全量 OCR（260 DPI，约 1-2 分钟）
./tools/ocr "04.高项《章节分类练习与解析》 _2027.pdf" data/pages 1 582 260

# 结构化解析
python3 -I tools/parse.py
```

解析结果会写入 `server/seed/questions.json`。`data/corrections.json` 保存了 OCR 后仍需人工修正的少量内容（缺失选项、排序题选项、图表题题干与配图映射等）。

图表题配图使用 `tools/rendercrop` 按 `tools/figure_specs.json` 从原 PDF 裁剪，输出到 `server/static/images/figs/`。

> 题库来自扫描件 OCR，个别文字可能存在识别误差。管理员可在「管理」中直接修改题干、选项、答案和解析。答案经过两次独立 OCR（260/320 DPI）交叉比对，未发现差异。

## 主要 API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/login` | 登录 |
| POST | `/api/logout` | 退出 |
| GET | `/api/session` | 当前登录状态 |
| GET | `/api/chapters` | 章节列表及当前用户进度 |
| GET | `/api/quiz?chapter=1&mode=seq`（也支持 `random` / `wrong`） | 获取练习题目（不含答案） |
| POST | `/api/answer` | 提交答案并记录错题 |
| GET | `/api/wrong` | 错题本 |
| DELETE | `/api/wrong/<id>` | 移出错题本 |
| GET | `/api/admin/questions` | 管理员题目列表（分页/搜索） |
| POST/PUT/DELETE | `/api/admin/questions[/<id>]` | 管理员增改删 |
| GET | `/api/health` | 健康检查 |

## 安全建议

- 上线前务必修改 `.env` 中的三个密码和 `SECRET_KEY`；`.env` 已被 `.gitignore` 忽略。
- 不要把 8090 端口直接暴露到公网。如需外网访问，建议通过 NAS 反向代理加 HTTPS，并设置访问控制。
- 定期备份 `appdata/quiz.db` 和 `.env`。
- 如果通过 HTTPS 反向代理访问，可在 `.env` 中设置 `SESSION_COOKIE_SECURE=1`，强制会话 Cookie 仅走 HTTPS。
- 当前版本没有「找回密码」功能；修改账号密码请编辑 `.env` 后执行 `docker compose up -d --force-recreate`。

## 说明

本项目的题库解析自用户自备的学习资料，仅供个人学习使用。原始资料的版权归原作者/出版方所有，请勿传播或用于商业用途。
