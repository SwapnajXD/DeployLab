# DeployLab status

**Milestone 0 complete.** This was a static audit of local checkouts. Milestones 1–5 are pending. Hosted CI, registry permissions, and live AWS/Kubernetes behavior remain unverified.

## Repository audit

DeployLab `main` at `72071a9` has origin `SwapnajXD/DeployLab`. It is an Express static page with an `/admin` 404 fallback, binds `0.0.0.0` on `PORT` or `8000`, and ships a Node 20 Alpine Dockerfile that exposes `8000` and has no `USER` directive. The README describes ECS Fargate. There are currently no Flask/Gunicorn files, tests, GitHub Actions workflows, probe routes, release metadata, JSON request logging, or metrics. The AWS platform checkout establishes EC2/ASG, Docker, Ansible over SSM, and ALB as the initial deployment contract.

## Sibling contracts and gaps

### AWS Infrastructure Automation Platform

Read `../aws-iac-platform` at `8b5d9e8`. Evidence includes `environments/dev/{main.tf,terraform.tfvars}`, `modules/compute/{main.tf,variables.tf,user_data.sh.tftpl}`, `modules/alb/main.tf`, `ansible/roles/application/tasks/main.yml`, `ansible/playbooks/verify.yml`, `.github/workflows/{ansible-artifact,terraform-deploy}.yml`, and `schemas/release-manifest.schema.json`.

- **Traffic and probes.** AWS maps host/ALB port `8080` to container port `80`. The environment roots leave the module’s container port at its default. The default health path is `/`. ALB accepts `200–399`, the Ansible checks require `200`, and the final ALB smoke check calls `/`. Keep this path for first integration. A future switch to `/readyz` must align ALB, launch bootstrap, controller deployment, and verification. The final standalone Ansible verify command currently uses group defaults for port/path, even when preceding deployment receives a health path override.
- **Runtime configuration.** The Ansible Docker role accepts an optional `app_environment` map and optional Secrets Manager JSON via `secret_arn`. The checked paths pass region/environment as Ansible variables, with no automatic mapping to the container’s `AWS_REGION` or `APP_ENV`. Supply the same explicit non-secret settings via both ASG bootstrap and controller deployment before launch. `release.source_commit` and `release.image_digest` are Docker labels. Build the commit into the image and verify it against the manifest. Runtime digest display requires an explicit trusted input.
- **IMDS and observability.** The launch template requires IMDSv2 and sets token response hop limit `1`. Verify token reachability from the bridged application container. If unreachable, retain hostname identity and use explicit, verified placement inputs where available. Any platform adjustment requires review. Docker can ship stdout/stderr to CloudWatch via the opt-in `awslogs` driver. Existing CloudWatch Agent host metrics do not scrape DeployLab’s `/metrics`. Decide on private scrape discovery and control access to the metrics route before AWS rollout. Floci exercises Nginx and cannot establish DeployLab’s real AWS Docker, ECR, or IMDS behavior.
- **Release.** The current image is `nginx:1.27.5-alpine`. The manifest uses an immutable private ECR digest and the exact app source commit, plus pinned Ansible artifact data. The workflow still calls the producer `demo-web-app`. Confirm the `SwapnajXD/DeployLab` handoff and actual ECR repository, deployment region, and publishing role before release.

### Kubernetes GitOps Platform

Read `../gitops-deploy-platform/` with app `31c8df3` and config `d4827eb` on local integration branches, and infra `9c0c679` on `main`. The contracts below come from the app `src/{config,server}.js` and `.github/workflows/ci.yml`, and config `charts/gitops-platform-app`, `envs/{dev,prod}/values.yaml`, `.github/workflows/promotion-freshness.yml`, and `observability`.

- **Runtime.** The chart exposes Service port `80` and targets pod port `3000`. Startup and readiness use `/readyz`. Liveness uses `/healthz`. The pod runs as UID/GID `10001` with a read-only root filesystem, all capabilities dropped, and a 30-second termination grace period. Chart environment includes `APP_ENV`, `LOG_LEVEL`, and demo-specific `ENABLE_ADMIN`. The demo image supplies its port and release build settings. For DeployLab, explicitly set `PORT=3000` and leave experiments disabled until its own secret and capacity settings are reviewed. Confirm actual Gunicorn memory and CPU usage against the chart’s 64 MiB/25m request and 128 MiB/200m limit.
- **Telemetry.** Existing alerts and dashboards use `http_requests_total` and `http_request_duration_seconds_bucket`. Alloy discovers the named demo Service in `gitops-dev` and `gitops-prod` and scrapes `/metrics`. Plan access controls for ingress and a scrape target per DeployLab replica so a multi-replica Service does not mix counters between scrapes.
- **Promotion.** The chart supports `image.repository@digest`. Dev/prod checked-in tags still point at the existing demo, and the local app CI publishes GHCR images for `linux/amd64` using full `sha-<40 hex>` tags and a verified digest. Config promotion freshness currently checks the demo repository’s main branch. DeployLab requires a separately approved workload and promotion design with the correct GHCR package source and access settings. Keep the demo’s existing Helm values and Argo applications intact.

## Inputs needed before integration

- **AWS release:** confirm the producer repository handoff, deployment account/region, ECR repository URI and ARN, protected publishing OIDC role, and required image architectures. Define the approved settings mapping for bootstrap and SSM, including secret identifier if experiments will be enabled. Confirm non-root port 80 behavior, bridged IMDSv2 behavior, and metrics scrape access on the actual AWS runtime.
- **GitOps rollout:** confirm target branch/revisions, approved DeployLab workload and promotion path, GHCR package name/visibility and pull access, node architecture, and scrape discovery and ingress policy. Cluster access and rollout authorization are later gates.

The [project specification](../PROJECT_SPEC.md) records the proposed defaults and acceptance criteria. Core application planning uses the local contracts above and has no outstanding input dependency.
