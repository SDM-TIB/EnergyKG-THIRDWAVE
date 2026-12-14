# New campaign v78 (Qwen2.5-3B, one run): same table structure as the old plan

Old E0 (complete graph) and E6 (oracle) have NO counterpart in v78: the loss E0-E1, the oracle gap E6-E2, the headroom and the recovery share cannot be computed from this campaign.
Mapping (analogues): G1~E1, N1~E2, SA~E7 (annotates instead of filtering). All differences are DESCRIPTIVE (no interval) except SA-N1 (3 KGs) and SA-SP (FrenchRoyalty), classified in section 19.3.

## Population common6 (same questions in every column)

| KG | n | metric | G1 | N1 | PL | PS | SA | SP | gain N1-G1 | annotation SA-N1 | semantic SA-SP | N1-PL | N1-PS |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| FrenchRoyalty | 918 | H | 0.168 | 0.150 | 0.095 | 0.099 | 0.156 | 0.155 | -0.018 | +0.006 | +0.001 | +0.055 | +0.051 |
| FrenchRoyalty | 918 | HHR | 0.446 | 0.454 | 0.364 | 0.367 | 0.447 | 0.442 | +0.008 | -0.007 | +0.005 | +0.090 | +0.087 |
| FrenchRoyalty | 918 | F1 | 0.288 | 0.233 | 0.185 | 0.193 | 0.250 | 0.254 | -0.055 | +0.017 | -0.004 | +0.048 | +0.040 |
| DB100K | 2058 | H | 0.065 | 0.095 | 0.052 | 0.059 | 0.097 | 0.097 | +0.030 | +0.002 | +0.000 | +0.043 | +0.036 |
| DB100K | 2058 | HHR | 0.170 | 0.249 | 0.148 | 0.170 | 0.250 | 0.250 | +0.079 | +0.001 | +0.000 | +0.101 | +0.079 |
| DB100K | 2058 | F1 | 0.244 | 0.250 | 0.219 | 0.222 | 0.254 | 0.254 | +0.006 | +0.004 | +0.000 | +0.031 | +0.028 |
| YAGO3-10 | 552 | H | 0.121 | 0.132 | 0.121 | 0.123 | 0.134 | 0.130 | +0.011 | +0.002 | +0.004 | +0.011 | +0.009 |
| YAGO3-10 | 552 | HHR | 0.190 | 0.202 | 0.188 | 0.192 | 0.204 | 0.200 | +0.012 | +0.002 | +0.004 | +0.014 | +0.010 |
| YAGO3-10 | 552 | F1 | 0.434 | 0.444 | 0.436 | 0.434 | 0.446 | 0.443 | +0.010 | +0.002 | +0.003 | +0.008 | +0.010 |

## Population exposed (SA prompt differs from N1 prompt; no PL/PS)

| KG | n | metric | G1 | N1 | SA | SP | gain N1-G1 | annotation SA-N1 | semantic SA-SP |
|---|---|---|---|---|---|---|---|---|---|
| FrenchRoyalty | 1052 | H | 0.170 | 0.154 | 0.154 | 0.153 | -0.016 | +0.000 | +0.001 |
| FrenchRoyalty | 1052 | HHR | 0.444 | 0.458 | 0.438 | 0.432 | +0.014 | -0.020 | +0.006 |
| FrenchRoyalty | 1052 | F1 | 0.290 | 0.235 | 0.250 | 0.255 | -0.055 | +0.015 | -0.005 |
| DB100K | 789 | H | 0.062 | 0.142 | 0.147 | 0.147 | +0.080 | +0.005 | +0.000 |
| DB100K | 789 | HHR | 0.157 | 0.354 | 0.348 | 0.348 | +0.197 | -0.006 | +0.000 |
| DB100K | 789 | F1 | 0.255 | 0.269 | 0.282 | 0.282 | +0.014 | +0.013 | +0.000 |
| YAGO3-10 | 59 | H | 0.051 | 0.153 | 0.169 | 0.136 | +0.102 | +0.016 | +0.033 |
| YAGO3-10 | 59 | HHR | 0.214 | 0.391 | 0.400 | 0.364 | +0.177 | +0.009 | +0.036 |
| YAGO3-10 | 59 | F1 | 0.172 | 0.269 | 0.299 | 0.268 | +0.097 | +0.030 | +0.031 |

## Confirmatory (section 19.3, Hits@Hard, exposed / stratum populations)

| contrast | n | mean | I90 | state |
|---|---|---|---|---|
| FrenchRoyalty SA-N1 | 1052 | .000 | [-.012, +.012] | EQUIVALENT |
| DB100K SA-N1 | 789 | +.005 | [-.006, +.016] | EQUIVALENT |
| YAGO3-10 SA-N1 | 59 | +.017 | [-.034, +.068] | INCONCLUSIVE |
| FrenchRoyalty SA-SP (stratum) | 165 | +.006 | [-.018, +.030] | INCONCLUSIVE |
