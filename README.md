# slate-focus-questions

Question datasets for the Slate Focus app. The app reads `catalog.json`, shows the available packs, and downloads only the ones a person picks.

**Status: private testing.** The MedMCQA questions are not fact-checked and their rights are not fully settled. See `datasets/medmcqa/SOURCES.md`.

## Layout

    catalog.json                 every dataset and pack (generated, do not edit)
    datasets/<dataset>/
      dataset.json               name, license, version, list of packs
      packs/<pack>.json          array of questions, one per line
      images/                    optional, <imageName>.jpg
      retired.json               ids of removed questions
      SOURCES.md, LICENSE
    schema/question.schema.json  question format
    scripts/build.py             checks everything and rebuilds catalog.json
    scripts/retire.py            removes bad questions by id

## How the app uses it

1. Fetch `catalog.json`.
2. Show each dataset's packs with `name`, `questionCount` and `bytes`.
3. Download a chosen pack from its `path`, and check the file against `sha256`.
4. Save it in the App Group container so the lock screen and notifications can read it offline.
5. Later, re-fetch the catalog. If a pack's `version` is higher, download it again. Progress is stored by question `id`, so it carries over.

A private repo needs a sign-in to download, so never put a GitHub token inside the app. For testing, bundle a pack with the app. For release, use public hosting.

## Add a dataset

1. Create `datasets/<id>/` with `dataset.json`, `retired.json` (`[]`), `SOURCES.md`, `LICENSE` and `packs/`.
2. Start every question id with a prefix no other dataset uses, and never reuse an id.
3. Run `python3 scripts/build.py`, then commit. Raise a pack's `version` whenever its questions change.
