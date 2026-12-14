"""Acceso del público externo a sus tablas con cédula + correo de la compra.

El comprador escribe su **cédula y el correo** que dio al comprar. Si existe una
compra con esos dos datos juntos, obtiene una sesión corta de solo lectura. Ya
no se envía un código por correo.

Protección contra quien intenta adivinar: el mensaje de error es el mismo sin
importar cuál dato falló (no revela qué cédulas compraron) y, tras
``MAX_FAILS`` intentos fallidos con una misma cédula o un mismo correo en
``WINDOW_MINUTES`` minutos, se bloquean los intentos hasta que pase ese tiempo.
Los fallos se guardan en ``CodigosAcceso`` y se borran solos (índice TTL).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from ..db import Collections, Doc
from ..errors import ApiError

MAX_FAILS = 10
WINDOW_MINUTES = 15
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
NO_COINCIDE = "La cédula y el correo no coinciden con ninguna compra. Escríbelos tal como los diste al comprar."


def utc_now() -> datetime:
    """Hora UTC sin zona: así la guarda MongoDB y así la compara el índice TTL."""
    return datetime.now(UTC).replace(tzinfo=None)


class TooManyRequests(ApiError):
    def __init__(self, message: str) -> None:
        super().__init__(message, 429)


def clean_credentials(cedula: Any, correo: Any) -> tuple[str, str]:
    cedula_txt = str(cedula or "").strip()
    correo_txt = str(correo or "").strip().lower()
    if not cedula_txt.isdigit() or not 6 <= len(cedula_txt) <= 13:
        raise ApiError("Ingrese un número de cédula válido.")
    if not _EMAIL.match(correo_txt):
        raise ApiError("Ingrese un correo válido.")
    return cedula_txt, correo_txt


class ExternalAccess:
    def __init__(self, cols: Collections) -> None:
        self.cols = cols

    def purchase(self, cedula: str, correo: str) -> Doc | None:
        """Compra con esa cédula y ese correo (los dos deben coincidir)."""
        return self.cols.participants.find_one({"cedula": cedula, "correo": correo})

    def login(self, cedula: Any, correo: Any, now: datetime | None = None) -> Doc:
        """Devuelve la compra si la cédula y el correo coinciden; si no, cuenta el fallo."""
        cedula_txt, correo_txt = clean_credentials(cedula, correo)
        now = now or utc_now()
        fallos = self.cols.codes.count_documents(
            {
                "fallo": True,
                "$or": [{"cedula": cedula_txt}, {"correo": correo_txt}],
                "creado": {"$gte": now - timedelta(minutes=WINDOW_MINUTES)},
            }
        )
        if fallos >= MAX_FAILS:
            raise TooManyRequests(
                f"Demasiados intentos fallidos. Espera {WINDOW_MINUTES} minutos e inténtalo de nuevo."
            )
        participante = self.purchase(cedula_txt, correo_txt)
        if participante is None:
            self.cols.codes.insert_one(
                {
                    "cedula": cedula_txt,
                    "correo": correo_txt,
                    "fallo": True,
                    "creado": now,
                    "expira": now + timedelta(minutes=WINDOW_MINUTES),
                }
            )
            raise ApiError(NO_COINCIDE)
        self.cols.codes.delete_many({"cedula": cedula_txt, "correo": correo_txt, "fallo": True})
        return participante
