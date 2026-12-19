from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tystio.agent.app import App as App
    from tystio.agent.app import Module as Module
    from tystio.agent.app import Pack as Pack
    from tystio.agent.app import PostureRefused as PostureRefused
    from tystio.agent.app import Profile as Profile
    from tystio.agent.app import SigningKeys as SigningKeys

__all__ = ["App", "Module", "Pack", "PostureRefused", "Profile", "SigningKeys"]

LAZY = frozenset(__all__)


def __getattr__(name: str) -> Any:
    if name in LAZY:
        from tystio.agent import app

        return getattr(app, name)
    raise AttributeError(f"module 'tystio.agent' has no attribute {name!r}")
