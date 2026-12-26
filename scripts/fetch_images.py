#!/usr/bin/env python3
"""Download the images of one section as JPEGs.

  pip install pandas pyarrow fsspec aiohttp pillow
  python3 scripts/fetch_images.py x-ray/chest --limit 50 --out images
"""
import argparse, io, os, pathlib
import fsspec, pandas as pd, pyarrow.parquet as pq
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument("section"); ap.add_argument("--limit", type=int); ap.add_argument("--out", default="images")
a = ap.parse_args()
lib = pathlib.Path(__file__).resolve().parent.parent / "image-library" / "rocov2"
rows = pd.read_csv(lib / f"{a.section}.csv")
if a.limit: rows = rows.head(a.limit)
os.makedirs(a.out, exist_ok=True)
base = "https://huggingface.co/datasets/eltorio/ROCOv2-radiology/resolve/main/data/"
for name, part in rows.groupby("hf_file"):
    with fsspec.open(base + name, block_size=2**22).open() as f:
        pf, start = pq.ParquetFile(f), 0
        for g in range(pf.num_row_groups):
            n = pf.metadata.row_group(g).num_rows
            want = part[(part.hf_row >= start) & (part.hf_row < start + n)]
            if len(want):
                data = pf.read_row_group(g, columns=["image", "image_id"]).to_pylist()
                for r in want.itertuples():
                    item = data[r.hf_row - start]
                    assert item["image_id"] == r.rocov2_id
                    im = Image.open(io.BytesIO(item["image"]["bytes"])).convert("RGB")
                    im.thumbnail((1200, 1200)); im.save(os.path.join(a.out, r.id + ".jpg"), quality=88)
            start += n
print("Saved", len(rows), "images to", a.out)
