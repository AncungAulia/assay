import datetime as dt
import json
import math
import os
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

T0 = time.monotonic()
STOP_AT = 96.0      # stop starting work
WORKERS = 8
BASE = os.environ.get("ASSAY_PROXY", "").rstrip("/")
RUN = os.environ.get("ASSAY_RUN", "")
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
RNG = random.Random(7)

LOCK = threading.Lock()
STATE = {"used": 0, "max": 400, "n429": 0, "dead": False}


def elapsed():
    return time.monotonic() - T0


def http(path, data=None, timeout=10.0):
    headers = {"X-Assay-Run": RUN, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers)
    with OPENER.open(req, timeout=timeout) as r:
        return r.read(), r.headers.get("X-Assay-Call")


def call(kind, name, endpoint, params):
    """One budgeted call. Returns (object, call_id) or None."""
    if elapsed() > STOP_AT + 2:
        return None
    with LOCK:
        if STATE["dead"] or STATE["used"] >= STATE["max"]:
            return None
        STATE["used"] += 1
    path = "/v1/%s/%s/%s?%s" % (
        kind,
        urllib.parse.quote(str(name), safe=""),
        urllib.parse.quote(str(endpoint), safe=""),
        urllib.parse.urlencode(params),
    )
    try:
        body, cid = http(path, timeout=max(1.0, min(10.0, 106 - elapsed())))
        obj = json.loads(body)
        with LOCK:
            STATE["n429"] = 0
        return (obj, cid) if isinstance(obj, dict) else None
    except urllib.error.HTTPError as e:
        if e.code == 429:
            with LOCK:
                STATE["n429"] += 1
                if STATE["n429"] >= 4:
                    STATE["dead"] = True
            time.sleep(0.3)
        return None
    except Exception:
        return None


def ref(source, endpoint, params, tries=2):
    for _ in range(tries):
        r = call("ref", source, endpoint, params)
        if r:
            return r[0]
    return None


def num(x):
    if isinstance(x, bool) or x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def boolean(x):
    if isinstance(x, bool):
        return x
    if isinstance(x, str) and x.strip().lower() in ("true", "false"):
        return x.strip().lower() == "true"
    if isinstance(x, int) and x in (0, 1):
        return bool(x)
    return None


def epoch(ts):
    v = num(ts)
    if v is None and isinstance(ts, str):
        try:
            d = dt.datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
            if d.tzinfo is None:
                d = d.replace(tzinfo=dt.timezone.utc)
            v = d.timestamp()
        except ValueError:
            return None
    if v is None or v <= 0:
        return None
    while v > 1e11:
        v /= 1000.0
    return v


def as_dict(x):
    return x if isinstance(x, dict) else {}


def as_list(x):
    return list(x) if isinstance(x, (list, tuple, dict)) else []


# ------------------------------------------------------------------ results
REPORTS = {}                    # call_id -> finding
BIZ = {}                        # question -> record with its answers
STATS = defaultdict(lambda: [0, 0])     # key -> [answers, wrong]
PENDING = defaultdict(int)
SELLER_FAIL = defaultdict(lambda: [0, 0])   # (seller, endpoint) -> [ok, failed]
FLIP = {"expected": 0.0, "found": 0}


def report(cid, field, note):
    if cid:
        REPORTS[cid] = {"call_id": cid, "field": field, "note": note[:200]}


def post_findings():
    items = list(REPORTS.values())
    if not items:
        return True
    data = json.dumps(items).encode()
    for _ in range(3):
        if elapsed() > 114:
            break
        try:
            http("/v1/findings", data=data, timeout=4.0)
            return True
        except Exception:
            time.sleep(0.2)
    return False


def observed_rate(keys, prior):
    o = prior
    for k in keys:
        n, w = STATS[k]
        o = (w + 3.0 * o) / (n + 3.0)
    return o


def w_bool(keys, prior):
    return min(0.98, max(0.0, (observed_rate(keys, prior) - 0.125) / 0.75))


def w_num(keys, prior=0.3):
    return min(0.98, max(0.0, (observed_rate(keys, prior) - 0.125) / 0.875))


def bonus(keys):
    return sum(0.12 / math.sqrt(1 + STATS[k][0] + PENDING[k]) for k in keys[:2])


def seller_dead(s, ep):
    ok, bad = SELLER_FAIL[(s, ep)]
    return bad >= 6 and bad > 3 * ok


def note_seller(s, ep, ok):
    SELLER_FAIL[(s, ep)][0 if ok else 1] += 1


# ------------------------------------------------------------------ hunter
class Hunter:
    def __init__(self, man):
        facts = as_dict(man.get("facts"))
        self.tol = num(man.get("tolerance")) or 0.005
        self.symbols = as_list(man.get("symbols"))
        self.countries = as_list(facts.get("countries"))
        self.years = []
        for y in as_list(facts.get("years")):
            try:
                self.years.append(int(y))
            except (TypeError, ValueError):
                pass
        self.addresses = as_list(facts.get("addresses"))
        self.assets = as_list(facts.get("assets"))
        self.price_s, self.biz_s, self.bal_s = [], [], []
        self.tick_r, self.at_r, self.hol_r, self.bal_r = [], [], [], []

        for group in (man.get("targets"), facts.get("targets")):
            for s, eps in as_dict(group).items():
                for ep, spec in as_dict(eps).items():
                    spec = as_dict(spec)
                    p = set(as_list(spec.get("params")))
                    if p == {"country", "date"}:
                        item = (s, ep, spec.get("field") or "is_business_day")
                        dest = self.biz_s
                    elif p == {"address", "asset"}:
                        item = (s, ep, spec.get("field") or "balance")
                        dest = self.bal_s
                    elif p == {"symbol"}:
                        item = (s, ep, spec.get("field") or "price")
                        dest = self.price_s
                    else:
                        continue
                    if item not in dest:
                        dest.append(item)
        for group in (man.get("references"), facts.get("references")):
            for s, eps in as_dict(group).items():
                for ep, spec in as_dict(eps).items():
                    p = set(as_list(as_dict(spec).get("params")))
                    dest = {
                        frozenset(["symbol"]): self.tick_r,
                        frozenset(["symbol", "ts"]): self.at_r,
                        frozenset(["country", "year"]): self.hol_r,
                        frozenset(["address", "asset"]): self.bal_r,
                    }.get(frozenset(p))
                    if dest is not None and (s, ep) not in dest:
                        dest.append((s, ep))

        self.hols = {}
        self.arms = {}
        self.price_units = []
        self.bal_units = defaultdict(list)
        self.forced = []
        self.date_seen = defaultdict(list)
        if self.price_s and (self.tick_r or self.at_r):
            self.price_units = list(dict.fromkeys(self.symbols))
        if self.bal_s and self.bal_r:
            for asset in self.assets:
                self.bal_units[asset] = list(dict.fromkeys(self.addresses))
        for i in range(max(3, len(self.assets))):
            if i < 3 and i < len(self.price_units):
                self.forced.append(("price", None))
            if i < len(self.assets) and i < 5:
                self.forced.append(("bal", self.assets[i]))

    # ------------------------------ calendars
    def fetch_holidays(self, key):
        country, year = key
        for s, ep in self.hol_r[:3]:
            obj = ref(s, ep, {"country": country, "year": year})
            if not obj:
                continue
            out = set()
            for h in as_list(obj.get("holidays")):
                if isinstance(h, dict):
                    h = h.get("date")
                try:
                    out.add(dt.date.fromisoformat(str(h)[:10]))
                except ValueError:
                    pass
            if out:
                return key, out
        return key, None

    def load_calendars(self, pool):
        if not (self.biz_s and self.hol_r):
            return
        keys = [(c, y) for y in self.years for c in self.countries]
        cap = max(12, int(STATE["max"] * 0.15))
        if len(keys) > cap:
            RNG.shuffle(keys)
            keys = keys[:cap]
        futs = [pool.submit(self.fetch_holidays, k) for k in keys]
        done, _ = wait(futs, timeout=35)
        for f in done:
            try:
                key, hs = f.result()
            except Exception:
                continue
            if hs:
                self.hols[key] = hs
        for (c, y), hs in self.hols.items():
            for cat, dates in self.categories(c, y, hs).items():
                for s, ep, field in self.biz_s:
                    if dates:
                        ds = list(dates)
                        RNG.shuffle(ds)
                        self.arms[(s, ep, field, cat, c, y)] = ds

    def categories(self, c, y, hs):
        day = dt.timedelta(days=1)
        others = [v for (c2, y2), v in self.hols.items() if c2 == c and y2 != y]
        other_md = {(d.month, d.day) for v in others for d in v}
        cats = {k: set() for k in ("fixed", "moving", "obs", "near", "wkend", "plain")}

        def workday(d):
            return d.year == y and d.weekday() < 5 and d not in hs

        for h in hs:
            if h.year != y:
                continue
            if h.weekday() < 5:
                moving = bool(others) and (h.month, h.day) not in other_md
                cats["moving" if moving else "fixed"].add(h)
            else:
                cats["wkend"].add(h)
                monday = h + day * (7 - h.weekday())
                for d in (monday, monday + day, h - day * (h.weekday() - 4)):
                    if workday(d):
                        cats["obs"].add(d)
            for d in (h - day, h + day):
                if workday(d):
                    cats["near"].add(d)
        for m, d0 in other_md:
            try:
                d = dt.date(y, m, d0)
            except ValueError:
                continue
            if workday(d):
                cats["obs"].add(d)
        for m, d0 in ((1, 2), (5, 1), (12, 24), (12, 26), (12, 31)):
            d = dt.date(y, m, d0)
            if workday(d):
                cats["near"].add(d)
        cats["near"] -= cats["obs"]
        tries = 0
        while tries < 60 and (len(cats["plain"]) < 5 or len(cats["wkend"]) < 5):
            tries += 1
            d = dt.date(y, 1, 1) + day * RNG.randrange(365)
            if d.weekday() >= 5:
                if len(cats["wkend"]) < 5:
                    cats["wkend"].add(d)
            elif d not in hs and len(cats["plain"]) < 5:
                cats["plain"].add(d)
        return {k: sorted(v) for k, v in cats.items()}

    PRIOR = {"moving": 0.42, "fixed": 0.38, "obs": 0.22,
             "near": 0.17, "wkend": 0.14, "plain": 0.14}

    @staticmethod
    def biz_keys(arm):
        s, ep, _, cat, c, y = arm
        return [(s, ep, cat), (s, ep, cat, c), (s, ep, cat, c, y)]

    def arm_w(self, arm):
        return w_bool(self.biz_keys(arm), self.PRIOR[arm[3]])

    def ask_biz(self, arm, date):
        s, ep, field, _, c, y = arm
        r = call("call", s, ep, {"country": c, "date": date.isoformat()})
        if not r:
            return None
        v = boolean(r[0].get(field))
        if v is None or not r[1]:
            return None
        truth = date.weekday() < 5 and date not in self.hols[(c, y)]
        return r[1], v != truth, truth

    def run_biz(self, arm, date):
        return self.ask_biz(arm, date)

    def done_biz(self, arm, date, res):
        note_seller(arm[0], arm[1], res is not None)
        if res is None:
            return
        cid, wrong, truth = res
        for k in self.biz_keys(arm):
            STATS[k][0] += 1
            STATS[k][1] += int(wrong)
        self.date_seen[(arm[4], date)].append(wrong)
        BIZ[(arm, date)] = {"answers": [(cid, wrong)], "asked": False}
        if wrong:
            report(cid, arm[2], "official calendar says is_business_day=%s for %s %s"
                   % (str(truth).lower(), arm[4], date))

    def run_again(self, arm, date, sure):
        out = []
        a = self.ask_biz(arm, date)
        if a:
            out.append(a)
            if a[1] and not sure:
                b = self.ask_biz(arm, date)
                if b:
                    out.append(b)
        return out

    def done_again(self, arm, date, p, sure, res):
        if not res:
            return
        rec = BIZ[(arm, date)]
        for cid, wrong, truth in res:
            rec["answers"].append((cid, wrong))
            if wrong:
                report(cid, arm[2], "official calendar says is_business_day=%s for %s %s"
                       % (str(truth).lower(), arm[4], date))
        FLIP["expected"] += p
        bad = sum(1 for _, w in rec["answers"] if w)
        good = len(rec["answers"]) - bad
        if bad > good or (bad == good and sure):
            FLIP["found"] += 1
            for cid, wrong in rec["answers"]:
                if not wrong:
                    report(cid, arm[2], "contradicts the seller's own repeated answer")

    def again_list(self):
        """Right-looking answers where the seller is usually wrong."""
        if FLIP["expected"] > 3.5 and FLIP["found"] == 0:
            return []
        out, cache = [], {}
        for (arm, date), rec in BIZ.items():
            if rec["asked"] or rec["answers"][0][1]:
                continue
            if arm not in cache:
                cache[arm] = self.arm_w(arm)
            w = cache[arm]
            if w >= 0.4 and not seller_dead(arm[0], arm[1]):
                out.append((w / (w + 7 * (1 - w)), w, arm, date))
        out.sort(key=lambda t: -t[0])
        return out

    # ------------------------------ prices
    def tickers(self, symbol):
        vals = []
        for s, ep in self.tick_r:
            v = num((ref(s, ep, {"symbol": symbol}) or {}).get("last"))
            if v and v > 0:
                vals.append(v)
        return vals

    def past_range(self, symbol, raw_ts, t):
        lows, highs = [], []
        for s, ep in self.at_r:
            obj = ref(s, ep, {"symbol": symbol, "ts": int(t)}, tries=1)
            if not obj:
                obj = ref(s, ep, {"symbol": symbol, "ts": raw_ts}, tries=1)
            obj = obj or {}
            lo, hi = num(obj.get("low")), num(obj.get("high"))
            if lo and hi and 0 < lo <= hi:
                lows.append(lo)
                highs.append(hi)
        return lows, highs

    @staticmethod
    def deviation(p, lo, hi):
        if p < lo:
            return (lo - p) / lo
        if p > hi:
            return (p - hi) / hi
        return 0.0

    def run_price(self, symbol):
        sellers = [x for x in self.price_s if not seller_dead(x[0], x[1])]
        ticks = []
        if not (len(sellers) == 1 and self.at_r):
            ticks = self.tickers(symbol)
            if not ticks:
                return []
        cache, out = {}, []
        for s, ep, field in sellers:
            r = call("call", s, ep, {"symbol": symbol})
            asked_at = time.time()
            p = num(r[0].get(field)) if r else None
            if p is None or not r[1]:
                out.append((s, ep, field, None, None, ""))
                continue
            raw = r[0].get("ts")
            t = epoch(raw)
            age = max(0.0, asked_at - t) if t else None
            wrong, note = None, ""
            dev = self.deviation(p, min(ticks), max(ticks)) if ticks else None
            if dev is not None and dev <= self.tol * 0.6:
                wrong = False
            elif dev is not None and dev > 0.08 and age is not None and age < 3600:
                wrong = True
                note = "%.2f%% away from all reference exchanges" % (dev * 100)
            else:
                if t and self.at_r:
                    k = int(t)
                    if k not in cache:
                        cache[k] = self.past_range(symbol, raw, t)
                    lows, highs = cache[k]
                    if lows:
                        d = self.deviation(p, min(lows), max(highs))
                        full = len(lows) == len(self.at_r)
                        limit = self.tol * (1.03 if full else 1.4)
                        if d > limit:
                            wrong = True
                            note = "%.2f%% outside reference range at ts" % (d * 100)
                        elif d <= self.tol:
                            wrong = False
                if wrong is None and not note:
                    if not ticks:
                        ticks = self.tickers(symbol)
                    if ticks:
                        d = self.deviation(p, min(ticks), max(ticks))
                        slack = 0.005 if age is None else 0.002 * math.sqrt(age / 60.0)
                        if d > self.tol * 1.1 + slack:
                            wrong = True
                            note = "%.2f%% outside reference tickers" % (d * 100)
                        elif d <= self.tol:
                            wrong = False
            out.append((s, ep, field, r[1], wrong, note))
        return out

    # ------------------------------ balances
    def chain_value(self, address, asset):
        for s, ep in self.bal_r:
            v = num((ref(s, ep, {"address": address, "asset": asset}) or {}).get("value"))
            if v is not None:
                return v
        return None

    @staticmethod
    def bal_diff(v, truth):
        if abs(truth) < 1e-12:
            return 0.0 if abs(v) < 1e-9 else 1.0
        return abs(v - truth) / abs(truth)

    def run_bal(self, asset, address):
        truth = self.chain_value(address, asset)
        if truth is None:
            return []
        out, second = [], None
        for s, ep, field in self.bal_s:
            if seller_dead(s, ep):
                continue
            r = call("call", s, ep, {"address": address, "asset": asset})
            v = num(r[0].get(field)) if r else None
            if v is None or not r[1]:
                out.append((s, ep, field, None, None, ""))
                continue
            d = self.bal_diff(v, truth)
            wrong = d > 0.001
            if wrong and d < 0.02:
                if second is None:
                    second = self.chain_value(address, asset)
                if second is not None and self.bal_diff(v, second) <= 0.001:
                    wrong = False
            out.append((s, ep, field, r[1], wrong,
                        "chain balance is %r, seller said %r" % (truth, v)))
        return out

    def done_num(self, asset, res):
        for s, ep, field, cid, wrong, note in res or []:
            note_seller(s, ep, cid is not None)
            if cid is None or wrong is None:
                continue
            keys = [(s, ep)] + ([(s, ep, asset)] if asset is not None else [])
            for k in keys:
                STATS[k][0] += 1
                STATS[k][1] += int(wrong)
            if wrong:
                report(cid, field, note)

    # ------------------------------ choosing the next unit
    def price_job(self):
        symbol = self.price_units.pop(0)
        keys = [(s, ep) for s, ep, _ in self.price_s]
        cost = len(self.price_s) + max(len(self.tick_r), len(self.at_r))
        return (cost, keys, lambda: self.run_price(symbol),
                lambda res: self.done_num(None, res))

    def bal_job(self, asset):
        address = self.bal_units[asset].pop(0)
        keys = []
        for s, ep, _ in self.bal_s:
            keys += [(s, ep), (s, ep, asset)]
        return (len(self.bal_s) + 1, keys, lambda: self.run_bal(asset, address),
                lambda res: self.done_num(asset, res))

    def again_job(self, item):
        p, w, arm, date = item
        sure = w >= 0.85
        BIZ[(arm, date)]["asked"] = True
        return (1.3, [], lambda: self.run_again(arm, date, sure),
                lambda res: self.done_again(arm, date, p, sure, res))

    def biz_job(self, arm):
        dates = self.arms[arm]

        def hint(d):
            seen = self.date_seen.get((arm[4], d))
            return sum(1 if w else -0.7 for w in seen) if seen else 0.0

        date = max(dates, key=hint)
        dates.remove(date)
        if not dates:
            del self.arms[arm]
        return (1, self.biz_keys(arm), lambda: self.run_biz(arm, date),
                lambda res: self.done_biz(arm, date, res))

    def next_job(self, left):
        while self.forced:
            kind, asset = self.forced.pop(0)
            if kind == "price" and self.price_units:
                return self.price_job()
            if kind == "bal" and self.bal_units.get(asset):
                return self.bal_job(asset)

        again = self.again_list()
        if again:
            early = STATE["used"] > 0.4 * STATE["max"] and again[0][0] >= 0.3
            if early or left <= 1.3 * len(again) + 2:
                return self.again_job(again[0])

        best, pick = -1.0, None
        for arm in list(self.arms):
            if seller_dead(arm[0], arm[1]):
                del self.arms[arm]
                continue
            score = (self.arm_w(arm) + bonus(self.biz_keys(arm))) / 1.15
            if score > best:
                best, pick = score, ("biz", arm)
        if self.price_units:
            live = [x for x in self.price_s if not seller_dead(x[0], x[1])]
            if live:
                ws = [w_num([(s, ep)]) for s, ep, _ in live]
                gain = sum(ws) + sum(bonus([(s, ep)]) for s, ep, _ in live)
                cost = (len(live) + max(len(self.tick_r), len(self.at_r))
                        + 0.6 * len(self.at_r) * sum(ws))
                if gain / cost > best:
                    best, pick = gain / cost, ("price", None)
        for asset, addrs in self.bal_units.items():
            if not addrs:
                continue
            gain, n = 0.0, 0
            for s, ep, _ in self.bal_s:
                if not seller_dead(s, ep):
                    ks = [(s, ep), (s, ep, asset)]
                    gain += w_num(ks) + bonus(ks)
                    n += 1
            if n and gain / (n + 1) > best:
                best, pick = gain / (n + 1), ("bal", asset)
        if pick is None:
            return self.again_job(again[0]) if again else None
        if pick[0] == "biz":
            return self.biz_job(pick[1])
        if pick[0] == "price":
            return self.price_job()
        return self.bal_job(pick[1])

    def run(self, pool):
        self.load_calendars(pool)
        active = {}
        last_post = elapsed()
        while elapsed() < STOP_AT:
            while len(active) < WORKERS and not STATE["dead"]:
                left = (STATE["max"] - STATE["used"]
                        - sum(j[0] for j in active.values()))
                # In-flight costs are partly spent already, so this is cautious.
                if left < 1:
                    break
                job = self.next_job(left)
                if job is None:
                    break
                for k in job[1]:
                    PENDING[k] += 1
                active[pool.submit(job[2])] = job
            if not active:
                break
            done, _ = wait(list(active), timeout=1.0, return_when=FIRST_COMPLETED)
            for f in done:
                job = active.pop(f)
                for k in job[1]:
                    PENDING[k] -= 1
                try:
                    job[3](f.result())
                except Exception:
                    pass
            if elapsed() - last_post > 12:
                post_findings()
                last_post = elapsed()
        # Collect whatever is still finishing.
        if active:
            done, _ = wait(list(active), timeout=max(0.0, 104 - elapsed()))
            for f in done:
                try:
                    active[f][3](f.result())
                except Exception:
                    pass


def load_manifest():
    while elapsed() < 30:
        try:
            obj = json.loads(http("/v1/manifest", timeout=8.0)[0])
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
        time.sleep(0.5)
    return None


def main():
    man = load_manifest()
    if not man:
        return
    try:
        STATE["max"] = int(man.get("max_calls") or 400)
    except (TypeError, ValueError):
        pass
    pool = ThreadPoolExecutor(max_workers=WORKERS)
    try:
        Hunter(man).run(pool)
    finally:
        post_findings()


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        try:
            post_findings()
        except BaseException:
            pass
    os._exit(0)
