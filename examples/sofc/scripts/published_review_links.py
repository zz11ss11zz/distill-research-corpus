"""Resolve original-review records in the published snapshot without changing their status."""
from collections import defaultdict
import hashlib
from math import isclose
from pathlib import Path
import re


class PublishedReviews:
    def __init__(self, root, master, inventory, digest):
        self.root, self.digest = root.resolve(), digest
        self.by_path, self.by_hash = {}, {}
        for item in inventory["files"]:
            if item.get("sha256") and item["category"] != "dataset":
                sha = item["sha256"].upper()
                self.by_path[item["path"]] = sha
                self.by_hash[sha] = item["path"]
        self.refs = defaultdict(list)
        self.adjudications = {r["fact_id"]: r for r in master.get("human_verified_650c_adjudications", [])}
        for r in master.get("agent_verified_property_observations", []):
            eid = r.get("evidence_id") or r.get("observation_id") or r.get("fact_id")
            if eid:
                self.refs[eid].append(["agent_verified_property_observations", eid, "same_id"])
        self.protocols = {r["fact_id"]: r for r in master.get("human_verified_synthesis_electrode_facts", [])}
        self.measurements = {m["evidence_id"]: (r["experimental_record_id"], m)
                             for r in master["records"] for m in r["measurements"]}
        for collection, key, fields in (
            ("human_verified_property_observations", "fact_id", ["measurement_ids"]),
            ("human_verified_synthesis_electrode_facts", "fact_id", ["measurement_ids"]),
            ("electrode_preparation_reviews", "series_id", ["measurement_ids"]),
            ("customer_electrode_reviews", "series_id", ["measurement_ids"]),
            ("crystal_structure_reviews", "review_id", ["measurement_ids"]),
            ("asr_selection_reviews", "review_id", ["target_measurement_ids", "selected_measurement_ids"]),
            ("property_counterevidence_reviews", "evidence_id", ["measurement_ids"]),
            ("human_verified_650c_adjudications", "fact_id", []),
        ):
            for r in master.get(collection, []):
                for field in fields:
                    for eid in r.get(field, []):
                        self.refs[eid].append([collection, r[key], field])
                if not fields:
                    self.refs[r[key]].append([collection, r[key], "same_id"])
        for r in master.get("customer_delivery_2026_10_08", {}).get("customer_evidence", []):
            for eid in r.get("measurement_ids", []):
                self.refs[eid].append(["customer_evidence", r["evidence_id"], r.get("verification_status")])

    def locate(self, m):
        loc = m.get("source_location") or {}
        src = (m.get("provenance") or {}).get("original_source") or {}
        block = loc.get("docx_body_block")
        locator = loc.get("page") or (f"DOCX block {block}, Fig. {loc['figure']}" if block and loc.get("figure") else None)
        if not isinstance(src, dict) or not locator:
            return None
        rel = loc.get("local_source_path") or src.get("workspace_relative_path")
        if not rel:
            return None
        path = (self.root / rel).resolve()
        if not path.is_relative_to(self.root):
            return None
        rel = path.relative_to(self.root).as_posix()
        hashes = {str(s).upper() for s in [loc.get("source_sha256"), self.by_path.get(rel)] if s}
        if not block:
            hashes.update(str(s).upper() for s in [src.get("source_sha256"), src.get("sha256")] if s)
        adjudicated = self.adjudications.get(m["evidence_id"], {})
        if (adjudicated.get("source_sha256") and adjudicated.get("value") == m["value"]
                and adjudicated.get("evidence_location", {}).get("page") == locator):
            hashes.add(adjudicated["source_sha256"].upper())
        if len(hashes) != 1:
            return None
        sha = hashes.pop()
        if not path.is_file():
            rel = self.by_hash.get(sha)
            if not rel:
                return None
            path = self.root / rel
        if self.digest(path) != sha:
            return None
        src_id = str(src.get("source_id", "")).removeprefix("distilled:")
        if src_id.startswith("src_") and src_id != "src_" + hashlib.sha256(sha.encode()).hexdigest()[:20]:
            return None
        return rel, sha, locator

    def checked_derivation(self, record, m, review):
        derive = m.get("derivation") or {}
        inputs = derive.get("input_measurement_ids", [])
        protocol = self.protocols.get(m["source_location"].get("related_protocol_fact_id"), {})
        if not (derive.get("operation") == "divide_by_two_once" and derive.get("factor") == 0.5
                and derive.get("applied") is True and len(inputs) == 1 and inputs[0] in self.measurements
                and review and protocol.get("source_sha256") == review["source_sha256"]):
            return False
        rid, parent = self.measurements[inputs[0]]
        fields = protocol.get("structured_fields", {})
        valid = (rid == record["experimental_record_id"] and parent["property"] == "symmetric_pair_ASR"
                 and parent["unit"] == m["unit"] and isclose(parent["value"] / 2, m["value"])
                 and parent["test_context"].get("test_temperature_c") == m["test_context"].get("test_temperature_c")
                 and self.locate(parent) == self.locate(m)
                 and fields.get("asr_normalization", {}).get("required_electrode_count_factor") == 0.5
                 and fields.get("impedance_semantics", {}).get("classification") == "cathode_polarization")
        if valid:
            review["conditions"]["method"] = fields["test_context"]["summary_cn"]
            review["derivation"] = {**derive, "protocol_fact_id": protocol["fact_id"]}
        return valid


def source_gap(m):
    """Only accept explicit source-review wording; empty fields are inconclusive."""
    if m["quality"]["verification_status"] not in {"human_verified", "agent_verified_original", "historical_verified_adjudication"}:
        return None
    if m["property"] in {"ASR", "Rp", "ASRp", "symmetric_pair_ASR"}:
        note = str(m["test_context"].get("normalization_basis") or "")
        if re.search(r"divide.by.two not stated|prior normalization not explicit|prior divide.by.two not explicit|是否除以2未明确|除2口径未明确", note, re.I):
            return {"field": "single_electrode_normalization", "review_text": note}
    text = str(m.get("value") or "") + " " + str((m.get("evidence") or {}).get("figure_or_table_caption") or "")
    phrases = {"electrode_or_material_porosity": ("porosity_percentage_or_sample_value",
               r"(?:未报告|未给出)(?:阴极层孔隙率|百分比孔隙率|孔隙率百分数)|未单列其独立数值"),
               "electronic_conductivity": ("individual_value", r"未单列x=1的精确点值"),
               "chromium_and_so2_tolerance": ("SO2_exposure", r"未测试SO2|SO2未测试")}
    if m["property"] in phrases:
        field, pattern = phrases[m["property"]]
        if re.search(pattern, text):
            return {"field": field, "review_text": text.strip()}
    return None


def recovery_review(m, record, formula, location, target, facts):
    ctx = m.get("test_context") or {}
    evidence = m.get("evidence") or {}
    rel, sha, page = location
    method = ctx.get("test_method")
    if method in {"material property measurement", "not reported"}:
        method = None
    fields = {"temperature_c": ctx.get("test_temperature_c"), "atmosphere": ctx.get("atmosphere"),
              "method": method, "cell": ctx.get("cell_configuration"), "electrolyte": ctx.get("electrolyte"),
              "oxygen_partial_pressure": ctx.get("oxygen_partial_pressure"), "specimen": ctx.get("electrode_type")}
    if fields["cell"] == "single_cell_or_symmetric_full_cell_as_reported":
        fields["cell"] = None
    if target in {"kchem", "Dchem"} and not fields["oxygen_partial_pressure"]:
        step = re.search(r"pO2由[\d.]+降至[\d.]+ atm", str(method))
        if step:
            fields["oxygen_partial_pressure"] = step.group()
    if target == "peak_power_density" and not re.search(r"\bH2\b|hydrogen", str(fields["atmosphere"]), re.I):
        fields["fuel"] = None
    elif target == "peak_power_density":
        fields["fuel"] = fields["atmosphere"]
    interval = m.get("temperature_interval_c") or (ctx.get("all_reported_conditions") or {}).get("temperature_range_c")
    if isinstance(interval, list) and len(interval) == 2:
        fields["interval_low_c"], fields["interval_high_c"] = interval
    if target == "reported_cathode_rp":
        fields["normalization"] = ctx.get("normalization_basis")
        if not (fields["normalization"] == "single-electrode ASR = reported two-interface ASR / 2"):
            fields["normalization"] = None
    basis = (evidence.get("exact_original_sentence") or evidence.get("evidence_summary")
             or evidence.get("human_verified_summary_cn") or m["source_location"].get("human_verified_locator")
             or evidence.get("figure_or_table_caption") or (m["value"] if isinstance(m["value"], str) else None))
    if not basis:
        return None
    # The master measurement itself is an independently addressable, verified record.
    # Keep its namespace distinct from corpus candidate IDs.
    return {"master_record_id": record["experimental_record_id"], "master_measurement_id": m["evidence_id"],
            "fact_ids": sorted(facts), "source_path": rel, "source_sha256": sha, "page": page,
            "raw_property": m["property"], "property": target, "formula": formula, "raw_value": m["value"],
            "raw_unit": m["unit"], "unit": m["unit"], "sample_id": m["evidence_id"],
            "conditions": fields, "basis": basis, "reviewer": m["quality"]["verification_status"]}
