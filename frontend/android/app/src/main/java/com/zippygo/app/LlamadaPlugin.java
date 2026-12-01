package com.zippygo.app;

import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/**
 * Puente para la web (dic 2026): cuando la persona contesta la pantalla de
 * llamada (LlamadaEntrante.js), la web le pide a Android que calle el timbre
 * del aviso. En las versiones viejas de la app este plugin no existe y la web
 * simplemente no lo llama.
 */
@CapacitorPlugin(name = "ZippyLlamada")
public class LlamadaPlugin extends Plugin {

    @PluginMethod
    public void callar(PluginCall call) {
        Llamada.callar(getContext(), call.getString("id"));
        call.resolve();
    }
}
