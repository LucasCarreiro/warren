import io
import json
import os
import stat
import struct
import zlib

import pytest
from conftest import RING, drawing, random_maze

from warren import formats
from warren.formats import (
    HEADER,
    MAGIC,
    FormatError,
    detect,
    dumps_binary,
    dumps_json,
    dumps_text,
    format_for_path,
    from_json,
    load,
    load_sample,
    loads_binary,
    loads_json,
    loads_text,
    parse,
    sample_names,
    save,
    to_json,
)
from warren.grid import EAST, MAX_SIDE, SOUTH, Maze, MazeError, Role


def test_text_drawing_matches_the_model(ring):
    assert ring.width == 3 and ring.height == 3
    assert ring.start == (0, 0)
    assert ring.goals == [(2, 2)]
    assert ring.passage_count() == 8
    assert ring.sides((1, 1)) == 0


def test_dumps_text_is_canonical(ring):
    assert dumps_text(ring) == RING.lstrip("\n")


def test_dumps_text_writes_header_comments(ring):
    text = dumps_text(ring, ["made by hand", "second line"])
    assert text.startswith("; made by hand\n; second line\n+---")
    assert loads_text(text) == ring


def test_comments_and_surrounding_blank_lines_are_ignored(ring):
    text = "\n\n; note\n" + RING.strip("\n") + "\n   ; trailing note\n\n"
    assert loads_text(text) == ring


def test_trailing_spaces_and_ragged_lines_are_fine():
    text = "+---+---+\n| S   G |   \n+---+---+"
    maze = loads_text(text)
    assert maze.is_open((0, 0), EAST)


def test_all_glyphs():
    middle = "|" + " ".join([" S ", " G ", " ! ", " $ ", "###", "   "]) + "|"
    assert len(middle) == 25
    maze = loads_text("+---+---+---+---+---+---+\n" + middle + "\n+---+---+---+---+---+---+\n")
    assert [maze.role((0, col)) for col in range(6)] == [
        Role.START,
        Role.GOAL,
        Role.TRAP,
        Role.GEM,
        Role.BLOCK,
        Role.FLOOR,
    ]
    assert not maze.is_open((0, 3), EAST)
    assert not maze.is_open((0, 4), EAST)


def test_single_hash_is_a_block():
    maze = loads_text("+---+---+\n|#  |   |\n+---+---+\n")
    assert maze.role((0, 0)) is Role.BLOCK


def test_open_sides_next_to_blocks_are_ignored():
    maze = loads_text("+---+---+---+\n|    ###    |\n+---+---+---+\n")
    assert maze.passage_count() == 0


def test_lenient_wall_characters():
    maze = loads_text("+===+===+\n@   =   @\n+ = +===+\n@   @   @\n+===+===+\n")
    assert not maze.is_open((0, 0), EAST)
    assert not maze.is_open((0, 0), SOUTH)
    assert maze.is_open((1, 0), EAST) is False


@pytest.mark.parametrize(
    "text, message",
    [
        ("", "no maze"),
        ("; only a comment\n", "no maze"),
        ("+---+\n|   |\n", "odd number of lines"),
        ("+---+\n", "odd number of lines"),
        ("+--+\n|  |\n+--+\n", "4 characters per column"),
        ("+---+\n|   |    x\n+---+\n", "longer than the top border"),
        ("+---+\n| Q |\n+---+\n", "unknown mark 'Q'"),
        ("+---+\n| SG|\n+---+\n", "unknown mark 'SG'"),
        ("+---+\n\n|   |\n+---+\n+---+\n", "blank line"),
    ],
)
def test_text_errors(text, message):
    with pytest.raises(FormatError, match=message):
        loads_text(text)


def test_text_error_reports_line_numbers():
    with pytest.raises(FormatError, match="line 3"):
        loads_text("; header\n+---+\n| ? |\n+---+\n")


def test_oversized_text_maze_is_rejected():
    width = MAX_SIDE + 1
    text = "+" + "---+" * width + "\n|" + "   |" * width + "\n+" + "---+" * width + "\n"
    with pytest.raises(FormatError, match="between 1 and"):
        loads_text(text)


@pytest.mark.parametrize("seed", range(12))
def test_every_format_round_trips(seed):
    maze = random_maze(seed, 6, 5, gems=2)
    maze.set_role((4, 5), Role.BLOCK)
    assert loads_text(dumps_text(maze)) == maze
    assert loads_binary(dumps_binary(maze)) == maze
    assert loads_binary(dumps_binary(maze, compress=False)) == maze
    assert loads_binary(dumps_binary(maze, compress=True)) == maze
    assert loads_json(dumps_json(maze)) == maze


def test_binary_header_layout(ring):
    data = dumps_binary(ring, compress=False)
    magic, version, flags, width, height, checksum = HEADER.unpack_from(data)
    assert magic == MAGIC
    assert (version, flags, width, height) == (1, 0, 3, 3)
    assert len(data) == HEADER.size + 9
    assert checksum == zlib.crc32(data[HEADER.size :])


def test_binary_cell_bits(line):
    body = dumps_binary(line, compress=False)[HEADER.size :]
    assert list(body) == [1 | Role.START << 2, 1, 1, Role.GOAL << 2]


def test_binary_compresses_large_mazes():
    maze = Maze(60, 60)
    maze.open_everything()
    data = dumps_binary(maze)
    assert data[5] & formats.FLAG_ZLIB
    assert len(data) < 3600


def test_binary_skips_compression_when_it_does_not_help(line):
    data = dumps_binary(line)
    assert data[5] == 0


def _raw(body: bytes, width: int, height: int, version: int = 1, flags: int = 0, checksum: int | None = None) -> bytes:
    crc = zlib.crc32(body) if checksum is None else checksum
    return HEADER.pack(MAGIC, version, flags, width, height, crc) + body


@pytest.mark.parametrize(
    "data, message",
    [
        (b"\x8aWR", "too short"),
        (b"MAZE" + bytes(20), "signature"),
        (_raw(bytes(4), 2, 2, version=2), "version 2"),
        (_raw(bytes(4), 2, 2, flags=4), "unknown flags"),
        (_raw(bytes(3), 2, 2), "3 cells, expected 4"),
        (_raw(bytes(4), 2, 2, checksum=1), "checksum"),
        (_raw(bytes([0x80, 0, 0, 0]), 2, 2), "reserved bits"),
        (_raw(bytes([7 << 2, 0, 0, 0]), 2, 2), "unknown role"),
        (_raw(bytes([0, 1, 0, 0]), 2, 2), "outer wall"),
        (_raw(bytes([0, 0, 2, 0]), 2, 2), "outer wall"),
        (_raw(bytes([1, Role.BLOCK << 2, 0, 0]), 2, 2), "blocked"),
        (_raw(b"not zlib", 2, 2, flags=1), "compressed"),
        (_raw(b"", 0, 2), "between 1 and"),
    ],
)
def test_binary_errors(data, message):
    with pytest.raises(FormatError, match=message):
        loads_binary(data)


def test_json_document_shape(ring):
    document = to_json(ring)
    assert document["format"] == "warren"
    assert document["open"] == ["6ac", "505", "3a9"]
    assert document["start"] == [0, 0]
    assert document["goals"] == [[2, 2]]
    assert document["traps"] == [] and document["gems"] == [] and document["blocks"] == []
    assert from_json(document) == ring


def test_json_without_start():
    maze = Maze(2, 1)
    assert to_json(maze)["start"] is None
    assert from_json(to_json(maze)) == maze


def _document(**changes):
    document = to_json(drawing(RING))
    document.update(changes)
    return document


@pytest.mark.parametrize(
    "document, message",
    [
        ([], "must be an object"),
        (_document(format="other"), '"format": "warren"'),
        (_document(version=9), "version 9"),
        (_document(width=0), "between 1 and"),
        (_document(start=[0, 9]), "outside"),
        (_document(start="0,0"), "pair"),
        (_document(start=[True, 0]), "pair"),
        (_document(goals=[[0, 0]]), "already marked as start"),
        (_document(gems="x"), "must be a list"),
        (_document(open=["6ac", "505"]), "list of 3 strings"),
        (_document(open=["6ac", "50", "3a9"]), "3 hex digits"),
        (_document(open=["6ac", "5z5", "3a9"]), "not a hex digit"),
        (_document(open=["eac", "505", "3a9"]), "outer wall"),
        (_document(open=["4ac", "505", "3a9"]), "disagree"),
        (_document(open=["6ac", "5f5", "3a9"]), "disagree"),
        (_document(blocks=[[0, 1]]), "blocked"),
    ],
)
def test_json_errors(document, message):
    with pytest.raises(FormatError, match=message):
        from_json(document)


def test_invalid_json_text():
    with pytest.raises(FormatError, match="invalid JSON"):
        loads_json("{nope")


def test_detect(ring):
    assert detect(dumps_binary(ring)) == "binary"
    assert detect(dumps_json(ring).encode()) == "json"
    assert detect(b"\xef\xbb\xbf" + dumps_json(ring).encode()) == "json"
    assert detect(dumps_text(ring).encode()) == "text"


def test_parse_with_and_without_format(ring):
    for data in (dumps_binary(ring), dumps_json(ring).encode(), dumps_text(ring).encode()):
        assert parse(data) == ring
    assert parse(dumps_text(ring).encode(), "text") == ring
    with pytest.raises(FormatError, match="unknown format"):
        parse(b"x", "yaml")
    with pytest.raises(FormatError, match="neither"):
        parse(b"\xff\xfe\x00", "text")


def test_render_unknown_format(ring):
    with pytest.raises(FormatError, match="unknown format"):
        formats.render(ring, "yaml")


@pytest.mark.parametrize(
    "name, fmt", [("a.txt", "text"), ("a.WRN", "binary"), ("a.json", "json"), ("a", "text"), ("a.maze", "text")]
)
def test_format_for_path(name, fmt):
    assert format_for_path(name) == fmt


@pytest.mark.parametrize("name", ["maze.txt", "maze.wrn", "maze.json", "maze.anything"])
def test_save_and_load(tmp_path, ring, name):
    target = tmp_path / name
    fmt = save(ring, target, header=["note"])
    assert fmt == format_for_path(name)
    assert load(target) == ring
    assert [item.name for item in tmp_path.iterdir()] == [name]


def test_saved_files_get_normal_permissions(tmp_path, ring):
    mask = os.umask(0o022)
    try:
        target = tmp_path / "maze.txt"
        save(ring, target)
        assert stat.S_IMODE(target.stat().st_mode) == 0o644
        target.chmod(0o600)
        save(ring, target)
        assert stat.S_IMODE(target.stat().st_mode) == 0o600
    finally:
        os.umask(mask)


def test_save_with_explicit_format(tmp_path, ring):
    target = tmp_path / "maze.txt"
    save(ring, target, "binary")
    assert target.read_bytes().startswith(MAGIC)


def test_save_into_missing_folder(tmp_path, ring):
    with pytest.raises(MazeError, match="does not exist"):
        save(ring, tmp_path / "nope" / "maze.txt")


def test_save_replaces_existing_file(tmp_path, ring, line):
    target = tmp_path / "maze.txt"
    save(ring, target)
    save(line, target)
    assert load(target) == line


def test_load_errors(tmp_path):
    with pytest.raises(MazeError, match="no such file"):
        load(tmp_path / "missing.txt")
    with pytest.raises(MazeError, match="folder"):
        load(tmp_path)
    broken = tmp_path / "broken.txt"
    broken.write_text("+---+\n| Q |\n+---+\n")
    with pytest.raises(FormatError, match="broken.txt: line 2"):
        load(broken)


def test_load_from_stdin(monkeypatch, ring):
    fake = io.TextIOWrapper(io.BytesIO(dumps_binary(ring)))
    monkeypatch.setattr("sys.stdin", fake)
    assert load("-") == ring


def test_samples_are_listed_and_valid():
    names = sample_names()
    assert names == ["classic", "courtyard", "garden", "island", "tiny"]
    for name in names:
        maze = load_sample(name)
        assert maze.start is not None
        assert maze.goals
        assert load(f"@{name}") == maze


def test_unknown_sample():
    with pytest.raises(MazeError, match="no built-in maze called 'nope'"):
        load("@nope")


def test_json_file_is_pretty(tmp_path, ring):
    target = tmp_path / "ring.json"
    save(ring, target)
    assert json.loads(target.read_text())["width"] == 3
    assert target.read_text().count("\n") > 5


def test_header_struct_size():
    assert HEADER.size == struct.calcsize(">4sBBHHI") == 14
