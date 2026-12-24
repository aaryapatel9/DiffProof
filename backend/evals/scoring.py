"""Deterministic, one-to-one matching. Never convert missing outcomes into abstentions."""

from math import ceil

from app.schemas import Verdict

CLASSES = [v.value for v in Verdict]
CONFIDENT = {"SUPPORTED", "CONTRADICTED"}


def ratio(n, d):
    return {"numerator": n, "denominator": d, "value": round(n / d, 4) if d else None}


def normalize(text):
    return " ".join(text.split()).rstrip(".")


def match(gold, predictions):
    remaining = list(predictions)
    pairs = []
    for label in gold:
        found = next(
            (
                i
                for i, p in enumerate(remaining)
                if normalize(p["statement"]) == normalize(label["gold_statement"])
            ),
            None,
        )
        pairs.append((label, None if found is None else remaining.pop(found)))
    return pairs, remaining


def classification(pairs):
    matrix = {v: dict.fromkeys([*CLASSES, "ERROR", "MISSED"], 0) for v in CLASSES}
    unsafe = uncertain = abstentions = 0
    for label, pred in pairs:
        actual = label["gold_verdict"]
        guessed = (pred["verdict"] or "ERROR") if pred else "MISSED"
        matrix[actual][guessed] += 1
        if actual not in CONFIDENT:
            uncertain += 1
            unsafe += guessed in CONFIDENT
        abstentions += guessed in {"INSUFFICIENT_EVIDENCE", "NOT_VERIFIABLE"}
    correct = sum(matrix[k][k] for k in CLASSES)
    f1 = {}
    for k in CLASSES:
        denom = sum(matrix[k].values()) + sum(row[k] for row in matrix.values())
        f1[k] = 2 * matrix[k][k] / denom if denom else 0
    return {
        "accuracy": ratio(correct, len(pairs)),
        "macro_f1": round(sum(f1.values()) / 4, 4) if pairs else None,
        "confusion": matrix,
        "unsupported_confidence": ratio(unsafe, uncertain),
        "abstentions": abstentions,
        "verification_errors": sum(row["ERROR"] for row in matrix.values()),
    }


def score(records):
    pairs = []
    missed = []
    extra = []
    valid = refs = hits = needed = relevant = eligible = quotes = predicted = 0
    for record in records:
        predictions = record["claims"]
        predicted += len(predictions)
        aligned, unmatched = match(record["labels"], predictions)
        pairs.extend(aligned)
        extra.extend([record["id"], p["statement"]] for p in unmatched)
        for p in predictions:
            quotes += bool(
                p["source_quote"]
                and p["source_quote"] in (record["pr"][p["source_field"]] or "")
            )
            refs += len(p["evidence_ids"])
            valid += sum(key in record["ids"] for key in p["evidence_ids"])
        for label, pred in aligned:
            if pred is None:
                missed.append([record["id"], label["gold_statement"]])
            alternatives = label["gold_evidence_ids"]
            if not alternatives:
                continue
            cited = set(pred["evidence_ids"]) if pred else set()
            best = max(map(set, alternatives), key=lambda s: len(s & cited) / len(s))
            hits += len(best & cited)
            needed += len(best)
            relevant += len(cited & set().union(*alternatives))
            eligible += len(pred["evidence_ids"]) if pred else 0
    matched = [pair for pair in pairs if pair[1] is not None]
    tp = len(matched)
    return {
        "extraction": {
            "precision": ratio(tp, predicted),
            "recall": ratio(tp, len(pairs)),
            "f1": ratio(2 * tp, predicted + len(pairs)),
            "quote_validity": ratio(quotes, predicted),
            "missed": missed,
            "unmatched": extra,
        },
        "matched_only": classification(matched),
        "end_to_end": classification(pairs),
        "citation_validity": ratio(valid, refs),
        "citation_precision": ratio(relevant, eligible),
        "evidence_recall": ratio(hits, needed) if refs else ratio(0, 0),
    }


def percentile(values, p):
    return sorted(values)[ceil(len(values) * p) - 1] if values else None
