"""Hunts walk across state portals instead of re-reading the same five every time."""

from agents.hunter.agent import PORTALS_PER_HUNT, HunterAgent, _Frontier
from agents.hunter.seeds import STATE_PORTALS


def test_each_hunt_checks_the_next_slice_of_state_portals():
    agent = HunterAgent.__new__(HunterAgent)
    frontier = _Frontier()
    first = agent._crt_parents({}, frontier)
    second = agent._crt_parents({}, frontier)
    assert len(first) == len(second) == PORTALS_PER_HUNT
    assert not set(first) & set(second)  # no portal repeats in consecutive hunts
    seen: set[str] = set(first) | set(second)
    for _ in range(len(STATE_PORTALS)):
        seen |= set(agent._crt_parents({}, frontier))
    assert seen == set(STATE_PORTALS)  # every state portal gets its turn


def test_portal_cursor_survives_save_and_load(tmp_path):
    frontier = _Frontier(portal_cursor=7)
    path = tmp_path / "frontier.json"
    frontier.save(path)
    assert _Frontier.load(path).portal_cursor == 7
