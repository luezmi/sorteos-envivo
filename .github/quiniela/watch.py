#!/usr/bin/env python3
# Vigilante de quiniela en GitHub Actions (Lucas 08/12/2026 19:12: "de la misma manera que el turf").
# En cada ventana de sorteo (desde la hora del sorteo hasta ~60 min después, lun-sáb) mira quinielahoy.net
# cada 30 s y sube quiniela.json (repo sorteos-envivo) apenas aparece una cabeza o un premio nuevo.
# Las tres páginas (Venezuela, Colorado, La Fortuna) releen ese único JSON cada 30 s.
# Desde 09/12/2026 además lee en paralelo fuentes.py: extracto OFICIAL de LOTBA (7 loterías), portada oficial de Provincia,
# tujugada (Mendoza vale sola), vivitusuerte y dejugadas (estos solo si coinciden con otra fuente).
# Nunca inventa: solo copia lo que muestra la fuente. Un número ya cargado no se pisa (solo se llenan huecos).
# Uruguaya: 3 cifras + miles = 1ª cifra de la cabeza de Ciudad del mismo turno (regla de Lucas 07/12).
import json, os, re, html, subprocess, sys, time, datetime, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fuentes as FU   # lectores extra (oficiales LOTBA/Provincia + agregadores), 09/12/2026

AR = datetime.timezone(datetime.timedelta(hours=-3))  # Argentina, sin horario de verano (no hay tzdata en Actions)
F = os.environ.get('OUT', 'quiniela.json')
MAX_MIN = float(os.environ.get('MAX_MIN', '70'))
FECHA_FIJA = os.environ.get('FECHA', '').strip()       # dispatch manual: leer una fecha puntual (AAAA-MM-DD)
TURNO_FIJO = os.environ.get('TURNO', '').strip()       # dispatch manual: forzar un turno
UNA_VEZ = os.environ.get('UNA_VEZ', '') == '1'
TUR = ['Previa', 'Primera', 'Matutina', 'Vespertina', 'Nocturna']
DRAW = {'Previa': 615, 'Primera': 720, 'Matutina': 900, 'Vespertina': 1080, 'Nocturna': 1260}
SLUG = {'Ciudad': 'ciudad', 'Provincia': 'provincia', 'Córdoba': 'cordoba', 'Santa Fe': 'santa-fe',
        'Entre Ríos': 'entre-rios', 'Mendoza': 'mendoza', 'Uruguaya': 'montevideo'}
SOLO = {'Uruguaya': ['Matutina', 'Nocturna']}
# Lucas 24/12/2026: horario especial 24/12 y 31/12 (programa oficial LOTBA / Lotería de Santa Fe): Previa 10:15,
# Primera 13:00, Nocturna 15:00; no hay Matutina ni Vespertina. Uruguay (cód. 4) solo en la Nocturna. Mendoza hace su
# "Matutina" propia a las 15:00 -> se guarda en la columna Nocturna. Los demás días no cambian.
ESPECIALES = {'2026-12-24', '2026-12-31'}
DRAW_ESP = {'Previa': 615, 'Primera': 780, 'Nocturna': 900}
def es_esp(): return (FECHA_FIJA or now().strftime('%Y-%m-%d')) in ESPECIALES
def norm_esp(data):
    """{lot: {tu: x}}: en día especial lo rotulado Matutina pasa a Nocturna (si está vacía); fuera Matutina/Vespertina."""
    if not es_esp() or not isinstance(data, dict): return data
    for lot in list(data):
        tt = data[lot]
        if not isinstance(tt, dict): continue
        if tt.get('Matutina') and not tt.get('Nocturna'): tt['Nocturna'] = tt['Matutina']
        tt.pop('Matutina', None); tt.pop('Vespertina', None)
    return data
def solo(lot):
    if es_esp(): return ['Nocturna'] if lot == 'Uruguaya' else list(DRAW_ESP)
    # Lucas 12/12: los sábados Uruguay sortea solo la Nocturna (en la Matutina no se la espera)
    f = FECHA_FIJA or now().strftime('%Y-%m-%d')
    if lot == 'Uruguaya' and datetime.date.fromisoformat(f).weekday() == 5: return ['Nocturna']
    return SOLO.get(lot, TUR)
FER = ['2026-12-08', '2026-12-25', '2027-01-01']
MES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre']
VENTANA = 62  # minutos después de la hora del sorteo
t0 = time.time()

def now(): return datetime.datetime.now(AR)
def sh(*a): return subprocess.run(a, capture_output=True, text=True)

def get(u):
    req = urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) Chrome/120 Safari/537.36',
                                             'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(req, timeout=8) as r:
        s = r.read().decode('utf-8', 'ignore')
    return html.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', s)))

def fecha_txt(f):
    y, m, d = map(int, f.split('-'))
    return f'{d} de {MES[m - 1]} de {y}'

def turnos_activos(n, fecha):
    if TURNO_FIJO: return [TURNO_FIJO]
    if fecha in FER or n.weekday() == 6: return []
    m = n.hour * 60 + n.minute
    out = []
    esp = fecha in ESPECIALES
    for t, d in (DRAW_ESP if esp else DRAW).items():
        fin = d + VENTANA
        if not esp and t == 'Nocturna' and n.weekday() == 2: fin += 60   # Santa Fe los miércoles sortea la Nocturna a las 22:00
        if d - 10 <= m < fin: out.append(t)
    return out

def pizarra(lot, fecha, hoy):
    """{turno: {pos: 'nnnn'}} de la página de la lotería; solo si es de la fecha pedida."""
    slug = SLUG[lot]
    u = f'https://quinielahoy.net/{slug}' if fecha == hoy else f'https://quinielahoy.net/resultados/{fecha}/{slug}'
    t = get(u + ('&' if '?' in u else '?') + 'v=' + str(int(time.time())))
    if fecha_txt(fecha) not in t: return {}
    i = t.find(fecha_txt(fecha) + ' Hoy')
    if i < 0: i = t.find('Resultados de Hoy')
    if i < 0: i = t.find(fecha_txt(fecha))
    t = t[i:]
    j = t.find(' Quiniela de ', 200)
    if j > 0: t = t[:j]
    out = {}
    heads = [(m.start(), m.group(1)) for m in re.finditer(r'\b(Previa|Primera|Matutina|Vespertina|Nocturna) \d{1,2}:\d{2} hs', t)]
    for k, (a, tu) in enumerate(heads):
        b = heads[k + 1][0] if k + 1 < len(heads) else len(t)
        seg = t[a:b]
        if 'Sin resultados' in seg: continue
        for pm in re.finditer(r'\b(\d{1,2}) º (\d{3,4})\b', seg):
            p = int(pm.group(1))
            if 1 <= p <= 20: out.setdefault(tu, {})[p] = pm.group(2)
    return out

def portada(fecha):
    """Cabezas de hoy desde la portada (bloque 'Resultados de Hoy', la misma fuente que usa cabezas_now.py)."""
    q = get('https://quinielahoy.net/?v=' + str(int(time.time())))
    i = q.find('Resultados de Hoy')
    if i < 0 or fecha_txt(fecha) not in q[i:i + 120]: return {}
    q = q[i:i + 6000]; out = {}
    names = ['Ciudad', 'Provincia', 'Córdoba', 'Santa Fe', 'Entre Ríos', 'Mendoza', 'Montevideo']
    for nm in names:
        a = q.find(nm + ' ' if nm != 'Montevideo' else 'Montevideo UY')
        if a < 0: continue
        cand = [q.find(x, a + 5) for x in names + ['Chaco', 'Quiniela Hoy en'] if q.find(x, a + 5) > a]
        seg = q[a:min(cand) if cand else len(q)]
        key = 'Uruguaya' if nm == 'Montevideo' else nm
        for tu in TUR:
            m = re.search(tu + r' (\d{3,4})\b', seg)
            if m: out.setdefault(key, {})[tu] = m.group(1)
    return out

def cargar():
    try:
        return json.load(open(F, encoding='utf-8'))
    except Exception:
        return {}

def unir(base, otro):
    """Llena huecos de base con lo de otro (nunca pisa un número ya cargado)."""
    if otro.get('fecha') != base.get('fecha'): return False
    ch = False
    for lot, tt in (otro.get('res') or {}).items():
        for tu, arr in tt.items():
            cur = base.setdefault('res', {}).setdefault(lot, {}).setdefault(tu, [''] * 20)
            for i, v in enumerate(arr[:20]):
                if v and not cur[i]: cur[i] = v; ch = True
    bp = base.setdefault('letras_prov', {}); op = otro.get('letras_prov') or {}
    for tu, l in (otro.get('letras') or {}).items():
        if not l: continue
        if not base.setdefault('letras', {}).get(tu):
            base['letras'][tu] = l; ch = True
            if op.get(tu): bp[tu] = True
        elif bp.get(tu) and not op.get(tu):
            base['letras'][tu] = l; bp.pop(tu, None); ch = True     # la oficial reemplaza a la provisoria
    for lot, tt in (otro.get('cab') or {}).items():
        for tu, v in tt.items():
            c = base.setdefault('cab', {}).setdefault(lot, {})
            if v and not c.get(tu): c[tu] = v; ch = True
    return ch

def qh_todo(fecha, hoy, lots):
    """quinielahoy.net (pizarras por lotería en paralelo + portada de hoy) como una fuente más."""
    from concurrent.futures import ThreadPoolExecutor
    out = {}
    with ThreadPoolExecutor(len(lots) + 1) as ex:
        fs = {lot: ex.submit(pizarra, lot, fecha, hoy) for lot in lots}
        fp = ex.submit(portada, fecha) if fecha == hoy else None
        for lot, f in fs.items():
            try:
                r = f.result()
                if r: out[lot] = r
            except Exception as e:
                print('quinielahoy', lot, e)
        if fp:
            try:
                for lot, tt in fp.result().items():
                    if lot in lots:
                        for tu, v in tt.items(): out.setdefault(lot, {}).setdefault(tu, {}).setdefault(1, v)
            except Exception as e:
                print('portada', e)
    return out

AVISADO = set()

def paso(d):
    n = now()
    hoy = n.strftime('%Y-%m-%d')
    fecha = FECHA_FIJA or hoy
    act = turnos_activos(n, fecha)
    if not act: return False, False
    if d.get('fecha') != fecha:
        d.clear(); d.update({'fecha': fecha, 'cab': {}, 'res': {}, 'fuente': 'quinielahoy.net'})
    cambio = False
    pend = False
    lots = []
    for lot in SLUG:
        tts = [t for t in act if t in solo(lot)]
        if not tts: continue
        if all(len([x for x in (d.get('res', {}).get(lot, {}).get(t) or []) if x]) == 20 for t in tts):
            continue
        lots.append(lot)
    if not lots:
        # números completos: se sigue consultando LOTBA solo si faltan letras o son provisorias (Lucas 11/12)
        if any(not (d.get('letras') or {}).get(t) or (d.get('letras_prov') or {}).get(t) for t in act): lots = ['Ciudad']
        else: return False, False
    # todas las fuentes en paralelo (8 s c/u); si una falla se sigue con las demás
    res, err = FU.todas(fecha, lots, extra={'quinielahoy': lambda: qh_todo(fecha, hoy, lots)})
    for _src in res.values(): norm_esp(_src)   # Lucas 24/12: horario especial
    if es_esp():
        for _tu in ('Matutina', 'Vespertina'): FU.LETRAS.pop(_tu, None)
    for k, v in err.items(): print('fuente', k, 'falló:', v, flush=True); pend = True
    for tu, l in list(FU.LETRAS.items()):   # Lucas 09/12: letras de Ciudad desde LOTBA, apenas salen
        if tu in act and d.setdefault('letras', {}).get(tu) != l:
            d['letras'][tu] = l; cambio = True
            print(now().strftime('%H:%M:%S'), 'letras Ciudad', tu, l, flush=True)
        if tu in act and (d.get('letras_prov') or {}).pop(tu, None):
            cambio = True; print(now().strftime('%H:%M:%S'), 'letras', tu, 'confirmadas por LOTBA', l, flush=True)
    # Lucas 11/12: si LOTBA todavía no las publicó, letras provisorias de ennotitimba (candado: su cabeza de
    # Ciudad tiene que coincidir con la nuestra del mismo turno); se reemplazan cuando sale la oficial.
    falta_l = [tu for tu in act if not (d.get('letras') or {}).get(tu)]
    if falta_l:
        for tu, (l, cab) in FU.notitimba_letras(fecha).items():
            if es_esp() and tu == 'Vespertina': continue
            if es_esp() and tu == 'Matutina': tu = 'Nocturna'   # 24/12: la de las 15 puede venir rotulada Matutina
            if tu not in falta_l: continue
            nuestra = (d.get('cab', {}).get('Ciudad', {}) or {}).get(tu, '')
            if not nuestra or cab != nuestra: continue
            d.setdefault('letras', {})[tu] = l; d.setdefault('letras_prov', {})[tu] = True; cambio = True
            print(now().strftime('%H:%M:%S'), 'letras PROVISORIAS ennotitimba', tu, l, flush=True)
    seg = FU.consenso(res)            # solo cifras seguras (oficial sola; agregador solo si coincide con otra fuente)
    for lot in SLUG:
        if lot not in lots: continue
        for tu in act:
            if tu not in solo(lot): continue
            vals = (seg.get(lot) or {}).get(tu) or {}
            if lot == 'Uruguaya':
                cc = (d.get('res', {}).get('Ciudad', {}).get(tu) or [''])[0] or d.get('cab', {}).get('Ciudad', {}).get(tu, '')
                if not cc: pend = pend or bool(vals); continue     # sin cabeza de Ciudad no se puede armar la cifra de miles
                # 29/12: la cifra de miles es la del premio de Ciudad en la MISMA posición (antes usaba la cabeza para los 20;
                # Uruguaya Matutina 29-12 salió 3776... y la oficial LOTBA era 1776...). La oficial (lotba, 4 cifras) va tal cual.
                cr = d.get('res', {}).get('Ciudad', {}).get(tu) or []
                _v2 = {}
                for p, (v, src) in vals.items():
                    if src == 'lotba' and len(v) == 4: _v2[p] = (v, src); continue
                    c = (cr[p - 1] if 0 < p <= len(cr) else '') or (cc if p == 1 else '')
                    if c: _v2[p] = (c[0] + v[-3:], src)
                    else: pend = True     # falta ese premio de Ciudad: se arma en la próxima vuelta
                vals = _v2
            cur = d.setdefault('res', {}).setdefault(lot, {}).setdefault(tu, [''] * 20)
            nuevos = {}
            for p, (v, src) in sorted(vals.items()):
                if not 1 <= p <= 20: continue
                if not cur[p - 1]:
                    cur[p - 1] = v; cambio = True; nuevos.setdefault(src, []).append(p)
                    if p == 1:
                        d.setdefault('cab', {}).setdefault(lot, {})[tu] = v
                        d.setdefault('origen', {}).setdefault(lot, {})[tu] = src
                        print(now().strftime('%H:%M:%S'), 'cabeza', lot, tu, v, 'fuente', src, flush=True)
                elif cur[p - 1][-3:] != v[-3:] and src in ('lotba', 'gba') and (lot, tu, p) not in AVISADO:
                    AVISADO.add((lot, tu, p))
                    print('DIFERENCIA', lot, tu, p, 'cargado', cur[p - 1], 'oficial', v, '(no se pisa)', flush=True)
            for src, ps in nuevos.items():
                print(now().strftime('%H:%M:%S'), lot, tu, 'premios', ps, 'fuente', src,
                      '(%d/20)' % len([x for x in cur if x]), flush=True)
            if not all(cur): pend = True
    # quitar turnos vacíos para no ensuciar
    for lot in list(d.get('res', {})):
        for tu in list(d['res'][lot]):
            if not any(d['res'][lot][tu]): del d['res'][lot][tu]
        if not d['res'][lot]: del d['res'][lot]
    pend2 = False
    for tu in act:
        if not (d.get('letras') or {}).get(tu) or (d.get('letras_prov') or {}).get(tu): pend2 = True
    for lot in SLUG:
        for tu in act:
            if tu not in solo(lot): continue
            # Lucas 09/12: los miércoles la Nocturna de Santa Fe sale a las 22:00; antes de esa hora
            # no se espera colgado: la corrida termina y la toma la corrida de las 22:05.
            if lot == 'Santa Fe' and tu == 'Nocturna' and n.weekday() == 2 and n.hour < 22 and not es_esp(): continue
            arr = d.get('res', {}).get(lot, {}).get(tu) or []
            if len([x for x in arr if x]) < 20: pend2 = True
    return cambio, pend2

CF_W = 'https://quiniela.elegitagencia.workers.dev/'   # Lucas 12/12: números al segundo vía Cloudflare (GitHub queda de respaldo)
def cf_put(d):
    k = os.environ.get('CF_WRITE_KEY')
    if not k: return
    try:
        req = urllib.request.Request(CF_W + F, method='PUT', data=json.dumps(d, ensure_ascii=False, separators=(',', ':')).encode('utf-8'),
                                     headers={'X-Key': k, 'Content-Type': 'application/json', 'User-Agent': 'quiniela-bot'})
        with urllib.request.urlopen(req, timeout=8) as r: print('cloudflare', r.status, flush=True)
    except Exception as e: print('cloudflare error', e, flush=True)

def publicar(d):
    d['actualizado'] = now().strftime('%Y-%m-%d %H:%M:%S'); d['ts'] = int(time.time())
    for intento in range(4):
        # 12/12: arranque limpio en cada intento (antes, tras un push rechazado quedaba el índice sucio / rebase trabado
        # y el pull --rebase fallaba para siempre: GitHub dejó de recibir datos a las 10:23:47 mientras Cloudflare seguía)
        sh('git', 'rebase', '--abort'); sh('git', 'fetch', '-q', 'origin'); sh('git', 'reset', '-q', '--hard', '@{u}')
        remoto = cargar()
        unir(d, remoto)                                   # si otro proceso subió algo, se conserva
        if intento == 0: cf_put(d)                        # primero Cloudflare (se ve al segundo), después GitHub
        json.dump(d, open(F, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
        sh('git', 'add', F)
        if sh('git', 'diff', '--cached', '--quiet').returncode == 0: return
        sh('git', 'commit', '-q', '-m', 'Quiniela ' + d['actualizado'])
        if sh('git', 'push', '-q').returncode == 0:
            print('subido', d['actualizado'], flush=True); return
        time.sleep(1 + intento)
    print('no se pudo subir', flush=True)

# Lucas 24/12: en día especial, si arranca hasta 70 min antes de un sorteo (p. ej. el disparo de las 12:00 para la
# Primera de las 13:00), espera la ventana en vez de salir, y el tope MAX_MIN cuenta desde ahí.
if not TURNO_FIJO and es_esp():
    _n = now(); _m = _n.hour * 60 + _n.minute
    _prox = [d for d in DRAW_ESP.values() if _m < d - 10 <= _m + 70]
    if _prox and not turnos_activos(_n, FECHA_FIJA or _n.strftime('%Y-%m-%d')):
        _w = (_prox[0] - 10 - _m) * 60 - _n.second
        print('día especial: espero', _w // 60, 'min hasta la ventana', flush=True)
        time.sleep(max(0, _w)); t0 = time.time()
d = cargar()
sh('git', 'pull', '-q', '--rebase')
d2 = cargar()
if d2.get('fecha') == d.get('fecha'): unir(d, d2)
while time.time() - t0 < MAX_MIN * 60:
    try:
        cambio, seguir = paso(d)
        if cambio: publicar(d)
        else:
            # si alguien pisó quiniela.json (p. ej. un push forzado), se restituye lo nuestro
            sh('git', 'rebase', '--abort'); sh('git', 'fetch', '-q', 'origin'); sh('git', 'reset', '-q', '--hard', '@{u}'); r = cargar()
            if d.get('fecha') and r != d and r.get('fecha') in (None, d.get('fecha')):
                tmp = json.loads(json.dumps(r)) if r else {'fecha': d['fecha']}
                if not r or unir(tmp, d): publicar(d)
    except Exception as e:
        print('error', e, flush=True); seguir = True
    if UNA_VEZ: break
    if not seguir:
        print('nada pendiente en esta ventana', flush=True); break
    time.sleep(int(os.environ.get('PASO', '7')))   # Lucas 12/12: cada 7 s (antes 30)
