"""Independent exact assertions for the seven public development tasks.

Does not import target scripts. Not a judge of document prose or LLM ability.
"""
import copy
import re


def name(value):
    # Only the simple identifier subset in the public development corpus.
    # Unknown syntax is kept as-is so it cannot silently become an expected name.
    pattern = r'(?:"([A-Za-z_][A-Za-z_0-9]*)"|`([A-Za-z_][A-Za-z_0-9]*)`|\[([A-Za-z_][A-Za-z_0-9]*)\]|([A-Za-z_][A-Za-z_0-9]*))'
    parts = re.fullmatch(pattern + r'(?:\s*\.\s*' + pattern + r')?', value)
    if not parts:
        return value
    groups = parts.groups()
    first = next(x for x in groups[:4] if x is not None)
    second = next((x for x in groups[4:] if x is not None), None)
    return first + ("." + second if second is not None else "")


def summarize(model):
    tables, identities, errors = {}, {}, []
    for entity in model.get("entities", []):
        table = name(entity["name"])
        if table in tables:
            errors.append("duplicate table " + table)
        identities[entity["id"]] = table
        columns = {}
        for column in entity.get("columns", []):
            cname = name(column["name"])
            if cname in columns:
                errors.append("duplicate column " + table + "." + cname)
            columns[cname] = [column.get("type"), column.get("nullable"),
                              ",".join(sorted(filter(None, (column.get("key") or "").split(","))))]
        tables[table] = columns
    relations = []
    for relation in model.get("relations", []):
        if relation.get("from") not in identities or relation.get("to") not in identities:
            errors.append("unresolved relation")
        relations.append([identities.get(relation.get("from"), "?"),
                          identities.get(relation.get("to"), "?"), name(relation.get("via") or "")])
    return {"tables": tables, "relations": sorted(relations)}, errors


def score(artifact, expected):
    if not isinstance(artifact.get("model"), dict):
        return {"score": 0, "problems": ["no extracted model"]}
    actual, errors = summarize(artifact["model"])
    for key in ("tables", "relations"):
        if actual[key] != expected[key]:
            errors.append(key + " differ from required final schema")
    if artifact.get("extract_returncode") != 0:
        errors.append("extractor failed")
    if artifact.get("source_unchanged") is not True:
        errors.append("source checkout changed")
    return {"score": 0 if errors else 100, "problems": errors, "actual": actual}


def calibration(expected):
    entities, relations = [], []
    ids = {table: f"E-{index:03d}" for index, table in enumerate(expected["tables"], 1)}
    for table, cols in expected["tables"].items():
        entities.append({"id": ids[table], "name": table,
                         "columns": [{"name": col, "type": definition[0], "nullable": definition[1], "key": definition[2]}
                                     for col, definition in cols.items()]})
    for index, (source, target, via) in enumerate(expected["relations"], 1):
        relations.append({"id": f"K-{index:03d}", "from": ids[source], "to": ids[target], "via": via})
    correct = {"model": {"entities": entities, "relations": relations}, "extract_returncode": 0, "source_unchanged": True}
    missing = copy.deepcopy(correct)
    missing["model"]["entities"].pop()
    damaged = copy.deepcopy(correct)
    damaged["source_unchanged"] = False
    results = {"known_correct": score(correct, expected)["score"],
               "known_missing_table": score(missing, expected)["score"],
               "known_modified_source": score(damaged, expected)["score"]}
    if results != {"known_correct": 100, "known_missing_table": 0, "known_modified_source": 0}:
        raise AssertionError(results)
    return results
