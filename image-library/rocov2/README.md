# ROCOv2 image library

60,913 radiology images, sorted by scan type and body area. 53,204 of them are stored here as JPEGs in `images/`. The rest are listed without a file because an automatic check found names, ID-like numbers or other unexpected text on them. This is raw material for writing questions, not a question pack, so the app does not use it.

The images are free to view and are not sold.

- `index.json` lists every section with its image count.
- `<scan type>/<body area>.csv` has one row per image: `id`, `caption`, `credit`, `doi`, `source_url`, `mentions_marks` (caption mentions arrows or symbols), `mentions_child`, `image_path` (blank if held back), `rocov2_id`, and `hf_file` and `hf_row` (where the image file is).

## Source and license

Images and captions come from open-access articles in PubMed Central, through ROCOv2 (Rückert et al., Scientific Data 2024, doi:10.1038/s41597-024-03496-6). The image files are read from the Hugging Face copy `eltorio/ROCOv2-radiology`.

- Each listed article was recorded as CC BY in Europe PMC in December 2026. Show the `credit` text wherever an image is used.
- The ROCOv2 collection itself is labeled non-commercial. Do not sell these images or put them behind a paywall.

## Limits

- Body area was assigned from caption keywords, so some images are in the wrong section. Scan type comes from ROCOv2's own tags.
- The images have not been individually reviewed. The text check can miss things, so some may still show patient details, arrows or labels. Look at each image before using it in a question.
- To have an image removed, open an issue with its `id`.
