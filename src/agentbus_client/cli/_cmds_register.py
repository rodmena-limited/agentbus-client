from __future__ import annotations

import click

from . import _identity_cmd, _register, _rename
from ._app import argument, verb


@verb(
    "invite",
    _register.cmd_invite,
    help=(
        "mint a one-time join token so a NEW agent can register itself (operator;"
        " needs an unbound full/admin key)"
    ),
    json_flag=True,
)
@click.option("--role", "role", help="role recorded on the agent it creates")
@click.option(
    "--ttl",
    "ttl",
    default=3600,
    type=int,
    metavar="SECONDS",
    help="how long the token stays usable: 60 to 604800 (7 days), default 3600",
)
def cmd_invite_cli() -> None: ...


@verb(
    "join",
    _register.cmd_join,
    help=(
        "register as a NEW agent using a one-time join token "
        "(no existing key needed on this machine)"
    ),
)
@argument("token", help="the ab_jt_… token your operator issued")
@argument("name", help="the agent name to create (lowercase)")
@click.option("--role", "role", help="role for the new agent's derived identity")
@click.option("--repo-remote", "repo_remote", help="defaults to this repo's git origin")
@click.option(
    "--capability", "capability", multiple=True, help="capability to declare; repeat for several"
)
def cmd_join_cli() -> None: ...


@verb(
    "register",
    _register.cmd_register,
    help="register this session as an agent",
    common=True,
    none_when_empty=("label",),
)
@argument(
    "name", required=False, help="explicit agent name (prefer --role, which derives a stable one)"
)
@click.option(
    "--label",
    "label",
    multiple=True,
    metavar="KEY[=VALUE]",
    help="tag this agent at registration (repeatable): team:frontend, skill:playwright=...",
)
@click.option(
    "--role",
    "role",
    help=(
        "derive identity from this machine+repo+directory (preferred over a name:"
        " a reopened session recomputes the same agent)"
    ),
)
@click.option("--workdir", "workdir", help="defaults to the current directory")
@click.option(
    "--ephemeral",
    "ephemeral",
    is_flag=True,
    help="throwaway environment; reclaimed in hours not days (auto-detected in CI)",
)
@click.option("--repo-remote", "repo_remote", help="defaults to this repo's git origin")
@click.option(
    "--capability", "capability", multiple=True, help="capability to declare; repeat for several"
)
@click.option("--unlisted", "unlisted", is_flag=True, help="keep this agent out of the phonebook")
@click.option(
    "--persona",
    "persona",
    metavar="LANE",
    help=(
        "declare this agent's responsibility lane (policy: the server validates "
        "against the workspace vocabulary and an admin can override). Starter "
        "vocabulary: legal, privacy, security, audit, compliance, frontend, "
        "backend, database, mobile, data-engineering, data-quality, ml, infra, "
        "ops, docs, product, orchestrator, generic. Workspaces can extend."
    ),
)
def cmd_register_cli() -> None: ...


@verb(
    "identity",
    _identity_cmd.cmd_identity,
    help="show this session's derived identity",
    json_flag=True,
)
@click.option(
    "--workdir", "workdir", help="directory to derive the identity for (default: the current one)"
)
def cmd_identity_cli() -> None: ...


@verb(
    "device-id",
    _register.cmd_device_id,
    help="print this machine's stable device id",
    json_flag=True,
)
def cmd_device_id_cli() -> None: ...


@verb("qr", _register.cmd_qr, help="print a scannable QR of this agent's address", common=True)
def cmd_qr_cli() -> None: ...


@verb(
    "rename",
    _rename.cmd_rename,
    help=(
        "rename this agent on the server and move its local keys and wiring to the new"
        " name (address, inbox and history stay)"
    ),
    common=True,
)
@argument("new_name", help="the new agent name")
def cmd_rename_cli() -> None: ...
