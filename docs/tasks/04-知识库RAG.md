# 任务 04：知识库 RAG

前置：任务 03 已完成（`embedding_client`、用量记录可用）。通用约定见 [README](README.md)。

## 1. 背景与目标

知识库目前只做到"上传文件到 MinIO 并插入一条文档记录"：

- 文档状态永远停在 `pending`，不会被解析和分块，`segments` 表永远为空。
- 知识库状态永远是 `empty`。
- `retrieval-test` 接口直接 `return None`。
- "重试"引用了不存在的 `src.modules.knowledge.tasks.process_document`。
- 编辑分段时 `token_count = len(content)`，标注为未实现。

本任务把这条链路补完整：上传 → 解析 → 分块 → 向量化 → 写入 Milvus → 检索。完成后应满足：

1. 上传支持的文件后，后台自动处理，状态依次变为 `pending → processing → completed`（或 `failed` 并给出原因）。
2. 支持向量检索、全文检索、混合检索三种策略，参数取自知识库配置，也可以在检索测试时临时覆盖。
3. 编辑或删除分段、删除文档、删除知识库时，Milvus 中的数据同步更新。
4. 修改分块配置或向量化模型后，可以重建整个知识库的索引。
5. 应用重启后，处于 `pending` 或 `processing` 的文档能恢复处理，不会永远卡住。
6. 向量化尽量节省额度：内容未变化的分块不重复向量化。

## 2. 基础设施

### 2.1 Milvus

在 `docker/docker-compose.yaml` 中新增（使用本机已有的镜像，不要换版本）：

- `cg-etcd`：`quay.io/coreos/etcd:v3.5.25`，数据目录 `./docker/etcd_data`。
- `cg-milvus`：`milvusdb/milvus:v2.6.22`，standalone 模式，数据目录 `./docker/milvus_data`，端口 `19530`（gRPC）和 `9091`（健康检查）。
- Milvus 的对象存储**复用现有的 `cg-minio`**，使用独立的桶 `milvus-bucket`，通过环境变量配置 `MINIO_ADDRESS=cg-minio:9000` 和对应的账号密码。
- 为 `cg-etcd`、`cg-milvus`、`cg-minio` 配置 `healthcheck`，`cg-milvus` 依赖另外两个服务健康后再启动。
- 把 `docker/etcd_data/`、`docker/milvus_data/` 加入 `.gitignore`。
- 参考 Milvus 官方的 standalone docker-compose 示例确认配置项，在交付说明中给出参考链接。
- 不要使用、修改或停止本机其他项目的 `qy-milvus`、`tiangong-milvus` 等容器。

### 2.2 依赖

新增 `pymilvus`（选择与 Milvus 2.6 兼容的版本）、`pypdf`、`python-docx`、`beautifulsoup4`、`charset-normalizer`、`tiktoken`（或其他 token 计数方案，见 3.3）。加入 `requirements.txt`。

### 2.3 配置

在 `Settings` 和 `.env.example` 中新增：`MILVUS_URI`（默认 `http://localhost:19530`）、`MILVUS_TOKEN`（默认空）、`MILVUS_COLLECTION_PREFIX`（默认 `cg_kb_`）、`KB_MAX_FILE_MB`（默认 20）、`KB_INDEX_CONCURRENCY`（默认 2，同时处理的文档数上限）。

## 3. 设计

### 3.1 Milvus 封装 `src/infra/milvus_client.py`

- 每个知识库一个 collection，命名为 `{前缀}{kb_id}`。这样删除知识库时直接删 collection，不同知识库也可以使用不同维度。
- 字段：
  - `segment_id`（INT64，主键，与 MySQL `segments.id` 一致，不自动生成）
  - `document_id`（INT64）
  - `content`（VARCHAR，最长 8192，启用分词器 `analyzer_params={"type": "chinese"}` 以支持中文全文检索）
  - `dense`（FLOAT_VECTOR，维度取自知识库的 `embedding_dim`）
  - `sparse`（SPARSE_FLOAT_VECTOR，由 Milvus 的 BM25 Function 从 `content` 自动生成）
- 索引：`dense` 用 `HNSW` + `COSINE`；`sparse` 用 `SPARSE_INVERTED_INDEX` + `BM25`。
- 对外函数：`ensure_collection(kb_id, dim)`、`drop_collection(kb_id)`、`upsert_segments(kb_id, rows)`、`delete_by_segment_ids(kb_id, ids)`、`delete_by_document(kb_id, document_id)`、`search_dense(...)`、`search_sparse(...)`、`search_hybrid(...)`、`health()`。
- 用 `pymilvus` 的 `MilvusClient`（同步），所有调用用 `asyncio.to_thread` 包装。
- **实现前先查 pymilvus 和 Milvus 2.6 的官方文档**，确认 BM25 Function、中文分词器、`hybrid_search` 和 `RRFRanker` 的当前 API，不要凭记忆写。如果中文分词器在该版本不可用，退回使用 `standard` 分词器并在交付说明中写明。

### 3.2 数据模型变更

通过 Alembic 迁移完成，NOT NULL 新列必须带 `server_default`：

`knowledge_bases`：

- 新增 `embedding_dim`（Integer，默认 1024）。
- `embedding_model` 的默认值改为 `qwen3.7-text-embedding-flash`（当前是 `text-embedding-ada-002`），已有记录一并更新。
- 新增 `index_version`（Integer，默认 0），每次重建索引加 1。
- 新增 `last_indexed_at`（DateTime，可空）。

`documents`：

- 新增 `content_hash`（String(64)，可空，文件内容的 SHA-256），加上 `(knowledge_base_id, content_hash)` 联合索引。
- 新增 `progress`（Integer，默认 0，0 到 100）。
- 新增 `token_count`（Integer，默认 0）。
- `file_size` 当前是 String，存的是 "12.3KB" 这种格式化文本，改为新增 `file_size_bytes`（BigInteger），原 `file_size` 列保留不动，接口仍返回格式化文本，由 `file_size_bytes` 计算得出。

`segments`：

- 新增 `content_hash`（String(64)），用于判断分块内容是否变化。
- 新增 `embedding_status`（String(20)，默认 `pending`）：`pending`、`indexed`、`failed`。
- `hit_count` 在检索命中时累加（检索测试不累加，Agent 对话检索累加）。

### 3.3 文档解析与分块 `src/modules/knowledge/processing/`

**解析器** `parsers.py`，统一接口 `parse(file_bytes, file_type) -> str`：

| 类型 | 方式 |
|---|---|
| `txt`、`md` | 用 `charset-normalizer` 检测编码后解码 |
| `pdf` | `pypdf` 逐页提取文本，页之间插入换行。提取结果为空时（扫描件）报错"未能从 PDF 中提取文本，可能是扫描件，暂不支持 OCR" |
| `docx` | `python-docx`，按段落提取，表格按行拼接为 `单元格 | 单元格` |
| `html` | `beautifulsoup4` 去掉 `script`、`style` 后取文本 |
| `csv` | 按行转为 `列名: 值; 列名: 值` 的文本 |

- 前端上传控件允许的类型是 `.pdf,.docx,.md,.txt,.html,.csv`。后端当前的 MIME 白名单还包含 `doc`、`xls`、`xlsx`，但没有解析器，把它们从白名单移除。
- 除了 MIME，再按文件扩展名校验（浏览器给 `.md` 的 MIME 经常是空或 `application/octet-stream`）。
- 文件大小超过 `KB_MAX_FILE_MB` 时拒绝上传。

**清洗**：合并连续空白行，去掉每行首尾空白，去掉不可见控制字符。

**分块** `chunker.py`，按知识库的 `chunk_method`、`chunk_size`、`chunk_overlap`：

- `chunk_size` 和 `chunk_overlap` 的单位是**字符**（中文场景下字符比 token 直观，前端配置页也是这样展示的）。
- `fixed`：按字符数切分，相邻块重叠 `chunk_overlap` 个字符；尽量在句号、问号、感叹号、换行处断开，找不到合适断点时硬切。
- `sentence`：先按中英文句末标点分句，再把句子合并到不超过 `chunk_size` 的块中，块之间重叠最后几个句子，总长度不超过 `chunk_overlap`。
- `paragraph`：按空行分段，过长的段落再按 `sentence` 规则切分，过短的相邻段落合并。
- 丢弃去掉空白后为空的块。
- **token 计数**：`segments.token_count` 用于展示和估算。`tiktoken` 的编码与 Qwen 和 DeepSeek 的分词器并不一致，只能作为近似值。实现一个 `count_tokens(text)` 工具函数，优先保证速度，在注释里注明是估算。

### 3.4 处理流水线 `src/modules/knowledge/processing/pipeline.py`

`async def process_document(document_id: int) -> None`：

1. 用独立的 `AsyncSessionLocal()` 会话（不能用请求的会话，请求早已结束）。
2. 把文档状态改为 `processing`，`progress=5`，提交。
3. 从 MinIO 下载文件（`asyncio.to_thread`），解析、清洗、分块，`progress=30`。
4. 与该文档已有的分段对比 `content_hash`（重试或重建时会有旧分段）：
   - 内容和位置都相同的分段保留，不重新向量化；
   - 新增的分段插入 MySQL；
   - 不再存在的分段从 MySQL 和 Milvus 删除。
5. 对 `embedding_status != indexed` 的分段批量调用 `embed_texts`，用量 `source=embedding_index`，并带上 `knowledge_base_id` 和 `document_id`。每完成一批更新一次 `progress`（30 到 95 之间）。
6. `ensure_collection` 后 `upsert_segments`，分段标为 `indexed`。
7. 更新文档：`status=completed`、`progress=100`、`segment_count`、`word_count`（字符数）、`token_count`、`processed_at`、清空 `error_message`。
8. 重新统计并更新知识库的 `segment_count`，以及知识库状态（见 3.6）。
9. 任何一步出错：文档 `status=failed`，`error_message` 写入面向用户的中文原因（不超过 500 字符，不含堆栈），完整异常写日志。已写入 Milvus 的部分保留，重试时会按 `content_hash` 复用。

**调度**：

- 上传接口在**数据库事务提交之后**才触发处理（处理任务需要能查到这条文档）。使用 FastAPI `BackgroundTasks`：`get_db` 在依赖清理阶段提交事务，`BackgroundTasks` 在响应发送后执行，先后顺序满足要求。在代码里写注释说明这一依赖关系，并用测试覆盖。
- 用一个进程内的 `asyncio.Semaphore(KB_INDEX_CONCURRENCY)` 限制并发。
- **启动恢复**：在 `lifespan` 启动时，把所有 `processing` 状态的文档重置为 `pending`，然后为所有 `pending` 文档逐个调度处理。用 Redis 锁（`SET NX EX`，键 `kb:recover:lock`）保证多个 worker 同时启动时只执行一次。
- 同一文档不能被同时处理两次：处理开始时用 Redis 锁 `kb:doc:{id}:lock`，拿不到锁直接返回。
- 删除 `src/modules/knowledge/service.py` 中引用不存在模块的注释代码，把重试接口接入本流水线。
- 不引入 Celery、ARQ 等任务队列。在交付说明中说明这个选择的限制：任务不跨进程持久化，依赖启动恢复补偿。

**去重**：上传时计算文件的 SHA-256。同一知识库中已存在相同哈希且状态为 `completed` 的文档时，拒绝上传并提示"该文件已存在于本知识库：{文件名}"。

### 3.5 检索 `src/modules/knowledge/retrieval.py`

`async def retrieve(db, kb_ids: list[int], query: str, *, strategy, top_k, similarity_threshold, usage_ctx, count_hits=False) -> list[RetrievedChunk]`：

供本任务的检索测试接口和任务 05 的 Agent 对话共用，因此支持多个知识库。

- 查询文本为空或只有空白时直接返回空列表。
- `vector`：查询向量化一次（`source=embedding_query`），每个知识库各自 `search_dense`，取 `top_k`。分数为余弦相似度（0 到 1），低于 `similarity_threshold` 的丢弃。
- `fulltext`：`search_sparse`（BM25）。BM25 分数没有固定范围，**不使用 `similarity_threshold` 过滤**，只取 `top_k`。返回前把分数按本次结果的最大值归一化到 0 到 1，便于前端展示。
- `hybrid`：先各自取 `top_k * 3` 条候选，再用 RRF（k=60）融合，取 `top_k`。融合前对向量结果应用 `similarity_threshold`。返回的 `score` 为 RRF 分数归一化到 0 到 1 的值，同时在结果里附带 `vector_score` 和 `bm25_score` 供调试。可以使用 Milvus 的 `hybrid_search` + `RRFRanker`，也可以在应用层融合（跨多个 collection 时必须在应用层）。
- 多个知识库：在每个库检索后，在应用层统一排序。不同知识库的向量维度或模型不同时也能工作（查询文本按各知识库的模型分别向量化，相同模型只调用一次）。
- 用检索到的 `segment_id` 回 MySQL 取分段和文档名，以 MySQL 为准（Milvus 中的 `content` 只用于全文检索）。Milvus 中存在但 MySQL 中已删除的记录直接跳过，并记录 `warning`。
- `count_hits=True` 时，命中的分段 `hit_count += 1`（用单条 `UPDATE ... WHERE id IN (...)`）。

检索测试接口 `POST /knowledge-bases/{kb_id}/retrieval-test`：

- 请求体中的 `strategy`、`top_k`、`similarity_threshold` 均改为可选，未传时使用知识库配置。
- 返回 `RetrievalTestResult` 列表：`segment_id`、`document_id`、`document_name`、`content`、`score`、`position`，以及新增的 `vector_score`、`bm25_score`（可空）。
- 外加总耗时：返回结构改为 `{"results": [...], "latency_ms": 123, "strategy": "hybrid"}`，同步修改前端 `app/src/services/api/knowledge.ts` 的 `testRetrieval` 返回类型和 `app/src/pages/knowledge/Test.tsx` 的读取方式。
- 知识库没有已完成的文档时返回空结果，不报错。

### 3.6 状态与同步

知识库状态规则（每次文档状态变化后重新计算）：

| 条件 | 状态 |
|---|---|
| 没有文档 | `empty` |
| 有 `pending` 或 `processing` 的文档 | `indexing` |
| 所有文档都是 `failed` | `error` |
| 其他 | `ready` |

同步规则：

- **编辑分段**：更新 MySQL 内容、`content_hash`、`token_count`、`word_count`，然后重新向量化该分段并 `upsert` 到 Milvus。向量化失败时分段内容仍然保存，`embedding_status=failed`，接口返回成功但附带提示。
- **删除分段**：MySQL 删除后，Milvus `delete_by_segment_ids`，更新文档和知识库计数。
- **删除文档**：Milvus `delete_by_document`，再删 MySQL 和 MinIO（任务 02 已处理 MinIO 清理）。
- **删除知识库**：`drop_collection`，其余同任务 02。
- 与 MinIO 一样，Milvus 的清理在事务提交后执行（`BackgroundTasks`），失败只记 `warning`。

### 3.7 重建索引

新接口 `POST /knowledge-bases/{kb_id}/reindex`，权限 `knowledge:update`：

- 有文档正在处理时拒绝，提示稍后再试。
- 分块配置（`chunk_method`、`chunk_size`、`chunk_overlap`）变化后，旧分段的位置和内容都会变化，`content_hash` 能复用的部分不会重复向量化。
- `embedding_model` 或 `embedding_dim` 变化后，必须 `drop_collection` 后全部重新向量化。
- `index_version += 1`，所有文档改为 `pending` 并调度处理。
- 接口立即返回 `{"documents": 待处理的文档数}`。

修改知识库配置（`PUT /knowledge-bases/{kb_id}/config`）时，如果分块或向量化参数发生变化，不自动重建，在响应中返回 `"reindex_required": true`。前端在知识库配置保存成功后，提示"配置已修改，需要重建索引后生效"，并提供"立即重建"按钮调用该接口。

`embedding_model` 目前只支持 `.env` 中配置的模型（`EMBEDDING_MODEL`）。配置接口接收其他值时返回业务错误。`embedding_dim` 只允许 256、512、768、1024。

### 3.8 前端

文件：`app/src/pages/knowledge/` 下的页面和 `app/src/services/api/knowledge.ts`。

- 文档列表：有 `pending` 或 `processing` 的文档时，每 3 秒轮询刷新一次，全部结束后停止轮询；离开页面时清理定时器。显示 `progress` 进度条。
- 上传重复文件时显示后端返回的提示。
- 检索测试页：按第 3.5 节的新返回结构展示，显示耗时；混合检索时显示向量分数和 BM25 分数。
- 配置页：实现第 3.7 节的重建提示和按钮。
- 知识库详情页显示 `last_indexed_at`。

### 3.9 演示数据

扩展 `scripts/seed_demo.py`：

- 创建知识库"辰光平台使用手册"，并把 `docs/PROJECT_SPEC.md` 作为文档上传处理（走完整的上传和处理流程，而不是直接写库）。
- 幂等：已存在同名知识库时跳过；文档按 `content_hash` 去重。
- 交付说明中写明这一步实际消耗的向量化 token 数。

## 4. 测试

自动化测试不连接真实的 Milvus 和向量化接口：

- 为 `milvus_client` 提供一个内存实现 `FakeMilvus`（字典存向量，余弦相似度用 numpy 或纯 Python 计算，BM25 用简单的词频计算），通过依赖替换注入。
- 向量化使用假的客户端：根据文本哈希生成确定的向量。

用例：

1. 解析器：每种文件类型各一个小样例（测试中运行时生成，不要提交二进制文件），PDF 无文本时报指定错误，GBK 编码的 txt 能正确解码。
2. 分块：三种方法的边界情况（空文本、单个超长句子、重叠长度大于块长度时报参数错误、中英文混排）。
3. 完整流水线：上传 → 处理完成，`segments` 数量、文档和知识库计数、状态都正确，用量表有 `embedding_index` 记录。
4. 处理失败（解析异常、向量化异常）时，文档为 `failed` 且 `error_message` 是中文提示；重试后成功。
5. 重复上传同一文件被拒绝。
6. 重试或重建时，内容未变化的分段不会再次调用向量化（断言假客户端的调用次数）。
7. 修改 `embedding_dim` 后重建，collection 被删除并重新创建。
8. 三种检索策略：返回结果数量、排序、阈值过滤、分数范围符合第 3.5 节；跨两个知识库检索；Milvus 有而 MySQL 已删除的记录被跳过。
9. 编辑、删除分段后，FakeMilvus 中的数据同步变化。
10. 启动恢复：库里有 `processing` 状态的文档，调用恢复函数后被重新处理。
11. 同一文档并发调用两次 `process_document`，只处理一次。
12. 上传接口返回后，后台任务能查到刚上传的文档（验证提交顺序）。
13. 知识库状态在各种文档状态组合下计算正确。

live 测试（默认跳过）：

1. 连接真实 Milvus：建 collection、插入 3 条、三种策略检索、删除 collection。
2. 用真实向量化接口处理一份 300 字左右的 txt 文档并检索。

## 5. 不在本任务范围内

- 不做 OCR、图片、表格结构化、Excel 解析。
- 不做重排序模型（rerank）。
- 不做按文档的访问权限控制。
- 不改 Agent 相关代码（任务 05 会调用 `retrieve`）。

## 6. 验收

| # | 操作 | 期望 |
|---|---|---|
| 1 | `docker compose -f docker/docker-compose.yaml --project-directory . up -d` 后 `docker ps` | `cg-etcd`、`cg-milvus` 为 healthy，其他项目的容器状态不变 |
| 2 | `python -m alembic upgrade head` | 成功 |
| 3 | `python -m pytest -q` | 全部通过 |
| 4 | `python -m pytest -m live -q` | 全部通过 |
| 5 | `python -m scripts.seed_demo` | 知识库和文档处理完成，状态为 `ready` |
| 6 | 前端上传一份 PDF 和一份 Markdown | 进度条推进，最终为"已完成"，分段可查看 |
| 7 | 检索测试页用三种策略检索同一个问题 | 都返回结果，混合检索显示两种分数 |
| 8 | 修改分块大小并保存 | 出现重建提示，点击重建后文档重新处理完成 |
| 9 | 在处理过程中重启后端 | 重启后文档继续处理至完成 |
| 10 | 删除知识库 | Milvus 中对应 collection 消失 |
| 11 | `cd app && npx tsc -b` | 本任务改动的文件不新增类型错误 |

## 7. 交付说明

在 README 约定的内容之外，额外说明：

- Milvus 配置的参考链接；中文分词器是否可用。
- live 测试和演示数据实际消耗的向量化 token 数。
- 进程内后台任务方案的限制。
