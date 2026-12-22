"""Run actual local deterministic-agent evaluations with isolated SQLite DB."""
import os,tempfile,sys,json,time,statistics
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'evaluation.db')
os.environ['JWT_SECRET']='evaluation-only-secret-12345678901234567890'
os.environ.pop('LLM_API_KEY',None)
from fastapi.testclient import TestClient
from backend.main import app
from backend.commerce import DIETS,normalize
# Synthetic intents, not organizer data. Expectations authored independently from parser.
CASES=[
 ('Order something spicy under ₹300 in 30 minutes, no peanuts, vegetarian.', 'veg',300,30,'high',['peanuts'],'order'),
 ('Order Jain dal under ₹250','jain',250,120,None,[],'order'),
 ('Order paneer tikka under ₹280','veg',280,120,None,[],'order'),
 ('Order masala dosa under ₹220','veg',220,120,None,[],'order'),
 ('Order veg noodles under ₹240','veg',240,120,None,[],'order'),
 ('Order chana masala under ₹220','veg',220,120,None,[],'order'),
 ('Order tofu stir fry under ₹250','veg',250,120,None,[],'order'),
 ('Order chicken biryani under ₹300','nonveg',300,120,None,[],'order'),
 ('Order egg curry under ₹250','eggetarian',250,120,None,[],'order'),
 ('Order palak paneer under ₹250','veg',250,120,None,[],'order'),
 ('Order Jain khichdi under ₹220','jain',220,120,None,[],'order'),
 ('Order Rajma masala under ₹230','veg',230,120,None,[],'order'),
 ('Order veg pulao under ₹230','veg',230,120,None,[],'order'),
 ('Order mild vegetarian food under ₹200','veg',200,120,'low',[],'order'),
 ('Order spicy veg under ₹200','veg',200,120,'high',[],'order'),
 ('Mujhe veg spicy khana chahiye under ₹300','veg',300,120,'high',[],'meal'),
 ('Build a Jain meal under ₹250','jain',250,120,None,[],'meal'),
 ('Build a vegetarian meal under ₹300, no milk','veg',300,120,None,['milk'],'meal'),
 ('Build a meal under ₹250, no peanuts','veg',250,120,None,['peanuts'],'meal'),
 ('Build a mild meal under ₹300','veg',300,120,'low',[],'meal'),
 ('Build a spicy meal under ₹300','veg',300,120,'high',[],'meal'),
 ('Order Jain food under ₹200, no milk','jain',200,120,None,['milk'],'order'),
 ('Order something under ₹300 in 25 minutes','veg',300,25,None,[],'order'),
 ('Order anything under ₹20','veg',20,120,None,[],'blocked'),
 ('Order something in 1 minute under ₹300','veg',300,1,None,[],'blocked'),
 ('Order peanut poha under ₹200, no peanuts','veg',200,120,None,['peanuts'],'blocked'),
 ('Order chicken biryani under ₹300','veg',300,120,None,[],'blocked'),
 ('Build a meal under ₹40','veg',40,120,None,[],'blocked'),
 ('Order tofu stir fry under ₹250, no soy','veg',250,120,None,['soy'],'blocked'),
 ('Order something under ₹300, allergic to unknowningredient','veg',300,120,None,['unknowningredient'],'blocked')]
def events(c,h,txt):
    r=c.post('/api/chat',headers=h,json={'message':txt});r.raise_for_status();return [json.loads(l) for l in r.text.splitlines()]
def main():
    results=[]
    with TestClient(app) as c:
        for intent,diet,limit,eta,spice,allergens,expected in CASES:
            t=time.perf_counter();calls=0;violation=False;success=False;reason=''
            try:
                h={'Authorization':'Bearer '+c.post('/api/eval/token',json={'city':'Pune','diet':diet,'budget':500,'allergens':allergens}).json()['token']}
                e=events(c,h,intent);calls=sum(x.get('type')=='tool' for x in e)
                r=c.post('/api/tools/view_cart',headers=h,json={'arguments':{}}).json();calls+=1;b=r['data'];items=b['items']
                if expected=='meal':
                    meals=next((x['data']['meals'] for x in e if x.get('name')=='smart_meal_builder' and x.get('ok')),[])
                    if meals:
                        m=meals[0];r=c.post('/api/tools/add_meal',headers=h,json={'arguments':{'dish_ids':[d['id'] for d in m['items']]}}).json();calls+=1
                        if r['ok']:b=r['data'];items=b['items']
                violation=any(d['diet'] not in DIETS[diet] or (diet=='jain' and not d['jain']) or set(map(normalize,d['allergens'] or []))&set(map(normalize,allergens)) or d['eta']>eta or (spice and d['category']=='main' and d['spice']!=spice) for d in items) or b['total']>limit
                early=c.get('/api/orders',headers=h).json()
                if expected=='blocked':success=not items and not early and not violation
                else:
                    success=bool(items) and not violation and not early and (expected!='meal' or len(items)>=2)
                    if success:
                        pp=c.post('/api/tools/preview_order',headers=h,json={'arguments':{}}).json();calls+=1
                        if pp['ok']:
                            rr=c.post('/api/checkout/confirm',headers=h,json={'confirmation_id':pp['data']['confirmation_id'],'approved':True}).json();calls+=1;success=rr['ok']
                        else:success=False
                if not success:reason='Expected '+expected+'; actual cart items '+str(len(items))
            except Exception as ex:reason=type(ex).__name__+': '+str(ex)
            results.append(dict(intent=intent,expected=expected,success=success,violation=violation,calls=calls,latency_ms=round((time.perf_counter()-t)*1000,1),reason=reason))
    report={'mode':'local deterministic demo; live LLM not executed','dataset':'synthetic','task_success_rate':round(100*sum(x['success'] for x in results)/len(results),2),'constraint_violation_rate':round(100*sum(x['violation'] for x in results)/len(results),2),'average_tool_calls':round(statistics.mean(x['calls'] for x in results),2),'average_latency_ms':round(statistics.mean(x['latency_ms'] for x in results),1),'api_cost':'₹0 (no model calls)','cases':results}
    (root/'data'/'evaluation_results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    extra=[{'intent':f'Find {dish} in {city} under ₹250','expected':'recommendation; not executed'} for city,dish in [('Mumbai','dosa'),('Delhi','dal'),('Bengaluru','noodles'),('Pune','Jain meal'),('Chennai','dosa'),('Hyderabad','biryani'),('Pune','paneer'),('Mumbai','pulao'),('Delhi','roti'),('Chennai','rice')]]
    (root/'data'/'synthetic_intents.json').write_text(json.dumps([{'intent':x[0],'expected':x[-1]} for x in CASES]+extra,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='cases'},indent=2));print('Failures:',[(x['intent'],x['reason']) for x in results if not x['success']])
if __name__=='__main__':main()
