# BabelBee QA CLI

A standalone command-line tool for checking an existing translation using your own model account. It generates HTML and Excel reports with findings and evidence. Bilingual review also reports terminology coverage.

## Quick start

Use Python 3.10–3.14. Create and activate a virtual environment on macOS or Linux.

```sh
python -m venv .venv
. .venv/bin/activate
```

On Windows PowerShell, run `python -m venv .venv` and then `.\.venv\Scripts\Activate.ps1`.

### Install v0.3.0 or upgrade from v0.2.0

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

- **XLSX or UTF-8 CSV**. Default layout is a header row followed by pairs in columns 1 and 2. Use `--source-column` and `--target-column` to select other columns, `--no-header` for headerless data and `--sheet` for workbooks with multiple sheets. Replace formulas with values before importing.
- **XLIFF 1.2, 2.0, 2.1 and SDLXLIFF**. Import paired segments directly. SDLXLIFF segments are joined by segment ID. Use language options when the file does not declare the language pair.
- **Limits**. One already-aligned file per run, up to 5 MiB, 500 usable pairs, 60,000 combined text characters and 8,000 characters per pair. Your model may have a smaller context limit. If it cannot read the complete file, the run fails without generating a partial report.
- **Document and segment review**. The model reads the full bilingual document for context. The tool validates exact source excerpts at sampled positions, then requires a receipt for every segment batch. Source-ending and dialogue checks use neighboring text. A recoverable API error or an invalid response gets one retry of the affected request. If a required reading or segment check still fails, the run stops before writing reports.
- **Terminology coverage**. The reports show verified occurrences of selected terms and positions still needing human review. Unchanged capitalized terms such as names and addresses can be verified directly in the bilingual text. Follow-up requests cover all remaining positions in batches. Only unresolved term and segment pairs get a second evidence pass. If up to 12 positions remain and a previous translation occurs in one of them, the model can check one final batch with in-document examples. These requests can add model costs. Missing or unverifiable translations stay visible for manual review. A clear defect is attributed to the affected segment, with a correct counterpart shown as comparison evidence. Differences without a proven error are advisories. Confirmed duplicate findings are counted once.
- **Output scope**. The tool reports issues and evidence, including supported placeholder checks, transfer direction and unsupported completion of truncated source text. It uses the low-latency setting for the first document pass with OpenAI’s `gpt-6-luna`. The reports contain issue counts and keep advisories separate. The website’s scoring algorithm, weights and production prompts are outside this package.
- **Output**. The tool creates `report.html` and `report.xlsx` in a new directory next to the input. Use `--output-dir` for a different new directory. The input file is read-only.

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
