# DeployLab

DeployLab is a stateless Flask and Gunicorn playground for observing deployments, routing, scaling, and recovery. Its dashboard shows live runtime and release metadata, request latency, health probes, and optional workload experiments.

The application starts from `deploylab.py` at the repository root. The dashboard template lives in `templates/`, and its CSS and JavaScript live in `static/`.

## Run locally

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
env PORT=3000 .venv/bin/python -m deploylab
```

Open `http://localhost:3000/`. CPU and test-log experiments are disabled by default.

## Runtime configuration

Set `EC2_INSTANCE_ID` to the actual EC2 instance ID when the deployment supplies it explicitly. DeployLab trims surrounding spaces and tabs and accepts `i-` followed by 8 or 17 lowercase hexadecimal digits. A valid value overrides IMDSv2 for instance identity. Missing or invalid values leave the usual IMDSv2, pod name, and hostname fallbacks in place. Readiness is independent of instance identity.

## Run in Docker

```sh
docker build -t deploylab:local .
docker run --rm -p 127.0.0.1:3000:80 deploylab:local
```

The production image runs as a non-root user on container port `80` by default. Set `PORT=3000` for the GitOps listener.

## API

| Endpoint | Purpose |
| --- | --- |
| `/` | Dashboard for browsers and readiness response for health-check clients |
| `/healthz` | Liveness |
| `/readyz` | Readiness |
| `/api/runtime` | Runtime metadata and responding instance identity |
| `/version` | Build and release metadata |
| `/metrics` | Prometheus metrics |

See the [project specification](PROJECT_SPEC.md), [image release guide](docs/RELEASE.md), and [verification status](docs/STATUS.md).
