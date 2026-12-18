from datetime import date
from types import SimpleNamespace

import pytest

from scripts import backtest as bt


def test_metricas_multiclasse():
    result = bt.metrics([([0.7, 0.2, 0.1], 0), ([0.1, 0.3, 0.6], 1)])
    assert result['acuracia'] == 0.5
    assert result['brier_multiclasse'] == pytest.approx((0.14 + 0.86) / 2)
    assert result['frequencia_observada'] == [0.5, 0.5, 0.0]


def test_partidas_do_mesmo_dia_nao_usam_resultados_umas_das_outras(monkeypatch):
    captured = []
    def fake_analisar(home, away, stats_home, stats_away):
        captured.append((home, dict(stats_home)))
        return SimpleNamespace(score_matrix=[[0.3, 0.2], [0.4, 0.1]])
    monkeypatch.setattr(bt, 'analisar_partida', fake_analisar)
    matches = [
        bt.Match(date(2024, 1, 1), 'A', 'B', 1, 1),
        bt.Match(date(2025, 1, 1), 'A', 'B', 5, 0),
        bt.Match(date(2025, 1, 1), 'A', 'B', 0, 0),
        bt.Match(date(2025, 1, 2), 'A', 'B', 0, 0),
    ]
    report = bt.backtest(matches, date(2024, 1, 1), date(2025, 1, 1), date(2025, 12, 31))
    assert report['treino_partidas'] == 1
    assert report['teste_partidas'] == 3
    assert captured[0][1] == captured[1][1]
    assert captured[2][1] != captured[1][1]


def test_rejeita_csv_com_duplicata(tmp_path):
    path = tmp_path / 'matches.csv'
    path.write_text('ID,data,mandante,visitante,mandante_Placar,visitante_Placar\n'
                    '1,01/01/2024,A,B,1,0\n1,02/01/2024,A,B,2,1\n', encoding='utf-8')
    with pytest.raises(ValueError, match='Linha inválida'):
        bt.load_matches(path)


def test_exige_periodos_com_dados():
    with pytest.raises(ValueError, match='períodos'):
        bt.backtest([], date(2024, 1, 1), date(2025, 1, 1), date(2025, 12, 31))
