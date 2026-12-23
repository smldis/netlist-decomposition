#!/usr/bin/env python3
"""Render retained Xschem drawings with real symbols and inspectable provenance.

Only renders; does not netlist, simulate, modify sources or infer missing symbols.
Supply library roots in lookup order, including the standard devices directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tcl_word(value):
    text = str(value)
    for old, new in [('\\', '\\\\'), ('"', '\\"'), ('$', '\\$'), ('[', '\\['), ('\n', '\\n'), ('\r', '\\r')]:
        text = text.replace(old, new)
    return '"' + text + '"'


def render(source, output, libraries, xschem, rasterizer, width):
    source, output = source.resolve(), output.resolve()
    libraries = [path.resolve() for path in libraries]
    original_digest = digest(source)
    text = source.read_text()
    references = re.findall(r'^C\s+\{([^}]+)\}', text, re.M)
    if not references:
        raise ValueError('No Xschem component references found')
    symbols = {}
    for reference in sorted(set(references)):
        candidates = [source.parent / reference] + [root / reference for root in libraries]
        resolved = next((path.resolve() for path in candidates if path.is_file()), None)
        if resolved is None:
            raise ValueError(f'Missing symbol: {reference}')
        symbols[reference] = {'path': str(resolved), 'sha256': digest(resolved)}
    output.parent.mkdir(parents=True, exist_ok=True)
    svg, png = output.with_suffix('.svg'), output.with_suffix('.png')
    with tempfile.TemporaryDirectory(prefix='xschem-review-') as temporary:
        temporary = Path(temporary)
        rc, script, audit = [temporary / name for name in ('xschemrc', 'render.tcl', 'audit.txt')]
        fresh_svg, fresh_png = temporary / 'rendered.svg', temporary / 'rendered.png'
        rc.write_text('set XSCHEM_LIBRARY_PATH ' + tcl_word(':'.join(map(str, libraries))) + '\n')
        # Set colors after startup: Xschem initializes its palette after the rcfile.
        # Explicit print runs after loading; early --svg can produce a blank export.
        script.write_text('\n'.join([
            'set svg_colors {0xFFFFFF 0x006B5A 0x555555 0x555555 0x111111 0x885522 0x0044AA 0x992244 0x555555 0x777777 0xAA2244 0x777777 0x777777 0x0055AA 0x555555 0x777777 0x555555 0x777777 0x777777 0x777777 0x777777 0x777777}',
            'set svg_font_name {DejaVu Sans}', 'set draw_grid 0',
            # Initialize junction radius in headless mode before freezing line width.
            'xschem set cadsnap 10',
            'set f [open ' + tcl_word(audit) + ' w]',
            'puts $f "instances=[xschem get instances]"',
            'puts $f "symbols=[xschem get symbols]"',
            'foreach symbol [xschem symbols] {',
            '  lassign $symbol index name',
            '  if {[xschem getprop symbol $name type] eq "missing"} {error "Unresolved symbol: $name"}',
            '}', 'close $f', 'xschem line_width 1', 'xschem set change_lw 0',
            'lassign [xschem get bbox] x1 y1 x2 y2',
            'xschem print svg ' + tcl_word(fresh_svg) + ' 0 0 [expr {$x1-80}] [expr {$y1-100}] [expr {$x2+80}] [expr {$y2+80}]',
        ]) + '\n')
        command = [str(xschem), '-x', '-r', '-q', '--rcfile', str(rc), '--script', str(script), str(source)]
        result = subprocess.run(command, cwd=temporary, capture_output=True, text=True, timeout=60)
        if result.returncode or not fresh_svg.is_file() or not audit.is_file():
            raise ValueError(f'Xschem render failed: {result.stdout}\n{result.stderr}')
        native = dict(line.split('=', 1) for line in audit.read_text().splitlines())
        if int(native['instances']) != len(references) or int(native['symbols']) != len(symbols):
            raise ValueError(f'Loaded component/symbol counts differ: {native}')
        xml = ET.parse(fresh_svg).getroot()
        graphics = sum(element.tag.rsplit('}', 1)[-1] in ('path', 'line', 'polygon', 'polyline', 'circle')
                       for element in xml.iter())
        if graphics <= len(references) or 'MISSING SYMBOL' in fresh_svg.read_text():
            raise ValueError('Blank or unresolved schematic export')
        subprocess.run([str(rasterizer), '--background-color=white', f'--width={width}',
                        '-o', str(fresh_png), str(fresh_svg)], check=True, timeout=60)
        svg.write_bytes(fresh_svg.read_bytes())
        png.write_bytes(fresh_png.read_bytes())
    if digest(source) != original_digest:
        raise ValueError('Source changed during rendering')
    record = {'source': str(source), 'source_sha256': original_digest,
              'svg': str(svg), 'svg_sha256': digest(svg),
              'raster': str(png), 'raster_sha256': digest(png),
              'method': 'Native Xschem SVG export with resolved symbol geometry; rsvg-convert rasterization, white background and dark strokes. Source coordinates, rotations, labels and wiring unchanged.',
              'instances': int(native['instances']), 'unique_symbols': int(native['symbols']),
              'svg_graphics': graphics, 'symbols': symbols,
              'xschem_binary_sha256': digest(xschem),
              'renderer_sha256': digest(Path(__file__)),
              'qualification': 'Visual rendering only; not a netlist-equivalence or electrical qualification.'}
    output.with_suffix('.json').write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps({key: record[key] for key in ('source', 'raster', 'instances', 'unique_symbols', 'svg_graphics')}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='Output stem for SVG, PNG and provenance JSON')
    parser.add_argument('--library', type=Path, action='append', required=True)
    parser.add_argument('--xschem', type=Path, required=True)
    parser.add_argument('--rasterizer', type=Path, default=Path('/usr/bin/rsvg-convert'))
    parser.add_argument('--width', type=int, default=2800)
    args = parser.parse_args()
    render(args.source, args.output, args.library, args.xschem, args.rasterizer, args.width)


if __name__ == '__main__':
    main()
