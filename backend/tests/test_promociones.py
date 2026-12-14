"""Promociones de compra administradas por el admin: CRUD, switch por promoción y switch general."""

from __future__ import annotations

from typing import Any

from flask.testing import FlaskClient

from bingo.db import Collections
from bingo.domain.pricing import Paquete, Tarifa, calcular_total, cobro_adicional, desglose
from tests.conftest import Seed, login_as


def _vender(client: FlaskClient, vendedor: Any, cedula: str, cantidad: int) -> Any:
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


def _promo(estado: dict[str, Any], tablas: int) -> dict[str, Any]:
    return next(p for p in estado["promociones"] if p["tablas"] == tablas)


def _total(cols: Collections, cedula: str) -> int:
    doc = cols.participants.find_one({"cedula": cedula})
    assert doc is not None
    return int(doc["total_pagar"])


def test_tarifa_inicial_es_la_original(client: FlaskClient, seed: Seed) -> None:
    login_as(client, "admin")
    estado = client.get("/api/promociones").json
    assert estado["activas"] is True and estado["precio_unitario"] == 3
    assert [(p["tablas"], p["precio"], p["activa"]) for p in estado["promociones"]] == [(5, 10, True), (2, 5, True)]
    assert estado["promociones"][0]["nombre"] == "5 por $10"
    # El personal ve la tarifa vigente; el CRUD es solo del administrador.
    login_as(client, "ana")
    assert client.get("/api/promociones/tarifa").json["precio_unitario"] == 3
    assert client.get("/api/promociones").status_code == 403
    assert client.post("/api/promociones", json={"tablas": 3, "precio": 7}).status_code == 403
    assert client.put("/api/promociones/config", json={"activas": False}).status_code == 403


def test_crear_editar_eliminar_y_validaciones(client: FlaskClient, seed: Seed) -> None:
    login_as(client, "admin")
    resp = client.post("/api/promociones", json={"tablas": 10, "precio": 18})
    assert resp.status_code == 201
    diez = _promo(resp.json, 10)
    assert diez["nombre"] == "10 por $18" and diez["activa"] is True

    errores = [
        {"tablas": 10, "precio": 17},  # ya existe una de 10
        {"tablas": 4, "precio": 12},  # 4 sueltas cuestan $12: no es promoción
        {"tablas": 1, "precio": 2},  # mínimo 2 tablas
        {"tablas": "x", "precio": 5},
        {"tablas": True, "precio": 5},
        {"tablas": 3, "precio": 0},
    ]
    for body in errores:
        assert client.post("/api/promociones", json=body).status_code == 400, body

    # Editar precio: el nombre automático lo sigue; uno propio se respeta.
    estado = client.put(f"/api/promociones/{diez['_id']}", json={"precio": 17}).json
    assert _promo(estado, 10)["nombre"] == "10 por $17"
    estado = client.put(f"/api/promociones/{diez['_id']}", json={"nombre": "Combo curso"}).json
    assert _promo(estado, 10)["nombre"] == "Combo curso" and _promo(estado, 10)["precio"] == 17
    cinco = _promo(estado, 5)
    assert client.put(f"/api/promociones/{cinco['_id']}", json={"tablas": 10}).status_code == 400
    # Switch de una promoción.
    estado = client.put(f"/api/promociones/{cinco['_id']}", json={"activa": False}).json
    assert _promo(estado, 5)["activa"] is False

    assert client.delete(f"/api/promociones/{diez['_id']}").status_code == 200
    assert client.delete(f"/api/promociones/{diez['_id']}").status_code == 404
    assert client.put(f"/api/promociones/{diez['_id']}", json={"precio": 9}).status_code == 404
    assert client.put("/api/promociones/no-es-id", json={"precio": 9}).status_code == 400
    assert [p["tablas"] for p in client.get("/api/promociones").json["promociones"]] == [5, 2]


def test_switch_general_y_precio_suelto(client: FlaskClient, seed: Seed, cols: Collections) -> None:
    login_as(client, "admin")
    assert _vender(client, seed.ana, "0101", 5).status_code == 201
    assert _total(cols, "0101") == 10

    estado = client.put("/api/promociones/config", json={"activas": False}).json
    assert estado["activas"] is False
    assert all(p["activa"] for p in estado["promociones"])  # cada switch conserva su estado
    assert client.get("/api/promociones/tarifa").json["paquetes"] == []
    assert _vender(client, seed.ana, "0102", 5).status_code == 201
    assert _total(cols, "0102") == 15  # sin promociones: 5 sueltas
    assert _total(cols, "0101") == 10  # la venta anterior conserva su precio

    # Precio de la suelta: no puede dejar una promoción más cara que las sueltas.
    assert client.put("/api/promociones/config", json={"precio_unitario": 2}).status_code == 400
    assert client.put("/api/promociones/config", json={"precio_unitario": 0}).status_code == 400
    estado = client.put("/api/promociones/config", json={"activas": True, "precio_unitario": 4}).json
    assert estado["activas"] is True and estado["precio_unitario"] == 4
    assert _vender(client, seed.ana, "0103", 1).status_code == 201
    assert _total(cols, "0103") == 4

    # Reporte: cada venta con el desglose con que se hizo.
    promos = client.get("/api/reportes").json["reportes"]["promociones"]
    assert promos["5x10"]["cantidad"] == 1 and promos["1x3"]["cantidad"] == 5 and promos["1x4"]["cantidad"] == 1


def test_agregar_y_quitar_tablas_con_tarifa_cambiada(client: FlaskClient, seed: Seed, cols: Collections) -> None:
    login_as(client, "admin")
    assert _vender(client, seed.ana, "0201", 4).status_code == 201  # 2 pares = $10
    pid = cols.participants.find_one({"cedula": "0201"})["_id"]  # type: ignore[index]
    # Con la promo de 5: la 5.ª tabla completa el paquete y no se cobra nada más.
    body = {"usuario_id": str(seed.ana), "cantidad": 1}
    assert client.post(f"/api/participante/{pid}/tablas/1", json=body).status_code == 200
    assert _total(cols, "0201") == 10

    client.put("/api/promociones/config", json={"activas": False})
    assert client.post(f"/api/participante/{pid}/tablas/1", json=body).status_code == 200
    assert _total(cols, "0201") == 13  # sin promociones solo se cobra la suelta nueva

    # Quitar una tabla nunca sube el total.
    doc = cols.participants.find_one({"_id": pid})
    assert doc is not None
    tabla = doc["tablas"][0]
    resp = client.delete(f"/api/participante/{pid}/tabla/{tabla}/0", json={"usuario_id": str(seed.admin)})
    assert resp.status_code == 200
    assert _total(cols, "0201") <= 13

    # La auditoría compara contra lo cobrado en cada venta, no contra la tarifa actual.
    audit = client.get(f"/api/validar-tablas/{seed.ana}").json
    assert audit["participantes_con_total_desfasado"] == 0


def test_regla_de_precios_con_promociones_propias() -> None:
    tarifa = Tarifa(3, (Paquete(10, 18), Paquete(5, 10)))
    assert desglose(12, tarifa) == {"10x18": 1, "1x3": 2} and calcular_total(12, tarifa) == 24
    assert calcular_total(15, tarifa) == 28  # 10 + 5
    assert desglose(0, tarifa) == {}
    # Siempre la combinación más barata (no la de paquetes más grandes).
    barata = Tarifa(3, (Paquete(4, 6), Paquete(3, 8)))
    assert desglose(6, barata) == {"4x6": 1, "1x3": 2}  # $12 en vez de 2 x (3 por $8) = $16
    assert cobro_adicional(10, 5, 1, Tarifa(3)) == 3  # nunca más que la suelta nueva
    assert cobro_adicional(15, 4, 1, Tarifa(3, (Paquete(5, 10),))) == 0  # nunca negativo
