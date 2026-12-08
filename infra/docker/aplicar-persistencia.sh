#!/bin/sh
# Aplica a una base Docker que YA existía (volumen con datos) lo que el script de inicio solo hace con el volumen vacío:
# las migraciones nuevas y el login de los servicios de Eventos, Publicidad y Notificaciones. No borra datos.
# Se ejecuta DENTRO del contenedor de la base (así sirve igual en Windows, Linux y macOS):
#   docker compose --env-file .env.docker up -d db
#   docker compose --env-file .env.docker exec -T db sh /infra/aplicar-persistencia.sh
# Las contraseñas salen de las variables del contenedor (las pone compose desde .env.docker); no se imprimen.
set -eu
: "${DB_EVENTOS_PASSWORD:?Falta DB_EVENTOS_PASSWORD en .env.docker (y recrear la base con: docker compose up -d db)}"
: "${DB_PUBLICIDAD_PASSWORD:?Falta DB_PUBLICIDAD_PASSWORD en .env.docker}"
: "${DB_NOTIFICACIONES_PASSWORD:?Falta DB_NOTIFICACIONES_PASSWORD en .env.docker}"
for f in 20261203000100_eventos_persistencia.sql 20261203000200_publicidad_notificaciones.sql 20261207000100_orden_pago.sql 20261208000100_comentarios_y_avisos_admin.sql 20261208000200_eventos_repeticion.sql; do
  echo ">> aplicando $f"
  psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f "/migraciones/$f"
done
psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" <<SQL
alter role svc_eventos login password '${DB_EVENTOS_PASSWORD}';
alter role svc_publicidad login password '${DB_PUBLICIDAD_PASSWORD}';
alter role svc_notificaciones login password '${DB_NOTIFICACIONES_PASSWORD}';
SQL
echo ">> persistencia lista: ahora ejecuta  docker compose --env-file .env.docker up -d --build"
