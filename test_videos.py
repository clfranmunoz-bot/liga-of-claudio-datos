"""Pruebas sin red, con títulos reales de cada canal (enero de 2027)."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import videos as v

LATAM, LACE, LCK, LEC, LCS, LPL, LOLE, CBLOL = v.LIGAS
WERLYB, CAEDREL, *_ = v.STREAMERS
OTRO = 'UC' + 'x' * 22


def video(id_, canal, titulo, fecha='2026-11-15', duracion='PT50M', vivo='none', embebe=True, nombre='Werlyb', habla=None, escribe=None, **contenido):
    return {'id': id_, 'snippet': {'channelId': canal, 'title': titulo, 'publishedAt': f'{fecha}T10:00:00Z', 'liveBroadcastContent': vivo,
                                    'channelTitle': nombre, **({'defaultAudioLanguage': habla} if habla else {}), **({'defaultLanguage': escribe} if escribe else {})},
            'contentDetails': {'duration': duracion, **contenido}, 'status': {'embeddable': embebe}}


def partidas(*videos):
    return v.armar(videos, '2027-01-02')['partidas']


class Titulos(unittest.TestCase):
    def test_los_de_cada_canal(self):
        for canal, titulo, esperado in (
            (LATAM, 'GEN vs BLG | WORLDS 2026 | DÍA 19 | GRAN FINAL', ('GEN vs BLG', 'Worlds 2026 · Gran final')),
            (LACE, '9ZG vs GLE | Summer Split | Grand Final LRS | Bo5', ('9ZG vs GLE', 'Summer Split · Grand Final LRS')),
            (LACE, 'FUE vs Z5 | Upper Bracket Final LRN | D1 S6 | Summer Split | Bo5', ('FUE vs Z5', 'Upper Bracket Final LRN · Summer Split')),
            (LACE, '🏆 GRAN FINAL LRS | GLE vs VTC | SPLIT 1', ('GLE vs VTC', 'Gran final LRS · Split 1')),
            (LCK, 'GEN vs HLE | 2026 Wooribank LCK Grand Finals', ('GEN vs HLE', '2026 Wooribank LCK Grand Finals')),
            (LEC, 'MKOI vs G2 | 2026 LEC Summer Finals', ('MKOI vs G2', '2026 LEC Summer Finals')),
            (LCS, 'LCS Promotion Tournament | DSG vs MU | Grand Finals | Bo5', ('DSG vs MU', 'LCS Promotion Tournament · Grand Finals')),
            (LPL, 'Demacia Cup Global Invitational 2026 | Grand Finals: BFX vs WE | !casters !production', ('BFX vs WE', 'Demacia Cup Global Invitational 2026 · Grand Finals')),
            (CBLOL, 'LOS (LOS) x (TLAW) Team Liquid Alienware | Worlds 2026 | Fase Suíça', ('LOS vs TLAW', 'Worlds 2026 · Fase Suíça')),
            (CBLOL, 'GEN x BLG | Worlds 2026 | Fase Eliminatória - Final (Md5)', ('GEN vs BLG', 'Worlds 2026 · Fase Eliminatória - Final')),
        ):
            with self.subTest(titulo):
                [p] = partidas(video('a', canal, titulo))
                self.assertEqual((p['titulo'], p['detalle'], p['videos']), (*esperado, [['Completa', 'a']]))

    def test_lo_que_no_es_una_partida_queda_fuera(self):
        for canal, titulo in (
            (LATAM, 'Highlights Worlds 2026 | Día 19 | ¡GRAN FINAL!'),
            (LEC, 'KC vs MKOI | HIGHLIGHTS | 2026 #LEC Summer - Week 9 Day 2 | Karmine Corp vs Movistar KOI'),
            (LOLE, 'VERTICAL | GEN vs BLG | WORLDS 2026 | Finals'),
            (CBLOL, 'Destaques de 2026 e o que esperar do CBLOL em 2027 | Tropas Liberadas, com Loop, Djoko e RedBert'),
        ):
            with self.subTest(titulo):
                self.assertEqual(partidas(video('a', canal, titulo)), [])


class Armar(unittest.TestCase):
    def test_los_juegos_de_una_serie_van_juntos_y_en_orden(self):
        t = 'GEN vs BLG | WORLDS 2026 | DÍA 19 | GRAN FINAL'
        [p] = partidas(video('j2', LATAM, f'{t} | JUEGO 2', '2026-11-14'), video('c', LATAM, t), video('j1', LATAM, f'{t} | JUEGO 1', '2026-11-14'))
        self.assertEqual(p['videos'], [['Completa', 'c'], ['Juego 1', 'j1'], ['Juego 2', 'j2']])
        self.assertEqual(p['fecha'], '2026-11-15')

    def test_los_mismos_equipos_otro_dia_son_otra_partida(self):
        self.assertEqual(len(partidas(video('a', LATAM, 'R7 vs INF | LIGA | DÍA 3'), video('b', LATAM, 'R7 vs INF | LIGA | DÍA 4', '2026-11-16'))), 2)

    def test_la_misma_serie_en_dos_canales_sale_una_vez_y_en_espanol(self):
        ps = partidas(video('p', CBLOL, 'BLG x GEN | Worlds 2026 | Final (Md5)'), video('i', LOLE, 'GEN vs BLG | WORLDS 2026 | Finals', '2026-11-16'),
                      video('e', LATAM, 'GEN vs BLG | WORLDS 2026 | GRAN FINAL'), video('otra', CBLOL, 'GEN x BLG | MSI 2026 | Final', '2026-07-12'))
        self.assertEqual([(p['canal'], p['videos'][0][1]) for p in ps], [('LoL Esports LATAM', 'e'), ('CBLOL', 'otra')])
        self.assertEqual(len(partidas(video('s', LATAM, 'TLAW vs LOS | WORLDS 2026'), video('c', CBLOL, 'LOS (LOS) x (TLAW) Team Liquid Alienware | Worlds 2026'))), 1)

    def test_solo_lo_que_se_puede_ver(self):
        t = 'GEN vs BLG | WORLDS 2026'
        for nombre, malo in (('corto', dict(duracion='PT12M')), ('sin empezar', dict(vivo='upcoming', duracion=None)), ('en vivo', dict(vivo='live', duracion='P0D')),
                             ('no se deja incrustar', dict(embebe=False)), ('bloqueado en Chile', dict(regionRestriction={'blocked': ['CL']})),
                             ('solo en Corea', dict(regionRestriction={'allowed': ['KR']}))):
            with self.subTest(nombre):
                self.assertEqual(partidas(video('a', LATAM, t, **malo)), [])
        self.assertEqual(len(partidas(video('a', LATAM, t, duracion='PT5H3M', regionRestriction={'blocked': ['KR']}))), 1)

    def test_streamers(self):
        s = v.armar([video(f'{i}', WERLYB, f'Video {i}', f'2026-12-{i:02}', 'PT12M', habla=(None, 'es-419', 'es')[i % 3]) for i in range(1, 21)] + [video('s', WERLYB, 'Corto', '2026-12-30', 'PT2M59S')], '2027-01-02')['streamers']
        self.assertEqual(len(s), v.POR_STREAMER)
        self.assertEqual((s[0]['titulo'], s[0]['canal'], s[0]['idioma'], s[0]['videos']), ('Video 20', 'Werlyb', 'español', [['Completo', '20']]))
        # La app no acepta que falte el idioma: si YouTube no lo dice, va vacío.
        self.assertEqual(v.armar([video('a', WERLYB, 'Video')], '2027-01-02')['streamers'][0]['idioma'], '')
        # Si no dice en cuál habla (zxx es «sin palabras»), en cuál escribe.
        self.assertEqual([v.armar([video('a', WERLYB, 'Video', habla=h, escribe=e)], '2027-01-02')['streamers'][0]['idioma'] for h, e in (('zxx', 'es'), (None, 'es'), ('ja', 'en'))],
                         ['español', 'español', 'japonés'])


class Proceso(unittest.TestCase):
    def correr(self, respuestas, antes=None, solicitudes=(), elegidos=None):
        """respuestas: función(recurso, args) -> lo que dice YouTube. Devuelve (lo publicado, ids consultados)."""
        with tempfile.TemporaryDirectory() as t, mock.patch.object(v.m, 'AQUI', Path(t)), mock.patch.object(v, 'api', lambda r, **a: pedidos.append((r, a)) or respuestas(r, a)):
            pedidos = []
            ruta = Path(t) / 'videos' / 'videos.json'
            if antes:
                v.m.escribir(ruta, antes)
            if elegidos is not None:
                v.m.escribir(ruta.with_name('streamers.json'), elegidos)
            v.m.escribir(Path(t) / 'solicitudes.json', [{'number': n, 'title': x} for n, x in solicitudes])
            self.respuestas = self.elegidos = None
            try:
                with contextlib.redirect_stdout(io.StringIO()):  # GitHub mostraría sus avisos como reales
                    v.main()
            except SystemExit as e:
                return str(e), json.loads(ruta.read_text(encoding='utf-8')) if ruta.exists() else None
            self.elegidos = json.loads(ruta.with_name('streamers.json').read_text(encoding='utf-8'))
            self.respuestas = dict(x.split('\t') for x in (Path(t) / 'respuestas.tsv').read_text(encoding='utf-8').splitlines())
            return json.loads(ruta.read_text(encoding='utf-8')), [i for r, a in pedidos if r == 'videos' for i in a['id'].split(',')]

    def test_lo_publicado_se_refresca_y_lo_borrado_de_youtube_desaparece(self):
        todos = {'n': video('n', LATAM, 'T1 vs GEN | MSI 2027', '2027-05-01'), 'v': video('v', LATAM, 'GEN vs BLG | WORLDS 2026')}
        antes = {'partidas': [{'videos': [['Completa', 'v'], ['Juego 1', 'borrado']]}], 'streamers': []}
        datos, ids = self.correr(lambda r, a: {'items': [todos[i] for i in a['id'].split(',') if i in todos]} if r == 'videos'
                                 else {'items': [{'contentDetails': {'videoId': 'n'}}] if a['playlistId'] == 'UU' + LATAM[2:] else []}, antes)
        self.assertEqual(ids, ['n', 'v', 'borrado'])
        self.assertEqual([p['videos'] for p in datos['partidas']], [[['Completa', 'n']], [['Completa', 'v']]])

    def test_si_un_canal_falla_sus_videos_siguen(self):
        # LOC olvida el minuto de los que salen de la lista.
        v_ = video('v', WERLYB, 'Lee Sin top', duracion='PT20M')
        antes = {'partidas': [], 'streamers': [{'videos': [['Completo', 'v']]}]}
        otro = video('o', CAEDREL, 'Otro', duracion='PT20M', nombre='Caedrel')
        datos, _ = self.correr(lambda r, a: {'items': [x for x in (v_, otro) if x['id'] in a['id'].split(',')]} if r == 'videos'
                               else None if a['playlistId'] == 'UU' + WERLYB[2:] else {'items': [{'contentDetails': {'videoId': 'o'}}]}, antes)
        self.assertEqual({x['canal'] for x in datos['streamers']}, {'Werlyb', 'Caedrel'})

    def youtube(self, recurso, args):
        """Werlyb, Caedrel y «Otro», cada uno con un video; «Vacío», sin ninguno que sirva. El espacio al final existe: «Doaenel »."""
        vacio = 'UC' + 'v' * 22
        todos = {c: video(c[-3:], c, 'Video', duracion=dura, nombre=nombre) for c, nombre, dura in (
            (WERLYB, 'Werlyb', 'PT20M'), (CAEDREL, 'Caedrel', 'PT20M'), (OTRO, 'Otro | LoL ', 'PT20M'), (vacio, 'Vacío', 'PT1M'))}
        if recurso == 'channels':
            hay = {'otro.lol': OTRO, OTRO: OTRO, 'vacio': vacio, 'lec': LEC}.get(args.get('forHandle') or args['id'])
            return {'items': [{'id': hay}]} if hay else {}  # sin resultados, YouTube no manda «items»
        if recurso == 'playlistItems':
            return {'items': [{'contentDetails': {'videoId': x['id']}} for c, x in todos.items() if args['playlistId'] == 'UU' + c[2:]]}
        return {'items': [x for x in todos.values() if x['id'] in args['id'].split(',')]}

    def test_agregar_y_quitar_desde_loc(self):
        datos, _ = self.correr(self.youtube, solicitudes=[(9, 'Quitar streamer: Caedrel'), (7, 'Agregar streamer: otro.lol')])
        self.assertEqual({x['canal'] for x in datos['streamers']}, {'Werlyb', 'Otro | LoL'})
        self.assertEqual(self.elegidos, [c for c in v.STREAMERS if c != CAEDREL] + [OTRO])
        self.assertEqual({n: r[:5] for n, r in self.respuestas.items()}, {'7': 'Listo', '9': 'Listo'})
        # Dos veces el mismo, con @ o por su id, no lo repite; y en el orden en que se pidió.
        self.correr(self.youtube, solicitudes=[(1, 'Agregar streamer: @otro.lol'), (2, f'Agregar streamer: {OTRO}')], elegidos=[WERLYB])
        self.assertEqual(self.elegidos, [WERLYB, OTRO])
        self.correr(self.youtube, solicitudes=[(2, 'Agregar streamer: otro.lol'), (1, 'Quitar streamer: Otro | LoL')], elegidos=[WERLYB, OTRO])
        self.assertEqual(self.elegidos, [WERLYB, OTRO])
        # Sin ninguno no vuelven los del comienzo.
        antes = {'partidas': [], 'streamers': []}
        self.correr(self.youtube, antes, solicitudes=[(1, 'Quitar streamer: Werlyb'), (2, 'Agregar streamer: otro.lol')], elegidos=[WERLYB])
        self.assertEqual(self.elegidos, [OTRO])

    def test_lo_que_no_se_puede_agregar_se_explica(self):
        self.correr(self.youtube, solicitudes=[(1, 'Agregar streamer: nadie'), (2, 'Agregar streamer: vacio'), (3, 'Agregar streamer: lec'), (4, 'Quitar streamer: Nadie')])
        self.assertEqual(self.elegidos, v.STREAMERS)
        for n, dice in (('1', 'No encontré'), ('2', 'no tiene videos'), ('3', 'Partidas'), ('4', 'no está')):
            self.assertIn(dice, self.respuestas[n])

    def test_otra_cosa_no_es_una_solicitud(self):
        self.correr(self.youtube, solicitudes=[(1, 'La app se cierra'), (2, 'Agregar streamer: a&key=b'), (3, 'Agregar streamer: $(id)'), (4, 'Agregar streamer: ')])
        self.assertEqual((self.respuestas, self.elegidos), ({}, v.STREAMERS))

    def test_si_falla_no_se_responde_ni_cambia_la_lista(self):
        self.correr(lambda r, a: None if r == 'videos' else self.youtube(r, a), solicitudes=[(1, 'Agregar streamer: otro.lol')])
        self.assertEqual((self.respuestas, self.elegidos), (None, None))

    def test_si_falla_queda_lo_publicado(self):
        antes = {'partidas': [{'videos': [['Completa', 'v']]}], 'streamers': []}
        error, quedo = self.correr(lambda r, a: None, antes)
        self.assertIn('YOUTUBE_API_KEY', error)
        self.assertEqual(quedo, antes)
        error, quedo = self.correr(lambda r, a: {'items': [{'contentDetails': {'videoId': 'n'}}]} if r == 'playlistItems' else None, antes)
        self.assertEqual(quedo, antes)

    def test_la_clave_va_en_la_cabecera_y_no_en_la_direccion(self):
        with mock.patch.dict(os.environ, {'YOUTUBE_API_KEY': 'secreta\n'}), mock.patch.object(v.m, 'pedir', return_value={}) as pedir:
            v.api('videos', id='a')
        self.assertNotIn('secreta', pedir.call_args.args[0])
        self.assertEqual(pedir.call_args.kwargs, {'X-Goog-Api-Key': 'secreta'})
        self.assertNotIn('maxResults', pedir.call_args.args[0])  # con id, YouTube no lo acepta


if __name__ == '__main__':
    unittest.main()
