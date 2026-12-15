"""Reportes por curso: ventas de cada paralelo, el que más y el que menos vendió, cursos pendientes
y el curso de cada vendedor."""

from __future__ import annotations

from typing import Any

from flask.testing import FlaskClient

from bingo.db import Collections
from tests.conftest import Seed, login_as


def _alumnos(cols: Collections, paralelo: str, n: int) -> None:
    cols.students.insert_many(
        [
            {
                "Num documento": f"09{paralelo}{i:07d}",
                "Nombre": f"ALUMNO {i}",
                "Primer Apellido": "PRUEBA",
                "Curso": "BACHILLERATO",
                "Especialidad": "Ciencias",
                "Nivel": 1,
                "Paralelo": paralelo,
            }
            for i in range(n)
        ]
    )


def _vender(client: FlaskClient, quien: str, vendedor: Any, cedula: str, cantidad: int, **extra: Any) -> None:
    login_as(client, quien)
    resp = client.post(
        "/api/registrarParticipante",
        json={
            "nombre": "P",
            "cedula": cedula,
            "correo": f"{cedula}@correo.com",
            "tipo": "externo",
            "registrado_por": str(vendedor),
            "cantidad_tablas": cantidad,
            **extra,
        },
    )
    assert resp.status_code == 201, resp.json


def _reporte(client: FlaskClient) -> dict[str, Any]:
    login_as(client, "admin")
    resp = client.get("/api/reportes")
    assert resp.status_code == 200, resp.json
    rep: dict[str, Any] = resp.json["reportes"]
    return rep


def test_ventas_por_curso_mas_menos_y_pendientes(client: FlaskClient, cols: Collections, seed: Seed) -> None:
    for paralelo in ("A", "B", "C"):
        _alumnos(cols, paralelo, 3)
    _vender(client, "ana", seed.ana, "0100000001", 7)  # 1° A: 7 tablas ($15)
    _vender(client, "ana", seed.ana, "0100000002", 1)  # 1° A: +1 tabla ($3), otro participante
    _vender(client, "beto", seed.beto, "0100000003", 2)  # 1° B: 2 tablas ($5)

    rep = _reporte(client)
    cursos = {c["nombre"]: c for c in rep["ventas_por_curso"]}
    a, b, c = (cursos[f"BACHILLERATO · Ciencias · 1° · {x}"] for x in "ABC")
    assert (a["participantes"], a["tablas"], a["monto"]) == (2, 8, 18)
    assert a["animador"] == "Nombre ANA" and a["estudiantes"] == 3 and a["paralelo"] == "A"
    assert (b["participantes"], b["tablas"], b["monto"]) == (1, 2, 5)
    assert (c["participantes"], c["tablas"], c["animador"]) == (0, 0, None)
    # Orden: del que más vendió al que menos.
    assert [x["paralelo"] for x in rep["ventas_por_curso"]] == ["A", "B", "C"]
    assert rep["curso_mas_vendido"]["paralelo"] == "A"
    assert rep["curso_menos_vendido"]["paralelo"] == "B"  # el menor entre los que vendieron
    assert [x["paralelo"] for x in rep["cursos_pendientes"]] == ["C"]


def test_ventas_de_roles_sin_curso_no_cuentan_para_el_curso(client: FlaskClient, cols: Collections, seed: Seed) -> None:
    _alumnos(cols, "A", 1)
    login_as(client, "admin")
    resp = client.post("/api/animadores", json={"nombre": "Secre", "correo": "secre@uets.edu.ec", "rol": "secretaria"})
    assert resp.status_code == 201, resp.json
    secre_id = resp.json["animador"]["usuario_id"]
    _vender(client, "secre@uets.edu.ec", secre_id, "0100000009", 5)

    rep = _reporte(client)
    a = next(c for c in rep["ventas_por_curso"] if c["paralelo"] == "A")
    assert a["tablas"] == 0
    assert rep["curso_mas_vendido"] is None and rep["curso_menos_vendido"] is None
    assert {c["paralelo"] for c in rep["cursos_pendientes"]} == {"A", "B"}  # B: curso de BETO, sin alumnos


def test_columna_curso_del_vendedor(client: FlaskClient, seed: Seed) -> None:
    login_as(client, "admin")
    resp = client.post("/api/animadores", json={"nombre": "Fin", "correo": "fin@uets.edu.ec", "rol": "financiero"})
    assert resp.status_code == 201, resp.json
    fin_id = resp.json["animador"]["usuario_id"]

    vendedores = {v["id"]: v for v in _reporte(client)["ventas_por_vendedor"]}
    assert vendedores[str(seed.ana)]["curso"] == "BACHILLERATO · Ciencias · 1° · A"
    assert vendedores[str(seed.beto)]["curso"] == "BACHILLERATO · Ciencias · 1° · B"
    assert vendedores[fin_id]["curso"] is None  # sin curso: el panel muestra "-"


def test_cuenta_antigua_sin_vendedor_no_sale_repetida(client: FlaskClient, cols: Collections, seed: Seed) -> None:
    # Cuenta de una temporada anterior: mismo nombre que ANA, sin animador enlazado ni ventas.
    antigua = cols.users.insert_one(
        {"usuario": "ANA_VIEJA", "nombres_completos": "Nombre ANA", "tipo_usuario": 1, "paralelo": "C"}
    ).inserted_id
    vendedores = {v["id"] for v in _reporte(client)["ventas_por_vendedor"]}
    assert str(antigua) not in vendedores
    assert {str(seed.ana), str(seed.beto)} <= vendedores

    # Si la cuenta antigua tiene ventas, sí se lista (no se pierde dinero del reporte).
    cols.participants.insert_one(
        {"nombre": "X", "cedula": "0100000099", "tablas": [], "registrado_por": antigua, "total_pagar": 3}
    )
    assert str(antigua) in {v["id"] for v in _reporte(client)["ventas_por_vendedor"]}
