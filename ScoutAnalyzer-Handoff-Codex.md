# ScoutAnalyzer · Passaggio di lavoro a Codex CLI

## Progetto e stato verificato

- Repository [mschiavo/ScoutAnalyzer](https://github.com/mschiavo/ScoutAnalyzer). La copia di Marco è in `D:\Repository\ScoutAnalyzer`.
- Base operativa [`synology-sqlite`](https://github.com/mschiavo/ScoutAnalyzer/tree/synology-sqlite). Il push del commit [`58ccb65`](https://github.com/mschiavo/ScoutAnalyzer/commit/58ccb65e1891dcb1585a199cb94ee642c8041570) è stato verificato. Controlla lo stato attuale prima di modificare. Al momento dell'audit, `main` conteneva solo il README e il codice applicativo era su `develop` e `master`.
- L'app è una dashboard FastAPI con frontend HTML/CSS/JavaScript per importare, ispezionare e validare file DataVolley `.dvw`. Il flusso principale passa da `src/dvw_parser.py`, `src/ingestion_manager.py`, `src/state_engine.py`, `src/api/` e `static/`.
- Il deploy di riferimento è Docker Compose sul NAS Synology, con SQLite e file locali. PostgreSQL e Cloudflare R2 erano usati o previsti per Render. Per il NAS non sono necessarie risorse esterne per la persistenza. La sincronizzazione opzionale dei roster ufficiali è un download separato.
- Marco ha confermato che il deploy sul NAS sembra funzionare e che il backup funziona dopo la correzione dei terminatori di riga e dei permessi Docker. La ricorrenza notturna e il ripristino sul NAS non sono stati confermati.

## Deploy e dati da preservare

| Elemento | Posizione o configurazione |
| --- | --- |
| Progetto sul NAS | `/volume1/docker/scoutanalyzer` |
| Database | `data/scoutanalyzer.db` sul NAS, `/app/data/scoutanalyzer.db` nel container |
| DVW e roster | `storage/dvw/` sotto il progetto |
| Regole e configurazione | `config/` |
| Credenziali | `.env` accanto al Compose, a partire da `.env.synology.example` |

Leggi `docs/guida_deploy_synology.md` nella copia corrente. Il Compose usa un `JWT_SECRET` stabile. `SCOUT_ADMIN_PASSWORD` serve al bootstrap o per sostituire la password amministrativa legacy. Un aggiornamento del codice richiede la ricostruzione dell'immagine e deve conservare `data/`, `storage/`, `config/` e `.env`. Usa copie temporanee per test di migrazione, reimportazione e ripristino. Tieni segreti, database reali, roster e DVW reali fuori dai commit e dai log.

Il commit Synology include anche le correzioni al bootstrap SQLite, ai risultati rimasti da una precedente versione del DVW e alla conservazione dei log sintattici durante la validazione. Su una copia isolata la suite ha dato **58 test superati e 1 saltato** perché richiede un DVW reale su un percorso Windows locale. È stato provato anche il ciclo avvio, login, upload, riavvio, ripristino e rivalidazione tramite Uvicorn. Queste prove non coprono PostgreSQL, R2 o un ripristino reale su DSM.

## Backup notturno

Lo script funzionante sul NAS è `/volume1/docker/scoutanalyzer/scripts/backup_synology.sh`. È stato consegnato come file separato e il suo inserimento in Git non è stato confermato. Verifica prima se è già presente nella copia locale. Se manca, recupera la copia installata sul NAS o usa il riferimento in appendice, confrontandolo con la versione effettivamente in uso.

Lo script arresta temporaneamente il servizio Compose, archivia `data/`, `storage/` e `config/` e riavvia il servizio se era già attivo. Il backup deve stare fuori dalla cartella del progetto. La destinazione effettiva va letta dall'attività DSM. Lo script non archivia `.env` e non elimina i backup vecchi. Conserva `.env` separatamente, con accesso limitato.

Problemi incontrati sul Synology:

- **Terminatori CRLF da Windows.** La shell si fermava su `set -eu`. Mantieni lo script in formato LF. Se lo aggiungi a Git, valuta una regola mirata in `.gitattributes` per `scripts/backup_synology.sh text eol=lf`.
- **Accesso al socket Docker.** L'esecuzione è riuscita dopo aver usato un account con accesso a Docker. Su DSM l'attività può girare come `root` e lo script va tenuto in una cartella scrivibile soltanto dagli amministratori. Evita modifiche ai permessi del socket.

Prima di considerare chiuso il backup, verifica con Marco un'esecuzione all'orario previsto e un ripristino in una seconda istanza. Controlla il login, una partita, il DVW corrispondente e la rivalidazione. Il backup comporta un fermo durante la copia. Mantieni l'orario già usato da Marco se l'attività DSM esiste.

## Come riprendere il lavoro

1. Leggi eventuali `AGENTS.md`, poi controlla `git status --short --branch`, il commit corrente e i branch remoti. Preserva le modifiche locali dell'utente.
2. Completa il lavoro sul backup che si può verificare dal PC. Se manca dal repository, integra lo script con terminatori LF, documenta i passaggi DSM effettivamente rilevanti e prova sintassi, contenuto dell'archivio e recupero in caso di errore. Riporta separatamente ciò che richiede il NAS.
3. Marco vuole correggere comportamenti che non lo soddisfano e aggiungere comodità. Le richieste specifiche non sono ancora state descritte. Chiedigli il primo caso, con schermata, azione, risultato attuale e risultato desiderato. Segui il flusso reale prima di cambiare il codice e verifica la correzione dall'interfaccia o dall'API interessata.
4. Esegui `python -m pytest -q` in un ambiente isolato con le dipendenze di `requirements.txt` e dati di prova. Per modifiche JavaScript, esegui anche `node --check static/app.js`. Indica sempre cosa hai verificato e dove.

## Punti dell'audit ancora aperti

- **Database nel repository pubblico.** Alla revisione precedente era presente `scoutanalyzer.db` con dati di utenti, accessi e atlete. È escluso dall'immagine Docker, ma resta da verificare nello stato corrente di GitHub. Tratta eventuali rimozioni dalla cronologia o rotazioni come interventi da concordare con Marco, senza riscrivere la cronologia di iniziativa.
- **Identità della partita.** L'upload usa il nome del file come chiave globale. Prima di cambiare questo comportamento, chiarisci come Marco distingue due incontri omonimi e una revisione dello stesso scout.
- **Importazione e storage.** L'ingestione, il salvataggio del DVW e la validazione sono passaggi distinti. Verifica che un errore di salvataggio emerga nell'API e considera la sicurezza dei retry. I dettagli del fallback PostgreSQL sono secondari per il deploy NAS.

## Appendice · Script di riferimento

Questa è la versione consegnata prima delle prove su DSM. È inclusa per permettere a Codex di recuperarla anche se manca dalla copia locale. Salvala con terminatori LF e confrontala con quella in uso prima di sostituirla.

```sh
#!/bin/sh
# Uso: sh backup_synology.sh CARTELLA_PROGETTO CARTELLA_BACKUP
set -eu
umask 077
PATH="/usr/local/bin:/usr/bin:/bin:$PATH"
export PATH LC_ALL=C

die() {
    printf '%s\n' "$*" >&2
    exit 1
}

[ "$#" -eq 2 ] || die "Uso: $0 CARTELLA_PROGETTO CARTELLA_BACKUP"
project=$(cd "$1" && pwd -P)
destination=$(cd "$2" && pwd -P)
case "$destination/" in
    "$project/"*) die "Scegli una destinazione esterna alla cartella del progetto." ;;
esac
cd "$project"
[ -f docker-compose.yml ] || die "docker-compose.yml assente in $project"
[ -s data/scoutanalyzer.db ] || die "Database SQLite assente o vuoto."
[ -d storage ] && [ -d config ] || die "Cartella storage o config assente."

compose() {
    docker compose -f docker-compose.yml "$@"
}

lock="$project/.backup-scoutanalyzer.lock"
mkdir "$lock" || die "Backup già in corso o blocco residuo: $lock"
restart=0
temporary=
cleanup() {
    status=$?
    trap - 0
    trap '' HUP INT TERM
    if [ "$restart" -eq 1 ] && ! compose start scoutanalyzer; then
        printf '%s\n' "Riavvio fallito: avvia ScoutAnalyzer in Container Manager." >&2
        status=1
    fi
    if [ -n "$temporary" ]; then
        rm -f "$temporary" || status=1
    fi
    rmdir "$lock" || status=1
    exit "$status"
}
trap cleanup 0
trap 'exit 1' HUP INT TERM

stamp=$(date '+%Y%m%d-%H%M%S')
archive="$destination/scoutanalyzer-$stamp.tar.gz"
[ ! -e "$archive" ] || die "Archivio già presente: $archive"
temporary=$(mktemp "$destination/.scoutanalyzer-$stamp.XXXXXX")

container=$(compose ps -q scoutanalyzer)
if [ -n "$container" ]; then
    running=$(docker inspect --format '{{.State.Running}}' "$container")
    if [ "$running" = true ]; then
        restart=1
        compose stop scoutanalyzer
    fi
fi

tar -czf "$temporary" data storage config

if [ "$restart" -eq 1 ]; then
    compose start scoutanalyzer
    restart=0
fi

tar -tzf "$temporary" >/dev/null
mv "$temporary" "$archive"
temporary=
printf 'Backup completato: %s\n' "$archive"

```

## Handoff sessione · 8 dicembre 2026

### Stato Git al momento della chiusura

- Prima di aggiornare questo handoff, working tree pulita. Alla chiusura resta modificato solo `ScoutAnalyzer-Handoff-Codex.md` con questa nota di ripresa.
- Branch corrente: `develop`.
- `develop` è allineato con `origin/develop` al commit `6ecc749` (`Merge branch 'feature/calendar-driven-uploads' into develop`).
- La funzionalità è stata sviluppata sul branch `feature/calendar-driven-uploads` e integrata in `develop`.
- Commit principali della funzionalità: `5242531` (`feat: add calendar-driven scout uploads`) e `dfaeb58` (`feat: review bulk scout uploads on calendar page`).
- Non è stato eseguito un deploy sul NAS dopo queste modifiche.

### Lavoro completato

La pagina **Gestione → Caricamento da Calendario** permette di scegliere competizione e giornata e mostrare le gare con uno slot per lo scout della squadra di casa e uno per quello della squadra ospite. L'admin può sincronizzare i calendari dalla pagina.

Nel caricamento massivo dal popup, dopo la selezione i file vengono letti e associati in via preliminare. Il popup si chiude e il controllo delle associazioni appare nella pagina **Caricamento da Calendario**, sopra le schede delle gare. Da lì si possono correggere gara e lato scout, verificare gli slot occupati, scegliere eventuali sostituzioni e confermare il caricamento. La validazione delle anomalie rimane un passaggio successivo.

Sono stati aggiunti indicatori di caricamento e avanzamento per lettura dei file, sincronizzazione calendario e import singolo o massivo.

### Ripresa

1. Verificare branch e stato Git con `git status --short --branch` e `git log -5 --oneline --decorate`.
2. Se si vuole provare questa versione sul NAS, `develop` ora contiene il merge. Dal repository locale sul branch `develop` si può lanciare `scripts/deploy_synology.ps1 -Nas slave@192.168.0.27 -PromptForSudo`. Lo script prende i file presenti nella working tree: controllare che sia pulita prima del deploy.
3. I test automatici e la prova sul NAS non sono stati eseguiti dopo il merge. Verificare il flusso dal popup fino alla conferma nella pagina calendario, inclusi profilo SUPER SCOUT, slot già occupato e sincronizzazione calendario.

Questo handoff è l'aggiornamento più recente per lo stato del progetto e prevale sulle istruzioni di ripresa più vecchie presenti sopra.
