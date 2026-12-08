"""Journey packs: steps land on the line where he talks about them, in story order; waiting and
unmentioned steps are skipped. Run: python3 tests/journey_selftest.py  (from clips/)"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clipengine import journey  # noqa: E402

lines = ["Okay so here is how it happened.",
         "I asked it to map the best camera placements in a ten by ten room with the lights and the desk.",
         "That was day one.",
         "Then the studio moved from the upstairs bedroom down to the basement.",
         "The basement has a low ceiling and a furnace that never turns off.",
         "Honestly I did not know what to think.",
         "And then the neon sign, pastor builds apps, stacked, apps in orange.",
         "And that is the room."]
sents = [{"id": i, "s": i * 6.0, "e": i * 6.0 + 5.0, "text": t} for i, t in enumerate(lines)]
pack = {"episode": "t", "steps": [
    {"n": 1, "id": "map", "label": "THE ASK", "cue": "map ten by ten room camera placement lights desk", "screens": []},
    {"n": 2, "id": "price", "label": "THE PRICE", "cue": "price cost dollars", "screens": []},
    {"n": 3, "id": "neon", "label": "THE SIGN", "cue": "neon sign pastor builds apps stacked orange", "screens": []},
    {"n": 4, "id": "basement", "label": "THE PIVOT", "cue": "basement bedroom moved studio upstairs", "screens": []},
    {"n": 5, "id": "later", "label": "LATER", "cue": "furnace low ceiling", "status": "waiting", "screens": []}]}
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "journey.json"
    p.write_text(json.dumps(pack))
    pk = journey.load_pack(p)
    m = journey.match(pk, sents)
    got = [(x["step"]["id"], x["sentence"]) for x in m]
    print(got)
    assert got[0] == ("map", 1), got
    assert ("price", 1) not in got and all(g[0] != "price" for g in got), "unmentioned step placed"
    assert all(g[0] != "later" for g in got), "waiting step placed"
    # in story order: neon (step 3) at line 6 means basement (step 4) can't come before it
    ids = [g[0] for g in got]
    assert ids == ["map", "neon"] or ids == ["map", "basement"], ids
    ins = journey.plan_inserts(pk, sents, set(), lambda t: t, Path(d), log=lambda *a: None)
    assert all(b["s"] >= a["e"] for a, b in zip(ins, ins[1:])), "inserts overlap"
    out = Path(d) / "s.mp4"
    journey.render_step(pk["steps"][0] | {"question": ["map my room"], "answer": "Here is your map.",
                                          "decision": "Desk centered."}, 3.0, out)
    assert out.stat().st_size > 10000
print("journey selftest ok")
