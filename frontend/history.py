MAX_HISTORY_POINTS = 500


def trim_history(history: list[dict]) -> None:
    if len(history) > MAX_HISTORY_POINTS:
        del history[:-MAX_HISTORY_POINTS]


def append_history_point(history: list[dict], entry: dict) -> None:
    history.append(entry)
    trim_history(history)
