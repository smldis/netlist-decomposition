"""Disposable controls for review evidence boundaries; no models or pytest."""
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace

from circuit_understanding_review import Review, fence, markdown
from circuit_understanding_suite import collect_native


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def main():
    assert '| a |\n| --- |\n| b |' in markdown(['# Heading', '| a |', '| --- |', '| b |', 'After'])
    assert fence('```nested```', 'text').startswith('\n````text')
    with tempfile.TemporaryDirectory(prefix='understanding-review-controls-') as temp:
        root = Path(temp)
        suite = root / 'suite'
        skill = suite / 'circuit-understanding/SKILL.md'
        skill.parent.mkdir(parents=True)
        skill.write_text('---\nname: circuit-understanding\n---\nReview only the supplied circuit.')
        planned = [{'id': f'case__carrier__r{i}', 'prompt': 'frozen prompt'} for i in range(1, 5)]
        dump(suite / 'subjects.json', {'evals': planned})
        effective = '<CIRCUIT_UNDERSTANDING_SKILL>\nReview only the supplied circuit.\n</CIRCUIT_UNDERSTANDING_SKILL>\n\nfrozen prompt'
        digest = hashlib.sha256(effective.encode()).hexdigest()
        for index, trial in enumerate(planned[:3], 1):
            run = suite / 'subjects-example' / trial['id']
            dump(run / 'run_meta.json', {'eval_id': trial['id']})
            dump(run / 'audit.json', {'valid': True, 'contexts': [{'model': 'gpt-6-luna', 'effort': 'medium'}],
                                     'effective_prompt_sha256': 'wrong' if index == 2 else digest,
                                     'cwd': '/private/context', 'private_unrelated_field': 'must not be reported'})
            (run / 'outputs').mkdir()
            (run / 'outputs/output.txt').write_text('malformed JSON' if index == 3 else '{"explanation":"Retained final answer"}')
        output = root / 'review'
        report = Review(root, output)
        rows = report.native(suite)
        assert rows[0]['status'].startswith('completed')
        assert rows[1]['status'] == 'failed or unaudited'
        assert 'format invalid' in rows[2]['status']
        assert rows[3]['status'] == 'pending'
        assert report.counts['completed'] == 2 and report.counts['invalid_json'] == 1
        content = rows[0]['page'].read_text()
        assert 'Retained final answer' in content and '/private/context' not in content
        assert 'must not be reported' not in content
        assert 'malformed JSON' in rows[2]['page'].read_text()
        note = output / 'runs' / 'keep.ovnote.json'
        note.write_text('{"human":"Keep this annotation"}')
        report.native(suite)
        assert note.read_text() == '{"human":"Keep this annotation"}'
        dump(suite / 'matrix-freeze.json', {'files': {}})
        dump(suite / 'subjects-example-launch.json', {
            'stage': 'subjects', 'selected_ids': [p['id'] for p in planned],
            'evals_sha256': hashlib.sha256((suite / 'subjects.json').read_bytes()).hexdigest()})
        args = SimpleNamespace(suite=suite, stage='subjects', workspace='subjects-example')
        result = collect_native(args)
        assert result['collected'] == 1 and len(result['errors']) == 2
        assert result['pending'] == ['case__carrier__r4']
        collected = suite / 'answers/case__carrier__r1.json'
        before = collected.stat().st_mtime_ns
        collect_native(args)
        assert collected.stat().st_mtime_ns == before
        assert not (suite / 'answers/case__carrier__r3.json').exists()
        assert (suite / 'subjects-example/case__carrier__r3/outputs/output.txt').read_text() == 'malformed JSON'
        target = root / 'diagram #1.png'
        target.write_bytes(b'fixture')
        assert 'diagram%20%231.png' in report.link(output / 'page.md', target)
        duplicate = suite / 'subjects-duplicate' / 'run_meta.json'
        dump(duplicate, {'eval_id': planned[0]['id']})
        dump(duplicate.parent / 'audit.json', {})
        try:
            report.native(suite)
        except ValueError as error:
            assert 'Duplicate native trial' in str(error)
        else:
            raise AssertionError('Duplicate native evidence was accepted')
    print('PASS: frozen-input isolation gate, pending and malformed outputs, independent collection, duplicate rejection, safe audit fields, annotation preservation, link encoding and Markdown table/fence rendering.')


if __name__ == '__main__':
    main()
