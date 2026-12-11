import hashlib
import json
from types import SimpleNamespace

import pytest

from scripts import release_image as release


SHA = "a" * 40
VERSION = f"v0.0.0-sha.{SHA}"
BUILD_TIME = "2026-12-11T16:00:00Z"
IMAGE = "sha256:" + "b" * 64
GHCR = "ghcr.io/swapnajxd/deploylab"
ECR = "123456789012.dkr.ecr.ap-south-1.amazonaws.com/deploylab"


def test_release_metadata_and_aws_handoff():
    evidence = release.metadata(SHA, VERSION, BUILD_TIME)
    assert evidence["image_tag"] == f"sha-{SHA}"
    evidence["image_digest"] = f"{ECR}@{IMAGE}"
    assert release.aws_handoff(evidence) == {"source_commit": SHA, "image_digest": f"{ECR}@{IMAGE}"}
    for invalid in (f"{GHCR}@{IMAGE}", f"{ECR}:sha-{SHA}"):
        with pytest.raises(ValueError, match="ECR digest"):
            release.aws_handoff({**evidence, "image_digest": invalid})
    with pytest.raises(ValueError, match="protected-build version"):
        release.metadata(SHA, "0.0.0-local.dirty", BUILD_TIME)


def test_registry_specific_digests_and_idempotent_retry(monkeypatch):
    digests = {GHCR: "sha256:" + "c" * 64, ECR: "sha256:" + "d" * 64}
    remote = {}

    def docker(action, *args):
        if action == "tag":
            assert args[0] == IMAGE
        elif action == "push":
            reference, = args
            assert reference not in remote
            remote[reference] = digests[reference.rsplit(":", 1)[0]]
            return f"digest: {remote[reference]} size: 333"
        else:
            assert args[-1] in {f"{repo}@{digest}" for repo, digest in digests.items()}
            return f'{{"config": {{"digest": "{IMAGE}"}}}}'

    monkeypatch.setattr(release, "docker", docker)
    monkeypatch.setattr(release, "resolve", remote.get)
    for repo in (GHCR, ECR, GHCR):
        assert release.publish(repo, (f"sha-{SHA}", VERSION), IMAGE) == f"{repo}@{digests[repo]}"


def test_existing_tag_with_wrong_image_is_never_overwritten(monkeypatch):
    monkeypatch.setattr(release, "resolve", lambda ref: IMAGE)

    def docker(action, *args):
        assert action == "buildx"
        return '{"config": {"digest": "wrong"}}'

    monkeypatch.setattr(release, "docker", docker)
    with pytest.raises(ValueError, match="validated image configuration"):
        release.publish(GHCR, (f"sha-{SHA}", VERSION), IMAGE)


def test_registry_auth_failure_does_not_look_like_a_missing_tag(monkeypatch):
    def mock_error(message):
        monkeypatch.setattr(release.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stderr=message))

    mock_error(f"ERROR: {GHCR}:missing: not found")
    assert release.resolve(f"{GHCR}:missing") is None
    mock_error("ERROR: authentication denied")
    with pytest.raises(RuntimeError, match="denied"):
        release.resolve(f"{GHCR}:missing")


def test_protected_push_and_archive_required(tmp_path, monkeypatch):
    for key, value in {
        "GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/main",
        "GITHUB_REF_PROTECTED": "false", "GITHUB_SHA": SHA, "RELEASE_VERSION": VERSION,
        "BUILD_TIME": BUILD_TIME, "IMAGE_ID": IMAGE, "ARCHIVE_SHA": hashlib.sha256(b"approved").hexdigest(),
    }.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(ValueError, match="protected main push"):
        release.main("ghcr", GHCR, tmp_path)
    monkeypatch.setenv("GITHUB_REF_PROTECTED", "true")
    (tmp_path / "image.tar").write_bytes(b"replaced")
    with pytest.raises(ValueError, match="checksum"):
        release.main("ghcr", GHCR, tmp_path)


def test_ecr_requires_dispatch_and_the_validated_run_commit(tmp_path, monkeypatch):
    for key, value in {
        "GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/main",
        "GITHUB_REF_PROTECTED": "true", "SOURCE_COMMIT": SHA, "GITHUB_SHA": "e" * 40,
    }.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(ValueError, match="workflow_dispatch"):
        release.main("ecr", ECR, tmp_path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    with pytest.raises(ValueError, match="protected main push"):
        release.main("ghcr", GHCR, tmp_path)
    manifest = tmp_path / "validated.json"
    manifest.write_text(json.dumps({"source_commit": "e" * 40}))
    with pytest.raises(ValueError, match="validated workflow run"):
        release.main("ecr", ECR, tmp_path)
    manifest.write_text(json.dumps({"source_commit": SHA, "version": VERSION, "build_time": BUILD_TIME,
                                    "image_id": IMAGE, "archive_sha256": hashlib.sha256(b"approved").hexdigest()}))
    (tmp_path / "image.tar").write_bytes(b"replaced")
    with pytest.raises(ValueError, match="checksum"):
        release.main("ecr", ECR, tmp_path)
