import json
import os
import re

from bundle import QUESTS_DIR

_QUEST_ID_RE = re.compile(r"^[0-9]+$")


def get_quest_map(questid):
    quest_str = str(questid)
    if not _QUEST_ID_RE.fullmatch(quest_str):
        return ("", 404)
    file = os.path.join(QUESTS_DIR, f"{quest_str}.json")
    if not os.path.exists(file):
        return ("", 404)
    with open(file, "r", encoding="utf-8") as fh:
        d = json.load(fh)
    return (d, 200)
