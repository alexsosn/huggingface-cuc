# CUC → Hugging Face

[Run the publisher](https://github.com/alexsosn/huggingface-cuc/actions/workflows/publish.yml)
· [Upstream releases](https://github.com/DT-UCPH/cuc/releases)
· [Dataset](https://huggingface.co/datasets/AlexWalhai/CUC)

GitHub Actions checks daily at 07:15 UTC. The workflow runs on main only.
It processes stable numeric vX.Y.Z releases in order, skipping drafts,
prereleases and versions already published. A failed job can be retried.

Under **Run workflow**, choose one of two modes.

* **rehearse** rebuilds the currently published version and checks its source,
  schema, counts and links. It has no Hugging Face write credential.
* **publish** checks for new releases and converts each tagged TF directory.
  Only the final step receives the repository secret HF_TOKEN. Use a fine-grained
  token with write access to AlexWalhai/CUC only. The step checks write permission
  even when no new releases exist.

The job checks output hashes, commits all tables, card and manifest together,
verifies the server's checksums and tags the result. It refuses to overwrite a
concurrent edit or move a tag. A retry can complete a missing tag. If a release
removes fields or changes the node model, review the converter before retrying.
The upstream GitHub repository requires no changes.

Edit the converter, tests and card template here. Keep the public build tools
on the Hub in sync when changing conversion logic. The daily job updates the
dataset, not the public tooling. Regenerate requirements.txt with the command
in its header when updating dependencies. Use Python 3.13 for local tests.

```sh
python -m unittest -v test_release test_publish
python publish.py rehearse /tmp/cuc-new-empty-path
```

The staging path must not exist. Rehearsals never create a publication plan.
