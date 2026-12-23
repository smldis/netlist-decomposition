#!/usr/bin/env python3
"""Build a local, linked human review of frozen understanding evaluations.

Reads final answers and public audit fields only; never reads native trajectories,
Codex homes or credentials. Regeneration leaves overlay notes and frozen inputs alone.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote


def read(path):
    return json.loads(path.read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cell(value):
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False)
    return value.replace('|', '\\|').replace('\n', ' ')


def fence(value, language='json'):
    text = value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False)
    ticks = '`' * max(3, 1 + max((len(m[0]) for m in re.finditer(r'`+', text)), default=0))
    return f'\n{ticks}{language}\n{text}\n{ticks}\n'


def markdown(lines):
    result = ''
    previous_table = False
    for line in lines:
        table = line.startswith('|') and '\n' not in line
        result += ('\n' if table and previous_table else '\n\n') + line
        previous_table = table
    return result.strip() + '\n'


class Review:
    def __init__(self, root, output, supplementary_visuals=None):
        self.root, self.output = root.resolve(), output.resolve()
        self.inputs, self.links, self.pages = {}, [], set()
        self.counts = Counter()
        self.case_paths, self.case_gold = {}, {}
        self.pdf_previews = {}
        self.visuals = self.load(supplementary_visuals) if supplementary_visuals else {}

    def load(self, path):
        path = path.resolve()
        self.inputs[str(path.relative_to(self.root))] = sha(path)
        return read(path)

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.rstrip() + '\n')
        self.pages.add(path)

    def link(self, page, target, label=None, image=False):
        target = target.resolve()
        if target.suffix.lower() == '.pdf' and target.is_file():
            digest = sha(target)
            record = self.output / 'assets' / f'{target.stem}-{digest[:12]}.md'
            self.inputs[str(target.relative_to(self.root))] = digest
            lines = [f'# {target.name} — source record',
                     'The Files app supports text and raster images. The original PDF is retained locally; its rendered schematic pages are available below.',
                     f'Original ASS-relative path: `{target.relative_to(self.root)}`.',
                     f'SHA-256: `{digest}`.', '## Rendered schematic pages']
            for preview in self.pdf_previews.get(target, []):
                lines += [self.link(record, preview, preview.name, image=True)]
            self.write(record, markdown(lines))
            return self.link(page, record, (label or target.name) + ' — source record and images')
        self.links.append((page, target, image))
        url = quote(os.path.relpath(target, page.parent), safe='/')
        label = cell(label or target.name).replace('[', '\\[').replace(']', '\\]')
        return f'{"!" if image else ""}[{label}]({url})'

    def resolve(self, value):
        path = Path(value)
        return path if path.is_absolute() else self.root / path

    def images(self, gold, row=None):
        review = gold.get('schematic_review', {})
        images = [self.resolve(x['path']) for x in review.get('images', [])]
        images += [self.resolve(x) for x in review.get('rendered_pages', [])]
        if review.get('preview'):
            images.append(self.resolve(review['preview']))
        assets = [self.resolve(x) for x in review.get('assets', [])]
        assets += [self.resolve(x) for x in (row or {}).get('schematics', [])]
        supplement = self.visuals.get(gold.get('case'), self.visuals.get((row or {}).get('first12_case'), {}))
        if supplement.get('replace_images'):
            images = []
        images += [self.resolve(x) for x in supplement.get('images', [])]
        assets += [self.resolve(x) for x in supplement.get('assets', [])]
        images += [x for x in assets if x.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp')]
        return list(dict.fromkeys(images)), list(dict.fromkeys(assets))

    def expectations(self, page, gold):
        lines = ['## Expected outcomes',
                 'These frozen model-authored expectations may contain mistakes. They are not human acceptance or simulated electrical results.',
                 f"Rubric: `{gold.get('rubric_version', 'historical mechanism rubric')}`. "
                 f"Author: `{json.dumps(gold.get('reviewer', 'historical model review'))}`."]
        if gold.get('reference_explanation'):
            lines += ['### Reference explanation', gold['reference_explanation']]
        for i, mechanism in enumerate(gold.get('mechanisms', gold.get('expectations', [])), 1):
            if isinstance(mechanism, str):
                lines += [f'### E{i:02d}', mechanism]
                continue
            lines += [f"### {mechanism['id']}",
                      f"Dimension: **{mechanism.get('dimension', 'historical operation')}**; "
                      f"mandatory: **{mechanism.get('mandatory', 'unspecified')}**.",
                      mechanism['expectation']]
            if mechanism.get('anchors'):
                lines += ['Literal terminal witnesses:', fence(mechanism['anchors'])]
        for key in ('scoring', 'critical_error_policy', 'input_qualifications', 'operative_parameter_bindings'):
            if gold.get(key):
                lines += [f'### {key.replace("_", " ").capitalize()}',
                          fence(gold[key]) if isinstance(gold[key], dict) else str(gold[key])]
        if gold.get('oracle'):
            lines += ['### Oracle intervention supplied to the oracle strategy',
                      'This is an authored input intervention, not an independent validation of the expected outcomes.',
                      fence(gold['oracle'])]
        return lines

    def run_page(self, page, identity, output, audit, status, source, judgment=None, input_path=None, case_page=None, review_index='INDEX.md'):
        lines = [f'# {identity}', self.link(page, self.output / review_index, 'Review index'),
                 f'Run status: **{status}**.',
                 '## Final Luna answer']
        if case_page:
            lines.insert(2, self.link(page, case_page, 'Case: source, schematics, expectations and other strategies'))
        if output is None:
            lines += ['No completed final answer is retained yet. Regenerate this report after the runner advances.']
        else:
            if isinstance(output, str):
                raw = output
                try:
                    clean = output.strip()
                    if clean.startswith('```'):
                        clean = clean.split('\n', 1)[1].rsplit('```', 1)[0]
                    output = json.loads(clean)
                except (ValueError, IndexError):
                    output = raw
            if isinstance(output, dict):
                if output.get('explanation'):
                    lines += ['### Explanation', str(output['explanation'])]
                for key, value in output.items():
                    if key != 'explanation':
                        lines += [f'### {key.replace("_", " ").capitalize()}', fence(value)]
            else:
                lines += [fence(output, 'text')]
        if input_path:
            lines += ['## Supplied input', self.link(page, input_path, 'Frozen strategy input')]
        lines += ['## Audit summary', fence({k: audit[k] for k in (
            'valid', 'contexts', 'tool_calls', 'input_only', 'unexpected_user_messages',
            'skills_catalog_entries', 'effective_prompt_sha256', 'exit_code',
            'usage', 'duration_seconds') if k in audit})]
        if source:
            lines += [self.link(page, source, 'Retained final-answer source')]
        if judgment:
            lines += ['## Historical model judgment — provisional',
                      'This score uses the historical frozen rubric. It does not establish the newer operation/use requirements, and may inherit errors in the expectations.',
                      fence(judgment)]
        else:
            lines += ['## Semantic judgment',
                      'Not run against these proposed expectations. Review the answer and source directly.']
        self.write(page, markdown(lines))

    def native(self, suite):
        planned = self.load(suite / 'subjects.json')['evals']
        skill = (suite / 'circuit-understanding/SKILL.md').read_text().split('---', 2)[2].strip()
        records = {}
        for meta in sorted(suite.glob('subjects-*/**/run_meta.json')):
            if not (meta.parent / 'audit.json').exists():
                continue
            identity = read(meta)['eval_id']
            if identity in records:
                raise ValueError(f'Duplicate native trial: {identity}')
            records[identity] = meta.parent
        unknown = set(records) - {trial['id'] for trial in planned}
        if unknown:
            raise ValueError(f'Unplanned native trials: {sorted(unknown)}')
        rows = []
        for trial in planned:
            identity = trial['id']
            case, arm, rep = identity.split('__')
            output, audit, source, status = None, {}, None, 'pending'
            if identity in records:
                directory = records[identity]
                audit = self.load(directory / 'audit.json')
                source = directory / 'outputs/output.txt'
                if source.exists():
                    output = source.read_text().strip()
                    self.inputs[str(source.relative_to(self.root))] = sha(source)
                effective = '<CIRCUIT_UNDERSTANDING_SKILL>\n' + skill + '\n</CIRCUIT_UNDERSTANDING_SKILL>\n\n' + trial['prompt']
                valid = (audit.get('valid') and audit.get('contexts') and
                         all(c.get('model') == 'gpt-6-luna' and c.get('effort') == 'medium' for c in audit['contexts']) and
                         audit.get('effective_prompt_sha256') == hashlib.sha256(effective.encode()).hexdigest())
                status = 'completed; isolation and frozen-input audit passed' if valid and output else 'failed or unaudited'
            self.counts[status.split(';')[0]] += 1
            explanation = None
            if output:
                clean = output
                if clean.startswith('```'):
                    clean = clean.split('\n', 1)[1].rsplit('```', 1)[0]
                try:
                    parsed = json.loads(clean)
                    if isinstance(parsed, dict):
                        explanation = parsed.get('explanation')
                except ValueError:
                    self.counts['invalid_json'] += 1
                    status += '; final JSON format invalid (raw answer retained)'
            page = self.output / 'runs' / f'ldo--{identity}.md'
            self.run_page(page, identity, output, audit, status, source,
                          input_path=suite / 'inputs' / case / f'{arm}.txt',
                          case_page=self.output / 'cases' / f'ldo--{case}.md',
                          review_index='SELECTED-LDOS.md')
            rows.append(dict(case=case, arm=arm, rep=rep, page=page, status=status, judgment=None, explanation=explanation))
        return rows

    def case(self, group, case, gold_path, rows, source, row=None, inputs=None):
        gold = self.load(gold_path)
        source_digest = sha(source)
        if gold.get('source_sha256') and source_digest != gold['source_sha256']:
            raise ValueError(f'Review source differs from frozen gold: {case}')
        self.inputs[str(source.relative_to(self.root))] = source_digest
        page = self.output / 'cases' / f'{group}--{case}.md'
        self.case_paths[(group, case)] = page
        self.case_gold[(group, case)] = gold
        images, assets = self.images(gold, row)
        for asset in assets:
            if asset.suffix.lower() == '.pdf':
                self.pdf_previews[asset.resolve()] = images
        for visual in set(images + assets):
            digest = sha(visual)
            relative = str(visual.relative_to(self.root))
            expected = gold.get('reviewed_input_sha256', {}).get(relative)
            if expected and digest != expected:
                raise ValueError(f'Review visual changed since expectation authoring: {relative}')
            self.inputs[relative] = digest
        review_index = 'SELECTED-LDOS.md' if group == 'ldo' else 'INDEX.md'
        lines = [f'# {case}', self.link(page, self.output / review_index, 'Review index'),
                 '[Netlist](#source-netlist) · [Schematics](#schematics-and-visual-qualifications) · '
                 '[Luna outcomes](#luna-outcomes-by-strategy) · [Expected outcomes](#expected-outcomes) · [Review notes](#human-review)',
                 f'Evaluation context: **{group}**. Scope: `{gold.get("scope", gold.get("provenance", {}).get("scope", "historical/synthetic"))}`.',
                 self.link(page, gold_path, 'Frozen expected-outcomes JSON'),
                 '## Source netlist', self.link(page, source, 'Open source netlist'),
                 f'SHA-256: `{source_digest}`.', fence(source.read_text(), 'spice')]
        if gold.get('source'):
            lines += [self.link(page, self.resolve(gold['source']), 'Corpus original; frozen copy shown above')]
        if gold.get('provenance'):
            lines += ['### Source provenance', fence(gold['provenance'])]
            for key in ('source', 'parameters'):
                value = gold['provenance'].get(key)
                if value and self.resolve(value).is_file():
                    lines += [self.link(page, self.resolve(value), 'Retained ' + key)]
        adapter = gold.get('input_adapter', {})
        extras = adapter.get('sources', []) + adapter.get('evidence_sources', [])
        if adapter.get('ports_source'):
            extras.append(adapter['ports_source'])
        if adapter:
            lines += ['### Input adaptation and boundary', fence(adapter)]
        for extra in dict.fromkeys(extras):
            lines += [self.link(page, self.resolve(extra))]
        lines += ['## Schematics and visual qualifications']
        if gold.get('schematic_review'):
            lines += [fence(gold['schematic_review'])]
        supplement = self.visuals.get(case, {})
        if supplement:
            lines += ['### Additional visual inventory for this human review',
                      supplement['qualification'], fence(supplement.get('provenance', []))]
        if not images:
            lines += ['No matched raster schematic is retained for this evaluation scope.'
                      if not assets else 'Original schematic assets are linked below; no complete raster rendering is retained.']
        for image in images:
            lines += [f'### {image.name}', self.link(page, image, image.name, image=True),
                      self.link(page, image, 'Open full-size image')]
        for asset in assets:
            if asset not in images:
                lines += [self.link(page, asset, 'Original schematic: ' + asset.name)]
        lines += ['## Luna outcomes by strategy',
                  '| Strategy | Repeat / group | Status | Final answer | Historical score |',
                  '| --- | --- | --- | --- | --- |']
        for trial in sorted(rows, key=lambda r: (r['arm'], str(r['rep']))):
            judgment = trial.get('judgment') or {}
            score = judgment.get('understanding_score_100', '—')
            lines += [f"| {cell(trial['arm'])} | {cell(trial['rep'])} | {cell(trial['status'])} | "
                      f"{self.link(page, trial['page'], 'Read answer')} | {score} |"]
        if inputs:
            lines += ['### Strategy input files']
            lines += [self.link(page, p, p.name) for p in sorted(inputs) if p.is_file()]
        summaries = [r for r in rows if r.get('rep') == 'r1' and r.get('explanation')]
        if summaries:
            lines += ['### First-repeat explanations side by side',
                      'These are the ungraded Luna explanation fields. Full structured answers and all three repeats are linked above.']
            lines += ['| Strategy | Luna explanation |', '| --- | --- |']
            lines += [f"| {cell(r['arm'])} | {cell(r['explanation'])} |" for r in sorted(summaries, key=lambda r: r['arm'])]
        lines += self.expectations(page, gold)
        lines += ['## Human review',
                  'Use the Files viewer’s Notes overlay to record a questionable expectation ID, '
                  'the literal netlist or schematic evidence, and a proposed correction. '
                  'Annotations do not modify frozen gold. Regenerating this report preserves overlay files.']
        self.write(page, markdown(lines))
        return dict(group=group, case=case, page=page, images=len(images),
                    expectations=len(gold.get('mechanisms', gold.get('expectations', []))),
                    runs=len(rows), completed=sum(r['status'].startswith('completed') for r in rows),
                    source=source, row=row, cohort=('initial 12' if row and row.get('first12_case') else 'additional 20') if group == 'ldo' else 'historical')

    def matrix(self, matrix, selected):
        columns, rows = matrix['feature_columns'], matrix['rows']
        index = self.output / 'matrix' / 'INDEX.md'
        lines = ['# LDO understanding feature matrix', self.link(index, self.output / 'INDEX.md', 'Evaluation review'),
                 f'All **{len(rows)} corpus cards**, **{len(columns)} features**. Cards include derivatives; they are not independent circuit topologies.',
                 'This source-only matrix precedes selection and expectation authoring. A wiring candidate is not a demonstrated mechanism. Unknown is not absent.',
                 self.link(index, self.output / 'matrix' / 'SELECTED.md', 'Selected 32 cases — feature comparison and evidence'),
                 self.link(index, self.output / 'matrix' / 'selected-with-links.csv', 'Selected cases CSV with review and source URLs'),
                 '## Evidence bases', fence(matrix['evidence_basis']), '## All cards, paginated']
        csv_rows = []
        selected_lines = ['# Selected LDO feature matrix',
                          self.link(self.output / 'matrix/SELECTED.md', self.output / 'SELECTED-LDOS.md', 'Selected LDO review index'),
                          'Full feature values and evidence are on each linked card. Unknown values remain explicit.',
                          '| Case | Source family | Feature card | Evaluation review | ' + ' | '.join(columns) + ' |',
                          '| --- | --- | --- | --- | ' + ' | '.join('---' for _ in columns) + ' |']
        batch = 40
        for start in range(0, len(rows), batch):
            page = self.output / 'matrix' / f'cards-{start + 1:04d}-{min(start + batch, len(rows)):04d}.md'
            lines += [self.link(index, page, f'Cards {start + 1}–{min(start + batch, len(rows))}')]
            csv_path = page.with_suffix('.csv')
            table = [f'# LDO cards {start + 1}–{min(start + batch, len(rows))}', self.link(page, index, 'Matrix index'),
                     self.link(page, csv_path, 'These cards as CSV with full values and URLs'),
                     'Cells show a short value and evidence basis. Open a card for every full value and evidence link.',
                     '| Card | Availability | ' + ' | '.join(columns) + ' |',
                     '| --- | --- | ' + ' | '.join('---' for _ in columns) + ' |']
            for row in rows[start:start + batch]:
                identity = row['corpus_id']
                card = self.output / 'matrix' / 'cards' / f'{quote(identity, safe="_-.")}.md'
                match = selected.get(identity)
                detail = [f'# {identity}', self.link(card, index, 'Feature matrix'),
                          f"Source family: **{row['source_package']}**; availability: **{row['availability']}**.",
                          '## Lineage and provenance', fence(row.get('lineage', {})), fence(row.get('provenance', {}))]
                if match:
                    detail += [self.link(card, match['page'], 'Selected evaluation case')]
                detail += ['## Source files and schematic assets']
                for source in dict.fromkeys(row.get('sources', []) + row.get('schematics', [])):
                    detail += [self.link(card, self.resolve(source))]
                supplement = self.visuals.get(match['case'] if match else row.get('first12_case'), {})
                if supplement:
                    detail += ['### Additional schematic inventory (not in the frozen matrix)', supplement['qualification']]
                    detail += [self.link(card, self.resolve(p)) for p in supplement.get('assets', []) + supplement.get('images', [])]
                values = []
                export = {'corpus_id': identity, 'source_package': row['source_package'],
                          'availability': row['availability'], 'review_url': self.library_url(match['page']) if match else '',
                          'feature_url': self.library_url(card),
                          'source_urls': ' ; '.join(self.library_url(self.resolve(s)) for s in row.get('sources', []))}
                for feature in columns:
                    data = row['features'][feature]
                    detail += [f'## {feature}', f"Evidence basis: **{data['basis']}**.", fence(data['value'])]
                    for evidence in data.get('evidence', []):
                        if isinstance(evidence, str) and self.resolve(evidence).exists():
                            detail += [self.link(card, self.resolve(evidence))]
                        else:
                            detail += [fence(evidence, 'text')]
                    short = cell(data['value'])
                    values += [short[:90] + ('…' if len(short) > 90 else '') + ' / ' + data['basis']]
                    export[feature] = json.dumps(data['value'], ensure_ascii=False)
                    export[feature + '_basis'] = data['basis']
                self.write(card, markdown(detail))
                if match:
                    selected_lines += [f"| {cell(match['case'])} | {row['source_package']} | "
                                       f"{self.link(self.output / 'matrix/SELECTED.md', card, 'Full evidence')} | "
                                       f"{self.link(self.output / 'matrix/SELECTED.md', match['page'], 'Review')} | " + ' | '.join(values) + ' |']
                table += [f"| {self.link(page, card, identity)} | {row['availability']} | " + ' | '.join(values) + ' |']
                csv_rows.append(export)
            self.write(page, markdown(table))
            with csv_path.open('w', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=list(csv_rows[0]))
                writer.writeheader()
                writer.writerows(csv_rows[start:start + batch])
        self.write(index, markdown(lines))
        self.write(self.output / 'matrix/SELECTED.md', markdown(selected_lines))
        with (self.output / 'matrix/selected-with-links.csv').open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(csv_rows[0]))
            writer.writeheader()
            writer.writerows(r for r in csv_rows if r['review_url'])

    def library_url(self, path):
        return 'https://servedgui.spasyc.com/ass-library/index.html#view=files&path=' + quote(str(path.relative_to(self.root)), safe='/')

    def selected_ldos(self, cases, trials):
        page = self.output / 'SELECTED-LDOS.md'
        selected = [item for item in cases if item['group'] == 'ldo']
        lines = ['# Selected LDOs — human review',
                 f"**{len(selected)} selected LDOs**: the initial 12 and the additional 20. "
                 f"**{sum(item['completed'] for item in selected)}/{len(trials)} Luna answers completed and audited**, "
                 f"covering four strategies with three repeats each. "
                 f"**{sum(item['expectations'] for item in selected)} proposed expectations**.",
                 self.link(page, self.output / 'matrix/SELECTED.md', 'Compare the selected LDOs across all 19 understanding features'),
                 self.link(page, self.output / 'matrix/selected-with-links.csv', 'Selected feature matrix CSV with review and source links'),
                 '## Review a case',
                 'Each case brings together its frozen netlist, available schematic images and their qualifications, all twelve Luna answers, and expected mechanisms with terminal witnesses. Use Files Notes to record the expectation ID, the suspected mistake, source evidence and a proposed correction.',
                 '**Expected outcomes are model-authored proposals awaiting human review.** Netlist wiring is the literal authority; no simulation qualification is implied. Semantic judging against these expectations has not been run.',
                 'Raster counts include alternate drawings and explicitly partial previews; open the case for their qualifications. A zero means no matched raster schematic is retained for this evaluation scope.',
                 '## Strategies',
                 '| Strategy | Information supplied |', '| --- | --- |',
                 '| carrier | Source-preserving connectivity and parameter carrier. |',
                 '| automatic | Carrier plus automatically recognized block/interface/relation findings. |',
                 '| oracle | Carrier plus an independently authored, fallible block/interface/relation intervention. |',
                 '| full | Original SPICE carrier plus all serialized decomposition tags. |',
                 'Exact frozen inputs are linked on each case and answer page. Luna ran with medium reasoning and text-only inputs; schematics support this human review.']
        invalid = [trial for trial in trials if 'JSON format invalid' in trial['status']]
        if invalid:
            lines += ['## Answers with formatting issues',
                      'The original final text remains available; no answer was repaired or repeated.']
            lines += [self.link(page, trial['page'], trial['page'].stem.removeprefix('ldo--')) for trial in invalid]
        for cohort, title in [('initial 12', 'Initial 12'), ('additional 20', 'Additional 20')]:
            lines += [f'## {title}',
                      '| Case / review | Source family | Netlist | Feature evidence | Raster diagrams | Expectations | Completed / planned |',
                      '| --- | --- | --- | --- | --- | --- | --- |']
            for item in selected:
                if item['cohort'] != cohort:
                    continue
                row = item['row']
                card = self.output / 'matrix/cards' / f'{quote(row["corpus_id"], safe="_-.")}.md'
                lines += [f"| {self.link(page, item['page'], item['case'])} | {cell(row['source_package'])} | "
                          f"{self.link(page, item['source'], 'Netlist')} | {self.link(page, card, 'Evidence')} | "
                          f"{item['images']} | {item['expectations']} | {item['completed']} / {item['runs']} |"]
        lines += ['## Broader context',
                  self.link(page, self.output / 'INDEX.md', 'Full evaluation archive, historical pilots and corpus inventory')]
        self.write(page, markdown(lines))

    def build(self, expanded, complex_pilot, pilot):
        suite = expanded / 'suite'
        freeze = self.load(suite / 'matrix-freeze.json')
        for relative, expected in freeze['files'].items():
            if sha(suite / relative) != expected:
                raise ValueError(f'Frozen suite input changed: {relative}')
        matrix = self.load(expanded / 'matrix/matrix.json')
        by_id = {r['corpus_id']: r for r in matrix['rows']}
        first = {r['first12_case']: r for r in matrix['rows'] if r.get('first12_case')}
        trials = self.native(suite)
        cases, selected = [], {}
        for gold_path in sorted((suite / 'gold').glob('*.json')):
            gold = read(gold_path)
            case = gold['case']
            row = by_id.get(gold['corpus_id'], first.get(case))
            item = self.case('ldo', case, gold_path, [r for r in trials if r['case'] == case],
                             suite / 'inputs' / case / 'source.spice', row, (suite / 'inputs' / case).glob('*.txt'))
            cases.append(item)
            if row:
                selected[row['corpus_id']] = item
        if len(selected) != 32:
            raise ValueError(f'Expected 32 matched selected cards, got {len(selected)}')
        historical = self.load(complex_pilot / 'results.json')['trials']
        old = self.load(pilot / 'judged-trials.json') + self.load(pilot / 'followup-judged-trials.json')
        for group, base, records in [('complex', complex_pilot, historical), ('pilot', pilot, old)]:
            rows = []
            repeats = Counter()
            for i, trial in enumerate(records, 1):
                identity = trial['id']
                page = self.output / 'runs' / f'{group}--{i:03d}--{identity}.md'
                status = 'completed; historical audit passed' if trial['audit'].get('valid') else 'failed or unaudited'
                source = base / 'trials' / identity / 'answer.json' if group == 'complex' else None
                self.run_page(page, identity, trial['output'], trial['audit'], status,
                              source if source and source.exists() else None, trial.get('judgment'),
                              case_page=self.output / 'cases' / f"{group}--{trial['case']}.md")
                arm = trial.get('arm', trial.get('condition'))
                repeats[(trial['case'], arm, trial.get('group'))] += 1
                rep = trial.get('rep', f"{trial.get('group', 'historical')} / repeat {repeats[(trial['case'], arm, trial.get('group'))]}")
                rows.append(dict(case=trial['case'], arm=arm,
                                 rep=rep, page=page,
                                 status=status, judgment=trial.get('judgment')))
            for gold_path in sorted((base / 'gold').glob('*.json')):
                gold = read(gold_path)
                case = gold['case']
                source = self.output / 'sources' / f'{group}--{case}.spice'
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_text(gold['source_spice'])
                cases.append(self.case(group, case, gold_path, [r for r in rows if r['case'] == case],
                                       source, inputs=(base / 'inputs' / case).glob('*.txt')))
        self.matrix(matrix, selected)
        self.selected_ldos(cases, trials)
        index = self.output / 'INDEX.md'
        now = datetime.now(timezone.utc).isoformat()
        lines = ['# Circuit understanding — human review',
                 self.link(index, self.output / 'SELECTED-LDOS.md', 'Start here: review only the 32 selected LDOs'),
                 f'Generated {now}. **{len(cases)} evaluation case contexts**: 32 current LDO cases, 2 complex amplifier cases, 6 earlier pilot cases. Overlapping circuits retain their distinct frozen inputs and rubrics. The original 12 LDOs are included within the 32, not duplicated.',
                 '**Expected outcomes are model-authored proposals awaiting human review.** Netlist wiring is the literal authority; diagrams can reveal disagreements but must not silently repair the deck. No simulation qualification is implied.',
                 f"Current LDO runs: **{self.counts['completed']}/384 completed and audited**, "
                 f"**{self.counts['pending']} pending**, **{self.counts['failed or unaudited']} failed or unaudited**. "
                 f"Final answers with invalid JSON formatting: **{self.counts['invalid_json']}**; their raw text is retained for review. "
                 'Luna model: `gpt-6-luna`, reasoning: `medium`, three repeats per strategy. Semantic judging of the current LDO expectations has not been run.',
                 self.link(index, self.output / 'matrix/INDEX.md', 'All 965 LDO cards × 19 understanding features'),
                 self.link(index, self.output / 'matrix/SELECTED.md', 'Selected 32 — feature matrix and case links'),
                 self.link(index, self.output / 'matrix/selected-with-links.csv', 'Selected feature matrix CSV with working review/source URLs'),
                 '## How to review',
                 'Open a case to see the raw netlist, available diagrams, every strategy/repeat answer, and each expected mechanism with terminal witnesses. Use Notes to annotate a specific expectation ID and proposed correction. Frozen gold, inputs and answers are not rewritten by this report.',
                 '## Current strategies',
                 '| Strategy | Information supplied |\n| --- | --- |\n'
                 '| carrier | Full source-preserving connectivity/parameter carrier. |\n'
                 '| automatic | Same carrier plus automatically recognized block/interface/relation findings. |\n'
                 '| oracle | Same carrier plus independently authored block/interface/relation intervention. This intervention is also fallible. |\n'
                 '| full | Original SPICE carrier plus all serialized decomposition tags. |',
                 'The case pages link the exact frozen strategy files. Schematics support human review and expectation authoring; the Luna subject tasks remain text-only. Historical pilots use their original format names and judgments. Their scores are not comparable to the newer operation/use rubric.',
                 '## Evaluation cases',
                 '| Context / selection | Case / review | Source netlist | Raster diagrams | Expectations | Completed / planned |',
                 '| --- | --- | --- | --- | --- | --- |']
        for item in cases:
            lines += [f"| {item['group']} / {item['cohort']} | {self.link(index, item['page'], item['case'])} | "
                      f"{self.link(index, item['source'], 'Netlist')} | {item['images']} | {item['expectations']} | "
                      f"{item['completed']} / {item['runs']} |"]
        lines += ['## Provenance and regeneration',
                  self.link(index, expanded / 'PROTOCOL.md', 'Current LDO protocol'),
                  self.link(index, suite / 'source-freeze.json', 'Frozen source and rubric metadata'),
                  self.link(index, complex_pilot / 'REPORT.md', 'Complex pilot report'),
                  'Zero run counters in preparation-time preflight/verification files describe the original freeze. Current counts above come from retained native audit records.',
                  'This is a generated snapshot. Rerun `scripts/circuit_understanding_review.py` with the same input directories to refresh completed runs. The generator reads only final answers and safe audit fields from native runs; private sessions and credentials are excluded.']
        if (self.output / 'manifest.json').is_file():
            lines += [self.link(index, self.output / 'manifest.json', 'Report manifest and evidence hashes')]
        if (self.output / 'run-completion.json').is_file():
            lines += [self.link(index, self.output / 'run-completion.json', 'Completed subject-run inventory')]
        if (self.output / 'link-verification.json').is_file() and not read(self.output / 'link-verification.json')['errors']:
            lines += [self.link(index, self.output / 'link-verification.json', 'Live Files API link verification')]
        self.write(index, markdown(lines))
        missing = [(str(p), str(t)) for p, t, _ in self.links if not t.is_file()]
        oversized = [str(p) for p in self.pages | {t for _, t, _ in self.links}
                     if p.is_file() and p.suffix.lower() in ('.md', '.json', '.txt', '.csv', '.spice', '.cir', '.sp')
                     and p.stat().st_size > 1024 * 1024]
        if missing or oversized:
            raise ValueError(f'Unreviewable links/pages: missing={missing[:20]}, oversized={oversized}')
        manifest = dict(schema='circuit-understanding-human-review/v1', generated_at=now,
                        case_contexts=len(cases), current_ldo_runs=dict(self.counts),
                        historical_runs=len(historical) + len(old), matrix_cards=len(matrix['rows']),
                        selected_cards=len(selected), generated_pages=len(self.pages),
                        checked_local_links=len(self.links), broken_local_links=0,
                        largest_page_bytes=max(p.stat().st_size for p in self.pages),
                        input_sha256=self.inputs)
        (self.output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        print(json.dumps({k: v for k, v in manifest.items() if k != 'input_sha256'}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--expanded', type=Path, required=True)
    parser.add_argument('--complex-pilot', type=Path, required=True)
    parser.add_argument('--pilot', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--supplementary-visuals', type=Path, help='Explicit local asset inventory added after the frozen matrix')
    args = parser.parse_args()
    Review(args.root, args.output, args.supplementary_visuals).build(args.expanded.resolve(), args.complex_pilot.resolve(), args.pilot.resolve())


if __name__ == '__main__':
    main()
