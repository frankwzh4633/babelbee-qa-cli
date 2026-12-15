"""Read aligned pairs without modifying the input."""
import csv
import re
from itertools import islice
from dataclasses import dataclass
from io import BytesIO, StringIO
from pathlib import Path
import unicodedata
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml.ElementTree import fromstring, iterparse
from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string, range_boundaries
from openpyxl.utils.exceptions import IllegalCharacterError, InvalidFileException

from .locales import Message


MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 500
MAX_CHARS = 60_000
MAX_SEGMENT_CHARS = 8_000
XLIFF_1 = 'urn:oasis:names:tc:xliff:document:1.2'
XLIFF_2 = 'urn:oasis:names:tc:xliff:document:2.0'


class QAError(Exception):
    """A user-facing failure."""


@dataclass(frozen=True)
class Segment:
    id: str
    location: str
    source: str
    target: str
    source_codes: tuple[str, ...] = ()
    target_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Document:
    segments: tuple[Segment, ...]
    source_language: str | None
    target_language: str | None


def same_native_file(left: Segment, right: Segment):
    """Each XLIFF file has its own neighboring segments."""
    if left.location.startswith('File ') or right.location.startswith('File '):
        return left.location.split(' / ', 1)[0] == right.location.split(' / ', 1)[0]
    return True


def _column(value, default):
    if value is None:
        return default
    token = str(value).strip()
    if re.fullmatch('[A-Za-z]{1,3}', token):
        return column_index_from_string(token.upper())
    if re.fullmatch('[0-9]{1,5}', token):
        return int(token)
    return 0


def _records(text, separator):
    reader = csv.reader(StringIO(text, newline=''), delimiter=separator, strict=True)
    start = 1
    for row in reader:
        if any(cell.strip() for cell in row):
            yield start, row
        start = reader.line_num + 1


def _separator(text, suffix, delimiter):
    if delimiter is not None:
        value = {'tab': '\t', r'\t': '\t'}.get(delimiter, delimiter)
        if value not in (',', ';', '\t', '|'):
            raise QAError('Use a comma, semicolon, tab or pipe for --delimiter.')
        return value
    if suffix == '.tsv':
        return '\t'
    # Inspect whole CSV records so embedded punctuation and newlines stay quoted.
    candidates = []
    for sep in (',', ';', '\t', '|'):
        if sep not in text:
            continue
        try:
            widths = {len(row) for _, row in islice(_records(text, sep), 32)}
        except csv.Error:
            continue
        if widths and min(widths) >= 2:
            candidates.append(sep)
    if len(candidates) != 1:
        raise QAError('Cannot determine the CSV separator. Check quoting or specify --delimiter.')
    return candidates[0]


def _delimited(data, suffix, delimiter, columns, explicit):
    text = data.decode('utf-8-sig')
    separator = _separator(text, suffix, delimiter)
    for number, row in _records(text, separator):
        location = f'{suffix[1:].upper()} line {number}'
        if len(row) < max(columns):
            raise QAError(Message('{0}: selected column missing. Check the separator and column numbers.', location))
        if not explicit and any(cell.strip() for cell in row[2:]):
            raise QAError(_EXTRA_COLUMNS)
        yield location, tuple(row[i - 1] for i in columns)


def _populated_rows(sheet):
    sheet.reset_dimensions()
    for number, cells in enumerate(sheet.iter_rows(), 1):
        if number > 20_000:
            raise QAError('Excel worksheet exceeds the physical row limit.')
        values = {cell.column: cell for cell in cells if cell.value is not None and str(cell.value).strip()}
        if values:
            yield number, values


def _worksheet(workbook, name):
    sheets = workbook.worksheets
    if name is not None:
        for sheet in sheets:
            if sheet.title == name:
                return sheet
        raise QAError('The selected worksheet does not exist.')
    if len(sheets) == 1:
        return sheets[0]
    selected = None
    for sheet in sheets:
        if next(_populated_rows(sheet), None) is None:
            continue
        if selected is not None or sheet.sheet_state != 'visible':
            raise QAError('Use --sheet to select a worksheet from a multi-sheet workbook.')
        selected = sheet
    if selected is None:
        raise QAError('The document contains no aligned source segments.')
    return selected


def _excel(data, name, columns, explicit):
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 2_000 or sum(entry.file_size for entry in entries) > 32 * 1024 * 1024:
            raise QAError('Excel archive exceeds the expanded size limit.')
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
        try:
            sheet = _worksheet(workbook, name)
            # Read-only openpyxl worksheets omit merge ranges. Check the selected
            # XML part before a covered cell can be mistaken for an omission.
            with archive.open(sheet._worksheet_path) as part:
                for _, node in iterparse(part, forbid_dtd=True):
                    if node.tag.endswith('}mergeCell'):
                        left, top, right, bottom = range_boundaries(node.get('ref', ''))
                        if (left != right or top != bottom) and any(left <= c <= right for c in columns):
                            raise QAError(Message('Excel row {0}: unmerge cells in the selected columns.', top))
                    node.clear()
            for number, cells in _populated_rows(sheet):
                if not explicit and cells.keys() - set(columns):
                    raise QAError(_EXTRA_COLUMNS)
                selected = [cells.get(i) for i in columns]
                if any(c is not None and c.data_type in {'f', 'e'} for c in selected):
                    raise QAError(Message('Excel row {0}: replace formulas or cell errors with text values.', number))
                yield f'{sheet.title}!{number}', tuple(str(c.value) if c is not None else '' for c in selected)
        finally:
            workbook.close()


_EXTRA_COLUMNS = 'Extra columns detected. Select --source-column and --target-column explicitly.'


def _table(data, suffix, sheet_name, source_column, target_column, header, delimiter):
    explicit = source_column is not None or target_column is not None
    columns = _column(source_column, 1), _column(target_column, 2)
    if columns[0] == columns[1] or not all(1 <= i <= 16_384 for i in columns):
        raise QAError('Choose two different columns from A to XFD or 1 to 16384.')
    rows = (_excel(data, sheet_name, columns, explicit) if suffix == '.xlsx'
            else _delimited(data, suffix, delimiter, columns, explicit))
    seen = set()
    for location, pair in rows:
        if not any(value.strip() for value in pair):
            continue
        seen.update(i for i, value in enumerate(pair) if value.strip())
        if header:
            header = False
            continue
        yield location, *pair
    # Sparse XLSX rows omit blank cells. A populated header also establishes
    # the column, even when every translation underneath is genuinely blank.
    if suffix == '.xlsx' and len(seen) < 2:
        raise QAError('Selected Excel column is missing or entirely blank. Check the sheet and columns.')


def _inline(node, namespace):
    codes = []

    def read(element):
        parts = [element.text or '']
        for child in element:
            kind = child.tag.removeprefix(namespace)
            if child.tag in {f'{namespace}mrk', f'{namespace}g', f'{namespace}pc', f'{namespace}sub'}:
                if kind in {'g', 'pc'}:
                    codes.append(f'{kind}:{child.get("id", "")}:start')
                parts.append(read(child))
                if kind in {'g', 'pc'}:
                    codes.append(f'{kind}:{child.get("id", "")}:end')
            elif child.tag in {f'{namespace}{name}' for name in ('x', 'ph', 'bpt', 'ept', 'bx', 'ex', 'it', 'sc', 'ec', 'cp', 'sm', 'em')}:
                code_id = child.get('rid') or child.get('id') or child.get('startRef') or child.get('hex') or ''
                codes.append(f'{kind}:{code_id}')
                if code_id:
                    parts.append(f'⟦{kind}:{code_id}⟧')
            else:
                raise QAError('Unsupported XLIFF inline element.')
            parts.append(child.tail or '')
        return ''.join(parts)

    return (read(node), tuple(codes)) if node is not None else ('', ())


def _sdl_marks(container, namespace):
    if container is None:
        return {}
    marks = {}

    def walk(parent):
        if (parent.text or '').strip():
            raise QAError('Cannot align SDLXLIFF text outside segment markers.')
        for node in parent:
            if node.tag == f'{namespace}mrk' and node.get('mtype') == 'seg':
                mid = node.get('mid')
                if not mid or mid in marks or node.findall(f'.//{namespace}mrk[@mtype="seg"]'):
                    raise QAError('SDLXLIFF has ambiguous segment IDs.')
                marks[mid] = node
            elif node.tag == f'{namespace}g':
                walk(node)
            elif node.tag != f'{namespace}x' or len(node) or (node.text or '').strip():
                raise QAError('Cannot align SDLXLIFF content outside segment markers.')
            if (node.tail or '').strip():
                raise QAError('Cannot align SDLXLIFF text outside segment markers.')

    walk(container)
    return marks


def _xliff(root, suffix):
    version = root.get('version')
    if root.tag == f'{{{XLIFF_1}}}xliff' and version == '1.2':
        namespace = f'{{{XLIFF_1}}}'
    elif root.tag == f'{{{XLIFF_2}}}xliff' and version in {'2.0', '2.1'} and suffix != '.sdlxliff':
        namespace = f'{{{XLIFF_2}}}'
    else:
        raise QAError('Expected XLIFF 1.2, 2.0 or 2.1 (SDLXLIFF uses 1.2).')
    files = root.findall(f'{namespace}file')

    def language(attribute):
        values = {str(value).strip() for file in files if (value := file.get(attribute))}
        if len({value.lower() for value in values}) > 1:
            raise QAError('Import one source and target language pair at a time.')
        return next(iter(values), None)

    def rows():
        for number, file in enumerate(files, 1):
            if version != '1.2':
                for unit in file.iter(f'{namespace}unit'):
                    for index, segment in enumerate(unit.findall(f'{namespace}segment'), 1):
                        yield (f'File {number} / unit {unit.get("id", "?")} / segment {segment.get("id") or index}',
                               segment.find(f'{namespace}source'), segment.find(f'{namespace}target'))
                continue
            body = file.find(f'{namespace}body')
            if body is None:
                continue
            for unit in body.iter(f'{namespace}trans-unit'):
                location = f'File {number} / unit {unit.get("id", "?")}'
                target = unit.find(f'{namespace}target')
                segmented = unit.find(f'{namespace}seg-source')
                if segmented is None:
                    yield location, unit.find(f'{namespace}source'), target
                    continue
                sources = _sdl_marks(segmented, namespace)
                targets = _sdl_marks(target, namespace)
                if not sources and not targets:
                    # CAT exports can emit formatting-only units around real segments.
                    plain_source = unit.find(f'{namespace}source')
                    if plain_source is None or not ''.join(plain_source.itertext()).strip():
                        continue
                if not sources or not targets.keys() <= sources.keys():
                    raise QAError('SDLXLIFF source and target markers cannot be matched.')
                for mid, source in sources.items():
                    yield f'{location} / segment {mid}', source, targets.get(mid)

    def pairs():
        for location, source_node, target_node in rows():
            if source_node is None:
                raise QAError('An XLIFF segment is missing its source element.')
            source, source_codes = _inline(source_node, namespace)
            target, target_codes = _inline(target_node, namespace)
            yield location, source, target, source_codes, target_codes

    if version == '1.2':
        return pairs(), language('source-language'), language('target-language')
    return pairs(), root.get('srcLang'), root.get('trgLang')


def read_document(path: Path, *, sheet=None, source_column=None, target_column=None, header=True, delimiter=None):
    suffix = path.suffix.lower()
    if suffix not in {'.csv', '.tsv', '.xlsx', '.xlf', '.xliff', '.sdlxliff'}:
        raise QAError('Choose a CSV, TSV, XLSX, XLF, XLIFF or SDLXLIFF file.')
    if sheet is not None and suffix != '.xlsx':
        raise QAError('--sheet applies only to XLSX workbooks.')
    if delimiter is not None and suffix not in {'.csv', '.tsv'}:
        raise QAError('--delimiter applies only to CSV and TSV files.')
    try:
        with path.open('rb') as file:
            data = file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise QAError('Input exceeds 5 MiB.')
        source_language = target_language = None
        if suffix in {'.csv', '.tsv', '.xlsx'}:
            rows = ((location, source, target, (), ()) for location, source, target in
                    _table(data, suffix, sheet, source_column, target_column, header, delimiter))
        else:
            root = fromstring(data, forbid_dtd=True)
            rows, source_language, target_language = _xliff(root, suffix)
        segments = []
        char_count = 0
        for location, source, target, source_codes, target_codes in rows:
            source_visible = ''.join(c for c in source if unicodedata.category(c) != 'Cf').strip()
            target_visible = ''.join(c for c in target if unicodedata.category(c) != 'Cf').strip()
            if not source_visible and not target_visible:
                # Formatting wrappers and invisible characters can be emitted as
                # independent CAT rows. Standalone codes include a visible marker.
                continue
            if not source_visible and not any(not c.endswith((':start', ':end')) for c in source_codes):
                raise QAError(Message('{0}: translation has no corresponding source.', location))
            if not target_visible and not any(not c.endswith((':start', ':end')) for c in target_codes):
                target, target_codes = '', ()
            size = len(source) + len(target) + sum(map(len, (*source_codes, *target_codes)))
            char_count += size
            if size > MAX_SEGMENT_CHARS:
                raise QAError(Message('{0}: a pair exceeds {1} characters.', location, format(MAX_SEGMENT_CHARS, ',')))
            if len(segments) >= MAX_ROWS or char_count > MAX_CHARS:
                raise QAError(Message('Input exceeds {0} segments or {1} combined characters.', MAX_ROWS, format(MAX_CHARS, ',')))
            segments.append(Segment(f'SEG-{len(segments) + 1:03}', location, source, target, source_codes, target_codes))
    except (OSError, UnicodeError, csv.Error, ParseError, DefusedXmlException, BadZipFile,
            InvalidFileException, IllegalCharacterError, KeyError, IndexError, RecursionError, ValueError) as exc:
        raise QAError(Message('Cannot read {0} input. Check the file format, encoding and worksheet data.', suffix)) from exc
    if not segments:
        raise QAError('The document contains no aligned source segments.')
    return Document(tuple(segments), source_language, target_language)
