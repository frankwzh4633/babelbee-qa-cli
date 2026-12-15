"""Review an aligned bilingual file or copyedit a standalone translation."""
import argparse
from functools import partial
import os
from pathlib import Path
import re
import sys

from .inputs import QAError, read_document
from .locales import LANGUAGES, diagnostic, tr
from .provider import Provider
from .review import review_document
from .report_language import localize_commentary
from .reports import write_reports
from .writing import read_writing, review_writing


def _ui_language(argv):
    # Help exits during parsing, so resolve its language first, in either order.
    options = {}
    for i, token in enumerate(argv):
        if token == '--':
            break
        flag, sep, value = token.partition('=')
        if flag in ('--ui-language', '--report-language'):
            code = value if sep else (argv[i + 1] if i + 1 < len(argv) else '')
            if code in LANGUAGES:
                options[flag] = code
    return options.get('--ui-language', options.get('--report-language', 'en'))


class _Parser(argparse.ArgumentParser):
    def __init__(self, lang):
        self.lang = lang
        super().__init__(description=tr(lang, __doc__), add_help=False, allow_abbrev=False)
        self._positionals.title = tr(lang, 'positional arguments')
        self._optionals.title = tr(lang, 'options')
        self.add_argument('-h', '--help', action='help', help=tr(lang, 'show this help message and exit'))

    def format_usage(self):
        return super().format_usage().replace('usage:', tr(self.lang, 'usage:'), 1)

    def format_help(self):
        return super().format_help().replace('usage:', tr(self.lang, 'usage:'), 1)

    def error(self, message):
        translated = diagnostic(self.lang, message)
        if self.lang != 'en' and translated == message:
            # Only translate argparse's boilerplate. Leave option names and values intact.
            pattern = (r'^argument |^the following arguments are required|^unrecognized arguments|'
                       r'(?<=: )(?:invalid int value|invalid choice|expected one argument|invalid Path value)|'
                       r'(?<=\()choose from')
            translated, count = re.subn(pattern, lambda m: tr(self.lang, m[0].strip()) +
                                        (' ' if m[0].endswith(' ') else ''), message)
            if not count:
                translated = tr(self.lang, 'Invalid command-line arguments. See --help.')
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: {tr(self.lang, 'error')}: {translated}\n")


def _parser(lang='en'):
    t = partial(tr, lang)
    parser = _Parser(lang)
    parser.add_argument('input', type=Path, help=t('Bilingual XLSX, CSV, TSV, XLF, XLIFF or SDLXLIFF. With --monolingual: TXT, DOCX or - for UTF-8 stdin.'))
    parser.add_argument('--monolingual', action='store_true', help=t('Review the translation on its own'))
    writing = parser.add_argument_group(t('Monolingual options'))
    writing.add_argument('--purpose', default='', help=t('Optional intended use or audience'))
    writing.add_argument('--background', default='', help=t('Optional context or register'))
    parser.add_argument('--base-url', default=os.environ.get('BABELBEE_QA_BASE_URL'),
                        help=t('Provider API base URL, e.g. https://api.example.com/v1'))
    parser.add_argument('--model', default=os.environ.get('BABELBEE_QA_MODEL'), help=t('Provider model name'))
    parser.add_argument('--timeout', type=int, default=180, help=t('Seconds per provider request (default: 180)'))
    parser.add_argument('--source-language', help=t('Source language code, e.g. en'))
    parser.add_argument('--target-language', help=t('Target language code, e.g. zh-CN'))
    parser.add_argument('--report-language', choices=tuple(LANGUAGES), default='en',
                        help=t('Report language (default: en)'))
    parser.add_argument('--ui-language', choices=tuple(LANGUAGES),
                        help=t('Language for help and errors (defaults to the report language)'))
    parser.add_argument('--output-dir', type=Path, help=t('New output directory (default: <input stem>-qa)'))
    table = parser.add_argument_group(t('CSV, TSV and XLSX options'))
    table.add_argument('--source-column', help=t('Source column letter or number (default: A or 1)'))
    table.add_argument('--target-column', help=t('Translation column letter or number (default: B or 2)'))
    table.add_argument('--delimiter', help=t('CSV or TSV separator: comma (,), semicolon (;), tab (tab) or pipe (|)'))
    table.add_argument('--no-header', action='store_true', help=t('Treat the first populated row as content'))
    table.add_argument('--sheet', help=t('Worksheet name for XLSX input'))
    return parser


def _language(override, declared, role):
    if override and declared and override.replace('_', '-').casefold() != declared.replace('_', '-').casefold():
        raise QAError(f'The selected {role} language does not match the XLIFF declaration.')
    language = (override or declared or '').strip()
    if not language or len(language) > 80:
        raise QAError(f'Specify a valid --{role}-language for this file.')
    return language


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    lang = _ui_language(argv)
    parser = _parser(lang)
    args = parser.parse_args(argv)
    if not args.base_url or not args.model:
        parser.error('configure --base-url and --model (or BABELBEE_QA_BASE_URL and BABELBEE_QA_MODEL)')
    if args.monolingual:
        if args.source_language is not None or args.sheet is not None or args.no_header or any(
                value is not None for value in (args.source_column, args.target_column, args.delimiter)):
            parser.error('source language and bilingual table options do not apply to --monolingual')
        if len(args.purpose) > 500 or len(args.background) > 4000:
            parser.error('purpose is limited to 500 characters and background to 4,000 characters')
    elif args.purpose or args.background:
        parser.error('--purpose and --background require --monolingual')
    destination = args.output_dir or (Path('stdin-qa') if args.input == Path('-')
                                      else args.input.with_name(args.input.stem + '-qa'))
    try:
        if destination.exists() or not destination.parent.is_dir():
            raise QAError('Choose a new output directory inside an existing parent directory.')
        provider = Provider(args.base_url, args.model, os.environ.get('BABELBEE_QA_API_KEY', '').strip(), args.timeout)
        def progress(message):
            print(diagnostic(lang, message), file=sys.stderr)

        if args.monolingual:
            target = _language(args.target_language, None, 'target')
            segments = read_writing(args.input, sys.stdin.buffer if args.input == Path('-') else None)
            result = review_writing(segments, provider, target_language=target, report_language=args.report_language,
                                    model=args.model, purpose=args.purpose, background=args.background, progress=progress)
        else:
            document = read_document(args.input, sheet=args.sheet, source_column=args.source_column,
                                     target_column=args.target_column, header=not args.no_header, delimiter=args.delimiter)
            source = _language(args.source_language, document.source_language, 'source')
            target = _language(args.target_language, document.target_language, 'target')
            result = review_document(document, provider, source_language=source, target_language=target,
                                     report_language=args.report_language, model=args.model, progress=progress)
        result = localize_commentary(result, provider, progress)
        for path in write_reports(result, destination):
            print(path)
    except QAError as exc:
        print(f'BabelBee QA: {diagnostic(lang, exc.args[0])}', file=sys.stderr)
        return 1
    except OSError:
        print('BabelBee QA:', tr(lang, 'Cannot write reports to the chosen output directory.'), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('BabelBee QA:', tr(lang, 'Cancelled.'), file=sys.stderr)
        return 130
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
