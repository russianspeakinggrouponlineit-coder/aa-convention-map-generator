# Akron AA Convention Map Generator

This repository turns a Google My Maps KML export plus a saved Akron base-map image into:

- an annotated JPEG map;
- a clickable PDF with Google links on page 1;
- Google Maps and Apple Maps address links on page 2;
- a WordPress Custom HTML snippet with clickable hover hotspots.

## Annual workflow

1. Update the Google My Maps map for the new year.
2. Download the latest KML:

   ```powershell
   Invoke-WebRequest "https://www.google.com/maps/d/kml?mid=YOUR_MAP_ID&forcekml=1" -OutFile inputs\mymaps.kml
   ```

3. If the base screenshot changes, replace:

   ```text
   inputs/base-map.jpeg
   ```

4. Edit `config/akron.json`:

   - `event_title`
   - `google_mymaps_mid`
   - `bounds` if the screenshot framing changes
   - `addresses` for exact address overrides
   - `wordpress.pdf_url` and `wordpress.image_url` after uploading new files to WordPress

5. Generate files:

   ```powershell
   python src\generate_map.py --config config\akron.json
   ```

6. Upload these to WordPress Media Library:

   ```text
   dist/akron-map.pdf
   dist/akron-map.jpeg
   ```

7. Copy the generated WordPress block:

   ```text
   dist/wordpress-embed.html
   ```

## Test WordPress deploy

Use a WordPress Application Password for the test account. Do not commit passwords.

```powershell
$env:WP_TEST_USER="your-test-username"
$env:WP_TEST_APP_PASSWORD="xxxx xxxx xxxx xxxx xxxx xxxx"
python src\deploy_wordpress.py --site-url https://tranquilhead.s2-tastewp.com --page-slug sample-page
```

The deploy script:

- runs the map generator;
- deletes existing `akron-map.jpeg` and `akron-map.pdf` media files on the target site;
- uploads `dist/akron-map.jpeg` and `dist/akron-map.pdf`;
- updates the selected WordPress page with the generated Custom HTML.

Use `--keep-existing-media` if you want to upload new files without deleting the existing media first.

## Notes

- The PDF links use street addresses, not raw coordinates.
- Points are shifted slightly when needed so markers do not overlap.
- Food markers are smaller; the hotel/conference marker is larger.
- If WordPress strips the `<style>` tag, move the CSS into theme Custom CSS or a small snippet plugin.

## Current sample

The `sample-output/` folder contains the 2026 files generated during setup.
