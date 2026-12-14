# End-to-End Operational Playbook

This playbook guides Platform, Ingestion, Analytics, and Data Science teams from Day-0 setup through Day-2 operations.

It covers both Greenfield (`gcp-foundation`) and Brownfield (`scripts/generate-brownfield-link.py`) cross-repository deployments.

```mermaid
flowchart LR
    subgraph Day0["Day 0: Launchpad Intake"]
      LP["gcp-launchpad: QUESTIONNAIRE.md + platform-context.json"]
    end

    subgraph Platform["Platform Team: gcp-foundation"]
      GF["00-bootstrap -> 01-org-governance -> 02-security-network -> data/enterprise/* (incl. 03-data-science)"]
      GCS["link-stages.sh --export-gcs"]
      GF --> GCS
    end

    subgraph Brownfield["Brownfield Bridge"]
      BF["scripts/generate-brownfield-link.py -> 00_linked.auto.tfvars.json"]
    end

    subgraph Ingestion["Ingestion Team: gcp-data-ingestion"]
      DI["00_linked.auto.tfvars.json + @sha256 Loader + Secrets -> dev/uat/prod"]
    end

    subgraph Analytics["Analytics Team: gcp-data-medallion"]
      DM["Dataform SQLX: 01_bronze -> 02_silver -> 03_gold + v* prod tags"]
    end

    subgraph DataScience["Data Science Team: gcp-data-science"]
      DS["BQML + TreeSHAP CPR XAI + MRM Validator -> 7-yr WORM Ledger"]
    end

    LP -- "Greenfield" --> GF
    LP -- "Brownfield" --> BF
    GCS --> DI
    GCS --> DS
    BF --> DI
    BF --> DS
    DI --> DM
    DM --> DS
```

## Step 1 — Day 0: Architecture Intake & Private Repository Bootstrap

Complete architecture intake and create isolated private repositories before provisioning any Google Cloud resource.

1. Walk stakeholders through [QUESTIONNAIRE.md](../QUESTIONNAIRE.md) to lock compliance profile, regions, naming tokens, and repositories.
2. Use `github_team` (minimum) or `github_enterprise` (`Environment Required Reviewers`) for private customer repos (`github_free` public forks only).
3. Run `bash scripts/preflight-check.sh --org <YOUR_ORG_ID>` to verify tools, `gcloud` identity, and `gh` authentication.
4. Save validated answers to gitignored `platform-context.json` matching `examples/platform-context.greenfield.json` or `examples/platform-context.brownfield.json`.
5. Run `make bootstrap` (or `scripts/bootstrap.sh --tfvars <file>`) in `gcp-foundation` to apply `00-bootstrap` and export `shared/00-bootstrap-outputs.json`.
6. Run `scripts/setup-github.sh` to create private repos, `main` and `v*` rulesets, environments, and Actions variables:

```bash
bash scripts/setup-github.sh \
  --owner <org> \
  --context platform-context.json \
  --bootstrap-outputs gs://<iac-outputs-bucket>/shared/00-bootstrap-outputs.json \
  --prod-approvers <login1,login2>
```

7. Confirm `dev` has no required reviewers (`main` and `v*` branches limit `shared`, `uat`, `prod`, and `model-validator`).
   Pull request refs are blocked in WIF by default.
   A pull request token would carry the deploy identity.
   Opt in only with a read-only identity, `refs/pull/*` in `allowed_refs`, and `ENABLE_PR_WIF=true`.
8. Check Cloud Billing export linkage after `01-org-governance` creates the FinOps dataset (`exit 3` prints the Console link):

```bash
bash ../gcp-foundation/scripts/check-billing-export.sh \
  --project <finops-project-id> \
  --dataset <dataset>
```

### 7-Team Governance & Folder Hierarchy

Isolate top-level `fldr-coe`, `fldr-network`, and `fldr-environments` (`fldr-prod`, `fldr-uat`, `fldr-dev`) across seven teams:

| Enterprise Team | Context Group Key | Folder / Project Scope |
| --- | --- | --- |
| CloudOps | `cloudops_admins_group` | Org policies, audit logs, `fldr-coe`, and `fldr-environments` |
| FinOps | `finops_admins_group` | `prj-coe-finops-<hash4>`, `department_budgets`, billing export |
| Network | `network_admins_group` | Top-level `fldr-network` (`prj-<env>-network-<hash4>`), Shared VPC, NGFW, VPC-SC |
| Security & SecOps | `security_admins_group`, `secops_analysts_group` | Cloud KMS, SCC findings, optional `prj-coe-secops-<hash4>` |
| Data | `data_admins_group` | `fldr-<env>-data-platform` (flat default), BigQuery, and Dataform |
| AI | `ai_admins_group` | `fldr-<env>-ai-platform` folders, Agent Platform, and ML Ops |
| App | `app_admins_group` | `fldr-<env>-app-platform` (`fldr-<env>-<key>`) and `apps/enterprise` workloads |

![Google Cloud folder and project hierarchy](../assets/folder-hierarchy.png)

AI services use Agent Platform (formerly Vertex AI).
Policy tags below use BigQuery Policy Tags (formerly Data Catalog Policy Tags).

| GitHub Variable | Scope | Purpose |
| --- | --- | --- |
| `GCP_WIF_PROVIDER` | Repo / Environment | Keyless OIDC provider resource path |
| `GCP_WIF_SERVICE_ACCOUNT` | Repo / Environment | Service account email impersonated via WIF |
| `GCP_ORG_GOV_WIF_SA` | Repo / `shared` | Optional Tier-L WIF SA for `01-org-governance` |
| `GCP_NET_SEC_WIF_SA` | Repo / Environment | Optional Tier-L WIF SA for `02-security-network` |
| `GCP_DATA_PLAT_WIF_SA` | Repo / Environment | Optional Tier-L WIF SA for `data/sandbox` and `data/enterprise/*` |
| `GCP_DS_WIF_SA` | Repo / Environment | Dedicated WIF SA for `gcp-data-science` (`tf_ds_ci`) |
| `GCP_APP_WIF_SA` | Repo / Environment | Dedicated WIF SA for `apps/enterprise` (`tf_app_ci`) |
| `GCP_TFSTATE_BUCKET` | Repo / Environment | Remote GCS Terraform state bucket |
| `IAC_OUTPUTS_BUCKET` | Repo / Environment | Non-sensitive `foundation-outputs.json` GCS bucket |
| `PROD_APPROVERS` | Repo | Comma-separated GitHub logins allowed to apply `shared` and `prod` |
| `TWO_PERSON_ENVS` | Repo | Environments enforcing two-person `apply` (default `shared,prod`) |
| `ARTIFACT_REGISTRY_REPOSITORY` | Repo / Environment | Container registry path for `gcs_to_bronze` |
| `PII_MASKED_POLICY_TAG` | Environment (`uat`/`prod`) | Masked BigQuery PII policy tag |
| `PII_RESTRICTED_POLICY_TAG` | Environment (`uat`/`prod`) | Restricted BigQuery PII policy tag |

## Step 2 — Day 1A: Landing Zone Rollout (`gcp-foundation`) or Brownfield Bridge

Provision the Greenfield landing zone in `gcp-foundation`, or run the Brownfield bridge on existing customer projects.

### Option A: Greenfield (`gcp-foundation`)

In CI, `dev` applies directly on dispatch.
For `shared`, `uat`, and `prod`, dispatch `mode=plan` first (`tfplan-<env>-<stage-slug>` artifact, 3-day retention).
Another `PROD_APPROVERS` user reads the plan summary and dispatches `mode=apply` with `plan_run_id`.
Applying any plan that deletes resources needs `confirm=DESTROY <env>/<stage>`.
CI enforces all checks via `gcp-foundation/scripts/ci/verify-plan-run.sh` before applying the saved `plan.tfplan`.
Before `data/enterprise/02-governance-ops` runs plan or apply, CI validates `git_token_secret_version` with `gcp-foundation/scripts/check-secret-version.sh`.

1. Deploy `foundation/01-org-governance` once (Org Policies, locked audit bucket, FinOps budgets, `BackupVault`, SCC tier).
2. Link `foundation/01-org-governance` into `foundation/02-security-network`, then deploy `02-security-network` per environment (`enforce_vpc_sc = false` `DRY_RUN` first).

```bash
./scripts/link-stages.sh --env <env> foundation/01-org-governance foundation/02-security-network
```

3. Link upstream outputs into `data/enterprise/01-platform`, then deploy `01-platform` per environment.

```bash
./scripts/link-stages.sh --env <env> foundation/01-org-governance foundation/02-security-network data/enterprise/01-platform
```

4. Link `data/enterprise/01-platform` into `data/enterprise/02-governance-ops`, then deploy `02-governance-ops` per environment.

```bash
./scripts/link-stages.sh --env <env> data/enterprise/01-platform data/enterprise/02-governance-ops
```

5. Link `foundation/01-org-governance`, `foundation/02-security-network`, and `data/enterprise/01-platform` into `data/enterprise/03-data-science` when `enable_data_science = true`.

```bash
./scripts/link-stages.sh --env <env> foundation/01-org-governance foundation/02-security-network data/enterprise/01-platform data/enterprise/03-data-science
```

6. Link `foundation/01-org-governance` and `foundation/02-security-network` into `apps/enterprise` when `applications.enable_apps = true`.

```bash
./scripts/link-stages.sh --env <env> foundation/01-org-governance foundation/02-security-network apps/enterprise
```

7. Export platform outputs and `apps/enterprise` outputs to separate Cloud Storage JSON files per environment.
   Exporting `apps/enterprise` separately stops its `subnet_id` from overwriting the platform `subnet_id`.

```bash
./scripts/link-stages.sh --env <env> \
  --export-gcs gs://<iac-outputs-bucket>/<env>/foundation-outputs.json \
  foundation/01-org-governance foundation/02-security-network data/enterprise/01-platform data/enterprise/03-data-science data/enterprise/02-governance-ops

./scripts/link-stages.sh --env <env> \
  --export-gcs gs://<iac-outputs-bucket>/<env>/apps-enterprise-outputs.json \
  apps/enterprise
```

8. Inspect `DRY_RUN` VPC-SC logs in Log Analytics, update ingress rules, then flip `enforce_vpc_sc = true` (`DRY_RUN -> ENFORCED`).

### Option B: Brownfield Bridge (`gcp-launchpad`)

1. Follow `.agents/skills/brownfield-bridge/SKILL.md` using read-only `gcloud` and `bq` commands to verify existing IDs.
2. Populate `existing_landing_zone` (and optional `by_environment`) inside gitignored `platform-context.json`.
3. Run `python3 scripts/generate-brownfield-link.py` targeting `gcp-data-ingestion/stages/enterprise/variables.tf` per environment.

```bash
python3 scripts/generate-brownfield-link.py \
  --context platform-context.json \
  --env dev \
  --target-variables-tf ../gcp-data-ingestion/stages/enterprise/variables.tf \
  --output ../gcp-data-ingestion/stages/enterprise/00_linked.auto.tfvars.json
```

4. For `gcp-data-science`, run with `--target data-science`, `--no-manage-kms-iam`, and `--emit-terraform` (or `--print-kms-commands`) for IAM grants:

```bash
python3 scripts/generate-brownfield-link.py \
  --context platform-context.json \
  --env dev \
  --target data-science \
  --no-manage-kms-iam \
  --print-kms-commands \
  --emit-terraform brownfield-ds-iam.tf \
  --target-variables-tf ../gcp-data-science/stages/enterprise/variables.tf \
  --output ../gcp-data-science/stages/enterprise/00_linked.auto.tfvars.json
```

5. For `apps/enterprise`, run with `--target apps`, `--no-manage-kms-iam`, and `--emit-terraform` for Shared VPC and CMEK PRs:

```bash
python3 scripts/generate-brownfield-link.py \
  --context platform-context.json \
  --env dev \
  --target apps \
  --no-manage-kms-iam \
  --print-kms-commands \
  --emit-terraform brownfield-apps-iam.tf \
  --target-variables-tf ../gcp-foundation/apps/enterprise/variables.tf \
  --output ../gcp-foundation/apps/enterprise/00_linked.auto.tfvars.json
```

6. Verify every emitted `00_linked.auto.tfvars.json` has `0600` file permissions and remains gitignored.

## Step 3 — Day 1B: Ingestion Rollout (`gcp-data-ingestion`)

Deploy streaming, CDC, and batch Bronze pipelines using linked landing zone outputs and immutable container digests.

1. Link upstream stage outputs into `stages/enterprise` using `link-stages.sh` (Greenfield) or `generate-brownfield-link.py` (Brownfield).

```bash
./scripts/link-stages.sh --env <env> \
  --from-gcs gs://<iac-outputs-bucket>/foundation-outputs.json \
  stages/enterprise
```

2. Trigger `.github/workflows/build-batch-loader.yml` to build `jobs/gcs_to_bronze`.
   Its `publish` job commits `batch_container_image` to `stages/enterprise/images.tfvars.json` on branch `bump/images-<short_sha>`.
   It prints `https://github.com/${GITHUB_REPOSITORY}/compare/main...bump/images-<short_sha>?expand=1` in the job summary.
   Merge that PR before deploying.
3. Copy `stages/enterprise/envs/<env>.tfvars.example` to `stages/enterprise/envs/<env>.tfvars` before configuring `uat.tfvars` and `prod.tfvars`.

```bash
cp stages/enterprise/envs/<env>.tfvars.example stages/enterprise/envs/<env>.tfvars
```

4. Deploy passes `-var-file=envs/<env>.tfvars -var-file=images.tfvars.json` automatically so `images.tfvars.json` wins.
5. Store replication passwords in Secret Manager and pass version paths (`gcp-data-ingestion/scripts/check-secret-version.sh` checks `ENABLED` before plan/apply).
6. Deploy `dev` and `uat` directly through `.github/workflows/terraform-deploy.yml`, keeping `delete_contents_on_destroy = false` in `prod`.
7. For `prod`, `gcp-data-ingestion/scripts/ci/promotion-guard.sh` requires a `success` `uat` deployment for that exact commit.
   Dispatch `mode=plan` first, then have a second `PROD_APPROVERS` actor dispatch `mode=apply` with `plan_run_id`.

## Step 4 — Day 1C: Medallion Warehouse & Data Science Rollout

Configure Dataform `3.1.5` SQLX transformations, dual-tier PII policy tags, and regulated Data Science explainability pipelines.

1. Set default targets in `workflow_settings.yaml`.
   Only three repository variables are required in `gcp-data-medallion`: `GCP_WIF_PROVIDER`, `GCP_WIF_SERVICE_ACCOUNT`, and `IAC_OUTPUTS_BUCKET`.
   Workflows run `gcp-data-medallion/scripts/sync-medallion-env.py --from-gcs gs://${IAC_OUTPUTS_BUCKET}/<env>/foundation-outputs.json --github-output` at runtime.
   For local overrides (`envs/<env>.compilation.json` and `gh variable set`) or `make sync-env`, run:

```bash
python3 gcp-data-medallion/scripts/sync-medallion-env.py \
  --env <env> \
  --from-gcs gs://<iac-outputs-bucket>/<env>/foundation-outputs.json \
  --bootstrap-from-gcs gs://<iac-outputs-bucket>/shared/00-bootstrap-outputs.json \
  --print-gh-vars
```

   Or run the equivalent Make target from `gcp-data-medallion`:

```bash
make sync-env ENV=<env> \
  FROM_GCS=gs://<iac-outputs-bucket>/<env>/foundation-outputs.json \
  BOOTSTRAP_FROM_GCS=gs://<iac-outputs-bucket>/shared/00-bootstrap-outputs.json
```

2. Explicit `DATAFORM_REPO_PATH` or environment variables override runtime GCS outputs if set manually.
3. Open pull requests against `main` to run `.github/workflows/dataform-dryrun.yml` with strict PII enforcement (`allow_untagged_pii = "false"`).
4. Merge to `main` to update `dev-main` and `uat-main` Dataform release configs via `.github/workflows/dataform-promote.yml`.
5. Push an annotated `v*` Git tag after `uat` deployment succeeds (`promotion-guard.sh` gates `promote-prod`) to update `prod-main`.

### Data Science & Regulated XAI Rollout (`gcp-data-science`)

1. Link `03-data-science` foundation outputs (`link-stages.sh --from-gcs`) or Brownfield `--target data-science` outputs into `stages/enterprise`.
2. Build Track B `TreeSHAP` CPR and scorer containers.
   The `publish` job commits `cpr_container_image` and `scorer_container_image` to `stages/enterprise/images.tfvars.json` on `bump/images-<short_sha>`.
   Merge the printed `compare/main...bump/images-<short_sha>` PR before deploying.
3. Run the MRM `model-validator` gate verifying `shap_additivity_tolerance` (`<= 0.001`) and `fairness_min_disparate_impact` (`>= 0.80`).
4. Deploy `dev` and `uat` directly, then run `promotion-guard.sh uat <sha>` plus saved-plan two-person `mode=plan` / `mode=apply` in `prod`.
   Keep `ml_xai_audit_ledger` and WORM buckets locked for `2555` days under FSI profiles.

## Step 5 — Day 2: Onboard a New Business Data Source

Add new business feeds across Ingestion, Medallion, and Foundation using this exact pull request order.

1. **PR 1 (`gcp-data-ingestion`)**: Add schemas under `schemas/` and register feeds in `stages/enterprise/envs/<env>.tfvars`.
2. **PR 2 (`gcp-data-medallion`)**: Add `01_bronze`, `02_silver`, and `03_gold` SQLX models plus `quality/*.yaml` checks.
3. **PR 3 (`gcp-foundation`, optional)**: Update `domain_marts` in `01-platform` or `additional_quality_scans` in `02-governance-ops` when adding a Gold domain or scan. Adding a new `domain_marts` entry in `01-platform` also requires re-linking and re-applying `data/enterprise/02-governance-ops`.
4. **Canary in `dev`**: Apply `dev`, send one valid event and one malformed event, and verify target and `*_quarantine` tables.
5. **Promote to `prod`**: Promote Ingestion via `terraform-deploy.yml`, merge Medallion to `main`, and push an annotated `v*` Git tag.

### Day-2 BU Chargeback Onboarding & RACI

Onboard a new business unit spoke with BigQuery sharing and self-service AD group control.

| Step | Owner | Action |
| --- | --- | --- |
| 1 | IT Identity Admin | Create the BU Google Group (such as `grp-fin-analysts@example.org`). |
| 2 | IT CloudOps / FinOps | Approve `fldr-<env>-bi-consumers`, `monthly_budget_usd`, and slot limits. |
| 3 | Data Platform | Add the `bu_consumers` entry in `gcp-foundation` and apply. |
| 4 | Data Engineering | Add BU views under `gcp-data-medallion/definitions/04_consumption/` and tag release. |
| 5 | Central BI Team | Build cross-BU executive Data Studio dashboards inside `prj-<env>-data-bi`. |
| 6 | BU Manager | Manage analyst access via AD group self-service without Terraform PRs. |

## Step 6 — Day 2: Incident Triage, Drift-Safe Changes & Scale Triggers

Operate live pipelines with telemetry queries, quarantine replay, drift-safe Terraform applies, and planned domain splits.

- **Telemetry & alerts**: Query `<prefix>_ops_telemetry.pipeline_runs` (`execution_id`, `status`, `recorded_at`), `<prefix>_scc_findings`, and FinOps budget alerts.
- **PQC posture audit**: Run `gcp-foundation/scripts/audit-pqc-posture.sh --org <YOUR_ORG_ID>` to audit KMS keys, SSL policies, SA keys, and VPNs.
- **DLQ & quarantine replay**: Inspect `<target_table_id>_quarantine` tables or GCS `quarantine/*.error.json` sidecars, fix payloads, and replay into `source_prefix`.
- **VPC-SC dry-run checks**: Test new principals and services in `DRY_RUN` mode in Log Analytics before updating `prod` enforced perimeters.
- **BigQuery DR replica**: Dispatch `gcp-foundation/.github/workflows/dr-replica.yml` (`project`, `dataset`, `replica_location`) in `prod` (`PROD_APPROVERS` checked; skips existing replicas).
- **Drift-safe Terraform changes**: Run `mode=plan` (`shared`, `uat`, `prod`) or `make plan STAGE=<stage> ENV=<env> TFSTATE_BUCKET=<bucket>` before apply.
- **Break-glass destroy**: Lower deletion flags first and run `mode=plan-destroy`.
  An approver then runs `mode=apply` with `confirm="DESTROY <env>/<stage>"`.
  Keep locked log bucket `terraform state rm` and project lien removal manual (`gcp-foundation/docs/04-multi-env-and-decommission.md`).
- **Scale triggers**: Split `gcp-data-ingestion` by domain (`split-domain-ingestion`), and split Gold marts (`split-domain-mesh`) when teams diverge.
