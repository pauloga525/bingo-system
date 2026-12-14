"""Acceso del público externo con la cédula y el correo de su compra."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from flask.testing import FlaskClient
from itsdangerous import URLSafeTimedSerializer

from bingo.db import Collections
from bingo.services.external_access import MAX_FAILS, WINDOW_MINUTES, ExternalAccess, utc_now
from bingo.services.mailer import MemoryMailer

from .conftest import Seed, logout, register

CEDULA, CORREO = "0912345678", "c0912345678@correo.com"  # el helper register usa ese correo


@pytest.fixture
def mailer(client: FlaskClient) -> MemoryMailer:
    m: MemoryMailer = client.application.extensions["mailer"]
    return m


@pytest.fixture
def compra(client: FlaskClient, seed: Seed, mailer: MemoryMailer) -> FlaskClient:
    assert register(client, seed.ana, CEDULA, ["CARD00002", "CARD00001"]).status_code == 201
    mailer.sent.clear()
    logout(client)
    return client


def _ingresar(client: FlaskClient, cedula: str, correo: str) -> Any:
    return client.post("/api/auth/externo/ingresar", json={"cedula": cedula, "correo": correo})


def test_externo_entra_con_cedula_y_correo_y_ve_solo_sus_tablas(compra: FlaskClient, mailer: MemoryMailer) -> None:
    resp = _ingresar(compra, CEDULA, f"  {CORREO.upper()} ")
    assert resp.status_code == 200, resp.json
    assert mailer.sent == []  # ya no se envía ningún código
    assert resp.json["usuario"]["rol"] == "externo" and resp.json["usuario"]["nombres"] == "Juan Pérez"
    compra.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {resp.json['token']}"

    data = compra.get("/api/mis-tablas").json
    assert data["titular"]["cedula"] == CEDULA
    assert [t["serial"] for t in data["tablas"]] == ["CARD00001", "CARD00002"]
    assert compra.get("/api/auth/me").json["usuario"]["tipo_usuario"] == 3
    # Nada más de la API: ni participantes ni tablas de otros.
    for url in ("/api/participantes", "/api/tablas", "/api/participante/cedula/0912345678", "/api/cola-tablas"):
        assert compra.get(url).status_code == 403, url
    # Los endpoints del código por correo ya no existen.
    assert compra.post("/api/auth/externo/codigo", json={"cedula": CEDULA, "correo": CORREO}).status_code in (
        401,
        403,
        404,
    )


def test_datos_que_no_coinciden_dan_el_mismo_error(compra: FlaskClient) -> None:
    mensajes = set()
    for cedula, correo in ((CEDULA, "otro@correo.com"), ("0999999999", CORREO)):
        resp = _ingresar(compra, cedula, correo)
        assert resp.status_code == 400
        mensajes.add(resp.json["message"])
    assert len(mensajes) == 1 and "no coinciden" in mensajes.pop()  # no revela cuál dato falló
    assert _ingresar(compra, "abc", CORREO).status_code == 400
    assert _ingresar(compra, CEDULA, "x").status_code == 400


def test_limite_de_intentos_fallidos(compra: FlaskClient, cols: Collections) -> None:
    acceso = ExternalAccess(cols)
    t0 = utc_now()  # hora real: el índice TTL borra los fallos vencidos
    for i in range(MAX_FAILS):
        with pytest.raises(Exception, match="no coinciden"):
            acceso.login(CEDULA, f"intento{i}@correo.com", now=t0)
    # Bloqueado incluso con los datos correctos, y también por la API.
    with pytest.raises(Exception, match="Demasiados intentos"):
        acceso.login(CEDULA, CORREO, now=t0 + timedelta(minutes=1))
    assert _ingresar(compra, CEDULA, CORREO).status_code == 429
    # Pasada la ventana vuelve a poder entrar y se limpian sus fallos.
    assert acceso.login(CEDULA, CORREO, now=t0 + timedelta(minutes=WINDOW_MINUTES + 1))["cedula"] == CEDULA
    # Muchos fallos con un mismo correo también bloquean (aunque cambie la cédula).
    for i in range(MAX_FAILS):
        with pytest.raises(Exception, match="no coinciden"):
            acceso.login(f"09000000{i:02d}", "adivino@correo.com", now=t0)
    with pytest.raises(Exception, match="Demasiados intentos"):
        acceso.login("0911111111", "adivino@correo.com", now=t0)


def test_sesion_externa_vence_y_se_revoca(compra: FlaskClient, cols: Collections) -> None:
    token = _ingresar(compra, CEDULA, CORREO).json["token"]
    compra.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    assert compra.get("/api/mis-tablas").status_code == 200
    # Token de hace 3 horas (dentro de la sesión del personal, fuera de la del externo).
    viejo = _token_con_edad(compra, {"email": CORREO, "rol": "externo", "cedula": CEDULA}, horas=3)
    compra.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {viejo}"
    assert compra.get("/api/mis-tablas").status_code == 401
    # Si se borra la compra, la sesión deja de servir.
    compra.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    cols.participants.update_one({"cedula": CEDULA}, {"$set": {"correo": "cambiado@correo.com"}})
    assert compra.get("/api/mis-tablas").status_code == 401


def _token_con_edad(client: FlaskClient, data: dict[str, Any], horas: int) -> str:
    import time
    from unittest import mock

    serializer: URLSafeTimedSerializer = client.application.extensions["session_serializer"]
    with mock.patch.object(time, "time", return_value=time.time() - horas * 3600):
        token: str = serializer.dumps(data)
    return token


def test_correo_de_venta_externa_explica_como_entrar(client: FlaskClient, seed: Seed, mailer: MemoryMailer) -> None:
    register(client, seed.ana, "0101", ["CARD00001"])
    assert "Público general" in mailer.sent[-1].text
