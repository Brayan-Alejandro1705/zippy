# ============================================================================
# routes_admin.py - Rutas de administración (estadísticas y configuración)
# ============================================================================

import re

import json
from typing import Optional

import uuid as _uuid
from fastapi import APIRouter, Depends, HTTPException, Query, status, UploadFile, File
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import datetime, timedelta

from config import get_db
from models import Usuario, ConfiguracionSistema, Orden, ItemOrden, Producto, Negocio, PedidoEspecial, SeguimientoOrden
from routes_auth import get_current_user
from logs_utils import registrar_log
import calculos
import pago_qr
import imagenes
from storage_supabase import subir_archivo, SupabaseStorageError

router = APIRouter(prefix="/api/v1/admin", tags=["Admin"])

# Claves con las que se guardan los valores en configuracion_sistema
CLAVE_WHATSAPP = "whatsapp_soporte"
CLAVE_DOMICILIO = "costo_domicilio"
CLAVE_MANDADO = "costo_mandado"
CLAVE_VERSION_MINIMA = "version_minima_android"
CLAVE_ACTUALIZACION_OBLIGATORIA = "actualizacion_obligatoria"
CLAVE_MENSAJE_ACTUALIZACION = "mensaje_actualizacion_app"

# Topes de cordura: un domicilio de cero seria gratis por error, y uno de
# cien mil casi seguro es un dedazo (un cero de mas).
DOMICILIO_MINIMO = 0
DOMICILIO_MAXIMO = 50000

# Lo que cobra ZIPPYGO por un mandado, aparte de lo que valga la compra.
# Decidido con el equipo (oct 2026): tarifa unica de 4.000, sin cotizar.
# Un mandado gratis seria un error de dedo, y uno de cien mil tambien.
MANDADO_POR_DEFECTO = 4000
MANDADO_MINIMO = 1000
MANDADO_MAXIMO = 50000


# ============================================================================
# HELPERS
# ============================================================================

def _es_admin(usuario: Usuario) -> bool:
    """Verifica que el usuario sea administrador."""
    tipo = usuario.tipo_usuario
    tipo = tipo.value if hasattr(tipo, "value") else str(tipo)
    return tipo.lower() == "admin"


def _obtener_valor(db: Session, clave: str, por_defecto: str = "") -> str:
    """Lee un valor de configuracion_sistema."""
    fila = db.query(ConfiguracionSistema).filter(
        ConfiguracionSistema.clave == clave
    ).first()
    return fila.valor if fila and fila.valor else por_defecto


def _guardar_valor(db: Session, clave: str, valor: str, descripcion: str = "") -> None:
    """Crea o actualiza un valor en configuracion_sistema."""
    fila = db.query(ConfiguracionSistema).filter(
        ConfiguracionSistema.clave == clave
    ).first()

    if fila:
        fila.valor = valor
    else:
        fila = ConfiguracionSistema(
            clave=clave,
            valor=valor,
            descripcion=descripcion,
            tipo_dato="string",
        )
        db.add(fila)

    db.commit()


def _normalizar_whatsapp(numero: str) -> str:
    """
    Deja solo dígitos y antepone el indicativo de Colombia (57) si falta.
    Ej: '300 123 4567' -> '573001234567'
    """
    solo_digitos = re.sub(r"\D", "", numero or "")

    if not solo_digitos:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El número de WhatsApp no puede estar vacío",
        )

    # Número colombiano de 10 dígitos -> agregar indicativo 57
    if len(solo_digitos) == 10:
        solo_digitos = "57" + solo_digitos

    if not (10 <= len(solo_digitos) <= 15):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El número de WhatsApp no es válido",
        )

    return solo_digitos


# ============================================================================
# ESTADÍSTICAS DEL PANEL
# ============================================================================

@router.get(
    "/estadisticas/",
    summary="Estadísticas del panel de administración",
    description="Contadores que muestra la pantalla de Inicio (Dashboard).",
)
async def estadisticas_admin(
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Antes no pedia sesion: cualquiera podia ver cuantos usuarios tiene la app
    if not _es_admin(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Solo administradores")
    total_usuarios = db.query(Usuario).count()

    vendedores_activos = db.query(Usuario).filter(
        Usuario.tipo_usuario == "vendedor",
        Usuario.estado == "activo",
    ).count()

    vendedores_suspendidos = db.query(Usuario).filter(
        Usuario.tipo_usuario == "vendedor",
        Usuario.estado.in_(["suspendido", "inactivo"]),
    ).count()

    return {
        "total_usuarios": total_usuarios,
        "vendedores_activos": vendedores_activos,
        "vendedores_suspendidos": vendedores_suspendidos,
    }


# ============================================================================
# RESUMEN DEL NEGOCIO (panel de inicio con numeros reales)
# ============================================================================

def _dia_colombia(momento: datetime):
    """La fecha en Garzon de un momento guardado en hora universal."""
    return (momento - timedelta(hours=5)).date()


@router.get(
    "/resumen/",
    summary="Como va el negocio",
    description="Pedidos, ventas, negocios, productos y repartidores con datos reales de la base.",
)
async def resumen_negocio(
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Lo que antes no existia: el panel de inicio solo contaba usuarios, y la
    pantalla de Negocios mostraba "Ventas totales $0" porque esperaba un dato
    que el servidor nunca mandaba. Aqui sale todo de los pedidos reales.

    Los dias se cuentan en hora de Colombia (la base guarda hora universal):
    sin eso, todo lo pedido despues de las 7 de la noche caia en el dia
    siguiente.
    """
    if not _es_admin(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Solo administradores")

    ahora = datetime.utcnow()
    hoy = _dia_colombia(ahora)
    inicio_semana = hoy - timedelta(days=6)          # hoy y los 6 dias anteriores
    inicio_ventana = hoy - timedelta(days=29)        # ultimos 30 dias
    desde_utc = datetime.combine(inicio_ventana, datetime.min.time()) + timedelta(hours=5)

    ordenes = db.query(Orden).filter(Orden.fecha_creacion >= desde_utc).all()
    estado = lambda o: getattr(o.estado, "value", o.estado)

    # Pedidos y ventas por dia (ultimos 14 dias, para la grafica)
    dias = [hoy - timedelta(days=i) for i in range(13, -1, -1)]
    por_dia = {d: {"pedidos": 0, "ventas": 0.0} for d in dias}
    for o in ordenes:
        d = _dia_colombia(o.fecha_creacion)
        if d in por_dia and estado(o) not in ("cancelada", "rechazada"):
            por_dia[d]["pedidos"] += 1
            if estado(o) == "entregada":
                por_dia[d]["ventas"] += float(o.total or 0)

    def resumen_rango(desde):
        del_rango = [o for o in ordenes if _dia_colombia(o.fecha_creacion) >= desde]
        entregadas = [o for o in del_rango if estado(o) == "entregada"]
        ventas = sum(float(o.total or 0) for o in entregadas)
        return {
            "pedidos": len([o for o in del_rango if estado(o) not in ("cancelada", "rechazada")]),
            "entregados": len(entregadas),
            "cancelados": len([o for o in del_rango if estado(o) in ("cancelada", "rechazada")]),
            "ventas": ventas,
            "ticket_promedio": (ventas / len(entregadas)) if entregadas else 0,
        }

    # Lo mas vendido y los negocios que mas venden (ultimos 30 dias, entregados)
    entregadas_30 = [o for o in ordenes if estado(o) == "entregada"]
    ids_entregadas = [o.id for o in entregadas_30]
    top_productos = []
    if ids_entregadas:
        filas = db.query(
            ItemOrden.producto_id, func.sum(ItemOrden.cantidad), func.sum(ItemOrden.subtotal)
        ).filter(ItemOrden.orden_id.in_(ids_entregadas)).group_by(ItemOrden.producto_id) \
         .order_by(func.sum(ItemOrden.cantidad).desc()).limit(5).all()
        nombres = {p.id: p for p in db.query(Producto).filter(Producto.id.in_([f[0] for f in filas])).all()}
        for pid, cantidad, plata in filas:
            prod = nombres.get(pid)
            top_productos.append({
                "nombre": prod.nombre if prod else "Producto",
                "negocio": prod.negocio.nombre_negocio if prod and prod.negocio else "",
                "cantidad": int(cantidad or 0),
                "ventas": float(plata or 0),
            })

    ventas_negocio = {}
    for o in entregadas_30:
        ventas_negocio[o.negocio_id] = ventas_negocio.get(o.negocio_id, 0) + float(o.total or 0)
    negocios_map = {n.id: n for n in db.query(Negocio).filter(Negocio.id.in_(list(ventas_negocio.keys()))).all()} if ventas_negocio else {}
    top_negocios = sorted(
        [{"nombre": negocios_map[k].nombre_negocio if k in negocios_map else "Negocio", "ventas": v,
          "pedidos": len([o for o in entregadas_30 if o.negocio_id == k])}
         for k, v in ventas_negocio.items()],
        key=lambda x: x["ventas"], reverse=True,
    )[:5]

    # Ventas de siempre por negocio, para la pantalla de Negocios
    ventas_historicas = dict(db.query(Orden.negocio_id, func.sum(Orden.total))
                             .filter(Orden.estado == "entregada").group_by(Orden.negocio_id).all())

    negocios_activos = db.query(Negocio).filter(Negocio.estado == "activo").count()
    negocios_con_pedidos = len({o.negocio_id for o in ordenes if _dia_colombia(o.fecha_creacion) >= inicio_semana})
    minutos_5 = ahora - timedelta(minutes=5)

    mandados_semana = db.query(PedidoEspecial).filter(
        PedidoEspecial.fecha_creacion >= datetime.combine(inicio_semana, datetime.min.time()) + timedelta(hours=5)
    ).all()

    return {
        "hoy": resumen_rango(hoy),
        "semana": resumen_rango(inicio_semana),
        "mes": resumen_rango(inicio_ventana),
        "por_dia": [{"dia": d.isoformat(), **por_dia[d]} for d in dias],
        "top_productos": top_productos,
        "top_negocios": top_negocios,
        "ahora": {
            "en_curso": len([o for o in ordenes if estado(o) in
                             ("pendiente", "confirmada", "en_preparacion", "lista_para_retirar", "en_domicilio")]),
            "sin_aceptar": len([o for o in ordenes if estado(o) == "pendiente" and o.fecha_creacion <= minutos_5
                                and not (o.requiere_validacion and o.fecha_validacion is None)]),
        },
        "negocios": {
            "activos": negocios_activos,
            "con_pedidos_semana": negocios_con_pedidos,
            # La lista publica de negocios solo trae los activos, asi que la
            # pantalla de Negocios no tenia de donde contar los demas.
            "inactivos": db.query(Negocio).filter(Negocio.estado != "activo").count(),
        },
        "clientes_nuevos_semana": db.query(Usuario).filter(
            Usuario.tipo_usuario == "cliente",
            Usuario.fecha_creacion >= datetime.combine(inicio_semana, datetime.min.time()) + timedelta(hours=5),
        ).count(),
        "repartidores_activos": db.query(Usuario).filter(
            Usuario.tipo_usuario == "domiciliario", Usuario.estado == "activo"
        ).count(),
        "mandados_semana": {
            "total": len(mandados_semana),
            "entregados": len([m for m in mandados_semana if m.estado == "entregada"]),
        },
        "ventas_por_negocio": {str(k): float(v or 0) for k, v in ventas_historicas.items()},
        "productos_por_negocio": {str(k): int(v or 0) for k, v in db.query(Producto.negocio_id, func.count(Producto.id))
                                  .filter(Producto.estado == "activo").group_by(Producto.negocio_id).all()},
    }


# ============================================================================
# CONFIGURACIÓN: WHATSAPP DE SOPORTE
# ============================================================================

@router.get(
    "/configuracion/soporte",
    summary="Obtener el WhatsApp de soporte",
    description="Devuelve el número de WhatsApp al que se envían los mensajes de soporte.",
)
async def obtener_whatsapp_soporte(db: Session = Depends(get_db)):
    numero = _obtener_valor(db, CLAVE_WHATSAPP, "")

    return {
        "whatsapp": numero,
        "configurado": bool(numero),
    }


@router.put(
    "/configuracion/soporte",
    summary="Actualizar el WhatsApp de soporte",
    description="Solo administradores. Guarda el número de WhatsApp de soporte.",
)
async def actualizar_whatsapp_soporte(
    datos: dict,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _es_admin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede cambiar el WhatsApp de soporte",
        )

    numero = _normalizar_whatsapp(datos.get("whatsapp", ""))

    _guardar_valor(
        db,
        CLAVE_WHATSAPP,
        numero,
        "Número de WhatsApp al que llegan los mensajes de soporte",
    )

    registrar_log(
        db,
        usuario_id=current_user.id,
        accion="Configuración",
        tabla_afectada="configuracion_sistema",
        detalle=f"WhatsApp de soporte actualizado a {numero}",
    )

    return {
        "whatsapp": numero,
        "configurado": True,
        "mensaje": "Número de WhatsApp actualizado correctamente",
    }


# ============================================================================
# COSTO DEL DOMICILIO
# ============================================================================

@router.get(
    "/configuracion/domicilio",
    summary="Obtener el costo del domicilio",
    description="Devuelve el costo fijo por domicilio. Lo consulta el frontend "
                "para mostrar el mismo valor que cobra el servidor.",
)
async def obtener_costo_domicilio(db: Session = Depends(get_db)):
    from config import settings

    # Oct 2026: con zonas activas el carrito muestra "desde" (la zona mas
    # barata); el precio exacto sale de /domicilio/cotizar con la direccion.
    zonas = calculos.leer_zonas(db)
    extra = {
        "por_zonas": bool(zonas["activo"] and zonas["zonas"]),
        "desde": float(calculos.domicilio_minimo(db)),
    }

    # Sin configurar todavia: se usa el respaldo de config.py.
    valor = _obtener_valor(db, CLAVE_DOMICILIO, "")
    if not valor:
        return {
            "costo_domicilio": float(settings.COSTO_DOMICILIO_BASE),
            "configurado": False,
            **extra,
        }

    try:
        return {"costo_domicilio": float(valor), "configurado": True, **extra}
    except ValueError:
        # Alguien guardo basura: no se rompe el checkout por eso.
        return {
            "costo_domicilio": float(settings.COSTO_DOMICILIO_BASE),
            "configurado": False,
            **extra,
        }


# ============================================================================
# DOMICILIOS DE UN REPARTIDOR (oct 2026)
# ============================================================================
# Para que el super admin vea que hizo cada repartidor (hoy, semana o mes) y
# pueda cuadrar cuentas con el: cuanto cobro de domicilios y cuanto efectivo
# recibio en la puerta. El Excel se arma en el celular con estos mismos datos.

_ZONA_CO = timedelta(hours=5)   # Colombia es UTC-5 todo el año


def _inicio_periodo(periodo: str) -> datetime:
    ahora_co = datetime.utcnow() - _ZONA_CO
    hoy_co = ahora_co.replace(hour=0, minute=0, second=0, microsecond=0)
    if periodo == "semana":
        inicio = hoy_co - timedelta(days=hoy_co.weekday())      # desde el lunes
    elif periodo == "mes":
        inicio = hoy_co.replace(day=1)
    else:
        inicio = hoy_co
    return inicio + _ZONA_CO   # de vuelta a UTC, que es como se guarda


@router.get(
    "/repartidores/{repartidor_id}/domicilios",
    summary="Domicilios de un repartidor (hoy, semana o mes)",
)
async def domicilios_repartidor(
    repartidor_id: str,
    periodo: str = Query("hoy", pattern="^(hoy|semana|mes)$"),
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _es_admin(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Solo administradores")

    rep = db.query(Usuario).filter(Usuario.id == repartidor_id).first()
    if not rep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repartidor no encontrado")

    desde = _inicio_periodo(periodo)
    del_periodo = db.query(Orden).filter(
        Orden.domiciliario_id == rep.id,
        Orden.fecha_creacion >= desde,
    ).order_by(Orden.fecha_creacion.desc()).all()
    # Lo que tiene en la mano ahora mismo, sea del dia que sea
    en_curso = db.query(Orden).filter(
        Orden.domiciliario_id == rep.id,
        Orden.estado.in_(["lista_para_retirar", "en_domicilio"]),
    ).all()

    ordenes = {o.id: o for o in del_periodo}
    for o in en_curso:
        ordenes.setdefault(o.id, o)

    # Horas de cada paso, sacadas del seguimiento del pedido
    pasos = {}
    if ordenes:
        for s in db.query(SeguimientoOrden).filter(
            SeguimientoOrden.orden_id.in_(list(ordenes.keys()))
        ).order_by(SeguimientoOrden.fecha_creacion.asc()).all():
            nuevo = getattr(s.estado_nuevo, "value", s.estado_nuevo)
            pasos.setdefault(s.orden_id, {})[nuevo] = s.fecha_creacion

    def iso(f):
        return f.isoformat() if f else None

    lista, entregados, domicilios, efectivo = [], 0, 0.0, 0.0
    for o in sorted(ordenes.values(), key=lambda x: x.fecha_creacion, reverse=True):
        estado = getattr(o.estado, "value", o.estado)
        pago = getattr(o.metodo_pago, "value", o.metodo_pago)
        p = pasos.get(o.id, {})
        recogido = p.get("en_domicilio")
        entregado = o.fecha_entrega or p.get("entregada")
        segundos = int((entregado - recogido).total_seconds()) if (recogido and entregado) else None
        if estado == "entregada":
            entregados += 1
            domicilios += float(o.costo_domicilio or 0)
            if str(pago).lower() == "efectivo":
                efectivo += float(o.total or 0)
        lista.append({
            "id": str(o.id),
            "corto": str(o.id)[:8],
            "estado": estado,
            "negocio": o.negocio.nombre_negocio if o.negocio else "",
            "cliente": (o.cliente.nombre if o.cliente else "") or "",
            "direccion": o.direccion_entrega or "",
            "metodo_pago": pago,
            "total": float(o.total or 0),
            "costo_domicilio": float(o.costo_domicilio or 0),
            "creado": iso(o.fecha_creacion),
            "listo": iso(p.get("lista_para_retirar")),
            "recogido": iso(recogido),
            "entregado": iso(entregado),
            "segundos_recogido_entregado": segundos,
        })

    return {
        "repartidor": {
            "id": str(rep.id),
            "nombre": f"{rep.nombre or ''} {rep.apellido or ''}".strip(),
            "telefono": rep.telefono,
            "vehiculo": getattr(rep, "vehiculo", None),
        },
        "periodo": periodo,
        "resumen": {
            "entregados": entregados,
            "en_curso": len(en_curso),
            "domicilios_cobrados": domicilios,
            "efectivo_recibido": efectivo,
        },
        "pedidos": lista,
    }


@router.get(
    "/configuracion/domicilio/cotizar",
    summary="Cuánto cuesta el domicilio a un punto",
    description="Público. El checkout lo usa para mostrar la zona y el precio "
                "antes de confirmar; el servidor vuelve a calcularlo al crear la orden.",
)
async def cotizar_domicilio(
    lat: Optional[float] = Query(None, ge=-90, le=90),
    lng: Optional[float] = Query(None, ge=-180, le=180),
    db: Session = Depends(get_db),
):
    c = calculos.cotizar_domicilio(db, lat, lng)
    return {
        "costo_domicilio": float(c["costo"]) if c["costo"] is not None else None,
        "por_zonas": c["por_zonas"],
        "zona": c["zona"],
        "km": c["km"],
        "sin_punto": c["sin_punto"],
        "fuera": c["fuera"],
        "max_km": c["max_km"],
    }


@router.get(
    "/configuracion/zonas",
    summary="Zonas de domicilio",
    description="Centro, anillos y precio de cada zona. No tiene datos privados.",
)
async def obtener_zonas(db: Session = Depends(get_db)):
    return calculos.leer_zonas(db)


@router.put(
    "/configuracion/zonas",
    summary="Guardar las zonas de domicilio",
    description="Solo administradores.",
)
async def guardar_zonas(
    datos: dict,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _es_admin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede cambiar las zonas",
        )
    try:
        limpio = calculos.validar_zonas(datos)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    _guardar_valor(
        db,
        calculos.CLAVE_ZONAS,
        json.dumps(limpio, ensure_ascii=False),
        "Zonas de domicilio: centro, anillos y precio de cada zona",
    )
    resumen = ", ".join(f"{z['nombre']} hasta {z['hasta_km']:g} km ${z['precio']:,}".replace(",", ".")
                        for z in limpio["zonas"]) or "sin zonas"
    registrar_log(
        db,
        usuario_id=current_user.id,
        accion="Configuración",
        tabla_afectada="configuracion_sistema",
        detalle=f"Zonas de domicilio {'activas' if limpio['activo'] else 'apagadas'}: {resumen}",
    )
    return {
        **limpio,
        "mensaje": "Zonas guardadas" + ("" if limpio["activo"] else " (apagadas: se cobra el precio único)"),
    }


@router.put(
    "/configuracion/domicilio",
    summary="Actualizar el costo del domicilio",
    description="Solo administradores. Cambia el costo fijo por domicilio.",
)
async def actualizar_costo_domicilio(
    datos: dict,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _es_admin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede cambiar el costo del domicilio",
        )

    crudo = datos.get("costo_domicilio", datos.get("valor"))
    try:
        costo = float(str(crudo).replace(".", "").replace(",", "."))
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El costo debe ser un numero",
        )

    if not DOMICILIO_MINIMO <= costo <= DOMICILIO_MAXIMO:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"El costo debe estar entre {DOMICILIO_MINIMO} y {DOMICILIO_MAXIMO}",
        )

    anterior = _obtener_valor(db, CLAVE_DOMICILIO, "sin definir")

    _guardar_valor(
        db,
        CLAVE_DOMICILIO,
        str(int(costo)),
        "Costo fijo que se cobra por domicilio en cada orden",
    )

    registrar_log(
        db,
        usuario_id=current_user.id,
        accion="Configuración",
        tabla_afectada="configuracion_sistema",
        detalle=f"Costo de domicilio cambiado de {anterior} a {int(costo)}",
    )

    return {
        "costo_domicilio": costo,
        "configurado": True,
        "mensaje": f"El domicilio quedo en ${int(costo):,}".replace(",", "."),
    }
# ============================================================================
# ACTUALIZACION OBLIGATORIA DE LA APP (Android)
# ============================================================================
# Como el frontend ahora se carga desde Render (ver capacitor.config), un
# cambio de pantallas normal no necesita esto: le llega solo a todo el mundo.
# Esto es solo para el caso donde SI hace falta una version nueva del .apk
# (por ejemplo, un plugin nativo nuevo) y se quiere obligar a la gente a que
# actualice desde Play Store en vez de seguir usando una version vieja.

@router.get(
    "/configuracion/actualizacion",
    summary="Obtener el estado de actualizacion obligatoria",
    description="Publico: lo consulta la app en cada apertura para saber si "
                "debe forzar al usuario a actualizar desde Play Store.",
)
async def obtener_actualizacion(db: Session = Depends(get_db)):
    version_minima = _obtener_valor(db, CLAVE_VERSION_MINIMA, "0")
    obligatoria = _obtener_valor(db, CLAVE_ACTUALIZACION_OBLIGATORIA, "false")
    mensaje = _obtener_valor(
        db, CLAVE_MENSAJE_ACTUALIZACION,
        "Hay una actualizacion importante disponible. Actualiza para seguir usando Zippy.",
    )

    try:
        version_minima_int = int(version_minima)
    except ValueError:
        version_minima_int = 0

    return {
        "version_minima": version_minima_int,
        "obligatoria": obligatoria.lower() == "true",
        "mensaje": mensaje,
    }


@router.put(
    "/configuracion/actualizacion",
    summary="Configurar la actualizacion obligatoria",
    description="Solo super administradores. Define desde que versionCode de "
                "Android se debe forzar la actualizacion.",
)
async def actualizar_actualizacion(
    datos: dict,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not getattr(current_user, "es_super_admin", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un super administrador puede configurar la actualizacion obligatoria",
        )

    try:
        version_minima = int(datos.get("version_minima", 0))
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="version_minima debe ser un numero entero (el versionCode de Android)",
        )
    if version_minima < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="version_minima no puede ser negativo",
        )

    obligatoria = bool(datos.get("obligatoria", False))
    mensaje = str(datos.get("mensaje") or "").strip() or (
        "Hay una actualizacion importante disponible. Actualiza para seguir usando Zippy."
    )

    _guardar_valor(db, CLAVE_VERSION_MINIMA, str(version_minima), "versionCode minimo de Android requerido")
    _guardar_valor(db, CLAVE_ACTUALIZACION_OBLIGATORIA, "true" if obligatoria else "false", "Si se debe forzar la actualizacion")
    _guardar_valor(db, CLAVE_MENSAJE_ACTUALIZACION, mensaje, "Mensaje que ve el usuario cuando debe actualizar")

    registrar_log(
        db,
        usuario_id=current_user.id,
        accion="Configuración",
        tabla_afectada="configuracion_sistema",
        detalle=f"Actualizacion obligatoria configurada: version_minima={version_minima}, obligatoria={obligatoria}",
    )

    return {
        "version_minima": version_minima,
        "obligatoria": obligatoria,
        "mensaje": mensaje,
    }


# ============================================================================
# COSTO DEL MANDADO
# ============================================================================

@router.get(
    "/configuracion/mandado",
    summary="Obtener el costo del mandado",
    description="Devuelve la tarifa fija que cobra ZIPPYGO por un mandado, aparte "
                "de lo que valga la compra. La consulta el cliente antes de pedir "
                "y el repartidor para saber cuanto cobrar.",
)
async def obtener_costo_mandado(db: Session = Depends(get_db)):
    valor = _obtener_valor(db, CLAVE_MANDADO, "")
    if not valor:
        return {"costo_mandado": float(MANDADO_POR_DEFECTO), "configurado": False}
    try:
        return {"costo_mandado": float(valor), "configurado": True}
    except ValueError:
        # Alguien guardo basura: no se rompe el pedido por eso.
        return {"costo_mandado": float(MANDADO_POR_DEFECTO), "configurado": False}


@router.put(
    "/configuracion/mandado",
    summary="Actualizar el costo del mandado",
    description="Solo administradores.",
)
async def actualizar_costo_mandado(
    datos: dict,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _es_admin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un administrador puede cambiar el costo del mandado",
        )

    crudo = datos.get("costo_mandado", datos.get("valor"))
    try:
        costo = float(str(crudo).replace(".", "").replace(",", "."))
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El costo debe ser un numero",
        )

    if not MANDADO_MINIMO <= costo <= MANDADO_MAXIMO:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"El costo del mandado debe estar entre {MANDADO_MINIMO} y {MANDADO_MAXIMO}",
        )

    _guardar_valor(db, CLAVE_MANDADO, str(int(costo)), "Tarifa fija por mandado")
    registrar_log(
        db,
        usuario_id=current_user.id,
        accion="Configuración",
        tabla_afectada="configuracion_sistema",
        detalle=f"Costo del mandado cambiado a {int(costo)}",
    )
    db.commit()
    return {"costo_mandado": costo, "configurado": True}


# ============================================================================
# PAGO CON TRANSFERENCIA POR QR (nov 2026) - ver pago_qr.py
# La cuenta de ZIPPYGO: el súper admin sube la imagen del QR y escribe el
# titular, el banco y la llave. El repartidor muestra ese QR al entregar.
# ============================================================================

class PagoQRUpdate(BaseModel):
    activo: Optional[bool] = None
    titular: Optional[str] = None
    banco: Optional[str] = None
    llave: Optional[str] = None


def _solo_admins(usuario: Usuario):
    if not _es_admin(usuario):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Solo administradores")


@router.get("/pago-qr/", summary="Cuenta de ZIPPYGO para cobrar con QR")
async def ver_pago_qr(current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    _solo_admins(current_user)
    return pago_qr.leer(db)


@router.put("/pago-qr/", summary="Cambiar los datos de la cuenta o encender/apagar")
async def cambiar_pago_qr(
    datos: PagoQRUpdate,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _solo_admins(current_user)
    cambios = {}
    for campo in ("titular", "banco", "llave"):
        valor = getattr(datos, campo)
        if valor is not None:
            cambios[campo] = valor.strip()[:120]
    if datos.activo is not None:
        if datos.activo and not pago_qr.leer(db).get("qr"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Primero sube la imagen del QR")
        cambios["activo"] = bool(datos.activo)
    resultado = pago_qr.guardar(db, cambios)
    registrar_log(db, usuario_id=current_user.id, accion="Configuración", tabla_afectada="configuracion_sistema",
                  detalle="Pago con QR: " + ", ".join(f"{k}={v}" for k, v in cambios.items()))
    return resultado


@router.post("/pago-qr/imagen", summary="Subir la imagen del QR de ZIPPYGO")
async def subir_qr(
    file: UploadFile = File(...),
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _solo_admins(current_user)
    contenido = await file.read()
    if len(contenido) > 10 * 1024 * 1024:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La imagen pesa demasiado (máximo 10 MB)")
    try:
        # Tamaño de documento: un QR achicado de más no se deja escanear
        webp = imagenes.documento(contenido)
    except imagenes.ImagenInvalida:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No pudimos leer esa imagen. Prueba con otra")
    try:
        url = subir_archivo(webp, f"pago-qr/{_uuid.uuid4()}.webp", "image/webp", cache=imagenes.CACHE)
    except SupabaseStorageError as e:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(e))
    resultado = pago_qr.guardar(db, {"qr": url})
    registrar_log(db, usuario_id=current_user.id, accion="Configuración", tabla_afectada="configuracion_sistema",
                  detalle="Pago con QR: imagen del QR cambiada")
    return resultado


@router.delete("/pago-qr/imagen", summary="Quitar el QR (apaga el pago con transferencia)")
async def quitar_qr(current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    _solo_admins(current_user)
    resultado = pago_qr.guardar(db, {"qr": None, "activo": False})
    registrar_log(db, usuario_id=current_user.id, accion="Configuración", tabla_afectada="configuracion_sistema",
                  detalle="Pago con QR: QR quitado y cobro apagado")
    return resultado


# ============================================================================
# REGLAS (nov 2026): interruptores de "Invita a un amigo" y de exigir
# ubicación y horario a los negocios (ver reglas.py)
# ============================================================================

@router.get("/reglas/", summary="Interruptores de invitaciones y datos de negocios")
async def ver_reglas(current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    _solo_admins(current_user)
    import reglas
    valores = reglas.todas(db, fresco=True)
    incompletos = [{"nombre": n.nombre_negocio, "faltan": n.faltan_datos()}
                   for n in db.query(Negocio).filter(Negocio.estado == "activo").all() if n.faltan_datos()]
    con_regalo = db.query(func.coalesce(func.sum(Usuario.domicilios_gratis), 0)).scalar() or 0
    usados = db.query(Orden).filter(Orden.domicilio_gratis == True).count()  # noqa: E712
    return {**valores, "negocios_incompletos": incompletos,
            "domicilios_gratis_pendientes": int(con_regalo), "domicilios_gratis_usados": usados}


@router.put("/reglas/", summary="Encender o apagar las reglas")
async def cambiar_reglas(datos: dict, current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    _solo_admins(current_user)
    import reglas
    cambios = {k: bool(v) for k, v in datos.items() if k in reglas.CLAVES}
    valores = reglas.guardar(db, cambios)
    for k, v in cambios.items():
        registrar_log(db, usuario_id=current_user.id, accion="Configuración", tabla_afectada="configuracion_sistema",
                      detalle=f"Regla {k} {'encendida' if v else 'apagada'}")
    db.commit()
    return valores


# ============================================================================
# ESPERANDO REPARTIDOR (nov 2026): pedidos listos y mandados que nadie toma
# ============================================================================

def _esperando(db: Session) -> list:
    ahora = datetime.utcnow()
    desde = ahora - timedelta(hours=12)
    salida = []
    for o in db.query(Orden).filter(Orden.estado == "lista_para_retirar", Orden.domiciliario_id.is_(None),
                                    Orden.fecha_creacion >= desde).all():
        listo = o.fecha_ultima_actualizacion or o.fecha_creacion
        salida.append({"id": str(o.id), "corto": "#" + str(o.id)[:8], "tipo": "pedido",
                       "donde": o.negocio.nombre_negocio if o.negocio else "Negocio",
                       "direccion": o.direccion_entrega or "", "minutos": int((ahora - listo).total_seconds() // 60)})
    for m in db.query(PedidoEspecial).filter(PedidoEspecial.estado == "pendiente", PedidoEspecial.domiciliario_id.is_(None),
                                             PedidoEspecial.fecha_creacion >= desde).all():
        salida.append({"id": str(m.id), "corto": "#PE" + str(m.id).replace("-", "")[-4:].upper(), "tipo": "mandado",
                       "donde": "Mandado", "direccion": m.barrio or m.direccion or "",
                       "minutos": int((ahora - m.fecha_creacion).total_seconds() // 60)})
    return sorted(salida, key=lambda x: -x["minutos"])


@router.get("/esperando-repartidor/", summary="Pedidos listos y mandados sin repartidor")
async def esperando_repartidor(current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    _solo_admins(current_user)
    from models import EstadoUsuario
    en_linea = db.query(Usuario).filter(Usuario.tipo_usuario == "domiciliario", Usuario.estado == EstadoUsuario.ACTIVO,
                                        Usuario.fcm_token.isnot(None)).count()
    return {"esperando": _esperando(db), "repartidores_con_app": en_linea}


@router.post("/esperando-repartidor/avisar", summary="Volver a avisarles a los repartidores")
async def avisar_repartidores(current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    _solo_admins(current_user)
    from models import EstadoUsuario
    from push import notificar_usuarios
    lista = _esperando(db)
    if not lista:
        return {"avisados": 0}
    repartidores = db.query(Usuario).filter(Usuario.tipo_usuario == "domiciliario", Usuario.estado == EstadoUsuario.ACTIVO,
                                            Usuario.fcm_token.isnot(None)).all()
    texto = f"Hay {len(lista)} {'pedido esperando' if len(lista) == 1 else 'pedidos esperando'} repartidor. El más viejo lleva {lista[0]['minutos']} min."
    notificar_usuarios(db, repartidores, guardar=False, tipo="recordatorio_tomar", titulo="¡Pedidos sin repartidor!",
                       mensaje=texto, relacionado_tabla="ordenes", relacionado_id=None)
    db.commit()
    return {"avisados": len(repartidores)}


# ============================================================================
# Pedidos abiertos: el súper admin los ve todos y los puede cancelar (dic 2026)
#
# Antes un pedido o mandado olvidado (de prueba, o que nadie tomó) solo se
# podía cancelar a mano en la base de datos. Aquí salen todos los que siguen
# abiertos, sin importar cuántos días lleven, con un botón para cancelarlos.
# Cancelar no borra nada: el pedido queda como "cancelado" en el historial.
# ============================================================================

ESTADOS_ORDEN_ABIERTA = ["pendiente", "confirmada", "en_preparacion", "lista_para_retirar", "en_domicilio"]
ESTADOS_MANDADO_ABIERTO = ["pendiente", "en_camino"]
TEXTO_ESTADO = {
    "pendiente": "Sin aceptar", "confirmada": "Confirmado", "en_preparacion": "Preparando",
    "lista_para_retirar": "Listo, sin repartidor", "en_domicilio": "En camino", "en_camino": "En camino",
}
MOTIVOS_CANCELAR = {
    "cliente": "El cliente pidió cancelarlo",
    "prueba": "Era un pedido de prueba",
    "sin_repartidor": "Ningún repartidor lo pudo tomar",
    "negocio": "El negocio no lo pudo atender",
    "otro": "Cancelado por soporte",
}


class CancelarAbierto(BaseModel):
    motivo: str = "otro"


def _minutos(desde) -> int:
    return int((datetime.utcnow() - desde).total_seconds() // 60) if desde else 0


def _quien(u) -> dict:
    if not u:
        return None
    return {"nombre": f"{u.nombre or ''} {u.apellido or ''}".strip(), "telefono": u.telefono}


@router.get("/abiertos/", summary="Pedidos y mandados que siguen abiertos")
async def pedidos_abiertos(current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    _solo_admins(current_user)
    salida = []
    for o in db.query(Orden).filter(Orden.estado.in_(ESTADOS_ORDEN_ABIERTA)).all():
        estado = getattr(o.estado, "value", o.estado)
        items = list(o.items or [])
        salida.append({
            "id": str(o.id), "tipo": "pedido", "corto": "#" + str(o.id)[:8],
            "estado": estado, "estado_texto": TEXTO_ESTADO.get(estado, estado),
            "donde": o.negocio.nombre_negocio if o.negocio else "Negocio",
            "detalle": ", ".join(f"{it.cantidad} {getattr(it.producto, 'nombre', 'producto')}" for it in items[:4]),
            "total": float(o.total or 0), "direccion": o.direccion_entrega or "",
            "cliente": _quien(o.cliente), "repartidor": _quien(o.domiciliario),
            "fecha_creacion": o.fecha_creacion.isoformat() if o.fecha_creacion else None,
            "minutos": _minutos(o.fecha_creacion),
        })
    for m in db.query(PedidoEspecial).filter(PedidoEspecial.estado.in_(ESTADOS_MANDADO_ABIERTO)).all():
        cliente = db.query(Usuario).filter(Usuario.id == m.cliente_id).first()
        rep = db.query(Usuario).filter(Usuario.id == m.domiciliario_id).first() if m.domiciliario_id else None
        items = m.items or []
        salida.append({
            "id": str(m.id), "tipo": "mandado", "corto": "#PE" + str(m.id).replace("-", "")[-4:].upper(),
            "estado": m.estado, "estado_texto": TEXTO_ESTADO.get(m.estado, m.estado),
            "donde": "Mandado" + (f" · {m.origen}" if m.origen else ""),
            "detalle": ", ".join(str(it.get("descripcion", "")) for it in items[:4] if isinstance(it, dict)),
            "total": float(m.costo_servicio or 0), "direccion": m.barrio or m.direccion or "",
            "cliente": _quien(cliente), "repartidor": _quien(rep),
            "fecha_creacion": m.fecha_creacion.isoformat() if m.fecha_creacion else None,
            "minutos": _minutos(m.fecha_creacion),
        })
    salida.sort(key=lambda x: -x["minutos"])
    return {"total": len(salida), "pedidos": salida, "motivos": MOTIVOS_CANCELAR}


@router.post("/abiertos/{tipo}/{item_id}/cancelar", summary="El súper admin cancela un pedido o mandado")
async def cancelar_abierto(tipo: str, item_id: _uuid.UUID, datos: CancelarAbierto,
                           current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    _solo_admins(current_user)
    from push import notificar_usuario
    motivo = MOTIVOS_CANCELAR.get(datos.motivo, MOTIVOS_CANCELAR["otro"])

    if tipo == "mandado":
        m = db.query(PedidoEspecial).filter(PedidoEspecial.id == item_id).first()
        if not m:
            raise HTTPException(status_code=404, detail="Mandado no encontrado")
        if m.estado not in ESTADOS_MANDADO_ABIERTO:
            raise HTTPException(status_code=400, detail="Este mandado ya se entregó o ya estaba cancelado")
        m.estado = "cancelada"
        corto = "#PE" + str(m.id).replace("-", "")[-4:].upper()
        try:
            cliente = db.query(Usuario).filter(Usuario.id == m.cliente_id).first()
            notificar_usuario(db, cliente, "mandado_cancelado", "Mandado cancelado",
                              f"Tu mandado {corto} fue cancelado por ZIPPYGO: {motivo.lower()}.",
                              relacionado_tabla="pedidos_especiales", relacionado_id=m.id)
            if m.domiciliario_id:
                rep = db.query(Usuario).filter(Usuario.id == m.domiciliario_id).first()
                notificar_usuario(db, rep, "mandado_cancelado", "Mandado cancelado",
                                  f"El mandado {corto} fue cancelado por soporte. Ya no tienes que llevarlo.",
                                  relacionado_tabla="pedidos_especiales", relacionado_id=m.id)
        except Exception as e:
            print(f"[abiertos] no se pudo avisar: {e}")
    elif tipo == "pedido":
        o = db.query(Orden).filter(Orden.id == item_id).first()
        if not o:
            raise HTTPException(status_code=404, detail="Pedido no encontrado")
        anterior = getattr(o.estado, "value", o.estado)
        if anterior not in ESTADOS_ORDEN_ABIERTA:
            raise HTTPException(status_code=400, detail="Este pedido ya se entregó o ya estaba cancelado")
        # Se devuelve el stock que se descontó al crear el pedido
        for it in o.items or []:
            if it.producto:
                it.producto.stock = (it.producto.stock or 0) + (it.cantidad or 0)
        o.estado = "cancelada"
        o.fecha_ultima_actualizacion = datetime.utcnow()
        try:
            from routes_invitaciones import devolver_domicilio_gratis
            devolver_domicilio_gratis(db, o)
        except Exception as e:
            print(f"[abiertos] no se pudo devolver el domicilio gratis: {e}")
        db.add(SeguimientoOrden(orden_id=o.id, estado_anterior=anterior, estado_nuevo="cancelada",
                                descripcion=f"Cancelado por soporte: {motivo}", fecha_creacion=datetime.utcnow()))
        corto = "#" + str(o.id)[:8]
        nombre = o.negocio.nombre_negocio if o.negocio else "el negocio"
        try:
            notificar_usuario(db, o.cliente, "pedido_cancelado", "Pedido cancelado",
                              f"Tu pedido {corto} de {nombre} fue cancelado por ZIPPYGO: {motivo.lower()}.",
                              relacionado_tabla="ordenes", relacionado_id=o.id)
            if o.negocio and o.negocio.vendedor:
                notificar_usuario(db, o.negocio.vendedor, "pedido_cancelado", "Pedido cancelado",
                                  f"El pedido {corto} fue cancelado por soporte. No tienes que prepararlo.",
                                  relacionado_tabla="ordenes", relacionado_id=o.id)
            if o.domiciliario:
                notificar_usuario(db, o.domiciliario, "pedido_cancelado", "Pedido cancelado",
                                  f"El pedido {corto} de {nombre} fue cancelado por soporte. Ya no tienes que llevarlo.",
                                  relacionado_tabla="ordenes", relacionado_id=o.id)
        except Exception as e:
            print(f"[abiertos] no se pudo avisar: {e}")
    else:
        raise HTTPException(status_code=400, detail="Tipo no válido")

    registrar_log(db, usuario_id=current_user.id, accion="Cancelar pedido", tabla_afectada="pedidos_especiales" if tipo == "mandado" else "ordenes",
                  registro_id=item_id, detalle=f"{corto}: {motivo}")
    db.commit()
    return {"ok": True}
