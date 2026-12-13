# Yamtrack · Plan pendiente de interfaz y experiencia de uso

Revisión del 13 de diciembre de 2026 · Rama `feature/interface-refresh` · Último cambio funcional revisado `4e37e52c`

Quedan dos bloques funcionales de la propuesta de interfaz. Después vienen la validación y la publicación. El orden recomendado es empezar por los estados vacíos, porque aparecen en móvil y escritorio y afectan a los primeros pasos de un usuario nuevo.

## Bloque 1 · Estados vacíos y búsquedas sin resultados

**Prioridad alta.** Que cada pantalla explique por qué está vacía y ofrezca una acción útil. Ya hay mensajes en varias vistas. Conviene conservar los que funcionan y unificar su presentación.

- [ ] Crear un componente compartido con icono, título breve, explicación opcional y una acción principal. Preparar una variante compacta para tarjetas, tablas y diálogos.
- [ ] En Home, distinguir entre una biblioteca nueva, estar al día y tener todas las tarjetas ocultas. Ofrecer respectivamente explorar contenido, consultar el calendario o recuperar tarjetas desde la personalización.
- [ ] En biblioteca y listas, distinguir una colección vacía de una búsqueda sin coincidencias. Permitir añadir contenido o limpiar filtros sin cambiar la vista de cuadrícula o tabla.
- [ ] En búsqueda, conservar la consulta y ofrecer cambiar de categoría cuando el catálogo no devuelva resultados. Mantener diferenciados los errores del proveedor.
- [ ] En temporadas y YouTube, adaptar el mensaje al estado, año y búsqueda activos. Conservar «Deshacer» cuando desaparezca el último pendiente.
- [ ] En juegos e historial, orientar hacia el registro de la primera sesión o actividad con las acciones existentes.
- [ ] En Calendar y Statistics, ofrecer cambiar de fecha o ampliar el periodo. Evitar repetir el mismo aviso en cada gráfico cuando no haya actividad.
- [ ] Revisar el resultado tras actualizaciones parciales de HTMX, tanto al vaciar una vista como al volver a llenarla.

**Criterio de cierre.** Probar una cuenta nueva, una cuenta al día, tarjetas ocultas, filtros sin coincidencias y un fallo de carga. El mensaje debe corresponder al caso y la acción debe resolverlo sin perder el contexto.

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
