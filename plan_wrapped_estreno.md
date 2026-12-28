# Yamtrack Wrapped · Estreno de 2026 y mejoras posteriores

Revisión del 29 de diciembre de 2026 sobre 0.26.13.RT. Complementa [el plan de mejoras](plan_wrapped_mejoras.md) y [el de música](plan_wrapped_music.md).

El resumen de 2026 cubre el año natural de Madrid. La generación está prevista para el 1 de enero de 2027 a las 03:15. Mantener el cálculo en segundo plano, la apertura desde datos guardados y la suma de actividades simultáneas. Las ediciones publicadas se modifican solo tras revisar y confirmar.

## 1. Integridad y publicación · Prioridad alta

- [x] Comprobar K10 en solo lectura. El 29 de diciembre estaba en 0.26.13.RT con Europe/Madrid y Spotify cada 60 minutos. Solo estaba publicada la edición 2025, con corte el 27 de diciembre. La de 2026 sigue pendiente.
- [x] Permitir recalcular una edición cerrada hasta el 31 de diciembre. Mostrar el periodo en la vista previa y recuperar tanto el contenido como el corte original al restaurar la copia.
- [x] Exigir visionados suficientes para los récords de serie o temporada terminada más rápido. Revisar huecos, repeticiones, temporadas enteras pendientes, especiales y series enlazadas entre Manual y TMDB. Usar episodios manuales y calendario local de TMDB. Omitir el récord si falta el calendario de una temporada de TMDB sin otra fuente.
- [x] Antes de generar la edición anual el 1 de enero, comprobar que Spotify haya sincronizado después de medianoche. Respetar el modo manual, la deduplicación y la exclusión de podcasts.
- [x] Reintentar durante el estreno si hay incidencias. Evitar ejecuciones duplicadas y conservar la recuperación diaria y el reintento desde administración.
- [ ] Tras desplegar en K10, verificar la migración y el funcionamiento de Celery y Beat. El 1 de enero comprobar periodo, música, categorías de YouTube y totales frente a Statistics.

### Comprobaciones al desplegar

1. Verificar que se ha aplicado `app.0080_wrappedbackup_period_end` y que Beat y los trabajadores ejecutan la versión nueva con la hora de Madrid.
2. Para revisar 2025, ir a Settings → Import Data → Spotify → Wrapped 2025 y elegir «Prepare full preview». Verificar el cambio del 27 al 31 de diciembre y los totales antes de confirmar. «Previous versions» permite volver al corte anterior.
3. El 1 de enero, comprobar la generación de 2026 a las 03:15. Si Spotify falla, se reintenta a las 03:30 y 03:45. A partir de las 03:45 se publica con el historial local y un aviso. Tras sincronizar, preparar una vista previa completa para actualizar también los totales.
4. Si la edición sigue pendiente por otro fallo, comprobar las ejecuciones cada hora desde las 04:15 hasta las 23:15 y la recuperación diaria a las 03:15. Revisar el estado de generación en administración antes de reintentar.

## 2. Portada y personalización · Prioridad alta

- [x] Incorporar foto de perfil, nombre y año. Usar la inicial cuando falte la foto.
- [x] Personalizar el saludo y el titular según los hábitos guardados del año. Mantener «Your year in media» cuando falte información.
- [x] Destacar hasta cinco favoritos en el cierre y en el PNG, priorizando formatos distintos y usando canales para YouTube.
- [x] Permitir incluir u ocultar la foto en la tarjeta final y revisar el resultado antes de compartir. La opción empieza desactivada y el nombre queda fuera del PNG.

La personalización se aplica también a ediciones antiguas sin regenerarlas. Se usa el perfil actual de la cuenta para la foto y el nombre. Las pruebas de interfaz se hicieron con datos de ejemplo en Chromium y WebKit. Queda la validación en una PWA instalada en iPhone del bloque 6.

## 3. YouTube · Prioridad alta

- [x] Ordenar las categorías y calcular su porcentaje por tiempo conocido. Indicar cuántas reproducciones tienen duración. Si ninguna la tiene, usar reproducciones.
- [x] Abrir el ranking general por tiempo, con la opción de cambiar a reproducciones. Mantener los cinco canales por tiempo dentro de cada categoría.
- [x] Mostrar el mayor crecimiento en reproducciones y hasta tres canales ausentes que tuvieron actividad en al menos tres meses del año anterior. Comparar años cerrados con actividad en enero y diciembre en ambos. Destacar el canal más constante por meses activos (mínimo tres), desempatar por días y después por minutos.
- [x] Compartir la categoría desplegada con su nombre, logos disponibles, tiempo y reproducciones de sus cinco primeros canales. Conservar la tarjeta de categorías generales.

Las ediciones anteriores aprovechan los tiempos ya guardados. Para añadir la cobertura de duraciones, recalcular tendencias o recuperar canales si solo se guardaron vídeos, revisar y confirmar una vista previa completa.

## 4. Series, cine y música · Prioridad media

- [x] Elegir la serie del año con el mismo peso para la proporción de minutos conocidos, episodios vistos y días distintos por serie.
- [x] Destacar la maratón más larga por duración junto a la de más episodios, incluso si queda fuera del top cinco.
- [x] Mostrar la primera fecha registrada de la serie más longeva y un calendario personal de primeros visionados y cambios a Completed.
- [x] Preparar los créditos de TMDB al generar la edición. Mostrar intérpretes entre los diez primeros del reparto, directores de cine y cadenas de origen por títulos distintos, con cobertura.
- [x] Mostrar la evolución mensual de artista y canción, la canción más repetida en un día y los artistas escuchados en más meses distintos.
- [x] Distinguir artistas nuevos en el historial de Spotify cuando se puedan comparar ambos años.
- [x] Mostrar la sesión musical más larga con duración, reproducciones y artista predominante por tiempo.
- [x] Reunir hasta veinte canciones por tiempo con enlaces a Spotify. Usar búsqueda por título y artista cuando falte el ID.

Para incorporar todas las novedades a una edición guardada, preparar y confirmar una vista previa completa. La actualización exclusiva de música solo renueva los capítulos musicales.

## 5. Comparativas y curiosidades · Prioridad media

- [x] Comparar el tiempo total entre periodos equivalentes y destacar la categoría con mayor aumento absoluto. Si el historial de Spotify es insuficiente, excluir música solo de la comparación e indicarlo.
- [x] Contrastar actividades por día activo de lunes a viernes y en fin de semana. Usar horas locales fiables en cuatro franjas de seis horas desde medianoche.
- [x] Mostrar el día con más tiempo acumulado y el mayor cambio en el reparto porcentual por formato entre meses completos consecutivos con al menos tres días de tiempo registrado cada uno.
- [x] Mostrar días equivalentes por formato en el desglose de tiempo. Las actividades simultáneas suman.

Los días equivalentes se calculan al mostrar el desglose guardado. Para añadir los nuevos análisis a ediciones antiguas hay que preparar y confirmar una vista previa completa.

## 6. Navegación, animaciones y tarjetas · Prioridad media

- [x] Ofrecer avance automático opcional cada 10 segundos, pausa, navegación manual y reproducción de una sola categoría. Pausar al interactuar con el contenido, cambiar de pestaña o compartir.
- [x] Agrupar el índice por categorías e iconos. Simplificar controles, tarjetas del índice y contador en móvil.
- [x] Diferenciar transiciones por categoría, revelar rankings del quinto al primero y celebrar nuevos récords personales con confeti. Respetar las preferencias de movimiento del sistema y la aplicación.
- [x] Mejorar fondos panorámicos y ofrecer tarjetas en vertical (1080 × 1920) y horizontal (1920 × 1080) para capítulos, resumen y música.
- [x] Revisar teclado, gestos simulados, temas claro y oscuro, movimiento reducido y previsualizaciones en Chromium y WebKit.
- [ ] En un iPhone físico, verificar la PWA instalada, las áreas seguras en ambas orientaciones y el menú nativo para compartir los dos formatos.

La reproducción comienza en pausa. Las flechas y los gestos cambian de capítulo. La barra espaciadora inicia o pausa la reproducción fuera de controles interactivos. «Play only» limita la reproducción a una categoría y «All chapters» recupera el recorrido completo.

## Diagnóstico de administración · Complemento del bloque 1

- [ ] Mostrar última sincronización de Spotify y hora programada de generación con zona horaria.
- [ ] Indicar la cobertura real de categorías de YouTube, portadas y metadatos de TMDB con su denominador.
- [ ] Contar episodios sin duración y mostrar el estado de la generación, el último fallo y las opciones de recuperación.
