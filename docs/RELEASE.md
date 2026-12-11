# Image publication

The application workflow validates pull requests to `main` with read-only repository access. A successful push run on protected `main` publishes to GHCR. ECR uses a separate manual workflow with environment approval and OIDC. Both workflows end at the registry and release evidence artifacts. Platform operators own deployments.

## GitHub setup

1. Under **Settings → Rules → Rulesets** (or **Branches**), protect `main` with pull request review and require the workflow’s `validate` job. Choose the check after the first PR run makes it available, before merging. Under **Settings → Actions → General**, permit the pinned actions from `actions` and `aws-actions`, keep the default token read-only, and keep pull request approval by Actions disabled.
2. Allow creation of the `deploylab` container package under the repository owner. For an existing package, use **Packages → deploylab → Package settings → Manage Actions access** to add this repository with **Write** access. The workflow uses an ephemeral `GITHUB_TOKEN` with `packages: write` only in the GHCR job. Configure package visibility and consumer pull access separately. [GitHub package access settings](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility)
3. For ECR, create the GitHub environment `ecr-publication` with required reviewers, prevent self-review, restrict deployment branches to `main`, and disable protection-rule bypass where supported. Check that the repository plan supports required reviewers for its visibility. Keep ECR opt-in disabled until the environment and AWS trust are verified.

| Location | GitHub variable | Value |
| --- | --- | --- |
| Repository | `ENABLE_ECR_PUBLICATION` | Set to `true` to permit explicit ECR dispatches from protected `main`. Leave unset to keep ECR disabled. |
| `ecr-publication` | `AWS_ACCOUNT_ID` | The target 12-digit AWS account ID. |
| `ecr-publication` | `AWS_REGION` | The AWS region for the platform’s private application image. |
| `ecr-publication` | `ECR_REPOSITORY` | The private repository name, without registry, tag, or digest. |
| `ecr-publication` | `ECR_PUBLISH_ROLE_ARN` | The dedicated publisher role ARN in the target account. |

## AWS prerequisites

- Create or select the private ECR repository with immutable tags and retention that keeps rollback images. The application publisher needs its own role. The infrastructure platform’s runtime pull role and Ansible artifact publisher remain separately scoped.
- Configure the account’s GitHub OIDC identity provider `token.actions.githubusercontent.com`. The publisher trust permits only `sts:AssumeRoleWithWebIdentity` from that provider with audience `sts.amazonaws.com` and exact subject `repo:SwapnajXD/DeployLab:environment:ecr-publication`. If the repository is moved, update the subject to its canonical owner/name. The environment’s `main` restriction is required because the branch is absent from an environment-based subject. [GitHub OIDC guidance for AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)
- Allow `ecr:GetAuthorizationToken` on `*`. On the single repository ARN allow `ecr:BatchCheckLayerAvailability`, `ecr:BatchGetImage`, `ecr:InitiateLayerUpload`, `ecr:UploadLayerPart`, `ecr:CompleteLayerUpload`, and `ecr:PutImage`. The role uses a 15-minute OIDC session. [AWS ECR push permissions](https://docs.aws.amazon.com/AmazonECR/latest/userguide/image-push-iam.html)

## Evidence and handoff

- Each validation run builds one `linux/amd64` image from the checked-out commit archive. It smoke-tests that image on ports 80 and 3000 and scans its saved archive with digest-pinned Trivy. Fixable `HIGH` or `CRITICAL` findings block publication. The SPDX SBOM and JSON scan report are uploaded even when findings fail the gate. The ECR dispatch selects an unexpired artifact from a successful `main` push run of the validation workflow in this repository.
- Each publisher verifies the saved archive checksum, image ID, and OCI labels before pushing. Both tag the image `sha-<40-character commit>` and `v0.0.0-sha.<40-character commit>`. The latter is the current commit-derived release version. Existing tags must resolve to the same validated image to be reused. Use the verified registry-qualified digest for deployment and rollback. Record separate digests for GHCR and ECR.
- `ghcr-release-*` contains `release.json`, including the GHCR digest and full commit tag for a reviewed GitOps handoff. `ecr-release-*` contains a separate `release.json` and `aws-handoff.json` with the exact `image_digest` and `source_commit` values for the AWS platform’s `ansible-artifact.yml` inputs. The operator supplies that workflow’s independent artifact `version`. It adds its own Ansible commit, artifact key and checksum, and schema version to create the manifest.
- If a publication job fails or approval is pending, reuse that run’s validated artifact within its 14-day retention window. Rerun failed publication jobs rather than rebuilding the image for the same commit. A fresh rebuild has a different creation timestamp and can conflict with existing immutable tags. Workstation images marked `0.0.0-local.dirty` cannot pass the publication guard.

### Portfolio evidence · 2026-12-11

| Stage | Observed result |
| --- | --- |
| Initial Bookworm image `00d06350e8d6` | Trivy 0.74.0 generated SPDX 2.3 and exited `1` with 13 fixable `HIGH` package findings across `CVE-2026-53613` (util-linux), `CVE-2025-6020` (PAM), and `CVE-2025-47273` (vendored setuptools). |
| Remediation | Pinned Python 3.14.11 slim Trixie at `sha256:4f5e968fa5626f4e8cd05b669f930d985d25643c98017d71e4a013f42c5debe0`. Verified that it ships patched `util-linux` and `libpam0g`. Removed pip and its vendored packages from the runtime after installing and checking dependencies. |
| Rebuilt image `ebfe595885e8` | One local build passed smoke checks on ports 80 and 3000, generated SPDX 2.3, and passed the same gate with zero fixable `HIGH` or `CRITICAL` findings. Hosted and registry verification are pending. |

## First push and GitHub verification

From the local repository, publish a review branch and open a pull request to `main`.

```sh
git push --dry-run origin HEAD:refs/heads/release/deploylab
git push origin HEAD:refs/heads/release/deploylab
```

1. In the PR’s **Checks** tab, open **Validate and publish image**. Confirm `validate` passes, `publish-ghcr` is skipped, and `security-evidence-*` contains the SPDX and Trivy reports. Merge through the protected `main` rules when approved.
2. Under **Actions → Validate and publish image**, open the successful `main` push run. Confirm `validate` passed before `publish-ghcr`, then check `ghcr-release-*` and the package page for the full `sha-<commit>` tag and matching digest. Record the validation run ID from its URL.
3. When ECR publication is authorized, open **Actions → Publish validated image to ECR → Run workflow**, choose `main`, and enter that run ID. Confirm the job waits for **Review deployments** and an independent reviewer approves `ecr-publication`. Verify the OIDC step and `ecr-release-*` artifact, then compare its `image_digest` with ECR. [GitHub manual workflow runs](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)
