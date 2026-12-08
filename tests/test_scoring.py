"""Scores against the fixture DB, with every expected number worked out by hand.

normalised = min(100, value / cap * 100); hazard = sum(weight * normalised);
composite = 0.25 * (winter + wind + flood + heat).  Caps/weights: config/scoring.toml.
"""
import pytest

from app import db
from app.scoring import normalise, rank, score_all, score_hub


@pytest.fixture(scope="module")
def scored():
    return score_all(db.connect())


@pytest.fixture(scope="module")
def hubs(scored):
    return {h["id"]: h for h in scored}


def test_normalise():
    assert normalise(10, 20) == 50.0
    assert normalise(0, 20) == 0.0
    assert normalise(20, 20) == 100.0
    assert normalise(45, 20) == 100.0     # capped
    assert normalise(-3, 20) == 0.0       # negative -> 0


def test_denver_winter_breakdown(hubs):
    # snow 0.5 * 10/20 (50)  = 25.0
    # cold 0.3 * 5/20  (25)  =  7.5
    # NRI  0.2 * 12/25 (48)  =  9.6   -> 42.1
    winter = hubs["denver"]["hazards"]["winter"]
    assert winter["score"] == 42.1
    snow, cold, nri = winter["components"]
    assert snow == {"metric": "snow_days", "raw": 10.0, "cap": 20.0, "normalised": 50.0,
                    "weight": 0.5, "contribution": 25.0,
                    "definition": "days/yr with snowfall_cm >= 5.0"}
    assert (cold["normalised"], cold["contribution"]) == (25.0, 7.5)
    assert (nri["normalised"], nri["contribution"]) == (48.0, 9.6)
    assert nri["definition"] == "NRI WNTW annualized frequency (events/yr)"


def test_hazard_scores_by_hand(hubs):
    # Chicago winter: 0.5*8/20(40)=20 + 0.3*12/20(60)=18 + 0.2*20/25(80)=16      = 54.0
    assert hubs["chicago"]["hazards"]["winter"]["score"] == 54.0
    # Miami wind: 0.4*3/10(30)=12 + 0.6*0.2/0.25(80)=48                           = 60.0
    assert hubs["miami"]["hazards"]["wind"]["score"] == 60.0
    # Miami flood: 0.5*6/8(75)=37.5 + 0.25*2/3.5(57.14)=14.29 + 0.25*4/4.8(83.33)=20.83 = 72.6
    assert hubs["miami"]["hazards"]["flood"]["score"] == 72.6
    # Miami heat: 0.7*2/60(3.33)=2.33 + 0.3*10/17.8(56.18)=16.85                  = 19.2
    assert hubs["miami"]["hazards"]["heat"]["score"] == 19.2
    # Denver/Chicago wind: no gust days, hurricane afreq NULL -> 0
    assert hubs["denver"]["hazards"]["wind"]["score"] == 0.0


def test_composite_and_drivers(hubs):
    # Miami: winter 0.08 (0.2*0.1/25*100) + wind 60 + flood 72.62 + heat 19.19 = 151.89 / 4 = 38.0
    assert hubs["miami"]["composite"] == 38.0
    assert hubs["miami"]["top_drivers"] == ["flood", "wind"]
    # Denver: 42.1 + 0 + flood 5.71 (0.25*0.8/3.5*100) + heat 5.06 (0.3*3/17.8*100) = 52.87 / 4 = 13.2
    assert hubs["denver"]["composite"] == 13.2
    assert hubs["denver"]["top_drivers"] == ["winter", "flood"]


def test_null_nri_afreq_scores_zero(hubs):
    wind = hubs["denver"]["hazards"]["wind"]["components"]
    hrcn = next(c for c in wind if c["metric"] == "nri_HRCN")
    assert (hrcn["raw"], hrcn["normalised"], hrcn["contribution"]) == (0.0, 0.0, 0.0)


def test_score_all_shape(scored):
    assert [h["id"] for h in scored] == ["chicago", "denver", "miami"]   # sorted by id
    denver = scored[1]
    assert denver["county_fips"] == "08031" and denver["region"] == "West"
    assert denver["years_covered"] == 2
    assert set(denver["hazards"]) == {"winter", "wind", "flood", "heat"}


def test_score_hub_missing_metrics_and_cap():
    # Missing inputs count as 0; huge values are capped at 100 per input.
    out = score_hub({"snow_days": 999, "cold_days": 999, "nri_WNTW": 999})
    assert out["hazards"]["winter"]["score"] == 100.0
    assert out["composite"] == 25.0
    assert score_hub({})["composite"] == 0.0


def test_deterministic(scored):
    assert score_all(db.connect()) == scored


def test_rank_orderings(scored):
    assert [r["hub_id"] for r in rank(scored, "wind", top_n=3)][0] == "miami"
    winter = [r["hub_id"] for r in rank(scored, "winter", top_n=3)]
    assert winter.index("chicago") < winter.index("miami")
    assert rank(scored, "composite", top_n=1) == [
        {"rank": 1, "hub_id": "miami", "name": "Miami", "region": "South", "score": 38.0}]


def test_rank_region_and_top_n(scored):
    assert [r["hub_id"] for r in rank(scored, "winter", region="Midwest")] == ["chicago"]
    assert rank(scored, "winter", region="Northeast") == []
    assert len(rank(scored, "flood", top_n=2)) == 2
    assert [r["rank"] for r in rank(scored, "flood")] == [1, 2, 3]


def test_rank_ties_broken_by_id(scored):
    # Chicago and Denver both score 0.0 on wind -> alphabetical.
    assert [r["hub_id"] for r in rank(scored, "wind")] == ["miami", "chicago", "denver"]
