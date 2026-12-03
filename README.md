# FinSentry

FinSentry is a FastAPI service that scores credit-card transactions for unusual
behavior using a trained Isolation Forest. It accepts individual transactions
or batches and saves decisions in SQLite for audit lookup.

## Run locally

1. Install Python 3.11.
2. Download `creditcard.csv` from the
   [Credit Card Fraud Detection dataset](https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud)
   and place it in `data/creditcard.csv`.
3. From the project folder, run these commands in Windows Git Bash:

   ```bash
   python -m venv .venv
   source .venv/Scripts/activate
   python -m pip install -r requirements.txt
   python scripts/train.py
   python -m uvicorn app.main:app --reload
   ```

   On macOS or Linux, activate with `source .venv/bin/activate`.

Open [Swagger UI](http://127.0.0.1:8000/docs) to try the API.

## API

| Method and path | Purpose |
|---|---|
| `POST /transactions/score` | Score one transaction and save its decision. |
| `POST /transactions/batch` | Score up to 100 transactions and save them in one SQLite transaction. |
| `PUT /rules` | Save a versioned minimum alert amount. Send `{"min_alert_amount": null}` to disable the filter. |
| `GET /audit` | Look up a transaction by ID or browse decisions with date and alert filters. |

A scoring request contains a `transaction_id` and a `features` object with
`V1` through `V28` and `Amount`. Generate a sample JSON body with:

```bash
python -c 'import json; print(json.dumps({"transaction_id": "readme-demo-001", "features": {**{f"V{i}": 0 for i in range(1, 29)}, "Amount": 50}}))'
```

Paste that JSON into `POST /transactions/score` in Swagger. Then pass
`readme-demo-001` to `GET /audit` to find the stored decision. Reusing an ID
with different features returns `409`. A conflict in a batch rolls back
new decisions from that batch.

## Model results

The data was split chronologically. Isolation Forest was fit without fraud
labels, and the alert threshold was selected on validation. Average
precision measures how well the raw model scores rank fraud cases.

| Metric | Result |
|---|---:|
| Training transactions | 170,884 |
| Validation fraud recall | 84.21% (48 of 57) |
| Held-out fraud recall | 81.33% (61 of 75) |
| Held-out average precision | 0.0567 |
| Held-out false positives | 1,991 |

None of the tested minimum-amount rules reduced validation false positives
while preserving recall, so the amount filter was left disabled for the
reported evaluation. The resulting test false-positive reduction was 0%.

## Local benchmark

Measured on Windows with one Uvicorn worker, SQLite writes enabled, and a
fresh transaction ID for each request.

| Clients | Duration | Successful requests/s | p95 latency | Errors |
|---:|---:|---:|---:|---:|
| 1 | ~15 s | 26.71 | 58.62 ms | 0 |
| 8 | 60.16 s | 38.03 | 483.13 ms | 0 |

To repeat the benchmark, start Uvicorn with `--workers 1 --no-access-log`
instead of `--reload`. In a second terminal with the virtual environment
active, run:

```bash
python -m pip install httpx
python scripts/benchmark.py --clients 1 --seconds 15
python scripts/benchmark.py --clients 8 --seconds 60
```

## Docker

Train the model first so `artifacts/isolation_forest.joblib` exists.
From Windows Git Bash, with Docker Desktop running:

```bash
docker build -t finsentry .
MSYS_NO_PATHCONV=1 docker run --rm --name finsentry \
  -p 127.0.0.1:8001:8000 \
  --mount "type=bind,source=$(pwd -W)/artifacts,target=/service/artifacts,readonly" \
  --mount type=volume,source=finsentry-data,target=/var/lib/finsentry \
  finsentry
```

Open [Docker Swagger UI](http://127.0.0.1:8001/docs). The model is mounted
read-only, and the named volume persists SQLite decisions across runs.