"""Compare favorites without mixing activity counts and time across formats."""


def compare_leaders(kind, label, before, now, describe, display):
    """Keep one deterministic representative for ties, matching the annual highlights."""
    if not before or not now or min(max(before.values()), max(now.values())) <= 0:
        return None

    def leader(scores):
        key = min(scores, key=lambda k: (-scores[k], k))
        tied = sum(value == scores[key] for value in scores.values()) > 1
        return key, {**describe(key), "value": display(scores[key]), "tied": tied}

    previous_key, previous = leader(before)
    current_key, current = leader(now)
    row = {
        "kind": kind, "label": label, "before": previous, "now": current,
        "retained": previous_key == current_key,
    }
    gains = {key: now[key] - before[key] for key in now.keys() & before.keys()
             if now[key] > before[key] > 0}
    if gains:
        key = min(gains, key=lambda k: (-gains[k], k))
        row["growth"] = {"title": describe(key)["title"], "gain": display(gains[key])}
    return row
