from typing import Annotated

from fastapi import Depends, FastAPI
from motif.agent.ext.integrations.fastapi import install, motif_context, release_response
from motif.agent.sdk import Context, Runtime

api = FastAPI()
install(api, Runtime.development())


@api.get("/greeting")
async def greeting(ctx: Annotated[Context, Depends(motif_context)]):
    result = await ctx.release({"greeting": "Hello"})
    return release_response(result)
