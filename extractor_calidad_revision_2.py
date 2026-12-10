#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EXTRACTOR REVISIÓN DE PRODUCCIÓN - CSV + PDF
Extrae la tabla de revision2.php y descarga los informes:
- Informe Revisión
- Informe Revisión-Revisador
"""

import requests
from requests.auth import HTTPBasicAuth
from bs4 import BeautifulSoup
import csv
from datetime import datetime, timedelta
import time
import os
from dotenv import load_dotenv

load_dotenv()

USUARIO = os.getenv('USUARIO')
PASSWORD = os.getenv('PASSWORD')

if not USUARIO or not PASSWORD:
    raise ValueError("❌ Faltan credenciales. Revisa tu archivo .env")

FECHA_INICIO = "20261201"
FECHA_FIN = "20261208"
BASE_URL = "http://172.30.1.13/SISGO/produccion"
URL_PRINCIPAL = f"{BASE_URL}/revision2.php"

auth = HTTPBasicAuth(USUARIO, PASSWORD)
session = requests.Session()

CARPETA_BASE = f"revision2_{FECHA_INICIO}_{FECHA_FIN}"
os.makedirs(CARPETA_BASE, exist_ok=True)

print('🚀 EXTRACTOR REVISIÓN DE PRODUCCIÓN - CSV + PDF')
print('='*70)
print(f'👤 Usuario: {USUARIO}')
print(f'📅 Rango: {FECHA_INICIO} - {FECHA_FIN}')
print(f'📁 Carpeta: {CARPETA_BASE}/')
print('='*70)

def generar_fechas(inicio, fin):
    inicio_dt = datetime.strptime(inicio, "%Y%m%d")
    fin_dt = datetime.strptime(fin, "%Y%m%d")
    fechas = []
    current = inicio_dt
    while current <= fin_dt:
        fechas.append(current.strftime("%Y%m%d"))
        current += timedelta(days=1)
    return fechas

def extraer_revision_csv(fecha):
    """Extrae los registros de la tabla para una fecha específica."""
    url = f"{URL_PRINCIPAL}?fecha={fecha}"
    try:
        response = session.get(url, auth=auth, timeout=30)
        response.encoding = 'windows-1252'
        if response.status_code != 200:
            return []

        soup = BeautifulSoup(response.text, 'html.parser')
        # La tabla principal tiene bgcolor="#0066CC"
        tabla = soup.find('table', {'bgcolor': '#0066CC'})
        if not tabla:
            return []

        filas = tabla.find_all('tr')
        datos = []

        # ---------- Buscar la fila de encabezados ----------
        header_row = None
        for fila in filas:
            celdas = fila.find_all('td')
            if any(celda.find('span', class_='cabecera') for celda in celdas):
                texto = fila.get_text(strip=True)
                if '#' in texto and 'ID' in texto and 'Referencia' in texto and 'Estilo' in texto:
                    header_row = fila
                    break

        if not header_row:
            return []

        celdas_header = header_row.find_all('td')
        columnas = []
        for celda in celdas_header:
            nombre = celda.get_text(strip=True)
            if nombre:
                nombre = ' '.join(nombre.split())
                columnas.append(nombre)

        # Las columnas esperadas son 14:
        # #, ID, Referencia, Estilo, Lote, Revisador, Telar, # Burro,
        # Mts Totales, Trazabilidad, Turno, Fecha Inicio, Fecha Fin, Tiempo Inspeccion
        # (luego vienen columnas de acciones, que ignoramos)
        if len(columnas) < 14:
            for i in range(len(columnas), 14):
                columnas.append(f'Col_{i+1}')

        # ---------- Recorrer filas de datos ----------
        start_index = filas.index(header_row) + 1
        for fila in filas[start_index:]:
            celdas = fila.find_all('td')
            # Debe tener al menos 14 celdas de datos + 4 de acción = 18 (aprox)
            if len(celdas) < 18:
                continue

            # Verificar que la primera celda tenga un número
            primer_texto = celdas[0].get_text(strip=True)
            if not primer_texto.isdigit():
                continue

            registro = {'fecha_filtro': fecha}
            # Extraer las primeras 14 columnas (datos)
            for i in range(14):
                if i < len(columnas):
                    registro[columnas[i]] = celdas[i].get_text(strip=True)

            datos.append(registro)

        return datos

    except Exception as e:
        print(f"   ❌ Error en {fecha}: {e}")
        return []

def descargar_pdf(tipo, fecha):
    """
    Descarga el informe según el tipo.
    tipo: 'revision' o 'revisador'
    """
    if tipo == 'revision':
        url = f"{BASE_URL}/revision_informe_diario.php?fecha={fecha}"
    else:  # revisador
        url = f"{BASE_URL}/revision_informe_diario_revisador.php?fecha={fecha}"

    try:
        response = session.get(url, auth=auth, timeout=30)
        if response.status_code != 200:
            return None
        if response.content[:10].startswith(b'%PDF'):
            return response.content
        return None
    except:
        return None

# ----------------------------------------------------------------------
print('\n📊 [1/2] Extrayendo datos (CSV)...')
print('-'*70)

fechas = generar_fechas(FECHA_INICIO, FECHA_FIN)
todos_datos = []
total_fechas = len(fechas)

for idx, fecha in enumerate(fechas, 1):
    print(f'[{idx}/{total_fechas}] 📍 Procesando {fecha}...', end=' ')
    datos = extraer_revision_csv(fecha)
    todos_datos.extend(datos)
    print(f'✅ {len(datos)} registros')
    time.sleep(0.5)

# Guardar CSV consolidado
if todos_datos:
    # Definir el orden de columnas conocido
    columnas_base = [
        'fecha_filtro', '#', 'ID', 'Referencia', 'Estilo', 'Lote',
        'Revisador', 'Telar', '# Burro', 'Mts Totales',
        'Trazabilidad', 'Turno', 'Fecha Inicio', 'Fecha Fin', 'Tiempo Inspeccion'
    ]
    # Asegurar que todos los registros tengan esas claves
    for reg in todos_datos:
        for col in columnas_base:
            if col not in reg:
                reg[col] = ''

    nombre_csv = f'{CARPETA_BASE}/revision2_{FECHA_INICIO}_{FECHA_FIN}.csv'
    with open(nombre_csv, 'w', newline='', encoding='utf-8-sig') as archivo:
        writer = csv.DictWriter(archivo, fieldnames=columnas_base, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(todos_datos)

    print(f'\n✅ CSV guardado: {nombre_csv} ({len(todos_datos)} registros)')
else:
    print('\n⚠️ No se encontraron datos en el rango de fechas.')

# ----------------------------------------------------------------------
print('\n📄 [2/2] Descargando Informes (PDF)...')
print('-'*70)

carpeta_revision = f'{CARPETA_BASE}/pdfs_revision'
carpeta_revisador = f'{CARPETA_BASE}/pdfs_revisador'
os.makedirs(carpeta_revision, exist_ok=True)
os.makedirs(carpeta_revisador, exist_ok=True)

descargados_revision = 0
descargados_revisador = 0

for idx, fecha in enumerate(fechas, 1):
    print(f'   [{idx}/{total_fechas}] {fecha}...')

    # Informe Revisión
    print(f'      📄 Informe Revisión...', end=' ')
    pdf_revision = descargar_pdf('revision', fecha)
    if pdf_revision:
        nombre = f'{carpeta_revision}/revision_{fecha}.pdf'
        with open(nombre, 'wb') as f:
            f.write(pdf_revision)
        descargados_revision += 1
        print(f'✅ PDF ({len(pdf_revision)//1024} KB)')
    else:
        print('⚠️ Sin datos o PDF no disponible')

    # Informe Revisión-Revisador
    print(f'      📄 Informe Revisión-Revisador...', end=' ')
    pdf_revisador = descargar_pdf('revisador', fecha)
    if pdf_revisador:
        nombre = f'{carpeta_revisador}/revisador_{fecha}.pdf'
        with open(nombre, 'wb') as f:
            f.write(pdf_revisador)
        descargados_revisador += 1
        print(f'✅ PDF ({len(pdf_revisador)//1024} KB)')
    else:
        print('⚠️ Sin datos o PDF no disponible')

    time.sleep(0.5)

print(f'\n   ✅ Total PDFs Revisión: {descargados_revision}')
print(f'   ✅ Total PDFs Revisión-Revisador: {descargados_revisador}')

# ----------------------------------------------------------------------
print('\n' + '='*70)
print('📊 RESUMEN FINAL - REVISIÓN DE PRODUCCIÓN')
print('='*70)
print(f'📁 Carpeta principal: {CARPETA_BASE}/')
print(f'   • CSV: {len(todos_datos)} registros')
print(f'   • PDFs Revisión: {descargados_revision}')
print(f'   • PDFs Revisión-Revisador: {descargados_revisador}')
print('='*70)
print('✨ ¡Proceso completado exitosamente!')