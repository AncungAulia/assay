import json

import pytest
from fastapi.testclient import TestClient

from assay import facts
from assay.facts import FactError, Facts
from assay.validator import proxy
from assay.validator.scorer import Verdict, judge_call, score_run

JP = ["2026/1/1", "2026/9/21", "2026/9/22", "2026/9/23"] + [f"2026/2/{d}" for d in range(1, 8)] + [f"2027/3/{d}" for d in range(1, 10)]
CSV = ("国民の祝日・休日月日,国民の祝日・休日名称\r\n" + "\r\n".join(f"{d},休日" for d in JP)).encode("shift_jis")


def http(url, data=None):
    if url == facts.CAO:
        return CSV
    if "nager" in url:
        return json.dumps([{"date": d, "global": True, "counties": None} for d in ("2026-09-21", "2026-09-23")]).encode()
    if data:
        return json.dumps({"result": hex(5 * 10**18 if data["method"] == "eth_getBalance" else 91_976_095)}).encode()
    raise AssertionError(url)


def test_holiday_wedged_between_two_holidays_is_not_a_working_day():
    f = Facts(http)
    assert f.truth_business_day("JP", "2026-09-22") is False
    assert f.ask_business_day("nager", "JP", "2026-09-22")["is_business_day"] is True  # the real bug of 21 Dec 2026
    assert f.truth_business_day("JP", "2026-09-24") is True and f.truth_business_day("JP", "2026-09-26") is False  # Saturday
    for bad in (("DE", "2026-09-22"), ("JP", "2031-01-01"), ("JP", "2026-9-22"), ("JP", "x")):
        with pytest.raises(FactError):
            f.truth_business_day(*bad)


def test_an_incomplete_official_list_is_not_truth():
    with pytest.raises(FactError):
        Facts(lambda url, data=None: "2026/1/1,元日".encode("shift_jis")).truth_business_day("JP", "2026-09-22")


def test_balances():
    f = Facts(http)
    assert f.truth_balance(facts.ADDRESSES[0], "ETH") == 5.0 and f.ask_balance("rpc-drpc", facts.ADDRESSES[0], "USDC")["balance"] == 91.976095
    with pytest.raises(FactError):
        f.truth_balance("0x0", "ETH")


def call(value, truth, fact="business_day"):
    fld = proxy.FACT_FIELD[fact]
    return {"call_id": "c", "kind": "target", "status": 200, "target": "t", "endpoint": fact, "params": {}, "body": {fld: value},
            "oracle": {"fact": fact, "truth": truth, "t": 1.0}}, fld


@pytest.mark.parametrize("value,truth,fact,want", [
    (True, [False], "business_day", Verdict.CONFIRMED), (False, [False], "business_day", Verdict.FALSE),
    (True, [], "business_day", Verdict.DISPUTED), (1, [False], "business_day", Verdict.INVALID),
    (0.0, [91.9, 91.9], "balance", Verdict.CONFIRMED), (91.95, [91.9, 92.0], "balance", Verdict.FALSE),
    (0.0, [91.9], "balance", Verdict.DISPUTED), (0.0, [0.0, 0.0], "balance", Verdict.FALSE),
])
def test_fact_verdicts(value, truth, fact, want):
    from assay.validator.scorer import Rules

    assert judge_call(*call(value, truth, fact), Rules())[0] is want


def test_facts_through_the_proxy(monkeypatch, tmp_path):
    f = Facts(http)

    def fetch(path, params):
        try:
            if path == "/truth/business_day":
                return 200, {"value": f.truth_business_day(params["country"], params["date"])}
            return 200, f.ask_business_day("nager", params["country"], params["date"])
        except FactError:
            return 502, {}
    monkeypatch.setattr(proxy, "ADMIN_TOKEN", "a")
    monkeypatch.setattr(proxy, "LOG_DIR", tmp_path)
    monkeypatch.setattr(proxy, "_fetch", fetch)
    monkeypatch.setattr(proxy, "FACTS", {"nager": {"business_day": ("/facts/nager/business_day", ("country", "date"), ("is_business_day",))}})
    c = TestClient(proxy.app)
    c.post("/admin/runs", json={"run": "f", "seed": "s"}, headers={"X-Admin-Token": "a"})
    h, found = {"X-Assay-Run": "f"}, []
    assert c.get("/v1/manifest", headers=h).json()["facts"]["targets"] == {"nager": {"business_day": {"params": ["country", "date"], "field": "is_business_day",
                                                                                       "countries": list(facts.CALENDAR_COUNTRIES["nager"])}}}
    for day in ["2026-09-21", "2026-09-22", "2026-09-23", "2026-09-24"] * 4:
        r = c.get(f"/v1/call/nager/business_day?country=JP&date={day}", headers=h)
        if r.json()["is_business_day"] != (day == "2026-09-24"):
            found.append({"call_id": r.headers["X-Assay-Call"], "field": "is_business_day"})
    c.post("/v1/findings", json=found, headers=h)
    s = score_run(c.get("/admin/runs/f", headers={"X-Admin-Token": "a"}).json())
    assert s.real_defects == ["nager/business_day?country=JP,date=2026-09-22"] and s.recall == 1.0 and s.false == 0 and s.score == 1.0


def test_planting_never_hides_a_real_wrong_yes_no(monkeypatch, tmp_path):
    monkeypatch.setattr(proxy, "ADMIN_TOKEN", "a")
    monkeypatch.setattr(proxy, "LOG_DIR", tmp_path)
    monkeypatch.setattr(proxy, "mutation_for", lambda seed, i: 1.1)  # every call is due for a planted error
    c, q = TestClient(proxy.app), {"country": "JP", "date": "2026-09-22"}
    fact = {"endpoint": "business_day", "params": q}
    c.post("/admin/replays", headers={"X-Admin-Token": "a"}, json={"exam": "z", "seed": "s", "symbols": [], "answers": {}, "references": {}, "facts": [
        {"target": t, **fact, "samples": [[{**q, "is_business_day": v}, {"fact": "business_day", "truth": [False], "t": 1}]]} for t, v in (("wrong", True), ("right", False))]})
    c.post("/admin/runs", json={"run": "z1", "exam": "z", "seed": "s"}, headers={"X-Admin-Token": "a"})
    get = lambda t: c.get(f"/v1/call/{t}/business_day?country=JP&date=2026-09-22", headers={"X-Assay-Run": "z1"}).json()["is_business_day"]
    assert get("wrong") is True and get("right") is True
    calls = c.get("/admin/runs/z1", headers={"X-Admin-Token": "a"}).json()["calls"]
    assert [x["mutant"] is not None for x in calls] == [False, True]


UK = {"england-and-wales": {"events": [{"date": f"2027-0{m}-0{d}"} for m in range(1, 9) for d in (5,)]},
      "scotland": {"events": [{"date": f"2027-0{m}-05"} for m in range(1, 10)]},
      "northern-ireland": {"events": [{"date": f"2027-0{m}-06"} for m in range(1, 9)] + [{"date": "2027-09-13"}]}}
for _div in UK.values():  # a full 2026 too, or the list is not truth (test_an_incomplete_official_list_is_not_truth)
    _div["events"] += [{"date": "2026" + e["date"][4:]} for e in _div["events"]]
HK = {"vcalendar": [{"vevent": [{"dtstart": [f"{y}{m:02d}07", {"value": "DATE"}]} for m in range(1, 10) for y in (2026, 2027)]}]}
NAGER_GB_2027 = [{"date": "2027-01-05", "global": False, "counties": ["GB-ENG", "GB-NIR", "GB-SCT", "GB-WLS"]},
                 {"date": "2027-09-11", "global": False, "counties": ["GB-NIR"]}]  # made up: a holiday not moved off a Saturday


def regions_http(url, data=None):
    if url == facts.GOV_UK:
        return json.dumps(UK).encode()
    if url == facts.HK_1823:
        return ("\ufeff" + json.dumps(HK)).encode("utf-8")
    if url.endswith("/2027/GB"):
        return json.dumps(NAGER_GB_2027).encode()
    if url.endswith("/2027/HK"):
        return json.dumps([{"date": "2027-01-07", "global": True, "counties": None}]).encode()
    raise AssertionError(url)


def test_new_regions_read_their_own_official_list():
    f = Facts(regions_http)
    assert f.truth_business_day("GB-NIR", "2027-09-13") is False
    assert f.ask_business_day("nager", "GB-NIR", "2027-09-13")["is_business_day"] is True
    assert f.ask_business_day("nager", "GB-SCT", "2027-01-05")["is_business_day"] is False  # a region holiday
    assert f.ask_business_day("nager", "GB", "2027-09-13")["is_business_day"] is True  # England keeps working
    assert f.truth_business_day("GB-SCT", "2027-01-05") is False and f.truth_business_day("HK", "2027-01-07") is False
    assert f.ask_business_day("nager", "HK", "2027-01-07")["is_business_day"] is False


def test_new_regions_are_offered_only_from_their_round(monkeypatch, tmp_path):
    first = facts.REGIONS_FROM_ROUND
    assert facts.countries_for(first - 1) == ("JP", "GB")
    assert facts.countries_for(first) == ("JP", "GB", "GB-SCT", "GB-NIR", "HK")
    assert facts.countries_for(facts.FROM_ROUND["FR"]) == facts.COUNTRIES == facts.countries_for(None)
    monkeypatch.setattr(proxy, "ADMIN_TOKEN", "a")
    monkeypatch.setattr(proxy, "LOG_DIR", tmp_path)
    monkeypatch.setattr(proxy, "_fetch", lambda path, params: (200, {"is_business_day": True}))
    monkeypatch.setattr(proxy, "FACTS", {"nager": {"business_day": ("/facts/nager/business_day", ("country", "date"), ("is_business_day",))}})
    c, a = TestClient(proxy.app), {"X-Admin-Token": "a"}
    for run, rnd in (("early", first - 1), ("late", first)):
        c.post("/admin/runs", json={"run": run, "seed": "s", "exam": run, "round": rnd}, headers=a)
    ask = lambda run: c.get("/v1/call/nager/business_day?country=GB-SCT&date=2027-01-05", headers={"X-Assay-Run": run}).status_code
    assert c.get("/v1/manifest", headers={"X-Assay-Run": "early"}).json()["facts"]["countries"] == ["JP", "GB"]
    assert ask("early") == 400 and ask("late") == 200


GOUV = {zone: {f"{y}-0{m}-0{m}": "jour" for y in (2026, 2027) for m in range(1, 9)} for zone, _ in facts.FR_ZONES.values()}
GOUV["saint-martin"]["2027-06-15"] = "abolition"  # made-up dates below: a region's own holiday on the wrong day
OH_2027 = [{"startDate": f"2027-0{m}-0{m}", "endDate": f"2027-0{m}-0{m}", "nationwide": True} for m in range(1, 9)] + [
    {"startDate": "2027-06-14", "endDate": "2027-06-14", "nationwide": False, "subdivisions": [{"code": "FR-GP"}, {"code": "FR-MF"}]}]


def fr_http(url, data=None):
    for zone, days in GOUV.items():
        if url == facts.GOUV_FR.format(zone=zone):
            return json.dumps(days).encode()
    if url == facts.OPENHOLIDAYS.format(y="2027"):
        return json.dumps(OH_2027).encode()
    raise AssertionError(url)


def test_openholidays_is_asked_only_about_the_regions_it_covers():
    f = Facts(fr_http)
    assert f.truth_business_day("FR-MF", "2027-06-15") is False and f.truth_business_day("FR", "2027-06-15") is True
    assert f.ask_business_day("openholidays", "FR-MF", "2027-06-15")["is_business_day"] is True  # wrong
    assert f.ask_business_day("openholidays", "FR-GP", "2027-06-14")["is_business_day"] is False
    assert f.ask_business_day("openholidays", "FR", "2027-06-14")["is_business_day"] is True  # not nationwide
    assert f.ask_business_day("openholidays", "FR", "2027-03-03")["is_business_day"] is False
    for target, country in (("nager", "FR-MF"), ("openholidays", "JP"), ("nope", "FR")):
        with pytest.raises(FactError):
            f.ask_business_day(target, country, "2027-06-15")


def test_the_manifest_lists_each_calendars_regions_and_refuses_others_for_free(monkeypatch, tmp_path):
    monkeypatch.setattr(proxy, "ADMIN_TOKEN", "a")
    monkeypatch.setattr(proxy, "LOG_DIR", tmp_path)
    monkeypatch.setattr(proxy, "_fetch", lambda path, params: (200, {"is_business_day": True}))
    spec = lambda t: {"business_day": (f"/facts/{t}/business_day", ("country", "date"), ("is_business_day",))}
    monkeypatch.setattr(proxy, "FACTS", {"nager": spec("nager"), "openholidays": spec("openholidays")})
    c = TestClient(proxy.app)
    c.post("/admin/runs", json={"run": "fr", "seed": "s", "exam": "fr", "round": facts.FROM_ROUND["FR"]}, headers={"X-Admin-Token": "a"})
    h = {"X-Assay-Run": "fr"}
    m = c.get("/v1/manifest", headers=h).json()["facts"]
    assert m["targets"]["openholidays"]["business_day"]["countries"] == list(facts.FR_ZONES)
    assert "FR" not in m["targets"]["nager"]["business_day"]["countries"] and "FR" in m["countries"]
    assert c.get("/v1/call/nager/business_day?country=FR&date=2027-06-15", headers=h).status_code == 400
    assert c.get("/v1/call/openholidays/business_day?country=FR-MF&date=2027-06-15", headers=h).status_code == 200
    assert len(c.get("/admin/runs/fr", headers={"X-Admin-Token": "a"}).json()["calls"]) == 1  # the refusal cost nothing
