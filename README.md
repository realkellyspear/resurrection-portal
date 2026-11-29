# Get GHoSTeD

Grounded Host State Transfer & Distillation. Part of the [GHoSt Suite](https://ghost.wildemindpress.com/) from [Wilde Mind Press](https://wildemindpress.com/).

The Streamlit app turns supported conversation exports into downloadable archives:

- **V1.1 Soul Shards:** PDF volumes containing the extracted user/assistant interactions.
- **V2 GHoSTeD:** `rag_history.md` with the full extracted history, `training_data.jsonl` with the latest approximately 40% of complete interactions, and `dpo_candidates.jsonl` with up to 400 filtered preference seeds.

## Supported uploads

The app accepts `.json`, `.jsonl`, Gemini Takeout `.html`/`.htm`, and `.zip` files. The parser handles ChatGPT conversation mappings, Claude-style message lists, Gemini Takeout activity exports, and common role/content exports, including matching Grok and Character.AI schemas. Timestamps are retained in the PDFs and RAG Markdown when present; entries are sorted chronologically when every extracted interaction has a timestamp, otherwise the source order is retained. ZIP files are read in memory and limited to 512 MB of uncompressed contents. Export formats change; unsupported or unrecognized files return an error rather than a successful empty archive.

The V2 JSONL uses one ShareGPT record per interaction:

```json
{"conversations":[{"from":"human","value":"..."},{"from":"gpt","value":"..."}]}
```

`dpo_candidates.jsonl` uses one DPO seed record per candidate (up to 400 clean pairs from the recent 40% slice, falling back to 100% if fewer than 100 survive). `"rejected"` is intentionally blank so you can populate it with a base-model generation pass before DPO/ORPO training:

```json
{"prompt":"...","chosen":"...","rejected":""}
```

`training/train_sft.py` consumes that format. It uses `MODEL_NAME`, `TRAINING_DATA`, `OUTPUT_DIR`, and `MAX_SEQ_LENGTH` environment variables for configuration. The other scripts provide a compatibility entry point, a Markdown-to-ShareGPT converter for existing `ghost_pcp_*.md` volumes, a sample inference script, and an adapter merge script. Training requires a compatible CUDA/Unsloth environment; the Streamlit app dependencies alone are not sufficient to run model training.

## Run the app

Install the dependencies in `requirements.txt`, then run:

```sh
streamlit run app.py
```

Run parser and conversion tests with:

```sh
python -m unittest discover -s tests -v
```

## Data handling

The app code does not intentionally write uploaded exports to permanent storage. The hosting platform controls server/session retention; closing the page does not guarantee immediate deletion. Users should only upload data to a deployment whose operator they trust.
