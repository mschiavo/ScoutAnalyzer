# Prova NAS: Statistiche per squadra

Branch: `feature/team-stats-nas`.

La nuova tabella `team_stat_selections` viene creata al riavvio tramite la migrazione SQLite idempotente in `database/setup_db.py`. Le scelte sono condivise tra gli utenti autorizzati alla squadra. La migrazione conserva le tabelle e i dati esistenti.

Prima della prova, conserva una copia coerente di `data/`, `storage/`, `config/` e `.env` secondo `docs/guida_deploy_synology.md`. Il deploy ricostruisce l'immagine e riavvia il container; non carica il database locale del repository.

Da una **working tree pulita** del branch di rilascio, con accesso SSH al NAS:

```powershell
.\scripts\deploy_synology.ps1 -Nas utente@nome-nas -PromptForSudo
```

Se l'host o l'account sono diversi, sostituisci `-Nas`. Lo script conserva i mount di dati del Compose già installato e verifica l'API dopo l'avvio. Non usare l'opzione `-ResetKeepUsers` per questo aggiornamento.

Verifica manuale: entra come amministratore, apri **Statistiche → Per squadra**, scegli una squadra, seleziona un DVW oppure **Ignora gara** per ogni riga, salva, riapri la selezione e controlla i conteggi della tabella. Prova anche una gara con scout di casa e ospite e una sostituzione del DVW scelto.

La build e l'avvio in modalità NAS sono stati provati su un container temporaneo locale con database SQLite isolato. Restano da verificare sul NAS e con DVW reali le presenze del libero registrate senza sostituzione ordinaria e le associazioni ambigue delle importazioni prive di fixture.
