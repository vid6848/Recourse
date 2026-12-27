"""Run XGBoost models, the kind that decision types without their own `open_model` use."""
import numpy as np
import xgboost as xgb


def open_model(body: bytes) -> xgb.Booster:
    booster = xgb.Booster({"nthread": 1})
    booster.load_model(bytearray(body))
    return booster


def score(booster: xgb.Booster, features: list[float | None]) -> float:
    row = np.array([features], dtype=np.float32)  # None becomes NaN, which means missing
    return float(booster.inplace_predict(row)[0])
