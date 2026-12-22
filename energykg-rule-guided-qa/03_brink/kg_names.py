"""Explicit, value-based names for the entities of the THIRDWAVE KG.

Shared by build_brink_benchmark.py (and later build_finetune_data.py / make_cots.py),
so that the questions, the answers, the evidence and the CoTs use the SAME names.
Nothing to edit here: the scripts that import it pass the file paths.

Naming rules:
  - shared concepts (variables, models, countries, ...): their rdfs:label
  - paper instances (dataset, application, study, ...): a name built from their own values,
    e.g.  the dataset "Hourly wind speed, Adrar 2015-2019" (paper R713424)
          the ARIMA application for "short-term wind speed forecasting" (paper R704973)
    The paper id stays, the instance number does not.
  - no-leak rule: a name shown with a question must not contain any of its answers.
    When every value-based name contains an answer, the old id-based name is used
    ("dataset 006 of paper R713424"); if that leaks too, None is returned.
"""
from collections import defaultdict
from pathlib import Path
import re

RDFS_LABEL = "<http://www.w3.org/2000/01/rdf-schema#label>"
RDF_TYPE = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
ONT = "https://w3id.org/thirdwave/ontology#"
INSTANCE = re.compile(r"(R\d+)__([a-z_]+?)_?(\d+)?$")
NT_LINE = re.compile(r'^(<[^>]+>)\s+(<[^>]+>)\s+(.+?)\s*\.\s*$')


def local(t):
    return re.split(r"[#/]", t.strip("<>"))[-1]


def literal(value):
    m = re.match(r'^"(.*)"(?:\^\^<[^>]+>|@[\w-]+)?$', value)
    if not m:
        return None
    text = m.group(1)
    text = re.sub(r"\\U([0-9a-fA-F]{8})", lambda x: chr(int(x.group(1), 16)), text)
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda x: chr(int(x.group(1), 16)), text)
    text = re.sub(r"\\(.)", lambda x: {"n": " ", "t": " ", "r": " "}.get(x.group(1), x.group(1)), text)
    return text.replace("\\'", "'")      # labels double-escaped at extraction (N\\'Djamena)


def short(text, n=70):
    text = re.sub(r"\s+", " ", text).strip().rstrip(".")
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "..."


def norm(text):
    return " " + re.sub(r"[^a-z0-9]+", " ", text.lower().replace("_", " ")).strip() + " "


GENERIC_WORDS = ("distribution", "method", "model", "function", "formula", "law", "approach", "technique")


def answer_forms(answer):
    """The answer and its short forms: 'Weibull distribution' -> also 'Weibull';
    'Root mean square error (RMSE)' -> also 'Root mean square error' and 'RMSE'."""
    forms = {answer}
    m = re.match(r"^(.*?)\s*\(([^)]+)\)\s*$", answer)
    if m:
        forms |= {m.group(1), m.group(2)}
    for f in list(forms):
        words = f.split()
        if len(words) > 1 and words[-1].lower().rstrip("s") in GENERIC_WORDS and len(" ".join(words[:-1])) >= 4:
            forms.add(" ".join(words[:-1]))
    return [f for f in forms if norm(f).strip()]


def leaks(name, answers):
    """True when one of the answers (or a short form of it) appears in the name as whole words."""
    n = norm(name)
    return any(norm(f) in n for a in answers for f in answer_forms(a))


KIND_WORDS = {"energysystem": "energy system", "performance": "performance metric", "economic": "economic metric",
              "characterization": "resource characterization", "evalresult": "evaluation result",
              "derivedvalue": "derived value", "paramvalue": "parameter value", "application": "model application"}
PLACE_RELATIONS = ("installedAt", "collectedAt", "conductedAt", "atLocation", "appliedAtLocation",
                   "observationAtLocation", "evaluatedAtLocation", "characterizesLocation", "evaluatedAt")


class Namer:
    def __init__(self, nt_path, ttl_path):
        self.labels, self.types = {}, defaultdict(list)
        self.values = defaultdict(dict)                       # entity -> {property: first value}
        self.out = defaultdict(lambda: defaultdict(list))     # entity -> {relation: [objects]}
        self.into = defaultdict(lambda: defaultdict(list))    # entity -> {relation: [subjects]}
        with open(nt_path, encoding="utf-8") as handle:
            for line in handle:
                m = NT_LINE.match(line.strip())
                if not m:
                    continue
                s, p, o = m.groups()
                if p == RDF_TYPE:
                    self.types[s].append(o)
                elif o.startswith('"'):
                    v = literal(o)
                    if v:
                        self.values[s].setdefault(local(p), v.strip())
                        if p == RDFS_LABEL:
                            self.labels.setdefault(s, v.strip())
                else:
                    self.out[s][local(p)].append(o)
                    self.into[o][local(p)].append(s)
        self.onto = {}
        for block in re.split(r"\n\s*\n", Path(ttl_path).read_text(encoding="utf-8")):
            m = re.match(r"\s*:(\w+)\s+a\s", block)
            lab = re.search(r'rdfs:label\s+"([^"]+)"', block) if m else None
            if m and lab:
                self.onto[f"<{ONT}{m.group(1)}>"] = lab.group(1)

    # ---------- relations ----------
    def relation(self, p):
        return self.onto.get(p, re.sub(r"(?<!^)(?=[A-Z])", " ", local(p))).lower()

    # ---------- entities ----------
    def is_instance(self, e):
        return bool(INSTANCE.match(local(e)))

    def paper(self, e):
        m = INSTANCE.match(local(e))
        return m.group(1) if m else None

    def concept(self, e):
        return self.labels.get(e) or re.sub(r"^[a-z_]+?__", "", local(e)).replace("_", " ")

    def class_name(self, e):
        m = INSTANCE.match(local(e))
        cls = next((self.onto[t] for t in self.types.get(e, []) if t in self.onto), None)
        return (cls or m.group(2).replace("_", " ")).lower()

    def id_name(self, e):
        """Old name: '<class> <number> of paper <R>'."""
        paper, _, num = INSTANCE.match(local(e)).groups()
        cls = self.class_name(e)
        return f"{cls} {num} of paper {paper}" if num else f"{cls} of paper {paper}"

    def candidates(self, e):
        """Value-based names of a paper instance, best first (without the paper id)."""
        kind = INSTANCE.match(local(e)).group(2)
        v, out, into = self.values[e], self.out[e], self.into[e]
        q = lambda x, n=70: f'"{short(x, n)}"'
        first = lambda rel: self.concept(out[rel][0]) if out.get(rel) else None
        c = []
        if kind == "study":
            for paper in into.get("reports", []):
                if self.values[paper].get("paperTitle"):
                    c.append(f'the study {q(self.values[paper]["paperTitle"], 110)}')
            if v.get("studyMethodsSummary"):
                c.append(f'the study whose method is {q(v["studyMethodsSummary"])}')
        elif kind == "paper":
            if v.get("paperTitle"):
                c.append(f'the paper {q(v["paperTitle"], 110)}')
        elif kind == "dataset":
            for f in ("datasetName", "datasetSource"):
                if v.get(f):
                    c.append(f"the dataset {q(v[f])}")
            if v.get("datasetDescription"):
                c.append(f'the dataset described as {q(v["datasetDescription"])}')
        elif kind == "application":
            model, purpose = v.get("reportedModelName"), v.get("applicationPurpose") or v.get("modelPurpose")
            if model and purpose:
                c.append(f"the {short(model, 40)} application for {q(purpose)}")
            if purpose:
                c.append(f"the model application for {q(purpose)}")
            if model:
                c.append(f"the {short(model, 40)} application")
            # several applications of one paper often share a purpose: add what tells them apart
            method, place, var = first("usesEstimationMethod"), None, first("appliedToVariable")
            place = first("appliedAtLocation")
            params = ", ".join(self.values[x].get("parameterSymbol", "") + " = " + self.values[x].get("parameterValue", "")
                               for x in out.get("hasParameterValue", [])[:3])
            for head in ([f"the {short(model, 40)} application"] if model else []) + ["the model application"]:
                if method:
                    c.append(f"{head} with the {method}")
                if place:
                    c.append(f"{head} at {place}")
                if method and place:
                    c.append(f"{head} with the {method} at {place}")
                if var and place:
                    c.append(f"{head} to {var} at {place}")
                if params:
                    c.append(f"{head} with {params}")
                if params and place:
                    c.append(f"{head} at {place} with {params}")
        elif kind == "characterization":
            var, loc_ = first("characterizesVariable"), first("characterizesLocation")
            period = "-".join(x for x in (v.get("characterizationPeriodStart"), v.get("characterizationPeriodEnd")) if x)
            h = v.get("characterizationMeasurementHeight")
            parts = [f" of {var}" if var else "", f" at {loc_}" if loc_ else "",
                     f" at {h} m" if h else "", f" ({period})" if period else ""]
            if any(parts):
                c.append("the resource characterization" + "".join(parts))
            if loc_:
                c.append(f"the resource characterization at {loc_}" + (f" ({period})" if period else ""))
            if v.get("characterizationMeanValue"):
                c.append(f'the resource characterization with mean value {v["characterizationMeanValue"]}'
                         + (f" ({period})" if period else ""))
        elif kind == "derivedvalue":
            mag, typ, scope = v.get("derivedValueMagnitude"), v.get("derivedValueType"), v.get("derivedValueTemporalScope")
            if typ and mag:
                c.append(f'the derived value "{short(typ, 50)}" = {short(mag, 40)}')
            if mag:
                c.append(f"the derived value {short(mag, 40)}" + (f" ({short(scope, 50)})" if scope else ""))
        elif kind == "evalresult":
            val, scope = v.get("evaluationResultValue"), v.get("evaluationResultTemporalScope")
            if val:
                c.append(f"the evaluation result {short(val, 50)}" + (f" ({short(scope, 50)})" if scope else ""))
        elif kind in ("performance", "economic"):
            word = "performance" if kind == "performance" else "economic"
            name = v.get("performanceMetricName") or v.get("economicMetricName")
            val = v.get("performanceMetricValue") or v.get("economicMetricValue")
            cur = v.get("economicMetricCurrency", "")
            unit = f" {cur}" if cur else ""
            if name and val:
                c.append(f"the {word} metric {q(name, 50)} = {short(val, 40)}{unit}")
            if val:
                c.append(f"the {word} metric value {short(val, 40)}{unit}")
            systems = [self.values[x].get("energySystemName")
                       for x in into.get("hasPerformanceMetric", []) + into.get("hasEconomicMetric", [])]
            systems = [s for s in systems if s]
            if systems:
                c.append(f"the {word} metric of the energy system {q(systems[0], 60)}")
            summary = v.get("performanceMetricResultSummary") or v.get("economicMetricResultSummary")
            if summary:
                c.append(f"the {word} metric reported as {q(summary)}")
        elif kind == "observation":
            val, h = v.get("observationValue"), v.get("observationMeasurementHeight")
            if val:
                c.append(f"the observation {short(val, 50)}" + (f" at {h} m" if h else ""))
        elif kind == "paramvalue":
            if v.get("parameterSymbol"):
                c.append(f'the parameter {v["parameterSymbol"]} = {short(v.get("parameterValue", ""), 40)}'.strip())
        elif kind == "designparamvalue":
            if v.get("designParameterName"):
                c.append(f'the design parameter {v["designParameterName"]} = {short(v.get("designParameterValue", ""), 40)}')
        elif kind == "analysis":
            name, purpose = v.get("analysisName"), v.get("analysisPurpose")
            if name and purpose:
                c.append(f"the {short(name, 50)} for {q(purpose)}")
            if name:
                c.append(f"the {short(name, 50)}")
        else:
            # every other kind: its own name or statement, read from the KG
            for f in sorted(v):
                if f.endswith(("Name", "Statement")) and v[f]:
                    c.append(f"the {self.class_name(e)} {q(v[f])}")
                    break
        if kind == "characterization":
            var = first("characterizesVariable")
            period = "-".join(x for x in (v.get("characterizationPeriodStart"), v.get("characterizationPeriodEnd")) if x)
            data = first("derivedFromDataset")
            if var and data:
                c.append(f"the resource characterization of {var} from the {re.sub('^the ', '', data)}")
            if var and period:
                c.append(f"the resource characterization of {var} ({period})")
        if v.get("label") and not c:
            c.append(f'the {self.class_name(e)} {q(v["label"])}')
        # generic names from the instance's own description and place, with two wordings of its class
        words = list(dict.fromkeys([self.class_name(e), KIND_WORDS.get(kind, kind.replace("_", " "))]))
        place = next((self.concept(out[r][0]) for r in PLACE_RELATIONS if out.get(r)), None)
        desc = next((v[f] for f in sorted(v) if f.endswith("Description") and v[f]), None)
        for w in words:
            if desc:
                c.append(f"the {w} described as {q(desc)}")
            if v.get("energySystemInstalledCapacity") and place:
                c.append(f'the {v["energySystemInstalledCapacity"]} kW {w} at {place}')
            if place:
                c.append(f"the {w} at {place}")
            lo, hi = v.get("performanceMetricMinimumValue"), v.get("performanceMetricMaximumValue")
            if lo and hi:
                c.append(f"the {w} ranging from {lo} to {hi}")
        return list(dict.fromkeys(c))

    def unique(self, pid, candidate):
        """True when no other instance of the same paper has this candidate name."""
        if not hasattr(self, "_owners"):
            self._owners = defaultdict(int)
            for x in list(self.types):
                if self.is_instance(x):
                    for c in self.candidates(x):
                        self._owners[(self.paper(x), c)] += 1
        return self._owners[(pid, candidate)] <= 1

    def name(self, e, avoid=(), answer_entities=()):
        """Name shown to the model. avoid = the answers of the question (no-leak rule);
        answer_entities = the KG entities that ARE the answers (named freely, like the answer)."""
        if not self.is_instance(e):
            return self.concept(e).replace(",", " -")
        if e in answer_entities:      # the entity IS an answer: no leak check on its own name
            avoid = ()
        pid = self.paper(e)
        for c in self.candidates(e):
            if not leaks(c, avoid) and self.unique(pid, c):
                return f"{c} (paper {pid})".replace(",", " -")
        paper, kind, num = INSTANCE.match(local(e)).groups()
        neutral = f"{kind.replace('_', ' ')} {num} of paper {paper}" if num else f"{kind.replace('_', ' ')} of paper {paper}"
        for old in (self.id_name(e), neutral):     # id-based names, e.g. "energysystem 002 of paper R713401"
            if not leaks(old, avoid):
                return old
        return None

    def answer(self, e):
        """Answer string: concept label, or the instance's best value-based name (no paper id).
        Commas become ' -' because BRINK's evaluator splits model outputs on commas."""
        if not self.is_instance(e):
            text = self.concept(e)
        else:
            # its own name (label) when it has one: location, dataset, energy system, analysis, ...
            text = self.labels.get(e) or next(iter(self.candidates(e)), None) or self.id_name(e)
            text = re.sub(r'^the ', "", text)
        return text.replace(",", " -")

    def fact(self, t, avoid=(), answer_entities=()):
        s, o = self.name(t[0], avoid, answer_entities), self.name(t[2], avoid, answer_entities)
        return f"({s or self.id_name(t[0])}, {self.relation(t[1])}, {o or self.id_name(t[2])})"