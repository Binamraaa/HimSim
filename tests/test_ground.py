"""Ground colours for the website's 3D view: the satellite picture is cleaned of snow and ice, and every glacier has
natural fallback colours."""

import importlib.util
from pathlib import Path

import numpy as np

from web import core

_spec = importlib.util.spec_from_file_location("fetch_ground_colours",
                                               Path(__file__).resolve().parents[1] / "scripts" / "fetch_ground_colours.py")
ground = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ground)


def test_snow_and_ice_become_nearby_rock():
    rgb = np.zeros((3, 40, 40), dtype=np.uint8)
    rgb[:] = np.array([140, 125, 105], dtype=np.uint8)[:, None, None]  # brown scree
    rgb[:, 10:20, 10:20] = 240  # a snow patch
    remove = ground.snowy(rgb)
    assert remove[15, 15] and not remove[0, 0]
    clean = ground.bare_ground(rgb, remove)
    assert np.allclose(clean[:, 15, 15], [140, 125, 105], atol=2)  # filled with the scree around it
    assert (clean[:, 0, 0] == rgb[:, 0, 0]).all()  # untouched elsewhere


def test_clearest_scene_is_picked():
    scenes = [{"id": "cloudy", "properties": {"eo:cloud_cover": 9.0, "s2:snow_ice_percentage": 1}},
              {"id": "snowy", "properties": {"eo:cloud_cover": 0.4, "s2:snow_ice_percentage": 30}},
              {"id": "clear", "properties": {"eo:cloud_cover": 0.9, "s2:snow_ice_percentage": 5}}]
    assert ground.pick(scenes)["id"] == "clear"


def test_every_glacier_has_natural_ground_colours():
    for g in core.GLACIERS.values():
        assert g.ground and len(g.ground["rock"]) >= 2
        assert all(c.startswith("#") and len(c) == 7 for _, c in g.ground["rock"])
