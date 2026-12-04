# ============================================================================
# llamadas.py - Datos de la pantalla tipo llamada (dic 2026)
#
# Cuando llega un pedido nuevo al negocio, un pedido listo para recoger o un
# mandado al repartidor, o un aventón al conductor, el aviso suena con el
# timbre de ZIPPYGO y abre una pantalla grande con lo importante y dos botones
# (ver frontend/src/components/LlamadaEntrante.js y, en Android, el aviso
# nativo de LlamadaService.java).
#
# Todo viaja dentro del mismo push (campos "ll_*"), para que la pantalla salga
# al instante aunque no haya internet bueno. Firebase solo admite textos y
# unos 4 KB por aviso, asi que las listas se recortan.
#
# Los recordatorios que se repiten cada 75 s NO usan esto: sonarian como
# llamada una y otra vez.
# ============================================================================

import json

MAX_FILAS = 5


def _plata(valor) -> str:
    try:
        return "$" + f"{float(valor or 0):,.0f}".replace(",", ".")
    except (TypeError, ValueError):
        return "$0"


def _corto(texto, n=60) -> str:
    texto = " ".join(str(texto or "").split())
    return texto if len(texto) <= n else texto[: n - 1] + "…"


def _armar(icono, titulo, subtitulo, filas, total_label, total, boton, cuerpo_corto):
    filas = [[_corto(a, 40), _corto(b, 40)] for a, b in filas if a][:MAX_FILAS]
    return {
        "llamada": "1",
        "ll_icono": icono,            # bolsa | moto | persona
        "ll_titulo": _corto(titulo, 40),
        "ll_sub": _corto(subtitulo, 70),
        "ll_filas": json.dumps(filas, ensure_ascii=False),
        "ll_total_label": _corto(total_label, 30),
        "ll_total": _corto(total, 30),
        "ll_boton": boton,
        # Texto de una linea para el aviso de la barra de notificaciones
        "ll_resumen": _corto(cuerpo_corto, 110),
    }


def _nombre_cliente(orden) -> str:
    c = getattr(orden, "cliente", None)
    if not c:
        return "Cliente"
    ap = (c.apellido or "").strip()
    return f"{(c.nombre or '').split(' ')[0]} {ap[:1] + '.' if ap else ''}".strip() or "Cliente"


def _metodo(orden) -> str:
    m = str(getattr(orden.metodo_pago, "value", orden.metodo_pago) or "").lower()
    return {"efectivo": "Efectivo", "transferencia": "Transferencia", "tarjeta": "Tarjeta"}.get(m, m.capitalize() or "—")


def orden_para_negocio(orden) -> dict:
    """Pedido nuevo que le llega al negocio."""
    try:
        filas = []
        items = list(getattr(orden, "items", None) or [])
        for it in items[: MAX_FILAS - 1]:
            nombre = getattr(getattr(it, "producto", None), "nombre", None) or "Producto"
            filas.append([f"{it.cantidad} × {nombre}", _plata(it.subtotal)])
        if len(items) > MAX_FILAS - 1:
            filas[-1] = [f"y {len(items) - (MAX_FILAS - 2)} productos más", ""]
        filas.append(["Paga en", _metodo(orden)])
        cliente = _nombre_cliente(orden)
        n = sum(int(it.cantidad or 0) for it in items) or len(items)
        return _armar(
            "bolsa", "¡Nuevo pedido!",
            f"{cliente} · {orden.direccion_entrega or ''}",
            filas, "Para tu negocio", _plata(orden.subtotal), "Aceptar",
            f"{cliente} pidió {n} producto{'s' if n != 1 else ''}. Toca para aceptarlo.",
        )
    except Exception as e:  # el aviso nunca debe tumbar el pedido
        print(f"[llamadas] orden_para_negocio: {e}")
        return None


def orden_para_repartidor(orden) -> dict:
    """Pedido listo para recoger que se les ofrece a los repartidores."""
    try:
        negocio = getattr(orden, "negocio", None)
        nombre = negocio.nombre_negocio if negocio else "la tienda"
        filas = [
            ["Recoges en", (negocio.direccion if negocio else "") or nombre],
            ["Llevas a", orden.direccion_entrega or "—"],
        ]
        if orden.distancia_km:
            filas.append(["Distancia", f"{float(orden.distancia_km):.1f} km"])
        filas.append(["Cobra al cliente", _plata(orden.total) if _metodo(orden) == "Efectivo" else "Ya pagó"])
        return _armar(
            "moto", "Pedido listo para recoger", nombre,
            filas, "Domicilio", _plata(orden.costo_domicilio), "Tomar",
            f"Listo en {nombre}. Domicilio {_plata(orden.costo_domicilio)}.",
        )
    except Exception as e:
        print(f"[llamadas] orden_para_repartidor: {e}")
        return None


def mandado_para_repartidor(pedido) -> dict:
    """Mandado nuevo (pedido especial) que se les ofrece a los repartidores."""
    try:
        items = pedido.items or []
        primero = ""
        if items:
            x = items[0]
            if isinstance(x, dict):
                cant = x.get("cantidad") or 1
                primero = f"{cant} {x.get('descripcion') or ''}".strip() if str(cant) != "1" else (x.get("descripcion") or "")
            else:
                primero = str(x)
        que = primero + (f" y {len(items) - 1} más" if len(items) > 1 else "")
        filas = [
            ["Qué", que or "Ver detalle"],
            ["De dónde", pedido.origen or "Donde consigas"],
            ["Llevas a", pedido.barrio or pedido.direccion or "—"],
        ]
        return _armar(
            "moto", "Mandado nuevo", "Un cliente necesita que le traigas algo",
            filas, "Domicilio", _plata(pedido.costo_servicio) if pedido.costo_servicio else "Por acordar", "Tomar",
            f"Mandado para {pedido.barrio or pedido.direccion}. Toca para tomarlo.",
        )
    except Exception as e:
        print(f"[llamadas] mandado_para_repartidor: {e}")
        return None


def viaje_para_conductor(viaje, nombre_pasajero: str = None) -> dict:
    """Aventón nuevo que se les ofrece a los conductores (y repartidores)."""
    try:
        filas = [
            ["Recoger", viaje.origen or "—"],
            ["Llevar a", viaje.destino or "—"],
        ]
        if viaje.distancia_km:
            filas.append(["Viaje", f"{float(viaje.distancia_km):.1f} km"])
        if getattr(viaje, "cupon_tope", None):
            filas.append(["Cupón", f"ZIPPYGO paga hasta {_plata(viaje.cupon_tope)}"])
        return _armar(
            "persona", "Alguien pide un aventón", nombre_pasajero or "Pasajero",
            filas, "", "Tú pones el precio", "Ver y aceptar",
            f"De {_corto(viaje.origen, 40)} a {_corto(viaje.destino, 40)}.",
        )
    except Exception as e:
        print(f"[llamadas] viaje_para_conductor: {e}")
        return None
