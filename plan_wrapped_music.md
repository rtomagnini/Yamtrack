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

El resumen anual incluye todo el año natural. Celery Beat programa su generación el 1 de enero siguiente a las 03:15 en la zona del servidor. Las cifras históricas de esta revisión corresponden al antiguo corte del 27 de diciembre incluido. El archivo aporta seis días al Wrapped 2025, con 338 escuchas y 15 h 41 min. El incremento mostrado de +2.034,1 % era engañoso.

La sección actual reúne tiempo, sesiones, favoritos, hábitos horarios, Top 5 de canciones, artistas y álbumes por tiempo y reproducciones, y Top 5 mensual de canciones. La música suma tiempo incluso si coincide con otra actividad. Las sesiones se separan al cambiar de día local o tras 30 minutos de inactividad. El JSON estándar carece de URI, álbum y duración completa. Se usa el tiempo reproducido cuando falta la duración de la pista.

## Bloque 1 · Cálculos y cobertura

- [x] Excluir del análisis registros sin tiempo reproducido ni duración válida. Conservar los datos originales y las escuchas de API con duración completa.
- [x] Agrupar pistas con y sin URI de forma conservadora en Statistics, Wrapped y los rankings mensuales. Mantener separadas versiones con identificadores distintos.
- [x] Ocultar comparativas musicales con cobertura insuficiente en el capítulo y en la comparación general. Mostrar las fechas observadas y evitar categorías vacías.
- [x] Repetir la simulación y documentar las diferencias.

### Resultado del bloque 1

En la simulación corregida, 2026 suma 334 h 53 min, 7.358 escuchas, 615 sesiones, 251 días activos, 2.131 pistas y 1.045 artistas. Se excluyeron 73 registros sin duración. La media fue de 32 min 40 s. Los líderes por tiempo se mantienen, con 206 escuchas de João Gomes y 53 de Dardos. Los tiempos siguen siendo provisionales para el archivo estándar.

La comparación exige actividad en los primeros y últimos 30 días de ambos intervalos (un tercio en periodos cortos). Es una estimación de cobertura, no una garantía de que se haya registrado cada día. Con el archivo disponible se omite 2025. En los rankings se usa el ID de pista y, cuando falta, se busca una coincidencia única por título y artista dentro del periodo. Si hay varias versiones identificadas, la escucha sin ID queda separada. No se modifican los registros originales.

## Bloque 2 · Metadatos

- [x] Reutilizar identificadores, duración, álbum y portadas de coincidencias fiables. Priorizar el historial ampliado y contabilizar qué queda sin resolver.
- [x] Revisar permisos y límites antes de buscar pistas sin ID en Spotify. Procesar fuera de las peticiones web, con caché, reintentos limitados y alternativas visuales para datos incompletos.
- [x] Compartir los retratos de artistas de Statistics con Wrapped.

### Funcionamiento del bloque 2

El proceso periódico usa la conexión de Spotify con actualización automática activa. Cada minuto revisa hasta tres títulos del historial estándar por usuario, ordenados por tiempo reproducido. Antes de buscar, reutiliza las coincidencias únicas en los registros de la API y del historial ampliado del usuario. La consulta externa envía título y artista. Solo se acepta un resultado exacto con ID válido y duración, sin otras páginas pendientes. Se conservan el tiempo original y la clave de importación.

En Settings → Import Data aparecen los recuentos de escuchas sin ID, álbum o duración completa. Pueden solaparse. Las búsquedas sin coincidencia segura se aplazan 30 días. Los errores temporales esperan 15 minutos y tras tres fallos se aplazan siete días. Se respeta Retry-After. Las imágenes se guardan en caché durante 30 días. El proceso prepara retratos de los artistas destacados del año y Wrapped usa una inicial si falta la foto.

La simulación de la cola inicial con el JSON completo, incluidos los días fuera del corte anual, encontró 7.977 escuchas con tiempo y 2.254 combinaciones de título y artista. Las primeras fueron Dardos, SUPERESTRELLA y Drops Of Skies. Queda por medir la cobertura real en K10. Las respuestas de Spotify se simularon en las pruebas.

Referencias de Spotify para [búsquedas](https://developer.spotify.com/documentation/web-api/reference/search) y [cuotas](https://developer.spotify.com/documentation/web-api/concepts/rate-limits).

## Bloque 3 · Métricas

- [x] Añadir racha musical, día récord, fecha de la sesión más larga, distribución por franjas y perfil de escucha con reglas explicables.
- [x] Calcular cuota de tiempo y cinco canciones del artista favorito, y evolución mensual con canción y artista destacados.

La racha cuenta días locales consecutivos con música. El récord se mide por tiempo acumulado y en los empates se conserva la primera fecha. Las cuatro franjas de seis horas empiezan a medianoche y usan la hora local de fin de cada escucha. Una franja define el perfil si lidera en solitario y alcanza el 35 % del tiempo sin redondear. En otro caso el perfil es «All-round listener».

La cuota del artista favorito se calcula sobre todo el tiempo musical del año con el mismo crédito de artista que el ranking. El selector mensual muestra el tiempo total, el artista líder por tiempo y el Top 5 de canciones por tiempo o reproducciones. Los resúmenes guardados necesitan regenerar la parte musical para incluir los nuevos campos.

Con el JSON de prueba de 2026 se mantienen 7.358 reproducciones y 615 sesiones. La racha fue de 66 días del 1 de enero al 7 de marzo. El 8 de febrero sumó 13 h 49 min y tuvo también la sesión más larga. La franja de 18 a 24 h lideró con un 34,7 %, por debajo del umbral.

## Bloque 4 · Presentación

- [x] Diseñar capítulos para tiempo total y equivalencia en días, artista del año, podio y Top 5, recorrido mensual y hábitos. Conservar el selector de tiempo y reproducciones, los enlaces disponibles y el soporte para movimiento reducido.
- [x] Revisar títulos largos, ausencia de imágenes, tema claro y oscuro, navegación y áreas seguras en web y PWA.

Los capítulos usan el navegador de Wrapped. En la vista previa de importación se muestran seguidos. Si faltan artistas o meses se omite el capítulo correspondiente. Sin fotos se usan iniciales o una nota musical. La vista mensual solo permite seleccionar meses con escuchas.

Pruebas locales con el JSON de 2026 en Chromium de escritorio y WebKit móvil simulado de 320 a 390 px, con movimiento reducido. Se comprobó el espacio reservado para las barras de navegación. Falta confirmar las áreas seguras físicas en la PWA instalada en iPhone.

## Bloque 5 · Tarjeta musical

- [x] Crear una sexta pantalla con tarjeta vertical 9:16 descargable. Incluir tiempo, favoritos y sesiones. Revisar la exportación con imágenes externas y sin ellas.

La tarjeta se genera en el navegador al entrar en el capítulo «Your music card», incluida la vista previa de importación. El PNG de 1080 × 1920 incluye tiempo, reproducciones, canciones, sesiones, artista y canción del año, perfil y racha cuando están disponibles. Si el navegador admite compartir archivos aparece también «Share».

Pruebas con Chromium y WebKit móvil simulado. Se descargó el PNG con el histórico de 2026 y se alternó con la tarjeta general. Se probaron imágenes externas simuladas con CORS permitido y denegado. En ausencia de imágenes exportables se usan la inicial del artista y una nota musical.

## Bloque 6 · Publicación y revisión

- [x] Validar en K10 las cifras combinadas de API e importaciones con idéntico intervalo y zona horaria. Comprobar generación, rendimiento y apertura sin llamadas a Spotify.
- [x] Revisar la vista previa desde Settings → Import Data antes de guardar música en un Wrapped publicado. Esa acción solo sustituye el capítulo musical. Los totales de actividad, rachas y comparativas del resumen general requieren un recálculo separado.
- [x] Diseñar una regeneración explícita con copia previa para resúmenes antiguos. Evitar sobrescribirlos automáticamente.

### Uso tras el despliegue

1. Abrir Settings → Import Data → Spotify → Review Wrapped 2025.
2. Para actualizar solo la música, revisar los capítulos musicales y pulsar «Save music to Wrapped». El resumen general conservará sus recuentos. Para actualizar también la personalidad del año, preparar una vista previa completa.
3. Para recalcular el año, pulsar «Prepare full preview». Celery prepara una vista temporal con el corte original. Revisar los cambios y pulsar «Replace full Wrapped» en los siguientes 30 minutos. Cancelar conserva la versión publicada.
4. En «Previous versions», abrir una copia y confirmar «Restore backup». Cada sustitución de un resumen publicado, incluida una restauración, guarda la versión anterior en la misma transacción. Al eliminar el resumen se borran sus copias.

La migración 0076 se aplica al arrancar el contenedor. Se reutilizan Redis y Celery. Una actualización intermedia invalida la confirmación. Las tareas anuales respetan los años publicados.

### Comprobación de K10 en solo lectura

Con 0.26.11.RT instalada, el único resumen publicado era 2025 y carecía de música. Se ejecutó el nuevo cálculo musical en memoria sobre PostgreSQL en una transacción de solo lectura, con zona Europe/Madrid. Los milisegundos coinciden con la suma de las sesiones y la suma directa de los registros. Se excluyeron las filas sin tiempo ni duración.

| Periodo desde el 1 de enero | Importación | API | Reproducciones | Sesiones | Días | Tiempo |
|---|---:|---:|---:|---:|---:|---:|
| 2025 hasta el 27 de diciembre incluido | 335 | 0 | 335 | 24 | 6 | 15 h 41 min |
| 2026 hasta el 27 de diciembre a las 16:45 | 7.298 | 161 | 7.459 | 624 | 255 | 341 h 24 min |

La prueba musical tardó 0,027 s y 0,133 s respectivamente. El cálculo con el resumen general tardó 1,44 s y 2,80 s sin resolver categorías de YouTube ni portadas externas. La vista del resumen 2025 guardado se renderizó en 0,153 s con peticiones HTTP bloqueadas. Son mediciones puntuales del servidor. La interfaz nueva se probó en local con el JSON de 8.056 filas y sin llamadas a Spotify. Queda comprobar la versión desplegada con el trabajador real y las categorías de YouTube tras la actualización de K10.
