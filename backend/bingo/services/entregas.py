"""Quién puede vender: entrega del dinero a Financiero y bloqueo general del administrador.

Hay dos controles **independientes**:

1. **Entrega del dinero (Financiero).** Cuando Financiero (o el administrador)
   marca que un vendedor entregó el dinero, sus ventas quedan cerradas: puede
   ver sus participantes y tablas, pero no registrar ni agregar tablas.
   En ``Users``:

   - ``entrego_dinero``: ``True`` si ya entregó.
   - ``entrego_dinero_fecha`` / ``entrego_dinero_por``: cuándo y quién marcó.
   - ``monto_entregado``: dinero ya entregado (``total_vendido`` al marcar).
     Si luego se le habilita para vender de nuevo, Financiero ve la diferencia
     como **adicional pendiente** por cobrar.

2. **Bloqueo general de animadores (solo administrador).** Un interruptor en
   ``Configuracion`` (``_id="ventas"``, ``animadores_bloqueados``) cierra las
   ventas de todos los vendedores con rol animador. El administrador puede
   habilitar a algunos como excepción (``Users.ventas_habilitadas_admin``).
   Este bloqueo **no cambia nada de lo que ve Financiero** (no toca
   ``entrego_dinero``): para Financiero el animador sigue igual.

El administrador nunca queda bloqueado. Un vendedor que no es administrador no
puede marcar ni desmarcar su propia entrega.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..db import Collections, Doc
from ..domain.roles import ANIMADOR_ROL, roles_de
from ..errors import ApiError, Forbidden, NotFound
from ..utils import require_object_id, safe_int

VENTAS_CERRADAS = "Ya entregó el dinero de sus ventas a Financiero: no puede registrar participantes ni agregar tablas."
VENTAS_BLOQUEADAS = (
    "El administrador cerró las ventas de los animadores: no puede registrar participantes ni agregar tablas."
)
_CONFIG_ID = "ventas"


def _es_admin(user: Doc | None) -> bool:
    return bool(user) and safe_int((user or {}).get("tipo_usuario"), 1) == 0


# ------------------------------------------------------------ bloqueo general
def animadores_bloqueados(cols: Collections) -> bool:
    doc = cols.config.find_one({"_id": _CONFIG_ID}) or {}
    return bool(doc.get("animadores_bloqueados"))


def configurar_bloqueo(cols: Collections, bloqueado: bool, actor_id: str | None) -> Doc:
    """Activa o quita el bloqueo general. Al activarlo se borran las excepciones anteriores."""
    cols.config.update_one(
        {"_id": _CONFIG_ID},
        {
            "$set": {
                "animadores_bloqueados": bool(bloqueado),
                "actualizado": datetime.now().isoformat(timespec="seconds"),
                "actualizado_por": actor_id,
            }
        },
        upsert=True,
    )
    if bloqueado:
        cols.users.update_many({"ventas_habilitadas_admin": True}, {"$set": {"ventas_habilitadas_admin": False}})
    return {"animadores_bloqueados": bool(bloqueado)}


def _bloqueado_por_admin(cols: Collections, user: Doc) -> bool:
    return ANIMADOR_ROL in roles_de(user) and not user.get("ventas_habilitadas_admin") and animadores_bloqueados(cols)


# ------------------------------------------------------------ ¿puede vender?
def motivo_cierre(cols: Collections, user: Doc | None) -> str | None:
    """Por qué el vendedor no puede vender, o ``None`` si puede (el admin siempre puede)."""
    if not user or _es_admin(user):
        return None
    if user.get("entrego_dinero"):
        return VENTAS_CERRADAS
    if _bloqueado_por_admin(cols, user):
        return VENTAS_BLOQUEADAS
    return None


def ensure_can_sell(cols: Collections, user: Doc | None) -> None:
    motivo = motivo_cierre(cols, user)
    if motivo:
        raise Forbidden(motivo)


def estado_ventas(cols: Collections, user: Doc | None) -> Doc:
    """Estado para la pantalla Vendedores del administrador."""
    u = user or {}
    entregado = safe_int(u.get("monto_entregado"), 0)
    return {
        "puede_vender": motivo_cierre(cols, user) is None,
        "entrego_dinero": bool(u.get("entrego_dinero")),
        "bloqueado_admin": bool(user) and _bloqueado_por_admin(cols, u),
        "ventas_habilitadas_admin": bool(u.get("ventas_habilitadas_admin")),
        "monto_entregado": entregado,
        "adicional_pendiente": max(safe_int(u.get("total_vendido"), 0) - entregado, 0) if entregado else 0,
    }


# ------------------------------------------------------------ Financiero
def _vendedor(cols: Collections, vendedor_id: Any) -> Doc:
    oid = require_object_id(vendedor_id, "ID de vendedor inválido.")
    vendedor = cols.users.find_one({"_id": oid})
    if not vendedor:
        raise NotFound("Vendedor no encontrado.")
    if _es_admin(vendedor):
        raise Forbidden("El administrador no entrega dinero: no se puede marcar.")
    return vendedor


def marcar_entrega(cols: Collections, vendedor_id: Any, entrego: bool, actor_id: str | None, es_admin: bool) -> Doc:
    """Marca o desmarca la entrega del dinero de ``vendedor_id``. Devuelve el estado guardado.

    Al marcar se guarda lo vendido hasta ese momento como ``monto_entregado``.
    Desmarcar es una corrección: vuelve al monto entregado anterior.
    """
    vendedor = _vendedor(cols, vendedor_id)
    if not es_admin and str(vendedor["_id"]) == str(actor_id):
        raise Forbidden(
            "No puede marcar la entrega de su propio dinero; debe hacerlo otro Financiero o el administrador."
        )
    actor = require_object_id(actor_id, "Sesión inválida.") if actor_id else None
    estado: Doc = {
        "entrego_dinero": bool(entrego),
        "entrego_dinero_fecha": datetime.now().isoformat(timespec="seconds") if entrego else None,
        "entrego_dinero_por": actor,
    }
    if entrego and not vendedor.get("entrego_dinero"):
        estado["monto_entregado_anterior"] = safe_int(vendedor.get("monto_entregado"), 0)
        estado["monto_entregado"] = safe_int(vendedor.get("total_vendido"), 0)
    elif not entrego and vendedor.get("entrego_dinero"):
        estado["monto_entregado"] = safe_int(vendedor.get("monto_entregado_anterior"), 0)
    cols.users.update_one({"_id": vendedor["_id"]}, {"$set": estado})
    return _resumen_entrega({**vendedor, **estado})


def _resumen_entrega(user: Doc) -> Doc:
    entregado = safe_int(user.get("monto_entregado"), 0)
    return {
        "entrego_dinero": bool(user.get("entrego_dinero")),
        "entrego_dinero_fecha": user.get("entrego_dinero_fecha"),
        "monto_entregado": entregado,
        "adicional_pendiente": max(safe_int(user.get("total_vendido"), 0) - entregado, 0) if entregado else 0,
    }


# ------------------------------------------------------------ administrador
def habilitar_vendedor(cols: Collections, user_id: Any, habilitar: bool, actor_id: str | None) -> Doc:
    """El administrador habilita (o vuelve a bloquear) las ventas de un vendedor.

    Habilitar quita lo que le impida vender: lo exceptúa del bloqueo general y,
    si ya había entregado el dinero, reabre su cuenta para que Financiero le
    cobre el **adicional** (se conserva ``monto_entregado``). Volver a bloquear
    solo quita la excepción; requiere que el bloqueo general esté activo.
    """
    vendedor = _vendedor(cols, user_id)
    cambios: Doc
    if habilitar:
        cambios = {"ventas_habilitadas_admin": True, "habilitado_por": actor_id}
        if vendedor.get("entrego_dinero"):
            cambios |= {"entrego_dinero": False, "entrego_dinero_fecha": None, "reabierto_para_adicional": True}
    else:
        if not animadores_bloqueados(cols):
            raise ApiError("Primero active el bloqueo general de animadores.")
        cambios = {"ventas_habilitadas_admin": False}
    cols.users.update_one({"_id": vendedor["_id"]}, {"$set": cambios})
    return estado_ventas(cols, {**vendedor, **cambios})
