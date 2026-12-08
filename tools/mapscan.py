"""Load every melee map through the API and check the scanner on it.

    mapscan.py [name prefix] [--race Protoss]

For each map: start a game (not realtime), look once, and check that
- the bases were found, the main is B1 and its spot is where the town hall stands,
- every start position has a base, and every base spot takes a town hall (query),
- every category, subcategory and result can be said without an error,
- neutral things the scanner does not know are listed (to name them),
- the build menu, the town hall's and a worker's menus and the spot lists work.
The report goes to data/mapscan.txt.
"""
import os
import sys
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import log as logmod  # noqa: E402
logmod.use("mapscan")

import sc2api  # noqa: E402
import maplist  # noqa: E402
import play  # noqa: E402
import scanner as scan  # noqa: E402
import gamedata as gd  # noqa: E402
from s2clientprotocol import common_pb2 as common  # noqa: E402
from s2clientprotocol import query_pb2  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

REPORT = os.path.join(ROOT, "data", "mapscan.txt")


def check_map(game, name, path, race, out):
    problems = []
    created, _ = game.request(create_game=sc.RequestCreateGame(
        local_map=sc.LocalMap(map_path=maplist.playable_path(name, path)),
        player_setup=[sc.PlayerSetup(type=sc.Participant, race=race),
                      sc.PlayerSetup(type=sc.Computer, race=common.Random, difficulty=sc.VeryEasy)],
        realtime=False))
    if created.HasField("error"):
        return [f"create failed: {created.error_details or created.error}"]
    joined, _ = game.request(join_game=sc.RequestJoinGame(race=race, options=play.interface_options()))
    game.request(step=sc.RequestStep(count=4))
    choice = {"race": sc.Race.Name(race) if hasattr(sc, "Race") else "Terran"}
    choice = {"race": {common.Terran: "Terran", common.Zerg: "Zerg", common.Protoss: "Protoss"}[race]}
    m = play.Match(game, joined.player_id, choice, headless=True)
    obs, _ = game.request(observation=sc.RequestObservation())
    m.obs = obs
    m._update(obs)
    out.append(f"  map name in game: {m.map_name}; starts {len(m.all_starts)}; bases {len(m.bases)}")

    # Bases.
    halls = [u for u in m.mine() if m.raw_name(u.unit_type) in gd.TOWNHALLS]
    if not m.bases:
        problems.append("no bases found")
    else:
        b1 = m.bases[0]
        if not halls or scan.dist(b1.spot, halls[0].pos) > 0.6:
            problems.append(f"B1 spot {b1.spot.x},{b1.spot.y} is not the town hall at "
                            f"{halls[0].pos.x if halls else '?'},{halls[0].pos.y if halls else '?'}")
        for s in m.all_starts:
            if not any(scan.dist(b.spot, s) < 1 for b in m.bases):
                problems.append(f"start {s.x},{s.y} has no base (nearest "
                                f"{min(scan.dist(b.spot, s) for b in m.bases):.1f} away)")
        starts_marked = sum(1 for b in m.bases if b.start)
        if starts_marked != len(m.all_starts) + 1:   # the game lists only the others
            problems.append(f"{starts_marked} bases marked start, {len(m.all_starts) + 1} starts")
        for b in m.bases:
            if len(b.minerals) < 6 or len(b.geysers) != 2:
                out.append(f"  note: B{b.number} has {len(b.minerals)} minerals, {len(b.geysers)} geysers")
        # Does each free spot take a town hall?
        worker = m.workers()[0]
        hall_ability = m.unit_data[m.by_name[{"Terran": "CommandCenter", "Protoss": "Nexus",
                                              "Zerg": "Hatchery"}[m.race]]].ability_id
        for b in m.bases:
            if b.blocked:
                near = sorted({m.raw_name(u.unit_type) for u in m.units if u.alliance == play.NEUTRAL
                               and scan.dist(u.pos, b.spot) < 8 and not scan.is_mineral(m.raw_name(u.unit_type))
                               and not scan.is_geyser(m.raw_name(u.unit_type))})
                out.append(f"  blocked: B{b.number} at {b.spot.x},{b.spot.y}: {b.blocked}; near: {near}")
        free = [b for b in m.bases if b.number != 1 and not b.blocked]
        reply, _ = game.request(query=query_pb2.RequestQuery(placements=[
            query_pb2.RequestQueryBuildingPlacement(
                ability_id=hall_ability, target_pos=common.Point2D(x=b.spot.x, y=b.spot.y),
                placing_unit_tag=worker.tag) for b in free], ignore_resource_requirements=True))
        for b, r in zip(free, reply.placements):
            if r.result != play.SUCCESS:
                problems.append(f"B{b.number} spot {b.spot.x},{b.spot.y} refused a town hall: "
                                f"{play.error_pb2.ActionResult.Name(r.result)}")
        if m.visible_at(m.home) != 2:
            problems.append(f"visibility at home reads {m.visible_at(m.home)}, not 2")

    # Every category, subcategory and result, as the keys would say them.
    sc_ = m.scanner
    for c, cat in enumerate(scan.CATEGORIES):
        try:
            subs = sc_.subcategories(c)
        except Exception:
            problems.append(f"{cat}: {traceback.format_exc()}")
            continue
        out.append(f"  {cat}: " + ", ".join(f"{s} {len(r)}" for s, r in subs))
        for s, (sub_name, results) in enumerate(subs):
            sc_.category, sc_.sub, sc_.index = c, s, 0
            for i in range(len(results)):
                sc_.index = i
                try:
                    text = sc_.say_result(sc_._sorted(results))
                except Exception:
                    problems.append(f"{cat}/{sub_name}: {traceback.format_exc()}")
                    break
                if s == 0 and (cat in ("Bases", "Objects") or i < 3):
                    out.append(f"    {text}")
    # Neutral things the scanner leaves out.
    unknown = {}
    for u in m.units:
        if u.alliance == play.NEUTRAL:
            raw = m.raw_name(u.unit_type)
            if not (scan.is_mineral(raw) or scan.is_geyser(raw) or scan.object_kind(raw)
                    or "Dummy" in raw or "Indicator" in raw):
                unknown[raw] = unknown.get(raw, 0) + 1
    if unknown:
        out.append("  not in the scanner: " + ", ".join(f"{k} {v}" for k, v in sorted(unknown.items())))
    objects = {}
    for u in m.units:
        if u.alliance == play.NEUTRAL and scan.object_kind(m.raw_name(u.unit_type)):
            objects[m.raw_name(u.unit_type)] = objects.get(m.raw_name(u.unit_type), 0) + 1
    if objects:
        out.append("  objects: " + ", ".join(f"{k} {v}" for k, v in sorted(objects.items())))

    # Menus and spots.
    try:
        m.said.clear()
        m.do_build_menu()
        out.append(f"  build menu: {m.said[-1] if m.said else ''} | "
                   + " | ".join(label for label, _ in (m.menu or [])[:4]))
        depot = m.by_name[gd.SUPPLY[m.race]] if m.race != "Zerg" else m.by_name["SpawningPool"]
        ability = m.unit_data[depot].ability_id
        m.menu = None
        m.start_placing(ability, m.workers()[0].tag, depot)
        if m.placing is None:
            problems.append(f"no spots for {m.raw_name(depot)}: {m.said[-1:]}")
        else:
            out.append(f"  spots: {m.said[-1]}")
            m.placing = None
        hall = halls[0]
        entries = m.ability_entries(hall, [hall.tag])
        out.append("  town hall menu: " + " | ".join(label for label, _ in entries))
        worker = m.workers()[0]
        entries = m.ability_entries(worker, [worker.tag])
        out.append(f"  {m.raw_name(worker.unit_type)} menu: {len(entries)} entries, "
                   + " | ".join(label for label, _ in entries[:3]))
    except Exception:
        problems.append("menus: " + traceback.format_exc())
    game.request(leave_game=sc.RequestLeaveGame())
    return problems


def main():
    args = sys.argv[1:]
    race = common.Terran
    if "--race" in args:
        i = args.index("--race")
        race = getattr(common, args[i + 1])
        del args[i:i + 2]
    want = args[0].lower() if args else ""
    maps = [(n, p) for n, p in maplist.melee_maps() if n.lower().startswith(want)]
    out = []
    bad = 0
    game = None
    started = time.time()
    try:
        for n, (name, path) in enumerate(maps, 1):
            print(f"{n}/{len(maps)} {name}", flush=True)
            out.append(f"{name}")
            for attempt in range(2):
                if game is None:
                    game = sc2api.Game(fullscreen=False)
                    game.connect()
                try:
                    problems = check_map(game, name, path, race, out)
                    break
                except Exception as e:
                    out.append(f"  (attempt {attempt + 1}: {e}; restarting the game)")
                    game.close()
                    game = None
                    problems = [f"crashed: {e}"]
            if problems:
                bad += 1
                out += [f"  PROBLEM {p}" for p in problems]
            print("  " + ("; ".join(problems) if problems else "ok"), flush=True)
    finally:
        if game is not None:
            game.close()
        out.append(f"\n{len(maps)} maps, {bad} with problems, {round(time.time() - started)} s")
        with open(REPORT, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
    print(f"{len(maps)} maps, {bad} with problems. Report: {REPORT}")


if __name__ == "__main__":
    main()
