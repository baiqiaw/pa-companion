"""Offline replay of the two bundled synthetic check cases from issue #2."""

import json
from pathlib import Path
import sys

from pa.replay import replay as replay_batch, score


def replay():
    return replay_batch(Path("examples/replay-data"), demo=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    result = replay()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(3 if "rejected" in result else 0)
