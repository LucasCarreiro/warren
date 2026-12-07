import xml.etree.ElementTree as ET

import pytest
from conftest import drawing

from warren.formats import load_sample
from warren.grid import Maze, MazeError, Role
from warren.render_svg import THEMES, corners, render_svg, wall_path, wrap_html
from warren.render_text import BOX, RESET, STYLES, horizontal_wall, render, vertical_wall
from warren.solve import solve

SVG = "{http://www.w3.org/2000/svg}"


def test_box_drawing_of_the_ring(ring):
    assert render(ring) == "\n".join(
        [
            "┌───────────┐",
            "│ S         │",
            "│   ┌───┐   │",
            "│   │   │   │",
            "│   └───┘   │",
            "│         G │",
            "└───────────┘",
        ]
    )


def test_ascii_drawing_matches_the_file_format(ring):
    assert render(ring, ascii=True) == "\n".join(
        [
            "+---+---+---+",
            "| S         |",
            "+   +---+   +",
            "|   |   |   |",
            "+   +---+   +",
            "|         G |",
            "+---+---+---+",
        ]
    )


def test_route_is_drawn_with_rounded_corners(ring):
    path = [(0, 0), (0, 1), (0, 2), (1, 2), (2, 2)]
    assert render(ring, path=path).splitlines()[1:6] == [
        "│ S───────╮ │",
        "│   ┌───┐ │ │",
        "│   │   │ │ │",
        "│   └───┘ │ │",
        "│         G │",
    ]


def test_ascii_route_marks_cell_centres(ring):
    path = [(0, 0), (1, 0), (2, 0), (2, 1), (2, 2)]
    lines = render(ring, path=path, ascii=True).splitlines()
    assert lines[3] == "| * |   |   |"
    assert lines[5] == "| *   *   G |"


def test_explored_cells_are_dotted(line):
    text = render(line, explored=[(0, 0), (0, 1), (0, 2)])
    assert text.splitlines()[1] == "│ S   ·   ·   G │"
    assert render(line, explored=[(0, 1)], ascii=True).splitlines()[1] == "| S   .       G |"


def test_nodes_are_marked(tree):
    text = render(tree, nodes=[(0, 0), (1, 1)])
    assert "●" in text
    assert "o" in render(tree, nodes=[(1, 1)], ascii=True)


def test_roles_have_glyphs():
    maze = drawing(
        "+---+---+---+---+",
        "| S   !   $   G |",
        "+---+---+---+---+",
    )
    assert render(maze).splitlines()[1] == "│ S   !   $   G │"


def test_blocks_are_filled_without_inner_walls():
    maze = Maze(3, 3)
    maze.open_everything()
    for cell in [(0, 1), (0, 2), (1, 1), (1, 2)]:
        maze.set_role(cell, Role.BLOCK)
    assert render(maze).splitlines() == [
        "┌───┬───────┐",
        "│   │▒▒▒▒▒▒▒│",
        "│   │▒▒▒▒▒▒▒│",
        "│   │▒▒▒▒▒▒▒│",
        "│   └───────┤",
        "│           │",
        "└───────────┘",
    ]
    assert "#######" in render(maze, ascii=True)


def test_wall_helpers_skip_walls_between_blocks():
    maze = Maze(2, 2)
    maze.set_role((0, 0), Role.BLOCK)
    maze.set_role((1, 0), Role.BLOCK)
    assert horizontal_wall(maze, 1, 0) is False
    assert horizontal_wall(maze, 1, 1) is True
    assert horizontal_wall(maze, 0, 0) is True
    assert horizontal_wall(maze, 1, 5) is False
    assert vertical_wall(maze, 0, 1) is True
    assert vertical_wall(maze, 0, 0) is True
    assert vertical_wall(maze, -1, 0) is False


def test_color_codes_only_when_asked(ring):
    plain = render(ring, path=[(0, 0), (0, 1)])
    colored = render(ring, path=[(0, 0), (0, 1)], color=True)
    assert "\x1b[" not in plain
    assert STYLES["path"] in colored
    assert STYLES["start"] in colored
    assert colored.count(RESET) >= 2


def test_box_table_is_complete():
    assert len(BOX) == 16
    assert len(set(BOX.values())) == 16


def test_tour_through_a_junction_is_drawn():
    maze = drawing(
        "+---+---+---+",
        "|     $     |",
        "+---+   +---+",
        "|     S     |",
        "+---+   +---+",
        "|     G     |",
        "+---+---+---+",
    )
    path = [(1, 1), (0, 1), (1, 1), (2, 1)]
    assert "S" in render(maze, path=path)


@pytest.mark.parametrize("name", ["tiny", "classic", "garden", "island", "courtyard"])
def test_samples_render(name):
    maze = load_sample(name)
    lines = render(maze).splitlines()
    assert len(lines) == 2 * maze.height + 1
    assert all(len(line) <= 4 * maze.width + 1 for line in lines)


def parse(svg: str) -> ET.Element:
    return ET.fromstring(svg)


def test_svg_is_valid_xml_with_the_right_size(ring):
    root = parse(render_svg(ring, cell=20))
    assert root.tag == f"{SVG}svg"
    assert root.get("width") == "80" and root.get("height") == "80"
    assert root.get("viewBox") == "0 0 80 80"
    assert root.find(f"{SVG}title").text == "maze"


def test_svg_markers(ring):
    ring.set_role((0, 1), Role.TRAP)
    ring.set_role((1, 0), Role.GEM)
    root = parse(render_svg(ring))
    classes = [group.get("class") for group in root.iter(f"{SVG}g")]
    assert classes == ["start", "trap", "gem", "goal"]
    titles = [group.find(f"{SVG}title").text for group in root.iter(f"{SVG}g")]
    assert titles == ["start (0, 0)", "trap (0, 1)", "gem (1, 0)", "goal (2, 2)"]


def test_svg_route_keeps_only_turns(ring):
    path = [(0, 0), (0, 1), (0, 2), (1, 2), (2, 2)]
    root = parse(render_svg(ring, path=path, cell=10))
    route = root.find(f"{SVG}polyline")
    assert route.get("points") == "10,10 30,10 30,30"


def test_svg_explored_and_blocks(ring):
    ring.set_role((1, 1), Role.BLOCK)
    root = parse(render_svg(ring, explored=[(0, 0), (0, 1), (0, 1), (1, 1)]))
    groups = {group.get("class"): group for group in root.iter(f"{SVG}g")}
    assert len(groups["blocks"]) == 1
    assert len(groups["explored"]) == 2


def test_svg_nodes(tree):
    root = parse(render_svg(tree, nodes=[(0, 0), (1, 1)]))
    nodes = [group for group in root.iter(f"{SVG}g") if group.get("class") == "nodes"]
    assert len(nodes[0]) == 1


def test_svg_walls_are_merged_into_runs(line):
    assert wall_path(line, 10, 5) == "M5 5H45M5 15H45M5 5V15M45 5V15"


def test_svg_themes(ring):
    dark = render_svg(ring, theme="dark")
    assert THEMES["dark"]["background"] in dark
    assert THEMES["light"]["background"] not in dark


def test_svg_title_is_escaped(ring):
    root = parse(render_svg(ring, title="a < b & c"))
    assert root.find(f"{SVG}title").text == "a < b & c"


@pytest.mark.parametrize(
    "options, message",
    [
        ({"theme": "neon"}, "unknown theme"),
        ({"cell": 3}, "cell size"),
        ({"cell": 201}, "cell size"),
        ({"cell": 10, "wall": 6}, "wall width"),
        ({"wall": 0}, "wall width"),
    ],
)
def test_svg_option_errors(ring, options, message):
    with pytest.raises(MazeError, match=message):
        render_svg(ring, **options)


def test_corners():
    assert corners([]) == []
    assert corners([(0, 0)]) == [(0, 0)]
    assert corners([(0, 0), (0, 1), (0, 2), (1, 2)]) == [(0, 0), (0, 2), (1, 2)]


def test_wrap_html(ring):
    page = wrap_html(render_svg(ring), "my <maze>", "caption & more", "dark")
    assert page.startswith("<!DOCTYPE html>")
    assert "<title>my &lt;maze&gt;</title>" in page
    assert "caption &amp; more" in page
    assert THEMES["dark"]["page"] in page
    assert "<svg" in page
    assert THEMES["light"]["page"] in wrap_html("<svg/>", "x", theme="unknown")


def test_svg_of_a_solved_sample():
    maze = load_sample("garden")
    result = solve(maze, "astar")
    root = parse(render_svg(maze, result.path, result.explored))
    assert root.find(f"{SVG}polyline") is not None
