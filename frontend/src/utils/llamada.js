// ============================================================================
// llamada.js - Cola de la pantalla tipo llamada (dic 2026)
//
// push.js recibe el aviso (con la app abierta, o al tocarlo con la app
// cerrada) y aqui lo deja; LlamadaEntrante.js lo muestra. Va aparte para que
// push.js no tenga que importar React.
//
// Si el aviso llega antes de que se monte la pantalla (arranque en frio), se
// guarda y se entrega en cuanto alguien se suscribe.
// ============================================================================

let oyente = null;
let pendiente = null;

/** datos: el `data` del push (campos ll_*). sonar: con timbre (llego con la app abierta). */
export const mostrarLlamada = (datos, { sonar = false } = {}) => {
  if (!datos || String(datos.llamada) !== '1') return false;
  const aviso = { datos, sonar, llego: Date.now() };
  if (oyente) oyente(aviso); else pendiente = aviso;
  return true;
};

export const alLlegarLlamada = (fn) => {
  oyente = fn;
  if (pendiente) {
    // Un aviso de hace mas de un minuto ya se le ofrecio a otro
    if (Date.now() - pendiente.llego < 60000) fn(pendiente);
    pendiente = null;
  }
  return () => { if (oyente === fn) oyente = null; };
};

/** La app de Android nueva dibuja ella misma el aviso tipo llamada. */
export const androidConLlamada = () => {
  try {
    return window.Capacitor?.getPlatform?.() === 'android' && /ZippyLlamada\/1/.test(navigator.userAgent || '');
  } catch {
    return false;
  }
};

// Solo para las capturas de prueba (no existe en la app publicada)
if (process.env.REACT_APP_PRUEBA_LLAMADA === '1') window.__zippyLlamada = mostrarLlamada;
