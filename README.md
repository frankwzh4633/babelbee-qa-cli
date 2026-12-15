# BabelBee QA CLI

A standalone command-line tool for checking an existing translation using your own model account. It generates HTML and Excel reports with findings and evidence. Bilingual review also reports terminology coverage.

## Quick start

Use Python 3.10–3.14. Create and activate a virtual environment on macOS or Linux.

```sh
python -m venv .venv
. .venv/bin/activate
```

On Windows PowerShell, run `python -m venv .venv` and then `.\.venv\Scripts\Activate.ps1`.

### Install v0.3.1 from this checkout (unreleased)

Run `python -m pip install --upgrade .` in this directory, then check the version
with `python -m pip show babelbee-qa`. Keep your existing model configuration.
See [table examples and instructions in five languages](#bilingual-tables-in-v031).

### Install the published v0.3.0 release

Run this in your virtual environment. The same command works for a new install and an upgrade.

```sh
python -m pip install --upgrade https://github.com/frankwzh4633/babelbee-qa-cli/releases/download/v0.3.0/babelbee_qa-0.3.0-py3-none-any.whl
python -m pip show babelbee-qa
babelbee-qa --help
```

The [v0.3.0 release](https://github.com/frankwzh4633/babelbee-qa-cli/releases/tag/v0.3.0)
includes the wheel, source archive and SHA-256 checksums. For a source install,
extract the archive and run `python -m pip install --upgrade .` in its root directory.
The source archive includes the [examples](examples).

Keep your existing `BABELBEE_QA_BASE_URL`, `BABELBEE_QA_MODEL` and
`BABELBEE_QA_API_KEY` settings.

### Languages

Both modes support English (`en`), 简体中文 (`zh`), Español (`es`), Français (`fr`)
and 日本語 (`ja`). `--report-language` selects the language of HTML and Excel reports
(default `en`). The help, progress and error messages follow that setting unless
you supply `--ui-language`. Neither option changes the language of the input,
quoted evidence or suggested edits.

```sh
babelbee-qa --ui-language ja --help
babelbee-qa examples/sensor-guide.xliff --report-language fr --ui-language zh --output-dir demo-fr
babelbee-qa translation.docx --monolingual --target-language en --report-language es --output-dir demo-es
```

Model-generated prose may occasionally be in a different language. For apparent
language mismatches the CLI can send the affected commentary back to the same
configured provider in batches of up to ten, with one retry for missing or invalid
entries. These requests can add latency and model fees. Detection is heuristic.
If repair fails, the CLI keeps the original commentary and displays a warning.

## Run a review

Use a model that offers an OpenAI-compatible `/chat/completions` endpoint, returns JSON reliably, and can read your entire bilingual file in one request. Set the base URL up to and including `/v1` where applicable. Keep the key in your shell environment. In Bash you can enter it without putting it into command history. Run the examples below from the extracted source archive or checkout.

```bash
read -r -s -p 'Model API key: ' BABELBEE_QA_API_KEY
echo
export BABELBEE_QA_API_KEY
export BABELBEE_QA_BASE_URL='https://model-provider.example/v1'
export BABELBEE_QA_MODEL='your-model-name'

babelbee-qa examples/sensor-guide.csv --source-language en --target-language zh-CN --report-language zh --output-dir demo-csv-qa
babelbee-qa examples/sensor-guide.xliff --report-language zh --output-dir demo-xliff-qa
```

In PowerShell, set the base URL and model with `$env:BABELBEE_QA_BASE_URL` and `$env:BABELBEE_QA_MODEL`. To prompt for the key, use `$env:BABELBEE_QA_API_KEY = (Get-Credential -UserName 'api-key' -Message 'Model API key').GetNetworkCredential().Password`.

Both files use fully synthetic sensor-maintenance text. The translation of “pressure sensor” varies across rows and one printf placeholder changes type. Open `report.html` in a browser and `report.xlsx` in Excel or a compatible editor.

The tool sends the entire bilingual text and a review prompt to the configured endpoint. Your provider's costs and data terms apply. A compatible endpoint on loopback (for example, `http://127.0.0.1:11434/v1`) can be used with a locally hosted model, without an API key if the endpoint permits it. The tool writes only local reports and does not submit files to BabelBee. Review reports contain original document text and should be handled like the source files.

- **Bilingual tables**. See the [v0.3.1 table guide](#bilingual-tables-in-v031) for XLSX, CSV and TSV.
- **XLIFF 1.2, 2.0, 2.1 and SDLXLIFF**. Import paired segments directly. SDLXLIFF segments are joined by segment ID. Use language options when the file does not declare the language pair.
- **Limits**. One already-aligned file per run, up to 5 MiB, 500 usable pairs, 60,000 combined text characters and 8,000 characters per pair. Your model may have a smaller context limit. If it cannot read the complete file, the run fails without generating a partial report.
- **Document and segment review**. The model reads the full bilingual document for context. The tool validates exact source excerpts at sampled positions, then requires a receipt for every segment batch. Source-ending and dialogue checks use neighboring text. A recoverable API error or an invalid response gets one retry of the affected request. If a required reading or segment check still fails, the run stops before writing reports.
- **Terminology coverage**. The reports show verified occurrences of selected terms and positions still needing human review. Unchanged capitalized terms such as names and addresses can be verified directly in the bilingual text. Follow-up requests cover all remaining positions in batches. Only unresolved term and segment pairs get a second evidence pass. If up to 12 positions remain and a previous translation occurs in one of them, the model can check one final batch with in-document examples. These requests can add model costs. Missing or unverifiable translations stay visible for manual review. A clear defect is attributed to the affected segment, with a correct counterpart shown as comparison evidence. Differences without a proven error are advisories. Confirmed duplicate findings are counted once.
- **Output scope**. The tool reports issues and evidence, including supported placeholder checks, transfer direction and unsupported completion of truncated source text. It uses the low-latency setting for the first document pass with OpenAI’s `gpt-6-luna`. The reports contain issue counts and keep advisories separate. The website’s scoring algorithm, weights and production prompts are outside this package.
- **Output**. The tool creates `report.html` and `report.xlsx` in a new directory next to the input. Use `--output-dir` for a different new directory. The input file is read-only.

## Bilingual tables in v0.3.1

### English

Use XLSX or UTF-8 CSV/TSV, with or without a UTF-8 BOM. The default is A/B (1/2).
The first nonempty pair is the header unless you pass `--no-header`.
For additional columns such as IDs or notes, set `--source-column` and
`--target-column`. Letters are case-insensitive. Existing numeric selectors still
work. If your old command relied on the first two columns of a wider file,
add `--source-column 1 --target-column 2` to confirm the choice.

- **Excel** skips empty and formatting-only sheets. Use `--sheet` with the exact
  worksheet name when several sheets contain data. Unmerge the selected cells
  and replace formulas or errors with values. A completely blank Excel column
  needs a header to distinguish it from a nonexistent column.
- **CSV** detects comma, semicolon, tab or pipe. **TSV** defaults to tab.
  Use `--delimiter` with `","`, `";"`, `tab` or `"|"` when the separator is
  ambiguous. Double-quote fields containing separators or line breaks and
  double any embedded quotes. Keep the final separator for an empty translation
  (e.g. `Close;` for semicolon CSV). A missing field stops import. An existing
  empty translation remains eligible for an omission finding.

The examples use the same source and translation columns (B and C). Replace
the file and worksheet names, language pair and output directory as needed.

```sh
babelbee-qa labels.xlsx --sheet "Sheet1" --source-column B --target-column C --source-language en --target-language zh-CN --output-dir check-xlsx
babelbee-qa labels.csv --delimiter ";" --source-column 2 --target-column 3 --source-language en --target-language zh-CN --output-dir check-csv
babelbee-qa labels.tsv --source-column B --target-column C --source-language en --target-language zh-CN --output-dir check-tsv
```

### 简体中文

支持 XLSX 和 UTF-8 编码的 CSV、TSV。默认读取 A/B 列（1/2），首个非空数据行视为表头，无表头时加 `--no-header`。有编号、备注等额外列时，用 `--source-column B --target-column C` 指定原文和译文，也可继续用数字列号。Excel 会忽略空白和仅有格式的工作表。多张表有数据时用 `--sheet "Sheet1"` 指定表名。请取消所选列的单元格合并，将公式或错误值替换为文本。整列译文为空时请保留列标题。

CSV 自动识别逗号、分号、制表符和竖线，TSV 默认用制表符。识别不清时用 `--delimiter ";"` 等明确指定。包含分隔符或换行的字段请用双引号括起。译文为空时保留分隔符，例如 `Close;`。缺列会停止导入，实际空译文仍会检查漏译。中文帮助用 `babelbee-qa --ui-language zh --help`。

### Español

Se admiten XLSX y archivos CSV o TSV en UTF-8. Se usan las columnas A/B (1/2) y la primera fila con datos como encabezado. Si no hay encabezado, añada `--no-header`. Si hay más columnas, indique el original y la traducción con `--source-column B --target-column C` o use números. Se omiten las hojas vacías o que solo contienen formato. Si hay varias hojas con datos, elija una por nombre con `--sheet "Sheet1"`. Descombine las celdas seleccionadas y sustituya las fórmulas o errores por valores. Conserve el encabezado si toda la columna de traducción está vacía.

En CSV se detectan la coma, el punto y coma, el tabulador y la barra vertical. En TSV se usa el tabulador. En caso de duda, indique el separador con `--delimiter ";"`. Entrecomille los campos con separadores o saltos de línea. Conserve el separador si falta la traducción, por ejemplo `Close;`. Si falta la columna, la importación se detiene. Las traducciones vacías se revisan como posibles omisiones. Consulte `babelbee-qa --ui-language es --help`.

### Français

Utilisez un fichier XLSX ou un CSV/TSV en UTF-8. Par défaut, les colonnes A/B (1/2) sont lues et la première ligne renseignée sert d’en-tête. Sans en-tête, ajoutez `--no-header`. En présence de colonnes supplémentaires, précisez les colonnes source et cible avec `--source-column B --target-column C` ou leurs numéros. Les feuilles vides ou contenant uniquement une mise en forme sont ignorées. Si plusieurs feuilles contiennent des données, indiquez le nom avec `--sheet "Sheet1"`. Annulez les fusions dans les colonnes choisies et remplacez les formules ou erreurs par des valeurs. Gardez l’en-tête si la colonne cible est vide.

Pour les CSV, la virgule, le point-virgule, la tabulation et la barre verticale sont détectés automatiquement. Le TSV utilise la tabulation par défaut. En cas d’ambiguïté, précisez le séparateur avec `--delimiter ";"`. Entourez de guillemets doubles les champs contenant un séparateur ou un saut de ligne. Conservez le séparateur si la traduction est vide, par exemple `Close;`. Une colonne absente bloque l’importation. Une traduction vide reste soumise au contrôle des omissions. Consultez `babelbee-qa --ui-language fr --help`.

### 日本語

XLSX と UTF-8 の CSV・TSV に対応しています。既定では A 列と B 列（1、2）を読み取り、最初の空でない行を見出しとして扱います。見出しがない場合は `--no-header` を付けます。他の列にもデータがある場合は `--source-column B --target-column C` のように原文と訳文の列を指定します。従来の列番号も使えます。空のシートや書式だけのシートは無視されます。データが複数のシートにある場合は `--sheet "Sheet1"` でシート名を指定してください。対象列のセル結合を解除し、数式やエラーを値に置き換えてください。訳文列がすべて空の場合は見出しを残してください。

CSV ではコンマ、セミコロン、タブ、縦線を自動判別します。TSV の既定はタブです。判別できない場合は `--delimiter ";"` などで指定してください。区切り文字や改行を含む項目は二重引用符で囲みます。訳文が空でも `Close;` のように区切り文字を残します。指定した列がないと読み込みが停止します。空の訳文は訳抜けのチェック対象です。日本語のヘルプは `babelbee-qa --ui-language ja --help` で表示できます。

## Review a translation on its own

Select `--monolingual` and
give the language of the submitted text. Use the same model configuration as
for bilingual review.

```sh
babelbee-qa translated.txt --monolingual --target-language en --output-dir writing-check
babelbee-qa translation.docx --monolingual --target-language zh-CN --report-language zh --output-dir writing-zh
babelbee-qa - --monolingual --target-language en --output-dir writing-stdin < translated.txt
```

TXT and standard input use UTF-8. Each nonblank line is a passage. DOCX uses
body paragraphs, including table cells. Headers, footers, notes and text boxes
are outside the DOCX review scope. Optional `--purpose` and `--background`
provide audience or register. The model reads the entire text for context before
checking batches. Each run accepts up to 5 MiB, 500 passages, 60,000 characters
and 8,000 characters per passage, subject to the model's context limit.

Both reports distinguish language errors from optional expression improvements
and show the quoted wording, suggested replacement and explanation. Monolingual
review does not assess translation fidelity or provide bilingual scores. The
configured model receives the submitted text. The CLI leaves input files intact.

## Tests

```sh
python -m pip install -e '.[test]'
python -m pytest
```

The tests use synthetic documents and a loopback model API stub.

## License

This standalone CLI is licensed under the [MIT License](LICENSE). See [RELEASE.md](RELEASE.md) for the package checks.
