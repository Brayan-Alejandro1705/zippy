package com.zippygo.app;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import androidx.core.app.NotificationManagerCompat;

/** Boton "Ver despues" / "Ahora no" del aviso tipo llamada: lo calla y lo quita. */
public class LlamadaReceiver extends BroadcastReceiver {

    @Override
    public void onReceive(Context context, Intent intent) {
        int id = intent.getIntExtra(Llamada.EXTRA_ID, 0);
        if (id != 0) {
            NotificationManagerCompat.from(context).cancel(id);
        }
    }
}
