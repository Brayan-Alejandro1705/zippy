# ============================================================================
# cupones.py - Cupones de ZIPPYGO (dic 2026)
#
# Dos tipos, los dos los paga ZIPPYGO (el negocio no pierde nada):
#   - "domicilio": el cliente no paga el domicilio del pedido. El repartidor
#     gana lo mismo: ZIPPYGO se lo paga (Orden.domicilio_regalo).
#   - "aventon": ZIPPYGO le paga al conductor hasta el tope del cupón
#     (CuponDescuento.valor_descuento). Si cobra más, el pasajero paga la
#     diferencia.
#
# Cada uso queda en CuponUso:
#   reservado -> el pedido o el viaje está en curso (ya cuenta como usado,
#                para que no se pasen del número de cupones)
#   usado     -> se entregó / se terminó: ZIPPYGO le debe `valor` al
#                repartidor o conductor (beneficiario_id) hasta marcarlo pagado
#   anulado   -> se canceló: el cupón vuelve a quedar libre
#
# Los crea el súper admin en Súper admin -> Cupones (routes_cupones.py).
# ============================================================================

import re
from datetime import datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from models import CuponDescuento, CuponUso, Orden, ViajeMoto

TIPOS = {"domicilio": "Domicilio gratis", "aventon": "Aventón gratis"}


def limpiar_codigo(codigo: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (codigo or "").upper())[:20]


def _hoy_colombia():
    return (datetime.utcnow() - timedelta(hours=5)).date()


def _error(texto: str):
    raise HTTPException(status_code=400, detail=texto)


def _ya_pidio(db: Session, usuario_id) -> bool:
    """El cliente ya tiene un pedido (o aventón) que no se canceló."""
    if db.query(Orden.id).filter(Orden.cliente_id == usuario_id,
                                 Orden.estado.notin_(["cancelada", "rechazada"])).first():
        return True
    return db.query(ViajeMoto.id).filter(ViajeMoto.pasajero_id == usuario_id,
                                         ViajeMoto.estado != "cancelado").first() is not None


def buscar(db: Session, codigo: str, tipo: str, usuario, subtotal=None, bloquear: bool = False) -> CuponDescuento:
    """Devuelve el cupón si le sirve a este cliente para este tipo de pedido;
    si no, lanza un 400 con el motivo en palabras sencillas."""
    cod = limpiar_codigo(codigo)
    if not cod:
        _error("Escribe el código del cupón")
    q = db.query(CuponDescuento).filter(CuponDescuento.codigo == cod, CuponDescuento.negocio_id.is_(None))
    if bloquear:
        q = q.with_for_update()
    c = q.first()
    if not c or c.tipo_descuento not in TIPOS:
        _error("Ese cupón no existe. Revisa que esté bien escrito.")
    if c.tipo_descuento != tipo:
        _error("Este cupón es para aventones" if c.tipo_descuento == "aventon" else "Este cupón es para pedidos de las tiendas")
    if c.estado != "activo":
        _error("Este cupón ya no está disponible")
    if c.fecha_fin and c.fecha_fin.date() < _hoy_colombia():
        _error("Este cupón ya venció")
    if c.cantidad_total is not None and (c.cantidad_usada or 0) >= c.cantidad_total:
        _error("Se acabaron los cupones")
    if c.usos_por_usuario:
        mios = db.query(CuponUso).filter(CuponUso.cupon_id == c.id, CuponUso.usuario_id == usuario.id,
                                         CuponUso.estado != "anulado").count()
        if mios >= c.usos_por_usuario:
            _error("Ya usaste este cupón. Es uno por persona.")
    if c.solo_primer_pedido and _ya_pidio(db, usuario.id):
        _error("Este cupón es solo para tu primer pedido")
    minimo = Decimal(str(c.monto_minimo_compra or 0))
    if tipo == "domicilio" and subtotal is not None and minimo > 0 and Decimal(str(subtotal)) < minimo:
        _error(f"El pedido debe ser de mínimo ${int(minimo):,}".replace(",", "."))
    return c


def reservar(db: Session, cupon: CuponDescuento, usuario, orden_id=None, viaje_id=None, valor=None) -> CuponUso:
    cupon.cantidad_usada = (cupon.cantidad_usada or 0) + 1
    uso = CuponUso(cupon_id=cupon.id, usuario_id=usuario.id, orden_id=orden_id, viaje_id=viaje_id,
                   valor=valor, estado="reservado")
    db.add(uso)
    return uso


def _uso_de(db: Session, orden_id=None, viaje_id=None):
    q = db.query(CuponUso).filter(CuponUso.estado != "anulado")
    q = q.filter(CuponUso.orden_id == orden_id) if orden_id else q.filter(CuponUso.viaje_id == viaje_id)
    return q.first()


def anular(db: Session, orden_id=None, viaje_id=None) -> None:
    """El pedido o el viaje se canceló: el cupón vuelve a quedar libre."""
    uso = _uso_de(db, orden_id, viaje_id)
    if not uso or uso.estado == "anulado" or uso.pagado:
        return
    uso.estado = "anulado"
    c = db.query(CuponDescuento).filter(CuponDescuento.id == uso.cupon_id).first()
    if c and (c.cantidad_usada or 0) > 0:
        c.cantidad_usada -= 1


def marcar_usado_orden(db: Session, orden: Orden) -> None:
    """Pedido entregado: ZIPPYGO le debe el domicilio al repartidor."""
    if not orden.cupon_id:
        return
    uso = _uso_de(db, orden_id=orden.id)
    if uso and uso.estado == "reservado":
        uso.estado = "usado"
        uso.beneficiario_id = orden.domiciliario_id
        uso.valor = orden.domicilio_regalo


def paga_zippygo(viaje: ViajeMoto):
    """Cuánto del precio del aventón paga ZIPPYGO (None si no hay cupón)."""
    if not viaje.cupon_id or viaje.cupon_tope is None:
        return None
    if viaje.precio is None:
        return float(viaje.cupon_tope)
    return float(min(Decimal(str(viaje.precio)), Decimal(str(viaje.cupon_tope))))


def marcar_usado_viaje(db: Session, viaje: ViajeMoto) -> None:
    """Aventón terminado: ZIPPYGO le debe su parte al conductor."""
    if not viaje.cupon_id:
        return
    uso = _uso_de(db, viaje_id=viaje.id)
    if uso and uso.estado == "reservado":
        uso.estado = "usado"
        uso.beneficiario_id = viaje.conductor_id
        uso.valor = paga_zippygo(viaje)


def resumen(c: CuponDescuento) -> dict:
    tope = float(c.valor_descuento or 0)
    if c.tipo_descuento == "aventon":
        texto = f"Aventón gratis hasta ${int(tope):,}".replace(",", ".")
    else:
        texto = "Domicilio gratis"
    return {"codigo": c.codigo, "tipo": c.tipo_descuento, "tope": tope if c.tipo_descuento == "aventon" else None,
            "texto": texto}
