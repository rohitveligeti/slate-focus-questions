# slate-focus-questions

Question datasets for the Slate Focus app. The app reads `catalog.json`, shows the available packs, and downloads only the ones a person picks.

**Status: beta.** The MedMCQA questions are not fact-checked, and some answers are wrong or outdated. They are for study practice only, not medical advice. Each dataset keeps its own license and credits in its folder. Rights holders can open an issue to have content removed.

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

## Add a dataset

1. Create `datasets/<id>/` with `dataset.json`, `retired.json` (`[]`), `SOURCES.md`, `LICENSE` and `packs/`.
2. Start every question id with a prefix no other dataset uses, and never reuse an id.
3. Run `python3 scripts/build.py`, then commit. Raise a pack's `version` whenever its questions change.

## Cloning

The image library makes a full clone several GB. To skip it:

    git clone --filter=blob:none --sparse https://github.com/rohitveligeti/slate-focus-questions
    cd slate-focus-questions && git sparse-checkout set datasets schema scripts
