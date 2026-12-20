"""A small shop that can be broken on purpose. Each fault makes the code really fail."""
import random
import time

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from demo import monitor_client

app = FastAPI()
app.state.fault = "none"
monitor_client.start()

PRICES = {1: 250, 2: 900, 3: 120}


def broken(name: str) -> bool:
    return app.state.fault == name


def open_database() -> None:
    time.sleep(random.uniform(0.005, 0.03))
    if broken("database_down"):
        psycopg.connect("host=127.0.0.1 port=1 dbname=shop connect_timeout=1")  # nothing listens there


def take_payment(request: Request) -> None:
    if broken("expired_key"):
        raise RuntimeError("payment provider returned 401 invalid api key")
    wait = random.uniform(0.9, 1.4) if broken("slow_payments") else random.uniform(0.04, 0.12)
    time.sleep(wait)
    if wait > 0.5:
        request.state.note = f"payment provider took {round(wait, 1) * 1000:.0f} ms"


@app.get("/products")
def products():
    time.sleep(random.uniform(0.005, 0.03))
    prices = {**PRICES, 2: None} if broken("bad_release") else PRICES
    return {item: round(price * 1.18, 2) for item, price in prices.items()}


@app.get("/products/{item}")
def product(item: int):
    if item not in PRICES:
        raise HTTPException(404, "no such product")
    return {"item": item, "price": PRICES[item]}


@app.get("/orders")
def orders():
    open_database()
    if random.random() < 0.02:  # an unrelated bug that is always there, so the logs are never clean
        return {}["coupon"]
    return []


@app.post("/checkout")
def checkout(request: Request):
    open_database()
    take_payment(request)
    return {"paid": True}


@app.post("/_fault")
def set_fault(body: dict):
    app.state.fault = body["fault"]
    return {"fault": app.state.fault}


@app.middleware("http")
async def send_logs(request: Request, call_next):
    if request.url.path == "/_fault":
        return await call_next(request)
    start, message = time.perf_counter(), ""
    try:
        response = await call_next(request)
    except Exception as e:
        message = " ".join(f"{type(e).__name__}: {e}".split())
        response = JSONResponse({"detail": "Internal Server Error"}, 500)
    route = getattr(request.scope.get("route"), "path", request.url.path)
    monitor_client.record(request.method, route, response.status_code, (time.perf_counter() - start) * 1000,
                          message or getattr(request.state, "note", ""))
    return response
