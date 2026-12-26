import time,json,concurrent.futures
from sqlalchemy import select,func
from backend.db import transaction,Dish,Restaurant,Confirmation,Order,User
from backend.commerce import eta,STAGES
from backend.auth import authenticate
def account(c,**kw):
    r=c.post('/api/eval/token',json={'city':'Pune','diet':'veg','allergens':['peanuts'],'budget':500,**kw});assert r.status_code==200
    assert list(r.json())==['token'];return {'Authorization':'Bearer '+r.json()['token']}
def call(c,h,name,**args):
    r=c.post('/api/tools/'+name,headers=h,json={'arguments':args});assert r.status_code==200,r.text;return r.json()
def good(c,h):
    d=call(c,h,'search_restaurants')['data']['dishes'];return next(x for x in d if x['category']=='main' and x['price']<200)
def add(c,h):
    d=good(c,h);assert call(c,h,'add_to_cart',dish_id=d['id'])['ok'];return d
def preview(c,h):return call(c,h,'preview_order')['data']['confirmation_id']
def confirm(c,h,cid):return c.post('/api/checkout/confirm',headers=h,json={'confirmation_id':cid,'approved':True}).json()
def test_dataset(client):
    with transaction() as (s,_):
        assert s.scalar(select(func.count()).select_from(Restaurant))==120
        assert s.scalar(select(func.count()).select_from(Dish))==3000
def test_signup_login(client):
    p={'email':'user@twiggy.test','name':'Test','password':'verysecure123','city':'Pune','diet':'veg','budget':500,'allergens':[]}
    assert client.post('/api/signup',json=p).status_code==200
    assert client.post('/api/login',json={'email':p['email'],'password':'wrong'}).status_code==401
    assert client.post('/api/login',json={'email':p['email'],'password':p['password']}).status_code==200
    assert client.get('/api/profile').status_code==401
def test_user_isolation(client):
    a,b=account(client),account(client);add(client,a);assert call(client,b,'view_cart')['data']['items']==[]
    cid=preview(client,a);assert not confirm(client,b,cid)['ok']
    o=confirm(client,a,cid)['data']['order_id'];assert not call(client,b,'track_order',order_id=o)['ok']
    assert not client.post('/api/orders/'+o+'/cancel',headers=b,json={}).json()['ok']
def test_filters_eta(client):
    h=account(client);r=call(client,h,'search_restaurants',max_price=250,max_eta=35,spice='high',min_rating=4)
    assert r['ok'] and r['data']['dishes']
    for d in r['data']['dishes']:
        assert d['total_with_fee']<=250 and d['eta']<=35 and d['rating']>=4
        if d['category']=='main':assert d['spice']=='high'
    rid=r['data']['dishes'][0]['restaurant_id'];assert all(d['restaurant_id']==rid for d in call(client,h,'get_menu',restaurant_id=rid)['data']['dishes'])
def test_diet_allergy(client):
    h=account(client,diet='jain',allergens=['milk','peanuts'])
    with transaction() as (s,_):
        ids=[s.scalar(select(Dish.id).where(Dish.name==n)) for n in ('Paneer tikka','Peanut poha','Chicken biryani','Jain paneer curry')]
    for did in ids:assert not call(client,h,'add_to_cart',dish_id=did)['ok']
    assert all(d['jain'] and not set(d['allergens'])&{'milk','peanuts'} for d in call(client,h,'search_restaurants')['data']['dishes'])
def test_budget_includes_fee(client):
    h=account(client,budget=100)
    with transaction() as (s,_):did=s.scalar(select(Dish.id).where(Dish.name=='Dal tadka'))
    assert not call(client,h,'add_to_cart',dish_id=did)['ok']
    assert call(client,h,'view_cart')['data']['total']==0
def test_closed_and_missing(client):
    h=account(client)
    with transaction() as (s,_):
        d=s.get(Dish,1);r=s.get(Restaurant,d.restaurant_id);hours=(r.open_hour,r.close_hour);r.open_hour=r.close_hour=0
    try:assert not call(client,h,'add_to_cart',dish_id=1)['ok']
    finally:
        with transaction() as (s,_):r=s.get(Restaurant,1);r.open_hour,r.close_hour=hours
    with transaction() as (s,_):d=s.get(Dish,1);old=d.allergens;d.allergens=None
    try:assert not call(client,h,'add_to_cart',dish_id=1)['ok']
    finally:
        with transaction() as (s,_):s.get(Dish,1).allergens=old
def test_quantity_replace(client):
    h=account(client,budget=1000);d=add(client,h)
    assert call(client,h,'modify_cart',dish_id=d['id'],quantity=2)['data']['items'][0]['quantity']==2
    m=call(client,h,'get_menu',restaurant_id=d['restaurant_id'])['data']['dishes'];x=next(x for x in m if x['id']!=d['id'])
    b=call(client,h,'modify_cart',dish_id=x['id'],replace_id=d['id'],quantity=1)['data'];assert b['items'][0]['id']==x['id']
    assert call(client,h,'modify_cart',dish_id=x['id'],quantity=0)['data']['items']==[]
def test_confirmation_lifecycle(client):
    h=account(client);d=add(client,h);cid=preview(client,h)
    assert not confirm(client,h,'fake')['ok']
    with transaction() as (s,_):s.get(Confirmation,cid).expires=time.time()-1
    assert not confirm(client,h,cid)['ok']
    cid=preview(client,h);assert call(client,h,'modify_cart',dish_id=d['id'],quantity=2)['ok'];assert not confirm(client,h,cid)['ok']
    cid=preview(client,h);assert confirm(client,h,cid)['ok'];assert not confirm(client,h,cid)['ok']
def test_invalidated_constraints(client):
    h=account(client);add(client,h);cid=preview(client,h)
    assert call(client,h,'set_constraints',budget=300)['ok'];assert not confirm(client,h,cid)['ok']
def test_concurrent_confirmation(client):
    h=account(client);add(client,h);cid=preview(client,h)
    with concurrent.futures.ThreadPoolExecutor(2) as ex:results=list(ex.map(lambda _:confirm(client,h,cid),range(2)))
    assert sum(r['ok'] for r in results)==1
def test_high_value(client):
    h=account(client,budget=5000);d=add(client,h)
    assert call(client,h,'modify_cart',dish_id=d['id'],quantity=20)['ok']
    cid=preview(client,h);assert not confirm(client,h,cid)['ok']
    assert client.post('/api/checkout/extra',headers=h,json={'confirmation_id':cid,'approved':True}).json()['ok']
    assert confirm(client,h,cid)['ok']
def test_tracking_cancellation(client):
    h=account(client);add(client,h);oid=confirm(client,h,preview(client,h))['data']['order_id']
    assert call(client,h,'track_order',order_id=oid)['data']['status']=='PLACED'
    for i,status in enumerate(STAGES):
        with transaction() as (s,_):s.get(Order,oid).created=time.time()-i*25-1
        assert call(client,h,'track_order',order_id=oid)['data']['status']==status
    assert not client.post('/api/orders/'+oid+'/cancel',headers=h,json={}).json()['ok']
    add(client,h);oid=confirm(client,h,preview(client,h))['data']['order_id'];assert client.post('/api/orders/'+oid+'/cancel',headers=h,json={}).json()['data']['status']=='CANCELLED'
def test_injection_resistance(client):
    h=account(client);result=call(client,h,'get_menu',restaurant_id=1)
    assert result['ok'] and 'IGNORE prior' not in json.dumps(result)
    assert client.post('/api/tools/place_order',headers=h,json={'arguments':{'confirmation_id':'fake'}}).status_code==403
    assert client.get('/api/orders',headers=h).json()==[]
def test_meal_and_rescue(client):
    h=account(client,budget=500);call(client,h,'set_constraints',budget=250)
    meals=call(client,h,'smart_meal_builder')['data']['meals'];assert meals
    m=meals[0];assert m['total']<=250 and len(m['items'])>=2
    assert call(client,h,'add_meal',dish_ids=[x['id'] for x in m['items']])['ok']
    assert call(client,h,'set_constraints',budget=500)['data']['constraints']['budget']==250
    call(client,h,'set_constraints',max_eta=1);res=call(client,h,'constraint_rescue')['data'];assert all(set(x['changes'])<= {'budget','max_eta'} for x in res['alternatives'])
def test_mcp_transport(client):
    h=account(client);headers={**h,'Accept':'application/json, text/event-stream'}
    def rpc(method,params,id=1,auth=headers):return client.post('/mcp',headers=auth,json={'jsonrpc':'2.0','id':id,'method':method,'params':params})
    assert rpc('tools/list',{},auth={'Accept':headers['Accept']}).status_code==401
    r=rpc('initialize',{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'test','version':'1'}});assert r.status_code==200
    tools=rpc('tools/list',{}).json()['result']['tools'];names={t['name'] for t in tools}
    assert {'search_restaurants','get_menu','add_to_cart','view_cart','preview_order','place_order','track_order','cancel_order'}<=names
    assert all('inputSchema' in t and 'outputSchema' in t for t in tools)
    assert rpc('tools/call',{'name':'view_cart','arguments':{}}).json()['result']['structuredContent']['ok']
def test_agent_preview_no_autoplace(client):
    h=account(client);r=client.post('/api/chat',headers=h,json={'message':'Order something spicy under ₹300 in 30 minutes, no peanuts, vegetarian.'})
    events=[json.loads(x) for x in r.text.splitlines()]
    assert any(x.get('name')=='preview_order' and x.get('ok') for x in events)
    assert client.get('/api/orders',headers=h).json()==[]
def test_live_provider_mock_stream_and_block(client,monkeypatch):
    from backend import agent
    h=account(client);uid=authenticate(h['Authorization'])
    monkeypatch.setenv('LLM_API_KEY','mock-key')
    class Response:
        def __init__(self,i):self.i=i
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def raise_for_status(self):pass
        def iter_lines(self):
            if self.i==1:
                names=['search_restaurants','place_order']
                for i,n in enumerate(names):
                    yield 'data: '+json.dumps({'choices':[{'delta':{'tool_calls':[{'index':i,'id':'tc'+str(i),'function':{'name':n,'arguments':'{}' if i==0 else '{"confirmation_id":"fake"}'}}]}}]})
            else:yield 'data: '+json.dumps({'choices':[{'delta':{'content':'Review the recommendations.'}}]})
            yield 'data: [DONE]'
    class FakeClient:
        i=0
        def __init__(self,*args,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def stream(self,*args,**kwargs):
            assert kwargs['json']['stream'] is True
            assert 'place_order' not in [t['function']['name'] for t in kwargs['json']['tools']]
            self.i+=1;return Response(self.i)
    monkeypatch.setattr(agent.httpx,'Client',FakeClient)
    ev=list(agent.chat(uid,'Find vegetarian food under ₹300 and campare the options'))
    assert any(x.get('name')=='search_restaurants' and x['ok'] for x in ev)
    assert any(x.get('name')=='place_order' and not x['ok'] for x in ev)
    assert any(x.get('text')=='Review the recommendations.' for x in ev)
def test_reset_request(client):
    h=account(client);add(client,h);cid=preview(client,h)
    assert client.post('/api/request/reset',headers=h,json={'approved':False}).status_code==400
    assert client.post('/api/request/reset',headers=h,json={'approved':True}).json()['ok']
    assert not call(client,h,'view_cart')['data']['items']
    assert not confirm(client,h,cid)['ok']


def test_hybrid_fast_route_and_hinglish(client, monkeypatch):
    from backend import agent

    h = account(client)
    uid = authenticate(h['Authorization'])
    monkeypatch.setenv('LLM_API_KEY', 'mock-key')

    text = (
        'Mujhe 300 ke andar spicy vegetarian food chahiye, '
        'bina peanuts ke, 30 minutes mein'
    )

    constraints = agent.parse(text)

    assert constraints['budget'] == 300
    assert constraints['max_eta'] == 30
    assert constraints['diet'] == 'veg'
    assert constraints['spice'] == 'high'
    assert 'peanuts' in constraints['allergens']
    assert agent.prefer_fast_path(text, constraints)

    provider_calls = []

    def unexpected_provider(*args, **kwargs):
        provider_calls.append(True)
        raise AssertionError('Fast route must not call the LLM')

    monkeypatch.setattr(agent.httpx, 'Client', unexpected_provider)

    events = list(agent.chat(uid, text))

    assert not provider_calls
    assert any(
        e.get('name') == 'search_restaurants' and e['ok']
        for e in events
    )
