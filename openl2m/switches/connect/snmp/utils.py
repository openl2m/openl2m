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
import struct

# import netaddr

# from django.conf import settings
from switches.utils import dprint
from switches.connect.constants import IANA_TYPE_IPV4, IANA_TYPE_IPV6

#
# This file contains SNMP utility functions
#


def is_valid_snmp_set_type(snmp_type: str):
    """Check if the 'snmp_type' is a valid string as used by the NetSnmp library.

    Args:
        snmp_type (str): the string type, e.g 'i', 'u', etc.

    Returns:
        (bool) - True if valid type, False if not.
    """
    # As set() calls the underlying 'snmpset' command from the Net-Snmp package,
    # the valid values for snmp_type are:
    # i: INTEGER — A signed 32-bit integer (e.g., snmpset ... OID i 1).
    # u: UNSIGNED — An unsigned 32-bit integer, often used for Gauge32 values.
    # s: STRING — A simple ASCII text string (e.g., snmpset ... OID s "example").
    # x: HEX STRING — A string of hexadecimal pairs (e.g., snmpset ... OID x "0a 1b 2c").
    # d: DECIMAL STRING — A string of decimal bytes separated by spaces.
    # n: NULLOBJ — Used to set an object to a null value.
    # o: OBJID — An Object Identifier (e.g., snmpset ... OID o .1.3.6.1.2.1.1.1.0).
    # t: TIMETICKS — A time value in hundredths of a second.
    # a: IPADDRESS — An IPv4 address (e.g., snmpset ... OID a 192.168.1.1).
    # b: BITS — A set of named or numbered bits.
    valid_types = ("i", "u", "s", "x", "d", "n", "o", "t", "a", "b")
    return snmp_type in valid_types


def decimal_to_hex_string_ethernet(decimals: str) -> str:
    """
    Convert SNMP decimal ethernet string "5.12.13.78.90.100"
    to hex value and colon-string "05:0c:0d:4e:5a:64"
    """
    eth_bytes = decimals.split(".")
    if len(eth_bytes) == 6:
        mac = ""
        for byte in eth_bytes:
            h = "%02X" % int(byte)  # pylint: disable=consider-using-f-string
            if not mac:
                mac += h
            else:
                mac += ":%s" % h  # pylint: disable=consider-using-f-string
        return mac
    return "00:00:00:00:00:00"


# EsSnmp v1 "ethernet" snmp return value parsing. No longer used...
# def bytes_ethernet_to_string(bytes: str) -> str:
#     """
#     Convert SNMP ethernet in 6-byte octetstring to the selected ethernet string format.
#     """
#     if len(bytes) == 6:
#         eth_string = ":".join("%02X" % ord(b) for b in bytes)
#         dprint(f"bytes_ethernet_to_string() for {eth_string}")
#         # we use the netaddr library here to make it easy on ourselves to convert to the version wanted:
#         eth = netaddr.EUI(eth_string)
#         # make sure we use consistent string representation of this ethernet address:
#         eth.dialect = settings.MAC_DIALECT
#         return str(eth)
#     return ""

# EzSnmp v2 "bytes as string" conversion to byte value.
def hex_string_to_bytes(hex_string: str) -> bytes:
    """
    Convert a space-separated hex string "20 00" into a bytes value.
    
    Args:
        hex_string(str): string of hexadecimal byte values.

    Returns:
        (bytes):    the byte value of hex_string
    """
    dprint(f"hex_string_to_bytes('{hex_string}')")
    # this could also be an empty string " ", meaning all bits 0 !
    if not hex_string.strip():
        dprint("  empty - return 0x00")
        return b'\x00'
    if len(hex_string) == 1:
        dprint("  single char !")
        # single character, likely a 'printable' value, so convert to byte
        return hex_string.encode("utf-8")
    # remaining should be real hex string
    try:
        dprint("  trying .fromhex()")
        return bytes.fromhex(hex_string)
    except Exception as err:
        dprint(f"  ERROR - returning 0x00: {err}")
        return b'\x00'

# EsSnmp v2 "ethernet" snmp return value parsing.
def hex_string_to_ethernet(hex_string: str) -> str:
    """
    Convert a space-separated hex string "00 00 5E 00 01 65"
    into an ethernet string "00:00:5e:00:01:65"

    Note this does NO validation at all!
    """
    # do a quick validation of the data as we have seen some strange return data from ezsnmp v2.3:
    # clean:
    # ====> SNMP READ: .1.3.6.1.2.1.4.22.1.2.2024.10.224.64.32 Hex-STRING = '00 02 C9 56 33 5B'
    # _parse_mibs_net_to_media() OID=.1.3.6.1.2.1.4.22.1.2.2024.10.224.64.32 = '00 02 C9 56 33 5B'
    # error, bytes string instead of hex string:
    # ====> SNMP READ: .1.3.6.1.2.1.4.22.1.2.2024.10.224.64.34 STRING = 'PkKl%0'
    # _parse_mibs_net_to_media() OID=.1.3.6.1.2.1.4.22.1.2.2024.10.224.64.34 = 'PkKl%0'

    # Net-SNMP has a long-standing bug where some Ethernet addresses in the 'ipNetToMediaPhysAddress' are returned
    # as STRING, instead of Hex-STRING. We can force return of Hex-String with the Session() attribute "print_hex_string"
    # to work around this...This attribute has a 'setter'
    # see https://github.com/carlkidcrypto/ezsnmp/issues/1031
    # and https://github.com/carlkidcrypto/ezsnmp/blob/main/ezsnmp/session.py#L585
    # self._snmp_session.print_hex_strings = True
    # NOTE: this is stored in the session, and appears to not be properly reset, so we are not using this.
    # instead we rely on parsing in hex_string_to_ethernet() for string length to catch this!

    if len(hex_string) == 17:
        return ":".join(hex_string.split()).lower()
    if len(hex_string) == 6:  # bytes representation as string!
        return ":".join("%02x" % ord(b) for b in hex_string)
    return ""


def hex_string_to_ip(hex_string: str) -> str:
    """
    Convert a space-separated hex string into an IPv4 or IPv6 address.
    Defined in the LLDP MIB LldpChassisId, the first byte is the IANA Address Family Number:
    01=IPv4 02=IPv6, the remaining hex numbers are the byte values of the address.
    E.g.:
    "01 0A 01 64 C8" = IPv4 10.1.100.200
    "02 FD AB 00 01 00 02 00 00 00 00 00 00 00 00 00 10" = IPv6 fdab:1:2::16

    Note this does NO validation at all!
    """
    # dprint(f"hex_string_to_ip() for '{hex_string}'")
    try:
        hexvalues = hex_string.split(' ')
        if hexvalues[0] == '01':  # IPv4,  take individual bytes as integers, and format with .
            # dprint("FOUND IPv4")
            return ".".join(str(int(b, 16)) for b in hexvalues[1:])
        elif hexvalues[0] == '02':  # IPv6
            # dprint("FOUND IPv6")
            # the IPv6 starts at the 4th char:
            clean_hex = hex_string[3:].replace(" ", "")
            # dprint(f"CLEAN HEX: {clean_hex}")
            return ipaddress.IPv6Address(int(clean_hex, 16))
        else:
            # we don't parse the other types...
            return "Unknown Address Type"
    except Exception as err:
        dprint(f"ERROR caught in hex_string_to_ip(): {err}")
        return "Unknown Address Type"


def get_ip_from_sub_oid(sub_oid: str, addr_type: int, has_length: bool) -> str:
    """Convert an OID sub-sub_oid to an IP address in string format.
    Note: currently does NOT do IPV6 parsing yet!

    Params:
        sub_oid (str): the sub_oid is the final part of the returned SNMP OID.
                       It may contains length as first number, followed by the rest of the IP digits in dotted-decimal format.
        addr_type (int): either IANA_TYPE_IPV4 (1) or IANA_TYPE_IPV6 (2). This defines format of the sub_oid string.
        has_length (bool): if True, first byte in sub_oid is length, ie. "<length>.<ip in dotted-decimal>"
                           False: format is "<ip in dotted-decimal>"
    Returns:
        (str): the parsed IP address in string format, or "" if invalid.
    """
    dprint(f"get_ip_from_sub_oid(sub_oid={sub_oid}, addr_type={addr_type}, has_length={has_length})")
    if addr_type == IANA_TYPE_IPV4:
        if has_length:
            # for IPv4, encoding is simply the length (always 4) followed by IP:
            parts = sub_oid.split(".", 1)  # only split in 2
            if int(parts[0]) != 4:  # looks valid
                # very unlikely to happen (only if bad snmp implementation on device):
                dprint(f"  INVALID IPv4 length field, expected 4, got {int(parts[0])}")
                return ""
            # the remaining part is the IPv4 address:
            ip = parts[1]
        else:
            # no length, just use full sub-oid as IPv4:
            ip = sub_oid
        dprint(f"  IPv4={ip}")
        return ip

    if addr_type == IANA_TYPE_IPV6:
        # for IPv6, encoding has optional length (always 16) followed by IP:
        if has_length:
            parts = sub_oid.split(".", 1)  # only split in 2
            if int(parts[0]) != 16:  # invalid
                dprint(f"  INVALID IPv6 lenght field, expected 16, got {int(parts[0])}")
                return ""
            # the IPv6 is encoded in the rest of the OID:
            oid_ip = parts[1]
        else:
            # no length, just use full sub-oid:
            oid_ip = sub_oid
        # move from dotted decimal to IPv6 format. Convert OID string into list of integers:
        ipv6_list = [int(octet) for octet in oid_ip.split(".")]
        # Pack the integers into a byte string
        ipv6_bytes = struct.pack("!16B", *ipv6_list)
        # convert to proper format:
        try:
            ipv6 = ipaddress.ip_address(ipv6_bytes)
            if ipv6.version == 6:  # valid!
                dprint(f"  IPv6={ipv6}")
                return str(ipv6)
            # invalid!
            dprint(f"  INVALID Ipv6 conversion, version return: {ipv6.version}")
            return ""
        except Exception as err:
            dprint(f"  IPv6 conversion failed - {err}")
            return ""

    dprint(f"  INVALID TYPE {addr_type}")
    return ""
