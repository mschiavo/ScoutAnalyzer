# Proposta: caricamento scout guidato dal calendario

**Data:** 8 dicembre 2026  
**Stato:** analisi e proposta, non implementato  
**Branch di lavoro:** `feature/calendar-driven-uploads`

## Obiettivo

Separare le gare previste dal calendario dai file scout importati. Consentire di caricare con precisione il file della squadra di casa o quello della squadra ospite, sostituire uno slot conservando una copia del file precedente e rinviare la validazione delle anomalie a una seconda operazione.

## Riscontro sul progetto attuale

- `matches` contiene una riga per file scout importato: ha `match_code`, squadre, giornata, storage e metriche. Eventi, set, roster gara, rotazioni, azioni e log sono collegati al suo `match_id`.
- Non esiste un’entità o un endpoint dedicato alle fixture del calendario. `docs/mappatura_squadre_calendari_fipav.md` contiene associazioni squadra e riferimenti ai feed, ma non le partite previste. Nel database locale ispezionato l’8 dicembre 2026 risultano 4 gruppi, 25 squadre e 0 righe in `matches`; questo dato locale non descrive necessariamente il NAS.
- Il caricamento multiplo in `static/app.js::uploadAndAuditFiles()` manda i file uno alla volta con la stessa giornata e lo stesso ambito. L’associazione viene quindi proposta solo durante l’import in caso di duplicato, con il rischio che una scelta o un errore successivo lasci già importata una parte del lotto.
- `DVWParser` ricava le squadre dai dati interni del file. Il nome file fornisce alcuni indizi di giornata e squadre, ma non garantisce da solo l’identità della fixture o del lato che ha effettuato lo scout.
- `_audit_dvw()` invoca subito `MatchStateEngine.process_match()`. La validazione semantica è quindi oggi parte del caricamento. Anche alcuni log sintattici/roster vengono scritti già da `IngestionManager`.
- I file DVW sostituiti non hanno una cronologia immutabile. `StorageManager.save_dvw()` può sovrascrivere una chiave e `delete_dvw()` elimina il file; non esiste un archivio revisioni DVW.
- `database/schema.sql`, `database/setup_db.py` e `scripts/migrate_sqlite_to_postgres.py` mantengono definizioni o inizializzazione DB da aggiornare insieme.

## Modello concettuale proposto

### Fixture del calendario

Una fixture è la partita prevista dal campionato, indipendente dalla presenza di scout:

- girone/ambito del campionato;
- giornata;
- squadra di casa e squadra ospite;
- data e ora previste;
- identificativo della fixture e della fonte, se forniti dal feed.

La chiave primaria dovrebbe essere interna. L’identificativo esterno va conservato insieme alla fonte, con unicità per fonte e identificativo. In assenza di ID esterno, la chiave di ripiego è girone, giornata, squadra casa e squadra ospite, rispettando l’ordine casa/ospite.

### Slot scout per lato

Una fixture espone due slot distinti: scout della squadra di casa e scout della squadra ospite. Per ciascuno si registra lo stato e il collegamento al record `matches` che contiene il file importato e i suoi dati. Vincolo: al massimo uno slot corrente per fixture e lato. Uno slot senza record collegato è vuoto.

I due file restano due importazioni indipendenti, così ognuno conserva eventi, set e roster letti dal proprio DVW. Caricare o sostituire lo slot casa non modifica lo slot ospite. Anche se i dati dei due scout risultano simili, il sistema li conserva entrambi senza deduplicarli.

Schema logico indicativo, da consolidare nell’implementazione:

```text
calendar_fixtures
  id, group_id, external_source, external_id, round_number,
  home_team_id, away_team_id, scheduled_at

fixture_scout_slots
  id, fixture_id, side(HOME|AWAY), match_id(nullable, unique),
  uploaded_at, uploaded_by
  UNIQUE(fixture_id, side)

scout_file_revisions
  id, slot_id, previous_match_id, original_filename,
  storage_path, file_hash, archived_at, archived_by
```

Le entità restano separate: `matches` continua a identificare l’import scout, mentre la fixture esiste anche se entrambi gli slot sono vuoti. La relazione allo slot rende visibile il file corrente e consente di sostituirlo senza cancellare la fixture o il file dell’altro lato.

### Associazione delle squadre esterne

I feed FIPAV usano identificativi che non sempre coincidono con i codici DataVolley o roster. Prima dell’importazione massiva del calendario occorre una mappatura verificabile fra ID esterno e `teams.id`, conservando fonte e ID esterno. È preferibile una tabella di riferimenti esterni alle squadre, invece di assumere che il codice `.sq`, il codice DVW e l’ID FIPAV siano intercambiabili.

Le associazioni dubbie, come quella già segnata da verificare per V&V Modena, non vanno applicate automaticamente. Il processo di sincronizzazione deve segnalare squadre non mappate e non creare fixture con team errati.

La fixture selezionata deve diventare la fonte canonica degli ID squadra nell’import. Oggi `IngestionManager._ensure_teams()` crea o recupera squadre dai codici trovati nel DVW; se il codice del file è diverso da quello censito, usarlo senza override può creare una seconda squadra invece di associare gli eventi alla squadra della fixture. La fase di preparazione deve quindi risolvere l’ordine fisico casa/ospite del file contro la fixture e l’import deve usare gli ID canonici così risolti, mantenendo separato il lato scout.

## Flusso: caricamento puntuale dalla fixture

1. L’utente seleziona competizione e giornata.
2. La pagina mostra le fixture del calendario come schede, con casa contro ospite e due slot, uno per ciascuna squadra.
3. Lo slot vuoto offre il caricamento DVW. Uno slot pieno mostra stato verde, nome file e data del caricamento.
4. Se si seleziona un file per uno slot già pieno, la UI mostra il file corrente e richiede conferma esplicita di sostituzione.
5. Il server analizza il DVW e controlla che la coppia di squadre corrisponda alla fixture selezionata. L’ordine interno del DVW può essere confrontato in modo non ordinato; il lato scout è una scelta separata.
6. Dopo un parsing/import riuscito, il nuovo file occupa solo lo slot scelto. L’altro scout e la fixture restano intatti.

## Flusso: caricamento massivo attuale

1. L’utente seleziona tutti i file e l’ambito del campionato/giornata, oppure il sistema propone l’ambito dai nomi file.
2. Una fase di preparazione riceve i file senza modificare `matches`, eventi, slot o storage definitivo. Conserva temporaneamente i byte e restituisce per ogni file metadati letti e proposta di associazione.
3. Per ogni file la UI mostra nome, squadre lette, fixture proposta, lato scout proposto e stato dello slot di destinazione. L’utente può correggere fixture o lato.
4. La fixture può essere suggerita confrontando le squadre lette nel DVW con quelle del calendario, l’ambito e la giornata. Il nome file può fornire un indizio supplementare. Il lato scout può essere suggerito dall’ordine dei codici del nome file, ma va mostrato come proposta modificabile: non è un dato affidabile abbastanza da assegnarlo senza revisione.
5. La schermata segnala file senza fixture corrispondente, squadra non riconosciuta, coppia che non coincide, file multipli indirizzati allo stesso slot e slot già occupati. Le collisioni richiedono una decisione esplicita prima di procedere.
6. Solo dopo la conferma complessiva partono gli import. Ogni file viene importato in modo atomico rispetto al proprio slot; al termine viene mostrato un esito per file. Un errore tecnico su un file non deve cancellare o sovrascrivere i file già archiviati.

La preparazione deve avere un ID lotto e una scadenza, appartenere all’utente autenticato e avere una pulizia automatica dei file non confermati. Per file grandi non si dovrebbero mantenere tutti i byte in memoria.

## Sostituzione e backup

La sostituzione riguarda solo lo slot scelto. Prima di cambiare il collegamento corrente:

1. si conserva il DVW corrente in un percorso di backup immutabile;
2. si registra una revisione con nome originale, percorso, hash, data e autore;
3. si scrive il nuovo DVW in un percorso distinto, senza sovrascrivere la chiave esistente;
4. si sostituiscono in transazione i dati figli collegati al `match_id` dello slot, mantenendo stabile l’ID ove possibile;
5. si aggiorna la relazione dello slot e lo stato di importazione.

Se la scrittura o la transazione fallisce, il file precedente e la revisione rimangono disponibili. Non si elimina fisicamente la vecchia versione. L’operazione deve gestire concorrenza sul vincolo unico dello slot e non deve mai toccare lo slot opposto.

## Separazione fra importazione e validazione

Il caricamento richiesto termina dopo lettura e persistenza dei dati importati. Non deve eseguire `MatchStateEngine.process_match()` e non deve presentare le anomalie come esito dell’importazione.

Serve quindi distinguere lo stato “importato, da validare” da “validato”. Parser e ingestion devono conservare i dati grezzi necessari, ma la scrittura dei log sintattici e semantici, gli aggiornamenti di `is_valid`/`error_note` e l’analisi dello State Engine appartengono al secondo passaggio. La successiva funzione di validazione deve operare sul singolo `match_id`/slot e aggiornare solo i risultati di quell’importazione.

## API e componenti da introdurre o rifattorizzare

- Importer calendario: carica i feed delle competizioni abilitate, aggiorna fixture in modo idempotente e segnala record/squadre non mappati.
- `GET /api/calendar/competitions` e `GET /api/calendar/fixtures?group_id=...&round=...`: alimentano pagina e schede, includendo i due slot e i relativi nomi file.
- `POST /api/uploads/prepare`: staging e parsing leggero di un lotto; nessuna modifica DB alle gare.
- `POST /api/uploads/{batch_id}/commit`: riceve le associazioni revisionate e applica il lotto.
- `POST /api/calendar/fixtures/{fixture_id}/slots/{side}/upload`: caricamento puntuale e sostituzione dello slot.
- Servizio di importazione unico, richiamato sia dal commit batch sia dal caricamento puntuale.
- Servizio/endpoint di validazione separato, non chiamato dal servizio di importazione.

Le route e le funzioni correnti `audit_upload`, `audit_file`, `_audit_dvw`, `uploadAndAuditFiles()`, `runAuditFile()` e `submitMatchAudit()` vanno riesaminate per evitare percorsi che aggirano l’associazione fixture/slot. Il vecchio prompt generico “Carica come nuova gara” e la duplicazione in base a fixture dovranno essere rimossi o sostituiti dalla scelta esplicita dello slot.

## Autorizzazioni

- ADMIN: accesso a tutte le competizioni e slot.
- SUPER_SCOUT: proposta consigliata di accesso alle competizioni assegnate; può caricare solo nello slot della squadra assegnata. L’API deve verificare server-side competizione, fixture e lato, senza fidarsi degli ID inviati dal browser.
- SCOUT: consultazione soltanto, a meno che non venga assegnato un permesso di caricamento dedicato.

L’import massivo deve applicare gli stessi controlli per ogni file, non soltanto una volta al lotto.

La gestione roster sconosciuti va anch’essa raccolta prima del commit del lotto o presentata come scelta esplicita di censimento/skip nella revisione: non deve introdurre un prompt inatteso a metà batch dopo che i file precedenti sono già stati importati. La registrazione di un roster ufficiale sconosciuto resta distinta dall’analisi di anomalie del file.

## Migrazioni e compatibilità

- Aggiornare `database/schema.sql`, `database/setup_db.py` (migrazione SQLite idempotente) e `scripts/migrate_sqlite_to_postgres.py`/DDL PostgreSQL.
- Aggiungere indici per fixture per gruppo/giornata e vincoli univoci per fixture/lato e per ID esterno.
- Mantenere tutte le righe storiche di `matches` e i relativi figli. Collegare automaticamente solo quando la corrispondenza con calendario, squadre, giornata e ambito è univoca.
- Non inferire automaticamente il lato scout dei vecchi file se i metadati non lo dimostrano. Tenere questi record come “import legacy non assegnato” e prevedere una procedura di associazione manuale, oppure lasciarli consultabili nella lista storica.
- Le fixture nuove non devono creare righe placeholder in `matches`: questo mantiene il menu gare e la dashboard riservati alle importazioni effettive.

## Fasi di implementazione

1. Fonte calendario e mappatura verificata degli ID squadre esterni.
2. Schema, migrazioni e importer calendario idempotente.
3. API fixture/slot e servizio d’importazione/sostituzione con backup versionato.
4. Pagina puntuale per competizione, giornata e slot.
5. Preparazione, revisione e commit del caricamento massivo.
6. Separazione della validazione dal caricamento, mostrando lo stato “da validare”.
7. Migrazione/riconciliazione dei dati storici e rimozione dei percorsi legacy non più ammessi.

## Decisioni di sicurezza e comportamento già determinate

- Ogni fixture può conservare entrambi i file; ogni file e la sua validazione restano indipendenti.
- Una sostituzione modifica solo lo slot selezionato e conserva la versione precedente.
- L’assegnazione manuale del lato prevale su ogni proposta automatica.
- Il caricamento massivo non scrive nulla prima della conferma delle associazioni.
- Errori/anomalie vengono calcolati in una fase successiva.
- Non si usa hash o uguaglianza dei file per decidere se due upload sono duplicati; la chiave operativa è lo slot fixture/lato.

## Criteri di accettazione per l’implementazione

- Selezionando una competizione e una giornata appaiono tutte e sole le fixture del calendario con stato dei due slot.
- Un file assegnato a casa non riempie né cancella lo slot ospite.
- Reimportare nello stesso slot crea un backup recuperabile e aggiorna solo i dati dello slot scelto.
- Un lotto non modifica i dati finché l’utente non conferma tutte le associazioni.
- File senza associazione certa o con conflitto restano bloccati nella revisione finché non vengono corretti o esclusi.
- Lo stato importato/da validare è distinguibile da quello validato; la fase d’importazione non crea log di anomalia.
- Le assegnazioni di SUPER_SCOUT sono verificate sul server per ciascun upload.
- La migrazione conserva tutte le gare e i dati scout esistenti senza assegnazioni ambigue automatiche.
