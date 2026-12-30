"""Simulate Hub publication without credentials, network or remote edits."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from build_parquet import sha256
from publish import HUB, publish


@patch("publish.print", new=lambda *args, **kwargs: None)
class PublisherTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.stage = Path(tmp.name)
        env = patch.dict(os.environ, {"HF_TOKEN": "mock"})
        env.start()
        self.addCleanup(env.stop)
        hub = patch("publish.HfApi")
        self.api = hub.start().return_value
        self.addCleanup(hub.stop)
        self.api.dataset_info.return_value.sha = "initial"
        self.api.list_repo_refs.return_value.tags = [
            SimpleNamespace(name="v0.5.0-hf.1", target_commit="initial")
        ]
        self.manifest = self.stage / "current.json"
        self.manifest.write_text(
            json.dumps({"version": "0.5.0", "dataset_tag": "v0.5.0-hf.1", "tables": {}})
        )
        self.api.hf_hub_download.return_value = str(self.manifest)
        self.plan([])

    def plan(self, versions):
        (self.stage / "plan.json").write_text(
            json.dumps({"parent": "initial", "versions": versions})
        )

    def test_no_new_release_preserves_dataset_revision_tag(self):
        publish(self.stage)
        self.api.auth_check.assert_called_once_with(HUB, repo_type="dataset", write=True)
        self.api.create_tag.assert_not_called()
        self.api.create_commit.assert_not_called()

    def test_concurrent_change_aborts(self):
        self.api.dataset_info.return_value.sha = "changed"
        with self.assertRaisesRegex(ValueError, "changed"):
            publish(self.stage)
        self.api.create_commit.assert_not_called()

    def test_publish_uses_expected_parent_and_verifies_before_tag(self):
        self.plan(["0.5.1"])
        out = self.stage / "0.5.1"
        (out / "data").mkdir(parents=True)
        table = out / "data/cuc.parquet"
        table.write_bytes(b"fixture")
        (out / "README.md").write_text("fixture")
        (out / "manifest.json").write_text(
            json.dumps(
                {
                    "version": "0.5.1",
                    "dataset_tag": "v0.5.1",
                    "revision": "source",
                    "tables": {"default": {"path": "data/cuc.parquet", "sha256": sha256(table)}},
                }
            )
        )
        self.api.create_commit.return_value.oid = "published"
        remote = SimpleNamespace(
            rfilename="data/cuc.parquet", lfs=SimpleNamespace(sha256=sha256(table))
        )
        self.api.dataset_info.side_effect = [
            SimpleNamespace(sha="initial"),
            SimpleNamespace(siblings=[]),
            SimpleNamespace(siblings=[remote]),
            SimpleNamespace(sha="published"),
        ]
        publish(self.stage)
        self.assertEqual(self.api.create_commit.call_args.kwargs["parent_commit"], "initial")
        self.api.create_tag.assert_called_once_with(
            HUB, repo_type="dataset", tag="v0.5.1", revision="published"
        )
