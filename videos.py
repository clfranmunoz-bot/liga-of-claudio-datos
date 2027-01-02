"""Los videos que muestra LOC: partidas completas de las ligas y lo último de algunos streamers.
Salen de la API oficial de YouTube (https://developers.google.com/youtube/v3): sus términos no dejan leer el
sitio ni sus listas RSS con un programa. Los títulos se ordenan acá, para arreglarlos sin publicar otra app.
Los streamers se eligen desde LOC, que abre una solicitud (issue) de GitHub: «Agregar streamer: nombre».

Uso: YOUTUBE_API_KEY=… python3 videos.py   (solo biblioteca estándar; con 50 streamers, unas 180 de las 10.000 consultas diarias gratis cada vez)
"""
import json
import os
import re
import sys
from collections import Counter
from datetime import date, datetime, timezone
from urllib.parse import urlencode

import matchups as m

API = 'https://www.googleapis.com/youtube/v3/'
# En orden de preferencia: si dos canales dieron la misma serie, queda el primero.
LIGAS = {
    'UC-I8d_BjKP6MMsYjZhAtjIA': ('LoL Esports LATAM', 'español'),
    'UC2wEAJh2xTeDeP4MXs-JYJQ': ('LACE LATAM', 'español'),
    'UCKVlixycWmapnGQ_wht4cHQ': ('LCK Global', 'inglés'),
    'UCWWZjhmokTbezUQr1kbbEYQ': ('LEC', 'inglés'),
    'UCSF_aFGIIIoWY30GVV19TKA': ('LCS', 'inglés'),
    'UC0uDpQfU-FwY571UEhgd87Q': ('LPL', 'inglés'),
    'UCvqRdlKsE5Q8mf8YXbdIJLw': ('LoL Esports', 'inglés'),
    'UC48rkTlXjRd6pnqqBkdV0Mw': ('CBLOL', 'portugués'),
}
# Werlyb, Caedrel, Thebausffs y Doublelift: los del comienzo. Después manda streamers.json, en la rama de los videos.
STREAMERS = ['UCs4tgNAXxQd_EZaPnOhtrpw', 'UCOFiUtKui6-x4T-J7_DgCag', 'UCu7ODDeIZ4x1rJwM1LCVL8w', 'UCrPCP1oaOr0AEs2JdxzfOFA']
IDIOMAS = {'es': 'español', 'en': 'inglés', 'pt': 'portugués', 'fr': 'francés', 'de': 'alemán', 'ko': 'coreano', 'ja': 'japonés', 'zh': 'chino', 'vi': 'vietnamita'}
PAIS = 'CL'
PARTIDA, CORTO = 20 * 60, 3 * 60  # una partida dura más; los videos verticales llegan a 3 minutos
PARTIDAS, POR_STREAMER = 40, 15
PAGINAS = 4  # de a 50: las ligas suben muchos videos cortos entre partida y partida

EQUIPOS = re.compile(r'(?:([^:]+):\s*)?(\S.*?)\s+(?:vs\.?|x)\s+(\S.*)', re.I)
JUEGO = re.compile(r'(?:juego|game|jogo|partida)\s*(\d)', re.I)
# CBLOL: 'LOS (LOS) x (TLAW) Team Liquid Alienware'. Con la sigla se reconoce la misma serie en otro canal.
SIGLAS = re.compile(r'.*\(([A-Z0-9]{2,5})\)\s*(x|vs\.?)\s*\(([A-Z0-9]{2,5})\).*', re.I)
RESUMEN = re.compile(r'highlight|resumen|melhores|vertical|recap', re.I)
# Lo escribe LOC, pero el repo es público: no se acepta otra forma. Al quitar va el nombre del canal, que puede ser cualquiera.
SOLICITUD = re.compile(r'(Agregar) streamer: @?([\w.·-]{3,30})|(Quitar) streamer: (.+)')
SOBRA = re.compile(r'(?:bo|md)\s*\d|(?:d[ií]a|day)\s*\d+|d\d+ s\d+|!.*|', re.I)


def segundos(duracion):
    """'PT1H2M3S' -> 3723. Los estrenos que no empiezan no la traen."""
    d, h, mi, s = (int(x or 0) for x in re.fullmatch(r'P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?', duracion or 'P').groups())
    return ((d * 24 + h) * 60 + mi) * 60 + s


def sin_gritar(t):
    """'GRAN FINAL LRS' -> 'Gran final LRS': las siglas quedan."""
    if t != t.upper():
        return t
    palabras = [p if len(p) <= 3 and p not in ('DE', 'DEL', 'LA', 'EL', 'LAS', 'LOS', 'Y') else p.lower() for p in t.split()]
    return (t := ' '.join(palabras))[:1].upper() + t[1:]


def leer_titulo(titulo):
    """'GEN vs BLG | WORLDS 2026 | DÍA 19 | JUEGO 4' -> (('GEN', 'BLG'), 4, ['WORLDS 2026', 'DÍA 19']). None si no es una partida."""
    if RESUMEN.search(titulo):
        return None
    equipos, juego, resto = None, 0, []
    for p in titulo.split('|'):
        p = re.sub(r'^[^\w!]+', '', re.sub(r'\([^)]*\)', '', SIGLAS.sub(r'\1 \2 \3', p))).strip()
        p = re.sub(r'\s+', ' ', p)
        if j := JUEGO.fullmatch(p):
            juego = int(j[1])
        elif not equipos and (e := EQUIPOS.fullmatch(p)):
            equipos = e[2], e[3]
            resto += [e[1]] if e[1] else []
        else:
            resto.append(p)
    return (equipos, juego, resto) if equipos else None


def sirve(v, minimo):
    """Ya transmitido, no muy corto y que YouTube deja ver fuera de su sitio, en Chile."""
    region = v['contentDetails'].get('regionRestriction', {})
    return (v['snippet'].get('liveBroadcastContent') == 'none' and v['status'].get('embeddable') and segundos(v['contentDetails'].get('duration')) > minimo
            and PAIS not in region.get('blocked', []) and PAIS in region.get('allowed', [PAIS]))


def armar(videos, hoy, elegidos=STREAMERS):
    """videos: los de videos.list -> lo que lee la app, de lo más nuevo a lo más viejo."""
    videos = sorted({v['id']: v for v in videos}.values(), key=lambda v: v['snippet']['publishedAt'], reverse=True)
    series, streamers = {}, []
    # El que más usa el canal: no todos los videos dicen en qué idioma hablan, y algunos solo en cuál va el título.
    hablados = {}
    for v in videos:
        if idioma := next((IDIOMAS[x] for k in ('defaultAudioLanguage', 'defaultLanguage') if (x := v['snippet'].get(k, '')[:2]) in IDIOMAS), None):
            hablados.setdefault(v['snippet']['channelId'], Counter())[idioma] += 1
    for v in videos:
        canal, titulo, fecha = (v['snippet'][x] for x in ('channelId', 'title', 'publishedAt'))
        if canal in elegidos and sirve(v, CORTO):
            nombre, idioma = v['snippet']['channelTitle'].strip(), hablados[canal].most_common(1)[0][0] if canal in hablados else ''
            if sum(x['canal'] == nombre for x in streamers) < POR_STREAMER:
                streamers.append({'titulo': titulo, 'detalle': '', 'canal': nombre, 'idioma': idioma, 'fecha': fecha[:10], 'videos': [['Completo', v['id']]]})
        elif canal in LIGAS and sirve(v, PARTIDA) and (leido := leer_titulo(titulo)):
            equipos, juego, resto = leido
            # El día va en la clave: los mismos equipos se cruzan varias veces en un torneo.
            s = series.setdefault((canal, frozenset(equipos), tuple(x.lower() for x in resto)), {'equipos': equipos, 'resto': resto, 'fecha': fecha[:10], 'juegos': {}})
            s['juegos'].setdefault(juego, v['id'])
    partidas, vistas = [], {}
    orden = list(LIGAS)
    for (canal, equipos, _), s in sorted(series.items(), key=lambda x: orden.index(x[0][0])):
        dia = date.fromisoformat(s['fecha'])
        if any(c != canal and abs((dia - d).days) <= 2 for c, d in vistas.get(equipos, [])):
            continue
        vistas.setdefault(equipos, []).append((canal, dia))
        nombre, idioma = LIGAS[canal]
        partidas.append({
            'titulo': ' vs '.join(s['equipos']),
            'detalle': ' · '.join(sin_gritar(x) for x in s['resto'] if not SOBRA.fullmatch(x)),
            'canal': nombre, 'idioma': idioma, 'fecha': s['fecha'],
            'videos': [[f'Juego {j}' if j else 'Completa', i] for j, i in sorted(s['juegos'].items())],
        })
    partidas.sort(key=lambda p: p['fecha'], reverse=True)
    return {'dia': hoy, 'partidas': partidas[:PARTIDAS], 'streamers': streamers}


def api(recurso, **args):
    # La clave va en la cabecera: en la dirección podría salir en el registro, que es público.
    return m.pedir(f'{API}{recurso}?' + urlencode(args), **{'X-Goog-Api-Key': os.environ['YOUTUBE_API_KEY'].strip()})


def subidos(canal, paginas):
    """Ids de lo último que subió. Su lista de videos subidos se llama como el canal, con UU en vez de UC."""
    ids, pagina = [], ''
    for _ in range(paginas):
        r = api('playlistItems', part='contentDetails', maxResults=50, playlistId='UU' + canal[2:], **({'pageToken': pagina} if pagina else {}))
        if r is None:
            print(f'::warning::YouTube no entregó los videos de {canal}')
            break
        ids += [x['contentDetails']['videoId'] for x in r['items']]
        if not (pagina := r.get('nextPageToken')):
            break
    return ids


def buscar(quien):
    """El id del canal con ese @nombre (o ese id); None si no existe."""
    r = api('channels', part='id', **{'id' if re.fullmatch(r'UC[\w-]{22}', quien) else 'forHandle': quien})
    return next((c['id'] for c in (r or {}).get('items', [])), None)


def atender(solicitudes, hallados, elegidos, videos):
    """Cambia [elegidos] según lo pedido, en el orden en que se pidió. Devuelve {número: respuesta}."""
    nombres = {v['snippet']['channelId']: v['snippet']['channelTitle'].strip() for v in videos}
    respuestas = {}
    for n, accion, quien in solicitudes:
        if accion == 'Agregar':
            c = hallados[n]
            if not c:
                r = 'No encontré ese canal en YouTube. Revisa el enlace o el nombre y pídelo de nuevo desde LOC.'
            elif c in LIGAS:
                r = 'Ese canal ya sale en Partidas.'
            elif not any(v['snippet']['channelId'] == c and sirve(v, CORTO) for v in videos):
                r = 'Encontré un canal con ese nombre, pero no tiene videos que LOC pueda mostrar. Puede ser de otra persona: abre en YouTube el del streamer y pega su enlace en LOC.'
            else:
                if c not in elegidos:
                    elegidos.append(c)
                r = 'Listo. En unos 5 minutos tira hacia abajo la lista de Streamers en LOC y salen sus videos.'
        else:
            fuera = [c for c in elegidos if nombres.get(c) == quien]
            for c in fuera:
                elegidos.remove(c)
            r = 'Listo. En unos 5 minutos tira hacia abajo la lista de Streamers en LOC y ya no sale.' if fuera else 'Ese streamer no está en la lista.'
        respuestas[n] = r
    return respuestas


def main():
    # En su propia rama, de un solo commit que se reemplaza: YouTube no deja guardar sus datos más de 30 días sin refrescarlos.
    ruta, lista, pedidas = m.AQUI / 'videos' / 'videos.json', m.AQUI / 'videos' / 'streamers.json', m.AQUI / 'solicitudes.json'
    elegidos = json.loads(lista.read_text(encoding='utf-8')) if lista.exists() else list(STREAMERS)
    abiertas = json.loads(pedidas.read_text(encoding='utf-8')) if pedidas.exists() else []
    solicitudes = [(x['number'], *(g for g in s.groups() if g)) for x in sorted(abiertas, key=lambda x: x['number']) if (s := SOLICITUD.fullmatch(x['title'].strip()))]
    hallados = {n: buscar(quien) for n, accion, quien in solicitudes if accion == 'Agregar'}
    canales = dict.fromkeys(elegidos + [c for c in hallados.values() if c and c not in LIGAS])
    nuevos = [i for cs, n in ((LIGAS, PAGINAS), (canales, 1)) for c in cs for i in subidos(c, n)]
    if not nuevos:
        sys.exit('YouTube no entregó nada: revisa el secreto YOUTUBE_API_KEY')
    # Lo ya publicado se consulta de nuevo: se refresca, y lo borrado de YouTube desaparece.
    antes = json.loads(ruta.read_text(encoding='utf-8')) if ruta.exists() else {}
    viejos = [i for x in antes.get('partidas', []) + antes.get('streamers', []) for _, i in x['videos']]
    videos = []
    ids = list(dict.fromkeys(nuevos + viejos))
    for i in range(0, len(ids), 50):
        r = api('videos', part='snippet,contentDetails,status', id=','.join(ids[i:i + 50]))
        if r is None:
            sys.exit('YouTube dejó de responder a la mitad: queda lo publicado')
        videos += r['items']
    respuestas = atender(solicitudes, hallados, elegidos, videos)
    datos = armar(videos, datetime.now(timezone.utc).strftime('%Y-%m-%d'), elegidos)
    if not datos['partidas'] and not datos['streamers']:
        sys.exit('Ningún video sirvió: queda lo publicado')
    m.escribir(ruta, datos, separators=(',', ':'))
    m.escribir(lista, elegidos)
    # El trabajo las responde y las cierra después de publicar; si algo falla antes, quedan abiertas para la próxima pasada.
    (m.AQUI / 'respuestas.tsv').write_text(''.join(f'{n}\t{r}\n' for n, r in respuestas.items()), encoding='utf-8')
    print('Videos:', len(datos['partidas']), 'partidas y', len(datos['streamers']), 'de streamers')


if __name__ == '__main__':
    main()
