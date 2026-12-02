#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EXTRACTOR SANFORIZADO - CSV + PDFs
Extrae la tabla de sanforizado.php y descarga los informes PDF asociados.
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

FECHA_INICIO = "20261119"
FECHA_FIN = "20261123"
BASE_URL = "http://172.30.1.13/SISGO/produccion"
PRODUCCION_URL = f"{BASE_URL}/sanforizado.php"

auth = HTTPBasicAuth(USUARIO, PASSWORD)
session = requests.Session()

CARPETA_BASE = f"sanforizado_completo_{FECHA_INICIO}_{FECHA_FIN}"
os.makedirs(CARPETA_BASE, exist_ok=True)

print('🚀 EXTRACTOR SANFORIZADO - CSV + PDFs')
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

def extraer_sanforizado_csv(fecha):
    url = f"{PRODUCCION_URL}?fecha={fecha}"
    try:
        response = session.get(url, auth=auth, timeout=30)
        response.encoding = 'windows-1252'
        if response.status_code != 200:
            return []
        soup = BeautifulSoup(response.text, 'html.parser')
        tabla = soup.find('table', {'bgcolor': '#0066CC'})
        if not tabla:
            return []
        filas = tabla.find_all('tr')
        datos = []
        header_row = None
        for fila in filas:
            if fila.get('class') == ['list']:
                celdas = fila.find_all('td')
                if any(celda.find('span', class_='cabecera') for celda in celdas):
                    header_row = fila
                    break
        if not header_row:
            for fila in filas:
                texto = fila.get_text(strip=True)
                if 'ID' in texto and 'Codigo Produccion' in texto:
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
        start_index = filas.index(header_row) + 1
        for fila in filas[start_index:]:
            celdas = fila.find_all('td')
            if len(celdas) < 3:
                continue
            if not celdas[0].get_text(strip=True).isdigit():
                continue
            registro = {'fecha': fecha}
            for i, celda in enumerate(celdas):
                if i < len(columnas):
                    registro[columnas[i]] = celda.get_text(strip=True)
            datos.append(registro)
        return datos
    except Exception as e:
        print(f"   ❌ Error en {fecha}: {e}")
        return []

def descargar_pdf(fecha, tipo_informe):
    urls = {
        'produccion': f"{BASE_URL}/sanforizado_informe_produccion.php?fecha={fecha}",
        'tiempos_perdidos': f"{BASE_URL}/sanforizado_informe_tiempos_perdidos.php?fecha={fecha}",
        'inventario': f"{BASE_URL}/sanforizado_informe_inventario.php?fecha={fecha}",
    }
    url = urls.get(tipo_informe)
    if not url:
        return None
    try:
        response = session.get(url, auth=auth, timeout=30)
        if response.status_code != 200:
            return None
        if response.content[:10].startswith(b'%PDF'):
            return response.content
        return None
    except:
        return None

print('\n📊 [1/2] Extrayendo datos (CSV)...')
print('-'*70)
fechas = generar_fechas(FECHA_INICIO, FECHA_FIN)
todos_datos = []
total_fechas = len(fechas)

for idx, fecha in enumerate(fechas, 1):
    print(f'[{idx}/{total_fechas}] 📍 Procesando {fecha}...', end=' ')
    datos = extraer_sanforizado_csv(fecha)
    todos_datos.extend(datos)
    print(f'✅ {len(datos)} registros')
    time.sleep(0.5)

if todos_datos:
    fieldnames = ['fecha'] + [col for col in todos_datos[0].keys() if col != 'fecha']
    nombre_csv = f'{CARPETA_BASE}/sanforizado_{FECHA_INICIO}_{FECHA_FIN}.csv'
    with open(nombre_csv, 'w', newline='', encoding='utf-8-sig') as archivo:
        writer = csv.DictWriter(archivo, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(todos_datos)
    print(f'\n✅ CSV guardado: {nombre_csv} ({len(todos_datos)} registros)')
else:
    print('\n⚠️ No se encontraron datos')

print('\n📄 [2/2] Descargando Informes (PDFs)...')
print('-'*70)
informes = [
    ('produccion', 'Informe Producción'),
    ('tiempos_perdidos', 'Informe Tiempos Perdidos'),
    ('inventario', 'Informe Inventario'),
]
for tipo, nombre in informes:
    carpeta_pdf = f'{CARPETA_BASE}/pdfs_{tipo}'
    os.makedirs(carpeta_pdf, exist_ok=True)
    descargados = 0
    for idx, fecha in enumerate(fechas, 1):
        print(f'   [{idx}/{total_fechas}] {fecha} ({nombre})...', end=' ')
        pdf_data = descargar_pdf(fecha, tipo)
        if pdf_data:
            nombre_pdf = f'{carpeta_pdf}/{tipo}_{fecha}.pdf'
            with open(nombre_pdf, 'wb') as f:
                f.write(pdf_data)
            descargados += 1
            print(f'✅ PDF ({len(pdf_data)//1024} KB)')
        else:
            print('⚠️ Sin datos')
        time.sleep(0.5)
    print(f'   ✅ Total {nombre}: {descargados} PDFs')

print('\n' + '='*70)
print('📊 RESUMEN FINAL - SANFORIZADO')
print('='*70)
print(f'📁 Carpeta principal: {CARPETA_BASE}/')
print(f'   • CSV: {len(todos_datos)} registros')
print('   • PDFs:')
for tipo, nombre in informes:
    carpeta = f'{CARPETA_BASE}/pdfs_{tipo}'
    if os.path.exists(carpeta):
        count = len([f for f in os.listdir(carpeta) if f.endswith('.pdf')])
        print(f'      - {nombre}: {count} PDFs')
print('='*70)
print('✨ ¡Proceso completado exitosamente!')