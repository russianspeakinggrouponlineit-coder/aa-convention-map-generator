# Project Handoff

Last updated: 2026-08-06

Repository:

- GitHub: https://github.com/russianspeakinggrouponlineit-coder/aa-convention-map-generator
- Local path on the original computer: `C:\Users\vasil\Documents\Codex\2026-06-05\google-maps-1-34-pm-6\outputs\akron-map-generator`
- Branch: `main`
- Stable tag: `stable-2026-map`

Note: the filename is intentionally `project_hadof.md` because that was the requested handoff filename.

## What This Project Does

This project generates the Akron AA convention map from two inputs:

- a Google My Maps KML export;
- a saved base screenshot/image of the Akron area.

The generator creates:

- `dist/akron-map.jpeg` - annotated map image;
- `dist/akron-map.pdf` - clickable PDF;
- `dist/akron-map-places.json` - parsed places and map data;
- `dist/wordpress-embed.html` - Custom HTML block for WordPress;
- `dist/local-preview.html` - local browser preview.

`dist/` is generated output and should not be treated as the source of truth.

## Source Of Truth Files

- `src/generate_map.py` - main generator.
- `src/deploy_wordpress.py` - optional WordPress test deploy script.
- `config/akron.json` - event title, map bounds, labels, label offsets, marker offsets, address overrides, and WordPress URLs.
- `inputs/mymaps.kml` - Google My Maps export used by the generator.
- `inputs/base-map.jpeg` - saved base map image.
- `sample-output/` - tracked sample output from the 2026 setup.
- `requirements.txt` - Python dependencies.

## Current Map State

The latest `main` branch is year-neutral:

- map/PDF title is year-neutral in Russian, without a hard-coded year;
- feedback email subject no longer includes `2026`;
- WordPress upload URLs may still contain `/2026/06/` because WordPress stores files by upload month/year.

The earlier stable visual release is marked with:

```powershell
git checkout stable-2026-map
```

That tag represents the stable 2026 mobile map release before the year-neutral title change.

## Important Visual Decisions

Final visual decisions from the 2026 map work:

- top title only, no subtitle;
- food markers are smaller;
- hotel/conference marker is larger;
- hotel/conference icon was changed to an AA-style symbol;
- important labels are placed directly on the map;
- addresses are shown in the side list;
- only hotel/conference and stadium were added to the most important points;
- hotel label was raised so it does not cover nearby markers;
- points around the hotel, stadium, and Dr. Bob locations were manually spread so mobile taps work better.

The hotel map/floor-plan idea was intentionally removed from this repo. That should be a separate project.

## Mobile Hotspot Notes

Mobile behavior was tuned after iPhone testing:

- do not reintroduce a full `.aa-map-touch-layer`; it caused taps to blink/fail on mobile;
- mobile marker hitboxes are percentage-based and intentionally small enough to avoid overlap;
- rectangular map labels are not clickable on mobile, so they do not steal taps from markers;
- mobile marker/list taps show a confirmation dialog before opening Google Maps;
- the confirmation dialog includes the place name and address.

Before changing hotspot behavior, test both desktop and mobile widths.

Known tricky areas:

- hotel/conference cluster;
- American registration vs Mayflower Hotel;
- stadium cluster;
- Dr. Bob home vs Dr. Bob grave.

## Current Places And Address Notes

The current generated map has 20 places.

Important address override:

- Akron Intergroup was moved to `2212 Romig Rd, Akron, OH 44320`.
- Display name should be `Akron Intergroup - AA Store` / Russian equivalent in the map data.

Food points may be refreshed from Google My Maps. Non-food important/history points should not be blindly replaced from Google My Maps unless intentionally requested.

## Google My Maps

Google My Maps id:

```text
1rKix8NYQc71Kc_MH431H2UwWb5DBlEI
```

KML export URL pattern:

```text
https://www.google.com/maps/d/kml?mid=1rKix8NYQc71Kc_MH431H2UwWb5DBlEI&forcekml=1
```

Viewer URL:

```text
https://www.google.com/maps/d/u/1/viewer?mid=1rKix8NYQc71Kc_MH431H2UwWb5DBlEI
```

## Generate Locally

From the repo root:

```powershell
pip install -r requirements.txt
python src\generate_map.py --config config\akron.json
```

Expected output:

```text
dist/akron-map.jpeg
dist/akron-map.pdf
dist/akron-map-places.json
dist/wordpress-embed.html
dist/local-preview.html
```

If the default `python` does not have Pillow/ReportLab installed, use the Python where dependencies are installed or run `pip install -r requirements.txt`.

## Deploy To Test WordPress

Test WordPress site:

```text
https://tranquilhead.s2-tastewp.com
```

Test page:

```text
https://tranquilhead.s2-tastewp.com/sample-page/
```

Deploy command:

```powershell
$env:WP_TEST_USER="map-deploy"
$env:WP_TEST_APP_PASSWORD="xxxx xxxx xxxx xxxx xxxx xxxx"
python src\deploy_wordpress.py --site-url https://tranquilhead.s2-tastewp.com --page-slug sample-page
```

The script:

1. runs the generator;
2. deletes existing `akron-map.jpeg` and `akron-map.pdf` media files on the target site;
3. uploads fresh `dist/akron-map.jpeg` and `dist/akron-map.pdf`;
4. replaces image/PDF URLs in the generated HTML;
5. updates the selected WordPress page.

Do not commit WordPress passwords or application passwords.

Use this flag only when you do not want old media deleted:

```powershell
--keep-existing-media
```

Use this flag to preview actions without changing WordPress:

```powershell
--dry-run
```

## Production WordPress

Production page/media should be updated carefully after test verification.

Known production media URL pattern:

```text
https://russianspeakingaa.org/wp-content/uploads/2026/06/akron-map.jpeg
https://russianspeakingaa.org/wp-content/uploads/2026/06/akron-map.pdf
```

If moving to a new upload month/year, update the URLs in `config/akron.json` or let the deploy script replace them for the target site.

## Annual Update Workflow

1. Update Google My Maps.
2. Export KML to `inputs/mymaps.kml`.
3. Replace `inputs/base-map.jpeg` only if map screenshot/framing changes.
4. Update `config/akron.json`:
   - `event_title`;
   - `bounds` if screenshot framing changed;
   - `addresses`;
   - `address_rules`;
   - label/marker offsets if points overlap;
   - WordPress URLs after upload or deploy.
5. Run:

   ```powershell
   python src\generate_map.py --config config\akron.json
   ```

6. Review `dist/local-preview.html`.
7. Test mobile hotspots, especially clustered places.
8. Upload/deploy JPEG and PDF.
9. Paste or deploy `dist/wordpress-embed.html`.

## New Computer Setup

Clone:

```powershell
git clone https://github.com/russianspeakinggrouponlineit-coder/aa-convention-map-generator.git
cd aa-convention-map-generator
```

Install dependencies:

```powershell
pip install -r requirements.txt
```

Generate:

```powershell
python src\generate_map.py --config config\akron.json
```

Optional: set up WordPress deploy credentials locally using environment variables. Do not store them in the repo.

## Git History

Useful commits:

- `441feca` - initial Akron map generator.
- `af7720f` - finalized 2026 Akron map baseline.
- `6c5c65e` - marked stable 2026 mobile map release.
- `8e10f70` - made map year-neutral and added WordPress deploy script.

The latest `main` branch has been pushed to GitHub.

## Safety Notes

- Do not commit `dist/` unless intentionally changing repository policy.
- Do not commit WordPress passwords.
- If using a WordPress application password from a chat or temporary setup, rotate/revoke it after setup.
- Test on mobile after changing marker offsets or hotspot CSS.
- Keep the hotel/floor-plan map separate from this project.
