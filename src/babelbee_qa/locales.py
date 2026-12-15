"""Public CLI localization. Never translate evidence, identifiers or user-supplied text."""
import re

from .messages import MESSAGES

LANGUAGES = {'en': 'English', 'zh': 'Chinese (Simplified)', 'es': 'Spanish', 'fr': 'French', 'ja': 'Japanese'}
INDEX = {code: i for i, code in enumerate(LANGUAGES)}


def tr(lang, key, *values):
    text = key if lang == 'en' else MESSAGES[key][INDEX[lang] - 1]
    return text.format(*values) if values else text


def location(lang, value):
    for pattern, key in (
        (r'TSV line (\d+)', 'TSV line {0}'),
        (r'CSV line (\d+)', 'CSV line {0}'),
        (r'Line (\d+)', 'Line {0}'),
        (r'Paragraph (\d+)', 'Paragraph {0}'),
        (r'File (\d+) / unit (.*?) / segment (.*)', 'File {0} / unit {1} / segment {2}'),
        (r'File (\d+) / unit (.*)', 'File {0} / unit {1}'),
    ):
        match = re.fullmatch(pattern, value)
        if match:
            return tr(lang, key, *match.groups())
    return value


class Message(str):
    """Retain an English diagnostic for library users and model retries."""
    def __new__(cls, template, *values):
        obj = super().__new__(cls, template.format(*values))
        obj.template = template
        obj.values = values
        return obj


def diagnostic(lang, message):
    if not isinstance(message, Message):
        return tr(lang, message) if message in MESSAGES else message
    values = list(message.values)
    if message.template.startswith('{0}:'):
        values[0] = location(lang, values[0])
    elif message.template.startswith('Model did not acknowledge'):
        values[0] = diagnostic(lang, values[0])
    return tr(lang, message.template, *values)
