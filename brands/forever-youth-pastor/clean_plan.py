"""Copy a publish plan, taking out every line that mentions Pastor Builds Apps (links, pitch segment)."""
import json, re, sys

PBA = re.compile(r"pastorbuildsapps|pastor builds apps|pastorwhobuildsapps|pitch an app|\bPBA\b", re.I)


def clean(v):
    if isinstance(v, str):
        return re.sub(r"\n{3,}", "\n\n", "\n".join(l for l in v.split("\n") if not PBA.search(l))).strip()
    if isinstance(v, list):
        return [clean(x) for x in v if not (isinstance(x, str) and PBA.search(x))]
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    return v


src, dst = sys.argv[1:3]
json.dump(clean(json.load(open(src))), open(dst, "w"), indent=1)
