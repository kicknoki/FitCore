"""Методы принятия решений: SAW (взвешенная сумма) и TOPSIS."""
import math


def _w(weights):
    s = sum(weights) or 1
    return [x / s for x in weights]


def saw(matrix, weights, benefit):
    """matrix[i][j] — значение критерия j у варианта i. benefit[j]=True — чем больше, тем лучше."""
    w, n = _w(weights), len(matrix)
    cols = list(zip(*matrix))
    norm = []
    for j, col in enumerate(cols):
        if benefit[j]:
            m = max(col) or 1
            norm.append([v / m for v in col])
        else:
            m = min(col)
            norm.append([(m / v) if v else 1 for v in col])
    return [sum(w[j] * norm[j][i] for j in range(len(cols))) for i in range(n)]


def topsis(matrix, weights, benefit):
    w = _w(weights)
    cols = list(zip(*matrix))
    norm = []
    for j, col in enumerate(cols):
        d = math.sqrt(sum(v * v for v in col)) or 1
        norm.append([w[j] * v / d for v in col])
    ideal = [max(c) if benefit[j] else min(c) for j, c in enumerate(norm)]
    worst = [min(c) if benefit[j] else max(c) for j, c in enumerate(norm)]
    res = []
    for i in range(len(matrix)):
        dp = math.sqrt(sum((norm[j][i] - ideal[j]) ** 2 for j in range(len(cols))))
        dm = math.sqrt(sum((norm[j][i] - worst[j]) ** 2 for j in range(len(cols))))
        res.append(dm / (dp + dm) if dp + dm else 0)
    return res


def ranks(scores):
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    r = [0] * len(scores)
    for pos, i in enumerate(order, 1):
        r[i] = pos
    return r
