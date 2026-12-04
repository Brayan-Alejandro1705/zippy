import React, { useState, useEffect, useCallback } from 'react';
import Layout from '../components/Layout';
import Icon from '../components/Icons';
import CampoPesos from '../components/CampoPesos';
import { cuponesService } from '../config/api';
import { useToast } from '../context/ToastContext';
import { compartir } from '../utils/compartir';
import { cx } from '../ui/tw';

// ============================================================================
// CuponesPage — Súper admin: cupones de domicilio gratis y aventón gratis
// (dic 2026). Crear cupones, apagarlos, ver cuántos se han usado y lo que
// ZIPPYGO le debe a cada repartidor o conductor. Ver backend/cupones.py.
// ============================================================================

const campo = 'box-border w-full rounded-[10px] border-[1.5px] border-solid border-slate-200 bg-white px-3 py-2.5 font-[inherit] text-[14px] text-slate-800 outline-none focus:border-zippy dark:border-noche-borde dark:bg-noche-alt dark:text-slate-100';
const etiqueta = 'm-0 mb-1.5 mt-3.5 block text-[12px] font-extrabold text-slate-500 dark:text-slate-400';
const tarjeta = 'rounded-2xl bg-white p-4 shadow-[0_2px_10px_rgba(0,0,0,0.06)] dark:bg-noche-card';
const plata = n => `$${Math.round(Number(n || 0)).toLocaleString('es-CO')}`;
const MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
const fechaCorta = (iso) => {
  if (!iso) return '';
  const [a, m, d] = iso.split('-').map(Number);
  return `${d} ${MESES[m - 1]}${a !== new Date().getFullYear() ? ` ${a}` : ''}`;
};
const textoCompartir = (c) => {
  const vence = c.vence ? ` Válido hasta el ${fechaCorta(c.vence)}.` : '';
  return c.tipo === 'aventon'
    ? `¡Aventón gratis en ZIPPYGO! Pide tu aventón en la app y escribe el cupón ${c.codigo}: ZIPPYGO te paga hasta ${plata(c.tope)} del viaje.${vence}`
    : `¡Domicilio gratis en ZIPPYGO! Pide en tu negocio favorito de Garzón y escribe el cupón ${c.codigo} antes de confirmar tu pedido.${vence}`;
};

const Interruptor = ({ activo, onClick, disabled }) => (
  <button type="button" role="switch" aria-checked={activo} onClick={onClick} disabled={disabled}
    className={cx('relative h-[26px] w-[46px] shrink-0 cursor-pointer rounded-full border-0 transition-colors disabled:opacity-50', activo ? 'bg-emerald-500' : 'bg-slate-300 dark:bg-slate-600')}>
    <span className={cx('absolute top-[3px] h-5 w-5 rounded-full bg-white transition-all', activo ? 'right-[3px]' : 'left-[3px]')} />
  </button>
);

const VACIO = { codigo: '', tipo: 'domicilio', tope: '', cantidad: '', vence: '', minimo: '', uno_por_persona: true, solo_primer_pedido: false };

const CrearCupon = ({ onCerrar, onCreado }) => {
  const { addToast } = useToast();
  const [f, setF] = useState(VACIO);
  const [enviando, setEnviando] = useState(false);
  const poner = (k, v) => setF(x => ({ ...x, [k]: v }));

  const inventar = async () => {
    try {
      const { data } = await cuponesService.codigoNuevo(f.tipo);
      poner('codigo', data.codigo);
    } catch { addToast('No se pudo inventar un código', 'error'); }
  };

  const crear = async () => {
    setEnviando(true);
    try {
      const { data } = await cuponesService.crear({
        codigo: f.codigo,
        tipo: f.tipo,
        tope: f.tipo === 'aventon' ? Number(f.tope || 0) : null,
        cantidad: f.cantidad ? Number(f.cantidad) : null,
        vence: f.vence || null,
        minimo: f.tipo === 'domicilio' && f.minimo ? Number(f.minimo) : null,
        uno_por_persona: f.uno_por_persona,
        solo_primer_pedido: f.solo_primer_pedido,
      });
      onCreado(data);
    } catch (e) {
      addToast(e?.response?.data?.detail || 'No se pudo crear el cupón', 'error');
    } finally {
      setEnviando(false);
    }
  };

  const hoy = new Date(Date.now() - 5 * 3600e3).toISOString().slice(0, 10);
  const listo = f.codigo.replace(/[^A-Za-z0-9]/g, '').length >= 3 && (f.tipo !== 'aventon' || Number(f.tope) >= 1000);

  return (
    <div className="fixed inset-0 z-[1200] flex items-end justify-center bg-black/50 sm:items-center" onClick={onCerrar} role="dialog" aria-modal="true" aria-label="Crear cupón">
      <div className="max-h-[92vh] w-full max-w-[460px] overflow-y-auto rounded-t-3xl bg-white p-5 pb-[max(env(safe-area-inset-bottom),20px)] dark:bg-noche-card sm:rounded-3xl" onClick={e => e.stopPropagation()}>
        <b className="block text-[19px] text-slate-800 dark:text-slate-100">Crear cupón</b>

        <label className={etiqueta} htmlFor="cup-codigo">Código que escribe el cliente</label>
        <div className="flex gap-2">
          <input id="cup-codigo" className={cx(campo, 'font-extrabold uppercase tracking-[1.5px]')} value={f.codigo} maxLength={20}
            onChange={e => poner('codigo', e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, ''))} placeholder="Ej: NAVIDAD" />
          <button type="button" onClick={inventar} className="shrink-0 cursor-pointer rounded-[10px] border-[1.5px] border-solid border-orange-200 bg-orange-50 px-3 font-[inherit] text-[13px] font-extrabold text-orange-700 dark:border-zippy/30 dark:bg-zippy/10 dark:text-orange-300">Inventar uno</button>
        </div>

        <span className={etiqueta}>¿Qué regala?</span>
        <div className="grid grid-cols-2 gap-2">
          {[['domicilio', 'Domicilio gratis', 'paquete'], ['aventon', 'Aventón gratis', 'moto']].map(([k, t, ic]) => (
            <button key={k} type="button" onClick={() => poner('tipo', k)}
              className={cx('flex cursor-pointer items-center justify-center gap-1.5 rounded-xl border-[1.5px] border-solid p-3 font-[inherit] text-[13.5px] font-extrabold',
                f.tipo === k ? 'border-zippy bg-orange-50 text-orange-700 dark:bg-zippy/15 dark:text-orange-300' : 'border-slate-200 bg-white text-slate-600 dark:border-noche-borde dark:bg-noche-alt dark:text-slate-300')}>
              <Icon name={ic} size={17} />{t}
            </button>
          ))}
        </div>

        {f.tipo === 'aventon' && (
          <div className="mt-3 rounded-xl bg-orange-50 p-3 dark:bg-zippy/10">
            <label className="m-0 mb-1.5 block text-[12px] font-extrabold text-slate-600 dark:text-slate-300" htmlFor="cup-tope">ZIPPYGO paga hasta</label>
            <CampoPesos id="cup-tope" name="tope" value={f.tope} onChange={e => poner('tope', e.target.value)} placeholder="5.000" className={campo} />
            <p className="m-0 mt-1.5 text-[12px] text-slate-500">Si el conductor cobra más, el pasajero paga la diferencia.</p>
          </div>
        )}

        <label className={etiqueta} htmlFor="cup-cantidad">¿Cuántos cupones hay? <span className="font-semibold text-slate-400">(vacío = sin límite)</span></label>
        <input id="cup-cantidad" className={campo} inputMode="numeric" value={f.cantidad} onChange={e => poner('cantidad', e.target.value.replace(/\D/g, '').slice(0, 6))} placeholder="Ej: 100" />

        <label className={etiqueta} htmlFor="cup-vence">Vence el <span className="font-semibold text-slate-400">(opcional)</span></label>
        <input id="cup-vence" type="date" min={hoy} className={campo} value={f.vence} onChange={e => poner('vence', e.target.value)} />

        {f.tipo === 'domicilio' && (
          <>
            <label className={etiqueta} htmlFor="cup-minimo">Pedido mínimo <span className="font-semibold text-slate-400">(opcional)</span></label>
            <CampoPesos id="cup-minimo" name="minimo" value={f.minimo} onChange={e => poner('minimo', e.target.value)} placeholder="Ej: 15.000" className={campo} />
          </>
        )}

        <div className="mt-3.5">
          {[['uno_por_persona', 'Uno por persona'], ['solo_primer_pedido', 'Solo para el primer pedido']].map(([k, t]) => (
            <div key={k} className="flex items-center justify-between border-0 border-t border-solid border-slate-100 py-2.5 text-[14px] font-bold text-slate-700 dark:border-noche-borde dark:text-slate-200">
              <span>{t}</span><Interruptor activo={f[k]} onClick={() => poner(k, !f[k])} />
            </div>
          ))}
        </div>

        <div className="mt-4 flex gap-2">
          <button type="button" onClick={onCerrar} className="flex-1 cursor-pointer rounded-xl border-0 bg-slate-100 p-3 font-[inherit] text-[14.5px] font-extrabold text-slate-700 dark:bg-noche-alt dark:text-slate-200">Cancelar</button>
          <button type="button" disabled={!listo || enviando} onClick={crear} className="flex-[2] cursor-pointer rounded-xl border-0 bg-zippy p-3 font-[inherit] text-[14.5px] font-extrabold text-white disabled:opacity-50">
            {enviando ? 'Creando…' : 'Crear cupón'}
          </button>
        </div>
      </div>
    </div>
  );
};

const CuponCreado = ({ cupon, onCerrar }) => {
  const { addToast } = useToast();
  const copiar = async () => {
    try { await navigator.clipboard.writeText(cupon.codigo); addToast('Código copiado', 'success'); } catch { addToast(`Código: ${cupon.codigo}`, 'info'); }
  };
  return (
    <div className="fixed inset-0 z-[1200] flex items-end justify-center bg-black/50 sm:items-center" onClick={onCerrar} role="dialog" aria-modal="true" aria-label="Cupón creado">
      <div className="w-full max-w-[440px] rounded-t-3xl bg-white p-5 pb-[max(env(safe-area-inset-bottom),20px)] text-center dark:bg-noche-card sm:rounded-3xl" onClick={e => e.stopPropagation()}>
        <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-emerald-100 text-emerald-600 dark:bg-emerald-500/15"><Icon name="check" size={30} /></span>
        <b className="mt-3 block text-[19px] text-slate-800 dark:text-slate-100">Cupón creado</b>
        <div className="mx-auto mt-3.5 rounded-2xl border-2 border-dashed border-zippy bg-orange-50 p-3 text-[26px] font-black tracking-[3px] text-orange-700 dark:bg-zippy/10 dark:text-orange-300">{cupon.codigo}</div>
        <p className="m-0 mt-2 text-[13px] text-slate-500">{cupon.texto}{cupon.cantidad ? ` · ${cupon.cantidad} cupones` : ''}{cupon.vence ? ` · vence ${fechaCorta(cupon.vence)}` : ''}</p>
        <div className="mt-4 rounded-2xl bg-slate-50 p-3.5 text-left text-[13.5px] leading-snug text-slate-700 dark:bg-noche-alt dark:text-slate-200">{textoCompartir(cupon)}</div>
        <button type="button" onClick={() => compartir({ titulo: 'Cupón ZIPPYGO', texto: textoCompartir(cupon) })}
          className="mt-3 flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl border-0 bg-emerald-600 p-3 font-[inherit] text-[15px] font-extrabold text-white">
          <Icon name="whatsapp" size={18} />Compartir
        </button>
        <button type="button" onClick={copiar} className="mt-2 w-full cursor-pointer rounded-xl border-[1.5px] border-solid border-slate-200 bg-white p-3 font-[inherit] text-[14.5px] font-extrabold text-slate-800 dark:border-noche-borde dark:bg-noche-card dark:text-slate-100">Copiar el código</button>
        <button type="button" onClick={onCerrar} className="mt-1 w-full cursor-pointer border-0 bg-transparent p-2.5 font-[inherit] text-[13.5px] font-bold text-slate-500">Listo</button>
      </div>
    </div>
  );
};

const CuponesPage = () => {
  const { addToast } = useToast();
  const [tab, setTab] = useState('cupones');
  const [lista, setLista] = useState(null);
  const [deudas, setDeudas] = useState(null);
  const [creando, setCreando] = useState(false);
  const [creado, setCreado] = useState(null);
  const [ocupado, setOcupado] = useState(null);

  const cargar = useCallback(() => {
    cuponesService.lista().then(({ data }) => setLista(data || [])).catch(() => { addToast('No se pudieron cargar los cupones', 'error'); setLista(l => l || []); });
    cuponesService.deudas().then(({ data }) => setDeudas(data)).catch(() => {});
  }, [addToast]);
  useEffect(() => { cargar(); }, [cargar]);

  const cambiar = async (c) => {
    setOcupado(c.id);
    try {
      const { data } = await cuponesService.cambiar(c.id, !c.activo);
      setLista(l => l.map(x => (x.id === c.id ? data : x)));
    } catch (e) {
      addToast(e?.response?.data?.detail || 'No se pudo cambiar', 'error');
    } finally { setOcupado(null); }
  };

  const pagar = async (p) => {
    if (!window.confirm(`¿Ya le pagaste ${plata(p.total)} a ${p.nombre}?`)) return;
    setOcupado(p.usuario_id);
    try {
      await cuponesService.pagar(p.usuario_id);
      addToast(`Listo: ${p.nombre} quedó al día`, 'success');
      cargar();
    } catch (e) {
      addToast(e?.response?.data?.detail || 'No se pudo marcar', 'error');
    } finally { setOcupado(null); }
  };

  const estadoCupon = (c) => {
    if (c.agotado) return ['Agotado', 'text-red-600'];
    if (c.vencido) return ['Vencido', 'text-red-600'];
    if (!c.activo) return ['Apagado', 'text-slate-400'];
    return [c.vence ? `Vence ${fechaCorta(c.vence)}` : 'Sin vencimiento', 'text-slate-500'];
  };

  return (
    <Layout>
      <div className="mx-auto max-w-[680px]">
        <h1 className="m-0 text-[22px] font-bold text-slate-800 dark:text-slate-100">Cupones</h1>
        <p className="m-0 mt-1 text-[13px] text-slate-500 dark:text-slate-400">Domicilios y aventones gratis. Los paga ZIPPYGO: el negocio, el repartidor y el conductor reciben lo mismo.</p>

        <div className="mt-4 flex gap-2">
          {[['cupones', 'Cupones'], ['pagos', 'Pagos por cupones']].map(([k, t]) => (
            <button key={k} type="button" onClick={() => setTab(k)}
              className={cx('cursor-pointer rounded-full border-[1.5px] border-solid px-4 py-2 font-[inherit] text-[13.5px] font-extrabold',
                tab === k ? 'border-zippy bg-zippy text-white' : 'border-slate-200 bg-white text-slate-600 dark:border-noche-borde dark:bg-noche-card dark:text-slate-300')}>
              {t}{k === 'pagos' && deudas?.total > 0 ? ` · ${plata(deudas.total)}` : ''}
            </button>
          ))}
        </div>

        {tab === 'cupones' ? (
          <div className="mt-4">
            <button type="button" onClick={() => setCreando(true)} className="mb-4 flex w-full cursor-pointer items-center justify-center gap-2 rounded-2xl border-0 bg-zippy p-3.5 font-[inherit] text-[15px] font-extrabold text-white">
              + Crear cupón
            </button>
            {lista === null ? <p className="text-center text-sm text-slate-500">Cargando…</p>
              : lista.length === 0 ? (
                <div className={cx(tarjeta, 'text-center text-[14px] text-slate-500')}>Todavía no hay cupones. Crea el primero y compártelo por WhatsApp.</div>
              ) : lista.map(c => {
                const [estado, colorEstado] = estadoCupon(c);
                const pct = c.cantidad ? Math.min(100, Math.round((c.usados / c.cantidad) * 100)) : 0;
                return (
                  <div key={c.id} className={cx(tarjeta, 'mb-3')}>
                    <div className="flex items-center justify-between gap-3">
                      <div className="min-w-0">
                        <b className="block text-[17px] tracking-[1px] text-slate-800 dark:text-slate-100">{c.codigo}</b>
                        <span className="text-[13px] text-slate-500">
                          {c.texto}{c.uno_por_persona ? ' · 1 por persona' : ''}{c.solo_primer_pedido ? ' · solo primer pedido' : ''}{c.minimo ? ` · mínimo ${plata(c.minimo)}` : ''}
                        </span>
                      </div>
                      <Interruptor activo={c.activo} disabled={ocupado === c.id} onClick={() => cambiar(c)} />
                    </div>
                    <div className="mt-2.5 flex justify-between text-[13px]">
                      <span className="text-slate-500">{c.cantidad ? `Usados ${c.usados} de ${c.cantidad}` : `Usados ${c.usados}`}</span>
                      <span className={cx('font-bold', colorEstado)}>{estado}</span>
                    </div>
                    {c.cantidad ? <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-slate-100 dark:bg-noche-alt"><span className="block h-full rounded-full bg-zippy" style={{ width: `${pct}%` }} /></div> : null}
                    <button type="button" onClick={() => compartir({ titulo: 'Cupón ZIPPYGO', texto: textoCompartir(c) })}
                      className="mt-3 cursor-pointer border-0 bg-transparent p-0 font-[inherit] text-[13px] font-extrabold text-zippy">
                      <Icon name="enviar" size={14} style={{ verticalAlign: '-2px', marginRight: 4 }} />Compartir
                    </button>
                  </div>
                );
              })}
          </div>
        ) : (
          <div className="mt-4">
            <div className={cx(tarjeta, 'mb-3 bg-orange-50 dark:bg-zippy/10')}>
              <span className="text-[12px] font-extrabold uppercase text-slate-500">ZIPPYGO debe en total</span>
              <b className="block text-[30px] font-black text-zippy">{plata(deudas?.total)}</b>
              <span className="text-[13px] text-slate-500">Por domicilios y aventones gratis ya entregados{deudas?.pagado ? ` · ya se han pagado ${plata(deudas.pagado)}` : ''}</span>
            </div>
            {!deudas?.personas?.length ? (
              <div className={cx(tarjeta, 'text-center text-[14px] text-slate-500')}>No le deben nada a nadie. Aquí sale cada repartidor o conductor cuando entregue un pedido o termine un aventón con cupón.</div>
            ) : deudas.personas.map(p => (
              <div key={p.usuario_id} className={cx(tarjeta, 'mb-3')}>
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <b className="block text-[15px] text-slate-800 dark:text-slate-100">{p.nombre}</b>
                    <span className="text-[13px] text-slate-500">{p.rol} · {p.detalle}</span>
                  </div>
                  <b className="text-[17px] text-slate-800 dark:text-slate-100">{plata(p.total)}</b>
                </div>
                <button type="button" disabled={ocupado === p.usuario_id} onClick={() => pagar(p)}
                  className="mt-3 w-full cursor-pointer rounded-xl border-0 bg-slate-800 p-2.5 font-[inherit] text-[14px] font-extrabold text-white disabled:opacity-50 dark:bg-slate-700">
                  Marcar como pagado
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {creando && <CrearCupon onCerrar={() => setCreando(false)} onCreado={(c) => { setCreando(false); setCreado(c); cargar(); }} />}
      {creado && <CuponCreado cupon={creado} onCerrar={() => setCreado(null)} />}
    </Layout>
  );
};

export default CuponesPage;
