"""
The form fields and the API payload for the network interface plugin.
"""

import curses
import ipaddress
from types import MappingProxyType
from typing import Any, Callable, Sequence

from truenas_tui.session import Session
from truenas_tui.tui.dialogs import error_dialog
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
    "build_edit_fields",
    "choice_idx",
    "choice_validator",
    "collect_payload",
    "controller_help",
    "iface_summary",
    "is_failover_licensed",
    "load_choices",
    "parse_alias",
    "parse_ip_only",
    "validate_alias_str",
    "validate_ip_only",
)


# The protocols that interface.lag_supported_protocols gives. Middleware refuses
# the other protocols of the API schema.
LAG_PROTOCOLS = ("LACP", "FAILOVER", "LOADBALANCE")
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
    """
    Format an alias dict into a human-readable CIDR string.

    The netmask is absent from the aliases of the interface state, where the API
    declares it as not required.
    """
    addr: str = alias.get("address", "")
    netmask = alias.get("netmask")
    if netmask is not None:
        return f"{addr}/{netmask}"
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
        if a.get("type") not in ("INET", "INET6"):
            continue
        # Every interface has a link local address that nobody configured, so
        # naming it here would push the rest of the line off the screen.
        if str(a.get("address", "")).lower().startswith("fe80:"):
            continue
        active.append(alias_str(a))

    parts = []
    if itype and itype not in ("PHYSICAL",):
        parts.append(f"[{itype}]")
    if configured:
        parts.append("cfg: " + ", ".join(configured))
    # The active addresses are worth a column of their own only where they
    # differ from the configured ones, which is the case the reader looks for.
    # Repeating them is what made this line longer than the screen.
    if sorted(active) != sorted(configured):
        parts.append("act: " + (", ".join(active) if active else "none"))
    suffix = "  ".join(parts) if parts else "(no addresses)"
    return f"{name:<12}  {suffix}"


def validate_alias_str(s: str) -> str | None:
    """Return an error when s is not an address and a prefix length.  Used as ListField item_validator."""
    if "/" in s:
        try:
            alias = ipaddress.ip_interface(s)
        except ValueError:
            pass
        else:
            if alias.network.prefixlen == 0:
                # Middleware then holds the whole address space as used by this
                # interface, and refuses every other address on every interface.
                return "The prefix length of an alias must be 1 or more: {s}".format(
                    s=s
                )
            return None
    return "Alias must be an address and a prefix length, such as 192.168.1.1/24: {s}".format(
        s=s
    )


def parse_alias(s: str) -> dict[str, Any]:
    """Convert an alias that validate_alias_str accepts into an alias dict."""
    iface = ipaddress.ip_interface(s)
    aftype = "INET6" if iface.version == 6 else "INET"
    return {
        "type": aftype,
        "address": str(iface.ip),
        "netmask": iface.network.prefixlen,
    }


def validate_ip_only(s: str) -> str | None:
    """Validate a bare IP address (no prefix length).  Used for HA failover lists."""
    if "/" in s:
        return "Specify a bare IP address (no prefix length)"
    try:
        ipaddress.ip_address(s)
        return None
    except ValueError:
        return "Invalid IP address: {s}".format(s=s)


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


def controller_help(letter: str, node: str | None) -> str:
    """The help text for the addresses of HA controller A or B. node is from failover.node."""
    here = " You are on this controller." if node == letter else ""
    return f"The addresses of TrueNAS controller {1 if letter == 'A' else 2}.{here}"


def is_failover_licensed(session: Session) -> bool:
    try:
        return bool(session.call("failover.licensed"))
    except Exception:
        return False


def load_choices(
    stdscr: curses.window, session: Session, error_prefix: str, method: str, *args: Any
) -> list[str] | None:
    """Sorted names from an interface.*_choices call, or None after showing the error."""
    try:
        return sorted(session.call(method, *args))
    except Exception as e:
        error_dialog(stdscr, e, error_prefix)
        return None


def choice_validator(
    choices: Sequence[str], message: str
) -> Callable[[str], str | None]:
    """Build a ListField item_validator that only accepts values from choices.

    message has a {v} placeholder for the rejected value.
    """

    def validate(v: str) -> str | None:
        return None if v in choices else message.format(v=v)

    return validate


def build_edit_fields(
    stdscr: curses.window,
    session: Session,
    iface: dict[str, Any],
    failover_licensed: bool,
) -> list[FormField] | None:
    """
    Build the list of FormField instances for the interface edit/create form.
    Returns the field list or None if a prerequisite API call failed.
    """
    iface_type = iface.get("type", "PHYSICAL")
    node = None
    if failover_licensed:
        try:
            node = session.call("failover.node")
        except Exception:
            pass  # The help texts then do not say which controller this is.
    fields: list[FormField] = [
        SectionField(key="", label="Interface Settings"),
        FormField(
            key="name",
            label="Name",
            value=iface.get("name", ""),
            # The menu does not offer a rename, although interface.update
            # takes a new name. A new interface has no id yet and its name must
            # stay editable, because middleware refuses a name that does not
            # match the type and the form that opens again is this one.
            readonly="id" in iface,
        ),
        FormField(
            key="description",
            label="Description",
            value=iface.get("description", ""),
        ),
    ]

    # As in midcli, an HA-licensed system cannot use DHCP or IPv6 auto.
    if not failover_licensed:
        fields += [
            BoolField(
                key="ipv4_dhcp",
                label="IPv4 DHCP",
                value=iface.get("ipv4_dhcp", False),
            ),
            BoolField(
                key="ipv6_auto",
                label="IPv6 Auto",
                value=iface.get("ipv6_auto", False),
            ),
        ]

    alias_strs = []
    for a in iface.get("aliases", []):
        if a.get("type") in ("INET", "INET6"):
            alias_strs.append(alias_str(a))
    # On HA, aliases has the addresses of controller A, and failover_aliases has the
    # addresses of controller B, on both controllers.
    fields.append(
        ListField(
            key="_aliases",
            label="Controller 1 (CIDR)" if failover_licensed else "Aliases (CIDR)",
            value=alias_strs,
            item_label="Address",
            item_validator=validate_alias_str,
            help_text=controller_help("A", node) if failover_licensed else "",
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
            SectionField(key="", label="Failover Settings"),
            BoolField(
                key="failover_critical",
                label="Failover Critical",
                value=iface.get("failover_critical", False),
            ),
            # Empty sends null. A number makes interface.create ask for all the HA
            # addresses, and middleware does not accept one for a link aggregation port.
            IntField(
                key="failover_group",
                label="Failover Group",
                value=iface.get("failover_group") or "",
                min_val=1,
                optional=True,
            ),
            ListField(
                key="_failover_aliases",
                label="Controller 2 IPs",
                value=node_ips,
                item_label="IP Address",
                item_validator=validate_ip_only,
                help_text=controller_help("B", node),
            ),
            ListField(
                key="_failover_virtual_aliases",
                label="Virtual IPs",
                value=virtual_ips,
                item_label="IP Address",
                item_validator=validate_ip_only,
            ),
        ]

    if iface_type == "VLAN":
        choices = load_choices(
            stdscr,
            session,
            "Could not load VLAN parent choices:\n",
            "interface.vlan_parent_interface_choices",
        )
        if choices is None:
            return None
        fields += [
            SectionField(key="", label="VLAN Settings"),
            ChoiceField(
                key="vlan_parent_interface",
                label="Parent Interface",
                choices=choices,
                value=choice_idx(choices, iface.get("vlan_parent_interface", "")),
            ),
            IntField(
                key="vlan_tag",
                label="VLAN Tag",
                value=iface.get("vlan_tag") or 1,
                min_val=1,
                max_val=4094,
            ),
            IntField(
                key="vlan_pcp",
                label="Priority (PCP)",
                value="" if iface.get("vlan_pcp") is None else iface["vlan_pcp"],
                min_val=0,
                max_val=7,
                optional=True,
                help_text="Leave empty for no priority",
            ),
        ]

    elif iface_type == "BRIDGE":
        choices = load_choices(
            stdscr,
            session,
            "Could not load bridge member choices:\n",
            "interface.bridge_members_choices",
            iface.get("name", ""),
        )
        if choices is None:
            return None
        fields += [
            SectionField(key="", label="Bridge Settings"),
            ListField(
                key="bridge_members",
                label="Members",
                value=list(iface.get("bridge_members", [])),
                item_label="Interface",
                item_validator=choice_validator(choices, "Not a valid member: {v}"),
            ),
        ]

    elif iface_type == "LINK_AGGREGATION":
        port_choices = load_choices(
            stdscr,
            session,
            "Could not load LAG port choices:\n",
            "interface.lag_ports_choices",
            iface.get("name", ""),
        )
        if port_choices is None:
            return None
        fields += [
            SectionField(key="", label="Link Aggregation Settings"),
            ChoiceField(
                key="lag_protocol",
                label="Protocol",
                choices=LAG_PROTOCOLS,
                value=choice_idx(LAG_PROTOCOLS, iface.get("lag_protocol", "LACP")),
            ),
            ListField(
                key="lag_ports",
                label="Ports",
                value=list(iface.get("lag_ports", [])),
                item_label="Port",
                item_validator=choice_validator(port_choices, "Not a valid port: {v}"),
            ),
            ChoiceField(
                key="xmit_hash_policy",
                label="Xmit Hash Policy",
                choices=XMIT_POLICIES,
                value=choice_idx(
                    XMIT_POLICIES, iface.get("xmit_hash_policy", "LAYER2+3")
                ),
            ),
            ChoiceField(
                key="lacpdu_rate",
                label="LACPDU Rate",
                choices=LACPDU_RATES,
                value=choice_idx(LACPDU_RATES, iface.get("lacpdu_rate", "SLOW")),
            ),
        ]

    fields += [
        SectionField(key="", label="Other Settings"),
        # The range that interface.create and interface.update accept.
        IntField(
            key="mtu",
            label="MTU",
            value=iface.get("mtu") or "",
            min_val=68,
            max_val=9216,
            optional=True,
            help_text="Leave empty to use the default MTU",
        ),
    ]

    return fields


def collect_payload(
    result: dict[str, Any], iface: dict[str, Any], failover_licensed: bool
) -> dict[str, Any]:
    """
    Convert form result into an API payload dict.  The item validators of the
    ListFields already accepted each address.
    """
    payload: dict[str, Any] = {}
    if "description" in result:
        payload["description"] = result["description"]

    if failover_licensed:
        payload["ipv4_dhcp"] = payload["ipv6_auto"] = False
    else:
        for k in ("ipv4_dhcp", "ipv6_auto"):
            if k in result:
                payload[k] = result[k]

    aliases = []
    for s in result.get("_aliases", []):
        aliases.append(parse_alias(s))
    payload["aliases"] = aliases

    if failover_licensed:
        for k in ("failover_critical", "failover_group"):
            if k in result:
                payload[k] = result[k]
        for key in ("failover_aliases", "failover_virtual_aliases"):
            parsed = []
            for s in result.get("_" + key, []):
                parsed.append(parse_ip_only(s))
            payload[key] = parsed

    type_keys = TYPE_KEYS.get(iface.get("type", "PHYSICAL"), ())
    for k in type_keys:
        if k in result:
            payload[k] = result[k]

    payload["mtu"] = result.get("mtu")  # None gives the default MTU.

    return payload
