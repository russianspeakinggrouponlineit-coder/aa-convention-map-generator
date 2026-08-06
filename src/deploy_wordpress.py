from __future__ import annotations

import argparse
import base64
import getpass
import json
import mimetypes
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


DEFAULT_TEST_SITE = "https://tranquilhead.s2-tastewp.com"
DEFAULT_TEST_PAGE_SLUG = "sample-page"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0 Safari/537.36 AkronMapDeploy/1.0"
)


def auth_header(username: str, password: str) -> str:
    token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
    return f"Basic {token}"


def request_json(method: str, url: str, auth: str, data: dict | None = None) -> dict | list:
    body = None
    headers = {"Authorization": auth, "Accept": "application/json", "User-Agent": USER_AGENT}
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"WordPress API error {exc.code} for {url}: {details}") from exc


def delete_json(method: str, url: str, auth: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={"Authorization": auth, "Accept": "application/json", "User-Agent": USER_AGENT},
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"WordPress API error {exc.code} for {url}: {details}") from exc


def find_media_by_filename(site_url: str, auth: str, filename: str) -> list[dict]:
    search = Path(filename).stem
    query = urllib.parse.urlencode({"search": search, "per_page": 100})
    rows = request_json("GET", f"{site_url.rstrip('/')}/wp-json/wp/v2/media?{query}", auth)
    matches = []
    for row in rows:
        source_url = row.get("source_url", "")
        media_details = row.get("media_details") or {}
        wp_file = media_details.get("file", "")
        if source_url.endswith(f"/{filename}") or wp_file.endswith(filename):
            matches.append(row)
    return matches


def delete_existing_media(site_url: str, auth: str, filename: str) -> list[int]:
    deleted = []
    for item in find_media_by_filename(site_url, auth, filename):
        media_id = item["id"]
        delete_json("DELETE", f"{site_url.rstrip('/')}/wp-json/wp/v2/media/{media_id}?force=true", auth)
        deleted.append(media_id)
    return deleted


def upload_media(site_url: str, auth: str, path: Path) -> dict:
    content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    headers = {
        "Authorization": auth,
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
        "Content-Type": content_type,
        "Content-Disposition": f'attachment; filename="{path.name}"',
    }
    req = urllib.request.Request(
        f"{site_url.rstrip('/')}/wp-json/wp/v2/media",
        data=path.read_bytes(),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Media upload failed for {path}: {exc.code} {details}") from exc


def find_page(site_url: str, auth: str, slug: str) -> dict:
    query = urllib.parse.urlencode({"slug": slug, "context": "edit"})
    pages = request_json("GET", f"{site_url.rstrip('/')}/wp-json/wp/v2/pages?{query}", auth)
    if not pages:
        raise RuntimeError(f'Could not find WordPress page with slug "{slug}".')
    return pages[0]


def replace_asset_urls(html: str, image_url: str, pdf_url: str, config: dict) -> str:
    wordpress = config.get("wordpress", {})
    replacements = {
        wordpress.get("image_url", ""): image_url,
        wordpress.get("pdf_url", ""): pdf_url,
        "https://tranquilhead.s2-tastewp.com/wp-content/uploads/2026/06/akron-map1-annotated-1.jpeg": image_url,
        "https://tranquilhead.s2-tastewp.com/wp-content/uploads/2026/06/akron-map1-final-2026-v4.pdf": pdf_url,
        "https://russianspeakingaa.org/wp-content/uploads/2026/06/akron-map.jpeg": image_url,
        "https://russianspeakingaa.org/wp-content/uploads/2026/06/akron-map.pdf": pdf_url,
    }
    for old, new in replacements.items():
        if old:
            html = html.replace(old, new)
    return html


def load_config(path: Path) -> tuple[Path, dict]:
    project_root = path.resolve().parents[1] if path.parent.name == "config" else Path.cwd()
    return project_root, json.loads(path.read_text(encoding="utf-8"))


def run_generator(project_root: Path, config_path: Path) -> None:
    subprocess.run(
        [sys.executable, str(project_root / "src" / "generate_map.py"), "--config", str(config_path)],
        cwd=project_root,
        check=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Deploy generated Akron map files to a WordPress test page.")
    parser.add_argument("--config", default="config/akron.json", help="Path to generator config.")
    parser.add_argument("--site-url", default=DEFAULT_TEST_SITE, help="WordPress site URL.")
    parser.add_argument("--page-slug", default=DEFAULT_TEST_PAGE_SLUG, help="WordPress page slug to update.")
    parser.add_argument("--username", default=os.getenv("WP_TEST_USER"), help="WordPress username.")
    parser.add_argument(
        "--password",
        default=os.getenv("WP_TEST_APP_PASSWORD") or os.getenv("WP_TEST_PASSWORD"),
        help="WordPress Application Password. Prefer env var WP_TEST_APP_PASSWORD.",
    )
    parser.add_argument("--skip-generate", action="store_true", help="Upload existing dist files without regenerating.")
    parser.add_argument("--keep-existing-media", action="store_true", help="Do not delete existing akron-map media files before upload.")
    parser.add_argument("--dry-run", action="store_true", help="Generate and print what would happen, but do not upload.")
    args = parser.parse_args()

    config_path = Path(args.config)
    project_root, config = load_config(config_path)
    dist = project_root / config.get("output_dir", "dist")
    basename = config.get("output_basename", "akron-map")
    jpeg_path = dist / f"{basename}.jpeg"
    pdf_path = dist / f"{basename}.pdf"
    html_path = dist / "wordpress-embed.html"

    if not args.skip_generate:
        run_generator(project_root, config_path)

    for path in (jpeg_path, pdf_path, html_path):
        if not path.exists():
            raise FileNotFoundError(path)

    username = args.username or input("WordPress username: ").strip()
    password = args.password or getpass.getpass("WordPress Application Password: ")
    auth = auth_header(username, password)

    if args.dry_run:
        print(json.dumps({"dry_run": True, "site_url": args.site_url, "page_slug": args.page_slug, "files": [str(jpeg_path), str(pdf_path), str(html_path)]}, indent=2))
        return

    if not args.keep_existing_media:
        for path in (jpeg_path, pdf_path):
            deleted = delete_existing_media(args.site_url, auth, path.name)
            if deleted:
                print(f"Deleted existing {path.name}: media IDs {deleted}")
            else:
                print(f"No existing {path.name} found.")

    print(f"Uploading {jpeg_path.name}...")
    image = upload_media(args.site_url, auth, jpeg_path)
    print(f"Image URL: {image['source_url']}")

    print(f"Uploading {pdf_path.name}...")
    pdf = upload_media(args.site_url, auth, pdf_path)
    print(f"PDF URL: {pdf['source_url']}")

    page = find_page(args.site_url, auth, args.page_slug)
    html = replace_asset_urls(html_path.read_text(encoding="utf-8"), image["source_url"], pdf["source_url"], config)
    updated = request_json(
        "POST",
        f"{args.site_url.rstrip('/')}/wp-json/wp/v2/pages/{page['id']}",
        auth,
        {"content": html},
    )

    print(
        json.dumps(
            {
                "page_id": updated["id"],
                "page_link": updated.get("link"),
                "image_url": image["source_url"],
                "pdf_url": pdf["source_url"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
