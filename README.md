# warren

[![tests](https://github.com/LucasCarreiro/warren/actions/workflows/tests.yml/badge.svg)](https://github.com/LucasCarreiro/warren/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

A command-line maze workshop written in pure Python, with no dependencies. `warren` carves mazes with five different algorithms, draws them in the terminal or as SVG, measures them, turns them into a graph of junctions and corridors, and solves them with eight searches you can race against each other. Mazes can hold traps that cost extra to cross, gems to pick up on the way, blocked cells and more than one exit.

```text
$ warren solve @tiny
┌───────────────┬───────┐
│ S             │ ╭───╮ │
│ │ ┌───────┐   │ │ ╷ │ │
│ │ │ ╭───╮ │   │ │ │ │ │
│ │ ╵ │ ╷ │ ├───┘ │ │ │ │
│ ╰───╯ │ │ │ ╭───╯ │ │ │
│   ╶───┤ │ ╵ │ ┌───┘ │ │
│       │ ╰───╯ │     G │
└───────┴───────┴───────┘
astar: 16 steps, cost 16, 23 of 24 cells examined
cheapest possible: cost 16, and only one route costs that little
```

The cheapest way through the built-in `@garden` maze that also picks up all four gems ($), drawn by `warren render @garden --collect --cell 32 -o garden-tour.svg`:

![Route through the garden maze that collects every gem](docs/garden-tour.svg)

## Features

- **Five generators**, all reproducible with `--seed`:
  - `backtracker`: depth-first carving, long winding corridors
  - `prim`: grows from random edges of the carved area, lots of short dead ends
  - `kruskal`: joins random neighbours unless that would close a loop
  - `wilson`: loop-erased random walks, so every possible perfect maze is equally likely
  - `division`: splits rooms with straight walls that each keep a single gap
- **Braiding:** `--braid 0.4` opens 40% of the dead ends into loops, so a maze can have many routes instead of exactly one
- **Smart placement:** start and goal go to the two ends of the longest path by default (or to opposite corners with `--ends corners`), and traps and gems are scattered on free floor
- **Eight searches** behind one command: A\*, Dijkstra, breadth-first, depth-first, greedy best-first, wall follower, dead-end filling, and Dijkstra on the junction graph; each reports its route, its cost and how many cells it had to examine
- **A real cost model:** every step costs 1, stepping on a trap costs 1 + `--trap-penalty` (default 5), and `--avoid-traps` turns traps into walls; A\*, Dijkstra, dead-end filling and the junction search always return the cheapest route
- **Tied routes:** counts every cheapest route exactly (the count is a Python integer, so a 30x30 open room reports all 30,067,266,499,541,040 of them) and lists as many as you ask for with `--all`
- **Gem tours:** `--collect` finds the cheapest route that picks up every gem before reaching a goal, trying every pickup order with dynamic programming (up to 12 gems)
- **Junction graph:** squeezes every corridor between two decision points into one edge; shows it on the map, or exports it for Graphviz (`dot`) or as JSON
- **Statistics and validation:** dead ends, junctions, loops, separate regions, unreachable cells and gems, tied routes, decisions and turns along the route, longest path; `check` exits with status 1 when a maze file has a problem, so it fits in scripts and CI
- **Three file formats:** a text drawing you can edit by hand, a compact binary format with a checksum and optional zlib compression, and JSON; the format is picked from the extension and detected again when reading, and `-` reads from standard input
- **Drawings:** Unicode box lines with rounded route corners and colours in the terminal (honours `NO_COLOR`), plain ASCII with `--ascii`, and SVG or a stand-alone HTML page with light and dark themes, shaded explored cells and graph nodes
- **Five built-in mazes** to play with: `@tiny`, `@classic`, `@garden`, `@island` and `@courtyard`

## Installation

Python 3.10 or newer. There is nothing else to install.

```bash
git clone https://github.com/LucasCarreiro/warren.git
cd warren
python -m pip install -e .
```

That puts a `warren` command on your path. `python -m warren` works as well.

## Usage

| Command | What it does |
| --- | --- |
| `warren generate` (or `new`) | carve a new maze and print it or save it |
| `warren show MAZE` | draw a maze in the terminal |
| `warren solve MAZE` | find a route, list every cheapest route, or collect every gem |
| `warren compare MAZE` | run all eight searches on the same maze |
| `warren stats MAZE` | measure a maze |
| `warren check MAZE...` | validate one or more maze files |
| `warren render MAZE` | draw a maze as SVG or as an HTML page, optionally in the browser |
| `warren convert SOURCE TARGET` | save a maze in another format |
| `warren graph MAZE` | show or export the junction graph |
| `warren samples` | list the built-in mazes |

`MAZE` is a file path, `-` for standard input, or `@name` for a built-in maze. Every command has `--help`.

### Generate

```text
$ warren generate --size 10x5 --seed 2026 --braid 0.3 --traps 2 --gems 2
; warren backtracker 10x5, seed 2026, braid 0.3, traps 2, gems 2
+---+---+---+---+---+---+---+---+---+---+
|       | S     |     G |               |
+   +   +---+   +   +---+   +---+---+   +
|   |           |       |           |   |
+   +---+---+---+---+   +   +---+   +   +
|       |               |   |       | $ |
+---+   +   +---+---+---+---+   +---+   +
|       | $                     |       |
+   +---+---+---+---+---+---+---+   +   +
|     !                       !         |
+---+---+---+---+---+---+---+---+---+---+
```

The first line records how the maze was made, so the same command gives the same maze again. Without `--seed` a random one is picked and written there. Save with `-o`; the extension picks the format:

```bash
warren generate -s 40x20 -a wilson --braid 0.2 -o big.wrn
warren generate -s 30x15 -a kruskal --gems 5 -o hunt.txt
warren generate -s 12x8 -f json > small.json
```

Generators can be piped straight into the other commands:

```bash
warren generate -s 30x15 --seed 404 -a kruskal --braid 0.6 --ends corners | warren compare -
```

### Solve

`solve` draws the route and tells you how it compares with the cheapest possible one:

```text
$ warren solve @garden --no-draw -a bfs
bfs: 27 steps, cost 32 (1 trap on the way, 1 gem picked up), 135 of 144 cells examined
cheapest possible: cost 31, 16 routes tie for it
```

Breadth-first search finds the fewest steps, but those 27 steps cross a trap. A\* walks four more steps around it and pays less. Change the price of traps, or forbid them:

```text
$ warren solve @garden --no-draw --trap-penalty 0
astar: 27 steps, cost 27 (1 trap on the way, 1 gem picked up), 43 of 144 cells examined
cheapest possible: cost 27, 16 routes tie for it

$ warren solve @garden --no-draw --avoid-traps
astar: 31 steps, cost 31 (1 gem picked up), 60 of 144 cells examined
cheapest possible: cost 31, 16 routes tie for it
```

List the tied routes with `--all` (ten by default, or as many as you say):

```text
$ warren solve @garden --all 2 --no-draw
route 1 of 16: 31 steps, cost 31
route 2 of 16: 31 steps, cost 31
... 14 more not shown (raise the limit with --all N)
cheapest possible: cost 31, 16 routes tie for it
```

Pick up every gem first with `--collect`:

```text
$ warren solve @garden --collect
┌───────────────────────────────┬───────┬───────┬───┬───────────┐
│             !   ╭───────────╮ │ ╭───$ │ !     │   │         ! │
│   ╶───────┬───╴ │ ╶───────┐ │ ╵ │ ╷ │ │   ╷   │   │   ╶───────┤
│ ╭───────$ │ ╭───╯         │ ╰───╯ │ │ │   │   │ $ │ !         │
│ │ ╷   ╷ │ ╵ │ ╷   ╶───╴   │   ╶───┤ │ ╵   ╵   ╵ │ ╵   ╶───╴   │
│ │ │   │ ╰───╯ │           │       │ ╰───────────┤             │
│ │ ╵   ├───────┤   ╷   ╶───┼───────┴───╴   ╶───┐ │ ╶───────────┤
│ │     │       │   │       │                   │ │             │
│ │ ╶───┤   ╷   ╵   └───┐   └───┬───╴   ╷   ╷   ╵ │ ╷   ╷       │
│ ╰───╮ │   │           │       │       │   │     │ │   │       │
├───╴ │ ╵   └───────╴   ├───╴   ├───╴   │   ├───╴ │ │   ╵   ╶───┤
│     ╰───╮             │       │       │   │     │ │           │
│   ┌───╴ │ ╶───╴   ╷   ╵       ╵   ╶───┤   ╵     │ ├───╴   ╷   │
│   │ ╭───$         │                   │         │ │       │   │
│   ╵ │ ╶───────┬───┴───┐   ╷   ╶───┐   ├───╴   ╷ │ ╵   ╶───┴───┤
│     ╰───────╮ │ ╭───S │   │       │ ! │       │ ╰───────╮     │
│   ╷   ╶───╴ │ ╵ │     │   └───╴   │   ╵   ╶───┘       ╷ │ ╶───┤
│   │         ╰───╯     │           │                   │ ╰───G │
└───┴───────────────────┴───────────┴───────────────────┴───────┘
collect: 45 steps, cost 45 (4 gems picked up), ends at goal 8,15
pickup order: 6,2 -> 1,2 -> 0,9 -> 1,12
```

Other options: `--explored` shades every cell the search looked at, `--ascii` draws with plain characters, `--json` prints the result as data, and `--color always|never` overrides the terminal check. When there are several goals, the route goes to the cheapest one to reach:

```text
$ warren solve @courtyard --ascii
+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
| S   *   *   *   * | *   *   *   * | *   *   *   *   G |
+       +---+---+   +   +---+       +   +---+   +---+   +
|                 *   *     |     *   *                 |
+   +---+   +---+   +   +   +   +---+   +---+---+   +---+
|       |       |   |   |   |   |                       |
+---+   +---+   +   +---+---+---+---+   +---+---+       +
|           |       |###############|   |       |       |
+   +---+   +   +---+###############+   +   +   +---+   +
|       |   |   |   |###############|       |   |       |
+   +   +   +   +   +---+---+---+---+---+---+   +   +---+
|   |           |   |   |       |       |   |       |   |
+   +---+   +---+   +   +---+   +---+   +   +   +---+   +
|           |               |       |               |   |
+       +   +   +---+---+   +   +   +---+   +       +   +
|       |                       |           |         G |
+---+---+---+---+---+---+---+---+---+---+---+---+---+---+
astar: 17 steps, cost 17, 23 of 104 cells examined
cheapest possible: cost 17, 18 routes tie for it
```

`solve` exits with status 0 when it finds a route and 1 when it does not.

### Compare the searches

```text
$ warren compare @garden
algorithm  steps  cost  examined  share  cheapest
astar         31    31        66    46%  yes
dijkstra      31    31       141    98%  yes
bfs           27    32       135    94%  no
dfs           47    52        63    44%  no
greedy        27    32        32    22%  no
wall          33    38        34    24%  no
deadend       31    31       144   100%  yes
junction      31    31        59    41%  yes
```

`examined` counts the cells each search had to look at (for `junction`, the graph nodes; for `deadend`, the cells it filled plus the ones it searched afterwards). On `@island` the goal sits inside a ring of walls that does not touch the outside, so a hand on the wall walks in circles forever. `warren` notices the repeated position and gives up:

```text
$ warren compare @island
algorithm  steps  cost  examined  share  cheapest
astar         11    11        12     9%  yes
dijkstra      11    11        55    41%  yes
bfs           11    11        55    41%  yes
dfs           45    45        59    44%  no
greedy        11    11        12     9%  yes
wall        lost     -        12     9%  -
deadend       11    11        55    41%  yes
junction      11    11        25    19%  yes
```

Same maze, same route, very different amounts of work: A\* on the left looks at 64 cells, Dijkstra on the right at 406 (`warren generate -s 30x15 --seed 404 -a kruskal --braid 0.6 --ends corners | warren render - --explored -a astar --cell 16 -o astar.svg`, and the same with `-a dijkstra`):

<p>
  <img src="docs/astar.svg" alt="Cells examined by A*" width="49%">
  <img src="docs/dijkstra.svg" alt="Cells examined by Dijkstra" width="49%">
</p>

### Statistics

```text
$ warren stats @garden
size            16x9 (144 cells, 0 blocked)
passages        167
regions         1
dead ends       9
corridor cells  91
junctions       33 three-way, 11 four-way
shape           24 loops
graph           60 nodes, 83 corridors
start           7,5
goals           8,15
traps / gems    5 / 4
cheapest route  31 steps, cost 31
tied routes     16
decisions       20 (cells on the route with more than one way on)
turns           20
route covers    22% of the reachable cells
longest path    at least 27 steps
```

The longest path is exact for perfect mazes and a lower bound when there are loops. Errors (no start, no route, gems that cannot be reached) and warnings (cells or extra goals that cannot be reached) are listed at the end. Add `--json` for the numbers as data.

`check` runs the same analysis over many files and fails when any of them has an error, or a warning with `--strict`:

```text
$ warren check @tiny @island
ok   @tiny: 6x4, cheapest route 16 steps
ok   @island: 15x9, cheapest route 11 steps
2 of 2 mazes passed
```

### The junction graph

Most cells in a maze are just corridor: there is only one way on. The junction graph keeps the cells where something happens (start, goals, traps, gems, dead ends, junctions) and turns each corridor between them into a single edge whose length is the number of steps:

```text
$ warren graph @tiny
┌───────────────┬───────┐
│ S             │       │
│   ┌───────┐   │   ╷   │
│   │       │ ● │   │   │
│   ╵   ╷   ├───┘   │   │
│ ●     │   │       │   │
│   ╶───┤   ╵   ┌───┘   │
│     ● │       │ ●   G │
└───────┴───────┴───────┘
6 nodes (1 start, 1 goal, 3 dead ends, 1 junction)
5 corridors, 4.6 steps long on average, longest 14
6 nodes stand in for 24 open cells (25%)
```

`warren graph MAZE -f dot | dot -Tpng -o graph.png` draws it with Graphviz, and `-f json` lists the nodes and corridors. The `junction` search runs Dijkstra on this graph, which is why it examines so few nodes.

### Render

```bash
warren render @classic -o classic.svg
warren render @garden --solve --explored --theme dark -o garden.html
warren render @island --nodes --cell 40 --open
```

`.svg` gives a bare picture, `.html` wraps it in a page with a caption that describes the route, and `--open` shows it in your web browser (writing a temporary page if you gave no `-o`). Without `-o` the SVG goes to standard output. Walls are drawn as merged runs, the route keeps only its turning points, and every marker has a tooltip with its position.

### Convert and samples

```text
$ warren convert @garden garden.wrn
converted garden (16x9) to binary: garden.wrn, 97 bytes

$ warren samples
name        size   shape     extras
@classic    20x10  perfect   -
@courtyard  14x8   16 loops  2 goals, 8 blocked
@garden     16x9   24 loops  5 traps, 4 gems
@island     15x9   27 loops  -
@tiny       6x4    perfect   -
```

## Maze files

### Text

The text format is the drawing itself, so you can make or fix a maze in any editor:

```text
; lines starting with a semicolon are notes
+---+---+---+---+
| S       !     |
+   +---+---+   +
|   | $     |   |
+   +   +---+   +
|       |###| G |
+---+---+---+---+
```

Each cell is three characters wide. Any non-blank character in a wall position is a wall, so `+`, `-` and `|` are only a convention, and a blocked cell is always walled in. Marks: `S` start (exactly one), `G` goal (one or more), `!` trap, `$` gem, `#` (or `###`) blocked cell. Mistakes are reported with the line they are on:

```text
$ warren check bad.txt
FAIL bad.txt: line 2: unknown mark 'Q' in row 0, column 1 (use 'S' start, 'G' goal, '!' trap, '$' gem, '#' block or leave it blank)
```

### Binary (`.wrn`)

| Bytes | Content |
| --- | --- |
| 0-3 | signature `8A 57 52 4E` (`\x8aWRN`) |
| 4 | format version, currently 1 |
| 5 | flags: bit 0 set when the body is zlib-compressed |
| 6-7 | width, unsigned 16-bit big-endian |
| 8-9 | height, unsigned 16-bit big-endian |
| 10-13 | CRC-32 of the uncompressed body |
| 14- | body: one byte per cell, row by row |

Each cell byte holds only two walls, because the other two belong to its neighbours: bit 0 is set when the passage to the east is open, bit 1 when the passage to the south is open, bits 2-4 hold the role (0 floor, 1 start, 2 goal, 3 trap, 4 gem, 5 blocked) and bits 5-7 must be zero. Two neighbours can therefore never disagree about the wall between them. The body is compressed only when that makes the file smaller; a 300x300 maze takes about 25 KB. Wrong signatures, unknown versions or flags, a bad checksum, reserved bits, passages through the outer wall or into blocked cells are all rejected with a clear message.

### JSON

```text
$ warren convert @tiny tiny.json
converted tiny (6x4) to json: tiny.json, 235 bytes

$ cat tiny.json
{
  "format": "warren",
  "version": 1,
  "width": 6,
  "height": 4,
  "open": [
    "6aac6c",
    "56c155",
    "795695",
    "383929"
  ],
  "start": [0, 0],
  "goals": [
    [3, 5]
  ],
  "traps": [],
  "gems": [],
  "blocks": []
}
```

Each hex digit in `open` lists the open sides of one cell: 1 north, 2 east, 4 south, 8 west.

## Python API

```python
from warren import Blueprint, Costs, analyze, best_routes, build, collect, render, solve

maze = build(Blueprint(12, 6, algorithm="wilson", seed=8, braid=0.4, traps=3, gems=2))

result = solve(maze, "astar", Costs(trap_penalty=10))
print(result.steps, result.cost, len(result.explored))   # 20 20 32
print(best_routes(maze).count)                           # 1
print(collect(maze).pickups)                             # [(5, 0), (1, 8)]
print(analyze(maze).loops)                               # 7
print(render(maze, path=result.path, ascii=True))
```

`warren.load`, `warren.save`, `warren.render_svg`, `warren.build_graph` and `warren.Maze` (to draw a maze by hand with `carve`, `close` and `set_role`) are exported as well.

## Project structure

```text
warren/
├── pyproject.toml
├── docs/                    pictures used in this README, made with warren render
├── src/warren/
│   ├── __init__.py          public API
│   ├── __main__.py          python -m warren
│   ├── cli.py               command-line interface
│   ├── grid.py              the Maze model: cells, shared walls, roles, regions
│   ├── formats.py           text, binary and JSON files, built-in samples
│   ├── generate.py          five generators, braiding, start/goal/trap/gem placement
│   ├── solve.py             cost model, eight searches, tied routes, gem tours
│   ├── graph.py             junction graph, DOT and JSON export
│   ├── analysis.py          statistics and validation
│   ├── render_text.py       terminal drawing
│   ├── render_svg.py        SVG and HTML drawing
│   └── samples/             the built-in mazes
└── tests/
    ├── test_grid.py
    ├── test_formats.py
    ├── test_generate.py
    ├── test_solve.py         includes brute-force checks on random mazes
    ├── test_graph.py
    ├── test_analysis.py
    ├── test_render.py
    └── test_cli.py
```

## Running the tests

```bash
python -m pip install -e ".[dev]"
pytest
```

The suite checks every generator for perfect mazes at many sizes, round-trips every file format, rejects damaged files, and compares the searches, the tied-route counts and the gem tours with brute-force enumeration of every simple path on hundreds of random small mazes. GitHub Actions runs it on Python 3.10, 3.12 and 3.13.

## License

MIT. See [LICENSE](LICENSE).
