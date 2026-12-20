# AGENTS.md

<!-- ops:common:start 这一段从 keepraw/ops 的 AGENTS-common.md 原样复制，不要在项目里改 -->
## 通用规则

### 改动范围

- 只改任务涉及的内容，不做无关的重构、改名、文件移动或格式调整。
- 新增框架或依赖、更换构建工具或升级大版本前，说明要改什么、现有方案为什么不够用，并征得用户同意。
- 沿用仓库的目录结构、命名、错误处理和测试方式。
- 只针对实际可能出现的情况添加判断、兜底逻辑或重试。
- 不得删除或跳过已有测试。

### 配置和日志

- 项目参数从环境变量读取。本地开发使用 `.env`。新增配置项时，在 `.env.example` 中列出变量名并说明用途。外部工具自行维护的凭据留在其配置中。
- 仓库、日志和错误信息中不得包含密钥。
- 日志只写入标准输出，不写入文件。

### 测试

改动代码后，执行下方“本项目”中列出的测试命令。报告中只列实际运行过的测试结果，其余测试注明“未运行”。

### 部署

按 [keepraw/ops 部署规范](https://github.com/keepraw/ops/blob/main/DEPLOY-STANDARD.md) 执行。不得自行更改部署架构。已批准的例外只在本项目说明。

- 宿主环境由 ops 一次准备。80/443 归宿主 Caddy。项目只管理自己的站点，验证后重载。
- 管理和 Web 入口只绑定 `127.0.0.1`。沿用登记端口，有新监听时更新 [registry.md](https://github.com/keepraw/ops/blob/main/registry.md#端口登记)。
- 管理操作由 root 或已有权限的管理员执行，日常任务用普通账号。不要隐式提权、写死个人账号或给 AI 助手系统管理权限。
- 升级保留原账号、配置、数据和授权。敏感备份单独授权。运行版本可追溯，恢复使用备份对应的版本。

### 文档

- 用平实的中文写明命令和路径。部署变化同步更新 `DEPLOY.md` 的基本信息、首次部署、升级、备份、恢复、下线六节。
- 新项目 `README.md` 依次介绍这是什么、本地运行、测试、配置、部署。部署一节链接 `DEPLOY.md`，可附一键命令和必要前提。

### Git

- 每个任务使用一个分支，提交一个 PR。不得直接推送到主分支。
- 提交说明用一句话概括改动。
<!-- ops:common:end -->

## 本项目


### 这是什么

Keepraw Rules 是自托管的订阅清洗与分流管理服务，生成 Loon、v2rayN 和 ZeroOmega 资源。代理流量由客户端处理。

### 技术栈

Registry 使用 Python、FastAPI、Uvicorn 和 SQLite。管理界面用 HTML、CSS 和 JavaScript，订阅解析和转换由 Sub-Store 提供。部署使用 Docker Compose 和宿主机 Caddy。

### 目录

| 路径 | 内容 |
| --- | --- |
| `registry/app.py` | API、刷新和发布流程 |
| `registry/core.py` | 节点身份和过滤规则 |
| `registry/routing.py`、`registry/publications.py` | 域名规则、客户端格式、草稿与发布历史 |
| `registry/static/` | 管理界面 |
| `registry/tests/` | API、核心规则和部署检查 |
| `compose.yaml`、`setup.sh`、`backup.sh` | 部署、配置和备份脚本 |
| `DEPLOY.md` | 部署与旧机器迁移说明 |

### 命令

| 目的 | 命令 |
| --- | --- |
| 本地运行 | 按 `DEPLOY.md` 配置后执行 `docker compose up -d --build` |
| 安装测试依赖 | `python -m pip install -r registry/requirements.txt pytest pyyaml` |
| 测试 | `python -m pytest -q registry/tests` |
| 检查格式和类型 | 没有单独命令；语法检查用 `bash -n setup.sh backup.sh`、`python -m compileall -q registry`、`node --check registry/static/app.js`、`node --check registry/static/routing.js` |
| 校验 Compose | `docker compose config --quiet`（需准备 `.env`） |

### 不许动的地方

只改部署时，不改 `registry/static/`、`registry/app.py` 或 `registry/core.py`，不改界面、API 或订阅行为。部署调整也不改 `registry/Dockerfile`、`registry/requirements.txt` 、`registry/tests/test_app.py` 或 `registry/tests/test_core.py`。

### 提交身份

在本仓库提交前，在仓库根目录设置并核对本地身份：

```bash
git config --local user.name "keepraw"
git config --local user.email "49091395+keepraw@users.noreply.github.com"
git config --local user.useConfigOnly true
git var GIT_AUTHOR_IDENT
git var GIT_COMMITTER_IDENT
```

两条 `git var` 的姓名和邮箱都必须是 `keepraw <49091395+keepraw@users.noreply.github.com>`。提交说明一句话，不加 `Co-authored-by`。推送后用 GitHub API 核对 `author.login` 和 `committer.login` 均是 `keepraw`。

### 本项目的特殊约定

README.md 保留已有的功能与使用教程，保留源码包安装入口，其他部署步骤见 `DEPLOY.md`。

## 界面设计规范

设计或修改界面前，先阅读 Keepraw 品牌理念与 Web 设计规范。使用 `design-v1.0.0` 的官方 Logo、主题和组件样式。

- 品牌理念：https://raw.githubusercontent.com/keepraw/brand/design-v1.0.0/README.md
- Web 设计规范：https://raw.githubusercontent.com/keepraw/brand/design-v1.0.0/design-system/README.md
- 本仓库的副本在 `registry/static/keepraw/`，版本记在该目录的 `VERSION`。这些文件只从 keepraw/brand 整体更新，不要在本仓库里修改。
