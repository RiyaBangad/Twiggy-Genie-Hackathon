"""Canonical callable registry: web agent, REST and official MCP share these functions."""
from typing import Any, Literal
from pydantic import BaseModel, Field
from .commerce import *
class Result(BaseModel):
    ok:bool
    data:dict[str,Any]=Field(default_factory=dict)
    error:str|None=None
class Search(BaseModel):
    query:str|None=None;cuisine:str|None=None;spice:Literal['low','medium','high']|None=None;max_price:int|None=Field(None,gt=0);max_eta:int|None=Field(None,gt=0);min_rating:float=Field(0,ge=0,le=5);diet:Literal['veg','jain','eggetarian','nonveg']|None=None;allergens:list[str]|None=None
class Menu(BaseModel):restaurant_id:int
class Add(BaseModel):dish_id:int;quantity:int=Field(1,ge=1,le=20)
class Modify(BaseModel):dish_id:int;quantity:int=Field(ge=0,le=20);replace_id:int|None=None
class Empty(BaseModel):pass
class Confirm(BaseModel):confirmation_id:str
class Track(BaseModel):order_id:str
class Meal(BaseModel):dish_ids:list[int]
class Constraints(BaseModel):
    diet:Literal['veg','jain','eggetarian','nonveg']|None=None
    allergens:list[str]|None=None
    budget:int|None=Field(None,gt=0)
    max_eta:int|None=Field(None,gt=0)
    spice:Literal['low','medium','high']|None=None
    cuisine:str|None=None
SCHEMAS={'search_restaurants':Search,'get_menu':Menu,'add_to_cart':Add,'view_cart':Empty,'preview_order':Empty,'place_order':Confirm,'track_order':Track,'cancel_order':Track,'modify_cart':Modify,'approve_high_value':Confirm,'smart_meal_builder':Empty,'add_meal':Meal,'set_constraints':Constraints,'constraint_rescue':Empty}
DESCRIPTIONS={'search_restaurants':'Search city catalogue with filters. Returns safe matching dishes and restaurants. Prices include fee in total_with_fee.','get_menu':'Show safe dishes by restaurant ID.','add_to_cart':'Add quantity of dish, enforcing full cart constraints.','view_cart':'View cart totals and validation.','preview_order':'Create an expiring checkout preview. Show actual preview and wait for user approval.','place_order':'Place simulated order using valid confirmation ID only after explicit user approval.','track_order':'Track your simulated order.','cancel_order':'Cancel your simulated order before dispatch.','modify_cart':'Set exact quantity (0 removes); replace_id atomically swaps item.','approve_high_value':'Record separate explicit approval of total over 2000.','smart_meal_builder':'Optimize main, bread/rice, optional side under active constraints.','add_meal':'Add meal dish IDs atomically to empty cart.','set_constraints':'Set or tighten request constraints. Cannot relax budget, ETA, diet or allergens.','constraint_rescue':'Suggest alternatives without changing constraints.'}
def execute(uid,name,args):
    try:
        require(name in SCHEMAS,'Unknown tool');p=SCHEMAS[name].model_validate(args).model_dump(exclude_none=True)
        if name=='set_constraints':data=set_constraints(uid,p)
        elif name=='add_to_cart':data=add(uid,**p)
        elif name=='modify_cart':data=modify(uid,**p)
        elif name=='preview_order':data=preview(uid)
        elif name=='place_order':data=place(uid,p['confirmation_id'])
        elif name=='approve_high_value':data=approve_high(uid,p['confirmation_id'])
        elif name=='track_order':data=track(uid,p['order_id'])
        elif name=='cancel_order':data=track(uid,p['order_id'],True)
        elif name=='add_meal':data=add_meal(uid,p['dish_ids'])
        else:
            if name=='search_restaurants':
                c={k:p.pop(k) for k in ['diet','allergens'] if k in p}
                if 'max_price' in p:c['budget']=p['max_price']
                if 'max_eta' in p:c['max_eta']=p['max_eta']
                with transaction(uid) as (_,u):
                    for key in ('spice','cuisine'):
                        if key in p:
                            require(not u.constraints.get(key) or u.constraints[key].lower()==p[key].lower(),'Search conflicts with active '+key+' preference')
                            c[key]=p[key]
                if c:set_constraints(uid,c)
            with transaction(uid) as (s,u):
                if name in ('search_restaurants','get_menu'):
                    rows=candidates(s,u,**p);rows.sort(key=lambda x:x['category']!='main');rest={x['restaurant_id']:{'id':x['restaurant_id'],'name':x['restaurant'],'cuisine':x['cuisine'],'rating':x['rating']} for x in rows}
                    data={'restaurants':list(rest.values())[:12],'dishes':rows[:30],'match_count':len(rows),'allergen_notice':'Catalogue checks only; cross-contact is not verified.'}
                elif name=='view_cart':data=cart(s,u)
                elif name=='smart_meal_builder':data={'meals':meal_builder(s,u)}
                elif name=='constraint_rescue':
                    alts=[]
                    for mode,key in [('eta','max_eta'),('budget','budget')]:
                        rows=meal_builder(s,u,mode)
                        if rows:
                            m=rows[0];value=m['eta'] if mode=='eta' else m['total']
                            if value>(u.constraints.get('max_eta',120) if mode=='eta' else budget(u)):alts.append({'label':f'Allow {value} minutes' if mode=='eta' else f'Allow ₹{value} budget','changes':{key:value},'meal':m})
                    data={'alternatives':alts}
        return Result(ok=True,data=data)
    except (RuleError,ValueError,TypeError) as e:return Result(ok=False,error=str(e))
