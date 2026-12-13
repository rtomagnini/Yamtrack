# Yamtrack · Plan pendiente de interfaz y experiencia de uso

Revisión del 13 de diciembre de 2026 · Rama `feature/interface-refresh`

Bloques 1 y 2 completados. En el bloque 3 queda pendiente comprobar Safari en un iPhone físico. El bloque 4 recoge la entrega 0.25.56.RT.

## Bloque 1 · Estados vacíos y búsquedas sin resultados

**Completado.** Cada vista distingue los estados vacíos y ofrece una acción para continuar.

- [x] Crear un componente compartido con icono, título breve, explicación opcional y una acción principal. Preparar una variante compacta para tarjetas, tablas y diálogos.
- [x] En Home, distinguir entre una biblioteca nueva, estar al día y tener todas las tarjetas ocultas. Ofrecer respectivamente explorar contenido, consultar el calendario o recuperar tarjetas desde la personalización.
- [x] En biblioteca y listas, distinguir una colección vacía de una búsqueda sin coincidencias. Permitir añadir contenido o limpiar filtros sin cambiar la vista de cuadrícula o tabla.
- [x] En búsqueda, conservar la consulta y ofrecer cambiar de categoría cuando el catálogo no devuelva resultados. Mantener diferenciados los errores del proveedor.
- [x] En temporadas y YouTube, adaptar el mensaje al estado, año y búsqueda activos. Conservar «Deshacer» cuando desaparezca el último pendiente.
- [x] En juegos e historial, orientar hacia el registro de la primera sesión o actividad con las acciones existentes.
- [x] En Calendar y Statistics, ofrecer cambiar de fecha o ampliar el periodo. Evitar repetir el mismo aviso en cada gráfico cuando no haya actividad.
- [x] Revisar el resultado tras actualizaciones parciales de HTMX, tanto al vaciar una vista como al volver a llenarla.

**Validación.** Se probaron una cuenta nueva, una cuenta al día, tarjetas ocultas, filtros sin coincidencias y fallos del catálogo simulados. Se verificaron los cambios de estado en Chromium a 1280 px y WebKit a 360 px, incluida la opción de deshacer el último vídeo visto. La prueba en un iPhone físico queda para la validación final.

## Bloque 2 · Atajos de teclado y accesibilidad

**Completado.** La opción Keyboard shortcuts de la barra lateral abre la ayuda incluso con la navegación rápida desactivada.

- [x] Mostrar la ayuda con `?` y cerrarla con `?` o Escape. Incluye la búsqueda con Ctrl/Cmd + K, las sugerencias, los carruseles, Wrapped y el calendario de actividad.
- [x] Usar `G H` para Home, `G S` para Statistics y `G C` para Calendar. La segunda tecla debe pulsarse antes de 1,5 segundos. El ajuste Quick navigation permite desactivar estas secuencias y `?` por cuenta y navegador.
- [x] Mantener los atajos de una sola letra inactivos al escribir, al usar un selector, durante la composición de texto y mientras haya un diálogo abierto.
- [x] Comprobar el orden del foco, el cierre con Escape y el regreso al elemento de origen en menús, filtros, carruseles y diálogos.
- [x] Conservar Enter para guardar en los formularios. Evitar atajos que borren contenido o registren vistos por accidente.
- [x] Añadir pruebas de teclado que cubran también la navegación después de un cambio de contenido con HTMX.

**Validación.** Flujo de teclado en Chromium desde la búsqueda hasta la ficha de temporada, edición de la puntuación, guardado con Enter y vuelta a Home. Comprobaciones adicionales en WebKit a 360 px con teclado simulado.

## Bloque 3 · Validación antes de integrar

**Prioridad alta antes de publicar.** Ya se han hecho pruebas automatizadas y comprobaciones en Chromium y WebKit. Sigue pendiente validar el uso en un iPhone físico.

- [ ] Probar Safari en iPhone, en vertical y horizontal, con teclado abierto y con las barras del navegador visibles y ocultas. Revisar el selector del header, el botón de recarga, las zonas seguras y la navegación inferior.
- [x] Comprobar las portadas. El primer toque muestra los tres puntos, el segundo abre la ficha y tocar fuera cierra el panel. Confirmar que en escritorio el menú permanece junto a la tarjeta.
- [x] Probar el deslizamiento en temporadas, vídeos y canales de YouTube. Verificar que el desplazamiento vertical, un gesto corto y los bordes de la pantalla no registran vistos. Probar Deshacer inmediato y la confirmación del último episodio.
- [x] Validar que el botón de seguimiento permite elegir fecha y hora y que completar una temporada conserva los episodios no vistos.
- [x] Repasar Dark, AMOLED y Light con distintos colores de acento, portadas pequeñas y grandes, densidad compacta y movimiento reducido. Revisar anchos de 320, 390, 768 y 1440 píxeles.
- [x] Comprobar Home, búsqueda, Calendar, Statistics y Wrapped con datos reales. Contrastar la racha, los tiempos, los filtros y los enlaces de la timeline con el historial.
- [x] Medir la carga de Home, búsqueda y Statistics con una biblioteca grande. Comparar consultas y tiempos con la referencia anterior y revisar cualquier regresión.
- [x] Ejecutar las pruebas de regresión de la rama y documentar los resultados, los dispositivos utilizados y los problemas que queden abiertos.

**Criterio de cierre.** Sin errores que bloqueen los flujos principales, sin registros duplicados y con las limitaciones conocidas documentadas.

### Resultados del 13 de diciembre de 2026

**Regresión.** 221 pruebas aprobadas en 71,72 s sobre `866bcaaa`. Se ejecutaron las pruebas de vistas e integración de App y Lists, vistas de Events, búsqueda local, Deshacer, estadísticas, Wrapped, correcciones de metadatos y comentarios de YouTube. Se usaron SQLite de prueba, Redis simulado y un hash de contraseña rápido solo durante las pruebas. Las pruebas de series usan respuestas de catálogo simuladas. Se comprobó el guardado de fecha y hora y que completar una temporada conserva los registros anteriores.

**Interfaz.** WebKit a 320, 390 y 768 px y Chromium a 1440 px. Home, Calendar, Statistics, Wrapped y YouTube respondieron en las 60 combinaciones de pantalla, ancho y tema, sin desbordamiento horizontal del documento. Se probaron tres acentos, tamaños de portada, densidad compacta y movimiento reducido. La matriz bloqueó recursos externos. Una pasada adicional con imágenes en WebKit a 390 × 844, 844 × 390 y 390 × 510 confirmó que el selector y la recarga miden 44 px de alto. A 320 px el texto de ayuda del buscador queda recortado en reposo y el campo se amplía al enfocarlo. Chromium con entrada táctil simulada cubrió las portadas y los gestos de visto.

**Datos locales.** Los totales y el tiempo coincidieron con el historial completo y con el filtro del último día con actividad. La racha actual se calcula hasta hoy incluso al filtrar fechas. Se verificaron las rutas de los 88 enlaces de la timeline con el resolvedor de Django, sin solicitar todas las fichas a proveedores externos. La búsqueda devolvió sugerencias en los cuatro anchos y Calendar mostró un solo destino para Today. Wrapped 2025 coincidió con su periodo. La vista previa de 2026 se generó antes de cuatro vistos posteriores y se conservó sin regenerar.

### Rendimiento del servidor

Mediana de cinco peticiones tras una de calentamiento con el cliente de Django y SQLite. Biblioteca sintética de 1.500 películas manuales, 75 en curso y 1.425 vistas a lo largo de un año. Misma carga en ambos códigos. Se mide el procesamiento y renderizado del servidor, sin red ni pintura del navegador.

| Vista | master `4ca9aef2` | Rama con `351c890a` | Consultas antes / después |
| --- | ---: | ---: | ---: |
| Home | 45,8 ms | 52,2 ms | 12 / 12 |
| Catálogo con 20 resultados simulados | 15,5 ms | 22,8 ms | 3 / 4 |
| Sugerencias de la biblioteca | Sin equivalente | 13,3 ms | Sin equivalente / 4 |
| Statistics, todo el historial | 1.472 ms | 791,1 ms | 1.496 / 70 |

La timeline ahora carga los datos de las fichas en la misma consulta y reutiliza el usuario de las sesiones. Una prueba verifica que consultar varias películas no genera una consulta por fila. Statistics aún devuelve unos 2,87 MB de HTML sin comprimir para esta carga. Home creció de 119 a 149 kB y el catálogo de 135 a 163 kB. El catálogo consulta en lote los estados de seguimiento. Conviene vigilar el tamaño del HTML y estos incrementos de tiempo en futuras revisiones.

**Pendiente.** Repetir en Safari de un iPhone físico con teclado virtual, barras dinámicas, gestos del sistema y zonas seguras. WebKit de escritorio permite simular dimensiones y entrada, pero no reproduce esas condiciones de iOS.

## Bloque 4 · Integración y publicación

**Versión 0.25.56.RT.** Integración directa en `master` hasta `866bcaaa`. Se mantienen fuera de Git los archivos locales de `work/`.

- [x] Revisar los cambios frente a `master`, los commits pendientes y el estado del repositorio. Mantener `work/` fuera de los commits.
- [x] Revisar si la rama completa requiere migraciones, cambios de configuración o de archivos estáticos. Anotar los pasos aplicables a producción.
- [x] Integrar la rama en `master`, subir la versión y crear el commit de versión.
- El push a `master` activa [Build and Push Docker Image](https://github.com/rtomagnini/Yamtrack/actions/workflows/docker-build.yml). Verificar el resultado y la etiqueta de la imagen para el commit de versión antes de desplegar.
- [ ] Tras el despliegue manual en K10, verificar inicio de sesión, Home, búsqueda, registro y deshacer un visto, Calendar y Statistics.

### Despliegue manual en K10

No hay nuevas variables obligatorias ni migraciones respecto a 0.25.55.RT. El Dockerfile ejecuta `collectstatic` y el contenedor ejecuta `migrate --noinput` al arrancar. Actualizar los servicios de Yamtrack a la misma imagen de `ghcr.io/rtomagnini/yamtrack` con la etiqueta `master-<sha corto>` publicada por Actions. Mantener la configuración y los volúmenes actuales. Si se usa una caché externa de estáticos, comprobar que sirve los JS y CSS nuevos.

## Ideas aplazadas fuera de esta entrega

- [ ] Retomar el estudio de comentarios para series y episodios cuando se decida continuar con esa integración. Queda por elegir el proveedor y comprobar cobertura, idiomas y límites.

## Trabajo ya implementado en la rama

| Área | Funciones disponibles |
| --- | --- |
| Home y fichas | Reordenación, ocultación durante 24 horas, próximas emisiones, cabeceras con portada y carrusel de recomendaciones |
| Navegación y carga | Filtros sin recarga completa, indicadores de carga, precarga selectiva y navegación inferior |
| Appearance | Dark, AMOLED, Light, acento, tamaño de portada, densidad y animaciones por cuenta y navegador |
| Búsqueda global | Resultados de la biblioteca con progreso, recientes y acceso al catálogo por categoría |
| Statistics | Comparación con el periodo anterior, gráfico interactivo, ranking por tiempo y calendario enlazado a la timeline |
| Acciones móviles | Panel inferior, deslizamiento para marcar como visto, Deshacer y ajustes de zonas seguras |

Mantener un commit por cambio funcional y marcar las tareas al comprobar su criterio de cierre.
