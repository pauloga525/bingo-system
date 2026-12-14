"""Promociones de compra: el administrador las gestiona; el personal consulta la tarifa vigente."""

from __future__ import annotations

from flask import Blueprint, Response, jsonify

from ..auth import current_identity, require_admin
from ..db import get_db
from ..services.promotions import PromotionService
from ..utils import json_body

bp = Blueprint("promotions", __name__, url_prefix="/api/promociones")


def _svc() -> PromotionService:
    return PromotionService(get_db())


@bp.get("/tarifa")
def tarifa() -> Response:
    """Precio de la tabla suelta y promociones activas (para mostrar el total al vender)."""
    return jsonify({"success": True, **_svc().tarifa_publica()})


@bp.get("")
@require_admin
def listar() -> Response:
    return jsonify({"success": True, **_svc().estado()})


@bp.post("")
@require_admin
def crear() -> tuple[Response, int]:
    """``{"tablas": 5, "precio": 10, "nombre": "...", "activa": true}``."""
    return jsonify({"success": True, **_svc().crear(json_body(), current_identity().user_id)}), 201


@bp.put("/config")
@require_admin
def configurar() -> Response:
    """Switch general ``{"activas": false}`` y/o ``{"precio_unitario": 3}``."""
    return jsonify({"success": True, **_svc().configurar(json_body(), current_identity().user_id)})


@bp.put("/<promo_id>")
@require_admin
def editar(promo_id: str) -> Response:
    """Edita tablas, precio, nombre o el switch ``activa`` de una promoción."""
    return jsonify({"success": True, **_svc().editar(promo_id, json_body(), current_identity().user_id)})


@bp.delete("/<promo_id>")
@require_admin
def eliminar(promo_id: str) -> Response:
    return jsonify({"success": True, **_svc().eliminar(promo_id)})
