"""Simulated customers: about ten requests a second, so the shop always has something to log."""
import os
import random
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

PAGES = [("GET", "/products", 40), ("GET", "/orders", 25), ("POST", "/checkout", 25),
         ("GET", "/products/1", 7), ("GET", "/products/99", 3)]


def visit(http: httpx.Client) -> None:
    method, path, _ = random.choices(PAGES, [p[2] for p in PAGES])[0]
    try:
        http.request(method, path)
    except httpx.HTTPError:
        pass


if __name__ == "__main__":
    with httpx.Client(base_url=os.environ["SHOP_URL"], timeout=10) as http, ThreadPoolExecutor(30) as pool:
        while True:
            pool.submit(visit, http)
            time.sleep(random.expovariate(10))
