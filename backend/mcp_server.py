from mcp.server.fastmcp import FastMCP, Context
from mcp.server.transport_security import TransportSecuritySettings
from .tools import SCHEMAS,DESCRIPTIONS,Result,execute
from .auth import authenticate
from fastapi import HTTPException
from starlette.responses import JSONResponse
from .mcp_models import OUTPUTS,TypedResult
from typing import Annotated
import inspect, os
mcp = FastMCP(
    'Twiggy Genie',
    stateless_http=True,
    json_response=True,
    streamable_http_path='/mcp',
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[
            'localhost:*',
            '127.0.0.1:*',
            'testserver',
            'twiggy-genie-hackathon.onrender.com',
            'twiggy-genie-hackathon.onrender.com:443'
        ] + os.getenv('MCP_ALLOWED_HOSTS', '').split(','),
        allowed_origins=[
            'http://localhost:*',
            'http://127.0.0.1:*',
            'https://twiggy-genie-hackathon.onrender.com'
        ] + os.getenv('MCP_ALLOWED_ORIGINS', '').split(',')
    )
)
def make_tool(name,schema):
    # SDK sees explicit typed signatures generated from the registry.
    out=TypedResult[OUTPUTS[name]]
    def call(ctx,**kwargs):
        req=ctx.request_context.request
        uid=authenticate(req.headers.get('authorization',''))
        r=execute(uid,name,kwargs)
        return out(ok=r.ok,data=r.data if r.ok else None,error=r.error)
    params=[inspect.Parameter('ctx',inspect.Parameter.POSITIONAL_OR_KEYWORD,annotation=Context)]
    fields=schema.model_fields
    for k,v in sorted(fields.items(),key=lambda x:not x[1].is_required()):
        params.append(inspect.Parameter(k,inspect.Parameter.POSITIONAL_OR_KEYWORD,annotation=Annotated[v.annotation,*v.metadata] if v.metadata else v.annotation,default=inspect.Parameter.empty if v.is_required() else v.default))
    call.__signature__=inspect.Signature(params,return_annotation=out)
    call.__name__=name
    call.__annotations__={'ctx':Context,'return':out,**{k:v.annotation for k,v in fields.items()}}
    mcp.tool(name=name,description=DESCRIPTIONS[name])(call)
for n,s in SCHEMAS.items():make_tool(n,s)
mcp_app=mcp.streamable_http_app()
class ProtectedMCP:
    async def __call__(self,scope,receive,send):
        if scope['type']=='http':
            headers=dict(scope['headers'])
            try:authenticate(headers.get(b'authorization',b'').decode())
            except HTTPException:
                return await JSONResponse({'error':'Bearer token required'},status_code=401,headers={'WWW-Authenticate':'Bearer'})(scope,receive,send)
        await mcp_app(scope,receive,send)
