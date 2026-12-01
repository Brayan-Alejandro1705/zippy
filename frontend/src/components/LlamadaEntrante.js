import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { registerPlugin } from '@capacitor/core';
import Icon from './Icons';
import { ordenesService, pedidosEspecialesService } from '../config/api';
import { alLlegarLlamada } from '../utils/llamada';
import { activarCuenta, rutaPorTipo } from '../utils/cuentas';

// ============================================================================
// LlamadaEntrante — pantalla tipo llamada (dic 2026)
//
// Sale cuando llega un pedido nuevo al negocio, un pedido listo o un mandado
// al repartidor, o un aventón al conductor:
//  - con la app abierta: de una, con el timbre de ZIPPYGO repitiéndose;
//  - con la app cerrada: el aviso suena en el celular y al tocarlo se abre
//    esta pantalla (en Android nuevo, el aviso ya trae los botones).
//
// Todo lo que muestra viene en el mismo aviso (campos ll_* que arma
// backend/llamadas.py), así que no espera al servidor para salir.
// ============================================================================

const SEGUNDOS_MAX = 45;

const ICONO = { bolsa: 'paquete', moto: 'moto', persona: 'perfil' };

const usuarioActual = () => {
  try { return JSON.parse(localStorage.getItem('usuario')) || {}; } catch { return {}; }
};

const leerFilas = (texto) => {
  try {
    const f = JSON.parse(texto || '[]');
    return Array.isArray(f) ? f.filter(x => Array.isArray(x) && x[0]) : [];
  } catch { return []; }
};

const esIphone = () => window.Capacitor?.getPlatform?.() === 'ios';

// Android nuevo (LlamadaPlugin.java): calla el timbre del aviso cuando el
// celular abrió esta pantalla solo, con el teléfono bloqueado. En versiones
// viejas no existe y la llamada falla sin hacer nada.
const PluginLlamada = registerPlugin('ZippyLlamada');
const callarAvisoAndroid = (datos) => {
  const id = datos?.zippy_notif;
  if (!id || window.Capacitor?.getPlatform?.() !== 'android') return;
  try { PluginLlamada.callar({ id: String(id) }).catch(() => {}); } catch { /* app vieja */ }
};

const LlamadaEntrante = () => {
  const navigate = useNavigate();
  const [aviso, setAviso] = useState(null);
  const [estado, setEstado] = useState('sonando'); // sonando | aceptando | error
  const [error, setError] = useState('');
  const [segundos, setSegundos] = useState(0);
  const audio = useRef(null);
  const avisoRef = useRef(null);
  avisoRef.current = aviso;

  const callar = useCallback((datos) => {
    callarAvisoAndroid(datos || avisoRef.current?.datos);
    try { audio.current?.pause(); } catch { /* nada */ }
    audio.current = null;
    try { navigator.vibrate?.(0); } catch { /* nada */ }
  }, []);

  const cerrar = useCallback(() => {
    callar(null);
    setAviso(null);
  }, [callar]);

  // A dónde lleva y qué hace "Aceptar", según el tipo de aviso
  const aceptar = useCallback(async (a = aviso) => {
    if (!a) return;
    const d = a.datos;
    const id = String(d.relacionado_id || '');
    callar(d);
    setEstado('aceptando');
    // El aviso es de otra cuenta guardada en este celular (por ejemplo, llega
    // al negocio mientras la persona mira su perfil de cliente): se pasa a esa
    // cuenta y al recargar se acepta solo (push.js lo retoma).
    const destino = d.usuario_id;
    if (destino && usuarioActual().id && destino !== usuarioActual().id) {
      const u = activarCuenta(destino);
      if (u) {
        sessionStorage.setItem('push_pendiente', JSON.stringify({ ...d, accion: 'aceptar', cambio_cuenta: '1' }));
        window.location.replace(rutaPorTipo(u.tipo_usuario));
        return;
      }
    }
    try {
      if (d.tipo === 'pedido_nuevo') {
        await ordenesService.actualizar(id, { estado: 'en_preparacion' });
        setAviso(null);
        navigate('/vendor/ordenes');
      } else if (d.tipo === 'pedido_por_entregar') {
        await ordenesService.actualizar(id, { domiciliario_id: usuarioActual().id });
        setAviso(null);
        navigate('/repartidor');
      } else if (d.tipo === 'mandado_nuevo') {
        await pedidosEspecialesService.aceptar(id);
        setAviso(null);
        navigate('/repartidor');
      } else {
        // Aventón: el conductor pone su precio en la pantalla de aventones
        setAviso(null);
        navigate('/conductor');
      }
    } catch (err) {
      const otro = d.tipo === 'pedido_nuevo' ? 'Puede que el cliente lo haya cancelado.' : 'Puede que ya lo haya tomado otro repartidor.';
      setError(err.response?.data?.detail || `No se pudo aceptar. ${otro}`);
      setEstado('error');
    }
  }, [aviso, callar, navigate]);

  useEffect(() => alLlegarLlamada((nuevo) => {
    setError('');
    setSegundos(0);
    setEstado('sonando');
    setAviso(nuevo);
    try { audio.current?.pause(); } catch { /* nada */ }
    audio.current = null;
    if (nuevo.sonar && !esIphone()) {
      try {
        const a = new Audio('/timbre.mp3');
        a.loop = true;
        a.play().catch(() => {});
        audio.current = a;
      } catch { /* sin audio: queda la vibración */ }
      try { navigator.vibrate?.([600, 400, 600, 400, 600, 400, 600, 400, 600]); } catch { /* nada */ }
    }
    // Tocó "Aceptar" en el aviso de Android: se acepta de una
    if (String(nuevo.datos?.accion || '') === 'aceptar') aceptar(nuevo);
  }), [aceptar]);

  // Contador "sonando 0:12" y cierre solo a los 45 s
  useEffect(() => {
    if (!aviso || estado !== 'sonando') return undefined;
    const t = setInterval(() => setSegundos(s => {
      if (s + 1 >= SEGUNDOS_MAX) { cerrar(); return 0; }
      return s + 1;
    }), 1000);
    return () => clearInterval(t);
  }, [aviso, estado, cerrar]);

  useEffect(() => () => callar(), [callar]);

  if (!aviso) return null;
  const d = aviso.datos;
  const filas = leerFilas(d.ll_filas);
  const esAventon = d.ll_icono === 'persona';
  const etiqueta = d.tipo === 'pedido_nuevo' ? 'Pedido nuevo' : esAventon ? 'Aventón' : d.tipo === 'mandado_nuevo' ? 'Mandado' : 'Pedido para llevar';
  const rechazo = d.tipo === 'pedido_nuevo' ? 'Ver después' : 'Ahora no';
  const reloj = `${Math.floor(segundos / 60)}:${String(segundos % 60).padStart(2, '0')}`;

  return (
    <div role="dialog" aria-modal="true" aria-label={d.ll_titulo || 'Aviso'}
      className="fixed inset-0 z-[3000] flex flex-col items-center overflow-y-auto px-5 text-white"
      style={{
        paddingTop: 'max(env(safe-area-inset-top), 18px)',
        paddingBottom: 'max(env(safe-area-inset-bottom), 22px)',
        background: 'radial-gradient(120% 70% at 50% 18%, #7a3a12 0%, #2b2420 45%, #0f172a 75%)',
      }}>
      <span className="mt-2 inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1.5 text-[12.5px] font-bold">
        {estado === 'sonando' ? <>🔊 {etiqueta} · sonando {reloj}</> : etiqueta}
      </span>

      <div className="relative mt-9 flex h-[150px] w-[150px] shrink-0 items-center justify-center">
        <span className="absolute inset-0 animate-ping rounded-full border-2 border-solid border-zippy/40" style={{ animationDuration: '1.8s' }} />
        <span className="absolute inset-[14px] rounded-full border-2 border-solid border-zippy/50" />
        <span className="flex h-[92px] w-[92px] items-center justify-center rounded-full bg-zippy shadow-[0_0_40px_rgba(255,122,0,0.55)]">
          <Icon name={ICONO[d.ll_icono] || 'campana_aviso'} size={44} />
        </span>
      </div>

      <h1 className="m-0 mt-7 text-center text-[27px] font-black leading-tight">{d.ll_titulo}</h1>
      {d.ll_sub && <p className="m-0 mt-1.5 text-center text-[14.5px] text-white/75">{d.ll_sub}</p>}

      {(filas.length > 0 || d.ll_total) && (
        <div className="mt-6 w-full max-w-[400px] rounded-2xl border border-solid border-white/15 bg-white/[0.07] px-4 py-3">
          {filas.map(([a, b], i) => (
            <div key={i} className="flex items-baseline justify-between gap-3 py-1 text-[14px]">
              <span className="min-w-0 text-white/75">{a}</span>
              {b && <b className="shrink-0 text-right">{b}</b>}
            </div>
          ))}
          {d.ll_total && (
            <div className="mt-2 flex items-baseline justify-between gap-3 border-0 border-t border-solid border-white/15 pt-2.5">
              <span className="text-[13.5px] text-white/75">{d.ll_total_label}</span>
              <b className="text-[24px] font-black text-orange-300">{d.ll_total}</b>
            </div>
          )}
        </div>
      )}

      {estado === 'error' && (
        <p className="m-0 mt-4 w-full max-w-[400px] rounded-xl bg-red-500/20 p-3 text-center text-[14px] font-semibold text-red-100">{error}</p>
      )}

      <div className="mt-auto flex w-full max-w-[400px] items-start justify-around pt-8">
        <button type="button" onClick={cerrar}
          className="flex cursor-pointer flex-col items-center gap-2 border-0 bg-transparent font-[inherit] text-[14.5px] font-bold text-white">
          <span className="flex h-[72px] w-[72px] items-center justify-center rounded-full bg-slate-600/70"><Icon name={estado === 'error' ? 'cerrar' : 'reloj'} size={28} /></span>
          {estado === 'error' ? 'Cerrar' : rechazo}
        </button>
        {estado !== 'error' && (
          <button type="button" onClick={() => aceptar()} disabled={estado === 'aceptando'}
            className="flex cursor-pointer flex-col items-center gap-2 border-0 bg-transparent font-[inherit] text-[14.5px] font-bold text-white disabled:opacity-70">
            <span className="flex h-[72px] w-[72px] items-center justify-center rounded-full bg-emerald-500 shadow-[0_0_0_8px_rgba(16,185,129,0.18)]">
              {estado === 'aceptando'
                ? <span className="h-7 w-7 animate-spin rounded-full border-[3px] border-solid border-white/40 border-t-white" />
                : <Icon name={esAventon ? 'ver' : 'check'} size={30} />}
            </span>
            {estado === 'aceptando' ? 'Aceptando…' : (d.ll_boton || 'Aceptar')}
          </button>
        )}
      </div>
    </div>
  );
};

export default LlamadaEntrante;
