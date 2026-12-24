#!/usr/bin/env python3
"""Reads mods.txt, checks every mod, writes site/repository.json (BONELAB's in-game list)
and site/mods.json (for the website). No dependencies.

  python3 build.py           build and update lock.json
  python3 build.py --check   check only, fail if any mod is broken
"""
import hashlib, io, json, os, re, sys, urllib.parse, urllib.request, zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
MAX_ZIP = 1024 * 1024 * 1024
TARGETS = {"quest": "oculus-quest", "pc": "pc"}
REQUIRED = ("name", "author", "game", "version")
PROGRAMS = (".dll", ".exe", ".so", ".apk", ".jar", ".bat", ".cmd", ".ps1", ".sh")


class BadMod(Exception):
    pass


def fetch(url, limit=2 * 1024 * 1024):
    headers = {"User-Agent": "modstash-build"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = "Bearer " + token
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
            data = r.read(limit + 1)
    except Exception as e:
        raise BadMod(f"couldn't download {url} ({e})")
    if len(data) > limit:
        raise BadMod(f"{url} is too big")
    return data


def as_json(data, what):
    try:
        out = json.loads(data.decode("utf-8-sig"))
    except ValueError as e:
        raise BadMod(f"{what} isn't valid JSON ({e})")
    if not isinstance(out, dict):
        raise BadMod(f"{what} should be a JSON object")
    return out


def resolve(repo, sha, value, field):
    """Relative paths are pinned to one commit. Full links must be https."""
    if value.startswith("https://"):
        return value
    if "://" in value or value.startswith("/") or ".." in value.split("/"):
        raise BadMod(f'"{field}" must be a path in the repo or an https link')
    return f"https://raw.githubusercontent.com/{repo}/{sha}/{urllib.parse.quote(value)}"


def open_zip(data):
    """Returns (zip, has_programs). Rejects broken or sneaky zips."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise BadMod("the zip is broken")
    names = [n.replace("\\", "/") for n in z.namelist()]
    if any(n.startswith("/") or ".." in n.split("/") for n in names):
        raise BadMod("the zip has unsafe file paths")
    return z, any(n.lower().endswith(PROGRAMS) for n in names)


def read_pallet(z):
    """BONELAB only: returns (barcode, version) from the pallet in the zip."""
    pallets = [n for n in z.namelist() if n.endswith("pallet.json")]
    if len(pallets) != 1:
        raise BadMod(f"expected 1 pallet.json in the zip, found {len(pallets)}")
    if z.getinfo(pallets[0]).file_size > 20 * 1024 * 1024:
        raise BadMod("pallet.json is too big")
    p = as_json(z.read(pallets[0]), "pallet.json")
    try:
        obj = p["objects"][str(p["root"]["ref"])]
        return str(obj["barcode"]), str(obj["version"])
    except (KeyError, TypeError):
        raise BadMod("couldn't read the barcode from pallet.json")


def load_mod(repo, lock):
    info = as_json(fetch(f"https://api.github.com/repos/{repo}/commits/HEAD"), "GitHub's reply")
    sha = info.get("sha", "")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise BadMod("couldn't find the latest commit")
    m = as_json(fetch(f"https://raw.githubusercontent.com/{repo}/{sha}/mod.json"), "mod.json")

    for k in REQUIRED:
        if not isinstance(m.get(k), str) or not m[k].strip():
            raise BadMod(f'mod.json is missing "{k}"')
    for k in ("description", "thumbnail", "barcode", "download", *TARGETS):
        if not isinstance(m.get(k, ""), str):
            raise BadMod(f'"{k}" should be text')

    is_bonelab = m["game"].strip().lower() == "bonelab"
    code_mod = m.get("type", "") == "code"
    if m.get("type", "") not in ("", "code"):
        raise BadMod('"type" can only be "code", or leave it out')
    # BONELAB code mods are plain downloads. Only SDK mods have pallets.
    bonelab = is_bonelab and not code_mod
    if bonelab and not m.get("barcode"):
        raise BadMod('BONELAB mods need a "barcode"')
    mod_id = m["barcode"] if bonelab else "repo:" + repo.lower()
    seen = lock.get(mod_id)
    if seen and seen["repo"].lower() != repo.lower():
        raise BadMod(f'barcode {mod_id} already belongs to {seen["repo"]}')

    downloads, hashes, runs_code = {}, {}, code_mod
    for key, target in (TARGETS if bonelab else {"download": "download"}).items():
        if not m.get(key):
            continue
        url = resolve(repo, sha, m[key], key)
        data = fetch(url, MAX_ZIP)
        z, programs = open_zip(data)
        runs_code = runs_code or programs
        if bonelab:
            if programs:
                raise BadMod('the zip has programs in it. If it is a code mod, add "type": "code"')
            barcode, version = read_pallet(z)
            if barcode != m["barcode"]:
                raise BadMod(f'mod.json says barcode "{m["barcode"]}" but the zip says "{barcode}"')
            if version != m["version"]:
                raise BadMod(f'mod.json says version {m["version"]} but the zip says {version}')
        hashes[key] = hashlib.sha256(data).hexdigest()
        old = (seen or {}).get("sha256", {}).get(key)
        if old and seen["version"] == m["version"] and old != hashes[key]:
            raise BadMod("the zip changed but the version didn't, bump the version")
        downloads[target] = url
    if not downloads:
        raise BadMod('mod.json needs a ' + ('"quest" or "pc"' if bonelab else '"download"') + " zip")

    entry = {"repo": repo, "version": m["version"], "sha256": hashes}
    return {
        "id": mod_id, "game": "BONELAB" if is_bonelab else m["game"].strip(), "runsCode": runs_code, "codeMod": code_mod,
        "barcode": m.get("barcode", ""), "title": m["name"], "author": m["author"],
        "version": m["version"], "description": m.get("description", ""),
        "thumbnailUrl": resolve(repo, sha, m["thumbnail"], "thumbnail") if m.get("thumbnail") else "",
        "repo": repo, "targets": downloads,
    }, entry


def repository(cfg, mods):
    """BONELAB's own repository format."""
    objects, refs, n = {}, [], 2
    for m in mods:
        mid, n = str(n), n + 1
        refs.append({"ref": mid, "type": "mod-listing#0"})
        targets = {}
        for target, url in m["targets"].items():
            tid, n = str(n), n + 1
            targets[target] = {"ref": tid, "type": "mod-target-downloadable#0"}
            objects[tid] = {"url": url, "isa": {"type": "mod-target-downloadable#0"}}
        listing = {k: m[k] for k in ("barcode", "title", "description", "author", "version", "thumbnailUrl")}
        objects[mid] = {**listing, "targets": targets, "isa": {"type": "mod-listing#0"}}
    objects["1"] = {"title": cfg["name"], "description": cfg["description"], "mods": refs, "isa": {"type": "mod-repo#0"}}
    return {"version": 2, "root": {"ref": "1", "type": "mod-repo#0"},
            "objects": dict(sorted(objects.items(), key=lambda kv: int(kv[0])))}


def write(path, data):
    with open(os.path.join(ROOT, path), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def main():
    check = "--check" in sys.argv
    cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
    lock = json.load(open(os.path.join(ROOT, "lock.json"), encoding="utf-8"))
    lines = [l.split("#")[0].strip() for l in open(os.path.join(ROOT, "mods.txt"), encoding="utf-8")]
    mods, bad = [], 0
    for repo in filter(None, lines):
        try:
            if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
                raise BadMod("should look like owner/repo")
            mod, entry = load_mod(repo, lock)
            if any(x["id"] == mod["id"] for x in mods):
                raise BadMod("this mod is listed twice")
            lock[mod["id"]] = entry
            mods.append(mod)
            print(f"John said yes:  {repo}  ({mod['title']} {mod['version']})")
        except BadMod as e:
            bad += 1
            print(f"John said no:   {repo}  {e}")
    if check:
        sys.exit(1 if bad else 0)
    write("site/repository.json", repository(cfg, [m for m in mods if m["game"] == "BONELAB" and not m["codeMod"]]))
    write("site/mods.json", {**cfg, "mods": mods})
    write("lock.json", lock)
    print(f"{len(mods)} mods listed, {bad} skipped")


if __name__ == "__main__":
    main()
