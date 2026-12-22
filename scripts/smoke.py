"""Optional integration smoke: starts Uvicorn, uses SDK client and browser if available."""
import subprocess,sys,time,os,asyncio,httpx
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
URL='http://127.0.0.1:8765'
async def mcp_check():
    from mcp.client.streamable_http import streamable_http_client
    from mcp import ClientSession
    async with httpx.AsyncClient(trust_env=False) as h:
        t=(await h.post(URL+'/api/eval/token',json={'city':'Pune','diet':'veg','allergens':['peanuts'],'budget':500})).json()['token']
    async with httpx.AsyncClient(headers={'Authorization':'Bearer '+t},trust_env=False) as h:
        async with streamable_http_client(URL+'/mcp',http_client=h) as (read,write,_):
            async with ClientSession(read,write) as session:
                await session.initialize()
                tools=await session.list_tools()
                r=await session.call_tool('search_restaurants',{'max_price':300,'max_eta':30})
                assert r.structuredContent['ok']
                print('Official MCP SDK client initialized:',len(tools.tools),'tools;',r.structuredContent['data']['match_count'],'matches')
def browser_check():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        args=['--no-sandbox','--disable-dev-shm-usage','--disable-gpu','--single-process']
        binary=os.getenv('CHROMIUM_BINARY')
        browser=p.chromium.launch(headless=True,args=args,**({'executable_path':binary} if binary else {}))
        page=browser.new_page(viewport={'width':1440,'height':1000})
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(URL,wait_until='domcontentloaded')
        page.get_by_role('button',name='Try a fresh demo account').click()
        page.get_by_role('heading',name='Ask Genie').wait_for()
        page.get_by_role('button',name='Order something spicy under').click()
        page.get_by_text('Review order',exact=True).wait_for(timeout=30000)
        if os.getenv('SMOKE_SCREENSHOT'):page.screenshot(path=os.environ['SMOKE_SCREENSHOT'])
        page.get_by_role('button',name='Confirm simulated order').click()
        page.get_by_role('heading',name='Your orders').wait_for()
        assert not errors,errors
        print('Browser checkout smoke passed; no page errors.')
        browser.close()
if __name__=='__main__':
    import tempfile
    env={**os.environ,'DATABASE_URL':'sqlite:///'+str(Path(tempfile.mkdtemp())/'smoke.db'),'JWT_SECRET':'local-smoke-secret-not-for-production-32chars'}
    env.pop('LLM_API_KEY',None)
    proc=subprocess.Popen([sys.executable,'-m','uvicorn','backend.main:app','--host','127.0.0.1','--port','8765'],cwd=ROOT,env=env)
    try:
        for _ in range(100):
            try:
                if httpx.get(URL+'/api/health',trust_env=False).status_code==200:break
            except httpx.HTTPError:pass
            time.sleep(.15)
        else:raise RuntimeError('Server failed to start')
        asyncio.run(mcp_check())
        if '--browser' in sys.argv:browser_check()
    finally:proc.terminate();proc.wait(timeout=10)
