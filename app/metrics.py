#/home/srpihhllc/PlaidBridgeOpenBankingApi/app/metrics.py

from prometheus_client import Counter



REDIS_CONNECT_FAILURES_COUNTER = Counter(

    "redis_connect_failures_total",

    "Number of failed Redis connection attempts",

)

