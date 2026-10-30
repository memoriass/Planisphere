"""Create disposable, synthetic demo content in an EMPTY loopback PoC only."""
import io
import json
from pathlib import Path
import urllib.request
import http.cookiejar

from PIL import Image, ImageDraw

BASE = 'http://127.0.0.1:8787/api/gallery'
root = Path(__file__).resolve().parents[1]
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def request(path, data=None, *, method=None):
    payload = json.dumps(data).encode() if data is not None else None
    headers = {'Content-Type':'application/json','X-CSRF-Token':csrf} if payload else {}
    with opener.open(urllib.request.Request(BASE+path,data=payload,headers=headers,method=method)) as response:
        return json.load(response)


csrf = ''
session = request('/session')
csrf = session['csrf']
if not session['needsSetup']:
    raise SystemExit('Demo creation refused: this gallery already has an account. No data changed.')
request('/setup',{'name':'demo','password':'demo-gallery-only'})


def album(name, parent=None, public=False):
    return request('/albums',{'name':name,'parentId':parent,'visibility':'public' if public else 'private'})['id']


library = album('素材收藏 · 驗證範例')
games = album('遊戲素材',library)
characters = album('角色立繪',games)
details = album('服裝差分',characters)
album('場景與道具',games)
album('介面與圖示',games)
for i in range(25):
    album(f'素材分類 {i+1:02}',games)
album('私人草稿',library)
public = album('公開展示 · 測試圖片',public=True)
samples = root/'.runtime'/'samples'
samples.mkdir(parents=True,exist_ok=True)
palette = [(125,151,229),(195,130,187),(89,167,157),(201,164,110),(107,141,185),(169,144,205)]
for i in range(53):
    w,h = [(800,1000),(1000,700),(800,800),(900,650)][i%4]
    color = palette[i%len(palette)]
    image = Image.new('RGBA',(w,h),(24,29,41,255))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((w*.13,h*.16,w*.87,h*.79),radius=50,fill=(*color,255))
    draw.ellipse((w*.27,h*.23,w*.73,h*.63),fill=(30,38,61,255))
    draw.polygon([(w*.26,h*.65),(w*.5,h*.38),(w*.75,h*.65)],fill=(*color,255))
    draw.text((w*.12,h*.87),f'GALLERY / MATERIAL {i+1:02}',fill=(210,216,231,255),font_size=28)
    output=io.BytesIO();image.save(output,'PNG');content=output.getvalue()
    if i<3:
        (samples/f'material-{i+1:02}.png').write_bytes(content)
    boundary='GalleryDemoBoundary'
    body=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="material-{i+1:02}.png"\r\nContent-Type: image/png\r\n\r\n'.encode()+content+f'\r\n--{boundary}--\r\n'.encode())
    destination=characters if i<50 else public
    req=urllib.request.Request(f'{BASE}/albums/{destination}/media',data=body,headers={'X-CSRF-Token':csrf,'Content-Type':f'multipart/form-data; boundary={boundary}'})
    with opener.open(req) as response:
        assert response.status==201
(root/'.runtime'/'demo.json').write_text(json.dumps({'library':library,'games':games,'characters':characters,'details':details,'public':public}),encoding='utf-8')
print(f'Demo ready: /?scope=mine&album={characters}; 4 album levels, 53 synthetic pictures.')
