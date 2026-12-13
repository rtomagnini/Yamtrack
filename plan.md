# Yamtrack · Plan pendiente de interfaz y experiencia de uso

Revisión del 13 de diciembre de 2026 · Rama `feature/interface-refresh`

Bloque 1 completado. El siguiente paso es el bloque 2 de atajos de teclado y accesibilidad. Después vienen la validación y la publicación.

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

**Prioridad media.** Ampliar la navegación existente. Ya funcionan Ctrl/Cmd + K, las flechas y Enter en la búsqueda, y Escape en los menús principales.

- [ ] Inventariar los atajos actuales y añadir una ayuda accesible desde la interfaz. Propuesta de tecla para abrirla y cerrarla: `?`.
- [ ] Evaluar accesos rápidos a Home, Statistics y Calendar. Como propuesta inicial, usar secuencias `G H`, `G S` y `G C`, con opción de desactivarlas. Las combinaciones definitivas quedan por decidir.
- [ ] Mantener los atajos de una sola letra inactivos al escribir, al usar un selector, durante la composición de texto y mientras haya un diálogo abierto.
- [ ] Comprobar el orden del foco, el cierre con Escape y el regreso al elemento de origen en menús, filtros, carruseles y diálogos.
- [ ] Conservar Enter para guardar en los formularios. Evitar atajos que borren contenido o registren vistos por accidente.
- [ ] Añadir pruebas de teclado que cubran también la navegación después de un cambio de contenido con HTMX.

**Criterio de cierre.** Poder buscar, abrir una ficha, editar el seguimiento, guardar y volver usando solo el teclado. La ayuda debe reflejar las combinaciones realmente disponibles.

## Bloque 3 · Validación antes de integrar

**Prioridad alta antes de publicar.** Ya se han hecho pruebas automatizadas y comprobaciones en Chromium y WebKit. Sigue pendiente validar el uso en un iPhone físico.

- [ ] Probar Safari en iPhone, en vertical y horizontal, con teclado abierto y con las barras del navegador visibles y ocultas. Revisar el selector del header, el botón de recarga, las zonas seguras y la navegación inferior.
- [ ] Comprobar las portadas. El primer toque muestra los tres puntos, el segundo abre la ficha y tocar fuera cierra el panel. Confirmar que en escritorio el menú permanece junto a la tarjeta.
- [ ] Probar el deslizamiento en temporadas, vídeos y canales de YouTube. Verificar que el desplazamiento vertical, un gesto corto y los bordes de la pantalla no registran vistos. Probar Deshacer inmediato y la confirmación del último episodio.
- [ ] Validar que el botón de seguimiento permite elegir fecha y hora y que completar una temporada conserva los episodios no vistos.
- [ ] Repasar Dark, AMOLED y Light con distintos colores de acento, portadas pequeñas y grandes, densidad compacta y movimiento reducido. Revisar anchos de 320, 390, 768 y 1440 píxeles.
- [ ] Comprobar Home, búsqueda, Calendar, Statistics y Wrapped con datos reales. Contrastar la racha, los tiempos, los filtros y los enlaces de la timeline con el historial.
- [ ] Medir la carga de Home, búsqueda y Statistics con una biblioteca grande. Comparar consultas y tiempos con la referencia anterior y revisar cualquier regresión.
- [ ] Ejecutar las pruebas de regresión de la rama y documentar los resultados, los dispositivos utilizados y los problemas que queden abiertos.

**Criterio de cierre.** Sin errores que bloqueen los flujos principales, sin registros duplicados y con las limitaciones conocidas documentadas.

## Bloque 4 · Integración y publicación

**Pendiente de autorización de publicación.** Este bloque recoge el proceso previsto para cuando se decida lanzar la versión.

- [ ] Revisar los cambios frente a `master`, los commits pendientes y el estado del repositorio. Mantener `work/` fuera de los commits.
- [ ] Revisar si la rama completa requiere migraciones, cambios de configuración o de archivos estáticos. Anotar los pasos aplicables a producción.
- [ ] Integrar la rama en `master`, subir la versión y crear el commit de versión.
- [ ] Hacer push y comprobar que la compilación de GitHub termina correctamente.
- [ ] Tras el despliegue manual en K10, verificar inicio de sesión, Home, búsqueda, registro y deshacer un visto, Calendar y Statistics.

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
