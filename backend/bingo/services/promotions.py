"""Administración de las promociones de compra (solo administrador).

- ``Promociones``: una por documento ``{nombre, tablas, precio, activa}``
  ("5 tablas por $10"). No puede haber dos con la misma cantidad de tablas.
- ``Configuracion`` ``_id="promociones"``: ``{activas, precio_unitario}``.
  ``activas=False`` es el **switch general**: apaga todas las promociones sin
  perder cuál estaba encendida; al volver a encenderlo rige el switch de cada una.
  ``precio_unitario`` es el precio de la tabla suelta (siempre se aplica).

La primera vez se crean las promociones originales (5 por $10 y 2 por $5).
Los cambios solo afectan a las ventas nuevas: cada venta guarda su monto y su
desglose (ver ``domain/pricing.py``).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pymongo import ReturnDocument

from ..db import Collections, Doc
from ..domain.pricing import TARIFA_ORIGINAL, Paquete, Tarifa
from ..errors import ApiError, NotFound
from ..utils import require_object_id

CONFIG_ID = "promociones"
MAX_TABLAS = 100
MAX_PRECIO = 1000


def _entero(valor: Any, campo: str, minimo: int, maximo: int) -> int:
    if isinstance(valor, bool):
        raise ApiError(f"{campo} debe ser un número entero.")
    try:
        numero = int(str(valor).strip())
    except (TypeError, ValueError):
        raise ApiError(f"{campo} debe ser un número entero.") from None
    if not minimo <= numero <= maximo:
        raise ApiError(f"{campo} debe estar entre {minimo} y {maximo}.")
    return numero


def nombre_por_defecto(tablas: int, precio: int) -> str:
    return f"{tablas} por ${precio}"


class PromotionService:
    def __init__(self, cols: Collections) -> None:
        self.cols = cols

    # --------------------------------------------------------------- lectura
    def _config(self) -> Doc:
        doc = self.cols.config.find_one({"_id": CONFIG_ID})
        if doc is not None:
            return doc
        # Primera vez: la tarifa original del sistema.
        doc = {"_id": CONFIG_ID, "activas": True, "precio_unitario": TARIFA_ORIGINAL.precio_unitario}
        if (
            self.cols.config.find_one_and_update(
                {"_id": CONFIG_ID}, {"$setOnInsert": doc}, upsert=True, return_document=ReturnDocument.BEFORE
            )
            is None
        ):
            ahora = datetime.now().isoformat()
            self.cols.promotions.insert_many(
                [
                    {"nombre": p.nombre, "tablas": p.tablas, "precio": p.precio, "activa": True, "creado": ahora}
                    for p in TARIFA_ORIGINAL.paquetes
                ]
            )
        return self.cols.config.find_one({"_id": CONFIG_ID}) or doc

    def tarifa(self) -> Tarifa:
        """Tarifa vigente para cobrar: suelta + promociones activas (si el switch general lo permite)."""
        config = self._config()
        paquetes: tuple[Paquete, ...] = ()
        if config.get("activas", True):
            paquetes = tuple(
                Paquete(int(p["tablas"]), int(p["precio"]), str(p.get("nombre") or ""))
                for p in self.cols.promotions.find({"activa": True})
            )
        return Tarifa(int(config.get("precio_unitario") or TARIFA_ORIGINAL.precio_unitario), paquetes)

    def estado(self) -> dict[str, Any]:
        config = self._config()
        promociones = [
            {
                "_id": str(p["_id"]),
                "nombre": p.get("nombre") or nombre_por_defecto(p["tablas"], p["precio"]),
                "tablas": p["tablas"],
                "precio": p["precio"],
                "activa": bool(p.get("activa")),
            }
            for p in self.cols.promotions.find().sort("tablas", -1)
        ]
        return {
            "activas": bool(config.get("activas", True)),
            "precio_unitario": int(config.get("precio_unitario") or TARIFA_ORIGINAL.precio_unitario),
            "promociones": promociones,
        }

    def tarifa_publica(self) -> dict[str, Any]:
        """Lo que el panel necesita para mostrar precios al vender."""
        t = self.tarifa()
        return {
            "precio_unitario": t.precio_unitario,
            "paquetes": [{"tablas": p.tablas, "precio": p.precio, "nombre": p.nombre} for p in t.paquetes],
        }

    # ------------------------------------------------------------- escritura
    def _validar(self, data: dict[str, Any], precio_unitario: int, excluir: Any = None) -> Doc:
        tablas = _entero(data.get("tablas"), "La cantidad de tablas", 2, MAX_TABLAS)
        precio = _entero(data.get("precio"), "El precio", 1, MAX_PRECIO)
        if precio >= tablas * precio_unitario:
            raise ApiError(
                f"No es una promoción: {tablas} tablas sueltas cuestan ${tablas * precio_unitario}. "
                "El precio debe ser menor."
            )
        filtro: dict[str, Any] = {"tablas": tablas}
        if excluir is not None:
            filtro["_id"] = {"$ne": excluir}
        if self.cols.promotions.find_one(filtro):
            raise ApiError(f"Ya existe una promoción de {tablas} tablas. Edítala en lugar de crear otra.")
        nombre = str(data.get("nombre") or "").strip()[:60] or nombre_por_defecto(tablas, precio)
        return {"nombre": nombre, "tablas": tablas, "precio": precio}

    def crear(self, data: dict[str, Any], actor_id: Any) -> dict[str, Any]:
        config = self._config()
        doc = self._validar(data, int(config["precio_unitario"]))
        doc.update(activa=data.get("activa", True) is not False, creado=datetime.now().isoformat(), creado_por=actor_id)
        self.cols.promotions.insert_one(doc)
        return self.estado()

    def editar(self, promo_id: Any, data: dict[str, Any], actor_id: Any) -> dict[str, Any]:
        oid = require_object_id(promo_id, "ID de promoción inválido.")
        actual = self.cols.promotions.find_one({"_id": oid})
        if actual is None:
            raise NotFound("Promoción no encontrada.")
        config = self._config()
        cambios: dict[str, Any] = {"actualizado": datetime.now().isoformat(), "actualizado_por": actor_id}
        if any(k in data for k in ("tablas", "precio", "nombre")):
            base = {"tablas": actual["tablas"], "precio": actual["precio"], "nombre": actual.get("nombre"), **data}
            if "nombre" not in data and ("tablas" in data or "precio" in data):
                base["nombre"] = ""  # el nombre automático sigue al precio
            cambios.update(self._validar(base, int(config["precio_unitario"]), excluir=oid))
        if "activa" in data:
            cambios["activa"] = bool(data["activa"])
        self.cols.promotions.update_one({"_id": oid}, {"$set": cambios})
        return self.estado()

    def eliminar(self, promo_id: Any) -> dict[str, Any]:
        oid = require_object_id(promo_id, "ID de promoción inválido.")
        if self.cols.promotions.delete_one({"_id": oid}).deleted_count == 0:
            raise NotFound("Promoción no encontrada.")
        return self.estado()

    def configurar(self, data: dict[str, Any], actor_id: Any) -> dict[str, Any]:
        """Switch general (``activas``) y precio de la tabla suelta (``precio_unitario``)."""
        self._config()
        cambios: dict[str, Any] = {"actualizado": datetime.now().isoformat(), "actualizado_por": actor_id}
        if "activas" in data:
            cambios["activas"] = bool(data["activas"])
        if "precio_unitario" in data:
            unitario = _entero(data["precio_unitario"], "El precio de la tabla suelta", 1, MAX_PRECIO)
            caras = [
                p.get("nombre") or nombre_por_defecto(p["tablas"], p["precio"])
                for p in self.cols.promotions.find()
                if p["precio"] >= p["tablas"] * unitario
            ]
            if caras:
                raise ApiError(
                    f"Con la tabla suelta a ${unitario} estas promociones dejarían de ser más baratas: "
                    f"{', '.join(caras)}. Edítalas o elimínalas primero."
                )
            cambios["precio_unitario"] = unitario
        self.cols.config.update_one({"_id": CONFIG_ID}, {"$set": cambios})
        return self.estado()
