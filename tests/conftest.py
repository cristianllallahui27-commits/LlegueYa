"""Configuración común de pytest: la suite nunca debe llamar a Gemini real."""
import pytest


@pytest.fixture(autouse=True)
def sin_clave_de_gemini(monkeypatch):
    # Valor vacío (no delenv): `crear_app` carga `.env` con load_dotenv(override=False) y no pisa una variable ya definida.
    monkeypatch.setenv('GEMINI_API_KEY', '')
    monkeypatch.setenv('GEMINI_API_KEY_FILE', '')
    # Las pruebas nunca deben subir fotos al bucket real de Supabase.
    monkeypatch.setenv('SUPABASE_SECRET_KEY', '')
