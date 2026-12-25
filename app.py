import os, shutil, subprocess, tempfile, time, uuid, asyncio
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from PIL import Image, ImageOps
from pypdf import PdfWriter
ROOT=Path(__file__).parent/'results'; ROOT.mkdir(exist_ok=True)
LIMIT=20*1024*1024
Image.MAX_IMAGE_PIXELS=20_000_000

def cleanup():
    for p in ROOT.iterdir():
        if p.is_file() and time.time()-p.stat().st_mtime>3600: p.unlink(missing_ok=True)
@asynccontextmanager
async def lifespan(app):
    async def loop():
        while True:
            cleanup(); await asyncio.sleep(60)
    task=asyncio.create_task(loop())
    yield
    task.cancel()
app=FastAPI(title='File Converter API',version='1.3.1',lifespan=lifespan,docs_url=None)
async def save(file, path):
    data=await file.read(LIMIT+1)
    if len(data)>LIMIT: raise HTTPException(413,'Файл превышает 20 МБ')
    path.write_bytes(data)
def result(path):
    return {'id':path.name,'download_url':'/download/'+path.name,'size':path.stat().st_size}
def office():
    return os.getenv('SOFFICE') or shutil.which('soffice') or r'C:\Program Files\LibreOffice\program\soffice.exe'
async def convert_one(file,target,quality=85):
    source=Path(file.filename or '').suffix.lower().lstrip('.')
    target=target.lower().replace('jpg','jpeg'); source=source.replace('jpg','jpeg')
    formats={'png','jpeg','webp'}
    if not ((source in formats and target in formats) or (source=='docx' and target=='pdf')): raise HTTPException(415,'Неподдерживаемая пара форматов')
    out=ROOT/(uuid.uuid4().hex+'.'+target)
    try:
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d); inp=folder/('input.'+source); await save(file,inp)
            if source=='docx':
                await asyncio.to_thread(subprocess.run,[office(),'-env:UserInstallation='+ (folder/'profile').as_uri(),'--headless','--convert-to','pdf','--outdir',d,str(inp)],check=True,timeout=60,capture_output=True)
                shutil.copyfile(folder/'input.pdf',out)
            else:
                with Image.open(inp) as im:
                    if im.format.lower()!=source: raise ValueError('Несоответствие формата')
                    if im.width*im.height>20_000_000: raise ValueError('Слишком большое изображение')
                    im=ImageOps.exif_transpose(im)
                    if target=='jpeg':
                        rgba=im.convert('RGBA'); bg=Image.new('RGB',rgba.size,'white'); bg.paste(rgba,mask=rgba.getchannel('A')); im=bg
                    im.save(out,format=target.upper(), **({"quality":quality} if target in {"jpeg","webp"} else {}))
        return result(out)
    except HTTPException: raise
    except FileNotFoundError: raise HTTPException(503,'Установите LibreOffice или проверьте входной документ')
    except Exception: raise HTTPException(422,'Не удалось преобразовать файл: проверьте его содержимое')
@app.post('/convert')
async def convert(file:UploadFile=File(...),target:str=Form(...),quality:int=Form(85,ge=1,le=100)):
    return await convert_one(file,target,quality)
@app.post('/batch')
async def batch(files:list[UploadFile]=File(...),target:str=Form(...),quality:int=Form(85,ge=1,le=100)):
    if len(files)>10: raise HTTPException(413,'Не более 10 файлов')
    return [await convert_one(f,target,quality) for f in files]
@app.post('/merge')
async def merge(files:list[UploadFile]=File(...)):
    if not 2<=len(files)<=10: raise HTTPException(400,'Выберите от 2 до 10 PDF')
    out=ROOT/(uuid.uuid4().hex+'.pdf')
    try:
        with tempfile.TemporaryDirectory() as d:
            writer=PdfWriter()
            for i,f in enumerate(files):
                if Path(f.filename or '').suffix.lower()!='.pdf': raise HTTPException(415,'Только PDF')
                p=Path(d)/f'{i}.pdf'; await save(f,p); writer.append(str(p))
            writer.write(str(out)); writer.close()
        return result(out)
    except HTTPException: raise
    except Exception: raise HTTPException(422,'Некорректный PDF')
@app.get('/download/{id}')
def download(id:str):
    import re
    if not re.fullmatch(r'[a-f0-9]{32}\.(pdf|png|jpeg|webp)',id): raise HTTPException(404,'Файл не найден')
    p=ROOT/id
    if not p.is_file(): raise HTTPException(404,'Файл не найден')
    return FileResponse(p,filename='converted'+p.suffix)
@app.get('/',response_class=HTMLResponse)
def home():
    return (Path(__file__).parent / 'interface.html').read_text(encoding='utf-8')

@app.get('/favicon.svg', include_in_schema=False)
def favicon():
    from fastapi.responses import Response
    return Response('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="6" fill="#272b30"/><path d="M6 11h20l-5-5m5 15H6l5 5" fill="none" stroke="#a9c5df" stroke-width="2.5"/></svg>',media_type='image/svg+xml')
@app.get('/docs', include_in_schema=False)
def docs():
    from fastapi.openapi.docs import get_swagger_ui_html
    page=get_swagger_ui_html(openapi_url=app.openapi_url,title='FileConverter — REST API',swagger_favicon_url='/favicon.svg')
    css="""<style>body{margin:0;background:#f4f5f6;font-family:Segoe UI,system-ui,sans-serif}.swagger-ui .topbar{background:#272b30}.swagger-ui .info .title{color:#20272e}.swagger-ui .opblock{border-radius:5px;box-shadow:none}.swagger-ui .btn{border-radius:5px}.fc-docs{background:#272b30;padding:14px 24px;color:#e8ebee;font:15px Segoe UI,sans-serif}.fc-docs a{color:#a9c5df;margin-right:24px}.swagger-ui .topbar{display:none}</style>"""
    html=page.body.decode().replace('</head>',css+'</head>').replace('<body>','<body><div class="fc-docs"><a href="/">← FileConverter</a>Документация REST API</div>')
    return HTMLResponse(html)
