"""A stand-in for the GitHub CLI (#154), for tests.

``api user/repos?...`` prints its page of FAKE_GH_REPOS (JSON) or fails with
FAKE_GH_FAIL. ``repo clone owner/name folder`` makes the folder as a git
repository whose origin is github.com/owner/name; FAKE_GH_MODE=hang starts it
and then waits, so a test can cancel it; FAKE_GH_MODE=fail fails.
"""
import json
import os
import subprocess
import sys
import time
from urllib.parse import parse_qs, urlsplit

args = sys.argv[1:]
mode = os.environ.get("FAKE_GH_MODE", "")
if args[:1] == ["api"] and args[1].startswith("user/repos?") and args[2] == "--jq":
    if os.environ.get("FAKE_GH_FAIL"):
        sys.stderr.write(os.environ["FAKE_GH_FAIL"] + "\n")
        sys.exit(1)
    query = {name: values[0] for name, values in parse_qs(urlsplit(args[1]).query).items()}
    if "organization_member" not in query["affiliation"].split(","):
        sys.exit("fake gh: organizations' repositories weren't asked for")
    size, page = int(query["per_page"]), int(query["page"])
    repos = json.loads(os.environ.get("FAKE_GH_REPOS", "[]"))
    print(json.dumps(repos[size * (page - 1):size * page]))
    sys.exit(0)
if args[:2] == ["repo", "clone"]:
    repo, folder = args[2], args[3]
    if mode == "fail":
        sys.stderr.write(f"GraphQL: Could not resolve to a Repository with the name '{repo}'.\n")
        sys.exit(1)
    os.makedirs(folder)
    subprocess.run(["git", "init", "-q", folder], check=True)
    subprocess.run(["git", "-C", folder, "remote", "add", "origin",
                    f"https://github.com/{repo}.git"], check=True)
    if mode == "hang":
        # As the real gh: git does the cloning, as a child process holding
        # the same output pipes, and git makes its pack files read-only.
        pack = os.path.join(folder, ".git", "objects", "pack", "pack-1.pack")
        with open(pack, "w") as handle:
            handle.write("pack")
        os.chmod(pack, 0o444)
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        time.sleep(60)
    sys.exit(0)
sys.stderr.write(f"fake gh: unknown command {args}\n")
sys.exit(2)
