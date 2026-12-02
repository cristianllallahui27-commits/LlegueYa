-- LlegueYa · Bucket privado de fotos (Supabase Storage).
-- Solo el backend accede, con la clave secreta (sb_secret_). No se crean políticas para
-- anon ni authenticated: las fotos se sirven desde el backend, nunca directo desde supabase.co.
-- El nombre fijo 'llegueya-fotos' debe coincidir con SUPABASE_STORAGE_BUCKET.
-- Idempotente (reaplicarla deja el bucket privado y con estos límites). En un PostgreSQL sin esquema storage (Docker local) no hace nada.
do $$
begin
  if to_regclass('storage.buckets') is not null then
    insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
    values ('llegueya-fotos', 'llegueya-fotos', false, 5242880, array['image/jpeg', 'image/png', 'image/webp'])
    on conflict (id) do update set public = false, file_size_limit = excluded.file_size_limit,
                                   allowed_mime_types = excluded.allowed_mime_types;
  end if;
end
$$;
