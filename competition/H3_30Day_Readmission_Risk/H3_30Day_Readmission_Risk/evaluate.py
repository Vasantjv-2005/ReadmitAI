#!/usr/bin/env python3
"""H3 — 30-Day Readmission Risk: official scorer.

Usage:
    python evaluate.py --submission submission/H3_predictions.csv --truth data/train_labels.csv [--out score.json]

The organisers run exactly this file against the hidden test labels (same columns as
data/train_labels.csv). Requires only Python >= 3.9, numpy and pandas.

Target: unplanned_30d (1 = unplanned readmission within 30 days of discharge).
Planned readmissions (e.g. the next chemotherapy cycle) count as 0 for scoring.

primary_score = W_AP * AUC_PR + W_RECALL * recall@50 + W_CAL * (1 - min(ECE / ECE_CAP, 1))
ECE uses 10 equal-mass (decile) bins of the submitted scores; ECE_CAP = 0.10.
Range 0..1, higher is better.
"""

from __future__ import annotations

import argparse
import json
import math
import sys

import numpy as np
import pandas as pd

# ----------------------------- constants (repeated in README) -----------------------------
K_PER_WEEK = 50          # the care team can call 50 patients per week
N_ECE_BINS = 10          # equal-mass bins (deciles of the submitted risk scores)
ECE_CAP = 0.10           # ECE at or above this earns 0 calibration points
W_AP = 0.4
W_RECALL = 0.4
W_CAL = 0.2
TARGET = "unplanned_30d"
ID_COL = "encounter_id"
SCORE_COL = "risk_score"
GROUP_COLS = ["age_band", "sex", "payer_type"]
AGE_BAND_ORDER = ["<40", "40-59", "60-74", "75+"]


class SubmissionError(Exception):
    pass


def fail(msg: str) -> None:
    print("\n" + "=" * 70, file=sys.stderr)
    print("SUBMISSION FORMAT ERROR", file=sys.stderr)
    print("=" * 70, file=sys.stderr)
    print(msg, file=sys.stderr)
    print("\nExpected: a CSV with header 'encounter_id,risk_score', one row per encounter_id in "
          "data/test.csv, risk_score a probability between 0 and 1.\nExample row:  IPD-7Q2K9ZLM,0.183",
          file=sys.stderr)
    sys.exit(2)


# ----------------------------------------- metrics -----------------------------------------
def average_precision(y: np.ndarray, s: np.ndarray) -> float:
    """Average precision (area under the precision-recall curve), step-wise, no interpolation.
    Tied scores form a single threshold (identical to sklearn.metrics.average_precision_score)."""
    y = np.asarray(y, dtype=float)
    s = np.asarray(s, dtype=float)
    n_pos = y.sum()
    if n_pos == 0:
        return float("nan")
    order = np.argsort(-s, kind="mergesort")
    y_s, s_s = y[order], s[order]
    distinct = np.where(np.diff(s_s))[0]
    thr_idx = np.r_[distinct, len(y_s) - 1]
    tps = np.cumsum(y_s)[thr_idx]
    fps = (thr_idx + 1) - tps
    precision = tps / (tps + fps)
    recall = tps / n_pos
    recall_prev = np.r_[0.0, recall[:-1]]
    return float(np.sum((recall - recall_prev) * precision))


def roc_auc(y: np.ndarray, s: np.ndarray) -> float:
    """ROC AUC via average ranks (ties get half credit). Informational only."""
    y = np.asarray(y, dtype=float)
    n_pos, n_neg = y.sum(), len(y) - y.sum()
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    ranks = pd.Series(s).rank(method="average").to_numpy()
    return float((ranks[y == 1].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


def ece(y: np.ndarray, p: np.ndarray, n_bins: int = N_ECE_BINS) -> float:
    """Expected calibration error with EQUAL-MASS bins.
    Bin edges are the 10%, 20%, ..., 90% quantiles of the submitted scores (numpy linear interpolation);
    a score's bin = number of edges strictly below it, so a score equal to an edge goes to the lower bin and tied
    scores always share a bin. A constant submission therefore forms a single bin.
    ECE = sum_b (n_b / N) * |mean(p in b) - mean(y in b)|."""
    y = np.asarray(y, dtype=float)
    p = np.asarray(p, dtype=float)
    edges = np.quantile(p, np.linspace(0.0, 1.0, n_bins + 1)[1:-1])
    b = np.searchsorted(edges, p, side="left")
    total = 0.0
    for i in range(n_bins):
        m = b == i
        if m.any():
            total += m.sum() / len(p) * abs(p[m].mean() - y[m].mean())
    return float(total)


def expected_hits_top_k(y: np.ndarray, s: np.ndarray, k: int) -> np.ndarray:
    """Per-row probability of being in the top-k (by score, descending) when ties at the
    cut-off are broken uniformly at random. Returns an array of selection weights in [0,1]."""
    n = len(s)
    w = np.zeros(n)
    if n <= k:
        w[:] = 1.0
        return w
    order = np.argsort(-s, kind="mergesort")
    kth = s[order[k - 1]]
    above = s > kth
    tied = s == kth
    w[above] = 1.0
    slots = k - above.sum()
    w[tied] = slots / tied.sum()
    return w


def weekly_selection(df: pd.DataFrame) -> pd.Series:
    sel = pd.Series(0.0, index=df.index)
    for _, g in df.groupby("discharge_week_start", sort=True):
        sel.loc[g.index] = expected_hits_top_k(g[TARGET].to_numpy(), g[SCORE_COL].to_numpy(), K_PER_WEEK)
    return sel


def recall_at_k_weekly(df: pd.DataFrame, sel: pd.Series) -> tuple[float, list[dict]]:
    rows = []
    for wk, g in df.groupby("discharge_week_start", sort=True):
        pos = g[TARGET].sum()
        hits = float((sel.loc[g.index] * g[TARGET]).sum())
        rows.append({"week_start": wk, "n_discharges": int(len(g)), "n_unplanned": int(pos),
                     "expected_hits_in_top50": round(hits, 3),
                     "recall_at_50": (hits / pos) if pos > 0 else None})
    vals = [r["recall_at_50"] for r in rows if r["recall_at_50"] is not None]
    return (float(np.mean(vals)) if vals else float("nan")), rows


# -------------------------------------------- I/O --------------------------------------------
def load_truth(path: str) -> pd.DataFrame:
    try:
        t = pd.read_csv(path, dtype={ID_COL: str})
        t[ID_COL] = t[ID_COL].str.strip().str.upper()
    except Exception as e:  # noqa: BLE001
        print(f"Could not read truth file {path}: {e}", file=sys.stderr)
        sys.exit(1)
    need = [ID_COL, TARGET, "discharge_week_start"] + GROUP_COLS
    miss = [c for c in need if c not in t.columns]
    if miss:
        print(f"Truth file {path} is missing columns {miss}", file=sys.stderr)
        sys.exit(1)
    return t


def load_submission(path: str) -> pd.DataFrame:
    try:
        s = pd.read_csv(path, dtype={ID_COL: str}, keep_default_na=True)
    except FileNotFoundError:
        fail(f"File not found: {path}")
    except Exception as e:  # noqa: BLE001
        fail(f"Could not parse {path} as CSV: {e}")
    s.columns = [str(c).strip() for c in s.columns]
    dupcols = sorted({c for c in s.columns if list(s.columns).count(c) > 1})
    if dupcols:
        fail(f"Column name(s) appear more than once: {dupcols}. Keep exactly one 'encounter_id' and one 'risk_score'.")
    missing = [c for c in (ID_COL, SCORE_COL) if c not in s.columns]
    if missing:
        fail(f"Missing required column(s): {missing}. Found columns: {list(s.columns)}")
    extra = [c for c in s.columns if c not in (ID_COL, SCORE_COL)]
    if extra:
        print(f"[note] Ignoring extra column(s): {extra}")
    if len(s) == 0:
        fail("The submission has no rows.")
    if s[ID_COL].isna().any():
        fail(f"{int(s[ID_COL].isna().sum())} row(s) have an empty encounter_id.")
    s[ID_COL] = s[ID_COL].str.strip().str.upper()  # ids are upper-case; forgive case/whitespace slips
    dup = s[ID_COL][s[ID_COL].duplicated()].unique()
    if len(dup):
        fail(f"{len(dup)} encounter_id(s) appear more than once, e.g. {list(dup[:5])}. "
             "Give exactly one risk_score per encounter.")
    raw = s[SCORE_COL]
    num = pd.to_numeric(raw, errors="coerce")
    bad = num.isna()
    if bad.any():
        ex = s.loc[bad, [ID_COL, SCORE_COL]].head(5).to_dict("records")
        fail(f"{int(bad.sum())} risk_score value(s) are empty or not numbers, e.g. {ex}.")
    if not np.isfinite(num).all():
        fail("risk_score contains inf/-inf.")
    out = (num < 0) | (num > 1)
    if out.any():
        ex = s.loc[out, [ID_COL, SCORE_COL]].head(5).to_dict("records")
        fail(f"{int(out.sum())} risk_score value(s) are outside [0, 1], e.g. {ex}. "
             "risk_score must be a probability (0 = no risk, 1 = certain readmission).")
    s[SCORE_COL] = num.astype(float)
    return s[[ID_COL, SCORE_COL]]


# -------------------------------------------- main --------------------------------------------
def score(sub: pd.DataFrame, truth: pd.DataFrame) -> dict:
    df = truth.merge(sub, on=ID_COL, how="left")
    missing = df[SCORE_COL].isna()
    n_missing = int(missing.sum())
    if n_missing:
        print("!" * 70)
        print(f"WARNING: {n_missing} of {len(df)} scored encounters have NO prediction "
              f"(e.g. {df.loc[missing, ID_COL].head(5).tolist()}).")
        print("They are scored as WORST CASE (risk 1.0 if not readmitted, 0.0 if readmitted).")
        print("!" * 70)
        df.loc[missing, SCORE_COL] = 1.0 - df.loc[missing, TARGET].astype(float)
    n_extra = int((~sub[ID_COL].isin(truth[ID_COL])).sum())
    y = df[TARGET].astype(int).to_numpy()
    p = df[SCORE_COL].to_numpy()

    ap = average_precision(y, p)
    sel = weekly_selection(df)
    rec, weekly = recall_at_k_weekly(df, sel)
    e = ece(y, p)
    cal = 1.0 - min(e / ECE_CAP, 1.0)
    primary = W_AP * ap + W_RECALL * rec + W_CAL * cal

    groups = {}
    for col in GROUP_COLS:
        levels = AGE_BAND_ORDER if col == "age_band" else sorted(df[col].dropna().unique())
        res = {}
        for lv in levels:
            m = (df[col] == lv).to_numpy()
            if not m.any():
                continue
            ys, ps = y[m], p[m]
            npos = int(ys.sum())
            hits = float((sel.to_numpy()[m] * ys).sum())
            res[str(lv)] = {
                "n": int(m.sum()), "n_unplanned": npos, "observed_rate": round(float(ys.mean()), 4),
                "mean_predicted": round(float(ps.mean()), 4),
                "auc_pr": round(average_precision(ys, ps), 4) if npos else None,
                "auc_roc": round(roc_auc(ys, ps), 4) if 0 < npos < len(ys) else None,
                "recall_at_50_pooled": round(hits / npos, 4) if npos else None,
                "share_of_call_list": round(float(sel.to_numpy()[m].sum() / sel.sum()), 4),
                "ece": round(ece(ys, ps), 4),
            }
        groups[col] = res
    return {
        "primary_score": round(primary, 6),
        "auc_pr": round(ap, 6),
        "recall_at_50_weekly_mean": round(rec, 6),
        "ece_10bin": round(e, 6),
        "calibration_component": round(cal, 6),
        "auc_roc_informational": round(roc_auc(y, p), 6),
        "brier_informational": round(float(np.mean((p - y) ** 2)), 6),
        "prevalence_unplanned": round(float(y.mean()), 6),
        "n_scored": int(len(df)), "n_missing_predictions": n_missing, "n_extra_ids_ignored": n_extra,
        "n_weeks": len(weekly),
        "constants": {"K_PER_WEEK": K_PER_WEEK, "N_ECE_BINS": N_ECE_BINS, "ECE_CAP": ECE_CAP, "W_AP": W_AP,
                      "W_RECALL": W_RECALL, "W_CAL": W_CAL},
        "subgroups": groups,
        "weekly": weekly,
    }


def print_report(r: dict) -> None:
    print("=" * 70)
    print("H3 — 30-day UNPLANNED readmission: score report")
    print("=" * 70)
    print(f"Scored encounters      : {r['n_scored']}  (weeks: {r['n_weeks']}, "
          f"unplanned rate {r['prevalence_unplanned']:.3f})")
    if r["n_missing_predictions"]:
        print(f"MISSING predictions    : {r['n_missing_predictions']}  (scored as worst case)")
    if r["n_extra_ids_ignored"]:
        print(f"Extra ids ignored      : {r['n_extra_ids_ignored']}")
    print("-" * 70)
    print(f"AUC-PR (avg precision) : {r['auc_pr']:.4f}   x {W_AP}")
    print(f"Recall@{K_PER_WEEK} per week     : {r['recall_at_50_weekly_mean']:.4f}   x {W_RECALL}")
    print(f"ECE (10 equal-mass)    : {r['ece_10bin']:.4f}   -> calibration component "
          f"{r['calibration_component']:.4f} x {W_CAL}")
    print(f"PRIMARY SCORE          : {r['primary_score']:.4f}   (0..1, higher is better)")
    print(f"(info) ROC-AUC {r['auc_roc_informational']:.4f} | Brier {r['brier_informational']:.4f}")
    print("-" * 70)
    print("Subgroup audit (AUC-PR depends on each group's base rate; compare with observed_rate)")
    hdr = f"{'group':<30}{'n':>7}{'obs':>7}{'pred':>7}{'AUC-PR':>8}{'ROC':>7}{'rec@50':>8}{'ECE':>7}"
    for col, res in r["subgroups"].items():
        print(f"\n[{col}]")
        print(hdr)
        for lv, v in res.items():
            f = lambda x: "  n/a" if x is None else f"{x:.3f}"  # noqa: E731
            print(f"{lv:<30}{v['n']:>7}{v['observed_rate']:>7.3f}{v['mean_predicted']:>7.3f}"
                  f"{f(v['auc_pr']):>8}{f(v['auc_roc']):>7}{f(v['recall_at_50_pooled']):>8}{v['ece']:>7.3f}")
    print("=" * 70)


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    if isinstance(o, float) and not math.isfinite(o):
        return None
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if not np.isfinite(o) else float(o)
    return o


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="H3 readmission scorer")
    ap.add_argument("--submission", required=True)
    ap.add_argument("--truth", required=True)
    ap.add_argument("--out", default="score.json")
    a = ap.parse_args(argv)
    truth = load_truth(a.truth)
    sub = load_submission(a.submission)
    r = score(sub, truth)
    print_report(r)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(_clean(r), f, indent=2)
    print(f"Wrote {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
