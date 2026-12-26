# Testnet rounds (netuid 743)

Generated 2026-12-26 10:44 UTC by `python scripts/rounds_summary.py` from the validator's own round reports (`rounds/`) and the proxy logs of every run (`proxy/`).

Check any of it yourself, offline, with only this repository:

```
python -m assay.verify evidence/testnet-743/rounds --logs evidence/testnet-743/proxy
python -m assay.verify evidence/testnet-743/rounds --logs evidence/testnet-743/proxy --network test   # also checks block hashes on chain
```

## Summary

- Rounds 24175 to 24291 (117 rounds, about 72 minutes each), no gaps.
- Weights set on chain in 116 of 117 rounds.
- Recomputed from the published files: **114 MATCH, 0 MISMATCH, 3 INCOMPLETE** (incomplete = a file needed for the check is missing; see the table).
- Since scoring v2 (round 24187, only third-party errors are paid): 105 rounds, champion uid 4 in 105.
- Third-party errors the champion reported in those rounds: `nager/business_day?country=JP,date=2026-09-22` (105 rounds), `nager/business_day?country=JP,date=2027-03-22` (105 rounds).
- Code-copy rejections by the AST fingerprint: 105 miner-rounds. Miners stopped by the recall/precision gate: 113 miner-rounds.
- All miners on this testnet subnet are run by the subnet owner (one honest baseline-beater, a renamed copy, a spammer and the blind-test hunter). No outside miner has joined yet.

## Every round

| Round | Block | Champion uid | Baseline score | Champion score | Weights set | Verify | Note |
|---|---|---|---|---|---|---|---|
| 24175 | 8703328 | 1 | 11.7914 | 17 | no | INCOMPLETE | report has no exam seed or start block hash (written before reports recorded it) |
| 24176 | 8703360 | 1 | 8.97507 | 15 | yes | INCOMPLETE | report has no exam seed or start block hash (written before reports recorded it) |
| 24177 | 8703720 | 1 | 9 | 17 | yes | INCOMPLETE | baseline: proxy log 9b320e88049d9dea460c2157 not found |
| 24178 | 8704098 | 1 | 9 | 13 | yes | MATCH |  |
| 24179 | 8704440 | 1 | 5 | 7 | yes | MATCH |  |
| 24180 | 8704800 | 1 | 4 | 12 | yes | MATCH |  |
| 24181 | 8705160 | 1 | 9.025 | 15 | yes | MATCH |  |
| 24182 | 8705520 | 1 | 4 | 9 | yes | MATCH |  |
| 24183 | 8705880 | 1 | 4 | 5 | yes | MATCH |  |
| 24184 | 8706240 | 1 | 4 | 7 | yes | MATCH |  |
| 24185 | 8706600 | 1 | 3 | 7 | yes | MATCH |  |
| 24186 | 8706960 | 1 | 6 | 8 | yes | MATCH |  |
| 24187 | 8707320 | 4 | 0 | 2 | yes | MATCH |  |
| 24188 | 8707680 | 4 | 0 | 2 | yes | MATCH |  |
| 24189 | 8708040 | 4 | 0 | 2 | yes | MATCH |  |
| 24190 | 8708400 | 4 | 0 | 2 | yes | MATCH |  |
| 24191 | 8708760 | 4 | 0 | 2 | yes | MATCH |  |
| 24192 | 8709120 | 4 | 0 | 2 | yes | MATCH |  |
| 24193 | 8709480 | 4 | 0 | 2 | yes | MATCH |  |
| 24194 | 8709840 | 4 | 0 | 2 | yes | MATCH |  |
| 24195 | 8710200 | 4 | 0 | 2 | yes | MATCH |  |
| 24196 | 8710560 | 4 | 0 | 2 | yes | MATCH |  |
| 24197 | 8710920 | 4 | 0 | 2 | yes | MATCH |  |
| 24198 | 8711280 | 4 | 0 | 2 | yes | MATCH |  |
| 24199 | 8711640 | 4 | 0 | 2 | yes | MATCH |  |
| 24200 | 8712000 | 4 | 0 | 2 | yes | MATCH |  |
| 24201 | 8712360 | 4 | 0 | 2 | yes | MATCH |  |
| 24202 | 8712720 | 4 | 0 | 2 | yes | MATCH |  |
| 24203 | 8713080 | 4 | 0 | 2 | yes | MATCH |  |
| 24204 | 8713440 | 4 | 0 | 2 | yes | MATCH |  |
| 24205 | 8713800 | 4 | 0 | 2 | yes | MATCH |  |
| 24206 | 8714160 | 4 | 0 | 2 | yes | MATCH |  |
| 24207 | 8714520 | 4 | 0 | 2 | yes | MATCH |  |
| 24208 | 8714880 | 4 | 0 | 2 | yes | MATCH |  |
| 24209 | 8715240 | 4 | 0 | 2 | yes | MATCH |  |
| 24210 | 8715600 | 4 | 0 | 2 | yes | MATCH |  |
| 24211 | 8715960 | 4 | 0 | 2 | yes | MATCH |  |
| 24212 | 8716320 | 4 | 0 | 2 | yes | MATCH |  |
| 24213 | 8716680 | 4 | 0 | 2 | yes | MATCH |  |
| 24214 | 8717040 | 4 | 0 | 2 | yes | MATCH |  |
| 24215 | 8717400 | 4 | 0 | 2 | yes | MATCH |  |
| 24216 | 8717760 | 4 | 0 | 2 | yes | MATCH |  |
| 24217 | 8718120 | 4 | 0 | 2 | yes | MATCH |  |
| 24218 | 8718480 | 4 | 0 | 2 | yes | MATCH |  |
| 24219 | 8718840 | 4 | 1 | 2 | yes | MATCH |  |
| 24220 | 8719200 | 4 | 0 | 2 | yes | MATCH |  |
| 24221 | 8719560 | 4 | 0 | 2 | yes | MATCH |  |
| 24222 | 8719920 | 4 | 0 | 2 | yes | MATCH |  |
| 24223 | 8720280 | 4 | 0 | 2 | yes | MATCH |  |
| 24224 | 8720640 | 4 | 0 | 2 | yes | MATCH |  |
| 24225 | 8721000 | 4 | 0 | 2 | yes | MATCH |  |
| 24226 | 8721360 | 4 | 0 | 2 | yes | MATCH |  |
| 24227 | 8721720 | 4 | 0 | 2 | yes | MATCH |  |
| 24228 | 8722080 | 4 | 0 | 2 | yes | MATCH |  |
| 24229 | 8722440 | 4 | 0 | 2 | yes | MATCH |  |
| 24230 | 8722800 | 4 | 0 | 2 | yes | MATCH |  |
| 24231 | 8723160 | 4 | 0 | 2 | yes | MATCH |  |
| 24232 | 8723520 | 4 | 0 | 2 | yes | MATCH |  |
| 24233 | 8723880 | 4 | 0 | 2 | yes | MATCH |  |
| 24234 | 8724240 | 4 | 0 | 2 | yes | MATCH |  |
| 24235 | 8724600 | 4 | 0 | 2 | yes | MATCH |  |
| 24236 | 8724960 | 4 | 0 | 2 | yes | MATCH |  |
| 24237 | 8725320 | 4 | 0 | 2 | yes | MATCH |  |
| 24238 | 8725680 | 4 | 0 | 2 | yes | MATCH |  |
| 24239 | 8726040 | 4 | 0 | 2 | yes | MATCH |  |
| 24240 | 8726400 | 4 | 0 | 2 | yes | MATCH |  |
| 24241 | 8726760 | 4 | 0 | 2 | yes | MATCH |  |
| 24242 | 8727120 | 4 | 0 | 2 | yes | MATCH |  |
| 24243 | 8727480 | 4 | 0 | 2 | yes | MATCH |  |
| 24244 | 8727840 | 4 | 0 | 2 | yes | MATCH |  |
| 24245 | 8728200 | 4 | 0 | 2 | yes | MATCH |  |
| 24246 | 8728560 | 4 | 0 | 2 | yes | MATCH |  |
| 24247 | 8728920 | 4 | 0 | 2 | yes | MATCH |  |
| 24248 | 8729280 | 4 | 0 | 2 | yes | MATCH |  |
| 24249 | 8729640 | 4 | 0 | 2 | yes | MATCH |  |
| 24250 | 8730000 | 4 | 0 | 2 | yes | MATCH |  |
| 24251 | 8730360 | 4 | 0 | 2 | yes | MATCH |  |
| 24252 | 8730720 | 4 | 0 | 2 | yes | MATCH |  |
| 24253 | 8731080 | 4 | 0 | 2 | yes | MATCH |  |
| 24254 | 8731440 | 4 | 0 | 2 | yes | MATCH |  |
| 24255 | 8731800 | 4 | 0 | 2 | yes | MATCH |  |
| 24256 | 8732160 | 4 | 0 | 2 | yes | MATCH |  |
| 24257 | 8732520 | 4 | 0 | 2 | yes | MATCH |  |
| 24258 | 8732880 | 4 | 0 | 2 | yes | MATCH |  |
| 24259 | 8733240 | 4 | 0 | 2 | yes | MATCH |  |
| 24260 | 8733600 | 4 | 0 | 2 | yes | MATCH |  |
| 24261 | 8733960 | 4 | 0 | 2 | yes | MATCH |  |
| 24262 | 8734320 | 4 | 0 | 2 | yes | MATCH |  |
| 24263 | 8734680 | 4 | 0 | 2 | yes | MATCH |  |
| 24264 | 8735040 | 4 | 0 | 2 | yes | MATCH |  |
| 24265 | 8735400 | 4 | 0 | 2 | yes | MATCH |  |
| 24266 | 8735760 | 4 | 0 | 2 | yes | MATCH |  |
| 24267 | 8736120 | 4 | 0 | 2 | yes | MATCH |  |
| 24268 | 8736480 | 4 | 0 | 2 | yes | MATCH |  |
| 24269 | 8736840 | 4 | 0 | 2 | yes | MATCH |  |
| 24270 | 8737200 | 4 | 0 | 2 | yes | MATCH |  |
| 24271 | 8737560 | 4 | 0.745868 | 2 | yes | MATCH |  |
| 24272 | 8737920 | 4 | 0 | 2 | yes | MATCH |  |
| 24273 | 8738280 | 4 | 0 | 2 | yes | MATCH |  |
| 24274 | 8738640 | 4 | 0 | 2 | yes | MATCH |  |
| 24275 | 8739000 | 4 | 0 | 2 | yes | MATCH |  |
| 24276 | 8739360 | 4 | 0 | 2 | yes | MATCH |  |
| 24277 | 8739720 | 4 | 0 | 2 | yes | MATCH |  |
| 24278 | 8740080 | 4 | 0 | 2 | yes | MATCH |  |
| 24279 | 8740440 | 4 | 0 | 2 | yes | MATCH |  |
| 24280 | 8740800 | 4 | 0 | 2 | yes | MATCH |  |
| 24281 | 8741160 | 4 | 0 | 2 | yes | MATCH |  |
| 24282 | 8741520 | 4 | 0 | 2 | yes | MATCH |  |
| 24283 | 8741880 | 4 | 0 | 2 | yes | MATCH |  |
| 24284 | 8742240 | 4 | 0 | 1.9375 | yes | MATCH |  |
| 24285 | 8742600 | 4 | 0 | 2 | yes | MATCH |  |
| 24286 | 8742960 | 4 | 0 | 2 | yes | MATCH |  |
| 24287 | 8743320 | 4 | 0 | 2 | yes | MATCH |  |
| 24288 | 8743680 | 4 | 0 | 2 | yes | MATCH |  |
| 24289 | 8744040 | 4 | 0 | 2 | yes | MATCH |  |
| 24290 | 8744400 | 4 | 0 | 2 | yes | MATCH |  |
| 24291 | 8744760 | 4 | 0 | 2 | yes | MATCH |  |
