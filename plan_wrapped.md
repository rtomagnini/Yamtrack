# Yamtrack Wrapped

Objetivo: contar el año con historias breves y datos personales, fáciles de leer en móvil. Cada capítulo se muestra solo si hay datos suficientes. Calcular todo durante la generación y guardar el resultado en AnnualWrapped. Respetar el corte del 1 de enero siguiente a las 00:00, la privacidad por usuario y los resúmenes ya publicados.

## Bloque 1 · Series

- [x] Top 5 alternable por episodios y por tiempo, con portadas, cifras y cuota del tiempo conocido. Agrupar temporadas de la misma serie y excluir YouTube.
- [x] Top 5 de maratones. Destacar la ganadora con su fondo o portada, fecha, episodios y duración estimada. Contar sesiones de tres o más episodios de la misma serie, con pausas de hasta 45 minutos. Admitir cambios de temporada y medianoche. Cortar por película, otra serie, episodio repetido, marcas simultáneas o tiempos insuficientes para estimar la continuidad.
- [x] Serie que más días distintos acompañó al usuario, racha de días consecutivos y meses con actividad. Mostrar los récords de otras series si son distintos.
- [x] Comprobar límites temporales, registros en lote, empates, datos incompletos, móvil y compatibilidad con el JSON anterior.

## Bloque 2 · Hábitos y récords

- [x] Reloj interactivo y distribución semanal por número de actividades. Requiere seguimiento de hora y al menos 10 registros en 3 días distintos. Excluir medianoche exacta y registros del mismo segundo del análisis horario, conservándolos en los totales.
- [x] Perfil del año con su explicación. Priorizar una racha de 14 días, luego 3 maratones, mayoría de fin de semana o mayoría en una franja. Sin mayoría, mostrar un perfil mixto.
- [x] Récords de semana más activa (lunes a domingo) y día con mayor variedad (mínimo 3 formatos).

## Bloque 3 · Comparativa anual

- [x] Comparar por categoría desde enero hasta el mismo corte local en ambos años. Usar minutos de juego, números de cómics, capítulos de manga, sesiones de libros y recuentos de películas, episodios y vídeos.
- [x] Mostrar «New» sin porcentaje cuando la base sea cero. Exigir tres días activos por periodo e indicar los días registrados. El 29 de febrero se compara con el año anterior hasta el final del 28.

## Bloque 4 · YouTube, juegos y lectura

- [x] Top 5 de canales por minutos y visualizaciones, vídeo más largo, repeticiones, canal con más tiempo entre los registrados por primera vez y día más activo.
- [x] Sesión de juego más larga, top por horas, frecuencia, duración media y regreso tras al menos 30 días. Incluir la última sesión del año anterior o de años previos al calcular la pausa.
- [x] Lectura por formato, títulos más leídos y días de lectura sin duplicar fechas compartidas. Diferenciar sesiones, capítulos y números.

## Bloque 5 · Reencuentros

- [x] Contar repeticiones de películas, episodios y vídeos. Agrupar los episodios repetidos por serie sin duplicar el total. Usar el último visionado anterior al año para detectar regresos.
- [x] Mostrar el mayor intervalo entre dos visionados consecutivos del mismo contenido en días del calendario local, con fechas y portada.
- [x] Primera y última actividad de cada categoría con fecha, título y episodio o capítulo si procede. Mostrar una sola ficha cuando solo hay una entrada.

## Bloque 6 · Presentación y exportación

- [x] Navegación táctil, selector móvil, atajos de teclado, contraste y movimiento reducido. Evitar repetir el ranking de series y conservar los resúmenes antiguos.
- [x] Tarjeta final PNG de 1080 × 1920 con vista previa, descarga y menú nativo de compartir cuando esté disponible. La genera el navegador con los datos del resumen. Usar iniciales si las portadas faltan o no permiten exportación.

## Bloque 7 · Lanzamiento de Wrapped 2026

- [x] GitHub Actions construyó y publicó la imagen de 0.26.12.RT para el commit `a86395da`. Pasaron las 78 pruebas locales de Wrapped, música, estadísticas y Spotify.
- [x] El 27 de diciembre se ejecutó el cálculo nuevo en memoria en K10 sobre PostgreSQL en modo de solo lectura. Los doce meses sumaron el total anual parcial. El ensayo tardó 2,86 segundos con las consultas externas bloqueadas y sin resolver categorías de YouTube ni portadas de Spotify. Solo existía el resumen publicado de 2025.
- [ ] Desplegar 0.26.12.RT en K10 antes del 28 de diciembre a las 03:15 de Madrid. La versión 0.26.11.RT todavía aplica el corte de diciembre. La generación automática conserva cualquier resumen ya publicado.
- [ ] Tras el despliegue, confirmar la versión en el contenedor, la migración 0076 y el arranque de Celery y Beat. Comprobar que 2026 sigue pendiente y 2025 se abre correctamente.
- [ ] El 1 de enero de 2027, después de la ejecución de las 03:15, comprobar que el resumen de 2026 incluye el 31 de diciembre, las categorías de YouTube y la música. Si falla la generación, la tarea diaria vuelve a buscar resúmenes pendientes.

## Verificación por bloque

Probar con datos sintéticos y una vista previa local. Comprobar que abrir el resumen no requiere consultar proveedores ni recalcular el historial. Hacer un commit por bloque y mantener este plan actualizado.
