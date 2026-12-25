"""Network installation stage. This file is never imported by a running session."""
import hashlib
import subprocess
import threading
from backend import HOME, CANDIDATES, LocalAI, save_json
from resources import hardware

DATA = HOME/"tessdata"/"eng.traineddata"
DATA_URL = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata"
DATA_SHA = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"
ENCODER_URL = "https://huggingface.co/Xenova/all-MiniLM-L6-v2/resolve/main/"
CLIP_URL = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main/"
CLIP_FILES = (
    ("vision_model_quantized.onnx", "onnx/vision_model_quantized.onnx", "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299"),
    ("text_model_quantized.onnx", "onnx/text_model_quantized.onnx", "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a"),
    ("tokenizer.json", "tokenizer.json", "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd"),
)
ENCODER_FILES = (
    ("encoder.onnx", "onnx/model_quantized.onnx", "afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1"),
    ("tokenizer.json", "tokenizer.json", "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0"),
)


def install_encoder():
    (HOME/"sources").mkdir(exist_ok=True)
    install_bundle(HOME/"encoder",ENCODER_URL,ENCODER_FILES)
    install_bundle(HOME/"clip",CLIP_URL,CLIP_FILES)


def install_bundle(folder,url,files):
    folder.mkdir(exist_ok=True)
    for name,remote,expected in files:
        file=folder/name
        if file.is_file() and hashlib.sha256(file.read_bytes()).hexdigest()==expected:
            continue
        tmp=file.with_suffix(".download")
        subprocess.run(["curl.exe","-fsSL","--retry","3",url+remote,"-o",str(tmp)],check=True)
        if hashlib.sha256(tmp.read_bytes()).hexdigest()!=expected:
            raise RuntimeError("The local retrieval model failed file verification.")
        tmp.replace(file)


def install():
    system = hardware()
    print(system)
    save_json(HOME/"hardware.json",system)
    install_encoder()
    DATA.parent.mkdir(parents=True,exist_ok=True)
    if not DATA.exists() or hashlib.sha256(DATA.read_bytes()).hexdigest()!=DATA_SHA:
        tmp = DATA.with_suffix(".download")
        subprocess.run(["curl.exe","-fsSL","--retry","3",DATA_URL,"-o",str(tmp)],check=True)
        if hashlib.sha256(tmp.read_bytes()).hexdigest()!=DATA_SHA:
            raise RuntimeError("Tesseract English model verification failed.")
        tmp.replace(DATA)
    from screen import OCR
    ocr = OCR()
    ocr.tess.End()
    ocr.pool.shutdown()
    with LocalAI(threading.Event()) as ai:
        for tag in CANDIDATES:
            if tag not in ai.installed():
                print("Downloading",tag)
                ai.request("pull",{"model":tag,"stream":False},timeout=7200)
        models = ai.installed()
        if not models:
            raise RuntimeError("No local vision models found.")
        print("Installed:",models)
        save_json(HOME/"models.json",models)


if __name__=="__main__":
    install()
