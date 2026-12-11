import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path


DIGEST = r"sha256:[0-9a-f]{64}"
COMMIT = r"[0-9a-f]{40}"
ECR = r"[0-9]{12}\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com/[a-z0-9][a-z0-9._/-]*"
GHCR = r"ghcr\.io/[a-z0-9][a-z0-9-]*/deploylab"
OCI = "org.opencontainers.image."


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def resolve(reference):
    result = subprocess.run(["docker", "buildx", "imagetools", "inspect", reference,
                             "--format", "{{.Manifest.Digest}}"], capture_output=True, text=True)
    if result.returncode:
        error = result.stderr.strip()
        if re.search(r"(?:manifest unknown|: (?:404 )?not found)$", error, re.IGNORECASE):
            return None
        raise RuntimeError(error)
    return validate(result.stdout.strip(), DIGEST, "registry digest")


def validate(value, pattern, field):
    if re.fullmatch(pattern, value) is None:
        raise ValueError(f"Invalid {field}")
    return value


def metadata(commit, version, build_time):
    validate(commit, COMMIT, "source commit")
    if version != f"v0.0.0-sha.{commit}":
        raise ValueError("Expected the protected-build version for this commit")
    validate(build_time, r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", "build time")
    return {"source_commit": commit, "version": version, "build_time": build_time, "image_tag": f"sha-{commit}"}


def verify_remote(repository, digest, image_id):
    manifest = json.loads(docker("buildx", "imagetools", "inspect", "--raw", f"{repository}@{digest}"))
    if manifest.get("config", {}).get("digest") != image_id:
        raise ValueError("Registry manifest does not reference the validated image configuration")


def publish(repository, tags, image_id):
    references = [f"{repository}:{tag}" for tag in tags]
    existing = {ref: resolve(ref) for ref in references}
    digests = {digest for digest in existing.values() if digest}
    if len(digests) > 1:
        raise ValueError("Existing release tags reference different digests")
    for digest in digests:
        verify_remote(repository, digest, image_id)
    for ref, digest in existing.items():
        if digest is None:
            docker("tag", image_id, ref)
            output = docker("push", ref)
            pushed = re.search(rf"digest: ({DIGEST})\b", output)
            digest = resolve(ref)
            if not pushed or pushed[1] != digest:
                raise ValueError("Registry tag did not resolve to the reported push digest")
            verify_remote(repository, digest, image_id)
            if digests and digest not in digests:
                raise ValueError("Registry returned different digests for this release's tags")
            digests.add(digest)
    return f"{repository}@{digests.pop()}"


def aws_handoff(evidence):
    return {
        "image_digest": validate(evidence["image_digest"], rf"{ECR}@{DIGEST}", "ECR digest reference"),
        "source_commit": validate(evidence["source_commit"], COMMIT, "source commit"),
    }


def main(kind, repository, directory):
    event = {"ghcr": "push", "ecr": "workflow_dispatch"}[kind]
    if not (os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("GITHUB_EVENT_NAME") == event
            and os.environ.get("GITHUB_REF") == "refs/heads/main" and os.environ.get("GITHUB_REF_PROTECTED") == "true"):
        raise ValueError(f"Publication requires a protected main {event} in GitHub Actions")
    validate(repository, {"ghcr": GHCR, "ecr": ECR}[kind], f"{kind} repository")
    directory = Path(directory)
    if kind == "ecr":
        artifact = json.loads((directory / "validated.json").read_text())
        if artifact["source_commit"] != os.environ["SOURCE_COMMIT"]:
            raise ValueError("Image archive source differs from the validated workflow run")
        evidence = metadata(artifact["source_commit"], artifact["version"], artifact["build_time"])
        image_id = artifact["image_id"]
        expected_checksum = artifact["archive_sha256"]
    else:
        evidence = metadata(os.environ["GITHUB_SHA"], os.environ["RELEASE_VERSION"], os.environ["BUILD_TIME"])
        image_id = os.environ["IMAGE_ID"]
        expected_checksum = os.environ["ARCHIVE_SHA"]
    validate(image_id, DIGEST, "image ID")
    with (directory / "image.tar").open("rb") as archive:
        checksum = hashlib.file_digest(archive, "sha256").hexdigest()
    if checksum != expected_checksum:
        raise ValueError("Image archive checksum differs from validation output")
    docker("load", "--input", str(directory / "image.tar"))
    labels = json.loads(docker("image", "inspect", "--format", "{{json .Config.Labels}}", image_id))
    expected = {"version": evidence["version"], "revision": evidence["source_commit"], "created": evidence["build_time"]}
    if any(labels.get(OCI + key) != value for key, value in expected.items()):
        raise ValueError("OCI labels differ from validated release metadata")
    evidence["image_digest"] = publish(repository, (evidence["image_tag"], evidence["version"]), image_id)
    evidence.update(image_id=image_id, archive_sha256=checksum)
    (directory / "release.json").write_text(json.dumps(evidence, indent=2) + "\n")
    if kind == "ecr":
        (directory / "aws-handoff.json").write_text(json.dumps(aws_handoff(evidence), indent=2) + "\n")
    print(evidence["image_digest"])


if __name__ == "__main__":
    main(*sys.argv[1:])
