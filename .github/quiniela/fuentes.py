#!/usr/bin/env python3
"""Fuentes extra de quiniela para el vigilante (watch.py), todas por HTTP simple (urllib, sin navegador).
Cada lector devuelve {lot: {turno: {pos(int): 'NNNN'}}} SOLO de la fecha pedida (AAAA-MM-DD); {} si no puede asegurarla.
Uruguaya: se devuelve tal cual la fuente (3 o 4 cifras); watch.py arma la cifra de miles con la cabeza de Ciudad.

Fuentes (probadas 09/12/2026 con la Matutina):
  lotba      OFICIAL  quiniela.loteriadelaciudad.gob.ar/includes/resultados-data.php?sorteo=N (JSON del extracto oficial
                      de LOTBA: Ciudad, Provincia, Santa Fe, Córdoba, Entre Ríos, Mendoza y Montevideo, 20 premios + letras;
                      trae fecha y modalidad). N sale del index; se prueban N, N+1, N+2.
  gba        OFICIAL  www.loteria.gba.gob.ar (portada: "Resultados del día DD/MM/AAAA", cabezas de Provincia).
  tujugada   agregador www.tujugada.com.ar/quiniela_<lot>.asp (20 premios por turno con fecha y hora en el encabezado).
                      Para Mendoza vale sola (indicación de Lucas 09/12/2026: es la más rápida para Mendoza).
  vivitusuerte agregador vivitusuerte.com/pizarra/<lot> (20 premios; fecha en data fecha-default).
  dejugadas  agregador dejugadas.com/api/juegos/cabezasDiarias?fecha= (JSON, solo cabezas).
"""
import json, re, html, time, urllib.request
from concurrent.futures import ThreadPoolExecutor, wait

TIMEOUT = 8
UA = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) Chrome/120 Safari/537.36', 'Cache-Control': 'no-cache'}
LOTS = ['Ciudad', 'Provincia', 'Córdoba', 'Santa Fe', 'Entre Ríos', 'Mendoza', 'Uruguaya']
OFICIAL = {'lotba': set(LOTS), 'gba': {'Provincia'}}
VALE_SOLA = {'tujugada': {'Mendoza'}}          # no oficial pero aceptada sola (regla de Lucas)


def _raw(u, t=TIMEOUT):
    u += ('&' if '?' in u else '?') + '_=' + str(int(time.time()))
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=t) as r:
        return r.read().decode('utf-8', 'ignore')


def _txt(s):
    return html.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', s)))


def _turno_hora(h):
    """Turno por la hora del sorteo (sirve también para Uruguay, que llama 'Vespertina' al de las 15)."""
    hh, mm = map(int, h.split(':')); m = hh * 60 + mm
    if 600 <= m < 690: return 'Previa'
    if 690 <= m < 780: return 'Primera'
    if 840 <= m < 960: return 'Matutina'
    if 1020 <= m < 1140: return 'Vespertina'
    if 1200 <= m < 1380: return 'Nocturna'
    return None


# ---------- LOTBA (oficial) ----------
LOTBA = 'https://quiniela.loteriadelaciudad.gob.ar'
JUR = {'51': 'Ciudad', '53': 'Provincia', '72': 'Santa Fe', '55': 'Córdoba', '59': 'Entre Ríos', '64': 'Mendoza', '0': 'Uruguaya'}
MOD = {'PREV': 'Previa', 'PRIM': 'Primera', 'MATU': 'Matutina', 'VESP': 'Vespertina', 'NOCT': 'Nocturna'}
_lotba_base = [0]
LETRAS = {}  # Lucas 09/12: letras de Ciudad por turno, del JSON oficial de LOTBA


def _lotba_sorteo(n):
    s = _raw(f'{LOTBA}/includes/resultados-data.php?sorteo={n}')
    m = re.search(r'RESULTADOS_DATA\s*=\s*(\[.*?\]);', s, re.S)
    return json.loads(m.group(1)) if m else []


def lotba(fecha):
    y, mo, d = fecha.split('-'); f2 = f'{d}/{mo}/{y}'
    try:
        m = re.search(r'resultados-data\.php\?sorteo=(\d+)', _raw(LOTBA + '/'))
        if m: _lotba_base[0] = max(_lotba_base[0], int(m.group(1)))
    except Exception:
        pass
    if not _lotba_base[0]: return {}
    out = {}
    ids = [_lotba_base[0] + k for k in range(3)]
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(lambda n: (n, _safe(_lotba_sorteo, n)), ids))
    for n, data in res:
        for s in data or []:
            if s.get('fecha') != f2 or s.get('modalidad') not in MOD: continue
            _lotba_base[0] = max(_lotba_base[0], int(s.get('sorteo') or n))
            tu = MOD[s['modalidad']]
            _l = str(s.get('letras') or '').strip().upper()
            if re.fullmatch(r'[A-Z]{4}', _l): LETRAS[tu] = _l
            for jid, j in (s.get('jurisdicciones') or {}).items():
                lot = JUR.get(str(jid))
                if not lot: continue
                for x in j.get('numeros') or []:
                    p, v = int(x.get('pos') or 0), str(x.get('val') or '')
                    if 1 <= p <= 20 and re.fullmatch(r'\d{3,4}', v):
                        out.setdefault(lot, {}).setdefault(tu, {})[p] = v
    return out


def _safe(f, *a):
    try: return f(*a)
    except Exception: return None


# ---------- Lotería de la Provincia (oficial, cabezas) ----------
def gba(fecha):
    y, mo, d = fecha.split('-')
    t = _txt(_raw('https://www.loteria.gba.gob.ar/'))
    i = t.find(f'Resultados del día {d}/{mo}/{y}')
    if i < 0: return {}
    seg = t[i:i + 300]
    out = {}
    for nm, tu in [('La Previa', 'Previa'), ('El Primero', 'Primera'), ('Matutina', 'Matutina'),
                   ('Vespertina', 'Vespertina'), ('Nocturna', 'Nocturna')]:
        m = re.search(re.escape(nm) + r' (\d{4})\b', seg)
        if m: out.setdefault('Provincia', {})[tu] = {1: m.group(1)}
    return out


# ---------- tujugada.com.ar (agregador; Mendoza vale sola) ----------
TJ = {'Ciudad': 'quiniela-nacional', 'Provincia': 'quiniela_provincia_buenos_aires', 'Santa Fe': 'quiniela_santa_fe',
      'Córdoba': 'quiniela_cordoba', 'Entre Ríos': 'quiniela_entre_rios', 'Mendoza': 'quiniela_mendoza',
      'Uruguaya': 'quiniela_uruguay'}


def _tj_uno(lot, fecha):
    y, mo, d = map(int, fecha.split('-')); fd = f'{d}/{mo}/{y}'
    t = _txt(_raw(f'https://www.tujugada.com.ar/{TJ[lot]}.asp'))
    t = re.sub(r'\s+', ' ', re.sub(r'-+MENSAJE PARA EL VISITANTE.*?TUJUGADA\.COM\.AR!+', ' ', t))
    out = {}
    hs = list(re.finditer(r'\b(\d{1,2})/(\d{1,2})/(\d{4}) - \w+ (\d{1,2}:\d{2}) hs\.', t))
    for k, h in enumerate(hs):
        if f'{h.group(1)}/{h.group(2)}/{h.group(3)}' != fd: continue
        tu = _turno_hora(h.group(4))
        if not tu: continue
        seg = t[h.end(): hs[k + 1].start() if k + 1 < len(hs) else h.end() + 600]
        a = seg.find('Ubic NUMERO Ubic NUMERO')
        if a < 0: continue
        seg = seg[a + 23:]
        b = re.search(r'Letras|Quinielas del|[A-Za-z]{4,}', seg)
        if b: seg = seg[:b.start()]
        for pm in re.finditer(r'\b(\d{1,2}) (\d{3,4})\b', seg):
            p = int(pm.group(1))
            if 1 <= p <= 20: out.setdefault(tu, {}).setdefault(p, pm.group(2))
    return out


def tujugada(fecha, lots=None):
    out = {}
    lots = [l for l in (lots or LOTS) if l in TJ]
    with ThreadPoolExecutor(len(lots) or 1) as ex:
        for lot, r in zip(lots, ex.map(lambda l: _safe(_tj_uno, l, fecha), lots)):
            if r: out[lot] = r
    return out


# ---------- vivitusuerte.com (agregador, 20 premios) ----------
VTS = {'Ciudad': 'ciudad', 'Provincia': 'provincia', 'Santa Fe': 'santa+fe', 'Córdoba': 'cordoba',
       'Entre Ríos': 'entre+rios', 'Mendoza': 'mendoza', 'Uruguaya': 'montevideo'}


def _vts_uno(lot, fecha):
    s = _raw(f'https://vivitusuerte.com/pizarra/{VTS[lot]}')
    m = re.search(r'fecha-default="(\d{4}-\d{2}-\d{2})"', s)
    if not m or m.group(1) != fecha: return {}
    t = _txt(s)
    i = t.find('Pizarras de')
    if i < 0: return {}
    t = t[i:]
    out = {}
    hs = list(re.finditer(r'\b(La Previa|Primera|Matutina|Vespertina|Nocturna) 1\. ', t))
    for k, h in enumerate(hs):
        tu = 'Previa' if h.group(1) == 'La Previa' else h.group(1)
        seg = t[h.start(): hs[k + 1].start() if k + 1 < len(hs) else h.start() + 400]
        for pm in re.finditer(r'\b(\d{1,2})\. (\d{3,4})\b', seg):
            p = int(pm.group(1))
            if 1 <= p <= 20: out.setdefault(tu, {})[p] = pm.group(2)
    return out


def vivitusuerte(fecha, lots=None):
    out = {}
    lots = [l for l in (lots or LOTS) if l in VTS]
    with ThreadPoolExecutor(len(lots) or 1) as ex:
        for lot, r in zip(lots, ex.map(lambda l: _safe(_vts_uno, l, fecha), lots)):
            if r: out[lot] = r
    return out


# ---------- dejugadas.com (agregador, cabezas JSON) ----------
DJ_ID = {'1': 'Ciudad', '2': 'Provincia', '7': 'Córdoba', '3': 'Santa Fe', '5': 'Entre Ríos', '6': 'Mendoza', '4': 'Uruguaya'}
DJ_MOM = {'momento_5': 'Previa', 'momento_1': 'Primera', 'momento_2': 'Matutina', 'momento_3': 'Vespertina', 'momento_4': 'Nocturna'}


def dejugadas(fecha):
    j = json.loads(_raw(f'https://dejugadas.com/api/juegos/cabezasDiarias?fecha={fecha}'))
    if j.get('error') != 0: return {}
    out = {}
    for lid, lot in DJ_ID.items():
        for mk, tu in DJ_MOM.items():
            v = str((j.get('datos', {}).get(lid) or {}).get(mk, ''))
            if re.fullmatch(r'\d{5}', v): v = v[-4:]  # Córdoba 5 cifras: cabeza = 4 últimas (Lucas 09/12/2026)
            if re.fullmatch(r'\d{3,4}', v): out.setdefault(lot, {})[tu] = {1: v}
    return out


FUENTES = {'lotba': lotba, 'gba': gba, 'tujugada': tujugada, 'vivitusuerte': vivitusuerte, 'dejugadas': dejugadas}


def todas(fecha, lots=None, extra=None):
    """Consulta todas las fuentes en paralelo (8 s c/u, más un margen). Devuelve {fuente: datos}; las que fallan quedan afuera.
    extra: {nombre: función sin argumentos} para sumar otras lecturas (p. ej. quinielahoy) en el mismo lote."""
    jobs = {}
    ex = ThreadPoolExecutor(len(FUENTES) + len(extra or {}))
    for nm, f in FUENTES.items():
        a = (fecha, lots) if nm in ('tujugada', 'vivitusuerte') else (fecha,)
        jobs[nm] = ex.submit(f, *a)
    for nm, f in (extra or {}).items():
        jobs[nm] = ex.submit(f)
    wait(list(jobs.values()), timeout=TIMEOUT * 2 + 4)
    out, err = {}, {}
    for nm, fu in jobs.items():
        if not fu.done(): err[nm] = 'timeout'; continue
        try: out[nm] = fu.result() or {}
        except Exception as e: err[nm] = str(e)[:80]
    ex.shutdown(wait=False)
    return out, err


def _k(lot, v):
    return v[-3:] if lot == 'Uruguaya' else v


def consenso(res, qh='quinielahoy'):
    """res: {fuente: {lot: {tu: {pos: v}}}}. Devuelve {lot: {tu: {pos: (v, fuente)}}} con solo cifras seguras:
    - fuente OFICIAL de esa lotería: alcanza sola (si dos oficiales discrepan, no se carga);
    - quinielahoy: sola, como hasta ahora;
    - tujugada para Mendoza: sola (regla de Lucas);
    - otro agregador: solo si coincide con otra fuente distinta.
    Uruguaya se compara por las últimas 3 cifras."""
    cand = {}
    for src, data in res.items():
        for lot, tt in (data or {}).items():
            for tu, pp in tt.items():
                for p, v in pp.items():
                    cand.setdefault((lot, tu, int(p)), []).append((src, v))
    out = {}
    for (lot, tu, p), cs in cand.items():
        ofi = [(s, v) for s, v in cs if lot in OFICIAL.get(s, ())]
        pick = None
        if ofi:
            if len({_k(lot, v) for _, v in ofi}) == 1: pick = ofi[0]
        else:
            vals = {}
            for s, v in cs: vals.setdefault(_k(lot, v), []).append((s, v))
            if len(vals) == 1:
                (k, lst), = vals.items()
                srcs = {s for s, _ in lst}
                sola = [x for x in lst if x[0] == qh or lot in VALE_SOLA.get(x[0], ())]
                if sola: pick = sola[0]
                elif len(srcs) >= 2: pick = lst[0]
            else:
                # discrepancia entre no oficiales: se queda solo con lo que esté confirmado por 2 fuentes
                ok = [lst for lst in vals.values() if len({s for s, _ in lst}) >= 2]
                if len(ok) == 1: pick = ok[0][0]
        if pick:
            out.setdefault(lot, {}).setdefault(tu, {})[p] = (pick[1], pick[0])
    return out


if __name__ == '__main__':
    import sys, datetime
    f = sys.argv[1] if len(sys.argv) > 1 else datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-3))).strftime('%Y-%m-%d')
    t0 = time.time(); r, e = todas(f)
    print('errores', e, round(time.time() - t0, 1), 's')
    for s, d in r.items():
        print(s, {l: {t: len(pp) for t, pp in tt.items()} for l, tt in d.items()})
    c = consenso(r)
    for l, tt in c.items():
        for t, pp in tt.items():
            print(l, t, pp.get(1), len(pp))


NT_TU = {'previa': 'Previa', 'primera': 'Primera', 'matutina': 'Matutina', 'vespertina': 'Vespertina', 'nocturna': 'Nocturna'}

def notitimba_letras(fecha):
    """Lucas 11/12: letras de Ciudad PROVISORIAS desde ennotitimba (solo si LOTBA todavía no las tiene).
    Devuelve {turno: (letras, cabeza_ciudad)} solo si el JSON es de la fecha pedida."""
    try:
        d = json.loads(_raw('https://www.ennotitimba.com/datos/hoy.json', 10))
    except Exception:
        return {}
    if d.get('fecha') != fecha: return {}
    out = {}
    for f in d.get('filas') or []:
        if f.get('id') != 'nacional': continue
        for k, c in (f.get('c') or {}).items():
            l = str((c or {}).get('l') or '').strip().upper(); n = (c or {}).get('n') or ['']
            if k in NT_TU and re.fullmatch(r'[A-Z]{4}', l): out[NT_TU[k]] = (l, str(n[0] or ''))
    return out
