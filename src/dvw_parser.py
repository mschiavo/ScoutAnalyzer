import os
import re
from typing import Dict, List, Any, Optional

class DVWParser:
    """Parser puro per file Data Volley (.dvw).
    Estrae sezioni, metadati match, squadre, giocatori e decodifica le righe play-by-play
    eseguendo una validazione sintattica immediata su ciascun codice.
    """
    VALID_SKILLS = set("SREABDFsreabdf")
    VALID_EVALUATIONS = set("#+!-!/=")

    def __init__(self, file_path: str):
        self.file_path = file_path
        self.sections: Dict[str, List[str]] = {}
        self.match_info: Dict[str, Any] = {}
        self.teams: Dict[str, Any] = {}
        self.sets_info: List[Dict[str, Any]] = []
        self.players_home: List[Dict[str, Any]] = []
        self.players_visiting: List[Dict[str, Any]] = []
        self.scout_events: List[Dict[str, Any]] = []
        self.attack_combinations: Dict[str, Any] = {"rows": [], "fingerprint": None}
        self.setter_calls: Dict[str, Any] = {"rows": [], "fingerprint": None}

    def parse(self) -> Dict[str, Any]:
        if not os.path.exists(self.file_path):
            raise FileNotFoundError(f"File non trovato: {self.file_path}")

        try:
            with open(self.file_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
        except UnicodeDecodeError:
            with open(self.file_path, 'r', encoding='latin-1') as f:
                lines = f.readlines()

        current_section = None
        for line in lines:
            line_content = line.rstrip("\r\n")
            line_str = line_content.strip()
            if not line_str:
                continue

            if line_str.startswith('[') and line_str.endswith(']'):
                current_section = line_str[1:-1].upper()
                self.sections[current_section] = []
            elif current_section:
                self.sections[current_section].append(line_content if current_section in ("3ATTACKCOMBINATION", "3SETTERCALL") else line_str)

        self._parse_match()
        self._parse_teams()
        self._parse_sets()
        self._parse_players()
        self._parse_scout()
        from src.dvw_tables import parse_definition_rows
        self.attack_combinations = parse_definition_rows(self.sections.get("3ATTACKCOMBINATION", []))
        self.setter_calls = parse_definition_rows(self.sections.get("3SETTERCALL", []))
        self._attach_definition_provenance()

        return {
            "match_info": self.match_info,
            "teams": self.teams,
            "sets": self.sets_info,
            "players_home": self.players_home,
            "players_visiting": self.players_visiting,
            "events": self.scout_events,
            "attack_combinations": self.attack_combinations,
            "setter_calls": self.setter_calls,
            "scout_lines_count": len(self.scout_events)
        }

    def _parse_match(self):
        match_lines = self.sections.get("3MATCH", self.sections.get("MATCH", []))
        if match_lines:
            parts = match_lines[0].split(';')
            date_str = parts[0] if len(parts) > 0 else ""
            time_str = parts[1] if len(parts) > 1 else ""
            season = parts[2] if len(parts) > 2 else ""
            league = parts[3] if len(parts) > 3 else ""

            iso_date = date_str
            if '/' in date_str:
                d_parts = date_str.split('/')
                if len(d_parts) == 3:
                    iso_date = f"{d_parts[2]}-{d_parts[1]}-{d_parts[0]}"

            base_filename = os.path.basename(self.file_path)
            match_code = os.path.splitext(base_filename)[0]

            self.match_info = {
                "match_code": match_code,
                "date": iso_date,
                "time": time_str,
                "season": season,
                "league": league
            }

    def _parse_teams(self):
        teams_data = self.sections.get("3TEAMS", self.sections.get("TEAMS", []))
        if len(teams_data) >= 2:
            self.teams = {
                "home_code": teams_data[0].split(';')[0].strip() if ';' in teams_data[0] else teams_data[0].strip(),
                "home_name": teams_data[0].split(';')[1].strip() if ';' in teams_data[0] and len(teams_data[0].split(';')) > 1 else teams_data[0].strip(),
                "away_code": teams_data[1].split(';')[0].strip() if ';' in teams_data[1] else teams_data[1].strip(),
                "away_name": teams_data[1].split(';')[1].strip() if ';' in teams_data[1] and len(teams_data[1].split(';')) > 1 else teams_data[1].strip(),
            }

    def _parse_sets(self):
        sets_data = self.sections.get("3SET", self.sections.get("SET", []))
        self.sets_info = []
        for idx, line in enumerate(sets_data):
            parts = line.split(';')
            if not parts or not parts[0]:
                continue
            set_num = idx + 1
            final_score_str = parts[4] if len(parts) > 4 else ""
            duration = int(parts[5]) if len(parts) > 5 and parts[5].strip().isdigit() else None

            home_score = 0
            away_score = 0
            winning_team = None

            if '-' in final_score_str:
                s_parts = final_score_str.split('-')
                try:
                    home_score = int(s_parts[0].strip())
                    away_score = int(s_parts[1].strip())
                    if home_score > away_score:
                        winning_team = '*'
                    elif away_score > home_score:
                        winning_team = 'a'
                except ValueError:
                    pass

            if home_score > 0 or away_score > 0:
                self.sets_info.append({
                    "set_number": set_num,
                    "home_score": home_score,
                    "away_score": away_score,
                    "duration_minutes": duration,
                    "winning_team": winning_team
                })

    def _parse_players(self):
        self.players_home = []
        self.players_visiting = []
        home_keys = [k for k in self.sections.keys() if "PLAYER" in k and ("-H" in k or "HOME" in k or k.endswith("H"))]
        vis_keys = [k for k in self.sections.keys() if "PLAYER" in k and ("-V" in k or "VISIT" in k or "-A" in k or k.endswith("V") or k.endswith("A"))]

        if home_keys:
            for line in self.sections.get(home_keys[0], []):
                parts = line.split(';')
                if len(parts) >= 10:
                    shirt_num = parts[1].strip() if len(parts) > 1 else ""
                    name = f"{parts[9].strip()} {parts[10].strip()}".strip() if len(parts) > 10 else parts[9].strip()
                    code = parts[8].strip() if len(parts) > 8 and parts[8].strip() else f"H_{shirt_num}"
                    is_libero = (len(parts) > 12 and parts[12].strip().upper() == "L") or (len(parts) > 13 and parts[13].strip() == "1")
                    role_code = parts[13].strip() if len(parts) > 13 and parts[13].strip() else ("1" if is_libero else None)
                    if shirt_num:
                        self.players_home.append({
                            "number": shirt_num,
                            "name": name,
                            "last_name": parts[9].strip(),
                            "first_name": parts[10].strip() if len(parts) > 10 else "",
                            "code": code,
                            "code_from_file": bool(parts[8].strip()),
                            "is_libero": is_libero,
                            "role_code": role_code
                        })

        if vis_keys:
            for line in self.sections.get(vis_keys[0], []):
                parts = line.split(';')
                if len(parts) >= 10:
                    shirt_num = parts[1].strip() if len(parts) > 1 else ""
                    name = f"{parts[9].strip()} {parts[10].strip()}".strip() if len(parts) > 10 else parts[9].strip()
                    code = parts[8].strip() if len(parts) > 8 and parts[8].strip() else f"V_{shirt_num}"
                    is_libero = (len(parts) > 12 and parts[12].strip().upper() == "L") or (len(parts) > 13 and parts[13].strip() == "1")
                    role_code = parts[13].strip() if len(parts) > 13 and parts[13].strip() else ("1" if is_libero else None)
                    if shirt_num:
                        self.players_visiting.append({
                            "number": shirt_num,
                            "name": name,
                            "last_name": parts[9].strip(),
                            "first_name": parts[10].strip() if len(parts) > 10 else "",
                            "code": code,
                            "code_from_file": bool(parts[8].strip()),
                            "is_libero": is_libero,
                            "role_code": role_code
                        })

    def _parse_scout_line(self, line: str, event_index: int, current_set: int) -> Dict[str, Any]:
        """Scompone e valida sintatticamente la riga scout."""
        parts = line.split(';')
        code = parts[0].strip() if parts else ""

        # Colonne posizionali registrate da Data Volley
        # parts[7] è l'orario dello scout, parts[12] il tempo video in secondi.
        col_set = int(parts[8]) if len(parts) > 8 and parts[8].isdigit() else current_set
        home_setter_pos = int(parts[9]) if len(parts) > 9 and parts[9].isdigit() else None
        away_setter_pos = int(parts[10]) if len(parts) > 10 and parts[10].isdigit() else None
        video_file_number = int(parts[11]) if len(parts) > 11 and parts[11].isdigit() else None
        video_frame = int(parts[12].strip()) if len(parts) > 12 and parts[12].strip().isdigit() else None
        scout_entry_time = parts[7].strip() if len(parts) > 7 and parts[7].strip() else None

        home_lineup = None
        away_lineup = None
        if len(parts) >= 26:
            try:
                h_cands = [int(p) if p.isdigit() else None for p in parts[14:20]]
                a_cands = [int(p) if p.isdigit() else None for p in parts[20:26]]
                if any(x is not None for x in h_cands):
                    home_lineup = h_cands
                if any(x is not None for x in a_cands):
                    away_lineup = a_cands
            except Exception:
                pass

        lineup_info = {
            "home_pos": home_lineup,
            "away_pos": away_lineup
        }

        if not code:
            return {
                "event_index": event_index,
                "set_number": col_set,
                "team_code": "*",
                "extended_code": "",
                "is_skill": False,
                "is_valid": 1,
                "error_note": None,
                "home_setter_pos": home_setter_pos,
                "away_setter_pos": away_setter_pos,
                "home_lineup": home_lineup,
                "away_lineup": away_lineup,
                "video_frame": video_frame,
                "lineup": lineup_info
            }

        # --- A. MARCATORI DI FINE SET (**1set, **2set..., talvolta **1) ---
        set_end_match = re.fullmatch(r"\*\*(\d+)(?:SET)?", code, re.IGNORECASE)
        if set_end_match:
            # La colonna posizionale di Data Volley può già indicare il set
            # successivo. Il marker, invece, chiude il set scritto nel codice.
            ended_set = int(set_end_match.group(1))
            return {
                "event_index": event_index,
                "set_number": ended_set,
                "team_code": "*",
                "extended_code": code,
                "is_skill": False,
                "is_system": True,
                "is_valid": 1,
                "error_note": None,
                "home_setter_pos": home_setter_pos,
                "away_setter_pos": away_setter_pos,
                "home_lineup": home_lineup,
                "away_lineup": away_lineup,
                "video_frame": video_frame,
                "video_file_number": video_file_number,
                "scout_entry_time": scout_entry_time,
                "lineup": lineup_info
            }

        # --- B. NOTE DELLO SCOUTMAN (>...) ---
        if code.startswith(">"):
            return {
                "event_index": event_index,
                "set_number": col_set,
                "team_code": "*",
                "extended_code": code,
                "is_skill": False,
                "is_system": True,
                "is_valid": 1,
                "error_note": None,
                "home_setter_pos": home_setter_pos,
                "away_setter_pos": away_setter_pos,
                "home_lineup": home_lineup,
                "away_lineup": away_lineup,
                "video_frame": video_frame,
                "video_file_number": video_file_number,
                "scout_entry_time": scout_entry_time,
                "lineup": lineup_info
            }

        team_char = code[0]
        if team_char not in ('*', 'a', 'A'):
            # Riga sintatticamente malformata
            return {
                "event_index": event_index,
                "set_number": col_set,
                "team_code": team_char,
                "extended_code": code,
                "is_skill": False,
                "is_system": False,
                "is_valid": 0,
                "error_note": f"Prefisso squadra non valido: '{team_char}'",
                "home_setter_pos": home_setter_pos,
                "away_setter_pos": away_setter_pos,
                "home_lineup": home_lineup,
                "away_lineup": away_lineup,
                "video_frame": video_frame,
                "video_file_number": video_file_number,
                "scout_entry_time": scout_entry_time,
                "lineup": lineup_info
            }

        # Normalizza prefisso ospite 'A' -> 'a'
        team_char = 'a' if team_char in ('a', 'A') else '*'
        sub_code = code[1:]

        # --- C. CODICI SPECIALI DI SISTEMA (*P, aP, *z, az, *c, ac, *p, ap, *T, aT, *$$) ---
        is_system = False
        if (
            '>LUP' in code.upper() or
            sub_code.startswith("$$&") or
            (len(sub_code) >= 2 and sub_code[0] in ('p', 'P') and ':' in sub_code) or
            (len(sub_code) >= 2 and sub_code[0] in ('c', 'C') and (':' in sub_code or '.' in sub_code)) or
            (len(sub_code) >= 2 and sub_code[0] in ('z', 'Z') and sub_code[1].isdigit()) or
            (len(sub_code) >= 2 and sub_code[0] in ('P', 'p') and sub_code[1:].isdigit()) or
            (len(sub_code) == 1 and sub_code in ('T', 't', 'C', 'c'))
        ):
            is_system = True
            return {
                "event_index": event_index,
                "set_number": col_set,
                "team_code": team_char,
                "shirt_number": None,
                "skill": None,
                "skill_type": None,
                "evaluation": None,
                "combo_code": None,
                "target_attacker": None,
                "start_zone": None,
                "end_zone": None,
                "end_subzone": None,
                "extended_code": code,
                "is_skill": False,
                "is_system": True,
                "is_valid": 1,
                "error_note": None,
                "home_setter_pos": home_setter_pos,
                "away_setter_pos": away_setter_pos,
                "home_lineup": home_lineup,
                "away_lineup": away_lineup,
                "video_frame": video_frame,
                "video_file_number": video_file_number,
                "scout_entry_time": scout_entry_time,
                "lineup": lineup_info
            }

        # --- D. CODICE DI GIOCO ORDINARIO (Skill Event) ---
        # Formato posizionale: Team(1) + Maglia(1-2) + Skill(1) + Tipo(Opzionale 1) + Valutazione(1) + Estensione...
        m = re.match(r"^([*aA])(\d{1,2})([SRABDEFBsrabdefb])([A-Za-z0-9 ]?)([#\+!\-/\=])(.*)$", code)
        if m:
            shirt_number = int(m.group(2))
            # Il fondamentale è il carattere subito dopo la maglia: in *01ET+~~F
            # è E (alzata). La F nell'estensione indica Front, direzione posto 4;
            # non va confusa con il fondamentale F (freeball).
            skill = m.group(3).upper()
            skill_type = m.group(4).strip() if m.group(4) and m.group(4).strip() else None
            evaluation = m.group(5)
            extended = m.group(6)

            combo_code = None
            target_attacker = None
            start_zone = None
            end_zone = None
            end_subzone = None

            # Combinazione d'attacco / palleggiatore (es. K1, X6, CF, KM)
            combo_match = re.match(r"^([A-Za-z0-9]{2})", extended)
            if combo_match and not extended.startswith("~"):
                combo_code = combo_match.group(1)
                remaining = extended[2:]
            else:
                remaining = extended

            # Zone (partenza, arrivo) e sottozona (A, B, C, D)
            # 1. Due cifre consecutive: es. 58B
            zone_match = re.search(r"([1-9])([1-9])([ABCDabcd])?", remaining)
            # 2. Due cifre separate da segnaposti tilde: es. ~~~~4~~2
            zone_sep_match = re.search(r"([1-9])~+([1-9])([ABCDabcd])?", remaining)

            if zone_match:
                start_zone = int(zone_match.group(1))
                end_zone = int(zone_match.group(2))
                if zone_match.group(3):
                    end_subzone = zone_match.group(3).upper()
            elif zone_sep_match:
                start_zone = int(zone_sep_match.group(1))
                end_zone = int(zone_sep_match.group(2))
                if zone_sep_match.group(3):
                    end_subzone = zone_sep_match.group(3).upper()
            else:
                # A lone digit is a start zone only in the positional start field.
                # A later digit may describe the destination; never promote it.
                single_zone = re.match(r"^~{4}([1-9])(?:~|$)", remaining)
                if single_zone:
                    start_zone = int(single_zone.group(1))

            return {
                "event_index": event_index,
                "set_number": col_set,
                "team_code": team_char,
                "shirt_number": shirt_number,
                "skill": skill,
                "skill_type": skill_type,
                "evaluation": evaluation,
                "combo_code": combo_code,
                "target_attacker": target_attacker,
                "start_zone": start_zone,
                "end_zone": end_zone,
                "end_subzone": end_subzone,
                "extended_code": code,
                "is_skill": True,
                "is_system": False,
                "is_valid": 1,
                "error_note": None,
                "home_setter_pos": home_setter_pos,
                "away_setter_pos": away_setter_pos,
                "home_lineup": home_lineup,
                "away_lineup": away_lineup,
                "video_frame": video_frame,
                "video_file_number": video_file_number,
                "scout_entry_time": scout_entry_time,
                "lineup": lineup_info
            }
        else:
            # Codice non riconosciuto sintatticamente
            return {
                "event_index": event_index,
                "set_number": col_set,
                "team_code": team_char,
                "shirt_number": None,
                "skill": None,
                "skill_type": None,
                "evaluation": None,
                "combo_code": None,
                "target_attacker": None,
                "start_zone": None,
                "end_zone": None,
                "end_subzone": None,
                "extended_code": code,
                "is_skill": False,
                "is_system": False,
                "is_valid": 0,
                "error_note": f"Sintassi codice scout non riconosciuta: '{code}'",
                "home_setter_pos": home_setter_pos,
                "away_setter_pos": away_setter_pos,
                "home_lineup": home_lineup,
                "away_lineup": away_lineup,
                "video_frame": video_frame,
                "lineup": lineup_info
            }

    def _parse_scout(self):
        self.scout_events = []
        scout_lines = self.sections.get("3SCOUT", self.sections.get("SCOUT3", self.sections.get("SCOUT", [])))
        current_set = 1
        pending_set_start = None

        set_start_patterns = (
            re.compile(r"^\*P\d+>LUP$", re.IGNORECASE),
            re.compile(r"^\*z\d+>LUP$", re.IGNORECASE),
            re.compile(r"^aP\d+>LUP$", re.IGNORECASE),
            re.compile(r"^az\d+>LUP$", re.IGNORECASE),
        )

        def is_set_start(index: int, set_number: int) -> bool:
            """Riconosce le quattro righe Data Volley che iniziano il sestetto."""
            if index + len(set_start_patterns) > len(scout_lines):
                return False
            for offset, pattern in enumerate(set_start_patterns):
                parts = scout_lines[index + offset].split(";")
                code = parts[0].strip() if parts else ""
                if not pattern.fullmatch(code):
                    return False
                # Se il file valorizza la colonna set, deve concordare col set atteso.
                if len(parts) > 8 and parts[8].isdigit() and int(parts[8]) != set_number:
                    return False
            return True

        for idx, line in enumerate(scout_lines, start=1):
            if line:
                if pending_set_start is not None and is_set_start(idx - 1, pending_set_start):
                    current_set = pending_set_start
                    pending_set_start = None

                event = self._parse_scout_line(line, idx, current_set)
                code = event["extended_code"]
                set_end_match = re.fullmatch(r"\*\*(\d+)(?:SET)?", code, re.IGNORECASE)
                if set_end_match:
                    # **Nset chiude N. La colonna posizionale può già contenere
                    # N+1, ma il set nuovo parte solo con le quattro righe iniziali.
                    ended_set = int(set_end_match.group(1))
                    event["set_number"] = ended_set
                    current_set = ended_set
                    pending_set_start = ended_set + 1
                elif pending_set_start is not None:
                    # Note o righe di coda tra marker e sestetto restano nel set chiuso.
                    event["set_number"] = current_set
                self.scout_events.append(event)

    def _attach_definition_provenance(self):
        """Link source table definitions to event codes without altering raw DVW codes."""
        attack = {}
        for row in self.attack_combinations["rows"]:
            attack.setdefault(row["code"], set()).add(row["definition_hash"])
        setter = {}
        for row in self.setter_calls["rows"]:
            setter.setdefault(row["code"], set()).add(row["definition_hash"])
        for event in self.scout_events:
            combo = event.get("combo_code")
            definitions = attack.get(combo, set())
            event["combo_definition_hash"] = next(iter(definitions)) if len(definitions) == 1 else None
            event["setter_call_code"] = None
            event["setter_call_definition_hash"] = None
            if event.get("skill") == "E" and combo:
                # Setter call is encoded in the extension of a set event, not an attack combination.
                event["setter_call_code"] = combo
                candidates = setter.get(combo, set())
                event["setter_call_definition_hash"] = next(iter(candidates)) if len(candidates) == 1 else None
