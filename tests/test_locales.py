"""Report, interface and model-language regressions without a live endpoint."""
from dataclasses import replace
import re
from string import Formatter
from unittest.mock import Mock

from openpyxl import load_workbook
import pytest

from babelbee_qa import cli
from babelbee_qa.inputs import QAError, Segment
from babelbee_qa.locales import LANGUAGES, Message, diagnostic, tr
from babelbee_qa.messages import MESSAGES
from babelbee_qa.report_language import localize_commentary
from babelbee_qa.reports import _TEXT, _WRITING_TEXT, write_reports
from babelbee_qa.review import Review, TerminologyCoverage, _printf_finding, _same_printf_issue
from babelbee_qa.writing import WritingReview, WritingSegment, WritingFinding


def test_catalog_contract():
    def fields(s):
        return sorted(key for _, key, _, _ in Formatter().parse(s) if key is not None)

    for key, translations in MESSAGES.items():
        assert len(translations) == len(LANGUAGES) - 1
        for text in translations:
            assert text and text.isprintable() and fields(key) == fields(text)
            for flag in re.findall(r'--[a-z-]+|BABELBEE_QA_[A-Z_]+', key):
                assert flag in text
    for labels in (_TEXT, _WRITING_TEXT):
        assert all(len(values) == len(LANGUAGES) and all(values) for values in labels.values())


@pytest.mark.parametrize('lang', LANGUAGES)
def test_interface(lang, capsys, tmp_path, monkeypatch):
    monkeypatch.delenv('BABELBEE_QA_API_KEY', raising=False)
    with pytest.raises(SystemExit) as exc:
        cli.main(['--help', '--ui-language=' + lang, '--report-language', 'en'])
    assert exc.value.code == 0
    help_text = capsys.readouterr().out
    assert tr(lang, 'usage:') in help_text and tr(lang, 'Monolingual options') in help_text
    with pytest.raises(SystemExit) as exc:
        cli.main(['file', '--ui-language', lang, '--report-language', 'xx'])
    assert exc.value.code == 2 and tr(lang, 'invalid choice') in capsys.readouterr().err
    assert cli.main(['a.csv', '--report-language', lang, '--base-url', 'https://example.invalid',
                     '--model', 'mock', '--output-dir', str(tmp_path/'new')]) == 1
    assert tr(lang, 'Set BABELBEE_QA_API_KEY before calling a remote model.') in capsys.readouterr().err
    message = Message('{0}: translation has no corresponding source.', 'CSV line 42')
    assert tr(lang, 'CSV line {0}', 42) in diagnostic(lang, message)


@pytest.mark.parametrize('lang,summary,writing,warning', [
    ('en', 'Summary', 'Monolingual review report', 'Missing'),
    ('zh', '摘要', '单语审校报告', '缺失'),
    ('es', 'Resumen', 'Informe de revisión monolingüe', 'Faltan'),
    ('fr', 'Synthèse', 'Rapport de révision monolingue', 'Manquants'),
    ('ja', '概要', '単言語校正レポート', '不足'),
])
def test_reports(tmp_path, lang, summary, writing, warning):
    row = Segment('SEG-001', 'File 1 / unit u1 / segment a', 'A %1$d', 'B %1$s')
    issue = _printf_finding(row, lang)
    coverage = TerminologyCoverage(1, (), expected_occurrences=(('A', row.id),),
                                   gaps=(('A', row.id),), dropped_comparisons=1)
    review = Review((row,), (issue,), '', 'en', 'zh', lang, 'stub', coverage)
    mono = WritingReview((WritingSegment(row.id, 'Line 3', row.target),), (), '', 'zh', lang, 'stub')
    for result, expected in [(review, warning), (mono, writing)]:
        page, sheet = write_reports(result, tmp_path/type(result).__name__)
        html = page.read_text()
        assert expected in html and row.target in html
        book = load_workbook(sheet)
        assert book.sheetnames[0] == summary
        assert len(book.sheetnames) == (4 if result is review else 3)
        assert expected in ' '.join(str(c.value) for ws in book for line in ws for c in line)
        book.close()


@pytest.mark.parametrize('word', ['marcador de posición', 'spécificateur de format', 'フォーマット文字列'])
def test_localized_printf_notice(word):
    issue = _printf_finding(Segment('SEG-001', '', '%d', '%s'), 'en')
    assert _same_printf_issue(replace(issue, explanation=word), issue)
    assert not _same_printf_issue(replace(issue, explanation=word, source_quote='a', target_quote='b'), issue)


def test_prose_only_retry_and_fallback():
    finding = WritingFinding('SEG-001', 'language_error', 'grammar', 'a', 'an',
                             'The article is incorrect before a vowel sound.')
    review = WritingReview((), (finding,), 'The text is an excerpt from a short story.', 'en', 'zh', 'stub')
    model, progress = Mock(), Mock()
    model.evaluate.side_effect = [{'texts': {'f0': '元音前的冠词有误。'}}, {'texts': {'context': '短篇小说节选。'}}]
    result = localize_commentary(review, model, progress)
    assert result.findings == (replace(finding, explanation='元音前的冠词有误。'),)
    assert result.context == '短篇小说节选。'
    assert list(model.evaluate.call_args.args[1]['texts']) == ['context']
    model.evaluate.side_effect = [{'texts': {'f0': '新增数字 123。'}}, QAError('offline')]
    assert localize_commentary(review, model, progress) == review
    assert 'retained' in progress.call_args.args[0]


@pytest.mark.parametrize('lang', LANGUAGES)
def test_table_help_and_errors(lang, capsys, tmp_path):
    with pytest.raises(SystemExit) as exc:
        cli.main(['--help', '--ui-language', lang])
    help_text = capsys.readouterr().out
    assert exc.value.code == 0 and '--delimiter' in help_text and 'TSV' in help_text
    path = tmp_path / 'bad.tsv'
    path.write_text('Source\tTarget\nOpen\t打开\nClose', encoding='utf-8')
    args = [str(path), '--model', 'mock', '--base-url', 'http://127.0.0.1:1', '--ui-language', lang]
    assert cli.main(args) == 1
    error = capsys.readouterr().err
    assert tr(lang, '{0}: selected column missing. Check the separator and column numbers.',
              tr(lang, 'TSV line {0}', 3)) in error
    assert cli.main([*args, '--target-column', 'A']) == 1
    assert tr(lang, 'Choose two different columns from A to XFD or 1 to 16384.') in capsys.readouterr().err
