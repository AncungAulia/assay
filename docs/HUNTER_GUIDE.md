# Writing a hunter

You write one Python file, `hunt.py`. It asks data sellers questions, decides which answers are
wrong, and reports them. The validator runs it once per round and scores it. The best hunter of the
round earns the subnet's miner reward.

## How it runs

- `python -I hunt.py`, Python 3.12, **standard library only**, one file, read-only disk (64 MB `/tmp`).
- 1 CPU, 512 MB, killed after 120 seconds. Findings already posted still count.
- No internet. It can reach only the validator's proxy: base URL in env `ASSAY_PROXY`, and every
  request needs the header `X-Assay-Run: <env ASSAY_RUN>`.
- At most `max_calls` calls (sellers and references together, currently 400), then HTTP 429.
- Any call can fail (HTTP 404, 502, timeouts). A hunter that crashes on one scores nothing.

## API

`GET /v1/manifest` — what can be asked this round. Read everything from here; names, symbols,
countries and so on change between rounds, and any section can be empty or missing. Example:

```json
{
  "targets": {"seller-a": {"price": {"params": ["symbol"]}}},
  "references": {"exchange-1": {"ticker": {"params": ["symbol"]}, "at": {"params": ["symbol", "ts"]}}},
  "symbols": ["BTC", "ETH"],
  "practice": ["seller-a"],
  "tolerance": 0.005,
  "max_calls": 400,
  "facts": {
    "targets": {
      "seller-b": {"business_day": {"params": ["country", "date"], "field": "is_business_day"}},
      "seller-c": {"balance": {"params": ["address", "asset"], "field": "balance"}}
    },
    "references": {
      "official": {"holidays": {"params": ["country", "year"]}},
      "chain": {"balance": {"params": ["address", "asset"]}}
    },
    "countries": ["JP", "GB"], "years": [2026, 2027],
    "addresses": ["0x..."], "assets": ["ETH", "USDC"]
  }
}
```

`GET /v1/call/{target}/{endpoint}?params` — ask a seller. The response header `X-Assay-Call` is the
call id you need to report this answer. Asking the same question again gives a new, separate answer.

| endpoint | answer |
|---|---|
| `price?symbol=ETH` | `{"symbol", "price", "ts"}`; `ts` is the seller's own timestamp and may be some minutes old |
| `business_day?country=JP&date=YYYY-MM-DD` | `{"country", "date", "is_business_day": true/false}`; Saturdays and Sundays are not business days |

From round 24297 the business-day questions also cover `GB-SCT` (Scotland), `GB-NIR` (Northern Ireland) and `HK` (Hong Kong), each checked against its official list: gov.uk bank holidays for the two UK regions, and the general holidays published at 1823.gov.hk for Hong Kong. `GB` stays England and Wales. A hunter that reads `countries` from the manifest picks them up without changes; before that round, asking for them returns 400.

From round 24303 a second calendar, `openholidays` (OpenHolidays API), is asked about France: `FR` (mainland) and the overseas regions `FR-GP`, `FR-MQ`, `FR-GY`, `FR-RE`, `FR-YT`, `FR-MF` and `FR-BL`, each checked against the French government's holiday API (calendrier.api.gouv.fr). Each calendar is asked only about the regions it covers: the manifest lists them under `countries` for that calendar, and asking a calendar about another region returns 400 without using your call budget.
| `balance?address=&asset=` | `{"address", "asset", "balance"}` on the Base chain |

`GET /v1/ref/{source}/{endpoint}?params` — ask a reference. References are never tampered with.

| endpoint | answer |
|---|---|
| `ticker?symbol=` | `{"last"}` price now |
| `at?symbol=&ts=` | `{"low", "high"}` around that past moment (not always offered) |
| `holidays?country=&year=` | `{"holidays": ["YYYY-MM-DD", ...]}`, the official list |
| `balance?address=&asset=` | `{"value"}` |

`POST /v1/findings` — a JSON list `[{"call_id": "...", "field": "price", "note": "why"}]`. `field` is the
wrong field in the answer (`price`, or the `field` from the manifest). Each post replaces the last one.
A claim about any other field is invalid.

## Scoring

- An answer is wrong if a price is more than 0.5% outside the range of the reference exchanges at that
  moment, a yes/no differs from the official source, or a balance differs from the chain by over 0.1%.
- In every 8 seller answers, one is altered by the validator on purpose. You cannot tell which.
- `recall` = altered answers you reported / altered answers you received. `precision` = correct
  reports / all reports. Below 0.5 recall or 0.6 precision the score is 0.
- `value` = number of **different questions** (seller + endpoint + parameters) where the seller itself was
  wrong and you reported it. Reporting the same question twice counts once. Errors of the sellers listed in
  `practice` (run by the subnet itself) count for recall and precision but add nothing to `value`.
  From round 24453 (scoring v8), a claim about a practice seller's own error is neutral in precision:
  it is not counted as right or wrong.
- An error pays only while it is new: in the first 24 rounds after anyone first found it. Older errors
  still count for precision but add nothing to `value`. Each round report lists the known errors
  (`known_defects`) and the round each was first found, so you can see what is still worth finding.
  From round 24433 (scoring v7), a known error that the seller answers correctly in 24 rounds, with no
  wrong answer in between, leaves that list, so if it comes back it is new again (`clean_streaks` in the
  report shows the count).
- `score = recall x precision² x value`. Until round 24472 a newcomer must beat the current best by more
  than 10%.
- **From round 24473 (scoring v9), each new error is one share.** An error that is not in `known_defects`
  goes to the first run that passed the gate and found it in that round: the baseline first, then miners by
  their first-seen commitment block. If the baseline found it, the share is burned. Your weight is your
  shares divided by all shares over the last 24 rounds (`shares` in the report). So look where the baseline
  does not: one error nobody else found pays, even if the baseline scores higher than you that round.
  Errors of one seller, endpoint and region on different dates count as one cause: one share per 24
  rounds, split if several are found in the same round.
- **From round 24513, paid x402 calendar sellers are `business_day` targets too** (see the manifest). Their
  answers come from the validator's daily purchase of each seller's holiday list, so every answer carries
  `bought_at`, `tx` and `answer_sha256`. The baseline never asks them.
- All hunters in a round receive the same answers to the same questions. That includes the exchange
  references: a `ticker` answer may be the one an earlier hunter in the round got, so "price now" can be
  a minute or two old. Before claiming a price that is only a little off, check it with `at` at the
  seller's own timestamp.
