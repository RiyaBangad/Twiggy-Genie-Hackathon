import os,time,secrets,json
from collections import defaultdict,deque
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI,Depends,Header,HTTPException,Request
from fastapi.responses import StreamingResponse,FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,Field,field_validator
from typing import Literal
from sqlalchemy import select,delete
from sqlalchemy.exc import IntegrityError
from starlette.routing import Route
from .db import *
from .seed import seed,CITIES
from .auth import authenticate,hash_password,verify_password,token
from .commerce import invalidate,set_constraints,RuleError
from .tools import execute,SCHEMAS
from .agent import chat,history,mode
from .mcp_server import mcp,ProtectedMCP
@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    if os.getenv('SEED_DATA','true').lower()=='true':seed()
    async with mcp.session_manager.run():yield
app=FastAPI(title='Twiggy Genie',lifespan=lifespan)
def uid(authorization:str=Header(default='')):return authenticate(authorization)
Diet=Literal['veg','jain','eggetarian','nonveg']
class Profile(BaseModel):
    city:str='Pune';diet:Diet='veg';allergens:list[str]=Field(default_factory=list,max_length=30);budget:int=Field(500,gt=0,le=100000)
    @field_validator('city')
    @classmethod
    def city_valid(cls,v):
        for c in CITIES:
            if v.lower()==c.lower():return c
        raise ValueError('Choose a supported city')
class Signup(Profile):
    name:str=Field(min_length=1,max_length=100);email:str=Field(min_length=3,max_length=254);password:str=Field(min_length=8,max_length=128);address:str=Field('',max_length=300)
class Login(BaseModel):
    email:str;password:str=Field(max_length=128)
class Update(Profile):
    name:str=Field(min_length=1,max_length=100);address:str=Field('',max_length=300)
class ChatIn(BaseModel):message:str=Field(min_length=1,max_length=2000)
class ToolIn(BaseModel):arguments:dict=Field(default_factory=dict)
class Action(BaseModel):confirmation_id:str;approved:Literal[True]
class Rescue(BaseModel):changes:dict;approved:Literal[True]
limits=defaultdict(deque)
def limit(request,kind,n):
    # Single-process sliding window. Do not trust forwarded headers from arbitrary callers.
    key=(request.client.host if request.client else 'unknown',kind);q=limits[key];now=time.monotonic()
    while q and q[0]<now-60:q.popleft()
    if len(q)>=n:raise HTTPException(429,'Please retry in one minute')
    q.append(now)
def public(u):return {k:getattr(u,k) for k in ['name','email','city','address','diet','allergens','budget','constraints']}
@app.get('/api/health')
def health():
    return {
        'status': 'ok',
        'mode': mode(),
        'dataset': 'synthetic development catalogue',
        'database': engine.dialect.name
    }
@app.post('/api/signup')
def signup(p:Signup,request:Request):
    limit(request,'signup',10)
    if '@' not in p.email:raise HTTPException(422,'Email required')
    try:
        with transaction() as (s,_):
            u=User(**p.model_dump(exclude={'password','email'}),email=p.email.lower().strip(),password=hash_password(p.password));s.add(u);s.flush();return {'token':token(u.id)}
    except IntegrityError:raise HTTPException(409,'Account already exists')
@app.post('/api/login')
def login(p:Login,request:Request):
    limit(request,'login',20)
    with transaction() as (s,_):
        u=s.scalar(select(User).where(User.email==p.email.lower().strip()))
        if not u or not verify_password(p.password,u.password):raise HTTPException(401,'Invalid credentials')
        return {'token':token(u.id)}
@app.post('/api/eval/token')
def eval_token(p:Profile,request:Request):
    limit(request,'eval',int(os.getenv('EVAL_RATE_LIMIT','120')))
    with transaction() as (s,_):
        u=User(**p.model_dump(),name='Evaluation user',email=secrets.token_hex(16)+'@eval.invalid',password='disabled',address='Demo address');s.add(u);s.flush();return {'token':token(u.id)}
@app.get('/api/profile')
def profile(user=Depends(uid)):
    with transaction(user) as (_,u):return public(u)
@app.put('/api/profile')
def update(p:Update,user=Depends(uid)):
    with transaction(user) as (s,u):
        for k,v in p.model_dump().items():setattr(u,k,v)
        invalidate(s,u);return public(u)
@app.post('/api/tools/{name}')
def tool(name:str,p:ToolIn,user=Depends(uid)):
    if name in ('place_order','approve_high_value','cancel_order'):raise HTTPException(403,'Use explicit approval or order action endpoint')
    return execute(user,name,p.arguments).model_dump()
@app.post('/api/checkout/confirm')
def confirm(p:Action,user=Depends(uid)):return execute(user,'place_order',{'confirmation_id':p.confirmation_id})
@app.post('/api/checkout/extra')
def extra(p:Action,user=Depends(uid)):return execute(user,'approve_high_value',{'confirmation_id':p.confirmation_id})
@app.post('/api/rescue/approve')
def rescue(p:Rescue,user=Depends(uid)):
    if set(p.changes)-{'budget','max_eta'}:raise HTTPException(400,'Only budget or ETA can be relaxed')
    try:return {'ok':True,'data':set_constraints(user,p.changes,True)}
    except RuleError as e:return {'ok':False,'error':str(e)}
@app.get('/api/orders')
def orders(user=Depends(uid)):
    from .commerce import order_dict
    with transaction(user) as (s,u):return [order_dict(o) for o in s.scalars(select(Order).where(Order.user_id==user).order_by(Order.created.desc()))]
@app.post('/api/orders/{oid}/cancel')
def cancel(oid:str,user=Depends(uid)):return execute(user,'cancel_order',{'order_id':oid})
@app.post('/api/request/reset')
def reset(p:dict,user=Depends(uid)):
    if p.get('approved') is not True:raise HTTPException(400,'Explicit reset approval required')
    with transaction(user) as (s,u):
        s.execute(delete(Cart).where(Cart.user_id==user));s.execute(delete(Message).where(Message.user_id==user));u.constraints={};invalidate(s,u)
    return {'ok':True}
@app.get('/api/history')
def hist(user=Depends(uid)):return history(user)
@app.post('/api/chat')
def send(p:ChatIn,user=Depends(uid)):
    return StreamingResponse((json.dumps(e,ensure_ascii=False)+'\n' for e in chat(user,p.message)),media_type='application/x-ndjson')
@app.get('/api/evaluation')
def evaluation():
    p=Path(__file__).resolve().parents[1]/'data'/'evaluation_results.json'
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {'status':'not run'}
app.router.routes.append(Route('/mcp',endpoint=ProtectedMCP()))
DIST=Path(__file__).resolve().parents[1]/'frontend'/'dist'
if DIST.exists():
    app.mount('/assets',StaticFiles(directory=DIST/'assets'),name='assets')
    @app.get('/{path:path}')
    def frontend(path:str):
        if path.startswith('api/') or path=='mcp':raise HTTPException(404)
        return FileResponse(DIST/'index.html')
