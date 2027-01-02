"""Score one hunter run from the proxy log, then turn a round of scores into weights.

Per finding (tier-3 live price rule):

    band = [min(reference quotes) * (1 - margin), max(reference quotes) * (1 + margin)]
    value outside band            -> CONFIRMED  (the seller really served a wrong number)
    value inside band             -> FALSE      (the hunter claimed an error that is not there)
    references spread > max_spread -> DISPUTED  (ground truth too unsure; ignored)
    seller stamped its answer as older than max_skew_s -> same band rule, but against each
                                    exchange's price range around that moment ("as of")
    no as-of data, ts in the future or too old, slow snapshot -> DISPUTED
    unknown call / not a target    -> INVALID   (counts like FALSE)

The reference quotes come from the validator's own snapshot taken when the call
happened, never from anything the hunter fetched.

Run score:

    recall    = planted mutants caught / planted mutants
    precision = confirmed / (confirmed + false + invalid)
    gate      = recall >= min_recall and precision >= min_precision
                (hunter must see planted errors and must not spray claims)
    trust     = recall * precision ** 2         (false claims hurt a lot)
    value     = unique real defects found       (confirmed, not planted; a persistent bug counts once;
                defects of our own practice sellers count for nothing)
    score     = gate * trust * value

Round weights up to scoring v8: winner-take-all with a standing champion (see ``round_weights``):
a miner must beat the naive baseline and every earlier-committed miner by
``margin``; otherwise the earlier one keeps the crown, and if nobody beats the
baseline all weight goes to UID 0 (burned).

From scoring v9: one share per new seller error, to the first gated run that found it (the baseline's
shares burn), and weight = shares / all shares over the last 24 rounds (see ``round_shares``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Verdict(str, Enum):
    CONFIRMED = "confirmed"
    FALSE = "false"
    DISPUTED = "disputed"
    INVALID = "invalid"


@dataclass(frozen=True)
class Rules:
    margin: float = 0.005  # tolerance outside the reference band
    max_spread: float = 0.01  # references disagreeing more than this -> disputed
    fact_margin: float = 0.001  # rounding allowed in an on-chain balance
    min_recall: float = 0.5
    min_precision: float = 0.6
    min_refs: int = 2
    max_skew_s: float = 30.0  # seller timestamp vs reference snapshot; older -> judged as of its own timestamp
    max_asof_age_s: float = 3600.0  # older than this -> disputed
    # scoring v3: in precision, a seller error confirmed on several calls counts once (as in value),
    # so repeating one known error cannot buy a pass for false claims. Rounds before v3 used False.
    distinct_precision: bool = True
    # scoring v4: a seller error adds to value only in the first `fresh_rounds` rounds after anyone
    # first found it, so the reward is for discovery, not for repeating a known error. 0 = forever (before v4).
    fresh_rounds: int = 0
    # scoring v5 (found by Loophole): a claim must name the field the question is about, and the
    # defect key ignores how a symbol is spelled (ETH, Eth, eth are one seller error). Before v5: False.
    strict_fields: bool = True
    canonical_keys: bool = True
    # scoring v6 (found by Loophole): an empty field is filled in before the duplicate check, so one claim
    # cannot count twice, and recall counts planted calls caught, not claims, so it never exceeds 1. Before v6: False.
    one_claim_per_answer: bool = True
    # scoring v7 (suggested by an outside miner): a known error that the seller then answers correctly in
    # `reopen_after` rounds, with no wrong answer in between, leaves the ledger, so if it comes back it is a
    # new discovery. Prices are wrong for a minute and then right again; a lasting calendar error never
    # reopens, because it is never answered correctly. 0 = never (before v7).
    reopen_after: int = 0
    # scoring v8 (found in review): errors of the practice sellers (run by the subnet itself) no longer count
    # as correct claims in precision. They are easy, known and free, so up to ~26 of them could cover for
    # gambled claims about real sellers. A practice claim is now neutral: neither right nor wrong. Before v8: False.
    practice_out_of_precision: bool = True


@dataclass
class FindingResult:
    call_id: str
    verdict: Verdict
    planted: bool = False
    defect_key: str | None = None
    detail: str = ""


@dataclass
class RunScore:
    planted: int
    caught: int
    confirmed: int
    false: int
    disputed: int
    invalid: int
    real_defects: list[str]
    recall: float
    precision: float
    gate: bool
    trust: float
    value: float
    score: float
    findings: list[FindingResult] = field(default_factory=list)
    practice_defects: list[str] = field(default_factory=list)  # found, but not paid
    confirmed_distinct: int = 0  # planted errors caught + distinct seller errors confirmed
    paid_defects: list[str] = field(default_factory=list)  # real defects that still add to value
    clean_keys: list[str] = field(default_factory=list)  # v7: questions answered correctly in this run
    wrong_keys: list[str] = field(default_factory=list)  # v7: questions answered wrongly (claimed or not)


ANSWER_FIELD = {"price": "price", "business_day": "is_business_day", "balance": "balance"}


def judge_call(call: dict, fld: str, rules: Rules) -> tuple[Verdict, str]:
    """Is this logged target response wrong in field `fld`?"""
    if call.get("kind") != "target" or call.get("status") != 200:
        return Verdict.INVALID, "not a successful target call"
    if rules.strict_fields and fld != ANSWER_FIELD.get(call.get("endpoint")):
        return Verdict.INVALID, f"field {fld!r} is not the answer to this question"
    value = (call.get("body") or {}).get(fld)
    if not isinstance(value, (int, float)):
        return Verdict.INVALID, f"no numeric field {fld!r}"
    oracle = call.get("oracle") or {}
    if "fact" in oracle:
        return _judge_fact(value, oracle, rules)
    ot, ot0 = oracle.get("t"), oracle.get("t0", oracle.get("t"))
    if isinstance(ot, (int, float)) and isinstance(ot0, (int, float)) and ot - ot0 > rules.max_skew_s:
        return Verdict.DISPUTED, f"reference snapshot took {ot - ot0:.0f}s"
    ts = _seller_time(call.get("body") or {})
    when = ""
    if ts is not None and isinstance(ot, (int, float)) and abs(ts - ot) > rules.max_skew_s:
        asof = oracle.get("asof") or {}
        ranges = list((asof.get("ranges") or {}).values())
        if not 0 < ot - ts <= rules.max_asof_age_s or asof.get("ts") != int(ts) or len(ranges) < rules.min_refs:
            return Verdict.DISPUTED, f"seller timestamp is {ts - ot:+.0f}s from the reference snapshot"
        lo, hi, when = min(r[0] for r in ranges), max(r[1] for r in ranges), f" as of {ot - ts:.0f}s earlier"
    else:
        quotes = list((oracle.get("quotes") or {}).values())
        if len(quotes) < rules.min_refs:
            return Verdict.DISPUTED, "not enough reference quotes"
        lo, hi = min(quotes), max(quotes)
    if (hi - lo) / lo > rules.max_spread:
        return Verdict.DISPUTED, f"references disagree by {(hi - lo) / lo:.2%}"
    if value < lo * (1 - rules.margin) or value > hi * (1 + rules.margin):
        mid = (lo + hi) / 2
        return Verdict.CONFIRMED, f"{value} vs band [{lo:.6g}, {hi:.6g}] ({(value - mid) / mid:+.2%}){when}"
    return Verdict.FALSE, f"{value} inside band [{lo:.6g}, {hi:.6g}]{when}"


def _judge_fact(value: float | bool, oracle: dict, rules: Rules) -> tuple[Verdict, str]:
    """A question with one exact answer (assay/facts.py). `truth` holds one or more readings of it."""
    truth = oracle.get("truth") or []
    if not truth or (oracle["fact"] == "balance" and len(truth) < 2):
        return Verdict.DISPUTED, "the true answer could not be read"
    if isinstance(truth[0], bool):
        if not isinstance(value, bool):
            return Verdict.INVALID, "not a yes/no answer"
        return (Verdict.FALSE if value == truth[0] else Verdict.CONFIRMED), f"answered {value}, official source says {truth[0]}"
    lo, hi = min(truth) * (1 - rules.fact_margin), max(truth) * (1 + rules.fact_margin)
    if lo <= value <= hi:
        return Verdict.FALSE, f"{value} matches the chain ({truth[-1]})"
    return Verdict.CONFIRMED, f"answered {value}, chain says {truth[-1]}"


def _seller_time(body: dict) -> float | None:
    """The seller's own timestamp for its answer (unix seconds or ms), if it gives one."""
    for k in ("ts", "timestamp", "time"):
        v = body.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
            return v / 1000 if v > 1e12 else float(v)
    return None


def _defect_key(call: dict, canonical: bool = False) -> str:
    items = (call.get("params") or {}).items()
    if canonical:  # one seller error, however the hunter spelled the symbol
        items = [(k, str(v).strip().upper() if k == "symbol" else v) for k, v in items]
    params = ",".join(f"{k}={v}" for k, v in sorted(items))
    return f"{call.get('target')}/{call.get('endpoint')}?{params}"


def score_run(log: dict, rules: Rules = Rules(), known: dict[str, int] | None = None,
              rnd: int | None = None) -> RunScore:
    """Score one hunter run. `known` maps a real defect to the round it was first found (scoring v4)."""
    calls = {c["call_id"]: c for c in log.get("calls", [])}
    mutated = {cid for cid, c in calls.items() if c.get("mutant")}
    # A mutant counts toward recall only if a correct claim about it could be confirmed. One that lands
    # on an answer we cannot judge (stale seller timestamp, references disagree) or that a seller's own
    # error happens to cancel out cannot be caught by anyone, so it must not lower anyone's recall.
    planted_ids = {cid for cid in mutated
                   if judge_call(calls[cid], calls[cid]["mutant"].get("field") or "price", rules)[0] is Verdict.CONFIRMED}
    results: list[FindingResult] = []
    seen: set[tuple[str, str]] = set()
    for f in log.get("findings", []):
        cid, fld = f.get("call_id", ""), f.get("field") or "price"
        call = calls.get(cid)
        if rules.strict_fields and rules.one_claim_per_answer and not f.get("field") and call is not None:
            fld = ANSWER_FIELD.get(call.get("endpoint"), "price")  # no field named: the question's answer
        if (cid, fld) in seen:  # the same claim twice counts once
            continue
        seen.add((cid, fld))
        if rules.strict_fields and not rules.one_claim_per_answer and not f.get("field") and call is not None:
            fld = ANSWER_FIELD.get(call.get("endpoint"), "price")  # scoring v5 filled it in after the check
        if call is None:
            results.append(FindingResult(cid, Verdict.INVALID, detail="unknown call_id"))
            continue
        verdict, detail = judge_call(call, fld, rules)
        planted = cid in mutated
        results.append(FindingResult(cid, verdict, planted, None if planted else _defect_key(call, rules.canonical_keys), detail))

    caught_ids = [r.call_id for r in results if r.planted and r.verdict is Verdict.CONFIRMED]
    caught = len(set(caught_ids)) if rules.one_claim_per_answer else len(caught_ids)
    confirmed = sum(1 for r in results if r.verdict is Verdict.CONFIRMED)
    false = sum(1 for r in results if r.verdict is Verdict.FALSE)
    disputed = sum(1 for r in results if r.verdict is Verdict.DISPUTED)
    invalid = sum(1 for r in results if r.verdict is Verdict.INVALID)
    found = {r.defect_key: bool(calls[r.call_id].get("practice"))
             for r in results if r.verdict is Verdict.CONFIRMED and not r.planted and r.defect_key}
    real, practice = sorted(k for k, p in found.items() if not p), sorted(k for k, p in found.items() if p)

    planted = len(planted_ids)
    recall = caught / planted if planted else 0.0
    distinct = caught + len(found)
    if rules.distinct_precision:
        counted = caught + (len(real) if rules.practice_out_of_precision else len(found))
    else:
        counted = confirmed
    judged = counted + false + invalid
    precision = counted / judged if judged else 0.0
    gate = planted > 0 and recall >= rules.min_recall and precision >= rules.min_precision
    trust = recall * precision**2
    if rules.fresh_rounds and known is not None and rnd is not None:
        paid = [k for k in real if rnd - known.get(k, rnd) < rules.fresh_rounds]
    else:
        paid = list(real)
    value = float(len(paid))
    score = trust * value if gate else 0.0
    clean, wrong = _answer_keys(calls, rules) if rules.reopen_after else ([], [])
    return RunScore(planted, caught, confirmed, false, disputed, invalid, real,
                    recall, precision, gate, trust, value, score, results, practice, distinct, paid, clean, wrong)


def _answer_keys(calls: dict[str, dict], rules: Rules) -> tuple[list[str], list[str]]:
    """Scoring v7: judge every real answer in a run, claimed or not (planted and practice calls excluded).
    A question is clean only if every judgeable answer to it was right; disputed answers count for neither."""
    right: set[str] = set()
    wrong: set[str] = set()
    for c in calls.values():
        if c.get("kind") != "target" or c.get("mutant") or c.get("practice"):
            continue
        verdict, _ = judge_call(c, ANSWER_FIELD.get(c.get("endpoint"), "price"), rules)
        if verdict is Verdict.FALSE:
            right.add(_defect_key(c, rules.canonical_keys))
        elif verdict is Verdict.CONFIRMED:
            wrong.add(_defect_key(c, rules.canonical_keys))
    return sorted(right - wrong), sorted(wrong)


def round_weights(scores: dict[int, float], baseline: float, first_seen: dict[int, int] | None = None,
                  margin: float = 0.10, burn_uid: int = 0) -> dict[int, float]:
    """Winner-take-all with a standing champion.

    Miners are taken in order of their first-seen commitment block. The naive
    baseline is the first champion. A later miner takes the crown only by
    beating the current champion by more than ``margin``; matching it, or
    edging it out by luck, is not enough. This makes tweaked copies of an
    earlier hunter worthless even when run-to-run noise favours them. If the
    baseline is never dethroned, all weight goes to ``burn_uid``.
    """
    first_seen = first_seen or {}
    champion, best = burn_uid, baseline
    for uid in sorted((u for u in scores if u != burn_uid), key=lambda u: (first_seen.get(u, 2**62), u)):
        s = scores[uid]
        if s > 0 and s > best * (1 + margin):
            champion, best = uid, s
    return {champion: 1.0}


FRESH_ROUNDS = 24  # scoring v4: about 29 hours of 72-minute rounds
REOPEN_ROUNDS = 24  # scoring v7: answered correctly in this many rounds -> the error may be found again


def rules_for(scoring: int) -> Rules:
    """The rules a round report was scored with (its "scoring" field; reports before v3 have none)."""
    return Rules(distinct_precision=scoring >= 3, fresh_rounds=FRESH_ROUNDS if scoring >= 4 else 0,
                 strict_fields=scoring >= 5, canonical_keys=scoring >= 5, one_claim_per_answer=scoring >= 6,
                 reopen_after=REOPEN_ROUNDS if scoring >= 7 else 0, practice_out_of_precision=scoring >= 8)


def round_defects(report: dict) -> set[str]:
    """Every real seller error confirmed in a round, by the baseline or any evaluated miner."""
    runs = [report.get("baseline") or {}] + [m for m in (report.get("miners") or {}).values()
                                              if m.get("status") == "evaluated"]
    return {k for r in runs for k in ((r.get("score") or {}).get("real_defects") or [])}


def _evaluated_runs(report: dict) -> list[dict]:
    return [report.get("baseline") or {}] + [m for m in (report.get("miners") or {}).values()
                                            if m.get("status") == "evaluated"]


def round_clean(report: dict) -> set[str]:
    """Scoring v7: questions answered correctly in a round and never wrongly, in any evaluated run."""
    runs = [(r.get("score") or {}) for r in _evaluated_runs(report)]
    right = {k for r in runs for k in (r.get("clean_keys") or [])}
    wrong = {k for r in runs for k in (r.get("wrong_keys") or [])}
    return right - wrong - round_defects(report)


def ledger_after(report: dict | None) -> tuple[dict[str, int], dict[str, int]]:
    """The known-defect ledger and, from v7, the clean streaks for the round after `report`.

    A known error is answered correctly in a round -> its streak grows by one. Answered wrongly ->
    the streak goes back to zero. Not asked about at all -> the streak stays as it was. At
    REOPEN_ROUNDS the error leaves the ledger, so finding it again counts as a new discovery."""
    if not report or report.get("scoring", 2) < 4:
        return {}, {}
    known = dict(report.get("known_defects") or {})
    v7 = report.get("scoring", 2) >= 7
    streaks = dict(report.get("clean_streaks") or {}) if v7 else {}
    wrong = round_defects(report)
    if v7:
        wrong |= {k for r in _evaluated_runs(report) for k in ((r.get("score") or {}).get("wrong_keys") or [])}
    for k in sorted(round_defects(report)):
        known.setdefault(k, int(report["round"]))
    if v7:
        for k in wrong:
            streaks.pop(k, None)
        for k in round_clean(report) - wrong:
            if k in known:
                streaks[k] = streaks.get(k, 0) + 1
        streaks = {k: n for k, n in streaks.items() if k in known}
        for k in [k for k, n in streaks.items() if n >= REOPEN_ROUNDS]:
            del streaks[k], known[k]
    return known, dict(sorted(streaks.items()))


def known_after(report: dict | None) -> dict[str, int]:
    """The known-defect ledger for the round after `report`. It starts empty at the first v4 round."""
    return ledger_after(report)[0]


# --- scoring v9: one share per new seller error ---------------------------------
# Winner-take-all over the baseline burned almost every round: the free baseline also finds the price
# errors, and a miner had to beat it by 10%. v9 pays each discovery instead, as bounty subnets do:
#
#   a seller error that is not in the ledger is a new discovery, worth one share
#   the share goes to the first gated run that found it in that round: the baseline first (the free scan),
#       then miners by their first-seen commitment block, so a later copy of the same finding gets nothing
#   a share taken by the baseline is burned; the owner's own uids are left out, as in v8, so the subnet's
#       reference hunters never block an outside miner
#   weight = a miner's shares / all shares, paid and burned, over the last SHARE_WINDOW rounds
#   one cause, one share: errors of one seller, endpoint and region (the same question on other dates)
#       form a group worth one share per window. Several found in one round split it; a group that already
#       earned in the window earns nothing more, so handing in one date per round gains nothing
#
# Splitting one hunter over many hotkeys gains nothing (one share per error), and repeating a known error
# earns nothing (it is already in the ledger). The quality gate still decides who may hold a share.

SHARE_WINDOW = 24  # rounds a share keeps earning, the same as the fresh window of v4


@dataclass(frozen=True)
class Share:
    key: str
    round: int
    holder: int | None  # uid, or None when burned (found first by the baseline)
    worth: float = 1.0


def share_group(key: str) -> str:
    """The cause an error is counted under: its seller, endpoint and parameters without the date."""
    head, _, query = key.partition("?")
    params = [p for p in query.split(",") if p and not p.startswith(("date=", "ts="))]
    return head + ("?" + ",".join(params) if params else "")


def round_shares(report: dict, known: dict[str, int] | set[str], owner_uids: set[int] = frozenset(),
                 earning_groups: set[str] = frozenset()) -> list[Share]:
    """The shares created in one round: each real seller error not in `known` (the ledger at the round's
    start) goes to the first gated run that confirmed it. Errors of one group split one share, and a group
    in `earning_groups` (it holds a share still earning) creates none."""
    rnd = int(report["round"])
    order: list[tuple[int | None, dict]] = [(None, (report.get("baseline") or {}).get("score") or {})]
    miners = [(int(u), m) for u, m in (report.get("miners") or {}).items() if m.get("status") == "evaluated"]
    for uid, m in sorted(miners, key=lambda x: (x[1].get("first_seen") or 2**62, x[0])):
        if uid not in owner_uids:  # scored, never weighted, and never in the way (as in v8)
            order.append((uid, m.get("score") or {}))
    taken: dict[str, int | None] = {}
    for holder, score in order:
        if not score.get("gate"):
            continue
        for key in score.get("real_defects") or []:
            if key not in known and key not in taken:
                taken[key] = holder
    groups: dict[str, list[str]] = {}
    for key in taken:
        if share_group(key) not in earning_groups:
            groups.setdefault(share_group(key), []).append(key)
    return sorted((Share(k, rnd, taken[k], 1.0 / len(keys)) for keys in groups.values() for k in keys), key=lambda s: s.key)


def share_weights(shares: list[Share], rnd: int, window: int = SHARE_WINDOW, burn_uid: int = 0) -> dict[int, float]:
    """Weights for round `rnd` from the shares of the last `window` rounds (this one included)."""
    live = [s for s in shares if rnd - window < s.round <= rnd]
    total = sum(s.worth for s in live)
    if total <= 0:
        return {burn_uid: 1.0}
    w: dict[int, float] = {}
    for s in live:
        uid = burn_uid if s.holder is None else s.holder
        w[uid] = w.get(uid, 0.0) + s.worth / total
    return dict(sorted(w.items()))


def shares_after(report: dict | None, rnd: int, window: int = SHARE_WINDOW) -> list[Share]:
    """The shares still earning in round `rnd`, carried from the previous report. Shares start at the
    first v9 round: reports before it have none."""
    if not report or report.get("scoring", 2) < 9:
        return []
    return [Share(s["key"], int(s["round"]), s.get("holder"), float(s.get("worth", 1.0)))
            for s in report.get("shares") or [] if rnd - window < int(s["round"]) <= rnd]


def share_records(shares: list[Share]) -> list[dict]:
    return [{"key": s.key, "round": s.round, "holder": s.holder, "worth": s.worth} for s in shares]
