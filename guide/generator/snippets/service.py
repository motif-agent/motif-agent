from typing import Annotated

from fastapi import Depends, FastAPI
from tystio.agent.app import App
from tystio.agent.ext.integrations.fastapi import install, tystio_context, release_response
from tystio.agent.sdk import Context

app = App.development(trace=False)
api = FastAPI()
install(api, app)


@api.get("/greeting")
async def greeting(ctx: Annotated[Context, Depends(tystio_context)]):
    result = await ctx.release({"greeting": "Hello"})
    return release_response(result)
