# ============================================================================
# schemas.py - Schemas Pydantic para validación de datos
# ============================================================================

from pydantic import BaseModel, EmailStr, Field, validator, field_validator
from typing import Optional, List, Dict, Any
from datetime import datetime, time, date
from decimal import Decimal
import uuid

from validators import validar_correo, validar_telefono

# ============================================================================
# SCHEMAS: USUARIOS
# ============================================================================

class UsuarioBase(BaseModel):
    email: EmailStr
    nombre: str = Field(..., min_length=1, max_length=150)
    apellido: str = Field(..., min_length=1, max_length=150)
    telefono: Optional[str] = None
    tipo_usuario: str

class UsuarioCreate(UsuarioBase):
    password: str = Field(..., min_length=8)
    documento: Optional[str] = None
    metodo_verificacion: str = "email"
    # Campos para vendedor (opcionales en registro)
    nombre_negocio: Optional[str] = None
    categoria_negocio: Optional[str] = None
    ciudad: Optional[str] = None
    es_servicio: Optional[bool] = False
    # Campos para domiciliario (opcionales en registro)
    vehiculo: Optional[str] = None
    placa: Optional[str] = None

    @validator('email')
    def validate_email_desechable(cls, v):
        r = validar_correo(v)
        if not r['valido']:
            raise ValueError(r['error'])
        return r['correo']

    @validator('telefono')
    def validate_telefono_formato(cls, v):
        if not v:
            return v
        r = validar_telefono(v)
        if not r['valido']:
            raise ValueError(r['error'])
        return r['telefono']

    @validator('password')
    def validate_password(cls, v):
        if not any(c.isupper() for c in v):
            raise ValueError('Password debe contener al menos una mayúscula')
        if not any(c.isdigit() for c in v):
            raise ValueError('Password debe contener al menos un número')
        return v

    @validator('metodo_verificacion')
    def validate_metodo_verificacion(cls, v, values):
        if v not in ('email', 'sms'):
            raise ValueError("metodo_verificacion debe ser 'email' o 'sms'")
        if v == 'sms' and not values.get('telefono'):
            raise ValueError('Se requiere teléfono para verificación por SMS')
        return v

class UsuarioUpdate(BaseModel):
    nombre: Optional[str] = None
    apellido: Optional[str] = None
    telefono: Optional[str] = None
    foto_perfil: Optional[str] = None
    latitud: Optional[Decimal] = None
    longitud: Optional[Decimal] = None
    vehiculo: Optional[str] = None
    placa: Optional[str] = None
    fcm_token: Optional[str] = None
    push_llamada: Optional[bool] = None

    @validator('telefono')
    def validate_telefono_formato(cls, v):
        if not v:
            return v
        r = validar_telefono(v)
        if not r['valido']:
            raise ValueError(r['error'])
        return r['telefono']

class UsuarioResponse(UsuarioBase):
    id: uuid.UUID
    # Quien entra con Apple puede no compartir el apellido: en la respuesta
    # se permite vacio (al registrarse con correo sigue siendo obligatorio).
    apellido: Optional[str] = ""
    # "google" o "apple" si la cuenta se creo con esos botones. El front lo usa
    # para no pedir una contrasena que esa persona nunca escribio.
    metodo_verificacion: Optional[str] = None
    vehiculo: Optional[str] = None
    placa: Optional[str] = None
    calificacion_promedio: Optional[Decimal] = None
    total_calificaciones: Optional[int] = 0
    foto_perfil: Optional[str]
    es_verificado: bool
    es_super_admin: bool = False
    estado: str
    fecha_creacion: datetime

    class Config:
        from_attributes = True

# ============================================================================
# SCHEMAS: NEGOCIOS
# ============================================================================

# Horas del negocio (oct 2026). La columna en la base es de tipo hora (TIME):
# un texto vacio la hacia fallar con error 500 al guardar Configuracion, aunque
# el negocio solo quisiera marcar su local en el mapa. Vacio = sin horario, y
# se aceptan formatos comunes ("8:00 AM", "8 pm", "18:30").
def _normalizar_hora(v):
    if v is None:
        return None
    if isinstance(v, time):
        return v.strftime('%H:%M')
    texto = str(v).strip().lower().replace('.', '').replace('a m', 'am').replace('p m', 'pm')
    if not texto:
        return None
    texto = texto.replace(' ', '')
    for formato in ('%H:%M', '%H:%M:%S', '%I:%M%p', '%I%p', '%H'):
        try:
            return datetime.strptime(texto, formato).strftime('%H:%M')
        except ValueError:
            continue
    raise ValueError('Hora no válida. Escríbela como 8:00 AM o 18:00')

class NegocioBase(BaseModel):
    nombre_negocio: str = Field(..., min_length=1, max_length=255)
    descripcion: Optional[str] = None
    categoria: str
    ciudad: Optional[str] = None
    direccion: Optional[str] = None
    telefono: Optional[str] = None
    whatsapp: Optional[str] = None
    hora_apertura: Optional[str] = None
    hora_cierre: Optional[str] = None
    dias_operacion: Optional[str] = None
    banco: Optional[str] = None
    cuenta_tipo: Optional[str] = None
    cuenta_numero: Optional[str] = None

    @field_validator('hora_apertura', 'hora_cierre', mode='before')
    @classmethod
    def _horas(cls, v):
        return _normalizar_hora(v)

class NegocioCreate(NegocioBase):
    pass

class NegocioUpdate(BaseModel):
    nombre_negocio: Optional[str] = None
    descripcion: Optional[str] = None
    categoria: Optional[str] = None
    ciudad: Optional[str] = None
    direccion: Optional[str] = None
    telefono: Optional[str] = None
    whatsapp: Optional[str] = None
    hora_apertura: Optional[str] = None
    hora_cierre: Optional[str] = None
    dias_operacion: Optional[str] = None
    logo: Optional[str] = None
    imagen_portada: Optional[str] = None
    banco: Optional[str] = None
    cuenta_tipo: Optional[str] = None
    cuenta_numero: Optional[str] = None
    # Punto del local en el mapa (oct 2026): el repartidor ve ahi el pin de
    # donde recoger y la ruta pasa primero por el negocio.
    latitud: Optional[Decimal] = Field(None, ge=-90, le=90)
    longitud: Optional[Decimal] = Field(None, ge=-180, le=180)

    @field_validator('hora_apertura', 'hora_cierre', mode='before')
    @classmethod
    def _horas(cls, v):
        return _normalizar_hora(v)

class NegocioResponse(NegocioBase):
    id: uuid.UUID
    vendedor_id: uuid.UUID
    logo: Optional[str]
    fotos_carta: Optional[List[str]] = None
    imagen_portada: Optional[str]
    latitud: Optional[Decimal] = None
    longitud: Optional[Decimal] = None
    calificacion_promedio: Decimal
    total_ordenes: int
    es_verificado: bool
    estado: str
    fecha_creacion: datetime
    # Nov 2026: cerrada por hoy o por datos incompletos (texto para el cliente)
    cerrado_hasta: Optional[date] = None
    cerrado_aviso: Optional[str] = None

    # hora_apertura / hora_cierre son Column(Time) en models.py, asi que el ORM
    # las devuelve como datetime.time y pydantic las rechaza contra Optional[str].
    # mode='before' corre antes de validar el tipo: convierte a "07:00", que es
    # el formato corto que ya espera el frontend (no "07:00:00").
    @field_validator('hora_apertura', 'hora_cierre', mode='before')
    @classmethod
    def _hora_a_texto(cls, v):
        if isinstance(v, time):
            return v.strftime('%H:%M')
        return v

    class Config:
        from_attributes = True

# ============================================================================
# SCHEMAS: PRODUCTOS
# ============================================================================

class ProductoBase(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=255)
    descripcion: Optional[str] = None
    precio: Decimal = Field(..., gt=0)
    precio_original: Optional[Decimal] = None
    descuento_porcentaje: Optional[Decimal] = Field(default=0, ge=0, le=100)
    stock: int = Field(..., ge=0)
    stock_minimo: Optional[int] = 5
    categoria: Optional[str] = None
    subcategoria: Optional[str] = None

# Oct 2026: un negocio escribio "32.000" y el producto quedo en $32 (el punto
# se tomo como decimal). Ningun producto cuesta menos de $100 en pesos: si
# llega algo asi, casi seguro es ese error. No se pone en ProductoBase porque
# ProductoResponse lo hereda y los productos viejos ya guardados mal dejarian
# de cargar.
PRECIO_MINIMO = 100


def _revisar_precio(v):
    if v is not None and v < PRECIO_MINIMO:
        plata = f"{v:,.0f}".replace(",", ".")
        raise ValueError(f"El precio parece muy bajo (${plata}). Escríbelo completo, por ejemplo 32000")
    return v


class ProductoCreate(ProductoBase):
    imagenes: Optional[List[str]] = []
    opciones: Optional[Dict[str, Any]] = None

    @field_validator('precio')
    @classmethod
    def _precio_minimo(cls, v):
        return _revisar_precio(v)

class ProductoUpdate(BaseModel):
    nombre: Optional[str] = None
    descripcion: Optional[str] = None
    precio: Optional[Decimal] = None
    precio_original: Optional[Decimal] = None
    descuento_porcentaje: Optional[Decimal] = None
    stock: Optional[int] = None
    stock_minimo: Optional[int] = None
    categoria: Optional[str] = None
    subcategoria: Optional[str] = None
    es_visible: Optional[bool] = None
    imagenes: Optional[List[str]] = None
    # Nov 2026: {} o null las quita
    opciones: Optional[Dict[str, Any]] = None

    @field_validator('precio')
    @classmethod
    def _precio_minimo(cls, v):
        return _revisar_precio(v)

class ProductoResponse(ProductoBase):
    id: uuid.UUID
    negocio_id: uuid.UUID
    sku: Optional[str]
    imagenes: List[str]
    es_visible: bool
    estado: str
    total_vendidos: int
    calificacion_promedio: Decimal
    fecha_creacion: datetime
    oferta_expira: Optional[datetime] = None
    en_oferta: bool = False
    # Ids de los adicionales que se le pueden poner (detalle en /adicionales/producto/{id})
    adicionales: Optional[List[str]] = None
    # Nov 2026: tamaños y con/sin licor (solo Granizados)
    opciones: Optional[Dict[str, Any]] = None

    @field_validator('adicionales', mode='before')
    @classmethod
    def _ids_texto(cls, v):
        return [str(x) for x in v] if v else []

    class Config:
        from_attributes = True

class OfertaCreate(BaseModel):
    precio_oferta: Decimal = Field(..., gt=0)
    horas: Optional[int] = Field(None, gt=0, description="Duración de la oferta en horas desde ahora")
    fecha_fin: Optional[datetime] = Field(None, description="Fecha y hora exacta de fin (alternativa a 'horas')")

    @field_validator('precio_oferta')
    @classmethod
    def _precio_minimo(cls, v):
        return _revisar_precio(v)

# ============================================================================
# SCHEMAS: ÓRDENES
# ============================================================================

class ItemOrdenCreate(BaseModel):
    producto_id: uuid.UUID
    cantidad: int = Field(..., gt=0)
    especificaciones: Optional[Dict[str, Any]] = {}
    # Nov 2026: ids de los adicionales que el cliente marcó para este producto
    adicionales: Optional[List[uuid.UUID]] = []
    # Nov 2026: {"tamano": "20 oz", "sin_licor": false} (productos con opciones)
    opciones: Optional[Dict[str, Any]] = None

class ItemOrdenResponse(BaseModel):
    id: uuid.UUID
    producto_id: uuid.UUID
    cantidad: int
    precio_unitario: Decimal
    subtotal: Decimal
    especificaciones: Dict[str, Any]
    # Datos del producto metidos aqui mismo. Antes la pantalla del repartidor
    # tenia que pedir cada producto por aparte: con cuatro pedidos eran mas de
    # diez peticiones cada 15 segundos, y el telefono se arrastraba.
    producto_nombre: Optional[str] = None
    producto_imagen: Optional[str] = None
    producto_categoria: Optional[str] = None

    class Config:
        from_attributes = True

class OrdenCreate(BaseModel):
    negocio_id: uuid.UUID
    items: List[ItemOrdenCreate]
    metodo_pago: str
    direccion_entrega: str
    notas_cliente: Optional[str] = None
    # Obligatorio en True si el pedido lleva bebidas alcoholicas
    confirma_mayor_edad: Optional[bool] = False
    # Punto exacto que el cliente marco en el mapa (si la direccion lo tiene)
    latitud_entrega: Optional[float] = None
    longitud_entrega: Optional[float] = None
    # Nov 2026: usar un domicilio gratis ganado con "Invita a un amigo"
    usar_domicilio_gratis: Optional[bool] = False
    # Dic 2026: código de un cupón de domicilio gratis (ver cupones.py)
    cupon: Optional[str] = None

class OrdenUpdate(BaseModel):
    estado: Optional[str] = None
    # Al entregar un pedido de transferencia: "transferencia" (el cliente le
    # mostró el pago al repartidor) o "efectivo" (al final pagó en billetes)
    cobro: Optional[str] = None
    notas_vendedor: Optional[str] = None
    domiciliario_id: Optional[uuid.UUID] = None

class ConfirmarRecogidaRequest(BaseModel):
    codigo: Optional[str] = Field(None, description="Codigo de recogida (ZP-0000) que el repartidor le muestra al vendedor; vacio en pedidos viejos sin codigo")

class OrdenResponse(BaseModel):
    id: uuid.UUID
    cliente_id: uuid.UUID
    negocio_id: uuid.UUID
    domiciliario_id: Optional[uuid.UUID] = None
    estado: str
    codigo_recogida: Optional[str] = None
    subtotal: Decimal
    descuento: Decimal
    costo_domicilio: Decimal
    impuesto: Decimal
    total: Decimal
    metodo_pago: str
    estado_pago: str
    transferencia_estado: Optional[str] = None
    domicilio_gratis: Optional[bool] = False
    domicilio_regalo: Optional[Decimal] = None
    direccion_entrega: str
    latitud_entrega: Optional[float] = None
    longitud_entrega: Optional[float] = None
    # Zona de domicilio y distancia al centro (vacios con precio unico)
    zona_domicilio: Optional[str] = None
    distancia_km: Optional[float] = None
    notas_cliente: Optional[str] = None
    items: List[ItemOrdenResponse]
    fecha_creacion: datetime
    fecha_entrega: Optional[datetime]
    requiere_validacion: Optional[bool] = False
    fecha_validacion: Optional[datetime] = None
    reporte_motivo: Optional[str] = None
    # Solo para repartidores: cuantos pedidos le han entregado a este cliente
    cliente_pedidos_entregados: Optional[int] = None
    # Igual que en los items: el nombre del cliente, su telefono y el negocio
    # donde se recoge vienen ya resueltos, en vez de que la app los pida uno
    # por uno.
    cliente_nombre: Optional[str] = None
    cliente_telefono: Optional[str] = None
    negocio_nombre: Optional[str] = None
    negocio_logo: Optional[str] = None
    # Donde recoger: direccion, telefono y punto del local
    negocio_direccion: Optional[str] = None
    negocio_telefono: Optional[str] = None
    negocio_latitud: Optional[Decimal] = None
    negocio_longitud: Optional[Decimal] = None

    class Config:
        from_attributes = True

# ============================================================================
# SCHEMAS: RESEÑAS
# ============================================================================

class ResenaCreate(BaseModel):
    orden_id: uuid.UUID
    calificacion_general: int = Field(..., ge=1, le=5)
    calificacion_producto: Optional[int] = Field(None, ge=1, le=5)
    calificacion_entrega: Optional[int] = Field(None, ge=1, le=5)
    calificacion_atencion: Optional[int] = Field(None, ge=1, le=5)
    # Estrellas para el repartidor que llevo el pedido
    calificacion_domiciliario: Optional[int] = Field(None, ge=1, le=5)
    titulo: Optional[str] = None
    comentario: Optional[str] = None
    imagenes: Optional[List[str]] = []

class ResenaResponse(BaseModel):
    id: uuid.UUID
    orden_id: uuid.UUID
    cliente_id: uuid.UUID
    negocio_id: uuid.UUID
    domiciliario_id: Optional[uuid.UUID] = None
    calificacion_general: int
    calificacion_producto: Optional[int] = None
    calificacion_entrega: Optional[int] = None
    calificacion_domiciliario: Optional[int] = None
    titulo: Optional[str]
    comentario: Optional[str]
    imagenes: List[str]
    es_verificada: bool
    fecha_creacion: datetime

    class Config:
        from_attributes = True

# ============================================================================
# SCHEMAS: CARRITO
# ============================================================================

class ItemCarritoCreate(BaseModel):
    producto_id: uuid.UUID
    cantidad: int = Field(..., gt=0)
    especificaciones: Optional[Dict[str, Any]] = {}

class ItemCarritoResponse(BaseModel):
    id: uuid.UUID
    producto_id: uuid.UUID
    cantidad: int
    especificaciones: Dict[str, Any]

    class Config:
        from_attributes = True

class CarritoResponse(BaseModel):
    id: uuid.UUID
    cliente_id: uuid.UUID
    negocio_id: uuid.UUID
    items: List[ItemCarritoResponse]
    fecha_creacion: datetime

    class Config:
        from_attributes = True

# ============================================================================
# SCHEMAS: DIRECCIONES
# ============================================================================

class DireccionCreate(BaseModel):
    etiqueta: Optional[str] = None
    direccion: str = Field(..., min_length=5)
    referencia_adicional: Optional[str] = None
    latitud: Optional[Decimal] = None
    longitud: Optional[Decimal] = None
    es_predeterminada: Optional[bool] = False

class DireccionUpdate(BaseModel):
    etiqueta: Optional[str] = None
    direccion: Optional[str] = None
    referencia_adicional: Optional[str] = None
    es_predeterminada: Optional[bool] = None

class DireccionResponse(BaseModel):
    id: uuid.UUID
    usuario_id: uuid.UUID
    etiqueta: Optional[str]
    direccion: str
    referencia_adicional: Optional[str]
    latitud: Optional[Decimal]
    longitud: Optional[Decimal]
    es_predeterminada: bool
    fecha_creacion: datetime

    class Config:
        from_attributes = True

# ============================================================================
# SCHEMAS: AUTENTICACIÓN
# ============================================================================

class EliminarCuentaRequest(BaseModel):
    # Se exige la contrasena actual: eliminar la cuenta es irreversible.
    # Las cuentas creadas con Google o Apple no tienen una contrasena que la
    # persona conozca; para esas puede venir vacia (ver eliminar_cuenta).
    password: Optional[str] = ""


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    # Opcional. Solo lo manda el front cuando el correo tiene varias cuentas y
    # la persona ya eligio con cual entrar.
    tipo_usuario: Optional[str] = None

class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    usuario: UsuarioResponse
    token_type: str = "bearer"

class TokenRefresh(BaseModel):
    refresh_token: str

# ============================================================================
# SCHEMAS: RESPUESTAS GENÉRICAS
# ============================================================================

class MensajeResponse(BaseModel):
    mensaje: str
    exito: bool = True

class ErrorResponse(BaseModel):
    error: str
    detalle: Optional[str] = None
    codigo: int

class PaginacionResponse(BaseModel):
    items: List[Any]
    total: int
    pagina: int
    por_pagina: int
    total_paginas: int