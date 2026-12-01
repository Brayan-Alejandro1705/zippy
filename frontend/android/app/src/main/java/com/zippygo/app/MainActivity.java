package com.zippygo.app;

import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.view.WindowManager;
import android.webkit.WebView;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {

    /**
     * La app esta en pantalla. LlamadaService lo usa para decidir quien
     * muestra el aviso tipo llamada: con la app abierta lo muestra la web.
     */
    public static volatile boolean enPantalla = false;

    /** Se abrio por un aviso tipo llamada con el celular bloqueado. */
    private boolean sobreBloqueo = false;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        // Los plugins propios de la app se registran antes de crear el puente
        registerPlugin(LlamadaPlugin.class);
        super.onCreate(savedInstanceState);
        if (this.bridge != null && this.bridge.getWebView() != null) {
            WebView webView = this.bridge.getWebView();

            // Ignora el tamaño de letra que el usuario tenga configurado en
            // accesibilidad de Android, para que la app siempre se vea igual
            // sin importar el ajuste del teléfono.
            webView.getSettings().setTextZoom(100);

            // Obliga al WebView a usar el ancho real de la pantalla (el que
            // dice la etiqueta <meta name="viewport">) en vez de asumir un
            // ancho de escritorio, que es lo que causaba que la mitad de la
            // pantalla se viera en blanco en algunos teléfonos.
            webView.getSettings().setUseWideViewPort(true);
            webView.getSettings().setLoadWithOverviewMode(true);
        }
        atenderLlamada(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        atenderLlamada(intent);
    }

    @Override
    public void onResume() {
        super.onResume();
        enPantalla = true;
    }

    @Override
    public void onPause() {
        enPantalla = false;
        super.onPause();
    }

    @Override
    public void onStop() {
        super.onStop();
        // Al salir de la app vuelve a pedir desbloquear el celular como siempre
        if (sobreBloqueo) {
            sobreBloqueo = false;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
                setShowWhenLocked(false);
                setTurnScreenOn(false);
            } else {
                getWindow().clearFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED
                    | WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON);
            }
        }
    }

    /**
     * La app se abrio desde un aviso tipo llamada: se muestra encima de la
     * pantalla de bloqueo. Si la persona lo toco (o toco "Aceptar"), el timbre
     * se calla aqui; si lo abrio el celular solo (pantalla completa), sigue
     * sonando hasta que conteste en la web, que lo calla con LlamadaPlugin.
     */
    private void atenderLlamada(Intent intent) {
        if (intent == null) return;
        String id = intent.getStringExtra(Llamada.EXTRA_NOTIF);
        if (id == null) return;
        if (!"1".equals(intent.getStringExtra(Llamada.EXTRA_PANTALLA_COMPLETA))) {
            Llamada.callar(this, id);
        }
        sobreBloqueo = true;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
            setShowWhenLocked(true);
            setTurnScreenOn(true);
        } else {
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED
                | WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON);
        }
    }
}
