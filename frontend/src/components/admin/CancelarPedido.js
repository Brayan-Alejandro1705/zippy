import React, { useState } from 'react';
import { reglasService } from '../../config/api';
import { useToast } from '../../context/ToastContext';

// ============================================================================
// CancelarPedido — ventana para que el súper admin cancele un pedido o un
// mandado (dic 2026). No borra nada: queda "cancelado" en el historial y les
// llega un aviso al cliente, al negocio y al repartidor si ya lo tenía.
// ============================================================================

export const MOTIVOS = [
  ['cliente', 'El cliente pidió cancelarlo'],
  ['prueba', 'Era un pedido de prueba'],
  ['sin_repartidor', 'Ningún repartidor lo pudo tomar'],
  ['negocio', 'El negocio no lo pudo atender'],
  ['otro', 'Otro motivo'],
];

const CancelarPedido = ({ item, onCerrar, onListo }) => {
  const { addToast } = useToast();
  const [motivo, setMotivo] = useState('');
  const [enviando, setEnviando] = useState(false);
  if (!item) return null;

  const confirmar = async () => {
    setEnviando(true);
    try {
      await reglasService.cancelarAbierto(item.tipo, item.id, motivo);
      addToast(`${item.tipo === 'mandado' ? 'Mandado' : 'Pedido'} ${item.corto} cancelado`, 'success');
      onListo?.(item);
    } catch (err) {
      addToast(err.response?.data?.detail || 'No se pudo cancelar', 'error');
    } finally {
      setEnviando(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[1300] flex items-end justify-center bg-black/50 sm:items-center" onClick={onCerrar} role="dialog" aria-modal="true" aria-label="Cancelar pedido">
      <div className="w-full max-w-[440px] rounded-t-3xl bg-white p-5 pb-[max(env(safe-area-inset-bottom),20px)] dark:bg-noche-card sm:rounded-3xl" onClick={e => e.stopPropagation()}>
        <b className="block text-[18px] text-slate-800 dark:text-slate-100">Cancelar {item.tipo === 'mandado' ? 'mandado' : 'pedido'} {item.corto}</b>
        <p className="m-0 mt-1 text-[13.5px] text-slate-500 dark:text-slate-400">
          {item.cliente?.nombre || 'Cliente'}{item.donde ? ` · ${item.donde}` : ''}
        </p>
        {item.repartidor && (
          <p className="m-0 mt-2.5 rounded-xl bg-amber-50 p-2.5 text-[13px] font-semibold text-amber-800 dark:bg-amber-500/10 dark:text-amber-200">
            Ojo: {item.repartidor.nombre} ya lo tiene. Le llega un aviso de que ya no tiene que llevarlo.
          </p>
        )}
        <p className="m-0 mt-4 text-[13px] font-bold text-slate-600 dark:text-slate-300">¿Por qué se cancela?</p>
        <div className="mt-2 flex flex-col gap-2">
          {MOTIVOS.map(([k, t]) => (
            <button key={k} type="button" onClick={() => setMotivo(k)}
              className={`cursor-pointer rounded-xl border-[1.5px] border-solid px-3.5 py-3 text-left font-[inherit] text-[14px] font-semibold ${motivo === k
                ? 'border-red-400 bg-red-50 text-red-700 dark:bg-red-500/10 dark:text-red-200'
                : 'border-slate-200 bg-white text-slate-700 dark:border-noche-borde dark:bg-noche-alt dark:text-slate-200'}`}>
              {t}
            </button>
          ))}
        </div>
        <p className="m-0 mt-3 text-[12.5px] text-slate-500">No se borra: queda como cancelado en el historial y al cliente le llega un aviso.</p>
        <div className="mt-4 flex gap-2">
          <button type="button" onClick={onCerrar} className="flex-1 cursor-pointer rounded-xl border-0 bg-slate-100 p-3 font-[inherit] text-[14.5px] font-extrabold text-slate-700 dark:bg-noche-alt dark:text-slate-200">Volver</button>
          <button type="button" disabled={!motivo || enviando} onClick={confirmar}
            className="flex-1 cursor-pointer rounded-xl border-0 bg-red-600 p-3 font-[inherit] text-[14.5px] font-extrabold text-white disabled:opacity-50">
            {enviando ? 'Cancelando…' : `Cancelar ${item.tipo === 'mandado' ? 'mandado' : 'pedido'}`}
          </button>
        </div>
      </div>
    </div>
  );
};

export default CancelarPedido;
