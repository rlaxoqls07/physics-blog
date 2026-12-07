#!/usr/bin/env python3
"""Fill in the giscus discussion-category id in posts/_metadata.yml (CI only).

giscus needs the node id of the Discussions category that holds the comment
threads. Quarto 1.8 cannot look it up by name, and the id only exists once
Discussions is enabled on the repo, so CI resolves it here through the GitHub
GraphQL API (needs GITHUB_TOKEN with discussions: read).

If Discussions is off or the category is missing, comments are switched off
for this build so readers never see a broken widget. The file is only changed
in the CI checkout; nothing is committed.
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

import yaml

META = Path(__file__).resolve().parent.parent / "posts" / "_metadata.yml"


def graphql(query: str, variables: dict, token: str) -> dict:
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def main() -> int:
    meta = yaml.safe_load(META.read_text(encoding="utf-8"))
    giscus = (meta.get("comments") or {}).get("giscus")
    if not giscus:
        print("resolve_giscus: no giscus config, nothing to do")
        return 0
    if giscus.get("category-id"):
        print("resolve_giscus: category-id already set")
        return 0

    owner, name = giscus["repo"].split("/")
    token = os.environ.get("GITHUB_TOKEN", "")
    category_id = None
    reason = ""
    if not token:
        reason = "GITHUB_TOKEN not set"
    else:
        try:
            data = graphql(
                """query($owner: String!, $name: String!) {
                  repository(owner: $owner, name: $name) {
                    id
                    hasDiscussionsEnabled
                    discussionCategories(first: 50) { nodes { id name } }
                  }
                }""",
                {"owner": owner, "name": name},
                token,
            )
            repo = (data.get("data") or {}).get("repository")
            if not repo:
                reason = f"repository query failed: {data.get('errors')}"
            elif not repo["hasDiscussionsEnabled"]:
                reason = "Discussions is not enabled on the repository"
            else:
                giscus["repo-id"] = repo["id"]
                for cat in repo["discussionCategories"]["nodes"]:
                    if cat["name"] == giscus["category"]:
                        category_id = cat["id"]
                if not category_id:
                    reason = f"no Discussions category named {giscus['category']!r}"
        except Exception as exc:  # network or auth failure: never break the build
            reason = f"GraphQL request failed: {exc}"

    if category_id:
        giscus["category-id"] = category_id
        print(f"resolve_giscus: {giscus['category']} -> {category_id}")
    else:
        meta["comments"] = False
        print(f"::warning::Comments disabled for this build: {reason}")

    META.write_text(yaml.safe_dump(meta, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
