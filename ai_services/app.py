
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from ultralytics import YOLO
from PIL import Image, UnidentifiedImageError
from pathlib import Path
import io

app = FastAPI(
    title="GreenBin AI Detection Service",
    description="E-waste object, component and material information service",
    version="1.1.0"
)

# React frontend access
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://greenbin-ten.vercel.app",
        "http://localhost:5173",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Load AI models from ai_services folder
BASE_DIR = Path(__file__).resolve().parent

model = YOLO(str(BASE_DIR / "yolov8n.pt"))
pcb_model = YOLO(str(BASE_DIR / "pcb_best.pt"))


# General material information based on detected object category.
# These are potential materials, NOT chemically detected substances.
MATERIAL_DATABASE = {
    "cell phone": {
        "category": "Mobile Phone",
        "potential_materials": [
            "Lithium-containing battery materials",
            "Copper",
            "Aluminium",
            "Gold and other precious metals in small electronic components",
            "Plastic and glass"
        ],
        "potential_risks": [
            "Damaged lithium-ion batteries may overheat or catch fire.",
            "Some electronic components may contain restricted hazardous substances."
        ],
        "disposal_guidance": [
            "Do not burn or dismantle the phone.",
            "Do not puncture or crush its battery.",
            "Send the device to an authorized e-waste collection centre."
        ]
    },
    "laptop": {
        "category": "Laptop",
        "potential_materials": [
            "Lithium-containing battery materials",
            "Copper",
            "Aluminium",
            "Plastic",
            "Glass and electronic circuit materials"
        ],
        "potential_risks": [
            "Damaged batteries may overheat or catch fire.",
            "Certain electronic components may contain restricted substances."
        ],
        "disposal_guidance": [
            "Do not dismantle or burn the device.",
            "Keep damaged batteries away from heat.",
            "Use an authorized e-waste recycler."
        ]
    },
    "tv": {
        "category": "Television",
        "potential_materials": [
            "Glass",
            "Copper",
            "Plastic",
            "Electronic circuit materials",
            "Potentially lead-containing materials in some older models"
        ],
        "potential_risks": [
            "Some older television components may contain hazardous substances.",
            "Broken screens and internal components can cause injury."
        ],
        "disposal_guidance": [
            "Do not break the screen or dismantle the television.",
            "Use an authorized e-waste collection centre."
        ]
    },
    "battery": {
        "category": "Battery",
        "potential_materials": [
            "Lithium-containing compounds in some battery types",
            "Nickel or cobalt in some battery chemistries",
            "Lead in lead-acid batteries",
            "Electrolytes and other battery chemicals"
        ],
        "potential_risks": [
            "Damaged batteries may leak, overheat or catch fire.",
            "Battery chemicals can be harmful if released."
        ],
        "disposal_guidance": [
            "Never puncture, crush or burn a battery.",
            "Keep damaged batteries away from heat.",
            "Use an authorized battery recycling facility."
        ]
    }
}


def get_material_info(detected_objects):
    """Return general material guidance for recognized e-waste categories."""

    for detected_name in detected_objects:
        name = detected_name.lower().strip()

        # Match recognized object categories
        for key, info in MATERIAL_DATABASE.items():
            if key in name or name in key:
                return {
                    "category": info["category"],
                    "potential_materials": info["potential_materials"],
                    "potential_risks": info["potential_risks"],
                    "disposal_guidance": info["disposal_guidance"],
                    "disclaimer": (
                        "These are potential materials associated with "
                        "this type of electronic product. Image detection "
                        "cannot confirm its actual chemical composition."
                    )
                }

    return {
        "category": "Electronic Waste",
        "potential_materials": [
            "Metals",
            "Plastic",
            "Glass",
            "Electronic circuit materials"
        ],
        "potential_risks": [
            "Some e-waste components may contain hazardous substances."
        ],
        "disposal_guidance": [
            "Do not burn or dismantle unknown electronic waste.",
            "Use an authorized e-waste recycler."
        ],
        "disclaimer": (
            "The material information is general guidance, not a "
            "chemical analysis of the uploaded object."
        )
    }


@app.get("/")
def home():
    return {
        "message": "GreenBin AI Service is running!",
        "status": "online"
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "object_model": "loaded",
        "component_model": "loaded",
        "material_information": "available"
    }


@app.post("/predict")
async def predict(file: UploadFile = File(...)):
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(
            status_code=415,
            detail="Please upload a valid image."
        )

    try:
        contents = await file.read()

        if not contents:
            raise HTTPException(
                status_code=400,
                detail="Uploaded image is empty."
            )

        image = Image.open(io.BytesIO(contents)).convert("RGB")

    except UnidentifiedImageError:
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is not a valid image."
        )

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Could not read image: {str(e)}"
        )

    finally:
        await file.close()

    try:
        # MODEL 1: General object detection
        results = model.predict(
            source=image,
            imgsz=416,
            conf=0.25,
            verbose=False
        )

        detections = []

        for box in results[0].boxes:
            class_id = int(box.cls[0])
            confidence = float(box.conf[0])

            detections.append({
                "class_id": class_id,
                "class_name": model.names[class_id],
                "confidence": round(confidence, 4),
                "bbox": [
                    round(float(value), 2)
                    for value in box.xyxy[0].tolist()
                ]
            })

        # MODEL 2: Electronic component detection
        pcb_results = pcb_model.predict(
            source=image,
            imgsz=416,
            conf=0.25,
            verbose=False
        )

        components = []

        for box in pcb_results[0].boxes:
            class_id = int(box.cls[0])
            confidence = float(box.conf[0])

            components.append({
                "component": pcb_model.names[class_id],
                "confidence": round(confidence, 4),
                "bbox": [
                    round(float(value), 2)
                    for value in box.xyxy[0].tolist()
                ]
            })

        # MATERIAL INFORMATION
        detected_objects = [
            item["class_name"] for item in detections
        ]

        material_info = get_material_info(detected_objects)

        return {
            "count": len(detections),
            "detections": detections,
            "component_count": len(components),
            "components": components,
            "hazards": material_info["potential_risks"],
            "material_info": material_info,
            "material_note": material_info["disclaimer"]
        }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Prediction failed: {str(e)}"
        )
