"""Verify gcp-launchpad structure, scripts, schemas, workflows, and prose hygiene."""

import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import suite_doc_contract

REPO_ROOT = Path(__file__).resolve().parent.parent

SKIP_DIRS = frozenset({
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".venv",
})

SKIP_FILES = frozenset({
    ".DS_Store",
    "platform-context.json",
    "00_linked.auto.tfvars.json",
})

BINARY_EXTENSIONS = frozenset({
    ".webp",
    ".gif",
    ".png",
    ".jpg",
    ".jpeg",
})

REQUIRED_FILES = (
    "LICENSE",
    "CODEOWNERS",
    ".gitignore",
    "Makefile",
    "README.md",
    "QUESTIONNAIRE.md",
    "AGENTS.md",
    "CLAUDE.md",
    "assets/cloud-city-launchpad.webp",
    "assets/cloud-city-org-scanner.png",
    "docs/01-end-to-end-operational-playbook.md",
    "docs/02-template-documentation-standard.md",
    "docs/03-org-completeness-scanner-design.md",
    "examples/platform-context.greenfield.json",
    "examples/platform-context.brownfield.json",
    "scripts/preflight-check.sh",
    "scripts/setup-github.sh",
    "scripts/generate-brownfield-link.py",
    ".agents/skills/route-architecture/SKILL.md",
    ".agents/skills/brownfield-bridge/SKILL.md",
    ".github/workflows/ci.yml",
    "scripts/audit-suite-uniformity.py",
    "tests/suite_doc_contract.py",
    "tests/test_launchpad_integrity.py",
)

CANONICAL_README_H2_SECTIONS = suite_doc_contract.CANONICAL_README_H2_SECTIONS

# SHA-256 digests of normalized lowercase forbidden customer/internal tokens.
FORBIDDEN_TOKEN_SHA256 = frozenset({
    "28a6c9ad99acc2abeef4831da37cf37001345f05fa7327562ee4a9b167019b04",
    "bf2e17a1a6bc6728a531b1f29fc3e9344836b4ee2dbc4826d52e7fad1ab903b4",
    "a1ff4908fbe5168909d20652cd786c91f25e62668cb7704e00b76b48bbd77061",
    "39c55727348dc27b1dfcca0c18ef5b993b5c5d05c35e84dda10667ffbf4901dd",
    "b39879ae27ef3ea552c5b1ef0d2e27d31e1e86fd9000f8e790efac1d4d66993b",
    "f7bed5a9de858cf4a466529421cb2394beafac86339684ef34b831877a0ae5d9",
    "cfb193f5ee1e7027fe5cfaaac3069069112470cd1de7dde83c109cfadd078f5a",
    "7ce3b7e784772b32867cef471271a3ddf571d4197f8e0a948d9106fa8470b2fe",
    "d43e610ed1d8b1bdf2fc1d636d5db802e331d6c3e8467e65f26b1ed874f5ad55",
    "05bc6fa1ff0770f5de13c86f1d27418c938adea2dac09bf99680e8c31bf89c1c",
    "8d2d5be141e37e13f3eaa4a427c1c998eb2f3f9d66d22bb85322e4f5e1cc65f5",
    "ff395a42edbe5317b427b2d700de5be8c6452880ba9a46f66391de6907b887b2",
    "bcaeb7aaf13db3381e1c0c07ca7d7c9e0b58bb1a77aa177c420d9ddc1f42b72f",
    "eadba710424a7ccf76ee3a5b175ea916c5095c23e0c9eb73cd06e0bd391a88de",
    "ea3b268fa7164cf31bb5a5b7d5a70a1da3411e7d2bb36734dca05bd4d97e611d",
    "fc3fcf326138c3a556919d0e9e38100c7f3d8ead8a6a2f2b80af0bb3bc3e7ad7",
    "d4d98d8e8d9d1caf68c53b512ffa9add380e62dde5437cf9a3dec954b87e4bd1",
    "8aabce2e29396d5ce7e7ff8a0c76829c638938d3dd86642dfa8d4f7850492673",
    "159bc6a26ae434afaf52019da41182f185220ad04d4a330e4cd42c631f58adf8",
    "49abed4953748a8a9a8295f28fe864af4ce0d856e0fa9f69ee1a4463cb246239",
    "13ed7955a8035437bf820cb1d940b7c222b86030834d0aecf9333acfa50735b4",
    "4e41237f5f263ce5dc9566a6ba831e3b732297c006415ec51c16b440d4e7c962",
    "b0b70f066e82230c9ae95610a7aeec44a28f8cf4c6d2edb1e4e231027055469f",
    "d599e93c589788ef7cf53ec1c648cc1c64244ce66b8d1785aa5b7293a8d97a68",
    "42db212c2a8ab6fe26978fadcba7c6f3c8c9ae7a81a7af34930ca174fede649b",
    "4c77cac1139b0f6d8f1811079c7e14daf82696b71a8804722e9fc44a509c1fc4",
    "188e6a694d69c6728ad7ea2ba5b5553dda27478b1bc2e4bb7cc50850280742bd",
    "c4c86be45204a944b7d1ffe6d5adec4f8bdfb7784b45b6c24d78f6e3ed9bccca",
    "133937e4fbee1a2cc88b809af2ff3ff8a964a8f4c6cd5996af6d49b10c50d203",
})

LEAKED_IDENTIFIERS = (
    "/usr/local/" + "google/home/",
    "@" + "google.com",
    ".c.googlers." + "com",
)

SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:[A-Z]+ )?" + r"PRIVATE KEY-----"),
    re.compile(r"\bAK" + r"IA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh" + r"p_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAI" + r"za[0-9A-Za-z_-]{35}\b"),
)

TWELVE_DIGIT_RE = re.compile(r"\b\d{12}\b")
BILLING_ID_RE = re.compile(r"\b(?!000000-000000-000000\b)[0-9A-F]{6}-[0-9A-F]{6}-[0-9A-F]{6}\b")
DEPRECATED_MODEL_RE = re.compile(
    r"\b(?:gemini[- ]?(?:1\.0|1\.5|2\.0|2\.5)|claude[- ]?3|gemma[- ]?2)\b",
    re.IGNORECASE,
)

MOCK_MARKERS = (
    "mock_" + "success",
    "dummy_" + "payload",
    "fake_" + "output",
)

BANNED_AI_WORDS = (
    "del" + "ve",
    "navi" + "gate",
    "fos" + "ter",
    "cham" + "pion",
    "stream" + "line",
    "ele" + "vate",
    "har" + "ness",
    "orches" + "trate",
    "illu" + "minate",
    "tran" + "scend",
    "demy" + "stify",
    "emb" + "race",
    "un" + "lock",
    "tape" + "stry",
    "testa" + "ment",
    "bea" + "con",
    "re" + "alm",
    "land" + "scape",
    "para" + "digm",
    "syn" + "ergy",
    "fa" + "cet",
    "nua" + "nce",
    "corner" + "stone",
    "jour" + "ney",
    "blue" + "print",
    "para" + "mount",
    "multi" + "faceted",
    "vib" + "rant",
    "piv" + "otal",
    "hol" + "istic",
    "cru" + "cial",
    "compre" + "hensive",
    "meti" + "culous",
    "dyn" + "amic",
    "pro" + "found",
    "intr" + "icate",
    "further" + "more",
    "more" + "over",
    "in " + "conclusion",
    "at its " + "core",
    "it is worth " + "noting",
    "impor" + "tantly",
    "in " + "summary",
    "ulti" + "mately",
)

EMOJI_PATTERN = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]")
SECTION_SYMBOL = "\u00a7"
BULLET_PREFIX_RE = re.compile(r"^(?:[-*]|\d+\.)\s+")
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
ABBREV_DOT_RE = re.compile(r"\b(e|i)\.g\.", re.IGNORECASE)
TABLE_SEP_CELL_RE = re.compile(r"^:?-{3,}:?$")
WORD_TOKEN_RE = re.compile(r"[A-Za-z0-9_'-]+")


def _strip_md_links(text: str) -> str:
    return MD_LINK_RE.sub(r"\1", text)


def _iter_repo_files() -> list[Path]:
    files: list[Path] = []
    for path in sorted(REPO_ROOT.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.name in SKIP_FILES:
            continue
        if path.name.endswith((".tfstate", ".tfstate.backup")) or ".tfstate." in path.name:
            continue
        if path.suffix.lower() in BINARY_EXTENSIONS:
            continue
        files.append(path)
    return files


def _extract_markdown_sentences(text: str) -> list[str]:
    lines = text.splitlines()
    in_code = False
    in_frontmatter = False
    prose_blocks: list[str] = []
    current_para: list[str] = []

    def flush_para() -> None:
        if current_para:
            prose_blocks.append(" ".join(current_para))
            current_para.clear()

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if idx == 0 and stripped == "---":
            in_frontmatter = True
            continue
        if in_frontmatter:
            if stripped == "---":
                in_frontmatter = False
            continue
        if stripped.startswith("```"):
            flush_para()
            in_code = not in_code
            continue
        if in_code:
            continue
        if not stripped or stripped.startswith(("#", "|", "---", "<picture", "</picture", "<source", "<img", "![")):
            flush_para()
            continue
        if stripped.startswith(">"):
            stripped = stripped.lstrip("> ").strip()
            if not stripped or stripped.startswith("[!"):
                flush_para()
                continue
        stripped = _strip_md_links(stripped)
        if BULLET_PREFIX_RE.match(stripped):
            flush_para()
            current_para.append(BULLET_PREFIX_RE.sub("", stripped).strip())
            continue
        current_para.append(stripped)

    flush_para()

    sentences: list[str] = []
    for block in prose_blocks:
        masked = ABBREV_DOT_RE.sub(lambda m: f"{m.group(1)}<DOT>g<DOT>", block)
        for part in re.split(r"[.!?](?:\s+|$)", masked):
            cleaned = part.replace("<DOT>", ".").strip()
            if cleaned:
                sentences.append(cleaned)
    return sentences


def _extract_markdown_table_cells(text: str) -> list[str]:
    lines = text.splitlines()
    in_code = False
    in_frontmatter = False
    cells: list[str] = []
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if idx == 0 and stripped == "---":
            in_frontmatter = True
            continue
        if in_frontmatter:
            if stripped == "---":
                in_frontmatter = False
            continue
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not stripped.startswith("|"):
            continue
        raw_cells = [c.strip() for c in stripped.strip("|").split("|")]
        if raw_cells and all(TABLE_SEP_CELL_RE.match(c) for c in raw_cells if c):
            continue
        for cell in raw_cells:
            cleaned = _strip_md_links(cell).strip()
            if cleaned:
                cells.append(cleaned)
    return cells


class LaunchpadIntegrityTest(unittest.TestCase):
    """Validate structure, agent docs, scripts, examples, CI, and anti-leak rules."""

    def test_required_files_and_no_catalog_yaml(self) -> None:
        for rel in REQUIRED_FILES:
            with self.subTest(file=rel):
                self.assertTrue((REPO_ROOT / rel).is_file(), f"Missing {rel}")
        self.assertFalse(
            (REPO_ROOT / "catalog.yaml").exists(),
            "catalog.yaml must not exist; README.md is the single catalog",
        )

    def test_gitignore_patterns(self) -> None:
        gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for entry in (
            "platform-context.json",
            "terraform.tfvars",
            "*.auto.tfvars",
            "*.auto.tfvars.json",
            ".cm_project",
        ):
            with self.subTest(entry=entry):
                self.assertIn(entry, gitignore)
        for forbidden in ("*.tfvars", "*.tfvars.json"):
            self.assertNotIn(forbidden, gitignore)

    def test_readme_canonical_ten_sections(self) -> None:
        violations = suite_doc_contract.validate_repo_suite_contract(
            REPO_ROOT, "gcp-launchpad"
        )
        self.assertEqual(violations, [], "\n".join(violations))
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("\n# GCP Launchpad\n", readme)
        h2_sections = [
            line.strip() for line in readme.splitlines() if line.startswith("## ")
        ]
        self.assertEqual(h2_sections, CANONICAL_README_H2_SECTIONS)
        for required_link in (
            "QUESTIONNAIRE.md",
            "docs/01-end-to-end-operational-playbook.md",
            "docs/02-template-documentation-standard.md",
            "docs/03-org-completeness-scanner-design.md",
            "LICENSE",
        ):
            with self.subTest(link=required_link):
                self.assertIn(required_link, readme)

    def test_agent_instructions_align_and_roadmap_naming(self) -> None:
        required_refs = (
            "README.md",
            "QUESTIONNAIRE.md",
            "docs/01-end-to-end-operational-playbook.md",
            "docs/02-template-documentation-standard.md",
            "docs/03-org-completeness-scanner-design.md",
            "platform-context.json",
            "scripts/preflight-check.sh",
            "scripts/generate-brownfield-link.py",
            "route-architecture",
            "brownfield-bridge",
            "--private",
            "gcp-foundation",
            "gcp-data-ingestion",
            "gcp-data-medallion",
            "gcp-data-science",
            "gcp-webapp",
            "gcp-adk-agent",
        )
        for doc_name in ("AGENTS.md", "CLAUDE.md"):
            content = (REPO_ROOT / doc_name).read_text(encoding="utf-8")
            with self.subTest(doc=doc_name):
                for ref in required_refs:
                    self.assertIn(ref, content, f"{doc_name} missing {ref}")
        self.assertFalse((REPO_ROOT / "GEMINI.md").exists(), "GEMINI.md must not exist")

        stale_roadmap_name = "gcp-webapp-" + "ha"
        for path in _iter_repo_files():
            text = path.read_text(encoding="utf-8", errors="ignore")
            self.assertNotIn(
                stale_roadmap_name,
                text,
                f"Use gcp-webapp instead of {stale_roadmap_name} in {path}",
            )

    def test_skills_have_valid_frontmatter(self) -> None:
        for skill_name in ("route-architecture", "brownfield-bridge"):
            skill_path = REPO_ROOT / ".agents" / "skills" / skill_name / "SKILL.md"
            text = skill_path.read_text(encoding="utf-8")
            with self.subTest(skill=skill_name):
                self.assertTrue(text.startswith("---\n"))
                parts = text.split("---\n", 2)
                self.assertGreaterEqual(len(parts), 3)
                frontmatter = parts[1]
                self.assertRegex(
                    frontmatter,
                    rf"(?m)^name:\s*{re.escape(skill_name)}\s*$",
                )
                self.assertRegex(frontmatter, r"(?m)^description:\s*.+$")

    def test_example_contexts_match_schema(self) -> None:
        required_keys = {
            "schema_version",
            "adoption_mode",
            "compliance_profile",
            "team_size_tier",
            "github_plan",
            "selected_templates",
            "primary_region",
            "dr_region",
            "environments",
            "prefix",
            "project_suffix",
            "github_owner",
            "ci_identity_mode",
            "enterprise_teams",
            "applications",
            "existing_landing_zone",
        }
        for mode, filename in (
            ("greenfield", "examples/platform-context.greenfield.json"),
            ("brownfield", "examples/platform-context.brownfield.json"),
        ):
            payload = json.loads((REPO_ROOT / filename).read_text(encoding="utf-8"))
            with self.subTest(example=filename):
                self.assertEqual(payload["schema_version"], "1.0")
                self.assertEqual(payload["adoption_mode"], mode)
                self.assertTrue(required_keys.issubset(payload.keys()))
                self.assertIn(payload["team_size_tier"], ("S", "M", "L"))
                self.assertIn(
                    payload["github_plan"],
                    ("github_free", "github_team", "github_enterprise"),
                )
                self.assertRegex(payload["prefix"], r"^[a-z][a-z0-9-]{1,6}[a-z0-9]$")
                self.assertIn(payload["ci_identity_mode"], ("github_oidc_wif", "existing_ci_runner"))
                self.assertIsInstance(payload["selected_templates"], list)
                self.assertIsInstance(payload["environments"], list)
                self.assertIsInstance(payload["existing_landing_zone"], dict)

                finops = payload["finops"]
                self.assertEqual(
                    set(finops.keys()),
                    {
                        "create_dedicated_finops_project",
                        "finops_billing_export_location",
                        "monthly_budget_amount",
                        "environment_budgets",
                        "department_budgets",
                        "workload_budgets",
                        "budget_thresholds",
                        "enable_forecasted_threshold",
                        "finops_alert_email_addresses",
                    },
                )
                self.assertIsInstance(finops["create_dedicated_finops_project"], bool)
                self.assertIn(finops["finops_billing_export_location"], ("US", "EU", "asia-southeast1"))
                self.assertIsInstance(finops["monthly_budget_amount"], (int, float))
                self.assertNotIsInstance(finops["monthly_budget_amount"], bool)
                self.assertGreater(finops["monthly_budget_amount"], 0)
                self.assertIsInstance(finops["environment_budgets"], dict)
                self.assertTrue(finops["environment_budgets"])
                for amt in finops["environment_budgets"].values():
                    self.assertIsInstance(amt, (int, float))
                    self.assertNotIsInstance(amt, bool)
                    self.assertGreater(amt, 0)
                self.assertEqual(
                    set(finops["department_budgets"].keys()),
                    {"data", "ai", "app", "shared"},
                )
                for amt in finops["department_budgets"].values():
                    self.assertIsInstance(amt, (int, float))
                    self.assertNotIsInstance(amt, bool)
                    self.assertGreater(amt, 0)
                self.assertIsInstance(finops["workload_budgets"], dict)
                for wb in finops["workload_budgets"].values():
                    self.assertEqual(set(wb.keys()), {"amount", "projects", "labels", "alert_emails"})
                    self.assertIsInstance(wb["amount"], (int, float))
                    self.assertNotIsInstance(wb["amount"], bool)
                    self.assertGreater(wb["amount"], 0)
                    self.assertIsInstance(wb["projects"], list)
                    self.assertIsInstance(wb["labels"], dict)
                    self.assertTrue(wb["projects"] or wb["labels"])
                    self.assertLessEqual(len(wb["labels"]), 1)
                    self.assertIsInstance(wb["alert_emails"], list)
                self.assertEqual(
                    finops["workload_budgets"]["data-platform"]["projects"],
                    ["projects/1000000001"],
                )
                self.assertEqual(finops["workload_budgets"]["data-platform"]["labels"], {})
                self.assertIsInstance(finops["budget_thresholds"], list)
                self.assertTrue(finops["budget_thresholds"])
                for ratio in finops["budget_thresholds"]:
                    self.assertIsInstance(ratio, (int, float))
                    self.assertNotIsInstance(ratio, bool)
                    self.assertGreater(ratio, 0)
                    self.assertLessEqual(ratio, 1.0)
                self.assertIsInstance(finops["enable_forecasted_threshold"], bool)
                self.assertIsInstance(finops["finops_alert_email_addresses"], list)
                self.assertLessEqual(len(finops["finops_alert_email_addresses"]), 5)

                bdr = payload["backup_dr"]
                self.assertEqual(
                    set(bdr.keys()),
                    {
                        "enable_backup_dr",
                        "backup_enforced_retention_days",
                        "lock_backup_vault",
                        "soft_delete_retention_seconds",
                        "enable_dual_region_gcs",
                        "gcs_rpo",
                        "cross_border_dual_region_approved",
                        "bq_dr_mode",
                    },
                )
                for bkey in (
                    "enable_backup_dr",
                    "lock_backup_vault",
                    "enable_dual_region_gcs",
                    "cross_border_dual_region_approved",
                ):
                    self.assertIsInstance(bdr[bkey], bool)
                self.assertIn(bdr["backup_enforced_retention_days"], (14, 30))
                self.assertEqual(
                    bdr["soft_delete_retention_seconds"],
                    bdr["backup_enforced_retention_days"] * 86400,
                )
                self.assertIn(bdr["gcs_rpo"], ("DEFAULT", "ASYNC_TURBO"))
                self.assertIn(
                    bdr["bq_dr_mode"],
                    ("time_travel_only", "cross_region_replica", "enterprise_plus_failover"),
                )

                ngfw = payload["ngfw"]
                self.assertEqual(
                    set(ngfw.keys()),
                    {
                        "enable_hierarchical_firewall_policy",
                        "enable_ngfw_standard_rules",
                        "enable_secure_tags",
                        "enable_ngfw_enterprise",
                    },
                )
                for nkey in ngfw:
                    self.assertIsInstance(ngfw[nkey], bool)

                scc = payload["scc"]
                self.assertEqual(
                    set(scc.keys()),
                    {
                        "scc_tier",
                        "scc_scope",
                        "create_dedicated_secops_project",
                        "enable_audit_cmek",
                        "scc_alert_email_addresses",
                        "runtime_detectors",
                    },
                )
                self.assertIn(scc["scc_tier"], ("NONE", "STANDARD", "PREMIUM"))
                self.assertIn(scc["scc_scope"], ("ORGANIZATION", "FOLDER", "PROJECT"))
                self.assertIsInstance(scc["create_dedicated_secops_project"], bool)
                self.assertIsInstance(scc["enable_audit_cmek"], bool)
                self.assertIsInstance(scc["scc_alert_email_addresses"], list)
                self.assertIsInstance(scc["runtime_detectors"], list)
                allowed_detectors = {
                    "EVENT_THREAT_DETECTION",
                    "CONTAINER_THREAT_DETECTION",
                    "VIRTUAL_MACHINE_THREAT_DETECTION",
                    "CLOUD_RUN_THREAT_DETECTION",
                }
                self.assertTrue(set(scc["runtime_detectors"]).issubset(allowed_detectors))

                pqc = payload["pqc"]
                self.assertEqual(
                    set(pqc.keys()),
                    {
                        "enable_pqc_ssl_policy",
                        "enable_pqc_kms_keys",
                        "pqc_signing_algorithm",
                        "pqc_kem_algorithm",
                        "enable_pqc_sha_modules",
                        "hybrid_connectivity_mode",
                    },
                )
                for pkey in ("enable_pqc_ssl_policy", "enable_pqc_kms_keys", "enable_pqc_sha_modules"):
                    self.assertIsInstance(pqc[pkey], bool)
                self.assertIn(
                    pqc["pqc_signing_algorithm"],
                    ("PQ_SIGN_ML_DSA_44", "PQ_SIGN_ML_DSA_65", "PQ_SIGN_ML_DSA_87", "PQ_SIGN_SLH_DSA_SHA2_128S"),
                )
                self.assertIn(pqc["pqc_kem_algorithm"], ("KEM_XWING", "ML_KEM_768", "ML_KEM_1024"))
                self.assertIn(pqc["hybrid_connectivity_mode"], ("none", "interconnect_macsec", "cloud_vpn"))

                ds = payload["data_science"]
                self.assertEqual(
                    set(ds.keys()),
                    {
                        "enable_data_science",
                        "ds_serving_track",
                        "enable_ds_workbench",
                        "enable_colab_enterprise",
                        "enable_online_feature_store",
                        "xai_audit_retention_days",
                        "shap_additivity_tolerance",
                        "fairness_min_disparate_impact",
                    },
                )
                for ds_bool_key in (
                    "enable_data_science",
                    "enable_ds_workbench",
                    "enable_colab_enterprise",
                    "enable_online_feature_store",
                ):
                    self.assertIsInstance(ds[ds_bool_key], bool)
                self.assertIn(
                    ds["ds_serving_track"],
                    ("bqml_batch", "vertex_cpr_online", "both"),
                )
                self.assertIsInstance(ds["xai_audit_retention_days"], int)
                self.assertNotIsInstance(ds["xai_audit_retention_days"], bool)
                self.assertGreater(ds["xai_audit_retention_days"], 0)
                self.assertIsInstance(ds["shap_additivity_tolerance"], (int, float))
                self.assertNotIsInstance(ds["shap_additivity_tolerance"], bool)
                self.assertGreater(ds["shap_additivity_tolerance"], 0)
                self.assertLessEqual(ds["shap_additivity_tolerance"], 0.001)
                self.assertIsInstance(ds["fairness_min_disparate_impact"], (int, float))
                self.assertNotIsInstance(ds["fairness_min_disparate_impact"], bool)
                self.assertGreater(ds["fairness_min_disparate_impact"], 0.0)
                self.assertLessEqual(ds["fairness_min_disparate_impact"], 1.0)
                self.assertIn("gcp-data-science", payload["selected_templates"])

                teams = payload["enterprise_teams"]
                self.assertEqual(
                    set(teams.keys()),
                    {
                        "cloudops_admins_group",
                        "finops_admins_group",
                        "network_admins_group",
                        "security_admins_group",
                        "secops_analysts_group",
                        "data_admins_group",
                        "ai_admins_group",
                        "app_admins_group",
                    },
                )
                for grp_val in teams.values():
                    self.assertIsInstance(grp_val, str)
                    self.assertIn("@", grp_val)

                apps = payload["applications"]
                self.assertEqual(
                    set(apps.keys()),
                    {"enable_apps", "shared_artifact_registry", "workloads"},
                )
                self.assertIsInstance(apps["enable_apps"], bool)
                self.assertIsInstance(apps["shared_artifact_registry"], bool)
                self.assertIsInstance(apps["workloads"], dict)
                self.assertIn("app1", apps["workloads"])
                app1 = apps["workloads"]["app1"]
                self.assertEqual(
                    set(app1.keys()),
                    {
                        "display_name",
                        "enable_cloud_run",
                        "enable_gke",
                        "enable_cloud_sql",
                        "admin_group",
                        "developer_group",
                    },
                )
                self.assertIsInstance(app1["enable_cloud_run"], bool)
                self.assertIsInstance(app1["enable_gke"], bool)
                self.assertIsInstance(app1["enable_cloud_sql"], bool)

        gf = json.loads(
            (REPO_ROOT / "examples" / "platform-context.greenfield.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(gf["compliance_profile"], "regulated_fsi_rmit")
        self.assertEqual(gf["team_size_tier"], "L")
        self.assertEqual(gf["github_plan"], "github_enterprise")
        self.assertTrue(gf["finops"]["create_dedicated_finops_project"])
        self.assertTrue(gf["backup_dr"]["enable_backup_dr"])
        self.assertEqual(gf["backup_dr"]["backup_enforced_retention_days"], 30)
        self.assertFalse(gf["backup_dr"]["lock_backup_vault"])
        self.assertEqual(gf["backup_dr"]["soft_delete_retention_seconds"], 2592000)
        self.assertFalse(gf["backup_dr"]["enable_dual_region_gcs"])
        self.assertEqual(gf["backup_dr"]["gcs_rpo"], "DEFAULT")
        self.assertFalse(gf["ngfw"]["enable_ngfw_enterprise"])
        self.assertEqual(gf["scc"]["scc_tier"], "PREMIUM")
        self.assertTrue(gf["scc"]["create_dedicated_secops_project"])
        self.assertIn("VIRTUAL_MACHINE_THREAT_DETECTION", gf["scc"]["runtime_detectors"])
        self.assertTrue(gf["pqc"]["enable_pqc_ssl_policy"])
        self.assertFalse(gf["pqc"]["enable_pqc_kms_keys"])
        self.assertEqual(gf["pqc"]["pqc_signing_algorithm"], "PQ_SIGN_ML_DSA_65")
        self.assertEqual(gf["pqc"]["pqc_kem_algorithm"], "KEM_XWING")
        self.assertTrue(gf["pqc"]["enable_pqc_sha_modules"])
        self.assertEqual(gf["pqc"]["hybrid_connectivity_mode"], "interconnect_macsec")
        self.assertTrue(gf["data_science"]["enable_data_science"])
        self.assertEqual(gf["data_science"]["ds_serving_track"], "both")
        self.assertTrue(gf["data_science"]["enable_ds_workbench"])
        self.assertFalse(gf["data_science"]["enable_colab_enterprise"])
        self.assertFalse(gf["data_science"]["enable_online_feature_store"])
        self.assertEqual(gf["data_science"]["xai_audit_retention_days"], 2555)
        self.assertEqual(gf["data_science"]["shap_additivity_tolerance"], 0.00001)
        self.assertEqual(gf["data_science"]["fairness_min_disparate_impact"], 0.80)

        bf = json.loads(
            (REPO_ROOT / "examples" / "platform-context.brownfield.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(bf["compliance_profile"], "enterprise_standard")
        self.assertEqual(bf["team_size_tier"], "M")
        self.assertEqual(bf["github_plan"], "github_team")
        self.assertTrue(bf["finops"]["create_dedicated_finops_project"])
        self.assertEqual(bf["backup_dr"]["backup_enforced_retention_days"], 14)
        self.assertFalse(bf["backup_dr"]["lock_backup_vault"])
        self.assertEqual(bf["backup_dr"]["soft_delete_retention_seconds"], 1209600)
        self.assertFalse(bf["backup_dr"]["enable_dual_region_gcs"])
        self.assertFalse(bf["ngfw"]["enable_ngfw_enterprise"])
        self.assertEqual(bf["scc"]["scc_tier"], "STANDARD")
        self.assertFalse(bf["scc"]["create_dedicated_secops_project"])
        self.assertFalse(bf["pqc"]["enable_pqc_ssl_policy"])
        self.assertTrue(bf["pqc"]["enable_pqc_sha_modules"])
        self.assertEqual(bf["pqc"]["hybrid_connectivity_mode"], "none")
        self.assertTrue(bf["data_science"]["enable_data_science"])
        self.assertEqual(bf["data_science"]["ds_serving_track"], "vertex_cpr_online")
        self.assertFalse(bf["data_science"]["enable_ds_workbench"])
        self.assertFalse(bf["data_science"]["enable_colab_enterprise"])
        self.assertTrue(bf["data_science"]["enable_online_feature_store"])
        self.assertEqual(bf["data_science"]["xai_audit_retention_days"], 365)
        self.assertEqual(bf["data_science"]["shap_additivity_tolerance"], 0.00001)
        self.assertEqual(bf["data_science"]["fairness_min_disparate_impact"], 0.80)
        for key in (
            "billing_account",
            "app_folder_id",
            "finops_project_id",
            "backup_project_id",
            "backup_vault_id",
            "ds_exp_project_id",
            "ml_ops_project_id",
            "ml_artifact_repo_id",
            "ml_audit_dataset_id",
            "ml_audit_table_id",
            "ml_worm_bucket_name",
            "silver_dataset_id",
            "by_environment",
        ):
            self.assertIn(key, bf["existing_landing_zone"])
        self.assertEqual(set(bf["existing_landing_zone"]["by_environment"].keys()), {"dev", "uat", "prod"})

    def test_questionnaire_four_pillars_and_official_links(self) -> None:
        questionnaire = (REPO_ROOT / "QUESTIONNAIRE.md").read_text(encoding="utf-8")
        expected_tokens = (
            "### Pillar 1: FinOps Governance & Billing Export",
            "### Pillar 2: Backup & Disaster Recovery",
            "### Pillar 3: Cloud NGFW & Network Security",
            "### Pillar 4: Security Command Center (SCC)",
            "prj-coe-finops-<hash4>",
            "prj-<env>-<workload>-<hash4>",
            "fldr-coe",
            "fldr-network",
            "fldr-environments",
            "fldr-prod",
            "fldr-uat",
            "fldr-dev",
            "fldr-<env>-data-platform",
            "fldr-<env>-ai-platform",
            "fldr-<env>-app-platform",
            "fldr-prod-data-platform",
            "fldr-prod-ai-platform",
            "fldr-prod-app-platform",
            "split_etl_project",
            "create_data_subfolders",
            "finops_billing_export_location",
            "enable_backup_dr",
            "lock_backup_vault",
            "soft_delete_policy",
            "soft_delete_retention_seconds",
            "ASYNC_TURBO",
            "BNM RMiT",
            "ALTER SCHEMA ... ADD REPLICA",
            "GCE_FIREWALL",
            "enable_ngfw_enterprise",
            "SCC Enterprise",
            "May 21, 2027",
            "scc_scope",
            "VIRTUAL_MACHINE_THREAT_DETECTION",
            "<prefix>_scc_findings",
            "^[a-z][a-z0-9-]{1,6}[a-z0-9]$",
            "https://docs.cloud.google.com/billing/docs/how-to/export-data-bigquery-setup",
            "https://docs.cloud.google.com/docs/migration/plan/landing-zones",
            "https://docs.cloud.google.com/billing/docs/how-to/export-data-bigquery",
            "https://cloud.google.com/storage/sla",
            "https://cloud.google.com/security/products/firewall",
            "https://cloud.google.com/firewall/pricing",
            "## Section 7: Data Science & Regulated Explainable AI",
            "gcp-data-science",
            "ds_serving_track",
            "bqml_batch",
            "vertex_cpr_online",
            "ML.EXPLAIN_PREDICT",
            "TreeSHAP",
            "enable_ds_workbench",
            "enable_colab_enterprise",
            "enable_online_feature_store",
            "xai_audit_retention_days",
            "shap_additivity_tolerance",
            "fairness_min_disparate_impact",
            "model-validator",
            "ml_xai_audit_ledger",
            "March 2027",
            "https://cloud.google.com/vertex-ai/docs/deprecations",
            "https://cloud.google.com/bigquery/docs/xai-overview",
        )
        for token in expected_tokens:
            with self.subTest(token=token):
                self.assertIn(token, questionnaire)

    def test_preflight_script_cli_and_validation(self) -> None:
        script = REPO_ROOT / "scripts" / "preflight-check.sh"
        self.assertTrue(os.access(script, os.X_OK), "preflight-check.sh must be executable")

        help_res = subprocess.run(
            ["bash", str(script), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(help_res.returncode, 0, help_res.stderr)
        self.assertIn("Usage:", help_res.stdout)

        dry_res = subprocess.run(
            ["bash", str(script), "--dry-run", "--project", "example-core-01", "--region", "asia-southeast1"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(dry_res.returncode, 0, dry_res.stderr)
        self.assertIn("Dry-run mode enabled", dry_res.stdout)
        self.assertIn("gcloud compute regions describe asia-southeast1 --project=example-core-01", dry_res.stdout)

        dry_region_only = subprocess.run(
            ["bash", str(script), "--dry-run", "--region", "asia-southeast1"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(dry_region_only.returncode, 0, dry_region_only.stderr)
        self.assertIn("Planned check: gcloud compute regions", dry_region_only.stdout)

        dry_org_region = subprocess.run(
            ["bash", str(script), "--dry-run", "--org", "12345678", "--region", "asia-southeast1"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(dry_org_region.returncode, 0, dry_org_region.stderr)
        self.assertIn("Planned check: gcloud organizations describe 12345678", dry_org_region.stdout)
        self.assertIn("Planned check: gcloud compute regions", dry_org_region.stdout)

        for bad_args in (
            ["--dry-run", "--project", "BAD_ID!"],
            ["--dry-run", "--folder", "not-numeric"],
            ["--dry-run", "--org", "123"],
            ["--unknown-flag"],
        ):
            with self.subTest(bad_args=bad_args):
                bad_res = subprocess.run(
                    ["bash", str(script), *bad_args],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(bad_res.returncode, 0)

        for empty_or_missing in (
            ["--dry-run", "--project", ""],
            ["--dry-run", "--org-id", ""],
            ["--dry-run", "--region", ""],
            ["--dry-run", "--project"],
            ["--project", "--dry-run"],
            ["--project", "-h"],
            ["--dry-run", "--project="],
            ["--dry-run", "--org-id="],
            ["--dry-run", "--region="],
        ):
            with self.subTest(empty_or_missing=empty_or_missing):
                usage_res = subprocess.run(
                    ["bash", str(script), *empty_or_missing],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(usage_res.returncode, 2, usage_res.stderr)

        with tempfile.TemporaryDirectory() as tmp_dir:
            bin_dir = Path(tmp_dir) / "bin"
            bin_dir.mkdir()
            for tool_name, body in (
                ("gcloud", "#!/usr/bin/env bash\necho '(unset)'\n"),
                ("gh", "#!/usr/bin/env bash\nexit 0\n"),
                ("terraform", "#!/usr/bin/env bash\nexit 0\n"),
            ):
                tool_path = bin_dir / tool_name
                tool_path.write_text(body, encoding="utf-8")
                tool_path.chmod(0o755)

            env = os.environ.copy()
            env["PATH"] = f"{bin_dir}:{env['PATH']}"
            unset_res = subprocess.run(
                ["bash", str(script)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(unset_res.returncode, 1)
            self.assertIn("No active gcloud account", unset_res.stderr)

            # Verify ACTIVE vs DELETE_REQUESTED lifecycleState and region checks with mocked gcloud.
            gcloud_mock = bin_dir / "gcloud"
            gcloud_mock.write_text(
                "#!/usr/bin/env python3\n"
                "import os, sys\n"
                "args = sys.argv[1:]\n"
                "if args[:3] == ['config', 'get-value', 'account']:\n"
                "    assert '--quiet' in args\n"
                "    print('admin@example.com')\n"
                "elif args[:3] == ['config', 'get-value', 'project']:\n"
                "    assert '--quiet' in args\n"
                "    print(os.environ.get('MOCK_DEFAULT_PROJECT', '(unset)'))\n"
                "elif args[:3] == ['auth', 'application-default', 'print-access-token']:\n"
                "    assert '--quiet' in args\n"
                "    sys.exit(int(os.environ.get('MOCK_ADC_EXIT', '0')))\n"
                "elif args[:2] == ['projects', 'describe']:\n"
                "    assert '--quiet' in args\n"
                "    print(os.environ.get('MOCK_PROJECT_STATE', 'ACTIVE'))\n"
                "elif args[:3] == ['resource-manager', 'folders', 'describe']:\n"
                "    assert '--quiet' in args\n"
                "    print(os.environ.get('MOCK_FOLDER_STATE', 'ACTIVE'))\n"
                "elif args[:2] == ['organizations', 'describe']:\n"
                "    assert '--quiet' in args\n"
                "    print('organizations/12345678\\texample.com')\n"
                "elif args[:3] == ['compute', 'regions', 'describe']:\n"
                "    assert '--quiet' in args\n"
                "    print('asia-southeast1\\tUP')\n"
                "elif args[:3] == ['compute', 'regions', 'list']:\n"
                "    assert '--quiet' in args\n"
                "    print('asia-southeast1\\tUP')\n",
                encoding="utf-8",
            )
            gcloud_mock.chmod(0o755)

            ok_live = subprocess.run(
                [
                    "bash",
                    str(script),
                    "--project",
                    "example-core-01",
                    "--folder",
                    "12345678",
                    "--region",
                    "asia-southeast1",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ok_live.returncode, 0, ok_live.stderr)
            self.assertIn("Preflight checks passed", ok_live.stdout)

            # Verify org + region without --project skips compute regions list when default project is unset and warns on missing ADC.
            org_skip_env = env.copy()
            org_skip_env["MOCK_DEFAULT_PROJECT"] = "(unset)"
            org_skip_env["MOCK_ADC_EXIT"] = "1"
            org_skip_res = subprocess.run(
                ["bash", str(script), "--org", "12345678", "--region", "asia-southeast1"],
                env=org_skip_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(org_skip_res.returncode, 0, org_skip_res.stderr)
            self.assertIn("[WARN] Application Default Credentials (ADC)", org_skip_res.stdout)
            self.assertIn("[SKIP] No --project set; validated region format 'asia-southeast1' offline", org_skip_res.stdout)
            self.assertIn("Preflight checks passed", org_skip_res.stdout)

            del_proj_env = env.copy()
            del_proj_env["MOCK_PROJECT_STATE"] = "DELETE_REQUESTED"
            del_proj = subprocess.run(
                ["bash", str(script), "--project", "example-core-01"],
                env=del_proj_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(del_proj.returncode, 1)
            self.assertIn("ERROR:", del_proj.stderr)
            self.assertIn("DELETE_REQUESTED", del_proj.stderr)

            del_folder_env = env.copy()
            del_folder_env["MOCK_FOLDER_STATE"] = "DELETE_REQUESTED"
            del_folder = subprocess.run(
                ["bash", str(script), "--folder", "12345678"],
                env=del_folder_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(del_folder.returncode, 1)
            self.assertIn("ERROR:", del_folder.stderr)
            self.assertIn("DELETE_REQUESTED", del_folder.stderr)

    def test_generate_brownfield_link_end_to_end_and_filtering(self) -> None:
        script = REPO_ROOT / "scripts" / "generate-brownfield-link.py"
        self.assertTrue(
            os.access(script, os.X_OK),
            "generate-brownfield-link.py must be executable",
        )
        brownfield_ctx = REPO_ROOT / "examples" / "platform-context.brownfield.json"

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            out_file = tmp_root / "00_linked.auto.tfvars.json"
            res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(brownfield_ctx),
                    "--output",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue(out_file.is_file())
            mode = stat.S_IMODE(out_file.stat().st_mode)
            self.assertEqual(mode, 0o600)

            linked = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(linked["core_project_id"], "prj-dev-data-core-9f2a")
            self.assertEqual(linked["core_storage_project_id"], "prj-dev-data-core-9f2a")
            self.assertEqual(linked["compute_project_id"], "prj-dev-data-core-9f2a")
            self.assertEqual(linked["etl_compute_project_id"], "prj-dev-data-core-9f2a")
            self.assertEqual(linked["primary_gold_project_id"], "prj-dev-data-gold-9f2a")
            self.assertEqual(linked["bi_project_id"], "prj-dev-data-bi-9f2a")
            self.assertNotIn("bi_compute_project_id", linked)
            self.assertNotIn("finops_project_id", linked)
            self.assertNotIn("backup_project_id", linked)
            self.assertNotIn("backup_vault_id", linked)
            self.assertEqual(linked["dataform_release_config_name"], "dev-main")
            self.assertEqual(linked["dataform_release_config_id"], "dev-main")
            self.assertEqual(linked["primary_gold_dataset_id"], "gold")
            self.assertEqual(linked["kms_key_name"], linked["kms_key_id"])
            self.assertEqual(linked["network_id"], linked["vpc_id"])
            self.assertEqual(
                linked["dataform_service_account_email"],
                linked["dataform_sa_email"],
            )

            # Verify unfiltered keys match gcp-data-ingestion/stages/enterprise/variables.tf when present on disk.
            committed_expected_keys = {
                "core_project_id",
                "core_storage_project_id",
                "compute_project_id",
                "etl_compute_project_id",
                "analytics_project_id",
                "primary_gold_project_id",
                "bi_project_id",
                "governance_project_id",
                "bronze_dataset_id",
                "silver_dataset_id",
                "gold_dataset_id",
                "primary_gold_dataset_id",
                "quarantine_dataset_id",
                "assertions_dataset_id",
                "ops_telemetry_dataset_id",
                "landing_bucket_name",
                "dataform_repository_name",
                "dataform_release_config_name",
                "dataform_release_config_id",
                "dataform_sa_email",
                "dataform_service_account_email",
                "batch_loader_sa_email",
                "pubsub_writer_sa_email",
                "kms_key_id",
                "kms_key_name",
                "manage_kms_iam",
                "pii_restricted_policy_tag_id",
                "pii_masked_policy_tag_id",
                "vpc_id",
                "network_id",
                "subnet_id",
                "artifact_registry_repository_uri",
                "region",
                "environment",
                "prefix",
                "ml_ops_project_id",
                "ml_audit_dataset_id",
            }
            self.assertEqual(set(linked.keys()), committed_expected_keys)
            self.assertIs(linked["manage_kms_iam"], False)

            spec = importlib.util.spec_from_file_location("generate_brownfield_link", script)
            self.assertIsNotNone(spec)
            assert spec is not None and spec.loader is not None
            gbl = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(gbl)

            # Hermetic check of INGESTION_DECLARED_VARS against FIELD_FLAGS, REQUIRED_FIELDS, and ALIAS_PAIRS.
            foundation_only_fields = frozenset(
                {"finops_project_id", "backup_project_id", "backup_vault_id"}
            )
            self.assertEqual(len(gbl.INGESTION_DECLARED_VARS), 92)
            self.assertTrue(set(gbl.REQUIRED_FIELDS).issubset(gbl.INGESTION_DECLARED_VARS))
            self.assertTrue(
                (set(gbl.FIELD_FLAGS) - foundation_only_fields).issubset(
                    gbl.INGESTION_DECLARED_VARS
                )
            )
            for primary, alias in gbl.ALIAS_PAIRS:
                self.assertIn(primary, gbl.INGESTION_DECLARED_VARS)
                self.assertIn(alias, gbl.INGESTION_DECLARED_VARS)

            ingestion_vars_tf = (
                REPO_ROOT.parent / "gcp-data-ingestion" / "stages" / "enterprise" / "variables.tf"
            )
            if ingestion_vars_tf.is_file():
                declared_vars = set(
                    re.findall(
                        r'^\s*variable\s+"([A-Za-z0-9_]+)"\s*\{',
                        ingestion_vars_tf.read_text(encoding="utf-8"),
                        re.MULTILINE,
                    )
                )
                self.assertEqual(gbl.INGESTION_DECLARED_VARS, declared_vars)
                self.assertTrue(
                    set(linked.keys()).issubset(declared_vars),
                    f"Undeclared keys for gcp-data-ingestion: {sorted(set(linked.keys()) - declared_vars)}",
                )

            # Verify --env and --environment uat/prod resolution from by_environment with zero dev/9f2a leaks.
            for env_flag in ("--env", "--environment"):
                for target_env, expected_hash in (("uat", "3b7e"), ("prod", "c41b")):
                    with self.subTest(env_flag=env_flag, target_env=target_env):
                        env_out = tmp_root / f"{env_flag.lstrip('-')}-{target_env}.auto.tfvars.json"
                        env_res = subprocess.run(
                            [
                                sys.executable,
                                str(script),
                                "--context",
                                str(brownfield_ctx),
                                env_flag,
                                target_env,
                                "--output",
                                str(env_out),
                            ],
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        self.assertEqual(env_res.returncode, 0, env_res.stderr)
                        raw_env_text = env_out.read_text(encoding="utf-8")
                        self.assertNotIn("9f2a", raw_env_text)
                        self.assertNotIn("-dev-", raw_env_text)
                        env_linked = json.loads(raw_env_text)
                        self.assertEqual(env_linked["environment"], target_env)
                        self.assertEqual(
                            env_linked["core_project_id"],
                            f"prj-{target_env}-data-core-{expected_hash}",
                        )
                        self.assertEqual(
                            env_linked["compute_project_id"],
                            f"prj-{target_env}-data-core-{expected_hash}",
                        )
                        self.assertEqual(
                            env_linked["etl_compute_project_id"],
                            f"prj-{target_env}-data-core-{expected_hash}",
                        )
                        self.assertEqual(
                            env_linked["dataform_release_config_id"],
                            f"{target_env}-main",
                        )
                        self.assertIn(
                            f"prj-{target_env}-data-gov-{expected_hash}",
                            env_linked["pii_restricted_policy_tag_id"],
                        )
                        self.assertIn(
                            f"prj-{target_env}-data-gov-{expected_hash}",
                            env_linked["pii_masked_policy_tag_id"],
                        )

            # Verify arbitrary valid lowercase environment names are accepted by _validate_environment.
            for valid_env in ("dev", "uat", "prod", "sit", "qa"):
                gbl._validate_environment(valid_env)
            for invalid_env in ("", "PROD", "-dev", "dev-", "dev;rm"):
                with self.assertRaises(ValueError):
                    gbl._validate_environment(invalid_env)

            # Verify conflicting --env/--environment and empty --env/--environment fail closed.
            for bad_env_args, expected_err in (
                (["--context", str(brownfield_ctx), "--env", "dev", "--environment", "uat"], "Conflicting"),
                (["--context", str(brownfield_ctx), "--env", ""], "Invalid environment ''"),
                (["--context", str(brownfield_ctx), "--environment", ""], "Invalid environment ''"),
            ):
                with self.subTest(bad_env_args=bad_env_args):
                    bad_env_res = subprocess.run(
                        [sys.executable, str(script), *bad_env_args, "--output", str(out_file)],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotEqual(bad_env_res.returncode, 0)
                    self.assertIn(expected_err, bad_env_res.stderr)

            # Verify by_environment empty string or null unsets inherited base keys.
            for unset_val in ("", None):
                with self.subTest(unset_val=unset_val):
                    unset_ctx = tmp_root / f"unset-{'none' if unset_val is None else 'empty'}.json"
                    unset_payload = json.loads(brownfield_ctx.read_text(encoding="utf-8"))
                    unset_payload["existing_landing_zone"]["by_environment"]["dev"]["kms_key_id"] = unset_val
                    unset_ctx.write_text(json.dumps(unset_payload), encoding="utf-8")
                    unset_out = tmp_root / "unset.auto.tfvars.json"
                    unset_res = subprocess.run(
                        [
                            sys.executable,
                            str(script),
                            "--context",
                            str(unset_ctx),
                            "--env",
                            "dev",
                            "--output",
                            str(unset_out),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(unset_res.returncode, 0, unset_res.stderr)
                    unset_linked = json.loads(unset_out.read_text(encoding="utf-8"))
                    self.assertNotIn("kms_key_id", unset_linked)
                    self.assertNotIn("kms_key_name", unset_linked)

            # Verify RHS CLI alias flags normalize to LHS and conflicting LHS/RHS CLI flags fail closed.
            cli_alias_out = tmp_root / "cli-alias.auto.tfvars.json"
            cli_alias_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--core-storage-project-id",
                    "prj-dev-data-core-9f2a",
                    "--etl-compute-project-id",
                    "prj-dev-data-etl-9f2a",
                    "--primary-gold-project-id",
                    "prj-dev-data-gold-9f2a",
                    "--bronze-dataset-id",
                    "bronze",
                    "--primary-gold-dataset-id",
                    "gold",
                    "--landing-bucket-name",
                    "acme-dev-raw-landing-9f2a",
                    "--dataform-repository-name",
                    "medallion-repo",
                    "--dataform-release-config-id",
                    "dev-main",
                    "--dataform-service-account-email",
                    "sa-df@prj-dev-data-core-9f2a.iam.gserviceaccount.com",
                    "--kms-key-name",
                    "projects/prj-dev-data-gov-9f2a/locations/asia-southeast1/keyRings/r/cryptoKeys/k",
                    "--network-id",
                    "projects/prj-dev-network-9f2a/global/networks/acme-vpc",
                    "--output",
                    str(cli_alias_out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(cli_alias_res.returncode, 0, cli_alias_res.stderr)
            cli_alias_linked = json.loads(cli_alias_out.read_text(encoding="utf-8"))
            self.assertEqual(cli_alias_linked["core_project_id"], "prj-dev-data-core-9f2a")
            self.assertEqual(cli_alias_linked["compute_project_id"], "prj-dev-data-etl-9f2a")
            self.assertEqual(cli_alias_linked["analytics_project_id"], "prj-dev-data-gold-9f2a")
            self.assertEqual(cli_alias_linked["gold_dataset_id"], "gold")
            self.assertEqual(cli_alias_linked["dataform_release_config_name"], "dev-main")
            self.assertEqual(
                cli_alias_linked["dataform_sa_email"],
                "sa-df@prj-dev-data-core-9f2a.iam.gserviceaccount.com",
            )
            self.assertIn("kms_key_id", cli_alias_linked)
            self.assertIn("vpc_id", cli_alias_linked)

            cli_conflict_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(brownfield_ctx),
                    "--core-project-id",
                    "prj-dev-data-core-9f2a",
                    "--core-storage-project-id",
                    "prj-other-data-core",
                    "--output",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(cli_conflict_res.returncode, 0)
            self.assertIn("Conflicting CLI flags", cli_conflict_res.stderr)

            # Verify RHS alias normalization works and unknown/conflicting keys fail closed.
            alias_ctx = tmp_root / "alias-context.json"
            alias_payload = json.loads(brownfield_ctx.read_text(encoding="utf-8"))
            alias_payload["existing_landing_zone"] = {
                "core_storage_project_id": "prj-dev-data-core-9f2a",
                "etl_compute_project_id": "prj-dev-data-etl-9f2a",
                "bronze_dataset_id": "bronze",
                "landing_bucket_name": "acme-dev-raw-landing-9f2a",
                "dataform_repository_name": "medallion-repo",
            }
            alias_ctx.write_text(json.dumps(alias_payload), encoding="utf-8")
            alias_out = tmp_root / "alias.auto.tfvars.json"
            alias_res = subprocess.run(
                [sys.executable, str(script), "--context", str(alias_ctx), "--output", str(alias_out)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(alias_res.returncode, 0, alias_res.stderr)
            self.assertEqual(
                json.loads(alias_out.read_text(encoding="utf-8"))["core_project_id"],
                "prj-dev-data-core-9f2a",
            )

            unknown_ctx = tmp_root / "unknown-key-context.json"
            unknown_payload = json.loads(brownfield_ctx.read_text(encoding="utf-8"))
            unknown_payload["existing_landing_zone"]["unexpected_typo_key"] = "oops"
            unknown_ctx.write_text(json.dumps(unknown_payload), encoding="utf-8")
            unknown_res = subprocess.run(
                [sys.executable, str(script), "--context", str(unknown_ctx), "--output", str(out_file)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(unknown_res.returncode, 0)
            self.assertIn("ERROR:", unknown_res.stderr)

            unknown_env_ctx = tmp_root / "unknown-env-key-context.json"
            unknown_env_payload = json.loads(brownfield_ctx.read_text(encoding="utf-8"))
            unknown_env_payload["existing_landing_zone"]["by_environment"]["prod"]["bad_key"] = "x"
            unknown_env_ctx.write_text(json.dumps(unknown_env_payload), encoding="utf-8")
            unknown_env_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(unknown_env_ctx),
                    "--env",
                    "dev",
                    "--output",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(unknown_env_res.returncode, 0)
            self.assertIn("ERROR:", unknown_env_res.stderr)

            # Verify optional Dataform, Knowledge Catalog (formerly Dataplex), and Datastream fields pass validation and filter cleanly.
            ext_out = tmp_root / "extended.auto.tfvars.json"
            target_vars = tmp_root / "variables.tf"
            target_vars.write_text(
                'variable "core_storage_project_id" { type = string }\n'
                'variable "bronze_dataset_id" { type = string }\n'
                'variable "landing_bucket_name" { type = string }\n'
                'variable "dataform_release_config_name" { type = string }\n'
                'variable "dataplex_profile_scan_id" { type = string }\n'
                'variable "dataplex_quality_scan_id" { type = string }\n'
                'variable "datastream_network_attachment_id" { type = string }\n',
                encoding="utf-8",
            )
            ext_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(brownfield_ctx),
                    "--dataform-release-config-name",
                    "prod-release",
                    "--dataplex-profile-scan-id",
                    "silver-orders-profile",
                    "--dataplex-quality-scan-id",
                    "silver-orders-dq",
                    "--datastream-network-attachment-id",
                    "projects/prj-dev-network-9f2a/regions/asia-southeast1/networkAttachments/ds-psc",
                    "--target-variables-tf",
                    str(target_vars),
                    "--output",
                    str(ext_out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ext_res.returncode, 0, ext_res.stderr)
            filtered = json.loads(ext_out.read_text(encoding="utf-8"))
            self.assertEqual(
                set(filtered.keys()),
                {
                    "bronze_dataset_id",
                    "core_storage_project_id",
                    "dataform_release_config_name",
                    "dataplex_profile_scan_id",
                    "dataplex_quality_scan_id",
                    "datastream_network_attachment_id",
                    "landing_bucket_name",
                },
            )

            # Verify full Dataform releaseConfig and Knowledge Catalog dataScans resource paths are accepted.
            full_path_out = tmp_root / "full-paths.auto.tfvars.json"
            full_rc = "projects/prj-dev-data-core-9f2a/locations/asia-southeast1/repositories/medallion-repo/releaseConfigs/prod-main"
            full_prof = "projects/prj-dev-data-gold-9f2a/locations/asia-southeast1/dataScans/silver-orders-profile"
            full_qual = "projects/prj-dev-data-gold-9f2a/locations/asia-southeast1/dataScans/silver-orders-dq"
            full_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(brownfield_ctx),
                    "--dataform-release-config-name",
                    full_rc,
                    "--dataplex-profile-scan-id",
                    full_prof,
                    "--dataplex-quality-scan-id",
                    full_qual,
                    "--output",
                    str(full_path_out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(full_res.returncode, 0, full_res.stderr)
            full_linked = json.loads(full_path_out.read_text(encoding="utf-8"))
            self.assertEqual(full_linked["dataform_release_config_name"], full_rc)
            self.assertEqual(full_linked["dataform_release_config_id"], full_rc)
            self.assertEqual(full_linked["dataplex_profile_scan_id"], full_prof)
            self.assertEqual(full_linked["dataplex_quality_scan_id"], full_qual)

            # Verify conflicting LHS/RHS alias keys fail closed.
            conflict_ctx = tmp_root / "conflict-alias.json"
            conflict_payload = json.loads(brownfield_ctx.read_text(encoding="utf-8"))
            conflict_payload["existing_landing_zone"]["core_storage_project_id"] = "prj-other-core"
            conflict_ctx.write_text(json.dumps(conflict_payload), encoding="utf-8")
            conflict_res = subprocess.run(
                [sys.executable, str(script), "--context", str(conflict_ctx), "--output", str(out_file)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(conflict_res.returncode, 0)
            self.assertIn("Conflicting values", conflict_res.stderr)

            # Verify invalid identifiers, non-numeric policy tags, metacharacters, and missing fields fail cleanly.
            for bad_args in (
                ["--core-project-id", "BAD_PROJECT"],
                ["--bronze-dataset-id", "1bad_dataset"],
                ["--kms-key-id", "not/a/kms/key"],
                ["--kms-key-id", 'projects/prj-dev-data-gov-9f2a/locations/asia-southeast1/keyRings/ring"/cryptoKeys/key'],
                ["--vpc-id", "invalid-vpc"],
                ["--vpc-id", "projects/prj-dev-network-9f2a/global/networks/vpc;rm"],
                ["--subnet-id", "projects/prj-dev-network-9f2a/regions/asia-southeast1/subnetworks/sub$x"],
                ["--dataform-repository-name", "projects/prj-dev-data-core-9f2a/locations/asia-southeast1/repositories/repo'x"],
                ["--dataform-repository-name", "projects/prj-dev-data-core-9f2a/locations/asia-southeast1/repositories/repo.dot"],
                ["--context", str(brownfield_ctx), "--dataform-release-config-name", "projects/prj-dev-data-core-9f2a/locations/asia-southeast1/repositories/medallion-repo/bad/prod"],
                ["--context", str(brownfield_ctx), "--dataplex-profile-scan-id", "BAD_SCAN"],
                ["--context", str(brownfield_ctx), "--dataplex-quality-scan-id", "BAD_SCAN"],
                ["--context", str(brownfield_ctx), "--env", "qa"],
                ["--pii-restricted-policy-tag-id", "projects/prj-dev-data-gov-9f2a/locations/asia-southeast1/taxonomies/example-tax-id/policyTags/12345678"],
                ["--pii-masked-policy-tag-id", "projects/prj-dev-data-gov-9f2a/locations/asia-southeast1/taxonomies/1000000001/policyTags/non-numeric"],
                ["--datastream-network-attachment-id", "projects/bad/global/networkAttachments/ds"],
                ["--prefix", "a-"],
                ["--prefix", "a"],
                ["--prefix", "ab"],
                ["--prefix", "toolongprefix"],
                ["--context", str(REPO_ROOT / "examples" / "platform-context.greenfield.json")],
            ):
                with self.subTest(bad_args=bad_args):
                    err_res = subprocess.run(
                        [sys.executable, str(script), *bad_args, "--output", str(out_file)],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotEqual(err_res.returncode, 0)

            # Verify non-string values in existing_landing_zone are rejected.
            bad_ctx = tmp_root / "bad-type-context.json"
            ctx_payload = json.loads(brownfield_ctx.read_text(encoding="utf-8"))
            ctx_payload["existing_landing_zone"]["bronze_dataset_id"] = 12345
            bad_ctx.write_text(json.dumps(ctx_payload), encoding="utf-8")
            type_res = subprocess.run(
                [sys.executable, str(script), "--context", str(bad_ctx), "--output", str(out_file)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(type_res.returncode, 0)
            self.assertIn("ERROR:", type_res.stderr)

            # Verify OSError (IsADirectoryError) exits cleanly without a Python traceback.
            dir_out = tmp_root / "existing_dir"
            dir_out.mkdir()
            os_res = subprocess.run(
                [sys.executable, str(script), "--context", str(brownfield_ctx), "--output", str(dir_out)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(os_res.returncode, 0)
            self.assertIn("ERROR:", os_res.stderr)
            self.assertNotIn("Traceback", os_res.stderr)

    def test_generate_brownfield_link_four_pillar_validation(self) -> None:
        script = REPO_ROOT / "scripts" / "generate-brownfield-link.py"
        brownfield_ctx = REPO_ROOT / "examples" / "platform-context.brownfield.json"

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            out_file = tmp_root / "pillar_linked.auto.tfvars.json"
            target_vars = tmp_root / "variables.tf"
            target_vars.write_text(
                'variable "finops_project_id" { type = string }\n'
                'variable "backup_project_id" { type = string }\n'
                'variable "backup_vault_id" { type = string }\n',
                encoding="utf-8",
            )
            override_vault = (
                "projects/prj-coe-backup-c41b/locations/asia-southeast1/backupVaults/prod-vault-02"
            )
            res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(brownfield_ctx),
                    "--finops-project-id",
                    "prj-coe-finops-c41b",
                    "--backup-project-id",
                    "prj-coe-backup-c41b",
                    "--backup-vault-id",
                    override_vault,
                    "--target-variables-tf",
                    str(target_vars),
                    "--output",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(stat.S_IMODE(out_file.stat().st_mode), 0o600)
            linked = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(
                linked,
                {
                    "backup_project_id": "prj-coe-backup-c41b",
                    "backup_vault_id": override_vault,
                    "finops_project_id": "prj-coe-finops-c41b",
                },
            )

            for bad_args in (
                ["--context", str(brownfield_ctx), "--finops-project-id", "BAD_FINOPS"],
                ["--context", str(brownfield_ctx), "--finops-project-id", "ab"],
                ["--context", str(brownfield_ctx), "--backup-project-id", "BAD_BACKUP"],
                ["--context", str(brownfield_ctx), "--backup-vault-id", "not/a/vault"],
                [
                    "--context",
                    str(brownfield_ctx),
                    "--backup-vault-id",
                    "projects/prj-coe-backup-a1b2/locations/asia-southeast1/backupVaults/UPPER_BAD",
                ],
                [
                    "--context",
                    str(brownfield_ctx),
                    "--backup-vault-id",
                    "projects/prj-coe-backup-a1b2/locations/asia-southeast1/backupVaults/v",
                ],
            ):
                with self.subTest(bad_args=bad_args):
                    err_res = subprocess.run(
                        [sys.executable, str(script), *bad_args, "--output", str(out_file)],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotEqual(err_res.returncode, 0)
                    self.assertIn("ERROR:", err_res.stderr)

            for field in ("finops_project_id", "backup_project_id", "backup_vault_id"):
                for bad_val in (True, 42):
                    with self.subTest(field=field, bad_val=bad_val):
                        bad_ctx = tmp_root / f"bad-{field}-{type(bad_val).__name__}.json"
                        payload = json.loads(brownfield_ctx.read_text(encoding="utf-8"))
                        payload["existing_landing_zone"][field] = bad_val
                        bad_ctx.write_text(json.dumps(payload), encoding="utf-8")
                        type_res = subprocess.run(
                            [
                                sys.executable,
                                str(script),
                                "--context",
                                str(bad_ctx),
                                "--output",
                                str(out_file),
                            ],
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        self.assertNotEqual(type_res.returncode, 0)
                        self.assertIn("ERROR:", type_res.stderr)

    def test_org_scanner_design_covers_d00_through_d17(self) -> None:
        scanner_doc = (
            REPO_ROOT / "docs" / "03-org-completeness-scanner-design.md"
        ).read_text(encoding="utf-8")
        self.assertIn("eighteen platform areas (`D00` through `D17`)", scanner_doc)
        self.assertIn("## 18-Area Control-Plane Checks", scanner_doc)
        for idx in range(18):
            check_id = f"`D{idx:02d}`"
            with self.subTest(check_id=check_id):
                self.assertIn(check_id, scanner_doc)
        for expected in (
            "prj-coe-finops-<hash4>",
            "fldr-coe",
            "fldr-network",
            "fldr-environments",
            "fldr-prod",
            "fldr-uat",
            "fldr-dev",
            "fldr-<env>-data-platform",
            "fldr-<env>-ai-platform",
            "fldr-<env>-app-platform",
            "fldr-prod-data-platform",
            "fldr-prod-ai-platform",
            "fldr-prod-app-platform",
            "BackupVault",
            "soft_delete_policy",
            "GCE_FIREWALL",
            "<prefix>_scc_findings",
            "compute.googleapis.com/SslPolicy",
            "Research lab & control tower",
            "ainotebooks.disableRootAccess",
            "disableFileDownloads",
            "explanationSpec",
            "FeatureOnlineStore",
            "ml_xai_audit_ledger",
            "roles/billing.viewer",
            "roles/backupdr.viewer",
            "roles/compute.viewer",
            "roles/resourcemanager.tagViewer",
            "roles/monitoring.viewer",
            "roles/securitycenter.adminViewer",
            "roles/aiplatform.viewer",
            "roles/notebooks.viewer",
            "Cloud Billing Account",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, scanner_doc)
        self.assertNotIn("roles/compute.networkViewer", scanner_doc)
        self.assertNotIn("roles/compute.orgFirewallPolicyUser", scanner_doc)

    def test_pqc_readiness_guidance(self) -> None:
        questionnaire = (REPO_ROOT / "QUESTIONNAIRE.md").read_text(encoding="utf-8")
        playbook = (REPO_ROOT / "docs" / "01-end-to-end-operational-playbook.md").read_text(encoding="utf-8")
        route_skill = (REPO_ROOT / ".agents" / "skills" / "route-architecture" / "SKILL.md").read_text(encoding="utf-8")
        bf_skill = (REPO_ROOT / ".agents" / "skills" / "brownfield-bridge" / "SKILL.md").read_text(encoding="utf-8")

        for token in (
            "### Post-Quantum Cryptography (PQC) Readiness",
            "enable_pqc_ssl_policy",
            "enable_pqc_kms_keys",
            "hybrid_connectivity_mode",
            "enable_pqc_sha_modules",
            "https://cloud.google.com/security/resources/post-quantum-cryptography",
            "https://docs.cloud.google.com/kms/docs/algorithms",
        ):
            self.assertIn(token, questionnaire)
        self.assertIn("audit-pqc-posture.sh --org", playbook)
        self.assertIn("enable_pqc_ssl_policy", route_skill)
        self.assertIn("ssl-policies list", bf_skill)

    def test_playbook_contains_complete_commands_and_variables(self) -> None:
        playbook = (REPO_ROOT / "docs" / "01-end-to-end-operational-playbook.md").read_text(
            encoding="utf-8"
        )
        for expected in (
            "foundation/01-org-governance foundation/02-security-network",
            "foundation/01-org-governance foundation/02-security-network data/enterprise/01-platform data/enterprise/03-data-science data/enterprise/02-governance-ops",
            "data/enterprise/03-data-science",
            "--from-gcs gs://<iac-outputs-bucket>/foundation-outputs.json",
            "--env dev",
            "--target data-science",
            "stages/enterprise",
            "gcp-data-science",
            "GCP_WIF_PROVIDER",
            "GCP_WIF_SERVICE_ACCOUNT",
            "GCP_ORG_GOV_WIF_SA",
            "GCP_NET_SEC_WIF_SA",
            "GCP_DATA_PLAT_WIF_SA",
            "GCP_DS_WIF_SA",
            "GCP_APP_WIF_SA",
            "tf_app_ci",
            "--target apps",
            "apps/enterprise",
            "fldr-coe",
            "fldr-network",
            "fldr-environments",
            "fldr-prod",
            "fldr-uat",
            "fldr-dev",
            "fldr-<env>-data-platform",
            "fldr-<env>-ai-platform",
            "fldr-<env>-app-platform",
            "fldr-<env>-<key>",
            "![Google Cloud folder and project hierarchy](../assets/folder-hierarchy.png)",
            "prj-coe-finops-<hash4>",
            "<prefix>_ops_telemetry.pipeline_runs",
            "make plan STAGE=<stage> ENV=<env> TFSTATE_BUCKET=<bucket>",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, playbook)

    def test_ci_workflow_security_hardening(self) -> None:
        workflow_files = sorted((REPO_ROOT / ".github" / "workflows").glob("*.yml"))
        self.assertGreaterEqual(len(workflow_files), 1)
        for wf_path in workflow_files:
            ci_text = wf_path.read_text(encoding="utf-8")
            with self.subTest(workflow=wf_path.name):
                self.assertRegex(ci_text, r"(?m)^permissions:\s*\n\s*contents:\s*read\s*$")
                self.assertNotIn("write-all", ci_text)
                uses_refs = re.findall(r"(?m)^\s*uses:\s*([^\s#]+)", ci_text)
                self.assertGreaterEqual(len(uses_refs), 2)
                for ref in uses_refs:
                    with self.subTest(action_ref=ref):
                        self.assertRegex(ref, r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}$")

                in_perms_block = False
                perms_indent = 0
                in_run_block = False
                run_indent = 0
                for line in ci_text.splitlines():
                    stripped = line.lstrip()
                    indent = len(line) - len(stripped)
                    if in_perms_block:
                        if stripped and indent <= perms_indent:
                            in_perms_block = False
                        elif stripped and not stripped.startswith("#"):
                            self.assertNotRegex(
                                stripped,
                                r":\s*write\b",
                                f"{wf_path.name}: Unapproved write permission in permissions: {stripped}",
                            )
                    if re.match(r"^permissions\s*:", stripped):
                        self.assertNotRegex(
                            stripped,
                            r":\s*(?:write-all|write)\b",
                            f"{wf_path.name}: Write scope on permissions line: {stripped}",
                        )
                        in_perms_block = True
                        perms_indent = indent
                        continue

                    run_match = re.match(r"^(?:-\s*)?run\s*:\s*(.*)$", stripped)
                    if run_match:
                        self.assertNotIn("${{", stripped, f"{wf_path.name}: Expression interpolation inside run:")
                        run_rhs = re.sub(r"\s+#.*$", "", run_match.group(1)).strip()
                        if run_rhs in ("|", ">", "|-", ">-", "|+", ">+"):
                            in_run_block = True
                            run_indent = indent
                        continue
                    if in_run_block:
                        if stripped and indent <= run_indent:
                            in_run_block = False
                        else:
                            self.assertNotIn("${{", line, f"{wf_path.name}: Expression interpolation inside run: block")

    def test_no_leaked_identifiers_secrets_or_deprecated_models(self) -> None:
        alnum_re = re.compile(r"[a-z0-9]+")
        for path in _iter_repo_files():
            text = path.read_text(encoding="utf-8")
            lowered = text.lower()
            rel = str(path.relative_to(REPO_ROOT))
            with self.subTest(file=rel):
                for ident in LEAKED_IDENTIFIERS:
                    self.assertNotIn(
                        ident.lower(),
                        lowered,
                        f"Leaked identifier '{ident}' found in {rel}",
                    )
                tokens = alnum_re.findall(lowered)
                for idx, tok in enumerate(tokens):
                    digest = hashlib.sha256(tok.encode("utf-8")).hexdigest()
                    self.assertNotIn(digest, FORBIDDEN_TOKEN_SHA256, f"Forbidden token digest {digest} in {rel}")
                    if idx + 1 < len(tokens):
                        pair_digest = hashlib.sha256((tok + tokens[idx + 1]).encode("utf-8")).hexdigest()
                        self.assertNotIn(pair_digest, FORBIDDEN_TOKEN_SHA256, f"Forbidden token pair digest {pair_digest} in {rel}")
                for pat in SECRET_PATTERNS:
                    self.assertIsNone(
                        pat.search(text),
                        f"Secret pattern {pat.pattern} found in {rel}",
                    )
                self.assertIsNone(
                    TWELVE_DIGIT_RE.search(text),
                    f"Literal 12-digit integer found in {rel}",
                )
                self.assertIsNone(
                    BILLING_ID_RE.search(text),
                    f"Hex billing ID pattern found in {rel}",
                )
                self.assertIsNone(
                    DEPRECATED_MODEL_RE.search(text),
                    f"Deprecated model ID found in {rel}",
                )
                for marker in MOCK_MARKERS:
                    self.assertNotIn(
                        marker,
                        lowered,
                        f"Mock marker '{marker}' found in {rel}",
                    )

    def test_no_emojis_section_symbol_or_banned_ai_words(self) -> None:
        word_patterns = {
            w: re.compile(rf"\b{re.escape(w)}\b", re.IGNORECASE)
            for w in BANNED_AI_WORDS
        }
        for path in _iter_repo_files():
            text = path.read_text(encoding="utf-8")
            rel = str(path.relative_to(REPO_ROOT))
            with self.subTest(file=rel):
                self.assertIsNone(
                    EMOJI_PATTERN.search(text),
                    f"Decorative emoji found in {rel}",
                )
                self.assertNotIn(
                    SECTION_SYMBOL,
                    text,
                    f"Forbidden section symbol found in {rel}",
                )
                for word, pat in word_patterns.items():
                    self.assertIsNone(
                        pat.search(text),
                        f"Banned AI word '{word}' found in {rel}",
                    )

    def test_markdown_sentences_are_short(self) -> None:
        for path in _iter_repo_files():
            if path.suffix != ".md":
                continue
            rel = str(path.relative_to(REPO_ROOT))
            content = path.read_text(encoding="utf-8")
            sentences = _extract_markdown_sentences(content)
            table_cells = _extract_markdown_table_cells(content)
            with self.subTest(markdown=rel):
                for sentence in sentences:
                    words = [w for w in sentence.split() if w]
                    tokens = WORD_TOKEN_RE.findall(sentence)
                    self.assertLessEqual(
                        len(words),
                        20,
                        f"Sentence exceeds 20 words ({len(words)}) in {rel}: {sentence}",
                    )
                    self.assertLessEqual(
                        len(tokens),
                        20,
                        f"Sentence exceeds 20 word tokens ({len(tokens)}) in {rel}: {sentence}",
                    )
                for cell in table_cells:
                    words = [w for w in cell.split() if w]
                    tokens = WORD_TOKEN_RE.findall(cell)
                    self.assertLessEqual(
                        len(words),
                        20,
                        f"Table cell exceeds 20 words ({len(words)}) in {rel}: {cell}",
                    )
                    self.assertLessEqual(
                        len(tokens),
                        20,
                        f"Table cell exceeds 20 word tokens ({len(tokens)}) in {rel}: {cell}",
                    )

    def test_visual_assets_have_valid_headers(self) -> None:
        webp_path = REPO_ROOT / "assets" / "cloud-city-launchpad.webp"
        gif_path = REPO_ROOT / "assets" / "cloud-city-launchpad.gif"
        png_path = REPO_ROOT / "assets" / "cloud-city-org-scanner.png"

        for asset_path in (webp_path, png_path):
            with self.subTest(asset=str(asset_path.relative_to(REPO_ROOT))):
                self.assertTrue(asset_path.is_file(), f"Missing {asset_path}")
                self.assertGreater(asset_path.stat().st_size, 100_000)

        webp_head = webp_path.read_bytes()[:12]
        self.assertEqual(webp_head[:4], b"RIFF")
        self.assertEqual(webp_head[8:12], b"WEBP")

        self.assertFalse(gif_path.exists(), f"Duplicate GIF asset must not exist: {gif_path}")

        png_head = png_path.read_bytes()[:8]
        self.assertEqual(png_head, b"\x89PNG\r\n\x1a\n")

    def test_readme_and_questionnaire_tshirt_tiers_github_plan_and_cost_floor(self) -> None:
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        questionnaire = (REPO_ROOT / "QUESTIONNAIRE.md").read_text(encoding="utf-8")

        for token in (
            "team_size_tier",
            "github_free",
            "github_team",
            "github_enterprise",
            "$0/mo",
            "$5,365.50/mo",
            "$2,555/mo/env",
            "CODEOWNERS",
            "Environment Required Reviewers",
        ):
            with self.subTest(readme_token=token):
                self.assertIn(token, readme)

        for token in (
            "team_size_tier",
            "github_plan",
            "github_free",
            "github_team",
            "github_enterprise",
            "asia-east2",
        ):
            with self.subTest(questionnaire_token=token):
                self.assertIn(token, questionnaire)

    def test_generate_brownfield_link_kms_iam_domain_export_gcs_and_print_commands(self) -> None:
        script = REPO_ROOT / "scripts" / "generate-brownfield-link.py"
        brownfield_ctx = REPO_ROOT / "examples" / "platform-context.brownfield.json"

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            out_file = tmp_root / "00_linked.auto.tfvars.json"

            # Verify --manage-kms-iam sets true, --no-manage-kms-iam sets false, and --domain-name emits domain_name.
            res_true = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(brownfield_ctx),
                    "--manage-kms-iam",
                    "--domain-name",
                    "retail-pos",
                    "--output",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_true.returncode, 0, res_true.stderr)
            linked_true = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertIs(linked_true["manage_kms_iam"], True)
            self.assertEqual(linked_true["domain_name"], "retail-pos")

            # Verify context boolean manage_kms_iam = true is preserved and --no-manage-kms-iam overrides it.
            ctx_true_path = tmp_root / "ctx-kms-true.json"
            ctx_payload = json.loads(brownfield_ctx.read_text(encoding="utf-8"))
            ctx_payload["existing_landing_zone"]["manage_kms_iam"] = True
            ctx_true_path.write_text(json.dumps(ctx_payload), encoding="utf-8")

            res_ctx_true = subprocess.run(
                [sys.executable, str(script), "--context", str(ctx_true_path), "--output", str(out_file)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_ctx_true.returncode, 0, res_ctx_true.stderr)
            self.assertIs(json.loads(out_file.read_text(encoding="utf-8"))["manage_kms_iam"], True)

            res_override_false = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(ctx_true_path),
                    "--no-manage-kms-iam",
                    "--output",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_override_false.returncode, 0, res_override_false.stderr)
            self.assertIs(json.loads(out_file.read_text(encoding="utf-8"))["manage_kms_iam"], False)

            # Verify invalid domain_name and invalid --export-gcs fail closed.
            bad_domain = subprocess.run(
                [sys.executable, str(script), "--context", str(brownfield_ctx), "--domain-name", "BAD_DOMAIN", "--output", str(out_file)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad_domain.returncode, 0)

            for bad_uri in ("", "s3://bucket/a.json", "gs://ab/a.json", "gs://BAD_BUCKET/a.json"):
                with self.subTest(bad_uri=bad_uri):
                    bad_gcs = subprocess.run(
                        [sys.executable, str(script), "--context", str(brownfield_ctx), "--export-gcs", bad_uri, "--output", str(out_file)],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(bad_gcs.returncode, 2, bad_gcs.stderr)

            # Verify --export-gcs resolves env subpath and uploads via gcloud storage cp.
            bin_dir = tmp_root / "bin"
            bin_dir.mkdir()
            gcs_store = tmp_root / "gcs"
            gcs_store.mkdir()
            gcloud_shim = bin_dir / "gcloud"
            gcloud_shim.write_text(
                "#!/usr/bin/env python3\n"
                "import os, shutil, sys\n"
                "from pathlib import Path\n"
                "store = Path(os.environ['TEST_GCS_STORE'])\n"
                "args = sys.argv[1:]\n"
                "assert args[:2] == ['storage', 'cp']\n"
                "dest = store / args[3].removeprefix('gs://')\n"
                "dest.parent.mkdir(parents=True, exist_ok=True)\n"
                "shutil.copyfile(args[2], dest)\n",
                encoding="utf-8",
            )
            gcloud_shim.chmod(0o755)
            env = os.environ.copy()
            env["PATH"] = f"{bin_dir}:{env['PATH']}"
            env["TEST_GCS_STORE"] = str(gcs_store)

            exp_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(brownfield_ctx),
                    "--env",
                    "uat",
                    "--export-gcs",
                    "gs://cust-iac-outputs/brownfield.json",
                    "--print-kms-commands",
                    "--output",
                    str(out_file),
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(exp_res.returncode, 0, exp_res.stderr)
            uploaded = gcs_store / "cust-iac-outputs" / "uat" / "brownfield.json"
            self.assertTrue(uploaded.is_file())
            self.assertEqual(json.loads(uploaded.read_text(encoding="utf-8"))["environment"], "uat")

            for expected_sa in (
                "COMPUTE_PROJECT_NUMBER=\"$(gcloud projects describe 'prj-uat-data-core-3b7e' --format='value(projectNumber)')\"",
                "gcloud kms keys add-iam-policy-binding data-cmek --project=prj-uat-data-gov-3b7e --location=asia-southeast1 --keyring=data-ring",
                "service-${COMPUTE_PROJECT_NUMBER}@gcp-sa-pubsub.iam.gserviceaccount.com",
                "service-${COMPUTE_PROJECT_NUMBER}@gcp-sa-datastream.iam.gserviceaccount.com",
                "service-${COMPUTE_PROJECT_NUMBER}@gcp-sa-workflows.iam.gserviceaccount.com",
                "service-${COMPUTE_PROJECT_NUMBER}@serverless-robot-prod.iam.gserviceaccount.com",
                "sa-batch-loader@prj-uat-data-core-3b7e.iam.gserviceaccount.com",
            ):
                self.assertIn(expected_sa, exp_res.stdout)
            self.assertNotIn("<COMPUTE_PROJECT_NUMBER>", exp_res.stdout)

            # Verify resolve_env_gcs_uri preserves shared/ paths across environments.
            spec = importlib.util.spec_from_file_location("generate_brownfield_link_shared", script)
            self.assertIsNotNone(spec)
            assert spec is not None and spec.loader is not None
            gbl = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(gbl)
            self.assertEqual(
                gbl.resolve_env_gcs_uri("gs://cust-iac-outputs/shared/01-org-governance-outputs.json", "dev"),
                "gs://cust-iac-outputs/shared/01-org-governance-outputs.json",
            )
            self.assertEqual(
                gbl.resolve_env_gcs_uri("gs://cust-iac-outputs/02-security-network-outputs.json", "dev"),
                "gs://cust-iac-outputs/dev/02-security-network-outputs.json",
            )

    def test_generate_brownfield_link_data_science_and_validation(self) -> None:
        script = REPO_ROOT / "scripts" / "generate-brownfield-link.py"
        brownfield_ctx = REPO_ROOT / "examples" / "platform-context.brownfield.json"
        greenfield_ctx = REPO_ROOT / "examples" / "platform-context.greenfield.json"

        spec = importlib.util.spec_from_file_location("generate_brownfield_link_ds", script)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        gbl = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gbl)

        expected_ds_vars = {
            "alert_notification_channel_ids",
            "bqml_schedule_cron",
            "core_project_id",
            "cpr_container_image",
            "cpr_model_artifact_uri",
            "cpr_model_sha256",
            "create_ml_audit_ledger_table",
            "deploy_cpr_model",
            "domain_name",
            "ds_exp_project_id",
            "ds_serving_track",
            "egress_connector_subnet_id",
            "enable_bqml_schedule",
            "enable_online_feature_store",
            "enable_scorer_service",
            "environment",
            "fairness_min_disparate_impact",
            "feature_group_source_table",
            "feature_online_store_max_nodes",
            "feature_online_store_min_nodes",
            "feature_sync_cron",
            "kms_key_id",
            "labels",
            "manage_kms_iam",
            "ml_artifact_repo_id",
            "ml_audit_dataset_id",
            "ml_audit_table_id",
            "ml_ops_project_id",
            "ml_worm_bucket_name",
            "prefix",
            "region",
            "scorer_container_image",
            "shap_additivity_tolerance",
            "silver_dataset_id",
            "vpc_id",
        }
        self.assertEqual(len(gbl.DATA_SCIENCE_DECLARED_VARS), 35)
        self.assertEqual(gbl.DATA_SCIENCE_DECLARED_VARS, expected_ds_vars)

        ds_vars_tf = (
            REPO_ROOT.parent / "gcp-data-science" / "stages" / "enterprise" / "variables.tf"
        )
        if ds_vars_tf.is_file():
            declared_ds_vars = set(
                re.findall(
                    r'^\s*variable\s+"([A-Za-z0-9_]+)"\s*\{',
                    ds_vars_tf.read_text(encoding="utf-8"),
                    re.MULTILINE,
                )
            )
            self.assertEqual(gbl.DATA_SCIENCE_DECLARED_VARS, declared_ds_vars)

        # Verify greenfield context passes validate_data_science_config directly.
        gf_payload = json.loads(greenfield_ctx.read_text(encoding="utf-8"))
        gbl.validate_data_science_config(gf_payload)

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            out_file = tmp_root / "ds_linked.auto.tfvars.json"

            # Verify --target data-science --no-manage-kms-iam --print-kms-commands.
            ds_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(brownfield_ctx),
                    "--target",
                    "data-science",
                    "--no-manage-kms-iam",
                    "--print-kms-commands",
                    "--output",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ds_res.returncode, 0, ds_res.stderr)
            self.assertEqual(stat.S_IMODE(out_file.stat().st_mode), 0o600)
            ds_linked = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(
                set(ds_linked.keys()),
                {
                    "core_project_id",
                    "create_ml_audit_ledger_table",
                    "ds_exp_project_id",
                    "ds_serving_track",
                    "egress_connector_subnet_id",
                    "enable_online_feature_store",
                    "environment",
                    "fairness_min_disparate_impact",
                    "kms_key_id",
                    "manage_kms_iam",
                    "ml_artifact_repo_id",
                    "ml_audit_dataset_id",
                    "ml_audit_table_id",
                    "ml_ops_project_id",
                    "ml_worm_bucket_name",
                    "prefix",
                    "region",
                    "shap_additivity_tolerance",
                    "silver_dataset_id",
                    "vpc_id",
                },
            )
            self.assertIs(ds_linked["create_ml_audit_ledger_table"], True)
            self.assertEqual(ds_linked["ds_exp_project_id"], "prj-dev-ds-exp-9f2a")
            self.assertEqual(ds_linked["ml_ops_project_id"], "prj-dev-ml-ops-9f2a")
            self.assertEqual(ds_linked["ds_serving_track"], "vertex_cpr_online")
            self.assertIs(ds_linked["enable_online_feature_store"], True)
            self.assertEqual(ds_linked["shap_additivity_tolerance"], 0.00001)
            self.assertEqual(ds_linked["fairness_min_disparate_impact"], 0.80)
            self.assertIs(ds_linked["manage_kms_iam"], False)
            self.assertNotIn("bronze_dataset_id", ds_linked)
            self.assertNotIn("landing_bucket_name", ds_linked)

            for expected_cmd in (
                "ML_OPS_PROJECT_NUMBER=\"$(gcloud projects describe 'prj-dev-ml-ops-9f2a' --format='value(projectNumber)')\"",
                "DS_EXP_PROJECT_NUMBER=\"$(gcloud projects describe 'prj-dev-ds-exp-9f2a' --format='value(projectNumber)')\"",
                "gcloud kms keys add-iam-policy-binding data-cmek --project=prj-dev-data-gov-9f2a --location=asia-southeast1 --keyring=data-ring",
                "serviceAccount:service-${ML_OPS_PROJECT_NUMBER}@gcp-sa-aiplatform.iam.gserviceaccount.com",
                "serviceAccount:service-${ML_OPS_PROJECT_NUMBER}@gcp-sa-artifactregistry.iam.gserviceaccount.com",
                "serviceAccount:service-${ML_OPS_PROJECT_NUMBER}@gs-project-accounts.iam.gserviceaccount.com",
                "serviceAccount:bq-${ML_OPS_PROJECT_NUMBER}@bigquery-encryption.iam.gserviceaccount.com",
                "serviceAccount:service-${ML_OPS_PROJECT_NUMBER}@gcp-sa-dataplex.iam.gserviceaccount.com",
                "serviceAccount:service-${ML_OPS_PROJECT_NUMBER}@serverless-robot-prod.iam.gserviceaccount.com",
                "serviceAccount:service-${ML_OPS_PROJECT_NUMBER}@gcp-sa-workflows.iam.gserviceaccount.com",
                "serviceAccount:service-${ML_OPS_PROJECT_NUMBER}@gcp-sa-pubsub.iam.gserviceaccount.com",
                "serviceAccount:service-${DS_EXP_PROJECT_NUMBER}@gcp-sa-notebooks.iam.gserviceaccount.com",
                "serviceAccount:service-${DS_EXP_PROJECT_NUMBER}@compute-system.iam.gserviceaccount.com",
            ):
                self.assertIn(expected_cmd, ds_res.stdout)

            # Verify --target data-science prints Shared VPC attachment and Cloud Run subnet IAM guidance when egress_connector_subnet_id is set.
            shared_vpc_out = tmp_root / "ds_shared_vpc.auto.tfvars.json"
            shared_vpc_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(brownfield_ctx),
                    "--target",
                    "data-science",
                    "--egress-connector-subnet-id",
                    "projects/prj-dev-network-9f2a/regions/asia-southeast1/subnetworks/acme-ds-subnet",
                    "--output",
                    str(shared_vpc_out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(shared_vpc_res.returncode, 0, shared_vpc_res.stderr)
            for expected_net_cmd in (
                "gcloud compute shared-vpc associated-projects add 'prj-dev-ml-ops-9f2a' --host-project='prj-dev-network-9f2a'",
                "gcloud compute networks subnets add-iam-policy-binding 'acme-ds-subnet' --project='prj-dev-network-9f2a' --region='asia-southeast1'",
                "service-${ML_OPS_PROJECT_NUMBER}@serverless-robot-prod.iam.gserviceaccount.com",
                "--role=roles/compute.networkUser",
            ):
                self.assertIn(expected_net_cmd, shared_vpc_res.stdout)

            # Verify uat/prod resolution for --target data-science has zero dev/9f2a leaks.
            for target_env, expected_hash in (("uat", "3b7e"), ("prod", "c41b")):
                with self.subTest(target_env=target_env):
                    env_out = tmp_root / f"ds-{target_env}.auto.tfvars.json"
                    env_res = subprocess.run(
                        [
                            sys.executable,
                            str(script),
                            "--context",
                            str(brownfield_ctx),
                            "--target",
                            "data-science",
                            "--env",
                            target_env,
                            "--output",
                            str(env_out),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(env_res.returncode, 0, env_res.stderr)
                    raw_text = env_out.read_text(encoding="utf-8")
                    self.assertNotIn("9f2a", raw_text)
                    self.assertNotIn("-dev-", raw_text)
                    env_linked = json.loads(raw_text)
                    self.assertEqual(env_linked["ds_exp_project_id"], f"prj-{target_env}-ds-exp-{expected_hash}")
                    self.assertEqual(env_linked["ml_ops_project_id"], f"prj-{target_env}-ml-ops-{expected_hash}")
                    self.assertEqual(env_linked["ml_worm_bucket_name"], f"acme-{target_env}-ml-worm-{expected_hash}")

            # Verify FSI Colab rejection, asia-southeast2 online Agent Platform Feature Store rejection, and FSI retention >= 2555.
            bad_cases = [
                (
                    "fsi_colab_true",
                    {
                        "compliance_profile": "regulated_fsi_rmit",
                        "data_science": {**gf_payload["data_science"], "enable_colab_enterprise": True},
                    },
                    "enable_colab_enterprise",
                ),
                (
                    "jakarta_online_feature_store",
                    {
                        "primary_region": "asia-southeast2",
                        "data_science": {**gf_payload["data_science"], "enable_online_feature_store": True},
                    },
                    "asia-southeast2",
                ),
                (
                    "fsi_low_retention",
                    {
                        "compliance_profile": "regulated_fsi_rmit",
                        "data_science": {**gf_payload["data_science"], "xai_audit_retention_days": 365},
                    },
                    "2555",
                ),
                (
                    "bad_shap_tolerance",
                    {
                        "data_science": {**gf_payload["data_science"], "shap_additivity_tolerance": 0.01},
                    },
                    "shap_additivity_tolerance",
                ),
                (
                    "bad_disparate_impact",
                    {
                        "data_science": {**gf_payload["data_science"], "fairness_min_disparate_impact": 1.2},
                    },
                    "fairness_min_disparate_impact",
                ),
                (
                    "bad_serving_track",
                    {
                        "data_science": {**gf_payload["data_science"], "ds_serving_track": "legacy_explain"},
                    },
                    "ds_serving_track",
                ),
                (
                    "extra_ds_key",
                    {
                        "data_science": {**gf_payload["data_science"], "extra_key": True},
                    },
                    "Invalid data_science keys",
                ),
            ]
            base_bf = json.loads(brownfield_ctx.read_text(encoding="utf-8"))
            for label, overrides, expected_err in bad_cases:
                with self.subTest(bad_case=label):
                    bad_ctx = tmp_root / f"{label}.json"
                    payload = {**base_bf, **overrides}
                    bad_ctx.write_text(json.dumps(payload), encoding="utf-8")
                    err_res = subprocess.run(
                        [
                            sys.executable,
                            str(script),
                            "--context",
                            str(bad_ctx),
                            "--target",
                            "data-science",
                            "--output",
                            str(out_file),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotEqual(err_res.returncode, 0)
                    self.assertIn(expected_err, err_res.stderr)

    def test_generate_brownfield_link_apps_target_uat_and_validation(self) -> None:
        script = REPO_ROOT / "scripts" / "generate-brownfield-link.py"
        brownfield_ctx = REPO_ROOT / "examples" / "platform-context.brownfield.json"

        spec = importlib.util.spec_from_file_location("generate_brownfield_link_apps", script)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        gbl = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gbl)

        expected_apps_vars = {
            "app_admins_group",
            "app_folder_id",
            "applications",
            "auto_unique_suffix",
            "billing_account",
            "deletion_protection",
            "enforce_vpc_sc",
            "environment",
            "environment_app_folder_ids",
            "finops_tag_value_ids",
            "kms_key_id",
            "labels",
            "manage_kms_iam",
            "manage_vpc_sc",
            "prefix",
            "project_deletion_policy",
            "project_suffix",
            "propagation_wait_seconds",
            "region",
            "shared_artifact_registry_id",
            "shared_vpc_host_project_id",
            "subnet_id",
            "vpc_id",
            "vpc_sc_perimeter_name",
        }
        self.assertEqual(len(gbl.APPS_DECLARED_VARS), 24)
        self.assertEqual(gbl.APPS_DECLARED_VARS, expected_apps_vars)

        apps_vars_tf = (
            REPO_ROOT.parent / "gcp-foundation" / "apps" / "enterprise" / "variables.tf"
        )
        if apps_vars_tf.is_file():
            declared_apps_vars = set(
                re.findall(
                    r'^\s*variable\s+"([A-Za-z0-9_]+)"\s*\{',
                    apps_vars_tf.read_text(encoding="utf-8"),
                    re.MULTILINE,
                )
            )
            self.assertEqual(gbl.APPS_DECLARED_VARS, declared_apps_vars)

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            out_file = tmp_root / "apps_linked.auto.tfvars.json"
            ctx_payload = json.loads(brownfield_ctx.read_text(encoding="utf-8"))
            ctx_payload["existing_landing_zone"]["by_environment"]["uat"] = {
                **ctx_payload["existing_landing_zone"]["by_environment"]["uat"],
                "core_project_id": "prj-uat-data-core-d3e4",
                "compute_project_id": "prj-uat-data-core-d3e4",
                "kms_key_id": "projects/prj-uat-data-gov-d3e4/locations/asia-southeast1/keyRings/data-ring/cryptoKeys/data-cmek",
                "vpc_id": "projects/prj-uat-network-d3e4/global/networks/acme-shared-vpc",
                "subnet_id": "projects/prj-uat-network-d3e4/regions/asia-southeast1/subnetworks/acme-etl-subnet",
            }
            uat_ctx = tmp_root / "uat-context.json"
            uat_ctx.write_text(json.dumps(ctx_payload), encoding="utf-8")

            test_billing = "-".join(["111111", "222222", "ABCDEF"])
            res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(uat_ctx),
                    "--target",
                    "apps",
                    "--environment",
                    "uat",
                    "--billing-account",
                    test_billing,
                    "--app-folder-id",
                    "1000000001",
                    "--project-deletion-policy",
                    "PREVENT",
                    "--no-manage-kms-iam",
                    "--print-kms-commands",
                    "--output",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(stat.S_IMODE(out_file.stat().st_mode), 0o600)
            linked = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(linked["environment"], "uat")
            self.assertEqual(linked["billing_account"], test_billing)
            self.assertEqual(linked["app_folder_id"], "1000000001")
            self.assertEqual(linked["shared_vpc_host_project_id"], "prj-uat-network-d3e4")
            self.assertEqual(linked["app_admins_group"], "grp-app-admins@example.com")
            self.assertIn("app1", linked["applications"])
            self.assertEqual(linked["project_suffix"], "a1b2")
            self.assertEqual(linked["project_deletion_policy"], "PREVENT")
            self.assertIs(linked["manage_kms_iam"], False)
            self.assertTrue(set(linked.keys()).issubset(expected_apps_vars))

            for expected_cmd in (
                "gcloud compute shared-vpc associated-projects add '<APP_PROJECT_ID>' --host-project='prj-uat-network-d3e4'",
                "--role=roles/compute.networkUser",
                "serviceAccount:service-${APP_PROJECT_NUMBER}@serverless-robot-prod.iam.gserviceaccount.com",
                "serviceAccount:${APP_PROJECT_NUMBER}@cloudservices.gserviceaccount.com",
                "serviceAccount:service-${APP_PROJECT_NUMBER}@container-engine-robot.iam.gserviceaccount.com",
                "--role=roles/container.hostServiceAgentUser",
                "gcp-sa-cloud-sql.iam.gserviceaccount.com",
                "gcp-sa-artifactregistry.iam.gserviceaccount.com",
                "compute-system.iam.gserviceaccount.com",
            ):
                self.assertIn(expected_cmd, res.stdout)

            # Verify PROJECT_SUFFIX_RE enforces 1-4 chars (accepts "a1b2"/"01", rejects "12345").
            for valid_suffix in ("a1b2", "01", "a"):
                with self.subTest(valid_suffix=valid_suffix):
                    self.assertIsNotNone(gbl.PROJECT_SUFFIX_RE.match(valid_suffix))
                    ok_suffix_res = subprocess.run(
                        [
                            sys.executable,
                            str(script),
                            "--context",
                            str(uat_ctx),
                            "--target",
                            "apps",
                            "--environment",
                            "uat",
                            "--project-suffix",
                            valid_suffix,
                            "--output",
                            str(out_file),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(ok_suffix_res.returncode, 0, ok_suffix_res.stderr)
                    self.assertEqual(
                        json.loads(out_file.read_text(encoding="utf-8"))["project_suffix"],
                        valid_suffix,
                    )
            for invalid_suffix in ("12345", "-abc", "abc-"):
                with self.subTest(invalid_suffix=invalid_suffix):
                    self.assertIsNone(gbl.PROJECT_SUFFIX_RE.match(invalid_suffix))
                    bad_suffix_res = subprocess.run(
                        [
                            sys.executable,
                            str(script),
                            "--context",
                            str(uat_ctx),
                            "--target",
                            "apps",
                            "--environment",
                            "uat",
                            f"--project-suffix={invalid_suffix}",
                            "--output",
                            str(out_file),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotEqual(bad_suffix_res.returncode, 0)
                    self.assertIn("Invalid project_suffix", bad_suffix_res.stderr)

            bad_cases = [
                (
                    "bad_enterprise_teams_missing",
                    {"enterprise_teams": {"cloudops_admins_group": "grp-cloudops@example.com"}},
                    "Invalid enterprise_teams keys",
                ),
                (
                    "bad_applications_type",
                    {"applications": {"enable_apps": "yes", "shared_artifact_registry": True, "workloads": {}}},
                    "applications.enable_apps must be a boolean",
                ),
                (
                    "bad_department_budgets",
                    {"finops": {**ctx_payload["finops"], "department_budgets": {"data": -5}}},
                    "finops.department_budgets.data must be a positive number",
                ),
                (
                    "bad_workload_budgets_empty_scope",
                    {
                        "finops": {
                            **ctx_payload["finops"],
                            "workload_budgets": {
                                "data-platform": {"amount": 500, "projects": [], "labels": {}}
                            },
                        }
                    },
                    "finops.workload_budgets.data-platform must specify projects or labels",
                ),
                (
                    "bad_workload_budgets_two_labels",
                    {
                        "finops": {
                            **ctx_payload["finops"],
                            "workload_budgets": {
                                "data-platform": {
                                    "amount": 500,
                                    "projects": [],
                                    "labels": {"a": "1", "b": "2"},
                                }
                            },
                        }
                    },
                    "finops.workload_budgets.data-platform.labels supports at most 1 label key",
                ),
                (
                    "bad_dedicated_secops",
                    {"scc": {**ctx_payload["scc"], "create_dedicated_secops_project": "true"}},
                    "scc.create_dedicated_secops_project must be a boolean",
                ),
            ]
            for label, overrides, expected_err in bad_cases:
                with self.subTest(bad_case=label):
                    bad_ctx = tmp_root / f"{label}.json"
                    bad_ctx.write_text(json.dumps({**ctx_payload, **overrides}), encoding="utf-8")
                    bad_res = subprocess.run(
                        [
                            sys.executable,
                            str(script),
                            "--context",
                            str(bad_ctx),
                            "--target",
                            "apps",
                            "--output",
                            str(out_file),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotEqual(bad_res.returncode, 0)
                    self.assertIn(expected_err, bad_res.stderr)

    def test_suggest_company_acronym_and_org_name_cli(self) -> None:
        script = REPO_ROOT / "scripts" / "generate-brownfield-link.py"
        spec = importlib.util.spec_from_file_location("generate_brownfield_link_acronym", script)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        gbl = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gbl)

        for org_name, expected in (
            ("Example Global Retail Ltd", "egr"),
            ("Example Global Retail Holdings Ltd", "egr"),
            ("Sample Financial Group", "sfg"),
            ("Sample Financial Group Berhad", "sfg"),
            ("Example Utility Berhad", "eub"),
            ("Sample Cloud Analytics Sdn Bhd", "sca"),
            ("Acme Sample Bank Bhd", "asb"),
            ("9Sample Retail Mart Bhd", "c9rm"),
            ("123 Example Cloud Ltd", "c1ec"),
            ("Acme Corp", "acm"),
            ("Alpha Beta Gamma Delta Inc", "abgd"),
            ("One Two Three Four Five Six Seven Ltd", "ottffs"),
        ):
            with self.subTest(org_name=org_name):
                self.assertEqual(gbl.suggest_company_acronym(org_name), expected)

        with tempfile.TemporaryDirectory() as tmp_dir:
            out_file = Path(tmp_dir) / "org_apps.auto.tfvars.json"
            res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--target",
                    "apps",
                    "--org-name",
                    "Example Global Retail Ltd",
                    "--region",
                    "asia-southeast1",
                    "--env",
                    "uat",
                    "--billing-account",
                    "000000-000000-000000",
                    "--app-folder-id",
                    "1000000001",
                    "--output",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("Suggested prefix 'egr'", res.stdout)
            linked = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(linked["prefix"], "egr")
            self.assertEqual(linked["environment"], "uat")

    def test_brownfield_required_fields_fallbacks_and_sibling_contracts(self) -> None:
        script = REPO_ROOT / "scripts" / "generate-brownfield-link.py"
        brownfield_ctx = REPO_ROOT / "examples" / "platform-context.brownfield.json"
        base_payload = json.loads(brownfield_ctx.read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            out_file = tmp_root / "out.auto.tfvars.json"

            # (a1) Missing required fields for --target data-science fail closed.
            ds_required = (
                "ds_exp_project_id",
                "ml_ops_project_id",
                "core_project_id",
                "silver_dataset_id",
                "ml_artifact_repo_id",
                "ml_audit_dataset_id",
            )
            for missing_field in ds_required:
                with self.subTest(target="data-science", missing_field=missing_field):
                    payload = json.loads(json.dumps(base_payload))
                    payload["existing_landing_zone"].pop(missing_field, None)
                    for env_obj in payload["existing_landing_zone"]["by_environment"].values():
                        env_obj.pop(missing_field, None)
                    ctx_path = tmp_root / f"missing-ds-{missing_field}.json"
                    ctx_path.write_text(json.dumps(payload), encoding="utf-8")
                    res = subprocess.run(
                        [
                            sys.executable,
                            str(script),
                            "--context",
                            str(ctx_path),
                            "--target",
                            "data-science",
                            "--output",
                            str(out_file),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotEqual(res.returncode, 0)
                    self.assertIn(f"Missing required brownfield field: {missing_field}", res.stderr)

            # core_storage_project_id satisfies core_project_id for --target data-science.
            alias_ds_payload = json.loads(json.dumps(base_payload))
            alias_ds_payload["existing_landing_zone"].pop("core_project_id", None)
            alias_ds_payload["existing_landing_zone"]["core_storage_project_id"] = "prj-dev-data-core-9f2a"
            for env_obj in alias_ds_payload["existing_landing_zone"]["by_environment"].values():
                core_val = env_obj.pop("core_project_id", None)
                if core_val:
                    env_obj["core_storage_project_id"] = core_val
            alias_ds_ctx = tmp_root / "alias-ds.json"
            alias_ds_ctx.write_text(json.dumps(alias_ds_payload), encoding="utf-8")
            alias_ds_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(alias_ds_ctx),
                    "--target",
                    "data-science",
                    "--output",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(alias_ds_res.returncode, 0, alias_ds_res.stderr)
            self.assertEqual(
                json.loads(out_file.read_text(encoding="utf-8"))["core_project_id"],
                "prj-dev-data-core-9f2a",
            )

            # (a2) Missing required fields for --target apps fail closed.
            for missing_apps_field in ("billing_account", "app_folder_id"):
                with self.subTest(target="apps", missing_field=missing_apps_field):
                    payload = json.loads(json.dumps(base_payload))
                    payload["existing_landing_zone"].pop(missing_apps_field, None)
                    ctx_path = tmp_root / f"missing-apps-{missing_apps_field}.json"
                    ctx_path.write_text(json.dumps(payload), encoding="utf-8")
                    res = subprocess.run(
                        [
                            sys.executable,
                            str(script),
                            "--context",
                            str(ctx_path),
                            "--target",
                            "apps",
                            "--output",
                            str(out_file),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotEqual(res.returncode, 0)
                    self.assertIn(
                        f"Missing required brownfield field: {missing_apps_field}",
                        res.stderr,
                    )

            for cli_args, expected_missing in (
                (
                    ["--region", "asia-southeast1", "--env", "dev", "--billing-account", "000000-000000-000000", "--app-folder-id", "1000000001"],
                    "prefix",
                ),
                (
                    ["--prefix", "acme", "--env", "dev", "--billing-account", "000000-000000-000000", "--app-folder-id", "1000000001"],
                    "region",
                ),
                (
                    ["--prefix", "acme", "--region", "asia-southeast1", "--billing-account", "000000-000000-000000", "--app-folder-id", "1000000001"],
                    "environment",
                ),
            ):
                with self.subTest(cli_args=cli_args):
                    cli_missing = subprocess.run(
                        [
                            sys.executable,
                            str(script),
                            "--target",
                            "apps",
                            *cli_args,
                            "--output",
                            str(out_file),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotEqual(cli_missing.returncode, 0)
                    self.assertIn(f"Missing required brownfield field: {expected_missing}", cli_missing.stderr)

            # (b) subnet_id -> egress_connector_subnet_id fallback and ai_subnet_id / notification_channel_ids mapping on data-science.
            fallback_payload = json.loads(json.dumps(base_payload))
            fallback_payload["existing_landing_zone"]["notification_channel_ids"] = [
                "projects/prj-dev-data-core-9f2a/notificationChannels/1000000001"
            ]
            fallback_ctx = tmp_root / "fallback-ds.json"
            fallback_ctx.write_text(json.dumps(fallback_payload), encoding="utf-8")

            ds_fallback_out = tmp_root / "ds-fallback.auto.tfvars.json"
            ds_fallback_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(fallback_ctx),
                    "--target",
                    "data-science",
                    "--output",
                    str(ds_fallback_out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ds_fallback_res.returncode, 0, ds_fallback_res.stderr)
            ds_fallback_data = json.loads(ds_fallback_out.read_text(encoding="utf-8"))
            self.assertEqual(
                ds_fallback_data["egress_connector_subnet_id"],
                "projects/prj-dev-network-9f2a/regions/asia-southeast1/subnetworks/acme-etl-subnet",
            )
            self.assertEqual(
                ds_fallback_data["alert_notification_channel_ids"],
                ["projects/prj-dev-data-core-9f2a/notificationChannels/1000000001"],
            )
            self.assertIn(
                "gcloud compute shared-vpc associated-projects add 'prj-dev-ml-ops-9f2a' --host-project='prj-dev-network-9f2a'",
                ds_fallback_res.stdout,
            )

            # ai_subnet_id takes precedence over subnet_id for data-science while ingestion keeps subnet_id & notification_channel_ids.
            ai_subnet_payload = json.loads(json.dumps(fallback_payload))
            ai_subnet_payload["existing_landing_zone"]["ai_subnet_id"] = (
                "projects/prj-dev-network-9f2a/regions/asia-southeast1/subnetworks/acme-ai-subnet"
            )
            ai_subnet_ctx = tmp_root / "ai-subnet.json"
            ai_subnet_ctx.write_text(json.dumps(ai_subnet_payload), encoding="utf-8")

            ds_ai_out = tmp_root / "ds-ai.auto.tfvars.json"
            ds_ai_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(ai_subnet_ctx),
                    "--target",
                    "data-science",
                    "--output",
                    str(ds_ai_out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ds_ai_res.returncode, 0, ds_ai_res.stderr)
            ds_ai_data = json.loads(ds_ai_out.read_text(encoding="utf-8"))
            self.assertEqual(
                ds_ai_data["egress_connector_subnet_id"],
                "projects/prj-dev-network-9f2a/regions/asia-southeast1/subnetworks/acme-ai-subnet",
            )

            ing_out = tmp_root / "ing-ai.auto.tfvars.json"
            ing_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(ai_subnet_ctx),
                    "--target",
                    "ingestion",
                    "--output",
                    str(ing_out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ing_res.returncode, 0, ing_res.stderr)
            ing_data = json.loads(ing_out.read_text(encoding="utf-8"))
            self.assertEqual(
                ing_data["subnet_id"],
                "projects/prj-dev-network-9f2a/regions/asia-southeast1/subnetworks/acme-etl-subnet",
            )
            self.assertEqual(
                ing_data["notification_channel_ids"],
                ["projects/prj-dev-data-core-9f2a/notificationChannels/1000000001"],
            )
            self.assertNotIn("egress_connector_subnet_id", ing_data)
            self.assertNotIn("alert_notification_channel_ids", ing_data)

            # (c) Every generated key from examples/platform-context.brownfield.json for all 3 targets exists in real sibling variables.tf.
            sibling_targets = (
                ("ingestion", REPO_ROOT.parent / "gcp-data-ingestion" / "stages" / "enterprise" / "variables.tf"),
                ("data-science", REPO_ROOT.parent / "gcp-data-science" / "stages" / "enterprise" / "variables.tf"),
                ("apps", REPO_ROOT.parent / "gcp-foundation" / "apps" / "enterprise" / "variables.tf"),
            )
            for target_name, sibling_vars_tf in sibling_targets:
                with self.subTest(target=target_name):
                    target_out = tmp_root / f"example-{target_name}.auto.tfvars.json"
                    target_res = subprocess.run(
                        [
                            sys.executable,
                            str(script),
                            "--context",
                            str(brownfield_ctx),
                            "--target",
                            target_name,
                            "--output",
                            str(target_out),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(target_res.returncode, 0, target_res.stderr)
                    self.assertEqual(stat.S_IMODE(target_out.stat().st_mode), 0o600)
                    emitted_keys = set(json.loads(target_out.read_text(encoding="utf-8")).keys())
                    self.assertTrue(emitted_keys)
                    if sibling_vars_tf.is_file():
                        sibling_declared = set(
                            re.findall(
                                r'^\s*variable\s+"([A-Za-z0-9_]+)"\s*\{',
                                sibling_vars_tf.read_text(encoding="utf-8"),
                                re.MULTILINE,
                            )
                        )
                        self.assertTrue(
                            emitted_keys.issubset(sibling_declared),
                            f"Undeclared keys for {target_name}: {sorted(emitted_keys - sibling_declared)}",
                        )

    def test_generate_brownfield_link_merged_vs_split_compute_project(self) -> None:
        script = REPO_ROOT / "scripts" / "generate-brownfield-link.py"
        brownfield_ctx = REPO_ROOT / "examples" / "platform-context.brownfield.json"
        base_payload = json.loads(brownfield_ctx.read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)

            # (a) Omitting compute_project_id defaults compute_project_id and etl_compute_project_id to core_project_id.
            merged_payload = json.loads(json.dumps(base_payload))
            merged_payload["existing_landing_zone"].pop("compute_project_id", None)
            for env_obj in merged_payload["existing_landing_zone"]["by_environment"].values():
                env_obj.pop("compute_project_id", None)
            merged_ctx = tmp_root / "merged-compute.json"
            merged_ctx.write_text(json.dumps(merged_payload), encoding="utf-8")

            merged_out = tmp_root / "merged.auto.tfvars.json"
            merged_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(merged_ctx),
                    "--env",
                    "dev",
                    "--output",
                    str(merged_out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(merged_res.returncode, 0, merged_res.stderr)
            merged_linked = json.loads(merged_out.read_text(encoding="utf-8"))
            self.assertEqual(merged_linked["core_project_id"], "prj-dev-data-core-9f2a")
            self.assertEqual(merged_linked["compute_project_id"], "prj-dev-data-core-9f2a")
            self.assertEqual(merged_linked["etl_compute_project_id"], "prj-dev-data-core-9f2a")

            # Also verify core_storage_project_id alias populates compute_project_id when compute_project_id is omitted.
            alias_merged_payload = json.loads(json.dumps(base_payload))
            alias_merged_payload["existing_landing_zone"] = {
                "core_storage_project_id": "prj-dev-data-core-9f2a",
                "bronze_dataset_id": "bronze",
                "landing_bucket_name": "acme-dev-raw-landing-9f2a",
                "dataform_repository_name": "medallion-repo",
            }
            alias_merged_ctx = tmp_root / "alias-merged.json"
            alias_merged_ctx.write_text(json.dumps(alias_merged_payload), encoding="utf-8")
            alias_merged_out = tmp_root / "alias-merged.auto.tfvars.json"
            alias_merged_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(alias_merged_ctx),
                    "--output",
                    str(alias_merged_out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(alias_merged_res.returncode, 0, alias_merged_res.stderr)
            alias_merged_linked = json.loads(alias_merged_out.read_text(encoding="utf-8"))
            self.assertEqual(alias_merged_linked["core_project_id"], "prj-dev-data-core-9f2a")
            self.assertEqual(alias_merged_linked["compute_project_id"], "prj-dev-data-core-9f2a")
            self.assertEqual(alias_merged_linked["etl_compute_project_id"], "prj-dev-data-core-9f2a")

            # (b) Explicitly setting compute_project_id = "prj-dev-data-etl-9f2a" preserves the split project ID.
            split_payload = json.loads(json.dumps(base_payload))
            split_payload["existing_landing_zone"]["compute_project_id"] = "prj-dev-data-etl-9f2a"
            split_payload["existing_landing_zone"]["by_environment"]["dev"]["compute_project_id"] = (
                "prj-dev-data-etl-9f2a"
            )
            split_ctx = tmp_root / "split-compute.json"
            split_ctx.write_text(json.dumps(split_payload), encoding="utf-8")

            split_out = tmp_root / "split.auto.tfvars.json"
            split_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--context",
                    str(split_ctx),
                    "--env",
                    "dev",
                    "--output",
                    str(split_out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(split_res.returncode, 0, split_res.stderr)
            split_linked = json.loads(split_out.read_text(encoding="utf-8"))
            self.assertEqual(split_linked["core_project_id"], "prj-dev-data-core-9f2a")
            self.assertEqual(split_linked["compute_project_id"], "prj-dev-data-etl-9f2a")
            self.assertEqual(split_linked["etl_compute_project_id"], "prj-dev-data-etl-9f2a")

    def test_playbook_data_science_linking_and_split_gcs_exports(self) -> None:
        playbook = (REPO_ROOT / "docs" / "01-end-to-end-operational-playbook.md").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            "./scripts/link-stages.sh --env <env> foundation/01-org-governance foundation/02-security-network data/enterprise/01-platform data/enterprise/03-data-science",
            playbook,
        )
        foundation_export = (
            "./scripts/link-stages.sh --env <env> \\\n"
            "  --export-gcs gs://<iac-outputs-bucket>/<env>/foundation-outputs.json \\\n"
            "  foundation/01-org-governance foundation/02-security-network data/enterprise/01-platform data/enterprise/03-data-science data/enterprise/02-governance-ops"
        )
        apps_export = (
            "./scripts/link-stages.sh --env <env> \\\n"
            "  --export-gcs gs://<iac-outputs-bucket>/<env>/apps-enterprise-outputs.json \\\n"
            "  apps/enterprise"
        )
        self.assertIn(foundation_export, playbook)
        self.assertIn(apps_export, playbook)

    def test_kms_commands_apps_data_science_and_domain_ingestion(self) -> None:
        script = REPO_ROOT / "scripts" / "generate-brownfield-link.py"
        spec = importlib.util.spec_from_file_location("generate_brownfield_link_kms", script)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        gbl = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gbl)

        kms_key = "projects/prj-dev-data-gov-9f2a/locations/asia-southeast1/keyRings/data-ring/cryptoKeys/data-cmek"

        apps_cmds = "\n".join(
            gbl.format_kms_binding_commands(
                {"kms_key_id": kms_key, "prefix": "acme", "environment": "dev"},
                target="apps",
            )
        )
        self.assertIn(
            "serviceAccount:service-${APP_PROJECT_NUMBER}@gcp-sa-secretmanager.iam.gserviceaccount.com",
            apps_cmds,
        )

        ds_cmds = "\n".join(
            gbl.format_kms_binding_commands(
                {
                    "kms_key_id": kms_key,
                    "prefix": "acme",
                    "ml_ops_project_id": "prj-dev-ml-ops-9f2a",
                    "ds_exp_project_id": "prj-dev-ds-exp-9f2a",
                },
                target="data-science",
            )
        )
        for expected_member in (
            "serviceAccount:acme-xai-scorer@prj-dev-ml-ops-9f2a.iam.gserviceaccount.com",
            "serviceAccount:acme-cpr-dep@prj-dev-ml-ops-9f2a.iam.gserviceaccount.com",
            "serviceAccount:acme-bqml-wf@prj-dev-ml-ops-9f2a.iam.gserviceaccount.com",
            "serviceAccount:service-${DS_EXP_PROJECT_NUMBER}@gcp-sa-aiplatform.iam.gserviceaccount.com",
        ):
            self.assertIn(expected_member, ds_cmds)

        long_ds_cmds = "\n".join(
            gbl.format_kms_binding_commands(
                {
                    "kms_key_id": kms_key,
                    "prefix": "acme",
                    "domain_name": "consumer-banking-x",
                    "ml_ops_project_id": "prj-dev-ml-ops-9f2a",
                    "ds_exp_project_id": "prj-dev-ds-exp-9f2a",
                },
                target="data-science",
            )
        )
        for line in long_ds_cmds.splitlines():
            if "@prj-dev-ml-ops-9f2a.iam.gserviceaccount.com" in line:
                member_email = line.split("--member=serviceAccount:", 1)[1].split(" ", 1)[0]
                account_id = member_email.split("@", 1)[0]
                self.assertLessEqual(len(account_id), 30)
                self.assertFalse(account_id.endswith("-"))

        ing_domain_cmds = "\n".join(
            gbl.format_kms_binding_commands(
                {
                    "kms_key_id": kms_key,
                    "prefix": "acme",
                    "domain_name": "retail-pos",
                    "compute_project_id": "prj-dev-data-core-9f2a",
                },
                target="ingestion",
            )
        )
        self.assertIn(
            "serviceAccount:acme-retail-pos-batch-loader@prj-dev-data-core-9f2a.iam.gserviceaccount.com",
            ing_domain_cmds,
        )

        ing_long_domain_cmds = "\n".join(
            gbl.format_kms_binding_commands(
                {
                    "kms_key_id": kms_key,
                    "prefix": "acme",
                    "domain_name": "consumer-banking-x",
                    "compute_project_id": "prj-dev-data-core-9f2a",
                },
                target="ingestion",
            )
        )
        self.assertIn(
            "serviceAccount:acme-consumer-banking-x-batch@prj-dev-data-core-9f2a.iam.gserviceaccount.com",
            ing_long_domain_cmds,
        )

    def test_short_acronyms_app_keys_and_shared_ar_validation(self) -> None:
        script = REPO_ROOT / "scripts" / "generate-brownfield-link.py"
        spec = importlib.util.spec_from_file_location("generate_brownfield_link_val", script)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        gbl = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gbl)

        for short_org in ("AI Co", "Go Corp", "HP Ltd", "9", "X", "9A", "A B"):
            with self.subTest(short_org=short_org):
                acronym = gbl.suggest_company_acronym(short_org)
                self.assertGreaterEqual(len(acronym), 3)
                self.assertLessEqual(len(acronym), 8)
                self.assertRegex(acronym, gbl.PREFIX_RE)

        base_apps = {
            "enable_apps": True,
            "shared_artifact_registry": True,
            "workloads": {
                "ab": {
                    "display_name": "AB",
                    "enable_cloud_run": True,
                    "enable_gke": False,
                    "enable_cloud_sql": False,
                    "admin_group": "grp-ab-admins@example.com",
                    "developer_group": "grp-ab-devs@example.com",
                }
            },
        }
        gbl.validate_applications_config({"applications": base_apps})

        for bad_key in ("a", "app1234", "App1", "app_1", "app-", "-app", " app1 "):
            with self.subTest(bad_key=bad_key):
                bad_payload = {
                    "applications": {
                        "enable_apps": True,
                        "shared_artifact_registry": True,
                        "workloads": {bad_key: base_apps["workloads"]["ab"]},
                    }
                }
                with self.assertRaises(ValueError):
                    gbl.validate_applications_config(bad_payload)

        valid_ar_values = {
            "prefix": "acme",
            "region": "asia-southeast1",
            "environment": "dev",
            "billing_account": "000000-000000-000000",
            "app_folder_id": "1000000001",
            "shared_artifact_registry_id": (
                "projects/prj-coe-ar-a1b2/locations/asia-southeast1/repositories/golden-images"
            ),
        }
        gbl.validate_inputs(valid_ar_values, target="apps")

        for bad_ar in (
            "asia-southeast1-docker.pkg.dev/prj-coe-ar-a1b2/golden-images",
            "golden-images",
        ):
            with self.subTest(bad_ar=bad_ar):
                bad_ar_values = dict(valid_ar_values)
                bad_ar_values["shared_artifact_registry_id"] = bad_ar
                with self.assertRaises(ValueError):
                    gbl.validate_inputs(bad_ar_values, target="apps")

    def test_preflight_folder_and_org_prefix_validation(self) -> None:
        script = REPO_ROOT / "scripts" / "preflight-check.sh"
        for flag, valid_id, expected_describe in (
            ("--folder", "folders/1234567", "gcloud resource-manager folders describe 1234567"),
            ("--folder", "123456", "gcloud resource-manager folders describe 123456"),
            ("--org", "organizations/1234567", "gcloud organizations describe 1234567"),
            ("--org", "123456", "gcloud organizations describe 123456"),
        ):
            with self.subTest(flag=flag, valid_id=valid_id):
                res = subprocess.run(
                    ["bash", str(script), "--dry-run", flag, valid_id],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertIn(expected_describe, res.stdout)

        for flag, bad_id in (
            ("--folder", "12345"),
            ("--folder", "folders/abc"),
            ("--folder", "organizations/1234567"),
            ("--org", "12345"),
            ("--org", "organizations/xyz"),
            ("--org", "folders/1234567"),
        ):
            with self.subTest(flag=flag, bad_id=bad_id):
                res = subprocess.run(
                    ["bash", str(script), "--dry-run", flag, bad_id],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(res.returncode, 0)

    def test_audit_suite_uniformity_tree_fetch_and_remote_docs_coverage(self) -> None:
        audit_script = REPO_ROOT / "scripts" / "audit-suite-uniformity.py"
        spec = importlib.util.spec_from_file_location("audit_suite_uniformity_test", audit_script)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        asu = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(asu)

        tree_payload = {
            "tree": [
                {"path": "docs", "type": "tree"},
                {"path": "docs/01-arch.md", "type": "blob"},
                {"path": "docs/sub/extra.md", "type": "blob"},
                {"path": "docs/notes.txt", "type": "blob"},
                {"path": ".agents/skills/demo/SKILL.md", "type": "blob"},
                {"path": "README.md", "type": "blob"},
                {"path": "other/random.md", "type": "blob"},
                {"path": "../escape.md", "type": "blob"},
            ]
        }
        self.assertEqual(
            asu.extract_tree_markdown_paths(tree_payload),
            [
                ".agents/skills/demo/SKILL.md",
                "docs/01-arch.md",
                "docs/sub/extra.md",
            ],
        )

        # Verify audit_remote_github fetches docs/*.md from tree API and runs contract checks on them.
        minimal_repo_files: dict[str, dict[str, bytes]] = {}
        canonical_contract = (REPO_ROOT / "tests" / "suite_doc_contract.py").read_bytes()
        for repo_slug, _, _ in suite_doc_contract.SUITE_REPOS:
            if repo_slug == "gcp-launchpad":
                continue
            files: dict[str, bytes] = {}
            for rel in ("CODEOWNERS", "LICENSE", "SECURITY.md"):
                files[rel] = (REPO_ROOT / rel).read_bytes()
            files["tests/suite_doc_contract.py"] = canonical_contract
            files["Makefile"] = b"help:\n\t@echo ok\ntest:\n\t@echo ok\n"
            files["AGENTS.md"] = (
                "# AGENTS.md\n\n## Cross-Repo Documentation Invariant\n\n"
                "1. Sync `suite_doc_contract.py` and `audit-suite-uniformity.py`.\n"
            ).encode("utf-8")
            files["CLAUDE.md"] = (
                "# CLAUDE.md\n\n## Quick Rules\n\n"
                "Follow `AGENTS.md` and `suite_doc_contract.py`.\n"
            ).encode("utf-8")
            files["QUESTIONNAIRE.md"] = (
                "# Questionnaire\n\n## Section 1: Intake\n\n## Handoff From Launchpad\n\nShort line.\n"
            ).encode("utf-8")
            _, _, hero_rel = dict((r[0], r) for r in suite_doc_contract.SUITE_REPOS)[repo_slug]
            district_rows = "\n".join(
                suite_doc_contract.expected_district_row_line(repo_slug, row)
                for row in suite_doc_contract.CANONICAL_DISTRICT_ROWS
            )
            drawers = "\n\n".join(
                f"<details open>\n{summary}\n\nShort note.\n\n</details>"
                for summary in suite_doc_contract.CANONICAL_DRAWER_SUMMARIES
            )
            files["README.md"] = (
                f"{suite_doc_contract.expected_breadcrumb_line(repo_slug)}\n\n"
                f'<img src="{hero_rel}" alt="Hero" width="100%">\n\n'
                "## Quick Orientation\n\nShort line.\n\n"
                "## Start in 3 Steps\n\n"
                "```bash\n"
                f"gh repo create example-org/{repo_slug} --private --template choo737/{repo_slug} --clone\n"
                "gh repo view --json isPrivate --jq '.isPrivate'\n"
                "```\n\n"
                "## Platform Districts\n\n"
                f"{suite_doc_contract.CANONICAL_DISTRICTS_HEADER}\n"
                f"{suite_doc_contract.CANONICAL_DISTRICTS_DIVIDER}\n"
                f"{district_rows}\n\n"
                "## Technical Reference\n\n"
                f"{drawers}\n\n"
                "## License\n\n"
                f"{suite_doc_contract.CANONICAL_LICENSE_LINE}\n\n"
                f"{suite_doc_contract.CANONICAL_DISCLAIMER_LINE}\n"
            ).encode("utf-8")
            files["docs/01-extra.md"] = (
                b"# Extra\n\n"
                + (
                    b"This extra doc sentence intentionally exceeds the strict twenty word prose limit "
                    b"to prove remote auditing fetches and validates docs markdown files properly.\n"
                    if repo_slug == "gcp-foundation"
                    else b"Short compliant doc sentence.\n"
                )
            )
            minimal_repo_files[repo_slug] = files

        stderr_buf = io.StringIO()
        with (
            mock.patch.object(
                asu,
                "fetch_remote_tree_markdown_paths",
                side_effect=lambda slug: ["docs/01-extra.md"],
            ),
            mock.patch.object(
                asu,
                "fetch_remote_file_with_retry",
                side_effect=lambda slug, rel: minimal_repo_files[slug][rel],
            ),
            mock.patch("sys.stderr", stderr_buf),
        ):
            rc = asu.audit_remote_github()
        self.assertEqual(rc, 1)
        self.assertIn("[gcp-foundation] docs/01-extra.md: sentence > 20 words", stderr_buf.getvalue())

    def test_documented_script_flags_validation(self) -> None:
        audit_script = REPO_ROOT / "scripts" / "audit-suite-uniformity.py"
        spec = importlib.util.spec_from_file_location("audit_suite_uniformity_flags_test", audit_script)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        asu = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(asu)

        py_script_body = (
            "import argparse\n"
            "p = argparse.ArgumentParser()\n"
            "p.add_argument('--env', required=True)\n"
            "p.add_argument('--from-gcs', '--gcs-uri')\n"
            "p.add_argument('--manage-kms-iam', action=argparse.BooleanOptionalAction)\n"
            "p.add_argument('--print-gh-vars', action='store_true')\n"
        )
        sh_script_body = (
            "#!/usr/bin/env bash\n"
            "while [ $# -gt 0 ]; do\n"
            "  case \"$1\" in\n"
            "    --env|--environment) shift 2 ;;\n"
            "    --export-gcs=*) shift ;;\n"
            "    -h|--help) exit 0 ;;\n"
            "    *) shift ;;\n"
            "  esac\n"
            "done\n"
        )

        def setup_fixture_repos(tmp_root: Path, doc_rel: str, doc_text: str) -> tuple[Path, tuple[str, ...]]:
            repos_root = tmp_root / "repos"
            repo_a = repos_root / "gcp-launchpad"
            repo_b = repos_root / "gcp-data-medallion"
            (repo_a / "scripts").mkdir(parents=True)
            (repo_b / "scripts").mkdir(parents=True)
            (repo_b / "scripts" / "sync-env.py").write_text(py_script_body, encoding="utf-8")
            (repo_a / "scripts" / "link-stages.sh").write_text(sh_script_body, encoding="utf-8")
            doc_path = repo_a / doc_rel
            doc_path.parent.mkdir(parents=True, exist_ok=True)
            doc_path.write_text(doc_text, encoding="utf-8")
            return repos_root, ("gcp-launchpad", "gcp-data-medallion")

        with self.subTest(case="passing_doc"):
            with tempfile.TemporaryDirectory() as tmp:
                repos_root, slugs = setup_fixture_repos(
                    Path(tmp),
                    "README.md",
                    (
                        "# Guide\n\n"
                        "```bash\n"
                        "python3 gcp-data-medallion/scripts/sync-env.py --env dev --gcs-uri gs://b/f.json --help\n"
                        "./scripts/link-stages.sh --environment dev --export-gcs=gs://b/out.json\n"
                        "```\n"
                    ),
                )
                self.assertEqual(asu.validate_documented_script_flags(repos_root, slugs), [])

        with self.subTest(case="unknown_flag"):
            with tempfile.TemporaryDirectory() as tmp:
                repos_root, slugs = setup_fixture_repos(
                    Path(tmp),
                    "docs/guide.md",
                    "```bash\npython3 scripts/sync-env.py --foundation-outputs gs://b/f.json --env dev\n```\n",
                )
                errors = asu.validate_documented_script_flags(repos_root, slugs)
                self.assertEqual(len(errors), 1)
                self.assertIn("--foundation-outputs", errors[0])
                self.assertIn("docs/guide.md", errors[0])

        with self.subTest(case="multiline_command"):
            with tempfile.TemporaryDirectory() as tmp:
                repos_root, slugs = setup_fixture_repos(
                    Path(tmp),
                    ".agents/skills/demo/SKILL.md",
                    (
                        "```bash\n"
                        "python3 scripts/sync-env.py \\\n"
                        "  --env uat \\\n"
                        "  --from-gcs gs://b/f.json \\\n"
                        "  --bogus-multiline-flag\n"
                        "```\n"
                    ),
                )
                errors = asu.validate_documented_script_flags(repos_root, slugs)
                self.assertEqual(len(errors), 1)
                self.assertIn("--bogus-multiline-flag", errors[0])

        with self.subTest(case="boolean_optional_action"):
            with tempfile.TemporaryDirectory() as tmp:
                repos_root, slugs = setup_fixture_repos(
                    Path(tmp),
                    "QUESTIONNAIRE.md",
                    (
                        "```bash\n"
                        "python3 scripts/sync-env.py --env prod --manage-kms-iam --no-manage-kms-iam\n"
                        "```\n"
                    ),
                )
                self.assertEqual(asu.validate_documented_script_flags(repos_root, slugs), [])

    def test_bu_chargeback_sharing_and_medallion_sync_docs(self) -> None:
        questionnaire = (REPO_ROOT / "QUESTIONNAIRE.md").read_text(encoding="utf-8")
        for token in (
            "### BU Chargeback & BigQuery Sharing",
            "create_bi_consumers_folder",
            "fldr-<env>-bi-consumers",
            "prj-<env>-data-bi",
            "Data Studio",
            "bu_sharing_mode",
            '"bigquery_sharing"',
            '"authorized_dataset"',
            "BigQuery sharing (formerly Analytics Hub)",
            "restrictedExport",
            "SHARED_DATASET_USAGE",
            "bu_consumers",
            "display_name",
            "analysts_group",
            "allowed_gold_domains",
            "max_slots",
            "restrict_export",
            "monthly_budget_usd",
            "external_sharing_subscriptions",
            "BI Engine",
        ):
            with self.subTest(questionnaire_token=token):
                self.assertIn(token, questionnaire)

        playbook = (REPO_ROOT / "docs" / "01-end-to-end-operational-playbook.md").read_text(
            encoding="utf-8"
        )
        for token in (
            "gcp-data-medallion/scripts/sync-medallion-env.py",
            "envs/<env>.compilation.json",
            "gh variable set",
            "foundation-outputs.json",
            "### Day-2 BU Chargeback Onboarding & RACI",
            "IT Identity Admin",
            "IT CloudOps / FinOps",
            "bu_consumers",
            "gcp-data-medallion/definitions/04_consumption/",
            "Data Studio",
            "prj-<env>-data-bi",
            "BU Manager",
        ):
            with self.subTest(playbook_token=token):
                self.assertIn(token, playbook)

    def test_setup_github_dry_run_and_idempotent_fake_gh(self) -> None:
        script = REPO_ROOT / "scripts" / "setup-github.sh"
        bootstrap_payload = {
            "wif_provider_name": "projects/123/locations/global/workloadIdentityPools/gh/providers/gh",
            "tfstate_bucket_name": "acme-ab12-tfstate",
            "iac_outputs_bucket_name": "acme-ab12-iac-outputs",
            "ci_service_account_emails": {
                "tf_foundation_ci": "tf-found@seed.iam.gserviceaccount.com",
                "org_gov_ci": "org-gov@seed.iam.gserviceaccount.com",
                "net_sec_ci": "net-sec@seed.iam.gserviceaccount.com",
                "data_plat_ci": "data-plat@seed.iam.gserviceaccount.com",
                "tf_app_ci": "tf-app@seed.iam.gserviceaccount.com",
                "tf_ingestion_ci": "tf-ing@seed.iam.gserviceaccount.com",
                "dataform_ci": "dataform@seed.iam.gserviceaccount.com",
                "tf_ds_ci": "tf-ds@seed.iam.gserviceaccount.com",
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            boot_file = tmp_path / "00-bootstrap-outputs.json"
            boot_file.write_text(json.dumps(bootstrap_payload), encoding="utf-8")

            # 1. github_free rejected with exit 2.
            free_ctx = tmp_path / "free.json"
            free_ctx.write_text(
                json.dumps({"github_plan": "github_free", "selected_templates": ["gcp-foundation"]}),
                encoding="utf-8",
            )
            res_free = subprocess.run(
                [str(script), "--owner", "example-org", "--context", str(free_ctx), "--bootstrap-outputs", str(boot_file), "--dry-run"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_free.returncode, 2)

            # 2. github_team --dry-run (brownfield context -> ingestion, medallion, data-science).
            bf_ctx = REPO_ROOT / "examples" / "platform-context.brownfield.json"
            res_team = subprocess.run(
                [
                    str(script),
                    "--owner", "example-org",
                    "--context", str(bf_ctx),
                    "--bootstrap-outputs", str(boot_file),
                    "--prod-approvers", "alice,bob",
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_team.returncode, 0, res_team.stderr)
            self.assertIn("gh repo create example-org/gcp-data-ingestion --private --template choo737/gcp-data-ingestion", res_team.stdout)
            self.assertIn("Protect main branch", res_team.stdout)
            self.assertIn("Protect release tags", res_team.stdout)
            self.assertIn("/environments/shared", res_team.stdout)
            self.assertIn("/environments/model-validator", res_team.stdout)
            self.assertIn('"deployment_branch_policy":null', res_team.stdout)
            self.assertNotIn('"reviewers":', res_team.stdout)
            self.assertNotIn('"prevent_self_review":true', res_team.stdout)
            self.assertIn("gh variable set GCP_WIF_SERVICE_ACCOUNT --repo example-org/gcp-data-ingestion --body \"tf-ing@seed.iam.gserviceaccount.com\"", res_team.stdout)
            self.assertIn("gh variable set GCP_WIF_SERVICE_ACCOUNT --repo example-org/gcp-data-medallion --body \"dataform@seed.iam.gserviceaccount.com\"", res_team.stdout)
            self.assertIn("gh variable set GCP_DS_WIF_SA --repo example-org/gcp-data-science --body \"tf-ds@seed.iam.gserviceaccount.com\"", res_team.stdout)

            # 3. github_enterprise --dry-run (greenfield Tier L -> foundation + protected env reviewers).
            gf_ctx = REPO_ROOT / "examples" / "platform-context.greenfield.json"
            res_ent = subprocess.run(
                [
                    str(script),
                    "--owner", "example-org",
                    "--context", str(gf_ctx),
                    "--bootstrap-outputs", str(boot_file),
                    "--prod-approvers", "alice,bob",
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_ent.returncode, 0, res_ent.stderr)
            self.assertIn('"prevent_self_review":true', res_ent.stdout)
            self.assertIn('"reviewers":[', res_ent.stdout)
            self.assertIn("GCP_ORG_GOV_WIF_SA", res_ent.stdout)
            self.assertIn("GCP_NET_SEC_WIF_SA", res_ent.stdout)
            self.assertIn("GCP_DATA_PLAT_WIF_SA", res_ent.stdout)
            self.assertIn("GCP_APP_WIF_SA", res_ent.stdout)

            # 4. Fake gh on PATH verifying live calls + idempotent ruleset/policy handling.
            bin_dir = tmp_path / "bin"
            bin_dir.mkdir()
            gh_log = tmp_path / "gh_calls.log"
            gh_mock = bin_dir / "gh"
            gh_mock.write_text(
                """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
body = sys.stdin.read() if not sys.stdin.isatty() else ""
with open(os.environ["MOCK_GH_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps({"args": args, "body": body.strip()}) + "\\n")
if args[:2] == ["repo", "view"]:
    if os.environ.get("MOCK_REPO_EXISTS") == "1":
        sys.exit(0)
    sys.exit(1)
if args and args[0] == "api":
    endpoint = [a for a in args[1:] if not a.startswith("-") and a not in ("POST", "PUT", "PATCH")][0]
    if endpoint.startswith("users/"):
        print("101" if endpoint.endswith("alice") else "202")
    elif endpoint.endswith("/rulesets") and "POST" not in args and "PUT" not in args:
        if os.environ.get("MOCK_EXISTING_RULES") == "1":
            print(json.dumps([{"id": 77, "name": "Protect main branch"}]))
        else:
            print("[]")
    elif endpoint.endswith("/deployment-branch-policies") and "POST" not in args:
        if os.environ.get("MOCK_EXISTING_POLICIES") == "1":
            print(json.dumps({"branch_policies": [{"name": "main", "type": "branch"}]}))
        else:
            print(json.dumps({"branch_policies": []}))
    else:
        print("{}")
""",
                encoding="utf-8",
            )
            gh_mock.chmod(0o755)
            ent_one_repo = tmp_path / "ent_one.json"
            ent_one_repo.write_text(
                json.dumps({
                    "github_plan": "github_enterprise",
                    "team_size_tier": "L",
                    "selected_templates": ["gcp-foundation"],
                }),
                encoding="utf-8",
            )
            res_live = subprocess.run(
                [
                    str(script),
                    "--owner", "example-org",
                    "--context", str(ent_one_repo),
                    "--bootstrap-outputs", str(boot_file),
                    "--prod-approvers", "alice,bob",
                ],
                env={
                    **os.environ,
                    "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
                    "MOCK_GH_LOG": str(gh_log),
                    "MOCK_REPO_EXISTS": "1",
                    "MOCK_EXISTING_RULES": "1",
                    "MOCK_EXISTING_POLICIES": "1",
                },
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_live.returncode, 0, res_live.stderr)
            calls = [json.loads(line) for line in gh_log.read_text(encoding="utf-8").splitlines() if line.strip()]
            arg_lines = [" ".join(c["args"]) for c in calls]
            self.assertFalse(any(line.startswith("repo create") for line in arg_lines))
            self.assertTrue(any("/repos/example-org/gcp-foundation/rulesets/77" in line and "PUT" in line for line in arg_lines))
            self.assertTrue(any("/repos/example-org/gcp-foundation/rulesets" in line and "POST" in line for line in arg_lines))
            self.assertTrue(any("variable set GCP_WIF_PROVIDER" in line for line in arg_lines))

    def test_generate_brownfield_link_emit_terraform(self) -> None:
        script = REPO_ROOT / "scripts" / "generate-brownfield-link.py"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ctx_path = tmp_path / "bf.json"
            ctx_path.write_text(
                json.dumps({
                    "existing_landing_zone": {
                        "environment": "dev",
                        "prefix": "acme",
                        "region": "asia-southeast1",
                        "core_project_id": "acme-core-01",
                        "compute_project_id": "acme-comp-01",
                        "bronze_dataset_id": "bronze",
                        "silver_dataset_id": "silver",
                        "landing_bucket_name": "acme-landing-01",
                        "dataform_repository_name": "acme-medallion",
                        "kms_key_id": "projects/acme-sec-01/locations/asia-southeast1/keyRings/kr/cryptoKeys/k1",
                        "subnet_id": "projects/acme-net-01/regions/asia-southeast1/subnetworks/data-sub",
                        "ds_exp_project_id": "acme-dsexp-01",
                        "ml_ops_project_id": "acme-mlops-01",
                        "ml_artifact_repo_id": "acme-ml-repo",
                        "ml_audit_dataset_id": "ml_audit",
                        "egress_connector_subnet_id": "projects/acme-net-01/regions/asia-southeast1/subnetworks/ai-sub",
                        "billing_account": "000000-000000-000000",
                        "app_folder_id": "folders/123456789",
                    }
                }),
                encoding="utf-8",
            )
            for target, tf_name, expected_tokens in (
                ("ingestion", "ing.tf", ('google_kms_crypto_key_iam_member', 'ingestion_datastream', 'google_compute_subnetwork_iam_member')),
                ("data-science", "ds.tf", ('google_kms_crypto_key_iam_member', 'ml_ops_aiplatform', 'google_compute_shared_vpc_service_project', 'google_compute_subnetwork_iam_member')),
                ("apps", "apps.tf", ('google_kms_crypto_key_iam_member', 'app_gke_robot', 'google_compute_subnetwork_iam_member', 'roles/container.hostServiceAgentUser')),
            ):
                with self.subTest(target=target):
                    tf_out = tmp_path / tf_name
                    json_out = tmp_path / f"{target}.tfvars.json"
                    res = subprocess.run(
                        [
                            sys.executable,
                            str(script),
                            "--context", str(ctx_path),
                            "--target", target,
                            "--output", str(json_out),
                            "--emit-terraform", str(tf_out),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(res.returncode, 0, res.stderr)
                    tf_text = tf_out.read_text(encoding="utf-8")
                    for tok in expected_tokens:
                        self.assertIn(tok, tf_text)
                    self.assertEqual(tf_out.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
