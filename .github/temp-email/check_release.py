"""Check the production version and upcoming database changes in Temp Email."""

import json
import os
import re
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

UPSTREAM = "dreamhunter2333/cloudflare_temp_email"
PRODUCTION_HOSTS = ("temp-email.952712.xyz", "cloudflare-temp-email-68n.pages.dev")
LAST_VERIFIED_VERSION = "v1.16.0"
TAG = re.compile(r"v([0-9]+)\.([0-9]+)\.([0-9]+)")


def version_parts(tag):
    match = TAG.fullmatch(tag) if isinstance(tag, str) else None
    if not match:
        raise RuntimeError("Expected a version in the form vMAJOR.MINOR.PATCH.")
    return tuple(map(int, match.groups()))


def report(message):
    print(message, flush=True)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as file:
            file.write(message + "\n\n")


def github(path):
    request = Request(
        f"https://api.github.com/repos/{UPSTREAM}/{path}",
        headers={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10"},
    )
    if token := os.environ.get("GH_TOKEN"):
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def production_version():
    for host in PRODUCTION_HOSTS:
        url = f"https://{host}/open_api/settings"
        request = Request(url, headers={"User-Agent": "Temp-Email-Deployment-Check/1.0"})
        try:
            with urlopen(request, timeout=20) as response:
                version = json.load(response)["version"]
        except HTTPError as error:
            if error.code != 403:
                raise
            report(f"`{host}` returned HTTP 403 to this runner.")
            continue
        version_parts(version)
        report(f"[Production reports `{version}`]({url}).")
        return version
    report(f"Comparing against the last independently verified version `{LAST_VERIFIED_VERSION}`.")
    return LAST_VERIFIED_VERSION


def check_history():
    subprocess.run(
        ["git", "fetch", "--quiet", "--no-tags", f"https://github.com/{UPSTREAM}.git", "refs/heads/main"],
        check=True,
        timeout=120,
    )
    result = subprocess.check_output(
        ["git", "rev-list", "--left-right", "--count", "HEAD...FETCH_HEAD"],
        text=True,
        timeout=20,
    )
    local, remote = result.split()
    report(f"Compared with upstream main, this repository has {local} local commits and lacks {remote} upstream commits.")


def run():
    check_history()
    production = production_version()
    release = github("releases/latest")
    target = release["tag_name"]
    target_version = version_parts(target)
    report(f"Latest upstream release is [`{target}`](https://github.com/{UPSTREAM}/releases/tag/{target}).")
    if version_parts(production) >= target_version:
        report("There is no newer upstream release for this production version.")
        return

    versions = f"{production}...{target}"
    comparison = github(f"compare/{versions}")
    files = [item["filename"] for item in comparison["files"] if item["filename"].startswith("db/")]
    report(f"[Production upgrade comparison](https://github.com/{UPSTREAM}/compare/{versions}).")
    if files:
        report("Review these database files before upgrading.")
        for filename in files:
            report(f"- `{filename}`")


if __name__ == "__main__":
    try:
        run()
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        report(f"Temp Email release check failed: {error}")
        sys.exit(1)
