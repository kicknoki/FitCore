"""Локальный поиск по примеру. Частые пары букв получают меньший вес."""
from collections import Counter
from math import log, sqrt


def pairs(text):
    text = " ".join(text.casefold().replace("ё", "е").split())
    return Counter(text[i:i + 2] for i in range(len(text) - 1))


def suggest(text, clients):
    """Обучаем индекс TF–IDF на доступных ФИО. Сравниваем направления векторов."""
    if len(text.strip()) < 4 or not text.replace(" ", "").isalpha():
        return []
    corpus = [pairs(c["fio"]) for c in clients]
    frequency = Counter(key for doc in corpus for key in doc)

    def vector(doc):
        weights = {k: n * (1 + log((1 + len(corpus)) / (1 + frequency[k]))) for k, n in doc.items()}
        length = sqrt(sum(w * w for w in weights.values())) or 1
        return {k: w / length for k, w in weights.items()}

    query = vector(pairs(text))
    hits = []
    for c, doc in zip(clients, corpus):
        score = sum(query.get(k, 0) * w for k, w in vector(doc).items())
        if score >= 0.35:
            hits.append(dict(c, similarity=round(100 * score)))
    return sorted(hits, key=lambda c: -c["similarity"])[:5]
