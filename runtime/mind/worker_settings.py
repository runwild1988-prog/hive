"""Each PC lists its own checking jobs, with their rooms, addresses and thresholds, in workers.json."""
import json
import os
from pathlib import Path

PATH = Path(os.environ.get('HIVEDOT_WORKERS', Path(__file__).with_name('workers.json')))
# Nothing is built in: a PC without workers.json has no checking jobs.
DEFAULTS = {}


def saved():
    try:
        data = json.loads(PATH.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def names():
    return list(saved())


def load(name):
    value = saved().get(name, {})
    return {**DEFAULTS.get(name, {}), **(value if isinstance(value, dict) else {})}
