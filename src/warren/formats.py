from __future__ import annotations

import json
import os
import re
import stat
import struct
import sys
import tempfile
import zlib
from collections.abc import Iterable
from importlib import resources
from pathlib import Path

from warren.grid import EAST, NORTH, OPPOSITE, SOUTH, WEST, Cell, Maze, MazeError, Role, check_size

GLYPHS = {
    Role.FLOOR: " ",
    Role.START: "S",
    Role.GOAL: "G",
    Role.TRAP: "!",
    Role.GEM: "$",
    Role.BLOCK: "#",
}
ROLE_BY_GLYPH = {glyph: role for role, glyph in GLYPHS.items() if role is not Role.FLOOR}

MAGIC = b"\x8aWRN"
VERSION = 1
FLAG_ZLIB = 1
HEADER = struct.Struct(">4sBBHHI")
EAST_BIT = 1
SOUTH_BIT = 2
ROLE_SHIFT = 2
ROLE_MASK = 0b111

FORMATS = ("text", "binary", "json")
EXTENSIONS = {".txt": "text", ".wrn": "binary", ".json": "json"}
PAIR_PATTERN = re.compile(r"\[\s+(-?\d+),\s+(-?\d+)\s+\]")
JSON_ROLE_KEYS = (("traps", Role.TRAP), ("gems", Role.GEM), ("blocks", Role.BLOCK))


class FormatError(MazeError):
    pass


def dumps_text(maze: Maze, header: Iterable[str] = ()) -> str:
    lines = [f"; {note}".rstrip() for note in header]
    for row in range(maze.height):
        top = []
        middle = []
        for col in range(maze.width):
            cell = (row, col)
            top.append("+" + ("   " if maze.is_open(cell, NORTH) else "---"))
            role = maze.role(cell)
            content = "###" if role is Role.BLOCK else f" {GLYPHS[role]} "
            middle.append((" " if maze.is_open(cell, WEST) else "|") + content)
        lines.append("".join(top) + "+")
        lines.append("".join(middle) + "|")
    lines.append("+---" * maze.width + "+")
    return "\n".join(lines) + "\n"


def loads_text(text: str) -> Maze:
    numbered = []
    for number, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith(";"):
            continue
        numbered.append((number, line.rstrip()))
    while numbered and not numbered[0][1]:
        numbered.pop(0)
    while numbered and not numbered[-1][1]:
        numbered.pop()
    if not numbered:
        raise FormatError("the text has no maze in it")
    for number, line in numbered:
        if not line:
            raise FormatError(f"line {number}: blank line inside the maze")
    if len(numbered) < 3 or len(numbered) % 2 == 0:
        raise FormatError(
            f"a maze drawing needs an odd number of lines (two per row plus the bottom border), got {len(numbered)}"
        )
    top_number, top = numbered[0]
    if len(top) < 5 or (len(top) - 1) % 4:
        raise FormatError(
            f"line {top_number}: the top border must be 4 characters per column plus one, like '+---+---+'"
        )
    width = (len(top) - 1) // 4
    height = (len(numbered) - 1) // 2
    try:
        check_size(width, height)
    except MazeError as error:
        raise FormatError(str(error)) from None
    rows = []
    for number, line in numbered:
        if len(line) > len(top):
            raise FormatError(f"line {number}: longer than the top border ({len(line)} > {len(top)} characters)")
        rows.append((number, line.ljust(len(top))))
    maze = Maze(width, height)
    for row in range(height):
        number, line = rows[2 * row + 1]
        for col in range(width):
            content = line[4 * col + 1 : 4 * col + 4].strip()
            if not content:
                continue
            if set(content) == {"#"}:
                maze.set_role((row, col), Role.BLOCK)
                continue
            role = ROLE_BY_GLYPH.get(content)
            if role is None:
                known = ", ".join(f"'{glyph}' {role.label}" for glyph, role in ROLE_BY_GLYPH.items())
                place = f"row {row}, column {col}"
                raise FormatError(f"line {number}: unknown mark '{content}' in {place} (use {known} or leave it blank)")
            maze.set_role((row, col), role)
    for row in range(height):
        _, wall_line = rows[2 * row]
        _, cell_line = rows[2 * row + 1]
        for col in range(width):
            cell = (row, col)
            if not maze.is_passable(cell):
                continue
            if row > 0 and not wall_line[4 * col + 1 : 4 * col + 4].strip() and maze.is_passable((row - 1, col)):
                maze.carve(cell, NORTH)
            if col > 0 and cell_line[4 * col] == " " and maze.is_passable((row, col - 1)):
                maze.carve(cell, WEST)
    return maze


def dumps_binary(maze: Maze, compress: bool | None = None) -> bytes:
    body = bytearray(maze.size)
    for index, cell in enumerate(maze.cells()):
        value = int(maze.role(cell)) << ROLE_SHIFT
        if maze.is_open(cell, EAST):
            value |= EAST_BIT
        if maze.is_open(cell, SOUTH):
            value |= SOUTH_BIT
        body[index] = value
    checksum = zlib.crc32(body)
    payload = bytes(body)
    flags = 0
    if compress is not False:
        packed = zlib.compress(payload, 9)
        if compress or len(packed) < len(payload):
            payload = packed
            flags |= FLAG_ZLIB
    return HEADER.pack(MAGIC, VERSION, flags, maze.width, maze.height, checksum) + payload


def loads_binary(data: bytes) -> Maze:
    if len(data) < HEADER.size:
        raise FormatError(f"binary maze is too short: {len(data)} bytes, the header alone needs {HEADER.size}")
    magic, version, flags, width, height, checksum = HEADER.unpack_from(data)
    if magic != MAGIC:
        raise FormatError("not a binary maze: the file does not start with the expected signature")
    if version != VERSION:
        raise FormatError(
            f"binary maze format version {version} is not supported (this program reads version {VERSION})"
        )
    if flags & ~FLAG_ZLIB:
        raise FormatError(f"binary maze uses unknown flags {flags:#04x}")
    try:
        check_size(width, height)
    except MazeError as error:
        raise FormatError(str(error)) from None
    payload = data[HEADER.size :]
    if flags & FLAG_ZLIB:
        try:
            payload = zlib.decompress(payload)
        except zlib.error:
            raise FormatError("binary maze body is not valid compressed data") from None
    if len(payload) != width * height:
        raise FormatError(f"binary maze body has {len(payload)} cells, expected {width * height} for {width}x{height}")
    if zlib.crc32(payload) != checksum:
        raise FormatError("binary maze checksum does not match: the file is damaged")
    maze = Maze(width, height)
    for index, value in enumerate(payload):
        cell = divmod(index, width)
        if value >> (ROLE_SHIFT + 3):
            raise FormatError(f"cell {cell} uses reserved bits")
        role_value = (value >> ROLE_SHIFT) & ROLE_MASK
        if role_value > max(Role):
            raise FormatError(f"cell {cell} has an unknown role number {role_value}")
        maze.set_role(cell, Role(role_value))
    for index, value in enumerate(payload):
        cell = divmod(index, width)
        for bit, direction in ((EAST_BIT, EAST), (SOUTH_BIT, SOUTH)):
            if not value & bit:
                continue
            try:
                maze.carve(cell, direction)
            except MazeError as error:
                raise FormatError(f"damaged passage: {error}") from None
    return maze


def to_json(maze: Maze) -> dict:
    return {
        "format": "warren",
        "version": VERSION,
        "width": maze.width,
        "height": maze.height,
        "open": ["".join(f"{maze.sides((row, col)):x}" for col in range(maze.width)) for row in range(maze.height)],
        "start": list(maze.start) if maze.start else None,
        "goals": [list(cell) for cell in maze.goals],
        **{key: [list(cell) for cell in maze.find(role)] for key, role in JSON_ROLE_KEYS},
    }


def pretty_json(data: object) -> str:
    return PAIR_PATTERN.sub(r"[\1, \2]", json.dumps(data, indent=2)) + "\n"


def dumps_json(maze: Maze) -> str:
    return pretty_json(to_json(maze))


def _json_cell(maze: Maze, value: object, what: str) -> Cell:
    if (
        not isinstance(value, list)
        or len(value) != 2
        or not all(isinstance(part, int) and not isinstance(part, bool) for part in value)
    ):
        raise FormatError(f"{what} must be a [row, column] pair, got {value!r}")
    cell = (value[0], value[1])
    if cell not in maze:
        raise FormatError(f"{what} {list(cell)} is outside the {maze.width}x{maze.height} grid")
    return cell


def from_json(document: object) -> Maze:
    if not isinstance(document, dict):
        raise FormatError("a JSON maze must be an object")
    if document.get("format") != "warren":
        raise FormatError('a JSON maze needs "format": "warren"')
    if document.get("version") != VERSION:
        raise FormatError(f"JSON maze version {document.get('version')!r} is not supported")
    width = document.get("width")
    height = document.get("height")
    try:
        check_size(width, height)
    except MazeError as error:
        raise FormatError(str(error)) from None
    maze = Maze(width, height)
    marked: dict[Cell, str] = {}

    def mark(cell: Cell, role: Role, what: str) -> None:
        if cell in marked:
            raise FormatError(f"{what} {list(cell)} is already marked as {marked[cell]}")
        marked[cell] = role.label
        maze.set_role(cell, role)

    start = document.get("start")
    if start is not None:
        mark(_json_cell(maze, start, "start"), Role.START, "start")
    for key, role in (("goals", Role.GOAL), *JSON_ROLE_KEYS):
        values = document.get(key, [])
        if not isinstance(values, list):
            raise FormatError(f'"{key}" must be a list of [row, column] pairs')
        for value in values:
            mark(_json_cell(maze, value, key[:-1]), role, key[:-1])
    rows = document.get("open")
    if not isinstance(rows, list) or len(rows) != height:
        raise FormatError(f'"open" must be a list of {height} strings, one per row')
    masks = []
    for row, text in enumerate(rows):
        if not isinstance(text, str) or len(text) != width:
            raise FormatError(f'"open" row {row} must be a string of {width} hex digits')
        try:
            masks.append([int(digit, 16) for digit in text])
        except ValueError:
            raise FormatError(f'"open" row {row} has a character that is not a hex digit') from None
    for row in range(height):
        for col in range(width):
            cell = (row, col)
            mask = masks[row][col]
            for direction in (NORTH, EAST, SOUTH, WEST):
                if not mask & direction:
                    continue
                target = maze.step(cell, direction)
                if target is None:
                    raise FormatError(f"cell {list(cell)} opens through the outer wall")
                back = OPPOSITE[direction]
                if not masks[target[0]][target[1]] & back:
                    raise FormatError(f"cells {list(cell)} and {list(target)} disagree about the wall between them")
                if not maze.is_passable(cell) or not maze.is_passable(target):
                    raise FormatError(f"cells {list(cell)} and {list(target)} are joined but one of them is blocked")
                if direction in (EAST, SOUTH):
                    maze.carve(cell, direction)
    return maze


def loads_json(text: str) -> Maze:
    try:
        document = json.loads(text)
    except json.JSONDecodeError as error:
        raise FormatError(f"invalid JSON: {error.msg} at line {error.lineno}") from None
    return from_json(document)


def detect(data: bytes) -> str:
    if data.startswith(MAGIC):
        return "binary"
    text = data.decode("utf-8-sig", errors="replace").lstrip()
    if text.startswith("{"):
        return "json"
    return "text"


def parse(data: bytes, fmt: str | None = None) -> Maze:
    fmt = fmt or detect(data)
    if fmt == "binary":
        return loads_binary(data)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise FormatError("the file is neither a binary maze nor UTF-8 text") from None
    if fmt == "json":
        return loads_json(text)
    if fmt == "text":
        return loads_text(text)
    raise FormatError(f"unknown format {fmt!r}; choose from {', '.join(FORMATS)}")


def render(maze: Maze, fmt: str, header: Iterable[str] = ()) -> bytes:
    if fmt == "binary":
        return dumps_binary(maze)
    if fmt == "json":
        return dumps_json(maze).encode("utf-8")
    if fmt == "text":
        return dumps_text(maze, header).encode("utf-8")
    raise FormatError(f"unknown format {fmt!r}; choose from {', '.join(FORMATS)}")


def format_for_path(path: str | os.PathLike) -> str:
    return EXTENSIONS.get(Path(path).suffix.lower(), "text")


def sample_names() -> list[str]:
    folder = resources.files("warren").joinpath("samples")
    return sorted(entry.name[:-4] for entry in folder.iterdir() if entry.name.endswith(".txt"))


def load_sample(name: str) -> Maze:
    if name not in sample_names():
        raise MazeError(f"there is no built-in maze called {name!r}; try one of: {', '.join(sample_names())}")
    data = resources.files("warren").joinpath("samples", f"{name}.txt").read_bytes()
    return parse(data, "text")


def load(source: str | os.PathLike, fmt: str | None = None) -> Maze:
    text_source = os.fspath(source)
    if text_source == "-":
        return parse(sys.stdin.buffer.read(), fmt)
    if text_source.startswith("@"):
        return load_sample(text_source[1:])
    path = Path(text_source)
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise MazeError(f"no such file: {path}") from None
    except IsADirectoryError:
        raise MazeError(f"{path} is a folder, not a maze file") from None
    except OSError as error:
        raise MazeError(f"cannot read {path}: {error.strerror or error}") from None
    try:
        return parse(data, fmt)
    except FormatError as error:
        raise FormatError(f"{path}: {error}") from None


def _file_mode(target: Path) -> int:
    try:
        return stat.S_IMODE(target.stat().st_mode)
    except OSError:
        mask = os.umask(0)
        os.umask(mask)
        return 0o666 & ~mask


def save(maze: Maze, path: str | os.PathLike, fmt: str | None = None, header: Iterable[str] = ()) -> str:
    target = Path(path)
    fmt = fmt or format_for_path(target)
    data = render(maze, fmt, header)
    folder = target.parent if str(target.parent) else Path(".")
    if not folder.is_dir():
        raise MazeError(f"cannot save to {target}: folder {folder} does not exist")
    mode = _file_mode(target)
    handle, temporary = tempfile.mkstemp(prefix=f".{target.name}.", dir=folder)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.chmod(temporary, mode)
        os.replace(temporary, target)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise
    return fmt
