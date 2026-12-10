#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PIPELINE UNIFICADO APP-PACABADO
Automatiza: Fechas dinamicas -> Extraccion -> Copia CSVs -> Manifest -> Git Push
Seguridad: NUNCA usa --force, NUNCA borra archivos, SOLO agrega al manifest.
"""
import os, sys, re, json, shutil, subprocess
from datetime import datetime, timedelta
from pathlib import Path

hoy = datetime.now()
ayer = hoy - timedelta(days=1)
inicio_mes = ayer.replace(day=1)
FECHA_INICIO = inicio_mes.strftime("%Y%m%d")
FECHA_FIN = ayer.strftime("%Y%m%d")

print("=" * 70)
print("🚀 PIPELINE UNIFICADO APP-PACABADO")
print(f"📅 Rango automatico: {FECHA_INICIO} al {FECHA_FIN}")
print("=" * 70)

# Mapeo categoria -> prefijo de carpeta que genera cada extractor
PREFIJO_CARPETA = {
    'corte': 'corte_completo_',
    'revision': 'revision_completo_',
    'sanforizado': 'sanforizado_completo_',
    'revision2': 'revision2_',
}

def actualizar_fechas_en_script(ruta_script, fecha_inicio, fecha_fin):
    try:
        with open(ruta_script, 'r', encoding='utf-8') as f:
            contenido = f.read()
        original = contenido
        contenido = re.sub(r'FECHA_INICIO\s*=\s*"[^"]*"', f'FECHA_INICIO = "{fecha_inicio}"', contenido)
        contenido = re.sub(r'FECHA_FIN\s*=\s*"[^"]*"', f'FECHA_FIN = "{fecha_fin}"', contenido)
        if contenido != original:
            with open(ruta_script, 'w', encoding='utf-8') as f:
                f.write(contenido)
            print(f"  ✅ Fechas actualizadas en {ruta_script}")
        else:
            print(f"  ⚠️ No se encontraron fechas en {ruta_script}")
        return True
    except Exception as e:
        print(f"  ❌ Error actualizando {ruta_script}: {e}")
        return False

def ejecutar_script(nombre_script, args=None):
    print(f"\n▶️  Ejecutando {nombre_script}...")
    cmd = [sys.executable, nombre_script]
    if args:
        cmd.extend(args)
    try:
        subprocess.run(cmd, check=True)
        print(f"  ✅ {nombre_script} completado")
        return True
    except subprocess.CalledProcessError as e:
        print(f"  ❌ {nombre_script} fallo: {e.returncode}")
        return False
    except Exception as e:
        print(f"  ❌ Error: {e}")
        return False

def copiar_a_data(origen, destino_dir):
    try:
        shutil.copy2(origen, destino_dir)
        print(f"  📋 Copiado: {Path(origen).name} -> data/")
        return True
    except Exception as e:
        print(f"  ❌ Error copiando: {e}")
        return False
def cargar_manifest(manifest_path):
    """Carga el manifest.json existente y garantiza las claves maestras
    que gestiona la app (comentarios, config) para que NUNCA se pierdan."""
    
    # Claves gestionadas por la app, no por el pipeline.
    # Si faltan en el manifest, se restauran con su valor por defecto.
    CLAVES_MAESTRAS = {
        "comentarios": "comentarios.csv",
        "config": "config.csv",
    }
    
    manifest = None
    if os.path.exists(manifest_path):
        try:
            with open(manifest_path, 'r', encoding='utf-8') as f:
                manifest = json.load(f)
        except Exception as e:
            print(f"  ⚠️ No se pudo leer manifest.json: {e}")
    
    if manifest is None:
        manifest = {
            "corte": [],
            "revision": [],
            "sanforizado": [],
            "revision2": [],
            "calidad_por_referencia": "calidad_por_referencia.csv",
            "calidad_por_turno": "calidad_por_turno.csv",
            "reporte_extraccion": "reporte_extraccion.csv",
            "todas_texto_lineas": "todas_texto_lineas.csv",
            "todas_tablas_celdas": "todas_tablas_celdas.csv",
        }
    
    # Garantizar que las claves maestras SIEMPRE existan
    for clave, valor_default in CLAVES_MAESTRAS.items():
        if clave not in manifest or not manifest[clave]:
            manifest[clave] = valor_default
            print(f"  📝 Manifest: '{clave}' restaurado a '{valor_default}'")
        else:
            print(f"  ✓ Manifest: '{clave}' ya existe (preservado)")
    
    return manifest

def actualizar_manifest_array(manifest, categoria, nuevo_csv):
    if categoria not in manifest:
        manifest[categoria] = []
    if isinstance(manifest[categoria], list):
        if nuevo_csv not in manifest[categoria]:
            manifest[categoria].append(nuevo_csv)
            print(f"  📝 Manifest: '{nuevo_csv}' agregado a '{categoria}'")
        else:
            print(f"  ⏭️  '{nuevo_csv}' ya existe en '{categoria}'")

def actualizar_manifest_string(manifest, categoria, nuevo_csv):
    manifest[categoria] = nuevo_csv
    print(f"  📝 Manifest: '{categoria}' actualizado a '{nuevo_csv}'")

def guardar_manifest(manifest_path, manifest):
    with open(manifest_path, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    print("  ✅ manifest.json guardado")

def hacer_git_push(mensaje):
    """Ejecuta git pull, add, commit y push de forma SEGURA (sin --force)."""
    print("\n📤 Subiendo cambios a GitHub (modo seguro)...")

    # ── PASO 1: traer cambios remotos ANTES de nada ──
    # Preserva los cambios hechos desde GitHub web (index.html, config, etc.)
    try:
        subprocess.run(
            ['git', 'pull', 'origin', 'main', '--no-rebase', '--no-edit'],
            check=True,
            capture_output=True,
            text=True
        )
        print("  ✅ git pull completado (local sincronizado con GitHub)")
    except subprocess.CalledProcessError as e:
        print("  ⚠️ git pull falló. Abortando para no crear conflictos.")
        if hasattr(e, 'stderr') and e.stderr:
            print(f"     {e.stderr}")
        return

    # ── PASO 2: verificar si hay cambios para commitear ──
    try:
        status = subprocess.run(
            ['git', 'status', '--porcelain'],
            capture_output=True, text=True, check=True
        )
        if not status.stdout.strip():
            print("  ℹ️  No hay cambios para subir")
            return
    except Exception as e:
        print(f"  ⚠️ No se pudo verificar estado de Git: {e}")
        return

    # ── PASO 3: add (solo data/), commit y push ──
    try:
        subprocess.run(['git', 'add', 'data/'], check=True)
        print("  ✅ git add data/ completado")

        subprocess.run(['git', 'commit', '-m', mensaje], check=True)
        print("  ✅ git commit completado")

        subprocess.run(['git', 'push', 'origin', 'main'], check=True)
        print("  ✅ git push completado (sin --force)")
    except subprocess.CalledProcessError as e:
        print(f"  ❌ Git falló: {e}")
        print("     Revisa con: git status")
    except Exception as e:
        print(f"  ❌ Error inesperado en Git: {e}")

def main():
    data_dir = 'data'
    os.makedirs(data_dir, exist_ok=True)
    manifest_path = os.path.join(data_dir, 'manifest.json')
    manifest = cargar_manifest(manifest_path)

    print("\n🔧 PASO 1: Actualizando fechas en extractores...")
    for script in ['extractor_corte.py', 'extractor_revision.py', 'extractor_sanforizado.py', 'extractor_calidad_revision_2.py']:
        if os.path.exists(script):
            actualizar_fechas_en_script(script, FECHA_INICIO, FECHA_FIN)
        else:
            print(f"  ⚠️ No se encontro {script}")

    print("\n🚀 PASO 2: Ejecutando extractores principales...")
    for script, categoria in [('extractor_corte.py', 'corte'), ('extractor_revision.py', 'revision'), ('extractor_sanforizado.py', 'sanforizado'), ('extractor_calidad_revision_2.py', 'revision2')]:
        if not os.path.exists(script):
            continue
        if ejecutar_script(script):
            prefijo = PREFIJO_CARPETA[categoria]
            carpeta_salida = f"{prefijo}{FECHA_INICIO}_{FECHA_FIN}"
            csv_generado = os.path.join(carpeta_salida, f"{categoria}_{FECHA_INICIO}_{FECHA_FIN}.csv")
            if os.path.exists(csv_generado):
                copiar_a_data(csv_generado, data_dir)
                actualizar_manifest_array(manifest, categoria, f"{categoria}_{FECHA_INICIO}_{FECHA_FIN}.csv")
            else:
                print(f"  ⚠️ No se encontro el CSV: {csv_generado}")

    print("\n📄 PASO 3: Ejecutando extractor_pdf_csv.py...")
    if os.path.exists('extractor_pdf_csv.py'):
        args_pdf = ['--root', '.', '--out', 'csv_desde_pdfs', '--procesos', 'corte,revision,sanforizado', '--tipos', 'produccion,tiempos_perdidos,inventario,revision,revisador']
        if ejecutar_script('extractor_pdf_csv.py', args_pdf):
            for csv_pdf in ['todas_texto_lineas.csv', 'todas_tablas_celdas.csv']:
                ruta_origen = os.path.join('csv_desde_pdfs', csv_pdf)
                if os.path.exists(ruta_origen):
                    copiar_a_data(ruta_origen, data_dir)
                    actualizar_manifest_string(manifest, csv_pdf.replace('.csv', ''), csv_pdf)

    print("\n🎨 PASO 4: Ejecutando Extractor_Calidad.py...")
    if os.path.exists('Extractor_Calidad.py'):
        if ejecutar_script('Extractor_Calidad.py', ['--root', '.', '--out', 'calidad_csv']):
            for csv_cal in ['calidad_por_referencia.csv', 'calidad_por_turno.csv', 'reporte_extraccion.csv']:
                ruta_origen = os.path.join('calidad_csv', csv_cal)
                if os.path.exists(ruta_origen):
                    copiar_a_data(ruta_origen, data_dir)
                    actualizar_manifest_string(manifest, csv_cal.replace('.csv', ''), csv_cal)

    print("\n📝 PASO 5: Guardando manifest.json...")
    guardar_manifest(manifest_path, manifest)

    print("\n" + "=" * 70)
    print("✨ PIPELINE COMPLETADO")
    print("=" * 70)
    hacer_git_push(f"Actualizacion automatica APP-PAcabado: {FECHA_INICIO} - {FECHA_FIN}")

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n⚠️  Interrumpido por el usuario.")
    except Exception as e:
        print(f"\n❌ ERROR CRITICO: {e}")
