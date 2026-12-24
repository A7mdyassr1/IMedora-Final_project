# ai/data - where documents go

| Folder | What goes in it |
|---|---|
| `device_knowledge/` | Curated general knowledge, one JSON per device type (already filled, edit or add freely) |
| `manuals/<category>/` | Manufacturer manuals. The sub-folder name is the device category, e.g. `manuals/ct-scanner/` |
| `sops/` | WHO guidance and any SOPs (not tied to one device type) |
| `documents/` | Anything else (.pdf .txt .md) |
| `processed/` | Generated index. Never edit; safe to delete (re-run the ingest) |
| `manifest.json` | Optional per-file metadata: manufacturer, model, source, title |

Index everything: `python -m ai.services.rag.ingest`
List files missing from the manifest: `python -m ai.services.rag.ingest --scaffold-manifest`
