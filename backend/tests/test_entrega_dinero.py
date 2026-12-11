"""Entrega del dinero a Financiero: al marcarla, el vendedor ya no puede vender pero sí ver sus ventas."""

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


def _marcar(client: FlaskClient, vendedor: Any, entrego: bool) -> Any:
    return client.put(f"/api/vendedores/{vendedor}/entrega-dinero", json={"entrego": entrego})


def _crear_financiero(client: FlaskClient, correo: str = "fin@uets.edu.ec") -> str:
    login_as(client, "admin")
    resp = client.post("/api/animadores", json={"nombre": "Fin", "correo": correo, "rol": "financiero"})
    assert resp.status_code == 201, resp.json
    uid: str = resp.json["animador"]["usuario_id"]
    return uid


def test_entrega_bloquea_ventas_y_deja_ver(client: FlaskClient, cols: Collections, seed: Seed) -> None:
    resp = _vender(client, seed.ana, "0100000001", 2)
    assert resp.status_code == 201
    pid = resp.json["participante"]["_id"]

    _crear_financiero(client)
    login_as(client, "fin@uets.edu.ec")
    resp = _marcar(client, seed.ana, True)
    assert resp.status_code == 200 and resp.json["entrego_dinero"] is True
    assert resp.json["entrego_dinero_fecha"]
    assert cols.users.find_one({"_id": seed.ana})["entrego_dinero"] is True

    login_as(client, "ana")
    assert client.get("/api/cola-tablas").json["ventas_cerradas"] is True
    resp = _vender(client, seed.ana, "0100000002")
    assert resp.status_code == 403 and "Financiero" in resp.json["message"]
    resp = client.post(f"/api/participante/{pid}/tablas/1", json={"cantidad": 1, "usuario_id": str(seed.ana)})
    assert resp.status_code == 403
    # Sigue viendo sus participantes y tablas.
    assert client.get(f"/api/participantes/por-usuario/{seed.ana}").status_code == 200
    assert client.get(f"/api/obtenerTablasParticipante/{pid}").status_code == 200
    assert len(cols.participants.find_one({"cedula": "0100000001"})["tablas"]) == 2

    # Al desmarcar vuelve a poder vender.
    login_as(client, "fin@uets.edu.ec")
    assert _marcar(client, seed.ana, False).json["entrego_dinero"] is False
    login_as(client, "ana")
    assert client.get("/api/cola-tablas").json["ventas_cerradas"] is False
    assert _vender(client, seed.ana, "0100000002").status_code == 201


def test_otro_vendedor_sigue_vendiendo(client: FlaskClient, seed: Seed) -> None:
    login_as(client, "admin")
    assert _marcar(client, seed.ana, True).status_code == 200
    login_as(client, "beto")
    assert _vender(client, seed.beto, "0100000003").status_code == 201


def test_permisos_para_marcar(client: FlaskClient, seed: Seed) -> None:
    fin = _crear_financiero(client)
    # Un animador no puede marcar.
    login_as(client, "beto")
    assert _marcar(client, seed.ana, True).status_code == 403
    # Financiero no puede marcar su propia entrega; el admin sí.
    login_as(client, "fin@uets.edu.ec")
    assert _marcar(client, fin, True).status_code == 403
    login_as(client, "admin")
    assert _marcar(client, fin, True).status_code == 200
    # El administrador no se marca; vendedor inexistente o id inválido.
    assert _marcar(client, seed.admin, True).status_code == 403
    assert _marcar(client, "6b1c29f66fc96517273901d5", True).status_code == 404
    assert _marcar(client, "xyz", True).status_code == 400


def test_reporte_y_perfil_muestran_la_entrega(client: FlaskClient, seed: Seed) -> None:
    login_as(client, "admin")
    _marcar(client, seed.ana, True)
    vendedores = {v["id"]: v for v in client.get("/api/reportes").json["reportes"]["ventas_por_vendedor"]}
    assert vendedores[str(seed.ana)]["entrego_dinero"] is True
    assert vendedores[str(seed.ana)]["entrego_dinero_fecha"]
    assert vendedores[str(seed.beto)]["entrego_dinero"] is False

    login_as(client, "ana")
    assert client.get("/api/auth/me").json["usuario"]["ventas_cerradas"] is True
    login_as(client, "admin")
    assert client.get("/api/auth/me").json["usuario"]["ventas_cerradas"] is False
