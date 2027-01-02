"""Pruebas sin red: python3 -m unittest (dentro de datos-matchups/)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import china
import matchups as m

COMPLETOS = {3031, 3089, 6653}
# Campeones por línea: (equipo 100, equipo 200). Gana el 100.
CAMPEONES = {'TOP': (266, 86), 'JUNGLE': (64, 121), 'MIDDLE': (103, 61), 'BOTTOM': (222, 51), 'UTILITY': (412, 89)}


def partida(id_='LA2_1', version='16.23.735.1234', duracion=1800, items=(3031, 1055, 3031, 0, 3006, 3340, 3340)):
    """Partida con la forma de match-v5 (solo los campos que se usan y algunos más)."""
    jugadores = []
    for pos, par in CAMPEONES.items():
        for equipo, campeon in zip((100, 200), par):
            j = {'championId': campeon, 'teamPosition': pos, 'teamId': equipo, 'win': equipo == 100,
                 'individualPosition': pos, 'puuid': 'x', 'kills': 3}
            j.update({'item%d' % n: it for n, it in enumerate((*items, 0, 0, 0, 0, 0, 0, 0)[:7])})
            jugadores.append(j)
    return {'metadata': {'matchId': id_, 'participants': ['x'] * 10},
            'info': {'gameVersion': version, 'gameDuration': duracion, 'queueId': 420, 'participants': jugadores}}


def estado():
    return {'parche': '16.23', 'partidas': 0, 'vistos': set(), 'lineas': {}, 'duos': {}, 'items': {}}


class Agregacion(unittest.TestCase):
    def test_suma_lineas_e_items(self):
        e = estado()
        self.assertTrue(m.agregar(e, partida(), COMPLETOS))
        self.assertEqual(e['partidas'], 1)
        self.assertEqual(e['lineas']['TOP']['266']['86'], [1, 1])
        self.assertEqual(e['lineas']['TOP']['86']['266'], [1, 0])
        self.assertEqual(e['lineas']['UTILITY']['89']['412'], [1, 0])
        # Filo repetido en dos ranuras cuenta una vez; Doran, botas y abalorio no son completos.
        self.assertEqual(e['items']['TOP'], {'266': {'0': [1, 1], '3031': [1, 1]}, '86': {'0': [1, 0], '3031': [1, 0]}})
        # Dúos: los 10 pares de cada equipo, sin cruzar equipos.
        self.assertEqual(len(e['duos']), 10)
        self.assertEqual(e['duos']['BOTTOM-UTILITY'], {'222': {'412': [1, 1]}, '51': {'89': [1, 0]}})
        self.assertEqual(e['duos']['TOP-JUNGLE']['86'], {'121': [1, 0]})

    def test_linea_incompleta_no_cuenta(self):
        p = partida()
        p['info']['participants'][0]['teamPosition'] = ''
        e = estado()
        m.agregar(e, p, COMPLETOS)
        self.assertNotIn('TOP', e['lineas'])
        self.assertIn('JUNGLE', e['lineas'])

    def test_otro_parche(self):
        e = estado()
        self.assertFalse(m.agregar(e, partida(version='16.22.700.1'), COMPLETOS))
        self.assertFalse(m.agregar(e, partida(version='16.24.1.1'), COMPLETOS))
        self.assertEqual(e['partidas'], 0)
        self.assertLess(m.parche('16.9.1'), m.parche('16.10.1'))

    def test_remake(self):
        e = estado()
        self.assertFalse(m.agregar(e, partida(duracion=299), COMPLETOS))
        self.assertEqual((e['partidas'], e['lineas'], e['duos'], e['items']), (0, {}, {}, {}))
        self.assertIn('LA2_1', e['vistos'])  # no se vuelve a pedir

    def test_duplicada(self):
        e = estado()
        m.agregar(e, partida(), COMPLETOS)
        self.assertFalse(m.agregar(e, partida(), COMPLETOS))
        self.assertEqual(e['lineas']['TOP']['266']['86'], [1, 1])


class Reglas(unittest.TestCase):
    def test_pares_y_lineas(self):
        totales = {'TOP': {'A': [900, 450], 'B': [500, 250], 'C': [300, 150]}, 'MIDDLE': {'A': [99, 50], 'D': [400, 200]}}
        r = m.con_reglas(totales, {'TOP': {'A': {'B': [100, 60], 'C': [99, 50]}}, 'MIDDLE': {'A': {'D': [99, 50]}, 'D': {'A': [300, 150]}}},
                         {'TOP-MIDDLE': {'A': {'D': [200, 110]}, 'B': {'D': [199, 110], 'A': [500, 250]}}})
        # A juega Mid en 99 de 999 partidas: menos de 1 de cada 10, esa línea no cuenta.
        self.assertEqual(r['totales'], {'TOP': totales['TOP'], 'MIDDLE': {'D': [400, 200]}})
        self.assertEqual(r['lineas'], {'TOP': {'A': {'B': [100, 60]}}})
        self.assertEqual(r['duos'], {'TOP-MIDDLE': {'A': {'D': [200, 110]}}})


class Armar(unittest.TestCase):
    def lleno(self, p, n):
        return {**estado(), 'parche': p, 'partidas': n, 'lineas': {'TOP': {'1': {'2': [n, n // 2]}, '2': {'1': [n, n - n // 2]}}}}

    def test_suma_solo_los_parches_que_hacen_falta(self):
        nuevo, medio, viejo = self.lleno('16.24', 1000), self.lleno('16.23', m.MINIMO), self.lleno('16.22', 7)
        r = m.armar([nuevo, medio, viejo], 'LAS')
        self.assertEqual((r['parche'], r['partidas']), ('16.24', 91000))
        self.assertEqual(r['lineas']['TOP']['1'], {'2': [91000, 45500]})
        self.assertEqual(r['totales']['TOP']['2'], [91000, 45500])
        self.assertEqual(r['origen'], '91.000 partidas clasificatorias de LAS (Esmeralda o más), parches 16.24 + 16.23. Solo cruces con 100 partidas o más.')
        self.assertIn('parche 16.23.', m.armar([medio, viejo], 'LAS')['origen'])

    def test_sin_partidas_suficientes_no_hay_nada(self):
        self.assertIsNone(m.armar([self.lleno('16.24', 1000)], 'LAS'))


class Items(unittest.TestCase):
    def test_completos(self):
        rift = {'11': True}
        d = {
            '3031': {'from': ['1038'], 'maps': rift, 'tags': ['Damage']},           # legendario
            '1038': {'into': ['3031'], 'maps': rift, 'tags': ['Damage']},           # básico
            '3133': {'from': ['1036'], 'into': ['3031'], 'maps': rift},             # componente
            '1001': {'into': ['3006'], 'maps': rift, 'tags': ['Boots']},
            '3006': {'from': ['1001'], 'maps': rift, 'tags': ['Boots']},            # bota
            '3047': {'from': ['1001', '1029'], 'maps': rift, 'tags': ['Armor']},    # bota sin etiqueta
            '2033': {'from': ['2031'], 'maps': rift, 'tags': ['Consumable']},
            '1055': {'maps': rift, 'tags': ['Lane']},                               # Doran
            '323050': {'from': ['3067'], 'maps': rift},                             # otro modo
            '3112': {'from': ['1001'], 'maps': {'11': False}},                      # no es de la Grieta
            '3869': {'from': ['3867'], 'maps': rift},                               # soporte final
        }
        self.assertEqual(m.items_completos({'data': d}), {3031, 3869})

    def test_los_mas_usados_por_linea(self):
        def e(p, n, items):
            return {**estado(), 'parche': p, 'partidas': n, 'items': items,
                    'lineas': {'TOP': {'1': {'2': [900, 450]}}, 'MIDDLE': {'1': {'2': [150, 80]}, '2': {'1': [99, 50]}}, 'BOTTOM': {'1': {'2': [50, 20]}}}}
        suyos = {'TOP': {'1': {'0': [900, 450], '10': [90, 50], '11': [89, 50], '12': [800, 400]}},
                 'MIDDLE': {'1': {'0': [150, 80], '12': [150, 80]}, '2': {'0': [99, 50], '12': [99, 50]}}, 'BOTTOM': {'1': {'0': [50, 20]}}}
        # Del 16.24 entran las dos regiones aunque con una alcance; el 16.9 es más viejo y no hace falta.
        r = m.armar_items([e('16.9', 5, suyos), e('16.24', m.ITEMS, suyos), e('16.24', 7, {})])
        self.assertEqual(r['origen'], '10.007 partidas clasificatorias de LAS, Norteamérica y Corea (Esmeralda o más), parche 16.24')
        # Fuera: el ítem de menos de 1 de cada 10, el que juntó 99 partidas y la línea que casi no juega.
        self.assertEqual(r['items'], {'TOP': {'1': [900, {'12': 800, '10': 90}]}, 'MIDDLE': {'1': [150, {'12': 150}]}})
        self.assertEqual(list(r['items']['TOP']['1'][1]), ['12', '10'])
        self.assertIsNone(m.armar_items([e('16.24', 5, suyos)]))

    def test_rescata_los_que_no_decian_la_linea(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(m, 'AQUI', Path(tmp)):
            lineas = {'TOP': {'1': {'2': [95, 40]}, '3': {'2': [50, 20]}}, 'MIDDLE': {'1': {'2': [5, 1]}, '3': {'2': [50, 30]}}}
            m.guardar('las', {**estado(), 'lineas': lineas, 'items': {'1': {'10': [60, 30]}, '3': {'10': [60, 30]}}})
            e = m.cargar('las', '16.23')
            # El 1 juega solo top (5 de 100 en otra); el 3 juega dos y no se sabe de cuál es.
            self.assertEqual(e['items'], {'TOP': {'1': {'0': [100, 41], '10': [60, 30]}}})
            m.guardar('las', e)
            self.assertEqual(m.cargar('las', '16.23')['items'], e['items'])


class Limitador(unittest.TestCase):
    def test_respeta_las_ventanas_con_reloj_falso(self):
        reloj = [0.0]
        dormir = lambda s: reloj.__setitem__(0, reloj[0] + s)
        lim = m.Limitador(reloj=lambda: reloj[0], dormir=dormir)
        tiempos = []
        for _ in range(300):
            lim.esperar()
            tiempos.append(reloj[0])
            reloj[0] += 0.001  # lo que tarda cada solicitud
        for i in range(len(tiempos)):
            if i >= 18:
                self.assertGreaterEqual(tiempos[i] - tiempos[i - 18], 1 - 1e-9)
            if i >= 9:
                self.assertGreaterEqual(tiempos[i] - tiempos[i - 9], 10 - 1e-9)
            if i >= 90:
                self.assertGreaterEqual(tiempos[i] - tiempos[i - 90], 120 - 1e-9)
        # 300 solicitudes: 3 ventanas de 2 min y la última tanda de 30 en 9 cada 10 s.
        self.assertTrue(389 < tiempos[-1] < 392)
        self.assertGreaterEqual(tiempos[89], 90)  # sin ráfaga: las primeras 90 tardan 90 s


class Red(unittest.TestCase):
    def test_429_espera_retry_after(self):
        import io
        import urllib.error
        respuesta = mock.MagicMock()
        respuesta.__enter__.return_value = io.BytesIO(b'{"ok": 1}')
        error = urllib.error.HTTPError('u', 429, 'muchas', {'Retry-After': '7'}, None)
        with mock.patch('urllib.request.urlopen', side_effect=[error, respuesta]), \
                mock.patch.object(m.time, 'sleep') as dormir, mock.patch.dict(os.environ, {'RIOT_API_KEY': 'falsa'}):
            self.assertEqual(m.pedir('https://x', m.Limitador()), {'ok': 1})
        dormir.assert_called_once_with(7.0)

    def test_429_tiene_tope(self):
        import urllib.error
        error = urllib.error.HTTPError('u', 429, 'muchas', {'Retry-After': '7'}, None)
        with mock.patch('urllib.request.urlopen', side_effect=error) as abrir, mock.patch.object(m.time, 'sleep'), \
                mock.patch.dict(os.environ, {'RIOT_API_KEY': 'falsa'}):
            self.assertIsNone(m.pedir('https://x', m.Limitador()))
            self.assertEqual(abrir.call_count, 5)
            with mock.patch.object(m, 'TOPE', 0):  # pasado el tope ni siquiera pide
                self.assertIsNone(m.pedir('https://x', m.Limitador()))
            self.assertEqual(abrir.call_count, 5)


class Jugadores(unittest.TestCase):
    def test_baja_el_techo_con_paginas_vacias_y_no_con_fallas_de_red(self):
        pedidas = []

        def pedir(url, lim=None):
            pedidas.append(url)
            if 'leagues/by-queue' in url:
                return {'entries': [{'puuid': 'alto'}, {'summonerId': 'sin puuid'}]}
            pagina = int(url.rsplit('=', 1)[1])
            if len(pedidas) % 5 == 0:
                return None
            return [{'puuid': f'{url}-{i}'} for i in range(205)] if pagina <= 3 else []

        with mock.patch.object(m, 'pedir', pedir):
            g = m.jugadores('na1', None)
            salen = [next(g) for _ in range(2000)]
        self.assertEqual(salen[:3], ['alto'] * 3)
        self.assertEqual(len(set(salen[3:23])), 20)
        self.assertLess(len(pedidas), 400)  # unas 100 páginas con gente y el resto, hallar el techo

    def test_sin_nadie_termina(self):
        with mock.patch.object(m, 'pedir', lambda url, lim=None: {} if 'by-queue' in url else []):
            self.assertEqual(list(m.jugadores('la2', None)), [])


class Proceso(unittest.TestCase):
    """main() completo con la red falsa: corta al llegar a una partida de parche anterior."""

    def red(self, pedidas):
        def pedir(url, lim=None):
            pedidas.append(url)
            if url.endswith('versions.json'):
                return ['16.23.1', '16.22.1']
            if url.endswith('item.json'):
                return {'data': {'3031': {'from': ['1038'], 'maps': {'11': True}}}}
            if 'leagues/by-queue' in url:
                return {'entries': [{'puuid': 'a'}]} if 'challenger' in url else {}
            if '/entries/' in url:
                return []
            if url.split('?')[0].endswith('/ids'):
                return ['X_3', 'X_2', 'X_1']
            id_ = url.rsplit('/', 1)[1]
            return partida(id_=id_, version='16.22.1.1' if id_ == 'X_2' else '16.23.1.1')
        return pedir

    def test_main_sin_red(self):
        pedidas = []
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(m, 'AQUI', Path(tmp)), mock.patch.object(m, 'MINIMO', 1), \
                mock.patch.object(m, 'pedir', self.red(pedidas)), mock.patch.dict(os.environ, {'RIOT_API_KEY': 'falsa'}), mock.patch('builtins.print'):
            viejos = Path(tmp) / 'estado' / 'las'
            for p in ('16.9', '16.20', '16.21', '16.22'):
                m.guardar('las', {**estado(), 'parche': p})
            m.main('americas')
            self.assertFalse(any(u.endswith('X_1') for u in pedidas))
            self.assertFalse(any('kr.api' in u or 'asia.api' in u for u in pedidas))
            self.assertEqual(sorted(r.name for r in viejos.iterdir()), ['16.21.json', '16.22.json', '16.23.json'])
            for r in ('las', 'na'):
                e = json.loads((Path(tmp) / 'estado' / r / '16.23.json').read_text())
                self.assertEqual((e['partidas'], e['vistos']), (1, ['X_3']))
                ultimo = json.loads((Path(tmp) / 'publico' / r / 'ultimo.json').read_text())
                self.assertEqual((ultimo['parche'], ultimo['partidas'], ultimo['archivo']), ('16.23', 1, 'matchups.json'))
                self.assertIn('origen', json.loads((Path(tmp) / 'publico' / r / 'matchups.json').read_text()))
            # La app 0.16.0 lee publico/ultimo.json: ahí no puede haber nada.
            self.assertFalse((Path(tmp) / 'publico' / 'ultimo.json').exists())
            # Segunda corrida: lo visto no se vuelve a pedir ni a sumar.
            pedidas.clear()
            m.main('americas')
            self.assertFalse(any(u.endswith('X_3') for u in pedidas))
            self.assertEqual(m.cargar('las', '16.23')['partidas'], 1)
            # El trabajo que sigue, con lo que dejó este.
            with mock.patch.multiple(m, ITEMS=2, CRUCE=2):
                m.publicar_items()
            self.assertEqual(json.loads((Path(tmp) / 'publico' / 'items.json').read_text(encoding='utf-8'))['items']['TOP']['266'], [2, {'3031': 2}])

    def test_pocas_partidas_quedan_guardadas_sin_publicar(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(m, 'AQUI', Path(tmp)), \
                mock.patch.object(m, 'pedir', self.red([])), mock.patch.dict(os.environ, {'RIOT_API_KEY': 'falsa'}), mock.patch('builtins.print'):
            m.main('asia')
            self.assertEqual(m.cargar('kr', '16.23')['partidas'], 1)
            self.assertFalse((Path(tmp) / 'publico').exists())

    def test_clave_mala_o_sin_clave_no_toca_nada(self):
        def pedir(url, lim=None):
            if url.endswith('versions.json'):
                return ['16.23.1']
            if url.endswith('item.json'):
                return {'data': {}}
            sys.exit('Riot respondió 401: revisa el secreto RIOT_API_KEY')

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(m, 'AQUI', Path(tmp)), mock.patch.object(m, 'pedir', pedir), mock.patch('builtins.print'):
            with mock.patch.dict(os.environ, {'RIOT_API_KEY': 'falsa'}):
                self.assertRaises(SystemExit, m.main, 'americas')
            with mock.patch.dict(os.environ, {'RIOT_API_KEY': ''}):
                m.main('americas')
            self.assertEqual(list(Path(tmp).iterdir()), [])


class China(unittest.TestCase):
    """266 en top contra 86; 64 en jungla y a veces top. Con la forma que respondió el sitio el 1-ene-2027."""
    LISTA = '1_266_T1_TOP_51.0_10.0_5.0_x#2_86_T1_TOP_49.0_5.0_5.0_x#3_64_T1_JUNGLE_50.0_20.0_5.0_x#4_64_T4_TOP_48.0_5.0_5.0_x'

    def pedir(self, url, lim=None):
        if url.endswith('versions.json'):
            return ['16.24.1']
        dato = lambda d: {'code': 0, 'data': {'result': json.dumps(d)}}
        if 'lane=ALL' in url:
            return dato({'datadetails': self.LISTA})
        if '_partner' in url:
            n = {'266': 40000, '86': 20000, '64': 80000}[url.rsplit('championid=', 1)[1]]
            # 4 aliados por partida; el 64 es jungla, y el 86 solo juega la misma línea que el 266.
            return dato({'data_details': f'1_64_52.5_{2 * n}_{n}#2_86_50.0_{2 * n}_{n}'})
        rival = {'op_championid': '86', 'total_games': 150, 'win_games': 90}
        return dato({'data_details': json.dumps({'bad': [rival] if 'championid=266' in url else [], 'good': []})})

    def correr(self, pedir):
        with mock.patch.object(m, 'pedir', pedir), mock.patch('builtins.print'):
            china.main()

    def test_arma_y_publica(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(m, 'AQUI', Path(tmp)), mock.patch.object(m, 'MINIMO', 1), \
                mock.patch.object(china, 'MINIMO_CAMPEONES', 3):
            self.correr(self.pedir)
            ruta = Path(tmp) / 'publico' / 'cn' / 'matchups.json'
            r = json.loads(ruta.read_text(encoding='utf-8'))
            self.assertEqual(r['lineas'], {'TOP': {'266': {'86': [150, 90]}, '86': {'266': [150, 60]}}})
            self.assertEqual(r['totales']['TOP']['266'], [40000, 20000])
            self.assertEqual(r['duos']['TOP-JUNGLE']['266'], {'64': [80000, 40000]})
            self.assertIn('China (Esmeralda o más), parche 16.24.', r['origen'])
            # Si el parche nuevo aún no está o cambia la forma, lo publicado no se toca.
            antes = ruta.read_bytes()
            self.correr(lambda url, lim=None: ['16.25.1'] if url.endswith('versions.json') else {'data': None})
            self.LISTA = '1_266#2_86#3_64'
            self.assertRaises(IndexError, self.correr, self.pedir)
            self.assertEqual(ruta.read_bytes(), antes)


if __name__ == '__main__':
    unittest.main()
