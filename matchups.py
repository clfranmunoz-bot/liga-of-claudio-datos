"""Matchups (% de victoria contra cada rival de la misma línea) y dúos (con cada aliado de
otra línea) de LAS, Norteamérica y Corea, con partidas clasificatorias solo/dúo de Esmeralda o
más de la API de Riot. Suma día a día en estado/{región}/{parche}.json y publica en
publico/{región}/. China va en china.py: no está en esa API.
Con «items», los ítems que más compra cada campeón por línea, de todas las regiones juntas: publico/items.json.

Uso: RIOT_API_KEY=... python3 matchups.py americas|asia   (solo biblioteca estándar)
     python3 matchups.py items   (sin clave ni red: lee estado/)
"""
import http.client
import itertools
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

AQUI = Path(__file__).parent
# carpeta: (nombre, plataforma de los jugadores, servidor de las partidas). El límite de la clave es
# por servidor: las que lo comparten van en la misma corrida, de a un jugador cada una.
REGIONES = {
    'las': ('LAS', 'la2', 'americas'),
    'na': ('Norteamérica', 'na1', 'americas'),
    'kr': ('Corea', 'kr', 'asia'),
}
DDRAGON = 'https://ddragon.leagueoflegends.com'
COLA = 420
LINEAS = ('TOP', 'JUNGLE', 'MIDDLE', 'BOTTOM', 'UTILITY')
# Las reglas de los datos que trae la app (tool/clasificatorias.py): con 100 partidas el error típico
# es de 5 puntos; los dúos son muchos más y piden 200; y una línea cuenta para un campeón si juega
# ahí 1 de cada 10 de sus partidas.
CRUCE, DUO, PARTE = 100, 200, 0.1
# Clave personal: 20 por segundo y 100 cada 2 minutos, con margen. 9 cada 10 s reparte
# las 90 de los 2 min en vez de soltarlas en ráfaga (league-v4 tiene límites propios más bajos).
LIMITES = ((18, 1), (9, 10), (90, 120))
TOPE = float(os.environ.get('MINUTOS') or 330) * 60  # un job de Actions muere a las 6 h
INICIO = time.monotonic()
DIAS = 14  # un parche dura unas dos semanas
POR_JUGADOR = 20  # últimas partidas por jugador: más jugadores distintos por día
# Con 90.000 partidas, 120 de los 173 campeones tienen cinco o más rivales con 100. Si el parche nuevo
# no las junta se le suman los anteriores, y si ni así alcanza no se publica: la app sigue con Europa.
MINIMO = 90000
PARCHES = 3  # los que se guardan para eso
# Los ítems piden mucho menos que los cruces: con 10.000, hasta el campeón menos jugado pasa de 90.
ITEMS = 10000


def parche(version):
    """'16.23.735.1234' -> (16, 23). Tupla para que 16.9 sea menor que 16.10."""
    mayor, menor = version.split('.')[:2]
    return int(mayor), int(menor)


def items_completos(item_json):
    """Ids de ítems completos según item.json: de la Grieta, se arman con algo y no
    sirven para otro (como el grupo Completos de la app). Fuera botas (etiqueta Boots
    o se arman con una), consumibles y variantes de otros modos (id de 6 cifras).
    Quedan las mejoras del ítem de soporte: son el ítem final del soporte."""
    d = item_json['data']
    botas = {k for k, i in d.items() if 'Boots' in i.get('tags', [])}
    return {int(k) for k, i in d.items()
            if len(k) <= 4 and i.get('maps', {}).get('11') and i.get('from') and not i.get('into')
            and 'Consumable' not in i.get('tags', []) and not botas & {k, *i['from']}}


def sumar(d, clave, gano):
    c = d.setdefault(clave, [0, 0])
    c[0] += 1
    c[1] += int(gano)


def agregar(e, partida, completos):
    """Suma una partida de match-v5 al estado. Devuelve si contó."""
    info, id_ = partida['info'], partida['metadata']['matchId']
    if id_ in e['vistos'] or parche(info['gameVersion']) != parche(e['parche']):
        return False
    e['vistos'].add(id_)
    if info['gameDuration'] < 300:  # remake
        return False
    e['partidas'] += 1
    por_linea = {}
    for j in info['participants']:
        por_linea.setdefault(j['teamPosition'], []).append(j)
    for pos in LINEAS:
        js = por_linea.get(pos, [])
        if len(js) == 2 and js[0]['teamId'] != js[1]['teamId']:
            for yo, rival in (js, js[::-1]):
                sumar(e['lineas'].setdefault(pos, {}).setdefault(str(yo['championId']), {}), str(rival['championId']), yo['win'])
                # El '0' son todas sus partidas. Un set para no contar dos veces el mismo ítem.
                for item in {0} | {yo['item%d' % n] for n in range(7)} & completos:
                    sumar(e['items'].setdefault(pos, {}).setdefault(str(yo['championId']), {}), str(item), yo['win'])
    # Dúos del mismo equipo, una vez por par de líneas ('TOP-JUNGLE': {top: {jungla: …}}).
    # ponytail: pares, no equipos de 5: un equipo exacto casi nunca se repite; la app arma la composición con los pares.
    for a, b in itertools.combinations(LINEAS, 2):
        for ja in por_linea.get(a, []):
            for jb in por_linea.get(b, []):
                if ja['teamId'] == jb['teamId']:
                    sumar(e['duos'].setdefault(f'{a}-{b}', {}).setdefault(str(ja['championId']), {}), str(jb['championId']), ja['win'])
    return True


def sumar_rivales(lineas):
    """{línea: {campeón: [partidas, victorias]}} desde los cruces."""
    return {l: {c: [sum(x[i] for x in xs.values()) for i in (0, 1)] for c, xs in cs.items()} for l, cs in lineas.items()}


def que_juega(totales):
    """Pares (línea, campeón) sin las líneas donde casi no juega."""
    suma = {}
    for cs in totales.values():
        for c, (n, _) in cs.items():
            suma[c] = suma.get(c, 0) + n
    return {(l, c) for l, cs in totales.items() for c, (n, _) in cs.items() if n >= PARTE * suma[c]}


def con_reglas(totales, lineas, duos):
    """Los tres conteos sin las líneas donde el campeón casi no juega ni los pares con pocas partidas."""
    juega = que_juega(totales)

    def filtrar(d, minimo):
        r = {}
        for clave, cs in d.items():
            la, _, lb = clave.partition('-')
            f = {c: g for c, xs in cs.items() if (la, c) in juega
                 and (g := {x: n for x, n in xs.items() if n[0] >= minimo and (lb or la, x) in juega})}
            if f:
                r[clave] = f
        return r

    return {'totales': {l: {c: n for c, n in cs.items() if (l, c) in juega} for l, cs in totales.items()},
            'lineas': filtrar(lineas, CRUCE), 'duos': filtrar(duos, DUO)}


def juntar(estados, campo):
    """Suma {clave: {campeón: {x: [partidas, victorias]}}} de varios parches."""
    r = {}
    for e in estados:
        for clave, cs in e[campo].items():
            for c, xs in cs.items():
                d = r.setdefault(clave, {}).setdefault(c, {})
                for x, (n, v) in xs.items():
                    a = d.setdefault(x, [0, 0])
                    a[0] += n
                    a[1] += v
    return r


def miles(n):
    return f'{n:,}'.replace(',', '.')


def en_parches(estados):
    parches = list(dict.fromkeys(e['parche'] for e in estados))
    return ('parches ' if len(parches) > 1 else 'parche ') + ' + '.join(parches)


def armar(estados, nombre):
    """Lo que lee la app, con los parches justos (del más nuevo al más viejo) para llegar a MINIMO; None si no alcanzan."""
    usados, n = [], 0
    for e in estados:
        if n < MINIMO:
            usados.append(e)
            n += e['partidas']
    if n < MINIMO:
        return None
    lineas = juntar(usados, 'lineas')
    totales = sumar_rivales(lineas)
    return {'origen': f'{miles(n)} partidas clasificatorias de {nombre} (Esmeralda o más), {en_parches(usados)}. Solo cruces con {CRUCE} partidas o más.',
            'parche': usados[0]['parche'], 'partidas': n, **con_reglas(totales, lineas, juntar(usados, 'duos'))}


def armar_items(estados):
    """Lo que tenía cada campeón al terminar, {línea: {campeón: [partidas, {ítem: partidas}]}}, del más usado al menos;
    con los parches justos para llegar a ITEMS y None si no alcanzan. Sin victorias: el que va ganando alcanza a comprar
    más, así que todo ítem caro «gana»."""
    usados, n = [], 0
    for e in sorted(estados, key=lambda e: parche(e['parche']), reverse=True):
        if n < ITEMS or e['parche'] == usados[-1]['parche']:
            usados.append(e)
            n += e['partidas']
    if n < ITEMS:
        return None
    juega = que_juega(sumar_rivales(juntar(usados, 'lineas')))
    r = {}
    for l, cs in juntar(usados, 'items').items():
        for c, xs in cs.items():
            total = xs.pop('0')[0]
            if (l, c) in juega and total >= CRUCE:
                r.setdefault(l, {})[c] = [total, {i: k for i, (k, _) in sorted(xs.items(), key=lambda x: -x[1][0]) if k >= PARTE * total}]
    return {'origen': f'{miles(n)} partidas clasificatorias de LAS, Norteamérica y Corea (Esmeralda o más), {en_parches(usados)}',
            'items': r}


def publicar_items():
    estados = [cargar(r, a.stem) for r in REGIONES for a in (AQUI / 'estado' / r).glob('*.json')]
    if datos := armar_items(estados):
        escribir(AQUI / 'publico' / 'items.json', datos, separators=(',', ':'))
    print('Ítems:', f"{sum(map(len, datos['items'].values()))} campeones por línea" if datos else f'faltan partidas para {miles(ITEMS)}')


def escribir(ruta, datos, **formato):
    # Archivo temporal + os.replace: si el job muere a mitad, el JSON anterior queda sano.
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix('.tmp')
    tmp.write_text(json.dumps(datos, ensure_ascii=False, **formato), encoding='utf-8')
    os.replace(tmp, ruta)


def publicar(region, datos):
    """publico/{región}/: matchups.json y, para no bajarlo entero por gusto, ultimo.json. Nunca publico/ultimo.json:
    la app 0.16.0 lo lee y cambiaría sus datos por esos sin mirar si alcanzan."""
    carpeta = AQUI / 'publico' / region
    escribir(carpeta / 'matchups.json', datos, separators=(',', ':'))
    escribir(carpeta / 'ultimo.json', {'parche': datos['parche'], 'partidas': datos['partidas'], 'archivo': 'matchups.json',
                                       'generado': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%MZ')})


def cargar(region, p):
    try:
        e = json.loads((AQUI / 'estado' / region / f'{p}.json').read_text(encoding='utf-8'))
    except FileNotFoundError:
        e = {'parche': p, 'partidas': 0, 'vistos': [], 'lineas': {}, 'duos': {}, 'items': {}}
    e['vistos'] = set(e['vistos'])
    # shortcut: lo juntado hasta el 2-ene-2027 (16.24) no dice la línea de los ítems; se salva el de quien juega una sola.
    # Quitar cuando ese parche salga de estado/.
    if set(e['items']) - set(LINEAS):
        viejos, e['items'] = e['items'], {}
        totales = sumar_rivales(e['lineas'])
        juega = que_juega(totales)
        for c, xs in viejos.items():
            suyas = [l for l in LINEAS if (l, c) in juega]
            if len(suyas) == 1:
                todas = [sum(cs[c][i] for cs in totales.values() if c in cs) for i in (0, 1)]
                e['items'].setdefault(suyas[0], {})[c] = {'0': todas, **xs}
    return e


def guardar(region, e):
    escribir(AQUI / 'estado' / region / f"{e['parche']}.json", {**e, 'vistos': sorted(e['vistos'])}, separators=(',', ':'))


def cerrar(region):
    """Publica lo juntado y borra los parches que ya no se suman."""
    rutas = sorted((AQUI / 'estado' / region).glob('*.json'), key=lambda r: parche(r.stem), reverse=True)
    for vieja in rutas[PARCHES:]:
        vieja.unlink()
    estados = [cargar(region, r.stem) for r in rutas[:PARCHES]]
    if datos := armar(estados, REGIONES[region][0]):
        publicar(region, datos)
    print(f'{REGIONES[region][0]}:', ', '.join(f"{e['parche']} {miles(e['partidas'])}" for e in estados), '· publicada' if datos else f'· faltan para {miles(MINIMO)}')


def queda():
    return time.monotonic() - INICIO < TOPE


class Limitador:
    """Espera lo justo para no pasar ningún límite (n solicitudes por ventana en s)."""

    def __init__(self, limites=LIMITES, reloj=time.monotonic, dormir=time.sleep):
        self.limites, self.reloj, self.dormir = limites, reloj, dormir
        self.hechas = deque(maxlen=max(n for n, _ in limites))

    def esperar(self):
        for n, ventana in self.limites:
            if len(self.hechas) >= n:
                falta = self.hechas[-n] + ventana - self.reloj()
                if falta > 0:
                    self.dormir(falta)
        self.hechas.append(self.reloj())


def pedir(url, lim=None, **extra):
    """GET de JSON. Con limitador es la API de Riot y lleva la clave (solo en la
    cabecera: el log de un repo público lo ve cualquiera). 401/403 cortan todo; cualquier
    otra falla tras 5 intentos, o pasado el TOPE, -> None (quien llama lo salta). [extra]: más cabeceras."""
    cabeceras = {'User-Agent': 'loc-datos', **extra}
    if lim:
        cabeceras['X-Riot-Token'] = os.environ['RIOT_API_KEY'].strip()  # sin el salto de línea pegado
    for _ in range(5):
        if not queda():
            return None
        if lim:
            lim.esperar()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=cabeceras), timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if lim and e.code in (401, 403):
                sys.exit(f'Riot respondió {e.code}: revisa el secreto RIOT_API_KEY')
            if e.code == 429:
                time.sleep(float(e.headers.get('Retry-After') or 10))
                continue  # cuenta como intento
            if e.code < 500:
                return None  # 404 u otro 4xx: no sirve reintentar
        except (OSError, http.client.HTTPException, ValueError):
            pass  # conexión cortada o respuesta incompleta: se reintenta
        time.sleep(5)
    return None


def jugadores(plataforma, lim):
    """puuid al azar de Esmeralda IV a Retador, mientras quede tiempo. De a páginas sueltas: en Norteamérica
    y Corea la lista completa son más de mil solicitudes, y en una corrida alcanza para unos 700 jugadores."""
    base = f'https://{plataforma}.api.riotgames.com/lol/league/v4'
    altos = [x for liga in ('challenger', 'grandmaster', 'master')
             for x in (pedir(f'{base}/{liga}leagues/by-queue/RANKED_SOLO_5x5', lim) or {}).get('entries', [])]
    yield from al_azar(altos)
    # Cuántas páginas tiene cada división: parte alto y baja al topar con una vacía. También es su peso en el sorteo.
    paginas = {f'{tier}/{division}': 1000 for tier in ('DIAMOND', 'EMERALD') for division in ('I', 'II', 'III', 'IV')}
    while paginas and queda():
        d = random.choices(list(paginas), weights=paginas.values())[0]
        n = random.randint(1, paginas[d])
        r = pedir(f'{base}/entries/RANKED_SOLO_5x5/{d}?page={n}', lim)
        if r:
            yield from al_azar(r)
        elif r is not None:  # vacía, no una falla de red
            paginas[d] = n - 1
            if n == 1:
                del paginas[d]


def al_azar(entradas, n=20):
    puuids = [x['puuid'] for x in entradas if x.get('puuid')]
    return random.sample(puuids, min(n, len(puuids)))


class ParcheNuevo(Exception):
    """Data Dragon atrasado el día de parche: se corta y la próxima corrida sigue."""


def sumar_jugador(puuid, e, servidor, completos, lim):
    """Suma al estado las últimas partidas de un jugador. Devuelve cuántas contaron."""
    base = f'https://{servidor}.api.riotgames.com/lol/match/v5/matches'
    desde = int(time.time()) - DIAS * 86400
    actual, nuevas = parche(e['parche']), 0
    for id_ in pedir(f'{base}/by-puuid/{puuid}/ids?queue={COLA}&startTime={desde}&count={POR_JUGADOR}', lim) or []:
        if not queda():
            break
        if id_ in e['vistos']:
            continue
        m = pedir(f'{base}/{id_}', lim)
        try:
            v = parche(m['info']['gameVersion'])
            if v > actual:
                raise ParcheNuevo
            if v < actual:
                break  # los ids vienen del más nuevo al más viejo: el resto también es viejo
            nuevas += agregar(e, m, completos)
        except (KeyError, TypeError, ValueError):
            continue  # None, sin info o gameVersion vacío: se salta
    return nuevas


def version_actual():
    return (pedir(f'{DDRAGON}/api/versions.json') or sys.exit('Data Dragon no responde'))[0]


def main(grupo):
    if not os.environ.get('RIOT_API_KEY', '').strip():
        print('::warning::Falta el secreto RIOT_API_KEY: no se juntó nada')
        return
    version = version_actual()
    completos = items_completos(pedir(f'{DDRAGON}/cdn/{version}/data/es_MX/item.json') or sys.exit('Data Dragon no responde'))
    lim = Limitador()
    regiones = [r for r, (_, _, servidor) in REGIONES.items() if servidor == grupo]
    fuentes = {r: jugadores(REGIONES[r][1], lim) for r in regiones}
    estados = {r: cargar(r, '%d.%d' % parche(version)) for r in regiones}
    nuevas, sin_guardar = dict.fromkeys(regiones, 0), dict.fromkeys(regiones, 0)
    try:
        while fuentes and queda():
            for r in list(fuentes):
                puuid = next(fuentes[r], None)
                if puuid is None:
                    del fuentes[r]
                    continue
                n = sumar_jugador(puuid, estados[r], grupo, completos, lim)
                nuevas[r] += n
                sin_guardar[r] += n
                if sin_guardar[r] >= 500:
                    guardar(r, estados[r])
                    sin_guardar[r] = 0
    except ParcheNuevo:
        pass
    finally:
        for r in regiones:
            if nuevas[r]:  # clave mala o nada nuevo: no se toca nada
                guardar(r, estados[r])
                cerrar(r)


if __name__ == '__main__':
    publicar_items() if sys.argv[1] == 'items' else main(sys.argv[1])
