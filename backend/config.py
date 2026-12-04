# ============================================================================
# config.py - Configuración de TOUTAIN Backend
# ============================================================================

import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

# Cargar variables de entorno
load_dotenv()

# ============================================================================
# CONFIGURACIÓN DE BASE DE DATOS
# ============================================================================

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "sqlite:///./toutain.db"
)

# Crear engine de SQLAlchemy
engine = create_engine(
    DATABASE_URL,
    echo=False,  # Cambiar a True para ver queries SQL
    pool_pre_ping=True,  # Verifica conexión antes de usar
    pool_size=10,  # Máximo de conexiones en el pool
    max_overflow=20  # Conexiones adicionales cuando el pool está lleno
)

# Session factory
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

# Base para los modelos
Base = declarative_base()

# ============================================================================
# CONFIGURACIÓN DE LA API
# ============================================================================

class Settings:
    # API
    API_TITLE = os.getenv("API_TITLE", "ZIPPY API")
    API_VERSION = os.getenv("API_VERSION", "1.0.0")
    # Por defecto False: en producción DEBUG expone el texto de las excepciones
    # al cliente. En local se activa poniendo DEBUG=True en backend/.env
    DEBUG = os.getenv("DEBUG", "False") == "True"

    # La pagina /docs lista TODAS las rutas del servidor. No filtra datos
    # (lo importante pide sesion), pero le entrega a cualquiera el mapa
    # completo de la API. En produccion va cerrada; para abrirla un rato,
    # poner DOCS_PUBLICAS=True en las variables de entorno.
    DOCS_PUBLICAS = os.getenv("DOCS_PUBLICAS", "False") == "True"
    
    # Servidor
    HOST = os.getenv("HOST", "0.0.0.0")
    PORT = int(os.getenv("PORT", 8000))
    
    # JWT
    # Sin valor por defecto a propósito: ver la validación al final del archivo
    SECRET_KEY = os.getenv("SECRET_KEY", "")
    ALGORITHM = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES = 60
    REFRESH_TOKEN_EXPIRE_DAYS = 30
    
    # CORS
    CORS_ORIGINS = [
        "http://localhost:3000",
        "http://localhost:3002",
        "http://localhost:3003",
        "http://localhost:5173",
        "http://localhost:8000",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:3002",
        "http://127.0.0.1:3003",
        # ── Capacitor (APK Android/iOS) ──
        "http://localhost",
        "https://localhost",
        "capacitor://localhost",
        # ── Frontend servido desde Render (ver frontend/capacitor.config.ts) ──
        "https://zippygo-app.onrender.com",
    ]
    # Configuración de negocio
    # Ago 2026: lanzamiento gratis, sin comision, para conseguir volumen antes de monetizar
    COMISION_TOUTAIN = float(os.getenv("COMISION_TOUTAIN", 0))  # Porcentaje
    # Sep 2026: el negocio no factura IVA, asi que no se cobra ningun impuesto
    # sobre las ordenes (antes quedaba en 19% por defecto sin que nadie lo pidiera).
    IMPUESTO_IVA = float(os.getenv("IMPUESTO_IVA", 0))  # Porcentaje
    # Costo fijo del domicilio por orden. Cada orden es de un solo negocio,
    # asi que si el cliente pide de dos tiendas se generan dos ordenes y se
    # cobran dos domicilios. Debe coincidir con ENVIO_POR_TIENDA del frontend
    # (frontend/src/constants/envio.js).
    COSTO_DOMICILIO_BASE = float(os.getenv("COSTO_DOMICILIO_BASE", 4000))  # COP
    COSTO_DOMICILIO_KM = float(os.getenv("COSTO_DOMICILIO_KM", 1000))  # COP por km
    
    # Email vía API HTTP de Brevo (Render bloquea SMTP saliente en el plan free,
    # por eso usamos la API REST de Brevo por HTTPS en vez de smtplib)
    BREVO_API_KEY = os.getenv("BREVO_API_KEY", "")
    SMTP_REMITENTE = os.getenv("BREVO_REMITENTE", "")
    # Correo que recibe el aviso cuando el servidor falla. Si no se
    # configura, se usa el mismo remitente: mejor avisar ahi que no avisar.
    EMAIL_ALERTAS = os.getenv("EMAIL_ALERTAS", "")

    # Aviso al WhatsApp del dueño cuando un negocio no acepta un pedido.
    # CallMeBot es un servicio gratis para mandarse mensajes a uno mismo:
    # se activa escribiendole desde WhatsApp y devuelve la clave. Si estas dos
    # variables no estan, el aviso se manda solo por correo (EMAIL_ALERTAS).
    CALLMEBOT_TELEFONO = os.getenv("CALLMEBOT_TELEFONO", "")
    CALLMEBOT_APIKEY = os.getenv("CALLMEBOT_APIKEY", "")

    # WhatsApp (Cloud API de Meta). Sin token ni phone id no se manda nada
    # y queda dicho en el registro: el codigo puede estar en produccion
    # antes de que la cuenta de Meta este lista.
    WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "")
    WHATSAPP_PHONE_ID = os.getenv("WHATSAPP_PHONE_ID", "")
    WHATSAPP_API_VERSION = os.getenv("WHATSAPP_API_VERSION", "v21.0")
    WHATSAPP_IDIOMA = os.getenv("WHATSAPP_IDIOMA", "es")
    WHATSAPP_PLANTILLA_BIENVENIDA = os.getenv("WHATSAPP_PLANTILLA_BIENVENIDA", "bienvenida_vendedor")
    SMTP_REMITENTE_NOMBRE = os.getenv("BREVO_REMITENTE_NOMBRE", "Zippy")

    # (Variables SMTP viejas, ya no se usan para email pero se dejan por si acaso)
    SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp-relay.brevo.com")
    SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
    SMTP_USER = os.getenv("BREVO_SMTP_USER", os.getenv("SMTP_USER", ""))
    SMTP_PASSWORD = os.getenv("BREVO_SMTP_KEY", os.getenv("SMTP_PASSWORD", ""))

    # SMS - Twilio (opcional)
    TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
    TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
    TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER", "")

    # Firebase Cloud Messaging (notificaciones push). Pega el JSON completo
    # de la clave de cuenta de servicio (Firebase > Configuración del proyecto
    # > Cuentas de servicio > Generar nueva clave privada) como variable de
    # entorno en Render, tal cual, sin recortar.
    FIREBASE_SERVICE_ACCOUNT_JSON = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "")

    # Verificación de cuenta
    CODIGO_VERIFICACION_MINUTOS = int(os.getenv("CODIGO_VERIFICACION_MINUTOS", 15))

    # Supabase Storage (imágenes de productos). Reemplaza el guardado en disco
    # local: Render borra el disco en cada redeploy/reinicio (plan free), asi
    # que las fotos "desaparecian" con cada push a main. Supabase Storage
    # persiste independientemente del backend.
    SUPABASE_URL = os.getenv("SUPABASE_URL", "")
    SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")
    SUPABASE_BUCKET_PRODUCTOS = os.getenv("SUPABASE_BUCKET_PRODUCTOS", "productos")
    # Bucket donde viven los paquetes de actualizacion del iPhone. Aparte de
    # las fotos a proposito: son archivos de otra naturaleza y conviene
    # poder borrarlos o vaciarlos sin tocar las imagenes de los productos.
    SUPABASE_BUCKET_BUNDLES = os.getenv("SUPABASE_BUCKET_BUNDLES", "bundles")

    # Llave con la que GitHub publica un paquete nuevo. Sin ella, nadie puede
    # publicar: el endpoint responde 503 en vez de quedar abierto.
    ACTUALIZACIONES_TOKEN = os.getenv("ACTUALIZACIONES_TOKEN", "")

# Instancia global de settings
settings = Settings()

# ============================================================================
# VALIDACIÓN DE ARRANQUE
# ============================================================================
# El servidor NO arranca sin SECRET_KEY. Antes había un valor por defecto
# ("cambiar-esto-en-produccion") que quedó publicado en el repositorio: con esa
# clave cualquiera podía firmar un token válido y entrar como administrador.
# Fallar al arrancar es preferible a quedar abierto sin que nadie se entere.

if len(settings.SECRET_KEY) < 32:
    raise RuntimeError(
        "SECRET_KEY no está configurada o es demasiado corta (mínimo 32 caracteres). "
        "Genera una con:  python -c \"import secrets; print(secrets.token_urlsafe(48))\"  "
        "y agrégala como variable de entorno en Render y en tu backend/.env local."
    )

# ============================================================================
# FUNCIÓN PARA OBTENER SESIÓN DE BASE DE DATOS
# ============================================================================

def get_db():
    """
    Dependency para obtener sesión de BD en endpoints de FastAPI
    Uso: async def mi_endpoint(db: Session = Depends(get_db)):
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ============================================================================
# FUNCIÓN DE INICIALIZACIÓN DE BASE DE DATOS
# ============================================================================

def init_db():
    """Crea todas las tablas en la BD (si no existen)"""
    Base.metadata.create_all(bind=engine)

    # create_all no altera tablas que ya existen en produccion, asi que las
    # columnas nuevas de un modelo existente se agregan a mano aqui. Sep 2026:
    # codigo_recogida (codigo ZP-0000 que el repartidor le muestra al vendedor).
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            conn.execute(text(
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS codigo_recogida VARCHAR(10)"
            ))
            # Sep 2026: validacion del primer pedido y reportes de repartidores
            for sql in (
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS requiere_validacion BOOLEAN NOT NULL DEFAULT FALSE",
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS fecha_validacion TIMESTAMP",
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS reporte_motivo VARCHAR(60)",
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS fecha_reporte TIMESTAMP",
                # Oct 2026: cuando se le aviso al dueño que el negocio no acepto
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS alerta_sin_confirmar TIMESTAMP",
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS alerta_sin_validar TIMESTAMP",
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS zona_domicilio VARCHAR(40)",
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS distancia_km NUMERIC(6,2)",
                "ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS reportes_cliente INTEGER NOT NULL DEFAULT 0",
                # Oct 2026: el cliente califica al repartidor que le llevo el pedido
                "ALTER TABLE resenas_calificaciones ADD COLUMN IF NOT EXISTS domiciliario_id UUID REFERENCES usuarios(id)",
                "ALTER TABLE resenas_calificaciones ADD COLUMN IF NOT EXISTS calificacion_domiciliario INTEGER",
                "ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS calificacion_promedio NUMERIC(3,2) DEFAULT 0",
                "ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS total_calificaciones INTEGER NOT NULL DEFAULT 0",
                # Oct 2026: los mandados ya se cobran y preguntan de donde traer
                "ALTER TABLE pedidos_especiales ADD COLUMN IF NOT EXISTS origen VARCHAR(300)",
                "ALTER TABLE pedidos_especiales ADD COLUMN IF NOT EXISTS costo_servicio NUMERIC(10,2)",
                # Nov 2026: fotos de la carta del negocio para que el cliente la vea
                "ALTER TABLE negocios ADD COLUMN IF NOT EXISTS fotos_carta JSON",
                # Nov 2026: pago con transferencia por QR y su revisión
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS transferencia_estado VARCHAR(20)",
                # Nov 2026: adicionales de cada producto (la tabla la crea create_all)
                "ALTER TABLE productos ADD COLUMN IF NOT EXISTS adicionales JSON",
                # Nov 2026: avisos de novedades (ver routes_avisos.py)
                "ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS acepta_novedades BOOLEAN",
                "ALTER TABLE negocios ADD COLUMN IF NOT EXISTS anunciado_en TIMESTAMP",
                # Los negocios que ya existían no se anuncian como "nuevos"
                "UPDATE negocios SET anunciado_en = COALESCE(fecha_creacion, now()) WHERE anunciado_en IS NULL AND (fecha_creacion IS NULL OR fecha_creacion < '2026-11-14')",
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS transferencia_revisada TIMESTAMP",
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS transferencia_revisor_id UUID REFERENCES usuarios(id)",
                # Nov 2026: invita a un amigo, cerrar por hoy
                "ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS codigo_invitacion VARCHAR(20)",
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_usuarios_codigo_invitacion ON usuarios (codigo_invitacion)",
                "ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS invitado_por UUID REFERENCES usuarios(id)",
                "ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS domicilios_gratis INTEGER DEFAULT 0",
                "ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS invitacion_premiada BOOLEAN DEFAULT FALSE",
                "ALTER TABLE negocios ADD COLUMN IF NOT EXISTS cerrado_hasta DATE",
                "ALTER TABLE productos ADD COLUMN IF NOT EXISTS opciones JSON",
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS domicilio_gratis BOOLEAN DEFAULT FALSE",
                # Dic 2026: aviso tipo llamada en la app nueva de Android
                "ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS push_llamada BOOLEAN DEFAULT FALSE",
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS domicilio_regalo NUMERIC(10,2)",
                # Dic 2026: cupones de domicilio gratis y aventón gratis
                "ALTER TABLE cupones_descuentos ADD COLUMN IF NOT EXISTS solo_primer_pedido BOOLEAN DEFAULT FALSE",
                "ALTER TABLE cupones_descuentos ADD COLUMN IF NOT EXISTS creado_por UUID REFERENCES usuarios(id)",
                "ALTER TABLE ordenes ADD COLUMN IF NOT EXISTS cupon_id UUID REFERENCES cupones_descuentos(id)",
                "ALTER TABLE viajes_moto ADD COLUMN IF NOT EXISTS cupon_id UUID REFERENCES cupones_descuentos(id)",
                "ALTER TABLE viajes_moto ADD COLUMN IF NOT EXISTS cupon_tope NUMERIC(10,2)",
            ):
                conn.execute(text(sql))
            conn.commit()
    except Exception as e:
        print(f"⚠️ No se pudo verificar/agregar codigo_recogida: {e}")

    # Oct 2026: la base de produccion se creo cuando el modelo tenia
    # email unique=True, asi que quedo un indice UNICO solo por email
    # (ix_usuarios_email) y nunca se creo el de (email, tipo_usuario).
    # Resultado: el multi-cuenta no funcionaba en produccion; quien ya era
    # repartidor o vendedor no podia crear su cuenta de cliente con el mismo
    # correo (el registro y "Continuar con Google" fallaban con error 500).
    # Se cambia por un indice normal + el unico por (email, tipo_usuario).
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            definicion = conn.execute(text(
                "SELECT indexdef FROM pg_indexes WHERE tablename = 'usuarios' AND indexname = 'ix_usuarios_email'"
            )).scalar()
            if definicion and "UNIQUE" in definicion.upper():
                conn.execute(text("DROP INDEX ix_usuarios_email"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_usuarios_email ON usuarios (email)"))
            conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_usuarios_email_tipo ON usuarios (email, tipo_usuario)"
            ))
            conn.commit()
    except Exception as e:
        print(f"⚠️ No se pudo ajustar el indice de email de usuarios: {e}")

    print("✅ Base de datos inicializada correctamente")

# ============================================================================
# FUNCIÓN DE CONEXIÓN A BD
# ============================================================================

def test_db_connection():
    """Prueba la conexión a PostgreSQL"""
    try:
        from sqlalchemy import text
        with engine.connect() as connection:
            result = connection.execute(text("SELECT 1"))
            print("✅ Conexión a PostgreSQL exitosa")
            return True
    except Exception as e:
        print(f"❌ Error conectando a PostgreSQL: {e}")
        return False