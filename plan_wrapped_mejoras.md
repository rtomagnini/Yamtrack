# Yamtrack Wrapped · Plan de mejoras

Propuesta del 27 de diciembre de 2026 para el Wrapped de 2026 y futuras ediciones. Complementa el [plan original](plan_wrapped.md) y el [plan de música](plan_wrapped_music.md). Las casillas indican trabajo pendiente.

## Prioridades

Para el estreno del 1 de enero de 2027, priorizar los bloques **1, 2, 3 y 7**. Conviene empezar pronto la preparación de imágenes y categorías del bloque 7 porque depende de proveedores externos.

| Bloque | Objetivo | Prioridad |
|---|---|---|
| 1 | Portada y navegación | Alta |
| 2 | Diseño por categoría y transiciones | Alta |
| 3 | Récords históricos y día destacado | Alta |
| 4 | Series, YouTube y juegos | Media |
| 5 | Música, lectura y personalidad | Media |
| 6 | Géneros, países e idiomas | Media |
| 7 | Imágenes, rendimiento y publicación | Alta |
| 8 | Tarjetas y revisión final | Media |

## 1. Portada y navegación

- [x] Crear un mosaico animado con portadas y fondos de los favoritos del año. Usar un degradado para mantener el texto legible y una composición alternativa cuando falten imágenes.
- [x] Destacar el año, presentar las cifras progresivamente y conservar las opciones de empezar, continuar y reiniciar.
- [x] Añadir un modo de presentación a pantalla completa con salida visible y una alternativa para los navegadores que no lo admitan.
- [x] Incorporar un índice visual con portadas y mostrar el progreso por categorías también en móvil.
- [x] Sincronizar la posición por usuario y edición entre web y PWA. Excluir las vistas previas y limpiar la posición al terminar.

## 2. Diseño por categoría y transiciones

- [x] Aplicar una paleta propia a cada categoría manteniendo la tipografía y los controles comunes de Yamtrack.
- [x] Diferenciar el cambio de categoría del avance entre capítulos de una misma categoría. Añadir una animación de cierre.
- [x] Adaptar capítulos largos a la altura disponible y mantener los controles accesibles en pantallas pequeñas.
- [x] Respetar el movimiento reducido, el contraste y las zonas seguras del iPhone.

| Categoría | Paleta propuesta |
|---|---|
| Series | Violeta |
| Películas | Dorado y negro |
| YouTube | Rojo y coral |
| Videojuegos | Azul eléctrico |
| Música | Verde y turquesa |
| Lectura | Naranja y crema |
| Récords | Dorado y púrpura |
| Cierre | Combinación de las categorías presentes |

## 3. Récords históricos y día destacado

- [x] Comparar los años disponibles y destacar récords personales de actividad anual, racha, maratón, mes más activo y sesión de juego más larga.
- [x] Identificar periodos incompletos y evitar proclamar récords cuando falten datos comparables.
- [x] Dedicar una pantalla al día con más actividades. Incluir recuentos por formato, tiempo acumulado y una cronología con horas y portadas.
- [x] Mostrar equivalencias del tiempo acumulado en días, jornadas de ocho horas o películas de dos horas. Explicar que las actividades simultáneas suman tiempo.

Se comparan registros de al menos dos años con tres o más días activos y actividad tanto en enero como en diciembre. Es una aproximación a la cobertura del historial. Los empates conservan la primera marca. El día destacado muestra hasta ocho momentos y suma todas las actividades.

## 4. Series, YouTube y juegos

### Series

- [x] Mostrar series empezadas y terminadas en el año, abandonadas y seguidas durante más años.
- [x] Destacar la serie y la temporada completadas en menos tiempo cuando haya fechas fiables de inicio y finalización.
- [x] Añadir un Top 5 de temporadas independiente del ranking de series.

### YouTube

- [x] Destacar el canal con mayor crecimiento interanual y los canales habituales que dejaron de verse.
- [x] Calcular el porcentaje de consumo de los cinco canales favoritos y mostrar su evolución mensual.
- [x] Identificar el vídeo más largo y la mayor racha de días viendo un mismo canal.
- [x] Resumir las categorías en un Top 5 visual con acceso al listado completo.

### Videojuegos

- [x] Destacar la sesión más larga, el juego con más días de actividad y el completado en menos tiempo cuando haya datos suficientes.
- [x] Mostrar la evolución del progreso del juego favorito y el tiempo por plataforma cuando se conozca la plataforma utilizada.

Las series usan visionados y cambios de estado registrados. El crecimiento de YouTube compara vistas de canales presentes en ambos ejercicios con actividad en enero y diciembre. Se destaca el canal ausente con más vistas entre los vistos en tres meses distintos o más. La plataforma de juego es opcional por sesión desde la migración 0078.

## 5. Música, lectura y personalidad

### Música

- [x] Identificar la canción más repetida en una semana, la sesión más larga y el artista con más meses entre los favoritos.
- [x] Destacar la canción que volvió tras la pausa más larga y la banda sonora de cada estación.
- [x] Calcular qué porcentaje de reproducciones concentran las diez canciones favoritas.
- [x] Mantener la distinción entre sesiones para el total de actividades y reproducciones para los rankings musicales. Sumar la duración completa cuando esté disponible.

### Lectura

- [x] Mostrar la sesión más larga, el mejor mes, la mayor racha de días leyendo y el tiempo por formato.
- [x] Destacar los mangas y cómics con mayor avance, distinguiendo capítulos y números.

### Personalidad del año

- [x] Ampliar el perfil de hábitos con variedad, fidelidad, formatos predominantes y porcentaje de títulos terminados. Definir mínimos de datos y reglas de desempate.
- [x] Presentar el resultado con una ilustración, una descripción y tres cifras que lo expliquen. Incluirlo en la tarjeta final.

| Perfil propuesto | Rasgo destacado |
|---|---|
| The Night Owl | Actividad nocturna |
| The Binge Master | Maratones de series |
| The Explorer | Variedad de contenidos |
| The Soundtrack | Presencia de música |
| The Loyal Fan | Seguimiento de pocos favoritos |
| The Completionist | Proporción de títulos terminados |
| The All-Rounder | Equilibrio entre formatos |
| The Channel Surfer | Predominio de YouTube |

Las semanas musicales empiezan el lunes en hora local. Se usan las estaciones del hemisferio norte dentro del mismo año natural. Los favoritos mensuales se ordenan por tiempo. Los empates en semanas y estaciones favorecen la primera escucha. El mejor mes de lectura se calcula por minutos y, si faltan, por días activos.

La personalidad exige diez actividades en tres días. Se aplica la primera regla que encaja. Primero se evalúa el porcentaje de finalización (80 % de al menos cinco títulos con seguimiento), luego la mayoría nocturna, tres maratones, mayoría de sesiones musicales, mayoría de un solo título o canal y mayoría de YouTube. El perfil equilibrado requiere tres formatos y un máximo del 40 % para el primero. El explorador requiere cuatro formatos y diez títulos o canales. Si ninguna regla encaja, se conserva el perfil de hábitos cuando exista.

## 6. Géneros, países e idiomas

- [x] Aprovechar los metadatos disponibles de series y películas para mostrar un mapa interactivo, los cinco países de origen principales, su cuota y los idiomas originales más frecuentes.
- [x] Crear rankings de géneros por tiempo y por títulos, destacar descubrimientos y mostrar la evolución mensual mediante burbujas o un gráfico radial.
- [x] Indicar la cobertura de metadatos. Definir cómo repartir el peso de títulos con varios países o géneros para evitar duplicar tiempo.

Cada serie o película cuenta una vez por tipo e ID de TMDB. Los países y géneros se reparten a partes iguales el peso del título. Los géneros también se reparten los minutos de todos los visionados. Cada porcentaje usa solo los datos conocidos para ese indicador. Solo se señalan descubrimientos cuando hay historial previo con géneros conocidos para todos sus títulos.

El cálculo aprovecha la caché y dedica hasta 60 segundos a iniciar consultas adicionales a TMDB, dando prioridad al año actual. Los fallos del proveedor permiten publicar resultados parciales. La cartografía local de `src/static/wrapped-world.json` deriva de [Natural Earth](https://www.naturalearthdata.com/about/terms-of-use/) en dominio público. Usa los contornos de Admin 0 a escala 1:110m y los puntos de etiqueta a 1:50m en proyección equirectangular.

## 7. Imágenes, rendimiento y publicación

- [x] Conservar copias locales de las imágenes principales por edición y usar alternativas visuales si desaparece el original.
- [x] Precargar las categorías de YouTube a lo largo del año y reutilizar las ya resueltas durante la generación.
- [x] Mantener el cálculo fuera de la apertura del resumen. Medir por separado la generación y la carga con un historial anual amplio.
- [x] Mostrar la hora prevista de generación del 1 de enero, a las 03:15 en la zona del servidor, y actualizar la pantalla de espera cuando el resumen esté listo.
- [x] Mostrar en administración el estado de generación, los errores y una acción para reintentar sin sobrescribir ediciones publicadas.

La migración 0079 guarda el estado y las portadas privadas en la base de datos. Celery Beat precarga categorías de YouTube a las 02:15 si hay clave y comprueba ediciones pendientes del año anterior a las 03:15, en la zona del servidor. La pantalla de espera consulta el estado cada 30 segundos desde esa hora mientras esté visible.

En administración, «Retry missing Wrapped editions» reintenta tareas fallidas o bloqueadas durante dos horas. «Archive missing cover images» permite recuperar portadas de años anteriores. La tarea de imágenes se ejecuta tras publicar y revisa hasta 32 URL HTTPS de proveedores admitidos. Las imágenes del NAS siguen dependiendo de la URL original.

Medición local con SQLite en memoria, 7.358 reproducciones de 2026 y cinco películas de prueba. Generación de 412 ms, primera respuesta de 231 ms y mediana de 25 ms en diez aperturas posteriores. Se midió el HTML autenticado sin la descarga de portadas, la red ni el renderizado del navegador.

## 8. Tarjetas y revisión final

- [x] Permitir compartir capítulos individuales además de las tarjetas general y musical. Revisar la vista previa, la descarga PNG y el menú nativo de compartir.
- [x] Comprobar el recorrido en escritorio y PWA, con teclado y gestos, en temas claro y oscuro y con movimiento reducido.
- [x] Revisar años con pocos datos, títulos largos, portadas ausentes y proveedores sin respuesta.
- [x] Contrastar los totales con Statistics usando el mismo periodo y zona horaria. Comprobar el corte del 31 de diciembre y los solapamientos.
- [x] Mantener legibles los resúmenes antiguos. Para actualizarlos, conservar la vista previa, la confirmación y la restauración de la versión anterior.

El botón «Share chapter» prepara bajo demanda un PNG vertical de 1080 × 1920 con hasta cinco destacados del capítulo visible. Respeta los controles de orden y categoría. La portada y el cierre usan la tarjeta general. La tarjeta musical conserva su propio diseño. La descarga está disponible aunque el navegador no admita compartir archivos.

Revisión local en Chromium a 1440 px y WebKit móvil a 320 y 390 px, con temas oscuro y claro, teclado, gestos simulados, presentación y movimiento reducido. Se recorrieron 19 capítulos y otra edición de seis capítulos con una sola película y campos antiguos. Se probaron las descargas PNG y la entrega del archivo a una API de compartir simulada. Queda como comprobación en dispositivo abrir el menú nativo de iOS desde la PWA instalada.

Para 2026 en Europe/Madrid coincidieron Statistics y Wrapped con 620 actividades y 345 h 33 min en la muestra local. Una prueba de regresión comprueba el corte a medianoche y la suma de sesiones de juego y música simultáneas. Las pruebas de revisión, confirmación y restauración mantienen las ediciones publicadas bajo control del usuario.
