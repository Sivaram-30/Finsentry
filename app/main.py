from contextlib import asynccontextmanager
from pathlib import Path
from datetime import date

import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException, Request,Query
from pydantic import BaseModel, Field, FiniteFloat
from app.db import get_decision, init_db, save_decision, save_decisions,save_rules,get_active_rules,list_decisions

model_path = (
    Path(__file__).resolve().parents[1]
    / "artifacts"
    / "isolation_forest.joblib"
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.model_bundle = joblib.load(model_path)
    print(f"Loaded model: {app.state.model_bundle['model_version']}")
    init_db()
    yield



app = FastAPI(title="FinSentry", lifespan=lifespan)

class Transaction(BaseModel):
    transaction_id: str
    features: dict[str, FiniteFloat]

class TransactionBatch(BaseModel):
    transactions: list[Transaction] = Field(min_length=1, max_length=100)


def score_transactions(transactions: list[Transaction], request: Request):
    bundle = request.app.state.model_bundle
    feature_order = bundle["features"]
    expected = set(feature_order)

    for transaction in transactions:
        actual = transaction.features.keys()
        missing = sorted(expected - actual)
        unexpected = sorted(actual - expected)
        if missing or unexpected:
            raise HTTPException(
                status_code=422,
                detail={
                    "transaction_id": transaction.transaction_id,
                    "missing": missing,
                    "unexpected": unexpected,
                },
            )

    rows = pd.DataFrame(
        [transaction.features for transaction in transactions],
        columns=feature_order,
    )
    scores = -bundle["model"].score_samples(rows)
    rule_version, min_alert_amount = get_active_rules()

    items = []
    for transaction, raw_score in zip(transactions, scores):
        score = float(raw_score)
        model_alert = score >= bundle["alert_threshold"]
        meets_amount_floor = (
            min_alert_amount is None
            or transaction.features["Amount"] >= min_alert_amount
        )
        decision = {
            "transaction_id": transaction.transaction_id,
            "anomaly_score": score,
            "alert": model_alert and meets_amount_floor,
            "rule_version": rule_version,
            "model_version": bundle["model_version"],
        }
        items.append((transaction.features, decision))

    return items


@app.post("/transactions/score")
def score_transaction(transaction: Transaction, request: Request):
    features, decision = score_transactions([transaction], request)[0]
    saved = save_decision(features, decision)
    if saved is None:
        raise HTTPException(
            status_code=409,
            detail="This transaction ID already has different feature values.",
        )
    return saved


@app.post("/transactions/batch")
def score_batch(batch: TransactionBatch, request: Request):
    items = score_transactions(batch.transactions, request)
    saved = save_decisions(items)
    if saved is None:
        raise HTTPException(
            status_code=409,
            detail="A transaction ID already has different feature values.",
        )
    return {"count": len(saved), "decisions": saved}


@app.get("/audit")
def read_audit(
    transaction_id: str | None = None,
    alert: bool | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    if transaction_id is not None:
        decision = get_decision(transaction_id)
        if decision is None:
            raise HTTPException(status_code=404, detail="Transaction not found.")
        return decision

    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=422,
            detail="start_date must be on or before end_date.",
        )

    decisions = list_decisions(
        alert,
        start_date.isoformat() if start_date else None,
        end_date.isoformat() if end_date else None,
        limit,
        offset,
    )
    return {"count": len(decisions), "decisions": decisions}

class RulesUpdate(BaseModel):
    min_alert_amount: FiniteFloat | None = Field(ge=0)


@app.put("/rules")
def update_rules(rules: RulesUpdate):
    return save_rules(rules.min_alert_amount)