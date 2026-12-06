# Casa Samsung per Home Assistant

Di **Riccardo Burrai · [@rickyb82](https://github.com/rickyb82)**.

Porta i dispositivi del tuo account Samsung in Home Assistant: climatizzatori, frigoriferi, lavatrici e gli altri apparecchi compatibili. Scegli le case da importare; dispositivi ed entità vengono rilevati automaticamente in base alle funzioni disponibili.

Il login Samsung si effettua dentro Home Assistant. La sessione viene salvata sul server e riutilizzata dopo i riavvii. Puoi salvare anche email e password per il recupero automatico; se Samsung richiede una verifica aggiuntiva, Home Assistant ti avvisa.

**[Guida semplice: installazione e configurazione →](docs/INSTALLAZIONE.md)**

## Cosa serve

- Home Assistant OS con Core **2026.12.0 o successivo**, su **ARM64/aarch64** oppure **AMD64**. Il flusso usa Supervisor; è previsto anche per installazioni Supervised esistenti.
- HACS già installato, per scaricare l’integrazione.
- Un account Samsung con i dispositivi già associati e accesso a Internet.

Il controllo attuale passa dal sito SmartThings e richiede il cloud Samsung. Il Mac può restare spento: tutto gira su Home Assistant. Il controllo OCF locale dei MIM-H04EN è ancora in analisi e non è incluso in questa versione.

## Installazione rapida

Lo stesso repository va aggiunto **in due punti**: HACS installa l’integrazione, lo Store delle App installa il browser che conserva il login.

```text
https://github.com/rickyb82/casasamsung
```

1. In **HACS → ⋮ → Repository personalizzati**, aggiungi l’URL come **Integrazione**. Scarica **Casa Samsung** e riavvia Home Assistant.
2. In **Impostazioni → App → Installa app / Store → ⋮ → Repository**, aggiungi lo stesso URL. Installa e avvia **Casa Samsung**, attivando **Avvia all’avvio**. Nelle interfacce precedenti, App si chiama Componenti aggiuntivi.
3. Vai in **Impostazioni → Dispositivi e servizi → Aggiungi integrazione → Casa Samsung**.
4. Apri **Accesso Samsung**, confronta il codice e scegli **Approva Home Assistant**. Completa il login Samsung nella pagina visualizzata.
5. Torna alla configurazione, scegli una casa e termina. Per un’altra casa, usa **Casa Samsung → Aggiungi hub** e seleziona l’add-on già collegato.

La [guida completa](docs/INSTALLAZIONE.md) spiega anche accesso automatico, schede, aggiornamenti e problemi comuni.

## Dispositivi ed entità

| Dispositivo | Cosa viene esposto |
|---|---|
| Climatizzatori | Temperatura, accensione, modalità, temperatura desiderata e ventola secondo il modello |
| Frigoriferi | Temperature e porte dei vani, consumi e funzioni disponibili, ad esempio raffreddamento rapido e ghiaccio |
| Lavatrici e altri apparecchi | Sensori, interruttori, selezioni, numeri e pulsanti pubblicati dal dispositivo |

La disponibilità dipende dal modello e dai dati restituiti da Samsung. Alcune entità tecniche sono disabilitate per impostazione predefinita. Le dashboard personalizzate si configurano scegliendo le nuove entità Casa Samsung.

## Documentazione e versioni

- [Installazione, login e configurazione](docs/INSTALLAZIONE.md)
- [Dettagli tecnici, comandi avanzati e verifiche](docs/DETTAGLI-TECNICI.md)
- [Documentazione dell’add-on](addons/casa_samsung/DOCS.md)
- [Release e download](https://github.com/rickyb82/casasamsung/releases/latest)
- [Segnalazioni](https://github.com/rickyb82/casasamsung/issues)

Versioni attuali: integrazione **1.0.5**, add-on **1.0.4**. Si aggiornano separatamente. Casa Samsung è un progetto indipendente, non un’integrazione ufficiale Samsung.
