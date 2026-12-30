"""Check the downloadable tables and their joins before uploading."""

import json
from pathlib import Path
import tempfile

import pyarrow.parquet as pq
import pyarrow.compute as pc
from datasets import load_dataset, get_dataset_config_names

from build_parquet import LEGACY, sha256


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate(root, previous=None):
    root = Path(root).resolve()
    release = json.loads((root / "manifest.json").read_text())
    tables = release["tables"]
    if previous:
        for name, old in previous["tables"].items():
            missing = set(old["fields"]) - set(tables[name]["fields"])
            require(not missing, f"{name} lost fields: {missing}")
    require(set(get_dataset_config_names(str(root))) == set(tables), "Incorrect card configs")
    ids = {}
    with tempfile.TemporaryDirectory() as cache:
        for name, spec in tables.items():
            path = root / spec["path"]
            require(sha256(path) == spec["sha256"], f"Checksum mismatch: {path}")
            ds = load_dataset(
                str(root), None if name == "default" else name, split="train", cache_dir=cache
            )
            require(ds.column_names == spec["fields"] and len(ds) == spec["rows"] > 0, name)
            ids[name] = set(ds.data.column("node_id").to_pylist())
            require(len(ids[name]) == len(ds), f"Duplicate node in {name}")
            if name == "default":
                require(tuple(ds.column_names[: len(LEGACY)]) == LEGACY, "Original columns changed")
                require(
                    list(ds.data.column("row_id").to_pylist()) == list(range(len(ds))),
                    "Broken line order",
                )
                require(
                    len(set(ds.data.column("ref").to_pylist())) == len(ds), "Duplicate line address"
                )
            del ds
    require(len(set.union(*ids.values())) == sum(map(len, ids.values())), "Duplicate TF IDs")
    links = {
        "word_ids": "words",
        "analysis_ids": "analyses",
        "analyses_word": "words",
        "comments_on": "analyses",
        "comment_ids": "comments",
        "lexeme": "lexemes",
        "boundary_next": "default",
        "boundary_prev": "default",
        "oslots": "signs",
        "tablet_id": "tablets",
        "column_id": "columns",
        "line_id": "default",
    }
    for name, spec in tables.items():
        cols = list(set(links) & set(spec["fields"]))
        data = pq.read_table(root / spec["path"], columns=cols)
        for key in cols:
            values = data[key]
            if key not in {"tablet_id", "column_id", "line_id"}:
                values = pc.list_flatten(values)
            missing = set(pc.unique(values).to_pylist()) - ids[links[key]] - {None}
            require(not missing, f"Dangling {name}.{key}: {len(missing)}")
    if release["version"] == "0.5.0":
        expected = dict(
            default=20252,
            tablets=1284,
            words=61880,
            signs=298016,
            analyses=39174,
            comments=24339,
            lexemes=3787,
            strokes=8,
            aliases=38,
            columns=1451,
            boundaries=3975,
        )
        require({k: len(v) for k, v in ids.items()} == expected, "Unexpected v0.5.0 counts")
        require(len(release["features"]) == 123, "Missing TF feature")
        lines = pq.read_table(root / "data/cuc.parquet")
        refs = {r: i for i, r in enumerate(lines["ref"].to_pylist())}

        def value(ref, field):
            return lines[field][refs[ref]].as_py()

        require(
            value("KTU 1.1 III 19", "cuc_in_ktu_notation").strip()
            == "l rḥq . ilm . ḥkp[t . l rḥq . ilnym]",
            "KTU format",
        )
        require(
            value("KTU 1.1 III 19", "glosses").strip()
            == "to distant god Memphis to distant divine one",
            "Gloss",
        )
        require(value("KTU 9.446 I 1′", "prime") == 1, "Prime lost")
        require(value("KTU 1.81 I 1", "text") == "l . x[" + " " * 22 + "]", "Gap width")
        require(
            value("KTU 4.149 I 14", "cuc_in_ktu_notation").strip() == "ḫmš yn . b d",
            "Corrected reading",
        )
        require(value("KTU 1.17 VI 52", "erratum_text").startswith("[xxx(x)"), "Erratum")
        word_data = pq.read_table(root / "data/words.parquet", columns=["tablet", "analysis_ids"])
        analysed = [r["tablet"] for r in word_data.to_pylist() if r["analysis_ids"]]
        require(len(analysed) == 35016 and len(set(analysed)) == 511, "Analysis coverage")
    print(f"Verified {len(tables)} tables, {sum(map(len, ids.values()))} nodes and all links.")


if __name__ == "__main__":
    validate(Path(__file__).parent)
