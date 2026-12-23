"""Ground colours for the website's 3D view: the satellite pictures are chosen and cleaned of snow and ice, and
every glacier has natural fallback colours."""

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


def test_gaps_fill_with_a_smooth_blend():
    """A gap between two kinds of ground fills with a gradual blend (no sharp-edged tiles copied from single pixels),
    and ground away from the gap is untouched."""
    rgb = np.zeros((3, 64, 64), dtype=np.uint8)
    rgb[:, :, :32] = np.array([150, 110, 80], dtype=np.uint8)[:, None, None]  # brown
    rgb[:, :, 32:] = np.array([110, 110, 115], dtype=np.uint8)[:, None, None]  # grey
    gap = np.zeros((64, 64), dtype=bool)
    gap[:, 16:48] = True
    clean = ground.bare_ground(rgb, gap, grow=0)
    red = clean[0, 32, 16:48].astype(int)
    assert red[0] > red[-1] and (np.diff(red) <= 1).all()  # brown to grey, step by step
    assert np.abs(np.diff(red)).max() <= 6  # no hard edge in the middle
    assert (clean[:, :, :10] == rgb[:, :, :10]).all() and (clean[:, :, 54:] == rgb[:, :, 54:]).all()


def test_filled_spots_get_rock_grain_at_any_picture_size():
    """The filled spots borrow fine texture from bare patches; pictures of any size work (Rikha Samba's is 750 x 900,
    not a multiple of the patch step) and the grain adds no colour of its own."""
    rng = np.random.default_rng(0)
    rgb = np.clip(rng.normal(120, 20, (3, 87, 101)), 0, 255).astype(np.uint8)  # textured scree
    gap = np.zeros((87, 101), dtype=bool)
    gap[30:60, 40:80] = True
    clean = ground.bare_ground(rgb, gap, grow=0)
    inside = clean[:, 35:55, 45:75].astype(float)
    assert inside.std() > 5  # not a flat colour
    assert abs(inside.mean() - rgb.mean()) < 6


def _scene(id_, day, cloud, snow, west=82.9):
    return {"id": id_, "properties": {"datetime": f"{day}T05:00:00Z", "eo:cloud_cover": cloud, "s2:snow_ice_percentage": snow},
            "geometry": {"type": "Polygon", "coordinates": [[[west, 28.0], [84.5, 28.0], [84.5, 29.5], [west, 29.5], [west, 28.0]]]}}


def test_clearest_scenes_are_chosen_one_per_date():
    bbox = (83.45, 28.78, 83.53, 28.87)
    scenes = [_scene("cloudy", "2021-10-05", 14.0, 9), _scene("snowy", "2022-11-20", 0.4, 30),
              _scene("clear", "2023-10-12", 0.9, 5), _scene("clear-b", "2020-10-30", 2.0, 3),
              _scene("clear-edge", "2023-10-12", 0.0, 1, west=83.49)]  # same day, other tile: covers ~55 %
    chosen = ground.choose(scenes, bbox, n=2)
    assert [s["id"] for s in chosen] == ["clear-b", "clear"]  # least cloud + snow, then in date order
    assert len(ground.choose(scenes, bbox, n=10)) == 4  # one picture per date


def test_scene_must_cover_much_of_the_glacier():
    """Rikha Samba sits near a Sentinel-2 tile edge: some scenes cover only part of the model grid. The median uses a
    scene only where it has data, but one covering less than half the box is not worth reading."""
    bbox = (83.45, 28.78, 83.53, 28.87)
    half = _scene("edge", "2024-10-01", 0.0, 1, west=83.49)
    sliver = _scene("sliver", "2024-10-06", 0.0, 1, west=83.52)
    whole = _scene("whole", "2024-10-11", 0.9, 7)
    assert 0.3 < ground.covers(half, bbox) < 0.7 and ground.covers(whole, bbox) == 1.0 and ground.covers(sliver, bbox) < 0.5
    assert [s["id"] for s in ground.choose([half, sliver, whole], bbox)] == ["edge", "whole"]


def test_every_glacier_has_natural_ground_colours():
    for g in core.GLACIERS.values():
        assert g.ground and len(g.ground["rock"]) >= 2
        assert all(c.startswith("#") and len(c) == 7 for _, c in g.ground["rock"])
