"""Entrega del dinero de las ventas a Financiero.

Cuando Financiero (o el administrador) marca que un vendedor ya entregó el
dinero, ese vendedor queda con las **ventas cerradas**: puede seguir viendo sus
participantes y tablas, pero no registrar participantes ni agregar tablas.
Se guarda en ``Users``:

- ``entrego_dinero``: ``True`` si ya entregó.
- ``entrego_dinero_fecha``: cuándo se marcó (ISO) o ``None``.
- ``entrego_dinero_por``: quién lo marcó o desmarcó (``ObjectId``).

El administrador nunca queda bloqueado. Un vendedor que no es administrador
no puede marcar ni desmarcar su propia entrega.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..db import Collections, Doc
from ..errors import Forbidden, NotFound
from ..utils import require_object_id, safe_int

VENTAS_CERRADAS = "Ya entregó el dinero de sus ventas a Financiero: no puede registrar participantes ni agregar tablas."


def ventas_cerradas(user: Doc | None) -> bool:
    """``True`` si el vendedor ya entregó el dinero (el administrador nunca queda bloqueado)."""
    if not user or safe_int(user.get("tipo_usuario"), 1) == 0:
        return False
    return bool(user.get("entrego_dinero"))


def ensure_can_sell(user: Doc | None) -> None:
    if ventas_cerradas(user):
        raise Forbidden(VENTAS_CERRADAS)


def marcar_entrega(cols: Collections, vendedor_id: Any, entrego: bool, actor_id: str | None, es_admin: bool) -> Doc:
    """Marca o desmarca la entrega del dinero de ``vendedor_id``. Devuelve el estado guardado."""
    oid = require_object_id(vendedor_id, "ID de vendedor inválido.")
    vendedor = cols.users.find_one({"_id": oid}, {"tipo_usuario": 1})
    if not vendedor:
        raise NotFound("Vendedor no encontrado.")
    if safe_int(vendedor.get("tipo_usuario"), 1) == 0:
        raise Forbidden("El administrador no entrega dinero: no se puede marcar.")
    if not es_admin and str(oid) == str(actor_id):
        raise Forbidden(
            "No puede marcar la entrega de su propio dinero; debe hacerlo otro Financiero o el administrador."
        )
    estado = {
        "entrego_dinero": bool(entrego),
        "entrego_dinero_fecha": datetime.now().isoformat(timespec="seconds") if entrego else None,
        "entrego_dinero_por": require_object_id(actor_id, "Sesión inválida.") if actor_id else None,
    }
    cols.users.update_one({"_id": oid}, {"$set": estado})
    return {"entrego_dinero": estado["entrego_dinero"], "entrego_dinero_fecha": estado["entrego_dinero_fecha"]}
