# Música de Spotify en Yamtrack

El objetivo es consultar el tiempo de escucha y los favoritos en Statistics y Wrapped. Mantener la Home, el Current Streak y los totales audiovisuales actuales. Sin dependencia de Last.fm.

## 1. Importar el historial ampliado de Spotify (B, implementado)

En Settings → Import → One Time Import → Spotify, seleccionar los JSON de audio del ZIP descomprimido. Mantener la pestaña abierta hasta que todos terminen y pulsar Refresh totals. La importación es incremental en cualquier modo y funciona sin OAuth. Los resultados también aparecen en Import History.

El navegador lee cada archivo por separado y envía solo los campos necesarios en bloques de hasta 10 000 filas. Cada petición admite hasta 18 MiB de JSON. Redis conserva temporalmente el lote filtrado hasta que Celery lo procesa o transcurre una hora. Se pueden volver a seleccionar los archivos tras una interrupción.

- Solicitar el [historial de streaming ampliado](https://www.spotify.com/account/privacy/) y usar una muestra local para validar el formato. No subir datos personales al repositorio.
- Añadir a Settings → Import la selección de varios JSON. Procesarlos por lotes con Celery, mostrar fechas cubiertas, registros añadidos, duplicados y errores. Revisar el límite de 20 MB por petición de Nginx y enviar los ficheros por separado.
- Guardar por usuario cada escucha musical con fecha de fin UTC, URI de pista si existe, título, artista, álbum, milisegundos reproducidos y salto si consta. Excluir podcasts y audiolibros. Descartar IP, datos de dispositivo y archivos temporales.
- Indexar por usuario y fecha. Evitar duplicados al reimportar mediante una huella de usuario, pista, fecha de fin y tiempo escuchado. Conservar repeticiones legítimas.
- Sumar los milisegundos reales antes de redondear. Agrupar por fecha local de Yamtrack. Propuesta inicial para los rankings por reproducciones: contar escuchas de al menos 30 segundos y mantener todos los segundos en el tiempo total.

## 2. Home, Statistics y Timeline (implementado)

- Home muestra hasta 12 canciones recientes de la caché de la API con portada y enlace.
- Statistics → Music usa el filtro de fechas y el historial importado. Muestra tiempo escuchado, reproducciones de 30 segundos o más, canciones únicas, artistas, álbumes y fecha de la última escucha importada.
- La evolución diaria o mensual se complementa con la distribución por hora y día de la semana. El top 5 de canciones, artistas y álbumes se ordena por tiempo o reproducciones.
- Media Timeline → Music by day carga los días y sus escuchas bajo demanda.

## 3. Wrapped (implementado)

- El bloque opcional `music` en `AnnualWrapped` incluye tiempo, favoritos por duración y hábitos hasta el 28 de diciembre a las 00:00, hora local.
- Para un resumen existente, usar Settings → Import → Spotify → Preview Wrapped y confirmar el capítulo musical. Se conserva el resto del resumen.

## 4. Conexión directa con Spotify (A)

Implementada en Settings → Integrations → Spotify. OAuth solicita únicamente `user-read-recently-played`. Auto-refresh admite modo manual e intervalos de 15, 30, 60, 180 o 360 minutos. El valor inicial es una hora. Celery Beat revisa cada minuto qué cuentas toca actualizar. Recently played muestra hasta 50 pistas en caché temporal durante un máximo de ocho horas. Cada actualización sustituye la lista y elimina repeticiones de la misma pista con la misma marca temporal. Los totales proceden exclusivamente de la importación. Disconnect elimina la conexión local. Si cambia el secreto de la aplicación, hay que volver a conectar.

### Configuración local

1. Crear una aplicación Web API en el [panel de Spotify](https://developer.spotify.com/dashboard) y registrar exactamente `http://127.0.0.1:8337/spotify/callback/`.
2. Añadir a `.env.dev` las tres variables siguientes, sustituyendo los valores de ejemplo.

```dotenv
SPOTIFY_CLIENT_ID=tu_client_id
SPOTIFY_CLIENT_SECRET=tu_client_secret
SPOTIFY_REDIRECT_URI=http://127.0.0.1:8337/spotify/callback/
```

3. Ejecutar `docker compose -f docker-compose.dev.yml up -d --force-recreate --no-deps yamtrack`. Aplicar la migración `integrations.0005_spotifyconnection` si no se ejecuta al arrancar.
4. Iniciar sesión desde [127.0.0.1](http://127.0.0.1:8337/settings/integrations) para conservar la cookie durante la autorización. Spotify no admite `localhost` como [dirección de retorno](https://developer.spotify.com/documentation/web-api/concepts/redirect_uri).

En K10, registrar la URL pública HTTPS con la misma ruta y configurar las variables en el servidor. El secreto también puede montarse mediante `SPOTIFY_CLIENT_SECRET_FILE`. Si se usa un proxy, conservar el host público y enviar `X-Forwarded-Proto: https`.

### Pendiente para A + B

La [política de Spotify para proyectos personales](https://developer.spotify.com/personal/documentation/policy), sección III.13 de la versión con vigencia desde el 7 de enero de 2027, restringe el cálculo de métricas de escucha con datos de la plataforma. No se ha identificado una excepción personal. Mantener las estadísticas basadas en la exportación y dejar la automatización para métricas pendiente de confirmar permiso.

- Si se autoriza el uso, conectar mediante OAuth con `user-read-recently-played`. Consultar [Recently Played](https://developer.spotify.com/documentation/web-api/reference/get-recently-played) con Celery Beat cada 15 minutos, paginación, solapamiento y control de duplicados. Hay un máximo de 50 pistas por petición y no se garantiza recuperar todo el historial.
- Tratar los registros de la API como provisionales. La duración de la pista no equivale al tiempo escuchado. Al importar otra exportación, conciliar por pista y marcas temporales, priorizar el historial oficial y comprobar que no se duplica ninguna escucha.

## 5. Validación y despliegue en K10

- Probar importaciones repetidas y solapadas, saltos, canciones repetidas, cambios de día y año, usuarios aislados y Wrapped previos. Contrastar totales con una muestra conocida y medir rendimiento con varios años.
- Desplegar la imagen para Django y Celery, aplicar la migración `integrations.0006_spotifylisten` y comprobar que ambos usan la misma caché Redis. La importación no requiere credenciales de Spotify, volúmenes compartidos ni contenedores adicionales.

[Campos del historial ampliado según Spotify](https://support.spotify.com/us/article/understanding-my-data/)
