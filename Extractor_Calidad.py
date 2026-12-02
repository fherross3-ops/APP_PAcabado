#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EXTRACTOR DE CALIDAD - Revisión
Lee los PDFs produccion_*.pdf (revision_informe_produccion.php) y genera CSVs
limpios con la clasificación 1ra / GTM / 2da / 6ta por referencia y por turno.

Uso:
    python extractor_calidad.py --root . --out calidad_csv
"""

import argparse
import csv
import re
import sys
from pathlib import Path

try:
    import pdfplumber
except ImportError:
    print("❌ Falta pdfplumber. Instala con: pip install pdfplumber")
    sys.exit(1)


# ============================================================
# UTILIDADES
# ============================================================
def calidad_texto(texto: str) -> str:
    if not texto or not texto.strip():
        return 'vacio'
    total = len(texto)
    utiles = sum(1 for c in texto if c.isalnum() or c.isspace())
    ratio = utiles / total if total > 0 else 0
    if ratio >= 0.55: return 'ok'
    if ratio >= 0.30: return 'sospechoso'
    return 'ilegible'


def extract_lines(page) -> list:
    """Agrupa palabras por línea (Y consistente) y las une con espacios."""
    try:
        words = page.extract_words(x_tolerance=2, y_tolerance=3, keep_blank_chars=False)
    except Exception:
        return []
    if not words:
        return []

    words_sorted = sorted(words, key=lambda w: (w['top'], w['x0']))

    lines = []
    current = []
    y_threshold = 3

    for w in words_sorted:
        if current and abs(w['top'] - current[-1]['top']) > y_threshold:
            lines.append(current)
            current = [w]
        else:
            current.append(w)
    if current:
        lines.append(current)

    result = []
    for line in lines:
        line_sorted = sorted(line, key=lambda w: w['x0'])
        result.append(' '.join(w['text'] for w in line_sorted))
    return result


def extraer_numeros(texto) -> list:
    """Extrae floats del texto. Devuelve [] si el texto es None o vacío."""
    if not texto:
        return []
    return [float(m) for m in re.findall(r'\d+(?:\.\d+)?', texto)]


# ============================================================
# PARSEO DE CATEGORÍAS
# ============================================================
ALIAS = {
    '1ra': ['1ra', '1a', '1era', 'primera'],
    'GTM': ['GTM', 'gtm'],
    '2da': ['2da', '2a', '2nda', 'segunda'],
    '6ta': ['6ta', '6a', '6tta', 'sexta'],
}

SIGUIENTE_RE = (
    r'(?:'
    r'1ra|1a|1era|primera|'
    r'GTM|gtm|'
    r'2da|2a|2nda|segunda|'
    r'6ta|6a|6tta|sexta|'
    r'Totales?\b|\bTotal\s*General'
    r')'
)


def buscar_categoria(bloque: str, categoria: str) -> list:
    """Devuelve la lista de números que siguen al keyword de la categoría."""
    aliases = ALIAS.get(categoria, [categoria])
    alias_re = '|'.join(re.escape(a) for a in aliases)

    # ⚠️ FIX: (?:alias_re) — sin el grupo no capturador las alternancias
    # rompen el regex a nivel raíz y m.group(1) devuelve None.
    pattern = (
        rf'(?<![A-Za-z])(?:{alias_re})(?![A-Za-z])'
        rf'\s*([\d.\s]*?)'
        rf'(?={SIGUIENTE_RE}|$)'
    )

    m = re.search(pattern, bloque, re.IGNORECASE | re.DOTALL)
    if not m:
        return []
    return extraer_numeros(m.group(1) or '')


def interpretar_categoria(nums):
    """
    Regla: en categorías, el último número es el % y el penúltimo el total.
    Los anteriores son por turno.

      [1595, 4120, 5715, 82.6]  → turnos=[1595,4120], total=5715, pct=82.6
      [5715, 82.6]               → turnos=[], total=5715, pct=82.6
      [5715]                     → turnos=[], total=5715, pct=None
      []                         → turnos=[], total=0, pct=None
    """
    if not nums:
        return {'turnos': [], 'total': 0, 'pct': None}
    if len(nums) == 1:
        return {'turnos': [], 'total': nums[0], 'pct': None}
    return {
        'turnos': nums[:-2],
        'total': nums[-2],
        'pct': nums[-1],
    }


def interpretar_totales(nums):
    if not nums:
        return {'turnos': [], 'total': 0}
    return {'turnos': nums[:-1], 'total': nums[-1]}


# ============================================================
# PARSEO DEL PDF
# ============================================================
REF_RE = re.compile(
    r'(\d{3,5}-\d+)\s*-\s*([A-Z][A-Za-zÀ-ÿ0-9 .&\'-]+?)'
    r'(?=\s*(?:1[re]r?\s*Turno|2do\s*Turno|3er\s*Turno|\d{3,5}-\d+|Total\s*General|$))',
    re.MULTILINE
)


def parse_pdf(pdf_path: Path):
    fecha_match = re.search(r'(\d{8})', pdf_path.name)
    fecha = fecha_match.group(1) if fecha_match else 'sin_fecha'

    all_lines = []
    calidades = []
    error = ''

    try:
        with pdfplumber.open(str(pdf_path)) as pdf:
            for page in pdf.pages:
                try:
                    texto_pagina = page.extract_text() or ''
                    calidades.append(calidad_texto(texto_pagina))
                except Exception:
                    calidades.append('error')
                all_lines.extend(extract_lines(page))
    except Exception as e:
        error = str(e)

    if 'ok' in calidades: calidad = 'ok'
    elif 'sospechoso' in calidades: calidad = 'sospechoso'
    elif 'error' in calidades: calidad = 'error'
    elif calidades: calidad = 'ilegible'
    else: calidad = 'vacio'

    if calidad not in ('ok', 'sospechoso'):
        return [], [], calidad, error or 'PDF ilegible (fuentes sin ToUnicode)'

    texto = '\n'.join(all_lines)

    refs = []
    for m in REF_RE.finditer(texto):
        refs.append({
            'referencia': m.group(1),
            'estilo': m.group(2).strip(),
            'pos_start': m.start(),
            'pos_end': m.end(),
        })

    if not refs:
        return [], [], calidad, error or 'No se encontraron referencias con el patrón XXX-XXXXX'

    registros_ref = []
    registros_turno = []

    for i, ref in enumerate(refs):
        inicio = ref['pos_end']
        fin = refs[i + 1]['pos_start'] if i + 1 < len(refs) else len(texto)
        bloque = texto[inicio:fin]

        primera = interpretar_categoria(buscar_categoria(bloque, '1ra'))
        gtm = interpretar_categoria(buscar_categoria(bloque, 'GTM'))
        segunda = interpretar_categoria(buscar_categoria(bloque, '2da'))
        sexta = interpretar_categoria(buscar_categoria(bloque, '6ta'))

        m_tot = re.search(
            r'\bTotales\b\s*([\d.\s]+?)(?=\d{3,5}-\d+|\bTotal\s*General|$)',
            bloque, re.DOTALL
        )
        totales = interpretar_totales(extraer_numeros(m_tot.group(1) if m_tot else ''))

        total_ref = totales['total'] or (primera['total'] + gtm['total'] + segunda['total'] + sexta['total'])

        pct_primera = primera.get('pct')
        if pct_primera is None and total_ref > 0:
            pct_primera = round((primera['total'] / total_ref) * 100, 2)

        registros_ref.append({
            'fecha': fecha,
            'archivo': pdf_path.name,
            'referencia': ref['referencia'],
            'estilo': ref['estilo'],
            'primera': primera['total'],
            'gtm': gtm['total'],
            'segunda': segunda['total'],
            'sexta': sexta['total'],
            'total': total_ref,
            'pct_primera': pct_primera,
        })

        max_turnos = max(
            len(primera['turnos']),
            len(gtm['turnos']),
            len(segunda['turnos']),
            len(sexta['turnos']),
        )
        for t in range(max_turnos):
            def gt(cat):
                return cat['turnos'][t] if t < len(cat['turnos']) else 0
            p = gt(primera); g = gt(gtm); s = gt(segunda); x = gt(sexta)
            registros_turno.append({
                'fecha': fecha, 'archivo': pdf_path.name,
                'referencia': ref['referencia'], 'estilo': ref['estilo'],
                'turno': f'Turno {t + 1}',
                'primera': p, 'gtm': g, 'segunda': s, 'sexta': x,
                'total': p + g + s + x,
            })

    return registros_ref, registros_turno, calidad, error


# ============================================================
# ESCRITURA
# ============================================================
def escribir_csv(ruta: Path, campos, registros):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=campos, extrasaction='ignore')
        w.writeheader()
        w.writerows(registros)


def main():
    p = argparse.ArgumentParser(description='Extrae 1ra/GTM/2da/6ta de PDFs de producción (Revisión).')
    p.add_argument('--root', default='.')
    p.add_argument('--out', default='calidad_csv')
    p.add_argument('--patron', default='*/pdfs_produccion/produccion_*.pdf')
    args = p.parse_args()

    root = Path(args.root).resolve()
    out = Path(args.out).resolve()

    if not root.exists():
        print(f'❌ No existe: {root}')
        sys.exit(1)

    pdfs = sorted(root.glob(args.patron))
    if not pdfs:
        print(f'⚠️  No se encontraron PDFs con patrón: {args.patron}')
        sys.exit(1)

    print(f'🚀 Extractor de Calidad - {len(pdfs)} PDFs')
    print('=' * 72)

    todos_ref = []
    todos_turno = []
    reporte = []

    for i, pdf in enumerate(pdfs, 1):
        print(f'[{i:>3}/{len(pdfs)}] {pdf.name}... ', end='', flush=True)
        refs, turnos, calidad, error = parse_pdf(pdf)
        todos_ref.extend(refs)
        todos_turno.extend(turnos)
        fecha_m = re.search(r'(\d{8})', pdf.name)
        reporte.append({
            'fecha': fecha_m.group(1) if fecha_m else '?',
            'archivo': pdf.name,
            'ruta_completa': str(pdf.relative_to(root)),
            'calidad_archivo': calidad,
            'referencias': len(refs),
            'error': error,
        })
        print(f'{calidad:>12} → {len(refs):>3} refs' + (f'  ({error[:40]})' if error else ''))

    escribir_csv(
        out / 'calidad_por_referencia.csv',
        ['fecha', 'archivo', 'referencia', 'estilo',
         'primera', 'gtm', 'segunda', 'sexta', 'total', 'pct_primera'],
        todos_ref
    )
    escribir_csv(
        out / 'calidad_por_turno.csv',
        ['fecha', 'archivo', 'referencia', 'estilo', 'turno',
         'primera', 'gtm', 'segunda', 'sexta', 'total'],
        todos_turno
    )
    escribir_csv(
        out / 'reporte_extraccion.csv',
        ['fecha', 'archivo', 'ruta_completa', 'calidad_archivo', 'referencias', 'error'],
        reporte
    )

    ok = sum(1 for r in reporte if r['calidad_archivo'] == 'ok')
    ileg = sum(1 for r in reporte if r['calidad_archivo'] == 'ilegible')
    sospech = sum(1 for r in reporte if r['calidad_archivo'] == 'sospechoso')

    print('\n' + '=' * 72)
    print('📊 RESUMEN')
    print('=' * 72)
    print(f'  PDFs totales:      {len(pdfs)}')
    print(f'  ✅ Legibles:       {ok}')
    print(f'  ⚠️  Sospechosos:    {sospech}')
    print(f'  ❌ Ilegibles:      {ileg}')
    print(f'  Referencias:       {len(todos_ref)}')
    print(f'  Filas por turno:   {len(todos_turno)}')
    print()
    print(f'  📁 {out / "calidad_por_referencia.csv"}')
    print(f'  📁 {out / "calidad_por_turno.csv"}')
    print(f'  📁 {out / "reporte_extraccion.csv"}')
    print('=' * 72)


if __name__ == '__main__':
    main()