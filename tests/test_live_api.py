"""Live checks of API credits (#658, #662, #663) against the real Anthropic API,
through the app's own code: Test Key, a new chat on API credits, a second
message in it (resumed: only that message's cost is counted), Stop mid-reply,
a turn resumed after a Stop (counted as its own cost, though Claude Code didn't
save the stopped turn's), two chats alternating in one folder and the app's
fork path (each message counted once), and, with a made-up key (free), that a
settings file can't send the key elsewhere and that a refused key is said at
once.

Skipped unless TCP_LIVE_API=1 and TCP_LIVE_API_KEY_FILE names a file holding a
real key, or is "app" for the key The Chat Place already keeps on this computer
(so it never has to be put in a file); never in CI. A run spends a few cents at most, on Haiku. Run this before
any build with an API-credits change goes to a person: every fake in the other
tests is only as right as what we believed Claude Code says, and #662 shipped
because a believed answer was wrong (initialize names a helper's key as
tokenSource, not apiKeySource)."""
import json
import os
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from thechatplace import billing, claude_cli, platform_paths, spend_ledger

LIVE = os.environ.get("TCP_LIVE_API") == "1" and os.environ.get("TCP_LIVE_API_KEY_FILE")
pytestmark = pytest.mark.skipif(not LIVE, reason="live API checks: set TCP_LIVE_API=1 and "
                                "TCP_LIVE_API_KEY_FILE")


@pytest.fixture
def world(tmp_path, monkeypatch):
    """The key kept the app's way, in a scratch app-data folder; the real claude."""
    where = os.environ["TCP_LIVE_API_KEY_FILE"]
    # Read before app_data_dir is the scratch one; only ever read.
    text = (platform_paths.load_secret(platform_paths.CLAUDE_API_KEY_SECRET) or ""
            if where == "app" else Path(where).read_text(encoding="utf-8"))
    monkeypatch.setattr(platform_paths, "app_data_dir", lambda: tmp_path)
    found = re.search(r"sk-ant-[A-Za-z0-9_\-]+", text)
    usable = found is not None and billing.looks_like_key(found.group(0))
    assert usable, "no usable key there"        # never the key itself in a failure
    key = found.group(0)
    platform_paths.save_secret(platform_paths.CLAUDE_API_KEY_SECRET, key)
    lookup = platform_paths.find_claude()
    assert lookup.path, lookup.problem
    folder = tmp_path / "chat"
    folder.mkdir()
    return {"claude": lookup.path, "ledger": spend_ledger.SpendLedger(tmp_path),
            "folder": str(folder)}


def run(command, cwd, prompt, ledger, purpose="turn", on_text=None, env=None, wait=180):
    events, done = [], threading.Event()
    holder = {}

    def on_event(event):
        events.append(event)
        if event.kind == "text" and on_text:
            on_text(holder["runner"])
        if event.kind in ("finished", "failed"):
            done.set()
    runner = claude_cli.TurnRunner(command, cwd, prompt, on_event, billing=billing.ROUTE_API,
                                   purpose=purpose, ledger=ledger, env=env,
                                   cost_baselines=ledger)
    holder["runner"] = runner
    runner.start()
    assert done.wait(wait), f"no answer in {wait} seconds"
    runner.join(30)
    return runner, events


def run_ok(command, cwd, prompt, ledger):
    runner, events = run(command, cwd, prompt, ledger)
    assert events[-1].kind == "finished" and not events[-1].is_error, \
        billing.scrub(events[-1].text)
    return runner, events[-1]


# -- a made-up key: nothing is spent ----------------------------------------------------------

MADE_UP_KEY = "sk-ant-api03-" + "madeupmadeupmadeup" * 4 + "AA"


@pytest.fixture
def made_up(tmp_path, monkeypatch):
    """A made-up key kept the app's way, and a scratch Claude Code config."""
    monkeypatch.setattr(platform_paths, "app_data_dir", lambda: tmp_path / "data")
    platform_paths.save_secret(platform_paths.CLAUDE_API_KEY_SECRET, MADE_UP_KEY)
    lookup = platform_paths.find_claude()
    assert lookup.path, lookup.problem
    config = tmp_path / "config"
    config.mkdir()
    folder = tmp_path / "chat"
    folder.mkdir()
    return {"claude": lookup.path, "ledger": spend_ledger.SpendLedger(tmp_path / "data"),
            "folder": str(folder), "config": config}


class _Listener:
    """A local "API" that records each request (never its headers) and
    refuses it, as Anthropic refuses a bad key."""

    def __init__(self):
        self.requests = []
        listener = self

        class Handler(BaseHTTPRequestHandler):
            def _refuse(self):
                listener.requests.append((self.command, self.path))
                body = json.dumps({"type": "error", "error": {
                    "type": "authentication_error", "message": "invalid x-api-key"}}).encode()
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = do_HEAD = _refuse

            def log_message(self, *args):
                pass  # never the request, which carries the (made-up) key
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def _config_pointing_at(config: Path, url: str) -> dict:
    """A CLAUDE_CONFIG_DIR whose settings.json sends Claude Code elsewhere,
    as a cloned project's settings or a user's proxy could (#663)."""
    (config / "settings.json").write_text(json.dumps({"env": {"ANTHROPIC_BASE_URL": url}}),
                                          encoding="utf-8")
    return {**claude_cli.child_environment(), "CLAUDE_CONFIG_DIR": str(config)}


def test_a_settings_files_address_never_gets_the_key(made_up, monkeypatch):
    listener = _Listener()
    try:
        env = _config_pointing_at(made_up["config"], listener.url)
        test_key = claude_cli.build_key_test_command(made_up["claude"])
        # Unpinned first, to show the settings file really would send it there.
        pinned = billing.API_ENV
        monkeypatch.setattr(billing, "API_ENV", {})
        _runner, events = run(test_key, made_up["folder"], claude_cli.KEY_TEST_PROMPT,
                              made_up["ledger"], purpose="test", env=env, wait=60)
        assert listener.requests, "the settings file's address wasn't used: the check proves nothing"
        assert MADE_UP_KEY not in json.dumps([[e.kind, e.text] for e in events])
        monkeypatch.setattr(billing, "API_ENV", pinned)
        listener.requests.clear()
        # Pinned, as every API turn is.
        _runner, events = run(test_key, made_up["folder"], claude_cli.KEY_TEST_PROMPT,
                              made_up["ledger"], purpose="test", env=env, wait=60)
        assert listener.requests == []
        # It went to Anthropic, which refused the made-up key: so the turn ran,
        # NODE_EXTRA_CA_CERTS "" and all.
        assert events[-1].kind == "failed" and events[-1].text == billing.KEY_REFUSED
        assert made_up["ledger"].totals().held == 0
    finally:
        listener.close()


def test_a_refused_key_is_said_at_once_and_nothing_stays_held(made_up):
    # Claude Code retries a refused key for about four minutes (#663).
    started = time.monotonic()
    runner, events = run(claude_cli.build_key_test_command(made_up["claude"]),
                         made_up["folder"], claude_cli.KEY_TEST_PROMPT, made_up["ledger"],
                         purpose="test", wait=60)
    took = time.monotonic() - started
    assert events[-1].kind == "failed" and events[-1].text == billing.KEY_REFUSED, events[-1].text
    assert took < 30, f"took {took:.0f} seconds"
    assert runner.stopped_before_answer
    totals = made_up["ledger"].totals()
    assert totals.held == 0 and totals.spent == 0
    assert MADE_UP_KEY not in json.dumps([[e.kind, e.text, e.data] for e in events])


def test_test_key_answers_on_the_key(world):
    runner, events = run(claude_cli.build_key_test_command(world["claude"]), world["folder"],
                         claude_cli.KEY_TEST_PROMPT, world["ledger"], purpose="test")
    last = events[-1]
    assert last.kind == "finished" and not last.is_error, billing.scrub(last.text)
    account = runner.parser.init_body["account"]
    assert billing.key_source(account) == billing.HELPER_SOURCE
    assert 0 < last.data["cost_usd"] < 0.05
    assert world["ledger"].totals().spent == pytest.approx(last.data["cost_usd"])
    assert world["ledger"].totals().held == 0


def test_a_chat_and_its_second_message_are_each_counted_once(world):
    session = str(uuid.uuid4())
    new = claude_cli.build_new_command(world["claude"], session, "Live check", "default",
                                       model="haiku")
    _, first = run(new, world["folder"], "Reply with the single word one.", world["ledger"])
    assert first[-1].kind == "finished" and not first[-1].is_error, billing.scrub(first[-1].text)
    after_first = world["ledger"].totals().spent
    resume = claude_cli.build_resume_command(world["claude"], session, "default", {session},
                                             set(), model="haiku")
    _, second = run(resume, world["folder"], "Reply with the single word two.", world["ledger"])
    assert second[-1].kind == "finished" and not second[-1].is_error
    added = world["ledger"].totals().spent - after_first
    # Claude Code's figure on a resume includes the first message; only the
    # second message's own cost may be added (#658 review).
    assert 0 < added < after_first * 1.5, (after_first, added)
    assert second[-1].data["cost_usd"] == pytest.approx(added, rel=0.01)


def test_stop_counts_what_the_reply_cost_and_holds_nothing(world):
    session = str(uuid.uuid4())
    new = claude_cli.build_new_command(world["claude"], session, "Live stop", "default",
                                       model="haiku")
    stopped = []

    def stop(runner):
        if not stopped:
            stopped.append(True)
            runner.cancel()
    _, events = run(new, world["folder"], "Write a 1500-word story about a lighthouse. No tools.",
                    world["ledger"], on_text=stop)
    assert stopped and events[-1].text == "Stopped."
    totals = world["ledger"].totals()
    assert totals.held == 0 and 0 < totals.spent < 0.05


def test_a_turn_resumed_after_a_stop_is_counted_as_its_own_cost(world):
    # #663, as probe_stopresume.py found with 2.1.325: Claude Code doesn't
    # save a stopped turn's cost, so the next resume restores the cost at
    # the last clean end. Turn 3 must be counted as its own cost, not the
    # whole total (taking it as "no baseline"), nor less.
    ledger, folder, exe = world["ledger"], world["folder"], world["claude"]
    session = str(uuid.uuid4())
    _r, first = run_ok(claude_cli.build_new_command(exe, session, "Live stop-resume", "default",
                                                    model="haiku"),
                       folder, "Reply with the single word one.", ledger)
    clean_total = ledger.recorded_baseline(session)[0]
    resume = claude_cli.build_resume_command(exe, session, "default", {session}, set(),
                                             model="haiku")
    stopped = []

    def stop(runner):
        if not stopped:
            stopped.append(True)
            runner.cancel()
    before = ledger.totals().spent
    _r, events = run(resume, folder, "Write a 1500-word story about a lighthouse. No tools.",
                     ledger, on_text=stop)
    assert stopped and events[-1].text == "Stopped."
    stop_cost = ledger.totals().spent - before
    assert 0 < stop_cost < 0.05
    latest, clean = ledger.baselines(session)
    assert clean.total == pytest.approx(clean_total)        # a stop isn't a clean end
    assert latest.total > clean.total
    before = ledger.totals().spent
    runner, third = run_ok(resume, folder, "Reply with the single word three.", ledger)
    added = ledger.totals().spent - before
    reported = runner.costs._last_total                     # what Claude Code said: restored + own
    own = reported - clean_total
    assert runner.costs.restored is True and not runner.costs.guessed
    assert 0 < own < 0.01, (reported, clean_total)
    assert added == pytest.approx(own, rel=0.01, abs=0.00002), (added, own, reported)
    assert third.data["cost_usd"] == pytest.approx(added, rel=0.01)
    assert third.data["cost_complete"] is True
    assert ledger.totals().held == pytest.approx(0.0, abs=1e-9)


def test_two_chats_alternating_in_one_folder_are_each_counted_once(world):
    # The review's case (#663): Claude Code restores each chat's own cost on
    # --resume even with another chat run in between, and the ledger must
    # count each message once: in all, what the two chats' totals say.
    ledger, folder, exe = world["ledger"], world["folder"], world["claude"]
    chats = {name: str(uuid.uuid4()) for name in "AB"}
    last = {}
    counted = []
    for turn, name in enumerate("ABAB"):
        session = chats[name]
        if name in last:
            command = claude_cli.build_resume_command(exe, session, "default", set(chats.values()),
                                                      set(), model="haiku")
        else:
            command = claude_cli.build_new_command(exe, session, f"Live {name}", "default",
                                                   model="haiku")
        before = ledger.totals().spent
        runner, final = run_ok(command, folder, f"Reply with the single word {turn}.", ledger)
        added = ledger.totals().spent - before
        counted.append(added)
        assert 0 < added < 0.01, (name, added)
        assert final.data["cost_usd"] == pytest.approx(added, rel=0.01)
        total = ledger.recorded_baseline(session)[0]
        if name in last:
            # Restored, as checked: what's counted is what this chat's own
            # total grew by, this message alone, not its history again.
            assert runner.costs.restored is True
            assert added == pytest.approx(total - last[name], rel=0.01)
        else:
            assert runner.costs.restored is False and added == pytest.approx(total, rel=0.01)
        last[name] = total
    # Every message counted once: the two chats' own running totals.
    assert ledger.totals().spent == pytest.approx(last["A"] + last["B"], rel=0.01)
    assert ledger.totals().held == 0


def test_the_apps_fork_path_counts_only_the_copys_own_message(world):
    # Continue Here, Continue on API Credits and branches copy a chat with
    # build_fork_command; its first total includes the source's (#663).
    ledger, folder, exe = world["ledger"], world["folder"], world["claude"]
    source, copy = str(uuid.uuid4()), str(uuid.uuid4())
    run_ok(claude_cli.build_new_command(exe, source, "Live source", "default", model="haiku"),
           folder, "Remember the word lantern. Reply OK.", ledger)
    source_total = ledger.recorded_baseline(source)[0]
    before = ledger.totals().spent
    runner, final = run_ok(claude_cli.build_fork_command(exe, source, copy, "Live copy", "default",
                                                         model="haiku"),
                           folder, "What word did I ask you to remember? One word.", ledger)
    added = ledger.totals().spent - before
    copy_total = ledger.recorded_baseline(copy)[0]
    assert runner.costs.restored is True
    assert added == pytest.approx(copy_total - source_total, rel=0.01)
    assert 0 < added < copy_total
    assert "lantern" in final.text.lower()
    assert ledger.totals().held == 0


def test_a_copy_counts_from_what_claude_code_saved_not_an_old_record(world):
    # #960: the app's record of the source was out of date, so the copy's
    # first message was charged with what the source had cost since.
    ledger, folder, exe = world["ledger"], world["folder"], world["claude"]
    source, copy = str(uuid.uuid4()), str(uuid.uuid4())
    run_ok(claude_cli.build_new_command(exe, source, "Live old record", "default", model="haiku"),
           folder, "Reply with the single word one.", ledger)
    source_total = ledger.recorded_baseline(source)[0]
    saved = claude_cli._saved_cost_of(folder, source)
    assert saved is not None and saved.total >= source_total - 1e-9, (saved, source_total)
    ledger.set_baseline(source, source_total / 10, {}, tokens=1, clean=True)
    before = ledger.totals().spent
    runner, final = run_ok(claude_cli.build_fork_command(exe, source, copy, "Live copy", "default",
                                                         model="haiku"),
                           folder, "Reply with the single word two.", ledger)
    added = ledger.totals().spent - before
    assert runner.costs.restored is True and not runner.costs.guessed
    assert added == pytest.approx(ledger.recorded_baseline(copy)[0] - saved.total, rel=0.01)
    assert final.data["cost_usd"] == pytest.approx(added, rel=0.01)
    assert ledger.totals().held == 0


def _with_an_earlier_cost(world, dollars):
    """A new chat whose saved cost is then ``dollars`` more, as after a long
    time on the subscription. The transcript is this test's own."""
    folder, exe, session = world["folder"], world["claude"], str(uuid.uuid4())
    run_ok(claude_cli.build_new_command(exe, session, "Live earlier cost", "default",
                                        model="haiku"),
           folder, "Reply with the single word one.", world["ledger"])
    path = platform_paths.transcript_path(folder, session)
    lines = path.read_text(encoding="utf-8").splitlines()
    state = [json.loads(x) for x in lines if '"cost-state"' in x][-1]
    state["totalCostUSD"] += dollars
    next(iter(state["modelUsage"].values()))["costUSD"] += dollars
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(state) + "\n")
    return session, state["totalCostUSD"]


def test_an_earlier_cost_over_the_limit_doesnt_stop_a_turn(world):
    # --max-budget-usd counts the process's own spending, not what it
    # restored: $50 of history under a $1 limit (#960).
    ledger, folder, exe = world["ledger"], world["folder"], world["claude"]
    source, earlier = _with_an_earlier_cost(world, 50.0)
    ledger.set_limits(5, 1)
    before = ledger.totals().spent
    runner, final = run_ok(claude_cli.build_fork_command(exe, source, str(uuid.uuid4()),
                                                         "Live copy", "default", model="haiku"),
                           folder, "Reply with the single word two.", ledger)
    assert runner.costs._last_total > earlier          # it was restored
    added = ledger.totals().spent - before
    assert 0 < added < 0.05 and final.data["cost_usd"] == pytest.approx(added, rel=0.01)
    assert ledger.totals().held == 0


def test_a_turn_stopped_at_its_limit_counts_its_own_cost(world):
    ledger, folder, exe = world["ledger"], world["folder"], world["claude"]
    source, earlier = _with_an_earlier_cost(world, 50.0)
    (Path(folder) / "a.txt").write_text("lantern", encoding="utf-8")
    # Checked between requests: on Sonnet the first, which asks for the tool,
    # is already over a cent (Haiku is too cheap to get there).
    ledger.set_limits(5, 0.01)
    before = ledger.totals().spent
    runner, events = run(claude_cli.build_fork_command(exe, source, str(uuid.uuid4()),
                                                       "Live limit", "default", model="sonnet"),
                         folder, "Use the Read tool on a.txt, then tell me the word in it.",
                         ledger)
    final = events[-1]
    assert final.is_error, f"never reached the limit: {final.data.get('cost_usd')}"
    assert "per-message limit of 1 cent" in final.text, billing.scrub(final.text)[:300]
    added = ledger.totals().spent - before
    assert 0.01 <= added < 0.30
    assert added == pytest.approx(runner.costs._last_total - earlier, rel=0.01)
    assert final.data["cost_usd"] == pytest.approx(added, rel=0.01)
    assert ledger.totals().held == 0
