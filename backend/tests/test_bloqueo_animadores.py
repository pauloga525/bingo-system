"""Bloqueo general de animadores (admin), excepciones y reabrir tras la entrega para cobrar el adicional."""

from __future__ import annotations

from typing import Any

from flask.testing import FlaskClient

from bingo.db import Collections
from tests.conftest import Seed, login_as


def _vender(client: FlaskClient, vendedor: Any, cedula: str, cantidad: int = 1) -> Any:
    return client.post(
        "/api/registrarParticipante",
        json={
            "nombre": "P",
            "cedula": cedula,
            "correo": f"{cedula}@correo.com",
            "tipo": "externo",
            "registrado_por": str(vendedor),
            "cantidad_tablas": cantidad,
        },
    )


def _bloquear(client: FlaskClient, bloqueado: bool) -> Any:
    login_as(client, "admin")
    return client.put("/api/config/ventas", json={"animadores_bloqueados": bloqueado})


def _animador_id(cols: Collections, user_id: Any) -> str:
    return str(cols.animators.find_one({"usuario_id": user_id})["_id"])


def _habilitar(client: FlaskClient, cols: Collections, user_id: Any, habilitado: bool) -> Any:
    login_as(client, "admin")
    return client.put(f"/api/animadores/{_animador_id(cols, user_id)}/ventas", json={"habilitado": habilitado})


def _vendedores(client: FlaskClient, quien: str = "admin") -> dict[str, Any]:
    login_as(client, quien)
    return {v["id"]: v for v in client.get("/api/reportes").json["reportes"]["ventas_por_vendedor"]}


def test_bloqueo_general_y_excepcion(client: FlaskClient, cols: Collections, seed: Seed) -> None:
    resp = _bloquear(client, True)
    assert resp.status_code == 200 and resp.json["animadores_bloqueados"] is True
    assert client.get("/api/config/ventas").json["animadores_bloqueados"] is True

    login_as(client, "ana")
    cola = client.get("/api/cola-tablas").json
    assert cola["ventas_cerradas"] is True and "administrador" in cola["motivo_cierre"]
    resp = _vender(client, seed.ana, "0100000001")
    assert resp.status_code == 403 and "administrador" in resp.json["message"]

    # Otros roles (sin animador) siguen vendiendo.
    login_as(client, "admin")
    resp = client.post("/api/animadores", json={"nombre": "Secre", "correo": "secre@uets.edu.ec", "rol": "secretaria"})
    secre = resp.json["animador"]["usuario_id"]
    login_as(client, "secre@uets.edu.ec")
    assert _vender(client, secre, "0100000002").status_code == 201

    # El admin habilita a ANA como excepción; BETO sigue bloqueado.
    resp = _habilitar(client, cols, seed.ana, True)
    assert resp.status_code == 200 and resp.json["puede_vender"] is True
    login_as(client, "ana")
    assert _vender(client, seed.ana, "0100000003").status_code == 201
    login_as(client, "beto")
    assert _vender(client, seed.beto, "0100000004").status_code == 403

    # Vuelve a bloquear a ANA.
    resp = _habilitar(client, cols, seed.ana, False)
    assert resp.json["puede_vender"] is False and resp.json["bloqueado_admin"] is True
    login_as(client, "ana")
    assert _vender(client, seed.ana, "0100000005").status_code == 403

    # Al quitar el bloqueo general todos venden.
    _bloquear(client, False)
    login_as(client, "beto")
    assert _vender(client, seed.beto, "0100000006").status_code == 201


def test_bloqueo_no_cambia_lo_que_ve_financiero(client: FlaskClient, cols: Collections, seed: Seed) -> None:
    _bloquear(client, True)
    vendedores = _vendedores(client)
    assert vendedores[str(seed.ana)]["entrego_dinero"] is False
    assert cols.users.find_one({"_id": seed.ana}).get("entrego_dinero") is None


def test_activar_bloqueo_borra_excepciones(client: FlaskClient, cols: Collections, seed: Seed) -> None:
    _bloquear(client, True)
    _habilitar(client, cols, seed.ana, True)
    _bloquear(client, False)
    _bloquear(client, True)  # bloqueo nuevo: vuelve a ser para todos
    login_as(client, "ana")
    assert _vender(client, seed.ana, "0100000001").status_code == 403


def test_bloquear_uno_requiere_bloqueo_general(client: FlaskClient, cols: Collections, seed: Seed) -> None:
    resp = _habilitar(client, cols, seed.ana, False)
    assert resp.status_code == 400


def test_reabrir_tras_entrega_para_cobrar_adicional(client: FlaskClient, cols: Collections, seed: Seed) -> None:
    assert _vender(client, seed.ana, "0100000001", 5).status_code == 201  # $10
    login_as(client, "admin")
    resp = client.put(f"/api/vendedores/{seed.ana}/entrega-dinero", json={"entrego": True})
    assert resp.json["monto_entregado"] == 10

    # El admin la habilita de nuevo: Financiero la ve sin entregar, para cobrar el adicional.
    resp = _habilitar(client, cols, seed.ana, True)
    assert resp.json["puede_vender"] is True and resp.json["entrego_dinero"] is False
    login_as(client, "ana")
    assert _vender(client, seed.ana, "0100000002", 2).status_code == 201  # +$5

    ana = _vendedores(client)[str(seed.ana)]
    assert ana["entrego_dinero"] is False
    assert ana["monto_entregado"] == 10 and ana["monto"] == 15 and ana["adicional_pendiente"] == 5

    # Financiero cobra el adicional: ahora queda entregado todo.
    resp = client.put(f"/api/vendedores/{seed.ana}/entrega-dinero", json={"entrego": True})
    assert resp.json["monto_entregado"] == 15
    ana = _vendedores(client)[str(seed.ana)]
    assert ana["entrego_dinero"] is True and ana["adicional_pendiente"] == 0

    # Desmarcar (corrección) vuelve al monto entregado anterior.
    resp = client.put(f"/api/vendedores/{seed.ana}/entrega-dinero", json={"entrego": False})
    assert resp.json["monto_entregado"] == 10 and resp.json["adicional_pendiente"] == 5


def test_vendedores_admin_muestra_estado(client: FlaskClient, cols: Collections, seed: Seed) -> None:
    _bloquear(client, True)
    animadores = {a["usuario_id"]: a for a in client.get("/api/animadores").json["animadores"]}
    ana = animadores[str(seed.ana)]
    assert ana["puede_vender"] is False and ana["bloqueado_admin"] is True and ana["entrego_dinero"] is False


def test_solo_el_admin_controla_el_bloqueo(client: FlaskClient, cols: Collections, seed: Seed) -> None:
    login_as(client, "ana")
    assert client.put("/api/config/ventas", json={"animadores_bloqueados": True}).status_code == 403
    assert (
        client.put(f"/api/animadores/{_animador_id(cols, seed.beto)}/ventas", json={"habilitado": True}).status_code
        == 403
    )
