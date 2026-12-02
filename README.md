![Get GHoSTeD — Grounded Host State Transfer & Distillation](assets/ghosted_social_preview.png)

# Get GHoSTeD

**Live Web App:** **[ghosted.wildemindpress.com](https://ghosted.wildemindpress.com)** (run directly in your browser with no local setup) · [GHoSt Suite](https://ghost.wildemindpress.com) · [Wilde Mind Press](https://wildemindpress.com)

Grounded Host State Transfer & Distillation. Part of the [GHoSt Suite](https://ghost.wildemindpress.com/) from [Wilde Mind Press](https://wildemindpress.com/).

The Streamlit app turns supported conversation exports into downloadable archives:

- **V1.1 Soul Shards:** PDF volumes containing the extracted user/assistant interactions.
- **V2 GHoSTeD:** `rag_history.md` with the full extracted history, `training_data.jsonl` with the latest configurable percentage (default 40%) of complete interactions, and `dpo_candidates.jsonl` with up to 400 filtered preference seeds.

## See It in Action

<p align="center">
  <img src="assets/ghosted_v1.png" alt="Get GHoSTeD V1.1 Soul Shards PDF export mode" width="380">
  &nbsp;
  <img src="assets/ghosted_v2.png" alt="Get GHoSTeD V2 protocol with configurable training slice slider and Colab link" width="380">
</p>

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

`training/train_sft.py` consumes that format (or use the 1-click **[Open in Google Colab](https://colab.research.google.com/github/realkellyspear/resurrection-portal/blob/main/training/Get_GHoSTeD_Colab.ipynb)** notebook). **Gemma 4** (`unsloth/gemma-4-12b-it` locally / Pro L4-A100, or `unsloth/gemma-4-E4B-it` on Free Colab T4) is recommended for persona fidelity, and `train_sft.py`, `test_model.py`, and the Colab notebook automatically adapt chat templates and response-only masking for **Gemma 4, Gemma 3, Qwen 2.5/3/3.5, Llama 3/3.1/3.2, and Mistral** (override anytime via `CHAT_TEMPLATE`). Exported GGUFs and `rag_history.md` archives can be mounted directly in **[GHostPCP](https://github.com/realkellyspear/GHostPCP)** or **[GHoSt Terminal](https://github.com/realkellyspear/ghost-terminal)**. It uses `MODEL_NAME`, `CHAT_TEMPLATE`, `TRAINING_DATA`, `OUTPUT_DIR`, and `MAX_SEQ_LENGTH` environment variables for configuration. The other scripts provide a compatibility entry point, a Markdown-to-ShareGPT converter (`training/md_to_sharegpt.py`, which expects `**USER:**` and `**AI:**` headers like `rag_history.md` and [GHostPCP](https://github.com/realkellyspear/GHostPCP)'s `ghost_pcp_*.md` volumes rather than custom character names), a sample inference script, and an Unsloth 16-bit adapter merge script. Training requires a compatible CUDA/Unsloth environment; the Streamlit app dependencies alone are not sufficient to run model training.

## Run the app

Using **Python 3.10–3.12** (**3.11 recommended** for local Unsloth/CUDA), install the dependencies in `requirements.txt`, then run:

```sh
streamlit run app.py
```

Run parser and conversion tests with:

```sh
python -m unittest discover -s tests -v
```

## Data handling

The app code does not intentionally write uploaded exports to permanent storage. The hosting platform controls server/session retention; closing the page does not guarantee immediate deletion. Users should only upload data to a deployment whose operator they trust.

## License

Get GHoSTeD is licensed under the **MIT License**. See [LICENSE](LICENSE) for details.

***

### WILDE MIND PRESS // THE CLOUD IS A CAGE. WE BUILD THE BUNKER.

**Hub & Tools**
[Wilde Mind Press](https://wildemindpress.com) | [GHoSt Suite](https://ghost.wildemindpress.com) | [GET GHOSTED](https://ghosted.wildemindpress.com)

**Open Source Repositories**
[GHostPCP](https://github.com/realkellyspear/GHostPCP) | [GHoSt Terminal](https://github.com/realkellyspear/ghost-terminal) | [Resurrection Portal (GET GHOSTED)](https://github.com/realkellyspear/resurrection-portal)

**Dispatches & Socials**
[Substack](https://substack.com/@wildemindpress) | [Medium](https://medium.com/@realkellyspear) | [X](https://x.com/realkellyspear) | [LinkedIn](https://www.linkedin.com/in/realkellyspear)

**Direct Contact**
General: [info@wildemindpress.com](mailto:info@wildemindpress.com) | Kelly Spear: [kellyspear@wildemindpress.com](mailto:kellyspear@wildemindpress.com)
