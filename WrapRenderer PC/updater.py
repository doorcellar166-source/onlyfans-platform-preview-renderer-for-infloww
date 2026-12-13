"""
Wrap Renderer auto-updater (stdlib only; the same file ships in the PC and Mac folders).

At launch, wrap_renderer.py calls check_and_install() on a background thread. It:
  1. reads version.json from this folder (release.sh writes it into each release zip),
  2. asks the GitHub API for the latest release of the repo named in version.json,
  3. if that release is newer, downloads this build's zip (asset named in version.json),
     checks its SHA-256 (when GitHub gives one) and its contents,
  4. swaps the new files into this folder, version.json last, rolling back if any step fails.
The running copy keeps using the code it already loaded; the new version starts on the next
launch, or straight away when the user clicks Restart (wrap_renderer.App.restart).

No version.json = a git checkout / developer copy: the updater does nothing, so it can never
overwrite work in progress. Settings live outside this folder (data_dir), so updates keep them.
Files dropped from a release are left in place (harmless); new and changed files are written.

Callers: wrap_renderer.App.check_for_update (install), wrap_renderer.main (relaunch_args).
"""
import hashlib
import json
import os
import shutil
import sys
import urllib.request
import zipfile

APP_DIR = os.path.dirname(os.path.abspath(__file__))
VERSION_FILE = "version.json"
STAGE_DIR = os.path.join(APP_DIR, ".update")   # same disk as the app, so os.replace is a rename
REQUIRED = {"wrap_renderer.py", "renderer.html", VERSION_FILE}
MAX_ZIP_BYTES = 50 * 1024 * 1024
USER_AGENT = "WrapRenderer-updater"


def installed():
    """The installed build's {"version", "repo", "asset"}, or None for a developer copy."""
    try:
        with open(os.path.join(APP_DIR, VERSION_FILE), encoding="utf-8") as f:
            info = json.load(f)
    except (OSError, ValueError):
        return None
    if all(isinstance(info.get(k), str) and info[k] for k in ("version", "repo", "asset")):
        return info
    return None


def version_tuple(s):
    """'v1.10.2' -> (1, 10, 2). Non-numeric parts count as 0, so odd tags never crash a comparison."""
    out = []
    for part in str(s).strip().lstrip("vV").split("."):
        digits = ""
        for ch in part:
            if not ch.isdigit():
                break
            digits += ch
        out.append(int(digits or 0))
    return tuple(out)


def _open(url, accept=None, timeout=20):
    headers = {"User-Agent": USER_AGENT}
    if accept:
        headers["Accept"] = accept
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)


def latest_release(info):
    """The newer release for this build, or None if this one is current.
    Returns {"version", "url", "sha256", "notes"}."""
    with _open(f"https://api.github.com/repos/{info['repo']}/releases/latest",
               accept="application/vnd.github+json") as r:
        rel = json.load(r)
    tag = rel.get("tag_name") or ""
    if version_tuple(tag) <= version_tuple(info["version"]):
        return None
    asset = next((a for a in rel.get("assets") or [] if a.get("name") == info["asset"]), None)
    if not asset or not asset.get("browser_download_url"):
        return None
    digest = asset.get("digest") or ""          # "sha256:<hex>" on current GitHub; may be missing
    return {"version": tag.lstrip("vV"), "url": asset["browser_download_url"],
            "sha256": digest[7:].lower() if digest.startswith("sha256:") else "",
            "notes": _notes(rel.get("body") or "")}


def _notes(body):
    """Release notes without release.sh's "**Download:** ..." paragraph (shown as the page's tooltip)."""
    paras = body.replace("\r\n", "\n").split("\n\n")
    return "\n\n".join(p for p in paras if not p.lstrip().startswith("**Download:**")).strip()


def _download(url, path, sha256):
    h = hashlib.sha256()
    size = 0
    with _open(url, timeout=60) as r, open(path, "wb") as out:
        while True:
            chunk = r.read(64 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_ZIP_BYTES:
                raise ValueError("update download is too large")
            h.update(chunk)
            out.write(chunk)
    if sha256 and h.hexdigest() != sha256:
        raise ValueError("update download failed its checksum")


def _extract(zip_path, dest, expect):
    """Unpack the release zip's single top folder into dest. Returns the relative paths written.
    Refuses zips that don't look like a Wrap Renderer build for this channel and version."""
    with zipfile.ZipFile(zip_path) as z:
        entries = [i for i in z.infolist() if not i.is_dir()]
        tops = {i.filename.split("/", 1)[0] for i in entries}
        if len(tops) != 1:
            raise ValueError("unexpected update layout")
        top = tops.pop() + "/"
        files = []
        for i in entries:
            rel = i.filename[len(top):]
            parts = rel.split("/")
            if not rel or rel.startswith("/") or ":" in rel or "\\" in rel or ".." in parts:
                raise ValueError("unsafe path in update: " + i.filename)
            files.append((i, rel))
        rels = {rel for _, rel in files}
        if not REQUIRED <= rels:
            raise ValueError("update is missing files")
        new_info = json.loads(z.read(top + VERSION_FILE).decode("utf-8"))
        if new_info.get("version") != expect["version"] or new_info.get("asset") != expect["asset"]:
            raise ValueError("update version.json does not match the release")
        for i, rel in files:
            target = os.path.join(dest, *rel.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(i) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
            mode = (i.external_attr >> 16) & 0o777    # keeps the Mac .command launcher executable
            if mode and os.name != "nt":
                os.chmod(target, mode)
    return sorted(rels, key=lambda r: r == VERSION_FILE)   # version.json goes in last


def _swap_in(new_dir, rels, backup_dir):
    """Move each new file over the installed one. Any failure puts every touched file back."""
    done = []
    try:
        for rel in rels:
            dst = os.path.join(APP_DIR, *rel.split("/"))
            bak = os.path.join(backup_dir, *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            had = os.path.exists(dst)
            if had:
                os.makedirs(os.path.dirname(bak), exist_ok=True)
                os.replace(dst, bak)
            done.append((dst, bak, had))
            os.replace(os.path.join(new_dir, *rel.split("/")), dst)
    except Exception:
        for dst, bak, had in reversed(done):
            try:
                if had:
                    os.replace(bak, dst)
                elif os.path.exists(dst):
                    os.remove(dst)
            except OSError:
                pass
        raise


def check_and_install():
    """Install a newer release if there is one. Returns {"version", "notes"} when it installed,
    None when there's nothing to do. Raises on network/file errors (caller logs and carries on)."""
    info = installed()
    if not info:
        return None
    rel = latest_release(info)
    if not rel:
        return None
    shutil.rmtree(STAGE_DIR, ignore_errors=True)   # leftovers from an interrupted run
    os.makedirs(STAGE_DIR)
    try:
        zip_path = os.path.join(STAGE_DIR, "update.zip")
        _download(rel["url"], zip_path, rel["sha256"])
        new_dir = os.path.join(STAGE_DIR, "new")
        rels = _extract(zip_path, new_dir, {"version": rel["version"], "asset": info["asset"]})
        _swap_in(new_dir, rels, os.path.join(STAGE_DIR, "old"))
    finally:
        shutil.rmtree(STAGE_DIR, ignore_errors=True)
    return {"version": rel["version"], "notes": rel["notes"]}


def relaunch_args():
    """Command that starts this app again; --restarted makes it wait for the old copy to exit."""
    return [sys.executable, os.path.join(APP_DIR, "wrap_renderer.py"), "--restarted"]
