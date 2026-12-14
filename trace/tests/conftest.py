import json
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

NS = "http://t.org/"
TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
SHAPE_TTL = f"""@prefix ex: <{NS}> .
@prefix exS: <{NS}shapes/> .
@prefix sh: <http://www.w3.org/ns/shacl#> .
exS:FatherWithChild a sh:NodeShape ;
    sh:sparql [ sh:select \"\"\"
     SELECT $this
            WHERE {{
                $this <{NS}child> ?child .
                ?child <{NS}mother> ?mother .
                FILTER EXISTS {{ $this <{NS}spouse> ?mother . }}
            }}
\"\"\" ] ;
    sh:targetClass ex:Person .
"""


def nt(triples):
    return "".join(f"<{NS}{s}> <{NS}{p}> <{NS}{o}> .\n" if p != "type" else f"<{NS}{s}> <{TYPE}> <{NS}{o}> .\n" for s, p, o in triples)


@pytest.fixture
def family(tmp_path):
    """10 families: parent(p_i, c_i1), parent(p_i, c_i2); child facts are the inverse. 6 child facts are the test heads."""
    T = []
    for i in range(10):
        p = f"p{i}"
        for j in (1, 2):
            c = f"c{i}{j}"
            T += [(p, "parent", c), (c, "child", p), (c, "gender", "f" if j == 1 else "m")]
        T.append((p, "spouse", f"q{i}")); T.append((f"q{i}", "spouse", p))
    heads = [(f"c{i}1", "child", f"p{i}") for i in range(6)]
    (tmp_path / "kg.nt").write_text(nt(T))
    (tmp_path / "e8.csv").write_text(
        "Body,Head,Functional_variable,PCA_Confidence,PCA_valid,PCA_invalid,Support_valid,Support_invalid,PCABody_valid,PCABody_invalid,Positive Examples,PCA Body size,Head Coverage\n"
        "?a  parent  ?b,?b  child  ?a,?b,0.9,0.8,0.2,8,1,10,5,18,20,0.9\n"
        "?a  spouse  ?b,?b  spouse  ?a,?b,0.5,0.4,0.6,4,6,10,10,10,20,0.5\n"
        "?a  child  ?b,?b  parent  ?a,?b,0.9,0.8,0.2,8,1,10,5,18,20,0.9\n")
    (tmp_path / "questions.json").write_text(json.dumps([
        {"question_id": f"F_{k}", "topic_entity": h[0], "relation": "child", "hard_answer": h[2], "head": list(h), "question": f"Who is a child of {h[0]}?"}
        for k, h in enumerate(heads)]))
    return {"dir": tmp_path, "triples": T, "heads": heads, "kg": str(tmp_path / "kg.nt"), "e8": str(tmp_path / "e8.csv"), "questions": str(tmp_path / "questions.json")}


@pytest.fixture
def shape_world(tmp_path):
    """40 persons, random child / mother / spouse facts, the FatherWithChild shape (a CONSISTENT family configuration is the 'violation')."""
    rng = random.Random(7)
    persons = [f"x{i}" for i in range(40)]
    T = [(p, "type", "Person") for p in persons]
    for _ in range(70):
        a, b = rng.sample(persons, 2); T.append((a, "child", b))
    for _ in range(40):
        a, b = rng.sample(persons, 2); T.append((a, "mother", b))
    for _ in range(25):
        a, b = rng.sample(persons, 2); T.append((a, "spouse", b))
    T = sorted(set(T))
    (tmp_path / "w.nt").write_text(nt(T)); (tmp_path / "shape.ttl").write_text(SHAPE_TTL)
    return {"triples": T, "persons": persons, "nt": str(tmp_path / "w.nt"), "ttl": str(tmp_path / "shape.ttl")}
