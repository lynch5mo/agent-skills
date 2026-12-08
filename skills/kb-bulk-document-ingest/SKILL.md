---
name: kb-bulk-document-ingest
description: 大规模 PDF/文档系列（数十至数千篇）零截断采集、自适应 FlowLine 段落重排、图表与矢量 T 型账户提取、双引擎 L1 核对、分片并行撰稿、异模型抽检、防篡改冻结基线与单提交原子切换的完整方法论。用于向知识库批量重录入或首次批量入库大型研报/文章/文献合集；单篇普通问答、临时阅读或零散剪藏不触发。
---

# 知识库大规模文档批量采集与零截断重录入方法论

本 Skill 沉淀自生产级大规模知识库重录入实践（付鹏 1,137 篇 + 智堡 1,397 篇 + Zoltan Pozsar 69 篇，累计 2,603 篇、近万张图表/T 型账户资产、零内容丢失、零断链、零回归），提供一套可复制、可审计、可回滚的端到端工程流水线与内置可执行模块。

---

## 一、进出方式与工作区边界（Inputs / Staging / Outputs）

### 1. 输入（In）
- **Canonical KB 唯一正式库**：操作前先校验 `pwd` 与 `git rev-parse --show-toplevel` 为正式库路径，执行 `git pull --rebase origin main` 与 `git status --short --branch`（不自动 stash/reset/覆盖他人未追踪文件）。
- **只读原料目录**：`raw/inbox/<系列>/`（绝不修改原始 PDF）。
- **词表白名单**：从正式库 `wiki/entities/<domain>/` 与 `wiki/concepts/<domain>/` 实时导出 `whitelist.json`。
- **Schema 与门禁**：先读 `schema/`、`ops/scripts/kb_raw_governance.py`、`ops/scripts/openclaw_lint.sh`、`ops/scripts/openclaw_ingest.sh`，确认 `collection` 合法枚举、报告契约（`agent-report-v2`）、`raw-disposition` 月目录与二值枚举（`schema/ingest_contract.md` §11：`deferred`、`compiled-legacy-review`）及 `new_violations` / `learning_asset_contract_issues` 双退出码 3 门禁（`schema/lint_contract.md` §4–§6）。

### 2. 过程隔离（Staging）
- 全量抽取、撰稿、装配与初验一律在**仓外非 git 暂存目录** `~/Work Documents/LLM/<series>-staging/` 完成，严禁在正式库产生半成品或新建正式库副本：
  ```text
  <series>-staging/
  ├── _meta/                          # 盘点、whitelist.json、audit_verdict.json、baseline.jsonl
  ├── _shards/                        # 每片 20–25 篇的 shard_XX_meta.json + shard_XX_authored.jsonl
  ├── raw/inbox/<系列>/_prepared_md_v2/
  ├── wiki/assets/<series>/           # 按 page_id 分目录存放 .webp 图表/T型账户
  └── wiki/summaries/<domain>/        # 装配完成的摘要页
  ```
- 仅在 Phase 4 干跑演练时于 `/private/tmp/` 建一次性本地克隆副本，真实复制文件演练后清理。

### 3. 输出（Out）
- **单提交原子切换（1 commit）**：在正式库单次提交中同步完成「增新 `_prepared_md_v2` + 增新 `wiki/assets/<series>/` + 增新 `wiki/summaries/<domain>/` + 删经守卫核验的旧页 + 改写全库入链 + 重建专题地图 + 补齐审批与任务报告」，保证随时可整包 `git revert`。
- **只读验证基线 Tag**：如 `<series>-verify-v1`，用于只读 `git worktree` 独立对账。
- **程序归档**：可复用脚本归档至 `raw/software/document-ingest-tools/<series>/`（不触发 `openclaw_lint.sh` 的原料扫描）。
- **推送红线**：默认仅本地落盘；仅在用户明确要求推送时，才于全门禁通过后 `commit` + `push`，并明确汇报变更文件数、是否已推主库及未触碰的既有文件。

---

## 二、核心原则（5 条铁律）

1. **仓外暂存隔离**：准备态与正式库严格分离，正式库只在最后一步原子切换。
2. **自适应重排 + 双引擎 L1 零截断**：正文强制用内置 `scripts/pdf_flowline_reflow.py` 重排为标准 Markdown 自然段，并用两套独立引擎（`pymupdf` vs `pdftotext -layout`）交叉核对字符覆盖率。
3. **图表与矢量 T 型账户原位落盘**：高信息量图表、表格与矢量密集页（`drawings >= 35`）按页渲染 `.webp` 并原位嵌入，校验 0 缺失、0 孤儿。
4. **生产与验收严格异模型独立**：撰稿模型 ≠ 异模型事实抽检 ≠ 机械质检 ≠ 技术终签（架构狮）/ 不可逆审议（老法师）。
5. **可执行化复用**：关键防错逻辑必须固化为脚本与机械门禁，不靠口头记忆。

---

## 三、五阶段标准流水线

### Phase 0：盘点、口径与基线准备
1. **源目录全量盘点**：统计 PDF 总数、总页数、空白/扫描件（文本 `<100` 字符）、超长文清单与历史旧页清单。
2. **元数据规范化**：
   - **日期优先级**：文件名明确日期 → 首页英/中文出版日 → 演讲日 → `unknown`（严禁伪造日期）；
   - **规范标题**：纯编号文件（如 `GMN1.pdf`）从首页提取真实标题并清洗路径非法字符；
   - **规避 Schema 冲突**：若 `collection` 仅限 `course|reading`，系列分组用独立字段（如 `<series>_subseries`），绝不硬塞 `collection`。
3. **导出精确白名单**：生成 `whitelist.json`，撰稿阶段仅允许精确命中表内实体/概念名。

### Phase 1：分层 Pilot 试跑与口径定标
- 抽取 20–25 篇分层样本（覆盖各子系列、长/短文、中/英文、多图/矢量图、无日期边界），跑通「抽取 → 段落重排 → 撰稿 → 装配 → 硬换行与格式门禁 → 异模型逐篇精审 → 人工过目样本页」，锁定全部字段与版式后再扩全量。

### Phase 2：全量抽取与分片并行撰稿
1. **全量抽取（`prepare`）与 L1 核对**：
   - **强制复用内置 `scripts/pdf_flowline_reflow.py`**（`estimate_doc_metrics` + `reflow_page` / `reflow_pdf`），按每份 PDF 自适应估算正文行距 `r_line`（25% 分位数），无损合并段内折行（中文无缝拼接、英文单空格拼接，保留标题、列表、目录引导点与缩进新段）；严禁使用原始 `page.get_text("blocks")` 按 `\n\n` 拼接，也严禁写死固定行距阈值；
   - 位图过滤小图标/横幅（`<180×120` 或长宽比 `>8` / `<0.12`），无位图但矢量路径密集页（`drawings >= 35`）整页高 DPI 渲染 `.webp`；
   - 每页保留 `<!-- page: N -->` 锚点，计算 `source_sha256`、`prepared_sha256`、`excerpt_norm_sha256`，与 `pdftotext -layout` 做 L1 覆盖校验；
   - 抽取完毕必须执行 `scripts/pdf_flowline_reflow.py lint-md <_prepared_md_v2>`，校验 `blocks_with_hard_single_nl == 0`。
2. **分片并行撰稿（20–25 篇/片）**：
   - 拆分 `shard_XX_meta.json`，多路并行撰稿；每完成 5 篇即追加落盘 JSONL 并即时跑校验器，防止长上下文退化或中途丢进度；
   - `page_id`、`excerpt_norm_sha256`、`content_class` **必须由脚本从 meta 注入**，严禁手抄；
   - 机械校验 7 字段：摘要 150–300 字、要点 4–7 条且单条 35–90 字、实体/概念 100% 命中白名单、零平台宣传语（与 `openclaw_lint.sh` 正则对齐）、零 Markdown 标题/加粗残留。
3. **合批装配与增量门禁**：每完成 1 批即合批装配并跑结构/资产门禁，发现问题当批止损。

### Phase 3：异模型事实抽检与防篡改冻结基线
1. **异模型分层抽检**：
   - 大体量系列分层抽样（如译文 ≥ 60 篇 + 每栏目 ≥ 5 篇；中小系列抽 25%–30%），逐篇对照同页 `## 原文摘录` 核查**数字量级（严防 10 倍错）、分母、方向与归因**；
   - 全部 `MUST_FIX` 与明确事实类 `RECOMMENDED` 必须修补重建并复验至 `PASS`。
2. **防篡改冻结基线（大体量/T4 必做）**：
   - 生成冻结 `spec.json` + `baseline.jsonl` 并打只读 tag（`<series>-verify-v1`）；
   - 验证器从只读 `git worktree` 运行，检测主工作区验证文件漂移（`SPEC_TAMPERED`）并跑通 10 类变异测试 100% 检出 + 连续两次输出逐字节一致。

### Phase 4：T4 原子切换、清旧与终验推送
1. **清旧四重守卫清单（`legacy_manifest.json`）**：
   - 每条待删旧页必须同时满足：① 历史 `task_id` 匹配；② `sources[0]` 属于目标目录前缀；③ 源 PDF 存在于新 `baseline.jsonl`；④ 删除前逐条核验 `git ls-tree HEAD` blob SHA；
   - 空白源/缺源页显式标记 `KEEP_SOURCE_BLANK`，绝不误删。
2. **一次性副本全量演练**：
   - 在 `/private/tmp/` 本地克隆副本中真实复制文件（不用符号链接），使用 `-c core.quotepath=false` 与 `GIT_LITERAL_PATHSPECS=1 git add --pathspec-from-file=...` 演练单 commit 切换，验证 `--no-renames --name-status` 与预期清单逐字节一致。
3. **前置合规与终验推送**：
   - 若关闭旧自动化入库规则（如 `schema/source-preapproval.yaml` 改 `inactive`），必须同步在 `schema/CHANGELOG.md` 登记；
   - 补齐人工批准的分类审批（`approved: yes`）与 `agent-report-v2` 任务摘要/活动日志；若存在需留存豁免而非编译的旧 `_prepared_md/` 原料，按 `schema/ingest_contract.md` §11 写入 `raw/manifests/<YYYY-MM>/raw-disposition-<task-id>.md`（仅允许 `deferred` 或 `compiled-legacy-review`），默认 `openclaw_ingest.sh` 与 `openclaw_lint.sh` 将同步跳过；
   - 正式单 commit 切换后，在**已提交状态**上跑齐全部终验门（`openclaw_lint.sh` + 全 `wiki/` 断链脚本 + 既有系列回归 + 全部单测 + 变更清单比对），全绿后方可推送；任一门不过即刻 `git reset --keep HEAD~1` 或 `git revert`。

---

## 四、可复制的核心成功经验

1. **制备与切换解耦**：仓外全量制备 + 冻结验证基线 + 单提交原子切换，把风险锁在最后 1 分钟且 100% 可回滚。
2. **分片并行 + 脚本注入 + 5 篇增量校验**：每片 20–25 篇并发，元字段脚本注入、每 5 篇落盘自检，零手抄错、零长上下文崩坏。
3. **自适应 FlowLine + 双引擎 L1 + 矢量 T 型账户渲染**：中英文排版通吃、零截断、金融研报核心图表与 T 型账户完整留存。
4. **严格异模型流水线**：笔杆子撰稿 → 小备胎事实抽检 → 质检员机械门禁 → 架构狮终签 / 老法师 T4 审议，多轮真实拦下隐蔽硬伤。
5. **只读 worktree + 变异测试**：防止验证脚本被顺手改绿，用 10 类变异证明验收门真能抓错。
6. **把经验做成代码而非口号**：把最易复发的 PDF 段落重排与硬换行检查封装为 Skill 内置脚本，后续任务直接 `import` 或 CLI 调用。

---

## 五、曾出现的真实纰漏与机械避坑表

| # | 真实纰漏 | 造成的后果 | 机械防呆措施 |
|---|---|---|---|
| 1 | 跳过 FlowLine 直接 `get_text("blocks")` 按 `\n\n` 拼接 | 中文句中插空行、英文每行硬折行（12,839 处） | 强制调用内置 `scripts/pdf_flowline_reflow.py` + `lint-md` 校验 `blocks_with_hard_single_nl == 0` |
| 2 | `CJK_CHAR_RE` 误收中英文共用的弯引号 `“”‘’` | 英文引号后粘连缺空格（如 `BIS”component`） | 仅匹配 `[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]`，排除弯引号与破折号 |
| 3 | 沿用固定行距阈值 `ratio <= 1.9` | 英文瑞信 GMN 段距 `1.69–1.90` 被整页粘连 | 按每份 PDF 25% 分位数自适应估算 `r_line`，上限 `min(r_line*1.24, r_line+0.32)` |
| 4 | 入库/lint 正则不支持引号内撇号 `'` 与 `prepared_source:` | 切换后数千份原料被误判未编译、触发重复入库 | 升级四分支 `COMPILED_SOURCE_RE`（双引号允许 `'`、单引号允许 `"`、反引号、无引号）并补单测 |
| 5 | 改 `schema/source-preapproval.yaml` 漏登 `CHANGELOG` | 违反 KB Schema 规则被终签拦回 | 任何 `schema/` 改动同步在 `schema/CHANGELOG.md` 顶部登记 |
| 6 | 新文件名含空格或括号 `(...)` 未包尖括号 | Markdown 在首个 `)` 截断成真断链 | 改写链接统一用 `](<../../summaries/...md>)`，并跑全 `wiki/` 专用断链脚本 |
| 7 | 长文撰稿偶发 10 倍数字量级错（逾 100 亿 vs 逾 1000 亿） | 事实错误进入知识库 | 异模型抽检必逐篇对照同页原文摘录核对数字量级、分母、方向与归因 |
| 8 | 仅按 `task_id` 删旧或重绘地图波及他系列 | 误删空白源页或覆盖既有专题地图 | 清旧四重守卫 `legacy_manifest.json` + 核验非目标系列地图 `git diff == 0` |
| 9 | 中文路径默认八进制转义 & 报告缺 `agent-report-v2` 字段 | 路径比对失败、`agent_report_contract_issues > 0` | 全程 `-c core.quotepath=false` + `GIT_LITERAL_PATHSPECS=1`，提交前必跑 `openclaw_lint.sh` |

---

## 六、内置可复用模块与参考脚本

### 1. 本 Skill 内置开箱即用模块
- `scripts/pdf_flowline_reflow.py`：自适应 `FlowLine` 中英文 PDF 段落重排与硬换行门禁（无硬编码路径，支持 Python `import` 或 CLI 直接运行）：
  ```bash
  # 单份 PDF 抽取并重排为标准 Markdown
  uv run --with pymupdf scripts/pdf_flowline_reflow.py extract input.pdf -o output.md

  # 批量检查 _prepared_md_v2 是否残留段内硬换行
  uv run --with pymupdf scripts/pdf_flowline_reflow.py lint-md /path/to/_prepared_md_v2
  ```

### 2. 生产级全套参考实现
完整流水线脚本已归档于 Agent-KB 主库 `raw/software/document-ingest-tools/`（含 `wisburg/`、`phase4_switch/`、`zoltan/` 与 `README.md`）。
