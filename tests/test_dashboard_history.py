from NILM_Project.frontend.history import (
    MAX_HISTORY_POINTS,
    append_history_point,
    trim_history,
)


def test_trim_history_keeps_latest_points():
    history = [{"point": index} for index in range(MAX_HISTORY_POINTS + 2)]

    trim_history(history)

    assert len(history) == MAX_HISTORY_POINTS
    assert history[0]["point"] == 2
    assert history[-1]["point"] == MAX_HISTORY_POINTS + 1


def test_append_history_point_discards_oldest_point():
    history = [{"point": index} for index in range(MAX_HISTORY_POINTS)]

    append_history_point(history, {"point": MAX_HISTORY_POINTS})

    assert len(history) == MAX_HISTORY_POINTS
    assert history[0]["point"] == 1
    assert history[-1]["point"] == MAX_HISTORY_POINTS
