"""data/models_raw.json (model -> {unit kind: count}, modeltable.py) ->
data/models.json: {"models": {model: kind}, "kinds": {kind: [structure, race]}}.
Kinds are the game's internal names ("SupplyDepot"), as gamedata uses them.
For a model shared by several kinds, the plain kind wins (not a Changeling,
Flying, Burrowed, Lowered... form), then the shortest name. Death models,
effects and helper shapes are dropped. OFFLINE game for the kinds' data.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ptrscan as ps  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import data_pb2  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FORMS = re.compile(r"Changeling|Flying|Burrowed|Lowered|Sieged|Phasing|Uprooted|Test|Keybind|Placement|"
                   r"Injured|AP$|Assault|Fighter|Cocoon|Escort|Shield|Unloading|Weapon", re.I)
NOT_UNITS = re.compile(r"^(decal|sphere|shadow|ring|footprint|blob|placeholder|invisible|fx_|spot|"
                       r"waterripple|helperemitter|physicsprimitives|stereoscopic|raven_scrambler|"
                       r"forcefieldimpact|immortalwarpin|healingward|xelnagatower_memorial|"
                       r"siegetankmorph|bunkerupgrade|changelingbirth|infestedmarineeggmissile)", re.I)
# Matched to the wrong kind in the spawn run (a dying unit's leftovers at the same place).
FIX = {
    "assimilatorex1.m3": "Assimilator", "extractorex1.m3": "Extractor", "refineryex1.m3": "Refinery",
    "vespenegeyser_ex2.m3": "VespeneGeyser", "hatcheryex1mp.m3": "Hatchery",
    "interceptorex2.m3": "Interceptor", "spinecrawlerex1.m3": "SpineCrawler",
    "creeptumorex1.m3": "CreepTumor", "zerglingupgrade.m3": "Zergling", "tankex1.m3": "SiegeTank",
    "siegetank.m3": "SiegeTankSieged", "infestedmarine_ex3.m3": "InfestorTerran",
    "adeptspirit.m3": "AdeptPhaseShift", "pointdefensedrone.m3": "PointDefenseDrone",
    "purifiermp.m3": "Oracle", "snakecaster.m3": "Viper", "symbiote.m3": "Broodling",
    "magneticmine.m3": "KD8Charge", "crystalslow_02.m3": "MineralField",
    "activecrystals.m3": "MineralField", "merccommander.m3": "WarHound", "snowbeast.m3": "Ursula",
    "destructiblerock8x8.m3": "DestructibleRock6x6", "destructiblerockex16x6.m3": "DestructibleRockEx16x6",
    "destructibledebris4x4.m3": "DestructibleDebris4x4", "destructibleice4x4.m3": "DestructibleIce4x4",
    "ghost_alternate.m3": "GhostAlternate", "ghostfemalenova.m3": "GhostNova",
    "splitterling.m3": "Scourge", "purifiermatrix.m3": "MothershipCore", "darkscout.m3": "Scout",
    "queenclassic.m3": "Queen", "redstonelavacritterinjured.m3": "RedstoneLavaCritter",
    "swarmhostspawn.m3": "LocustMP", "swarmhostspawnflyer.m3": "LocustMPFlying",
    "overlordtransport.m3": "OverlordTransport", "sentry_purifier_energy_forcefield.m3": "ForceField",
    "xelnagaacceleratorflying.m3": "AccelerationZoneFlyingLarge",
    "xelnagaaccelerator_field.m3": "AccelerationZoneLarge",
    "xelnagainhibitor.m3": "InhibitorZoneMedium", "xelnagainhibitor_field.m3": "InhibitorZoneMedium",
    "xelnagainhibitorflying.m3": "InhibitorZoneFlyingLarge",
    "xelnagainhibitorflying_field.m3": "InhibitorZoneFlyingLarge",
    "mineralshield.m3": "ResourceBlocker", "primalzergmelee_00.m3": "TestZerg",
    "vikingassault.m3": "VikingAssault", "vikingfighter.m3": "VikingFighter",
    "hellionex1tank.m3": "HellionTank", "crystals_05.m3": "MineralField", "crystals_09.m3": "MineralField",
}
RACE = {1: "Terran", 2: "Zerg", 3: "Protoss"}


def pick(kinds):
    plain = [k for k in kinds if not FORMS.search(k)] or list(kinds)
    return min(plain, key=lambda k: (len(k), k))


def main():
    with open(os.path.join(ROOT, "data", "models_raw.json"), encoding="utf-8") as f:
        raw = json.load(f)
    models = {m: pick(k) for m, k in raw.items() if "death" not in m and not NOT_UNITS.match(m)}
    models.update(FIX)
    game = ps.start_game(steps=2)
    try:
        data, _ = game.request(data=sc.RequestData(unit_type_id=True))
    finally:
        game.close()
    kinds = {}
    for u in data.units:
        if u.name and u.available:
            kinds.setdefault(u.name, [data_pb2.Structure in u.attributes, RACE.get(u.race, "")])
    out = {"models": dict(sorted(models.items())), "kinds": kinds}
    with open(os.path.join(ROOT, "data", "models.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=0, sort_keys=True)
    unknown = sorted({k for k in models.values() if k not in kinds})
    print(f"{len(models)} models, {len(kinds)} kinds; kinds not in the game's data: {unknown}")


if __name__ == "__main__":
    main()
