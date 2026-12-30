# Agent-KB And Observation Model Loop

Use this reference when Alpha-FICC work requires knowledge retrieval, learning summaries, framework synthesis, observation models, model revision, or knowledge promotion.

## Principle

Alpha-FICC has three planes:

```text
Agent-KB = research cognition plane
Alpha-FICC data layer = governed market data plane
Agent runtime = interpreter and proposal engine
```

The stable loop is:

```text
Agent-KB Query
  -> EvidencePack
  -> ExtractedClaim
  -> KnowledgeFrameworkSpec
  -> ObservationModel
  -> Terminal Chart/Data Artifact
  -> V4 Observation/Revision
  -> V5 Digest/KnowledgePromotionProposal
```

Do not reduce this loop to a one-shot chart action.

## Agent-KB Root Rules

Agent-KB 根目录按平台解析，不能把 macOS 路径当成所有平台的唯一根。先用 `kb-preflight` 取得实际根和校验结果：

| 平台 | 根目录 |
| --- | --- |
| macOS | `/Users/lynch5mo/Work Documents/LLM/agent-kb`（硬锁，环境变量和放行参数都不能改变） |
| Android | `/storage/emulated/0/agent-kb`（Termux 旧 Python 报告 `linux` 时仍按 Android 识别） |
| Linux | 先取当前实例专用路径（Wanda 三个独立 clone：`/mnt/data/agent-kb-wanda-default`、`/mnt/data/agent-kb-wanda-finance`、`/mnt/data/agent-kb-wanda-writing`），再取 `~/agent-kb`、`/mnt/data/agent-kb` |

- 根优先级：`--kb-root` > `ALPHA_FICC_AGENT_KB_ROOT` > 当前实例专用路径 > 平台默认候选。自动候选取第一个通过全部校验的；显式指定的根不合格直接失败，不回退，也不回退 macOS 路径。
- 永久黑名单：原始路径与解析软链接后的路径，路径段含 `quarantine`、`agentworkspaces`、`fork-backup`、`agent-kb-fork`、`revert-backup` 之一即拒绝，任何参数不能放行。不要使用 `/Users/lynch5mo/AgentWorkspaces/Hammers/agent-kb`。
- 只读可用不等于可写：`acceptedRoot` 为 true 时可只读检索；`--allow-unverified-root` 只放行位置未知、远端不符、稀疏检出，放行后 `verifiedRoot` 为 false。`safeToWrite` 仅在根已验证、分支为 `main`、`instanceBinding` 为 `matched`、`gitStatusChecked` 为 true 且 `dirty` 严格为 `false` 时为 true，并且不代替写入授权。
- `dirty: null` 表示没有测量（跳过、失败、超时或根不存在），绝不能当作干净。Android 上 `--git-status auto` 默认跳过共享存储的全量 `git status`；需要时显式 `--git-status on`，默认超时 120 秒。
- 准备写入前，在 preflight 返回的实际根目录下运行：

```bash
cd "<accepted Agent-KB root>"
bash ops/scripts/agent_start.sh
```

只读任务不运行 pull、同步或写配置；`git pull --rebase origin main` 是单独授权的操作。若仓库有无关未暂存改动且 pull 被阻塞，报告阻塞并避免写入 KB 记录，不要 stash、reset 或 clean。

Layer semantics:

| Layer | Meaning |
| --- | --- |
| `raw/` | source intake only |
| `wiki/` | compiled knowledge |
| `write/` | drafting and user-facing articles |
| `outputs/` | reports, task summaries, audits, runtime records |

Default compilation is summary-first. Do not write compiled `wiki/` pages unless the required classification approval exists. Agent runtime usually creates proposals or output-layer records, not direct wiki facts.

## Retrieval Workflow

1. Run preflight. Check `acceptedRoot`, `verifiedRoot`, `platform`, `rootSource`, `instanceBinding`, `warnings` and `dirty` (do not treat `null` as clean):
   ```bash
   python3 skills/use-alpha-ficc-terminal/scripts/alpha_ficc_terminal.py kb-preflight
   ```
2. Search locally. The result includes `rootSource`, `verifiedRoot`, `kbHead` and `warnings`; use `kbHead` when answering read-only questions:
   ```bash
   python3 skills/use-alpha-ficc-terminal/scripts/alpha_ficc_terminal.py kb-search "黄金 实际利率 Money View" --domain finance --limit 8
   ```
3. Read the smallest relevant set of KB files.
4. Preserve source paths in the analysis.
5. Mark whether each source is a compiled summary, concept/entity/map, draft, or runtime output.

Preferred read order:

1. `wiki/summaries/<domain>/`
2. `wiki/concepts/<domain>/`
3. `wiki/entities/<domain>/`
4. `wiki/maps/<domain>/`
5. `write/drafts/` or `write/publish/` only when the user is asking about authored narratives
6. `outputs/` for runtime decisions, reports, audits, and prior task summaries

## Learning Summary Shape

Convert KB material into this compact structure:

```json
{
  "InternalKnowledgeSource": [
    {
      "source_id": "iks-short-name",
      "source_type": "agent_kb_summary",
      "title": "source title",
      "path": "<accepted-agent-kb-root>/wiki/summaries/finance/...",
      "snapshot_date": "2026-06-11"
    }
  ],
  "ExtractedClaim": [
    {
      "claim_id": "claim-short-name",
      "source_id": "iks-short-name",
      "statement": "可被终端数据观察或验证的一句话。",
      "confidence": "low|medium|high",
      "tags": ["gold", "real-rates"]
    }
  ]
}
```

Avoid vague summaries. Each claim should either inform a model variable, regime condition, invalidation condition, or user-facing narrative.

## Framework-To-Observation Model

Turn extracted claims into:

```json
{
  "KnowledgeFrameworkSpec": {
    "framework_id": "framework-topic-v1",
    "objective": "研究目标",
    "core_thesis": "核心框架",
    "claim_ids": ["claim-a"],
    "causal_links": [
      {
        "from": "REAL_RATE_10Y",
        "to": "GOLD_FUTURES",
        "direction": "negative_short_term",
        "logic": "实际利率上行提高黄金机会成本。"
      }
    ],
    "regime_conditions": [
      "健康多头：黄金上行、实际利率下行、美元走弱。",
      "outside money 重估：黄金上行但实际利率不降。"
    ]
  },
  "ObservationModel": {
    "watchVariables": ["fred:DFII10", "yfinance:GC=F", "fred:DTWEXBGS"],
    "watchWindow": {"start": "2025-01-01", "end": "2026-06-11"},
    "expectedDirection": "claim-specific",
    "validationPlan": "用 /api/comparison/current/chart-data 或 chart-datafeed series 检查方向、背离和 regime。",
    "invalidationConditions": [
      "黄金上涨完全由实际利率下行解释时，不支持 outside money 重估假设。"
    ],
    "chartPlan": {
      "seriesIds": ["yfinance:GC=F", "fred:DFII10", "fred:DTWEXBGS"],
      "formulaIds": [],
      "window": "3Y",
      "granularity": "D"
    }
  }
}
```

## Terminal Validation

After the observation model exists:

1. Search/select terminal series ids.
2. Fetch local-first chart data.
3. Generate or push a chart.
4. Add annotations only after real `workspaceId`/`panelId` are known.
5. Report whether the terminal evidence supports, contradicts, or leaves the KB-derived claim inconclusive.

Do not present a KB-derived framework as market-validated until terminal data has been checked.

## V4/V5 Persistence

Use V4 when an event or model observation should be tracked:

```text
ExternalEvidence
  -> SourceAssessment
  -> ImpactMapping
  -> ObservationTask
  -> ObservationRun
  -> ModelHealthDelta
  -> RevisionProposal
```

Use V5 when ongoing monitoring or operating cadence is needed:

```text
ModelWatchPolicy
  -> TriggerEvaluation
  -> AutonomousRunPlan
  -> AutonomousRun
  -> ModelHealthScore
  -> ResearchDailyDigest
  -> KnowledgePromotionProposal
```

Promotion remains proposal-only:

- `targetDomain`: one of `finance`, `ai`, `film`, `lifeos`, `knowledge`.
- `targetLayer`: usually `outputs` or `wiki_candidate`.
- `kbWriteMode`: `proposal_only`.
- Agent may create proposal, but operator/admin must accept/reject.

## Reporting

For research/model answers, include:

- KB sources used.
- Claims extracted.
- Framework or observation model generated.
- Terminal data/charts used for validation.
- What is supported, contradicted, or inconclusive.
- Whether any V4/V5 proposal was created, with ids.
- What was not written to KB and why.
