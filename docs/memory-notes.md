# Reading StarCraft II's memory

Goal: the gameplay keys (scanner, status keys) in the **official game**, offline and online, from what
the game draws (only what a sighted player sees), with no Warden evasion and no unscrambling of the
game's protected simulation data. The bot-API copy of the game (same `SC2_x64.exe`, offline, no
Battle.net) is only the measuring tool: it says where every unit really is, so its memory can be
compared. Never run these tools while the user's StarCraft II is open.

Game version measured: 5.0.17 (Base98745). All offsets below are for that build; `src/memreader.py`
says so (and memplay warns) when the game runs another build.

## In use (src/memreader.py, src/memplay.py), 2026-12-07

- **Drawn things ("actors")**: each starts with its type pointer `SC2_x64.exe+0x2e89598`; `E` =
  actor + 0x40.
  - `E` = x, y, height, 1.0f.
  - `*(*(E + 0x118) + 0xf0)` = the model file name (`scv.m3`, `crystals_05.m3`...).
    `data/models.json` maps 242 models to the game's internal unit names. It was made by
    `tools/modeltable.py`, which spawns every unit type offline, and `tools/modelnames.py`.
    Mineral and geyser variants are matched by their name's start (`MODEL_FAMILIES`).
  - `E + 0x350`, high nibble of the low byte: **whose, from your side**, as the game colours it.
    1 neutral, 2 your unit, 3 enemy unit, 4 your building, 5 enemy building. It is not a player
    number: four-player test, `tools/ownercheck.py`.
  - `actor + 0xa9` non-zero: **shown**; 0 while the fog hides it. The game keeps the enemy's things
    in the fog in memory, *moving*. The reader drops hidden enemy things, and the mod remembers enemy
    buildings where they were last shown, as the game draws them. Right for 140 of 140 things in four
    runs, `tools/fogcheck2.py`.
  - In use: points to itself at `actor + 0x88`; freed leftovers may not.
  - Pieces: a geyser and a mineral field are drawn as several pieces at one place (deduplicated).
    Decorative crystals and geysers stand off the grid real ones use (minerals x.0/y.5, geysers
    x.5/y.5).
- **Where they are**: in small private heap areas (64 KB to 1 MB), ~50 MB in all.
  - Every small read-write private area is searched for the type pointer: 0.3 s for all of them.
  - Each refresh reads only the areas that hold actors: 0.03-0.06 s.
  - All areas are searched again every 4 s in the background, so new units appear (`tools/actorheap.py`).
  - Checked against the bot API: every unit read, kills gone, new units found (`tools/memtest.py`).
- **Camera**: an object of type `SC2_x64.exe+0x2d589f8`; its +0x48 is x, y.
  - There are two such objects; the other stays 0, 0.
  - Found by the same search (`tools/campath2.py`, `tools/scancheck.py`).
- **Game clock** (loops, 22.4 a second): u32 at `SC2_x64.exe+0x571d398`.
  - The same value is at +0x3904e50 and +0x5708f44; the reader takes the middle of the three.
  - Checked in two maps (`tools/camprobe.py`).
- **Top bar**: five text holders 0xc0 apart: minerals, gas, two custom, supply ("12/15").
  - Game string objects: length*4+1 at +0x18, 0x81 at +0x1c, text at +0x20.
  - 55 paths are valid in two games (`tools/uipath_good.txt`, `tools/uicommon.py`); the reader tries 8.
- **The map**: recognised by its mineral fields' places in `data/mapinfo.json`.
  - The table was made from every cached melee map with `tools/mapinfo.py`.
  - It gives the map's name, playable area (for minimap clicks) and start places.
- **Selected unit's panel** (bottom middle). The panel object is reached by `exe+0x402c608 -> +0x3b0`,
  `exe+0x402c7a0 -> +0x320` or `exe+0x4040490 -> +0x8`. These were found with `tools/selpanel.py` and
  held in fresh games on other maps (`tools/selpaths.py`), as Terran, Protoss and Zerg (`tools/seltest.py`).
  - Label frames: panel+0x138 shields, +0x140 health, +0x148 energy. A frame's text object is at
    +0x1d8, and the text holder sits 0x28 into it.
  - The text objects are 0xc0 apart: the name is 4 before health, the attributes 7 before.
  - Frame flags at +0x48: 0x01 means the label is shown (a hidden label keeps its old text: a Probe
    after the Nexus still has "52 / 200" energy). 0x20 means the one-unit panel is shown.
  - Panel+0x188 is 0 for one unit, 1 for a group, 8 with nothing selected.
  - In real time the numbers carry colour tags (`<c val="16E500">45</c> / 45`); the reader strips them.
- **Screen to ground** for clicks: a projective map, measured with `tools/screencal.py` (error under
  0.02). The camera's point shows at the window's middle (0.5, 0.5).
- **A thing's position now**: `GameMemory.where_now(tag)` reads one actor (tag = its address), so [ and ]
  hit a moving worker.
- **The top bar** (`GameMemory.top_bar()`): label frames of type `exe+0x2dc5280` named `ResourceLabel0`..`3`
  and `SupplyLabel`, text object at +0x1d8, text holder 0x28 into it (`tools/topbarframes.py`). Each has
  two copies even offline: the drawn one has flag 0x20 at +0x48 and the text, the other is empty
  (`tools/labelcopies.py`). The static `UI_PATHS` held offline but failed in a match started from the
  menus (2026-12-07), so they are only the fallback.
- **Frames by name**: `GameMemory.frames` keeps every copy of a named frame found; a copy whose type
  pointer changed is dropped when read, the shown one is used.
- **Searching**: a full search reads about 1 GB (0.4-0.6 s). The regular one every 4 s reads the new
  areas and 1/8 of the others (about 0.1 s), so each area is read again every 32 s. Until 2026-12-07
  a full search ran every 4 s (the command card was never all found in the user's game), which made
  the keys and the game slow.
- **A thing drawn anew** (`tools/refinerywatch.py`, `tools/gaswatch.py`): a building gets a new drawn
  thing (a new address) when it is finished; a worker going into a gas building is hidden (+0xa9 = 0),
  then dropped, and comes out as a new drawn thing (often a recycled address) a few seconds later. So
  memplay keeps a thing that went away for 3 s and until a full search has run, and one of the same kind
  showing up where it was is the same thing ("finished" for a building being made). The new drawn thing
  can be in an area no search has marked: hence the full search when something goes missing, and every
  1.5 s while a building you placed waits for its worker.
- **Testing in real time**: the game takes no clicks or keys until its clock runs (loop 0 for the
  first seconds); `tools/menutest.py` waits for loop 50. Another copy of the mod running at the same
  time (the watcher's reader) attaches to the test game too: stop it first.
- **The command card** (`GameMemory.card()`, used by `src/memmenus.py`): 15 frames of type
  `exe+0x2d83090`, named `CommandButton00`..`14` (name at `q(q(frame+8)+0x58)`), 5 across and 3 down,
  found in the small heap areas like the panel. `tools/cardframes.py`, `tools/cardslots.py`.
  - Flags at +0x48: 0x21 shown, 0x02 has a button.
  - The slot at +0x380: +0x0 the button (its id at +0x20: "SCV", "TerranBuild", "Cancel"),
    +0x10 the ability ("CommandCenterTrain"), +0xf0 the unit.
  - +0x3cc bit 0x40: greyed out (a requirement is missing). Not enough minerals is not greyed; the
    mod compares the cost with the top bar.
  - Aiming a target (after Move, a building) leaves only Cancel in slot 14. A submenu (Build Structure)
    is a card with all new buttons.
  - The rect at +0xa8 is in interface units, not pixels. Mouse clicks on the card did nothing in the
    tests (`tools/cardclick.py`), so buttons are pressed with the Standard hotkeys from the game's
    data (`data/buttons.json`). Tested as Terran, Protoss and Zerg with `tools/menutest.py`.

## Not found / not used

- **What a group holds**: the group panel's wireframe buttons are type `exe+0x2d8ede0` (144 of them).
  Each points to its kind's name at +0x230 -> +0x20 ("SCV"). But neither their flags nor any bit of
  their first 0x400 bytes followed the selection after the first group (`tools/bigsel.py`,
  `tools/wirebits.py`, also in real time). The flag at actor+0x6ac only says "was selected once".

- The header-marked array (`0, 0x486920f000000000, 0x10013, 0` before it) holds mostly scenery, not
  the units.
- The linked lists at actor+0xb8 / +0xf8 hold only parts of the units (`tools/actorwalk.py`).
- **Health** of things not selected: not in the drawn data. Only the selected unit's panel shows it.
- The minimap's dot list is a drawing buffer: nothing points to it.
- The simulation's unit records: moving units' positions are scrambled against cheats. They are not
  pursued: unscrambling them would defeat Blizzard's anti-cheat protection.

## Next

1. Idle workers (the idle worker button's number).
2. Building progress and production (the drawn progress bars / the selection panel's queue).
3. What a group holds: another way than the wireframe buttons.
