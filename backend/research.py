"""Build versioned research reports from immutable input datasets."""

from hashlib import sha256
import json
from platform import python_version

import numpy as np
import sklearn

from config import WEEK
from forecasting.evaluation import (
    backtest,
    bootstrap_mae_difference,
    classify_demand_profile,
    metrics,
    scenario_coverage,
    subgroup_metrics,
)
from forecasting.models import compute_permutation_importance, tune_hyperparameters
from inventory.simulation import simulation_details
from inventory.stock import Lot


def describe_run(payload, dataset_hash, weeks):
    start = len(weeks) - payload.periods
    specification = {
        "input": payload.model_dump(mode="json"),
        "datasetHash": dataset_hash,
        "firstDataWeek": weeks[0].isoformat(),
        "trainingThrough": weeks[start - 1].isoformat(),
        "firstTestWeek": weeks[start].isoformat(),
        "lastTestWeek": weeks[-1].isoformat(),
        "engine": {
            "methodVersion": "research-2",
            "python": python_version(),
            "numpy": np.__version__,
            "scikitLearn": sklearn.__version__,
        },
    }
    encoded = json.dumps(specification, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return sha256(encoded).hexdigest(), specification


def evaluation_report(weeks, demand, periods, *, tune: bool = False):
    split = len(weeks) - periods
    tuning = None
    params = None
    if tune:
        tuning = tune_hyperparameters(demand[:split], weeks[:split])
        params = tuning["bestParams"]
    rows = backtest(demand, weeks, periods, params=params, include_scenarios=True)
    baseline, difference, low, high = bootstrap_mae_difference(rows)
    profile = classify_demand_profile(demand[:-periods])
    return {
        "metrics": metrics(rows),
        "rows": rows,
        "baseline": baseline,
        "difference": float(difference),
        "low": float(low),
        "high": float(high),
        "scenarioCoverage": scenario_coverage(rows),
        "trainingProfile": profile,
        "subgroups": subgroup_metrics(rows, baseline),
        "permutationImportance": compute_permutation_importance(demand, weeks, periods, params=params),
        "tuning": tuning,
        "comparison": {"blockWeeks": 4, "bootstrapSamples": 2000, "seed": 42, "intervalLevel": 0.95},
    }


def simulation_report(weeks, demand, periods, opening, settings):
    stock = [Lot("OPEN", opening, weeks[-periods] + settings.shelf * WEEK, settings.cost)]
    rows, weekly = simulation_details(demand, weeks, periods, stock, *settings.arguments(), moq=settings.moq)
    target = settings.target * 100
    return {
        "summary": rows,
        "weekly": weekly,
        "targetFillRate": target,
        "comparisonPolicy": "A",
        "policiesMeetingTarget": [
            row["Phương án"]
            for row in rows
            if row["Đáp ứng (%)"] is not None and row["Đáp ứng (%)"] >= target
        ],
        "openingStockMode": "synthetic",
        "openingExpiry": stock[0].expiry,
    }
