package com.zippygo.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.media.AudioAttributes;
import android.media.AudioManager;
import android.net.Uri;
import android.os.Build;
import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import java.util.Map;

/**
 * Aviso tipo llamada de Android (dic 2026).
 *
 * - Canal propio "Pedidos (timbre)" con el timbre de ZIPPYGO (res/raw/timbre.ogg).
 * - El timbre se repite hasta que lo toquen (FLAG_INSISTENT) y el aviso se
 *   quita solo a los 45 segundos.
 * - Botones "Ver despues"/"Ahora no" y "Aceptar"/"Tomar"/"Ver y aceptar".
 * - Con el celular bloqueado: en Android 13 o anterior abre de una la
 *   pantalla de llamada (full screen intent). En Android 14 o mas nuevo,
 *   Google solo deja eso a las apps de llamadas y alarmas: ahi sale el aviso
 *   grande con los botones, que es lo mas cercano permitido.
 *
 * Todo lo que muestra viene en el aviso (campos ll_* de backend/llamadas.py).
 */
public final class Llamada {

    static final String CANAL = "zippy_llamada_v1";
    /** Id del aviso para el boton de callarlo (entero). */
    static final String EXTRA_ID = "zippy_notif_id";
    /** Id del aviso que viaja a la web (texto: el plugin pasa los extras como datos). */
    static final String EXTRA_NOTIF = "zippy_notif";
    static final String EXTRA_PANTALLA_COMPLETA = "pantalla_completa";
    static final int SEGUNDOS = 45;
    private static final long[] VIBRACION = {0, 700, 500, 700, 500, 700};

    private Llamada() {}

    private static String val(Map<String, String> datos, String clave, String defecto) {
        String v = datos.get(clave);
        return (v == null || v.trim().isEmpty()) ? defecto : v;
    }

    private static Uri sonido(Context ctx) {
        return Uri.parse("android.resource://" + ctx.getPackageName() + "/" + R.raw.timbre);
    }

    private static void crearCanal(Context ctx) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return;
        NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null || nm.getNotificationChannel(CANAL) != null) return;
        NotificationChannel canal = new NotificationChannel(CANAL, "Pedidos (timbre)", NotificationManager.IMPORTANCE_HIGH);
        canal.setDescription("Pedidos nuevos, pedidos para llevar, mandados y aventones. Suenan como una llamada.");
        AudioAttributes audio = new AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE)
            .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
            .build();
        canal.setSound(sonido(ctx), audio);
        canal.enableVibration(true);
        canal.setVibrationPattern(VIBRACION);
        canal.enableLights(true);
        canal.setLightColor(0xFFFF7A00);
        canal.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        nm.createNotificationChannel(canal);
    }

    /** Abre la app en la pantalla de llamada (la dibuja la web: LlamadaEntrante.js). */
    private static PendingIntent pantalla(Context ctx, Map<String, String> datos, int id, String accion,
                                          boolean pantallaCompleta, int codigo) {
        Intent intent = new Intent(ctx, MainActivity.class);
        intent.setAction("com.zippygo.app.LLAMADA_" + codigo);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        for (Map.Entry<String, String> e : datos.entrySet()) {
            intent.putExtra(e.getKey(), e.getValue());
        }
        // Con esta clave el plugin de Firebase le avisa a la web el toque
        // (notificationActionPerformed), igual que con un aviso normal.
        intent.putExtra("google.message_id", "zippy-llamada-" + codigo);
        intent.putExtra(EXTRA_NOTIF, String.valueOf(id));
        if (accion != null) intent.putExtra("accion", accion);
        if (pantallaCompleta) intent.putExtra(EXTRA_PANTALLA_COMPLETA, "1");
        return PendingIntent.getActivity(ctx, codigo, intent,
            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    static void mostrar(Context ctx, Map<String, String> datos) {
        crearCanal(ctx);

        int id = 7000 + (int) (System.currentTimeMillis() % 100000);
        String tipo = val(datos, "tipo", "");
        String titulo = val(datos, "ll_titulo", val(datos, "ll_aviso_titulo", "ZIPPYGO"));
        String resumen = val(datos, "ll_resumen", val(datos, "ll_aviso_cuerpo", ""));
        String sub = val(datos, "ll_sub", "");
        String total = val(datos, "ll_total", "");
        String boton = val(datos, "ll_boton", "Aceptar");
        String rechazo = "pedido_nuevo".equals(tipo) ? "Ver después" : "Ahora no";
        // "¡Nuevo pedido! · $18.500" (el aventon no lleva precio: lo pone el conductor)
        String tituloAviso = (total.isEmpty() || !total.startsWith("$")) ? titulo : titulo + " · " + total;
        String detalle = sub.isEmpty() ? resumen : sub + "\n" + resumen;

        int base = (id % 100000) * 4;
        PendingIntent abrir = pantalla(ctx, datos, id, null, false, base);
        PendingIntent completa = pantalla(ctx, datos, id, null, true, base + 1);
        PendingIntent aceptar = pantalla(ctx, datos, id, "aceptar", false, base + 2);
        Intent callar = new Intent(ctx, LlamadaReceiver.class);
        callar.setAction("com.zippygo.app.CALLAR_" + id);
        callar.putExtra(EXTRA_ID, id);
        PendingIntent ignorar = PendingIntent.getBroadcast(ctx, base + 3, callar,
            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

        NotificationCompat.Builder b = new NotificationCompat.Builder(ctx, CANAL)
            .setSmallIcon(R.drawable.ic_stat_zippy)
            .setColor(0xFFFF7A00)
            .setContentTitle(tituloAviso)
            .setContentText(resumen)
            .setStyle(new NotificationCompat.BigTextStyle().bigText(detalle))
            .setPriority(NotificationCompat.PRIORITY_MAX)
            .setCategory(NotificationCompat.CATEGORY_CALL)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setAutoCancel(true)
            .setOngoing(true)
            .setTimeoutAfter(SEGUNDOS * 1000L)
            .setContentIntent(abrir)
            .setFullScreenIntent(completa, true)
            .setSound(sonido(ctx), AudioManager.STREAM_RING)
            .setVibrate(VIBRACION)
            .addAction(0, rechazo, ignorar)
            .addAction(0, boton, aceptar);

        Notification aviso = b.build();
        // Antes de Android 8 no hay setTimeoutAfter: ahi no se repite, para que
        // no quede sonando para siempre.
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            aviso.flags |= Notification.FLAG_INSISTENT;
        }
        try {
            NotificationManagerCompat.from(ctx).notify(id, aviso);
        } catch (SecurityException e) {
            // Sin permiso de notificaciones: no hay nada que mostrar
            android.util.Log.w("ZippyLlamada", "Sin permiso de notificaciones", e);
        }
    }

    /** Quita (y calla) un aviso tipo llamada. */
    static void callar(Context ctx, String id) {
        if (id == null) return;
        try {
            NotificationManagerCompat.from(ctx).cancel(Integer.parseInt(id.trim()));
        } catch (NumberFormatException ignorado) {
            // id danado: nada que quitar
        }
    }
}
