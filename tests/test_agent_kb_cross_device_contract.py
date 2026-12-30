import json
import hashlib
from pathlib import Path
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]
AGENT_KB_SKILL = ROOT / "skills/agent-kb-workflow/SKILL.md"
ANDROID_SKILL = ROOT / "skills/android-obsidian-self-hosted-git/SKILL.md"
EVALS = ROOT / "skills/agent-kb-workflow/evals/evals.json"
VERIFIER = ROOT / "skills/agent-kb-workflow/scripts/verify_output_batch.py"
MANIFEST = ROOT / "manifest.json"


class AgentKbCrossDeviceContractTest(unittest.TestCase):
    def test_agent_kb_skill_covers_managed_families_and_seven_instances(self):
        text = AGENT_KB_SKILL.read_text(encoding="utf-8")
        self.assertIn('version: "1.18.0"', text)
        self.assertIn("platforms: [linux, macos, windows, android]", text)
        self.assertRegex(text, r'description:\s*"?(Use when|仅用于)')
        for config_key in (
            "agentkb.hermesInstance",
            "agentkb.codexInstance",
            "agentkb.claudeInstance",
        ):
            self.assertIn(config_key, text)
        for instance_id in (
            "hermes-mac",
            "hermes-ubuntu-desktop",
            "hermes-vivo-mobile",
            "codex-mac",
            "codex-ubuntu-desktop",
            "claude-code-mac",
            "claude-code-ubuntu-desktop",
            "claude-code-omarchy-desktop",
            "pi-omarchy-desktop",
            "codex-omarchy-desktop",
            "deepseek-harness-omarchy-desktop",
            "wanda-default-omarchy-desktop",
            "wanda-finance-omarchy-desktop",
            "wanda-writing-omarchy-desktop",
        ):
            self.assertIn(instance_id, text)
        self.assertIn("agentkb.wandaInstance", text)
        for required in (
            "Each Wanda instance uses one complete, independent clone",
            "Do not share a clone between instances and do not use a git worktree",
            "bash ops/scripts/agent_finish.sh Wanda",
            "Direct writes become available only after `hub` has a writable channel",
        ):
            self.assertIn(required, text)
        self.assertNotIn("They are Inbox-Only", text)
        self.assertNotIn("Wanda clones are not writable, do not push", text)
        self.assertIn("| `Claude` | `claude-code-omarchy` | `omarchy` | `retired` |", text)
        self.assertIn("| `Claude` | `claude-code-ubuntu-ai-studio` | `ubuntu` | `retired` |", text)
        self.assertIn(
            "| `Claude` | `claude-code-omarchy-desktop` | `omarchy` | `active` | `agentkb.claudeInstance` |",
            text,
        )
        self.assertNotIn("claude-code-omarchy-desktop` is not registered", text)
        self.assertNotIn("runs only on Mac", text)
        self.assertNotIn("limited to Mac", text)
        self.assertIn("36 instances: 9 retired and 27 active", text)

    def test_agent_kb_skill_preserves_git_and_obsidian_boundaries(self):
        text = AGENT_KB_SKILL.read_text(encoding="utf-8")
        for required in (
            "ops/agents/legacy-report-baseline.json",
            "ops/scripts/configure_agent_instance.py",
            "ops/scripts/agent_finish.sh",
            "outputs/review/agent_task_summaries/<agent_family>/<instance_id>/",
            "Git-tracked",
            "Obsidian",
            "sync_pending",
            "Rebuild vault cache",
        ):
            self.assertIn(required, text)

    def test_agent_kb_skill_documents_output_safe_large_batch_protocol(self):
        self.assertTrue(VERIFIER.is_file())
        text = AGENT_KB_SKILL.read_text(encoding="utf-8")
        for required in (
            "a command exiting 0 with truncated or partial output is NOT complete proof",
            "one logical document per write",
            "bounded chunking with idempotent retries",
            "retry only failed pieces",
            "wc -l",
            "scripts/verify_output_batch.py",
        ):
            self.assertIn(required, text)
        sop = ROOT / "skills/agent-kb-workflow/references/series-compilation-sop.md"
        sop_text = sop.read_text(encoding="utf-8")
        for required in (
            "Output-Safe Large-Batch Protocol",
            "Byte-capped or structured single-line summaries",
            "Manifest + hash + required-section verification",
            "independently precomputed expected SHA-256",
            "chunk ledger",
            "chunk_id",
            "offset",
            "expected_size",
            "atomic replacement",
            "blind append retries",
            "idempotent",
            "~8K tokens",
            "~50 lines",
            "scripts/verify_output_batch.py",
            "schema_version",
            "expected_size",
            "required_sections",
            "--max-samples",
        ):
            self.assertIn(required, sop_text)
        self.assertNotRegex(sop_text, r"times out when its content payload exceeds")
        self.assertNotRegex(sop_text, r"verify with `wc -l` after each batch")

    def test_evals_include_report_identity_graph_and_output_safety_scenarios(self):
        payload = json.loads(EVALS.read_text(encoding="utf-8"))
        prompts = "\n".join(item["prompt"] for item in payload["evals"])
        expected = "\n".join(item["expected_output"] for item in payload["evals"])
        self.assertIn("hermes-vivo-mobile", prompts + expected)
        self.assertIn("codex-ubuntu-desktop", prompts + expected)
        self.assertIn("outputs", prompts + expected)
        self.assertIn("关系图谱", prompts + expected)
        self.assertIn("legacy", prompts + expected)
        self.assertIn("退出码是 0", prompts)
        self.assertIn("write_file 中途超时", prompts)
        self.assertIn("只重试失败片", expected)
        self.assertIn("SHA-256", expected)
        self.assertIn("独立预计算的 expected size/SHA-256", expected)
        self.assertIn("chunk_id/offset/expected-size/hash", expected)
        self.assertIn("原子替换", expected)

    def test_android_skill_uses_real_vault_discovery_and_instance_binding(self):
        text = ANDROID_SKILL.read_text(encoding="utf-8")
        self.assertIn('version: "1.1.0"', text)
        for required in (
            "/storage/emulated/0/agent-kb",
            "git rev-parse --show-toplevel",
            "git remote get-url origin",
            "core.filemode false",
            "hermes-vivo-mobile",
            "sync_obsidian_graph.sh",
            "Rebuild vault cache",
        ):
            self.assertIn(required, text)

    def test_manifest_versions_match_updated_skills(self):
        payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
        versions = {item["name"]: item["version"] for item in payload["skills"]}
        self.assertEqual("1.18.0", versions["agent-kb-workflow"])
        self.assertEqual("1.1.0", versions["android-obsidian-self-hosted-git"])
        self.assertEqual("1.1.0", versions["scanned-book-ocr"])
        self.assertEqual("1.1.0", versions["use-alpha-ficc-terminal"])

    def test_skill_packages_match_complete_source_directories(self):
        for skill_name in (
            "agent-kb-workflow",
            "android-obsidian-self-hosted-git",
            "scanned-book-ocr",
            "use-alpha-ficc-terminal",
        ):
            with self.subTest(skill_name=skill_name):
                source = ROOT / "skills" / skill_name
                expected = {
                    f"{skill_name}/{path.relative_to(source).as_posix()}":
                    hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in source.rglob("*")
                    if path.is_file()
                }
                with zipfile.ZipFile(ROOT / "dist" / f"{skill_name}.skill") as archive:
                    actual = {
                        name: hashlib.sha256(archive.read(name)).hexdigest()
                        for name in archive.namelist()
                        if not name.endswith("/")
                    }
                self.assertEqual(expected, actual)


    def test_kb_skills_align_with_learning_asset_gate_and_raw_disposition(self):
        skill_text = AGENT_KB_SKILL.read_text(encoding="utf-8")
        for required in (
            "learning_asset_contract_issues",
            "screenshots",
            "figures",
            "_template/assets/manifest.yaml",
            "raw-disposition",
            "compiled-legacy-review",
            "core.quotepath=false",
            "kb_raw_governance.py",
        ):
            self.assertIn(required, skill_text)

        lc_text = (ROOT / "skills/agent-kb-workflow/references/learning-collections-workflow.md").read_text(encoding="utf-8")
        for required in (
            "assets/screenshots/",
            "assets/figures/",
            "raw/courses/_template/assets/manifest.yaml",
            "raw/books/_template/assets/manifest.yaml",
            "learning_asset_contract_issues",
            "对象 YAML 字段",
            ".DS_Store",
            "持续学习工作区",
        ):
            self.assertIn(required, lc_text)

        sop_text = (ROOT / "skills/agent-kb-workflow/references/series-compilation-sop.md").read_text(encoding="utf-8")
        for required in (
            "learning_asset_contract_issues",
            "raw-disposition",
            "compiled-legacy-review",
        ):
            self.assertIn(required, sop_text)

        ocr_text = (ROOT / "skills/scanned-book-ocr/SKILL.md").read_text(encoding="utf-8")
        self.assertIn('version: "1.1.0"', ocr_text)
        for required in (
            "raw/books/_template/assets/manifest.yaml",
            "repo_path",
            "size_bytes",
            "created_by",
            "created_at",
            "learning_asset_contract_issues",
        ):
            self.assertIn(required, ocr_text)

        evals_payload = json.loads(EVALS.read_text(encoding="utf-8"))
        combined = "\n".join(item["prompt"] + "\n" + item["expected_output"] for item in evals_payload["evals"])
        for required in (
            "learning_asset_contract_issues",
            "assets/screenshots/",
            ".DS_Store",
            "compiled-legacy-review",
        ):
            self.assertIn(required, combined)

    def test_agent_kb_skill_declares_requires_kb_and_pairing_contracts(self):
        skill_text = AGENT_KB_SKILL.read_text(encoding="utf-8")
        self.assertIn('requires_kb: "c15fa6951d78262523617b1ea8a368c5c1c7906f"', skill_text)
        for required in (
            "ops/agents/skill-requirements.json",
            "ops/scripts/check_skill_sync.py",
            "wiki_asset_contract_issues",
            "<SKILL_ROOT>/scripts/verify_output_batch.py",
        ):
            self.assertIn(required, skill_text)

if __name__ == "__main__":
    unittest.main()
