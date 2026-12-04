# ============================================================================
# models.py - Modelos SQLAlchemy para TOUTAIN
# ============================================================================

from sqlalchemy import (
    Column, String, Integer, Float, DateTime, Date, Boolean, Text, 
    ForeignKey, Numeric, Time, JSON, CheckConstraint, UniqueConstraint,
    DECIMAL, Enum as SQLEnum
)
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID
from config import Base
from datetime import datetime, timedelta
import uuid
import enum

# ============================================================================
# ENUMS (Valores constantes)
# ============================================================================

class TipoUsuario(str, enum.Enum):
    CLIENTE = "cliente"
    VENDEDOR = "vendedor"
    DOMICILIARIO = "domiciliario"
    ADMIN = "admin"
    # Oct 2026: conductor de moto independiente (viajes). No es empleado de
    # ZIPPYGO: solo aparece en la app para que los pasajeros lo encuentren.
    CONDUCTOR = "conductor"

class EstadoUsuario(str, enum.Enum):
    ACTIVO = "activo"
    INACTIVO = "inactivo"
    SUSPENDIDO = "suspendido"
    ELIMINADO = "eliminado"

class EstadoNegocio(str, enum.Enum):
    ACTIVO = "activo"
    INACTIVO = "inactivo"
    SUSPENDIDO = "suspendido"

class EstadoProducto(str, enum.Enum):
    ACTIVO = "activo"
    INACTIVO = "inactivo"
    DESCONTINUADO = "descontinuado"

class EstadoOrden(str, enum.Enum):
    PENDIENTE = "pendiente"
    CONFIRMADA = "confirmada"
    EN_PREPARACION = "en_preparacion"
    LISTA_PARA_RETIRAR = "lista_para_retirar"
    EN_DOMICILIO = "en_domicilio"
    ENTREGADA = "entregada"
    CANCELADA = "cancelada"
    RECHAZADA = "rechazada"

class MetodoPago(str, enum.Enum):
    EFECTIVO = "efectivo"
    TARJETA = "tarjeta"
    TRANSFERENCIA = "transferencia"
    BILLETERA = "billetera"

class EstadoPago(str, enum.Enum):
    PENDIENTE = "pendiente"
    COMPLETADO = "completado"
    RECHAZADO = "rechazado"
    REEMBOLSADO = "reembolsado"

class TipoTransaccion(str, enum.Enum):
    COMPRA = "compra"
    REEMBOLSO = "reembolso"
    COMISION_TOUTAIN = "comision_toutain"
    RETIRO_VENDEDOR = "retiro_vendedor"
    BONO = "bono"
    PENALIZACION = "penalizacion"

# ============================================================================
# TABLA: USUARIOS
# ============================================================================

class Usuario(Base):
    __tablename__ = "usuarios"

    # El correo NO es unico por si solo: una misma persona puede tener cuenta de
    # cliente y de vendedor con el mismo correo. Lo unico es la pareja
    # (email, tipo_usuario). Tenerlo como unique=True en la columna era lo que
    # contradecia al resto del codigo, que si asume varias cuentas por correo.
    __table_args__ = (
        UniqueConstraint("email", "tipo_usuario", name="uq_usuarios_email_tipo"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(255), nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    nombre = Column(String(150), nullable=False)
    apellido = Column(String(150), nullable=False)
    telefono = Column(String(20))
    documento = Column(String(50))
    foto_perfil = Column(String(500))
    tipo_usuario = Column(SQLEnum(TipoUsuario, native_enum=False, values_callable=lambda x: [e.value for e in x]), nullable=False, index=True)
    estado = Column(SQLEnum(EstadoUsuario, native_enum=False, values_callable=lambda x: [e.value for e in x]), default=EstadoUsuario.ACTIVO, index=True)
    es_verificado = Column(Boolean, default=False)
    es_super_admin = Column(Boolean, default=False, nullable=False)
    codigo_verificacion = Column(String(10))
    codigo_verificacion_expira = Column(DateTime)
    metodo_verificacion = Column(String(10))
    fecha_creacion = Column(DateTime, default=datetime.utcnow)
    fecha_ultima_actualizacion = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    fecha_eliminacion = Column(DateTime)
    latitud = Column(DECIMAL(10, 8))
    longitud = Column(DECIMAL(11, 8))
    # Veces que un repartidor reporto a este cliente; con 2 se suspende la cuenta
    reportes_cliente = Column(Integer, default=0, nullable=False)

    # Datos del vehículo (solo domiciliarios)
    vehiculo = Column(String(20))   # moto, bicicleta, carro
    placa = Column(String(10))
    # Promedio de estrellas que le han puesto como repartidor. Se guarda ya
    # calculado para no recorrer todas las resenas cada vez que se lista.
    calificacion_promedio = Column(DECIMAL(3, 2), default=0)
    total_calificaciones = Column(Integer, default=0, nullable=False)

    # Token de FCM para notificaciones push (se sobreescribe con el último dispositivo que inició sesión)
    fcm_token = Column(String(255))
    # Dic 2026: el celular tiene la app nueva de Android que dibuja sola el
    # aviso tipo llamada (timbre que se repite y botones). Solo a esos se les
    # manda el aviso "solo datos"; los demas lo reciben como siempre. Lo
    # manda la app junto con el fcm_token cada vez que abre (ver push.js).
    push_llamada = Column(Boolean, default=False)
    # Nov 2026: avisos de novedades y promociones (ver routes_avisos.py).
    # None = todavia no se le ha preguntado; Apple exige permiso explicito.
    acepta_novedades = Column(Boolean)
    # Nov 2026: "Invita a un amigo" (ver routes_invitaciones.py)
    codigo_invitacion = Column(String(20), unique=True, index=True)
    invitado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    domicilios_gratis = Column(Integer, default=0)
    invitacion_premiada = Column(Boolean, default=False)

    # Relaciones
    negocio = relationship("Negocio", back_populates="vendedor", uselist=False)
    ordenes_cliente = relationship("Orden", foreign_keys="Orden.cliente_id", back_populates="cliente")
    ordenes_domiciliario = relationship("Orden", foreign_keys="Orden.domiciliario_id", back_populates="domiciliario")
    transacciones = relationship("Transaccion", back_populates="usuario")
    resenas = relationship("ResenaCalificacion", foreign_keys="ResenaCalificacion.cliente_id", back_populates="cliente")
    notificaciones = relationship("Notificacion", back_populates="usuario")
    direcciones = relationship("Direccion", back_populates="usuario")
    carritos = relationship("Carrito", back_populates="cliente")
    favoritos = relationship("Favorito", back_populates="cliente")
    tickets_soporte = relationship("SoporteTicket", back_populates="usuario")

    def __repr__(self):
        return f"<Usuario {self.email}>"

# ============================================================================
# TABLA: NEGOCIOS
# ============================================================================

class Negocio(Base):
    __tablename__ = "negocios"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    vendedor_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, unique=True, index=True)
    nombre_negocio = Column(String(255), nullable=False)
    descripcion = Column(Text)
    logo = Column(String(500))
    # Nov 2026: fotos de la carta (hasta 4 páginas). El cliente las ve con
    # "Ver la carta" en la tienda. Lista de URLs públicas (webp).
    fotos_carta = Column(JSON, default=[])
    # Nov 2026: cuando se les aviso a los clientes que este negocio llego
    # (una sola vez por negocio, ver routes_avisos.anunciar_si_toca)
    anunciado_en = Column(DateTime)
    # Nov 2026: "Cerrar por hoy". Mientras esta fecha sea hoy (hora Colombia)
    # o después, la tienda sale cerrada aunque esté dentro de su horario.
    cerrado_hasta = Column(Date)
    imagen_portada = Column(String(500))
    categoria = Column(String(100), nullable=False, index=True)
    es_servicio = Column(Boolean, default=False, nullable=False)
    estado = Column(SQLEnum(EstadoNegocio, native_enum=False, values_callable=lambda x: [e.value for e in x]), default=EstadoNegocio.ACTIVO, index=True)
    calificacion_promedio = Column(DECIMAL(3, 2), default=0)
    total_ordenes = Column(Integer, default=0)
    es_verificado = Column(Boolean, default=False)
    
    # Ubicación
    ciudad = Column(String(100))
    direccion = Column(String(500))
    latitud = Column(DECIMAL(10, 8), index=True)
    longitud = Column(DECIMAL(11, 8), index=True)
    
    # Contacto
    telefono = Column(String(20))
    whatsapp = Column(String(20))
    
    # Horarios
    hora_apertura = Column(Time)
    hora_cierre = Column(Time)
    dias_operacion = Column(String(100))
    
    # Datos bancarios
    banco = Column(String(100))
    cuenta_tipo = Column(String(50))
    cuenta_numero = Column(String(50))
    
    fecha_creacion = Column(DateTime, default=datetime.utcnow)
    fecha_ultima_actualizacion = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relaciones
    vendedor = relationship("Usuario", back_populates="negocio")
    productos = relationship("Producto", back_populates="negocio", cascade="all, delete-orphan")
    ordenes = relationship("Orden", back_populates="negocio")
    resenas = relationship("ResenaCalificacion", back_populates="negocio")
    carritos = relationship("Carrito", back_populates="negocio")
    cupones = relationship("CuponDescuento", back_populates="negocio")

    def __repr__(self):
        return f"<Negocio {self.nombre_negocio}>"

    _DIAS_SEMANA_ES = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']  # weekday(): 0=Lunes

    def faltan_datos(self):
        """Lo que le falta al negocio para salir abierto cuando el súper admin
        exige datos completos (nov 2026)."""
        faltan = []
        if self.latitud is None or self.longitud is None:
            faltan.append("ubicacion")
        if not self.hora_apertura or not self.hora_cierre or not (self.dias_operacion or "").strip():
            faltan.append("horario")
        return faltan

    @property
    def cerrado_aviso(self):
        """Texto para el cliente si la tienda está cerrada por una razón que no
        es su horario normal (cerrada por hoy o datos incompletos). None si no."""
        hoy = (datetime.utcnow() - timedelta(hours=5)).date()
        if self.cerrado_hasta and self.cerrado_hasta >= hoy:
            apertura = self.proxima_apertura_texto()
            return "Cerrado por hoy · " + (apertura.replace("Abre", "abre mañana") if apertura else "abre mañana")
        try:
            import reglas
            if reglas.activa("exigir_datos_negocio") and self.faltan_datos():
                return "Tienda cerrada por ahora"
        except Exception:
            pass
        return None

    def esta_abierto(self, ahora_utc=None):
        """
        True si el negocio esta dentro de su horario configurado
        (hora_apertura, hora_cierre, dias_operacion). Si el vendedor nunca
        configuro horario, se asume que esta abierto siempre.

        La comparacion se hace en hora de Colombia (UTC-5, sin horario de
        verano) porque hora_apertura/hora_cierre se guardan como el vendedor
        las ve en su pantalla (hora local), pero el servidor trabaja en UTC.
        """
        if self.cerrado_aviso:
            return False
        if not self.hora_apertura or not self.hora_cierre:
            return True

        ahora_utc = ahora_utc or datetime.utcnow()
        ahora_co = ahora_utc - timedelta(hours=5)

        if self.dias_operacion:
            dias = [d.strip() for d in self.dias_operacion.split(',') if d.strip()]
            if dias and self._DIAS_SEMANA_ES[ahora_co.weekday()] not in dias:
                return False

        minutos_ahora = ahora_co.hour * 60 + ahora_co.minute
        min_apertura = self.hora_apertura.hour * 60 + self.hora_apertura.minute
        min_cierre = self.hora_cierre.hour * 60 + self.hora_cierre.minute

        if min_cierre > min_apertura:
            return min_apertura <= minutos_ahora < min_cierre
        # Horario que cruza medianoche (ej: 8:00 p.m. - 2:00 a.m.)
        return minutos_ahora >= min_apertura or minutos_ahora < min_cierre

    def proxima_apertura_texto(self):
        """Texto corto tipo 'Abre a las 8:00 a.m.' para mostrarle al cliente."""
        if not self.hora_apertura:
            return None
        h = self.hora_apertura.hour
        m = self.hora_apertura.minute
        ampm = 'p.m.' if h >= 12 else 'a.m.'
        h12 = h % 12 or 12
        return f"Abre a las {h12}:{m:02d} {ampm}"

# ============================================================================
# TABLA: PRODUCTOS
# ============================================================================

class Producto(Base):
    __tablename__ = "productos"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    negocio_id = Column(UUID(as_uuid=True), ForeignKey("negocios.id"), nullable=False, index=True)
    nombre = Column(String(255), nullable=False)
    descripcion = Column(Text)
    precio = Column(DECIMAL(10, 2), nullable=False)
    precio_original = Column(DECIMAL(10, 2))
    descuento_porcentaje = Column(DECIMAL(5, 2), default=0)
    oferta_expira = Column(DateTime, nullable=True)  # fecha/hora en que termina la oferta (si aplica)
    stock = Column(Integer, nullable=False, default=0)
    stock_minimo = Column(Integer, default=5)
    sku = Column(String(100), unique=True)
    
    # Imágenes
    imagenes = Column(JSON, default=[])
    # Nov 2026: ids de los adicionales (tabla adicionales) que el cliente
    # puede agregarle a este producto: gomas, shot, extra queso...
    adicionales = Column(JSON, default=[])
    # Nov 2026: tamaños y con/sin licor (solo negocios Granizados, ver opciones_producto.py)
    opciones = Column(JSON)
    
    # Categorización
    categoria = Column(String(100), index=True)
    subcategoria = Column(String(100))
    
    # Visibilidad
    es_visible = Column(Boolean, default=True, index=True)
    estado = Column(SQLEnum(EstadoProducto, native_enum=False, values_callable=lambda x: [e.value for e in x]), default=EstadoProducto.ACTIVO, index=True)
    
    # Métricas
    total_vendidos = Column(Integer, default=0)
    calificacion_promedio = Column(DECIMAL(3, 2), default=0)
    
    fecha_creacion = Column(DateTime, default=datetime.utcnow)
    fecha_ultima_actualizacion = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relaciones
    negocio = relationship("Negocio", back_populates="productos")
    items_orden = relationship("ItemOrden", back_populates="producto")
    items_carrito = relationship("ItemCarrito", back_populates="producto")
    favoritos = relationship("Favorito", back_populates="producto")

    def __repr__(self):
        return f"<Producto {self.nombre}>"

    @property
    def en_oferta(self):
        """True si el producto tiene una oferta activa (no expirada) en este momento."""
        return bool(self.oferta_expira is not None and self.oferta_expira > datetime.utcnow())

# ============================================================================
# TABLA: ÓRDENES
# ============================================================================

class Orden(Base):
    __tablename__ = "ordenes"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cliente_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, index=True)
    negocio_id = Column(UUID(as_uuid=True), ForeignKey("negocios.id"), nullable=False, index=True)
    domiciliario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True, index=True)
    
    # Estados
    estado = Column(SQLEnum(EstadoOrden, native_enum=False, values_callable=lambda x: [e.value for e in x]), default=EstadoOrden.PENDIENTE, index=True)
    
    # Montos
    subtotal = Column(DECIMAL(10, 2), nullable=False)
    descuento = Column(DECIMAL(10, 2), default=0)
    costo_domicilio = Column(DECIMAL(10, 2), default=0)
    impuesto = Column(DECIMAL(10, 2), default=0)
    total = Column(DECIMAL(10, 2), nullable=False)
    
    # Pago
    metodo_pago = Column(SQLEnum(MetodoPago, native_enum=False, values_callable=lambda x: [e.value for e in x]), nullable=False)
    estado_pago = Column(SQLEnum(EstadoPago, native_enum=False, values_callable=lambda x: [e.value for e in x]), default=EstadoPago.PENDIENTE, index=True)
    
    # Notas
    notas_cliente = Column(Text)
    notas_vendedor = Column(Text)
    
    # Dirección de entrega
    direccion_entrega = Column(String(500))
    latitud_entrega = Column(DECIMAL(10, 8))
    longitud_entrega = Column(DECIMAL(11, 8))
    # Oct 2026: zona de domicilio en la que cayo la direccion y su distancia
    # al centro (vacios si se cobro precio unico)
    zona_domicilio = Column(String(40))
    distancia_km = Column(DECIMAL(6, 2))
    
    # Tiempos
    fecha_creacion = Column(DateTime, default=datetime.utcnow, index=True)
    fecha_confirmacion = Column(DateTime)
    fecha_entrega = Column(DateTime)
    hora_entrega_estimada = Column(Time)
    
    # Seguimiento
    numero_rastreo = Column(String(100))
    # Codigo corto (formato ZP-0000) que el repartidor le muestra al vendedor
    # al recoger el pedido; el vendedor lo valida antes de entregarselo.
    codigo_recogida = Column(String(10), index=True)

    # Seguridad (sep 2026): el primer pedido de un cliente lo valida soporte
    # antes de que le llegue al negocio. Si el repartidor reporta al cliente
    # (no salio, direccion falsa...), el motivo queda aqui.
    requiere_validacion = Column(Boolean, default=False, nullable=False)
    fecha_validacion = Column(DateTime)
    reporte_motivo = Column(String(60))
    # Nov 2026: pago con transferencia por QR (ver pago_qr.py). El repartidor
    # marca que el cliente le mostró el pago -> "por_verificar"; un súper
    # admin revisa el banco de ZIPPYGO -> "llego" o "no_llego".
    transferencia_estado = Column(String(20), index=True)
    transferencia_revisada = Column(DateTime)
    transferencia_revisor_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"))
    # Nov 2026: domicilio gratis por "Invita a un amigo". costo_domicilio queda
    # en 0 para el cliente y aquí se guarda lo que ZIPPYGO le paga al repartidor.
    domicilio_gratis = Column(Boolean, default=False)
    domicilio_regalo = Column(DECIMAL(10, 2))
    # Dic 2026: el domicilio gratis vino de un cupón (ver cupones.py)
    cupon_id = Column(UUID(as_uuid=True), ForeignKey("cupones_descuentos.id"))
    # Cuando se le aviso al dueño que el negocio no habia aceptado el pedido.
    # Sirve para avisar una sola vez por pedido (ver vigilante_pedidos.py).
    alerta_sin_confirmar = Column(DateTime)
    # Cuando se le recordo al super admin que el primer pedido seguia sin
    # validar. Igual que el anterior: un solo recordatorio por pedido.
    alerta_sin_validar = Column(DateTime)
    fecha_reporte = Column(DateTime)
    
    fecha_ultima_actualizacion = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relaciones
    cliente = relationship("Usuario", foreign_keys=[cliente_id], back_populates="ordenes_cliente")
    negocio = relationship("Negocio", back_populates="ordenes")
    domiciliario = relationship("Usuario", foreign_keys=[domiciliario_id], back_populates="ordenes_domiciliario")
    # order_by para que los productos salgan siempre en el mismo orden: sin
    # esto Postgres los puede devolver distinto en cada consulta y la lista
    # de la tarjeta del repartidor se reordenaba sola.
    items = relationship("ItemOrden", back_populates="orden", cascade="all, delete-orphan", order_by="ItemOrden.fecha_creacion, ItemOrden.id")
    transacciones = relationship("Transaccion", back_populates="orden")
    resenas = relationship("ResenaCalificacion", back_populates="orden")
    seguimientos = relationship("SeguimientoOrden", back_populates="orden", cascade="all, delete-orphan")
    mensajes = relationship("MensajeOrden", back_populates="orden", cascade="all, delete-orphan")
    tickets = relationship("SoporteTicket", back_populates="orden")

    def __repr__(self):
        return f"<Orden {self.id}>"

# ============================================================================
# TABLA: ITEMS ORDEN
# ============================================================================

class ItemOrden(Base):
    __tablename__ = "items_orden"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    orden_id = Column(UUID(as_uuid=True), ForeignKey("ordenes.id"), nullable=False, index=True)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False, index=True)
    cantidad = Column(Integer, nullable=False)
    precio_unitario = Column(DECIMAL(10, 2), nullable=False)
    descuento_unitario = Column(DECIMAL(10, 2), default=0)
    subtotal = Column(DECIMAL(10, 2), nullable=False)
    
    # Especificaciones
    especificaciones = Column(JSON, default={})
    
    fecha_creacion = Column(DateTime, default=datetime.utcnow)

    # Relaciones
    orden = relationship("Orden", back_populates="items")
    producto = relationship("Producto", back_populates="items_orden")

    def __repr__(self):
        return f"<ItemOrden {self.id}>"

# ============================================================================
# TABLA: TRANSACCIONES
# ============================================================================

class Transaccion(Base):
    __tablename__ = "transacciones"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    orden_id = Column(UUID(as_uuid=True), ForeignKey("ordenes.id"), nullable=True, index=True)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, index=True)
    
    tipo_transaccion = Column(SQLEnum(TipoTransaccion, native_enum=False, values_callable=lambda x: [e.value for e in x]), nullable=False, index=True)
    
    monto = Column(DECIMAL(10, 2), nullable=False)
    moneda = Column(String(3), default="COP")
    
    # Método
    metodo_pago = Column(String(50))
    referencia_externa = Column(String(255))
    
    # Estado
    estado = Column(String(50), default="completada")
    
    descripcion = Column(Text)
    fecha_creacion = Column(DateTime, default=datetime.utcnow, index=True)

    # Relaciones
    usuario = relationship("Usuario", back_populates="transacciones")
    orden = relationship("Orden", back_populates="transacciones")

    def __repr__(self):
        return f"<Transaccion {self.id}>"

# ============================================================================
# TABLA: RESEÑAS Y CALIFICACIONES
# ============================================================================

class ResenaCalificacion(Base):
    __tablename__ = "resenas_calificaciones"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    orden_id = Column(UUID(as_uuid=True), ForeignKey("ordenes.id"), nullable=False, index=True)
    cliente_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, index=True)
    negocio_id = Column(UUID(as_uuid=True), ForeignKey("negocios.id"), nullable=False, index=True)
    # Quien llevo el pedido. Se copia aqui al calificar porque la orden se puede
    # reasignar despues y la calificacion es de quien la entrego ese dia.
    domiciliario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True, index=True)
    
    # Calificaciones
    calificacion_general = Column(Integer, nullable=False)
    calificacion_producto = Column(Integer)
    calificacion_entrega = Column(Integer)
    calificacion_atencion = Column(Integer)
    calificacion_domiciliario = Column(Integer)
    
    # Reseña
    titulo = Column(String(255))
    comentario = Column(Text)
    imagenes = Column(JSON, default=[])
    
    # Respuesta del vendedor
    respuesta_vendedor = Column(Text)
    fecha_respuesta = Column(DateTime)
    
    es_verificada = Column(Boolean, default=False)
    es_util = Column(Integer, default=0)
    
    fecha_creacion = Column(DateTime, default=datetime.utcnow, index=True)
    fecha_ultima_actualizacion = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relaciones
    orden = relationship("Orden", back_populates="resenas")
    # La tabla apunta dos veces a usuarios (cliente y domiciliario), asi que hay
    # que decirle a SQLAlchemy por cual columna va cada relacion.
    cliente = relationship("Usuario", foreign_keys=[cliente_id], back_populates="resenas")
    domiciliario = relationship("Usuario", foreign_keys=[domiciliario_id])
    negocio = relationship("Negocio", back_populates="resenas")

    def __repr__(self):
        return f"<ResenaCalificacion {self.id}>"

# ============================================================================
# TABLA: CARRITOS
# ============================================================================

class Carrito(Base):
    __tablename__ = "carritos"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cliente_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, index=True)
    negocio_id = Column(UUID(as_uuid=True), ForeignKey("negocios.id"), nullable=False, index=True)
    estado = Column(String(50), default="activo")
    
    fecha_creacion = Column(DateTime, default=datetime.utcnow)
    fecha_ultima_actualizacion = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relaciones
    cliente = relationship("Usuario", back_populates="carritos")
    negocio = relationship("Negocio", back_populates="carritos")
    items = relationship("ItemCarrito", back_populates="carrito", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Carrito {self.id}>"

# ============================================================================
# TABLA: ITEMS CARRITO
# ============================================================================

class ItemCarrito(Base):
    __tablename__ = "items_carrito"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    carrito_id = Column(UUID(as_uuid=True), ForeignKey("carritos.id"), nullable=False, index=True)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False, index=True)
    cantidad = Column(Integer, nullable=False)
    especificaciones = Column(JSON, default={})
    
    fecha_agregado = Column(DateTime, default=datetime.utcnow)

    # Relaciones
    carrito = relationship("Carrito", back_populates="items")
    producto = relationship("Producto", back_populates="items_carrito")

    def __repr__(self):
        return f"<ItemCarrito {self.id}>"

# ============================================================================
# TABLA: FAVORITOS
# ============================================================================

class Favorito(Base):
    __tablename__ = "favoritos"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cliente_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, index=True)
    producto_id = Column(UUID(as_uuid=True), ForeignKey("productos.id"), nullable=False, index=True)
    
    fecha_agregado = Column(DateTime, default=datetime.utcnow)

    # Relaciones
    cliente = relationship("Usuario", back_populates="favoritos")
    producto = relationship("Producto", back_populates="favoritos")

    def __repr__(self):
        return f"<Favorito {self.id}>"

# ============================================================================
# TABLA: DIRECCIONES
# ============================================================================

class Direccion(Base):
    __tablename__ = "direcciones"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, index=True)
    
    etiqueta = Column(String(100))
    direccion = Column(String(500), nullable=False)
    referencia_adicional = Column(String(300))
    
    latitud = Column(DECIMAL(10, 8))
    longitud = Column(DECIMAL(11, 8))
    
    es_predeterminada = Column(Boolean, default=False)
    estado = Column(String(50), default="activa")
    
    fecha_creacion = Column(DateTime, default=datetime.utcnow)

    # Relaciones
    usuario = relationship("Usuario", back_populates="direcciones")

    def __repr__(self):
        return f"<Direccion {self.etiqueta}>"

# ============================================================================
# TABLA: SEGUIMIENTO ORDEN
# ============================================================================

class SeguimientoOrden(Base):
    __tablename__ = "seguimiento_orden"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    orden_id = Column(UUID(as_uuid=True), ForeignKey("ordenes.id"), nullable=False, index=True)
    
    estado_anterior = Column(String(50))
    estado_nuevo = Column(String(50), nullable=False)
    
    latitud = Column(DECIMAL(10, 8))
    longitud = Column(DECIMAL(11, 8))
    
    descripcion = Column(Text)
    
    fecha_creacion = Column(DateTime, default=datetime.utcnow, index=True)

    # Relaciones
    orden = relationship("Orden", back_populates="seguimientos")

    def __repr__(self):
        return f"<SeguimientoOrden {self.id}>"

# ============================================================================
# TABLA: MENSAJES DE ORDEN (chat cliente ↔ domiciliario)
# ============================================================================

class MensajeMandado(Base):
    """Chat entre el cliente y el repartidor de un mandado.

    Tabla aparte de mensajes_orden a proposito: un mandado no es una orden y
    forzar las dos cosas en la misma tabla obligaria a dejar las dos llaves
    foraneas opcionales, con lo que nada impediria un mensaje huerfano o uno
    colgado de las dos. Son treinta lineas duplicadas a cambio de que la base
    no pueda guardar algo que no tiene sentido.
    """

    __tablename__ = "mensajes_mandado"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    pedido_especial_id = Column(UUID(as_uuid=True), ForeignKey("pedidos_especiales.id"), nullable=False, index=True)
    remitente_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, index=True)

    contenido = Column(Text, nullable=False)

    fecha_creacion = Column(DateTime, default=datetime.utcnow, index=True)

    remitente = relationship("Usuario", foreign_keys=[remitente_id])

    def __repr__(self):
        return f"<MensajeMandado {self.id}>"


class MensajeOrden(Base):
    __tablename__ = "mensajes_orden"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    orden_id = Column(UUID(as_uuid=True), ForeignKey("ordenes.id"), nullable=False, index=True)
    remitente_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, index=True)

    contenido = Column(Text, nullable=False)

    fecha_creacion = Column(DateTime, default=datetime.utcnow, index=True)

    # Relaciones
    orden = relationship("Orden", back_populates="mensajes")
    remitente = relationship("Usuario", foreign_keys=[remitente_id])

    def __repr__(self):
        return f"<MensajeOrden {self.id}>"

# ============================================================================
# TABLA: NOTIFICACIONES
# ============================================================================

class Notificacion(Base):
    __tablename__ = "notificaciones"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, index=True)
    
    tipo = Column(String(100), nullable=False)
    titulo = Column(String(255))
    mensaje = Column(Text)
    
    relacionado_tabla = Column(String(100))
    relacionado_id = Column(UUID(as_uuid=True))
    
    es_leida = Column(Boolean, default=False, index=True)
    fecha_lectura = Column(DateTime)
    
    fecha_creacion = Column(DateTime, default=datetime.utcnow)

    # Relaciones
    usuario = relationship("Usuario", back_populates="notificaciones")

    def __repr__(self):
        return f"<Notificacion {self.id}>"

# ============================================================================
# TABLA: CUPONES Y DESCUENTOS
# ============================================================================

class CuponDescuento(Base):
    __tablename__ = "cupones_descuentos"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    codigo = Column(String(50), unique=True, nullable=False, index=True)
    descripcion = Column(Text)
    
    tipo_descuento = Column(String(50), nullable=False)
    valor_descuento = Column(DECIMAL(10, 2), nullable=False)
    descuento_maximo = Column(DECIMAL(10, 2))
    
    monto_minimo_compra = Column(DECIMAL(10, 2), default=0)
    
    cantidad_total = Column(Integer)
    cantidad_usada = Column(Integer, default=0)
    usos_por_usuario = Column(Integer, default=1)
    
    negocio_id = Column(UUID(as_uuid=True), ForeignKey("negocios.id"), nullable=True)
    
    fecha_inicio = Column(DateTime)
    fecha_fin = Column(DateTime)
    
    estado = Column(String(50), default="activo")
    fecha_creacion = Column(DateTime, default=datetime.utcnow)
    # Dic 2026: cupones de ZIPPYGO (ver cupones.py). tipo_descuento es
    # "domicilio" (domicilio gratis) o "aventon" (aventón gratis hasta
    # valor_descuento). usos_por_usuario 1 = uno por persona, None = sin límite.
    solo_primer_pedido = Column(Boolean, default=False)
    creado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"))

    # Relaciones
    negocio = relationship("Negocio", back_populates="cupones")


class CuponUso(Base):
    """Cada vez que un cliente usa un cupón (dic 2026). Sirve para contar
    cuántos quedan, para no dejar usarlo dos veces y para saber cuánto le
    debe ZIPPYGO a cada repartidor o conductor."""
    __tablename__ = "cupones_usos"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cupon_id = Column(UUID(as_uuid=True), ForeignKey("cupones_descuentos.id"), nullable=False, index=True)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, index=True)
    orden_id = Column(UUID(as_uuid=True), ForeignKey("ordenes.id"), index=True)
    viaje_id = Column(UUID(as_uuid=True), ForeignKey("viajes_moto.id"), index=True)
    # reservado (pedido en curso) | usado (entregado: ZIPPYGO debe pagar) | anulado (cancelado)
    estado = Column(String(20), default="reservado", nullable=False, index=True)
    # Lo que ZIPPYGO le paga al repartidor o conductor y a quién
    valor = Column(DECIMAL(10, 2))
    beneficiario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), index=True)
    pagado = Column(Boolean, default=False, nullable=False, index=True)
    fecha_pago = Column(DateTime)
    fecha_creacion = Column(DateTime, default=datetime.utcnow, index=True)

    cupon = relationship("CuponDescuento")

    def __repr__(self):
        return f"<CuponDescuento {self.codigo}>"

# ============================================================================
# TABLA: SOPORTE TICKETS
# ============================================================================

class SoporteTicket(Base):
    __tablename__ = "soporte_tickets"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, index=True)
    orden_id = Column(UUID(as_uuid=True), ForeignKey("ordenes.id"), nullable=True)
    
    asunto = Column(String(255), nullable=False)
    descripcion = Column(Text, nullable=False)
    categoria = Column(String(100))
    prioridad = Column(String(50), default="normal")
    
    estado = Column(String(50), default="abierto", index=True)
    
    respuesta_soporte = Column(Text)
    fecha_respuesta = Column(DateTime)
    
    imagenes = Column(JSON, default=[])
    
    fecha_creacion = Column(DateTime, default=datetime.utcnow)
    fecha_cierre = Column(DateTime)

    # Relaciones
    usuario = relationship("Usuario", back_populates="tickets_soporte")
    orden = relationship("Orden", back_populates="tickets")

    def __repr__(self):
        return f"<SoporteTicket {self.id}>"

# ============================================================================
# TABLA: CONFIGURACIÓN DEL SISTEMA
# ============================================================================

class BundleApp(Base):
    """Paquetes de actualizacion del frontend para la app empaquetada (iPhone).

    En Android la app carga las pantallas desde Render, asi que un cambio llega
    solo. En iPhone no se puede (Apple no permite que una app cargue toda su
    interfaz desde una web), asi que el frontend va dentro del .ipa y cada
    cambio costaba una version nueva y la cola de revision de Apple.

    Esta tabla es el indice de los paquetes que la app se descarga por aire:
    cada fila es un frontend compilado, guardado como .zip en Supabase. La app
    pregunta "cual es el ultimo" y aqui esta la respuesta.

    El checksum NO es decoracion: la app baja el zip, le saca el SHA-256 y lo
    compara. Si no coincide, no lo instala. Eso es lo que impide que un archivo
    corrupto a medio bajar, o cambiado por alguien en el camino, termine
    reemplazando la app de un cliente.
    """

    __tablename__ = "bundles_app"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    plataforma = Column(String(20), nullable=False, default="ios", index=True)
    # Version del paquete, en formato x.y.z (ej. 1.2.14)
    version = Column(String(30), nullable=False, index=True)
    url = Column(String(500), nullable=False)
    checksum = Column(String(64), nullable=False)
    tamano_bytes = Column(Integer)
    # Se apaga en vez de borrarse: si un paquete sale malo, se desactiva y la
    # app vuelve a quedarse con el anterior, pero el registro queda para saber
    # que paso.
    activo = Column(Boolean, default=True, nullable=False, index=True)
    notas = Column(Text)
    fecha_creacion = Column(DateTime, default=datetime.utcnow, index=True)

    def __repr__(self):
        return f"<BundleApp {self.plataforma} {self.version}>"


class ConfiguracionSistema(Base):
    __tablename__ = "configuracion_sistema"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    clave = Column(String(255), unique=True, nullable=False, index=True)
    valor = Column(Text)
    descripcion = Column(Text)
    tipo_dato = Column(String(50))
    
    fecha_creacion = Column(DateTime, default=datetime.utcnow)
    fecha_ultima_actualizacion = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self):
        return f"<ConfiguracionSistema {self.clave}>"

# ============================================================================
# TABLA: LOGS DEL SISTEMA
# ============================================================================

class LogSistema(Base):
    __tablename__ = "logs_sistema"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)
    accion = Column(String(255))
    tabla_afectada = Column(String(100))
    registro_id = Column(UUID(as_uuid=True))
    cambios_json = Column(JSON)
    ip_address = Column(INET)
    user_agent = Column(Text)
    
    fecha_creacion = Column(DateTime, default=datetime.utcnow, index=True)

    def __repr__(self):
        return f"<LogSistema {self.id}>"

# ============================================================================
# TABLA: PEDIDOS ESPECIALES
# El cliente describe lo que necesita y un domiciliario lo consigue.
# No pasa por un negocio: es un encargo directo cliente <-> domiciliario.
# ============================================================================

class PedidoEspecial(Base):
    __tablename__ = "pedidos_especiales"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cliente_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, index=True)
    domiciliario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True, index=True)

    # pendiente -> aceptada -> en_camino -> entregada / cancelada
    estado = Column(String(30), default="pendiente", index=True)

    # Lista de artículos: [{ "descripcion": "...", "cantidad": 2, "unidad": "kg" }]
    items = Column(JSON, default=[])

    # De donde hay que traerlo. Antes no se preguntaba, asi que el repartidor
    # aceptaba sin saber si era la tienda de la esquina o la plaza.
    origen = Column(String(300))

    direccion = Column(String(500), nullable=False)
    barrio = Column(String(150))
    telefono = Column(String(30))
    notas = Column(Text)

    # Lo que cobra ZIPPYGO por el mandado, APARTE de lo que valga la compra.
    # Se guarda en el pedido y no se lee de la configuracion al mostrarlo:
    # si manana sube la tarifa, los pedidos viejos conservan lo que se pacto
    # con el cliente ese dia.
    costo_servicio = Column(DECIMAL(10, 2))

    fecha_creacion = Column(DateTime, default=datetime.utcnow, index=True)
    fecha_aceptacion = Column(DateTime)
    fecha_entrega = Column(DateTime)

    def __repr__(self):
        return f"<PedidoEspecial {self.id} - {self.estado}>"


# ============================================================================
# VIAJES EN MOTO Y CARRO (oct 2026)
#
# ZIPPYGO solo conecta al pasajero con un conductor independiente: no fija la
# tarifa ni cobra el viaje. El conductor pone el precio al aceptar y el
# pasajero le paga directo a el. El conductor paga una mensualidad por
# aparecer en la app (pagado_hasta).
# ============================================================================

class ConductorMoto(Base):
    __tablename__ = "conductores_moto"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, unique=True, index=True)

    # moto | carro: cada conductor solo recibe viajes de su tipo
    tipo_vehiculo = Column(String(10), default="moto", nullable=False, index=True)

    placa = Column(String(10))
    moto = Column(String(80))            # marca, modelo y color: "Honda CB 125 roja" (o del carro)
    # Opcionales, si el carro es un taxi: empresa, número del móvil y tarjeta de operación
    empresa = Column(String(80))
    numero_interno = Column(String(10))
    tarjeta_operacion_vence = Column(Date)
    foto_moto = Column(String(500))

    # Documentos que revisa el súper admin. Si alguno vence, el conductor no
    # puede ponerse en línea hasta que lo renueve.
    licencia_vence = Column(Date)
    soat_vence = Column(Date)
    tecnomecanica_vence = Column(Date)   # vacío = moto nueva, todavía no le aplica

    # Mensualidad por aparecer en la app
    pagado_hasta = Column(Date)

    en_linea = Column(Boolean, default=False, nullable=False)
    ultima_conexion = Column(DateTime)
    notas_admin = Column(Text)

    # Inscripción desde la app: el conductor se registra solo y queda trabajando
    # de una vez (oct 2026, decisión del dueño). Las fotos quedan para consulta.
    estado_inscripcion = Column(String(15), default="aprobado", nullable=False, index=True)  # pendiente | aprobado | rechazado
    motivo_rechazo = Column(String(300))
    fecha_inscripcion = Column(DateTime)
    # Rutas dentro del bucket PRIVADO "documentos-conductores" (no son URLs públicas)
    foto_cedula = Column(String(300))
    foto_licencia = Column(String(300))
    foto_soat = Column(String(300))
    foto_vehiculo = Column(String(300))
    foto_tarjeta_operacion = Column(String(300))

    fecha_creacion = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<ConductorMoto {self.placa}>"


class ViajeMoto(Base):
    __tablename__ = "viajes_moto"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    pasajero_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False, index=True)
    conductor_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True, index=True)

    # buscando -> aceptado -> llego -> en_viaje -> terminado / cancelado
    estado = Column(String(20), default="buscando", nullable=False, index=True)
    tipo_vehiculo = Column(String(10), default="moto", nullable=False, index=True)  # moto | carro

    origen = Column(String(300), nullable=False)
    origen_lat = Column(DECIMAL(10, 8))
    origen_lng = Column(DECIMAL(11, 8))
    destino = Column(String(300), nullable=False)
    destino_lat = Column(DECIMAL(10, 8))
    destino_lng = Column(DECIMAL(11, 8))
    referencia = Column(Text)
    telefono = Column(String(30))

    # Lo pone el conductor al aceptar; el pasajero se lo paga directo a el
    precio = Column(DECIMAL(10, 2))
    distancia_km = Column(DECIMAL(6, 2))
    # Dic 2026: aventón con cupón. ZIPPYGO le paga al conductor hasta
    # cupon_tope; si cobra más, el pasajero paga la diferencia.
    cupon_id = Column(UUID(as_uuid=True), ForeignKey("cupones_descuentos.id"))
    cupon_tope = Column(DECIMAL(10, 2))

    calificacion = Column(Integer)       # 1 a 5, la pone el pasajero
    cancelado_por = Column(String(20))   # pasajero, conductor, sistema
    motivo_cancelacion = Column(String(200))

    fecha_creacion = Column(DateTime, default=datetime.utcnow, index=True)
    fecha_aceptacion = Column(DateTime)
    fecha_llegada = Column(DateTime)
    fecha_inicio = Column(DateTime)
    fecha_fin = Column(DateTime)
    fecha_cancelacion = Column(DateTime)

    def __repr__(self):
        return f"<ViajeMoto {self.id} - {self.estado}>"


# ============================================================================
# TABLA: ADICIONALES (nov 2026)
# Lo que el negocio cobra aparte encima de un producto (gomas, shot, extra
# queso). El negocio los crea una vez y escoge en qué productos salen
# (Producto.adicionales). El cliente los marca al agregar el producto; en la
# orden quedan copiados en ItemOrden.especificaciones["adicionales"] con el
# nombre y precio de ese momento.
# ============================================================================

class Adicional(Base):
    __tablename__ = "adicionales"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    negocio_id = Column(UUID(as_uuid=True), ForeignKey("negocios.id"), nullable=False, index=True)
    nombre = Column(String(120), nullable=False)
    precio = Column(DECIMAL(10, 2), nullable=False)
    # Apagado: hoy no hay (se acabó el barquillo). Sigue en la lista del negocio.
    disponible = Column(Boolean, default=True, nullable=False)
    # Borrado por el negocio: ya no aparece en ninguna parte
    eliminado = Column(Boolean, default=False, nullable=False)
    fecha_creacion = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<Adicional {self.nombre} ${self.precio}>"


# ============================================================================
# TABLA: AVISOS MASIVOS (nov 2026)
# Avisos de novedades y promociones que se les mandan a los clientes que
# aceptaron recibirlos: los que escribe un súper admin y los automáticos de
# "Nuevo en ZIPPYGO". Sirve de historial y para no mandar más de uno al día.
# ============================================================================

class AvisoMasivo(Base):
    __tablename__ = "avisos_masivos"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    titulo = Column(String(120), nullable=False)
    mensaje = Column(String(300), nullable=False)
    # Tienda que se abre al tocarlo (vacío = el inicio)
    negocio_id = Column(UUID(as_uuid=True), ForeignKey("negocios.id"))
    tipo = Column(String(20), default="manual", nullable=False)   # manual | automatico
    enviado_por = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"))
    enviados = Column(Integer, default=0, nullable=False)
    abiertos = Column(Integer, default=0, nullable=False)
    fecha_creacion = Column(DateTime, default=datetime.utcnow, index=True)
