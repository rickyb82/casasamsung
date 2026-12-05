# Casa Samsung

L’add-on contiene il browser usato per il Samsung account e conserva la propria sessione nel volume persistente di Home Assistant.

Avvia l’add-on e apri **Interfaccia web**. La pagina Samsung appare dentro Home Assistant. Puoi usare e-mail, verifica in due passaggi o il normale codice QR proposto da Samsung.

Quando aggiungi l’integrazione **Casa Samsung**, il flusso mostra un codice di associazione. Apri l’add-on, confronta il codice e scegli **Approva Home Assistant**. Dopo il login, Home Assistant elenca le case disponibili nell’account. Ogni casa viene aggiunta separatamente e i suoi dispositivi sono rilevati automaticamente, frigorifero e climatizzatori compresi. Le case successive riusano la sessione salvata.

Il browser e il file della sessione rimangono in `/data`. Attiva l’avvio automatico dell’add-on per poter leggere e comandare i dispositivi dopo il riavvio di Home Assistant. Quando Samsung richiede un nuovo accesso, Home Assistant mostra una notifica persistente e il flusso di riconfigurazione riporta alla pagina Samsung.

Il percorso attuale usa il sito Samsung tramite Internet. Il Mac può essere spento. La modalità OCF locale dei MIM-H04EN è ancora in analisi.
