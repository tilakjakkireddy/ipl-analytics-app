"""Train and compare chase win-probability models.

Compares:
  (a) logistic regression with interaction features
  (b) a small gradient-boosting model (sklearn only)

Reports log loss, Brier score, accuracy, and ROC-AUC on the held-out test
seasons, plus accuracy by balls_left bucket (early / middle / death). Checks
calibration and calibrates the best model if needed.

Saves the best model with joblib under ``models/`` (under 5 MB) and stores the
scikit-learn version used.
"""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV, calibration_curve
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    log_loss,
    roc_auc_score,
)
from sklearn.preprocessing import PolynomialFeatures, StandardScaler

from src import model_data
from src.model_data import (
    LABEL_COLUMN,
    build_chase_states,
    feature_columns,
    split_frames,
)

MODEL_DIR = Path(__file__).resolve().parents[1] / "models"
MODEL_PATH = MODEL_DIR / "chase_win_probability.joblib"
METADATA_PATH = MODEL_DIR / "model_metadata.json"

# Balls-left buckets for stratified accuracy reporting.
EARLY_MAX = 60   # more than 60 balls left = early
MIDDLE_MAX = 30  # 30-60 balls left = middle, under 30 = death


def _bucket(balls_left: float) -> str:
    if balls_left > EARLY_MAX:
        return "early"
    if balls_left > MIDDLE_MAX:
        return "middle"
    return "death"


def _evaluate(
    name: str,
    model,
    X_features: np.ndarray | pd.DataFrame,
    y: pd.Series,
    X_raw: pd.DataFrame,
    prefix: str = "",
) -> dict[str, float]:
    """Return log loss, Brier, accuracy, ROC-AUC for a fitted model."""
    proba = model.predict_proba(X_features)[:, 1]
    preds = (proba >= 0.5).astype(int)
    metrics: dict[str, float] = {
        f"{prefix}log_loss": float(log_loss(y, proba)),
        f"{prefix}brier": float(brier_score_loss(y, proba)),
        f"{prefix}accuracy": float(accuracy_score(y, preds)),
        f"{prefix}roc_auc": float(roc_auc_score(y, proba)),
    }
    # Accuracy by balls_left bucket (computed from the raw feature frame).
    balls_left = X_raw["balls_left"]
    for bucket in ("early", "middle", "death"):
        mask = balls_left.apply(_bucket) == bucket
        if mask.sum() > 0:
            bucket_preds = (proba[mask.values] >= 0.5).astype(int)
            metrics[f"{prefix}acc_{bucket}"] = float(
                accuracy_score(y[mask], bucket_preds)
            )
    print(
        f"{name}: log_loss={metrics[f'{prefix}log_loss']:.4f} "
        f"brier={metrics[f'{prefix}brier']:.4f} "
        f"accuracy={metrics[f'{prefix}accuracy']:.4f} "
        f"roc_auc={metrics[f'{prefix}roc_auc']:.4f}"
    )
    return metrics


def _check_calibration(
    name: str, model, X_features, y: pd.Series, prefix: str = ""
) -> dict[int, tuple[float, float, int]]:
    """Print calibration table (10 bins: mean predicted, actual win rate, count).

    Returns a dict mapping bin index -> (mean_predicted, observed_rate, count).
    """
    proba = model.predict_proba(X_features)[:, 1]
    try:
        prob_true, prob_pred = calibration_curve(y, proba, n_bins=10, strategy="uniform")
        # Compute bin edges manually (calibration_curve doesn't return them in
        # sklearn 1.5.2).
        bin_edges = np.linspace(0.0, 1.0, 11)
    except ValueError as error:
        print(f"  calibration curve skipped: {error}")
        return {}
    # Count samples per bin using the bin edges.
    counts = []
    for i in range(len(bin_edges) - 1):
        lo = bin_edges[i]
        hi = bin_edges[i + 1]
        if i < len(bin_edges) - 2:
            mask = (proba > lo) & (proba <= hi)
        else:
            mask = (proba >= lo) & (proba <= hi)
        counts.append(int(mask.sum()))
    print(f"Calibration for {name}{prefix}:")
    print(f"  {'bin':>4} {'mean_pred':>10} {'actual_rate':>12} {'count':>7}")
    result: dict[int, tuple[float, float, int]] = {}
    for i, (pt, pp, cnt) in enumerate(zip(prob_true, prob_pred, counts)):
        result[i] = (float(pp), float(pt), cnt)
        print(f"  {i+1:>4} {pp:>10.3f} {pt:>12.3f} {cnt:>7}")
    return result


def _print_test_calibration_table(model, X_test, y_test) -> None:
    """Print a standalone calibration table for the held-out test set."""
    print("\n=== Test-set calibration table (10 bins) ===")
    _check_calibration("gradient boosting (TEST)", model, X_test, y_test)


def train() -> dict[str, object]:
    """Train both models, pick the best on validation log loss, calibrate, save."""
    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    chase = build_chase_states()
    splits = split_frames(chase)
    feat_cols = feature_columns()

    X_train_raw = splits["train"][feat_cols]
    y_train = splits["train"][LABEL_COLUMN]
    X_val_raw = splits["val"][feat_cols]
    y_val = splits["val"][LABEL_COLUMN]
    X_test_raw = splits["test"][feat_cols]
    y_test = splits["test"][LABEL_COLUMN]

    print(
        f"Train rows: {len(X_train_raw):,}  Val rows: {len(X_val_raw):,}  "
        f"Test rows: {len(X_test_raw):,}"
    )
    print(
        f"Train win rate: {y_train.mean():.3f}  Val win rate: {y_val.mean():.3f}  "
        f"Test win rate: {y_test.mean():.3f}"
    )

    # ---- Model A: logistic regression with pairwise interactions ----
    scaler = StandardScaler()
    poly = PolynomialFeatures(degree=2, interaction_only=True, include_bias=False)
    X_train_scaled = scaler.fit_transform(X_train_raw)
    X_train_int = poly.fit_transform(X_train_scaled)
    X_val_scaled = scaler.transform(X_val_raw)
    X_val_int = poly.transform(X_val_scaled)
    X_test_scaled = scaler.transform(X_test_raw)
    X_test_int = poly.transform(X_test_scaled)

    lr = LogisticRegression(max_iter=20000, class_weight="balanced")
    lr.fit(X_train_int, y_train)
    lr_metrics_val = _evaluate(
        "logistic (val)", lr, X_val_int, y_val, X_val_raw, prefix="val_"
    )
    _check_calibration("logistic", lr, X_val_int, y_val, prefix=" (val)")

    # ---- Model B: gradient boosting with monotonic constraints ----
    # Feature order: runs_needed, balls_left, wickets_in_hand,
    # required_run_rate, current_run_rate, target, runs_last_12_balls
    # monotonic_cst: 1 = increasing, 0 = unconstrained, -1 = decreasing
    # - more runs needed -> lower win prob (-1)
    # - more balls left -> higher win prob (1), i.e. fewer balls left -> lower
    # - more wickets in hand -> higher win prob (1)
    # - higher required run rate -> lower win prob (-1)
    # - higher current run rate -> higher win prob (1)
    # - target -> unconstrained (0)
    # - more runs in last 12 balls -> higher win prob (1)
    MONOTONIC_CST = (-1, 1, 1, -1, 1, 0, 1)
    gb = HistGradientBoostingClassifier(
        max_depth=3,
        learning_rate=0.05,
        max_iter=200,
        min_samples_leaf=20,
        monotonic_cst=MONOTONIC_CST,
        random_state=42,
    )
    gb.fit(X_train_raw, y_train)
    gb_metrics_val = _evaluate(
        "gradient boosting (val)", gb, X_val_raw, y_val, X_val_raw, prefix="val_"
    )
    _check_calibration("gradient boosting", gb, X_val_raw, y_val, prefix=" (val)")

    # ---- Pick best on validation log loss ----
    if lr_metrics_val["val_log_loss"] <= gb_metrics_val["val_log_loss"]:
        best_name = "logistic_regression"
        best_model_raw = lr
        best_val_log_loss = lr_metrics_val["val_log_loss"]
        X_test_final = X_test_int
        X_val_final = X_val_int
        X_train_final = X_train_int
    else:
        best_name = "gradient_boosting"
        best_model_raw = gb
        best_val_log_loss = gb_metrics_val["val_log_loss"]
        X_test_final = X_test_raw
        X_val_final = X_val_raw
        X_train_final = X_train_raw

    print(f"\nBest model: {best_name} (val log loss = {best_val_log_loss:.4f})")

    # ---- Calibrate if needed ----
    # Fit the calibrator on VALIDATION data, not training data. Fitting
    # isotonic regression on the same data the base model was trained on
    # causes overfitting (isotonic is non-parametric and memorizes train
    # probabilities), which is why it worsened validation log loss in the
    # original implementation.
    calibrated = CalibratedClassifierCV(
        best_model_raw, method="isotonic", cv="prefit"
    )
    calibrated.fit(X_val_final, y_val)
    cal_metrics_val = _evaluate(
        f"{best_name} + isotonic calibration (val)",
        calibrated,
        X_val_final,
        y_val,
        X_val_raw,
        prefix="val_",
    )

    # Use calibrated if it improves validation log loss; otherwise raw.
    if cal_metrics_val["val_log_loss"] < best_val_log_loss:
        best_model = calibrated
        best_name += "_calibrated"
        print(
            f"Calibration improved val log loss: {cal_metrics_val['val_log_loss']:.4f}"
        )
    else:
        best_model = best_model_raw
        print("Calibration did not improve val log loss; using raw model.")

    # ---- Final evaluation on held-out test seasons ----
    test_metrics = _evaluate(
        f"{best_name} (TEST)", best_model, X_test_final, y_test, X_test_raw
    )
    _print_test_calibration_table(best_model, X_test_final, y_test)

    # ---- Save model + metadata ----
    joblib.dump(best_model, MODEL_PATH)
    size_mb = MODEL_PATH.stat().st_size / (1024 * 1024)

    import sklearn

    metadata = {
        "model_name": best_name,
        "sklearn_version": sklearn.__version__,
        "feature_columns": feat_cols,
        "label_column": LABEL_COLUMN,
        "val_log_loss": best_val_log_loss,
        "test_metrics": test_metrics,
        "model_size_mb": round(size_mb, 4),
        "train_rows": int(len(X_train_raw)),
        "val_rows": int(len(X_val_raw)),
        "test_rows": int(len(X_test_raw)),
        "season_split": {
            "train": f"<={model_data.TRAIN_MAX_SEASON if hasattr(model_data, 'TRAIN_MAX_SEASON') else 'N/A'}",
            "val": f"{model_data.VAL_MIN_SEASON if hasattr(model_data, 'VAL_MIN_SEASON') else 'N/A'}-{model_data.VAL_MAX_SEASON if hasattr(model_data, 'VAL_MAX_SEASON') else 'N/A'}",
            "test": f">={model_data.TEST_MIN_SEASON if hasattr(model_data, 'TEST_MIN_SEASON') else 'N/A'}",
        },
    }
    METADATA_PATH.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    print(f"\nSaved model to {MODEL_PATH} ({size_mb:.2f} MB)")
    print(f"Test metrics: {test_metrics}")
    return metadata


def load_model() -> object:
    """Load the saved chase win-probability model (or train it if missing)."""
    if not MODEL_PATH.exists():
        train()
    return joblib.load(MODEL_PATH)


if __name__ == "__main__":
    train()
