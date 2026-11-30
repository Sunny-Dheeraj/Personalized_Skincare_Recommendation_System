# SkinSense: Personal Skin Journal

SkinSense is a local web prototype for recording a skincare check-in and viewing image-model outputs alongside questionnaire-based, rule-driven routine suggestions. It is an educational project, not a diagnostic or treatment service.

## Features

- Responsive React and TypeScript interface with light and dark themes.
- Two-photo check-in: a full-face image and a user-selected facial-region image.
- Allergy and sensitivity prompts, previous-reaction notes, sun-protection habits, skincare goal, and optional notes.
- Three separately reported inference services: acne severity (EfficientNet-B0), skin type (EfficientNet-B0), and skin-concern detection (Ultralytics YOLO).
- Deterministic routine suggestions based on questionnaire choices and successful model outputs. This is not a learned product-ranking model or a product catalog.
- Analysis summaries and theme preference stored in the current browser's `localStorage`; there is no account or cloud sync.

## Architecture

```mermaid
flowchart LR
  U[React + TypeScript UI] -->|multipart photos and questionnaire| API[FastAPI]
  API -->|full-face photo| A[EfficientNet-B0 acne checkpoint]
  API -->|facial-region photo| S[EfficientNet-B0 skin-type checkpoint]
  API -->|full-face photo| Y[YOLO skin-concern checkpoint]
  A --> R[Rule-based guidance]
  S --> R
  Y --> R
  Q[Questionnaire and sensitivity notes] --> R
  R --> API
  API --> U
  U --> LS[(Browser localStorage: report summaries and theme)]
```

The frontend sends the two image files to the configured API. The backend preprocesses classifier images with EXIF orientation correction, RGB conversion, resize, and ImageNet mean/std normalization. The skin-type image size comes from checkpoint metadata when available and otherwise defaults to 384. The acne classifier uses 224 pixels. YOLO receives the full-face image with a 512-pixel inference size and configurable confidence threshold. Each model can be unavailable independently; `/api/health` reports its status and error.

The recommendation function selects general product categories and care notes from the questionnaire and successful model labels. Allergy matching is a lightweight text check against known ingredient names, not an exhaustive safety filter. Model confidence is not clinical certainty, and a lack of detections does not establish that skin is clear.

## Project layout

```text
.
├── backend/
│   ├── app/main.py              # FastAPI routes, checkpoint loaders, inference, and guidance
│   ├── .env.example             # Relative checkpoint paths and YOLO threshold
│   └── requirements.txt
├── frontend/
│   ├── src/App.tsx              # UI, API submission, and browser-local reports
│   ├── src/main.tsx
│   ├── src/styles.css
│   ├── package.json
│   └── .env.example
├── model/                       # Three local inference checkpoints
├── docs/SkinSense_System_Architecture.png
├── shared/VALIDATION_CHECKLIST.md
└── tests/check_backend_syntax.py
```

This folder is the current consolidated prototype. When synchronizing it with the previously published repository, older modular source files and evaluation artifacts may remain in Git for history and preservation; they are not imported by this app entrypoint. The current API is implemented in `backend/app/main.py` and the current UI entrypoint is `frontend/src/main.tsx`.

## Requirements

- Windows 10/11 (the example commands use PowerShell)
- Python 3.10+
- Node.js and npm
- Sufficient disk space and memory for PyTorch, Torchvision, Ultralytics, and model checkpoints

The exact Python packages are listed in `backend/requirements.txt`. Frontend dependency versions are described in `frontend/package.json` and locked in `frontend/package-lock.json`.

## Setup and run

### Backend

From the repository root:

```powershell
cd backend
Copy-Item .env.example .env
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Checkpoint paths in `backend/.env.example` are relative to the repository root. Change them in the untracked `backend/.env` if your files are elsewhere. The service attempts to load all three models at startup and keeps serving health information if a checkpoint fails to load.

### Frontend

In a second PowerShell window, from the repository root:

```powershell
cd frontend
Copy-Item .env.example .env
npm ci
npm run dev
```

Open the Vite URL, normally `http://localhost:5173`. `frontend/.env` sets `VITE_API_BASE_URL` (default: `http://127.0.0.1:8000`). Restart Vite after changing it. The backend CORS allowlist currently includes localhost and 127.0.0.1 on port 5173.

## Checkpoints

| File | Loader expectation |
|---|---|
| `model/acne_model.pth` | PyTorch dictionary containing `model_state_dict`; optional `class_names`, otherwise the configured four severity labels are used. EfficientNet-B0 with four outputs is expected. |
| `model/skin_type_model.pth` | PyTorch dictionary containing `model_state_dict` and a non-empty `classes` list. Optional `image_size` defaults to 384. EfficientNet-B0 with dropout 0.2 is expected. |
| `model/skin_concern_model.pt` | Ultralytics YOLO checkpoint whose ordered names exactly match Blackhead, Dark Circles, Enlarged Pores, SkinRedness, Whitehead, Wrinkles. |

The checkpoint files are present in this local project, but their training code, provenance, validation data, and clinical performance are not included here. File presence alone does not prove compatibility. The runtime health endpoint is the check for whether each file loads with the configured architecture and metadata. Do not substitute the differently named checkpoints from earlier repository versions without verifying their architectures and class mappings.

## API

Interactive OpenAPI documentation is available at `http://127.0.0.1:8000/docs` while the backend is running.

| Method and path | Purpose |
|---|---|
| `GET /api/health` | Reports API/device status and per-model load state, error, and checkpoint path. |
| `POST /api/analyze` | Accepts multipart form data and returns model outputs, general care notes, and rule-based ingredient/category suggestions. |

`POST /api/analyze` accepts `full_face` and `skin_region` image files, an `age` selection (`16-17`, `18-24`, `25-34`, `35-44`, or `45+`), plus optional `allergies` (JSON string), `previous_reactions`, `sun_protection`, `skin_goal`, and `notes` fields. It returns `acne`, `skin_type`, and `yolo` model result objects, `advice`, and a disclaimer. Images are read for inference and are not written to an upload directory by this route. There is currently no explicit upload-size limit or image-format validation response contract.

## Verification

Run the included lightweight source/required-file check from the repository root:

```powershell
python tests\check_backend_syntax.py
```

Check the frontend production bundle with:

```powershell
cd frontend
npm ci
npm run build
```

For an end-to-end inference check, start the backend and inspect `/api/health`, then test with consented, representative images. The repository does not include automated model-accuracy tests or a verified evaluation protocol for the three current checkpoints. `shared/VALIDATION_CHECKLIST.md` records integration checks that still require manual confirmation.

## Privacy and limitations

- There is no authentication or cloud storage. The frontend stores report summaries (including model outputs and questionnaire-derived advice) and theme in browser `localStorage`.
- Photos are sent to the configured API. With the documented local setup, that is the local machine; a remotely configured API would receive them over the network.
- Model outputs may be wrong and can depend on lighting, image quality, training data, and representation. The model checkpoints are not established as clinically validated.
- Recommendation rules are deterministic heuristics. They are not individualized medical care, an exhaustive allergy checker, or a verified commercial product database.
- Check complete ingredient lists and stop products that cause a reaction. Seek a qualified healthcare professional for severe, persistent, painful, scarring, rapidly worsening, or infection-like concerns.

## Screenshots

No application screenshots are currently included. The architecture illustration is available at [`docs/SkinSense_System_Architecture.png`](docs/SkinSense_System_Architecture.png).

## Future work

Potential next steps include validating checkpoint provenance and class order against training code, adding representative inference regression checks, defining an upload size/format policy, and documenting a reproducible model evaluation process.

## Medical disclaimer

SkinSense is an educational prototype. It does not diagnose, treat, cure, or prevent any condition and does not replace advice from a dermatologist or other qualified healthcare professional. Do not use its predictions to make medical decisions.
