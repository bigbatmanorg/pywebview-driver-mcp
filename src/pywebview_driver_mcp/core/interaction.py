import asyncio, time, base64
from ..contracts import DriverError

KEYS={**{f'F{i}':(f'F{i}',f'F{i}',111+i,'') for i in range(1,13)},'Insert':('Insert','Insert',45,''),'Enter':('Enter','Enter',13,'\r'),'Escape':('Escape','Escape',27,''),'Tab':('Tab','Tab',9,''),'Backspace':('Backspace','Backspace',8,''),'Delete':('Delete','Delete',46,''),'ArrowLeft':('ArrowLeft','ArrowLeft',37,''),'ArrowRight':('ArrowRight','ArrowRight',39,''),'ArrowUp':('ArrowUp','ArrowUp',38,''),'ArrowDown':('ArrowDown','ArrowDown',40,''),'Home':('Home','Home',36,''),'End':('End','End',35,''),'PageUp':('PageUp','PageUp',33,''),'PageDown':('PageDown','PageDown',34,''),'Space':(' ','Space',32,' ')}
MOD={'Alt':1,'Control':2,'Ctrl':2,'Meta':4,'Shift':8}
async def mouse(s,p,button='left',count=1):
    c=s.cdp;xy=dict(x=p['x'],y=p['y']);await c.call('Input.dispatchMouseEvent',dict(type='mouseMoved',**xy))
    try:await c.call('Input.dispatchMouseEvent',dict(type='mousePressed',button=button,clickCount=count,**xy))
    finally:await c.call('Input.dispatchMouseEvent',dict(type='mouseReleased',button=button,clickCount=count,**xy))

async def click(s,locator,button='left',count=1,timeout=5):
    _,p=await s.point(locator,timeout)
    for i in range(1,count+1):await mouse(s,p,button,i)
    return {'method':'CDP input','role':p['role'],'name':p['name']}

async def focus(s,locator,timeout=5):
    """Focus an actionable element without clicking it, so buttons are not triggered and the caret is not moved."""
    l,p=await s.point(locator,timeout)
    if not await s.script('focus',l):raise DriverError('UNSUPPORTED','Element cannot receive keyboard focus')
    return p

async def key(s,chord,count=1):
    s.require();*mods,k=chord.split('+');mask=0
    for m in mods:
        if m not in MOD:raise DriverError('INVALID_ARGUMENT','Unknown modifier')
        mask|=MOD[m]
    if k in KEYS: a,b,v,text=KEYS[k]
    elif len(k)==1:a=k;b='Key'+k.upper() if k.isalpha() else 'Digit'+k if k.isdigit() else '';v=ord(k.upper()[0]);text=k.upper() if mask&8 else k
    else:raise DriverError('INVALID_ARGUMENT','Unknown key')
    if mask&~8:text=''
    common=dict(key=a,code=b,windowsVirtualKeyCode=v,nativeVirtualKeyCode=v,modifiers=mask)
    for _ in range(count):
        try:await s.cdp.call('Input.dispatchKeyEvent',dict(type='keyDown' if text else 'rawKeyDown',**common,**({'text':text,'unmodifiedText':text} if text else {})))
        finally:await s.cdp.call('Input.dispatchKeyEvent',dict(type='keyUp',**common))

async def fill(s,locator,text,timeout=5):
    l,p=await s.point(locator,timeout)
    if p.get('readonly'):raise DriverError('DISABLED','Field is read-only')
    if p['role'] not in ('textbox','searchbox','spinbutton') or p['attributes'].get('type')=='file':raise DriverError('UNSUPPORTED','Fill requires an editable text control; use select or click for other controls')
    await mouse(s,p);await key(s,'Control+a');await key(s,'Backspace')
    if text:await s.cdp.call('Input.insertText',{'text':text})
    # Verify exact live element identity, including secrets, without echoing its value.
    good=await s.script('verify',l,text)
    if not good:raise DriverError('ASSERTION_FAILED','Filled value differs from requested value',outcome='unknown')
    return {'verified':True,'secret':p['secret'],'method':'CDP input'}

async def interact(s,request):
    s.require(); a=request.action;p=None;l=None
    if request.locator:l,p=await s.point(request.locator)
    if a=='hover':
        if not p:raise DriverError('INVALID_ARGUMENT','Hover requires locator')
        await s.cdp.call('Input.dispatchMouseEvent',dict(type='mouseMoved',x=p['x'],y=p['y']))
    elif a=='scroll':
        if p:x,y=p['x'],p['y']
        else:x,y=await s.cdp.js('[innerWidth/2,innerHeight/2]')
        await s.cdp.call('Input.dispatchMouseEvent',dict(type='mouseWheel',x=x,y=y,deltaX=request.dx,deltaY=request.dy))
    elif a=='type':
        if request.text is None:raise DriverError('INVALID_ARGUMENT','Text required')
        if p and not await s.script('focus',l):raise DriverError('UNSUPPORTED','Element cannot receive keyboard focus')
        await s.cdp.call('Input.insertText',{'text':request.text})
        return {'method':'CDP insertText'+('; DOM-assisted focus' if p else '')}
    elif a=='select':
        if not p or request.text is None:raise DriverError('INVALID_ARGUMENT','Select requires locator and option value')
        if not await s.script('selectValue',l,request.text):raise DriverError('INVALID_ARGUMENT','No enabled select option with this value')
        return {'method':'DOM-assisted input/change events; not native picker coverage'}
    return {'method':'CDP input'}

async def screenshot(s,locator=None):
    s.require();params={'format':'png'}
    if locator:
        _,p=await s.point(locator);scroll=await s.cdp.js('[scrollX,scrollY]');r=p['rect'];params['clip']=dict(x=max(0,r['x']+scroll[0]),y=max(0,r['y']+scroll[1]),width=r['width'],height=r['height'],scale=1)
    r=await s.cdp.call('Page.captureScreenshot',params,timeout=15); data=base64.b64decode(r['data'],validate=True)
    if len(data)>12*1024*1024:raise DriverError('UNSUPPORTED','Screenshot exceeds 12 MiB output limit')
    path=s.evidence.save(data,'png');return {'path':path,'bytes':len(data),'scope':'web content only; may contain sensitive visible data'},data
