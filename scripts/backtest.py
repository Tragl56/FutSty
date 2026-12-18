"""Backtest cronológico 1X2 usando CSV de resultados do Brasileirão."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from itertools import groupby
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from model.engine import analisar_partida


@dataclass(frozen=True)
class Match:
    date: date
    home: str
    away: str
    home_goals: int
    away_goals: int

    @property
    def outcome(self):
        return 0 if self.home_goals > self.away_goals else 2 if self.home_goals < self.away_goals else 1


def load_matches(path):
    matches, ids = [], set()
    with open(path, encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            try:
                day = datetime.strptime(row['data'], '%d/%m/%Y').date()
                home, away = row['mandante'].strip(), row['visitante'].strip()
                hg, ag = int(row['mandante_Placar']), int(row['visitante_Placar'])
                identifier = row['ID']
                if not home or not away or home == away or hg < 0 or ag < 0 or identifier in ids:
                    raise ValueError('partida inválida ou ID duplicado')
            except (KeyError, ValueError) as exc:
                raise ValueError(f'Linha inválida no CSV: {row}') from exc
            ids.add(identifier)
            matches.append(Match(day, home, away, hg, ag))
    return sorted(matches, key=lambda m: m.date)


class History:
    def __init__(self):
        self.team = defaultdict(lambda: [0, 0, 0])  # jogos, gols marcados, sofridos
        self.games = self.goals = 0
        self.outcomes = Counter()

    def add(self, match):
        self.games += 1
        self.goals += match.home_goals + match.away_goals
        self.outcomes[match.outcome] += 1
        for name, scored, conceded in ((match.home, match.home_goals, match.away_goals),
                                      (match.away, match.away_goals, match.home_goals)):
            row = self.team[name]
            row[0] += 1
            row[1] += scored
            row[2] += conceded

    def stats(self, name, prior_games=5):
        games, scored, conceded = self.team[name]
        mean = self.goals / (2 * self.games)
        return {'forca_ataque': (scored + prior_games * mean) / ((games + prior_games) * mean),
                'fraqueza_defesa': (conceded + prior_games * mean) / ((games + prior_games) * mean)}

    def baseline(self):
        # Suavização de Laplace mantém probabilidades positivas.
        return [(self.outcomes[i] + 1) / (self.games + 3) for i in range(3)]


def metrics(predictions):
    n = len(predictions)
    if not n:
        raise ValueError('Nenhuma partida para avaliação')
    return {
        'log_loss': sum(-math.log(max(p[y], 1e-15)) for p, y in predictions) / n,
        'brier_multiclasse': sum(sum((p[i] - (i == y)) ** 2 for i in range(3)) for p, y in predictions) / n,
        'acuracia': sum(max(range(3), key=lambda i: p[i]) == y for p, y in predictions) / n,
        'prob_media': [sum(p[i] for p, _ in predictions) / n for i in range(3)],
        'frequencia_observada': [sum(y == i for _, y in predictions) / n for i in range(3)],
    }


def backtest(matches, train_start, test_start, test_end):
    if not train_start < test_start <= test_end:
        raise ValueError('Datas devem satisfazer início do treino < início do teste <= fim do teste')
    history = History()
    train = [m for m in matches if train_start <= m.date < test_start]
    test = [m for m in matches if test_start <= m.date <= test_end]
    if not train or not test:
        raise ValueError('O CSV deve conter partidas nos períodos de treino e teste')
    for match in train:
        history.add(match)
    if history.goals == 0:
        raise ValueError('Histórico sem gols não permite calcular forças')
    predictions, baselines = [], []
    for _, group in groupby(sorted(test, key=lambda m: m.date), key=lambda m: m.date):
        day = list(group)
        for match in day:
            result = analisar_partida(match.home, match.away, history.stats(match.home), history.stats(match.away))
            # Use a matriz completa para evitar arredondamento da API pública.
            from model.engine import extrair_probabilidades
            predictions.append((extrair_probabilidades(result.score_matrix), match.outcome))
            baselines.append((history.baseline(), match.outcome))
        for match in day:
            history.add(match)
    return {'treino_partidas': len(train), 'teste_partidas': len(test),
            'primeira_data_teste': test[0].date.isoformat(), 'ultima_data_teste': test[-1].date.isoformat(),
            'modelo': metrics(predictions), 'baseline_frequencias': metrics(baselines)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv', type=Path)
    parser.add_argument('--train-start', type=date.fromisoformat, default=date(2024, 1, 1))
    parser.add_argument('--test-start', type=date.fromisoformat, default=date(2025, 1, 1))
    parser.add_argument('--test-end', type=date.fromisoformat, default=date(2025, 12, 31))
    args = parser.parse_args()
    report = backtest(load_matches(args.csv), args.train_start, args.test_start, args.test_end)
    report['config'] = {'train_start': args.train_start.isoformat(), 'test_start': args.test_start.isoformat(),
                        'test_end': args.test_end.isoformat(), 'prior_games': 5,
                        'sha256_csv': hashlib.sha256(args.csv.read_bytes()).hexdigest()}
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
