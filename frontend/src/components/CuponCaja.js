import React, { useState } from 'react';
import Icon from './Icons';
import { cuponesService } from '../config/api';
import { cx } from '../ui/tw';

// ============================================================================
// CuponCaja — "¿Tienes un cupón?" (dic 2026). Se usa en el checkout
// (domicilio gratis) y al pedir un aventón (aventón gratis hasta un tope).
// Valida el código con el servidor; el pedido lo vuelve a validar al crearse.
// ============================================================================

const plata = n => `$${Math.round(Number(n || 0)).toLocaleString('es-CO')}`;

const CuponCaja = ({ tipo = 'domicilio', subtotal, cupon, onCambio, className = '', bloqueo }) => {
  const [texto, setTexto] = useState('');
  const [error, setError] = useState('');
  const [enviando, setEnviando] = useState(false);

  const usar = async () => {
    if (!texto.trim()) return;
    setEnviando(true);
    setError('');
    try {
      const { data } = await cuponesService.validar(texto.trim(), tipo, subtotal);
      onCambio(data);
      setTexto('');
    } catch (e) {
      setError(e?.response?.data?.detail || 'No se pudo revisar el cupón. Intenta de nuevo.');
    } finally {
      setEnviando(false);
    }
  };

  if (cupon) {
    return (
      <div className={cx('flex items-center justify-between gap-3 rounded-2xl border-[1.5px] border-solid border-emerald-200 bg-emerald-50 px-3.5 py-3 dark:border-emerald-500/30 dark:bg-emerald-500/10', className)}>
        <div className="min-w-0">
          <b className="flex items-center gap-1.5 text-[15px] text-emerald-700 dark:text-emerald-300"><Icon name="check" size={16} />{cupon.tipo === 'aventon' ? `Cupón ${cupon.codigo}` : 'Domicilio gratis'}</b>
          <span className="text-[12.5px] text-slate-600 dark:text-slate-300">
            {cupon.tipo === 'aventon' ? <>ZIPPYGO paga hasta <b>{plata(cupon.tope)}</b> de tu viaje</> : `Cupón ${cupon.codigo} · lo paga ZIPPYGO`}
          </span>
        </div>
        <button type="button" onClick={() => onCambio(null)} className="shrink-0 cursor-pointer border-0 bg-transparent p-1 font-[inherit] text-[13px] font-extrabold text-red-600">Quitar</button>
      </div>
    );
  }

  return (
    <div className={className}>
      <span className="mb-1.5 block text-[13.5px] font-bold text-slate-700 dark:text-slate-200">¿Tienes un cupón?</span>
      <div className="flex gap-2">
        <input
          value={texto}
          onChange={e => { setTexto(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '')); setError(''); }}
          onKeyDown={e => { if (e.key === 'Enter') usar(); }}
          placeholder="Escribe el código"
          maxLength={20}
          disabled={!!bloqueo}
          aria-label="Código del cupón"
          className={cx('box-border min-w-0 flex-1 rounded-xl border-[1.5px] border-solid bg-white px-3 py-2.5 font-[inherit] text-[14.5px] font-extrabold tracking-[1px] text-slate-800 outline-none focus:border-zippy disabled:opacity-60 dark:bg-noche-alt dark:text-slate-100',
            error ? 'border-red-300' : 'border-slate-200 dark:border-noche-borde')}
        />
        <button type="button" onClick={usar} disabled={enviando || !texto.trim() || !!bloqueo}
          className="shrink-0 cursor-pointer rounded-xl border-0 bg-zippy px-4 font-[inherit] text-[14px] font-extrabold text-white disabled:opacity-50">
          {enviando ? '…' : 'Usar'}
        </button>
      </div>
      {(error || bloqueo) && <p className="m-0 mt-1.5 text-[12.5px] font-bold text-red-600">{error || bloqueo}</p>}
    </div>
  );
};

export default CuponCaja;
