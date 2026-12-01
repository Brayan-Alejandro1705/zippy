package com.zippygo.app;

import androidx.annotation.NonNull;
import com.google.firebase.messaging.RemoteMessage;
import io.capawesome.capacitorjs.plugins.firebase.messaging.MessagingService;
import java.util.Map;

/**
 * Recibe los avisos de Firebase (dic 2026).
 *
 * Reemplaza al servicio del plugin (ver AndroidManifest.xml) pero hereda de
 * el, asi que todo lo demas sigue igual: token nuevo, avisos normales y
 * avisos con la app abierta llegan a la web como siempre.
 *
 * Lo unico nuevo: el aviso tipo llamada (pedido nuevo, pedido para llevar,
 * mandado o aventon) llega "solo datos" (llamada=1, sin notification). Si la
 * app NO esta en pantalla, lo dibuja Llamada.java con el timbre que se repite
 * y los botones. Si esta en pantalla, se le pasa a la web, que muestra la
 * pantalla grande con timbre (LlamadaEntrante.js).
 */
public class LlamadaService extends MessagingService {

    @Override
    public void onMessageReceived(@NonNull RemoteMessage remoteMessage) {
        Map<String, String> datos = remoteMessage.getData();
        boolean esLlamada = remoteMessage.getNotification() == null
            && datos != null
            && "1".equals(datos.get("llamada"));
        if (esLlamada && !MainActivity.enPantalla) {
            try {
                Llamada.mostrar(this, datos);
                return;
            } catch (Exception e) {
                android.util.Log.e("ZippyLlamada", "No se pudo mostrar el aviso tipo llamada", e);
            }
        }
        super.onMessageReceived(remoteMessage);
    }
}
