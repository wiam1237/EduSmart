"""Métriques de régression, sur des valeurs vérifiables à la main."""

import json
import math

import pytest

np = pytest.importorskip("numpy")

from src.evaluation.metrics import agreger_metriques, calculer_metriques  # noqa: E402
from src.machine_learning.registry import EVALUATION_METRICS  # noqa: E402


def test_valeurs_calculees_a_la_main() -> None:
    # Écarts : 0, 0, 0, -4.  MAE = 4/4 = 1 ; MSE = 16/4 = 4 ; RMSE = 2.
    # Moyenne réelle 2,5 : somme des carrés totale = 2,25 + 0,25 + 0,25 + 2,25 = 5.
    # R² = 1 - 16/5 = -2,2 (pire que prédire la moyenne).
    m = calculer_metriques([1, 2, 3, 4], [1, 2, 3, 8])
    assert m == pytest.approx({"mae": 1.0, "mse": 4.0, "rmse": 2.0, "r2": -2.2})


def test_prediction_parfaite_et_prediction_de_la_moyenne() -> None:
    assert calculer_metriques([10, 20, 30], [10, 20, 30]) == {"mae": 0.0, "mse": 0.0, "rmse": 0.0, "r2": 1.0}
    # Prédire la moyenne (20) : écarts 10, 0, 10 -> MAE 20/3, MSE 200/3, R² = 0.
    m = calculer_metriques([10, 20, 30], [20, 20, 20])
    assert m["mae"] == pytest.approx(20 / 3)
    assert m["rmse"] == pytest.approx(math.sqrt(200 / 3))
    assert m["r2"] == pytest.approx(0.0)


def test_cles_ordre_et_json() -> None:
    m = calculer_metriques(np.array([1.0, 2.0, 4.0]), np.array([1.5, 2.0, 3.0]))
    assert tuple(m) == EVALUATION_METRICS
    assert all(type(v) is float for v in m.values())
    json.dumps(m)


def test_r2_non_defini_si_cible_constante() -> None:
    assert calculer_metriques([5, 5, 5], [4, 5, 6])["r2"] is None


@pytest.mark.parametrize(
    ("vrai", "predit"),
    [([1, 2], [1, 2, 3]), ([], []), ([1, float("nan")], [1, 2]), ([1, 2], [1, float("inf")])],
)
def test_entrees_invalides_refusees(vrai, predit) -> None:
    with pytest.raises(ValueError):
        calculer_metriques(vrai, predit)


def test_agregation_moyenne_et_ecart_type() -> None:
    plis = [
        {"mae": 1.0, "mse": 1.0, "rmse": 1.0, "r2": 0.5},
        {"mae": 3.0, "mse": 9.0, "rmse": 3.0, "r2": None},
    ]
    resume = agreger_metriques(plis)
    assert resume["moyenne"] == {"mae": 2.0, "mse": 5.0, "rmse": 2.0, "r2": 0.5}
    # Écart-type de population : |3 - 1| / 2 = 1 ; |9 - 1| / 2 = 4 ; un seul R² défini -> 0.
    assert resume["ecart_type"] == {"mae": 1.0, "mse": 4.0, "rmse": 1.0, "r2": 0.0}
    with pytest.raises(ValueError):
        agreger_metriques([])
