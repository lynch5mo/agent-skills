# lynch5mo Agent Skills

这是 lynch5mo 全部自建 Agent Skill 的公开分发仓库。当前收录 12 个 Skill，分为核心业务、专项辅助、设备与运维三组。每个 Skill 都可以独立安装，适合 Codex、Claude Code、Hermes，以及能够从 GitHub 读取 `SKILL.md` 的其他 Agent。

## 核心业务 Skills

| Skill | 主要用途 |
|---|---|
| `agent-kb-workflow` | Agent-KB 摄入、编译、检索、学习管理，以及 Codex/Claude/Hermes 跨设备实例报告收口 |
| `use-alpha-ficc-terminal` | Alpha-FICC 金融终端、当前图表上下文、图表数据、推图、标注和 V4/V5 Research OS |
| `film-skill` | Agent-KB 剧本项目、Scrivener 导入导出、分场审计、格式检查和受控改稿 |

`agent-kb-workflow` 同时承担知识库学习工作流；课程/阅读管理不是一套相互竞争的独立主 Skill。

## 专项辅助 Skills

| Skill | 主要用途 |
|---|---|
| `course-series-translation` | 按既有中文课程风格翻译后续课时 |
| `pay-peng-video-transcription` | 付鹏系列音视频 Whisper 转写与 Markdown 整理 |
| `pdf-to-markdown-conversion` | PDF 文本与图片转换为 Markdown |
| `scanned-book-ocr` | 扫描书 OCR（MinerU）、页锚点 Markdown、分章与配图原位回填，图表留、照片装饰剔除 |
| `kb-bulk-document-ingest` | 大规模 PDF/文档系列零截断采集、图表/T 型账户提取、双引擎 L1 核对、分片并行撰稿、异模型抽检、防篡改冻结基线与单提交原子切换方法论 |
| `boe-paper-download` | 英格兰银行 Quarterly Bulletin 和论文下载 |
| `teaching-video-explainer` | 中文教学动画视频制作（单文件 HTML + GSAP + Neural TTS） |

## 设备与运维 Skills

| Skill | 目标系统与主要用途 |
|---|---|
| `android-obsidian-self-hosted-git` | Android、Termux、Obsidian 复用同一 Vault、直接 Git、设备绑定与图谱策略 |
| `android-termux-development` | Termux 软件安装、Python 包兼容、进程与 APK 管理 |

## 安全边界

公开仓库只包含 Skill 指令、references、scripts、templates 和可安装包，不包含：

- 密码、token、私钥、cookies 或认证文件；
- NAS、服务器、终端或知识库中的用户数据；
- 电影、课程、书籍、视频或音频正文；
- Agent 对话、运行日志、数据库或备份；
- 本机 `.env`、SSH 配置或 secret store。

这些 Skill 面向 lynch5mo 的工作流和设备拓扑。安装后的 Agent 必须核对主机、路径、挂载、容器、API 版本和凭证位置，不得把文档中的历史值当作当前事实。认证信息只能由本机私密配置提供。

## 从 GitHub 安装单个 Skill

```bash
git clone --depth 1 https://github.com/lynch5mo/agent-skills.git
cd agent-skills
```

将 `<skill-name>` 替换为上表中的名称。

### Codex

```bash
mkdir -p "$HOME/.codex/skills/<skill-name>"
cp -R "skills/<skill-name>/." "$HOME/.codex/skills/<skill-name>/"
```

### Claude Code

```bash
mkdir -p "$HOME/.claude/skills/<skill-name>"
cp -R "skills/<skill-name>/." "$HOME/.claude/skills/<skill-name>/"
```

### Hermes

```bash
mkdir -p "$HOME/.hermes/skills/<skill-name>"
cp -R "skills/<skill-name>/." "$HOME/.hermes/skills/<skill-name>/"
```

如果 Hermes 使用独立 profile，则复制到该 profile 的 `skills/<skill-name>/`。安装后启动新会话，让 Agent 重新加载 Skill metadata。

## `.skill` 安装包

每个 Skill 都在 `dist/` 下提供独立安装包：

```text
dist/<skill-name>.skill
```

支持 `.skill` 导入的 Agent 可以直接下载对应文件。压缩包内包含一个以 Skill 名命名的顶层目录，以及该 Skill 所需的 references、scripts 和 templates。

## 让 Agent 自行安装

```text
从 https://github.com/lynch5mo/agent-skills 安装 skills/<skill-name>。
先读取仓库 README 和目标 SKILL.md，按当前 Agent 的原生 Skills 目录安装完整目录；
不要读取、复制或输出任何本机认证信息，安装后验证 SKILL.md 及配套 references/scripts 可发现。
```

## 更新

更新仓库后，用新的完整 Skill 目录替换旧目录。不要只复制 `SKILL.md`；`references/`、`scripts/`、`templates/` 和 `agents/` 必须一起更新。

完整清单与版本见 [`manifest.json`](manifest.json)。
