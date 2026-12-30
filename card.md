# Copenhagen Ugaritic Corpus

[CUC v$VERSION](https://github.com/DT-UCPH/cuc/releases/tag/v$VERSION) contains **$TABLETS tablets, $DEFAULT lines and $WORDS words**.
Read a line in transliteration and Ugaritic cuneiform, compare editorial notations,
or follow the links from a word to its analyses, dictionary entries and scholarly notes.

**One CUC reading, five notations.** The five `cuc_in_…_notation` columns
apply the transcription conventions of KTU, UDB, EUPT, DULAT and Dennis Pardee
to the same CUC text. They provide no independent readings from those editions.
For the source of a tablet’s text, see `source_edition`.

## Read a line

Install `datasets` with `pip install -U datasets`. The default configuration keeps
the original line-based interface. Each configuration has one `train` split containing
all its records, with no predefined evaluation split.

```python
from datasets import load_dataset

lines = load_dataset("AlexWalhai/CUC", split="train", revision="$DATASET_TAG")
line = next(row for row in lines if row["ref"] == "KTU 1.1 III 19")
print(line["cuc_in_ktu_notation"])
print(line["cuc_in_dulat_notation"])
print(line["glosses"])
```

## Choose a table

| Configuration | Rows | Contents |
| --- | ---: | --- |
| `default` | $DEFAULT | One line per row, readings, surfaces, corrections and word IDs |
| `tablets` | $TABLETS | KTU and RIH identifiers, sources and language, including tablets without lines |
| `columns` | $COLUMNS | Columns and fragments |
| `signs` | $SIGNS | Letter forms, editorial features, spacing, dividers and invisible anchors |
| `words` | $WORDS | Transcription, language, preferred analysis and grammar |
| `analyses` | $ANALYSES | Alternative readings, morphology, reviewer, rank and links |
| `comments` | $COMMENTS | Notes, authors and references |
| `lexemes` | $LEXEMES | Lexicon entries, multilingual glosses and dictionary references |
| `aliases` | $ALIASES | Catalogue cross-references |
| `boundaries` | $BOUNDARIES | Rulings and breaks with links to adjacent lines |
| `strokes` | $STROKES | Marks within a line |

```python
words = load_dataset("AlexWalhai/CUC", "words", split="train", revision="$DATASET_TAG")
for word in words:
    if word["line_id"] == line["node_id"]:
        print(word["g_cons"], word["lex"], word["sp"], word["gloss"])
```

### How to join the tables

Within a release, `node_id` is the Text-Fabric node number and `otype` is its type.
For example, match a line's `word_ids` to `words.node_id`, then follow
`words.analysis_ids` to `analyses.node_id`. The links `analyses_word`, `lexeme`
and `comments_on` are lists of node IDs, including when there is just one target.
An analysis can cover several words. The field `analysis_id` is a separate source
identifier. `oslots` lists the sign IDs covered by a node. A sign is its own slot.
Structural anchors have `synthetic="True"` and do not print.
Use `ref` and the reading for comparison across releases. Node numbers and
zero-based line indices (`row_id`) can change.

### Line fields and editorial conventions

- `tablet` and `column` identify the tablet and column or fragment. `line`
  is a nullable integer. `ref` uses the full `line_label`, including primes
  and letters. `source_edition`, `ktu`, `rih` and `tablet@rih` preserve the source identifiers.
- `text` and `ugaritic_text` use square brackets for restorations. Their
  `text_html` and `ugaritic_text_html` counterparts escape the text and mark
  brackets, uncertainty and emendations with span classes. Render with
  `white-space: pre-wrap` to keep lacuna widths. Spacing and dividers come from
  each sign's `after` and `uafter` values, including inside words.
- `text_original` and `ugaritic_original` use the native Text-Fabric formats.
  The columns `cuc_in_ktu_notation`, `cuc_in_udb_notation`, `cuc_in_eupt_notation`,
  `cuc_in_dulat_notation` and `cuc_in_pardee_notation` vary the way that reading
  is printed. For example, in KTU 1.1 III 19 the same word appears as `ilm`
  in KTU notation and `ỉlm` in DULAT notation. See `erratum`, `erratum_text`
  and `erratum_note` for later corrections.
- `lexemes` and `glosses` are Text-Fabric display strings with transcription
  fallbacks. For structured data use the word and analysis tables. Coverage
  varies by tablet. Most analyses were compiled with AI from the scholarly
  literature and await specialist review. Consult `reviewer` and the cited works.
- Null means no source value or no unique enclosing line. Empty strings and
  text-valued flags are retained as recorded in Text-Fabric.

## Migrating from the original Hub tag v0.5.0

Starting with `v0.5.0-hf.1`, replace `text_<style>` with `cuc_in_<style>_notation`
for the five styles above. Only the column names changed. The original
`v0.5.0` tag remains available for scripts that use the old names.

## Source and reproducibility

[Source files at the exact commit](https://github.com/DT-UCPH/cuc/tree/$REVISION/tf/$VERSION)
· [Feature descriptions, source metadata and checksums](https://huggingface.co/datasets/AlexWalhai/CUC/blob/main/manifest.json)
· [Build and publication guide](https://huggingface.co/datasets/AlexWalhai/CUC/blob/main/BUILD.md)

Please cite the [Copenhagen Ugaritic Corpus](https://doi.org/10.5281/zenodo.10695308)
and the release used. CUC is distributed under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/).
The corrections in `erratum_text` and `erratum_note`, mostly from Clemens Steinberger,
*Verbesserungen zu KTU³*, are under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
Consult `erratum` for attribution. The [ORACC Ugarit](https://oracc.museum.upenn.edu/aemw/ugarit/)
source texts are CC0. This conversion reorganizes the source into Parquet tables
and adds rendered text, HTML, and links between records.
