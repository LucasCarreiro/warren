import io
import json
import subprocess
import sys

import pytest
from conftest import RING, WALLED_OFF

from warren import __version__
from warren.cli import _size, _use_color, build_parser, main
from warren.formats import MAGIC, dumps_text, load, load_sample
from warren.solve import ALGORITHM_HELP


def run(*argv, stdin=None):
    out, err = io.StringIO(), io.StringIO()
    code = main(list(argv), out=out, err=err)
    return code, out.getvalue(), err.getvalue()


@pytest.fixture
def ring_file(tmp_path):
    path = tmp_path / "ring.txt"
    path.write_text(RING)
    return path


@pytest.fixture
def walled_file(tmp_path):
    path = tmp_path / "walled.txt"
    path.write_text(WALLED_OFF)
    return path


def test_version(capsys):
    with pytest.raises(SystemExit) as stop:
        main(["--version"])
    assert stop.value.code == 0
    assert capsys.readouterr().out.strip() == f"warren {__version__}"


def test_a_command_is_required(capsys):
    with pytest.raises(SystemExit) as stop:
        main([])
    assert stop.value.code == 2


def test_help_lists_every_command(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    text = capsys.readouterr().out
    for command in ("generate", "show", "solve", "compare", "stats", "check", "render", "convert", "graph", "samples"):
        assert command in text


def test_solve_help_explains_every_algorithm(capsys):
    with pytest.raises(SystemExit):
        main(["solve", "--help"])
    text = " ".join(capsys.readouterr().out.split())
    for name in ALGORITHM_HELP:
        assert f"{name}:" in text


@pytest.mark.parametrize(
    "text, size", [("20x10", (20, 10)), ("12", (12, 12)), ("8 X 3", (8, 3)), ("5*4", (5, 4)), ("7×2", (7, 2))]
)
def test_size_parsing(text, size):
    assert _size(text) == size


@pytest.mark.parametrize("text", ["abc", "0x5", "5x0", "2000x2", "3x", "-3x4"])
def test_bad_sizes(text, capsys):
    with pytest.raises(SystemExit) as stop:
        main(["generate", "--size", text])
    assert stop.value.code == 2
    assert "error" in capsys.readouterr().err


def test_generate_prints_a_text_maze_with_its_recipe():
    code, out, _ = run("generate", "--size", "6x4", "--seed", "11")
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == "; warren backtracker 6x4, seed 11"
    assert len(lines) == 1 + 9
    assert out.count("S") == 1 and out.count("G") == 1


def test_generate_is_repeatable():
    first = run(
        "generate", "-s", "9x9", "--seed", "5", "-a", "wilson", "--braid", "0.3", "--traps", "2", "--gems", "3"
    )[1]
    second = run("new", "-s", "9x9", "--seed", "5", "-a", "wilson", "--braid", "0.3", "--traps", "2", "--gems", "3")[1]
    assert first == second
    assert first.count("!") == 2 and first.count("$") == 3
    assert "braid 0.3, traps 2, gems 3" in first.splitlines()[0]


def test_generate_matches_the_tiny_sample():
    out = run("generate", "-s", "6x4", "--seed", "11", "--ends", "corners")[1]
    assert out.split("\n", 1)[1] == dumps_text(load_sample("tiny"))


@pytest.mark.parametrize("name, fmt", [("m.txt", "text"), ("m.wrn", "binary"), ("m.json", "json")])
def test_generate_to_a_file(tmp_path, name, fmt):
    target = tmp_path / name
    code, out, _ = run("generate", "-s", "10x5", "--seed", "3", "-o", str(target))
    assert code == 0
    assert out == f"saved 10x5 backtracker maze (seed 3) to {target} as {fmt}\n"
    maze = load(target)
    assert (maze.width, maze.height) == (10, 5)


def test_generate_binary_to_standard_output():
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="utf-8")
    assert main(["generate", "-s", "4x4", "--seed", "1", "-f", "binary"], out=out) == 0
    assert raw.getvalue().startswith(MAGIC)


def test_generate_binary_needs_a_byte_stream():
    code, _, err = run("generate", "-f", "binary")
    assert code == 2
    assert "binary output needs a file" in err


def test_generate_json_to_standard_output():
    code, out, _ = run("generate", "-s", "3x2", "--seed", "1", "-f", "json")
    assert code == 0
    assert json.loads(out)["width"] == 3


def test_generate_reports_crowding():
    code, _, err = run("generate", "-s", "2x2", "--gems", "9")
    assert code == 2
    assert err == "warren: error: cannot place 9 gems: only 2 free cells left\n"


@pytest.mark.parametrize("argv", [["--braid", "2"], ["--seed", "-1"], ["--seed", "1000000"], ["--traps", "x"]])
def test_generate_option_checks(argv):
    with pytest.raises(SystemExit) as stop:
        main(["generate", *argv])
    assert stop.value.code == 2


def test_generate_into_a_missing_folder(tmp_path):
    code, _, err = run("generate", "-o", str(tmp_path / "no" / "m.txt"))
    assert code == 2
    assert "does not exist" in err


def test_show(ring_file):
    code, out, _ = run("show", str(ring_file), "--color", "never")
    assert code == 0
    assert out.splitlines()[0] == "┌───────────┐"
    assert out.splitlines()[-1] == "ring: 3x3, 1 goal"


def test_show_ascii_nodes_and_colour(ring_file):
    assert run("show", str(ring_file), "--ascii")[1].startswith("+---+")
    assert "●" in run("show", "@tiny", "--nodes", "--color", "never")[1]
    assert "\x1b[" in run("show", "@tiny", "--color", "always")[1]


def test_show_summary_lists_extras():
    assert run("show", "@courtyard")[1].splitlines()[-1] == "courtyard: 14x8, 8 blocked cells, 2 goals"
    assert run("show", "@garden")[1].splitlines()[-1] == "garden: 16x9, 1 goal, 5 traps, 4 gems"


def test_show_missing_file(tmp_path):
    code, out, err = run("show", str(tmp_path / "nope.txt"))
    assert code == 2
    assert out == ""
    assert err.startswith("warren: error: no such file")


def test_show_from_standard_input(monkeypatch):
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(RING.encode())))
    code, out, _ = run("show", "-", "--ascii")
    assert code == 0
    assert out.splitlines()[-1] == "maze: 3x3, 1 goal"


def test_solve_prints_drawing_and_summary(ring_file):
    code, out, _ = run("solve", str(ring_file), "--color", "never")
    assert code == 0
    lines = out.splitlines()
    assert lines[-2] == "astar: 4 steps, cost 4, 5 of 9 cells examined"
    assert lines[-1] == "cheapest possible: cost 4, 2 routes tie for it"
    assert "╮" in out or "╰" in out


def test_solve_no_draw_and_algorithm(ring_file):
    code, out, _ = run("solve", str(ring_file), "--no-draw", "-a", "dfs")
    assert code == 0
    assert out.splitlines()[0].startswith("dfs: 4 steps")
    assert len(out.splitlines()) == 2


def test_solve_single_route_wording():
    out = run("solve", "@tiny", "--no-draw")[1]
    assert out.splitlines()[-1] == "cheapest possible: cost 16, and only one route costs that little"


def test_solve_explored(ring_file):
    out = run("solve", str(ring_file), "--explored", "-a", "bfs", "--color", "never")[1]
    assert "·" in out


def test_solve_wall_gets_lost_on_the_island():
    code, out, _ = run("solve", "@island", "-a", "wall", "--no-draw")
    assert code == 1
    assert out.splitlines() == [
        "wall: no route found (12 of 135 cells examined)",
        "cheapest possible: cost 11, 5 routes tie for it",
    ]


def test_solve_wall_reports_steps_walked():
    out = run("solve", "@tiny", "-a", "wall", "--no-draw")[1]
    assert "steps walked" in out.splitlines()[0]


def test_solve_without_any_route(walled_file):
    code, out, _ = run("solve", str(walled_file), "--no-draw")
    assert code == 1
    assert out.splitlines()[-1] == "no route leads from the start to a goal"


def test_solve_trap_options():
    plain = run("solve", "@garden", "--no-draw", "--trap-penalty", "0")[1]
    avoid = run("solve", "@garden", "--no-draw", "--avoid-traps")[1]
    default = run("solve", "@garden", "--no-draw")[1]
    assert "cost 27" in plain
    assert "cost 31" in default
    assert "trap" not in avoid.splitlines()[0]


def test_solve_mentions_traps_on_the_way():
    out = run("solve", "@garden", "--no-draw", "-a", "bfs")[1]
    assert "(1 trap on the way" in out


def test_solve_json(ring_file):
    code, out, _ = run("solve", str(ring_file), "--json")
    assert code == 0
    data = json.loads(out)
    assert data["algorithm"] == "astar"
    assert data["found"] is True
    assert data["cost"] == 4 and data["steps"] == 4
    assert data["best_cost"] == 4 and data["best_routes"] == 2
    assert data["path"][0] == [0, 0] and data["path"][-1] == [2, 2]


def test_solve_json_without_route(walled_file):
    code, out, _ = run("solve", str(walled_file), "--json")
    assert code == 1
    data = json.loads(out)
    assert data["found"] is False
    assert data["path"] is None


def test_solve_all_routes(ring_file):
    code, out, _ = run("solve", str(ring_file), "--all", "--color", "never")
    assert code == 0
    assert "route 1 of 2: 4 steps, cost 4" in out
    assert "route 2 of 2: 4 steps, cost 4" in out


def test_solve_all_with_a_limit():
    code, out, _ = run("solve", "@garden", "--all", "3", "--no-draw")
    assert code == 0
    assert out.splitlines() == [
        "route 1 of 16: 31 steps, cost 31",
        "route 2 of 16: 31 steps, cost 31",
        "route 3 of 16: 31 steps, cost 31",
        "... 13 more not shown (raise the limit with --all N)",
        "cheapest possible: cost 31, 16 routes tie for it",
    ]


def test_solve_all_json(ring_file):
    data = json.loads(run("solve", str(ring_file), "--all", "--json")[1])
    assert data["count"] == 2
    assert len(data["routes"]) == 2


def test_solve_all_without_route(walled_file):
    code, out, _ = run("solve", str(walled_file), "--all", "--no-draw")
    assert code == 1
    assert run("solve", str(walled_file), "--all", "--json")[0] == 1


def test_solve_all_rejects_other_modes(ring_file):
    code, _, err = run("solve", str(ring_file), "--all", "-a", "bfs")
    assert code == 2
    assert "--all" in err


def test_solve_collect():
    code, out, _ = run("solve", "@garden", "--collect", "--color", "never")
    assert code == 0
    lines = out.splitlines()
    assert lines[-2] == "collect: 45 steps, cost 45 (4 gems picked up), ends at goal 8,15"
    assert lines[-1] == "pickup order: 6,2 -> 1,2 -> 0,9 -> 1,12"


def test_solve_collect_json():
    data = json.loads(run("solve", "@garden", "--collect", "--json")[1])
    assert data["mode"] == "collect"
    assert data["cost"] == 45
    assert len(data["pickups"]) == 4
    assert data["goal"] == [8, 15]


def test_solve_collect_without_gems(ring_file):
    out = run("solve", str(ring_file), "--collect", "--no-draw")[1]
    assert out == "collect: 4 steps, cost 4, ends at goal 2,2\npickup order: no gems\n"


def test_solve_collect_rejects_an_algorithm(ring_file):
    code, _, err = run("solve", str(ring_file), "--collect", "-a", "bfs")
    assert code == 2
    assert "leave out --algorithm" in err


def test_solve_collect_unreachable_gem(tmp_path):
    path = tmp_path / "gem.txt"
    path.write_text(WALLED_OFF.replace("|   |       |", "|   |     $ |"))
    code, out, _ = run("solve", str(path), "--collect")
    assert code == 1
    assert out.startswith("collect: cannot reach every gem")
    data = json.loads(run("solve", str(path), "--collect", "--json")[1])
    assert data == {
        "mode": "collect",
        "found": False,
        "reason": "cannot reach every gem from the start: (1, 2) cannot be reached",
    }


def test_solve_maze_without_start(tmp_path):
    path = tmp_path / "nostart.txt"
    path.write_text(RING.replace("S", " "))
    code, _, err = run("solve", str(path))
    assert code == 2
    assert err == "warren: error: the maze has no start (S)\n"


def test_compare_table():
    code, out, _ = run("compare", "@island")
    assert code == 0
    lines = out.splitlines()
    assert lines[0].split() == ["algorithm", "steps", "cost", "examined", "share", "cheapest"]
    assert len(lines) == 1 + len(ALGORITHM_HELP)
    wall = next(line for line in lines if line.startswith("wall"))
    assert wall.split() == ["wall", "lost", "-", "12", "9%", "-"]
    astar = next(line for line in lines if line.startswith("astar"))
    assert astar.split()[-1] == "yes"


def test_compare_marks_routes_that_are_not_cheapest():
    lines = run("compare", "@garden")[1].splitlines()
    rows = {line.split()[0]: line.split() for line in lines[1:]}
    assert rows["dfs"][-1] == "no"
    assert rows["dijkstra"][-1] == "yes"
    assert rows["bfs"][-1] == "no"


def test_compare_no_route(walled_file):
    lines = run("compare", str(walled_file))[1].splitlines()
    assert lines[1].split()[1] == "none"


def test_compare_json():
    rows = json.loads(run("compare", "@tiny", "--json")[1])
    assert [row["algorithm"] for row in rows] == list(ALGORITHM_HELP)
    assert all(row["found"] for row in rows)
    assert all(row["cheapest"] for row in rows)


def test_stats(ring_file):
    code, out, _ = run("stats", str(ring_file))
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == "size            3x3 (9 cells, 0 blocked)"
    assert "shape           1 loop" in lines
    assert "tied routes     2" in lines
    assert "unreachable     1 cell" in lines
    assert lines[-1] == "warning: 1 open cell cannot be reached from the start (1 separate region)"


def test_stats_on_a_perfect_maze():
    out = run("stats", "@classic")[1]
    assert "perfect (exactly one way between any two cells)" in out
    assert "longest path    128 steps" in out


def test_stats_errors_are_shown(walled_file):
    out = run("stats", str(walled_file))[1]
    assert "error: no route leads from the start to a goal" in out


def test_stats_json(ring_file):
    data = json.loads(run("stats", str(ring_file), "--json")[1])
    assert data["loops"] == 1
    assert data["route_count"] == 2
    assert data["start"] == [0, 0]


def test_check_ok_and_fail(ring_file, walled_file, tmp_path):
    broken = tmp_path / "broken.txt"
    broken.write_text("nonsense")
    code, out, _ = run("check", str(ring_file), str(walled_file), str(broken), "@tiny")
    assert code == 1
    lines = out.splitlines()
    note = "1 open cell cannot be reached from the start (1 separate region)"
    assert lines[0] == f"ok   {ring_file}: 3x3, cheapest route 4 steps ({note})"
    assert lines[1] == f"FAIL {walled_file}: no route leads from the start to a goal"
    assert (
        lines[2]
        == f"FAIL {broken}: a maze drawing needs an odd number of lines (two per row plus the bottom border), got 1"
    )
    assert lines[3] == "ok   @tiny: 6x4, cheapest route 16 steps"
    assert lines[4] == "2 of 4 mazes passed"


def test_check_strict(ring_file):
    assert run("check", str(ring_file))[0] == 0
    code, out, _ = run("check", "--strict", str(ring_file))
    assert code == 1
    assert out.startswith("FAIL")


def test_check_single_file_has_no_tally():
    code, out, _ = run("check", "@garden")
    assert code == 0
    assert out == "ok   @garden: 16x9, cheapest route 31 steps\n"


def test_render_svg_to_standard_output(ring_file):
    code, out, _ = run("render", str(ring_file))
    assert code == 0
    assert out.startswith("<svg")
    assert "<title>ring</title>" in out
    assert "polyline" not in out


def test_render_solution_to_file(ring_file, tmp_path):
    target = tmp_path / "ring.svg"
    code, out, _ = run("render", str(ring_file), "--solve", "-o", str(target), "--cell", "30", "--theme", "dark")
    assert code == 0
    assert out == f"wrote {target}\n"
    text = target.read_text()
    assert "<polyline" in text
    assert 'width="120"' in text


def test_render_html_page(tmp_path):
    target = tmp_path / "page.html"
    assert run("render", "@garden", "--explored", "--nodes", "-o", str(target), "--title", "Garden")[0] == 0
    page = target.read_text()
    assert page.startswith("<!DOCTYPE html>")
    assert "<title>Garden</title>" in page
    assert "astar: 31 steps, cost 31" in page
    assert 'class="explored"' in page
    assert 'class="nodes"' in page


def test_render_collect_caption(tmp_path):
    target = tmp_path / "tour.html"
    run("render", "@garden", "--collect", "-o", str(target))
    assert "collect: 45 steps, cost 45 (4 gems picked up), ends at goal 8,15, pickup order" in target.read_text()


def test_render_algorithm_implies_solve():
    assert "<polyline" in run("render", "@tiny", "-a", "bfs")[1]


def test_render_open_uses_the_browser(monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url))
    target = tmp_path / "x.html"
    assert run("render", "@tiny", "-o", str(target), "--open")[0] == 0
    assert opened == [target.resolve().as_uri()]
    code, out, _ = run("render", "@tiny", "--open")
    assert code == 0
    assert len(opened) == 2 and opened[1].endswith(".html")
    assert out.startswith("wrote ")


def test_render_cannot_write(tmp_path):
    code, _, err = run("render", "@tiny", "-o", str(tmp_path / "nope" / "x.svg"))
    assert code == 2
    assert "cannot write" in err


def test_render_bad_cell_size():
    code, _, err = run("render", "@tiny", "--cell", "2")
    assert code == 2
    assert "cell size" in err


def test_convert_between_formats(ring_file, tmp_path):
    binary = tmp_path / "ring.wrn"
    code, out, _ = run("convert", str(ring_file), str(binary))
    assert code == 0
    assert out == f"converted ring (3x3) to binary: {binary}, 23 bytes\n"
    as_json = tmp_path / "ring.json"
    run("convert", str(binary), str(as_json))
    back = tmp_path / "back.txt"
    run("convert", str(as_json), str(back))
    assert back.read_text() == RING.lstrip("\n")


def test_convert_with_explicit_format(tmp_path):
    target = tmp_path / "tiny.dat"
    assert run("convert", "@tiny", str(target), "-f", "json")[0] == 0
    assert json.loads(target.read_text())["format"] == "warren"


def test_graph_text():
    code, out, _ = run("graph", "@tiny", "--color", "never")
    assert code == 0
    lines = out.splitlines()
    assert lines[-3] == "6 nodes (1 start, 1 goal, 3 dead ends, 1 junction)"
    assert lines[-2] == "5 corridors, 4.6 steps long on average, longest 14"
    assert lines[-1] == "6 nodes stand in for 24 open cells (25%)"


def test_graph_text_without_corridors(tmp_path):
    path = tmp_path / "lonely.txt"
    path.write_text("+---+---+\n| S | G |\n+---+---+\n")
    out = run("graph", str(path), "--ascii")[1]
    assert "no corridors" in out


def test_graph_dot_and_json():
    dot = run("graph", "@tiny", "-f", "dot")[1]
    assert dot.startswith("graph tiny {")
    data = json.loads(run("graph", "@tiny", "-f", "json")[1])
    assert len(data["nodes"]) == 6
    assert len(data["corridors"]) == 5


def test_samples_listing():
    code, out, _ = run("samples")
    assert code == 0
    assert out.splitlines() == [
        "name        size   shape     extras",
        "@classic    20x10  perfect   -",
        "@courtyard  14x8   16 loops  2 goals, 8 blocked",
        "@garden     16x9   24 loops  5 traps, 4 gems",
        "@island     15x9   27 loops  -",
        "@tiny       6x4    perfect   -",
    ]


def test_use_color(monkeypatch):
    class Terminal(io.StringIO):
        def isatty(self):
            return True

    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    assert _use_color("auto", Terminal()) is True
    assert _use_color("auto", io.StringIO()) is False
    assert _use_color("never", Terminal()) is False
    assert _use_color("always", io.StringIO()) is True
    monkeypatch.setenv("NO_COLOR", "1")
    assert _use_color("auto", Terminal()) is False
    monkeypatch.delenv("NO_COLOR")
    monkeypatch.setenv("TERM", "dumb")
    assert _use_color("auto", Terminal()) is False


def test_broken_pipe_is_quiet(monkeypatch):
    class Closed(io.StringIO):
        def write(self, text):
            raise BrokenPipeError

    assert main(["samples"], out=Closed(), err=io.StringIO()) == 0


def test_parser_builds():
    parser = build_parser()
    assert parser.prog == "warren"


def test_module_entry_point(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "warren", "solve", "@tiny", "--no-draw"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout.startswith("astar: 16 steps")
