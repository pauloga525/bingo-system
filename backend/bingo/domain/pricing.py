"""Regla única de cobro de tablas.

El cobro depende de una :class:`Tarifa`: el **precio de la tabla suelta** y las
**promociones activas** ("N tablas por $X"). El administrador las gestiona en
``services/promotions.py``; :data:`TARIFA_ORIGINAL` es la regla con que nació el
sistema (5 por $10, 2 por $5, suelta $3) y se usa para las ventas antiguas que
no guardaron su desglose.

Para ``n`` tablas se cobra la **combinación más barata** de promociones y
tablas sueltas (programación dinámica). Con la tarifa original coincide con la
regla de siempre: paquetes de 5, luego pares y una suelta.

El desglose se expresa con claves ``"{tablas}x{precio}"`` (p. ej. ``"5x10"``,
``"1x3"`` para la suelta): así una venta guarda con qué precio se hizo aunque
la promoción cambie o se elimine después.
"""

from __future__ import annotations

from dataclasses import dataclass, field

PACK_5_PRICE = 10
PACK_2_PRICE = 5
SINGLE_PRICE = 3


@dataclass(frozen=True)
class Paquete:
    tablas: int
    precio: int
    nombre: str = ""


@dataclass(frozen=True)
class Tarifa:
    precio_unitario: int = SINGLE_PRICE
    paquetes: tuple[Paquete, ...] = field(default_factory=tuple)


TARIFA_ORIGINAL = Tarifa(SINGLE_PRICE, (Paquete(5, PACK_5_PRICE, "5 por $10"), Paquete(2, PACK_2_PRICE, "2 por $5")))


def clave(tablas: int, precio: int) -> str:
    return f"{tablas}x{precio}"


def leer_clave(key: str) -> tuple[int, int]:
    tablas, _, precio = key.partition("x")
    return int(tablas), int(precio)


def _opciones(tarifa: Tarifa) -> list[Paquete]:
    # Primero los paquetes más grandes: ante un empate de precio se prefieren.
    unidad = Paquete(1, tarifa.precio_unitario)
    return sorted([*(p for p in tarifa.paquetes if p.tablas > 1), unidad], key=lambda p: (-p.tablas, p.precio))


def desglose(num_tablas: int, tarifa: Tarifa = TARIFA_ORIGINAL) -> dict[str, int]:
    """Promociones (y sueltas) que se aplican a ``num_tablas``: ``{"5x10": 1, "1x3": 1}``.

    Solo incluye las claves con cantidad mayor a cero.
    """
    n = max(0, int(num_tablas))
    if n == 0:
        return {}
    opciones = _opciones(tarifa)
    unidad = Paquete(1, tarifa.precio_unitario)
    costo = [0] * (n + 1)
    eleccion = [unidad] * (n + 1)
    for i in range(1, n + 1):
        costo[i] = costo[i - 1] + unidad.precio  # siempre se puede con sueltas
        for p in opciones:
            if p.tablas <= i and costo[i - p.tablas] + p.precio < costo[i]:
                costo[i], eleccion[i] = costo[i - p.tablas] + p.precio, p
    out: dict[str, int] = {}
    i = n
    while i > 0:
        p = eleccion[i]
        key = clave(p.tablas, p.precio)
        out[key] = out.get(key, 0) + 1
        i -= p.tablas
    return out


def total_de(promos: dict[str, int]) -> int:
    return sum(leer_clave(k)[1] * n for k, n in promos.items())


def calcular_total(num_tablas: int, tarifa: Tarifa = TARIFA_ORIGINAL) -> int:
    """Total a pagar por ``num_tablas`` con la tarifa dada (la más barata posible)."""
    return total_de(desglose(num_tablas, tarifa))


def cobro_adicional(pagado: int, tablas_antes: int, nuevas: int, tarifa: Tarifa) -> int:
    """Lo que se cobra al agregar ``nuevas`` tablas a quien ya tenía ``tablas_antes``.

    La promoción cuenta todas sus tablas, pero nunca se cobra más que comprar
    las nuevas por separado ni un valor negativo (p. ej. si la tarifa cambió
    desde su primera compra).
    """
    diferencia = calcular_total(tablas_antes + nuevas, tarifa) - pagado
    return max(0, min(diferencia, calcular_total(nuevas, tarifa)))
