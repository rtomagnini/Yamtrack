# Música en Yamtrack Wrapped

Revisión del 27 de diciembre de 2026 sobre la versión 0.26.11.RT.

## Punto de partida

Simulación en una base temporal con los 8.056 registros de StreamingHistory_music_0.json, del 22 de diciembre de 2025 al 22 de diciembre de 2026. Zona Europe/Madrid. Sin las escuchas adicionales de la API de producción. Las cifras siguientes son anteriores a las correcciones.

| Indicador | Wrapped 2026 |
|---|---|
| Tiempo registrado | 334 h 53 min |
| Reproducciones | 7.431, incluidas 73 sin tiempo |
| Canciones y artistas | 2.151 y 1.048 |
| Sesiones y días activos | 624 y 252 |
| Sesión media y máxima | 32 min 12 s y 12 h 29 min |
| Mes, día y hora con más tiempo | Enero, sábado, 00 h |
| Artista por tiempo | João Gomes, 210 escuchas y 9 h 50 min |
| Canción por tiempo | Dardos, 55 escuchas y 3 h 16 min |

El resumen cubre desde el 1 de enero hasta el 28 de diciembre a medianoche, sin incluir ese instante. Celery Beat comprueba la publicación a las 03:15 en la zona del servidor. Los días 28 a 31 quedan fuera. El archivo aporta seis días al Wrapped 2025, con 338 escuchas y 15 h 41 min. El incremento mostrado de +2.034,1 % era engañoso.

La sección actual reúne tiempo, sesiones, favoritos, hábitos horarios, Top 5 de canciones, artistas y álbumes por tiempo y reproducciones, y Top 5 mensual de canciones. La música suma tiempo incluso si coincide con otra actividad. Las sesiones se separan al cambiar de día local o tras 30 minutos de inactividad. El JSON estándar carece de URI, álbum y duración completa. Se usa el tiempo reproducido cuando falta la duración de la pista.

## Bloque 1 · Cálculos y cobertura

- [x] Excluir del análisis registros sin tiempo reproducido ni duración válida. Conservar los datos originales y las escuchas de API con duración completa.
- [x] Agrupar pistas con y sin URI de forma conservadora en Statistics, Wrapped y los rankings mensuales. Mantener separadas versiones con identificadores distintos.
- [x] Ocultar comparativas musicales con cobertura insuficiente en el capítulo y en la comparación general. Mostrar las fechas observadas y evitar categorías vacías.
- [x] Repetir la simulación y documentar las diferencias.

### Resultado del bloque 1

En la simulaci?n corregida, 2026 suma 334 h 53 min, 7.358 escuchas, 615 sesiones, 251 d?as activos, 2.131 pistas y 1.045 artistas. Se excluyeron 73 registros sin duraci?n. La media fue de 32 min 40 s. Los l?deres por tiempo se mantienen, con 206 escuchas de Jo?o Gomes y 53 de Dardos. Los tiempos siguen siendo provisionales para el archivo est?ndar.

La comparaci?n exige actividad en los primeros y ?ltimos 30 d?as de ambos intervalos (un tercio en periodos cortos). Es una estimaci?n de cobertura, no una garant?a de que se haya registrado cada d?a. Con el archivo disponible se omite 2025. En los rankings se usa el ID de pista y, cuando falta, se busca una coincidencia ?nica por t?tulo y artista dentro del periodo. Si hay varias versiones identificadas, la escucha sin ID queda separada. No se modifican los registros originales.

## Bloque 2 · Metadatos

- [ ] Reutilizar identificadores, duración, álbum y portadas de coincidencias fiables. Priorizar el historial ampliado y contabilizar qué queda sin resolver.
- [ ] Revisar permisos y límites antes de buscar pistas sin ID en Spotify. Procesar fuera de las peticiones web, con caché, reintentos limitados y alternativas visuales para datos incompletos.
- [ ] Compartir los retratos de artistas de Statistics con Wrapped. Actualmente solo hay portadas parciales de canciones y álbumes.

## Bloque 3 · Métricas

- [ ] Añadir racha musical, día récord, fecha de la sesión más larga, distribución por franjas y perfil de escucha con reglas explicables.
- [ ] Calcular cuota de tiempo y cinco canciones del artista favorito, y evolución mensual con canción y artista destacados.

## Bloque 4 · Presentación

- [ ] Diseñar capítulos para tiempo total y equivalencia en días, artista del año, podio y Top 5, recorrido mensual y hábitos. Conservar el selector de tiempo y reproducciones, los enlaces disponibles y el soporte para movimiento reducido.
- [ ] Revisar títulos largos, ausencia de imágenes, tema claro y oscuro, navegación y áreas seguras en web y PWA.

## Bloque 5 · Tarjeta musical

- [ ] Crear una sexta pantalla con tarjeta vertical 9:16 descargable. Incluir tiempo, favoritos y sesiones. Revisar la exportación con imágenes externas y sin ellas.

## Bloque 6 · Publicación y revisión

- [ ] Validar en K10 las cifras combinadas de API e importaciones con idéntico intervalo y zona horaria. Comprobar generación, rendimiento y apertura sin llamadas a Spotify.
- [ ] Revisar la vista previa desde Settings → Import Data antes de guardar música en un Wrapped publicado. Esa acción solo sustituye el capítulo musical. Los totales de actividad, rachas y comparativas del resumen general requieren un recálculo separado.
- [ ] Diseñar una regeneración explícita con copia previa para resúmenes antiguos. Evitar sobrescribirlos automáticamente.
