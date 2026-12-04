# ============================================================================
# routes_cupones.py - Cupones de ZIPPYGO (dic 2026)
#
# Cliente: validar un código antes de pedir (el pedido lo vuelve a validar).
# Súper admin: crear, apagar/encender, ver cuántos se han usado y lo que
# ZIPPYGO le debe a cada repartidor o conductor por los cupones.
# La lógica vive en cupones.py.
# ============================================================================

import secrets
from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

import cupones
from config import get_db
from logs_utils import registrar_log
from models import CuponDescuento, CuponUso, Usuario
from routes_auth import get_current_user

router = APIRouter(prefix="/api/v1/cupones", tags=["Cupones"])

LETRAS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _tipo(u: Usuario) -> str:
    return str(getattr(u.tipo_usuario, "value", u.tipo_usuario)).lower()


def _solo_admin(u: Usuario):
    if _tipo(u) != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Solo el súper admin maneja los cupones")


class Validar(BaseModel):
    codigo: str = Field(..., max_length=40)
    tipo: str = "domicilio"
    subtotal: Optional[float] = None


class CuponNuevo(BaseModel):
    codigo: Optional[str] = Field(None, max_length=40)
    tipo: str = "domicilio"                 # domicilio | aventon
    tope: Optional[float] = None            # aventón: hasta cuánto paga ZIPPYGO
    cantidad: Optional[int] = Field(None, ge=1, le=100000)
    vence: Optional[str] = None             # AAAA-MM-DD
    minimo: Optional[float] = Field(None, ge=0)
    uno_por_persona: bool = True
    solo_primer_pedido: bool = False


class CambioCupon(BaseModel):
    activo: bool


def _a_dict(c: CuponDescuento) -> dict:
    return {
        "id": str(c.id),
        **cupones.resumen(c),
        "cantidad": c.cantidad_total,
        "usados": c.cantidad_usada or 0,
        "vence": c.fecha_fin.date().isoformat() if c.fecha_fin else None,
        "minimo": float(c.monto_minimo_compra or 0) or None,
        "uno_por_persona": bool(c.usos_por_usuario),
        "solo_primer_pedido": bool(c.solo_primer_pedido),
        "activo": c.estado == "activo",
        "agotado": c.cantidad_total is not None and (c.cantidad_usada or 0) >= c.cantidad_total,
        "vencido": bool(c.fecha_fin and c.fecha_fin.date() < cupones._hoy_colombia()),
        "fecha_creacion": c.fecha_creacion.isoformat() if c.fecha_creacion else None,
    }


@router.post("/validar", summary="¿Me sirve este cupón?")
async def validar(datos: Validar, current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    if _tipo(current_user) != "cliente":
        raise HTTPException(status_code=403, detail="Los cupones se usan con tu cuenta de cliente")
    tipo = "aventon" if datos.tipo == "aventon" else "domicilio"
    c = cupones.buscar(db, datos.codigo, tipo, current_user, subtotal=datos.subtotal)
    return {"ok": True, **cupones.resumen(c)}


# ── Súper admin ────────────────────────────────────────────────────────────

@router.get("/admin/", summary="Todos los cupones")
async def lista(current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    _solo_admin(current_user)
    filas = db.query(CuponDescuento).filter(CuponDescuento.negocio_id.is_(None),
                                            CuponDescuento.tipo_descuento.in_(list(cupones.TIPOS))) \
        .order_by(CuponDescuento.fecha_creacion.desc()).all()
    return [_a_dict(c) for c in filas]


@router.get("/admin/codigo-nuevo", summary="Inventar un código que no exista")
async def codigo_nuevo(tipo: str = "domicilio", current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    _solo_admin(current_user)
    base = "AVENTON" if tipo == "aventon" else "GRATIS"
    for _ in range(30):
        cod = base + "".join(secrets.choice(LETRAS) for _ in range(3))
        if not db.query(CuponDescuento.id).filter(CuponDescuento.codigo == cod).first():
            return {"codigo": cod}
    raise HTTPException(status_code=500, detail="No se pudo inventar un código. Escribe uno.")


@router.post("/admin/", status_code=201, summary="Crear un cupón")
async def crear(datos: CuponNuevo, current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    _solo_admin(current_user)
    if datos.tipo not in cupones.TIPOS:
        raise HTTPException(status_code=400, detail="Escoge si regala domicilio o aventón")
    cod = cupones.limpiar_codigo(datos.codigo)
    if len(cod) < 3:
        raise HTTPException(status_code=400, detail="El código debe tener mínimo 3 letras o números")
    if db.query(CuponDescuento.id).filter(CuponDescuento.codigo == cod).first():
        raise HTTPException(status_code=400, detail=f"Ya existe un cupón {cod}. Escoge otro código.")
    tope = Decimal(0)
    if datos.tipo == "aventon":
        if not datos.tope or datos.tope < 1000 or datos.tope > 100000:
            raise HTTPException(status_code=400, detail="Escribe hasta cuánto paga ZIPPYGO (entre $1.000 y $100.000)")
        tope = Decimal(str(int(datos.tope)))
    vence = None
    if datos.vence:
        try:
            vence = datetime.strptime(datos.vence[:10], "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="La fecha de vencimiento no es válida")
        if vence.date() < cupones._hoy_colombia():
            raise HTTPException(status_code=400, detail="La fecha de vencimiento ya pasó")
    c = CuponDescuento(
        codigo=cod, tipo_descuento=datos.tipo, valor_descuento=tope,
        descripcion=cupones.TIPOS[datos.tipo],
        monto_minimo_compra=Decimal(str(int(datos.minimo))) if datos.minimo and datos.tipo == "domicilio" else Decimal(0),
        cantidad_total=datos.cantidad, cantidad_usada=0,
        usos_por_usuario=1 if datos.uno_por_persona else None,
        solo_primer_pedido=bool(datos.solo_primer_pedido),
        fecha_fin=vence, estado="activo", creado_por=current_user.id,
    )
    db.add(c)
    db.flush()
    registrar_log(db, usuario_id=current_user.id, accion="Crear cupón", tabla_afectada="cupones_descuentos",
                  registro_id=c.id, detalle=f"{cod}: {cupones.resumen(c)['texto']}")
    db.commit()
    db.refresh(c)
    return _a_dict(c)


@router.put("/admin/{cupon_id}", summary="Apagar o encender un cupón")
async def cambiar(cupon_id: UUID, datos: CambioCupon, current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    _solo_admin(current_user)
    c = db.query(CuponDescuento).filter(CuponDescuento.id == cupon_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Cupón no encontrado")
    c.estado = "activo" if datos.activo else "pausado"
    db.commit()
    return _a_dict(c)


@router.get("/admin/deudas/", summary="Lo que ZIPPYGO le debe a repartidores y conductores por cupones")
async def deudas(current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    _solo_admin(current_user)
    filas = db.query(
        CuponUso.beneficiario_id, func.count(CuponUso.id), func.coalesce(func.sum(CuponUso.valor), 0),
        func.count(CuponUso.orden_id), func.count(CuponUso.viaje_id),
    ).filter(CuponUso.estado == "usado", CuponUso.pagado == False,  # noqa: E712
             CuponUso.beneficiario_id.isnot(None)).group_by(CuponUso.beneficiario_id).all()
    salida = []
    for uid, n, total, domicilios, aventones in filas:
        u = db.query(Usuario).filter(Usuario.id == uid).first()
        partes = []
        if domicilios:
            partes.append(f"{domicilios} domicilio{'s' if domicilios != 1 else ''}")
        if aventones:
            partes.append(f"{aventones} aventón" if aventones == 1 else f"{aventones} aventones")
        salida.append({
            "usuario_id": str(uid),
            "nombre": f"{u.nombre or ''} {u.apellido or ''}".strip() if u else "Usuario",
            "telefono": u.telefono if u else None,
            "rol": "Conductor" if u and _tipo(u) == "conductor" else "Repartidor",
            "detalle": " y ".join(partes),
            "total": float(total or 0),
        })
    salida.sort(key=lambda x: -x["total"])
    pagado_total = db.query(func.coalesce(func.sum(CuponUso.valor), 0)).filter(CuponUso.pagado == True).scalar()  # noqa: E712
    return {"total": sum(x["total"] for x in salida), "pagado": float(pagado_total or 0), "personas": salida}


@router.post("/admin/deudas/{usuario_id}/pagar", summary="Ya le pagamos lo de los cupones")
async def pagar(usuario_id: UUID, current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    _solo_admin(current_user)
    usos = db.query(CuponUso).filter(CuponUso.beneficiario_id == usuario_id, CuponUso.estado == "usado",
                                     CuponUso.pagado == False).all()  # noqa: E712
    if not usos:
        raise HTTPException(status_code=400, detail="No hay nada pendiente por pagarle")
    total = sum(float(u.valor or 0) for u in usos)
    ahora = datetime.utcnow()
    for u in usos:
        u.pagado = True
        u.fecha_pago = ahora
    registrar_log(db, usuario_id=current_user.id, accion="Pago de cupones", tabla_afectada="cupones_usos",
                  registro_id=usuario_id, detalle=f"${int(total):,} por {len(usos)} cupones".replace(",", "."))
    db.commit()
    return {"ok": True, "pagado": total}
