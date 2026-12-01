"""Local HTTP rehearsal helpers for the three classroom stations."""
import argparse
from contextlib import ExitStack
from http.client import HTTPConnection
from pathlib import Path
import signal
from tempfile import TemporaryDirectory
from threading import Event, Thread

from issue.teacher_http import make_teacher_server
from plot.plotter_http import make_plot_server
from service import json_text, json_value, path_id
from tests.support import Classroom, stroke


class Stations:
    def __init__(self, teacher_port=0):
        self.ports = {"source": 0, "destination": 0, "teacher": teacher_port}
        self.running = {}

    def __enter__(self):
        with ExitStack() as stack:
            self.directory = Path(stack.enter_context(TemporaryDirectory(prefix="plot-handoff-")))
            for name in self.ports:
                stack.callback(self.stop, name)
                self.start(name)
            self.stack = stack.pop_all()
        return self

    def __exit__(self, *error):
        return self.stack.__exit__(*error)

    def url(self, name):
        return f"http://127.0.0.1:{self.ports[name]}"

    def start(self, name):
        port = self.ports[name]
        if name in self.running:
            raise ValueError(f"{name} is already running")
        db_path = self.directory / f"{name}.sqlite3"
        if name == "teacher":
            server = make_teacher_server(db_path, port, self.url("source"), "evening")
        else:
            server = make_plot_server(db_path, port, self.url("teacher"))
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        try:
            worker.start()
        except BaseException:
            server.server_close()
            raise
        self.running[name] = server, worker
        self.ports[name] = server.server_port
        if name == "teacher":
            for plot in ("source", "destination"):
                if plot in self.running:
                    self.running[plot][0].peer_url = self.url("teacher")

    def stop(self, name):
        instance = self.running.pop(name, None)
        if instance is not None:
            Classroom._stop(*instance)

    def request(self, name, path, data=None, *, discard=False):
        connection = HTTPConnection("127.0.0.1", self.ports[name], timeout=5)
        try:
            if data is None:
                connection.request("GET", path)
            else:
                connection.request("POST", path, json_text(data).encode("utf-8"),
                                   {"Content-Type": "application/json"})
            with connection.getresponse() as response:
                return response.status, None if discard else json_value(response.read())
        finally:
            connection.close()

    def expect(self, name, path, data=None, *, status=200):
        actual, value = self.request(name, path, data)
        if actual != status:
            raise AssertionError(f"{name} {path}: expected {status}, got {actual}: {value}")
        return value


def begin_sample(stations, variant="separate"):
    a = stroke("A", start=(0, 0), end=(2, 0))
    b = {
        "separate": stroke("B", start=(0, 2), end=(2, 2)),
        "prerequisite": stroke("B", start=(0, 2), end=(2, 2), requires=("A",)),
        "touch": stroke("B", start=(2, 0), end=(2, 2)),
    }[variant]
    paper = {"paper_id": "lesson", "width": 10, "height": 8, "orientation": "landscape"}
    stations.expect("teacher", "/sheets", paper)
    draft = stations.expect("teacher", "/previews", {"paper_id": "lesson", "strokes": [a, b]})
    release = stations.expect("teacher", "/releases", {"draft_id": draft["draft_id"]})
    ticket = stations.expect("teacher", "/tickets", {
        "ticket_id": "T", "paper_id": "lesson", "release_id": release["release_id"],
    })
    task = stations.expect("source", "/pickups", {"paper_id": "lesson", "ticket": ticket})
    task_id = task["task_id"]
    stations.expect("source", "/strokes", {"task_id": task_id, "attempt_id": "old-a", "stroke_id": "A"})
    return {"task_id": task_id, "ticket": ticket,
            "unloaded": {"task_id": task_id, "handoff_id": "H", "detach_id": "unloaded-lesson"}}


def smoke():
    with Stations() as stations:
        sample = begin_sample(stations)
        task_id = sample["task_id"]
        task_path = "/tasks/" + path_id(task_id)
        stations.expect("destination", task_path, status=404)
        stations.stop("source")
        stations.start("source")
        if stations.expect("source", task_path)["in_flight_attempt_id"] != "old-a":
            raise AssertionError("source did not recover its pending stroke")
        first = stations.expect("source", "/outcomes", {"attempt_id": "old-a", "outcome": "inked"})["receipt"]
        stations.expect("source", "/strokes", {"task_id": task_id, "attempt_id": "draw-b", "stroke_id": "B"})
        second = stations.expect("source", "/outcomes", {"attempt_id": "draw-b", "outcome": "inked"})["receipt"]
        sealed = stations.expect("teacher", "/deliveries", {"delivery_id": "D", "ticket_id": "T"})
        if sealed["receipts"] != [first, second] or stations.expect("teacher", "/deliveries/D") != sealed:
            raise AssertionError("ordinary delivery differs from the actual first receipts")
        print(json_text({"paper_id": sealed["paper_id"], "receipts": sealed["receipts"]}))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Rehearse with three separate classroom databases")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("smoke")
    serve = commands.add_parser("serve")
    serve.add_argument("--host", choices=("127.0.0.1",), required=True)
    serve.add_argument("--port", type=int, required=True)
    args = parser.parse_args(argv)
    if args.command == "smoke":
        smoke()
        return 0
    stopped = Event()
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    with Stations(teacher_port=args.port) as stations:
        stations.expect("teacher", "/sheets", {
            "paper_id": "handoff-ready", "width": 2, "height": 2, "orientation": "landscape",
        })
        print(json_text({name: stations.url(name) for name in stations.ports}), flush=True)
        try:
            stopped.wait()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
