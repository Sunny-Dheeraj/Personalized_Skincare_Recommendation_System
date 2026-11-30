from __future__ import annotations
import io, json, os, traceback
from pathlib import Path
from typing import Any
import numpy as np
import torch
import torch.nn as nn
from PIL import Image, ImageOps
from torchvision import models, transforms
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
app = FastAPI(title="SkinSense local inference API", version="0.2.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173","http://127.0.0.1:5173"], allow_credentials=False, allow_methods=["*"], allow_headers=["*"])
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
MEAN, STD = [0.485,0.456,0.406], [0.229,0.224,0.225]
ACNE_CLASSES = ["Level 0 - Mild","Level 1 - Moderate","Level 2 - Severe","Level 3 - Very Severe"]
YOLO_EXPECTED = ["Blackhead","Dark Circles","Enlarged Pores","SkinRedness","Whitehead","Wrinkles"]
models_state: dict[str, Any] = {}
def err(e): return f"{type(e).__name__}: {e}"
def resolve_model_path(path: str) -> str:
    if not path:
        return ""

    candidate = Path(path)

    if not candidate.is_absolute():
        candidate = (Path(__file__).resolve().parents[2] / candidate).resolve()

    return str(candidate)


def read_checkpoint(path: str):
    path = resolve_model_path(path)
    if not path or not Path(path).is_file(): raise FileNotFoundError(f"Checkpoint not found: {path or '(path not configured)'}")
    return torch.load(path, map_location=DEVICE, weights_only=False)
def make_effnet(num_classes: int, dropout: float = 0.0):
    m=models.efficientnet_b0(weights=None)
    if dropout:
        m.classifier=nn.Sequential(nn.Dropout(dropout),nn.Linear(m.classifier[1].in_features,num_classes))
    else:
        m.classifier[1]=nn.Linear(m.classifier[1].in_features,num_classes)
    return m
def load_acne():
    path=resolve_model_path(os.getenv("ACNE_CHECKPOINT",""))
    ck=read_checkpoint(path)
    if not isinstance(ck,dict) or "model_state_dict" not in ck: raise ValueError("Expected checkpoint dictionary with model_state_dict, as saved by the acne training script.")
    classes=ck.get("class_names", ACNE_CLASSES)
    if len(classes)!=4: raise ValueError(f"Expected 4 acne classes, got {classes}")
    m=make_effnet(4)
    m.load_state_dict(ck["model_state_dict"], strict=True); m.to(DEVICE).eval()
    return {"model":m,"classes":list(classes),"path":path}
def load_skin_type():
    path=resolve_model_path(os.getenv("SKIN_TYPE_CHECKPOINT",""))
    ck=read_checkpoint(path)
    if not isinstance(ck,dict) or "model_state_dict" not in ck: raise ValueError("Expected checkpoint dictionary with model_state_dict, as saved by skin-type training script.")
    classes=ck.get("classes")
    if not isinstance(classes,list) or not classes: raise ValueError("Checkpoint does not contain 'classes'; class order cannot be safely inferred. Re-export checkpoint with its classes metadata or provide verified class order.")
    size=int(ck.get("image_size",384))
    m=make_effnet(len(classes),dropout=0.2)
    m.load_state_dict(ck["model_state_dict"], strict=True); m.to(DEVICE).eval()
    return {"model":m,"classes":classes,"image_size":size,"path":path}
def load_yolo():
    from ultralytics import YOLO
    path=resolve_model_path(os.getenv("YOLO_CHECKPOINT",""))
    if not path or not Path(path).is_file(): raise FileNotFoundError(f"Checkpoint not found: {path or '(path not configured)'}")
    y=YOLO(path)
    names=y.names
    if isinstance(names,dict): names=[names[i] for i in sorted(names)]
    if list(names)!=YOLO_EXPECTED: raise ValueError(f"YOLO class order mismatch. Expected {YOLO_EXPECTED}; checkpoint reports {names}")
    return {"model":y,"classes":list(names),"path":path}
def init_models():
    loaders={"Acne severity":load_acne,"Skin type":load_skin_type,"Skin concerns":load_yolo}
    for name,fn in loaders.items():
        try: models_state[name]={"status":"ok","error":None,**fn()}
        except Exception as e:
            models_state[name]={"status":"unavailable","error":err(e)}
@app.on_event("startup")
def startup(): init_models()
@app.get("/api/health")
def health():
    return {"status":"ok","device":str(DEVICE),"models":{n:{"status":m.get("status"),"error":m.get("error"),"checkpoint":m.get("path")} for n,m in models_state.items()}}
def preprocess(file_bytes:bytes,size:int):
    im=Image.open(io.BytesIO(file_bytes)); im=ImageOps.exif_transpose(im).convert("RGB")
    tf=transforms.Compose([transforms.Resize((size,size)),transforms.ToTensor(),transforms.Normalize(MEAN,STD)])
    return tf(im).unsqueeze(0).to(DEVICE)
def infer_classifier(entry, image_bytes, size):
    if entry.get("status")!="ok": return {"status":"unavailable","error":entry.get("error","Model did not load")}
    try:
        x=preprocess(image_bytes,size)
        with torch.inference_mode(): logits=entry["model"](x); probs=torch.softmax(logits,dim=1)[0].cpu().numpy()
        ix=int(np.argmax(probs))
        return {"status":"ok","prediction":entry["classes"][ix],"confidence":float(probs[ix]),"probabilities":[{"class_name":str(c),"probability":float(p)} for c,p in zip(entry["classes"],probs)]}
    except Exception as e: return {"status":"error","error":err(e)}
def infer_yolo(entry,image_bytes):
    if entry.get("status")!="ok": return {"status":"unavailable","error":entry.get("error","Model did not load")}
    try:
        image=Image.open(io.BytesIO(image_bytes)); image=ImageOps.exif_transpose(image).convert("RGB")
        conf=float(os.getenv("YOLO_CONFIDENCE","0.35"))
        result=entry["model"].predict(source=np.array(image),imgsz=512,conf=conf,verbose=False)[0]
        det=[]
        if result.boxes is not None:
            for b in result.boxes:
                idx=int(b.cls.item()); det.append({"class_name":entry["classes"][idx],"confidence":float(b.conf.item()),"box":[float(x) for x in b.xyxy[0].tolist()]})
        return {"status":"ok","prediction":f"{len(det)} detection(s)" if det else "No detections at the configured threshold","detections":det,"note":"No detections do not mean skin is clear."}
    except Exception as e: return {"status":"error","error":err(e)}

def build_ingredient_guidance(allergies, goal, acne_result=None, yolo_result=None, skin_result=None, reactions=""):
    """Build profile-specific product categories from questionnaire and successful model outputs.

    This is deterministic rule-based guidance, not a product-ranking model or diagnosis.
    It returns concrete product types (face wash, serum, cream, sunscreen) with a reason.
    """
    allergy_terms = {str(x).strip().lower() for x in (allergies or []) if str(x).strip()}
    reaction_text = str(reactions or "").lower()
    skin_label = str((skin_result or {}).get("prediction", "")).lower() if (skin_result or {}).get("status") == "ok" else ""
    acne_label = str((acne_result or {}).get("prediction", "")).lower() if (acne_result or {}).get("status") == "ok" else ""
    detected = [str(d.get("class_name", "")).lower() for d in ((yolo_result or {}).get("detections", []) if (yolo_result or {}).get("status") == "ok" else [])]

    dry = goal == "dryness" or "dry" in skin_label
    oily = goal == "oiliness" or "oily" in skin_label
    sensitive = goal == "redness" or "sensitive" in skin_label or any(
        term in reaction_text for term in ("sensitive", "irritat", "reaction", "stinging", "burning", "rash")
    )
    blackheads = any("blackhead" in d or "enlarged pore" in d for d in detected)
    whiteheads = any("whitehead" in d for d in detected)
    redness = any("redness" in d for d in detected)
    dark_circles = any("dark circle" in d for d in detected)
    wrinkles = any("wrinkle" in d for d in detected)
    clogged = goal == "texture" or blackheads or whiteheads
    acne_flag = goal == "blemishes" or whiteheads or any(w in acne_label for w in ("moderate", "severe", "very severe"))
    pigmentation = goal == "aging" or dark_circles

    def blocked(ingredient):
        ingredient = ingredient.lower().replace("-", " ")
        aliases = {
            "salicylic acid": ("salicylic", "bha"),
            "benzoyl peroxide": ("benzoyl peroxide",),
            "niacinamide": ("niacinamide",),
            "fragrance": ("fragrance", "perfume", "parfum"),
            "sunscreen filters": ("sunscreen", "sunblock"),
            "vitamin c": ("vitamin c", "ascorbic"),
            "retinol": ("retinol", "retinoid"),
            "glycolic acid": ("glycolic", "aha"),
        }
        terms = aliases.get(ingredient, (ingredient,))
        return any(any(t in item for t in terms) for item in allergy_terms) or any(t in reaction_text for t in terms)

    items = []
    def add(category, product_type, ingredients, reason, usage):
        # Do not recommend a product when its defining active is a reported trigger.
        if any(blocked(i) for i in ingredients):
            return
        items.append({
            "product_type": product_type,
            "category": category,
            "look_for": ", ".join(ingredients) if ingredients else "Mild, fragrance-free formula",
            "best_for": reason,
            "reason": reason,
            "how_to_use": usage,
        })

    # Cleanser is selected from the skin profile rather than returning a fixed list.
    if sensitive or dry:
        add("Cleanser", "Gentle hydrating face wash", ["Glycerin", "mild fragrance-free surfactants"],
            "Chosen because the profile indicates dryness or sensitivity; a stripping cleanser may worsen tightness.",
            "Use a small amount with lukewarm water. Stop if it stings or worsens irritation.")
    elif oily or clogged:
        if clogged and not sensitive and not dry and not blocked("salicylic acid"):
            add("Cleanser", "Salicylic-acid face wash (0.5–2%)", ["Salicylic acid"],
                "Chosen because blackheads, enlarged pores, or a clogged-pore goal were reported or detected.",
                "Start according to the product label and reduce frequency if dryness or irritation develops.")
        else:
            add("Cleanser", "Gentle gel face wash", ["Mild surfactants"],
                "Chosen to cleanse oily or combination skin without relying on a potentially irritating active.",
                "Cleanse gently; avoid scrubbing or repeatedly washing to remove oil.")
    else:
        add("Cleanser", "Gentle daily face wash", ["Mild surfactants", "glycerin"],
            "Chosen as a basic cleanser because no stronger cleansing need was established.",
            "Use gently with lukewarm water.")

    # Serums are selected for the actual concerns. Sensitive profiles get a simpler hydrator.
    if sensitive:
        add("Serum", "Hydrating serum", ["Hyaluronic acid", "glycerin"],
            "Chosen to support hydration while keeping the routine simple for a reactive-skin profile.",
            "Apply to slightly damp skin, then moisturize. Introduce one new product at a time.")
    elif dry:
        add("Serum", "Hydrating serum", ["Hyaluronic acid", "glycerin"],
            "Chosen to address the dryness or tightness goal before moisturizer.",
            "Apply to slightly damp skin, then seal with moisturizer.")
    elif oily or clogged:
        add("Serum", "Niacinamide serum (2–5%)", ["Niacinamide"],
            "Chosen for oiliness and the appearance of visible pores; it is not a treatment for every acne type.",
            "Use as directed, starting once daily or less often if needed. Stop if irritation occurs.")
    elif pigmentation:
        add("Serum", "Vitamin C serum", ["Vitamin C"],
            "Chosen for an uneven-tone or pigmentation-related goal; results vary and sunscreen remains important.",
            "Introduce gradually in the morning and stop if irritation occurs.")
    elif wrinkles:
        add("Serum", "Peptide serum", ["Peptides"],
            "Chosen as a supportive option for the appearance of fine lines.",
            "Use according to the label; avoid adding multiple new actives at once.")
    else:
        add("Serum", "Hydrating serum", ["Hyaluronic acid", "glycerin"],
            "Chosen to support basic hydration when no specific active-treatment need is established.",
            "Apply to slightly damp skin, then moisturize.")

    # Moisturizer/cream texture is based on dryness/oiliness and sensitivity.
    if dry or sensitive:
        add("Moisturizer", "Ceramide barrier-repair cream", ["Ceramides", "glycerin", "dimethicone"],
            "Chosen because dryness or sensitivity calls for a more protective, barrier-supporting texture.",
            "Apply after serum and whenever skin feels dry. Choose fragrance-free if fragrance is a trigger.")
    elif oily:
        add("Moisturizer", "Lightweight oil-free gel moisturizer", ["Glycerin", "hyaluronic acid"],
            "Chosen because oily skin still needs hydration, but may prefer a lighter texture.",
            "Apply a thin layer after serum; adjust the amount for comfort.")
    else:
        add("Moisturizer", "Lightweight ceramide lotion", ["Ceramides", "glycerin"],
            "Chosen as a balanced moisturizer for the available profile.",
            "Apply after serum to maintain hydration.")

    if acne_flag and not sensitive and not dry and not blocked("benzoyl peroxide"):
        add("Acne treatment", "Benzoyl-peroxide spot treatment (2.5%)", ["Benzoyl peroxide"],
            "Chosen because the acne classifier or detected whiteheads indicate an acne-related concern; it is not a diagnosis.",
            "Use only as directed on the label and introduce cautiously. It can irritate skin and bleach fabric; seek professional advice for severe or persistent acne.")
    elif acne_flag and not sensitive and not dry and clogged and not blocked("salicylic acid"):
        add("Acne treatment", "Salicylic-acid leave-on treatment (0.5–2%)", ["Salicylic acid"],
            "Chosen for clogged-pore concerns when a leave-on treatment is suitable and not a reported trigger.",
            "Follow the product label and avoid combining it with several other exfoliating actives.")

    if dark_circles and not sensitive and not blocked("caffeine"):
        add("Eye care", "Caffeine eye serum", ["Caffeine"],
            "Chosen because dark-circle or under-eye concern was detected; topical products may only modestly affect appearance.",
            "Apply a small amount as directed, avoiding the eye itself. Stop if irritation occurs.")

    if not blocked("sunscreen filters"):
        items.append({
            "product_type": "Broad-spectrum sunscreen SPF 30+", "category": "Sunscreen",
            "look_for": "Broad-spectrum UVA/UVB protection; choose a formula you tolerate",
            "best_for": "Daytime UV protection and helping prevent uneven tone from worsening",
            "reason": "Included as the daytime protection step; select a formula compatible with your sensitivities.",
            "how_to_use": "Use and reapply according to the product label. If sunscreen has caused a reaction, do not force the suspected product; use shade, a hat and protective clothing and ask a clinician/pharmacist about alternatives."
        })
    else:
        items.append({
            "product_type": "Sun protection without the suspected sunscreen trigger", "category": "Sun protection",
            "look_for": "Shade, a wide-brimmed hat and protective clothing",
            "best_for": "Daytime UV risk reduction when sunscreen is a reported trigger",
            "reason": "A sunscreen sensitivity was reported, so the routine does not recommend a sunscreen formula blindly.",
            "how_to_use": "Use shade and protective clothing; ask a clinician or pharmacist about suitable sunscreen alternatives."
        })

    rationale = []
    if goal != "balanced": rationale.append(f"Questionnaire goal: {goal}.")
    if skin_label: rationale.append(f"Skin-type model output: {skin_result.get('prediction')}.")
    if acne_label: rationale.append(f"Acne-severity model output: {acne_result.get('prediction')}.")
    if detected: rationale.append("Detected concern labels: " + ", ".join(sorted(set(detected))) + ".")
    if allergy_terms: rationale.append("Reported allergy/sensitivity selections were applied as exclusions where they matched product ingredients.")
    if reaction_text: rationale.append("Previous reaction notes were checked for named ingredient triggers.")

    return {
        "title": "Your personalized product routine",
        "personalization_basis": rationale or ["No specific concern was established; a simple baseline routine was selected."],
        "items": items,
        "note": "These are specific product types and example active ingredients, not brand endorsements or a medical prescription. Model outputs are not diagnoses. Check the complete ingredient list, follow local product labels, introduce one new product at a time, and stop if irritation occurs. Seek professional advice for severe, persistent, painful, scarring or rapidly worsening concerns."
    }

def build_advice(allergies, reactions, sun, goal, acne_result=None, yolo_result=None, skin_result=None):
    allergy_text=", ".join(allergies) if allergies else "No allergy options selected"
    safety=["Known allergies and previous reactions take priority. Check complete ingredient lists; the checklist is not exhaustive.","Patch testing cannot guarantee no reaction. Stop using a product that causes a reaction and seek appropriate advice.","Photo model outputs are not diagnoses. Seek professional assessment for severe, persistent, painful, scarring, rapidly worsening or infection-like concerns."]
    if reactions.strip(): safety.insert(0,"Previous reaction note provided: "+reactions.strip()[:500]+". Avoid known triggers and seek clinician/pharmacist guidance if the trigger is uncertain.")
    morning=["Cleanse gently if needed; avoid harsh scrubbing.","Use a moisturizer you tolerate."]
    if sun=="none": morning.append("You selected that you do not use sun protection. Consider shade, a hat and protective clothing when outdoors; if you wish to try sunscreen, choose one you tolerate and introduce cautiously.")
    elif sun=="avoid": morning.append("You reported avoiding sun protection because of sensitivity/reaction. Do not force a product that caused a reaction; consider shade and protective clothing and ask a clinician/pharmacist about tolerated options.")
    elif sun=="rarely": morning.append("Consider shade, protective clothing and a broad-spectrum sunscreen you tolerate when appropriate.")
    elif sun=="sometimes" or sun=="usually": morning.append("Continue sun-protection habits that work for you, including shade and protective clothing; use a sunscreen you tolerate when appropriate.")
    elif sun=="unsure": morning.append("If unsure about sun protection, shade and protective clothing are practical options; a clinician/pharmacist can help if sunscreen has caused a reaction.")
    evening=["Cleanse gently to remove daily buildup.","Moisturize with a product you tolerate; introduce new products one at a time."]
    if allergies and allergies!=["No known allergies"]: safety.append("Selected allergy/sensitivity checklist: "+allergy_text+". This is not a verified medical allergy record.")
    if goal=="dryness": evening.append("Avoid very hot water and products that leave skin feeling tight.")
    elif goal=="oiliness": evening.append("Avoid aggressive stripping; oily skin can still benefit from a light moisturizer.")
    elif goal=="redness": evening.append("Keep the routine simple and pause products that sting or worsen redness.")
    return {"morning":morning,"evening":evening,"safety":safety,"ingredients":build_ingredient_guidance(allergies, goal, acne_result=acne_result, yolo_result=yolo_result, skin_result=skin_result, reactions=reactions)}
@app.post("/api/analyze")
async def analyze(full_face:UploadFile=File(...), skin_region:UploadFile=File(...), age:str=Form(...), allergies:str=Form("[]"), previous_reactions:str=Form(""), sun_protection:str=Form("unsure"), skin_goal:str=Form("balanced"), notes:str=Form("")):
    if age not in {"16-17","18-24","25-34","35-44","45+"}: return {"error":"Age eligibility could not be confirmed."}
    full_bytes=await full_face.read(); region_bytes=await skin_region.read()
    try: selected=json.loads(allergies)
    except Exception: selected=[]
    acne=infer_classifier(models_state.get("Acne severity",{}),full_bytes,224)
    skin=infer_classifier(models_state.get("Skin type",{}),region_bytes,int(models_state.get("Skin type",{}).get("image_size",384)))
    yolo=infer_yolo(models_state.get("Skin concerns",{}),full_bytes)
    return {"date":None,"acne":acne,"skin_type":skin,"yolo":yolo,"advice":build_advice(selected,previous_reactions,sun_protection,skin_goal,acne_result=acne,yolo_result=yolo,skin_result=skin),"notes_received":bool(notes.strip()),"disclaimer":"Educational outputs only; not a diagnosis. No detections do not mean skin is clear."}
