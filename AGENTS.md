# DeployLab repository instructions

- Read [PROJECT_SPEC.md](PROJECT_SPEC.md) for the application and platform contracts and [docs/STATUS.md](docs/STATUS.md) for the current milestone and open decisions.
- Keep DeployLab stateless. Use Flask, Gunicorn, HTML, CSS, and vanilla JavaScript. Keep runtime dependencies minimal and use pytest for verification.
- Preserve AWS compatibility with container port 80 and `GET /` returning HTTP 200 when ready. Support a `PORT` override and keep `/healthz`, `/readyz`, `/version`, and `/metrics` compatible with the documented interfaces.
- Report observed or explicitly supplied runtime values. Use bounded, optional IMDSv2 discovery and omit unavailable values or return `null`. Expose only allowlisted fields. Keep credentials, tokens, raw headers, request bodies, and arbitrary environment values out of responses, logs, and metrics.
- Keep CPU and test-log experiments disabled by default. Require authentication and enforce hard per-container concurrency, rate, duration, and input limits before delegating work.
- Run production as non-root and verify graceful SIGTERM handling. Keep probe responses independent of optional metadata, scrapers, and experiment execution.
- Treat sibling repositories as read-only during DeployLab work. Require separate authorization for infrastructure changes or deployments. Preserve the existing Kubernetes demo and its promotion path until a separate integration is approved.
- Milestone 0 is documentation only. Application changes, dependency installation, commits or pushes, image publication, and infrastructure provisioning are outside this milestone.
