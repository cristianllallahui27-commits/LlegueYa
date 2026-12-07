-- La foto de perfil subida vive en el propio backend: el avatar del autor puede ser una URL https
-- (foto de Google) o la URL estable de LlegueYa /api/v1/perfil/<uuid>/foto?v=<clave>.<jpg|png|webp>.
-- Idempotente: se puede aplicar más de una vez.
alter table comunidad.autor drop constraint if exists autor_avatar_url_check;
alter table comunidad.autor add constraint autor_avatar_url_check check (
  avatar_url is null
  or avatar_url like 'https://%'
  or avatar_url ~ '^/api/v1/perfil/[0-9a-f-]{36}/foto\?v=[0-9a-f]{32}\.(jpg|png|webp)$'
);
