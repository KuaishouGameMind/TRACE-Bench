# Arag CLI

高性能 Agent RAG 搜索工具，提供关键词搜索、语义搜索、Chunk 读取等功能。

## 环境要求

- Rust 1.75+（从源码构建时需要）
- **无需 Python 依赖**（v0.4.0 起，embedding 完全通过 HTTP API 处理）
- **markitdown**（可选，`build-index --input-dir` 时需要）：`pip install 'markitdown[all]'`

## 安装

### Agent 自动安装（推荐）

将以下提示发送给你的 Agent 即可自动安装：

> Please help me install the arag-cli tool:
> - Linux/macOS: run `curl -sSL <INSTALL_URL>/install.sh | bash`
> - Windows: download and run `<INSTALL_URL>/install.bat`
>
> After installation, run `arag-cli health` to verify.

安装脚本会自动：下载源码包、检测/安装 Rust、安装 markitdown、编译、安装到 `~/.cargo/bin/`、安装 Skill 到 `~/.agents/skills/arag-cli/`。

### 手动构建

```bash
# 安装 Rust（如未安装）
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
source ~/.cargo/env

# 构建
cd arag/arag-rust
cargo build --release

# 链接到 PATH（仅需执行一次）
ln -sf "$(pwd)/target/release/arag-cli" ~/.cargo/bin/arag-cli
```

## 使用

所有命令默认使用当前激活的知识库（`~/.arag/kb/<active_kb>/`），可通过 `--kb <name>` 或 `-i/--index-dir` 覆盖。

### 关键词搜索

```bash
arag-cli keyword-search "warrior" "skill" -k 5
```

```json
{
  "tool": "keyword_search",
  "query": { "keywords": ["warrior", "skill"], "top_k": 5 },
  "results": [
    {
      "chunk_id": "1850",
      "score": 10.5857,
      "snippet": "Unique appearance: a giant sword glowing with orange-red light | Sequence 9 Warrior: ...",
      "matched_keywords": ["warrior"]
    }
  ],
  "meta": { "total_results": 5, "search_time_ms": 522, "retrieved_tokens": 414 }
}
```

### 语义搜索

```bash
arag-cli semantic-search "What are the sequences of the Warrior pathway" -k 5
```

### 读取 Chunk

```bash
arag-cli read-chunk "1850"
```

### 构建索引

```bash
# 需要 markitdown: pip install 'markitdown[all]'
arag-cli build-index --input-dir ./data/raw
```

支持任意文件格式（通过 markitdown 自动转换）：

| 格式 | 处理方式 |
|--------|------------|
| `.md` / `.txt` | 原生读取（无子进程） |
| `.csv` / `.tsv` | 原生 CSV 解析 |
| PDF / DOCX / XLSX / PPTX / HTML / XML / EPUB | markitdown 子进程转换 |
| 图片（OCR）/ 音频（转录）/ ZIP | markitdown 子进程转换 |
| `.exe` / `.dll` / `.mp4` / `.rar` 等 | 自动跳过 |

**分块策略（结构感知切分）：**
- Markdown 结构解析：heading / paragraph / table / code_block / list
- 表格和代码块为原子单元，不会被截断
- 每个 chunk 前缀注入当前标题链（`[H1 > H2]`）
- 大表格自动转换为自然语言描述

**可选参数：**

| 参数 | 说明 | 默认值 |
|-----------|-------------|---------|
| `--mode` | 构建模式：replace（全量重建）/ append（追加）/ update（增量） | replace |
| `--chunk-size` | 分块大小（字符数） | 800 |
| `--chunk-overlap` | 分块重叠字符数 | 100 |
| `--batch-size` | Embedding 编码批处理大小 | 64 |
| `--markitdown-timeout` | 单文件转换超时（秒） | 120 |
| `--jobs` | markitdown 最大并发数 | 8 |

**`--mode` 说明**：
- `replace`（默认）：全量重建索引，生成/覆盖 `manifest.json`
- `append`：追加新内容，chunk ID 使用 `u_<n>` 格式，不修改已有 chunk
- `update`：基于文件 `mtime/size` 差异自动检测变更，删除旧 chunk 后重建（需要已有 manifest.json）

#### 方式 3：从已有 chunks.json 构建

```bash
arag-cli build-index -c chunks.json
```

`chunks.json` 格式：

```json
[
  {"id": "0", "text": "Chunk content..."},
  {"id": "1", "text": "Chunk content..."}
]
```

### 查看索引

```bash
arag-cli inspect-index
```

### 健康检查

```bash
arag-cli health
```

输出包含版本、工具列表、索引状态、embedding 后端配置（base_url + model）以及 markitdown 可用性（available + version）。

### 多知识库管理

```bash
# 列出所有知识库（* 标记当前激活的）
arag-cli kb list

# 切换激活的知识库
arag-cli kb use <name>

# 创建新知识库
arag-cli kb create my-kb

# 查看知识库详情
arag-cli kb info

# 删除知识库
arag-cli kb remove old-kb

# 重命名知识库
arag-cli kb rename old-name new-name
```

知识库存放在 `~/.arag/kb/<name>/`，当前激活的 KB 记录在 `~/.arag/active_kb` 中。

首次运行时，旧版 `~/.arag/index/` 会自动迁移到 `~/.arag/kb/default/`。

### 自动更新（工具版本）

```bash
# 检查并更新到最新版本
arag-cli update

# 强制重新安装（即使版本相同）
arag-cli update --force
```

### 知识库定时自动更新（v0.7.0 新增）

构建索引时启用自动更新，然后使用 `daemon` 命令运行持久监控，按时触发增量更新：

```bash
# 1. 构建初始索引并启用自动更新（每 60 分钟）
arag-cli build-index --input-dir /path/to/docs --mode replace \
    --auto-update --auto-update-interval 60

# 2. 启动守护进程（持久运行，扫描所有已配置的 KB）
arag-cli daemon

# 后台运行（通过 nohup）
nohup arag-cli daemon > /tmp/arag-daemon.log 2>&1 &

# 禁用自动更新
arag-cli build-index --input-dir /path/to/docs --mode update --no-auto-update
```

**工作原理**：
- `--auto-update` 将配置（interval, input_dir）写入 `manifest.json` 的 `auto_update` 字段
- `daemon` 扫描 `~/.arag/kb/` 下所有 KB，找到 `auto_update.enabled=true` 的 KB，按各自间隔触发子进程 `build-index --mode update`
- 每次执行后，`last_run_ts` 和 `last_status` 会写回 manifest 用于诊断

### 输出工具 Schema

```bash
arag-cli schema
arag-cli schema --tool keyword_search
```

### 全局参数

| 参数 | 说明 |
|-----------|-------------|
| `--kb <name>` | 指定知识库名称（`~/.arag/kb/<name>/`） |
| `-i, --index-dir <PATH>` | 直接指定索引目录（优先级高于 --kb） |
| `--format <json\|text>` | 输出格式，默认 `json` |
| `--session <PATH>` | Session 文件路径 |

**KB 解析优先级**：`--index-dir` > `--kb` > `active_kb 文件` > `"default"`

## 环境变量

| 变量 | 说明 |
|----------|-------------|
| `ARAG_INDEX_DIR` | 索引目录（可被 `-i` 覆盖，最高优先级） |
| `ARAG_KB` | 知识库名称（可被 `--kb` 覆盖） |
| `ARAG_SESSION` | Session 文件路径 |
| `ARAG_EMBEDDING_BASE_URL` | Embedding API 地址（必填，无内置默认值） |
| `ARAG_EMBEDDING_MODEL` | Embedding 模型名称（覆盖内置默认值） |
| `ARAG_EMBEDDING_API_KEY` | Embedding API 密钥（必填） |

## 性能

测试环境：12,462 个 Chunk，158,286 个句子，384 维 Embedding

> 注：端到端耗时由 `scripts/bench.py` 自动采样（预热 1 次，N=5 取中位数，`/usr/bin/time -v` 计时）；criterion bench 仅覆盖 BM25/tokenizer/chunker 内部微基准测试。

| 命令 | Python（旧版） | <!--BENCH:version-->Rust (v1.1.1)<!--/BENCH:version--> |
|---------|--------|------|
| schema | 7.19s | <!--BENCH:schema-->0.000ms<!--/BENCH:schema--> |
| health | 7.42s | <!--BENCH:health-->160ms<!--/BENCH:health--> |
| keyword-search (e2e) | 7.96s | <!--BENCH:kw_e2e-->160ms<!--/BENCH:kw_e2e--> |
| keyword-search (pure search) | 766ms | <!--BENCH:kw_pure-->503ms<!--/BENCH:kw_pure--> |
| semantic-search (e2e) | - | <!--BENCH:sem_e2e-->0.000ms<!--/BENCH:sem_e2e--> † |
| read-chunk | - | <!--BENCH:read_chunk-->0.000ms<!--/BENCH:read_chunk--> |
| 峰值内存 | ~1.2 GB | <!--BENCH:mem-->~110 MB<!--/BENCH:mem--> |
| 二进制大小 | ~300 MB | <!--BENCH:binary-->5.1 MB<!--/BENCH:binary--> |

† 含 embedding API 网络延迟（内网环境测量）

## 架构

```
src/
├── main.rs           # CLI 入口，Clap 命令路由（17 个子命令）
├── bm25.rs           # BM25 搜索引擎 + 片段提取
├── cache.rs          # 查询缓存（JSONL 追加写 + 内存索引）
├── chunker.rs        # 结构感知分块（Markdown 解析/块聚合/markitdown 集成）
├── markitdown.rs     # markitdown 子进程封装（文件格式转换）
├── index.rs          # 索引加载（JSON + 二进制 embedding）+ model_name 校验
├── kb.rs             # 多 KB 生命周期管理（目录/激活/迁移）
├── manifest.rs       # KB 文件清单（mtime/size 差异，append/update 增量支持）
├── tokenizer.rs      # Token 计数与截断
├── embedding.rs      # Embedding 入口（调用 HTTP API）
├── embedding_api.rs  # HTTP Embedding 客户端（ureq，指数退避重试）
├── config.rs         # Embedding 配置（base_url / model / api_key 通过环境变量）
├── error.rs          # 错误码定义
├── output.rs         # JSON 输出
├── session.rs        # AgentContext 持久化
├── history.rs        # 查询历史（JSONL 追加写 + followup 推断）
├── neighbors.rs      # 片段邻域扩展（同文件相邻 chunk）
├── notes.rs          # Chunk 注释存储（Markdown 文件）
├── profile.rs        # 用户画像聚合（热/冷 chunk、聚类、盲区、采纳率）
├── search/           # 混合搜索模块
│   ├── hybrid.rs      # BM25 + 语义 RRF 融合
│   └── adaptive.rs    # 个性化配置与自适应评分
└── commands/         # 17 个子命令实现
    ├── common.rs      # 共享工具（下载/解压/版本比较）
    ├── keyword_search.rs
    ├── semantic_search.rs
    ├── read_chunk.rs
    ├── build_index.rs
    ├── inspect_index.rs
    ├── health.rs
    ├── schema.rs
    ├── update.rs
    ├── kb.rs
    ├── daemon.rs
    ├── cache.rs
    ├── history.rs
    ├── profile.rs
    ├── note.rs
    ├── pin.rs
    ├── search.rs
    └── lint.rs
```

## API 服务

`api/` 目录包含一个基于 FastAPI 的 HTTP 服务，通过异步子进程方式将 `arag-cli` 所有命令封装为 REST API。

### 架构

```
api/
├── app/
│   ├── main.py           # FastAPI 入口：中间件、路由注册、/health、全局异常处理
│   ├── api/v1/arag.py    # REST 端点定义（/arag/*）
│   ├── tools/arag_cli.py # 异步子进程封装：通过 asyncio 调用 arag-cli 二进制
│   ├── schemas/arag.py   # Pydantic 请求/响应模型
│   └── core/             # 配置与日志
├── Dockerfile            # 多阶段构建：先编译 Rust 二进制，再安装 Python 依赖
├── start.sh              # uvicorn 启动脚本
├── requirements.txt      # Python 依赖
└── tests/                # API 测试
```

### 工作方式

`app/tools/arag_cli.py` 通过 `asyncio.create_subprocess_exec` 调用 `arag-cli --format json <subcommand>`，解析 stdout JSON 并返回。API 层负责：

- **请求校验**（Pydantic 模型）
- **统一响应格式**（`AragResponse`：code / data / text / message / request_id）
- **耗时日志**（JSONL 格式）与**异常转 HTTP 错误码**（408 超时 / 503 运行时错误）

所有端点均支持 `?format=text` 参数，可将结果转为 LLM 可读的文本格式。

### 端点映射

| 分类 | HTTP 端点 | CLI 命令 |
|----------|---------------|--------------|
| **检索** | `POST /arag/keyword-search`、`POST /arag/semantic-search`、`POST /arag/search` | `keyword-search`、`semantic-search`、`search` |
| **读取** | `POST /arag/read-chunk` | `read-chunk` |
| **标注** | `POST /arag/note`（action: add/show/list/remove/export） | `note` 子命令 |
| **知识库运维** | `POST /arag/pin`、`GET /arag/pin-candidates`、`POST /arag/lint`、`POST /arag/cache` | `pin`、`pin-candidates`、`lint`、`cache` |
| **诊断** | `GET /arag/history`、`GET /arag/profile`、`GET /arag/health` | `history`、`profile`、`health` |
| **服务** | `GET /health` | 聚合服务状态 + CLI 健康检查 |

### 启动

```bash
cd api && pip install -r requirements.txt
# 确保 arag-cli 在 PATH 中，并设置 ARAG_EMBEDDING_* 环境变量
./start.sh   # 默认监听 0.0.0.0:8080
```

### Docker

```bash
docker build -f api/Dockerfile .
docker run -p 8080:8080 <image>
```

## 许可证

MIT
