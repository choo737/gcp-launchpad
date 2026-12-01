#!/usr/bin/env bash
set -euo pipefail

# Provisions private GitHub repositories, rulesets, environments, and Actions
# variables across selected Launchpad template repositories (idempotent).

OWNER_RE='^[A-Za-z0-9]([A-Za-z0-9-]{0,37}[A-Za-z0-9])?$'
REPO_RE='^[A-Za-z0-9._-]+$'
LOGIN_RE='^[A-Za-z0-9]([A-Za-z0-9-]{0,37}[A-Za-z0-9])?$'

usage() {
  cat <<'EOF'
Usage:
  scripts/setup-github.sh --owner <org> --context <platform-context.json> --bootstrap-outputs <file-or-gs-uri> [--prod-approvers <login,login>] [--dry-run] [-h|--help]

Options:
  --owner <org>                       Target GitHub organization or owner handle.
  --context <path>                    Path to platform-context.json.
  --bootstrap-outputs <file-or-uri>   Path or gs:// URI to 00-bootstrap-outputs.json.
  --prod-approvers <login,login>      Comma-separated GitHub logins for PROD_APPROVERS and Enterprise reviewers.
  --dry-run                           Print planned GitHub CLI/REST calls and payloads without modifying GitHub.
  -h, --help                          Show this help message and exit.
EOF
}

die() {
  printf 'ERROR: %s\n' "$1" >&2
  exit 1
}

die_usage() {
  printf 'ERROR: %s\n' "$1" >&2
  exit 2
}

require_value() {
  local flag="$1"
  local remaining="$2"
  local value="${3:-}"
  if [ "$remaining" -lt 2 ] || [ -z "$value" ] || [[ "$value" == -* ]]; then
    die_usage "Missing or empty value for ${flag}"
  fi
}

owner=""
context_file=""
bootstrap_outputs=""
prod_approvers=""
dry_run=false

while [ "$#" -gt 0 ]; do
  case "$1" in
    --owner)
      require_value "$1" "$#" "${2:-}"
      owner="$2"
      shift 2
      ;;
    --owner=*)
      owner="${1#--owner=}"
      [ -n "$owner" ] && [[ "$owner" != -* ]] || die_usage "Missing or empty value for --owner"
      shift
      ;;
    --context)
      require_value "$1" "$#" "${2:-}"
      context_file="$2"
      shift 2
      ;;
    --context=*)
      context_file="${1#--context=}"
      [ -n "$context_file" ] && [[ "$context_file" != -* ]] || die_usage "Missing or empty value for --context"
      shift
      ;;
    --bootstrap-outputs)
      require_value "$1" "$#" "${2:-}"
      bootstrap_outputs="$2"
      shift 2
      ;;
    --bootstrap-outputs=*)
      bootstrap_outputs="${1#--bootstrap-outputs=}"
      [ -n "$bootstrap_outputs" ] && [[ "$bootstrap_outputs" != -* ]] || die_usage "Missing or empty value for --bootstrap-outputs"
      shift
      ;;
    --prod-approvers)
      require_value "$1" "$#" "${2:-}"
      prod_approvers="$2"
      shift 2
      ;;
    --prod-approvers=*)
      prod_approvers="${1#--prod-approvers=}"
      [ -n "$prod_approvers" ] && [[ "$prod_approvers" != -* ]] || die_usage "Missing or empty value for --prod-approvers"
      shift
      ;;
    --dry-run)
      dry_run=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      die_usage "Unknown argument: $1"
      ;;
  esac
done

[ -n "$owner" ] || die_usage "--owner is required."
[ -n "$context_file" ] || die_usage "--context is required."
[ -n "$bootstrap_outputs" ] || die_usage "--bootstrap-outputs is required."

if [[ ! "$owner" =~ $OWNER_RE ]]; then
  die_usage "Invalid GitHub owner '${owner}'."
fi

[ -f "$context_file" ] || die "Context file not found: ${context_file}"

if [ -n "$prod_approvers" ]; then
  IFS=',' read -r -a _raw_approvers <<< "$prod_approvers"
  cleaned_approvers=()
  for _login in "${_raw_approvers[@]}"; do
    _trimmed="${_login// /}"
    if [ -n "$_trimmed" ]; then
      if [[ ! "$_trimmed" =~ $LOGIN_RE ]]; then
        die_usage "Invalid GitHub login in --prod-approvers: '${_trimmed}'"
      fi
      cleaned_approvers+=("$_trimmed")
    fi
  done
  prod_approvers="$(IFS=,; echo "${cleaned_approvers[*]}")"
fi

BOOTSTRAP_TMP=""
cleanup() {
  if [ -n "$BOOTSTRAP_TMP" ] && [ -f "$BOOTSTRAP_TMP" ]; then
    rm -f "$BOOTSTRAP_TMP"
  fi
}
trap cleanup EXIT

if [[ "$bootstrap_outputs" == gs://* ]]; then
  command -v gcloud >/dev/null 2>&1 || die "gcloud is required to read ${bootstrap_outputs}."
  BOOTSTRAP_TMP="$(mktemp)"
  gcloud storage cat "$bootstrap_outputs" > "$BOOTSTRAP_TMP"
  bootstrap_file="$BOOTSTRAP_TMP"
else
  [ -f "$bootstrap_outputs" ] || die "Bootstrap outputs file not found: ${bootstrap_outputs}"
  bootstrap_file="$bootstrap_outputs"
fi

if [ "$dry_run" = false ]; then
  command -v gh >/dev/null 2>&1 || die "gh CLI is required unless --dry-run is set."
fi

export GH_PROMPT_DISABLED=1

python3 - "$owner" "$context_file" "$bootstrap_file" "$prod_approvers" "$dry_run" <<'PY'
import json
from pathlib import Path
import re
import subprocess
import sys

owner, context_path_s, bootstrap_path_s, prod_approvers_raw, dry_run_raw = sys.argv[1:]
dry_run = dry_run_raw == "true"

SUPPORTED_TEMPLATES = {
    "gcp-foundation",
    "gcp-data-ingestion",
    "gcp-data-medallion",
    "gcp-data-science",
}
PROTECTED_ENVS = ("shared", "uat", "prod", "model-validator")
ALL_ENVS = ("dev", "shared", "uat", "prod", "model-validator")


def unwrap_outputs(raw: dict) -> dict:
    out = {}
    for k, v in raw.items():
        if isinstance(v, dict) and "value" in v:
            if v.get("sensitive") is True:
                continue
            val = v.get("value")
        else:
            val = v
        if val is not None:
            out[k] = val
    return out


ctx = json.loads(Path(context_path_s).read_text(encoding="utf-8"))
github_plan = str(ctx.get("github_plan") or "").strip()
if github_plan == "github_free":
    print(
        "ERROR: Private customer repositories require github_team or github_enterprise. "
        "github_free has no environments, branch rules, or rulesets in private repositories; "
        "use github_free only for public forks.",
        file=sys.stderr,
    )
    sys.exit(2)
if github_plan not in ("github_team", "github_enterprise"):
    print(
        f"ERROR: Unsupported github_plan '{github_plan}'. Expected github_team or github_enterprise.",
        file=sys.stderr,
    )
    sys.exit(2)

templates = ctx.get("selected_templates")
if not isinstance(templates, list) or not templates:
    print("ERROR: context selected_templates must be a non-empty list.", file=sys.stderr)
    sys.exit(2)

selected = []
for item in templates:
    name = str(item).strip()
    if name not in SUPPORTED_TEMPLATES or not re.match(r"^[A-Za-z0-9._-]+$", name):
        print(f"ERROR: Unsupported template repository '{name}'.", file=sys.stderr)
        sys.exit(2)
    if name not in selected:
        selected.append(name)

tier = str(ctx.get("team_size_tier") or "M").strip().upper()
boot = unwrap_outputs(json.loads(Path(bootstrap_path_s).read_text(encoding="utf-8")))

wif_provider = str(boot.get("wif_provider_name") or "").strip()
tfstate_bucket = str(boot.get("tfstate_bucket_name") or "").strip()
iac_outputs_bucket = str(boot.get("iac_outputs_bucket_name") or "").strip()

for req_key, req_val in (
    ("wif_provider_name", wif_provider),
    ("tfstate_bucket_name", tfstate_bucket),
    ("iac_outputs_bucket_name", iac_outputs_bucket),
):
    if not req_val:
        print(f"ERROR: Missing required output '{req_key}' in bootstrap outputs.", file=sys.stderr)
        sys.exit(1)

raw_emails = boot.get("ci_service_account_emails")
emails = dict(raw_emails) if isinstance(raw_emails, dict) else {}


def sa_email(sa_key: str) -> str:
    val = str(emails.get(sa_key) or boot.get(f"{sa_key}_sa_email") or "").strip()
    return val


def run_gh(args: list[str], *, payload: dict | None = None, check: bool = True) -> subprocess.CompletedProcess:
    stdin_text = json.dumps(payload) if payload is not None else None
    return subprocess.run(
        ["gh", *args],
        input=stdin_text,
        text=True,
        capture_output=True,
        check=check,
    )


approver_logins = [x.strip() for x in prod_approvers_raw.split(",") if x.strip()]
enterprise_reviewers: list[dict] = []
if github_plan == "github_enterprise":
    if not approver_logins:
        print(
            "WARNING: github_enterprise selected without --prod-approvers; skipping required reviewers.",
            file=sys.stderr,
        )
    else:
        for login in approver_logins:
            if dry_run:
                print(f"[DRY-RUN] gh api users/{login} --jq .id")
                enterprise_reviewers.append({"type": "User", "id": f"<USER_ID:{login}>"})
            else:
                res = run_gh(["api", f"users/{login}", "--jq", ".id"])
                uid = int(res.stdout.strip())
                enterprise_reviewers.append({"type": "User", "id": uid})

main_ruleset = {
    "name": "Protect main branch",
    "target": "branch",
    "enforcement": "active",
    "conditions": {"ref_name": {"include": ["refs/heads/main"], "exclude": []}},
    "rules": [
        {
            "type": "pull_request",
            "parameters": {
                "required_approving_review_count": 1,
                "dismiss_stale_reviews_on_push": True,
                "require_code_owner_review": True,
            },
        },
        {"type": "non_fast_forward"},
        {"type": "deletion"},
    ],
    "bypass_actors": [],
}

tag_ruleset = {
    "name": "Protect release tags",
    "target": "tag",
    "enforcement": "active",
    "conditions": {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}},
    "rules": [{"type": "creation"}, {"type": "update"}, {"type": "deletion"}],
    "bypass_actors": [
        {"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}
    ],
}


def repo_variables(repo_name: str) -> dict[str, str]:
    vars_map = {
        "GCP_WIF_PROVIDER": wif_provider,
        "GCP_TFSTATE_BUCKET": tfstate_bucket,
        "IAC_OUTPUTS_BUCKET": iac_outputs_bucket,
        "TWO_PERSON_ENVS": "shared,prod",
    }
    if approver_logins:
        vars_map["PROD_APPROVERS"] = ",".join(approver_logins)

    if repo_name == "gcp-foundation":
        found_sa = sa_email("tf_foundation_ci")
        if found_sa:
            vars_map["GCP_WIF_SERVICE_ACCOUNT"] = found_sa
        for key, var_name in (
            ("org_gov_ci", "GCP_ORG_GOV_WIF_SA"),
            ("net_sec_ci", "GCP_NET_SEC_WIF_SA"),
            ("data_plat_ci", "GCP_DATA_PLAT_WIF_SA"),
            ("tf_app_ci", "GCP_APP_WIF_SA"),
        ):
            val = sa_email(key)
            if val or tier == "L":
                if val:
                    vars_map[var_name] = val
    elif repo_name == "gcp-data-ingestion":
        val = sa_email("tf_ingestion_ci")
        if not val:
            print("ERROR: Missing tf_ingestion_ci in bootstrap outputs.", file=sys.stderr)
            sys.exit(1)
        vars_map["GCP_WIF_SERVICE_ACCOUNT"] = val
    elif repo_name == "gcp-data-medallion":
        val = sa_email("dataform_ci")
        if not val:
            print("ERROR: Missing dataform_ci in bootstrap outputs.", file=sys.stderr)
            sys.exit(1)
        vars_map["GCP_WIF_SERVICE_ACCOUNT"] = val
    elif repo_name == "gcp-data-science":
        val = sa_email("tf_ds_ci")
        if not val:
            print("ERROR: Missing tf_ds_ci in bootstrap outputs.", file=sys.stderr)
            sys.exit(1)
        vars_map["GCP_DS_WIF_SA"] = val
    return vars_map


def upsert_ruleset(full_repo: str, existing_by_name: dict[str, int], payload: dict) -> None:
    name = payload["name"]
    if dry_run:
        print(
            f"[DRY-RUN] gh api -X POST /repos/{full_repo}/rulesets --input -  # (PUT if '{name}' exists)"
        )
        print(f"          payload={json.dumps(payload, separators=(',', ':'))}")
        return
    if name in existing_by_name:
        rid = existing_by_name[name]
        run_gh(["api", "-X", "PUT", f"/repos/{full_repo}/rulesets/{rid}", "--input", "-"], payload=payload)
    else:
        run_gh(["api", "-X", "POST", f"/repos/{full_repo}/rulesets", "--input", "-"], payload=payload)


def ensure_branch_policy(full_repo: str, env_name: str, existing_pairs: set[tuple[str, str]], name: str, ptype: str) -> None:
    body = {"name": name, "type": ptype}
    if dry_run:
        print(
            f"[DRY-RUN] gh api -X POST /repos/{full_repo}/environments/{env_name}/deployment-branch-policies "
            f"--input -  # {json.dumps(body, separators=(',', ':'))}"
        )
        return
    if (name, ptype) not in existing_pairs:
        run_gh(
            ["api", "-X", "POST", f"/repos/{full_repo}/environments/{env_name}/deployment-branch-policies", "--input", "-"],
            payload=body,
        )


for repo_name in selected:
    full_repo = f"{owner}/{repo_name}"
    if dry_run:
        print(
            f"[DRY-RUN] gh repo view {full_repo} >/dev/null 2>&1 || "
            f"gh repo create {full_repo} --private --template choo737/{repo_name}"
        )
        existing_rulesets: dict[str, int] = {}
    else:
        view_res = run_gh(["repo", "view", full_repo], check=False)
        if view_res.returncode != 0:
            run_gh(["repo", "create", full_repo, "--private", "--template", f"choo737/{repo_name}"])
        rs_res = run_gh(["api", f"/repos/{full_repo}/rulesets"])
        rs_list = json.loads(rs_res.stdout or "[]")
        existing_rulesets = {r["name"]: int(r["id"]) for r in rs_list if isinstance(r, dict) and "name" in r and "id" in r}

    upsert_ruleset(full_repo, existing_rulesets, main_ruleset)
    upsert_ruleset(full_repo, existing_rulesets, tag_ruleset)

    for env_name in ALL_ENVS:
        if env_name == "dev":
            env_payload: dict = {"deployment_branch_policy": None}
        else:
            env_payload = {
                "deployment_branch_policy": {
                    "protected_branches": False,
                    "custom_branch_policies": True,
                }
            }
            if github_plan == "github_enterprise" and enterprise_reviewers:
                env_payload["prevent_self_review"] = True
                env_payload["reviewers"] = enterprise_reviewers

        if dry_run:
            print(f"[DRY-RUN] gh api -X PUT /repos/{full_repo}/environments/{env_name} --input -")
            print(f"          payload={json.dumps(env_payload, separators=(',', ':'))}")
        else:
            run_gh(
                ["api", "-X", "PUT", f"/repos/{full_repo}/environments/{env_name}", "--input", "-"],
                payload=env_payload,
            )

        if env_name in PROTECTED_ENVS:
            if dry_run:
                existing_policies: set[tuple[str, str]] = set()
            else:
                pol_res = run_gh(
                    ["api", f"/repos/{full_repo}/environments/{env_name}/deployment-branch-policies"]
                )
                pol_data = json.loads(pol_res.stdout or "{}").get("branch_policies", [])
                existing_policies = {
                    (str(p.get("name", "")), str(p.get("type", "branch")))
                    for p in pol_data
                    if isinstance(p, dict)
                }
            ensure_branch_policy(full_repo, env_name, existing_policies, "main", "branch")
            ensure_branch_policy(full_repo, env_name, existing_policies, "v*", "tag")

    vars_to_set = repo_variables(repo_name)
    for var_name, var_value in vars_to_set.items():
        if dry_run:
            print(
                f"[DRY-RUN] gh variable set {var_name} --repo {full_repo} --body {json.dumps(var_value)}"
            )
        else:
            run_gh(["variable", "set", var_name, "--repo", full_repo, "--body", var_value])

print(f"Completed GitHub setup plan for {len(selected)} repository/repositories (plan={github_plan}, dry_run={dry_run}).")
PY
