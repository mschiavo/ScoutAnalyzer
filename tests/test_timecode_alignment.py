from src.timecode_alignment import analyze_alignment, rewrite_dvw_timecodes


def _build_synthetic_dvw(scout_lines: list[str], newline: str = "\n") -> bytes:
    lines = [
        "[3MATCH]",
        "01/10/2026;18.00.00;2026-2027;B1F;",
        "[3TEAMS]",
        "VIC26;Vicenza",
        "CRT26;Cortina",
        "[3SET]",
        "1;1;0;0;25-20;24",
        "[3SCOUT]",
        *scout_lines,
    ]
    return (newline.join(lines) + newline).encode("utf-8")


def _scout_line(code: str, video_frame: str, trailing: str = "TAIL") -> str:
    # 14 semicolon-separated columns; index 12 is video_frame.
    cols = [
        code, "", "", "", "", "", "",
        "18.00.01", "1", "1", "1", "1", video_frame, trailing,
    ]
    return ";".join(cols)


def test_analyze_alignment_and_rewrite_only_column_12():
    scout_lines = [
        _scout_line("*01SM+", "100", "KEEP_S"),
        _scout_line("a02RM#", "115", "KEEP_R"),
        _scout_line("a03ET+", "130", "KEEP_E"),
        _scout_line("a04AT#", "150", "KEEP_A"),
        _scout_line("*05BM+", "165", "KEEP_B"),
        _scout_line("*06DM+", "180", "KEEP_D"),
    ]
    raw = _build_synthetic_dvw(scout_lines, newline="\r\n")

    result = analyze_alignment(raw)
    rows = result["rows"]
    assert len(rows) == 6

    # Serve (100) anchors Reception and Set; Set's original frame (130) anchors Attack, Block, Defense.
    assert [row["new_timecode"] for row in rows] == [100, 100, 100, 130, 130, 130]
    assert result["changed_timecodes"] == {2: 100, 3: 100, 4: 130, 5: 130, 6: 130}

    rewritten = rewrite_dvw_timecodes(raw, result["changed_timecodes"])
    rewritten_text = rewritten.decode("utf-8")
    assert "\r\n" in rewritten_text

    rewritten_lines = rewritten_text.splitlines()
    original_lines = raw.decode("utf-8").splitlines()

    # Non-scout header lines are untouched.
    assert rewritten_lines[:8] == original_lines[:8]

    # Only column 12 changes on scout lines.
    expected_frames = ["100", "100", "100", "130", "130", "130"]
    for idx, expected_frame in enumerate(expected_frames):
        orig_cols = original_lines[8 + idx].split(";")
        new_cols = rewritten_lines[8 + idx].split(";")
        assert len(new_cols) == len(orig_cols)
        assert new_cols[12] == expected_frame
        assert new_cols[:12] == orig_cols[:12]
        assert new_cols[13:] == orig_cols[13:]


def test_analyze_alignment_respects_settings_and_missing_frames():
    scout_lines = [
        _scout_line("*01SM+", "", "KEEP_S"),
        _scout_line("a02RM#", "115", "KEEP_R"),
        _scout_line("a03ET+", "130", "KEEP_E"),
        _scout_line("a04AT#", "150", "KEEP_A"),
    ]
    raw = _build_synthetic_dvw(scout_lines)

    # Missing anchor frame on S does not overwrite R/E; E (130) still aligns A.
    result = analyze_alignment(raw, settings={"serve_reception_set_enabled": True})
    assert [row["new_timecode"] for row in result["rows"]] == [None, 115, 130, 130]
    assert result["changed_timecodes"] == {4: 130}

    # Disabling both rules leaves all timecodes untouched.
    disabled = analyze_alignment(
        raw,
        settings={
            "serve_reception_set_enabled": False,
            "set_attack_block_defense_enabled": False,
        },
    )
    assert disabled["changed_timecodes"] == {}


def test_rewrite_dvw_timecodes_preserves_whitespace_and_handles_no_scout():
    scout_lines = [_scout_line("*01SM+", " 100 ", "KEEP")]
    raw = _build_synthetic_dvw(scout_lines)

    rewritten = rewrite_dvw_timecodes(raw, {1: 250}).decode("utf-8")
    scout_cols = rewritten.splitlines()[-1].split(";")
    assert scout_cols[12] == " 250 "

    no_scout = b"[3MATCH]\n01/10/2026;18.00.00;2026-2027;B1F;\n"
    assert rewrite_dvw_timecodes(no_scout, {1: 250}) == no_scout
