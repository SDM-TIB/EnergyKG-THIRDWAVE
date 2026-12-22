from pathlib import Path
from datetime import datetime
import csv
import os
import re
import shutil
import subprocess
import sys

# ---------- EDIT YOUR SETTINGS HERE ----------
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import ROOT, DATA, RESULTS

JAVA = "java"
JAR_FILE = Path(os.environ.get("AMIE_JAR", ROOT / "third_party/amie4.0.0.jar"))
KG_FILE = DATA / "energykg.tsv"
CLEAN_KG_FILE = DATA / "energykg_clean.tsv"
MEMORY = "4G"

MIN_SUPPORT = 30              # pruning metric (applied during mining with -pm support)
MIN_INITIAL_SUPPORT = 30
MIN_STANDARD_CONFIDENCE = 0.30  # output filter only (no speed gain)
MIN_PCA_CONFIDENCE = 0.70       # output filter only (no speed gain)
MAX_ATOMS = 4                 # body + head
CALCULATE_STANDARD_CONFIDENCE = True
ALLOW_CONSTANTS = True
THREADS = os.cpu_count() or 2
PREVIEW_RULES = 10

# Relations removed from the AMIE input (matched on the local name).
EXCLUDED_RELATIONS = {
    "type",                      # rdf:type
    "hasUnit",
    "hasMeasurementHeightUnit",
    "exactMatch", "closeMatch", "broadMatch", "narrowMatch", "relatedMatch",  # skos alignments
}

# Relations whose objects are shared concept nodes: only these may carry constants (-itr).
CONSTANT_RELATIONS = {
    "appliesModel", "employsModel", "aboutModel", "comparedWithModel", "combinesModel",
    "componentModelType", "derivedFromModel",
    "appliedToVariable", "hasVariable", "hasInputVariable", "hasOutputVariable",
    "characterizesVariable", "ofVariable", "measuresVariable", "observationOfVariable",
    "analysisUsesVariable", "performanceMetricUsesVariable", "criterionEvaluatesVariable",
    "uncertaintyComponentForVariable",
    "resultOfMetric", "usesEvaluationMetric", "usesEstimationMethod",
    "usesOptimizationAlgorithm", "usesTool",
    "investigatesResearchProblem",
    "analyzesEnergyResource", "usesEnergyResource", "characterizesEnergyResource",
    "affectsEnergyResource", "targetsEnergyResource", "policyTargetResource",
    "producesEnergyCarrier",
    "hasTemporalResolution", "hasReferencePlane", "hasWindPowerClass",
    "hasPerformanceMetricType", "hasEconomicMetricType", "hasEnergySystemType",
    "hasAnalysisType", "hasFactorType", "hasImpactType",
    "locatedInCountry", "appliesToCountry", "hasClimate", "hasTerrain",
}

# Constants that are paper-specific instances (e.g. R713420__dataset_001).
PAPER_INSTANCE = re.compile(r"[</:#]R\d+__")
# --------------------------------------------


def local_name(token):
    token = token.strip().strip("<>")
    return re.split(r"[#/:]", token)[-1]


def clean_kg(source, target):
    kept = removed = 0
    predicates = set()
    with source.open(encoding="utf-8") as fin, target.open("w", encoding="utf-8", newline="") as fout:
        for line in fin:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            if local_name(parts[1]) in EXCLUDED_RELATIONS:
                removed += 1
                continue
            fout.write("\t".join(parts[:3]) + "\n")
            predicates.add(parts[1].strip())
            kept += 1
    print(f"Input cleaned: {kept} facts kept, {removed} removed -> {target}", flush=True)
    return predicates


def constant_relations(predicates):
    selected = sorted(p for p in predicates if local_name(p) in CONSTANT_RELATIONS)
    missing = CONSTANT_RELATIONS - {local_name(p) for p in selected}
    if missing:
        print(f"Note: not found in the KG, skipped for -itr: {', '.join(sorted(missing))}", flush=True)
    return selected


def build_command(rules_file, itr):
    command = [
        JAVA, f"-Xmx{MEMORY}", "-jar", str(JAR_FILE),
        "-pm", "support",
        "-mins", str(MIN_SUPPORT),
        "-minis", str(MIN_INITIAL_SUPPORT),
        "-minc", str(MIN_STANDARD_CONFIDENCE),
        "-minpca", str(MIN_PCA_CONFIDENCE),
        "-maxad", str(MAX_ATOMS),
        "-nc", str(THREADS),
        "-ofile", str(rules_file),
    ]
    if CALCULATE_STANDARD_CONFIDENCE:
        command.append("-enstd")
    if ALLOW_CONSTANTS:
        command.append("-const")
        if itr:
            command += ["-itr", ",".join(itr)]
    return command + [str(CLEAN_KG_FILE)]


def filter_rules(rules_file, filtered_file):
    header = None
    kept, dropped_instance, dropped_support = [], 0, 0
    with rules_file.open(encoding="utf-8") as handle:
        for row in csv.reader(handle, delimiter="\t"):
            if not row:
                continue
            if "=>" not in row[0]:
                if header is None and any("Head Coverage" in cell for cell in row):
                    header = row
                continue
            if PAPER_INSTANCE.search(row[0]):
                dropped_instance += 1
                continue
            support_idx = 4
            for name in ("Support", "Positive Examples"):
                if header is not None and name in header:
                    support_idx = header.index(name) + (0 if len(header) == len(row) else 1)
                    break
            try:
                if float(row[support_idx]) < MIN_SUPPORT:
                    dropped_support += 1
                    continue
            except (ValueError, IndexError):
                pass
            kept.append(row)
    with filtered_file.open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, delimiter="\t")
        if header is not None:
            if kept and len(header) == len(kept[0]) - 1:
                header = ["Rule"] + header
            writer.writerow(header)
        writer.writerows(kept)
    print(f"\nRules after filtering: {len(kept)} "
          f"(removed {dropped_instance} with paper-specific constants, {dropped_support} below support)")
    return kept, header


def preview_rules(rules, header):
    if not rules:
        print("No rules kept. Inspect rules.tsv and mining.log.")
        return
    print(f"\nFirst {min(PREVIEW_RULES, len(rules))} rules (file order, not ranked):")
    for index, row in enumerate(rules[:PREVIEW_RULES], 1):
        print(f"\n{index}. {row[0]}")
        if header is not None and len(header) == len(row):
            for label, value in zip(header[1:], row[1:]):
                print(f"   {label}: {value}")
        else:
            print("   Scores: " + " | ".join(row[1:]))


def main():
    if not shutil.which(JAVA):
        sys.exit("Java not found. Check: java -version")
    for path in (JAR_FILE, KG_FILE):
        if not path.is_file():
            sys.exit(f"Missing file: {path}")

    predicates = clean_kg(KG_FILE, CLEAN_KG_FILE)
    itr = constant_relations(predicates) if ALLOW_CONSTANTS else []

    folder = RESULTS / "01_amie" / datetime.now().strftime("run_%Y%m%d_%H%M%S_%f")
    folder.mkdir(parents=True)
    rules_file = folder / "rules.tsv"
    filtered_file = folder / "rules_filtered.tsv"
    log_file = folder / "mining.log"
    command = build_command(rules_file, itr)
    (folder / "command.txt").write_text(shutil.which(JAVA) + "\n" + subprocess.list2cmdline(command) + "\n", encoding="utf-8")
    print("Running AMIE with these parameters:", flush=True)
    print(subprocess.list2cmdline(command), flush=True)
    print(f"\nResults folder: {folder}", flush=True)
    print("Output appears when AMIE emits it; a quiet period can be normal.\n", flush=True)

    with log_file.open("w", encoding="utf-8") as log:
        with subprocess.Popen(
            command, cwd=folder, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8",
            errors="replace", bufsize=1,
        ) as process:
            try:
                for line in process.stdout:
                    print(line, end="", flush=True)
                    log.write(line)
                    log.flush()
                returncode = process.wait()
            except KeyboardInterrupt:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                print(f"\nStopped. Any saved rules may be incomplete. Log: {log_file}")
                return 130

    if returncode:
        print(f"\nAMIE failed (exit code {returncode}). See: {log_file}")
        return returncode
    if not rules_file.is_file():
        print(f"\nNo rules file was created. See: {log_file}")
        return 1
    rules, header = filter_rules(rules_file, filtered_file)
    preview_rules(rules, header)
    print(f"\nAll rules (raw): {rules_file}\nFiltered rules: {filtered_file}\nExecution log: {log_file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
