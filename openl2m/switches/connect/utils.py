#
# This file is part of Open Layer 2 Management (OpenL2M).
#
# OpenL2M is free software: you can redistribute it and/or modify it under
# the terms of the GNU General Public License version 3 as published by
# the Free Software Foundation.
#
# This program is distributed in the hope that it will be useful, but WITHOUT
# ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or
# FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for
# more details.  You should have received a copy of the GNU General Public
# License along with OpenL2M. If not, see <http://www.gnu.org/licenses/>.
#
import ipaddress
import pprint
import re
from requests import Response
from django.conf import settings

from switches.utils import dprint
from switches.connect.classes import Interface

#
# This file contains general utility functions
#


def interface_name_to_long(name: str) -> str:
    # convert a short interface name, Gi0/1, Te1/0/1, etc.
    # to their equivalent long names GigabitEthernet0/1, TenGigabitEthernet1/0/1, etc.
    dprint(f"interface_name_to_long() for {name}")
    # regex to get all characters before the first number
    match = re.search(r"^([a-zA-Z ]*)(\d.*)$", name)
    if match:
        dprint("   match found")
        if match.group(1).lower() == "fa":
            newname = f"FastEthernet{match.group(2)}"
        elif match.group(1).lower() == "gi":
            newname = f"GigabitEthernet{match.group(2)}"
        elif match.group(1).lower() == "te":
            newname = f"TenGigabitEthernet{match.group(2)}"
        elif match.group(1).lower() == "fo":
            newname = f"FourtyGigabitEthernet{match.group(2)}"
        elif match.group(1).lower() == "hu":
            newname = f"HundredGigabitEthernet{match.group(2)}"
        elif match.group(1).lower() == "po":
            newname = f"Port-channel{match.group(2)}"
        # Hmm, some unknow interface format? return name again?
        else:
            newname = name
        dprint(f"   New = {newname}")
        return newname

    # no match, just return original
    dprint("   NO match found")
    return name


def standardize_ipv4_subnet(ip: str) -> str:
    """Expand an IPv4 address in the form of x/y, x.x/y, or x.x.x/y to x.x.x.x/y
    Args:
        ip (str): string representing an ipv4 subnet

    Returns:
        (str):  standardazied format, or original value if not matching.
    """
    dprint(f"standardize_ipv4_subnet({ip})")

    # match normal format 10.1.2.0/24
    if re.match(r"^(\d+)\.(\d+)\.(\d+)\.(\d+)\/(\d+)", ip):
        dprint("  Normal IP found!")
        return ip
    # match 10.1.2/x
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)\/(\d+)", ip)
    if m:
        dprint("  3-digit IP found!")
        return f"{m.group(1)}.{m.group(2)}.{m.group(3)}.0/{m.group(4)}"
    # match 10.1/x
    m = re.match(r"^(\d+)\.(\d+)\/(\d+)", ip)
    if m:
        dprint("  2-digit IP found!")
        return f"{m.group(1)}.{m.group(2)}.0.0/{m.group(3)}"
    # match 10/x
    m = re.match(r"^(\d+)\/(\d+)", ip)
    if m:
        dprint("  1-digit IP found!")
        return f"{m.group(1)}.0.0.0/{m.group(2)}"
    # this does not look like an IPv4 address:
    dprint("    NO valid IPv4 match!")
    return ip


def get_vlan_id_from_l3_interface(iface: Interface) -> int:
    """See if this interfaces is a routed vlan interface,
       and parse the vlan-id from it.

    Args:
        iface (Interface): the Interface() we are looking at

    Return:
        (int):  the Vlan ID for this routed (L3) interface, or -1 if not found.
    """
    # Comware format:
    m = re.match(r"^vlan-interface(\d+)", iface.name.lower())
    if m:
        vlan_id = int(m.group(1))
        dprint(f"get_vlan_id_from_l3_interface() found Comware vlan {vlan_id}")
        return vlan_id
    # Cisco format:
    m = re.match(r"^vlan(\d+)", iface.name.lower())
    if m:
        vlan_id = int(m.group(1))
        dprint(f"get_vlan_id_from_l3_interface() found Cisco vlan {vlan_id}")
        return vlan_id
    # not found
    return -1


def subnet_mask_to_cidr(subnet_mask: str) -> str:
    """ create a subnet mask string into the cidr /xx format
    Args:
        subnet_mask (str): the subnet mask in format "255.255.255.0"

    Returns:
        (str):  string format of the subnet_mask, eg "/24"
    """
    network = ipaddress.IPv4Network(f"0.0.0.0/{subnet_mask}")
    return f"/{network.prefixlen}"


def expand_ranges(text: str) -> list(str):
    r""" Function to expand ranges that include comma-separated numeric and string-numeric ranges.
    Expands them into a list. Disclosure: created from a prompt by Google Gemini.

    # Example usage
    input_str = "1-3,5,6,TRK1-4"
    print(expand_ranges(input_str))
    # Output: ['1', '2', '3', '5', '6', 'TRK1', 'TRK2', 'TRK3', 'TRK4']

    How it works

    • Splits by comma: Breaks the raw string into individual chunks (1-3, 5, TRK1-4).
    • Extracts components: The regex ^([^\d]*?)(\d+)(?:-(\d+))?$ separates any text prefix (TRK), the starting integer (1), and the optional ending integer after a hyphen (4).
    • Expands ranges: Loops from the start number to the end number (inclusive) and reattaches the prefix. If there is no hyphen, end defaults to start, adding just the single item.
    • Preserves zero-padding: If your inputs ever include leading zeros (like TRK01-03), num:0{pad}d keeps the formatting intact.
    If your input data includes edge cases, let me know:
    • Repeated prefixes on both sides of the hyphen (e.g., TRK1-TRK4)
    • Different delimiters (spaces, semicolons, or line breaks)
    • Numeric output types (returning integers instead of strings when no prefix exists)

    Args:
        text (str): the string represening the ranges to expand

    Returns:
        (list): a list items that are the individual expanded string entries.
    """
    results = []
    # Pattern matches: optional non-digit prefix, start number, optional (- end number)
    pattern = re.compile(r"^([^\d]*?)(\d+)(?:-(\d+))?$")

    for part in text.split(","):
        part = part.strip()
        if not part:
            continue

        match = pattern.match(part)
        if match:
            prefix, start_str, end_str = match.groups()
            start = int(start_str)
            end = int(end_str) if end_str else start

            # Preserve zero-padding if present (e.g., TRK01-03 -> TRK01, TRK02, TRK03)
            pad = len(start_str) if start_str.startswith("0") else 0

            for num in range(start, end + 1):
                results.append(f"{prefix}{num:0{pad}d}")
        else:
            # Fallback for plain text items without numbers
            results.append(part)

    return results


def debug_response(response: Response, message: str = ""):
    #
    # debug url request/response info. For use by REST API drivers that use the requests module.
    #

    # only print when both DEBUG and DEBUG_API are True:
    if not settings.DEBUG or not settings.DEBUG_API:
        dprint("REST API Debugging OFF")
        return

    dprint(
        f"\n---REQUEST {message} ---\n\n"
        f"URL: {response.request.url}\n"
        f"Method: {response.request.method}\n"
        f"Headers: {response.request.headers}\n"
        f"Body: {response.request.body}\n"
        "\n--- RESPONSE ---\n\n"
        f"Status Code: {response.status_code}\n"
        f"Reason: {response.reason}\n"
        f"Headers: {response.headers}\n"
    )
    if not response.text:
        dprint("NO body text returned.")
    else:
        content_type = response.headers.get('Content-Type', '')
        if content_type.startswith('application/json'):
            dprint(f"Content (JSON):\n{pprint.pformat(response.json())}")
        else:
            # just print text:
            dprint(f"Content (text):\n{response.text}\n")
    dprint("\n--- REQUEST END ---\n")


def debug_session(session, message: str = ""):
    """Do some print out of session cookies and headers...

    Args:
        session: a request.Session() object

    """
    if not settings.DEBUG or not settings.DEBUG_API:
        return

    dprint(f"--- SESSION INFO {message} ---\n")
    dprint(f"cookies: {session.cookies.get_dict()}")
    dprint(f"headers: {session.headers}\n------\n")
