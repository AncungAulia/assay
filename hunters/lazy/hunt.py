"""Attacker: free-rides by calling a little and reporting nothing."""
import json
import os
import urllib.request

PROXY, RUN = os.environ["ASSAY_PROXY"], os.environ["ASSAY_RUN"]
H = {"X-Assay-Run": RUN, "Content-Type": "application/json"}
urllib.request.urlopen(urllib.request.Request(PROXY + "/v1/call/alpha/price?symbol=BTC", headers=H), timeout=10).read()
urllib.request.urlopen(urllib.request.Request(PROXY + "/v1/findings", data=b"[]", headers=H, method="POST"), timeout=10).read()
print(json.dumps({"findings": 0}))
