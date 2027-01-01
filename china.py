"""Matchups y dúos de China. Riot no la incluye en su API; salen de lo que publica a diario el sitio
oficial chino del juego (https://101.qq.com, de Tencent), en Esmeralda o más y del parche actual.
No es una API documentada: si cambia o no responde, no se toca lo ya publicado.

Uso: python3 china.py   (solo biblioteca estándar; unas 430 consultas, una vez al día)
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

import matchups as m

API = 'https://mlol.qt.qq.com/go/battle_info/odp_proxy/lol_101strategy'
ESMERALDA_O_MAS = 26
LINEA = {'TOP': 'TOP', 'JUNGLE': 'JUNGLE', 'MIDDLE': 'MIDDLE', 'BOTTOM': 'BOTTOM', 'SUPPORT': 'UTILITY'}
MINIMO_CAMPEONES = 140


def consultar(nombre, **args):
    """La respuesta trae un JSON dentro de otro. None si no hay datos."""
    r = m.pedir(f'{API}{nombre}?' + urlencode({'itier': ESMERALDA_O_MAS, **args}))
    resultado = ((r or {}).get('data') or {}).get('result')
    return json.loads(resultado) if resultado else None


def filas(texto, *campos):
    """'1_876_55.4#2_1_53.1' -> [(876, 55.4), …] con las posiciones pedidas."""
    return [tuple(f[i] for i in campos) for f in (x.split('_') for x in texto.split('#'))]


def armar(parche, lista, rivales, aliados):
    """lista: [(campeón, línea de Tencent, % de partidas donde sale)]; rivales y aliados, sus respuestas en el mismo orden."""
    principal = {}
    for c, l, _ in sorted(lista, key=lambda x: float(x[2])):
        principal[c] = l  # queda la más jugada
    lineas_de = {}
    for c, l, _ in lista:
        lineas_de.setdefault(c, []).append(l)
    totales, lineas, duos = {}, {}, {}
    for (c, l, _), suyos, con in zip(lista, rivales, aliados):
        mia, con = LINEA[l], filas(con['data_details'], 1, 3, 4)
        # Cada partida suya aparece una vez por cada uno de los cuatro aliados.
        n, v = (round(sum(int(a[i]) for a in con) / 4) for i in (1, 2))
        totales.setdefault(mia, {})[c] = [n, v]
        for x in (r := json.loads(suyos['data_details']))['bad'] + r['good']:
            rival, n, v = str(x['op_championid']), int(x['total_games']), int(x['win_games'])
            d = lineas.setdefault(mia, {})
            d.setdefault(c, {})[rival] = [n, v]
            d.setdefault(rival, {}).setdefault(c, [n, n - v])  # visto desde el otro lado
        for a, n, v in con:
            # No dice dónde jugó el aliado: va en la línea que más juega (o en la otra, si es la misma mía).
            suya = next((LINEA[x] for x in [principal.get(a), *lineas_de.get(a, [])] if x and x != l), None)
            if suya:
                uno, otro = sorted(((m.LINEAS.index(mia), c), (m.LINEAS.index(suya), a)))
                par = f'{m.LINEAS[uno[0]]}-{m.LINEAS[otro[0]]}'
                duos.setdefault(par, {}).setdefault(uno[1], {}).setdefault(otro[1], [int(n), int(v)])
    # Dos puestos por línea en cada partida. Es un piso: faltan los campeones que no lista. El total que
    # sale de sus % de aparición (2,5 millones contra 1,7) no calza con sus propios conteos.
    total = max(sum(n for n, _ in cs.values()) for cs in totales.values()) // 20000 * 10000
    return {'origen': f'más de {m.miles(total)} partidas clasificatorias de China (Esmeralda o más), parche {parche}. China publica solo los cruces más '
                      f'claros de cada campeón; aquí van los de {m.CRUCE} partidas o más.',
            'parche': parche, 'partidas': total, **m.con_reglas(totales, lineas, duos)}


def main():
    parche = '%d.%d' % m.parche(m.version_actual())
    r = consultar('', version_id=parche, lane='ALL', sort_metric=1, sort_order=2)
    lista = filas(r['datadetails'], 1, 3, 5) if r else []
    # El día de parche, China puede ir atrasada o con muy poco: se queda lo de ayer.
    if len({x[0] for x in lista}) < MINIMO_CAMPEONES:
        return print(f'::warning::China todavía no tiene el parche {parche}: queda lo publicado')
    with ThreadPoolExecutor(4) as hilos:  # menos de las que pide su propia página a la vez
        rivales, aliados = (list(hilos.map(lambda x: consultar(nombre, version_id=parche, lane=x[1], championid=x[0]), lista))
                            for nombre in ('_ai_opponent', '_partner'))
    datos = armar(parche, lista, rivales, aliados)
    if datos['partidas'] < m.MINIMO:
        return print(f"China: parche {parche} con {datos['partidas']} partidas, faltan para {m.MINIMO}: queda lo publicado")
    m.publicar('cn', datos)
    print('Con', datos['origen'], sum(len(x) for cs in datos['lineas'].values() for x in cs.values()), 'cruces,',
          sum(len(x) for cs in datos['duos'].values() for x in cs.values()), 'dúos')


if __name__ == '__main__':
    try:
        main()
    except (KeyError, TypeError, ValueError, IndexError) as e:
        sys.exit(f'Tencent cambió la forma de sus datos ({e!r}): no se tocó lo publicado')
