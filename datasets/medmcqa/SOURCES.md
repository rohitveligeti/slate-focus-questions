# MedMCQA

Source: Pal, Umapathi, Sankarasubbu. MedMCQA. PMLR 174:248-260 (2022). Downloaded from https://huggingface.co/datasets/openlifescienceai/medmcqa, which labels it Apache License 2.0 (see `LICENSE`).

## Changes made

- Kept single-answer questions with an explanation. Removed duplicates, "all of the above" and "except" styles, combined-letter options, India-specific content, and questions that needed a missing image.
- Repaired words that had lost the letters "rt" (such as "aery" to "artery").
- Reordered some answer choices, cleaned spacing and prefixes, shortened long explanations, and added IDs.

## Known problems

- **Not fact-checked.** Some answers are wrong or outdated.
- Some management follows Indian rather than US guidelines.
- **Rights are not fully clear.** The dataset is labeled Apache 2.0, but many explanations cite textbooks and some questions read like review-book material. Rights holders can open an issue to have content removed.
