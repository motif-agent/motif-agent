from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from motif.agent.app import App as App
    from motif.agent.app import Module as Module
    from motif.agent.app import Pack as Pack
    from motif.agent.app import PostureRefused as PostureRefused
    from motif.agent.app import Profile as Profile
    from motif.agent.app import SigningKeys as SigningKeys

__all__ = ["App", "Module", "Pack", "PostureRefused", "Profile", "SigningKeys"]

LAZY = frozenset(__all__)


def __getattr__(name: str) -> Any:
    if name in LAZY:
        from motif.agent import app

        return getattr(app, name)
    raise AttributeError(f"module 'motif.agent' has no attribute {name!r}")
