# Mappatura squadre database ↔ calendari FIPAV

Estratto in sola lettura dal database del NAS il **28 novembre 2026**. I codici FIPAV sono gli identificativi restituiti dal calendario; i codici DB sono quelli già usati dal progetto. Non sono necessariamente uguali.

Ho precompilato le corrispondenze che risultano chiare dalle denominazioni. Controlla o correggi le righe compilate e completa quella indicata come da verificare.

## Serie B1 femminile — Girone B

| Codice squadra DB | Squadra nel DB | Codice roster `.sq` | ID squadra FIPAV | Denominazione nel calendario FIPAV |
|---|---|---:|---:|---|
| `BLU26` | Blu Team Pavia Udine | `2766` | `11513` | BLU TEAM PAVIA UDINE UD |
| `BRE26` | Brembo Volley Team ASD | `2762` | `11688` | BREMBO VOLLEY TEAM BG |
| `CRT26` | Cortina Express Imoco | `2760` | `8675` | CORTINA EXPRESS IMOCO TV |
| `GPS26` | GPS Volley Group Schio | `2771` | `10904` | GPS VOLLEY GROUP SCHIO VI |
| `IPA26` | IPAG Volley Noventa | `2772` | `11517` | IPAG VOLLEY NOVENTA VI |
| `IDR26` | Idras Torbole Casaglia | `2768` | `10945` | IDRAS TORBOLE CASAGLIA BS |
| `ISU26` | Isuzu Cerea | `2767` | `10778` | ISUZU CEREA VR |
| `NUO26` | Nuova BSTZ-OMSI Pol. Vobarno | `2764` | `11520` | NUOVA BSTZ-OMSI POL.VOBARNO BS |
| `PAD26` | Padova Volley S.S.D. A R.L. | `2763` | `11617` | PADOVA VOLLEY S.S.D. A R.L. PD |
| `DON26` | Pallavolo Don Felice Colleoni | `2770` | `11689` | PALLAV. DON FELICE COLLEONI BG |
| `ROT26` | Rothoblaas Volano | `2773` | `8471` | ROTHOBLAAS VOLANO TN |
| `VIV26` | Vivienergia Busnago | `2769` | `11615` | VIVIENERGIA BUSNAGO MB |
| `VIC26` | Volksbank Vicenza Volley | `2761` | `10704` | VOLKSBANK VICENZA VOLLEY VI |
| `ACA26` | Volley Academy V&V | `2765` | `11685` | EUROTECH VOLLEY ACADEMY V&V SO |

## Serie A3 femminile — Girone B

| Codice squadra DB | Squadra nel DB | Codice roster `.sq` | ID squadra FIPAV | Denominazione nel calendario FIPAV |
|---|---|---:|---:|---|
| `AZI26` | Azimut Giorgione TV | `2632` | `11488` | AZIMUT GIORGIONE TV |
| `BAN26` | Banca Annia Aduna Women PD | `2630` | `11492` | BANCA ANNIA ADUNA WOMEN PD |
| `COG26` | CO.GE. Vesuvio Oplonti NA | `2636` | `11496` | CO.GE.VESUVIO OPLONTI NA |
| `OLY26` | Olympia di Navigazione RA | `2631` | `11499` | OLYMPIA DI NAVIGAZIONE RA |
| `SMA26` | Smapiù Arena Volley VR | `2633` | `11486` | SMAPIU' ARENA VOLLEY VR |
| `TON26` | Tonno Callipo Calabria VV | `2634` | `11504` | TONNO CALLIPO CALABRIA VV |
| `MDN26` | V&V Modena | `2637` | **DA VERIFICARE** | Possibile corrispondenza: ATLANTIC FLUID TECH MOD. V. MO (`11490`) |
| `ZER26` | Zero5 Castellana Grotte BA | `2635` | `11494` | ZERO5 CASTELLANA GROTTE BA |

## Squadre restituite dal feed FIPAV

Queste sono le denominazioni e gli ID presenti nei calendari scaricati; non le ho abbinate automaticamente alle squadre DB.

### B1 femminile — Girone B

| ID squadra FIPAV | Denominazione ufficiale nel feed | Codice squadra DB da indicare |
|---:|---|---|
| `11513` | BLU TEAM PAVIA UDINE UD | `BLU26` |
| `11688` | BREMBO VOLLEY TEAM BG | `BRE26` |
| `8675` | CORTINA EXPRESS IMOCO TV | `CRT26` |
| `11685` | EUROTECH VOLLEY ACADEMY V&V SO | `ACA26` |
| `10904` | GPS VOLLEY GROUP SCHIO VI | `GPS26` |
| `10945` | IDRAS TORBOLE CASAGLIA BS | `IDR26` |
| `11517` | IPAG VOLLEY NOVENTA VI | `IPA26` |
| `10778` | ISUZU CEREA VR | `ISU26` |
| `11520` | NUOVA BSTZ-OMSI POL.VOBARNO BS | `NUO26` |
| `11617` | PADOVA VOLLEY S.S.D. A R.L. PD | `PAD26` |
| `11689` | PALLAV. DON FELICE COLLEONI BG | `DON26` |
| `8471` | ROTHOBLAAS VOLANO TN | `ROT26` |
| `11615` | VIVIENERGIA BUSNAGO MB | `VIV26` |
| `10704` | VOLKSBANK VICENZA VOLLEY VI | `VIC26` |

### A3 femminile — Girone B

| ID squadra FIPAV | Denominazione ufficiale nel feed | Codice squadra DB da indicare |
|---:|---|---|
| `11490` | ATLANTIC FLUID TECH MOD. V. MO | **Possibile `MDN26`, da verificare** |
| `11488` | AZIMUT GIORGIONE TV | `AZI26` |
| `11492` | BANCA ANNIA ADUNA WOMEN PD | `BAN26` |
| `11496` | CO.GE.VESUVIO OPLONTI NA | `COG26` |
| `11499` | OLYMPIA DI NAVIGAZIONE RA | `OLY26` |
| `11486` | SMAPIU' ARENA VOLLEY VR | `SMA26` |
| `11504` | TONNO CALLIPO CALABRIA VV | `TON26` |
| `11494` | ZERO5 CASTELLANA GROTTE BA | `ZER26` |

## Origine dei dati

- Database squadre: `\\SlaveNology\docker\scoutanalyzer\data\scoutanalyzer.db`.
- Feed calendario [B1B](https://media.myvolley.net/public/json/2026/B1/F/B/calendario.json).
- Feed calendario [A3B](https://media.myvolley.net/public/json/2026/A3/F/B/calendario.json).

