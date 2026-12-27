# slate-focus-questions

Question datasets for the Slate Focus app. The app reads `catalog.json`, shows the available packs, and downloads only the ones a person picks.

**Status: beta.** The MedMCQA questions are not fact-checked, and some answers are wrong or outdated. They are for study practice only, not medical advice. Each dataset keeps its own license and credits in its folder. Rights holders can open an issue to have content removed.

<!-- progress -->
**Radiology images:** **100.0% done** `████████████████████` 53,204 of 53,204 images reviewed, 18,920 questions made. [Details](PROGRESS.md)
<!-- progress -->

## Layout

    catalog.json                 every dataset and pack (generated, do not edit)
    datasets/<dataset>/
      dataset.json               name, license, version, list of packs
      packs/<pack>.json          array of questions, one per line
      images/                    optional, <imageName>.jpg
      retired.json               ids of removed questions
      SOURCES.md, LICENSE
    image-library/               sorted radiology images for writing questions (not used by the app)
    schema/question.schema.json  question format
    scripts/build.py             checks everything and rebuilds catalog.json
    scripts/retire.py            removes bad questions by id

## How the app uses it

1. Fetch `https://raw.githubusercontent.com/rohitveligeti/slate-focus-questions/main/catalog.json`.
2. Show each dataset's packs with `name`, `questionCount` and `bytes`.
3. Download a chosen pack from the same base address plus its `path`, and check the file against `sha256`.
4. Save it in the App Group container so the lock screen and notifications can read it offline.
5. Later, re-fetch the catalog. If a pack's `version` is higher, download it again. Progress is stored by question `id`, so it carries over.

The files are public, so the app needs no GitHub token. Never put one in the app. GitHub limits heavy traffic, so move the files to a CDN before the app has many users.

### Images and new questions

- A pack with images has `imagesPath` in the catalog. A question's image is `<raw base>/<imagesPath><imageName>.jpg`. Always show `imageCredit`.
- `imageCount` and `imageBytes` give the download size to show the user.
- The number of answer choices varies by question (4 to 7 today, 10 at most), so draw one button per entry in `options`.
- A pack's `level` is 1 (name the diagnosis) or 2 (a second step, such as the mechanism or the next test).
- The `radiology` dataset grows through the day. When a pack's `version` rises above the saved one, download the pack JSON again, check `sha256`, and fetch only the images the device does not have. Question ids never change, so keep the user's answer history by id.
- Packs `step-1-<area>` ("Step 1: Chest" and so on, level 2) hold USMLE Step 1 questions: work out the diagnosis from the image, then answer a basic science question about it. They reuse the Level 1 images, so an image may already be on the device: `imageName` is the Level 1 one. Stems are at most 160 characters and options at most 40, to fit in a notification. AI writes and tests them, and no clinician reviews them. `automation/STEP1.md` says how they are made, and `automation/step1_progress.json` has the totals.
- `automation/progress.json` says how much of the image library is done, overall and per deck (`decks[].packId` matches a pack `id`). `percentDone` is null for a deck with no image folder of its own.
- `automation/` holds the instructions and tools that make these questions. Images already used are listed in `automation/used.json`.

## Add a dataset

1. Create `datasets/<id>/` with `dataset.json`, `retired.json` (`[]`), `SOURCES.md`, `LICENSE` and `packs/`.
2. Start every question id with a prefix no other dataset uses, and never reuse an id.
3. Run `python3 scripts/build.py`, then commit. Raise a pack's `version` whenever its questions change.

## Cloning

The image library makes a full clone several GB. To skip it:

    git clone --filter=blob:none --sparse https://github.com/rohitveligeti/slate-focus-questions
    cd slate-focus-questions && git sparse-checkout set datasets schema scripts
