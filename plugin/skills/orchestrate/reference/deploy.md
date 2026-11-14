# Deploy guide: credentials by target

Used with `ORCH deploy plan --answers FILE` (see protocol.md). The command prints a credential checklist, renders `.github/workflows/deploy-<env>.yml`, and builds the environment settings commands. It never sets a secret, never reads a secret value, never triggers a deployment and never approves one.

## Rules
- **Never echo secrets.** Do not print, log, paste or ask for a secret value in the chat. The orchestrator only handles names.
- **The user runs `gh secret set`.** Each secret appears in the checklist as `gh secret set NAME -R <owner>/<repo> --env <env>`. The user runs it in their own terminal. `gh` prompts for the value, so it is never shown to Claude and no `--body` is generated.
- **Non-secret ids** (OIDC role ARNs, project ids) are variables. After the user approves the plan, the orchestrator can set them through `deploy plan --apply --yes` (`var-<env>-<NAME>` commands). With `self_service: true` in the answers, the user sets those too.
- **Clouds use OIDC only.** Never long-lived access keys. If the user offers keys, refuse to template them and point to the OIDC trust setup below.
- **Every deploy is gated.** Each environment gets required reviewers (the `approvers` from the interview). A merge to base starts the workflow, which then waits in GitHub for an approver. The orchestrator tells the user a deploy is waiting and never approves it.
- On a private repo on the free plan, environment reviewers are unavailable and deploys are NOT gated by GitHub. Use `workflow_dispatch` only, and ask the user before each run.

Table columns: Name, Kind (secret, variable or trust), Scope, where to obtain, how to store, least privilege and expiry.

## pages

No credentials. The workflow uses `GITHUB_TOKEN` with `pages: write` and `id-token: write`.

| Name | Kind | Scope | Where to obtain | How to store | Least privilege / expiry |
|---|---|---|---|---|---|
| none | | | | | |

Setup comes from the `pages-source` and `pages-domain` settings commands. With a custom domain the user also creates a DNS CNAME to `<owner>.github.io`.

- **First deploy:** merge to base, then approve the `github-pages` environment run in GitHub.
- **Rollback:** re-run the workflow on the previous good commit, or revert the merge through a PR.
- **Smoke test:** the last workflow step runs `curl -fsS --retry 5 --retry-delay 10 <smoke URL>`.

## vercel

| Name | Kind | Scope | Where to obtain | How to store | Least privilege / expiry |
|---|---|---|---|---|---|
| `VERCEL_TOKEN` | secret | environment | vercel.com > Account Settings > Tokens > Create | `gh secret set VERCEL_TOKEN -R <o>/<r> --env <env>` | Scope to the one team; set an expiry and rotate |
| `VERCEL_ORG_ID` | variable | environment | `.vercel/project.json` after `vercel link` | set by `deploy plan --apply --yes` | Not secret |
| `VERCEL_PROJECT_ID` | variable | environment | `.vercel/project.json` after `vercel link` | set by `deploy plan --apply --yes` | Not secret |

- **First deploy:** run `vercel link` locally once, give the ids to the interview, set the token, merge, approve.
- **Rollback:** Vercel dashboard > Deployments > Promote a previous deployment, or revert through a PR.
- **Smoke test:** `curl -fsS --retry 5 --retry-delay 10 <smoke URL>`.

## netlify

| Name | Kind | Scope | Where to obtain | How to store | Least privilege / expiry |
|---|---|---|---|---|---|
| `NETLIFY_AUTH_TOKEN` | secret | environment | User settings > Applications > Personal access tokens | `gh secret set NETLIFY_AUTH_TOKEN -R <o>/<r> --env <env>` | Set an expiry; rotate |
| `NETLIFY_SITE_ID` | variable | environment | Site configuration > Site details | set by `deploy plan --apply --yes` | Not secret |

- **First deploy:** create the site in Netlify, set the token, merge, approve.
- **Rollback:** Netlify > Deploys > Publish deploy on a previous build, or revert through a PR.
- **Smoke test:** `curl -fsS --retry 5 --retry-delay 10 <smoke URL>`.

## fly

| Name | Kind | Scope | Where to obtain | How to store | Least privilege / expiry |
|---|---|---|---|---|---|
| `FLY_API_TOKEN` | secret | environment | `fly tokens create deploy -a <app>` | `gh secret set FLY_API_TOKEN -R <o>/<r> --env <env>` | App-scoped deploy token; set an expiry |

- **First deploy:** `fly launch --no-deploy` locally for the app, set the token, merge, approve.
- **Rollback:** `fly releases` then `fly deploy --image <previous image>`, or revert through a PR.
- **Smoke test:** `curl -fsS --retry 5 --retry-delay 10 <smoke URL>`.

## render

| Name | Kind | Scope | Where to obtain | How to store | Least privilege / expiry |
|---|---|---|---|---|---|
| `RENDER_DEPLOY_HOOK_URL` | secret | environment | Service > Settings > Deploy Hook | `gh secret set RENDER_DEPLOY_HOOK_URL -R <o>/<r> --env <env>` | The URL is the credential; regenerate it to rotate |

- **First deploy:** create the service, copy the hook, store it, merge, approve.
- **Rollback:** Render > Events > Rollback, or revert through a PR.
- **Smoke test:** `curl -fsS --retry 5 --retry-delay 10 <smoke URL>`.

## railway

| Name | Kind | Scope | Where to obtain | How to store | Least privilege / expiry |
|---|---|---|---|---|---|
| `RAILWAY_TOKEN` | secret | environment | Project Settings > Tokens (a project token) | `gh secret set RAILWAY_TOKEN -R <o>/<r> --env <env>` | Project token only, one per environment |

- **First deploy:** create the project and service, store the token, merge, approve.
- **Rollback:** Railway > Deployments > Redeploy a previous one, or revert through a PR.
- **Smoke test:** `curl -fsS --retry 5 --retry-delay 10 <smoke URL>`.

## aws

| Name | Kind | Scope | Where to obtain | How to store | Least privilege / expiry |
|---|---|---|---|---|---|
| `AWS_ROLE_ARN` | variable | environment | IAM > Roles > the deploy role | set by `deploy plan --apply --yes` | One role per environment, minimum policy |
| `AWS_REGION` | variable | environment | Your chosen region | set by `deploy plan --apply --yes` | Not secret |
| OIDC trust | trust | repository | See below | Created by the user in AWS | Short-lived tokens only |

**OIDC trust setup:** in IAM, add an OIDC identity provider for `token.actions.githubusercontent.com` with audience `sts.amazonaws.com`. Give the role a trust policy whose `sub` condition is `repo:<owner>/<repo>:environment:<env>`.

- **First deploy:** create the provider and role, give the ARN and region to the interview, merge, approve.
- **Rollback:** redeploy the previous commit through the workflow, or revert through a PR.
- **Smoke test:** `curl -fsS --retry 5 --retry-delay 10 <smoke URL>`.

## gcp

| Name | Kind | Scope | Where to obtain | How to store | Least privilege / expiry |
|---|---|---|---|---|---|
| `GCP_WORKLOAD_IDENTITY_PROVIDER` | variable | environment | IAM > Workload Identity Federation > provider resource name | set by `deploy plan --apply --yes` | Not secret |
| `GCP_SERVICE_ACCOUNT` | variable | environment | IAM > Service accounts | set by `deploy plan --apply --yes` | Minimum roles for the deploy |
| OIDC trust | trust | repository | See below | Created by the user in GCP | Short-lived tokens only |

**OIDC trust setup:** create a Workload Identity pool and provider with the condition `assertion.repository=='<owner>/<repo>'`. Grant `roles/iam.workloadIdentityUser` on the service account to that principal.

- **First deploy:** create the pool, provider and service account, give the ids to the interview, merge, approve.
- **Rollback:** redeploy the previous commit through the workflow (for Cloud Run, shift traffic to the previous revision), or revert through a PR.
- **Smoke test:** `curl -fsS --retry 5 --retry-delay 10 <smoke URL>`.

## azure

| Name | Kind | Scope | Where to obtain | How to store | Least privilege / expiry |
|---|---|---|---|---|---|
| `AZURE_CLIENT_ID` | variable | environment | App registration > Overview | set by `deploy plan --apply --yes` | Not secret |
| `AZURE_TENANT_ID` | variable | environment | Microsoft Entra ID > Overview | set by `deploy plan --apply --yes` | Not secret |
| `AZURE_SUBSCRIPTION_ID` | variable | environment | Subscriptions | set by `deploy plan --apply --yes` | Not secret |
| OIDC trust | trust | repository | See below | Created by the user in Azure | Short-lived tokens only |

**OIDC trust setup:** add a federated credential to the app registration with subject `repo:<owner>/<repo>:environment:<env>`. Assign the app only the roles the deploy needs.

- **First deploy:** create the app registration and federated credential, give the ids to the interview, merge, approve.
- **Rollback:** redeploy the previous commit through the workflow, or revert through a PR.
- **Smoke test:** `curl -fsS --retry 5 --retry-delay 10 <smoke URL>`.

## other

No template. `deploy plan` renders no files and warns `no template for target 'other'; release-engineer writes the deploy workflow`. List credentials in `custom_credentials` (`{"name", "kind", "obtain"}`) so they appear in the checklist.

## sonar (optional, from `git.sonar`)

| Name | Kind | Scope | Where to obtain | How to store | Least privilege / expiry |
|---|---|---|---|---|---|
| `SONAR_TOKEN` | secret | repository | SonarCloud > My Account > Security | `gh secret set SONAR_TOKEN -R <o>/<r>` | Analysis-only token |
| `SONAR_ORGANIZATION` | variable | repository | SonarCloud organization key | `gh variable set` after user approval | Not secret |
| `SONAR_PROJECT_KEY` | variable | repository | SonarCloud project key | `gh variable set` after user approval | Not secret |

Sonar is never a required check.
