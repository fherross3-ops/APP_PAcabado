#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EXTRACTOR PDF -> CSV
Recorre las carpetas generadas por los extractores:
    corte_completo_*/
    revision_completo_*/
    sanforizado_completo_*/

Dentro de cada una busca:
    pdfs_produccion/*.pdf
    pdfs_tiempos_perdidos/*.pdf
    pdfs_inventario/*.pdf

Genera por cada PDF:
    - <nombre>.tablas.csv  -> celdas de tablas en formato largo
    - <nombre>.texto.csv   -> texto línea a línea

Además genera:
    - todas_tablas_celdas.csv
    - todas_texto_lineas.csv
    - resumen_extraccion.csv
"""

from __future__ import annotations

import argparse
import csv
import logging
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

try:
    import pdfplumber
except ImportError:
    print("❌ Falta pdfplumber. Instala con: pip install pdfplumber")
    sys.exit(1)


CAMPOS_TABLA = [
    "proceso",
    "tipo_informe",
    "fecha",
    "archivo",
    "pagina",
    "tabla",
    "fila",
    "columna",
    "valor",
]

CAMPOS_TEXTO = [
    "proceso",
    "tipo_informe",
    "fecha",
    "archivo",
    "pagina",
    "linea",
    "texto",
    "calidad",
]

CAMPOS_RESUMEN = [
    "proceso",
    "tipo_informe",
    "fecha",
    "archivo",
    "tablas_celdas",
    "texto_lineas",
    "calidad_texto",
    "error",
]


def limpiar_celda(valor: Any) -> str:
    """Normaliza una celda: None -> '', saltos de línea -> espacio, espacios múltiples."""
    if valor is None:
        return ""
    texto = str(valor)
    texto = texto.replace("\x00", " ")
    texto = texto.replace("\r", " ")
    texto = texto.replace("\n", " ")
    texto = re.sub(r"\s+", " ", texto)
    return texto.strip()


def extraer_fecha_desde_nombre(nombre: str) -> str:
    """Busca un patrón YYYYMMDD en el nombre del archivo."""
    m = re.search(r"(\d{8})", nombre)
    return m.group(1) if m else "sin_fecha"


def calidad_texto(texto: str) -> str:
    """
    Clasifica la calidad del texto extraído.
    Los PDFs con fuentes sin ToUnicode suelen devolver símbolos raros.
    """
    if not texto or not texto.strip():
        return "vacio"

    total = len(texto)
    utiles = sum(1 for c in texto if c.isalnum() or c.isspace())
    ratio = utiles / total

    if ratio >= 0.55:
        return "ok"
    if ratio >= 0.30:
        return "sospechoso"
    return "ilegible"


def escribir_csv(ruta: Path, campos: List[str], registros: List[Dict[str, Any]]) -> None:
    """Escribe un CSV con BOM UTF-8 para que Excel lo abra bien."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(registros)


class AppendCsv:
    """Escritor CSV incremental para consolidados globales."""

    def __init__(self, ruta: Path, campos: List[str]):
        self.ruta = ruta
        self.campos = campos
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self._header_written = self.ruta.exists() and self.ruta.stat().st_size > 0

    def append(self, registros: List[Dict[str, Any]]) -> None:
        if not registros:
            return
        with self.ruta.open("a", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=self.campos, extrasaction="ignore")
            if not self._header_written:
                writer.writeheader()
                self._header_written = True
            writer.writerows(registros)


def extraer_tablas_de_pagina(page: Any) -> List[List[List[Optional[str]]]]:
    """
    Intenta extraer tablas con varias estrategias:
    1. Estrategia por defecto.
    2. Estrategia por líneas.
    3. Estrategia por texto.
    Devuelve la primera estrategia que encuentre tablas.
    """
    intentos = [
        None,
        {"vertical_strategy": "lines", "horizontal_strategy": "lines"},
        {"vertical_strategy": "text", "horizontal_strategy": "text"},
    ]

    for settings in intentos:
        try:
            if settings is None:
                tablas = page.extract_tables()
            else:
                tablas = page.extract_tables(table_settings=settings)
            if tablas:
                return tablas
        except Exception:
            continue

    return []


def procesar_pdf(
    pdf_path: Path,
    proceso: str,
    tipo_informe: str,
    out_dir: Path,
    sink_tablas: AppendCsv,
    sink_texto: AppendCsv,
) -> Dict[str, Any]:
    """
    Procesa un PDF y genera sus CSV de tablas y texto.
    Devuelve un registro de resumen.
    """
    fecha = extraer_fecha_desde_nombre(pdf_path.name)
    base = pdf_path.stem

    tabla_csv_path = out_dir / f"{base}.tablas.csv"
    texto_csv_path = out_dir / f"{base}.texto.csv"

    registros_tablas: List[Dict[str, Any]] = []
    registros_texto: List[Dict[str, Any]] = []
    calidades: List[str] = []
    error = ""

    try:
        with pdfplumber.open(str(pdf_path)) as pdf:
            for pagina_num, page in enumerate(pdf.pages, start=1):
                # -----------------------------
                # 1) Extraer tablas
                # -----------------------------
                tablas = extraer_tablas_de_pagina(page)

                for tabla_idx, tabla in enumerate(tablas, start=1):
                    if not tabla:
                        continue

                    for fila_idx, fila in enumerate(tabla, start=1):
                        if not fila:
                            continue

                        for col_idx, celda in enumerate(fila, start=1):
                            valor = limpiar_celda(celda)
                            if valor == "":
                                continue

                            registros_tablas.append(
                                {
                                    "proceso": proceso,
                                    "tipo_informe": tipo_informe,
                                    "fecha": fecha,
                                    "archivo": pdf_path.name,
                                    "pagina": pagina_num,
                                    "tabla": tabla_idx,
                                    "fila": fila_idx,
                                    "columna": f"col_{col_idx}",
                                    "valor": valor,
                                }
                            )

                # -----------------------------
                # 2) Extraer texto línea a línea
                # -----------------------------
                try:
                    texto = page.extract_text(x_tolerance=2, y_tolerance=3) or ""
                except Exception:
                    texto = ""

                calidad = calidad_texto(texto)
                calidades.append(calidad)

                if texto.strip():
                    for linea_idx, linea in enumerate(texto.splitlines(), start=1):
                        linea_limpia = limpiar_celda(linea)
                        if not linea_limpia:
                            continue

                        registros_texto.append(
                            {
                                "proceso": proceso,
                                "tipo_informe": tipo_informe,
                                "fecha": fecha,
                                "archivo": pdf_path.name,
                                "pagina": pagina_num,
                                "linea": linea_idx,
                                "texto": linea_limpia,
                                "calidad": calidad,
                            }
                        )

    except Exception as e:
        error = str(e)
        logging.error("Error procesando %s: %s", pdf_path, e)

    # Escribir CSV por PDF, aunque no haya registros
    escribir_csv(tabla_csv_path, CAMPOS_TABLA, registros_tablas)
    escribir_csv(texto_csv_path, CAMPOS_TEXTO, registros_texto)

    # Añadir a consolidados globales
    sink_tablas.append(registros_tablas)
    sink_texto.append(registros_texto)

    if "ok" in calidades:
        calidad_final = "ok"
    elif "sospechoso" in calidades:
        calidad_final = "sospechoso"
    elif "ilegible" in calidades:
        calidad_final = "ilegible"
    else:
        calidad_final = "vacio"

    return {
        "proceso": proceso,
        "tipo_informe": tipo_informe,
        "fecha": fecha,
        "archivo": pdf_path.name,
        "tablas_celdas": len(registros_tablas),
        "texto_lineas": len(registros_texto),
        "calidad_texto": calidad_final,
        "error": error,
    }


def descubrir_pdfs(
    root: Path,
    procesos: Iterable[str],
    tipos_informe: Iterable[str],
) -> Iterable[tuple[str, str, Path]]:
    """
    Descubre PDFs en estructura:
        root/<proceso>_completo_*/pdfs_<tipo>/*.pdf
    """
    for proceso in procesos:
        patron = f"{proceso}_completo_*"
        for proceso_dir in sorted(root.glob(patron)):
            if not proceso_dir.is_dir():
                continue

            for tipo_informe in tipos_informe:
                pdf_dir = proceso_dir / f"pdfs_{tipo_informe}"
                if not pdf_dir.is_dir():
                    continue

                for pdf_path in sorted(pdf_dir.glob("*.pdf")):
                    if pdf_path.is_file():
                        yield proceso, tipo_informe, pdf_path


def parse_lista(valor: str) -> List[str]:
    return [x.strip() for x in valor.split(",") if x.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extrae tablas y texto de PDFs de corte, revisión y sanforizado a CSV."
    )
    parser.add_argument(
        "--root",
        default=".",
        help="Carpeta raíz donde están las carpetas *_completo_*. Por defecto: .",
    )
    parser.add_argument(
        "--out",
        default="csv_desde_pdfs",
        help="Carpeta de salida. Por defecto: csv_desde_pdfs",
    )
    parser.add_argument(
        "--procesos",
        default="corte,revision,sanforizado",
        help="Procesos separados por coma. Por defecto: corte,revision,sanforizado",
    )
    parser.add_argument(
        "--tipos",
        default="produccion,tiempos_perdidos,inventario",
        help="Tipos de informe separados por coma.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Muestra más detalle en consola.",
    )

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s | %(message)s",
    )

    root = Path(args.root).resolve()
    out_root = Path(args.out).resolve()
    procesos = parse_lista(args.procesos)
    tipos_informe = parse_lista(args.tipos)

    if not root.exists():
        logging.error("No existe la carpeta raíz: %s", root)
        sys.exit(1)

    out_root.mkdir(parents=True, exist_ok=True)

    global_tablas_path = out_root / "todas_tablas_celdas.csv"
    global_texto_path = out_root / "todas_texto_lineas.csv"

    # Limpiar consolidados anteriores
    for p in (global_tablas_path, global_texto_path):
        if p.exists():
            p.unlink()

    sink_tablas = AppendCsv(global_tablas_path, CAMPOS_TABLA)
    sink_texto = AppendCsv(global_texto_path, CAMPOS_TEXTO)

    resumen: List[Dict[str, Any]] = []
    total_pdfs = 0

    logging.info("🚀 Iniciando extracción PDF -> CSV")
    logging.info("📁 Raíz: %s", root)
    logging.info("📁 Salida: %s", out_root)
    logging.info("📄 Procesos: %s", ", ".join(procesos))
    logging.info("📄 Tipos: %s", ", ".join(tipos_informe))

    for proceso, tipo_informe, pdf_path in descubrir_pdfs(
        root, procesos, tipos_informe
    ):
        total_pdfs += 1

        out_dir = out_root / proceso / tipo_informe
        out_dir.mkdir(parents=True, exist_ok=True)

        logging.info("➡️  %s / %s / %s", proceso, tipo_informe, pdf_path.name)

        resultado = procesar_pdf(
            pdf_path=pdf_path,
            proceso=proceso,
            tipo_informe=tipo_informe,
            out_dir=out_dir,
            sink_tablas=sink_tablas,
            sink_texto=sink_texto,
        )
        resumen.append(resultado)

        logging.info(
            "   ✅ tablas=%s, texto=%s, calidad=%s%s",
            resultado["tablas_celdas"],
            resultado["texto_lineas"],
            resultado["calidad_texto"],
            f", error={resultado['error']}" if resultado["error"] else "",
        )

    resumen_path = out_root / "resumen_extraccion.csv"
    escribir_csv(resumen_path, CAMPOS_RESUMEN, resumen)

    logging.info("=" * 70)
    logging.info("✨ Proceso completado")
    logging.info("📄 PDFs procesados: %s", total_pdfs)
    logging.info("📁 Consolidado tablas: %s", global_tablas_path)
    logging.info("📁 Consolidado texto: %s", global_texto_path)
    logging.info("📁 Resumen: %s", resumen_path)
    logging.info("=" * 70)


if __name__ == "__main__":
    main()