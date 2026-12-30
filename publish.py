"""Publish stable CUC releases, in order, from their immutable Git commits."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import Request, urlopen

from huggingface_hub import HfApi, CommitOperationAdd

from build_parquet import build, sha256
from validate import require, validate

SOURCE = "https://github.com/DT-UCPH/cuc.git"
HUB = "AlexWalhai/CUC"


def number(version):
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version), "Invalid release version")
    return tuple(map(int, version.split(".")))


def candidates(releases, current):
    versions = {
        r["tag_name"][1:]
        for r in releases
        if not r["draft"]
        and not r["prerelease"]
        and re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", r["tag_name"])
    }
    return sorted(
        (
            v
            for v in versions
            if number(v) >= (0, 5, 0) and (not current or number(v) > number(current))
        ),
        key=number,
    )


def git(*args, cwd=None):
    return subprocess.check_output(["git", *args], cwd=cwd, text=True, timeout=600).strip()


def fetch(version, root):
    number(version)
    tag = "refs/tags/v" + version
    git("init", "-q", str(root))
    git("remote", "add", "origin", SOURCE, cwd=root)
    git("config", "remote.origin.promisor", "true", cwd=root)
    git("config", "remote.origin.partialclonefilter", "blob:none", cwd=root)
    git("sparse-checkout", "set", "--no-cone", f"/tf/{version}/", cwd=root)
    git("fetch", "--quiet", "--depth=1", "--filter=blob:none", "--no-tags", "origin", tag, cwd=root)
    revision = git("rev-parse", "FETCH_HEAD^{commit}", cwd=root)
    git("checkout", "--quiet", "--detach", revision, cwd=root)
    path = root / "tf" / version
    require(
        path.is_dir() and not path.is_symlink() and not path.parent.is_symlink(),
        "Missing TF directory",
    )
    require(
        all(p.is_file() and not p.is_symlink() and p.suffix == ".tf" for p in path.iterdir()),
        "Unexpected files in TF directory",
    )
    return path, revision


def verify_commit(api, commit, manifest):
    info = api.dataset_info(HUB, revision=commit, files_metadata=True)
    by_name = {s.rfilename: s for s in info.siblings}
    for table in manifest["tables"].values():
        file = by_name[table["path"]]
        require(file.lfs and file.lfs.sha256 == table["sha256"], f"Hub mismatch: {file.rfilename}")


def tag_commit(api, commit, tag):
    tags = {t.name: t.target_commit for t in api.list_repo_refs(HUB, repo_type="dataset").tags}
    if tag not in tags:
        api.create_tag(HUB, repo_type="dataset", tag=tag, revision=commit)
    require(api.dataset_info(HUB, revision=tag).sha == commit, f"Tag conflict: {tag}")


def releases():
    url = "https://api.github.com/repos/DT-UCPH/cuc/releases?per_page=100"
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + token
    result = []
    page = 1
    while True:
        request = Request(f"{url}&page={page}", headers=headers)
        with urlopen(request, timeout=60) as response:
            batch = json.load(response)
        result.extend(batch)
        if len(batch) < 100:
            return result
        page += 1


def read_manifest(api, revision):
    path = api.hf_hub_download(HUB, "manifest.json", repo_type="dataset", revision=revision)
    return json.loads(Path(path).read_text())


def prepare(stage, rehearse=False):
    """Build without any Hub credential. Only record a plan after validation succeeds."""
    stage.mkdir(parents=True, exist_ok=False)
    api = HfApi(token=False)
    parent = api.dataset_info(HUB).sha
    previous = read_manifest(api, parent)
    current = previous["version"]
    updates = candidates(releases(), current)
    print(f"Hub version: {current}. New stable releases: {updates}", flush=True)
    if rehearse:
        verify_commit(api, parent, previous)
        versions = [current]
    else:
        versions = updates
    for version in versions:
        with tempfile.TemporaryDirectory(prefix="cuc-release-") as tmp:
            source, revision = fetch(version, Path(tmp) / "source")
            if rehearse:
                require(revision == previous["revision"], "Upstream release tag moved")
            out = stage / version
            manifest = build(source, out, version, revision)
            validate(out, previous)
            if rehearse:
                require(manifest["features"] == previous["features"], "Source features changed")
                for name, spec in previous["tables"].items():
                    rebuilt = manifest["tables"][name]
                    require(
                        rebuilt["rows"] == spec["rows"] and rebuilt["fields"] == spec["fields"],
                        f"Published schema or count differs: {name}",
                    )
                print(f"Rebuilt and verified CUC {version} from {revision}. No write requested.")
                return
            previous = manifest
    (stage / "plan.json").write_text(json.dumps({"parent": parent, "versions": versions}))


def publish(stage):
    """Upload only the validated tables. A concurrent change to main aborts the job."""
    token = os.environ.get("HF_TOKEN")
    require(bool(token), "Set the HF_TOKEN Actions secret for AlexWalhai/CUC")
    api = HfApi(token=token)
    api.auth_check(HUB, repo_type="dataset", write=True)
    plan = json.loads((stage / "plan.json").read_text())
    parent = plan["parent"]
    require(api.dataset_info(HUB).sha == parent, "Dataset changed during build. Retry.")
    previous = read_manifest(api, parent)
    verify_commit(api, parent, previous)
    previous_tag = previous.get("dataset_tag", "v" + previous["version"])
    tags = {t.name: t.target_commit for t in api.list_repo_refs(HUB, repo_type="dataset").tags}
    if previous_tag not in tags:
        tag_commit(api, parent, previous_tag)
    else:
        tagged = read_manifest(api, tags[previous_tag])
        require(tagged == previous, f"Conflict between {previous_tag} and the current data")
    print(f"Write access and published checksums verified for {HUB}.")
    for version in plan["versions"]:
        require(number(version) > number(previous["version"]), "Version must increase")
        out = stage / version
        manifest = json.loads((out / "manifest.json").read_text())
        require(
            manifest["version"] == version and manifest["dataset_tag"] == "v" + version,
            "Invalid release identity",
        )
        require(manifest["dataset_tag"] not in tags, "Tag already exists")
        files = {"README.md": out / "README.md", "manifest.json": out / "manifest.json"}
        for table in manifest["tables"].values():
            name = table["path"]
            require(re.fullmatch(r"data/[a-z_]+\.parquet", name), "Invalid table path")
            require(sha256(out / name) == table["sha256"], f"Checksum mismatch: {name}")
            files[name] = out / name
        commit = api.create_commit(
            repo_id=HUB,
            repo_type="dataset",
            parent_commit=parent,
            commit_message=f"CUC v{version} from DT-UCPH/cuc@{manifest['revision']}",
            operations=[
                CommitOperationAdd(path_in_repo=name, path_or_fileobj=path)
                for name, path in files.items()
            ],
        )
        parent = commit.oid
        verify_commit(api, parent, manifest)
        tag_commit(api, parent, manifest["dataset_tag"])
        previous = manifest
        print(f"Published {HUB} v{version} at {parent}", flush=True)
    if not plan["versions"]:
        print("Up to date. No new dataset commit.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "rehearse", "publish"])
    parser.add_argument("stage", type=Path)
    args = parser.parse_args()
    if args.mode == "publish":
        publish(args.stage)
    else:
        prepare(args.stage, rehearse=args.mode == "rehearse")
