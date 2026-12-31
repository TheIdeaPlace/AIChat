"""Throwaway: what 0.6.9 saved, read and changed by the trial build, then read by 0.6.9 again.

    python rollback_trial.py seed|try|back|again <results folder>     (run in the tree of the version meant)
"""
import dataclasses
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())
from thechatplace import __version__, agents, favorites, groups, hidden, own_store, platform_paths, prompts, speech, titles

stage, out = sys.argv[1], Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
data = platform_paths.app_data_dir()
print(f"== {stage}: The Chat Place {__version__}, {data}")
IDS = {p: f"00000000-0000-4000-8000-00000000000{n}" for n, p in enumerate(("claude", "codex", "copilot", "codex-api", "x"), 1)}
MUSE = "019b0000-0000-7000-8000-000000000001"


def everything():
    store = own_store.OwnSessionStore()
    chats = {f"{s.provider}:{s.cli_session_id}": dataclasses.asdict(s)
             for p in own_store.PROVIDERS for s in store.all(p)}
    talk = agents.AgentConversationStore()
    fav = favorites.FavoritesStore()
    settings = speech.SpeechSettings.load()
    problems = [getattr(s, "load_error", "") for s in (store, talk, fav)]
    return {"chats": chats,
            "talks": {c.conversation_id: [c.title, [m.identity for m in c.members]] for c in talk.all()},
            "groups": {n: groups.GroupStore().members(n) for n in groups.GroupStore().names()},
            "titles": {k: titles.TitleStore().get(k) for k in ("desk-1", "own:" + IDS["claude"])},
            "hidden": sorted(hidden.HiddenStore().keys()),
            "prompts": prompts.PromptStore().names(),
            "favorites": sorted(c.chat_key for c in fav.chats()),
            "settings": {k: v for k, v in dataclasses.asdict(settings).items()},
            "problems": [str(p) for p in problems if p]}


def dump(name, value):
    (out / f"{name}.json").write_text(json.dumps(value, indent=1, default=list), encoding="utf-8")


def read(name):
    value = json.loads((out / f"{name}.json").read_text(encoding="utf-8"))
    assert all(value[part] for part in ("chats", "talks", "groups", "titles", "hidden", "prompts", "favorites", "settings")), value
    print("compared:", {k: len(v) for k, v in value.items()})
    return value


def same(before, after, what):
    before, after = (json.loads(json.dumps(x, default=list)) for x in (before, after))
    bad = 0
    for part in before:
        if part == "problems":
            continue
        for key in before[part] if isinstance(before[part], dict) else [None]:
            a = before[part] if key is None else before[part][key]
            b = after[part] if key is None else after[part].get(key, "MISSING")
            if isinstance(a, dict) and isinstance(b, dict):
                lost = {k: (v, b.get(k)) for k, v in a.items() if b.get(k, "MISSING") != v}
                if lost:
                    bad += 1
                    print(f"DIFFERENT {what} {part} {key}: {lost}")
            elif isinstance(a, list) and isinstance(b, list):
                if [x for x in a if x not in b]:
                    bad += 1
                    print(f"DIFFERENT {what} {part} {key}: {a} -> {b}")
            elif a != b:
                bad += 1
                print(f"DIFFERENT {what} {part} {key}: {a!r} -> {b!r}")
    if after["problems"]:
        bad += 1
        print("PROBLEMS", after["problems"])
    print(f"{'PASS' if not bad else 'FAIL'}  {what}")
    return bad


bad = 0
folder = str(Path.home())
if stage == "seed":
    store = own_store.OwnSessionStore()
    for p in ("claude", "codex", "copilot", "codex-api"):
        more = {"claude": {"model": "claude-opus-4-8"}, "codex-api": {"billing": "api"},
                "codex": {"provider_options": {"model": "gpt-5", "sandbox": "workspace-write", "extra_roots": [folder]}}}
        made = own_store.OwnSession(IDS[p], f"My {p} chat", folder, provider=p, started=True, **more.get(p, {}))
        try:
            store.add(made)
        except ValueError as error:
            read_as = own_store._session_from_dict(dataclasses.asdict(made))
            raise SystemExit(f"{p}: {error} {made} read as {read_as}")
    for more_id, name in (("00000000-0000-4000-8000-0000000000b1", "Second Claude"), ("00000000-0000-4000-8000-0000000000b2", "Third Claude")):
        store.add(own_store.OwnSession(more_id, name, folder, started=True))
    store.start_topic(IDS["claude"], "00000000-0000-4000-8000-0000000000aa", "Second topic")
    current = "00000000-0000-4000-8000-0000000000aa"
    talk = agents.AgentConversationStore()
    talk.add(agents.AgentConversation("00000000000000000000000000000001", "Two agents", [
        agents.Member("claude", current, "Claude"), agents.Member("codex", IDS["codex"], "Codex")]))
    talk.add(agents.AgentConversation("00000000000000000000000000000002", "With Copilot", [
        agents.Member("claude", "00000000-0000-4000-8000-0000000000b1", "Claude"), agents.Member("copilot", IDS["copilot"], "Copilot")]))
    g = groups.GroupStore(); g.create("Work"); g.add("Work", "codex:" + IDS["codex"]); g.add("Work", "desk-1")
    t = titles.TitleStore(); t.set("desk-1", "My own name")
    hidden.HiddenStore().hide("desk-2")
    prompts.PromptStore().add("Kept prompt", "Say hello.")
    fav = favorites.FavoritesStore()
    for s in store.all("codex") + store.all("claude"):
        fav.set_chat(s.to_info(), True)
    settings = speech.SpeechSettings.load()
    settings.copilot_enabled, settings.codex_enabled, settings.new_session_provider = True, True, "codex"
    settings.save()
    dump("069", everything())
elif stage == "try":
    now = everything()
    bad += same(read("069"), now, "the build reads all that 0.6.9 saved")
    store = own_store.OwnSessionStore()
    store.add(own_store.OwnSession(MUSE, "My Muse chat", folder, provider="muse", started=True,
                                   provider_options={"muse_profile": ":ask-me"}))
    codex = store.get(IDS["codex"], "codex")
    store.update(codex.cli_session_id, provider="codex", unread=True)
    talk = agents.AgentConversationStore()
    talk.add(agents.AgentConversation("00000000000000000000000000000003", "With Muse", [
        agents.Member("claude", "00000000-0000-4000-8000-0000000000b2", "Claude"), agents.Member("muse", MUSE, "Muse Code")]))
    g = groups.GroupStore(); g.add("Work", "muse:" + MUSE)
    hidden.HiddenStore().hide("muse:hidden-one")
    titles.TitleStore().set("muse:other", "A Muse chat's name")
    fav = favorites.FavoritesStore(); fav.set_chat(store.get(MUSE, "muse").to_info(), True)
    settings = speech.SpeechSettings.load()
    settings.muse_enabled, settings.new_session_provider = True, "muse"
    settings.codex_remember_model, settings.codex_last_model, settings.codex_read_only = True, "gpt-x", True
    settings.save()
    dump("trial", everything())
elif stage == "back":
    now, before = everything(), read("069")
    before["chats"]["codex:" + IDS["codex"]]["unread"] = True
    before["settings"]["new_session_provider"] = now["settings"]["new_session_provider"]
    print("New Session opens on", now["settings"]["new_session_provider"])
    bad += same(before, now, "0.6.9 reads everything of its own afterwards")
    print("muse in 0.6.9:", [k for k in now["chats"] if "muse" in k], now["groups"], now["favorites"], now["hidden"], list(now["talks"]))
    # and saves over it, as an ordinary day would
    store = own_store.OwnSessionStore(); store.update(IDS["codex"], provider="codex", title="Renamed in 0.6.9")
    groups.GroupStore().create("Made in 0.6.9"); titles.TitleStore().set("desk-3", "x"); hidden.HiddenStore().hide("desk-4")
    talk = agents.AgentConversationStore(); one = talk.get("00000000000000000000000000000001"); one.title = "Two agents again"; talk.put(one)
    fav = favorites.FavoritesStore(); fav.set_chat(store.get(IDS["copilot"], "copilot").to_info(), True)
    speech.SpeechSettings.load().save()
elif stage == "again":
    now, before = everything(), read("trial")
    before["chats"]["codex:" + IDS["codex"]]["title"] = "Renamed in 0.6.9"
    before["talks"]["00000000000000000000000000000001"][0] = "Two agents again"
    for name in ("muse_enabled", "muse_git_openssl", "codex_remember_model", "codex_last_model", "codex_last_effort", "codex_read_only", "new_session_provider"):
        if name in before["settings"] and before["settings"][name] != now["settings"][name]:
            print(f"setting lost by 0.6.9 saving: {name}: {before['settings'][name]} -> {now['settings'][name]}")
            before["settings"][name] = now["settings"][name]
    bad += same(before, now, "back in the build, nothing of Muse Code's was lost")
for path in sorted(data.rglob("*")):
    if path.is_file():
        print("   ", path.relative_to(data), path.stat().st_size)
sys.exit(bool(bad))
