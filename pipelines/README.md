# pipelines/

Out-of-band content generation pipelines, meta-configurations, and batch scripts that produce project assets and artifacts outside the runtime application (`backend/` / `desktop/`).

## Layout

- `manifests/`: Multi-batch JSON asset prompt manifests for Tencent Hunyuan3D-2.1 (`index.json` + `batch_01_*.json` through `batch_04_*.json`, 24 assets per batch, each batch covering all 8 game themes in parallel).
- `run_batch_hunyuan3d.py`: Resumable batch generator & Meshloom catalog registrar for Tencent Hunyuan3D-2.1 (supports `--mode t2i-i23d`, `--mode t23d` / `--image-dir`, batch/theme/suitability filtering, GLB v2 validation, ledger tracking, and `--register` with automatic 512×512 thumbnail rendering).
- **Intermediate recipes**: Reusable rules for normalizing, validating, or packaging generated assets before importing them into `assets_library/` or `templates/`.
