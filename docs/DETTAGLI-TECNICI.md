# Casa Samsung per Home Assistant

Di **Riccardo Burrai · [@rickyb82](https://github.com/rickyb82)**.

Per il primo utilizzo, segui la [guida semplice di installazione e configurazione](INSTALLAZIONE.md). Questa pagina descrive funzionamento, comandi e verifiche tecniche.

Questa integrazione usa una sessione Samsung propria di Home Assistant, gestita da un add-on con browser interattivo. La pagina di accesso viene mostrata attraverso Ingress. Il lavoro già verificato nell’app Casa Samsung viene riutilizzato per leggere lo stato, caricare i cataloghi dei comandi e inviare le richieste con il parametro CSRF del sito.

La destinazione è Home Assistant OS o Supervised su ARM64 o AMD64. L’add-on viene compilato per l’architettura dell’host. Il controllo attuale richiede Internet e funziona mentre il Mac è spento.

## Installazione con HACS

1. In HACS aggiungi `https://github.com/rickyb82/casasamsung` come repository personalizzato di tipo **Integrazione**, scarica **Casa Samsung** e riavvia Home Assistant.
2. In **Impostazioni → App → Store** di Home Assistant aggiungi lo stesso repository `https://github.com/rickyb82/casasamsung`, installa **Casa Samsung** e avvia l’add-on. Il repository contiene sia l’integrazione sia l’add-on con il browser. Per un’installazione manuale, copia `custom_components/casa_samsung` nella cartella `custom_components` della configurazione Home Assistant.
3. Apri l’integrazione **Casa Samsung** rilevata dal sistema. In alternativa usa **Impostazioni → Dispositivi e servizi → Aggiungi integrazione → Casa Samsung**. Il flusso cerca l’add-on installato tramite Supervisor e usa il suo indirizzo effettivo.
4. Confronta il codice mostrato nella configurazione con quello in **Accesso Samsung**, quindi approva l’associazione nell’add-on.
5. Completa il normale login nella pagina Samsung visualizzata dentro Home Assistant. La configurazione riprende automaticamente e mostra le case del tuo account.
6. Scegli una casa. Per aggiungerne un’altra, aggiungi di nuovo l’integrazione e seleziona il collegamento già autorizzato.

Ogni casa rileva automaticamente tutti i dispositivi Samsung accessibili. I climatizzatori ricevono entità climate. Frigorifero e congelatore ricevono sensori delle temperature e delle porte per ciascun vano, impostazioni numeriche con i limiti pubblicati, interruttori delle funzioni dichiarate e i comandi disponibili. Anche gli altri apparecchi ricevono sensori e controlli in base alle loro funzioni.

L’integrazione espone sensori, sensori binari, interruttori, numeri, selezioni e pulsanti. Gli attributi tecnici e i dati strutturati sono normalmente disabilitati nel registro entità. Componenti e funzioni segnalati come disabilitati dal dispositivo vengono esclusi. Password, token e valori opachi riservati vengono redatti. Un dispositivo offline viene segnato come non disponibile, conservando lo storico delle letture precedenti.

## Cambio modalità e temperatura

La versione 1.0.3 dell’integrazione contiene la correzione del cambio modalità da spento. Invia prima il comando di accensione e poi quello della modalità richiesta. Quando il dispositivo è già acceso, viene inviata solo la modalità. Ogni comando viene eseguito una volta e gli eventuali errori interrompono la sequenza.

La temperatura impostata viene applicata quando il climatizzatore è in una modalità che gestisce il setpoint, come riscaldamento o raffrescamento. In sola ventilazione il dispositivo può mantenere il valore memorizzato. L’impostazione della temperatura e della velocità non aggiunge un comando di accensione.

Questo pacchetto contiene l’integrazione **1.0.6** e l’add-on **1.0.6**. Il browser e i dati dell’add-on rimangono nella sua cartella persistente durante l’aggiornamento.

## Comandi avanzati

I comandi standard sono disponibili nelle entità climate e nei controlli generati per ciascun dispositivo. L’azione `casa_samsung.get_commands` restituisce il catalogo completo, gli schemi degli argomenti e la disponibilità dei comandi per il dispositivo delle entità selezionate. L’azione `casa_samsung.send_command` esegue un comando di quel catalogo. Queste azioni funzionano con le entità di tutte le piattaforme Casa Samsung.

Esempio per richiedere un aggiornamento dello stato di una stanza.

```yaml
action: casa_samsung.send_command
target:
  entity_id: climate.cucina
data:
  command_id: main/refresh/refresh
  arguments: []
```

Ogni comando viene inviato una volta. Una risposta Samsung `COMPLETED`, `ACCEPTED` o `PENDING` viene conservata nell’attributo `last_command_receipt`. Dopo l’invio Home Assistant rilegge lo stato. In caso di timeout o esito sconosciuto, rileggi lo stato prima di ripetere l’azione.

## Sessione e notifiche

La versione 1.0.2 gestisce correttamente le pagine Samsung in cui `_links` o `next` sono nulli. Mantiene aperta la verifica del login durante gli errori temporanei del servizio e consente di riprovare il caricamento delle case nello stesso flusso. Se la verifica raggiunge il limite di tempo, puoi riprovarla nello stesso flusso conservando il collegamento già approvato. Una nuova associazione può essere avviata anche dopo una precedente approvazione interrotta.


L’add-on salva i cookie assegnati al proprio browser in `/data/session.json` con permessi 0600. Prima della prima navigazione ripristina i cookie ancora validi mantenendo dominio, percorso, scadenza, Secure, HttpOnly e SameSite. La cartella del browser è persistente. Le credenziali di collegamento tra integrazione e add-on vengono scambiate durante l’approvazione del codice e salvate nella configurazione Home Assistant.

Quando una lettura rileva la perdita della sessione, l’add-on prova ad aprire nuovamente SmartThings con i cookie del proprio browser e verifica l’accesso leggendo le case. Se il ripristino riesce, ripete una sola volta la lettura. Le richieste di comando non vengono ripetute automaticamente, anche se la sessione viene recuperata. Un’interruzione temporanea di rete mantiene il proprio errore e applica una pausa tra i tentativi. Le finestre SmartThings aperte durante il login vengono riconosciute anche se la pagina originale è stata chiusa.

In **Accesso Samsung → Accesso automatico** puoi salvare email e password del tuo account. Sono conservate in `/data/credentials.json`, nel solo add-on, con permessi 0600; non vengono restituite dall’interfaccia o dall’API. Dopo il tentativo con la sessione esistente, l’add-on può compilare il normale modulo sul dominio ufficiale `account.samsung.com`. Il tentativo viene registrato prima dell’invio e non viene ripetuto a breve distanza. Password errata, verifica in due passaggi, CAPTCHA o un modulo non riconosciuto sospendono l’invio automatico: completa la verifica nella pagina Samsung oppure correggi e salva nuovamente le credenziali. Il pulsante **Apri accesso Samsung** riserva la pagina all’accesso manuale e impedisce ai controlli periodici di interromperlo. Le credenziali si possono eliminare dalla stessa sezione.

Dopo ogni lettura aggiornata riuscita, l’integrazione rimuove la propria notifica di accesso anche se era stata creata prima di una ricarica dell’integrazione o di un riavvio.

Se il recupero automatico non riesce, compare una notifica persistente **Casa Samsung · accesso richiesto** e si apre il flusso di autenticazione dell’integrazione. Il login avviene nella stessa pagina Ingress. Le interruzioni di rete rendono temporaneamente indisponibili le entità.

## Sostituzione dell’integrazione esistente

Configura e verifica le case in Casa Samsung prima di rimuovere i collegamenti SmartThings precedenti. Gli identificativi delle nuove entità possono ricevere un suffisso se i nomi sono già occupati. Prima di rimuovere le vecchie entità, confronta schede e automazioni e applica i nomi desiderati dal registro entità. Questo pacchetto contiene il nuovo dominio `casa_samsung` e conserva le configurazioni preesistenti durante l’installazione.

## Verifiche

Il container ARM64 è stato costruito e avviato sul Mac. Sono state verificate le API di associazione e autenticazione, la richiesta di login Samsung e la connessione noVNC al browser. La pagina Samsung è stata controllata nell’interfaccia dell’add-on. È stato corretto anche un problema dei lock Chromium che impediva di riusare il profilo dopo la ricreazione del container.

La suite Python su Home Assistant Core 2026.12.0 comprende 73 test per selezione dinamica delle case, stati e comandi climate, errori HTTP, ricevute dei comandi e invio singolo, salvataggio privato del file, notifiche di nuova autenticazione e isolamento del websocket noVNC dalle richieste cross-site. L’estensione ai dispositivi è stata verificata anche con il riscontro reale del frigorifero, includendo temperature, porte, limiti dei vani, componenti disabilitati e controllo delle fabbriche di entità dopo nuovi aggiornamenti. I dati del riscontro restano nei file di lavoro locali. Sette dei test riproducono un apparecchio che conferma il comando ma ignora i cambi modalità da spento, verificano l’ordine accensione-modalità e controllano gli errori senza ripetere i comandi. Nel collaudo operativo sono stati verificati cambio modalità e velocità a dispositivo acceso, impostazione della temperatura in riscaldamento e ripristino dello stato iniziale. Ventuno test aggiuntivi verificano recupero SSO, selezione della finestra corretta, concorrenza, pausa dei tentativi, distinzione degli errori di rete, mancata ripetizione dei comandi e gestione privata delle credenziali. La compilazione automatica del modulo è verificata anche nel Chromium ARM64 con una riproduzione locale dei due passi osservati sul sito Samsung, compreso il normale reCAPTCHA invisibile; non è stata provata con credenziali reali. Al primo utilizzo, completa l’accesso Samsung e verifica la rilettura dopo il riavvio dell’add-on sulla tua installazione Home Assistant. Il contenitore di prova usa un profilo browser proprio.

[Entità climate di Home Assistant](https://contributors.home-assistant.io/core/entities/climate/) · [Configurazione e autenticazione delle integrazioni](https://contributors.home-assistant.io/core/integrations/config-flow/)


## Recupero dei collegamenti di accesso scaduti (1.0.6)

Samsung può lasciare il browser su un collegamento `/api/auths/.../url` la cui chiave non è più valida. La versione 1.0.4 poteva memorizzare un generico `interaction_required` e sospendere definitivamente i tentativi. La versione 1.0.6 rimuove quel vecchio blocco temporaneo all’avvio, conserva le credenziali e avvia un nuovo flusso dal sito quando riconosce il collegamento scaduto.

Timeout e navigazioni incomplete restano ritentabili. Le interazioni con i moduli sono distanziate di almeno cinque minuti e limitate a tre tentativi in un’ora; il limite è salvato prima dell’interazione e sopravvive ai riavvii. Password rifiutata, verifica in due passaggi e CAPTCHA continuano a sospendere l’automazione. L’apertura manuale della pagina riserva il browser all’utente per quindici minuti; non lascia un blocco permanente.

La risposta autenticata `/v1/session` include stato del recupero, motivo e soli indicatori delle credenziali, senza email o password. L’interfaccia distingue una pausa temporanea dalla richiesta di una verifica. I comandi ai dispositivi continuano a non essere ripetuti automaticamente.

La regressione del recupero è pubblicata in `tests/test_automatic_login.py` e usa esclusivamente dati di prova. Per eseguirla in un ambiente Python dedicato:

```sh
python -m pip install -r requirements-test.txt
python -m pytest -q tests/test_automatic_login.py
```
