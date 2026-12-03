"""Maintain Gujarati batches for the Apple string catalogs."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
BATCHES = ROOT / "Tools/i18n/gu"
LOCALE = "gu"
LIMIT = 200
FORMAT = re.compile(
    r"%%|%(?:(\d+)\$)?(\d*\$?#?@\w+@|[-+#0 ']*"
    r"(?:\d+|\*)?(?:\.(?:\d+|\*))?(?:hh|ll|[hlqztjL])?[diouxXfFeEgGaAcCsSp@])"
)


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON field {key!r}")
        obj[key] = value
    return obj


def load(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def save(path, data):
    output = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if not path.exists() or path.read_bytes() != output.encode():
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_bytes(output.encode())
        temporary.replace(path)


def units(node, path=()):
    if "stringUnit" in node:
        yield path, node["stringUnit"]["value"]
    else:
        for field in ("variations", "plural", "device", "substitutions"):
            children = node.get(field)
            if children:
                yield from units(children, (*path, field))
        for name, child in node.items():
            if isinstance(child, dict) and name not in (
                "variations", "plural", "device", "substitutions"
            ):
                yield from units(child, (*path, name))


def unit_at(node, path):
    for component in path:
        node = node[component]
    return node["stringUnit"]


def placeholders(value):
    arguments = Counter()
    index = 1
    for match in FORMAT.finditer(value):
        if match[0] == "%%":
            arguments[(0, "%%")] += 1
        else:
            arguments[(int(match[1] or index), match[2])] += 1
            if not match[1]:
                index += 1
    return arguments


def source_rows(catalogs):
    for filename, catalog in catalogs.items():
        for key, entry in catalog["strings"].items():
            if not key or entry.get("shouldTranslate") is False:
                continue
            if entry.get("extractionState") == "stale":
                continue
            english = entry.get("localizations", {}).get(catalog["sourceLanguage"])
            leaves = list(units(english)) if english else [((), key)]
            for path, source in leaves:
                yield (filename, key, path), source


def read_batches(sources):
    rows = {}
    batches = {}
    for filename in sorted(BATCHES.glob("batch-*.json")):
        batch = load(filename)
        if not isinstance(batch, list) or not 1 <= len(batch) <= LIMIT:
            raise ValueError(f"{filename.name}: expected 1 to {LIMIT} rows")
        batches[filename.name] = batch
        for row in batch:
            if not isinstance(row, dict) or set(row) != {
                "catalog", "key", "path", "source", "gu"
            } or not all(isinstance(row[field], str) for field in ("catalog", "key", "source")) or not isinstance(row["path"], list) or not all(
                isinstance(part, str) for part in row["path"]
            ):
                raise ValueError(f"{filename.name}: malformed row")
            identity = (row["catalog"], row["key"], tuple(row["path"]))
            if identity in rows:
                raise ValueError(f"{filename.name}: duplicate row {identity!r}")
            if identity not in sources or row["source"] != sources[identity]:
                raise ValueError(f"{filename.name}: source changed for {identity!r}")
            translated = row["gu"]
            if translated is not None and (
                not isinstance(translated, str) or not translated.strip()
                or re.search(r"[\u0ae6-\u0aef\ufffd]", translated)
                or placeholders(translated) != placeholders(row["source"])
            ):
                raise ValueError(f"{filename.name}: invalid Gujarati for {identity!r}")
            rows[identity] = row
    return rows, batches


def write_catalog(filename, catalog, keys):
    path = ROOT / filename
    original = path.read_bytes().decode()
    decoder = json.JSONDecoder()
    edits = []
    for match in re.finditer(r'(?m)^[ 	]*("(?:[^"\\]|\\.)*")\s*:\s*(?=\{)', original):
        key = json.loads(match[1])
        if key not in keys:
            continue
        start = match.end()
        entry, end = decoder.raw_decode(original, start)
        updated = catalog["strings"][key]
        remainder = dict(updated["localizations"])
        remainder.pop(LOCALE)
        previous = dict(entry.get("localizations", {}))
        previous.pop(LOCALE, None)
        if remainder != previous:
            continue
        edits.append((start, end, json.dumps(updated, ensure_ascii=False)))
    if len(edits) != len(keys):
        raise ValueError(f"Could not locate all modified entries in {filename}")
    fragments = []
    offset = 0
    for start, end, updated in edits:
        fragments.extend((original[offset:start], updated))
        offset = end
    fragments.append(original[offset:])
    output = "".join(fragments)
    if json.loads(output, object_pairs_hook=unique) != catalog:
        raise ValueError(f"Merged catalog verification failed for {filename}")
    temporary = path.with_suffix(".xcstrings.tmp")
    temporary.write_bytes(output.encode())
    temporary.replace(path)


def merge(catalogs, rows):
    # Merge a plural/device entry only when every English leaf has a translation.
    groups = {}
    for (filename, key, path), row in rows.items():
        groups.setdefault((filename, key), {})[path] = row["gu"]
    modified = {}
    for (filename, key), leaves in groups.items():
        if any(value is None for value in leaves.values()):
            continue
        catalog = catalogs[filename]
        entry = catalog["strings"][key]
        localizations = entry.setdefault("localizations", {})
        english = localizations.get(catalog["sourceLanguage"])
        translated = json.loads(json.dumps(english)) if english else {"stringUnit": {}}
        for path, value in leaves.items():
            unit_at(translated, path).update(state="translated", value=value)
        if localizations.get(LOCALE) != translated:
            localizations[LOCALE] = translated
            modified.setdefault(filename, set()).add(key)
    for filename in sorted(modified):
        write_catalog(filename, catalogs[filename], modified[filename])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("seed", "validate", "merge"))
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    catalogs = {
        path.relative_to(ROOT).as_posix(): load(path)
        for subtree in ("Strand", "Packages/StrandDesign/Sources", "NOOPWatch", "NOOPWatchComplications")
        for path in sorted((ROOT / subtree).rglob("*.xcstrings"))
    }
    if not catalogs:
        raise ValueError("No Apple string catalogs found")
    sources = dict(source_rows(catalogs))
    rows, batches = read_batches(sources)
    untracked = sources.keys() - rows.keys()
    if args.action == "seed":
        pending = [
            {"catalog": filename, "key": key, "path": list(path), "source": source, "gu": None}
            for (filename, key, path), source in sources.items()
            if (filename, key, path) in untracked
        ]
        next_batch = max((int(Path(name).stem.split("-")[1]) for name in batches), default=0) + 1
        for index in range(0, len(pending), LIMIT):
            save(BATCHES / f"batch-{next_batch:03}.json", pending[index:index + LIMIT])
            next_batch += 1
        rows, batches = read_batches(sources)
        untracked = sources.keys() - rows.keys()
    if untracked:
        raise ValueError(f"{len(untracked)} source strings are untracked. Run seed.")
    translated = sum(row["gu"] is not None for row in rows.values())
    completed = [name for name, batch in batches.items() if all(row["gu"] for row in batch)]
    missing = len(sources) - translated
    progress = {
        "total_strings": len(sources),
        "translated_strings": translated,
        "missing_strings": missing,
        "coverage_percent": round(100 * translated / len(sources), 2),
        "completed_batches": completed,
        "remaining_batches": [name for name in batches if name not in completed],
        "validation": {"missing": missing, "placeholder_mismatches": 0, "duplicates": 0, "malformed": 0},
    }
    if args.action != "merge":
        save(BATCHES / "progress.json", progress)
    print(f"{translated}/{len(sources)} strings translated ({progress['coverage_percent']}%).")
    if args.require_complete and missing:
        return 1
    if args.action == "merge":
        merge(catalogs, rows)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
