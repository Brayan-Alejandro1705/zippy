# ============================================================================
# routes/ordenes.py - Rutas de Órdenes
# ============================================================================

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session, selectinload, joinedload
from sqlalchemy import and_, or_, func
from pydantic import BaseModel
from typing import Optional
from typing import List
from uuid import UUID
from datetime import datetime, timedelta
from decimal import Decimal
import secrets

from config import get_db, settings
import calculos
from models import (
    Orden, ItemOrden, Producto, Negocio, Usuario, EstadoUsuario,
    Transaccion, SeguimientoOrden, Carrito, ItemCarrito, MensajeOrden
)
from schemas import OrdenCreate, OrdenUpdate, OrdenResponse, ConfirmarRecogidaRequest
from routes_auth import get_current_user
from push import notificar_usuario, notificar_usuarios
import llamadas
from restricciones import es_alcohol, es_tabaco, MENSAJE_EDAD, MENSAJE_TABACO
import pago_qr
from routes_adicionales import precio_de_adicionales
import opciones_producto
from routes_viajes import tiene_aventon_en_curso
from routes_invitaciones import aplicar_domicilio_gratis, devolver_domicilio_gratis, premiar_si_toca
import cupones

router = APIRouter(prefix="/api/v1/ordenes", tags=["Órdenes"])

# ============================================================================
# FUNCIONES AUXILIARES
# ============================================================================

def calcular_total_orden(items_data: List[dict], db: Session, lat=None, lng=None) -> tuple:
    """
    Calcula subtotal, impuesto, domicilio y total de una orden.

    Retorna: (subtotal, impuesto, costo_domicilio, total, cotizacion)

    Oct 2026: si el super admin activo las zonas, el domicilio depende de que
    tan lejos del centro queda el punto que marco el cliente (lat, lng).

    El domicilio se suma AQUI y no se recibe del frontend: un precio que
    llega desde el navegador lo puede modificar cualquiera con las
    herramientas de desarrollador.
    """
    subtotal = Decimal(0)
    
    for item in items_data:
        producto = db.query(Producto).filter(
            Producto.id == item['producto_id']
        ).first()
        
        if not producto:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Producto {item['producto_id']} no encontrado"
            )
        
        if producto.stock < item['cantidad']:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Stock insuficiente de {producto.nombre}"
            )
        
        # Nov 2026: los adicionales que marcó el cliente, con el precio de la base
        _, extra = precio_de_adicionales(db, producto, item.get('adicionales'))
        # Nov 2026: tamaño y con/sin licor (Granizados)
        base, _, _ = opciones_producto.aplicar(producto, item.get('opciones'))
        subtotal += (base + extra) * item['cantidad']
    
    impuesto = subtotal * (Decimal(settings.IMPUESTO_IVA) / 100)

    cotizacion = calculos.cotizar_domicilio(db, lat, lng)
    if cotizacion["sin_punto"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Marca tu dirección en el mapa para calcular el domicilio. Agrégala de nuevo y pon el punto de tu casa.",
        )
    if cotizacion["fuera"]:
        km = f"{cotizacion['km']:g}".replace(".", ",")
        maximo = f"{cotizacion['max_km']:g}".replace(".", ",")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Por ahora no llegamos hasta allá: esa dirección está a {km} km del centro y entregamos hasta {maximo} km.",
        )
    costo_domicilio = cotizacion["costo"]
    total = subtotal + impuesto + costo_domicilio

    return subtotal, impuesto, costo_domicilio, total, cotizacion

# ============================================================================
# ENDPOINTS: CRUD DE ÓRDENES
# ============================================================================

@router.post(
    "/",
    response_model=OrdenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Crear nueva orden",
    description="Crea una nueva orden de compra"
)
async def crear_orden(
    orden: OrdenCreate,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Crea una nueva orden
    
    Solo clientes pueden crear órdenes
    
    - **negocio_id**: ID del negocio
    - **items**: Lista de productos con cantidad
    - **metodo_pago**: efectivo, tarjeta, transferencia, billetera
    - **direccion_entrega**: Dirección completa
    """
    
    # Verificar que el usuario es cliente
    if current_user.tipo_usuario != "cliente":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo clientes pueden crear órdenes"
        )
    
    # Verificar que el negocio existe
    negocio = db.query(Negocio).filter(Negocio.id == orden.negocio_id).first()
    
    if not negocio:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Negocio no encontrado"
        )

    # Una tienda eliminada o suspendida no recibe pedidos, aunque el cliente
    # todavia tenga un producto suyo en el carrito desde antes.
    vendedor = db.query(Usuario).filter(Usuario.id == negocio.vendedor_id).first()
    if negocio.estado != "activo" or not vendedor or vendedor.estado != EstadoUsuario.ACTIVO:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{negocio.nombre_negocio} ya no esta recibiendo pedidos. Quita sus productos del carrito para continuar."
        )

    # No dejar crear ordenes si la tienda esta fuera de su horario configurado
    if not negocio.esta_abierto():
        detalle = f"{negocio.nombre_negocio} esta cerrado en este momento."
        aviso = negocio.cerrado_aviso
        apertura = negocio.proxima_apertura_texto()
        if aviso:
            detalle = f"{negocio.nombre_negocio}: {aviso}."
        elif apertura:
            detalle += f" {apertura}."
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=detalle
        )

    # Cuenta suspendida por reportes de repartidores: no puede pedir
    if str(getattr(current_user.estado, "value", current_user.estado)) != "activo":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tu cuenta está suspendida. Escríbenos por WhatsApp a soporte si crees que es un error."
        )

    # Primer pedido: pasa por validacion de soporte. Un cliente es confiable si
    # ya le entregaron un pedido, si soporte ya le valido uno, o si tiene un
    # pedido en curso de antes de que existiera la validacion.
    cliente_confiable = db.query(Orden.id).filter(
        Orden.cliente_id == current_user.id,
        or_(
            Orden.estado == "entregada",
            Orden.fecha_validacion.isnot(None),
            and_(Orden.requiere_validacion == False,  # noqa: E712
                 Orden.estado.in_(["confirmada", "en_preparacion", "lista_para_retirar", "en_domicilio"])),
        ),
    ).first() is not None

    # Alcohol: exigir confirmacion de mayoria de edad. Tabaco: nunca.
    productos_pedido = db.query(Producto).filter(
        Producto.id.in_([item.producto_id for item in orden.items])
    ).all()
    if any(es_tabaco(p.nombre, p.categoria) for p in productos_pedido):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=MENSAJE_TABACO)
    # Nov 2026: en Granizados el licor depende de lo que escoja el cliente
    por_id = {p.id: p for p in productos_pedido}
    def _lleva_alcohol(it):
        p = por_id.get(it.producto_id)
        if not p:
            return False
        _, _, licor = opciones_producto.aplicar(p, it.opciones)
        return licor if licor is not None else es_alcohol(p, negocio)
    if any(_lleva_alcohol(it) for it in orden.items) and not orden.confirma_mayor_edad:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=MENSAJE_EDAD)

    # Nov 2026: el cliente paga en efectivo o con transferencia por QR (si
    # el súper admin la tiene encendida). Tarjeta no hay mientras no exista pasarela.
    metodo = (orden.metodo_pago or "").strip().lower()
    if metodo not in ("efectivo", "transferencia"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Escoge pagar en efectivo o con transferencia")
    if metodo == "transferencia" and not pago_qr.disponible(db):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="El pago con transferencia no está disponible en este momento. Escoge efectivo.")
    orden.metodo_pago = metodo

    # Calcular totales
    items_list = [{"producto_id": item.producto_id, "cantidad": item.cantidad, "adicionales": item.adicionales,
                   "opciones": item.opciones}
                  for item in orden.items]
    subtotal, impuesto, costo_domicilio, total, cotizacion = calcular_total_orden(
        items_list, db, orden.latitud_entrega, orden.longitud_entrega
    )

    # Nov 2026: domicilio gratis ganado con "Invita a un amigo". El cliente
    # no paga el domicilio; ZIPPYGO se lo paga al repartidor (domicilio_regalo).
    domicilio_regalo = None
    if orden.usar_domicilio_gratis and aplicar_domicilio_gratis(db, current_user, costo_domicilio):
        domicilio_regalo = costo_domicilio
        total = total - costo_domicilio
        costo_domicilio = Decimal(0)

    # Dic 2026: cupón de domicilio gratis. Lo paga ZIPPYGO: el repartidor
    # gana igual (domicilio_regalo) y el negocio no pierde nada.
    cupon = None
    if orden.cupon and (orden.cupon or "").strip():
        if domicilio_regalo is not None:
            raise HTTPException(status_code=400, detail="Este pedido ya tiene domicilio gratis. Quita el cupón.")
        if not costo_domicilio or Decimal(str(costo_domicilio)) <= 0:
            raise HTTPException(status_code=400, detail="Este pedido no tiene domicilio que descontar")
        cupon = cupones.buscar(db, orden.cupon, "domicilio", current_user, subtotal=subtotal, bloquear=True)
        domicilio_regalo = costo_domicilio
        total = total - costo_domicilio
        costo_domicilio = Decimal(0)
    
    # Crear orden
    nueva_orden = Orden(
        cliente_id=current_user.id,
        negocio_id=orden.negocio_id,
        estado="pendiente",
        requiere_validacion=not cliente_confiable,
        subtotal=subtotal,
        impuesto=impuesto,
        costo_domicilio=costo_domicilio,
        total=total,
        domicilio_gratis=domicilio_regalo is not None,
        domicilio_regalo=domicilio_regalo,
        cupon_id=cupon.id if cupon else None,
        metodo_pago=orden.metodo_pago,
        estado_pago="pendiente",
        direccion_entrega=orden.direccion_entrega,
        latitud_entrega=orden.latitud_entrega,
        longitud_entrega=orden.longitud_entrega,
        zona_domicilio=cotizacion.get("zona"),
        distancia_km=cotizacion.get("km"),
        notas_cliente=orden.notas_cliente,
        fecha_creacion=datetime.utcnow()
    )
    
    db.add(nueva_orden)
    db.flush()  # Para obtener el ID
    if cupon:
        cupones.reservar(db, cupon, current_user, orden_id=nueva_orden.id, valor=domicilio_regalo)

    # Codigo corto que el repartidor le muestra al vendedor al recoger el pedido
    nueva_orden.codigo_recogida = f"ZP-{secrets.randbelow(10000):04d}"

    # Agregar items a la orden
    for item_data in orden.items:
        producto = db.query(Producto).filter(
            Producto.id == item_data.producto_id
        ).first()
        
        # Precio unitario = producto + sus adicionales; la copia de los
        # adicionales (nombre y precio de hoy) queda en especificaciones
        copia_adicionales, extra = precio_de_adicionales(db, producto, item_data.adicionales)
        base, copia_opciones, _ = opciones_producto.aplicar(producto, item_data.opciones)
        especificaciones = dict(item_data.especificaciones or {})
        if copia_adicionales:
            especificaciones["adicionales"] = copia_adicionales
        if copia_opciones:
            especificaciones["opciones"] = copia_opciones
        item_orden = ItemOrden(
            orden_id=nueva_orden.id,
            producto_id=item_data.producto_id,
            cantidad=item_data.cantidad,
            precio_unitario=base + extra,
            subtotal=(base + extra) * item_data.cantidad,
            especificaciones=especificaciones,
            fecha_creacion=datetime.utcnow()
        )
        
        # Reducir stock
        producto.stock -= item_data.cantidad
        producto.total_vendidos += item_data.cantidad
        
        db.add(item_orden)
    
    # Crear transacción
    transaccion = Transaccion(
        orden_id=nueva_orden.id,
        usuario_id=current_user.id,
        tipo_transaccion="compra",
        monto=total,
        metodo_pago=orden.metodo_pago,
        estado="pendiente",
        descripcion=f"Compra en {negocio.nombre_negocio}",
        fecha_creacion=datetime.utcnow()
    )
    
    db.add(transaccion)
    
    # Registrar en seguimiento
    seguimiento = SeguimientoOrden(
        orden_id=nueva_orden.id,
        estado_anterior=None,
        estado_nuevo="pendiente",
        descripcion="Orden creada",
        fecha_creacion=datetime.utcnow()
    )
    
    db.add(seguimiento)

    if nueva_orden.requiere_validacion:
        # Primer pedido: le avisamos a soporte; el negocio lo recibe cuando se apruebe
        notificar_usuarios(
            db, _admins_activos(db),
            tipo="pedido_por_validar",
            titulo="Pedido por validar",
            mensaje=f"Primer pedido de {current_user.nombre} en {negocio.nombre_negocio} por ${total:,.0f}. Confírmalo con el cliente.",
            relacionado_tabla="ordenes",
            relacionado_id=nueva_orden.id,
        )
    else:
        # Avisar al vendedor: pedido nuevo por hacer
        notificar_usuario(
            db, negocio.vendedor,
            tipo="pedido_nuevo",
            titulo="Nuevo pedido",
            mensaje=f"Pedido nuevo en {negocio.nombre_negocio} por ${total:,.0f}",
            relacionado_tabla="ordenes",
            relacionado_id=nueva_orden.id,
            llamada=llamadas.orden_para_negocio(nueva_orden),
        )

    db.commit()
    db.refresh(nueva_orden)
    
    return OrdenResponse.from_orm(nueva_orden)

@router.get(
    "/",
    response_model=List[OrdenResponse],
    summary="Listar órdenes",
    description="Lista órdenes del usuario autenticado"
)
async def listar_ordenes(
    current_user: Usuario = Depends(get_current_user),
    estado: str = Query(None, description="Filtrar por estado"),
    disponibles: bool = Query(False, description="Solo domiciliarios: pedidos sin asignar listos para recoger"),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db)
):
    """
    Lista las órdenes del usuario autenticado

    Clientes ven sus compras, Vendedores ven órdenes de su negocio,
    Domiciliarios ven sus entregas asignadas (o las disponibles con disponibles=true)
    """

    query = db.query(Orden)

    if current_user.tipo_usuario == "cliente":
        query = query.filter(Orden.cliente_id == current_user.id)

    elif current_user.tipo_usuario == "vendedor":
        # Obtener negocio del vendedor
        negocio = db.query(Negocio).filter(
            Negocio.vendedor_id == current_user.id
        ).first()

        if negocio:
            query = query.filter(Orden.negocio_id == negocio.id)
            # Los pedidos que soporte todavia no valida no le llegan al negocio
            query = query.filter(or_(Orden.requiere_validacion == False,  # noqa: E712
                                     Orden.fecha_validacion.isnot(None)))
        else:
            return []

    elif current_user.tipo_usuario == "domiciliario":
        if disponibles:
            query = query.filter(
                Orden.domiciliario_id.is_(None),
                Orden.estado.in_(["confirmada", "en_preparacion", "lista_para_retirar"])
            )
        else:
            # Los cancelados o rechazados no son trabajo del repartidor. Sin
            # este filtro le seguian apareciendo como "Recogiendo" para
            # siempre, porque la pantalla trata como recogiendo todo lo que no
            # este entregado ni en camino.
            query = query.filter(
                Orden.domiciliario_id == current_user.id,
                Orden.estado.notin_(["cancelada", "rechazada"]),
            )

    else:  # admin puede ver todas
        pass
    
    # Filtrar por estado
    if estado:
        query = query.filter(Orden.estado == estado)
    
    # Sin esto SQLAlchemy pide el cliente, el negocio y cada producto de uno en
    # uno al armar la respuesta: una lista de diez pedidos se convertia en
    # decenas de consultas.
    query = query.options(
        joinedload(Orden.cliente),
        joinedload(Orden.negocio),
        selectinload(Orden.items).joinedload(ItemOrden.producto),
    )

    ordenes = query.order_by(Orden.fecha_creacion.desc()).offset(skip).limit(limit).all()

    respuesta = [OrdenResponse.from_orm(o) for o in ordenes]

    # Nombres, fotos y logo resueltos aqui. Le ahorra a la app una peticion por
    # cliente, por producto y por negocio en cada refresco.
    for r, o in zip(respuesta, ordenes):
        cliente = o.cliente
        if cliente:
            r.cliente_nombre = f"{cliente.nombre} {cliente.apellido or ''}".strip() or None
            r.cliente_telefono = cliente.telefono
        if o.negocio:
            r.negocio_nombre = o.negocio.nombre_negocio
            r.negocio_logo = o.negocio.logo
            r.negocio_direccion = o.negocio.direccion
            r.negocio_telefono = o.negocio.telefono
            r.negocio_latitud = o.negocio.latitud
            r.negocio_longitud = o.negocio.longitud
        for item_r, item_o in zip(r.items, o.items):
            producto = item_o.producto
            if not producto:
                continue
            item_r.producto_nombre = producto.nombre
            item_r.producto_categoria = producto.categoria
            imagenes = producto.imagenes
            if isinstance(imagenes, list) and imagenes and isinstance(imagenes[0], str):
                item_r.producto_imagen = imagenes[0]

    # Al repartidor le mostramos si el cliente es nuevo o ya ha recibido pedidos
    if current_user.tipo_usuario == "domiciliario" and respuesta:
        ids = list({o.cliente_id for o in ordenes})
        conteos = dict(db.query(Orden.cliente_id, func.count(Orden.id)).filter(
            Orden.cliente_id.in_(ids), Orden.estado == "entregada"
        ).group_by(Orden.cliente_id).all())
        for r in respuesta:
            r.cliente_pedidos_entregados = conteos.get(r.cliente_id, 0)

    return respuesta

@router.get(
    "/{orden_id}",
    response_model=OrdenResponse,
    summary="Obtener orden por ID",
    description="Retorna los detalles de una orden específica"
)
async def obtener_orden(
    orden_id: UUID,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Obtiene una orden específica
    
    Solo el cliente, vendedor o domiciliario pueden ver la orden
    """
    
    orden = db.query(Orden).filter(Orden.id == orden_id).first()
    
    if not orden:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada"
        )
    
    # Verificar permisos
    puede_ver = (
        orden.cliente_id == current_user.id or
        (orden.negocio.vendedor_id == current_user.id if orden.negocio else False) or
        orden.domiciliario_id == current_user.id or
        current_user.tipo_usuario == "admin"
    )
    
    if not puede_ver:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permiso para ver esta orden"
        )
    
    return OrdenResponse.from_orm(orden)

@router.put(
    "/{orden_id}",
    response_model=OrdenResponse,
    summary="Actualizar orden",
    description="Actualiza el estado de una orden"
)
async def actualizar_orden(
    orden_id: UUID,
    orden_actualizada: OrdenUpdate,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Actualiza el estado de una orden
    
    - **estado**: pendiente, confirmada, en_preparacion, lista_para_retirar, en_domicilio, entregada, cancelada
    """
    
    orden = db.query(Orden).filter(Orden.id == orden_id).first()

    if not orden:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada"
        )

    # Reclamar pedido: un domiciliario sin asignar se lo asigna a sí mismo
    if orden_actualizada.domiciliario_id is not None:
        if current_user.tipo_usuario != "domiciliario":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Solo un domiciliario puede tomar un pedido"
            )
        if str(orden_actualizada.domiciliario_id) != str(current_user.id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Solo puedes asignarte el pedido a ti mismo"
            )
        if orden.domiciliario_id is not None and orden.domiciliario_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Este pedido ya fue tomado por otro domiciliario"
            )
        recien_tomado = orden.domiciliario_id is None
        # Nov 2026: el repartidor también lleva aventones; con un pasajero
        # encima no puede tomar un pedido
        if recien_tomado and tiene_aventon_en_curso(db, current_user.id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Termina primero el aventón que llevas y después tomas el pedido"
            )
        orden.domiciliario_id = current_user.id

        # Oct 2026: el cliente se entera de quien va por su pedido
        if recien_tomado and orden.cliente:
            try:
                nombre_negocio = orden.negocio.nombre_negocio if orden.negocio else "la tienda"
                notificar_usuario(
                    db, orden.cliente,
                    tipo="repartidor_asignado",
                    titulo="Ya tienes repartidor",
                    mensaje=f"{current_user.nombre} va a recoger tu pedido en {nombre_negocio}.",
                    relacionado_tabla="ordenes",
                    relacionado_id=orden.id,
                )
            except Exception as e:
                print(f"[ordenes] no se pudo avisar al cliente del repartidor: {e}")

    # Verificar permisos (con el domiciliario_id ya actualizado si se reclamó arriba)
    es_vendedor = orden.negocio.vendedor_id == current_user.id if orden.negocio else False
    es_domiciliario = orden.domiciliario_id == current_user.id
    es_cliente = orden.cliente_id == current_user.id

    if es_vendedor and orden.requiere_validacion and orden.fecha_validacion is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Este pedido todavía está en validación por soporte"
        )

    # Validar cambios de estado según rol
    if orden_actualizada.estado:
        estado_anterior = orden.estado

        if not (es_vendedor or es_domiciliario or es_cliente or current_user.tipo_usuario == "admin"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No tienes permiso para cambiar el estado de esta orden"
            )

        # Vendedor puede: confirmada, en_preparacion, lista_para_retirar
        if es_vendedor and orden_actualizada.estado not in ["confirmada", "en_preparacion", "lista_para_retirar", "cancelada"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Solo puedes cambiar a estos estados: confirmada, en_preparacion, lista_para_retirar, cancelada"
            )

        # Domiciliario puede: entregada (pasar a en_domicilio ahora requiere
        # confirmar el codigo de recogida con el vendedor, ver /confirmar-recogida)
        if es_domiciliario and orden_actualizada.estado not in ["entregada"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Solo puedes cambiar a: entregada"
            )

        # Cliente puede: cancelada
        if es_cliente and orden_actualizada.estado not in ["cancelada"]:
            if orden.estado != "pendiente":  # Solo puede cancelar si está pendiente
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Solo puedes cancelar órdenes pendientes"
                )

        orden.estado = orden_actualizada.estado

        # Nov 2026: pedido de transferencia. Al entregar, el repartidor dice
        # si el cliente le mostró el pago (queda por verificar en el banco de
        # ZIPPYGO) o si al final le pagó en efectivo.
        pago_actual = str(getattr(orden.metodo_pago, "value", orden.metodo_pago)).lower()
        if orden_actualizada.estado == "entregada" and pago_actual == "transferencia":
            if (orden_actualizada.cobro or "transferencia") == "efectivo":
                orden.metodo_pago = "efectivo"
                for t in orden.transacciones or []:
                    t.metodo_pago = "efectivo"
                orden.transferencia_estado = None
            elif not orden.transferencia_estado:
                orden.transferencia_estado = pago_qr.POR_VERIFICAR
                try:
                    notificar_usuarios(
                        db, _admins_activos(db),
                        tipo="transferencia_por_verificar",
                        titulo="Transferencia por verificar",
                        mensaje=f"${float(orden.total or 0):,.0f} · pedido #{str(orden.id)[:8]} · revisa el banco de ZIPPYGO".replace(",", "."),
                        relacionado_tabla="ordenes",
                        relacionado_id=orden.id,
                    )
                except Exception as e:
                    print(f"[ordenes] no se pudo avisar de la transferencia: {e}")

        # La hora de entrega no se estaba guardando nunca. Por eso el contador
        # del repartidor ("Entregados", "Ganado hoy") tenia que guiarse por la
        # fecha en que se CREO el pedido: uno pedido anoche y entregado hoy no
        # le contaba, y uno pedido a las 11:50 p.m. le contaba al dia anterior.
        if orden_actualizada.estado == "entregada" and not orden.fecha_entrega:
            orden.fecha_entrega = datetime.utcnow()
        # Nov 2026: invita a un amigo (premio al primer pedido entregado) y
        # devolver el domicilio gratis si el pedido se cancela
        if orden_actualizada.estado == "entregada":
            premiar_si_toca(db, orden)
            cupones.marcar_usado_orden(db, orden)
        if orden_actualizada.estado in ("cancelada", "rechazada"):
            devolver_domicilio_gratis(db, orden)
        
        # Registrar seguimiento
        seguimiento = SeguimientoOrden(
            orden_id=orden.id,
            estado_anterior=estado_anterior,
            estado_nuevo=orden_actualizada.estado,
            descripcion=orden_actualizada.estado,
            fecha_creacion=datetime.utcnow()
        )
        db.add(seguimiento)

        # Avisar a los domiciliarios disponibles: pedido nuevo por entregar
        if orden_actualizada.estado == "lista_para_retirar" and orden.domiciliario_id is None:
            domiciliarios_disponibles = db.query(Usuario).filter(
                Usuario.tipo_usuario == "domiciliario",
                Usuario.estado == EstadoUsuario.ACTIVO,
                Usuario.fcm_token.isnot(None),
            ).all()
            notificar_usuarios(
                db, domiciliarios_disponibles,
                tipo="pedido_por_entregar",
                titulo="Pedido por entregar",
                mensaje=f"Hay un pedido listo para recoger en {orden.negocio.nombre_negocio}" if orden.negocio else "Hay un pedido nuevo listo para recoger",
                relacionado_tabla="ordenes",
                relacionado_id=orden.id,
                llamada=llamadas.orden_para_repartidor(orden),
            )

        # Avisar al cliente segun el nuevo estado del pedido
        MENSAJES_CLIENTE = {
            "confirmada": ("pedido_confirmado", "Pedido confirmado",
                lambda n: f"{n} confirmo tu pedido y lo esta preparando"),
            # Oct 2026: aceptar el pedido ya lo pone en preparacion (un solo
            # paso para el negocio), asi que este es el aviso de "aceptado"
            "en_preparacion": ("pedido_en_preparacion", "Pedido aceptado",
                lambda n: f"{n} aceptó tu pedido y ya lo está preparando"),
            "en_domicilio": ("pedido_en_camino", "Tu pedido va en camino",
                lambda n: "El domiciliario ya recogio tu pedido y va en camino"),
            "entregada": ("pedido_entregado", "Pedido entregado",
                lambda n: f"Tu pedido de {n} fue entregado. Buen provecho!"),
            "cancelada": ("pedido_cancelado", "Pedido cancelado",
                lambda n: f"{n} cancelo tu pedido"),
        }
        info_cliente = MENSAJES_CLIENTE.get(orden_actualizada.estado)
        if info_cliente and orden.cliente:
            tipo_notif, titulo_notif, generar_mensaje = info_cliente
            nombre_negocio = orden.negocio.nombre_negocio if orden.negocio else "El negocio"
            notificar_usuario(
                db, orden.cliente,
                tipo=tipo_notif,
                titulo=titulo_notif,
                mensaje=generar_mensaje(nombre_negocio),
                relacionado_tabla="ordenes",
                relacionado_id=orden.id,
            )
    
    # Actualizar otros campos
    if orden_actualizada.notas_vendedor:
        orden.notas_vendedor = orden_actualizada.notas_vendedor

    orden.fecha_ultima_actualizacion = datetime.utcnow()
    
    db.commit()
    db.refresh(orden)

    return OrdenResponse.from_orm(orden)

@router.post(
    "/{orden_id}/confirmar-recogida",
    response_model=OrdenResponse,
    summary="Confirmar recogida del pedido",
    description="El vendedor valida el codigo que le muestra el repartidor y marca el pedido como recogido (pasa a en_domicilio)"
)
async def confirmar_recogida(
    orden_id: UUID,
    datos: ConfirmarRecogidaRequest,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    El vendedor confirma que el repartidor le mostro el codigo correcto
    (formato ZP-0000) antes de entregarle el pedido fisicamente.
    """

    orden = db.query(Orden).filter(Orden.id == orden_id).first()

    if not orden:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada"
        )

    es_vendedor = orden.negocio.vendedor_id == current_user.id if orden.negocio else False
    # Oct 2026: el repartidor asignado tambien puede confirmar que ya recogio.
    # Antes solo el vendedor podia, escribiendo el codigo; si no lo hacia (paso
    # con un pedido real) el repartidor quedaba sin poder entregar.
    es_repartidor = bool(orden.domiciliario_id) and orden.domiciliario_id == current_user.id
    if not es_vendedor and not es_repartidor:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo el repartidor asignado o el negocio pueden confirmar la recogida"
        )

    if orden.estado != "lista_para_retirar" or not orden.domiciliario_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Este pedido no esta listo para ser recogido por un domiciliario"
        )

    # Los pedidos creados antes de que existiera el codigo no tienen uno; en
    # ese caso el vendedor confirma la entrega sin nada que comparar.
    codigo_real = (orden.codigo_recogida or "").strip().upper()
    codigo_ingresado = (datos.codigo or "").strip().upper()
    if es_vendedor and codigo_real and codigo_ingresado != codigo_real:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Codigo de recogida incorrecto"
        )

    estado_anterior = orden.estado
    orden.estado = "en_domicilio"
    orden.fecha_ultima_actualizacion = datetime.utcnow()

    seguimiento = SeguimientoOrden(
        orden_id=orden.id,
        estado_anterior=estado_anterior,
        estado_nuevo="en_domicilio",
        descripcion="Recogida confirmada por el repartidor" if es_repartidor else "Recogida confirmada por el vendedor",
        fecha_creacion=datetime.utcnow()
    )
    db.add(seguimiento)

    if orden.cliente:
        nombre_negocio = orden.negocio.nombre_negocio if orden.negocio else "El negocio"
        notificar_usuario(
            db, orden.cliente,
            tipo="pedido_en_camino",
            titulo="Tu pedido va en camino",
            mensaje="El domiciliario ya recogio tu pedido y va en camino",
            relacionado_tabla="ordenes",
            relacionado_id=orden.id,
        )

    db.commit()
    db.refresh(orden)

    return OrdenResponse.from_orm(orden)

@router.post(
    "/{orden_id}/confirmar-pago",
    response_model=dict,
    summary="Confirmar pago",
    description="Marca una orden como pagada"
)
async def confirmar_pago(
    orden_id: UUID,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Confirma el pago de una orden
    
    Solo el cliente puede confirmar su pago
    """
    
    orden = db.query(Orden).filter(Orden.id == orden_id).first()
    
    if not orden:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada"
        )
    
    # Verificar que es el cliente
    if orden.cliente_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No puedes confirmar el pago de una orden que no es tuya"
        )
    
    # Actualizar estado de pago
    orden.estado_pago = "completado"
    orden.estado = "confirmada"
    orden.fecha_confirmacion = datetime.utcnow()
    
    # Actualizar transacción
    transaccion = db.query(Transaccion).filter(
        Transaccion.orden_id == orden.id
    ).first()
    
    if transaccion:
        transaccion.estado = "completada"
    
    db.commit()
    
    return {
        "mensaje": "Pago confirmado",
        "orden_id": str(orden_id),
        "estado": orden.estado,
        "estado_pago": orden.estado_pago
    }

@router.delete(
    "/{orden_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Cancelar orden",
    description="Cancela una orden"
)
async def cancelar_orden(
    orden_id: UUID,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Cancela una orden
    
    Solo el cliente puede cancelar su orden si está pendiente
    """
    
    orden = db.query(Orden).filter(Orden.id == orden_id).first()
    
    if not orden:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada"
        )
    
    # Verificar que es el cliente
    if orden.cliente_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No puedes cancelar una orden que no es tuya"
        )
    
    # Verificar que está pendiente
    if orden.estado not in ["pendiente", "confirmada"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"No puedes cancelar una orden en estado {orden.estado}"
        )
    
    # Revertir stock
    for item in orden.items:
        producto = db.query(Producto).filter(
            Producto.id == item.producto_id
        ).first()
        
        if producto:
            producto.stock += item.cantidad
            producto.total_vendidos -= item.cantidad
    
    # Marcar como cancelada
    orden.estado = "cancelada"
    orden.fecha_ultima_actualizacion = datetime.utcnow()
    devolver_domicilio_gratis(db, orden)
    
    # Revertir transacción
    transaccion = db.query(Transaccion).filter(
        Transaccion.orden_id == orden.id
    ).first()
    
    if transaccion:
        transaccion.estado = "reembolsado"

    # Avisar al vendedor que el cliente cancelo el pedido
    if orden.negocio and orden.negocio.vendedor:
        notificar_usuario(
            db, orden.negocio.vendedor,
            tipo="pedido_cancelado_cliente",
            titulo="Pedido cancelado por el cliente",
            mensaje="Un cliente cancelo un pedido en tu negocio",
            relacionado_tabla="ordenes",
            relacionado_id=orden.id,
        )

    db.commit()

# ============================================================================
# ENDPOINTS: SEGUIMIENTO
# ============================================================================

@router.get(
    "/{orden_id}/ubicacion",
    response_model=dict,
    summary="Ubicación del domiciliario asignado",
    description="Retorna la última posición conocida del domiciliario asignado a la orden, para seguimiento en tiempo real"
)
async def ubicacion_domiciliario(
    orden_id: UUID,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Obtiene la última posición conocida del domiciliario de una orden

    Solo el cliente, vendedor o domiciliario de la orden pueden consultarla
    """

    orden = db.query(Orden).filter(Orden.id == orden_id).first()

    if not orden:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada"
        )

    puede_ver = (
        orden.cliente_id == current_user.id or
        (orden.negocio.vendedor_id == current_user.id if orden.negocio else False) or
        orden.domiciliario_id == current_user.id or
        current_user.tipo_usuario == "admin"
    )

    if not puede_ver:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permiso para ver esta orden"
        )

    if not orden.domiciliario_id:
        return {"asignado": False, "lat": None, "lng": None, "domiciliario_nombre": None, "fecha_actualizacion": None}

    domiciliario = db.query(Usuario).filter(Usuario.id == orden.domiciliario_id).first()

    return {
        "asignado": True,
        "lat": float(domiciliario.latitud) if domiciliario and domiciliario.latitud is not None else None,
        "lng": float(domiciliario.longitud) if domiciliario and domiciliario.longitud is not None else None,
        "domiciliario_nombre": domiciliario.nombre if domiciliario else None,
        "domiciliario_telefono": domiciliario.telefono if domiciliario else None,
        "fecha_actualizacion": domiciliario.fecha_ultima_actualizacion.isoformat() if domiciliario and domiciliario.fecha_ultima_actualizacion else None,
    }

@router.get(
    "/{orden_id}/seguimiento",
    response_model=List[dict],
    summary="Seguimiento de orden",
    description="Retorna el histórico de cambios de estado"
)
async def seguimiento_orden(
    orden_id: UUID,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Obtiene el histórico de cambios de estado de una orden
    """
    
    orden = db.query(Orden).filter(Orden.id == orden_id).first()
    
    if not orden:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Orden no encontrada"
        )
    
    # Verificar permisos
    puede_ver = (
        orden.cliente_id == current_user.id or
        (orden.negocio.vendedor_id == current_user.id if orden.negocio else False) or
        orden.domiciliario_id == current_user.id or
        current_user.tipo_usuario == "admin"
    )
    
    if not puede_ver:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permiso para ver el seguimiento"
        )
    
    seguimientos = db.query(SeguimientoOrden).filter(
        SeguimientoOrden.orden_id == orden_id
    ).order_by(SeguimientoOrden.fecha_creacion.asc()).all()
    
    return [
        {
            "id": str(s.id),
            "estado_anterior": s.estado_anterior,
            "estado_nuevo": s.estado_nuevo,
            "descripcion": s.descripcion,
            "fecha": s.fecha_creacion.isoformat()
        }
        for s in seguimientos
    ]

# ============================================================================
# ENDPOINTS: CHAT DE ORDEN (cliente ↔ domiciliario)
# ============================================================================

def _verificar_acceso_chat(orden: Orden, current_user: Usuario):
    """Cliente, domiciliario o admin de la orden pueden ver/usar el chat"""
    puede = (
        orden.cliente_id == current_user.id or
        orden.domiciliario_id == current_user.id or
        current_user.tipo_usuario == "admin"
    )
    if not puede:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes permiso para acceder a este chat"
        )

# ============================================================================
# CICLO DE VIDA DEL CHAT CLIENTE <-> REPARTIDOR
# ============================================================================

CHAT_HORAS_TRAS_ENTREGA = 1

def _estado_chat(orden, db):
    """
    Estados posibles:
      - "sin_domiciliario": todavía no hay repartidor asignado
      - "activo": se puede leer y escribir
      - "cerrado": el pedido finalizó, el chat queda bloqueado
      - "expirado": pasó 1 hora desde la entrega, los mensajes se eliminan
    """
    if not orden.domiciliario_id:
        return "sin_domiciliario"

    estado = orden.estado.value if hasattr(orden.estado, "value") else str(orden.estado)

    if estado not in ("entregada", "cancelada", "rechazada"):
        return "activo"

    referencia = orden.fecha_entrega or orden.fecha_creacion
    if referencia and datetime.utcnow() - referencia >= timedelta(hours=CHAT_HORAS_TRAS_ENTREGA):
        db.query(MensajeOrden).filter(MensajeOrden.orden_id == orden.id).delete()
        db.commit()
        return "expirado"

    return "cerrado"


@router.get(
    "/{orden_id}/chat-estado",
    response_model=dict,
    summary="Estado del chat de la orden",
    description="Indica si el chat está activo, cerrado o expirado"
)
async def estado_chat_orden(
    orden_id: UUID,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    orden = db.query(Orden).filter(Orden.id == orden_id).first()
    if not orden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada")

    _verificar_acceso_chat(orden, current_user)

    estado = _estado_chat(orden, db)
    return {"estado": estado, "activo": estado == "activo"}


@router.get(
    "/{orden_id}/mensajes",
    response_model=List[dict],
    summary="Mensajes del chat de la orden",
    description="Lista los mensajes del chat entre cliente y domiciliario para esta orden"
)
async def listar_mensajes(
    orden_id: UUID,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    orden = db.query(Orden).filter(Orden.id == orden_id).first()
    if not orden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada")

    _verificar_acceso_chat(orden, current_user)

    # "activo"  -> se lee y se escribe
    # "cerrado" -> solo lectura, el historial sigue visible durante 1 hora
    # "sin_domiciliario" / "expirado" -> no hay nada que mostrar
    if _estado_chat(orden, db) not in ("activo", "cerrado"):
        return []

    mensajes = db.query(MensajeOrden).filter(
        MensajeOrden.orden_id == orden_id
    ).order_by(MensajeOrden.fecha_creacion.asc()).all()

    return [
        {
            "id": str(m.id),
            "remitente_id": str(m.remitente_id),
            "es_mio": m.remitente_id == current_user.id,
            "contenido": m.contenido,
            "fecha": m.fecha_creacion.isoformat(),
        }
        for m in mensajes
    ]

@router.post(
    "/{orden_id}/mensajes",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    summary="Enviar mensaje en el chat de la orden",
    description="El cliente o el domiciliario de la orden envían un mensaje de chat"
)
async def enviar_mensaje(
    orden_id: UUID,
    datos: dict,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    orden = db.query(Orden).filter(Orden.id == orden_id).first()
    if not orden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada")

    es_cliente_o_domiciliario = (
        orden.cliente_id == current_user.id or
        orden.domiciliario_id == current_user.id
    )
    if not es_cliente_o_domiciliario:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo el cliente o el domiciliario de la orden pueden enviar mensajes"
        )

    contenido = (datos.get("contenido") or "").strip()
    if not contenido:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El mensaje no puede estar vacío")

    estado_chat = _estado_chat(orden, db)

    if estado_chat == "sin_domiciliario":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Esta orden aún no tiene un domiciliario asignado"
        )

    if estado_chat != "activo":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El chat de este pedido ya fue cerrado"
        )

    mensaje = MensajeOrden(orden_id=orden_id, remitente_id=current_user.id, contenido=contenido[:1000])
    db.add(mensaje)
    db.commit()
    db.refresh(mensaje)

    # Oct 2026: avisarle al otro, igual que en el chat de los mandados. Antes
    # el mensaje se quedaba esperando a que la otra persona abriera el chat.
    try:
        otro_id = orden.domiciliario_id if current_user.id == orden.cliente_id else orden.cliente_id
        otro = db.query(Usuario).filter(Usuario.id == otro_id).first() if otro_id else None
        if otro:
            notificar_usuario(
                db, otro,
                tipo="mensaje_orden",
                titulo=f"Mensaje de {current_user.nombre}",
                mensaje=contenido[:120],
                relacionado_tabla="ordenes",
                relacionado_id=orden.id,
            )
            db.commit()
    except Exception as e:
        db.rollback()
        print(f"[ordenes] no se pudo avisar del mensaje: {e}")

    return {
        "id": str(mensaje.id),
        "remitente_id": str(mensaje.remitente_id),
        "es_mio": True,
        "contenido": mensaje.contenido,
        "fecha": mensaje.fecha_creacion.isoformat(),
    }

# ============================================================================
# SEGURIDAD: validacion del primer pedido y reportes de repartidores (sep 2026)
# ============================================================================

MOTIVOS_REPORTE = {
    "no_aparecio": "No salió / no contestó",
    "direccion_falsa": "La dirección no existe o es falsa",
    "rechazo_pedido": "Rechazó el pedido al llegar",
    "peligro": "El repartidor se sintió en peligro",
    "transferencia_no_llego": "Dijo que pagó por transferencia y la plata no llegó",
}
REPORTES_PARA_SUSPENDER = 2


class ValidarOrdenRequest(BaseModel):
    aprobar: bool
    motivo: Optional[str] = None


class ReportarClienteRequest(BaseModel):
    motivo: str


def _solo_admin(usuario: Usuario):
    tipo = getattr(usuario.tipo_usuario, "value", usuario.tipo_usuario)
    if str(tipo).lower() != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Solo un administrador puede hacer esto")


def _admins_activos(db: Session):
    return db.query(Usuario).filter(
        Usuario.tipo_usuario == "admin",
        Usuario.estado == EstadoUsuario.ACTIVO,
    ).all()


@router.get("/validacion/pendientes", summary="Pedidos por validar (primer pedido de cada cliente)")
async def pedidos_por_validar(
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _solo_admin(current_user)
    ordenes = db.query(Orden).filter(
        Orden.requiere_validacion == True,  # noqa: E712
        Orden.fecha_validacion.is_(None),
        Orden.estado == "pendiente",
    ).order_by(Orden.fecha_creacion.asc()).all()

    resultado = []
    for o in ordenes:
        c = o.cliente
        resultado.append({
            "id": str(o.id),
            "fecha_creacion": o.fecha_creacion.isoformat() if o.fecha_creacion else None,
            "total": float(o.total or 0),
            "metodo_pago": getattr(o.metodo_pago, "value", o.metodo_pago),
            "direccion_entrega": o.direccion_entrega,
            "lat": float(o.latitud_entrega) if o.latitud_entrega is not None else None,
            "lng": float(o.longitud_entrega) if o.longitud_entrega is not None else None,
            "notas_cliente": o.notas_cliente,
            "negocio": o.negocio.nombre_negocio if o.negocio else "Negocio",
            "items": [{"nombre": it.producto.nombre if it.producto else "Producto", "cantidad": it.cantidad} for it in o.items],
            "cliente": {
                "id": str(c.id) if c else None,
                "nombre": f"{c.nombre} {c.apellido or ''}".strip() if c else "Cliente",
                "telefono": c.telefono if c else None,
                "email": c.email if c else None,
                "fecha_creacion": c.fecha_creacion.isoformat() if c and c.fecha_creacion else None,
            },
        })
    return resultado


@router.post("/{orden_id}/validar", summary="Soporte aprueba o rechaza el primer pedido de un cliente")
async def validar_orden(
    orden_id: UUID,
    datos: ValidarOrdenRequest,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _solo_admin(current_user)
    orden = db.query(Orden).filter(Orden.id == orden_id).first()
    if not orden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada")
    if not orden.requiere_validacion or orden.fecha_validacion is not None or orden.estado != "pendiente":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Este pedido ya no está en validación")

    nombre_negocio = orden.negocio.nombre_negocio if orden.negocio else "el negocio"
    if datos.aprobar:
        orden.fecha_validacion = datetime.utcnow()
        db.add(SeguimientoOrden(orden_id=orden.id, estado_anterior="pendiente", estado_nuevo="pendiente",
                                descripcion="Validado por soporte", fecha_creacion=datetime.utcnow()))
        if orden.negocio and orden.negocio.vendedor:
            notificar_usuario(db, orden.negocio.vendedor, tipo="pedido_nuevo", titulo="Nuevo pedido",
                              mensaje=f"Pedido nuevo en {nombre_negocio} por ${float(orden.total):,.0f}",
                              relacionado_tabla="ordenes", relacionado_id=orden.id,
                              llamada=llamadas.orden_para_negocio(orden))
        if orden.cliente:
            notificar_usuario(db, orden.cliente, tipo="pedido_validado", titulo="Pedido confirmado",
                              mensaje=f"Confirmamos tu pedido. {nombre_negocio} ya lo puede preparar.",
                              relacionado_tabla="ordenes", relacionado_id=orden.id)
    else:
        orden.estado = "rechazada"
        devolver_domicilio_gratis(db, orden)
        # Devolver el stock que se descontó al crear la orden
        for it in orden.items:
            if it.producto:
                it.producto.stock = (it.producto.stock or 0) + it.cantidad
                it.producto.total_vendidos = max(0, (it.producto.total_vendidos or 0) - it.cantidad)
        db.add(SeguimientoOrden(orden_id=orden.id, estado_anterior="pendiente", estado_nuevo="rechazada",
                                descripcion=f"Rechazado por soporte: {datos.motivo or 'no se pudo confirmar'}",
                                fecha_creacion=datetime.utcnow()))
        if orden.cliente:
            notificar_usuario(db, orden.cliente, tipo="pedido_rechazado", titulo="No pudimos confirmar tu pedido",
                              mensaje="No pudimos confirmar tu pedido. Escríbenos por WhatsApp si fue un error.",
                              relacionado_tabla="ordenes", relacionado_id=orden.id)
    orden.fecha_ultima_actualizacion = datetime.utcnow()
    db.commit()
    return {"ok": True, "estado": orden.estado, "validado": orden.fecha_validacion is not None}


@router.post("/{orden_id}/reportar-cliente", summary="El repartidor reporta un problema con el cliente")
async def reportar_cliente(
    orden_id: UUID,
    datos: ReportarClienteRequest,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    orden = db.query(Orden).filter(Orden.id == orden_id).first()
    if not orden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada")
    if orden.domiciliario_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Solo el repartidor de este pedido puede reportarlo")
    if datos.motivo not in MOTIVOS_REPORTE:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Motivo de reporte no válido")
    if orden.estado != "en_domicilio":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Solo puedes reportar un pedido que vas entregando")

    estado_anterior = orden.estado
    orden.estado = "cancelada"
    cupones.anular(db, orden_id=orden.id)
    orden.reporte_motivo = datos.motivo
    orden.fecha_reporte = datetime.utcnow()
    orden.fecha_ultima_actualizacion = datetime.utcnow()
    db.add(SeguimientoOrden(orden_id=orden.id, estado_anterior=estado_anterior, estado_nuevo="cancelada",
                            descripcion=f"Reporte del repartidor: {MOTIVOS_REPORTE[datos.motivo]}",
                            fecha_creacion=datetime.utcnow()))

    cliente = orden.cliente
    suspendido = False
    if cliente:
        cliente.reportes_cliente = (cliente.reportes_cliente or 0) + 1
        if cliente.reportes_cliente >= REPORTES_PARA_SUSPENDER:
            cliente.estado = EstadoUsuario.SUSPENDIDO
            suspendido = True
        notificar_usuario(db, cliente, tipo="pedido_reportado", titulo="Pedido cancelado",
                          mensaje=("Tu cuenta fue suspendida por reportes de repartidores. Escríbenos por WhatsApp si fue un error."
                                   if suspendido else
                                   "El repartidor no pudo entregarte el pedido y lo reportó. Escríbenos por WhatsApp si fue un error."),
                          relacionado_tabla="ordenes", relacionado_id=orden.id)

    notificar_usuarios(db, _admins_activos(db), tipo="cliente_reportado",
                       titulo="Emergencia de repartidor" if datos.motivo == "peligro" else "Cliente reportado",
                       mensaje=f"{MOTIVOS_REPORTE[datos.motivo]} · pedido #{str(orden.id)[:8]}" + (" · cuenta suspendida" if suspendido else ""),
                       relacionado_tabla="ordenes", relacionado_id=orden.id)
    db.commit()
    return {"ok": True, "cliente_suspendido": suspendido}


# ============================================================================
# PAGO CON TRANSFERENCIA POR QR (nov 2026) - ver pago_qr.py
# ============================================================================

@router.get("/pago-qr/info", summary="¿Se puede pagar con transferencia? y el QR de ZIPPYGO")
async def info_pago_qr(
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    datos = pago_qr.leer(db)
    activo = bool(datos.get("activo") and datos.get("qr"))
    tipo = str(getattr(current_user.tipo_usuario, "value", current_user.tipo_usuario)).lower()
    # El cliente solo necesita saber si está encendido: el QR lo ve en el
    # celular del repartidor al recibir el pedido
    if tipo == "cliente":
        return {"activo": activo}
    return {"activo": activo, "qr": datos.get("qr"), "titular": datos.get("titular"),
            "banco": datos.get("banco"), "llave": datos.get("llave")}


class RevisarTransferenciaRequest(BaseModel):
    llego: bool


def _fila_transferencia(o: Orden) -> dict:
    return {
        "id": str(o.id),
        "corto": str(o.id)[:8].upper(),
        "total": float(o.total or 0),
        "estado": o.transferencia_estado,
        "cliente": f"{o.cliente.nombre} {(o.cliente.apellido or '')[:1]}.".strip() if o.cliente else "",
        "cliente_telefono": o.cliente.telefono if o.cliente else None,
        "repartidor": o.domiciliario.nombre if o.domiciliario else "",
        "negocio": o.negocio.nombre_negocio if o.negocio else "",
        "entregado": o.fecha_entrega.isoformat() if o.fecha_entrega else None,
        "revisada": o.transferencia_revisada.isoformat() if o.transferencia_revisada else None,
    }


@router.get("/transferencias/lista", summary="Transferencias por verificar y las revisadas")
async def lista_transferencias(
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _solo_admin(current_user)
    por_verificar = db.query(Orden).filter(
        Orden.transferencia_estado == pago_qr.POR_VERIFICAR
    ).order_by(Orden.fecha_entrega.asc()).all()
    revisadas = db.query(Orden).filter(
        Orden.transferencia_estado.in_([pago_qr.LLEGO, pago_qr.NO_LLEGO]),
        Orden.transferencia_revisada >= datetime.utcnow() - timedelta(days=7),
    ).order_by(Orden.transferencia_revisada.desc()).all()
    return {
        "por_verificar": [_fila_transferencia(o) for o in por_verificar],
        "revisadas": [_fila_transferencia(o) for o in revisadas],
    }


@router.post("/transferencias/{orden_id}/revisar", summary="Súper admin: la transferencia llegó o no")
async def revisar_transferencia(
    orden_id: UUID,
    datos: RevisarTransferenciaRequest,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _solo_admin(current_user)
    orden = db.query(Orden).filter(Orden.id == orden_id).first()
    if not orden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Orden no encontrada")
    if orden.transferencia_estado != pago_qr.POR_VERIFICAR:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esta transferencia ya fue revisada")

    orden.transferencia_estado = pago_qr.LLEGO if datos.llego else pago_qr.NO_LLEGO
    orden.transferencia_revisada = datetime.utcnow()
    orden.transferencia_revisor_id = current_user.id
    orden.estado_pago = "completado" if datos.llego else "rechazado"
    for t in orden.transacciones or []:
        t.estado = "completado" if datos.llego else "rechazado"

    suspendido = False
    if not datos.llego and orden.cliente:
        # Igual que los reportes del repartidor: con 2 la cuenta se suspende
        cliente = orden.cliente
        cliente.reportes_cliente = (cliente.reportes_cliente or 0) + 1
        orden.reporte_motivo = "transferencia_no_llego"
        orden.fecha_reporte = datetime.utcnow()
        if cliente.reportes_cliente >= REPORTES_PARA_SUSPENDER:
            cliente.estado = EstadoUsuario.SUSPENDIDO
            suspendido = True
        notificar_usuario(
            db, cliente, tipo="transferencia_no_llego", titulo="No nos llegó tu pago",
            mensaje=(f"No recibimos la transferencia de ${float(orden.total or 0):,.0f} del pedido #{str(orden.id)[:8]}.".replace(",", ".")
                     + (" Tu cuenta quedó suspendida." if suspendido else "")
                     + " Escríbenos por WhatsApp si ya pagaste."),
            relacionado_tabla="ordenes", relacionado_id=orden.id,
        )
    db.commit()
    return {"ok": True, "estado": orden.transferencia_estado, "cliente_suspendido": suspendido}


@router.get("/validacion/reportados", summary="Clientes reportados por repartidores")
async def clientes_reportados(
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _solo_admin(current_user)
    clientes = db.query(Usuario).filter(
        Usuario.tipo_usuario == "cliente",
        Usuario.reportes_cliente > 0,
    ).order_by(Usuario.reportes_cliente.desc()).all()

    resultado = []
    for c in clientes:
        ultima = db.query(Orden).filter(
            Orden.cliente_id == c.id, Orden.reporte_motivo.isnot(None)
        ).order_by(Orden.fecha_reporte.desc()).first()
        resultado.append({
            "id": str(c.id),
            "nombre": f"{c.nombre} {c.apellido or ''}".strip(),
            "telefono": c.telefono,
            "email": c.email,
            "reportes": c.reportes_cliente or 0,
            "estado": getattr(c.estado, "value", c.estado),
            "ultimo_motivo": MOTIVOS_REPORTE.get(ultima.reporte_motivo, ultima.reporte_motivo) if ultima else None,
            "ultimo_pedido": str(ultima.id)[:8] if ultima else None,
            "ultima_fecha": ultima.fecha_reporte.isoformat() if ultima and ultima.fecha_reporte else None,
        })
    return resultado


@router.post("/validacion/reactivar/{usuario_id}", summary="Reactivar un cliente suspendido por reportes")
async def reactivar_cliente(
    usuario_id: UUID,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _solo_admin(current_user)
    cliente = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not cliente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")
    cliente.estado = EstadoUsuario.ACTIVO
    cliente.reportes_cliente = 0
    db.commit()
    return {"ok": True}


# ============================================================================
# PEDIDOS QUIETOS
# ============================================================================
#
# Un pedido se puede quedar parado sin que nadie se entere: el vendedor
# dormido y el pedido en "pendiente" toda la noche, o nadie que lo recoja
# cuando ya esta listo. Hoy eso se descubria cuando el cliente se quejaba.
#
# No hay tareas programadas en este servidor (ni se quiere, para no tenerlo
# despierto a toda hora), asi que esto NO vigila solo: calcula los pedidos
# quietos en el momento en que alguien pregunta. Quien pregunta es el panel de
# soporte, que ya se refresca cada 30 segundos mientras este abierto.
#
# La consecuencia hay que tenerla clara: si nadie tiene el panel abierto,
# nadie se enterara hasta que lo abra.

MINUTOS_SIN_CONFIRMAR = 5     # el negocio no ha aceptado el pedido (igual que el aviso por WhatsApp)
MINUTOS_SIN_VALIDAR = 20      # soporte no ha llamado al cliente del primer pedido
MINUTOS_SIN_REPARTIDOR = 15   # el pedido esta listo y nadie lo ha tomado


def _minutos_desde(fecha) -> int:
    if not fecha:
        return 0
    return int((datetime.utcnow() - fecha).total_seconds() // 60)


def _resumen_quieto(orden: Orden, motivo: str, minutos: int) -> dict:
    """Lo minimo para que soporte pueda llamar a alguien y destrabarlo."""
    cliente = orden.cliente
    negocio = orden.negocio
    vendedor = negocio.vendedor if negocio else None
    return {
        "id": str(orden.id),
        "corto": str(orden.id)[:8],
        "motivo": motivo,
        "minutos": minutos,
        "estado": getattr(orden.estado, "value", orden.estado),
        "total": float(orden.total or 0),
        "direccion_entrega": orden.direccion_entrega,
        "fecha_creacion": orden.fecha_creacion.isoformat() if orden.fecha_creacion else None,
        "negocio": {
            "nombre": negocio.nombre_negocio if negocio else "Negocio",
            "telefono": (negocio.whatsapp or negocio.telefono) if negocio else None,
            "vendedor": f"{vendedor.nombre} {vendedor.apellido or ''}".strip() if vendedor else None,
            "vendedor_telefono": vendedor.telefono if vendedor else None,
        },
        "cliente": {
            "nombre": f"{cliente.nombre} {cliente.apellido or ''}".strip() if cliente else "Cliente",
            "telefono": cliente.telefono if cliente else None,
        },
    }


# La ruta va bajo /validacion/ a proposito: "/atascados" seria capturado por
# GET /{orden_id}, que se registra antes y espera un UUID.
@router.get("/validacion/atascados", summary="Pedidos que llevan mucho tiempo quietos")
async def pedidos_atascados(
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Pedidos parados por mas tiempo del razonable, para que soporte llame.

    Tres casos, cada uno con su umbral:
      - sin_confirmar: el negocio no lo ha aceptado
      - sin_validar: es el primer pedido del cliente y soporte no lo ha llamado
      - sin_repartidor: ya esta listo para recoger y nadie lo ha tomado
    """
    _solo_admin(current_user)

    ahora = datetime.utcnow()
    resultado = []

    # 1. El negocio no ha confirmado (y no es uno que este esperando validacion,
    #    porque ese caso tiene su propio umbral mas abajo).
    limite = ahora - timedelta(minutes=MINUTOS_SIN_CONFIRMAR)
    sin_confirmar = db.query(Orden).filter(
        Orden.estado == "pendiente",
        Orden.fecha_creacion < limite,
        or_(Orden.requiere_validacion == False, Orden.fecha_validacion.isnot(None)),  # noqa: E712
    ).order_by(Orden.fecha_creacion.asc()).all()
    for o in sin_confirmar:
        resultado.append(_resumen_quieto(o, "sin_confirmar", _minutos_desde(o.fecha_creacion)))

    # 2. Primer pedido sin validar. Este es el recordatorio que faltaba desde
    #    que se monto la validacion: un pedido esperando a soporte sin que
    #    soporte sepa que lleva media hora esperando.
    limite = ahora - timedelta(minutes=MINUTOS_SIN_VALIDAR)
    sin_validar = db.query(Orden).filter(
        Orden.estado == "pendiente",
        Orden.requiere_validacion == True,  # noqa: E712
        Orden.fecha_validacion.is_(None),
        Orden.fecha_creacion < limite,
    ).order_by(Orden.fecha_creacion.asc()).all()
    for o in sin_validar:
        resultado.append(_resumen_quieto(o, "sin_validar", _minutos_desde(o.fecha_creacion)))

    # 3. Listo para recoger y sin repartidor. Se mide desde la ultima vez que
    #    cambio de estado, que es cuando el vendedor lo dejo listo.
    limite = ahora - timedelta(minutes=MINUTOS_SIN_REPARTIDOR)
    sin_repartidor = db.query(Orden).filter(
        Orden.estado == "lista_para_retirar",
        Orden.domiciliario_id.is_(None),
        Orden.fecha_ultima_actualizacion < limite,
    ).order_by(Orden.fecha_ultima_actualizacion.asc()).all()
    for o in sin_repartidor:
        resultado.append(_resumen_quieto(o, "sin_repartidor", _minutos_desde(o.fecha_ultima_actualizacion)))

    # El que lleva mas tiempo parado va primero: es el que mas arde.
    resultado.sort(key=lambda r: r["minutos"], reverse=True)
    return {
        "total": len(resultado),
        "umbrales": {
            "sin_confirmar": MINUTOS_SIN_CONFIRMAR,
            "sin_validar": MINUTOS_SIN_VALIDAR,
            "sin_repartidor": MINUTOS_SIN_REPARTIDOR,
        },
        "pedidos": resultado,
    }
