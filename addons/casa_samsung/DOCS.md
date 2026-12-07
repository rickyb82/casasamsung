# Casa Samsung

Di **Riccardo Burrai · [@rickyb82](https://github.com/rickyb82)**.

Questa app contiene il browser per l’accesso Samsung e conserva la sessione sul server Home Assistant. Si usa insieme all’integrazione Casa Samsung installata tramite HACS dallo stesso repository.

**[Guida completa: installazione e configurazione](https://github.com/rickyb82/casasamsung/blob/main/docs/INSTALLAZIONE.md)**

## Primo accesso

1. Attiva **Avvia all’avvio**, premi **Avvia** e apri **Interfaccia web**.
2. In **Impostazioni → Dispositivi e servizi → Aggiungi integrazione**, scegli **Casa Samsung**.
3. Confronta il codice con quello in **Accesso Samsung** e premi **Approva Home Assistant**.
4. Completa il login nella pagina Samsung dell’app, incluse le verifiche richieste. Se necessario, premi **Apri accesso Samsung**.
5. Torna alla configurazione, scegli una casa e termina con **Finito**.

Per altre case, usa **Casa Samsung → Aggiungi hub** e seleziona il collegamento già autorizzato. Ogni casa importa automaticamente i propri dispositivi.

## Accesso automatico

Cookie e profilo del browser sono persistenti: chiudere la pagina e riavviare normalmente non richiede un nuovo login. Puoi inoltre aprire **Accesso automatico**, inserire email e password e premere **Salva per l’accesso automatico**. Controlla la conferma di salvataggio; il campo password viene poi svuotato.

L’app prova prima la sessione esistente, quindi, se necessario, le credenziali salvate sul modulo Samsung. Le credenziali sono facoltative e restano in un file privato nell’app; i backup dei suoi dati possono includerle. Puoi rimuoverle con **Elimina credenziali**.

Se Samsung richiede verifica in due passaggi, CAPTCHA o rifiuta la password, l’accesso automatico si sospende e Home Assistant mostra **Casa Samsung · accesso richiesto**. Completa la verifica oppure correggi e salva nuovamente le credenziali.

Un collegamento di accesso scaduto o una navigazione incompleta non sospendono definitivamente il recupero: l’app riprova con tentativi distanziati di almeno cinque minuti e al massimo tre interazioni con i moduli in un’ora. Il limite viene conservato anche dopo un riavvio.

## Aggiornamenti e funzionamento

Aggiorna questa app dalla sua pagina Home Assistant e l’integrazione da HACS. Le versioni possono differire. Il normale aggiornamento conserva i dati persistenti; non serve disinstallare l’app.

Il percorso attuale richiede Internet e usa il sito Samsung. Funziona con il Mac spento. Il controllo OCF locale dei MIM-H04EN non è incluso in questa versione.
