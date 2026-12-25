from fastapi.testclient import TestClient
from app import app
from pathlib import Path
from PIL import Image
from io import BytesIO
c=TestClient(app)
S=Path(__file__).resolve().parents[1]/'samples'
def send(name,target,data):
    return c.post('/convert',files={'file':(name,data)},data={'target':target})
def test_images():
    r=send('test.png','jpeg',(S/'test.png').read_bytes()); assert r.status_code==200
    b=c.get(r.json()['download_url']); assert Image.open(BytesIO(b.content)).format=='JPEG'
    r=send('test.jpeg','png',b.content); assert r.status_code==200
    assert Image.open(BytesIO(c.get(r.json()['download_url']).content)).format=='PNG'
def test_docx():
    r=send('test.docx','pdf',(S/'test.docx').read_bytes()); assert r.status_code==200,r.text
    assert c.get(r.json()['download_url']).content.startswith(b'%PDF')
def test_invalid():
    assert send('test.txt','pdf',b'hello').status_code==415
    assert send('test.png','jpeg',b'bad').status_code==422
    assert c.get('/download/missing').status_code==404
