"""
The form fields and the API payload for the network interface plugin.
"""

import curses
import ipaddress
from types import MappingProxyType
from typing import Any, Callable, Sequence

from truenas_tui.localization import TRANSLATE
from truenas_tui.session import Session
from truenas_tui.tui import format_error
from truenas_tui.tui.dialogs import message_dialog
from truenas_tui.tui.forms import (
    BoolField,
    ChoiceField,
    FormField,
    IntField,
    ListField,
    SectionField,
)

__all__ = (
    "IFACE_TYPES",
    "LACPDU_RATES",
    "LAG_PROTOCOLS",
    "TYPE_KEYS",
    "XMIT_POLICIES",
    "alias_str",
    "aliases_to_payload",
    "build_edit_fields",
    "choice_idx",
    "choice_validator",
    "collect_payload",
    "iface_summary",
    "load_choices",
    "parse_alias_entry",
    "parse_ip_only",
    "validate_alias_str",
    "validate_ip_only",
)


LAG_PROTOCOLS = ("LACP", "FAILOVER", "LOADBALANCE", "ROUNDROBIN", "NONE")
XMIT_POLICIES = ("LAYER2", "LAYER2+3", "LAYER3+4")
LACPDU_RATES = ("SLOW", "FAST")
IFACE_TYPES = ("BRIDGE", "LINK_AGGREGATION", "VLAN")

# Form result keys copied straight into the API payload, per interface type.
TYPE_KEYS = MappingProxyType(
    {
        "VLAN": ("vlan_parent_interface", "vlan_tag", "vlan_pcp"),
        "BRIDGE": ("bridge_members",),
        "LINK_AGGREGATION": (
            "lag_protocol",
            "lag_ports",
            "xmit_hash_policy",
            "lacpdu_rate",
        ),
    }
)


def alias_str(alias: dict[str, Any]) -> str:
    """Format an alias dict into a human-readable CIDR string."""
    addr: str = alias.get("address", "")
    netmask = alias.get("netmask")
    plen = netmask if netmask is not None else alias.get("prefix_length")
    if plen is not None:
        return f"{addr}/{plen}"
    return addr


def iface_summary(iface: dict[str, Any]) -> str:
    """One-line summary for the interface list."""
    name = iface.get("name", iface.get("id", "?"))
    itype = iface.get("type", "")
    aliases = iface.get("aliases", [])
    state_aliases = (iface.get("state") or {}).get("aliases", [])

    configured = []
    for a in aliases:
        if a.get("type") in ("INET", "INET6"):
            configured.append(alias_str(a))
    active = []
    for a in state_aliases:
        if a.get("type") in ("INET", "INET6"):
            active.append(alias_str(a))

    parts = []
    if itype and itype not in ("PHYSICAL",):
        parts.append(f"[{itype}]")
    if configured:
        parts.append("cfg: " + ", ".join(configured))
    if active:
        parts.append("act: " + ", ".join(active))
    suffix = "  ".join(parts) if parts else TRANSLATE("(no addresses)")
    return f"{name:<12}  {suffix}"


def parse_alias_entry(entry: str) -> tuple[dict[str, Any] | None, str | None]:
    """
    Parse a single 'address/prefix' CIDR string into an alias dict.

    Returns (alias_dict, None) on success or (None, error_message) on failure.
    """
    if "/" not in entry:
        return None, TRANSLATE(
            "Alias must be in CIDR notation (e.g. 192.168.1.1/24): {e}"
        ).format(e=entry)
    addr, plen_str = entry.rsplit("/", 1)
    try:
        plen = int(plen_str)
    except ValueError:
        return None, TRANSLATE("Invalid prefix length in alias: {e}").format(e=entry)
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return None, TRANSLATE("Invalid IP address in alias: {e}").format(e=entry)
    aftype = "INET6" if isinstance(ip, ipaddress.IPv6Address) else "INET"
    max_prefix = 128 if aftype == "INET6" else 32
    if not (0 <= plen <= max_prefix):
        return None, TRANSLATE("Prefix length out of range in alias: {e}").format(
            e=entry
        )
    return {"type": aftype, "address": addr, "netmask": plen}, None


def validate_alias_str(s: str) -> str | None:
    """Return error string or None.  Used as ListField item_validator."""
    _, err = parse_alias_entry(s)
    return err


def validate_ip_only(s: str) -> str | None:
    """Validate a bare IP address (no prefix length).  Used for HA failover lists."""
    if "/" in s:
        return TRANSLATE("Specify a bare IP address (no prefix length)")
    try:
        ipaddress.ip_address(s)
        return None
    except ValueError:
        return TRANSLATE("Invalid IP address: {s}").format(s=s)


def parse_ip_only(s: str) -> dict[str, str]:
    """Convert a bare IP string to a minimal alias dict (address only, no netmask)."""
    ip = ipaddress.ip_address(s)
    return {
        "type": "INET6" if isinstance(ip, ipaddress.IPv6Address) else "INET",
        "address": s,
    }


def choice_idx(choices: Sequence[str], value: str) -> int:
    """Return index of value in choices, or 0 if not found."""
    try:
        return choices.index(value)
    except ValueError:
        return 0


def aliases_to_payload(alias_strings: list[str]) -> list[dict[str, Any]] | str:
    """
    Convert a list of CIDR strings to alias dicts for the API payload.
    Returns list[dict] on success or an error string on failure.
    """
    result: list[dict[str, Any]] = []
    for s in alias_strings:
        alias, err = parse_alias_entry(s)
        if alias is None:
            return err or ""
        result.append(alias)
    return result


def load_choices(
    stdscr: curses.window, session: Session, error_prefix: str, method: str, *args: Any
) -> list[str] | None:
    """Sorted names from an interface.*_choices call, or None after showing the error."""
    try:
        return sorted(session.call(method, *args))
    except Exception as e:
        message_dialog(stdscr, TRANSLATE("Error"), error_prefix + format_error(e))
        return None


def choice_validator(
    choices: Sequence[str], message: str
) -> Callable[[str], str | None]:
    """Build a ListField item_validator that only accepts values from choices.

    message is a translated string with a {v} placeholder for the rejected value.
    """

    def validate(v: str) -> str | None:
        return None if v in choices else message.format(v=v)

    return validate


def build_edit_fields(
    stdscr: curses.window,
    session: Session,
    iface: dict[str, Any],
    failover_licensed: bool,
    name_readonly: bool = True,
) -> list[FormField] | None:
    """
    Build the list of FormField instances for the interface edit/create form.
    Returns the field list or None if a prerequisite API call failed.
    """
    iface_type = iface.get("type", "PHYSICAL")
    fields: list[FormField] = [
        SectionField(key="", label=TRANSLATE("Interface Settings")),
        FormField(
            key="name",
            label=TRANSLATE("Name"),
            value=iface.get("name", ""),
            readonly=name_readonly,
        ),
        FormField(
            key="description",
            label=TRANSLATE("Description"),
            value=iface.get("description", ""),
        ),
    ]

    # DHCP / IPv6 auto: only when NOT HA-licensed (mirrors midcli)
    if not failover_licensed:
        fields += [
            BoolField(
                key="ipv4_dhcp",
                label=TRANSLATE("IPv4 DHCP"),
                value=iface.get("ipv4_dhcp", False),
            ),
            BoolField(
                key="ipv6_auto",
                label=TRANSLATE("IPv6 Auto"),
                value=iface.get("ipv6_auto", False),
            ),
        ]

    alias_strs = []
    for a in iface.get("aliases", []):
        if a.get("type") in ("INET", "INET6"):
            alias_strs.append(alias_str(a))
    fields.append(
        ListField(
            key="_aliases",
            label=TRANSLATE("Aliases (CIDR)"),
            value=alias_strs,
            item_label=TRANSLATE("Address"),
            item_validator=validate_alias_str,
        )
    )

    if failover_licensed:
        node_ips = []
        for a in iface.get("failover_aliases", []):
            node_ips.append(a.get("address", ""))
        virtual_ips = []
        for a in iface.get("failover_virtual_aliases", []):
            virtual_ips.append(a.get("address", ""))
        fields += [
            SectionField(key="", label=TRANSLATE("Failover Settings")),
            BoolField(
                key="failover_critical",
                label=TRANSLATE("Failover Critical"),
                value=iface.get("failover_critical", False),
            ),
            IntField(
                key="failover_group",
                label=TRANSLATE("Failover Group"),
                value=iface.get("failover_group") or 1,
                min_val=1,
            ),
            ListField(
                key="_failover_aliases",
                label=TRANSLATE("This Node IPs"),
                value=node_ips,
                item_label=TRANSLATE("IP Address"),
                item_validator=validate_ip_only,
            ),
            ListField(
                key="_failover_virtual_aliases",
                label=TRANSLATE("Virtual IPs"),
                value=virtual_ips,
                item_label=TRANSLATE("IP Address"),
                item_validator=validate_ip_only,
            ),
        ]

    if iface_type == "VLAN":
        choices = load_choices(
            stdscr,
            session,
            TRANSLATE("Could not load VLAN parent choices:\n"),
            "interface.vlan_parent_interface_choices",
        )
        if choices is None:
            return None
        fields += [
            SectionField(key="", label=TRANSLATE("VLAN Settings")),
            ChoiceField(
                key="vlan_parent_interface",
                label=TRANSLATE("Parent Interface"),
                choices=choices,
                value=choice_idx(choices, iface.get("vlan_parent_interface", "")),
            ),
            IntField(
                key="vlan_tag",
                label=TRANSLATE("VLAN Tag"),
                value=iface.get("vlan_tag") or 1,
                min_val=1,
                max_val=4094,
            ),
            IntField(
                key="vlan_pcp",
                label=TRANSLATE("Priority (PCP)"),
                value=iface.get("vlan_pcp") or 0,
                min_val=0,
                max_val=7,
            ),
        ]

    elif iface_type == "BRIDGE":
        choices = load_choices(
            stdscr,
            session,
            TRANSLATE("Could not load bridge member choices:\n"),
            "interface.bridge_members_choices",
            iface.get("name", ""),
        )
        if choices is None:
            return None
        fields += [
            SectionField(key="", label=TRANSLATE("Bridge Settings")),
            ListField(
                key="bridge_members",
                label=TRANSLATE("Members"),
                value=list(iface.get("bridge_members", [])),
                item_label=TRANSLATE("Interface"),
                item_validator=choice_validator(
                    choices, TRANSLATE("Not a valid member: {v}")
                ),
            ),
        ]

    elif iface_type == "LINK_AGGREGATION":
        port_choices = load_choices(
            stdscr,
            session,
            TRANSLATE("Could not load LAG port choices:\n"),
            "interface.lag_ports_choices",
            iface.get("name", ""),
        )
        if port_choices is None:
            return None
        fields += [
            SectionField(key="", label=TRANSLATE("Link Aggregation Settings")),
            ChoiceField(
                key="lag_protocol",
                label=TRANSLATE("Protocol"),
                choices=LAG_PROTOCOLS,
                value=choice_idx(LAG_PROTOCOLS, iface.get("lag_protocol", "LACP")),
            ),
            ListField(
                key="lag_ports",
                label=TRANSLATE("Ports"),
                value=list(iface.get("lag_ports", [])),
                item_label=TRANSLATE("Port"),
                item_validator=choice_validator(
                    port_choices, TRANSLATE("Not a valid port: {v}")
                ),
            ),
            ChoiceField(
                key="xmit_hash_policy",
                label=TRANSLATE("Xmit Hash Policy"),
                choices=XMIT_POLICIES,
                value=choice_idx(
                    XMIT_POLICIES, iface.get("xmit_hash_policy", "LAYER2+3")
                ),
            ),
            ChoiceField(
                key="lacpdu_rate",
                label=TRANSLATE("LACPDU Rate"),
                choices=LACPDU_RATES,
                value=choice_idx(LACPDU_RATES, iface.get("lacpdu_rate", "SLOW")),
            ),
        ]

    fields += [
        SectionField(key="", label=TRANSLATE("Other Settings")),
        IntField(
            key="mtu",
            label=TRANSLATE("MTU"),
            value=iface.get("mtu") or 0,
            min_val=0,
            max_val=9000,
            help_text=TRANSLATE("Set to 0 to use the system default MTU"),
        ),
    ]

    return fields


def collect_payload(
    result: dict[str, Any], iface: dict[str, Any], failover_licensed: bool
) -> dict[str, Any] | str:
    """
    Convert form result into an API payload dict.
    Returns the dict on success or an error string on failure.
    """
    payload: dict[str, Any] = {}
    if "description" in result:
        payload["description"] = result["description"]

    # DHCP / IPv6 auto are forced off on HA systems
    if failover_licensed:
        payload["ipv4_dhcp"] = payload["ipv6_auto"] = False
    else:
        for k in ("ipv4_dhcp", "ipv6_auto"):
            if k in result:
                payload[k] = result[k]

    aliases = aliases_to_payload(result.get("_aliases", []))
    if isinstance(aliases, str):
        return aliases
    payload["aliases"] = aliases

    if failover_licensed:
        for k in ("failover_critical", "failover_group"):
            if k in result:
                payload[k] = result[k]
        for key in ("failover_aliases", "failover_virtual_aliases"):
            ips = result.get("_" + key, [])
            parsed = []
            for s in ips:
                err = validate_ip_only(s)
                if err:
                    return err
                parsed.append(parse_ip_only(s))
            payload[key] = parsed

    type_keys = TYPE_KEYS.get(iface.get("type", "PHYSICAL"), ())
    for k in type_keys:
        if k in result:
            payload[k] = result[k]

    # MTU — send None if 0 (API treats 0/None as "use default")
    mtu = result.get("mtu", 0)
    payload["mtu"] = None if mtu == 0 else mtu

    return payload
