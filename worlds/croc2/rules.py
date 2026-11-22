"""Logical access rules and goal completion conditions for the Croc 2 Archipelago World."""

from typing import List
from BaseClasses import CollectionState, MultiWorld
from worlds.generic.Rules import set_rule
from .locations import BOSS_LOGIC, CONSUMABLE_NEED, LEVEL_MAPPING, LOCATION_NAME_TO_DATA, LOGIC
from .options import ColoredCrystalsMode, Croc2Options, Goal, ShufflePeteStore
from .regions import VEHICLE_STAGE_WADS


def has_ability(state: CollectionState, player: int, options: Croc2Options, ability_name: str) -> bool:
    """Checks whether the player has unlocked a specific movement or interaction ability."""
    if ability_name in ("Tail Whack", "Butt Stomp", "Long Jump", "High Jump", "Climbing Claws", "Power Gloves", "Mine Cart"):
        return not options.shuffle_abilities.value or state.has(ability_name, player)
    if ability_name == "Lever Wrench":
        return not options.shuffle_levers.value or state.has("Lever Wrench", player)
    if ability_name == "Vehicle License":
        return not options.shuffle_vehicles.value or state.has("Vehicle License", player)
    if ability_name == "Airplane Ammo Feed":
        return not options.shuffle_plane_guns.value or state.has("Airplane Ammo Feed", player)
    # Jellies and Clockwork Gobbos are used up, and the player chooses where. A check behind one of their markers
    # is in logic once as many of that kind are held as the game has markers for it (docs/logic.md).
    return state.has(ability_name, player, CONSUMABLE_NEED.get(ability_name, 1))


def has_all_requirements(
    state: CollectionState,
    player: int,
    options: Croc2Options,
    reqs: List[str],
) -> bool:
    return all(has_ability(state, player, options, r) for r in reqs)


def meets_dnf(
    state: CollectionState,
    player: int,
    options: Croc2Options,
    dnf: List[List[str]],
    level_prefix: str = "",
) -> bool:
    """True if any one alternative is fully held. "@GG" is the stage's Golden Gobbo area."""
    for alternative in dnf:
        ok = True
        for name in alternative:
            if name == "@GG":
                if not can_activate_golden_gobbo(state, player, options, level_prefix):
                    ok = False
                    break
            elif not has_ability(state, player, options, name):
                ok = False
                break
        if ok:
            return True
    return False


def can_activate_golden_gobbo(
    state: CollectionState,
    player: int,
    options: Croc2Options,
    level_prefix: str,
) -> bool:
    """
    Golden Gobbos are locked behind having all 5 Colored Crystals (Red, Blue, Green, Yellow, Purple)
    for that specific level. Once all 5 gems for the stage are received, the Golden Gobbo is activated.
    """
    if options.colored_crystals_mode.value != ColoredCrystalsMode.option_shuffled_in_pool:
        return True
    colors = ("Red", "Blue", "Green", "Yellow", "Purple")
    return all(state.has(f"{level_prefix} - {c} Crystal", player) for c in colors)


REGION_TO_WAD = {
    f"{hub['name']} - {lvl['name']}": lvl["wad"] for hub in LEVEL_MAPPING["hubs"] for lvl in hub["levels"]
}


def set_croc2_rules(multiworld: MultiWorld, player: int, options: Croc2Options) -> None:
    """Applies entrance and location rules across all regions in the Croc 2 world."""
    hubs = LEVEL_MAPPING["hubs"]

    # 1. Hub-to-Hub travel is free: the mod lifts the game's own gate on Swap Meet Pete's travel menu (it
    #    wanted the village's second boss beaten, which needs every stage of the village cleared). A stage door
    #    needs only its key, whichever village it is in.

    # What it takes to have cleared the stages behind some of a village's doors: each door's own needs (its key,
    # a Vehicle License for a vehicle stage) and whatever clearing the stage behind it takes (docs/logic.md).
    clear_dnf_by_stage = {entry["stage"]: entry["clear"] for entry in LOGIC}

    def door_clears(hub: dict, door_nums) -> list:
        out = []
        for lvl in hub["levels"]:
            if lvl["door_num"] not in door_nums:
                continue
            ent = multiworld.get_entrance(f"{hub['name']} Door {lvl['door_num']} Entrance", player)
            needs_key = bool(options.lock_level_access.value) and not (
                hub["id"] == "sailor_village" and lvl["door_num"] == 1
            )
            wad = REGION_TO_WAD.get(ent.connected_region.name if ent.connected_region else "") or ""
            out.append((f"{lvl['name']} Key" if needs_key else None, wad in VEHICLE_STAGE_WADS,
                        clear_dnf_by_stage.get(wad[:4])))
        return out

    def clears_met(state: CollectionState, doors: list) -> bool:
        return all(
            (key is None or state.has(key, player))
            and (not licence or has_ability(state, player, options, "Vehicle License"))
            and (dnf is None or meets_dnf(state, player, options, dnf))
            for key, licence, dnf in doors
        )

    # 2. Per-Hub Entrances (Pete's Store, Stage Doors, Secret Level, Bosses)
    for hub_idx, hub in enumerate(hubs):
        hub_name = hub["name"]
        vip_pass = hub["vip_pass"]

        # Swap Meet Pete's General Store access
        shop_ent = multiworld.get_entrance(f"{hub_name} -> Pete's Store", player)
        if options.shuffle_pete_store.value != ShufflePeteStore.option_vanilla:
            set_rule(shop_ent, lambda state, vp=vip_pass: state.has(vp, player))

        # Stage Door locks (Door 1 in Sailor Village is open by default to guarantee sphere 1 access)
        for lvl in hub["levels"]:
            door_ent = multiworld.get_entrance(
                f"{hub_name} Door {lvl['door_num']} Entrance", player
            )
            needs_key = bool(options.lock_level_access.value) and not (
                hub["id"] == "sailor_village" and lvl["door_num"] == 1
            )
            key_name = f"{lvl['name']} Key"
            # The hook refuses entry to vehicle stages without the Vehicle License, so the door
            # leading to one (wherever Door Shuffle put it) needs the license in logic too.
            target_wad = REGION_TO_WAD.get(door_ent.connected_region.name if door_ent.connected_region else "")
            needs_license = target_wad in VEHICLE_STAGE_WADS
            # The Inca village has two real doors; door slots 3 and 4 are through the big gate, which opens when
            # the stages behind those two doors are cleared (regions.py keeps the gate's two stages there), and
            # come after Dante's Peak. So they need those clears and what the boss takes.
            behind_boss = []
            boss_needs: List[str] = []
            if hub["id"] == "inca_village" and lvl["door_num"] in (3, 4):
                behind_boss = door_clears(hub, (1, 2))
                boss_needs = hub["bosses"][0]["requires"]
            set_rule(
                door_ent,
                lambda state, kn=key_name, nk=needs_key, nl=needs_license, bb=behind_boss, bn=boss_needs: (
                    (not nk or state.has(kn, player))
                    and (not nl or has_ability(state, player, options, "Vehicle License"))
                    and has_all_requirements(state, player, options, bn)
                    and clears_met(state, bb)
                ),
            )

        # Secret Level entrance (requires Golden Gobbos + secret stage abilities)
        sec = hub["secret_level"]
        sec_ent = multiworld.get_entrance(f"{hub_name} -> {sec['name']}", player)
        sec_reqs = sec["requires"]
        req_golden_gobbos = (hub_idx + 1) * 3
        set_rule(
            sec_ent,
            lambda state, reqs=sec_reqs, gg=req_golden_gobbos: (
                state.has("Golden Gobbo", player, gg)
                and has_all_requirements(state, player, options, reqs)
            ),
        )

        # Boss Entrances. Boss doors are left as the game has them: a boss stage opens only when the village's
        # stages are cleared (Dante's Peak: the Inca village's first two), and a village's second boss only after
        # its first is beaten. What a boss stage's own checks need (its crystals, "Defeat <boss>") is on those
        # locations (docs/logic.md), not on the door.
        for boss_num, boss in enumerate(hub["bosses"]):
            boss_ent = multiworld.get_entrance(f"{hub_name} -> {boss['name']}", player)
            first_boss = BOSS_LOGIC[hub_idx * 2] if hub_idx * 2 < len(BOSS_LOGIC) else None
            boss_reqs: List[List[str]] = first_boss["defeat"] if (boss_num == 1 and first_boss) else [[]]
            if boss["wad"] == "T4B1M001":
                stage_clears = door_clears(hub, (1, 2))
            elif hub["id"] == "inca_village":
                stage_clears = door_clears(hub, (1, 2, 3, 4))
            else:
                stage_clears = door_clears(hub, (1, 2, 3, 4, 5))
            if boss["wad"] == "T4B2M001":
                # Dante's Final Fight requires the configured Jigsaw Pieces
                req_jigsaws = options.jigsaw_pieces_required.value
                set_rule(
                    boss_ent,
                    lambda state, reqs=boss_reqs, jp=req_jigsaws, sc=stage_clears: (
                        state.has("Jigsaw Piece", player, jp)
                        and meets_dnf(state, player, options, reqs)
                        and clears_met(state, sc)
                    ),
                )
            else:
                set_rule(
                    boss_ent,
                    lambda state, reqs=boss_reqs, sc=stage_clears: (
                        meets_dnf(state, player, options, reqs) and clears_met(state, sc)
                    ),
                )

    # 3. Location-Specific Rules (Ability requirements + 5 Colored Crystal Golden Gobbo rule)
    first_door_ent = multiworld.get_entrance("Sailor Village Door 1 Entrance", player)
    first_door_region_name = (
        first_door_ent.connected_region.name if first_door_ent.connected_region else ""
    )

    for loc in multiworld.get_locations(player):
        loc_data = LOCATION_NAME_TO_DATA.get(loc.name)
        if not loc_data:
            continue
        reqs = loc_data.get("requires", [])
        cat = loc_data.get("category", "")

        # Mapped stages: the requirement written from the walkthroughs (docs/logic.md) replaces the old guesses.
        dnf = loc_data.get("requires_dnf")
        if dnf is not None:
            level_prefix = loc_data.get("level_prefix") or loc.name.rpartition(" - ")[0]
            if cat == "Golden Gobbos":
                set_rule(
                    loc,
                    lambda state, d=dnf, lp=level_prefix: (
                        meets_dnf(state, player, options, d, lp)
                        and can_activate_golden_gobbo(state, player, options, lp)
                    ),
                )
            elif dnf != [[]]:
                set_rule(loc, lambda state, d=dnf, lp=level_prefix: meets_dnf(state, player, options, d, lp))
            continue

        if cat == "Golden Gobbos":
            level_prefix = loc_data["level_prefix"]
            set_rule(
                loc,
                lambda state, reqs=reqs, lp=level_prefix: (
                    has_all_requirements(state, player, options, reqs)
                    and can_activate_golden_gobbo(state, player, options, lp)
                ),
            )
        elif reqs:
            # Leave the first two Colored Crystals in whatever stage is behind Sailor Village Door 1
            # accessible without abilities so Sphere 1 is always open even with Door Shuffle enabled.
            if (
                loc.parent_region
                and loc.parent_region.name == first_door_region_name
                and (loc.name.endswith(" - Red Crystal") or loc.name.endswith(" - Blue Crystal"))
            ):
                continue
            set_rule(
                loc,
                lambda state, reqs=reqs: has_all_requirements(state, player, options, reqs),
            )

    # 4. Goal / Win Conditions
    def can_defeat_dante(state: CollectionState) -> bool:
        return state.can_reach_location("Inca Village - Defeat Dante's Final Fight", player)

    def has_required_jigsaws(state: CollectionState) -> bool:
        return state.has("Jigsaw Piece", player, options.jigsaw_pieces_required.value)

    def has_required_trophies(state: CollectionState) -> bool:
        return state.has("Trophy", player, options.trophies_required.value)

    if options.goal.value == Goal.option_defeat_baron_dante:
        multiworld.completion_condition[player] = lambda state: can_defeat_dante(state)
    elif options.goal.value == Goal.option_collect_jigsaw_pieces:
        multiworld.completion_condition[player] = lambda state: has_required_jigsaws(state)
    elif options.goal.value == Goal.option_trophy_hunt:
        multiworld.completion_condition[player] = lambda state: has_required_trophies(state)
    elif options.goal.value == Goal.option_all_of_the_above:
        multiworld.completion_condition[player] = lambda state: (
            can_defeat_dante(state)
            and has_required_jigsaws(state)
            and has_required_trophies(state)
        )

