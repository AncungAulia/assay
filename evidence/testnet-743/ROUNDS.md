# Testnet rounds (netuid 743)

Generated 2027-01-02 07:48 UTC by `python scripts/rounds_summary.py` from the validator's own round reports (`rounds/`) and the proxy logs of every run (`proxy/`).

Check any of it yourself, offline, with only this repository:

```
python -m assay.verify evidence/testnet-743/rounds --logs evidence/testnet-743/proxy
python -m assay.verify evidence/testnet-743/rounds --logs evidence/testnet-743/proxy --network test   # also checks block hashes on chain
```

## Summary

- Rounds 24175 to 24428 (254 rounds, about 72 minutes each), no gaps.
- Weights set on chain in 253 of 254 rounds.
- Recomputed from the published files: **251 MATCH, 0 MISMATCH, 3 INCOMPLETE** (incomplete = a file needed for the check is missing; see the table).
- Since scoring v2 (round 24187, only third-party errors are paid): 242 rounds, champion uid 4 in 114, burned (no miner earned a score) in 93, uid 6 in 24, uid 5 in 11.
- Third-party errors the champion reported in those rounds: `nager/business_day?country=JP,date=2027-03-22` (149 rounds), `nager/business_day?country=JP,date=2026-09-22` (148 rounds), `nager/business_day?country=GB-SCT,date=2027-01-04` (26 rounds), `openholidays/business_day?country=FR-MF,date=2026-05-27` (24 rounds), `openholidays/business_day?country=FR-MF,date=2026-05-28` (24 rounds), `openholidays/business_day?country=FR-MF,date=2027-05-27` (24 rounds), `openholidays/business_day?country=FR-MF,date=2027-05-28` (24 rounds).
- Code-copy rejections by the AST fingerprint: 242 miner-rounds. Miners stopped by the recall/precision gate: 262 miner-rounds.
- Miners: uid 1 to 4 are run by the subnet owner (an honest hunter, a renamed copy, a spammer and the blind-test hunter). uid 5, 6 and 7 are outside miners, each with its own open-source hunter written from the public guide (from rounds 24287, 24353 and 24411). From scoring v8 (round 24453) the owner's uids are scored but never weighted.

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
| 24292 | 8745121 | 4 | 0 | 2 | yes | MATCH |  |
| 24293 | 8745480 | 4 | 0 | 2 | yes | MATCH |  |
| 24294 | 8745840 | 4 | 0 | 2 | yes | MATCH |  |
| 24295 | 8746200 | 4 | 0 | 2 | yes | MATCH |  |
| 24296 | 8746560 | 4 | 0 | 2 | yes | MATCH |  |
| 24297 | 8746920 | 4 | 0 | 3 | yes | MATCH |  |
| 24298 | 8747280 | 4 | 0 | 2 | yes | MATCH |  |
| 24299 | 8747640 | 4 | 0 | 2 | yes | MATCH |  |
| 24300 | 8748000 | 4 | 0 | 2 | yes | MATCH |  |
| 24301 | 8748360 | 5 | 0 | 1.91304 | yes | MATCH |  |
| 24302 | 8748720 | 5 | 0 | 1.91304 | yes | MATCH |  |
| 24303 | 8749080 | 5 | 0 | 2 | yes | MATCH |  |
| 24304 | 8749440 | 5 | 0 | 2 | yes | MATCH |  |
| 24305 | 8749800 | 5 | 0 | 1.90909 | yes | MATCH |  |
| 24306 | 8750160 | 5 | 0 | 2 | yes | MATCH |  |
| 24307 | 8750520 | 5 | 0 | 2 | yes | MATCH |  |
| 24308 | 8750880 | 5 | 0 | 2 | yes | MATCH |  |
| 24309 | 8751240 | 5 | 0 | 1.90909 | yes | MATCH |  |
| 24310 | 8751600 | 5 | 0 | 2 | yes | MATCH |  |
| 24311 | 8751960 | 5 | 0 | 2 | yes | MATCH |  |
| 24312 | 8752320 | 0 | 0 | burned | yes | MATCH |  |
| 24313 | 8752680 | 0 | 0 | burned | yes | MATCH |  |
| 24314 | 8753040 | 0 | 0 | burned | yes | MATCH |  |
| 24315 | 8753400 | 0 | 0 | burned | yes | MATCH |  |
| 24316 | 8753760 | 0 | 0 | burned | yes | MATCH |  |
| 24317 | 8754120 | 0 | 0 | burned | yes | MATCH |  |
| 24318 | 8754480 | 0 | 0 | burned | yes | MATCH |  |
| 24319 | 8754840 | 0 | 0 | burned | yes | MATCH |  |
| 24320 | 8755200 | 0 | 0.548697 | burned | yes | MATCH |  |
| 24321 | 8755560 | 0 | 0 | burned | yes | MATCH |  |
| 24322 | 8755920 | 0 | 0 | burned | yes | MATCH |  |
| 24323 | 8756280 | 0 | 0 | burned | yes | MATCH |  |
| 24324 | 8756640 | 0 | 0 | burned | yes | MATCH |  |
| 24325 | 8757000 | 0 | 0 | burned | yes | MATCH |  |
| 24326 | 8757360 | 0 | 0 | burned | yes | MATCH |  |
| 24327 | 8757720 | 0 | 0 | burned | yes | MATCH |  |
| 24328 | 8758080 | 0 | 0 | burned | yes | MATCH |  |
| 24329 | 8758440 | 0 | 0 | burned | yes | MATCH |  |
| 24330 | 8758800 | 0 | 0 | burned | yes | MATCH |  |
| 24331 | 8759160 | 0 | 0 | burned | yes | MATCH |  |
| 24332 | 8759520 | 0 | 0 | burned | yes | MATCH |  |
| 24333 | 8759880 | 0 | 0 | burned | yes | MATCH |  |
| 24334 | 8760241 | 0 | 0 | burned | yes | MATCH |  |
| 24335 | 8760600 | 0 | 0 | burned | yes | MATCH |  |
| 24336 | 8760960 | 0 | 0 | burned | yes | MATCH |  |
| 24337 | 8761320 | 0 | 0 | burned | yes | MATCH |  |
| 24338 | 8761680 | 0 | 0 | burned | yes | MATCH |  |
| 24339 | 8762040 | 0 | 0 | burned | yes | MATCH |  |
| 24340 | 8762400 | 0 | 0 | burned | yes | MATCH |  |
| 24341 | 8762760 | 0 | 0 | burned | yes | MATCH |  |
| 24342 | 8763120 | 0 | 0 | burned | yes | MATCH |  |
| 24343 | 8763480 | 0 | 0 | burned | yes | MATCH |  |
| 24344 | 8763840 | 0 | 0 | burned | yes | MATCH |  |
| 24345 | 8764200 | 0 | 0 | burned | yes | MATCH |  |
| 24346 | 8764560 | 0 | 0 | burned | yes | MATCH |  |
| 24347 | 8764920 | 0 | 0 | burned | yes | MATCH |  |
| 24348 | 8765280 | 0 | 0 | burned | yes | MATCH |  |
| 24349 | 8765640 | 0 | 0 | burned | yes | MATCH |  |
| 24350 | 8766000 | 0 | 0 | burned | yes | MATCH |  |
| 24351 | 8766360 | 0 | 0 | burned | yes | MATCH |  |
| 24352 | 8766720 | 0 | 0 | burned | yes | MATCH |  |
| 24353 | 8767080 | 6 | 0 | 4 | yes | MATCH |  |
| 24354 | 8767440 | 6 | 0 | 4 | yes | MATCH |  |
| 24355 | 8767800 | 6 | 0 | 3.89189 | yes | MATCH |  |
| 24356 | 8768160 | 6 | 0 | 3.88889 | yes | MATCH |  |
| 24357 | 8768520 | 6 | 0 | 3.89189 | yes | MATCH |  |
| 24358 | 8768880 | 6 | 0 | 4 | yes | MATCH |  |
| 24359 | 8769240 | 6 | 0 | 4 | yes | MATCH |  |
| 24360 | 8769600 | 6 | 0 | 3.89474 | yes | MATCH |  |
| 24361 | 8769960 | 6 | 0 | 4 | yes | MATCH |  |
| 24362 | 8770320 | 6 | 0 | 4 | yes | MATCH |  |
| 24363 | 8770680 | 6 | 0 | 4 | yes | MATCH |  |
| 24364 | 8771040 | 6 | 0 | 3.88235 | yes | MATCH |  |
| 24365 | 8771400 | 6 | 0 | 4 | yes | MATCH |  |
| 24366 | 8771760 | 6 | 0 | 4 | yes | MATCH |  |
| 24367 | 8772120 | 6 | 0 | 4 | yes | MATCH |  |
| 24368 | 8772480 | 6 | 0 | 4 | yes | MATCH |  |
| 24369 | 8772840 | 6 | 0 | 4 | yes | MATCH |  |
| 24370 | 8773200 | 6 | 0 | 4 | yes | MATCH |  |
| 24371 | 8773560 | 6 | 0 | 4 | yes | MATCH |  |
| 24372 | 8773920 | 6 | 0 | 4 | yes | MATCH |  |
| 24373 | 8774280 | 6 | 0 | 3.89189 | yes | MATCH |  |
| 24374 | 8774640 | 6 | 0 | 4 | yes | MATCH |  |
| 24375 | 8775000 | 6 | 0 | 3.89189 | yes | MATCH |  |
| 24376 | 8775360 | 6 | 0 | 4 | yes | MATCH |  |
| 24377 | 8775720 | 0 | 0 | burned | yes | MATCH |  |
| 24378 | 8776080 | 0 | 0.897507 | burned | yes | MATCH |  |
| 24379 | 8776440 | 0 | 0 | burned | yes | MATCH |  |
| 24380 | 8776800 | 0 | 0 | burned | yes | MATCH |  |
| 24381 | 8777160 | 0 | 0 | burned | yes | MATCH |  |
| 24382 | 8777520 | 0 | 0 | burned | yes | MATCH |  |
| 24383 | 8777880 | 0 | 1.88082 | burned | yes | MATCH |  |
| 24384 | 8778240 | 0 | 0 | burned | yes | MATCH |  |
| 24385 | 8778600 | 0 | 0 | burned | yes | MATCH |  |
| 24386 | 8778960 | 0 | 0 | burned | yes | MATCH |  |
| 24387 | 8779320 | 0 | 0 | burned | yes | MATCH |  |
| 24388 | 8779680 | 0 | 0 | burned | yes | MATCH |  |
| 24389 | 8780040 | 0 | 0 | burned | yes | MATCH |  |
| 24390 | 8780400 | 0 | 0 | burned | yes | MATCH |  |
| 24391 | 8780760 | 0 | 0 | burned | yes | MATCH |  |
| 24392 | 8781120 | 0 | 0 | burned | yes | MATCH |  |
| 24393 | 8781480 | 0 | 0 | burned | yes | MATCH |  |
| 24394 | 8781840 | 0 | 0 | burned | yes | MATCH |  |
| 24395 | 8782200 | 0 | 1 | burned | yes | MATCH |  |
| 24396 | 8782560 | 0 | 0 | burned | yes | MATCH |  |
| 24397 | 8782920 | 0 | 0 | burned | yes | MATCH |  |
| 24398 | 8783280 | 0 | 0 | burned | yes | MATCH |  |
| 24399 | 8783640 | 0 | 0 | burned | yes | MATCH |  |
| 24400 | 8784000 | 0 | 0 | burned | yes | MATCH |  |
| 24401 | 8784360 | 0 | 0 | burned | yes | MATCH |  |
| 24402 | 8784720 | 0 | 0 | burned | yes | MATCH |  |
| 24403 | 8785080 | 0 | 0 | burned | yes | MATCH |  |
| 24404 | 8785440 | 0 | 0 | burned | yes | MATCH |  |
| 24405 | 8785800 | 0 | 0 | burned | yes | MATCH |  |
| 24406 | 8786160 | 0 | 0 | burned | yes | MATCH |  |
| 24407 | 8786520 | 0 | 0 | burned | yes | MATCH |  |
| 24408 | 8786880 | 0 | 0 | burned | yes | MATCH |  |
| 24409 | 8787240 | 0 | 0 | burned | yes | MATCH |  |
| 24410 | 8787600 | 0 | 0 | burned | yes | MATCH |  |
| 24411 | 8787960 | 0 | 0 | burned | yes | MATCH |  |
| 24412 | 8788320 | 0 | 0 | burned | yes | MATCH |  |
| 24413 | 8788680 | 0 | 0 | burned | yes | MATCH |  |
| 24414 | 8789040 | 0 | 0 | burned | yes | MATCH |  |
| 24415 | 8789400 | 0 | 0 | burned | yes | MATCH |  |
| 24416 | 8789760 | 0 | 0 | burned | yes | MATCH |  |
| 24417 | 8790120 | 0 | 0 | burned | yes | MATCH |  |
| 24418 | 8790480 | 0 | 0 | burned | yes | MATCH |  |
| 24419 | 8790840 | 0 | 0 | burned | yes | MATCH |  |
| 24420 | 8791200 | 0 | 0 | burned | yes | MATCH |  |
| 24421 | 8791560 | 0 | 0 | burned | yes | MATCH |  |
| 24422 | 8791920 | 0 | 0 | burned | yes | MATCH |  |
| 24423 | 8792280 | 0 | 0 | burned | yes | MATCH |  |
| 24424 | 8792640 | 0 | 0 | burned | yes | MATCH |  |
| 24425 | 8793000 | 0 | 0 | burned | yes | MATCH |  |
| 24426 | 8793360 | 0 | 0 | burned | yes | MATCH |  |
| 24427 | 8793720 | 0 | 0 | burned | yes | MATCH |  |
| 24428 | 8794080 | 0 | 0 | burned | yes | MATCH |  |
