"""The frozen protocol (docs/Protocole_v24_declare_avant_execution.md) and the code must say the SAME thing: a threshold cannot drift without this suite failing."""
import re
from pathlib import Path

from nsrag import llm_local
from nsrag.v24 import COND
from nsrag.v24_analysis import MIN_EXPOSED

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "docs" / "Protocole_v24_declare_avant_execution.md").read_text(encoding="utf-8")
SCRIPT = (ROOT / "examples" / "run_v24_all.sh").read_text(encoding="utf-8")


def test_the_testability_threshold_the_family_and_the_decision_rule_are_the_same_in_the_protocol_and_the_code():
    assert int(re.search(r"\*\*au moins (\d+) questions\*\*", DOC).group(1)) == MIN_EXPOSED
    assert "Holm" in DOC and "0,05" in DOC and "excluant 0" in DOC
    code = (ROOT / "nsrag" / "v24_analysis.py").read_text(encoding="utf-8")
    assert "p_holm < 0.05" in code and "ci_lo > 0 or r.ci_hi < 0" in code and "testable" in code


def test_the_conditions_the_decoding_and_the_budget_agree():
    assert len(COND) == 6 and "six" in DOC.lower() and all(c in DOC for c in COND)
    assert llm_local.MAX_NEW_TOKENS == int(re.search(r"(\d+) jetons", DOC).group(1)) == 48
    assert int(re.search(r"MAX_HOURS = (\d+)", DOC).group(1)) == int(re.search(r'MAX_HOURS="\$\{MAX_HOURS:-(\d+)\}"', SCRIPT).group(1)) == 12


def test_the_pilot_gates_and_the_random_set_parameters_agree():
    assert f"**{int(llm_local.PILOT_MIN_PARSEABLE * 100)} %**" in DOC and f"**{int(llm_local.PILOT_MIN_GROUNDED * 100)} %**" in DOC and f"**{llm_local.PILOT_MIN_NON_UNKNOWN}**" in DOC
    assert f"**≥ {int(llm_local.PILOT_MIN_IDENTICAL * 100)} %**" in DOC
    for kg, n in (("FrenchRoyalty", 300), ("YAGO3-10", 300), ("DB100K", 100)):
        key = kg.replace("-", "_")
        assert f"CAP_RND_{key}:-{n}" in SCRIPT and f"{kg} {n}" in DOC
    assert 'SEED="${SEED:-42}"' in SCRIPT and "graine 42" in DOC


# ---------------------------------------------------------------------------------------------------------------------------------- E-C and Llama
from nsrag import ec, ec_analysis                                                                                       # noqa: E402

EC_DOC = (ROOT / "docs" / "Protocole_E-C_declare_avant_execution.md").read_text(encoding="utf-8")
EC_SCRIPT = (ROOT / "examples" / "run_next_all.sh").read_text(encoding="utf-8")


def test_the_ec_levels_family_thresholds_and_gates_are_the_same_in_the_protocol_and_the_code():
    assert ec.LEVELS == (2, 4, 8) and "{2, 4, 8}" in EC_DOC
    assert int(re.search(r"\*\*au moins (\d+) questions\*\* dont le prompt diffère", EC_DOC).group(1)) == ec_analysis.MIN_EXPOSED == 20
    assert "six tests" in EC_DOC and "Holm" in EC_DOC and "exclut 0" in EC_DOC and len(ec.LEVELS) * 2 == 6
    assert int(re.search(r"au moins \*\*(\d+) questions\*\* éligibles", EC_DOC).group(1)) == ec.MIN_ELIGIBLE
    assert f"**{int(ec.MIN_FLAGGED_SHARE * 100)} %**" in EC_DOC
    assert ec.SHAPE in EC_DOC and ec.REL in EC_DOC and ec.REV in EC_DOC and set(ec.ARMS) == {"NF", "SF", "RF", "OF"}
    code = (ROOT / "nsrag" / "ec_analysis.py").read_text(encoding="utf-8")
    assert "p_holm < 0.05" in code and "ci_lo > 0 or r.ci_hi < 0" in code


def test_the_ec_script_defaults_are_the_declared_ones():
    assert 'DEF_NQ=400' in EC_SCRIPT and 'N_Q="${N_Q:-$DEF_NQ}"' in EC_SCRIPT and "**400 questions**" in EC_DOC
    assert 'CAP_EC="${CAP_EC:-100}"' in EC_SCRIPT and "plafond de 100 groundings" in EC_DOC
    assert int(re.search(r"MAX_HOURS_EC = (\d+)", EC_DOC).group(1)) == int(re.search(r'MAX_HOURS_EC="\$\{MAX_HOURS_EC:-(\d+)\}"', EC_SCRIPT).group(1)) == 5
    assert int(re.search(r"MAX_HOURS_LLAMA = (\d+)", EC_DOC).group(1)) == int(re.search(r'MAX_HOURS_LLAMA="\$\{MAX_HOURS_LLAMA:-(\d+)\}"', EC_SCRIPT).group(1)) == 12
    assert 'LLAMA_SETS="${LLAMA_SETS:-ORIG EXT}"' in EC_SCRIPT and "ORIG et EXT" in EC_DOC
    assert "danbth/llama-3-1-8b-instruct/Transformers/default/1" in EC_SCRIPT and "danbth/llama-3-1-8b-instruct/Transformers/default/1" in EC_DOC
    assert 'SEED="${SEED:-42}"' in EC_SCRIPT and "graine 42" in EC_DOC


EC2_DOC = (ROOT / "docs" / "Protocole_E-C2_declare_avant_execution.md").read_text(encoding="utf-8")


def test_the_ec2_levels_family_and_defaults_match_the_protocol():
    assert ec.LEVELS_EC2 == (1, 2, 4, 8) and "{1, 2, 4, 8}" in EC2_DOC and ec.KINDS_EC2 == ("D",)
    assert "huit tests" in EC2_DOC and len(ec.LEVELS_EC2) * 2 == 8 and "**300 questions**" in EC2_DOC
    assert int(re.search(r"\*\*au moins (\d+) questions\*\* dont le prompt diffère", EC2_DOC).group(1)) == ec_analysis.MIN_EXPOSED
    assert "DEF_NQ=300" in EC_SCRIPT and "DEF_LLAMA=0" in EC_SCRIPT and "MAX_HOURS_EC = 5" in EC2_DOC and 'SEED="${SEED:-42}"' in EC_SCRIPT
    assert 'p_holm < 0.05' in (ROOT / "nsrag" / "ec_analysis.py").read_text(encoding="utf-8")


M3_DOC = (ROOT / "docs" / "Protocole_M3_declare_avant_execution.md").read_text(encoding="utf-8")
M3_SCRIPT = (ROOT / "examples" / "run_m3.sh").read_text(encoding="utf-8")


def test_the_m3_parameters_are_the_same_in_the_protocol_the_script_and_the_code():
    from nsrag import m3
    flat = " ".join(m3.AMIE_PARAMS)
    assert flat == "-minhc 0.1 -minc 0.3 -minpca 0.4 -maxad 3" and f"`{flat}`" in M3_DOC and f'AMIE_PARAMS="{flat}"' in M3_SCRIPT
    assert m3.AMIE_VERSION == "3.5.1" and "3.5.1" in M3_DOC and "amie3.5.1.jar" in M3_SCRIPT and m3.TAU == 0.4
    assert int(re.search(r"AMIE_MAX_HOURS = (\d+)", M3_DOC).group(1)) == int(re.search(r'AMIE_MAX_HOURS="\$\{AMIE_MAX_HOURS:-(\d+)\}"', M3_SCRIPT).group(1)) == 6
    assert "F contre A" in M3_DOC and "ne reproduit pas" in M3_DOC
