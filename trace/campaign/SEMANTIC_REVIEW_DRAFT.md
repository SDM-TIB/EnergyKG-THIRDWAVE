# Semantic review of the shapes — DRAFT for human decision (from audit v72 `shape_review_sheet.json`)

Reading of each `sh:select` (a solution = a "violation" under SHACL-SPARQL). Type **E** = the SELECT contains `FILTER EXISTS`: it returns nodes where a *consistent* configuration holds, so a flag means "the candidate completes a consistent pattern" (the repository's own test calls this class "inverted"). Type **N** = `FILTER NOT EXISTS`: it returns nodes where an expected companion fact is missing (conventional violation, but under the open-world assumption a missing fact is not an error).

| KG | Shape | Type | Pattern (informal) | Candidates covered / flagged | True hidden heads flagged | Reading |
|---|---|---|---|---|---|---|
| FrenchRoyalty | FatherWithChildConstraint | E | x has child c, c has mother m, x spouse m | 45 / 4 | 10/31 | flag = consistent family configuration; label CONFLICTING would be misleading |
| YAGO3-10 | AthleteCountryShape | E | x plays for team located in country y, x citizen of y | 15 / 0 | 0/3 | consistent pattern |
| YAGO3-10 | BirthplaceCitizenshipShape | E | x born in city located in y, x citizen of y | 15 / 0 | 2/3 | consistent pattern; flags true facts |
| YAGO3-10 | PlayerShape | E | x plays for t and is affiliated to t | 0 / 0 | 0/3 | no candidate covered |
| YAGO3-10 | PoliticalCitizenshipShape | E | x politician of y and citizen of y | 24 / 10 | 0/5 | consistent pattern flagged on 10 candidates |
| DB100K | BirthPlaceCountryShape | N | birth place country y and no nationality y | 6 / 0 | 3/8 | missing fact, OWA |
| DB100K | LanguageRegionShape | N | spokenIn region and region lacks language | 0 / 0 | 0/5 | no candidate covered |
| DB100K | LocationTimeZoneShape | E | x timeZone shared with its country | 4 / 0 | 2/6 | consistent pattern (uses `?this` inside FILTER, see audit notes) |
| DB100K | MusicGenreShape | N | genre of x not genre of its band | 14 / 0 | 1/15 | missing fact, OWA |
| DB100K | MusicianBandShape | N | associatedBand without reciprocal artist link | 4 / 0 | 2/16 | missing reciprocal, OWA |
| DB100K | TeamLeagueShape | N | league without reciprocal team link | 0 / 0 | 0/1 | no candidate covered |

## What this means for the annotation arms (protocol §12)
1. For type-E shapes the label `CONSTRAINT_STATUS=CONFLICTING` would mark the candidates that make a *consistent* configuration, i.e. the opposite of what the word suggests. All 4 flagged FrenchRoyalty qids and all 10 flagged YAGO3-10 candidates come from type-E shapes. Before any LLM run, decide: (a) rename the label to a neutral wording that states what the shape matched, (b) use only type-N shapes for the annotation, or (c) keep the shapes as CoPCA defines them and document that the label is a pattern marker. This needs the CoPCA definition of what its shapes are meant to select, which only the CoPCA authors/log can settle.
2. Type-N shapes under the open-world assumption: a missing fact is not evidence of falsity (true hidden heads are flagged at 6–37%).
3. This is a reading of the SPARQL, not a verified fact about CoPCA's intent: confirm before setting `reviewed: true`.

To record a decision: create `semantic_reviews.json` = `{KG: {shape: {"reviewed": true, "by": "...", "date": "...", "verdict": "...", "notes": "..."}}}`; the auditor never sets it.
