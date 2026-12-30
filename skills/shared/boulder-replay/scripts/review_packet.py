"""Bind independent reviews to a local Git branch and the exact proposed PR text.

Read only. The caller verifies reviewer identity, authorization, destination and CI.
No credentials, private permission files, network access or publishing here.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args])


def read_json(raw):
    def unique(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError("Duplicate JSON key")
        return data

    data = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def packet(pr):
    """Include intermediate changes even if a later commit removed them."""
    if set(pr) != {"title", "body"} or not all(
            isinstance(v, str) and v.strip() for v in pr.values()):
        raise ValueError("Provide a nonempty PR title and body")
    branch = git("symbolic-ref", "--short", "HEAD").decode().strip()
    base = git("rev-parse", "--verify", "refs/remotes/origin/main^{commit}").decode().strip()
    head = git("rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    if branch == "main" or base == head or git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Use a clean topic branch with committed changes")
    git("merge-base", "--is-ancestor", base, head)
    history = git("-c", "core.quotePath=false", "log", "--reverse", "--topo-order",
                  "--format=raw", "--encoding=none", "--no-color", "--no-decorate",
                  "--no-show-signature", "--no-notes", "--no-renames", "--no-textconv",
                  "--no-ext-diff", "--no-relative", "--ignore-submodules=none", "--diff-merges=first-parent",
                  "--raw", "--no-abbrev", "--numstat", "--full-index", "-p", f"{base}..{head}")
    if not history or b"\0" in history or b"\n-\t-\t" in history:
        raise ValueError("Cannot review empty or binary history as text")
    # Raw diff records start with :oldmode newmode. A link is not its target.
    for line in history.splitlines():
        if line.startswith(b":") and any(mode not in (b"000000", b"100644", b"100755")
                                       for mode in line[1:].split()[:2]):
            raise ValueError("Only regular files can be reviewed")
    metadata = json.dumps(dict(base=base, head=head, branch=branch, pr=pr),
                          ensure_ascii=False, sort_keys=True, indent=2)
    data = metadata + "\n\n" + history.decode("utf-8")
    return sha256(data.encode()).hexdigest(), data


def verify(digest, folder):
    """Check every result, not just three favorable ones. IDs are not authentication."""
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Expected a review directory, not a link")
    sessions = set()
    for path in folder.iterdir():
        if path.is_symlink() or not path.is_file():
            raise ValueError("Unexpected review entry")
        response = read_json(path.read_bytes())
        session = response.get("session_id")
        if (not isinstance(session, str) or not session.strip()
                or session.strip().casefold() in sessions or response.get("is_error") is not False):
            raise ValueError("Missing, failed or repeated reviewer session")
        vote = read_json(response["result"])
        if (set(vote) != {"packet", "privacy", "verdict", "review"}
                or vote["packet"] != digest or vote["privacy"] != "clear"
                or vote["verdict"] != "pass" or not isinstance(vote["review"], str)
                or not vote["review"].strip()):
            raise ValueError("Incomplete, stale or non-unanimous review")
        sessions.add(session.strip().casefold())
    if len(sessions) < 3:
        raise ValueError("Need at least three independent reviews")
    return len(sessions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "verify"))
    parser.add_argument("pr", type=Path)
    parser.add_argument("results", nargs="?", type=Path)
    args = parser.parse_args()
    if (args.action == "verify") != (args.results is not None):
        parser.error("Supply a results directory only for verify")
    try:
        if args.pr.is_symlink() or not args.pr.is_file():
            raise ValueError("Expected a regular PR text file")
        digest, text = packet(read_json(args.pr.read_bytes()))
        if args.action == "prepare":
            print(f"SHA256 {digest}\n{text}", end="")
        else:
            count = verify(digest, args.results)
            print(f"{count} matching reviews (consistency only): {digest}")
    except (ValueError, TypeError, KeyError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Review blocked: {error}\n")


if __name__ == "__main__":
    main()
