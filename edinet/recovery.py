"""公開対象の転送失敗分だけを Apply 間で引き継ぐ。"""

import hashlib
import io
import json
import os
import re
import subprocess
import zipfile
from datetime import datetime
from pathlib import Path


def stage(folder: Path, doc_id: str, raw: bytes, fetched_at: datetime, kind: str):
    if not zipfile.is_zipfile(io.BytesIO(raw)):
        raise ValueError("Not a ZIP archive")
    outgoing = folder / "outgoing"
    outgoing.mkdir()
    (outgoing / "original.zip").write_bytes(raw)
    (outgoing / "record.json").write_text(json.dumps({
        "doc_id": doc_id, "kind": kind, "fetched_at": fetched_at.isoformat(),
        "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
    }))
    with open(os.environ["GITHUB_ENV"], "a") as env:
        env.write("EDINET_ZIP_PENDING=1\n")


def unpack(archive: bytes, target: Path):
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        if sorted(bundle.namelist()) != ["original.zip", "record.json"]:
            raise ValueError("Unexpected recovery files")
        record = json.loads(bundle.read("record.json"))
        raw = bundle.read("original.zip")
    if not re.fullmatch(r"S[A-Z0-9]{7}", record["doc_id"]) or record["kind"] not in ("new", "supplement", "restore"):
        raise ValueError("Invalid EDINET record")
    datetime.fromisoformat(record["fetched_at"])
    if len(raw) != record["bytes"] or hashlib.sha256(raw).hexdigest() != record["sha256"]:
        raise ValueError("Recovery ZIP digest mismatch")
    target.mkdir()
    (target / "original.zip").write_bytes(raw)
    (target / "record.json").write_text(json.dumps(record))


def fetch(folder: Path):
    repo = os.environ["GITHUB_REPOSITORY"]
    repo_id = int(os.environ["GITHUB_REPOSITORY_ID"])

    def api(path, *args):
        return subprocess.check_output(["gh", "api", f"repos/{repo}/actions/{path}", *args])

    folder.mkdir()
    lines = api("artifacts?per_page=100", "--paginate", "--jq",
                '.artifacts[] | select(.expired == false and (.name | startswith("edinet-zip-v1-"))) | @json')
    for line in lines.splitlines():
        item = json.loads(line)
        source = item["workflow_run"]
        run = int(source["id"])
        if source["head_repository_id"] != repo_id or source["head_branch"] != "main":
            continue
        if not re.fullmatch(fr"edinet-zip-v1-{run}-[0-9]+", item["name"]):
            continue
        info = json.loads(api(f"runs/{run}"))
        if info["path"] != ".github/workflows/sync.yml" or info["event"] not in ("schedule", "push", "workflow_dispatch"):
            continue
        artifact = int(item["id"])
        data = api(f"artifacts/{artifact}/zip")
        if item["digest"] != "sha256:" + hashlib.sha256(data).hexdigest():
            raise ValueError(f"Invalid artifact digest: {artifact}")
        unpack(data, folder / str(artifact))


if __name__ == "__main__":
    fetch(Path(os.environ["RUNNER_TEMP"]) / "edinet-recovery")
