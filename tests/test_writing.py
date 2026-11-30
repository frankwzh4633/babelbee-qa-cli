from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
from xml.sax.saxutils import escape
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook

from babelbee_qa.inputs import QAError
from babelbee_qa.writing import WritingSegment, read_writing, review_writing
from test_cli import endpoint, response


LINES = ('We talked about the delay.', 'The checklist help teams.',
         'Keep at least 20 % of the quota, 3 kg, for {{account_id}} (%1$d).', 'The team analysed the results.')
WORD = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'


def _docx(path, lines):
    body = ''.join(f'<w:p><w:r><w:t xml:space="preserve">{escape(line)}</w:t></w:r></w:p>' for line in lines)
    with ZipFile(path, 'w') as archive:
        archive.writestr('word/document.xml', f'<w:document xmlns:w="{WORD}"><w:body>{body}</w:body></w:document>')


def _finding(segment_id, evidence, replacement, *, kind='language_error', category='grammar', original=None):
    original = original or LINES[int(segment_id.split('-')[1]) - 1]
    revised = original.replace(evidence, replacement, 1)
    return dict(segment_id=segment_id, kind=kind, category=category, evidence=evidence,
                revised_passage=revised, explanation='Check the wording.')


def _answer(payload):
    passages = {row['id']: row['text'] for row in payload['passages']}
    if payload['task']=='writing_overview':
        anchors = {key: passages[key].strip().replace(' ',' ')[:40] for key in payload['anchor_ids']}
        return dict(context='An internal note.', anchors=anchors)
    return dict(reviewed_ids=list(passages), findings=[])


@pytest.mark.parametrize(('fmt','location'), [('txt','Line 1'), ('docx','Paragraph 1'), ('stdin','Line 1')])
def test_monolingual_cli_inputs_and_reports(tmp_path, fmt, location):
    original = '\n'.join(LINES).encode()
    if fmt == 'stdin':
        path = '-'
    else:
        path = tmp_path / f'review.{fmt}'
        if fmt == 'docx':
            _docx(path, LINES)
        else:
            path.write_bytes(b'\xef\xbb\xbf' + original)
        before = path.read_bytes()
    destination = tmp_path / 'report'

    def model(payload):
        data = _answer(payload)
        if payload['task']=='writing_review':
            data['findings'] = [
                _finding('SEG-001','talked about','discussed',kind='expression_improvement',category='fluency',original=LINES[0].replace(' ',' ')),
                _finding('SEG-002','checklist help','checklist helps'),
                _finding('SEG-003','20 %','25 %'),
                _finding('SEG-003','{{account_id}}','{account_id}'),
                _finding('SEG-003','at least','at most'),
                _finding('SEG-003','3 kg','3 g'),
                _finding('SEG-003','%1$d','%1$s'),
                _finding('SEG-004','analysed','analyzed'),
            ]
        return response(data)

    with endpoint(model) as (url, calls):
        env = {**os.environ, 'BABELBEE_QA_API_KEY':'', 'BABELBEE_QA_BASE_URL':url,
               'BABELBEE_QA_MODEL':'stub-model'}
        run = subprocess.run([sys.executable, '-m', 'babelbee_qa.cli', str(path), '--monolingual',
                              '--target-language', 'en', '--report-language', 'zh', '--output-dir', str(destination)],
                             env=env, input=original if fmt=='stdin' else None, capture_output=True, timeout=15)
    assert run.returncode==0, run.stderr.decode()
    assert [rpc[3]['task'] for rpc in calls]==['writing_overview','writing_review']
    assert calls[0][3]['purpose']==calls[0][3]['background']==''
    assert [row['text'] for row in calls[0][3]['passages']]==list(LINES)
    if fmt!='stdin':
        assert path.read_bytes()==before
    html=(destination/'report.html').read_text()
    assert '单语审校报告' in html and 'talked about' in html and '质量评分' not in html and '术语检查覆盖' not in html
    with (destination/'report.xlsx').open('rb') as file:
        book=load_workbook(file,read_only=True)
        assert book.sheetnames==['摘要','问题清单','句段']
        findings=list(book['问题清单'].values)[1:]
        assert [row[2] for row in findings]==['表达改进','语言错误']
        assert findings[0][1]==location and findings[0][4]=='talked about'
        assert [row[2] for row in list(book['句段'].values)[1:]]==list(LINES)
        book.close()


@pytest.mark.parametrize('failure', ['bad_anchor','bad_evidence','missing_batch_id','ambiguous_evidence','wider_edit'])
def test_invalid_response_retries_only_the_failed_stage(failure):
    passages=(WritingSegment('SEG-001','Line 1','I talked about it and talked again.'),)

    class Model:
        calls = []

        def evaluate(self, prompt, payload):
            self.calls.append(payload['task'])
            answer = _answer(payload)
            if failure=='bad_anchor' and payload['task']=='writing_overview':
                answer['anchors']['SEG-001']='Words that were invented.'
            if payload['task']=='writing_review':
                if failure=='missing_batch_id':
                    answer['reviewed_ids']=[]
                if failure=='bad_evidence':
                    answer['findings']=[_finding('SEG-001','missing words','edit')]
                if failure=='ambiguous_evidence':
                    answer['findings']=[_finding('SEG-001','talked','spoke')]
                if failure=='wider_edit':
                    issue = _finding('SEG-001','talked about','truncated output')
                    issue['revised_passage'] = 'only a fragment'
                    answer['findings']=[issue]
            return answer

    model=Model()
    with pytest.raises(QAError):
        review_writing(passages,model,target_language='en',report_language='en',model='stub')
    assert model.calls==(['writing_overview']*2 if failure=='bad_anchor' else ['writing_overview','writing_review','writing_review'])


def test_zero_findings_is_valid_and_every_batch_is_accounted_for():
    segments=tuple(WritingSegment(f'SEG-{number:03}',f'Line {number}',f'A valid sentence, number {number}.')
                   for number in range(1,20))

    class Model:
        calls=[]

        def evaluate(self, prompt, payload):
            self.calls.append(payload)
            return _answer(payload)

    model=Model()
    report=review_writing(segments,model,target_language='en',report_language='en',model='stub')
    assert report.findings==()
    assert [len(call['passages']) for call in model.calls]==[19,16,3]
    assert model.calls[1]['nearby_passages_for_context_only'][0]['id']=='SEG-017'
    assert model.calls[2]['nearby_passages_for_context_only'][0]['id']=='SEG-016'


def test_invalid_or_empty_inputs(tmp_path):
    with pytest.raises(QAError,match='no text'):
        read_writing(Path('-'), BytesIO(' \n\u200b'.encode()))
    with pytest.raises(QAError,match='format and encoding'):
        read_writing(Path('-'), BytesIO(b'\xff'))
    path = tmp_path / 'unsafe.docx'
    with ZipFile(path,'w') as archive:
        archive.writestr('word/document.xml','<!DOCTYPE a [<!ENTITY x "content">]><a>&x;</a>')
    with pytest.raises(QAError,match='Cannot read'):
        read_writing(path,None)
