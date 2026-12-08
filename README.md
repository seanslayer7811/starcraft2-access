# StarCraft2 Access

Reads the StarCraft II menus through NVDA (the Windows voice if NVDA is not running) and lets you use them from the keyboard, and in a game against the A.I. it adds a scanner and menus like DoW Access (see "Playing a game"). It is one program: it starts with the game, reads the menus, and a game lobby's own **Start Game** takes you into the match with the gameplay keys and back to the menus afterwards.

It does not use OCR: nothing is read from the picture as text. The 0.1 OCR reader is kept in `old_ocr\` and is not used.

## The .exe (no Python needed)

One file, **StarCraft2 Access.exe**, in your Downloads folder and in the project's `build\dist` folder (made by `build-exe.cmd`). The older **StarCraft2 Access Play.exe** is not needed any more: the lobby's Start Game does what it did.

- Double-click it once. It says "StarCraft 2 Access is on. It starts by itself whenever StarCraft 2 starts", puts a shortcut to itself in your Startup folder (so it is waiting from the moment you sign in to Windows), and waits in the background without a window. Whenever the StarCraft II window opens, however you started the game, it starts the menu reader. Double-clicking it again says it is already on. To stop it starting with Windows, delete `StarCraft2 Access.lnk` from the Startup folder (`shell:startup`); it replaces the older `StarCraft2 Access watcher.cmd`.
- What the .exe writes (your last game choices, the map list, map copies) is in `%LOCALAPPDATA%\StarCraft2 Access\data`, next to the logs. Moving the .exe elsewhere is fine: run it once from its new place and the Startup shortcut follows it.
- The .exe starts the match's game with a clean environment: PyInstaller's own DLL folder, which started programs inherit, made the game close while starting.

## Start and stop (from the source)

- Run `start.cmd`. You hear "StarCraft 2 Access started".
  - If the game is not running, `start.cmd` starts it through Battle.net (`Battle.net.exe --exec="launch S2"`). Running `StarCraft II.exe` directly makes the game close again, so don't use that.
  - Only one reader runs at a time. Running `start.cmd` again just says "StarCraft 2 Access is already running".
- **Ctrl+Shift+Q** in the game turns it off.

## Keys (in the menus)

These work only while the game window is in front and a menu screen is open. In a match the keys go to the game, and the mod says "In a match".

- **Up / Down**: previous or next row. You land on the row's first item, and the whole row is read in order with the states ("4v4 selected", "Antialias checked"). Moving into another part of the screen says its name first ("Tabs.", "Open lobbies list.", "Buttons."); the top and bottom bars are not named.
- **Tab / Shift+Tab**: jump to the next or previous part of the screen: top bar, tabs, the page's content, a list, the buttons under it, bottom bar.
- **Page Up / Page Down**: the previous or next tab of the screen (Lobbies, Melee, Arcade...) or of a dialog (the Options pages, the Hotkeys races, Help's pages).
- **Left / Right**: previous or next item, one at a time, with "3 of 20". In a list it counts the list's rows.
- **Home / End**: first or last item.
- **A letter or digit**: in a list (open lobbies, replays, an open dropdown) the next row starting with it.
- **Enter**: click the item. On a dropdown it opens the list and says which choice is selected; Up/Down go through the choices, Enter picks one, **Escape** closes the list unchanged.
- Every menu of the game is a dropdown now, also the small ones (the filters and sorting on the Custom tabs, Co-op Difficulty, Game mode, Campaign, the Options lists of devices and resolutions). Where the game's own strings give its choices they are named (Game type filter: All, All Melee, Standard Melee, Melee with Mod, Arcade; Expansion: Wings of Liberty to Legacy of the Void; Co-op Difficulty: Casual to Brutal). Where the choices come from the servers or your computer (Map source, Genre, Sort, Resolution, Output Device...) the list's rows are counted when it opens and said as "Choice 1", "Choice 2"..., with the selected one marked. The mod finds the open list by its frame (bright lines, no text is read); `CHOICES` in the log says what it found.
- **Enter on a slider** (volumes, Gamma, scroll speeds...) starts changing it: **Left/Right** (or Down/Up) move it one step (5%, or one value on short scales such as Team Color Intensity 1 to 11), **Home/End** go to the ends, and each change says the new value. **Enter** or **Escape** finishes.
- **Ctrl+Shift+D**: describe the item, with the game's own tooltip text (Options settings).
- **Ctrl+Shift+A**: read everything on the screen.
- **Ctrl+Shift+S**: say where you are: screen, tab and item.
- **Ctrl+Shift+M**: menu reader on or off. While it is off, the arrow keys and Enter go to the game. Turn it off to type in a text box or the chat.
- **F10** (the game's own key) opens the game menu; the mod reads it.

The mouse pointer only moves when you click something (and along the rows of an open list). Resting it on items made the game's tooltips pop up over what the mod looks at.

The order is always: the top bar (Home, Campaign, Co-op, Versus, Custom, Collection, Replays, Invite to party, Profile), the screen's tabs on one row, the screen's content row by row, then the bottom bar (chat box, Friends, Chat channels, Game menu).

**Keep other windows off the game.** The mod clicks with the mouse. If a window is on top of the game where it needs to click (Claude's window, for example), it says "Another window is in front of the game there" and does not click.

`start.cmd` also starts **Hide Claude in games** (`..\hide-claude\`): while a game fills the screen, it minimises Claude's window without taking the focus, and brings it back when the game closes. To have it start with Windows, run `hide-claude\install-autostart.cmd` once. Its games are any window that fills its monitor, plus the programs listed in `hide-claude\games.txt`.

## What it reads

- Every screen's name and its selected tab: Home, Campaign (Official; its Custom tab is the Custom screen's Campaigns), Co-op (Missions, Mutation, Custom), Versus (Training, A.I., Teams, 1v1, Tournaments, Testing), Custom (Lobbies, Melee, Arcade, Campaigns), Collection (its six tabs), Replays.
- Versus: the races, the stages (Training), the A.I. modes, Archon/2v2/3v3/4v4, and the buttons (Play, Ranked, Unranked, Maps, Sign Up, View Schedule), with which one is selected.
- Co-op: the 19 commander portraits with the selected one, the Info/Units/Upgrades tabs, Customize, Play Preview, Ready or Play Mutation, Random Mission, Difficulty.
- Custom: the search boxes, filter menus and buttons (Join Lobby, Create Lobby, Create with Mod, Auto Join, Map Info).
- Campaign: the campaign selection (Wings of Liberty, Heart of the Swarm, Legacy of the Void, Nova Covert Ops) and each campaign's page. A started campaign's page says what the game shows there, read from your save file: the last mission, its description, missions completed and difficulty. Legacy of the Void's prologue, main story and epilogue, Continue or New Campaign, Master Archives or Challenges, and the More menu (Load Saved Game, Watch Cinematic, Story So Far, and New Campaign once started).
- Replays: every replay by name and date (from the replay files), newest first like the game. Enter on a replay past the first 12 scrolls the list to it and selects it. The More menu: Delete the replay, Show in Folder, Rename.
- A game lobby: see "A custom melee game" below.
- Custom, Lobbies tab: the open lobbies, see "Joining an open lobby" below.
- The game menu (F10), Help (its Welcome page; the other pages are pictures and text not read yet) and Options: all nine pages (Graphics, Sound, Mouse and Keyboard, Gameplay, Colors, Social, Language and Region, Observer and Replay) with every checkbox ticked or not, every slider's value, and the dropdowns with their choices. Hotkeys: the race tabs, Allow Toggle Conflicts, Restore Race Defaults, Accept and Cancel.
- A dropdown says its value when you open it (Enter), not while you move past it.

## A custom melee game (Custom, Melee tab, then the lobby)

1. **Melee maps** (Down from the search box) is the mod's own list of the melee maps Battle.net has downloaded to this computer, A to Z, with "All maps, clears the search" first. A letter or digit jumps to the next map starting with it. **Enter** on a map closes the list at once ("Lava Flow, searching"), types its name into the game's search box, searches, and selects the first map found; the keys keep working while the servers search (up to about 12 seconds). Maps the search did not find come last next time, marked "not found last time". It says "Outpost selected, Blizzard's map" when that is Blizzard's map (the logo in the author column); when it is a player-made map with a similar name, it says how many maps matched. "The game found no map named ..." when nothing matched.
2. **Down** goes on to **Create Lobby**.
3. In the lobby, row by row: **Add A.I.** and **Add Player**; each filled slot as a row (**Your race**, **Your handicap**; for each computer player its **difficulty** (Very Easy to Elite), **race**, **build** and **handicap**, named with its team: "Team 2 A.I. difficulty"); then the settings **Category**, **Mode** (1V1, 2V2 ... FFA: it counts the choices the map offers), **Game Duration**, **Game Speed**, **Locked Alliances**, **Game Privacy**; then **Start Game**, **Make Public**, **Quit**. Add A.I. says the new slot ("Slot added: Team 2 A.I. difficulty, ..."). The slots are found on the picture, so 2v2 and bigger lobbies work too.
4. **Escape** in a lobby only hides it. The mod says "Your lobby is hidden", and **End** goes to **Return to lobby** (the badge at the bottom left). **Quit** leaves the lobby.

Not in the lists: colours, empty slots, the Cheater difficulties and durations past 60 minutes (the game's lists scroll there). A dropdown says the value it has when you open it.

**Start Game** starts the match in the official game, as you would expect, and the gameplay keys work in it (see "Gameplay keys in the official game" below). (The takeover described next is switched off, `TAKE_OVER_MATCHES` in `src/menus.py`: you wanted every match in the official game, not restarted.)

With the takeover on, **Start Game** in a lobby of you and the A.I.: the mod reads the lobby (your race; each A.I.'s race, difficulty and build) and says "Zerg against Protoss A.I., Harder, on Lava Flow. StarCraft 2 restarts for the match." StarCraft II closes and opens again straight into that match, with everything in "Playing a game" below. When the match is over, StarCraft II opens on its menus again and the menu reader is back. Nothing else to do: any melee map works, picked with Melee maps or with the game's own list (the mod asks Windows which map file the game has open; nothing is read from the game). A setting the mod has not heard yet (you never opened that dropdown) is looked at when you press Start Game. Colours, handicap and game speed are not carried over (the match is at Faster).

- **Several A.I.s** work when each is on its own team (free for all): Blizzard's bot interface has no teams, so its games are always every player for themselves (tested: three A.I.s on District 10 and Megaton, both 2v2 maps, were all enemies).
- **No A.I.**: "There is no A.I. in this lobby, so the match would end at once. Add A.I. adds one." Start Game again starts it anyway.
- **Not possible**, and started the normal way with a short reason: A.I.s on teams with you or each other, and arcade maps. A lobby with other people starts normally without a word.

## Versus, A.I. tab

**1 v A.I.** and **Play** starts the official match. With the takeover on, it would start the match with the gameplay keys, as above: your race from the race tiles, an A.I. of a random race, on a melee map of this computer at random (not the battle royale or money maps). Its difficulty works like the game's Versus A.I.: it starts at Medium, a win makes the next A.I. one step harder, a loss one step easier (Very Easy to Elite). Archon, 2 v A.I. and 3 v A.I. put you with other people, so they are online matches.

## Gameplay keys in the official game (0.7)

In any match of the official game (offline or online, started from Battle.net as usual), the mod reads what the game draws for you from the game's memory. Nothing is written to the game, and nothing is sent to it but the clicks and the game's own hotkeys you ask for. Only what a sighted player sees: enemies in the fog are left out, and enemy buildings are kept where you last saw them, as the game draws them. When the match begins: "In a match. Control Page Down for the scanner", then "Game on Lava Flow. You are Terran, your base is in the north-west. 14 bases. The enemy starts in the south-east."

- **Ctrl+Page Down / Up**: scanner category (Bases, Units, Buildings, Enemies, Resources; a building you place with \\ is in Buildings at once, "Supply Depot, placed, worker on the way", until the game shows it started); **Shift+Page Down / Up**: subcategory; **Page Down / Up**: the things in it, nearest to your main first, said short ("Marine, at B3, 2 of 6"). **Ctrl+Home / End**: first / last.
- **End**: the camera to the scanner's pick (the mod clicks the minimap) and the mouse onto it. **[** / **]**: left / right click on the pick (select it / order the selected units there); hold Shift to queue. When the pick is already on the screen the click goes straight to it; otherwise the camera goes there first. The mod reads where the pick is the moment you press the key, so a moving worker is still hit.
- **Ctrl+Shift+R** minerals, gas, supply (the top bar); **T** game time; **U** your units; **B** your buildings; **E** enemies seen and last seen; **C** your army and where it is; **O** the pick again; **K** where the camera is; **S** the selected unit's panel (name, health, shields, energy, attributes: "Probe, health 20 of 20, shields 20 of 20, Light, Mechanical"); **J** repeat.
- Said by itself: what you select when it changes (by a click, [, a group key or the game's own keys): "SCV, health 45 of 45", or "Group selected"; units ready and buildings started, units lost, a new enemy unit kind spotted, enemies at your base, supply blocked.
- **Enter**: a menu for the scanner's pick, as in DoW Access (Up, Down, Home, End; Enter uses an entry; Escape closes):
  - Your unit or building: the mod selects it (the camera goes there and it is clicked), then lists its command card as the game shows it right now: "Train SCV, 50 minerals, 1 supply, key S. Basic worker unit. Can gather resources..." Every entry has its cost, the game's hotkey and its tooltip; one you can't use says why ("can't: needs 50 more minerals", "can't: needs Barracks"). A button that opens more buttons (Build Structure, Select Larva) opens them as the next menu; Escape closes it in the game too. Then "Select all of this kind on the screen" and "Information" (the panel and the unit's description).
  - A button that needs a target (Move, Attack, Patrol, an ability): "pick a target with the scanner and press Enter"; move the scanner to it and press Enter. Escape cancels.
  - An enemy: attack it, or attack it with the whole army (F2); Information.
  - A base, minerals, gas, a rock: move or attack move there (the selection or the army), build a town hall at a free base, build gas on a free geyser, mine there with the nearest worker, attack a rock.
  - With nothing picked: the menu of what is selected now (whatever you selected with the game's keys).
- **\\** (the key below Enter): the nearest worker (to the scanner's pick, or to your main) is selected and its build menu opens: the basic and advanced buildings together, each with cost, hotkey, tooltip, and why you can't yet. Choosing one starts placing: **Ctrl+Down / Up** go through free spots near the pick ("Spot 3 of 24, 12 north-west"; Protoss near a Pylon, halls at free bases, gas on free geysers), **Enter** builds there (a spot the game refuses is skipped, the next is tried), **Escape** stops.
- **Shift+Enter** opens the game's chat (plain Enter is the mod's menu in a match); the mod then leaves every key to the chat until Enter sends or Escape closes it.
- Buttons are pressed with the game's **Standard** hotkeys, so keep the Standard hotkey profile (Options, Hotkeys). Names, tooltips and hotkeys come from the game's own data (`data/buttons.json`, made with `tools\buildbuttons.py`).
- Not yet: what a group holds (the group panel's wireframes did not follow the selection reliably in memory), production and building progress, idle workers.

How: `src/memreader.py` and `src/memplay.py`, notes in `docs/memory-notes.md`. The places in memory are for game build 5.0.17 (Base98745). After a game update the mod says the keys may read wrong things until it is updated. The map is recognised by its mineral fields from `data/mapinfo.json` (the melee maps in your Battle.net cache, made with `tools\mapinfo.py`). On another map the mod still works, but it guesses the enemy start and the minimap.

## Online matches

The gameplay keys above work in online matches too. You chose this knowing Blizzard's Warden can see programs that read the game. The menus, the lobbies and the Victory and Confirm Exit dialogs work as everywhere.

## Joining an open lobby (Custom, Lobbies tab)

The game draws its lobby list as a picture, so the mod takes the open lobbies from **sc2arcade.com**, a public site that watches the same Battle.net lobbies. It asks only for your region's list (the region comes from your `Documents\StarCraft II\Accounts` folder: 1 is Americas, 2 Europe, 3 Korea); nothing about you is sent.

1. Custom, then Page Down to the **Lobbies** tab (or Enter on it). Tab goes to the **Open lobbies list**.
2. Its first row says how many lobbies are open and how fresh the list is; **Enter** there updates it. The list also updates by itself every 20 seconds while the tab is open.
3. Each row is a lobby, fullest first: "Direct Strike, 3v3, 5 of 6 players, host LegioX, open 1 minute". **Ctrl+Shift+D** says who else is in it and how many slots are open. A letter jumps to the next lobby whose map starts with it.
4. **Enter** on a lobby types its map into the game's lobby filter, filters, and selects the first lobby the game shows. Then the focus is on **Join Lobby**: Enter joins. When several lobbies of that map are open, the mod says so: the first one the game lists may be another host's.
5. "That lobby has closed or started" when a lobby you are on goes away in an update.
6. **Create a lobby** (in the buttons under the list) goes to the Melee tab, which opens on its map chooser.

## Choosing a map and creating a lobby (Melee and Arcade tabs)

Both tabs open with the focus on their map chooser: **Melee maps** (the melee maps on this computer) and **Arcade maps** (the 100 most played arcade maps of your region, from sc2arcade.com). Enter opens it; a letter jumps; Enter on a map types its name into the tab's search box, searches, and selects the first result. Then the focus moves to **Create Lobby** by itself ("Lava Flow selected, Blizzard's map. Create Lobby, button"), so Enter creates the lobby. Down from the chooser also goes straight to Create Lobby. The first entry of each chooser clears the search.

## When a match ends, and Confirm Exit

- **Victory or Defeat**: in a match the mod asks the game's Client API (`/game`) about once a second for your result. When it turns from Undecided to Victory or Defeat, it says "Victory! Score Screen, button, 1 of 4". Up/Down go through **Score Screen**, **Rewind**, **Return To Game** and **Quit** (Quit is not on every result screen), Enter presses it, Escape is Return To Game. Your player is found by your Battle.net name, taken from the `<name>_<number>@<region>.lnk` the game puts in `Documents\StarCraft II`.
- **Alt+F4** (and **Exit Game** in the game menu): the game asks "Confirm Exit. Are you sure you want to exit StarCraft II?" and the mod reads it: **Yes** and **No** with Up/Down, Enter answers, Escape is No.
- Both dialogs are answered with the game's own hotkeys (S, W, R, Q; Y, N), so no place on the screen is needed. Pressing those letters yourself works too.

## What it cannot read yet

Anything that comes from the servers has no source without OCR (other than the open lobbies above): the names in the game's own melee map list (the mod's Melee maps list above works around it), arcade games, player names, the store, the weekly mutation's name, the news. These lists are named ("Open lobbies list") and say so.

Also server-side or pictures only: friend names in the Friends panel, achievements, the Hotkeys grid of unit pictures, the language and display lists (Refresh Rate, Resolution, Background Model, Speech and Text Language), your hotkey profiles, the blocked-players lists.

Not done yet: Collection's items, Help's pages other than Welcome, and dialogs that come up now and then (the Co-op welcome, a new season, rewards). When an unknown dialog dims the screen, the mod says so and lets the keys go to the game (Escape usually closes it). A campaign's mission screens (the ship, the armory) are part of a match, so they come with gameplay.

## How it works

- The mod is a separate program and sends nothing to Blizzard. In the menus it never touches the game process. In a match it reads the game's memory (read only, never written) for the gameplay keys. StarCraft II's anti-cheat (Warden) can see programs that read the game.
- **Which screen**: the game's own Client API (`http://127.0.0.1:6119/ui`), which Blizzard made for streaming overlays. It names the open screens (`ScreenHome`, `ScreenMultiplayer`, `ScreenBattleLobby`, ...). It does not name tabs or dialogs.
- **What is on it**: `src/menudata.py` lists each screen's items with their place on the screen. The words are the game's own strings, read from the game's files by `tools/casc.py` and `tools/build_strings.py` (`data/ui_strings.json`). Places are in units of a 1456 x 819 frame, measured at 3840 x 2160 (16:9).
- **What is selected**: while the game is in front, the mod copies its part of the screen (what Windows already shows). It used `PrintWindow` before 0.3.1, but that made the game redraw into a copy and showed as black flashes. The mod measures how bright a small spot is at each tab or choice; the brightest one in its group, by a clear margin, is the selected one. Checkboxes are ticked when their box is bright.
- **Dialogs and pages**: each known dialog has a saved small picture of its title area and of a second spot (`data/fingerprints/`, made with `tools/fingerprint.py`); either one matching is enough, so a tooltip over the title does not lose the dialog. Campaign pages are told apart the same way (`menudata.State`). The mod compares the spots with the saved pictures; it does not read them.
- **Sliders**: the knob is the bright run just above the slider's line; its place along the line is the value. Changing a slider drags the knob with the mouse.
- **Campaign progress**: `src/campaigns.py` opens your `Saves\<Campaign>CampaignSave.SC2Save` (an MPQ archive) and takes the campaign page's own text from its `save.details` part.
- **Keys**: a low-level keyboard hook in the mod's own process. A key the mod uses never reaches the game. Keys are only taken while the game window is in front.

## Files

- Log: `%LOCALAPPDATA%\StarCraft2 Access\sc2-access.log`. The two previous runs are kept as `-previous` and `-previous2`. `SPOKEN` is everything said, `SCREENS` what the Client API reported, `VIEW` and `DIALOG` what the mod worked out, `KEY` and `CLICK` what you pressed.
- `src/scanner.py`: the scanner (categories, bases and their town hall spots). `src/play.py`: games against the A.I. `src/sc2api.py` (starting the game for the API), `src/maplist.py`, `src/gamedata.py` (who builds and trains what). `src/watch.py`: starts the reader with the game.
- `src/menus.py`: the reader (keys, focus, speech). `src/menudata.py`: the screens. `src/lobbies.py`: the open lobbies from sc2arcade.com (`LOBBIES` in the log). `src/openmap.py`: which cached map the game has open (Windows' Restart Manager; `LOBBY map` in the log). `src/clientapi.py`, `src/gamewin.py` (window picture and spots), `src/replays.py`, `src/campaigns.py`, `src/speech.py`, `src/keyhook.py`, `src/mouse.py`, `src/keys.py` (typing into the game; its keys carry a mark so the reader's own hook lets them through), `src/log.py`. `data/fingerprints/` also holds `blizzard_author`, `team_header` and `lobby_badge` for the Melee list and the lobby.

## Tools

- `tools\casc.py`: reads the game's data archive (`SC2Data`) without any extra library. `scan` lists every stored file with a guess at what it is, `dump` writes the interface layouts and string tables to `data\casc\`, `grep TEXT` finds them.
- `tools\build_strings.py`: merges the string tables into `data\strings.json` and `data\ui_strings.json`; `find TEXT` looks up a string. Run `casc.py scan`, `casc.py dump` and this again after a game patch.
- `tools\spots.py`: measures spots in the game window (`spots.py race` shows how lit each race tile is).
- `tools\fingerprint.py NAME x,y,w,h` saves a dialog's title picture (`NAME_2` for its second spot); `--test` shows how well each matches now.
- `tools\slider.py y x0 x1` finds a slider's knob; `scan` shows the brightness along it.
- `tools\watch_ui.py`: prints the Client API's screens whenever they change.
- `tools\maps.py` (or `src\maplist.py`): lists the melee maps in the Battle.net cache.
- `tools\mapscan.py [name]`: loads every melee map through the API (not in real time, a small window) and checks the scanner on it: the bases found, B1 at your town hall, a base at every start, the game taking a town hall at every base spot, every category and result said without an error, the menus and the spot lists. Report in `data\mapscan.txt`. 2026-12-06: 40 maps, all right except BR: Alaeni Enclave (a 32-player battle royale map that starts you away from any minerals). `tools\apitest.py` and `tools\selecttest.py` check starting a game and selecting through the API.

## Setup

- Python 3.12. The packages are in `.venv` (`requirements.txt`). To set it up again:
  `python -m venv .venv` then `.venv\Scripts\python -m pip install -r requirements.txt`
- `nvda\nvdaControllerClient.dll` is the 64-bit NVDA controller client.

## Start with the game

Run `install-autostart.cmd` once by double-clicking it in File Explorer (`start.cmd` and `play.cmd` also run it the first time). Not from the Claude app's terminal: that runs inside Claude's own container, and the Startup entry would not reach Windows. From then on a small watcher (`watch.cmd`, `src\watch.py`) starts with Windows and waits for StarCraft II: when the game window opens, it starts the menu reader and Hide Claude in games. Turning the reader off with Ctrl+Shift+Q keeps it off until the game is started again. To stop the watcher starting with Windows, delete `StarCraft2 Access watcher.cmd` from your Startup folder (`shell:startup`). Its log is `%LOCALAPPDATA%\StarCraft2 Access\watch.log`.

## Playing a game (0.5: scanner and menus as in DoW Access)

Games against the A.I. are played through Blizzard's own bot API (`s2clientprotocol`). It gives the mod the game state (your units and buildings, what you can see of the enemy, resources, production) and takes commands, offline and supported by Blizzard. It works only for games the mod starts itself, so the mod starts them for you from the game's own lobby:

1. Versus, A.I. tab, **1 v A.I.**, **Play**; or Custom, Melee tab, a map, **Create Lobby**.
2. In a lobby, **Add A.I.** and set its race, difficulty and build, and your race.
3. **Start Game** (see "A custom melee game" and "Versus, A.I. tab" above). StarCraft II starts again on its own, full screen, and you are in the game. You play it as usual with the game's own keys (F2 selects the army, control groups, hotkeys); the mod talks and adds the keys below.
4. When the game ends it says Victory or Defeat, and a few seconds later StarCraft II goes back to its menus.

From the source there is also `play.cmd`, the same game without the menus. Its console window asks, one question at a time: your race, the A.I.'s race, the A.I.'s difficulty, the map. Type a number (or the start of a name) and Enter; Enter alone keeps the answer from last time. `play.cmd --again` skips the questions and plays the last game again. The maps are the melee maps Battle.net has downloaded (games you played or watched); the mod copies each to `data\maps\` as an `.SC2Map`, the only kind the game opens. Close the StarCraft II you started from Battle.net first (two copies at once are slow); at the end, Alt+Tab back to the console and press Enter to close it.

Scanner (as in DoW Access):
- **Ctrl+Page Down / Ctrl+Page Up**: category: Bases, Units (only yours), Buildings (yours), Enemies, Resources. An empty one is skipped, except Enemies ("Enemies, none in sight").
- **Shift+Page Down / Shift+Page Up**: subcategory. Units: All, Idle, Workers, Army, then each kind. Enemies: All, Units, Buildings, then each kind. Resources: Minerals, Gas.
- **Page Down / Page Up**: next or previous result, nearest to your main first. A result says what it is and does (mining, idle, making Marine 40 percent, 12 of 16 workers, health if hurt), where it is ("in your main", "at B3", or "45 north-east" from your main) and "2 of 9".
- Bases are numbered like DoW Access's points: **B1** is your main, B2 the base a worker reaches next, and so on; a number stays with its base all game. They are said by number and owner: "B3 empty", "B5 enemy", "B5 enemy, last seen", "B7 not seen", with "a start" (a place a player can start), "rich", "blocked by rocks".
- **Shift+Down / Shift+Up**: the map's start positions: "Start 1 of 2, yours", "Start 2 of 2, B10 not seen, a start, 148 north-west".
- **End**: the camera to the result (and the mouse to it, in the middle of the screen). **[** and **]**: left and right click there (Shift+[ and Shift+] queue, as Shift-click does). So a game hotkey that wants a place (A for attack, a building's hotkey) can be finished with [.
- Only what the game shows you is told: your own things, enemies in sight, and enemy buildings where you last saw them ("last seen"). Enemy units out of sight are not listed.

**Enter** opens a menu on the scanner's result (Up, Down, Home, End, Enter, Escape):
- Your own unit or building: it is selected (the camera goes to it, so the game's own hotkeys work on it next), and its actions are listed, as the game offers them: train, build, research, upgrades, modes (lift off, siege), abilities, each with its cost, what you are short of ("can't: needs 50 more minerals"), the supply and the game's hotkey ("key B then S"). Then "Select all of this kind on the screen" and Information.
- An action that needs a place or a target says "pick a place or a target with the scanner and press Enter"; Escape cancels.
- An enemy: attack it with the selection, or with the whole army; move or attack move there; Information.
- A base, minerals, gas or a rock: build a town hall at a free base, mine there with the selected workers, build a Refinery (Assimilator, Extractor) on free gas, attack rocks; move or attack move the selection or the army there.
- With nothing picked: the selection's actions.
- **Shift+Enter** opens the game's chat; the mod leaves every key to it until Enter or Escape.

Building:
- **\\** (the key below Backspace): the build menu of the worker nearest to the scanner's result (or to your main): every building it can start now, with cost, shortfall and hotkey, then the ones it can't yet and why ("can't: needs Barracks").
- Choosing one starts placing: **Ctrl+Down / Ctrl+Up** go through the free spots ("Spot 3 of 20, 12 north-west"), near the building, base or start you picked with the scanner, or near your main; the mining side of a base is left free, Barracks, Factories and Starports keep room for an add-on, Protoss buildings are in a Pylon's power. Town halls go through the free bases, gas buildings through the free geysers. **Enter** builds there (the worker goes back to mining afterwards), **Escape** cancels, **End** shows the spot.

Status keys (Ctrl+Shift with a letter; A, D, M, Q and S stay the menu reader's):
- **R** resources and supply, **T** game time, **U** your units and what is being made, **B** your buildings, **C** your army and where it is, **E** the enemies you can see, **I** idle workers, **V** what is selected, **O** information on the scanner's result (health, shields, energy, upgrades, cargo...), **J** the last thing said again.
- **L** sends idle workers to mine, **W** trains a worker, **N** more supply, **G** takes the nearest free gas, **K** the whole army attacks the nearest known enemy building (or the enemy start), **H** the army comes home. **F** the quick build menu (the mod picks the spot), **P** the train menu.

It speaks on its own: what you select with the game's own keys and clicks ("12 Marines, 2 Medivacs"), units and buildings finished, buildings started, units lost and enemies killed, "under attack" with the place, enemy kinds seen for the first time, enemies at your base, supply blocked, research done, nuclear launch and Nydus worm. Places are said in words: "in your main base", "close north-east of your base", "far south of your base", "at the enemy's main base".

It shows only what you can see: enemies in the fog are not reported. The log is `%LOCALAPPDATA%\StarCraft2 Access\play.log`.