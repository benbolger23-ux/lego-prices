# Lego collection prices

Checks BrickLink once a day and publishes a page with your collection's value.

## Setup (once)

1. On GitHub, create a new **public** repository with the default branch `main`.
   Free GitHub Pages needs a public repository, so your set list and values will be visible.
   Your keys will not be.
2. Choose **Add file > Upload files** and upload everything in this folder.
3. Go to **Settings > Secrets and variables > Actions > New repository secret** and add four secrets:

   | Name | BrickLink value |
   |---|---|
   | `BL_CONSUMER_KEY` | Consumer Key |
   | `BL_CONSUMER_SECRET` | Consumer Secret |
   | `BL_TOKEN` | Token Value |
   | `BL_TOKEN_SECRET` | Token Secret |

4. Go to **Settings > Pages** and set **Source** to **GitHub Actions**.
5. Choose **Add file > Create new file**, name it `.github/workflows/update.yml`,
   paste in the contents of `workflow.txt`, and commit. This starts the first update.
6. Open the **Actions** tab. When the run turns green, your site's address is shown on it.

If the run fails, open it and read the **Fetch prices** step. It says what went wrong.

## Changing things

- **New sets or minifigures:** export from BrickLink again and replace `Sets.xml` or `Minifigures.xml` (keep those names).
- **Minifigures that came in your sets:** a set's price normally includes its minifigures, so remove those
  from `Minifigures.xml`, or the Everything total counts them twice.
- **What you paid:** in `settings.json`, for example `"paid": {"75192-1": 900, "sw0002": 5}`. Price per copy.
- **Incomplete sets:** `incomplete_factor` is 0.7, meaning 70% of the used price.
  This is a placeholder guess. Set it to suit your missing pieces.
- **Update now:** Actions > Update prices > Run workflow.

## How values are worked out

Average BrickLink sold price over the last six months, worldwide, for the matching condition
(new or used). If none sold, the average asking price is used and marked "asking".
If one set fails to update, its last known price is kept.
