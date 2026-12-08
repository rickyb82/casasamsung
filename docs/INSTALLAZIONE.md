# Installare e configurare Casa Samsung

Guida di **Riccardo Burrai · [@rickyb82](https://github.com/rickyb82)**.

Questa guida usa l’interfaccia di Home Assistant: non occorre copiare cookie, ottenere token Samsung o tenere acceso un Mac.

## Prima di iniziare

Servono Home Assistant OS con Core **2026.12.0 o successivo**, HACS/MARKETPLACE già configurato, accesso amministratore e un account Samsung con i dispositivi già visibili in SmartThings. L’add-on supporta sistemi **ARM64/aarch64** e **AMD64**. Il flusso è previsto anche per installazioni Supervised esistenti; l’installazione descritta richiede Supervisor e lo Store delle App.

Se non hai ancora HACS/MARKETPLACE, segui la sua [guida ufficiale](https://HACS/MARKETPLACE.dev/docs/use/download/download/), poi torna qui.

| Parte | Dove si installa | A cosa serve |
|---|---|---|
| Integrazione Casa Samsung | HACS/MARKETPLACE | Crea dispositivi ed entità in Home Assistant |
| App / add-on Casa Samsung | Store delle App | Mostra il login Samsung e conserva la sessione |

Il repository da usare in entrambi i punti è:

```text
https://github.com/rickyb82/casasamsung
```

## 1. Installa l’integrazione da HACS/MARKETPLACE

1. Apri **HACS/MARKETPLACE** dalla barra laterale.
2. Apri il menu **⋮ → Repository personalizzati**.
3. Incolla l’URL del repository e scegli il tipo **Integrazione**.
4. Premi **Aggiungi**, cerca **Casa Samsung** e aprila.
5. Premi **Scarica / Download** e scegli l’ultima versione stabile.
6. Riavvia Home Assistant quando richiesto e attendi che torni disponibile.

Il progetto si installa come repository personalizzato HACS/MARKETPLACE: non occorre trovarlo nell’elenco predefinito. Riferimento: [repository personalizzati HACS/MARKETPLACE](https://HACS/MARKETPLACE.dev/docs/faq/custom_repositories/).

## 2. Installa e avvia l’app Casa Samsung

1. Vai in **Impostazioni → App → Installa app / Store**.
2. Apri **⋮ → Repository**, aggiungi lo stesso URL e chiudi il pannello.
3. Cerca **Casa Samsung** nello Store e premi **Installa**.
4. Attendi il completamento: il browser viene compilato per il tuo sistema e la prima installazione può richiedere diversi minuti.
5. Attiva **Avvia all’avvio**, poi premi **Avvia**.
6. Apri **Interfaccia web**. Puoi abilitare la voce nella barra laterale per ritrovare facilmente **Accesso Samsung**.

In alcune versioni dell’interfaccia, **App** si chiama **Componenti aggiuntivi**. È la stessa sezione. Consulta anche la [documentazione Home Assistant OS](https://www.home-assistant.io/common-tasks/os/).

## 3. Collega l’integrazione e accedi a Samsung

1. Vai in **Impostazioni → Dispositivi e servizi**.
2. Se Casa Samsung compare fra le integrazioni rilevate, apri la configurazione. Altrimenti scegli **Aggiungi integrazione → Casa Samsung**.
3. La procedura cerca l’add-on avviato. Se chiede di installarlo o non riesce a collegarsi, controlla il passaggio 2 e riprova il rilevamento automatico.
4. Compare un **codice di associazione**. Apri **Accesso Samsung** in un’altra scheda, verifica che il codice coincida e premi **Approva Home Assistant**.
5. Nella pagina Samsung visualizzata dentro l’add-on, completa il normale accesso. Se necessario, premi **Apri accesso Samsung**. Completa anche eventuali verifiche in due passaggi o CAPTCHA proposti da Samsung.
6. Torna alla configurazione e attendi l’elenco delle case. Se viene proposto **Riprova**, usalo dopo aver completato il login.
7. Scegli la casa, controlla nomi e aree suggeriti e premi **Finito**.

L’approvazione del codice collega l’integrazione all’add-on; il login collega il browser all’account Samsung. Nel flusso automatico non devi inserire indirizzi o token a mano.

## 4. Aggiungi altre case

1. Apri **Impostazioni → Dispositivi e servizi → Casa Samsung**.
2. Premi **Aggiungi hub**.
3. Seleziona l’add-on **già collegato**, senza creare un altro collegamento.
4. Scegli un’altra casa e termina.

Le case già aggiunte non vengono riproposte. Tutte le case del collegamento condividono la sessione Samsung dell’add-on. Ogni casa importa automaticamente i propri dispositivi; le nuove entità vengono aggiunte quando gli aggiornamenti successivi espongono nuove funzioni.

## 5. Conserva il login e attiva il recupero automatico

La sessione viene salvata automaticamente: chiudere la pagina o riavviare Home Assistant non richiede normalmente un nuovo accesso. Lascia attivo **Avvia all’avvio** per l’app Casa Samsung.

Per usare anche email e password per il recupero:

1. Apri **Accesso Samsung → Accesso automatico**.
2. Inserisci email e password del tuo account Samsung.
3. Premi **Salva per l’accesso automatico**.
4. Controlla la conferma di credenziali salvate. Il campo password viene svuotato dopo il salvataggio: è previsto e non significa che le credenziali siano state perse.

L’add-on prova prima a recuperare la sessione esistente. Se necessario, può usare le credenziali salvate sul normale modulo Samsung. Password errata, verifica in due passaggi, CAPTCHA o cambiamenti del modulo possono richiedere il tuo intervento. In quel caso Home Assistant mostra **Casa Samsung · accesso richiesto**: apri Accesso Samsung e completa il passaggio. Per correggere una password salvata, reinserisci le credenziali e salvale; per rimuoverle, premi **Elimina credenziali**.

Le credenziali restano in un file privato nell’add-on sul server Home Assistant. I backup che includono i suoi dati possono contenerle. Il salvataggio è facoltativo: puoi usare soltanto la sessione e intervenire quando Samsung chiede un nuovo accesso.

## 6. Verifica e aggiungi le schede alla dashboard

1. Apri **Impostazioni → Dispositivi e servizi → Casa Samsung** e scegli un dispositivo.
2. Controlla le letture: temperatura ambiente del climatizzatore oppure temperature e porte del frigorifero.
3. Nella dashboard apri **Modifica → Aggiungi scheda**. Scegli **Termostato** per un’entità climate, oppure **Riquadro / Tile** o **Entità** per gli altri dati.
4. Seleziona le nuove entità Casa Samsung. I nomi dipendono da dispositivo e area: non copiare nomi di esempio da altre installazioni.

Aggiungi i dati utili, ad esempio temperature, porte, consumi e funzioni rapide. Le funzioni variano secondo il modello; un controllo non disponibile non va interpretato come una lettura valida.

Se sostituisci l’integrazione SmartThings precedente, aggiorna schede e automazioni alle nuove entità Casa Samsung. I riferimenti esistenti non vengono sostituiti automaticamente. Verifica le nuove entità prima di disattivare la vecchia integrazione.

Per controllare la persistenza della sessione, riavvia l’app Casa Samsung dalla sua pagina e attendi il ripristino delle letture. Puoi poi ripetere la verifica dopo un riavvio di Home Assistant. Questa prova non forza la scadenza dei cookie Samsung.

## Aggiornamenti

- **Integrazione:** aggiorna Casa Samsung in HACS/MARKETPLACE/Marketplace e riavvia Home Assistant quando richiesto.
- **App / add-on:** aggiorna Casa Samsung da **Impostazioni → App**. Il normale aggiornamento conserva profilo e sessione nei dati persistenti.

Le versioni possono differire: questa pubblicazione comprende integrazione **1.0.6** e add-on **1.0.6**. Non occorre disinstallare l’add-on per aggiornarlo.

## Problemi comuni

| Problema | Cosa controllare |
|---|---|
| Non compare in HACS/MARKETPLACE | URL corretto, tipo Integrazione e aggiunta nel menu Repository personalizzati |
| Non compare fra le integrazioni | Download HACS/MARKETPLACE completato, Home Assistant riavviato e pagina ricaricata |
| Non compare nello Store delle App | Aggiungi il repository anche nello Store: aggiungerlo a HACS/MARKETPLACE non basta |
| Non si collega all’add-on | App installata e avviata; riprova il rilevamento dopo l’avvio |
| L’elenco case non arriva | Completa il login, controlla Internet e usa Riprova nel flusso |
| Manca una casa | Deve essere visibile nello stesso account; aggiungila con Aggiungi hub |
| Chiede nuovamente il login | Controlla le verifiche Samsung; se la password salvata è cambiata, salvala nuovamente |
| Un dispositivo è non disponibile | Verifica che sia online in SmartThings; se lo sono tutti, controlla add-on e sessione |
| La dashboard usa le vecchie entità | Modifica la scheda e seleziona le entità Casa Samsung |
| Mancano alcune funzioni | Dipendono dal modello e dai dati Samsung; alcune entità tecniche sono disabilitate nel registro |

Per una segnalazione usa le [issue del repository](https://github.com/rickyb82/casasamsung/issues), indicando versioni dell’integrazione, dell’add-on e di Home Assistant e modello del dispositivo. Non allegare password, cookie o file di sessione.

## Come funziona oggi

Casa Samsung usa la sessione del sito SmartThings e richiede Internet. Non serve un Mac/PC acceso né un telefono collegato per il normale funzionamento; Samsung può richiedere un altro dispositivo per una verifica di accesso. Il controllo diretto locale non sono inclusi.

[Torna al progetto](../README.md) · [Dettagli tecnici e comandi avanzati](DETTAGLI-TECNICI.md)
