"""Paid x402 calendar sellers in the live exam: bought on a schedule under caps, served from the purchase."""

import json

import pytest
from fastapi.testclient import TestClient

from assay import facts, paid
from assay.validator import proxy
from assay.x402 import Caps, Ledger, Refused

CATALOG = {"from_round": 24500, "years": [2026, 2027], "sellers": [
    {"target": "shop-a", "countries": ["JP", "HK"], "method": "GET",
     "url": "https://a.example/holidays?country={country}&year={year}", "body": None, "usd": 0.002, "pay_to": "0x" + "a" * 40},
    {"target": "shop-b", "countries": ["JP"], "method": "POST", "url": "https://b.example/v1",
     "body": {"country": "{country}", "year": "{year}"}, "usd": 0.001, "pay_to": "0x" + "b" * 40}]}

# the shapes sellers really answered in December 2026, cut short
SHAPES = {
    "list with global": {"year": 2026, "holidays": [{"date": "2026-09-21", "global": True}, {"date": "2026-09-23", "global": True},
                                                    {"date": "2026-06-01", "global": False}]},
    "data wrapper, national": {"data": {"holidays": [{"date": "2026-09-21", "national": True}, {"date": "2026-09-23", "national": True}]}},
    "is_global": {"holidays": [{"date": "2026-09-21", "is_global": True}, {"date": "2026-09-23", "is_global": True}]},
    "spanish": {"festivos": [{"fecha": "2026-09-21", "ambito": "nacional"}, {"fecha": "2026-09-23", "ambito": "nacional"},
                             {"fecha": "2026-05-01", "ambito": "regional"}]},
    "no flag": {"holidays": [{"date": "2026-09-21"}, {"date": "2026-09-23"}, {"date": "2027-01-01"}]},
}


@pytest.mark.parametrize("shape", SHAPES)
def test_holiday_lists_are_read_from_every_answer_shape(shape):
    assert paid.holidays_in(SHAPES[shape], 2026) == ["2026-09-21", "2026-09-23"]


def test_an_answer_without_a_list_is_unreadable():
    with pytest.raises(ValueError):
        paid.holidays_in({"business_days": 249}, 2027)


def fake_buyer(answers=None, fail=()):
    bought = []

    def buyer(seller, account, caps, ledger):
        ledger.reserve(int(float(seller["usd"]) * 1e6), seller["id"], f"n{len(bought)}", caps)
        bought.append(seller)
        if seller["id"] in fail:
            return {"seller": seller["id"], "outcome": "not delivered", "status": 500}
        year = 2027 if "2027" in seller["id"] else 2026
        body = (answers or {}).get(seller["id"], {"holidays": [{"date": f"{year}-09-21", "global": True}]})
        return {"seller": seller["id"], "outcome": "delivered", "answer": json.dumps(body), "tx": "0x" + "1" * 64,
                "answered_at": 1000.0, "usd": float(seller["usd"])}
    buyer.bought = bought
    return buyer


def run_prefetch(tmp_path, buyer, caps=Caps(10_000, 100_000, 1_000_000), now=1000.0):
    return paid.prefetch(CATALOG, tmp_path / "paid", None, caps, Ledger(tmp_path / "ledger.jsonl"),
                         tmp_path / "purchases.jsonl", now=now, buyer=buyer)


def test_prefetch_buys_each_seller_country_and_year_once(tmp_path):
    buyer = fake_buyer()
    result = run_prefetch(tmp_path, buyer)
    assert set(result.values()) == {"bought"} and len(result) == 6          # a: JP, HK x 2 years; b: JP x 2 years
    post = next(s for s in buyer.bought if s["id"] == "shop-b#JP-2027")
    assert post["body"] == {"country": "JP", "year": 2027}                   # the year is sent as a number
    saved = json.loads((tmp_path / "paid" / "shop-a" / "HK-2026.json").read_text())
    assert saved["holidays"] == ["2026-09-21"] and saved["tx"].startswith("0x") and len(saved["sha256"]) == 64
    index = json.loads((tmp_path / "paid" / "index.json").read_text())
    assert index["from_round"] == 24500 and index["sellers"]["shop-b"] == {"countries": ["JP"]}
    assert len((tmp_path / "purchases.jsonl").read_text().splitlines()) == 6


def test_a_fresh_purchase_is_not_bought_again(tmp_path):
    run_prefetch(tmp_path, fake_buyer())
    again = fake_buyer()
    assert set(run_prefetch(tmp_path, again, now=1000.0 + paid.REFRESH_S - 1).values()) == {"fresh"}
    assert again.bought == []
    assert set(run_prefetch(tmp_path, again, now=1000.0 + paid.REFRESH_S + 1).values()) == {"bought"}


def test_the_daily_cap_stops_buying(tmp_path):
    caps = Caps(call=10_000, day=4_500, total=1_000_000)                   # room for two purchases at $0.002
    result = run_prefetch(tmp_path, fake_buyer(), caps=caps)
    assert list(result.values()).count("bought") == 2
    assert any(v.startswith("refused: daily cap") for v in result.values())
    assert all(v.startswith(("bought", "refused", "skipped")) for v in result.values())
    spent_today, total = Ledger(tmp_path / "ledger.jsonl").spent()
    assert spent_today == total == 4_000


def test_a_failed_purchase_leaves_no_answer_behind(tmp_path):
    result = run_prefetch(tmp_path, fake_buyer(fail={"shop-a#JP-2026"}))
    assert result["shop-a#JP-2026"].startswith("not delivered")
    assert not (tmp_path / "paid" / "shop-a" / "JP-2026.json").exists()


def test_a_seller_that_asks_more_is_refused_and_nothing_is_saved(tmp_path):
    def refusing(seller, *a):
        raise Refused("seller now charges $0.5, listed is $0.002")
    result = run_prefetch(tmp_path, refusing)
    assert all(v.startswith("refused") for v in result.values())
    assert not (tmp_path / "paid" / "shop-a").exists()


@pytest.fixture
def paid_dir(tmp_path, monkeypatch):
    run_prefetch(tmp_path, fake_buyer(answers={"shop-a#JP-2026": {"holidays": [{"date": "2026-09-21", "global": True},
                                                                                {"date": "2026-09-23", "global": True}]}}))
    d = tmp_path / "paid"
    index = json.loads((d / "index.json").read_text())
    monkeypatch.setattr(facts, "PAID_DIR", d)
    monkeypatch.setattr(facts, "PAID", index)
    monkeypatch.setattr(facts, "PAID_TARGETS", {"shop-a": ("JP", "HK"), "shop-b": ("JP",)})
    monkeypatch.setattr(facts, "PAID_FROM_ROUND", 24500)
    monkeypatch.setattr(facts, "CALENDAR_COUNTRIES", {**facts.CALENDAR_COUNTRIES, "shop-a": ("JP", "HK"), "shop-b": ("JP",)})
    monkeypatch.setattr(facts, "TARGETS", {**facts.TARGETS, "shop-a": "business_day", "shop-b": "business_day"})
    return d


def test_a_paid_target_answers_from_its_purchase(paid_dir):
    f = facts.Facts(http=lambda *a: pytest.fail("a paid answer must not fetch anything"), clock=lambda: 2000.0)
    a = f.ask_business_day("shop-a", "JP", "2026-09-22")
    assert a["is_business_day"] is True                                      # the seller's list lacks 22 Sep: a real error
    assert a["tx"].startswith("0x") and a["source_url"].startswith("https://a.example") and a["bought_at"] == 1000.0
    assert f.ask_business_day("shop-a", "JP", "2026-09-23")["is_business_day"] is False


def test_a_paid_target_never_answers_from_an_old_or_missing_purchase(paid_dir):
    old = facts.Facts(clock=lambda: 1000.0 + paid.MAX_AGE_S + 1)
    with pytest.raises(facts.FactError, match="too old"):
        old.ask_business_day("shop-a", "JP", "2026-09-22")
    (paid_dir / "shop-b" / "JP-2027.json").unlink()
    with pytest.raises(facts.FactError, match="no purchase"):
        facts.Facts(clock=lambda: 2000.0).ask_business_day("shop-b", "JP", "2027-03-22")
    with pytest.raises(facts.FactError, match="does not cover"):
        facts.Facts(clock=lambda: 2000.0).ask_business_day("shop-b", "HK", "2027-03-22")


def test_paid_targets_are_offered_only_from_their_announced_round(paid_dir):
    assert "shop-a" not in facts.targets_for(24499)
    assert {"shop-a", "shop-b", "nager"} <= facts.targets_for(24500)
    assert "shop-a" in facts.targets_for(None)                               # runs outside a round (tests, local tries)


def test_the_proxy_hides_and_refuses_a_paid_target_before_its_round(paid_dir, monkeypatch, tmp_path):
    admin = "t"
    monkeypatch.setattr(proxy, "ADMIN_TOKEN", admin)
    monkeypatch.setattr(proxy, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(proxy, "RUNS", {})
    monkeypatch.setattr(proxy, "EXAMS", {})
    monkeypatch.setattr(proxy, "FACTS", {t: {"business_day": (f"/facts/{t}/business_day", ("country", "date"), ("is_business_day",))}
                                         for t in ("nager", "shop-a")})
    monkeypatch.setattr(proxy, "_fetch", lambda path, params: (200, {"is_business_day": True}))
    c = TestClient(proxy.app)
    for run, rnd in (("early", 24499), ("late", 24500)):
        c.post("/admin/runs", json={"run": run, "seed": "s", "exam": f"e{rnd}", "round": rnd}, headers={"X-Admin-Token": admin})
    early = c.get("/v1/manifest", headers={"X-Assay-Run": "early"}).json()["facts"]["targets"]
    late = c.get("/v1/manifest", headers={"X-Assay-Run": "late"}).json()["facts"]["targets"]
    assert "shop-a" not in early and "shop-a" in late and "nager" in early
    q = "/v1/call/shop-a/business_day?country=JP&date=2026-09-22"
    assert c.get(q, headers={"X-Assay-Run": "early"}).status_code == 404
    assert c.get(q, headers={"X-Assay-Run": "late"}).status_code != 404
