# Datos de matchups de LOC

Porcentaje de victoria de cada campeón contra los rivales de su línea y con los aliados de las
otras, por región, y los ítems que más compra, en partidas clasificatorias solo/dúo de Esmeralda o más.
Lo lee la app LOC.
Solo Python estándar. Pruebas: `python3 -m unittest`.

| Carpeta | Región | De dónde sale | Cuándo |
|---|---|---|---|
| `publico/las`, `publico/na` | LAS, Norteamérica | API de Riot (`matchups.py americas`) | dos veces al día |
| `publico/kr` | Corea | API de Riot (`matchups.py asia`) | dos veces al día |
| `publico/items.json` | LAS, Norteamérica y Corea juntas | lo que dejan los dos anteriores (`matchups.py items`) | al final de cada pasada |
| `videos.json`, en la rama `videos` | partidas de las ligas y videos de streamers | API de YouTube (`videos.py`) | cada 3 horas |
| `publico/cn` | China | lo que publica a diario [101.qq.com](https://101.qq.com), de Tencent (`china.py`) | en pausa |

- `matchups.json`: `{origen, parche, partidas, totales: {TOP: {campeón: [partidas, victorias]}}, lineas: {TOP: {campeón: {rival: […]}}}, duos: {'TOP-JUNGLE': {top: {jungla: […]}}}}`. Campeón = `key` numérico de Data Dragon.
- `ultimo.json`: `{parche, partidas, archivo, generado}`, para saber si hay algo nuevo sin bajar el resto.
- `items.json`: `{origen, items: {TOP: {campeón: [partidas, {ítem: partidas}]}}}`, lo que tenían al terminar, del más usado al menos. Solo ítems completos, sin botas, que lleva al menos 1 de cada 10, y líneas con 100 partidas. Se publica desde 10.000 partidas en total. Sin % de victoria: el que va ganando alcanza a comprar más.
- Solo van cruces con 100 partidas o más, dúos con 200, y las líneas donde el campeón juega 1 de cada 10 de sus partidas.
- LAS, Norteamérica y Corea se publican al juntar 90.000 partidas. Si el parche nuevo no las tiene, se le suman los anteriores (hasta tres). Mientras tanto la app muestra las de Europa.
- **China está en pausa desde el 1-ene-2027:** las políticas de Riot prohíben sacar datos de direcciones sin documentar. Se le preguntó a Riot en la solicitud de la clave; sin su permiso no se reactiva.
- China publica solo los cinco rivales que más le ganan y los cinco a los que más les gana cada campeón. Con los que salen desde el otro lado quedan unos 14 por campeón.
- Los conteos crudos y los ids de las partidas ya vistas van en las ramas `estado-americas` y `estado-asia`, de un solo commit que se reemplaza. No se guarda ningún jugador.

- `videos.json`: `{dia, partidas: […], streamers: […]}`, cada uno `{titulo, detalle, canal, idioma, fecha, videos: [[nombre, id de YouTube]]}`. Para sumar o quitar una liga: `LIGAS` en `videos.py`. Los streamers se agregan y se quitan desde LOC, que abre una solicitud (issue) acá con el título `Agregar streamer: nombre` o `Quitar streamer: nombre`; «Videos» la atiende, responde y la cierra. Solo valen las del dueño del repositorio. La lista queda en `streamers.json`, en la misma rama. Su rama es de un solo commit que se reemplaza: YouTube no deja guardar sus datos más de 30 días.

## Activar los videos

1. En https://console.cloud.google.com: crear un proyecto, activar «YouTube Data API v3» y crear una clave de API, restringida a esa API. Es gratis: 10.000 consultas al día, y esto usa menos de 1.000.
2. En este repo, el secreto `YOUTUBE_API_KEY`, igual que el de Riot. Nunca en el código, en la app ni en un chat.
3. Actions → «Videos» → «Run workflow».

## Activar LAS, Norteamérica y Corea

1. En https://developer.riotgames.com, con una cuenta de Riot: «Register Product» → proyecto **personal**. La clave que aparece al entrar no sirve: vence a las 24 horas. En la descripción, contar que los porcentajes, sin datos de jugadores, se publican en este repo y que los de China no salen de Riot.
2. En este repo: Settings → Secrets and variables → Actions → New repository secret. Nombre `RIOT_API_KEY`, valor la clave. Nunca en el código, en la app ni en un chat.
3. Actions → «LAS, NA y KR» → «Run workflow». Dura hasta 5 h 30 y después corre sola.
4. El resumen de cada corrida dice cuántas partidas lleva cada región. Si dice «revisa el secreto», la clave está mala.

LOC isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone
officially involved in producing or managing Riot Games properties. Riot Games, and all associated
properties are trademarks or registered trademarks of Riot Games, Inc.
