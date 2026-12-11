#  Copyright (c) 2026 Pedro Silva (Silva Labs). All rights reserved.
#  This code is licensed under the MIT License. Inclusion of this notice is required in any redistribution.
"""!
@file test_component.py
@brief The junction of a part: theta in the worst case, the limit and its margin, the power limit, the ring temperature with psi_JB and the power temperature coefficient.
"""

import numpy as np
import pytest

from pcbthermal import Problem, SolverOptions, analysis, fvm, simulate
from pcbthermal.model import PACKAGE_THETA, problem_from_dict, problem_to_dict


def part(power=2.0, theta=4.5, **kw):
    """!
    @brief A 60 x 60 mm, 2-layer board with copper on both faces, constant h, and a 4 x 4 mm part at the centre.
    @param power Power in W.
    @param theta Junction-to-pad resistance in K/W.
    @param kw Further arguments of Problem.add_heater.
    @return Problem.
    """
    p = Problem.new(60, 60, 2)
    p.board.h_mode = "manual"
    p.board.h_top, p.board.h_bottom = 15.0, 10.0
    p.add_zone(1, rect=(5, 5, 55, 55))
    p.add_zone(2, rect=(5, 5, 55, 55))
    p.add_heater(1, power, rect=(28, 28, 32, 32), name="Q1", theta=theta, **kw)
    return p


def test_junction_is_the_hottest_board_point_plus_p_theta_and_the_board_does_not_change():
    plain, with_theta = part(theta=0.0), part(theta=4.5)
    a, b = fvm.solve_steady(plain, 0.5), fvm.solve_steady(with_theta, 0.5)
    assert a.t_max == pytest.approx(b.t_max, abs=1e-9)                  # Worst case: the board sees the same power
    row = analysis.heater_stats(b, with_theta)[0]
    assert row["t_junction"] == pytest.approx(row["t_max"] + 2.0 * 4.5)
    assert analysis.heater_stats(a, plain)[0]["t_junction"] is None


def test_limit_margin_power_limit_and_ring():
    p = part(tj_max=150.0, psi_jb=6.0)
    r = fvm.solve_steady(p, 0.5)
    row = analysis.heater_stats(r, p)[0]
    assert row["margin_k"] == pytest.approx(150.0 - row["t_junction"])
    # Linear board: the power limit brings the junction exactly to the limit
    q = part(power=row["p_limit_w"], tj_max=150.0)
    assert analysis.heater_stats(fvm.solve_steady(q, 0.5), q)[0]["t_junction"] == pytest.approx(150.0, abs=1e-6)
    assert row["t_ring"] < row["t_max"]                                  # The ring is cooler than the hottest point under the part
    assert row["t_junction_psi"] == pytest.approx(row["t_ring"] + 2.0 * 6.0)
    coarse = analysis.heater_stats(fvm.solve_steady(p, 4.0), p)[0]
    assert coarse["t_ring"] is None or coarse["t_ring"] > 25.0


def test_power_temperature_coefficient_matches_the_closed_form_and_runs_away():
    base = part()
    s0 = simulate(base, SolverOptions(models=("fvm",), cell_mm=1.0))
    r_total = (s0.heater_rows()[0]["t_junction"] - 25.0) / 2.0          # K/W from the junction to the ambient at constant coefficients
    for tc in (0.0033, 0.005):
        p = part(power_tc=tc)
        s = simulate(p, SolverOptions(models=("fvm", "lumped", "analytic"), cell_mm=1.0))
        row = s.heater_rows()[0]
        closed = 25.0 + 2.0 * r_total / (1.0 - tc * 2.0 * r_total)       # dT = P0 R (1 + tc dT)  ->  dT = P0 R / (1 - tc P0 R)
        assert row["t_junction"] == pytest.approx(closed, abs=0.05)
        assert row["power_w"] == pytest.approx(2.0 * (1 + tc * (row["t_junction"] - 25.0)), rel=1e-4)
        assert s.reference.extras["power_tc_iterations"] > 1 and not s.reference.extras["thermal_runaway"]
        assert abs(s.reference.balance_error) < 1e-9 and s.reference.power_in == pytest.approx(row["power_w"], rel=1e-6)
        assert set(s.power_used) == {"fvm", "lumped", "analytic"}
    run = simulate(part(power_tc=0.03), SolverOptions(models=("fvm",), cell_mm=1.0))
    assert run.reference.extras["thermal_runaway"] == 1.0
    assert any("thermal runaway" in w for w in run.warnings)


def test_warnings_for_the_limit_and_for_an_implausible_theta():
    over = simulate(part(power=4.0, tj_max=100.0), SolverOptions(models=("fvm",), cell_mm=1.0))
    assert any("above its limit" in w and "power limit" in w for w in over.warnings)
    ok = simulate(part(power=1.0, tj_max=200.0), SolverOptions(models=("fvm",), cell_mm=1.0))
    assert not any("above its limit" in w for w in ok.warnings)
    wrong = simulate(part(power=1.0, theta=65.0), SolverOptions(models=("fvm",), cell_mm=1.0))      # A theta_JA entered by mistake
    assert any("junction-to-pad" in w for w in wrong.warnings)
    assert "limit 200" in ok.report() or ok.report().count("Heater Q1") == 1
    with_limit = simulate(part(tj_max=150.0, psi_jb=5.0), SolverOptions(models=("fvm",), cell_mm=1.0)).report()
    assert "margin" in with_limit and "psi_JB" in with_limit and "board ring" in with_limit


def test_files_and_the_package_presets():
    p = part(tj_max=150.0, psi_jb=6.0, power_tc=0.004)
    q = problem_from_dict(problem_to_dict(p))
    h = q.heaters[0]
    assert (h.theta, h.tj_max, h.psi_jb, h.power_tc) == (4.5, 150.0, 6.0, 0.004)
    d = problem_to_dict(part())
    assert "tj_max_c" not in d["heaters"][0] and d["heaters"][0]["theta_k_per_w"] == 4.5
    old = problem_to_dict(part())
    old["heaters"][0]["theta_jb_k_per_w"] = old["heaters"][0].pop("theta_k_per_w")        # The key of files saved before the rename
    assert problem_from_dict(old).heaters[0].theta == 4.5
    with pytest.raises(ValueError):
        part(theta=-1.0).validate()
    with pytest.raises(ValueError):
        part(power_tc=0.5).validate()
    assert len(PACKAGE_THETA) >= 6 and all(e[1] > 0 and e[3] > 0 for e in PACKAGE_THETA)       # name, theta, theta_jc_top, tj_max, note
    # The datasheet case of the study: a 2 W MOSFET with 4.5 K/W adds 9 K to the board point under it
    r = fvm.solve_steady(part(), 0.5)
    assert analysis.heater_stats(r, part())[0]["t_junction"] - r.t_max == pytest.approx(9.0)


def test_top_path_splits_the_power_and_follows_the_series_parallel_solution():
    p = part(power=2.0, theta=4.5, theta_jc_top=30.0, theta_sa=12.0, interface=0.5)
    h = p.heaters[0]
    r_top = 30.0 + 0.5 / (h.area() * 1e4) + 12.0
    assert h.top_resistance() == pytest.approx(r_top)
    sim = simulate(p, SolverOptions(models=("fvm",), cell_mm=0.5))
    row = sim.heater_rows()[0]
    # Energy: what the top does not take enters the board, and the junction node closes the series-parallel network
    assert row["power_top_w"] + row["power_board_w"] == pytest.approx(2.0)
    assert row["power_top_w"] == pytest.approx((row["t_junction"] - 25.0) / r_top, rel=1e-4)
    assert row["t_junction"] == pytest.approx(row["t_max"] + row["power_board_w"] * 4.5, rel=1e-6)
    # The board itself received only its share
    plain = fvm.solve_steady(part(power=row["power_board_w"], theta=4.5), 0.5)
    assert sim.results["fvm"].t_max == pytest.approx(plain.t_max, abs=2e-3)
    cold = analysis.heater_stats(fvm.solve_steady(part(theta=4.5), 0.5), part(theta=4.5))[0]
    assert row["t_junction"] < cold["t_junction"]                        # A heatsink on top lowers the junction


def test_top_path_off_without_theta_or_theta_sa_and_in_all_models():
    for kw in (dict(theta=4.5), dict(theta=0.0, theta_sa=12.0)):
        row = simulate(part(**kw), SolverOptions(models=("fvm",), cell_mm=1.0)).heater_rows()[0]
        assert row["power_top_w"] == 0.0 and row["power_board_w"] == pytest.approx(2.0)
    tj = {m: simulate(part(theta=4.5, theta_sa=12.0, theta_jc_top=30.0), SolverOptions(models=(m,), cell_mm=1.0)).heater_rows()[0]["t_junction"]
          for m in ("fvm", "lumped", "analytic", "fdm")}
    assert max(tj.values()) - min(tj.values()) < 0.1 * (tj["fvm"] - 25.0)


def test_top_path_with_power_coefficient_and_json_round_trip():
    p = part(power=2.0, theta=4.5, power_tc=0.005, theta_jc_top=30.0, theta_sa=12.0, interface=1.0)
    q = problem_from_dict(problem_to_dict(p))
    h = q.heaters[0]
    assert (h.theta_jc_top, h.theta_sa, h.interface) == (30.0, 12.0, 1.0)
    row = simulate(q, SolverOptions(models=("fvm",), cell_mm=1.0)).heater_rows()[0]
    assert row["power_w"] > 2.0 and row["power_top_w"] > 0                 # Hotter junction, more power, part of it leaves through the top
    with pytest.raises(ValueError):
        part(theta_sa=-1.0).validate()


def test_heater_kinds_source_and_component_and_the_interface_under_a_source():
    from pcbthermal import Problem, SolverOptions, simulate
    p = Problem.new(50, 40, 2).add_zone(1, rect=(0, 0, 50, 40)).add_heater(1, 2.0, rect=(20, 15, 30, 25), name="A")                     # Nothing set: a source
    p.add_heater(1, 2.0, rect=(35, 15, 45, 25), name="B", theta=5.0)                                                                      # Theta set: a component
    a, b = p.heaters
    assert not a.is_component() and b.is_component()
    assert a.junction_theta() == 0.0 and b.junction_theta() == 5.0
    a.role = "source"
    a.base_interface = 3.0                                                                                                                # 3 K cm2/W over 1 cm2
    assert a.junction_theta() == pytest.approx(3.0)
    a.base_pad_thickness, a.base_pad_k = 0.1e-3, 2.0                                                                                      # A 0.1 mm sheet of 2 W/mK: 0.5 K cm2/W
    assert a.base_interface_kcm2() == pytest.approx(0.5) and a.junction_theta() == pytest.approx(0.5)
    b.role = "component"
    q = problem_from_dict(problem_to_dict(p))
    assert [h.role for h in q.heaters] == ["source", "component"] and q.heaters[0].base_pad_k == 2.0 and q.heaters[0].junction_theta() == pytest.approx(0.5)
    rows = simulate(p, SolverOptions(models=("fvm",), cell_mm=1.0)).heater_rows()
    assert rows[0]["t_junction"] == pytest.approx(rows[0]["t_max"] + 2.0 * 0.5, abs=1e-6)                                                # The source is theta x P above the board
    assert rows[1]["t_junction"] == pytest.approx(rows[1]["t_max"] + 2.0 * 5.0, abs=1e-6)
    old = problem_to_dict(p)
    for h in old["heaters"]:
        h.pop("role", None)
    assert [h.is_component() for h in problem_from_dict(old).heaters] == [False, True]                                                    # Files without a kind keep working


def test_a_power_loop_that_does_not_settle_is_reported():
    s0 = simulate(part(), SolverOptions(models=("fvm",), cell_mm=1.0))
    r_total = (s0.heater_rows()[0]["t_junction"] - 25.0) / 2.0
    tc = 0.9 / (2.0 * r_total)                                           # loop gain 0.9: stable, but 0.9^80 is far from 1e-5
    run = simulate(part(power_tc=tc), SolverOptions(models=("fvm",), cell_mm=1.0))
    assert run.reference.extras["power_tc_iterations"] == 80.0 and not run.reference.extras["thermal_runaway"]
    assert any("did not settle" in w for w in run.warnings)
