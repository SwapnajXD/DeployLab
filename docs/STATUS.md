# DeployLab status

**Milestone 0 approved and published** at `6dcdb06`. **Backend, dashboard, container packaging, and local CI validation accepted.** The pre-push review is complete. Hosted CI, registry publication, and live deployments remain pending.

## Milestone 1 backend

- Install the backend dependencies with `python -m pip install -r requirements.txt`. Run with `PORT=3000 python -m deploylab`. The default port is `80`.
- `/api/runtime` includes the server-generated request ID and responding identity. Kubernetes can inject `POD_NAME` via the Downward API. When pod and EC2 identities are unavailable, the app uses the observed hostname. IMDSv2 discovery runs once in the background with a shared 500 ms deadline for both calls. Missing metadata is represented as `null`.
- A valid optional `EC2_INSTANCE_ID` takes precedence over IMDSv2 for `instanceId` and `respondingInstance`. Missing or invalid values preserve the existing fallback order and readiness. Region and availability zone keep their independent settings and IMDSv2 fallback. All 11 affected runtime and IMDSv2 tests passed.
- Use `python -m deploylab` for the supported Gunicorn configuration of one threaded worker per container. One worker keeps process and request metrics coherent and shares experiment admission across request threads. Scale by adding containers. Counters and cooldown reset on worker restart.
- Experiments are disabled by default. When enabled with `ENABLE_EXPERIMENTS=true` and a valid `EXPERIMENT_TOKEN`, the CPU endpoint accepts `{"durationMs": 5}` and the test-log endpoint accepts `{"count": 1}`. Both require a bearer token and share a five-second cooldown and a single in-flight slot. Requests are capped at 1 KiB. CPU work runs in a subprocess with a one-second CPU cap and a two-second wall-clock cap. Test-log requests emit at most ten fixed JSON events.
- Backend verification passed all 11 pytest tests in 2.15 seconds, including a real Gunicorn process on a local port and IMDSv2 behavior against a loopback fixture.

## Milestone 2 dashboard

- Open `http://localhost:3000/` after starting `PORT=3000 python -m deploylab`. Flask serves local HTML, CSS, and JavaScript. Browser navigation gets the dashboard. Clients without an explicit HTML preference still receive readiness JSON, with HTTP 200 when ready and 503 when unready.
- The dashboard uses live runtime, release, probe, and experiment endpoints. It samples the overview at 15-second intervals for up to 12 attempts, skips hidden tabs, and offers manual refresh. Each request times out after four seconds.
- The response console keeps up to 25 entries in page memory. The experiment token is cleared on submit and on page exit. It stays out of the console and browser storage.
- Validation passed all 13 pytest tests and the JavaScript syntax check. Local headless Chromium verified desktop and mobile layouts, both themes, live requests and probes, console clearing, disabled experiments, token rejection and clearing, cooldown, and successful CPU and log runs.
- Workstation verification passed for `/`, `/healthz`, `/readyz`, `/api/runtime`, `/version`, and `/metrics`. The operator confirmed Gunicorn startup, real runtime metadata, and structured JSON logging.

## Milestone 3 container packaging

- The original container verification used the official Python 3.14.11 slim Bookworm image pinned to its Docker Hub OCI digest. Production dependencies, including transitive dependencies, use exact versions. The image uses UID/GID `10001` and runs Gunicorn as PID 1. Port `80` is the default and `PORT=3000` selects the GitOps listener. The app uses the runtime’s writable `/dev/shm` for Gunicorn’s temporary files with a read-only root filesystem.
- Built `deploylab:local-container-check` once on `linux/amd64` and reused image ID `sha256:00d06350e8d6e4193125086dee509f8b351de49aca45d55a6748c8bad867a7de` on both ports. Both runs had all capabilities dropped. Port `3000` also ran with a read-only root filesystem. Verified non-root PID 1, JSON and HTML on `/`, `/healthz`, `/readyz`, `/api/runtime`, `/version`, `/metrics`, and the dashboard JavaScript. Both experiment POSTs returned 404 by default.
- `/version` matched the OCI version, revision, and creation labels. The verification build used `0.0.0-local.dirty` and recorded `6dcdb06` as the checked-out baseline. Release builds should use a clean source commit and its exact full SHA.
- Gunicorn JSON logs included the listener, worker startup, SIGTERM, and shutdown messages. Both containers exited cleanly with code `0`, in 1.41 seconds on port `80` and 1.48 seconds on port `3000`. The Docker context allowlists production source and dependencies, and Git ignores the virtual environment and common local credential files.

## CI and image publication

- The [release setup guide](RELEASE.md) records workflow permissions, protected-main and ECR approval requirements, OIDC prerequisites, and the registry-specific evidence format. GHCR and ECR use the same tested archive with independently verified registry digests. The ECR artifact supplies `image_digest` and `source_commit` to the AWS platform’s manual Ansible artifact workflow. Deployments remain separate.
- Verified each action’s full SHA against its upstream release tag. `actionlint`, Bash and JavaScript syntax checks, and five focused release tests passed locally. The sibling AWS validator accepted a schema-v1 manifest assembled from the generated handoff fields. ShellCheck was unavailable.
- The initial scan generated an SPDX 2.3 SBOM and blocked the previously verified Bookworm image for fixable `HIGH` findings in Debian packages and pip’s vendored setuptools. The Dockerfile now pins Python 3.14.11 slim Trixie with the fixed Debian package versions and removes build-time pip after dependency installation. [Debian util-linux advisory](https://security-tracker.debian.org/tracker/CVE-2026-53613) and [Debian PAM advisory](https://security-tracker.debian.org/tracker/CVE-2025-6020).
- Built the updated `linux/amd64` image once for local validation. The same image passed the workflow smoke script on ports `80` and `3000`, generated an SPDX 2.3 SBOM, and returned zero fixable `HIGH` or `CRITICAL` findings under the Trivy gate. Hosted workflow execution, GHCR publication, and ECR OIDC and publication remain unverified.

### AWS demo security refresh (2026-12-28)

- A current scan of the two previously published images found fixable HIGH findings for `CVE-2026-150246` in Debian `login.defs` and `passwd`. PR #4 refreshed the pinned Python 3.14.11 slim Trixie base digest to `sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0`. Both installed packages were independently checked at fixed version `1:4.17.5-0+deb13u1`.
- All 26 pytest tests, JavaScript syntax checks, both non-root container smoke tests and the current Trivy fixable HIGH/CRITICAL gate passed locally. Protected main [release CI run 52337225097](https://github.com/SwapnajXD/DeployLab/actions/runs/52337225097) passed validation and GHCR publication for commit `ecc5552d8e9e3cdf445d3555cf28ac2e1d22c952`; the published GHCR manifest is `sha256:6240d4d5ac4fea897d84e7c7b515d815f0963bf663234533600452ad8ba8722a`.
- The AWS platform operator copied that identical immutable image into its dedicated ECR repository and verified the configuration and manifest digests. ECR basic scanning still reported other findings; the configured gate on fixable HIGH/CRITICAL findings passed. AWS runtime acceptance and the separate protected ECR OIDC publication workflow remain open.
- This documentation update is a release-metadata-only change after the patch. The AWS demo can use the resulting separately validated release to exercise promotion and rollback without deploying either earlier image that failed the current gate.

## Pre-push review

- Reviewed all pending paths and common credential signatures. `.venv`, `.aws`, local dotenv files, and bytecode are ignored. The pending paths contained no matches for credential signatures or generated archives. A dedicated secret scanner was unavailable.
- Reverified all five action pins against upstream release tags. GHCR requires a successful validation job and a protected `main` push. The separate ECR workflow requires explicit dispatch from protected `main`, the repository opt-in, approval in `ecr-publication`, and OIDC. ECR downloads the validated archive from a prior successful protected-main run. The workflows end with registry publication and evidence artifacts.
- Both workflow files passed `actionlint`, and all six focused release tests passed after the dispatch change. Local fixture checks confirmed ECR accepts a successful `main` push run and rejects pull requests, a different workflow, failed runs, and missing archives. The [release guide](RELEASE.md) records the Trivy failure and remediation, final scan results, exact push commands, and GitHub settings and verification steps.

## Repository audit

The audited DeployLab baseline at `72071a9` had an Express static page with an `/admin` 404 fallback on `PORT` or `8000`, a Node 20 Alpine Dockerfile exposing `8000` with no `USER` directive, and an ECS Fargate README. The AWS platform checkout establishes EC2/ASG, Docker, Ansible over SSM, and ALB as the initial deployment contract.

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
