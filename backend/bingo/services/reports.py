"""Reporte general de ventas y participación.

Las ventas se cuentan por cada venta registrada en el participante
(``Participantes.ventas``): al vendedor que la hizo y con el rol con que la
hizo. Así, si secretaría agrega tablas a un alumno, esas tablas cuentan para
secretaría y no para el curso del alumno. Los conteos por curso, nivel y
paralelo solo incluyen participantes con alguna venta del rol animador.

Ventas por curso (paralelo): cada venta con rol animador cuenta para el curso
del animador que la hizo. Se listan todos los cursos (los de ``Estudiantes`` y
los que tengan animador); los que no tienen ninguna venta quedan como
"pendientes por entregar".
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from ..db import Collections
from ..domain.pricing import calcular_total, desglose, leer_clave
from ..domain.roles import ADMIN_ROL, ANIMADOR_ROL, ETIQUETAS, ROLES, etiquetas, rol_de, roles_de
from ..utils import safe_int, try_object_id
from .animators import AnimatorService, course_key, course_label, course_of
from .participants import sales_of

CursoKey = tuple[str, str, int, str]

_USER_FIELDS = {
    "nombres_completos": 1,
    "usuario": 1,
    "curso": 1,
    "especialidad": 1,
    "nivel": 1,
    "paralelo": 1,
    "tipo_usuario": 1,
    "rol": 1,
    "roles": 1,
    "entrego_dinero": 1,
    "entrego_dinero_fecha": 1,
    "monto_entregado": 1,
}


def _ventas_vacias() -> dict[str, Any]:
    return {"participantes": 0, "tablas": 0, "monto": 0, "promociones": {}}


def _sumar(destino: dict[str, Any], tablas: int, monto: int, promos: dict[str, int], nuevo: bool = True) -> None:
    destino["participantes"] += 1 if nuevo else 0
    destino["tablas"] += tablas
    destino["monto"] += monto
    for k, n in promos.items():
        destino["promociones"][k] = destino["promociones"].get(k, 0) + n


def _contar_ventas(
    p: dict[str, Any],
    usuarios: dict[str, dict[str, Any]],
    por_vendedor: dict[str, dict[str, Any]],
    por_rol: dict[str, dict[str, Any]],
    ventas_por_usuario: Counter[str],
    por_curso: dict[CursoKey, dict[str, Any]] | None = None,
    promociones_total: Counter[str] | None = None,
) -> dict[str, Any] | None:
    """Suma cada venta del participante a su vendedor y al rol con que se hizo.

    Las ventas antiguas toman el rol actual del vendedor. Devuelve el usuario
    animador que le vendió (para los conteos por curso) o ``None`` si ninguno.
    """
    registrador = usuarios.get(str(try_object_id(p.get("registrado_por"))), {})
    vistos_vendedor: set[str] = set()
    vistos_rol: set[str] = set()
    vistos_curso: set[CursoKey] = set()
    u_curso: dict[str, Any] | None = None
    for venta in sales_of(p, str(registrador.get("rol") or ANIMADOR_ROL)):
        n = len(venta.get("tablas") or [])
        monto = safe_int(venta.get("monto"), calcular_total(n))
        # Desglose guardado en la venta; las antiguas se vendieron con la tarifa original.
        guardado = venta.get("promos")
        promos: dict[str, int] = guardado if isinstance(guardado, dict) else desglose(n)
        if promociones_total is not None:
            promociones_total.update(promos)
        uid = str(venta.get("vendedor") or "")
        u = usuarios.get(uid, {})
        rol = str(venta.get("rol") or u.get("rol") or ANIMADOR_ROL)
        if uid in por_vendedor:
            _sumar(por_vendedor[uid], n, monto, promos, uid not in vistos_vendedor)
            vistos_vendedor.add(uid)
        _sumar(por_rol.setdefault(rol, _ventas_vacias()), n, monto, promos, rol not in vistos_rol)
        vistos_rol.add(rol)
        ventas_por_usuario[str(u.get("nombre", "Desconocido"))] += monto
        if rol != ANIMADOR_ROL:
            continue
        if u_curso is None:
            u_curso = u
        key = u.get("curso_key")
        if por_curso is not None and key is not None:
            _sumar(por_curso.setdefault(key, _ventas_vacias()), n, monto, promos, key not in vistos_curso)
            vistos_curso.add(key)
    return u_curso


def _promociones(total: Counter[str]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for k in sorted((k for k, n in total.items() if n), key=lambda k: (-leer_clave(k)[0], leer_clave(k)[1])):
        tablas, precio = leer_clave(k)
        n = total[k]
        out[k] = {
            "tablas": tablas,
            "precio": precio,
            "nombre": "Tabla suelta" if tablas == 1 else f"{tablas} por ${precio}",
            "cantidad": n,
            "tablas_en_promocion": n * tablas,
            "monto": n * precio,
        }
    return out


def _top(counter: Counter[str]) -> str | None:
    return counter.most_common(1)[0][0] if counter else None


def _nombre_curso(key: CursoKey | None) -> str | None:
    if key is None:
        return None
    return course_label({"curso": key[0], "especialidad": key[1], "nivel": key[2], "paralelo": key[3]})


def _cursos_del_animador(cols: Collections) -> dict[str, CursoKey]:
    """Curso (clave) de cada usuario animador, según ``Animadores.usuario_id``."""
    out: dict[str, CursoKey] = {}
    for doc in cols.animators.find({"curso": {"$exists": True}, "usuario_id": {"$ne": None}}):
        course = course_of(doc)
        if course is not None and "animador" in roles_de(doc):
            out[str(doc["usuario_id"])] = course_key(course)
    return out


def _ventas_por_curso(cols: Collections, ventas: dict[CursoKey, dict[str, Any]]) -> list[dict[str, Any]]:
    """Todos los cursos con lo vendido por su animador (0 si no vendió), del que más vende al que menos."""
    cursos = {course_key(c): c for c in AnimatorService(cols, "").courses()}
    for key in ventas:  # cursos con ventas que ya no están en Estudiantes
        cursos.setdefault(key, {"curso": key[0], "especialidad": key[1], "nivel": key[2], "paralelo": key[3]})
    filas = []
    for key, c in cursos.items():
        v = ventas.get(key) or _ventas_vacias()
        filas.append(
            {
                "curso": c["curso"],
                "especialidad": c.get("especialidad") or "",
                "nivel": c.get("nivel"),
                "paralelo": c["paralelo"],
                "nombre": course_label(c),
                "animador": c.get("animador"),
                "estudiantes": c.get("estudiantes", 0),
                **v,
            }
        )
    filas.sort(key=lambda f: (-f["tablas"], -f["monto"], f["nombre"]))
    return filas


def _resumen_cursos(filas: list[dict[str, Any]]) -> dict[str, Any]:
    """Curso que más vendió, el que menos (entre los que vendieron) y los pendientes (0 participantes)."""
    con_ventas = [f for f in filas if f["participantes"] > 0]
    return {
        "curso_mas_vendido": con_ventas[0] if con_ventas else None,
        "curso_menos_vendido": con_ventas[-1] if con_ventas else None,
        "cursos_pendientes": [f for f in filas if f["participantes"] == 0],
    }


class ReportService:
    def __init__(self, cols: Collections) -> None:
        self.cols = cols

    def build(self) -> dict[str, Any]:
        total_tablas = self.cols.tables.count_documents({})
        ganadoras_ids = [t["_id"] for t in self.cols.tables.find({"won": True}, {"_id": 1})]
        total_participantes = self.cols.participants.count_documents({})
        participantes_con_ganadores = (
            self.cols.participants.count_documents({"tablas": {"$in": ganadoras_ids}}) if ganadoras_ids else 0
        )

        participantes = list(
            self.cols.participants.find(
                {},
                {
                    "tablas": 1,
                    "registrado_por": 1,
                    "grupoAdetitss": 1,
                    "grupoAdetiss": 1,
                    "nivelCurso": 1,
                    "curso": 1,
                    "paralelo": 1,
                    "especialidad": 1,
                    "rol_vendedor": 1,
                    "ventas": 1,
                    "total_pagar": 1,
                },
            )
        )
        user_ids = {oid for p in participantes if (oid := try_object_id(p.get("registrado_por")))}
        user_ids |= {v.get("vendedor") for p in participantes for v in p.get("ventas") or [] if v.get("vendedor")}
        usuarios: dict[str, dict[str, Any]] = {}
        curso_animador = _cursos_del_animador(self.cols)
        # Los vendedores de ``Animadores`` (aunque no hayan vendido) más quienes vendieron.
        # Las cuentas antiguas de Users sin vendedor enlazado ni ventas no se listan: si no,
        # salen repetidas (mismo nombre, en $0) junto a la cuenta actual.
        user_ids |= {
            uid
            for a in self.cols.animators.find({"usuario_id": {"$ne": None}}, {"usuario_id": 1})
            if (uid := try_object_id(a.get("usuario_id")))
        }
        for u in self.cols.users.find({"_id": {"$in": list(user_ids)}}, _USER_FIELDS):
            usuarios[str(u["_id"])] = {
                "nombre": u.get("nombres_completos") or u.get("usuario") or "Desconocido",
                "rol": rol_de(u),
                "roles": roles_de(u),
                **{k: u.get(k) for k in ("usuario", "curso", "especialidad", "nivel", "paralelo")},
                "curso_key": curso_animador.get(str(u["_id"])),
                "entrego_dinero": bool(u.get("entrego_dinero")),
                "entrego_dinero_fecha": u.get("entrego_dinero_fecha"),
                "monto_entregado": safe_int(u.get("monto_entregado"), 0),
            }
        por_vendedor: dict[str, dict[str, Any]] = {uid: _ventas_vacias() for uid in usuarios}
        por_rol: dict[str, dict[str, Any]] = {rol: _ventas_vacias() for rol in (*ROLES, ADMIN_ROL)}
        promociones_total: Counter[str] = Counter()
        dinero = 0

        tablas_vendidas = 0
        ventas_por_usuario: Counter[str] = Counter()
        ventas_por_grupo: Counter[str] = Counter()
        por_nivel: Counter[str] = Counter()
        por_curso: Counter[str] = Counter()
        por_paralelo: Counter[str] = Counter()
        por_especialidad: Counter[str] = Counter()
        ventas_curso: dict[CursoKey, dict[str, Any]] = {}

        for p in participantes:
            num_tablas = len(p.get("tablas") or [])
            # Totales del participante: misma regla de cobro que al registrar.
            tablas_vendidas += num_tablas
            # Lo cobrado (con la tarifa de cada venta); los antiguos sin total, con la original.
            pagado = safe_int(p.get("total_pagar"), calcular_total(num_tablas))
            dinero += pagado
            ventas_por_grupo[str(p.get("grupoAdetitss") or p.get("grupoAdetiss") or "Sin grupo")] += pagado

            u_curso = _contar_ventas(
                p, usuarios, por_vendedor, por_rol, ventas_por_usuario, ventas_curso, promociones_total
            )
            if u_curso is None:
                continue  # venta externa de un rol sin curso: no cuenta para cursos
            u = u_curso

            # Las claves se pasan a str: hay datos con nivelCurso numérico y de texto
            # mezclados, y eso hacía fallar el reporte (500) al serializar.
            por_nivel[str(p.get("nivelCurso") or u.get("nivel") or "Sin nivel")] += 1
            por_curso[str(p.get("curso") or u.get("curso") or "Sin curso")] += 1
            por_paralelo[str(p.get("paralelo") or u.get("paralelo") or "Sin paralelo")] += 1
            por_especialidad[str(p.get("especialidad") or u.get("especialidad") or "Sin especialidad")] += 1

        usuario_top = None
        if ventas_por_usuario:
            nombre, total = ventas_por_usuario.most_common(1)[0]
            uid_top = next((k for k, v in usuarios.items() if v["nombre"] == nombre), None)
            usuario_top = {"id": uid_top, "nombre": nombre, "total": total}
        grupo_top = None
        if ventas_por_grupo:
            nombre, total = ventas_por_grupo.most_common(1)[0]
            grupo_top = {"nombre": nombre, "total": total}

        tablas_ganadoras = len(ganadoras_ids)
        vendedores = [
            {
                "id": uid,
                "nombre": usuarios[uid]["nombre"],
                "usuario": usuarios[uid].get("usuario"),
                "rol": usuarios[uid]["rol"],
                "roles": usuarios[uid]["roles"],
                "rol_nombre": etiquetas(usuarios[uid]["roles"]),
                # Curso (paralelo) del vendedor; None si no tiene (se muestra "-").
                "curso": _nombre_curso(usuarios[uid].get("curso_key")),
                # Ya entregó el dinero a Financiero (sus ventas quedan cerradas).
                "entrego_dinero": usuarios[uid]["entrego_dinero"],
                "entrego_dinero_fecha": usuarios[uid]["entrego_dinero_fecha"],
                # Ya entregado antes; si se le habilitó de nuevo, Financiero cobra la diferencia.
                "monto_entregado": usuarios[uid]["monto_entregado"],
                "adicional_pendiente": (
                    max(ventas["monto"] - usuarios[uid]["monto_entregado"], 0)
                    if usuarios[uid]["monto_entregado"] and not usuarios[uid]["entrego_dinero"]
                    else 0
                ),
                **ventas,
            }
            for uid, ventas in por_vendedor.items()
        ]
        vendedores.sort(key=lambda v: (-v["tablas"], v["nombre"]))
        roles = [
            {
                "rol": rol,
                "nombre": ETIQUETAS.get(rol, rol),
                "vendedores": sum(1 for u in usuarios.values() if rol in u["roles"]),
                **ventas,
            }
            for rol, ventas in por_rol.items()
        ]
        cursos = _ventas_por_curso(self.cols, ventas_curso)
        return {
            "ventas_por_curso": cursos,
            **_resumen_cursos(cursos),
            # Ventas reales (dinero con las promociones aplicadas).
            "tablas_vendidas": tablas_vendidas,
            "dinero_recaudado": dinero,
            # Clave "{tablas}x{precio}" (p. ej. "5x10"; "1x3" = tabla suelta). JSON no conserva el orden.
            "promociones": _promociones(promociones_total),
            "ventas_por_rol": roles,
            "ventas_por_vendedor": vendedores,
            "total_tablas": total_tablas,
            "tablas_ganadoras": tablas_ganadoras,
            "total_participantes": total_participantes,
            "participantes_con_ganadores": participantes_con_ganadores,
            "tasa_ganadores": round(tablas_ganadoras / total_tablas * 100, 2) if total_tablas else 0,
            # Nombre histórico: es la cantidad de TABLAS vendidas, no dinero.
            "total_vendido": tablas_vendidas,
            "ventas_por_usuario": dict(ventas_por_usuario),
            "usuario_top": usuario_top,
            "ventas_por_grupo": dict(ventas_por_grupo),
            "grupo_top": grupo_top,
            "conteo_por_nivel": dict(por_nivel),
            "conteo_por_curso": dict(por_curso),
            "conteo_por_paralelo": dict(por_paralelo),
            "conteo_por_especialidad": dict(por_especialidad),
            "top_nivel": _top(por_nivel),
            "top_curso": _top(por_curso),
            "top_paralelo": _top(por_paralelo),
            "top_especialidad": _top(por_especialidad),
        }
