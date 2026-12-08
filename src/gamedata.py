"""Names and costs of units, and what builds or trains what.

Names and costs come from the game itself (RequestData). The game does not
say which building trains which unit, so that is listed here, by the game's
internal names ("SupplyDepot", "Marine").
"""
import re

WORKER = {"Terran": "SCV", "Protoss": "Probe", "Zerg": "Drone"}
SUPPLY = {"Terran": "SupplyDepot", "Protoss": "Pylon", "Zerg": "Overlord"}
GAS = {"Terran": "Refinery", "Protoss": "Assimilator", "Zerg": "Extractor"}
TOWNHALLS = {"CommandCenter", "OrbitalCommand", "PlanetaryFortress", "Hatchery", "Lair",
             "Hive", "Nexus", "CommandCenterFlying", "OrbitalCommandFlying"}
WORKERS = {"SCV", "Probe", "Drone", "MULE"}

# Structures a worker can start, in the order the build menu lists them.
BUILD = {
    "Terran": ["SupplyDepot", "Refinery", "Barracks", "EngineeringBay", "Bunker",
               "MissileTurret", "SensorTower", "Factory", "GhostAcademy", "Starport",
               "Armory", "FusionCore", "CommandCenter"],
    "Protoss": ["Pylon", "Assimilator", "Gateway", "Forge", "CyberneticsCore",
                "PhotonCannon", "ShieldBattery", "TwilightCouncil", "RoboticsFacility",
                "Stargate", "TemplarArchives", "DarkShrine", "RoboticsBay", "FleetBeacon",
                "Nexus"],
    "Zerg": ["Extractor", "SpawningPool", "EvolutionChamber", "RoachWarren", "BanelingNest",
             "SpineCrawler", "SporeCrawler", "HydraliskDen", "InfestationPit", "Spire",
             "NydusNetwork", "LurkerDenMP", "UltraliskCavern", "Hatchery"],
}
# Add-ons, built by the production building itself.
ADDONS = {"BarracksTechLab": "Barracks", "BarracksReactor": "Barracks",
          "FactoryTechLab": "Factory", "FactoryReactor": "Factory",
          "StarportTechLab": "Starport", "StarportReactor": "Starport"}

# Who trains what.
TRAIN = {
    "CommandCenter": ["SCV"], "OrbitalCommand": ["SCV"], "PlanetaryFortress": ["SCV"],
    "Barracks": ["Marine", "Reaper", "Marauder", "Ghost"],
    "Factory": ["Hellion", "WidowMine", "Cyclone", "SiegeTank", "HellionTank", "Thor"],
    "Starport": ["VikingFighter", "Medivac", "Liberator", "Raven", "Banshee", "Battlecruiser"],
    "Nexus": ["Probe", "Mothership"],
    "Gateway": ["Zealot", "Stalker", "Sentry", "Adept", "HighTemplar", "DarkTemplar"],
    "RoboticsFacility": ["Observer", "WarpPrism", "Immortal", "Colossus", "Disruptor"],
    "Stargate": ["Phoenix", "Oracle", "VoidRay", "Tempest", "Carrier"],
    "Larva": ["Drone", "Overlord", "Zergling", "Roach", "Hydralisk", "Infestor", "SwarmHostMP",
              "Mutalisk", "Corruptor", "Viper", "Ultralisk"],
    "Hatchery": ["Queen"], "Lair": ["Queen"], "Hive": ["Queen"],
}

# Not counted as army: they do not fight, or are part of something else.
NOT_ARMY = WORKERS | {"Larva", "Egg", "Overlord", "OverlordTransport", "Overseer",
                      "OverseerSiegeMode", "Queen", "AutoTurret", "Interceptor", "Broodling",
                      "Changeling", "ChangelingMarine", "ChangelingZealot",
                      "ChangelingZergling", "LarvaEgg", "BroodlingEscort", "CreepTumor",
                      "CreepTumorBurrowed", "CreepTumorQueen", "LocustMP", "LocustMPFlying",
                      "AdeptPhaseShift", "Larva"}
# Never announced when they appear.
QUIET = {"Larva", "Egg", "LarvaEgg", "Broodling", "Interceptor", "CreepTumor",
         "CreepTumorBurrowed", "CreepTumorQueen", "LocustMP", "LocustMPFlying",
         "AdeptPhaseShift", "AutoTurret", "BroodlingEscort", "KD8Charge",
         "ParasiticBombDummy", "DisruptorPhased", "BanelingCocoon", "RavagerCocoon",
         "LurkerMPEgg", "BroodLordCocoon", "OverlordCocoon", "TransportOverlordCocoon"}

# Directions on the map (the top of the minimap is north).
COMPASS = ["east", "north-east", "north", "north-west", "west", "south-west", "south",
           "south-east"]


def spoken(name):
    """'SupplyDepotLowered' -> 'Supply Depot Lowered', 'SwarmHostMP' -> 'Swarm Host'."""
    name = re.sub(r"MP(?=[A-Z]|$)", "", name)
    special = {"VikingFighter": "Viking", "VikingAssault": "Viking (landed)",
               "HellionTank": "Hellbat", "SiegeTankSieged": "Siege Tank (sieged)",
               "WidowMineBurrowed": "Widow Mine (burrowed)", "SupplyDepotLowered": "Supply Depot",
               "LiberatorAG": "Liberator (sieged)", "ThorAP": "Thor",
               "WarpPrismPhasing": "Warp Prism (phasing)", "ObserverSiegeMode": "Observer",
               "OverseerSiegeMode": "Overseer", "OverlordTransport": "Overlord",
               "LurkerBurrowed": "Lurker (burrowed)"}
    if name in special:
        return special[name]
    return re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name)


def unspoken(words):
    """'Supply Depot' -> 'SupplyDepot' (to look a spoken name up again)."""
    return words.replace(" ", "")


def plural(word):
    if word.endswith("Colossus"):
        return word[:-2] + "i"
    if word.endswith(("s", "x", "ch")):
        return word + "es"
    if word.endswith(")"):
        head, _, tail = word.partition(" (")
        return plural(head) + " (" + tail
    return word + "s"


def count(n, name):
    """'1 Marine', '3 Marines'."""
    return f"{n} {name if n == 1 else plural(name)}"
