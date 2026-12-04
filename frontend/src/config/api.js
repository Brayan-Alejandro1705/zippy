import axios from 'axios';
import { sincronizarAccessToken } from '../utils/cuentas';

// ── URLs base ────────────────────────────────────────────────────────────────
const PROD_API_URL  = 'https://zippy-eedd.onrender.com/api/v1';  // servidor en la nube (Render)
const LOCAL_API_URL = 'http://localhost:8000/api/v1';            // desarrollo web local

const getApiBaseUrl = () => {
  // 1. Override manual por variable de entorno
  if (process.env.REACT_APP_API_URL) return process.env.REACT_APP_API_URL;

  // 2. Dentro del APK (Capacitor) → SIEMPRE el servidor en la nube
  if (window.Capacitor) return PROD_API_URL;

  // 3. Desarrollo web en tu PC → backend local
  if (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1') {
    return LOCAL_API_URL;
  }

  // 4. Cualquier otro caso (web desplegada) → nube
  return PROD_API_URL;
};

const API_BASE_URL = getApiBaseUrl();
export { API_BASE_URL };

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: { 'Content-Type': 'application/json' },
});

// ── Request: attach access token ─────────────────────────────────────────────
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('access_token');
    if (token) config.headers.Authorization = `Bearer ${token}`;
    return config;
  },
  (error) => Promise.reject(error)
);

// ── Response: auto-refresh on 401 ────────────────────────────────────────────
let isRefreshing = false;
let failedQueue = [];

const processQueue = (error, token = null) => {
  failedQueue.forEach(({ resolve, reject }) => error ? reject(error) : resolve(token));
  failedQueue = [];
};

const redirectToLogin = () => {
  localStorage.removeItem('access_token');
  localStorage.removeItem('refresh_token');
  localStorage.removeItem('usuario');
  window.location.replace('/login');
};

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error.config;

    if (error.response?.status !== 401 || original._retry) {
      return Promise.reject(error);
    }

    // Visitante sin cuenta: puede ver la tienda, y si una ruta que pide sesion
    // responde 401 simplemente se ignora (antes lo sacaba al login).
    if (!localStorage.getItem('access_token') && !localStorage.getItem('refresh_token')) {
      return Promise.reject(error);
    }

    if (isRefreshing) {
      return new Promise((resolve, reject) => {
        failedQueue.push({ resolve, reject });
      }).then(token => {
        original.headers.Authorization = `Bearer ${token}`;
        return api(original);
      });
    }

    original._retry = true;
    isRefreshing = true;

    const refreshToken = localStorage.getItem('refresh_token');
    if (!refreshToken) { redirectToLogin(); return Promise.reject(error); }

    try {
      const { data } = await axios.post(`${API_BASE_URL}/auth/refresh`, { refresh_token: refreshToken });
      localStorage.setItem('access_token', data.access_token);
      sincronizarAccessToken(data.access_token); // mantiene al día la copia en "cuentas_guardadas"
      api.defaults.headers.Authorization = `Bearer ${data.access_token}`;
      processQueue(null, data.access_token);
      original.headers.Authorization = `Bearer ${data.access_token}`;
      return api(original);
    } catch (refreshError) {
      processQueue(refreshError, null);
      redirectToLogin();
      return Promise.reject(refreshError);
    } finally {
      isRefreshing = false;
    }
  }
);

export default api;

// ── Servicios ─────────────────────────────────────────────────────────────────

export const authService = {
  login:    (email, password, tipo_usuario) => api.post('/auth/login', { email, password, tipo_usuario }),
  eliminarCuenta: (password) => api.post('/auth/eliminar-cuenta', { password }),
  registro: (datos) => api.post('/auth/registro', datos),
  me:       () => api.get('/auth/me'),
  // Entrar con Google o Apple: el celular manda el token de Firebase (solo clientes)
  social:   (id_token, nombre) => api.post('/auth/social', { id_token, nombre }),
  logout:   () => api.post('/auth/logout'),
  verificarCodigo: (email, codigo, tipo_usuario) => api.post('/auth/verificar-codigo', { email, codigo, tipo_usuario }),
  reenviarCodigo:  (email, metodo_verificacion, tipo_usuario) => api.post('/auth/reenviar-codigo', { email, metodo_verificacion, tipo_usuario }),
  olvidePassword:      (email, tipo_usuario, metodo_verificacion) =>
    api.post('/auth/olvide-password', { email, tipo_usuario, metodo_verificacion }),
  restablecerPassword: (email, tipo_usuario, codigo, nueva_password) =>
    api.post('/auth/restablecer-password', { email, tipo_usuario, codigo, nueva_password }),
};

export const pedidosEspecialesService = {
  crear:        (datos) => api.post('/pedidos-especiales/', datos),
  misPedidos:   () => api.get('/pedidos-especiales/mis-pedidos/'),
  cancelar:     (id) => api.post(`/pedidos-especiales/${id}/cancelar/`),
  // domiciliario
  disponibles:  () => api.get('/pedidos-especiales/disponibles/'),
  misEntregas:  () => api.get('/pedidos-especiales/mis-entregas/'),
  aceptar:      (id) => api.post(`/pedidos-especiales/${id}/aceptar/`),
  entregar:     (id) => api.post(`/pedidos-especiales/${id}/entregar/`),
  // Chat del mandado. Mismos nombres que en ordenesService para que el
  // componente del chat sirva igual con los dos.
  estadoChat:    (id) => api.get(`/pedidos-especiales/${id}/chat-estado/`),
  mensajes:      (id) => api.get(`/pedidos-especiales/${id}/mensajes/`),
  enviarMensaje: (id, contenido) => api.post(`/pedidos-especiales/${id}/mensajes/`, { contenido }),
};

export const clienteService = {
  // Productos guardados
  favoritos:        () => api.get('/cliente/favoritos/'),
  agregarFavorito:  (producto_id) => api.post('/cliente/favoritos/', { producto_id }),
  quitarFavorito:   (producto_id) => api.delete(`/cliente/favoritos/${producto_id}/`),

  // Direcciones
  direcciones:       () => api.get('/cliente/direcciones/'),
  agregarDireccion:  (datos) => api.post('/cliente/direcciones/', datos),
  marcarPrincipal:   (id) => api.patch(`/cliente/direcciones/${id}/principal/`),
  eliminarDireccion: (id) => api.delete(`/cliente/direcciones/${id}/`),
};

export const adminService = {
  estadisticas: () => api.get('/admin/estadisticas/'),
  // Pedidos, ventas, lo mas vendido... con datos reales (ver ResumenNegocio)
  resumen:      () => api.get('/admin/resumen/'),
  // Cuenta de ZIPPYGO para cobrar con QR (nov 2026)
  pagoQR:          () => api.get('/admin/pago-qr/'),
  guardarPagoQR:   (datos) => api.put('/admin/pago-qr/', datos),
  subirImagenQR:   (archivo) => {
    const formData = new FormData();
    formData.append('file', archivo);
    return api.post('/admin/pago-qr/imagen', formData, { timeout: 60000, headers: { 'Content-Type': 'multipart/form-data' } });
  },
  quitarImagenQR:  () => api.delete('/admin/pago-qr/imagen'),
  obtenerSoporte:    () => api.get('/admin/configuracion/soporte'),
  actualizarSoporte: (whatsapp) => api.put('/admin/configuracion/soporte', { whatsapp }),
  obtenerDomicilio:    () => api.get('/admin/configuracion/domicilio'),
  // Domicilio por zonas (oct 2026): centro, anillos y precio de cada uno
  obtenerZonas:        () => api.get('/admin/configuracion/zonas'),
  // Lo que hizo un repartidor: periodo = 'hoy' | 'semana' | 'mes'
  domiciliosRepartidor: (id, periodo) => api.get(`/admin/repartidores/${id}/domicilios`, { params: { periodo } }),
  guardarZonas:        (datos) => api.put('/admin/configuracion/zonas', datos),
  actualizarDomicilio: (costo) =>
    api.put('/admin/configuracion/domicilio', { costo_domicilio: costo }),
  obtenerMandado:    () => api.get('/admin/configuracion/mandado'),
  actualizarMandado: (costo) =>
    api.put('/admin/configuracion/mandado', { costo_mandado: costo }),
  obtenerActualizacion:    () => api.get('/admin/configuracion/actualizacion'),
  actualizarActualizacion: (version_minima, obligatoria, mensaje) =>
    api.put('/admin/configuracion/actualizacion', { version_minima, obligatoria, mensaje }),
};

// Lectura del WhatsApp de soporte. El endpoint es público, lo usa el centro
// de ayuda de todos los perfiles (cliente, vendedor, repartidor y admin).
export const soporteService = {
  obtener: () => api.get('/admin/configuracion/soporte'),
};

// Costo del domicilio. Lo consultan el carrito y el checkout para mostrar el
// MISMO valor que el servidor va a cobrar. El endpoint de lectura es publico.
export const domicilioService = {
  obtener: () => api.get('/admin/configuracion/domicilio'),
  // Precio y zona para el punto que marco el cliente (el servidor lo vuelve
  // a calcular al crear la orden; esto es para mostrarlo antes)
  cotizar: (lat, lng) => api.get('/admin/configuracion/domicilio/cotizar', {
    params: lat != null && lng != null ? { lat, lng } : {},
  }),
};

// Lo que cobra ZIPPYGO por un mandado, aparte de lo que valga la compra.
// Es publico a proposito: el cliente tiene que verlo ANTES de pedir.
export const mandadoService = {
  costo: () => api.get('/admin/configuracion/mandado'),
};

export const usuariosService = {
  listar:       (params) => api.get('/usuarios/', { params }),
  obtener:      (id) => api.get(`/usuarios/${id}/`),
  cambiarEstado:(id, estado) => api.patch(`/usuarios/${id}/`, { estado: estado.toLowerCase() }),
  actualizarPerfil: (datos) => api.put('/usuarios/me/', datos),
  cambiarPassword: (passwordActual, passwordNueva) =>
    api.post('/usuarios/me/password/', { password_actual: passwordActual, password_nueva: passwordNueva }),
};

// Viajes en moto y carro (oct 2026): conductores independientes, ZIPPYGO solo conecta
// Dic 2026: cupones de domicilio gratis y aventón gratis (los paga ZIPPYGO)
export const cuponesService = {
  validar:     (codigo, tipo = 'domicilio', subtotal) => api.post('/cupones/validar', { codigo, tipo, subtotal }),
  // súper admin
  lista:       () => api.get('/cupones/admin/'),
  codigoNuevo: (tipo) => api.get('/cupones/admin/codigo-nuevo', { params: { tipo } }),
  crear:       (datos) => api.post('/cupones/admin/', datos),
  cambiar:     (id, activo) => api.put(`/cupones/admin/${id}`, { activo }),
  deudas:      () => api.get('/cupones/admin/deudas/'),
  pagar:       (usuarioId) => api.post(`/cupones/admin/deudas/${usuarioId}/pagar`),
};

export const viajesService = {
  servicio:     () => api.get('/viajes/servicio/'),
  // pasajero
  pedir:        (datos) => api.post('/viajes/', datos),
  mio:          () => api.get('/viajes/mio/'),
  historial:    () => api.get('/viajes/historial/'),
  cancelar:     (id, motivo) => api.post(`/viajes/${id}/cancelar/`, { motivo }),
  calificar:    (id, calificacion) => api.post(`/viajes/${id}/calificar/`, { calificacion }),
  // conductor
  estado:       () => api.get('/viajes/conductor/estado/'),
  enLinea:      (en_linea) => api.post('/viajes/conductor/en-linea/', { en_linea }),
  disponibles:  (pos) => api.get('/viajes/disponibles/', { params: pos || {} }),
  aceptar:      (id, precio) => api.post(`/viajes/${id}/aceptar/`, { precio }),
  llegue:       (id) => api.post(`/viajes/${id}/llegue/`),
  iniciar:      (id) => api.post(`/viajes/${id}/iniciar/`),
  terminar:     (id) => api.post(`/viajes/${id}/terminar/`),
  soltar:       (id, motivo) => api.post(`/viajes/${id}/soltar/`, { motivo }),
  // repartidor: la tarjeta de aventones en su pantalla de pedidos
  repartidor:   () => api.get('/viajes/repartidor/resumen/'),
  // súper admin
  resumen:          () => api.get('/viajes/admin/resumen/'),
  encender:         (tipo_vehiculo, activo) => api.put('/viajes/admin/servicio/', { tipo_vehiculo, activo }),
  repartidoresAventon: (activo) => api.put('/viajes/admin/repartidores/', { activo }),
  crearConductor:   (datos) => api.post('/viajes/admin/conductores/', datos),
  editarConductor:  (id, datos) => api.put(`/viajes/admin/conductores/${id}/`, datos),
  documentos:       (id) => api.get(`/viajes/admin/conductores/${id}/documentos/`),
  // el conductor se inscribe solo (fotos de sus papeles): puede tardar con datos
  inscribirse:      (formData) => api.post('/viajes/inscripcion/', formData, { timeout: 120000, headers: { 'Content-Type': 'multipart/form-data' } }),
};

export const repartidoresService = {
  // Solo un súper admin puede llamar esto (ver _requiere_super_admin en el backend).
  crear: (datos) => api.post('/usuarios/repartidor/', datos),
};

export const vendedoresService = {
  crear:        (datos) => api.post('/usuarios/vendedor/', datos),
  listar:       (params) => api.get('/usuarios/vendedores/', { params }),
  obtener:      (id) => api.get(`/usuarios/vendedores/${id}/`),
  cambiarEstado:(id, estado) => api.patch(`/usuarios/${id}/`, { estado: estado.toLowerCase() }),
};

// Avisos de novedades y promociones (nov 2026)
// Nov 2026: "Invita a un amigo" (domicilio gratis para los dos)
export const invitacionesService = {
  mia:     () => api.get('/invitaciones/mia'),
  canjear: (codigo) => api.post('/invitaciones/canjear', { codigo }),
};

// Nov 2026: interruptores del súper admin y pedidos que nadie toma
export const reglasService = {
  ver:       () => api.get('/admin/reglas/'),
  cambiar:   (datos) => api.put('/admin/reglas/', datos),
  esperando: () => api.get('/admin/esperando-repartidor/'),
  avisarRepartidores: () => api.post('/admin/esperando-repartidor/avisar'),
  // Dic 2026: todos los pedidos y mandados abiertos, y cancelarlos desde el panel
  abiertos:  () => api.get('/admin/abiertos/'),
  cancelarAbierto: (tipo, id, motivo) => api.post(`/admin/abiertos/${tipo}/${id}/cancelar`, { motivo }),
};

export const avisosService = {
  miPreferencia:     () => api.get('/avisos/mi-preferencia'),
  cambiarPreferencia:(acepta) => api.put('/avisos/mi-preferencia', { acepta }),
  abierto:           (id) => api.post(`/avisos/${id}/abierto`),
  panel:             () => api.get('/avisos/'),
  enviar:            (datos) => api.post('/avisos/', datos),
  cambiarAuto:       (activo) => api.put('/avisos/auto', { activo }),
};

// Adicionales de los productos (nov 2026): gomas, shot, extra queso...
export const adicionalesService = {
  mios:        () => api.get('/adicionales/mios'),
  crear:       (datos) => api.post('/adicionales/', datos),
  cambiar:     (id, datos) => api.put(`/adicionales/${id}`, datos),
  borrar:      (id) => api.delete(`/adicionales/${id}`),
  deProducto:  (productoId) => api.get(`/adicionales/producto/${productoId}`),
  asignar:     (productoId, ids, aplicarACategoria = false) =>
    api.put(`/adicionales/producto/${productoId}`, { ids, aplicar_a_categoria: aplicarACategoria }),
};

export const productosService = {
  listar:    (negocio_id, params = {}) => api.get('/productos/', { params: { negocio_id, ...params } }),
  // Panel del negocio: incluye los pausados (la lista publica no los trae)
  misProductos: () => api.get('/productos/mis-productos'),
  obtener:   (id) => api.get(`/productos/${id}`),
  crear:     (negocio_id, datos) => api.post('/productos/', datos, { params: { negocio_id } }),
  actualizar:(id, datos) => api.put(`/productos/${id}`, datos),
  eliminar:  (id) => api.delete(`/productos/${id}`),
  crearOferta:   (id, datos) => api.post(`/productos/${id}/oferta`, datos),
  cancelarOferta:(id) => api.delete(`/productos/${id}/oferta`),
  // Subir el menú con una foto (oct 2026): Gemini lee la carta y devuelve un borrador
  menuIAEstado: () => api.get('/productos/menu-ia/estado'),
  leerMenu: (fotos, categorias) => {
    const formData = new FormData();
    fotos.forEach((f, i) => formData.append('fotos', f, `menu-${i + 1}.jpg`));
    formData.append('categorias', JSON.stringify(categorias || []));
    return api.post('/productos/leer-menu', formData, { timeout: 120000, headers: { 'Content-Type': 'multipart/form-data' } });
  },
  subirImagen:(file) => {
    const formData = new FormData();
    formData.append('file', file);
    return api.post('/productos/upload-imagen', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
};

export const negociosService = {
  listarServicios: () => api.get('/negocios/', { params: { es_servicio: true, limit: 100 } }),
  listar:      (params) => api.get('/negocios/', { params }),
  miNegocio:   () => api.get('/negocios/mi-negocio'),
  // Nov 2026: cerrar la tienda solo por hoy (mañana abre sola)
  cerrarHoy:   (cerrado) => api.put('/negocios/mi-negocio/cerrar-hoy', { cerrado }),
  obtener:     (id) => api.get(`/negocios/${id}`),
  actualizar:  (id, datos) => api.put(`/negocios/${id}`, datos),
  estadisticas:(id) => api.get(`/negocios/${id}/estadisticas`),
  productos:   (id) => api.get(`/negocios/${id}/productos`),
  // Fotos de la carta (nov 2026): el cliente las ve con "Ver la carta"
  subirCarta: (fotos, reemplazar = false) => {
    const formData = new FormData();
    fotos.forEach((f, i) => formData.append('fotos', f, `carta-${i + 1}.jpg`));
    formData.append('reemplazar', reemplazar ? 'true' : 'false');
    return api.post('/negocios/mi-negocio/carta', formData, { timeout: 120000, headers: { 'Content-Type': 'multipart/form-data' } });
  },
  quitarFotoCarta: (indice) => api.delete(`/negocios/mi-negocio/carta/${indice}`),
};

export const ordenesService = {
  listar:    (params = {}) => api.get('/ordenes/', { params }),
  obtener:   (id) => api.get(`/ordenes/${id}`),
  crear:     (datos) => api.post('/ordenes/', datos),
  actualizar:(id, datos) => api.put(`/ordenes/${id}`, datos),
  seguimiento:(id) => api.get(`/ordenes/${id}/seguimiento`),
  ubicacionDomiciliario:(id) => api.get(`/ordenes/${id}/ubicacion`),
  estadoChat:    (id) => api.get(`/ordenes/${id}/chat-estado`),
  mensajes:      (id) => api.get(`/ordenes/${id}/mensajes`),
  enviarMensaje: (id, contenido) => api.post(`/ordenes/${id}/mensajes`, { contenido }),
  confirmarRecogida: (id, codigo) => api.post(`/ordenes/${id}/confirmar-recogida`, { codigo }),
  // El servidor solo la deja cancelar si todavia no entro en preparacion
  cancelar:  (id) => api.delete(`/ordenes/${id}`),
  // Seguridad: validacion del primer pedido y reportes de repartidores
  porValidar:         () => api.get('/ordenes/validacion/pendientes'),
  validar:            (id, aprobar, motivo) => api.post(`/ordenes/${id}/validar`, { aprobar, motivo }),
  reportarCliente:    (id, motivo) => api.post(`/ordenes/${id}/reportar-cliente`, { motivo }),
  clientesReportados: () => api.get('/ordenes/validacion/reportados'),
  // Pedidos parados: sin confirmar, sin validar o listos sin repartidor
  atascados:          () => api.get('/ordenes/validacion/atascados'),
  reactivarCliente:   (usuarioId) => api.post(`/ordenes/validacion/reactivar/${usuarioId}`),
  // Pago con transferencia por QR (nov 2026): el QR es de ZIPPYGO y lo
  // muestra el repartidor al entregar; un súper admin confirma que llegó
  pagoQRInfo:         () => api.get('/ordenes/pago-qr/info'),
  transferencias:     () => api.get('/ordenes/transferencias/lista'),
  revisarTransferencia: (id, llego) => api.post(`/ordenes/transferencias/${id}/revisar`, { llego }),
};

export const logsService = {
  listar: (accion) => api.get('/logs/', { params: accion && accion !== 'Todas' ? { accion } : {} }),
};

export const resenasService = {
  crear:           (datos) => api.post('/resenas/', datos),
  obtenerPorOrden: (ordenId) => api.get(`/resenas/orden/${ordenId}`),
  listarPorNegocio:(negocioId, params = {}) => api.get(`/resenas/negocio/${negocioId}`, { params }),
};