"""Export a released CUC Text-Fabric directory as linked Hugging Face tables."""

import argparse
from collections import defaultdict
from html import escape, unescape
import hashlib
import json
from pathlib import Path
import re

import pyarrow as pa
import pyarrow.parquet as pq
from tf.fabric import Fabric
import yaml

ROOT = Path(__file__).resolve().parent
CONFIG = dict(
    line="default",
    tablet="tablets",
    column="columns",
    word="words",
    sign="signs",
    analysis="analyses",
    comment="comments",
    lex="lexemes",
    boundary="boundaries",
    stroke="strokes",
    alias="aliases",
)
LEGACY = (
    "row_id",
    "tablet",
    "column",
    "line",
    "ref",
    "text",
    "ugaritic_text",
    "text_html",
    "ugaritic_text_html",
)
FORMATS = {
    "text_original": "text-orig-full",
    "ugaritic_original": "text-orig-unicode",
    "lexemes": "lex-default",
    "glosses": "lex-gloss",
    **{
        f"cuc_in_{key}_notation": f"text-trans-{key}"
        for key in ("ktu", "udb", "eupt", "dulat", "pardee")
    },
}


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def render(api, slots, unicode=False):
    """Keep the original bracket convention, including spaces in lacunae."""
    F, L = api.F, api.L
    letter, after, trailer = (
        (F.usign, F.uafter, F.utrailer) if unicode else (F.sign, F.after, F.trailer)
    )
    plain, html = [], []
    restored = False

    def add(text, emen=None, uncertain=False):
        nonlocal restored
        if not text:
            return
        if restored != (emen == "restored"):
            restored = not restored
            bracket = "[" if restored else "]"
            plain.append(bracket)
            html.append(f'<span class="bracket">{bracket}</span>')
        plain.append(text)
        classes = ["uncertain"] if uncertain else []
        if emen in {"excised", "missing", "redundant", "remark"}:
            classes.append(emen)
        value = escape(text)
        if classes:
            value = f'<span class="{" ".join(classes)}">{value}</span>'
        html.append(value)

    for slot in slots:
        if F.synthetic.v(slot) == "True":
            continue
        add(letter.v(slot), F.emen.v(slot), F.cert.v(slot) == "False")
        tail = after.v(slot)
        if tail:
            words = L.u(slot, "word")
            emen = None
            if words and tail == trailer.v(words[0]):
                emen = F.trailer_emen.v(words[0])
            add(tail, emen)
    if restored:
        plain.append("]")
        html.append('<span class="bracket">]</span>')
    text, markup = "".join(plain), "".join(html)
    if unescape(re.sub("<[^>]+>", "", markup)) != text:
        raise ValueError("HTML and plain text disagree")
    return text, markup


def natural(s):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", s)]


def export(api, source, out, version, revision):
    F, E, L, T = api.F, api.E, api.L, api.T
    kinds = set(F.otype.all)
    if kinds != CONFIG.keys() or F.otype.slotType != "sign":
        raise ValueError(f"Review changed TF schema: {kinds ^ CONFIG.keys()}")
    fields = defaultdict(dict)
    meta = {}
    covered = set()
    for path in sorted(source.glob("*.tf")):
        if not path.is_file():
            continue
        name = path.stem
        f = api.TF.features[name]
        if f.metaData.get("version") != version or f.metaData.get("dataset") != "cuc":
            raise ValueError(f"Unexpected corpus/version in {name}")
        meta[name] = dict(f.metaData, sha256=sha256(path))
        if name in {"otype", "oslots", "otext"}:
            continue
        if f.isEdge and f.edgeValues:
            raise ValueError(f"Valued edge requires schema review: {name}")
        for kind in {F.otype.v(n) for n in f.data}:
            fields[kind][name] = f
        if not f.data:
            raise ValueError(f"Empty feature needs a node type: {name}")

    tablets = sorted(F.otype.s("tablet"), key=lambda n: natural(F.tablet.v(n)))
    lines = [ln for tn in tablets for ln in L.d(tn, "line")]
    if len(lines) != len(set(lines)) or set(lines) != set(F.otype.s("line")):
        raise ValueError("Missing or repeated line nodes")
    refs, contexts = {}, {}
    for ln in lines:
        (tn,) = L.u(ln, "tablet")
        (cn,) = L.u(ln, "column")
        refs[ln] = " ".join(filter(None, (F.tablet.v(tn), F.column.v(cn), F.line_label.v(ln))))
        contexts[ln] = (tn, cn)
    if len(set(refs.values())) != len(lines):
        raise ValueError("Ambiguous line references")
    data = out / "data"
    data.mkdir(parents=True, exist_ok=True)
    stats, configs, info = {}, [], []
    for kind, config in CONFIG.items():
        nodes = (
            lines if kind == "line" else tablets if kind == "tablet" else sorted(F.otype.s(kind))
        )
        values = {"node_id": nodes, "otype": [kind] * len(nodes)}
        if kind != "sign":
            values["oslots"] = [list(E.oslots.s(n)) for n in nodes]
        for name, f in fields[kind].items():
            if f.isEdge:
                values[name] = [sorted(f.data.get(n, ())) for n in nodes]
            else:
                values[name] = [f.data.get(n) for n in nodes]
            covered.add(name)
        if kind in {"line", "word", "sign", "analysis", "comment", "stroke"}:
            addresses = []
            for n in nodes:
                parents = (n,) if kind == "line" else L.u(n, "line")
                addresses.append(parents[0] if len(parents) == 1 else None)
            values["line_id"] = addresses
            values["ref"] = [refs.get(n) for n in addresses]
            for i, key in enumerate(("tablet", "column")):
                ids = [contexts[n][i] if n else None for n in addresses]
                values[key + "_id"] = ids
                for field, f in fields[key].items():
                    if kind == "line" or field == key:
                        values[field] = [f.data.get(n) for n in ids]
        if kind == "column":
            values["tablet_id"] = [L.u(n, "tablet")[0] for n in nodes]
            values["tablet"] = [F.tablet.v(n) for n in values["tablet_id"]]
        if kind == "line":
            values["row_id"] = list(range(len(lines)))
            values["word_ids"] = [list(L.d(n, "word")) for n in lines]
            for key, fmt in FORMATS.items():
                values[key] = [T.text(n, fmt=fmt) for n in lines]
            for prefix in ("", "ugaritic_"):
                pairs = [render(api, slots, bool(prefix)) for slots in values["oslots"]]
                values[prefix + "text"], values[prefix + "text_html"] = zip(*pairs)
            values = {**{k: values[k] for k in LEGACY}, **values}
        elif kind == "word":
            values["analysis_ids"] = [list(E.analyses_word.t(n)) for n in nodes]
        elif kind == "analysis":
            values["comment_ids"] = [list(E.comments_on.t(n)) for n in nodes]
        table = pa.table(values)
        table.validate(full=True)
        for field in table.schema:
            if pa.types.is_null(field.type) or (
                pa.types.is_list(field.type) and pa.types.is_null(field.type.value_type)
            ):
                raise ValueError(f"Untyped column {kind}.{field.name}")
        filename = f"data/{'cuc' if kind == 'line' else config}.parquet"
        path = out / filename
        pq.write_table(table, path, compression="zstd", row_group_size=4096)
        stored = pq.read_table(path)
        if not stored.equals(table):
            raise ValueError(f"Parquet round-trip failed: {kind}")
        stats[config] = dict(
            rows=len(nodes),
            path=filename,
            sha256=sha256(path),
            fields=table.column_names,
            node_type=kind,
        )
        configs.append(dict(config_name=config, data_files=[dict(split="train", path=filename)]))
        features = []
        for field in table.schema:
            if pa.types.is_list(field.type):
                features.append(dict(name=field.name, list=str(field.type.value_type)))
            else:
                features.append(dict(name=field.name, dtype=str(field.type)))
        info.append(
            dict(
                config_name=config,
                features=features,
                splits=[dict(name="train", num_examples=len(nodes), num_bytes=stored.nbytes)],
                download_size=path.stat().st_size,
                dataset_size=stored.nbytes,
            )
        )
        print(config, len(nodes), len(values), flush=True)
        del stored, table, values
    if covered | {"otype", "oslots", "otext"} != meta.keys():
        raise ValueError("Not all TF features were exported")
    # The original Hub tag remains available with the first schema.
    dataset_tag = "v0.5.0-hf.1" if version == "0.5.0" else f"v{version}"
    manifest = dict(
        version=version, revision=revision, dataset_tag=dataset_tag, tables=stats, features=meta
    )
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    header = dict(
        language=["uga"],
        pretty_name="Copenhagen Ugaritic Corpus",
        license="cc-by-nc-4.0",
        size_categories=["100K<n<1M"],
        tags=["Ugaritic", "Semitic", "epigraphy", "cuneiform", "text-fabric"],
        configs=configs,
        dataset_info=info,
    )
    body = (
        (ROOT / "card.md")
        .read_text()
        .replace("$DATASET_TAG", dataset_tag)
        .replace("$VERSION", version)
        .replace("$REVISION", revision)
    )
    for config, entry in stats.items():
        body = body.replace("$" + config.upper(), f"{entry['rows']:,}")
    (out / "README.md").write_text(
        "---\n" + yaml.safe_dump(header, sort_keys=False) + "---\n\n" + body
    )
    return manifest


def build(source, out, version, revision):
    api = Fabric(locations=str(source.resolve()), silent="deep").loadAll(silent="deep")
    if not api:
        raise ValueError("Cannot load CUC")
    return export(api, source, out, version, revision)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    latest = (
        json.loads((ROOT / "manifest.json").read_text())
        if (ROOT / "manifest.json").exists()
        else {}
    )
    parser.add_argument("source", nargs="?", type=Path)
    parser.add_argument("--version", default=latest.get("version"))
    parser.add_argument("--revision", default=latest.get("revision"))
    parser.add_argument("--out", type=Path, default=ROOT)
    args = parser.parse_args()
    if not args.version or not args.revision:
        parser.error("Provide --version and --revision for the initial build")
    build(
        args.source or Path.home() / "text-fabric-data/github/DT-UCPH/cuc/tf" / args.version,
        args.out,
        args.version,
        args.revision,
    )
