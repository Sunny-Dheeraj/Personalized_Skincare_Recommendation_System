# SkinSense: Personal Skin Journal

SkinSense is a local web app for recording a skincare check-in and viewing image-model outputs alongside questionnaire-based, rule-driven routine suggestions. It is an educational project, **not** a diagnostic or treatment service.

## Features

- Responsive React + TypeScript interface with light and dark themes.
- Two-photo check-in: a full-face image and a user-selected facial-region image.
- Questionnaire: allergies and sensitivities, previous reactions, sun-protection habits, skincare goal, optional notes.
- Three separately reported inference models:
  - acne severity (EfficientNet-B0)
  - skin type (EfficientNet-B0)
  - skin-concern detection (Ultralytics YOLO)
- Deterministic, rule-based routine suggestions built from the questionnaire and successful model outputs. This is not a learned product-ranking model or a product catalog.
- Report summaries and theme preference are stored in your browser's `localStorage`. There is no account and no cloud sync.

## How it works

```mermaid
flowchart LR
  U[React + TypeScript UI] -->|photos + questionnaire| API[FastAPI]
  API -->|full-face photo| A[Acne model]
  API -->|facial-region photo| S[Skin-type model]
  API -->|full-face photo| Y[YOLO skin-concern model]
  A --> R[Rule-based guidance]
  S --> R
  Y --> R
  Q[Questionnaire] --> R
  R --> API --> U
```

The frontend sends the two images and the questionnaire to the backend. Classifier images are EXIF-corrected, converted to RGB, resized and normalized (acne: 224 px; skin type: size from checkpoint metadata, default 384 px). YOLO receives the full-face image at 512 px with a configurable confidence threshold. Each model can fail to load independently; `GET /api/health` reports each model's status and error.

An architecture diagram is available at [`docs/SkinSense_System_Architecture.png`](docs/SkinSense_System_Architecture.png).

## Project layout

```
.
├── backend/
│   ├── app/main.py          # FastAPI routes, model loading, inference, guidance rules
│   ├── .env.example         # Checkpoint paths and YOLO threshold
│   └── requirements.txt
├── frontend/
│   ├── src/                 # App.tsx, main.tsx, styles.css
│   ├── .env.example         # API base URL
│   └── package.json
├── model/                   # The three trained checkpoints (included in the repo)
├── docs/                    # Architecture diagram and validation checklist
└── tests/check_backend_syntax.py
```

## Requirements

- **Python 3.10** (what the project was developed with; newer versions may work but are unverified)
- **Node.js 20.19+ or 22.12+** and npm
- A few GB of free disk space and enough RAM for PyTorch, Torchvision and Ultralytics
- Works on Windows, macOS and Linux. The model checkpoints are already in the `model/` folder, so there is nothing else to download.

## Quick start

Clone the repo, then open **two terminals** at the repository root: one for the backend, one for the frontend.

```
git clone https://github.com/Sunny-Dheeraj/Personalized_Skincare_Recommendation_System.git
cd Personalized_Skincare_Recommendation_System
```

### 1. Backend (terminal 1)

**Windows (PowerShell)**

```powershell
cd backend
Copy-Item .env.example .env
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

**macOS / Linux**

```bash
cd backend
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Wait for the server to start, then open <http://127.0.0.1:8000/api/health>. All three models should report a loaded status. Interactive API docs are at <http://127.0.0.1:8000/docs>.

### 2. Frontend (terminal 2)

**Windows (PowerShell)**

```powershell
cd frontend
Copy-Item .env.example .env
npm ci
npm run dev
```

**macOS / Linux**

```bash
cd frontend
cp .env.example .env
npm ci
npm run dev
```

Open the URL Vite prints, normally <http://localhost:5173>.

### Configuration

| File | Setting | Default |
| --- | --- | --- |
| `backend/.env` | `ACNE_CHECKPOINT`, `SKIN_TYPE_CHECKPOINT`, `YOLO_CHECKPOINT` (paths relative to the repository root) | `model/acne_model.pth`, `model/skin_type_model.pth`, `model/skin_concern_model.pt` |
| `backend/.env` | `YOLO_CONFIDENCE` | `0.35` |
| `frontend/.env` | `VITE_API_BASE_URL` (restart Vite after changing) | `http://127.0.0.1:8000` |

The backend's CORS allowlist covers `localhost` and `127.0.0.1` on port 5173. If you run the frontend on another port or host, update `allow_origins` in `backend/app/main.py`.

## Checkpoints

| File | Loader expectation |
| --- | --- |
| `model/acne_model.pth` | PyTorch dictionary with `model_state_dict`; optional `class_names` (otherwise the four built-in severity labels are used). EfficientNet-B0 with four outputs. |
| `model/skin_type_model.pth` | PyTorch dictionary with `model_state_dict` and a non-empty `classes` list; optional `image_size` (default 384). EfficientNet-B0 with dropout 0.2. |
| `model/skin_concern_model.pt` | Ultralytics YOLO checkpoint whose ordered class names are exactly: Blackhead, Dark Circles, Enlarged Pores, SkinRedness, Whitehead, Wrinkles. |

Training code, data provenance and clinical validation for these checkpoints are not included. `GET /api/health` is the authoritative check that each file loads with the expected architecture and metadata.

## API

| Method and path | Purpose |
| --- | --- |
| `GET /api/health` | API/device status plus per-model load state, error and checkpoint path. |
| `POST /api/analyze` | Accepts multipart form data and returns model outputs, general care notes and rule-based ingredient/category suggestions. |

`POST /api/analyze` takes `full_face` and `skin_region` image files, an `age` selection (`16-17`, `18-24`, `25-34`, `35-44`, `45+`), and optional `allergies` (JSON string), `previous_reactions`, `sun_protection`, `skin_goal` and `notes`. It returns `acne`, `skin_type` and `yolo` result objects, `advice` and a disclaimer. Images are processed in memory and are not saved to disk. There is currently no upload-size limit or image-format validation.

## Verification

Quick source and required-file check, from the repository root:

```
python tests/check_backend_syntax.py
```

Frontend production build:

```
cd frontend
npm ci
npm run build
```

For an end-to-end check, start the backend, confirm `/api/health`, then try the app with consented, representative images. There are no automated accuracy tests for the checkpoints. [`docs/VALIDATION_CHECKLIST.md`](docs/VALIDATION_CHECKLIST.md) lists integration checks that still need manual confirmation.

## Troubleshooting

- **A model shows an error in `/api/health`:** check the checkpoint path in `backend/.env` and that the file exists in `model/`.
- **Frontend says the API is offline:** make sure the backend is running and `VITE_API_BASE_URL` matches its address and port.
- **`npm run dev` fails on Node version:** upgrade to Node 20.19+ or 22.12+.
- **PyTorch install is slow or fails:** it is a large download; retry on a stable connection, or follow the install selector at <https://pytorch.org>.

## Privacy and limitations

- There is no authentication or cloud storage. Report summaries (model outputs and questionnaire-derived advice) and the theme live in browser `localStorage`.
- Photos are sent to the configured API. With the setup above, that is your own machine.
- Model outputs can be wrong and depend on lighting, image quality, training data and representation. The checkpoints are not clinically validated, and a lack of detections does not mean skin is clear.
- Recommendations are deterministic heuristics. Allergy matching is a simple text check against known ingredient names, not an exhaustive safety filter.
- Check complete ingredient lists and stop any product that causes a reaction. See a qualified healthcare professional for severe, persistent, painful, scarring, rapidly worsening or infection-like concerns.

## Medical disclaimer

SkinSense is an educational prototype. It does not diagnose, treat, cure or prevent any condition and does not replace advice from a dermatologist or other qualified healthcare professional. Do not use its predictions to make medical decisions.

