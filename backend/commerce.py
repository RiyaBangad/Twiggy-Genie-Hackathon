"""Shared deterministic commerce service. All writes serialized per user."""
import math, time, secrets, hashlib, json
from datetime import datetime
from zoneinfo import ZoneInfo
from sqlalchemy import select,delete
from .db import *
from .seed import CITIES
DIETS={'jain':{'jain'},'veg':{'jain','veg'},'eggetarian':{'jain','veg','eggetarian'},'nonveg':{'jain','veg','eggetarian','nonveg'}}
FEE=35
class RuleError(Exception):pass
def require(ok,msg):
    if not ok:raise RuleError(msg)
def normalize(a):
    aliases={'peanut':'peanuts','groundnut':'peanuts','groundnuts':'peanuts','dairy':'milk','egg':'eggs','gluten':'wheat','nut':'tree nuts','nuts':'tree nuts','moongfali':'peanuts','ground nut':'peanuts','ground nuts':'peanuts','peanut oil':'peanuts','doodh':'milk','anda':'eggs'}
    return aliases.get(str(a).strip().lower(),str(a).strip().lower())
def allowed(u,d):
    c=u.constraints or {}; diets=[u.diet,c.get('diet',u.diet)]
    if d.diet not in DIETS or any(d.diet not in DIETS[x] for x in diets):return 'Diet conflict or unknown diet'
    if 'jain' in diets and not d.jain:return 'Jain compatibility unknown or false'
    if not isinstance(d.allergens,list) or any(not isinstance(x,str) for x in d.allergens):return 'Allergen data missing'
    banned={normalize(x) for x in u.allergens+c.get('allergens',[])}
    if banned-{'peanuts','milk','eggs','wheat','soy','tree nuts','sesame','fish','shellfish','mustard'}:return 'Unrecognized allergen: verify catalogue information before ordering'
    if banned.intersection(normalize(x) for x in d.allergens):return 'Known allergen conflict'
    if not d.available:return 'Dish unavailable'
    return None
def is_open(r):
    hour=datetime.now(ZoneInfo('Asia/Kolkata')).hour
    return r.open_hour<=hour<r.close_hour if r.open_hour<r.close_hour else hour>=r.open_hour or hour<r.close_hour if r.open_hour!=r.close_hour else False
def eta(u,r,d):
    lat,lon=CITIES[u.city]; a=math.sin(math.radians(r.lat-lat)/2)**2+math.cos(math.radians(lat))*math.cos(math.radians(r.lat))*math.sin(math.radians(r.lon-lon)/2)**2
    return d.prep+5+math.ceil(6371*2*math.asin(min(1,math.sqrt(a)))/20*60)
def budget(u):return min(u.budget,u.constraints.get('budget',u.budget))
def item_data(u,r,d):
    return dict(id=d.id,name=d.name,restaurant_id=r.id,restaurant=r.name,cuisine=r.cuisine,rating=r.rating,category=d.category,diet=d.diet,jain=d.jain,allergens=d.allergens,spice=d.spice,price=d.price,eta=eta(u,r,d),total_with_fee=d.price+FEE,why=[f'Diet: {d.diet}', 'No listed allergen conflict (cross-contact not verified)',f'₹{d.price+FEE} including delivery fee',f'{eta(u,r,d)} min estimated',f'{d.spice} spice'])
def candidates(s,u,cuisine=None,spice=None,max_price=None,max_eta=None,min_rating=0,restaurant_id=None,category=None, relax=None, query=None):
    c=u.constraints or {}; limit=budget(u); time_limit=c.get('max_eta',120)
    if relax=='eta':time_limit=120
    if relax=='budget':limit=u.budget
    if max_price is not None:limit=min(limit,max_price)
    if max_eta is not None:time_limit=min(time_limit,max_eta)
    spice=spice or c.get('spice'); cuisine=cuisine or c.get('cuisine')
    q=select(Dish,Restaurant).join(Restaurant).where(Restaurant.city==u.city,Restaurant.rating>=min_rating)
    if restaurant_id:q=q.where(Restaurant.id==restaurant_id)
    rows=[]
    for d,r in s.execute(q):
        if query and query.lower() not in d.name.lower():continue
        if not is_open(r) or allowed(u,d) or (cuisine and cuisine.lower() not in r.cuisine.lower()) or (spice and d.spice!=spice and d.category=='main') or (category and category!=d.category):continue
        if d.price+FEE>limit or eta(u,r,d)>time_limit:continue
        rows.append(item_data(u,r,d))
    return sorted(rows,key=lambda x:(-x['rating'],x['eta'],x['price'],x['id']))
def cart(s,u):
    rows=[]; errors=[]; rest=set()
    for line,d,r in s.execute(select(Cart,Dish,Restaurant).join(Dish,Cart.dish_id==Dish.id).join(Restaurant,Dish.restaurant_id==Restaurant.id).where(Cart.user_id==u.id)):
        item=item_data(u,r,d);item['quantity']=line.quantity;rows.append(item);rest.add(r.id)
        reason=allowed(u,d)
        if reason:errors.append(reason)
        if not is_open(r):errors.append('Restaurant closed')
        if r.city!=u.city:errors.append('Restaurant outside delivery city')
        if eta(u,r,d)>u.constraints.get('max_eta',120):errors.append('Delivery ETA constraint exceeded')
        if d.category=='main' and u.constraints.get('spice') and d.spice!=u.constraints['spice']:errors.append('Spice constraint conflict')
        if u.constraints.get('cuisine') and u.constraints['cuisine'].lower() not in r.cuisine.lower():errors.append('Cuisine constraint conflict')
    rows.sort(key=lambda x:x['id'])
    subtotal=sum(x['price']*x['quantity'] for x in rows);fee=FEE if rows else 0;total=subtotal+fee
    if len(rest)>1:errors.append('Only one restaurant per order')
    if total>budget(u):errors.append(f'Order total ₹{total} exceeds budget ₹{budget(u)}')
    return dict(items=rows,subtotal=subtotal,fee=fee,total=total,budget=budget(u),eta=max([x['eta'] for x in rows],default=0),violations=sorted(set(errors)),revision=u.revision)
def invalidate(s,u):
    u.revision+=1
    s.execute(delete(Confirmation).where(Confirmation.user_id==u.id,Confirmation.used==False))
def fingerprint(u,b):
    stable={'user':u.id,'revision':u.revision,'city':u.city,'address':u.address,'diet':u.diet,'allergens':u.allergens,'budget':u.budget,'constraints':u.constraints,'items':[(x['id'],x['quantity'],x['price']) for x in b['items']],'total':b['total']}
    return hashlib.sha256(json.dumps(stable,sort_keys=True).encode()).hexdigest()
def validate_constraints(c):
    require(set(c)<= {'diet','allergens','budget','max_eta','spice','cuisine'},'Unknown constraint')
    if 'diet' in c:require(c['diet'] in DIETS,'Invalid diet')
    if 'allergens' in c:require(isinstance(c['allergens'],list) and all(isinstance(x,str) for x in c['allergens']),'Invalid allergens')
    for k in ('budget','max_eta'):
        if k in c:require(type(c[k]) is int and 0<c[k]<=100000,'Invalid '+k)
    if 'spice' in c:require(c['spice'] in ('low','medium','high'),'Invalid spice level')
    if 'cuisine' in c:require(isinstance(c['cuisine'],str),'Invalid cuisine')
def set_constraints(uid, changes, consent=False):
    validate_constraints(changes)
    with transaction(uid) as (s,u):
        prev=u.constraints or {}; merged={**prev,**changes}
        if not consent:
            if 'budget' in changes:merged['budget']=min(prev.get('budget',u.budget),changes['budget'])
            if 'max_eta' in changes:merged['max_eta']=min(prev.get('max_eta',120),changes['max_eta'])
            if 'diet' in changes and 'diet' in prev:require(DIETS[changes['diet']]<=DIETS[prev['diet']],'Cannot relax diet')
            if 'allergens' in changes:merged['allergens']=sorted(set(prev.get('allergens',[])+changes['allergens']))
        else:
            if 'diet' in changes:require(DIETS[changes['diet']]<=DIETS[prev.get('diet',u.diet)],'Diet cannot be relaxed in rescue')
            if 'allergens' in changes:merged['allergens']=sorted(set(prev.get('allergens',[])+changes['allergens']))
        if merged!=prev:u.constraints=merged;invalidate(s,u)
        return {'constraints':merged}
def modify(uid,dish_id,quantity,replace_id=None):
    require(type(quantity) is int and 0<=quantity<=20,'Quantity must be 0–20')
    with transaction(uid) as (s,u):
        if replace_id is not None and replace_id!=dish_id:
            old=s.get(Cart,(uid,replace_id));require(old is not None,'Original item is not in your cart');s.delete(old)
        line=s.get(Cart,(uid,dish_id))
        if quantity==0:
            if line:s.delete(line)
        else:
            require(s.get(Dish,dish_id) is not None,'Unknown dish')
            if line:line.quantity=quantity
            else:s.add(Cart(user_id=uid,dish_id=dish_id,quantity=quantity))
        s.flush();b=cart(s,u)
        if quantity:require(not b['violations'],'; '.join(b['violations']))
        invalidate(s,u);b['revision']=u.revision;return b
def add(uid,dish_id,quantity):
    require(type(quantity) is int and 1<=quantity<=20,'Quantity must be 1–20')
    with transaction(uid) as (s,u):
        require(s.get(Dish,dish_id) is not None,'Unknown dish')
        line=s.get(Cart,(uid,dish_id))
        if line:line.quantity+=quantity;require(line.quantity<=20,'Quantity limit exceeded')
        else:s.add(Cart(user_id=uid,dish_id=dish_id,quantity=quantity))
        s.flush();b=cart(s,u);require(not b['violations'],'; '.join(b['violations']));invalidate(s,u);b['revision']=u.revision;return b
def preview(uid):
    with transaction(uid) as (s,u):
        b=cart(s,u);require(b['items'],'Cart empty');require(not b['violations'],'; '.join(b['violations']))
        cid=secrets.token_urlsafe(32);expires=time.time()+180
        s.add(Confirmation(id=cid,user_id=uid,fingerprint=fingerprint(u,b),expires=expires))
        return {**b,'confirmation_id':cid,'expires_at':expires,'requires_extra_approval':b['total']>2000,'address':u.address,'simulation':True}
def valid_confirmation(s,u,cid):
    c=s.get(Confirmation,cid);require(c and c.user_id==u.id and not c.used and c.expires>time.time(),'Invalid, expired or used confirmation')
    b=cart(s,u);require(b['items'] and not b['violations'],'Cart empty or invalid: '+'; '.join(b['violations']))
    require(c.fingerprint==fingerprint(u,b),'Cart or checkout constraints changed');return c,b
def approve_high(uid,cid):
    with transaction(uid) as (s,u):
        c,b=valid_confirmation(s,u,cid);require(b['total']>2000,'Extra approval not needed');c.approved=True;return {'extra_approved':True}
STAGES=['PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED']
def status(o):return 'CANCELLED' if o.cancelled else STAGES[min(4,max(0,int((time.time()-o.created)//25)))]
def order_dict(o):return {'order_id':o.id,'status':status(o),'created_at':o.created,'snapshot':o.snapshot,'simulation':True}
def place(uid,cid):
    with transaction(uid) as (s,u):
        c,b=valid_confirmation(s,u,cid);require(b['total']<=2000 or c.approved,'Extra approval required for totals above ₹2,000');c.used=True
        o=Order(user_id=uid,snapshot={**b,'address':u.address,'city':u.city});s.add(o);s.flush()
        s.execute(delete(Cart).where(Cart.user_id==uid));invalidate(s,u);return order_dict(o)
def track(uid,oid,cancel=False):
    with transaction(uid) as (s,u):
        o=s.get(Order,oid);require(o and o.user_id==uid,'Order not found')
        if cancel:require(status(o) in ('PLACED','ACCEPTED','PREPARING'),'Order cannot be cancelled now');o.cancelled=True
        return order_dict(o)
def meal_builder(s,u,relax=None):
    rows=candidates(s,u,relax=relax);groups={}
    for x in rows:groups.setdefault(x['restaurant_id'],[]).append(x)
    best=[]
    limit=budget(u) if relax!='budget' else u.budget
    for items in groups.values():
        for main in [x for x in items if x['category']=='main']:
            for base in [x for x in items if x['category'] in ('bread','rice')]:
                for side in [None]+[x for x in items if x['category']=='side']:
                    combo=[main,base]+([side] if side else []);total=sum(x['price'] for x in combo)+FEE
                    if total<=limit:best.append((len(combo),main['rating'],-total,-max(x['eta'] for x in combo),combo))
    best.sort(key=lambda x:x[:4],reverse=True)
    seen=set();res=[]
    for _,_,_,_,combo in best:
        rid=combo[0]['restaurant_id']
        if rid in seen:continue
        seen.add(rid);res.append({'items':combo,'total':sum(x['price'] for x in combo)+FEE,'eta':max(x['eta'] for x in combo),'restaurant':combo[0]['restaurant']})
        if len(res)==5:break
    return res
def add_meal(uid,ids):
    require(2<=len(ids)<=3 and len(set(ids))==len(ids),'Invalid meal')
    with transaction(uid) as (s,u):
        require(not cart(s,u)['items'],'Clear current cart before adding a meal')
        for did in ids:
            require(s.get(Dish,did) is not None,'Unknown dish');s.add(Cart(user_id=uid,dish_id=did,quantity=1))
        s.flush();b=cart(s,u);require(not b['violations'],'; '.join(b['violations']));invalidate(s,u);return b
