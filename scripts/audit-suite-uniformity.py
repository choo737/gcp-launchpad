#!/usr/bin/env python3
"""Cross-repository documentation & contract uniformity gate for the 5-repo choo737/gcp-* suite.

Modes:
1. Local sibling mode (default when sibling directories ../gcp-* exist):
   Verifies that all 5 local repositories have a byte-identical `tests/suite_doc_contract.py`
   (matching SHA-256), zero violations from `validate_repo_suite_contract(...)`, and no
   unknown `--flag` options in documented script invocations (`scripts/*.py` and `scripts/*.sh`).
2. Remote GitHub mode (`--remote` or automatic fallback in single-repo CI when siblings are absent):
   Fetches `tests/suite_doc_contract.py`, `README.md`, `QUESTIONNAIRE.md`, `AGENTS.md`, `CLAUDE.md`,
   `Makefile`, `docs/**/*.md`, and `.agents/skills/**/SKILL.md` from GitHub and verifies
   cross-repo SHA-256 parity and zero contract violations (documented-flag checks are local-only).
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import random
import re
import shlex
import sys
import tempfile
import time
import urllib.error
import urllib.request

LAUNCHPAD_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAUNCHPAD_ROOT / "tests"))

import suite_doc_contract as contract  # noqa: E402

REMOTE_CHECK_FILES: tuple[str, ...] = (
    "README.md",
    "QUESTIONNAIRE.md",
    "AGENTS.md",
    "CLAUDE.md",
    "CODEOWNERS",
    "LICENSE",
    "SECURITY.md",
    "Makefile",
    "tests/suite_doc_contract.py",
)
REMOTE_TREE_MD_RE = re.compile(r"^(?:docs/.+\.md|\.agents/skills/.+/SKILL\.md)$")
DOC_ROOT_FILES: tuple[str, ...] = ("README.md", "QUESTIONNAIRE.md", "AGENTS.md", "CLAUDE.md")
SCRIPT_REF_RE = re.compile(
    r"(?:^|[\s`\"'(\[])((?:[A-Za-z0-9_.-]+/)*scripts/((?:[A-Za-z0-9._-]+/)*[A-Za-z0-9._-]+\.(?:py|sh)))(?=$|[\s`\"')\]])"
)
LONG_FLAG_RE = re.compile(r"^(--[A-Za-z0-9][A-Za-z0-9_-]*)(?:=.*)?$")
CASE_PATTERN_OPT_RE = re.compile(r"^(--[A-Za-z0-9][A-Za-z0-9_-]*)(?:=\*)?$")
CASE_START_RE = re.compile(r"^\s*case\b.*\bin\b")
CASE_END_RE = re.compile(r"^\s*esac\b")
SHELL_STOP_TOKENS = frozenset({";", "&&", "||", "|"})


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _github_auth_headers(accept: str | None = None) -> dict[str, str]:
    token = (os.environ.get("SUITE_GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
    headers = {"User-Agent": "gcp-launchpad-uniformity-audit/1.0"}
    if accept:
        headers["Accept"] = accept
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _urlopen_with_retry(urls: tuple[str, ...], headers: dict[str, str], attempts: int = 5) -> bytes:
    last_exc: Exception | None = None
    for attempt in range(attempts):
        url = urls[attempt % len(urls)]
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code not in (429, 500, 502, 503, 504):
                raise
        except urllib.error.URLError as exc:
            last_exc = exc
        if attempt + 1 < attempts:
            time.sleep((2 ** attempt) + random.uniform(0.1, 0.5))
    assert last_exc is not None
    raise last_exc


def fetch_remote_file_with_retry(repo_slug: str, rel: str, attempts: int = 5) -> bytes:
    urls = (
        f"https://raw.githubusercontent.com/choo737/{repo_slug}/main/{rel}",
        f"https://github.com/choo737/{repo_slug}/raw/main/{rel}",
    )
    return _urlopen_with_retry(urls, _github_auth_headers(), attempts=attempts)


def extract_tree_markdown_paths(tree_payload: dict[str, object]) -> list[str]:
    tree_entries = tree_payload.get("tree")
    if not isinstance(tree_entries, list):
        return []
    matched: set[str] = set()
    for entry in tree_entries:
        if not isinstance(entry, dict):
            continue
        if entry.get("type") != "blob":
            continue
        rel = entry.get("path")
        if not isinstance(rel, str):
            continue
        if ".." in Path(rel).parts or rel.startswith("/"):
            continue
        if REMOTE_TREE_MD_RE.match(rel) and rel not in REMOTE_CHECK_FILES:
            matched.add(rel)
    return sorted(matched)


def fetch_remote_tree_markdown_paths(
    repo_slug: str, owner: str = "choo737", attempts: int = 5
) -> list[str]:
    tree_url = f"https://api.github.com/repos/{owner}/{repo_slug}/git/trees/HEAD?recursive=1"
    raw = _urlopen_with_retry(
        (tree_url,),
        _github_auth_headers(accept="application/vnd.github+json"),
        attempts=attempts,
    )
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict):
        return []
    return extract_tree_markdown_paths(payload)


def iter_documented_markdown_files(repo_dir: Path) -> list[Path]:
    files: list[Path] = []
    for name in DOC_ROOT_FILES:
        path = repo_dir / name
        if path.is_file():
            files.append(path)
    docs_dir = repo_dir / "docs"
    if docs_dir.is_dir():
        files.extend(sorted(p for p in docs_dir.rglob("*.md") if p.is_file()))
    skills_dir = repo_dir / ".agents" / "skills"
    if skills_dir.is_dir():
        files.extend(sorted(p for p in skills_dir.rglob("SKILL.md") if p.is_file()))
    return files


def _eval_ast_expr(node: ast.AST, env: dict[str, object]) -> object:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name) and node.id in env:
        return env[node.id]
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return [_eval_ast_expr(elt, env) for elt in node.elts]
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "frozenset"
        and len(node.args) == 1
    ):
        val = _eval_ast_expr(node.args[0], env)
        if isinstance(val, list):
            return val
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _eval_ast_expr(node.left, env)
        right = _eval_ast_expr(node.right, env)
        if isinstance(left, list) and isinstance(right, list):
            return left + right
        if isinstance(left, str) and isinstance(right, str):
            return left + right
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "replace"
        and len(node.args) == 2
    ):
        base = _eval_ast_expr(node.func.value, env)
        old = _eval_ast_expr(node.args[0], env)
        new = _eval_ast_expr(node.args[1], env)
        if isinstance(base, str) and isinstance(old, str) and isinstance(new, str):
            return base.replace(old, new)
    raise ValueError("Unsupported AST expression")


def _is_boolean_optional_action(call: ast.Call) -> bool:
    for kw in call.keywords:
        if kw.arg != "action":
            continue
        val = kw.value
        if isinstance(val, ast.Name) and val.id == "BooleanOptionalAction":
            return True
        if isinstance(val, ast.Attribute) and val.attr == "BooleanOptionalAction":
            return True
        if isinstance(val, ast.Constant) and val.value == "BooleanOptionalAction":
            return True
    return False


def _record_argparse_call(call: ast.Call, env: dict[str, object], flags: set[str]) -> None:
    bool_opt = _is_boolean_optional_action(call)
    for arg in call.args:
        try:
            val = _eval_ast_expr(arg, env)
        except ValueError:
            continue
        if isinstance(val, str) and val.startswith("--") and len(val) > 2:
            flags.add(val)
            if bool_opt and not val.startswith("--no-"):
                flags.add(f"--no-{val[2:]}")


def _walk_python_stmt_for_flags(stmt: ast.AST, env: dict[str, object], flags: set[str]) -> None:
    if isinstance(stmt, ast.Call):
        is_add_arg = (
            (isinstance(stmt.func, ast.Attribute) and stmt.func.attr == "add_argument")
            or (isinstance(stmt.func, ast.Name) and stmt.func.id == "add_argument")
        )
        if is_add_arg:
            _record_argparse_call(stmt, env, flags)
            return
    if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
        try:
            env[stmt.targets[0].id] = _eval_ast_expr(stmt.value, env)
        except ValueError:
            pass
    if isinstance(stmt, ast.For):
        try:
            items = _eval_ast_expr(stmt.iter, env)
        except ValueError:
            items = None
        if isinstance(items, list):
            for item in items:
                loop_env = dict(env)
                if isinstance(stmt.target, ast.Name):
                    loop_env[stmt.target.id] = item
                elif isinstance(stmt.target, ast.Tuple) and isinstance(item, (list, tuple)) and len(stmt.target.elts) == len(item):
                    for target_elt, val_elt in zip(stmt.target.elts, item):
                        if isinstance(target_elt, ast.Name):
                            loop_env[target_elt.id] = val_elt
                else:
                    continue
                for sub in stmt.body:
                    _walk_python_stmt_for_flags(sub, loop_env, flags)
            return
    for child in ast.iter_child_nodes(stmt):
        _walk_python_stmt_for_flags(child, env, flags)


def extract_python_script_flags(script_path: Path) -> set[str]:
    tree = ast.parse(script_path.read_text(encoding="utf-8"), filename=str(script_path))
    flags: set[str] = {"--help"}
    env: dict[str, object] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                env[node.targets[0].id] = _eval_ast_expr(node.value, env)
            except ValueError:
                pass
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            try:
                env[node.target.id] = _eval_ast_expr(node.value, env)
            except ValueError:
                pass
    _walk_python_stmt_for_flags(tree, env, flags)
    return flags


def extract_shell_script_flags(script_path: Path) -> set[str]:
    flags: set[str] = {"--help"}
    case_depth = 0
    expect_pattern = False
    for raw_line in script_path.read_text(encoding="utf-8").splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if CASE_START_RE.match(stripped):
            case_depth += 1
            expect_pattern = True
            continue
        if CASE_END_RE.match(stripped):
            if case_depth > 0:
                case_depth -= 1
            expect_pattern = False
            continue
        if case_depth == 0:
            continue
        if expect_pattern and ")" in stripped:
            pattern_part, _, rest = stripped.partition(")")
            pattern_part = pattern_part.lstrip("(").strip()
            for branch in pattern_part.split("|"):
                m = CASE_PATTERN_OPT_RE.match(branch.strip())
                if m:
                    flags.add(m.group(1))
            expect_pattern = ";;" in rest
        elif ";;" in stripped:
            expect_pattern = True
    return flags


def _slice_inline_backtick_tail(line: str, match_start: int, match_end: int) -> str:
    prefix = line[:match_start]
    if prefix.count("`") % 2 == 1:
        closing = line.find("`", match_end)
        if closing != -1:
            return line[match_end:closing]
    return line[match_end:]


def _extract_flags_from_tail(tail: str) -> list[str]:
    cut = tail
    for sep in ("&&", "||", ";", "|"):
        idx = cut.find(sep)
        if idx != -1:
            cut = cut[:idx]
    try:
        tokens = shlex.split(cut)
    except ValueError:
        tokens = cut.split()
    flags: list[str] = []
    for tok in tokens:
        if tok in SHELL_STOP_TOKENS or tok == "--":
            break
        if tok.startswith("#"):
            break
        cleaned = tok.strip("[]")
        m = LONG_FLAG_RE.match(cleaned)
        if m:
            flags.append(m.group(1))
    return flags


def extract_script_invocations(md_path: Path) -> list[tuple[int, str, str, list[str], str]]:
    """Return (line_no, ref_path, script_name, flags, context_hint) for script invocations."""
    lines = md_path.read_text(encoding="utf-8").splitlines()
    invocations: list[tuple[int, str, str, list[str], str]] = []
    in_fence = False
    last_heading = ""
    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            i += 1
            continue
        if not in_fence and stripped.startswith("#"):
            last_heading = stripped
        start_line_no = i + 1
        combined = raw
        while combined.rstrip().endswith("\\") and i + 1 < len(lines):
            combined = combined.rstrip()[:-1] + " " + lines[i + 1].lstrip()
            i += 1
        for m in SCRIPT_REF_RE.finditer(combined):
            ref_path = m.group(1)
            script_name = m.group(2)
            before = combined[: m.start(1)]
            last_tok = before.split()[-1] if before.split() else ""
            if "://" in last_tok or before.endswith("://"):
                continue
            if in_fence:
                tail = combined[m.end(1) :]
            else:
                tail = _slice_inline_backtick_tail(combined, m.start(1), m.end(1))
            flags = _extract_flags_from_tail(tail)
            if flags:
                invocations.append((start_line_no, ref_path, script_name, flags, f"{last_heading} {combined}"))
        i += 1
    return invocations


def resolve_script_candidates(
    repos_root: Path,
    current_repo: str,
    ref_path: str,
    script_name: str,
    context_hint: str,
    repo_slugs: tuple[str, ...],
) -> list[Path]:
    parts = Path(ref_path).parts
    for slug in repo_slugs:
        if slug in parts:
            return [repos_root / slug / "scripts" / script_name]

    local_candidate = repos_root / current_repo / "scripts" / script_name
    if local_candidate.is_file():
        return [local_candidate]

    matches = [
        repos_root / slug / "scripts" / script_name
        for slug in repo_slugs
        if (repos_root / slug / "scripts" / script_name).is_file()
    ]
    if len(matches) > 1:
        hinted = [p for p in matches if p.parent.parent.name in context_hint]
        if hinted:
            return hinted
    return matches


def validate_documented_script_flags(
    repos_root: Path, repo_slugs: tuple[str, ...] | None = None
) -> list[str]:
    slugs = repo_slugs if repo_slugs is not None else tuple(s for s, _, _ in contract.SUITE_REPOS)
    failures: list[str] = []
    flag_cache: dict[Path, set[str]] = {}

    def get_allowed_flags(script_path: Path) -> set[str]:
        if script_path not in flag_cache:
            if script_path.suffix == ".py":
                flag_cache[script_path] = extract_python_script_flags(script_path)
            else:
                flag_cache[script_path] = extract_shell_script_flags(script_path)
        return flag_cache[script_path]

    for repo_slug in slugs:
        repo_dir = repos_root / repo_slug
        if not repo_dir.is_dir():
            continue
        for md_path in iter_documented_markdown_files(repo_dir):
            rel = md_path.relative_to(repo_dir).as_posix()
            for line_no, ref_path, script_name, used_flags, context_hint in extract_script_invocations(md_path):
                candidates = resolve_script_candidates(
                    repos_root, repo_slug, ref_path, script_name, context_hint, slugs
                )
                existing = [c for c in candidates if c.is_file()]
                if not existing:
                    failures.append(
                        f"[{repo_slug}] {rel}:{line_no}: script '{ref_path}' not found for flag check"
                    )
                    continue
                allowed = set.intersection(*(get_allowed_flags(c) for c in existing))
                target_label = (
                    existing[0].relative_to(repos_root).as_posix()
                    if len(existing) == 1
                    else f"scripts/{script_name}"
                )
                for flag in used_flags:
                    if flag not in allowed:
                        failures.append(
                            f"[{repo_slug}] {rel}:{line_no}: unknown flag '{flag}' for {target_label}"
                        )
    return failures


def audit_local_siblings(repos_parent: Path) -> int:
    canonical_bytes = (LAUNCHPAD_ROOT / "tests" / "suite_doc_contract.py").read_bytes()
    canonical_sha = sha256_bytes(canonical_bytes)
    failures: list[str] = []

    for repo_slug, _, _ in contract.SUITE_REPOS:
        repo_dir = repos_parent / repo_slug
        if not repo_dir.is_dir():
            failures.append(f"[{repo_slug}] Missing sibling directory: {repo_dir}")
            continue
        target_contract = repo_dir / "tests" / "suite_doc_contract.py"
        if not target_contract.is_file():
            failures.append(f"[{repo_slug}] Missing tests/suite_doc_contract.py")
        else:
            repo_sha = sha256_bytes(target_contract.read_bytes())
            if repo_sha != canonical_sha:
                failures.append(
                    f"[{repo_slug}] SHA-256 drift in tests/suite_doc_contract.py "
                    f"(expected {canonical_sha[:12]}, got {repo_sha[:12]})"
                )
        for err in contract.validate_repo_suite_contract(repo_dir, repo_slug):
            failures.append(f"[{repo_slug}] {err}")

    failures.extend(validate_documented_script_flags(repos_parent))

    if failures:
        print("SUITE UNIFORMITY AUDIT FAILED:", file=sys.stderr)
        for item in failures:
            print(f"  - {item}", file=sys.stderr)
        return 1

    print(
        f"SUITE UNIFORMITY AUDIT PASSED: all {len(contract.SUITE_REPOS)} local repositories "
        f"match contract SHA-256 {canonical_sha[:12]} with 0 violations."
    )
    return 0


def audit_remote_github() -> int:
    canonical_bytes = (LAUNCHPAD_ROOT / "tests" / "suite_doc_contract.py").read_bytes()
    canonical_sha = sha256_bytes(canonical_bytes)
    failures: list[str] = []

    with tempfile.TemporaryDirectory() as tmp:
        tmp_parent = Path(tmp)
        for repo_slug, _, _ in contract.SUITE_REPOS:
            if repo_slug == "gcp-launchpad":
                for err in contract.validate_repo_suite_contract(LAUNCHPAD_ROOT, repo_slug):
                    failures.append(f"[{repo_slug}] {err}")
                continue

            repo_tmp = tmp_parent / repo_slug
            repo_tmp.mkdir(parents=True, exist_ok=True)
            try:
                extra_md_files = fetch_remote_tree_markdown_paths(repo_slug)
            except (urllib.error.URLError, json.JSONDecodeError, ValueError) as exc:
                failures.append(f"[{repo_slug}] Failed fetching git tree: {exc}")
                continue

            fetch_ok = True
            for rel in (*REMOTE_CHECK_FILES, *extra_md_files):
                dest = repo_tmp / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                try:
                    dest.write_bytes(fetch_remote_file_with_retry(repo_slug, rel))
                except urllib.error.URLError as exc:
                    failures.append(f"[{repo_slug}] Failed fetching {rel}: {exc}")
                    fetch_ok = False
            if not fetch_ok:
                continue

            remote_sha = sha256_bytes((repo_tmp / "tests" / "suite_doc_contract.py").read_bytes())
            if remote_sha != canonical_sha:
                failures.append(
                    f"[{repo_slug}] Remote SHA-256 drift in tests/suite_doc_contract.py "
                    f"(expected {canonical_sha[:12]}, got {remote_sha[:12]})"
                )
            for err in contract.validate_repo_suite_contract(repo_tmp, repo_slug):
                failures.append(f"[{repo_slug}] {err}")

    if failures:
        print("REMOTE SUITE UNIFORMITY AUDIT FAILED:", file=sys.stderr)
        for item in failures:
            print(f"  - {item}", file=sys.stderr)
        return 1

    print(
        f"REMOTE SUITE UNIFORMITY AUDIT PASSED: all {len(contract.SUITE_REPOS)} GitHub repositories "
        f"match contract SHA-256 {canonical_sha[:12]} with 0 violations."
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify documentation uniformity across all 5 suite repositories.")
    parser.add_argument("--repos-root", type=Path, default=LAUNCHPAD_ROOT.parent, help="Parent directory holding gcp-* sibling checkouts.")
    parser.add_argument("--remote", action="store_true", help="Verify live GitHub main branches via raw.githubusercontent.com.")
    args = parser.parse_args()

    if args.remote:
        return audit_remote_github()

    all_siblings_present = all((args.repos_root / slug).is_dir() for slug, _, _ in contract.SUITE_REPOS)
    if all_siblings_present:
        return audit_local_siblings(args.repos_root)
    return audit_remote_github()


if __name__ == "__main__":
    raise SystemExit(main())
