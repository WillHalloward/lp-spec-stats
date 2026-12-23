"""Counting rules the report builders share, on small made-up logs."""

from types import SimpleNamespace

import pytest

import wcl_synthesis
from report_builders.coiled_altar.analyze import _count_blasts
from report_builders.coiled_altar_mythic.analyze import Analysis as CoiledMythic
from report_builders.sentinels.analyze import Analysis as Sentinels
from report_builders.sszorak.analyze import Analysis as Sszorak
from report_builders.twin_fangs.analyze import Analysis as TwinFangs
from report_builders.ulatek.analyze import Analysis as Ulatek
from report_builders.ulatek_mythic import spells as mythic
from report_builders.ulatek_mythic.analyze import Analysis as UlatekMythic


def ev(sec, **kw):
    return {"fight": 7, "timestamp": round(1000 + sec * 1000), **kw}


def death(sec, who):
    return ev(sec, targetID=who)


def cast(sec, who):
    return ev(sec, sourceID=who, type="cast")


def build(cls, streams, dur=300, n=20):
    """An Analysis over made-up events. Players are P1..Pn with actor ids 1..n;
    `streams` maps the start of a fetch key ("deaths", "sor") to its events."""
    a = object.__new__(cls)
    ids = range(1, n + 1)
    a.players = {f"P{i}": {"id": i} for i in ids}
    a.actors = {i: {"id": i, "name": f"P{i}", "type": "Player"} for i in ids}
    a._owner, a.ability, a.flex = {}, {}, set()
    a.role = {p: "dps" for p in a.players}
    a.fight = {7: {"id": 7, "startTime": 1000, "endTime": 1000 + dur * 1000, "kill": False, "friendlyPlayers": [*ids]}}
    a.ids, a.pull_no = [7], {7: 1}
    a.viper_ids = a.wretch_ids = a.spawn_ids = a.rawling_ids = set()
    a.in_pull = lambda fid, p: True
    a.f = SimpleNamespace(events=lambda key, *x, **k: streams.get(key.split("_")[0], []))
    a.all = lambda key, *x, **k: streams.get(key, [])
    a._grouped = lambda key, *x, **k: {7: streams.get(key, [])}
    a.casts = lambda fid: streams.get("pcasts", [])
    a.enemy_casts = lambda fid: streams.get("ecasts", [])
    return a


@pytest.mark.parametrize("cls", [Sentinels, Ulatek])
def test_battle_rezzed_players_are_alive_again(cls):
    # Four of ten die and are rezzed; a lone death minutes later is still a lone death.
    deaths = [death(10 * i, i) for i in (1, 2, 3, 4)] + [death(200, 5)]
    rezzed = [cast(10 * i + 15, i) for i in (1, 2, 3, 4)]
    a = build(cls, {"deaths": deaths, "pcasts": rezzed}, n=10)
    assert "P5" in [d["player"] for d in a.solo_downs(7)]
    assert a.down_spans(7)["P1"] == [(11_000, 26_000)]


def test_sszorak_knows_who_is_down_at_a_moment():
    a = object.__new__(Sszorak)
    a._memo, a.roles = {}, {"P1": "dps", "P2": "dps"}
    a.name = lambda actor: f"P{actor}"
    a._deaths = {7: [death(10, 1), death(20, 2), death(100, 1)]}
    a._pcasts = {7: [cast(30, 1)]}
    down = [sorted(a.down_at(7, 1000 + t * 1000)) for t in (5, 25, 50, 120)]
    assert down == [[], ["P1", "P2"], ["P2"], ["P1", "P2"]]


@pytest.mark.parametrize("cls", [Sentinels, Ulatek])
def test_without_a_rez_the_raid_falling_over_is_not_solo_deaths(cls):
    deaths = [death(10 * i, i) for i in (1, 2, 3, 4)] + [death(200, 5)]
    a = build(cls, {"deaths": deaths}, n=10)
    assert "P5" not in [d["player"] for d in a.solo_downs(7)]


@pytest.mark.parametrize("cls", [Sentinels, Ulatek])
def test_spirit_of_redemption_is_one_death_and_its_casts_are_not_a_rez(cls):
    spirit = [ev(50, targetID=1, type="applybuff"), ev(65, targetID=1, type="removebuff")]
    a = build(cls, {"sor": spirit, "deaths": [death(65, 1)], "pcasts": [cast(t, 1) for t in (40, 55, 60, 90)]})
    assert len(a.downs(7)) == 1
    assert a.down_spans(7)["P1"] == [(51_000, 91_000)]


def test_mythic_priest_is_dead_from_the_spirit_to_the_rez():
    spirit = [ev(50, targetID=1, type="applybuff"), ev(65, targetID=1, type="removebuff")]
    a = build(UlatekMythic, {"sor": spirit, "pcasts": [cast(t, 1) for t in (40, 52, 60, 80)]})
    assert not a.alive(7, "P1", 55) and not a.alive(7, "P1", 70)
    assert a.alive(7, "P1", 45) and a.alive(7, "P1", 85)


def test_a_burst_hit_in_the_same_instant_as_its_cast_is_listed():
    # 30.049 s rounds down to 30.0, which used to put the hit before its own cast
    hits = [ev(30.049, targetID=i, type="damage") for i in (1, 2)]
    a = build(UlatekMythic, {"fester": hits, "ecasts": [ev(30.049, abilityGameID=mythic.FESTER_CAST, type="cast")]})
    a.__dict__["two_vipers"] = {7: None}
    bubbles = a.bubbles() if callable(a.bubbles) else a.bubbles
    assert "P1" in repr(bubbles["casts"]) and "P2" in repr(bubbles["casts"])


def test_ghost_blasts_are_counted_once_each():
    raid = range(20)
    straddling = [(1040 + i, i) for i in raid]
    together = [(1000, i) for i in raid] + [(1010, i) for i in raid]
    assert _count_blasts(straddling) == 1
    assert _count_blasts(together) == 2
    assert _count_blasts([(1000, i) for i in range(5)]) == 0  # not raid-wide


@pytest.mark.parametrize("cls, spec, role", [
    ("Hunter", "BeastMastery", "Ranged"), ("Hunter", "Survival", "Melee"),
    ("DemonHunter", "Devourer", "Ranged"), ("DemonHunter", "Havoc", "Melee")])
def test_gap_fill_roles(cls, spec, role):
    pd = {"dps": [{"name": "Ann", "type": cls, "specs": [{"spec": spec, "count": 1}]}]}
    assert wcl_synthesis._synthesize_signups_from_player_details(pd)[0]["role"] == role


SOUL = 228537  # Shattered Souls, logged as a cast by a demon hunter who just died


@pytest.mark.parametrize("cls", [Sentinels, Ulatek])
def test_a_soul_dropped_at_death_is_not_a_rez(cls):
    casts = [ev(11.004, sourceID=1, type="cast", abilityGameID=SOUL), cast(40, 2)]
    a = build(cls, {"deaths": [death(10, 1), death(20, 2)], "pcasts": casts})
    assert a.down_spans(7) == {"P1": [(11_000, float("inf"))], "P2": [(21_000, 41_000)]}


def test_a_soul_dropped_at_death_is_not_a_rez_on_the_other_builders():
    soul = ev(11.004, sourceID=1, type="cast", abilityGameID=SOUL)
    a = object.__new__(Sszorak)
    a._memo, a.roles, a.name = {}, {"P1": "dps"}, lambda actor: f"P{actor}"
    a._deaths, a._pcasts = {7: [death(10, 1)]}, {7: [soul]}
    assert a.down_at(7, 60_000) == {"P1"}
    assert not build(UlatekMythic, {"deaths": [death(10, 1)], "pcasts": [soul]}).alive(7, "P1", 60)
    for cls in (TwinFangs, CoiledMythic):
        a = object.__new__(cls)
        a.F, a.ids, a.deaths = {7: {}}, [7], {7: [{"player": "P1", "ts": 11_000}]}
        a.name, a.is_player = (lambda actor: f"P{actor}"), (lambda actor: True)
        a.ev = lambda *x, **k: [soul]
        a.stream = lambda *x: [soul]
        assert not a.alive(7, "P1", 60_000), cls
