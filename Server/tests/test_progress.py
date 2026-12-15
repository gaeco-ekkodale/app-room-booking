# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""The progress board and the SignalR hub /hubs/progress."""

import json

from fastapi.testclient import TestClient

from app.main import app
from app.progress import ProgressBoard
from app.routers.progress import SEPARATOR, hub


def test_board_sums_the_topics_of_a_stream():
    board = ProgressBoard()

    board.topic("graph", "t1", 10, 30, True)
    board.topic("graph", "t2", 5, 5, False)

    (graph,) = board.snapshot()
    assert (graph["pending"], graph["applied"], graph["rereading"]) == (20, 15, True)

    board.forget_topic("graph", "t1")
    (graph,) = board.snapshot()
    assert (graph["pending"], graph["applied"], graph["rereading"]) == (0, 5, False)


def test_an_unchanged_stream_does_not_wake_the_hub():
    board = ProgressBoard()
    board.set("floorPlans", pending=1)
    board.changed.clear()

    board.set("floorPlans", pending=1)

    assert not board.changed.is_set()


def test_hub_negotiates_and_sends_the_streams_on_connecting():
    hub.progress.set("ifcFiles", pending=2, applied=7)
    with TestClient(app) as client:
        negotiated = client.post("/hubs/progress/negotiate?negotiateVersion=1").json()
        assert negotiated["availableTransports"][0]["transport"] == "WebSockets"

        with client.websocket_connect(f"/hubs/progress?id={negotiated['connectionToken']}") as ws:
            ws.send_text(json.dumps({"protocol": "json", "version": 1}) + SEPARATOR)
            assert ws.receive_text() == "{}" + SEPARATOR
            message = json.loads(ws.receive_text().rstrip(SEPARATOR))

    assert message["type"] == 1 and message["target"] == "ProgressChanged"
    streams = {s["source"]: s for s in message["arguments"][0]}
    assert (streams["ifcFiles"]["pending"], streams["ifcFiles"]["applied"]) == (2, 7)
