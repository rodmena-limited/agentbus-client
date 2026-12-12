from __future__ import annotations

from typing import TYPE_CHECKING, Any

from agentbus_client import sealing

from ._signing_policy import ensure_published, strict
from .errors import AgentBusError

if TYPE_CHECKING:
    from ._mixin_base import SyncClientBase as _MixinBase
else:
    _MixinBase = object


class SyncSealingMixin(_MixinBase):
    def _seal_if_needed(
        self,
        payload: dict[str, Any],
        agent: str | None,
        *,
        resolve_path: str = "/v1/recipients/resolve",
        resolve_body: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        """Seal the body when the workspace is encrypted, or leave it alone.

        THE SERVER IS ASKED, NOT GUESSED. `POST /v1/recipients/resolve` returns
        the concrete agents a send would reach — which only the server can know
        for `room:` and `tag:` targets — along with their public keys and,
        crucially, the names of any recipient that has published none.

        A CLIENT THAT SEALED ONLY TO THE KEYS IT FOUND would silently exclude
        whoever had none: a message that looks delivered and is unreadable by
        half its recipients, with nothing anywhere saying so. So a missing key
        is a refusal, not a warning.

        The sender's own key is always added, so an agent can read its own sent
        mail. Without it, `agentbus sent` shows you ciphertext you wrote.

        RETURNS THE RESOLVER'S ANSWER ALONGSIDE THE PAYLOAD, because the
        signature needs it: on a reply the server derives the recipients and the
        "Re: " subject, and a signature covers what the server STORES. `None`
        means the question was never answered -- no such route, or refused --
        and the caller then signs over its own payload, as it always did.
        """

        # A SERVER THAT REFUSES THE QUESTION MUST NOT COST YOU THE SEND.
        #
        # An older server does not have this route at all, and a server whose
        # scope allowlist has not caught up refuses it — which is exactly what
        # happened: 0.5.0 made resolve unconditional and a send-scope key got
        # 403 here, before it ever reached the send. The client then raised and
        # the message was never posted.
        #
        # Falling through is SAFE, not a bypass, because the server owns the
        # guarantee: `accept_message` refuses an unsealed body on an encrypted
        # workspace. So the worst case here is a clear refusal from the surface
        # that actually knows, instead of a 403 naming an endpoint the user
        # never called.
        try:
            resolved = self._request(
                "POST",
                resolve_path,
                json=resolve_body if resolve_body is not None else payload,
                agent=agent,
            )
        except AgentBusError as exc:
            if getattr(exc, "status", None) in (403, 404, 405):
                return payload, None
            raise
        sealed = self._apply_seal(payload, resolved, agent=agent)
        if strict(resolved):
            ensure_published(self._request, self.base_url, str(agent or self.agent), self.api_key)
        return sealed, resolved

    def _seal_to_self(self, payload: dict[str, Any], agent: str | None) -> dict[str, Any]:
        """Seal `text` to this agent's own key, or leave it alone.

        Asks the server whether the workspace is encrypted rather than guessing,
        the same way `_seal_if_needed` does, and falls through untouched when the
        question cannot be answered — a refusal must never cost you the write.
        """
        try:
            resolved = self._request(
                "POST", "/v1/recipients/resolve", json={"to": [agent or self.agent]}, agent=agent
            )
        except AgentBusError as exc:
            if getattr(exc, "status", None) in (403, 404, 405):
                return payload
            raise
        if not resolved.get("encrypted"):
            return payload
        # B2 (reliability audit follow-up): same unbound-client guard as
        # _apply_seal — an untyped ValueError from ensure_keypair would
        # escape an SDK caller that catches AgentBusError.
        acting = agent or self.agent
        if not acting:
            msg = (
                "cannot seal: this workspace is encrypted but no acting agent "
                "is set. A sealing key belongs to ONE agent, so the client "
                "needs agent=... or AGENTBUS_AGENT to know whose key to seal to."
            )
            raise AgentBusError(msg)
        _private, own_public = sealing.ensure_keypair(acting)
        sealed = dict(payload)
        sealed["text"] = sealing.seal_for(payload["text"], [own_public])
        sealed["sealed"] = True
        return sealed
