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
"""
SNMP Library for OpenL2M, based on MIB-2 based RFC standards. Uses the pysnmp library.
Some of the code here is inspired by the NAV (Network Administration Visualized) tool
Various vendor specific implementations that augment this class exist.
"""

# note that we use v3 of the new pysnmp HLAPI. This uses asyncio, instead of the old synchronous.
# see https://docs.lextudio.com/pysnmp/v7.1/
import asyncio
import datetime
import pprint
import time
import traceback

import ezsnmp
from django.conf import settings
from django.http.request import HttpRequest
from pysnmp.hlapi.v3arch.asyncio import (  # get_cmd,
    CommunityData,
    ContextData,
    ObjectIdentity,
    ObjectType,
    SnmpEngine,
    UdpTransportTarget,
    UsmUserData,
    set_cmd,
    usmAesBlumenthalCfb192Protocol,
    usmAesBlumenthalCfb256Protocol,
    usmAesCfb128Protocol,
    usmAesCfb192Protocol,
    usmAesCfb256Protocol,
    usmDESPrivProtocol,
    usmHMAC128SHA224AuthProtocol,
    usmHMAC192SHA256AuthProtocol,
    usmHMAC256SHA384AuthProtocol,
    usmHMAC384SHA512AuthProtocol,
    usmHMACMD5AuthProtocol,
    usmHMACSHAAuthProtocol,
)
from pysnmp.proto.rfc1902 import ObjectName, OctetString
from switches.connect.classes import (
    Error,
    EthernetAddress,
    Interface,
    NeighborDevice,
    PoePort,
    PoePSE,
    PortList,
    StackMember,
    Transceiver,
    Vlan,
)

# from switches.connect.connect import *
from switches.connect.connector import Connector

# from switches.connect.snmp.utils import *
from switches.connect.constants import (
    ENTITY_CLASS_CHASSIS,
    ENTITY_CLASS_MODULE,
    ENTITY_CLASS_STACK,
    GVRP_ENABLED,
    IANA_TYPE_IPV4,
    IANA_TYPE_IPV6,
    IF_TYPE_ETHERNET,
    IF_TYPE_LAGG,
    LACP_IF_TYPE_AGGREGATOR,
    LACP_IF_TYPE_MEMBER,
    LLDP_CHASSIC_TYPE_ETH_ADDR,
    LLDP_CHASSIC_TYPE_LOCAL,
    LLDP_CHASSIC_TYPE_NET_ADDR,
    LLDP_CHASSIS_TYPE_NONE,
    LLDP_PORT_SUBTYPE_CHASSIS_COMPONENT,
    LLDP_PORT_SUBTYPE_LOCAL,
    LLDP_PORT_SUBTYPE_PORT_COMPONENT,
    POE_PORT_ADMIN_DISABLED,
    POE_PORT_ADMIN_ENABLED,
)
from switches.connect.snmp.constants import (
    IF_ADMIN_STATUS_UP,
    IF_OPER_STATUS_DOWN,
    IF_OPER_STATUS_UP,
    LLDP_REM_MAN_ADDR_TYPE_IFINDEX,
    LLDP_REM_MAN_ADDR_TYPE_SYSTEMPORTNUMBER,
    MAU_TYPE_BASE,
    MPLS_VRF_STATE_ENABLED,
    dot1dBasePortIfIndex,
    dot1dTpFdbPort,
    dot1qGvrpStatus,
    dot1qNumVlans,
    dot1qPortGvrpStatus,
    dot1qPvid,
    dot1qTpFdbPort,
    dot1qVlanStaticEgressPorts,
    dot1qVlanCurrentEgressPorts,
    dot1qVlanStaticName,
    dot1qVlanStaticRowStatus,
    dot1qVlanStaticUntaggedPorts,
    dot1qVlanCurrentUntaggedPorts,
    dot1qVlanStatus,
    dot3adAggActorAdminKey,
    dot3adAggPortActorAdminKey,
    dot3StatsDuplexStatus,
    enterprise_id_info,
    enterprises,
    entPhysicalClass,
    entPhysicalDescr,
    entPhysicalModelName,
    entPhysicalSerialNum,
    entPhysicalSoftwareRev,
    ieee8021QBridgeMvrpEnabledStatus,
    ieee8021QBridgePvid,
    ieee8021QBridgeVlanStaticEgressPorts,
    ieee8021QBridgeVlanCurrentEgressPorts,
    ieee8021QBridgeVlanStaticUntaggedPorts,
    ieee8021QBridgeVlanCurrentUntaggedPorts,
    ieee8021QBridgeVlanStaticName,
    ifAdminStatus,
    ifAlias,
    ifDescr,
    ifHighSpeed,
    ifIndex,
    ifMauType,
    ifMtu,
    ifName,
    ifOperStatus,
    ifPhysAddress,
    ifSpeed,
    ifType,
    ipAddressIfIndex,
    ipAddressPrefix,
    ipAddressPrefixOrigin,
    ipAdEntIfIndex,
    ipAdEntNetMask,
    ipNetToMediaPhysAddress,
    ipNetToPhysicalPhysAddress,
    ipv6AddrPfxLength,
    dot1xAuthAuthControlledPortControl,
    DOT1X_AUTO,
    lldpRemChassisId,
    lldpRemChassisIdSubtype,
    lldpRemManAddrIfSubtype,
    lldpRemPortDesc,
    lldpRemPortId,
    lldpRemPortIdSubType,
    lldpRemSysCapEnabled,
    lldpRemSysDesc,
    lldpRemSysName,
    mau_types,
    mplsL3VpnIfVpnClassification,
    mplsL3VpnIfVpnRouteDistProtocol,
    mplsL3VpnVrfActiveInterfaces,
    mplsL3VpnVrfDescription,
    mplsL3VpnVrfName,
    mplsL3VpnVrfOperStatus,
    mplsL3VpnVrfRD,
    pethMainPseConsumptionPower,
    pethMainPseOperStatus,
    pethMainPsePower,
    pethMainPseUsageThreshold,
    pethPsePortAdminEnable,
    pethPsePortDetectionStatus,
    snmp_mib_variables,
    sysContact,
    sysDescr,
    sysLocation,
    # syslogMsgTableMaxSize,
    sysName,
    sysObjectID,
    sysUpTime,
    vlan_createAndGo,
    vlan_destroy,
)
from switches.connect.snmp.utils import (
    hex_string_to_ethernet,
    hex_string_to_ip,
    decimal_to_hex_string_ethernet,
    get_ip_from_sub_oid,
    is_valid_snmp_set_type,
)
from switches.connect.utils import get_vlan_id_from_l3_interface
from switches.constants import (
    LOG_NEW_HOSTNAME_FOUND,
    LOG_SNMP_ERROR,
    LOG_TYPE_ERROR,
    LOG_TYPE_WARNING,
    LOG_UNDEFINED_VLAN,
    LOG_VIEW_INTERFACE,
    SNMP_V3_AUTH_MD5,
    SNMP_V3_AUTH_SHA,
    SNMP_V3_AUTH_SHA224,
    SNMP_V3_AUTH_SHA256,
    SNMP_V3_AUTH_SHA384,
    SNMP_V3_AUTH_SHA512,
    SNMP_V3_PRIV_AES,
    SNMP_V3_PRIV_AES192,
    SNMP_V3_PRIV_AES192C,
    SNMP_V3_PRIV_AES256,
    SNMP_V3_PRIV_AES256C,
    SNMP_V3_PRIV_DES,
    SNMP_V3_SECURITY_AUTH_NOPRIV,
    SNMP_V3_SECURITY_AUTH_PRIV,
    SNMP_V3_SECURITY_NOAUTH_NOPRIV,
    SNMP_VERSION_2C,
    SNMP_VERSION_3,
)
from switches.models import Log, Switch, SwitchGroup
from switches.utils import dprint, get_remote_ip


class pysnmpHelper:
    """
    Implement functionality we need to do a few simple things to handle snmp data objects
    that are OctetString / BitMap values.

    We use the "pysnmp" library for this, as ezsnmp cannot handle this cleanly,
    especially for uneven byte counts, due to how it maps everything to a unicode string internally!

    Based on the (new) async pysnmp HLAPI version 3 at
        https://docs.lextudio.com/pysnmp/v7.1/docs/api-reference
    with examples at
        https://docs.lextudio.com/pysnmp/v7.1/examples/
    """

    def __init__(self, switch: Switch):
        """
        Initialize the PySnmp bindings
        """
        self.switch = switch  # the Switch() object
        self.error = Error()
        if not self._set_auth_data():
            # cannot set auth data, throw an exception:
            raise Exception(f"{self.error.description}: {self.error.details}")

    # async def run_get(self, oid: str):

    #     snmpEngine = SnmpEngine()

    #     # Get a variable using an SNMP GET
    #     iterator = get_cmd(
    #         snmpEngine,
    #         self._auth_data,
    #         UdpTransportTarget((self.switch.primary_ip4, self.switch.snmp_profile.udp_port)).create(),
    #         ContextData(),
    #         ObjectType(ObjectName(oid)),
    #         lookupMib=False,
    #     )

    #     errorIndication, errorStatus, errorIndex, varBinds = await iterator

    #     if errorIndication:
    #         details = f"ERROR 'errorIndication' in pySNMP Engine: {pprint.pformat(errorStatus)} at {errorIndex and varBinds[int(errorIndex) - 1][0] or '?'}"
    #         snmpEngine.close_dispatcher()
    #         return (True, details)

    #     elif errorStatus:
    #         details = f"ERROR 'errorStatus' in pySNMP PDU: {pprint.pformat(errorStatus)} at {errorIndex and varBinds[int(errorIndex) - 1][0] or '?'}"
    #         snmpEngine.close_dispatcher()
    #         return (True, details)

    #     else:
    #         # store the returned data
    #         (oid, retval) = varBinds
    #         snmpEngine.close_dispatcher()
    #         return (False, retval)

    # def get(self, oid: str) -> tuple[bool, str]:
    #     """
    #     Get a single specific OID value via SNMP
    #     Returns a tuple with (error_status (bool), return_value)
    #     if error, then return_value is string with reason for error
    #     """
    #     if not self.switch:
    #         return (True, "Switch() NOT set!")
    #     if not self._auth_data:
    #         return (True, "Auth Data NOT set!")

    #     return asyncio.run(self.run_get(oid))

    async def run_set_oids_values(self, oids_values: tuple):
        """Asyncio implementation of snmp set call. See
        https://docs.lextudio.com/pysnmp/v7.1/docs/hlapi/v3arch/asyncio/manager/cmdgen/setcmd

        Args:
            self: the class instance
            oids_values (tuple): a tuple of snmp oid (str), and the value (snmp object type) to set.

        Returns:
            (bool): True on success, False on failure and will set self.error accordinglu
        """
        dprint("pysnmpHelper.run_set_oids_values() running...")

        snmpEngine = SnmpEngine()

        iterator = set_cmd(
            snmpEngine,
            self._auth_data,
            await UdpTransportTarget.create((self.switch.primary_ip4, self.switch.snmp_profile.udp_port)),
            ContextData(),
            *oids_values,
            lookupMib=False,
        )

        errorIndication, errorStatus, errorIndex, varBinds = await iterator

        if errorIndication:
            self.error.status = True
            self.error.description = "An SNMP error occurred!"
            self.error.details = f"ERROR 'errorIndication' pySNMP Engine: {pprint.pformat(errorStatus)} at {errorIndex and varBinds[int(errorIndex) - 1][0] or '?'}"
            dprint("pysnmp.run_set_oids_values() SNMP engine error!")
            snmpEngine.close_dispatcher()
            return False

        if errorStatus:
            self.error.status = True
            self.error.description = "An SNMP error occurred!"
            self.error.details = f"ERROR 'errorStatus' in pySNMP PDU: {pprint.pformat(errorStatus)} at {errorIndex and varBinds[int(errorIndex) - 1][0] or '?'}"
            dprint("pysnmp.run_set_oids_values() SNMP PDU error!")
            snmpEngine.close_dispatcher()
            return False

        dprint("pysnmpHelper.run_set_oids_values() OK!")
        return True

    def set_oids_values(self, oids_values: tuple) -> bool:
        """
        Set a single OID value. Note that 'value' has to be properly typed, see
        https://docs.lextudio.com/pysnmp/v7.1/docs/hlapi/v3arch/asyncio/manager/cmdgen/setcmd

        Args:
            self: the class instance
            oids_values (tuple): a tuple of snmp oid (str), and the value (snmp object type) to set.

        Returns:
            (bool): True on success, False on failure and will set self.error accordinglu
        """
        dprint("pysnmpHelper.set_oids_values()")
        if not self._auth_data:
            self.error.status = True
            self.error.description = "Auth Data NOT set!"
            self.error.details = "SNMP authentication data NOT set in config, please update!"
            dprint("pysnmp.set_oids_values() no auth_data!")
            return False

        dprint("pysnmpHelper.set_oids_values() about to call async")
        # we now call the worker function to perform this asynchronously
        retval = asyncio.run(self.run_set_oids_values(oids_values=oids_values))

        if not retval:
            dprint("pysnmpHelper().set_oids_values() returns False")
            return False

        # no errors
        self.error.clear()
        dprint("pysnmpHelper.set_oids_values() OK")
        return True

    def set(self, oid: str, value) -> bool:
        """
        Set a single OID value. Note that 'value' has to be properly typed, see
        http://snmplabs.com/pysnmp/docs/api-reference.html#pysnmp.smi.rfc1902.ObjectType
        Returns True if success.
        On failure, returns False, and self.error.X will be set
        """
        dprint("pysnmpHelper.set()")
        var = []
        var.append(ObjectType(ObjectIdentity(ObjectName(oid)), value))
        return self.set_oids_values(var)

    def set_multiple(self, oid_values: list) -> bool:
        """
        Set multiple OIDs in a single atomic snmp set()
        oid_tuples is a list of tuples (oid, value) containing
        the oid as a string, and a properly typed value,
        e.g. OctetString, Integer32, etc...
        Returns True if success.
        On failure, returns False, and self.error.X will be set
        """
        dprint("pysnmpHelper.set_multiple()")
        # first format in the varBinds format needed by pysnmp:
        oids_values = []
        for oid, value in oid_values:
            oids_values.append(ObjectType(ObjectIdentity(ObjectName(oid)), value))
        # now call set_oids_values() to do the work:
        return self.set_oids_values(oids_values)

    def _set_auth_data(self) -> bool:
        """
        Set the UsmUserData() for v3 or CommunityData() for v2 based on the device snmp_profile.
        Set the object in the self._auth_data variable.

        Returns:
            (bool): True on success, False on failure, and set the self.error() object.
        """
        if not self.switch:
            # we need a Switch() object!
            self.error.status = True
            self.error.description = "No device found!"
            self.error.details = "Cannot set SNMP authentication, as no device is found!"
            return False

        if self.switch.snmp_profile.version == SNMP_VERSION_2C:
            self._auth_data = CommunityData(self.switch.snmp_profile.community)
            return True

        if self.switch.snmp_profile.version == SNMP_VERSION_3:
            # NoAuthNoPriv
            if self.switch.snmp_profile.sec_level == SNMP_V3_SECURITY_NOAUTH_NOPRIV:
                self._auth_data = UsmUserData(self.switch.snmp_profile.username)
                return True

            # AuthNoPriv
            if self.switch.snmp_profile.sec_level == SNMP_V3_SECURITY_AUTH_NOPRIV:
                if self.switch.snmp_profile.auth_protocol == SNMP_V3_AUTH_MD5:
                    auth_protocol = usmHMACMD5AuthProtocol
                elif self.switch.snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA:
                    auth_protocol = usmHMACSHAAuthProtocol
                elif self.switch.snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA224:
                    auth_protocol = usmHMAC128SHA224AuthProtocol
                elif self.switch.snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA256:
                    auth_protocol = usmHMAC192SHA256AuthProtocol
                elif self.switch.snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA384:
                    auth_protocol = usmHMAC256SHA384AuthProtocol
                elif self.switch.snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA512:
                    auth_protocol = usmHMAC384SHA512AuthProtocol
                else:
                    # should never happen:
                    self.error.status = True
                    self.error.description = "Unknown authentication method"
                    self.error.details = f"auth_protocol = {self.switch.snmp_profile.auth_protocol} is unknown!"
                    return False

                self._auth_data = UsmUserData(
                    self.switch.snmp_profile.username,
                    self.switch.snmp_profile.passphrase,
                    authProtocol=auth_protocol,
                )
                return True

            # AuthPriv
            if self.switch.snmp_profile.sec_level == SNMP_V3_SECURITY_AUTH_PRIV:
                # authentication protocol
                auth_protocol = usmHMACSHAAuthProtocol  # default to SHA-1
                if self.switch.snmp_profile.auth_protocol == SNMP_V3_AUTH_MD5:
                    auth_protocol = usmHMACMD5AuthProtocol
                elif self.switch.snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA:
                    auth_protocol = usmHMACSHAAuthProtocol
                elif self.switch.snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA224:
                    auth_protocol = usmHMAC128SHA224AuthProtocol
                elif self.switch.snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA256:
                    auth_protocol = usmHMAC192SHA256AuthProtocol
                elif self.switch.snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA384:
                    auth_protocol = usmHMAC256SHA384AuthProtocol
                elif self.switch.snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA512:
                    auth_protocol = usmHMAC384SHA512AuthProtocol
                else:
                    # should never happen:
                    self.error.status = True
                    self.error.description = "Unknown authentication method"
                    self.error.details = f"auth_protocol = {self.switch.snmp_profile.auth_protocol} is unknown!"
                    return False

                # privacy protocol
                priv_protocol = usmAesCfb128Protocol  # default to AES-128
                if self.switch.snmp_profile.priv_protocol == SNMP_V3_PRIV_DES:
                    priv_protocol = usmDESPrivProtocol
                elif self.switch.snmp_profile.priv_protocol == SNMP_V3_PRIV_AES:
                    priv_protocol = usmAesCfb128Protocol
                elif self.switch.snmp_profile.priv_protocol == SNMP_V3_PRIV_AES192:
                    priv_protocol = usmAesCfb192Protocol
                elif self.switch.snmp_profile.priv_protocol == SNMP_V3_PRIV_AES256:
                    priv_protocol = usmAesCfb256Protocol
                elif self.switch.snmp_profile.priv_protocol == SNMP_V3_PRIV_AES192C:
                    priv_protocol = usmAesBlumenthalCfb192Protocol
                elif self.switch.snmp_profile.priv_protocol == SNMP_V3_PRIV_AES256C:
                    priv_protocol = usmAesBlumenthalCfb256Protocol
                else:
                    # should never happen:
                    self.error.status = True
                    self.error.description = "Unknown privacy method"
                    self.error.details = f"priv_protocol = {self.switch.snmp_profile.priv_protocol} is unknown!"
                    return False

                self._auth_data = UsmUserData(
                    self.switch.snmp_profile.username,
                    self.switch.snmp_profile.passphrase,
                    self.switch.snmp_profile.priv_passphrase,
                    authProtocol=auth_protocol,
                    privProtocol=priv_protocol,
                )
                return True

            # unknown security level! Should not happen...
            self.error.status = True
            self.error.description = "Unknown Security Level!"
            self.error.description = f"Security Level requested: {self.switch.snmp_profile.sec_level}"
            return False

        # unknown version!
        self.error.status = True
        self.error.description = f"SNMP Version {self.switch.snmp_profile.version} not supported!"
        return False

    # def _parse_oid_with_fixup(self, oid: str, value: Any, snmp_type: str, parser):
    #     """
    #     Parse OID data from the pysnmp library. We need to map data types, as
    #     ezsnmp returns everything as a Python str() object!
    #     Function does not return anything.
    #     """
    #     dprint("\n_parse_oid_with_fixup()")
    #     dprint(f"HANDLING OID: {str(oid)}")
    #     dprint(f" value type = {str(type(value))}")
    #     dprint(f"  snmp_type = {snmp_type}")
    #     dprint(f"     length = {len(value)}")
    #     # change some types, and pass
    #     # pysnmp types:
    #     if 'DisplayString' in snmp_type:
    #         newvalue = str(value)
    #     elif 'OctetString' in snmp_type:
    #         newvalue = str(value)
    #     # ezsnmp types, already str() !
    #     # elif ('OCTETSTR' in snmp_type):
    #     #    dprint("   OCTETSTRING already as str()")
    #     #    #see https://github.com/kamakazikamikaze/easysnmp/issues/91
    #     #    newvalue = value
    #     # elif ('INTEGER' in snmp_type):
    #     #    dprint("   INTEGER to int()")
    #     #    newvalue = int(value)
    #     # elif ('GAUGE' in snmp_type):
    #     #    dprint("   GAUGE to int()")
    #     #    newvalue = int(value)
    #     # elif ('TICKS' in snmp_type):
    #     #    dprint("   TICKS to int()")
    #     #    newvalue = int(value)
    #     # elif ('OBJECTID' in snmp_type):
    #     #    dprint("   OBJECTID already as str()")
    #     #    newvalue = value
    #     else:
    #         # default is already string
    #         newvalue = value

    #     # go parse the oid data
    #     if parser:
    #         # specific data parser
    #         parser(oid, newvalue)
    #     else:
    #         # default parser
    #         self._parse_oid(oid, newvalue)


class SnmpConnector(Connector):
    """
    This class implements a "Generic SNMP" standards-based switch connection interface.
    Note: in "vendors" folder are several classes that implement vendor-specific parts of this generic class.
    """

    def __init__(self, request: HttpRequest, group: SwitchGroup, switch: Switch):
        """
        Initialize the SNMP object

        params:
            request: the HttpRequest object from Django
            group: the SwitchGroup the deviec is a member of.
            switch: the Switch() object for this device.
        """
        dprint("SnmpConnector() __init__")
        super().__init__(request=request, group=group, switch=switch)

        self.vendor_name = "Generic SNMP device"
        self.description = "Generic SNMP connector"  # what type of class is running!

        if self.__class__.__name__ == "SnmpConnector":
            self.add_warning(
                "Device is using the Generic SNMP driver! This means it is not tested, and will likely have unexpected behaviour. Please proceed with caution!"
            )

        # SNMP specific attributes:
        self.object_id = ""  # SNMP system OID value, used to find type of switch
        self.sys_uptime = 0  # sysUptime is a tick count in 1/100th of seconds per tick, since boot
        self.sys_uptime_timestamp = 0  # timestamp when sysUptime was read.
        self.qbridge_port_to_if_index: dict[int, str] = (
            {}
        )  # this maps Q-Bridge port id as key (int) to MIB-II ifIndex (str)
        self.dot1tp_fdb_to_vlan_index: dict[int, int] = (
            {}
        )  # forwarding database index to vlan index mapping. Note many switches do not use this...
        self.ipv4_to_if_index: dict[str, str] = (
            {}
        )  # the IPv4 addresses as keys, with stored value ifIndex (string); needed to map netmask to interface
        # self.has_connector = True   # value of IFMIB_CONNECTOR

        # VLAN related variables
        self.vlan_id_by_index: dict[int, int] = (
            {}
        )  # list of vlan indexes and their vlan ID's. Note on many switches these two are the same!

        # SNMP context related (used in v3 only, for most devices)
        self.vlan_id_context = 0  # non-zero if the current function is running in the context of a specific vlan

        # PoE related:
        self.poe_port_entries: dict[str, PoePort] = (
            {}
        )  # PoePort() port power entries, used to store until we can map to interface

        # Netmiko is used for SSH connections. Here are some defaults a class can set.
        # Note that for this 'generic' SNMP driver, we don't set defaults!
        # this needs to be overwritten in sub-classes that inherited from us.
        self.netmiko_device_type = ""
        # the command that should be sent to disable screen paging
        # let Netmiko decide this...
        # self.netmiko_disable_paging_command = ""

        # if no Snmp Profile, or profile is R/O, then set connector to read-only:
        if not self.switch.snmp_profile or self.switch.snmp_profile.read_only:
            self.read_only = True

        # capabilities of the snmp drivers:
        self.can_change_admin_status = True
        self.can_change_vlan = True
        self.can_edit_vlans = True
        self.can_change_poe_status = True
        self.can_change_description = True
        self.can_save_config = False  # do we have the ability (or need) to execute a 'save config' or 'write memory' ?
        self.can_reload_all = True  # if true, we can reload all our data (and show a button on screen for this)
        self.can_edit_tags = True  # True if this driver can edit 802.1q tagged vlans on interfaces

        """
        attributes to track ezsnmp library
        """
        self._snmp_session = False  # ezsnmp session object
        # initialize the snmp "connection/session"
        if not self._set_snmp_session():
            dprint("   ERROR: cannot get SNMP session!")
            self.log_error()
            raise Exception("Cannot get SNMP session, did you configure a profile?")

        # caching related. Add attributes that do not get cached:
        self.set_do_not_cache_attribute("_snmp_session")
        self.set_do_not_cache_attribute("poe_port_entries")

    ##########################################
    #                                        #
    # EzSnmp based methods for SNMP sessions #
    #                                        #
    ##########################################

    def _set_snmp_session(self, com_or_ctx: str = "") -> bool:
        """
        Get a ezsnmp Session() object for this snmp connection.

        params:
            com_or_ctx - the community to override the snmp profile settings if v2,
                         or the snmp v3 context to use.

        Return:
            (bool) - True if succesful, False if not!

        """
        dprint("_set_snmp_session()")
        if not self.switch.snmp_profile:
            # should never happen!
            dprint("  ERROR: switch.snmp_profile NOT set!")
            return False

        snmp_profile = self.switch.snmp_profile
        if snmp_profile.version == SNMP_VERSION_2C:
            dprint("version 2c")
            # use specific given community, if set:
            if com_or_ctx:
                community = com_or_ctx
            else:
                # use profile setting
                community = snmp_profile.community
            try:
                self._snmp_session = ezsnmp.Session(
                    hostname=self.switch.primary_ip4,
                    version=snmp_profile.version,
                    community=community,
                    port_number=snmp_profile.udp_port,
                    print_oids_numerically=True,
                    print_enums_numerically=True,
                    print_timeticks_numerically=True,
                    timeout=settings.SNMP_TIMEOUT,
                    retries=settings.SNMP_RETRIES,
                    set_max_repeaters_to_num=settings.SNMP_MAX_REPETITIONS,
                )
            except Exception as err:
                dprint(f"ERROR with snmp v2 session: {err!r}")
                self.add_log(
                    description=f"ERROR with snmp v2 session: {err}", type=LOG_TYPE_ERROR, action=LOG_SNMP_ERROR
                )
                return False

            return True

        # everything else is version 3
        if snmp_profile.version == SNMP_VERSION_3:
            # EzSNMPO does not like empty auth and priv, so set low defaults.
            auth_protocol = "MD5"
            privacy_protocol = "DES"
            security_level = ""
            # NoAuthNoPriv
            if snmp_profile.sec_level == SNMP_V3_SECURITY_NOAUTH_NOPRIV:
                dprint("version 3 NoAuth-NoPriv")
                security_level = "noAuthNoPriv"

            # AuthNoPriv
            elif snmp_profile.sec_level == SNMP_V3_SECURITY_AUTH_NOPRIV:
                dprint("version 3 Auth-NoPriv")
                security_level = "authNoPriv"
                if snmp_profile.auth_protocol == SNMP_V3_AUTH_MD5:
                    auth_protocol = "MD5"
                elif snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA:
                    auth_protocol = "SHA"
                elif snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA224:
                    auth_protocol = "SHA-224"
                elif snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA256:
                    auth_protocol = "SHA-256"
                elif snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA384:
                    auth_protocol = "SHA-384"
                elif snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA512:
                    auth_protocol = "SHA-512"
                else:
                    return False

            # AuthPriv
            elif snmp_profile.sec_level == SNMP_V3_SECURITY_AUTH_PRIV:
                dprint("version 3 Auth-Priv")
                security_level = "authPriv"
                # auth protocols first
                if snmp_profile.auth_protocol == SNMP_V3_AUTH_MD5:
                    auth_protocol = "MD5"
                elif snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA:
                    auth_protocol = "SHA"
                elif snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA224:
                    auth_protocol = "SHA-224"
                elif snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA256:
                    auth_protocol = "SHA-256"
                elif snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA384:
                    auth_protocol = "SHA-384"
                elif snmp_profile.auth_protocol == SNMP_V3_AUTH_SHA512:
                    auth_protocol = "SHA-512"
                else:
                    dprint(f"Invalid AUTH protocol: {snmp_profile.auth_protocol}")
                    return False

                # priv protocols next:
                if snmp_profile.priv_protocol == SNMP_V3_PRIV_DES:
                    privacy_protocol = "DES"
                elif snmp_profile.priv_protocol == SNMP_V3_PRIV_AES:
                    privacy_protocol = "AES"
                elif snmp_profile.priv_protocol == SNMP_V3_PRIV_AES192:
                    privacy_protocol = "AES-192"
                elif snmp_profile.priv_protocol == SNMP_V3_PRIV_AES256:
                    privacy_protocol = "AES-256"
                elif snmp_profile.priv_protocol == SNMP_V3_PRIV_AES192C:
                    privacy_protocol = "AES-192C"
                elif snmp_profile.priv_protocol == SNMP_V3_PRIV_AES256C:
                    privacy_protocol = "AES-256C"
                else:
                    dprint(f"Invalid PRIV protocol: {snmp_profile.priv_protocol}")
                    return False

            else:
                # should never happen:
                dprint(f"  Unknown auth-priv security level: {snmp_profile.sec_level}")
                return False

            # now try to connect with SNMP v3:
            dprint(f"  Trying v3 with: sec_level={security_level}, auth={auth_protocol}, priv={privacy_protocol}")
            if not snmp_profile.passphrase:
                passphrase = ""
            else:
                passphrase = snmp_profile.passphrase
            if not snmp_profile.priv_passphrase:
                priv_passphrase = ""
            else:
                priv_passphrase = snmp_profile.priv_passphrase
            try:
                self._snmp_session = ezsnmp.Session(
                    hostname=self.switch.primary_ip4,
                    version=snmp_profile.version,
                    port_number=snmp_profile.udp_port,
                    print_oids_numerically=True,
                    print_enums_numerically=True,
                    print_timeticks_numerically=True,
                    timeout=settings.SNMP_TIMEOUT,
                    retries=settings.SNMP_RETRIES,
                    set_max_repeaters_to_num=settings.SNMP_MAX_REPETITIONS,
                    # here are the v3 specific entries:
                    security_level=security_level,
                    security_username=snmp_profile.username,
                    auth_protocol=auth_protocol,
                    auth_passphrase=passphrase,
                    privacy_protocol=privacy_protocol,
                    privacy_passphrase=priv_passphrase,
                    context=str(com_or_ctx),
                )
                return True

            except Exception as err:
                dprint(f"ERROR with snmp v3 session: {err!r}")
                self.add_log(
                    description=f"ERROR with snmp v3 session: {err}", type=LOG_TYPE_ERROR, action=LOG_SNMP_ERROR
                )
                return False

        # unknown SNMP version - this *should* never happen:
        self._snmp_session = False
        self.add_log(
            description=f"ERROR: UNKNOWN snmp version '{snmp_profile.version}'",
            type=LOG_TYPE_ERROR,
            action=LOG_SNMP_ERROR,
        )
        dprint("UNKNOWN snmp version!")
        return False

    # The following methods implement basic snmp functionality based on the ezsnmp library (for speed reasons).
    # If you want to use some other snmp library, inherit from SnmpConnector()
    # and override the basic snmp interfaces get(), get_snmp_branch() set(), set_multiple() and _set_snmp_session()
    # This would allow you to implement using pysnmp, netsnmp-python, etc.

    def get(self, oid: str, parser=False) -> tuple:
        """
        Get a single specific OID value via SNMP
        Returns a tuple with (error_status, return_value)
        if error, then return_value is not defined

        Params:
            oid (str): string name of SNMP OID (e.g. "ifIndex")
            parser (function): pointer name of the function used to parse the result of this MIB walk.

        Returns:
            (error, ret_val): tuple where error is True on error, and self.error() is set.
                            ret_val is the return value from ezsnmp.get() call.
        """
        dprint(f"SnmpConnector.get(oid={oid})")
        self.error.clear()

        # Perform an SNMP GET. EzSnmp v2.x returns a tuple of Result objects:
        #      oid (str), index (str), value (str), and type (str)
        # See https://carlkidcrypto.github.io/ezsnmp/html_v2.3.0/session_python.html#ezsnmp.session.Session.get
        try:
            results = self._snmp_session.get(oid)
        except Exception as e:
            self.error.status = True
            self.error.description = "Timeout or Access denied"
            self.error.details = (
                f"SNMP Get Error in {e.__class__.__name__}: oid '{oid}': {e!r} ({type(e)!s})\n{traceback.format_exc()}"
            )
            dprint(f"   ERROR in get() - Details:\n{self.error.details}\n")
            return (True, None)

        if not results:
            self.error.status = True
            self.error.description = "Empty SNMP Get response"
            self.error.details = f"SNMP Get returned no data for oid '{oid}'"
            return (True, None)

        oid_found = f"{results[0].oid}.{results[0].index}"
        dprint(f"\n====> SNMP GET: {oid_found} {results[0].type} = {results[0].value}")

        if results[0].type == "NOSUCHINSTANCE":
            self.error.status = True
            self.error.description = "Instance NOT found"
            self.error.details = f"SNMP Get Error for oid '{oid}': Instance NOT Found!"
            # log this as well
            self.add_log(
                type=LOG_TYPE_ERROR,
                action=LOG_SNMP_ERROR,
                description=f"SNMP Get Error for oid '{oid}': Instance NOT Found!",
            )
            dprint(f"   NOSUCHINSTANCE ERROR in get() for oid {oid}")
            return (True, None)

        # fix-up EzSnmp 2 returning some "STRING" types with extra \"<string>\" quotes.
        clean_value = self._clean_quotes_from_snmp_string(data_type=results[0].type, value=results[0].value)

        # parse the data, just like returns from get_branch()
        if parser:
            parser(oid_found, clean_value)
        else:
            dprint("SnmpConnector.get(): Warning - Return NOT parsed!")

        return (False, results[0])

    def get_snmp_branch(self, branch_name: str, parser, max_repetitions: int = settings.SNMP_MAX_REPETITIONS) -> int:
        """
        Bulk-walk a branch of the snmp mib, fill the data in the oid store.
        This finishes when we leave this branch.

        Args:
            branch_name(str):   SNMP OID name, e.g. "system".
            parser(*function):  function to call to parse the MIB data.

        Returns:
            (int): the count of objects returned from the snmp walk, or -1 if error.
            On error, self.error() is set appropriately.
        """
        dprint(f"\n\n### get_snmp_branch({branch_name}) ###\n")
        if branch_name not in snmp_mib_variables:
            self.error.status = True
            self.error.description = f"ERROR: invalid branch name '{branch_name}'"
            dprint(f"+++> INVALID BRANCH NAME: {branch_name}")
            self.add_warning(f"Invalid snmp branch '{branch_name}'")
            # log this as well
            self.add_log(
                type=LOG_TYPE_ERROR,
                action=LOG_SNMP_ERROR,
                description=f"ERROR getting '{branch_name}': invalid branch name",
            )
            return -1

        start_oid = snmp_mib_variables[branch_name]
        # Perform an SNMP walk
        self.error.clear()
        try:
            dprint(f"   Calling BulkWalk {start_oid}")
            # EzSnmp v2.x no longer accepts non_repeaters/max_repetitions on the call;
            # set the per-call max-repeaters on the session before invoking bulk_walk().
            self._snmp_session.set_max_repeaters_to_num = str(max_repetitions)
            start_time = time.time()
            # see https://carlkidcrypto.github.io/ezsnmp/html_v2.3.0/session_python.html#ezsnmp.session.Session.bulk_walk
            items = self._snmp_session.bulk_walk(start_oid)
            stop_time = time.time()
        except Exception as e:
            self.error.status = True
            self.error.description = "A timeout or network error occured!"
            self.error.details = (
                f"SNMP Error: get_snmp_branch {branch_name} bulk_walk(), {e!r} ({type(e)!s})\n{traceback.format_exc()}"
            )
            dprint(
                f"   get_snmp_branch({branch_name}).bulk_walk(): Exception: {e.__class__.__name__}\n{self.error.details}\n"
            )
            # log this as well
            self.add_log(
                type=LOG_TYPE_ERROR,
                action=LOG_SNMP_ERROR,
                description=f"ERROR getting '{branch_name}': {self.error.details}",
            )
            return -1

        dprint(f"   Reading return items from {start_oid}")
        # EzSnmp v2.x returns a tuple of Result objects for each result:
        #      oid (str), index (str), value (str), and type (str)
        # See docs at https://carlkidcrypto.github.io/ezsnmp/html_v2.3.0/session_python.html#ezsnmp.session.Session.bulk_walk

        count = 0
        for item in items:
            # count = count + 1     # too soon to increment valid count!
            oid_found = f"{item.oid}.{item.index}"

            if settings.DEBUG:
                # Note: with ezsnmp, the returned "item.value" is ALWAYS of type str!
                # In v2.3 the SNMP data type is reported in item.type (was item.snmp_type in v1).
                # Default net-snmp output renders non-printable octet strings as "Hex-STRING".
                if item.type in ("STRING", "Hex-STRING") and not item.value.isprintable():
                    printable_value = "CAN NOT PRINT!"
                else:
                    printable_value = item.value
                dprint(f"\n====> SNMP READ: {oid_found} {item.type} = '{printable_value}'")

            if item.type == "NOSUCHINSTANCE":
                # log this
                self.add_log(
                    type=LOG_TYPE_WARNING,
                    action=LOG_SNMP_ERROR,
                    description=f"ERROR in get_snmp_branch(): {branch_name} OID={oid_found} returned No Such Instance!",
                )

                continue

            # fix-up EzSnmp 2 returning some "STRING" types with extra \"<string>\" quotes.
            clean_value = self._clean_quotes_from_snmp_string(data_type=item.type, value=item.value)

            # call the mib parser
            try:
                parser(oid_found, clean_value)
            except Exception as e:
                self.error.status = True
                self.error.description = "A SNMP parsing error occured!"
                self.error.details = f"SNMP Error in '{branch_name}' OID={oid_found}, value='{item.value}', error {e!r} ({type(e)!s})\n{traceback.format_exc()}"
                dprint(
                    f"   Parse error in '{branch_name}' OID={oid_found}, value='{item.value}': Exception: {e.__class__.__name__}\n{self.error.details}\n"
                )
                # log this as well
                self.add_log(
                    type=LOG_TYPE_ERROR,
                    action=LOG_SNMP_ERROR,
                    description=f"ERROR parsing '{branch_name}' OID={oid_found}, value='{item.value}': {self.error.details}",
                )

            # valid entry!
            count = count + 1

        # add to timing data, for admin use!
        self.add_timing(branch_name, count, stop_time - start_time)

        dprint(f"get_snmp_branch() returns {count}")
        return count

    def set(self, oid: str, value, snmp_type, parser=None) -> bool:
        """
        Set a single OID value. Note that 'value' has to be properly typed!
        We 'force' the snmp type in the packet based on 'snmp_type'.

        Params:
            oid (str): the OID as a string, starting from ".1.x.y.x"
            value:  the value to set set. Should be properly types.
            snmp_type (str): a single character string indicating the data type of 'value'.
                As set() calls the underlying 'snmpset' command from the Net-Snmp package,
                the valid values for snmp_type are:
                i: INTEGER — A signed 32-bit integer (e.g., snmpset ... OID i 1).
                u: UNSIGNED — An unsigned 32-bit integer, often used for Gauge32 values.
                s: STRING — A simple ASCII text string (e.g., snmpset ... OID s "example").
                x: HEX STRING — A string of hexadecimal pairs (e.g., snmpset ... OID x "0a 1b 2c").
                d: DECIMAL STRING — A string of decimal bytes separated by spaces.
                n: NULLOBJ — Used to set an object to a null value.
                o: OBJID — An Object Identifier (e.g., snmpset ... OID o .1.3.6.1.2.1.1.1.0).
                t: TIMETICKS — A time value in hundredths of a second.
                a: IPADDRESS — An IPv4 address (e.g., snmpset ... OID a 192.168.1.1).
                b: BITS — A set of named or numbered bits.

        Returns:
            (bool): True if success. False on failure, and self.error.X will be set

        """
        dprint(f"SnmpConnector.set(oid={oid}, value={value}, snmp_type={snmp_type})")
        # Set a variable using an SNMP SET.
        # ezsnmp v2.3 set() takes a flat list [oid, type, value, ...].
        # see https://carlkidcrypto.github.io/ezsnmp/html_v2.3.0/session_python.html#ezsnmp.session.Session.set
        if not is_valid_snmp_set_type(snmp_type=snmp_type):
            err_string = f"ERROR: invalid SNMP SET data type: {snmp_type}, for oid {oid}"
            dprint(err_string)
            self.error.status = True
            self.error.description = "Invalid SNMP data type!"
            self.error.details = err_string
            return False

        self.error.clear()
        try:
            # self._snmp_session.set(oid=oid, value=value, snmp_type=snmp_type) - old EzSnmp v1.1
            results = self._snmp_session.set([str(oid), str(snmp_type), str(value)])
            if not results:
                # this "should" not happen...
                self.error.status = True
                self.error.description = "Empty result from SET command!"
                dprint("ERROR in set() - Empty result from SET command!")
                return False
            #
            # for item in results:
            #     dprint(f"SET returned:\nOID: {item.oid}")
            #     dprint(f"Index: {item.index}")
            #     dprint(f"Value: {item.value}")
            #     dprint(f"Type: {item.type}")
            #     dprint("-----")
        except Exception as e:
            self.error.status = True
            self.error.description = "Access denied"
            self.error.details = f"SNMP Set Error in {e.__class__.__name__}: oid '{oid}', value '{value}', value type '{type(value)}' snmp_type '{snmp_type}', Details: {e!r} ({type(e)!s})\n{traceback.format_exc()}"
            dprint(f"   ERROR in set() - Details:\n{self.error.details}\n")
            return False

        # parse the data, just like returns from get_branch()
        if parser:
            dprint("SnmpConnector.set() OK, parser called:")
            parser(str(oid), str(value))
        else:
            dprint("SnmpConnector.set() OK, return NOT parsed!")

        return True

    def set_multiple(self, oid_values: list) -> bool:
        """
        Set multiple OIDs at the same time, in a single snmp request.
        oid_values is a list of tuples (oid, value, type).
        Returns True if success, and if requested, then we also update the
        local oid cache to track the change.
        On failure, returns False, and self.error.X will be set.
        """
        dprint(f"SnmpConnector.set_multiple(oid_values={oid_values})")
        # ezsnmp v2.3 no longer has set_multiple(); the single set() takes a flat list
        # of [oid, type, value, oid, type, value, ...] entries.
        # Note the type/value order is swapped vs. our (oid, value, type) input tuples.
        #
        # See the list of valid snmp_types in the comment above for self.set() !
        #
        flat_args: list[str] = []
        for oid, value, snmp_type in oid_values:
            if is_valid_snmp_set_type(snmp_type=snmp_type):
                flat_args.extend([str(oid), str(snmp_type), str(value)])
            else:
                err_string = f"ERROR: invalid SNMP SET data type: {snmp_type}, for oid {oid}"
                dprint(err_string)
                self.error.status = True
                self.error.description = "Invalid SNMP data type!"
                self.error.details = err_string
                return False

        self.error.clear()
        try:
            # self._snmp_session.set_multiple(oid_values=oid_values) - v1.1 NO longer available in v2.x
            self._snmp_session.set(flat_args)

        except Exception as e:
            self.error.status = True
            self.error.description = "Access denied"
            self.error.details = f"SNMP Set-Multiple Error in {e.__class__.__name__}: oid values '{oid_values}', error {e!r} ({type(e)!s})\n{traceback.format_exc()}"
            dprint(f"   ERROR in set_multiple() - Details:\n{self.error.details}\n")
            return False

        return True

    def _clean_quotes_from_snmp_string(self, data_type: str, value: str) -> str:
        """Clean starting and ending \" from strings, if found.
           This is a Fix-Up for EzSnmp v2 returning some "STRING" types with extra \"<string>\" quotes.

        Args:
            data_type(str):  the data type of 'value'
            value(str): the snmp string value to clean

        Returns:
            (str): the 'cleaned' string.
        """
        dprint("_clean_quotes_from_snmp_string()")
        # numeric_values = [ord(char) for char in item.value]
        # dprint(f"chars = {numeric_values}")

        if data_type == "STRING" and value.startswith(r'\"') and value.endswith(r'\"'):
            dprint("    STRING with starting and ending quotes found, stripping!")
            return value[2:-2]
        return value

    #################################
    #
    # end of the ezsnmp interfaces #
    #                              #
    ################################

    ######################################################################
    #                                                                    #
    # various High-level methods called from the base Connector() class. #
    #                                                                    #
    ######################################################################

    def get_my_basic_info(self) -> bool:
        """
        Get the basic info for this class of devices (ie snmp devices)
        Bulk-walk the needed MIBs to get the basics of this device:
        System, Interfaces, Aliases, Qbridge and PoE MIBs
        """
        dprint("get_my_basic_info()")
        self.error.clear()
        retval = self._get_system_data()
        if retval != -1:
            retval = self._get_interface_data()
            if retval != -1:
                retval = self._get_vlan_data()
                if retval != -1:
                    retval = self._get_my_ip_addresses()
                    if retval != -1:
                        retval = self._get_lacp_data()
                        if retval != -1:
                            retval = self._get_poe_data()
                            if retval != -1:
                                # try to map poe port info to actual interfaces
                                self._map_poe_port_entries_to_interface()
                                # get interface transceiver data. Don't care if this fails.
                                self._get_interface_transceiver_types()
                                # get 802.1X port authentication data
                                retval = self._get_dot1x_data()
                                if retval != -1:
                                    return True
        return False

    def get_my_client_data(self) -> bool:
        """
        Get additional information about switch ports, eg. ethernet address, counters...
        Note this is never cached, so anytime we get fresh, "live" data!
        """
        # now load the ethernet tables every time, without caching
        if self._get_known_ethernet_addresses():  # no error
            # read LLDP as well
            self._get_lldp_data()
            # and the arp tables (after we found ethernet address, so we can update with IP)
            self._get_arp_data()
            self.switch.save()  # update counters
            return True
        return False

    def get_my_vrfs(self):
        """Read the VRFs defined on this device.
            This reads 'mplsL3VpnVrfEntry' items from the 'mplsL3VpnVrfTable'
            defined in the standard MPLS-L3VPN-STD-MIB

        Args:
            none

        Returns:
            (bool): True on success, False on failure
        """
        dprint("SnmpConnector.get_my_vrfs()")
        retval = self.get_snmp_branch(branch_name="mplsL3VpnVrfEntry", parser=self._parse_mibs_mpls_l3vpn)
        if retval < 0:
            self.add_warning("Error getting VRF info from the MPLS-L2VPN tables (mplsL3VpnVrfEntry)")

        # if we have found VRF's, let's see if we can find Interface membership:
        if self.vrfs:
            retval = self.get_snmp_branch(
                branch_name="mplsL3VpnIfVpnClassification", parser=self._parse_mibs_mpls_vrf_members
            )
            if retval < 0:
                # try another entry in case the device does not implement mplsL3VpnIfVpnClassification:
                retval = self.get_snmp_branch(
                    branch_name="mplsL3VpnIfVpnRouteDistProtocol", parser=self._parse_mibs_mpls_vrf_members
                )

        return True

    def get_my_hardware_details(self) -> bool:
        """
        Get all (possible) hardware info, stacking details, etc.
        return True if success, and False if not
        """
        # call the vendor-specific data first, if implemented
        self._get_hardware_data()

        # # read Syslog data, if any
        if hasattr(self, "_get_syslog_msgs"):
            self._get_syslog_msgs()

        # save driver info to database
        self.save_driver_info()

        return True

    ##########################################################################
    #                                                                        #
    # mid-level functions that are called from above higher-level functions. #
    #                                                                        #
    ##########################################################################

    #############################################
    # functions called from get_my_basic_info() #
    #############################################

    def _get_system_data(self) -> int:
        """
        get just the System-MIB parts, ie OID, Location, etc.
        Return a negative value if error occured, or 1 if success
        """
        retval = self.get_snmp_branch(branch_name="system", parser=self._parse_mibs_system)
        if retval < 0:
            self.add_warning("Error getting 'System-Mib' (system)")
            return retval  # error of some kind

        # add some more info about the configuration/settings
        if self.switch.snmp_profile:
            snmp_profile_name = self.switch.snmp_profile.name
        else:
            snmp_profile_name = "NOT SET!"
        self.add_more_info("System", "Snmp Profile", snmp_profile_name)
        self.add_more_info("System", "Vendor ID", get_switch_enterprise_info(self.object_id))
        # first time when data was read:
        self.add_more_info(
            "System", "Read Time", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.sys_uptime_timestamp))
        )

        # see if the hostname changed
        if self.hostname and self.switch.hostname != self.hostname:
            self.switch.hostname = self.hostname
            self.switch.save()
            self.add_log(type=LOG_TYPE_WARNING, action=LOG_NEW_HOSTNAME_FOUND, description="New System Hostname found")

        return 1

    def _get_interface_data(self) -> int:
        """
        Get Interface MIB data from the switch. We are not reading the whole MIB-II branch at ifTable,
        but to speed it up, we run individual branches that we need ...
        Returns 1 on succes, -1 on failure
        """
        # it all starts with the interface indexes
        retval = self.get_snmp_branch(branch_name="ifIndex", parser=self._parse_mibs_if_table)
        if retval < 0:
            self.add_warning(f"Error getting 'ifIndex' ({ifIndex})")
            return retval
        # and the types
        retval = self.get_snmp_branch(branch_name="ifType", parser=self._parse_mibs_if_table)
        if retval < 0:
            self.add_warning(f"Error getting 'ifType' ({ifType})")
            return retval

        # the status of the interface, admin up/down, link up/down
        retval = self.get_snmp_branch(branch_name="ifAdminStatus", parser=self._parse_mibs_if_table)
        if retval < 0:
            self.add_warning(f"Error getting 'ifAdminStatus' ({ifAdminStatus})")
            return retval
        retval = self.get_snmp_branch(branch_name="ifOperStatus", parser=self._parse_mibs_if_table)
        if retval < 0:
            self.add_warning(f"Error getting 'ifOperStatus' ({ifOperStatus})")
            return retval

        # find the interface name, start with the newer IF-MIB
        retval = self.get_snmp_branch(branch_name="ifName", parser=self._parse_mibs_if_x_table)
        if retval < 0:
            self.add_warning(f"Error getting 'ifName' ({ifName})")
            return retval
        if retval == 0:  # newer IF-MIB entries no found, try the old
            retval = self.get_snmp_branch(branch_name="ifDescr", parser=self._parse_mibs_if_table)
            if retval < 0:
                self.add_warning(f"Error getting 'ifDescr' ({ifDescr})")
                return retval

        # this is the interface description
        retval = self.get_snmp_branch(branch_name="ifAlias", parser=self._parse_mibs_if_x_table)
        if retval < 0:
            self.add_warning(f"Error getting 'ifAlias' ({ifAlias})")
            return retval

        # speed is in new IF-MIB
        retval = self.get_snmp_branch(branch_name="ifHighSpeed", parser=self._parse_mibs_if_x_table)
        if retval < 0:
            self.add_warning(f"Error getting 'ifHighSpeed' ({ifHighSpeed})")
            return retval
        if retval == 0:  # new IF-MIB hcspeed entry not found, try old speed
            retval = self.get_snmp_branch(branch_name="ifSpeed", parser=self._parse_mibs_if_table)
            if retval < 0:
                self.add_warning(f"Error getting 'ifSpeed' ({ifSpeed})")
                return retval

        # try to read duplex status
        retval = self.get_snmp_branch(branch_name="dot3StatsDuplexStatus", parser=self._parse_mibs_ether_like)
        if retval < 0:
            self.add_warning(f"Error getting 'Interface-Duplex' ({dot3StatsDuplexStatus})")
            return retval

        # check the connector, if not, cannot be managed, another safety feature
        # retval = self.get_snmp_branch(branch_name='ifConnectorPresent', parser=self._parse_mibs_if_x_table)
        # if retval < 0:
        #    self.add_warning(f"Error getting 'Interface-Connector' ({ifConnectorPresent})")
        #    return retval

        # if not self.get_snmp_branch(branch_name='ifStackEntry', parser=self._parse_mibs_if_stack):
        #    return False
        return 1

    def _get_vlan_data(self) -> int:
        """
        Get all neccesary vlan info (names, id, ports on vlans, etc.) from the switch.
        Returns -1 on error, or a number to indicate vlans found.
        """
        dprint("#####\n_get_vlan_data()\n#####")
        # get the base 802.1q settings (reads vlan count dot1qNumVlans):
        retval = self.get_snmp_branch(branch_name="dot1qBase", parser=self._parse_mibs_dot1q_base)
        if self.vlan_count > 0:
            # first get vlan id and names
            self._get_vlans()
            # next, read the interface vlan data
            retval = self._get_port_vlan_membership()
            if retval < 0:
                return retval
            # if GVRP enabled, then read this data
            if self.gvrp_enabled:
                retval = self.get_snmp_branch(branch_name="dot1qPortGvrpStatus", parser=self._parse_mibs_mvrp)

        # check MVRP status:
        retval = self.get_snmp_branch(branch_name="ieee8021QBridgeMvrpEnabledStatus", parser=self._parse_mibs_mvrp)

        dprint("#####\nEND _get_vlan_data()\n#####")

        return self.vlan_count

    def _get_dot1d_port_to_ifindex_map(self) -> int:
        """Read the dot1D-Bridge mapping of (switch) ports to ifIndexes,
        needed for Q-Bridge and IEEE8021-QBridge vlan bitmap entried that use port-id to map back to ifIndex
        """
        retval = self.get_snmp_branch(
            branch_name="dot1dBasePortIfIndex", parser=self._parse_mibs_dot1d_port_to_ifindex_map
        )
        if retval < 0:
            self.add_warning(
                "Error getting 'Q-Bridge PortId-to-ifIndex Map' (dot1dBasePortIfIndex), we will assume (switch)port_id == ifIndex !"
            )
            # see also _get_if_index_from_port_id()
        return retval

    def _get_vlans(self) -> int:
        """
        Read the list of defined vlans on the switch
        Returns error value (if < 0), or count of vlans found (0 or greater)
        """
        # first map dot1D-Bridge ports to ifIndexes, needed for Q-Bridge port-id to ifIndex
        retval = self._get_dot1d_port_to_ifindex_map()
        # don't care about errors here... (probably not the right way to handle this ?)
        # see also _get_if_index_from_port_id()

        # read existing vlan id's from MIB-2 Q-Bridge "dot1qVlanStaticTable"
        retval = self.get_snmp_branch(
            branch_name="dot1qVlanStaticRowStatus", parser=self._parse_mibs_vlan_static_row_status
        )
        if retval < 0:
            self.add_warning("Error getting 'Q-Bridge-Vlan-Rows' (dot1qVlanStaticRowStatus)")
            return retval

        # if there are MIB-2 Q-Bridge vlans, read the name and type
        if retval > 0:
            retval = self.get_snmp_branch(branch_name="dot1qVlanStaticName", parser=self._parse_mibs_vlan_static_name)
            if retval < 0:
                # error occured (unlikely to happen)
                self.add_warning("Error getting 'Q-Bridge-Vlan-Names' (dot1qVlanStaticName)")
                # we have found VLANs, so we are going to ignore this!

            # read the vlan status, ie static, dynamic!
            retval = self.get_snmp_branch(branch_name="dot1qVlanStatus", parser=self._parse_mibs_vlan_status)
            if retval < 0:
                self.add_warning("Error getting 'Q-Bridge-Vlan-Status' (dot1qVlanStatus)")
                # we have found VLANs, so we are going to ignore this!

        # it is possible that the driver overrode _get_vlans() (eg. Aruba-AOSCX over SNMP))
        # and has found vlans from the IEEE 802.1Q Q-Bridge MIB (IEEE8021-Q-BRIDGE-MIB), instead of MIB-2 Q-Bridge MIB.
        self.vlan_count = len(self.vlans)
        if not self.vlan_count:
            # no vlans found!
            self.add_warning("No VLANs found at 'Q-Bridge-Vlan-Rows' (dot1qVlanStaticRowStatus)")

        return self.vlan_count

    def _get_port_vlan_membership(self) -> int:
        """
        Read the Q-Bridge MIB vlan and switchport data. Again, to optimize, we read what we need.
        Returns 1 on success, -1 on failure
        """

        # read the PVID, ie untagged vlan of interfaces.
        retval = self.get_snmp_branch(branch_name="dot1qPvid", parser=self._parse_mibs_vlan_dot1q_pvid)
        if retval < 0:
            self.add_warning("Error getting 'Q-Bridge-Interface-PVID' (dot1qPvid)")
            return retval

        # The next 2 are not read, as they should have the same data as dot1QPvid above!

        # read the statically configured untagged vlan to port mappings
        # retval = self.get_snmp_branch(dot1qVlanStaticUntaggedPorts, parser=self._parse_mibs_vlan_static_untagged_ports)
        # if retval < 0:
        #    self.add_warning(f"Error getting 'Q-Bridge-Vlan-Untagged-Interfaces' ({dot1qVlanStaticUntaggedPorts})")
        #    return retval

        # read the current vlan untagged port mappings
        # retval = self.get_snmp_branch(dot1qVlanCurrentUntaggedPorts, parser=self._parse_mibs_vlan_current_untagged_ports)
        # if retval < 0:
        #    self.add_warning(f"Error getting 'Q-Bridge-Vlan-Untagged-Interfaces' ({dot1qVlanCurrentUntaggedPorts})")
        #    return retval

        # read the current vlan egress port mappings, tagged and untagged
        retval = self.get_snmp_branch(
            branch_name="dot1qVlanCurrentEgressPorts", parser=self._parse_mibs_vlan_current_egress_ports
        )
        if retval < 0:
            self.add_warning("Error getting 'Q-Bridge-Vlan-Egress-Interfaces' (dot1qVlanCurrentEgressPorts)")
            return retval

        # read the 'statically defined' (ie in the device config) vlan egress port mappings, tagged and untagged
        # some devices do not add ports to "dot1qVlanCurrentEgressPorts" until the interface is in the "up" state
        # reading this will show the static vlan configs for these ports...
        # Note: this will be used when settign/changing (tagged) vlans on ports!
        retval = self.get_snmp_branch(
            branch_name='dot1qVlanStaticEgressPorts', parser=self._parse_mibs_vlan_static_egress_ports
        )
        if retval < 0:
            self.add_warning("Error getting 'Q-Bridge-Vlan-Static-Egress-Interfaces' ({dot1qVlanStaticEgressPorts})")
            return retval

        return 1

    def _get_port_untagged_vlan_membership(self) -> bool:
        """Read and parse Static and Current untagged ports. This should be similar to dot1qPvid
        Set interface.untagged_vlan if not already set (ie still = -1). We do NOT override the info from dot1qPvid,
        but warn if these two do NOT agree!
        """
        # read the statically configured untagged vlan to port mappings
        # this should mostly be the same as dot1qPvid
        retval = self.get_snmp_branch(dot1qVlanStaticUntaggedPorts, parser=self._parse_mibs_vlan_static_untagged_ports)
        if retval < 0:
            self.add_warning(f"Error getting 'Q-Bridge-Vlan-Untagged-Interfaces' ({dot1qVlanStaticUntaggedPorts})")
            return False

        # read the current, active vlan untagged port mappings
        retval = self.get_snmp_branch(
            dot1qVlanCurrentUntaggedPorts, parser=self._parse_mibs_vlan_current_untagged_ports
        )
        if retval < 0:
            self.add_warning(f"Error getting 'Q-Bridge-Vlan-Untagged-Interfaces' ({dot1qVlanCurrentUntaggedPorts})")
            return False

        return True

    def _get_my_ip_addresses(self) -> int:
        """
        Read various entries for interface IPv4 or IPv6 addressses:
        - in the ipAddrTable from IP-MIB, the
            ipAddrEntry table for the switch IP4 addresses (old, but still used on some devices)
            ipAddressIfIndex from ipAddressTable, new style, contains both IPv4 and IPv6 addresses.
        - ipv6AddrPfxLength from OLD deprecated IPV6-MIB, still available on some routers.

        NOTE: if we find an IPv4/6 address on an Ethernet interface,
              we assume this interface is in routing mode,
              as only routing mode Ethernet interfaces can have IP addresses!
              Same for Aggregate interfaces...

        Returns 1 on success, -1 on failure
        """
        #
        # these are OLD and deprecated mib entries:
        #
        # ipAddrTable in IP-MIB is only interface IPv4 entries:
        # read only ifIndex and Netmask branch, that gives us what we need for interface IPv4 address.
        retval = self.get_snmp_branch(branch_name="ipAdEntIfIndex", parser=self._parse_mibs_ip_addr_table_ifindex)
        if retval > 0:
            # we found IPv4 addresses, get netmask!
            retval = self.get_snmp_branch(branch_name="ipAdEntNetMask", parser=self._parse_mibs_ip_addr_table_netmask)
            if retval < 0:
                self.add_warning("Error getting 'IPv4-Address Netmask entries' (ipAdEntNetMask)")
        if retval < 0:
            self.add_warning("Error getting 'IPv4-Address ifIndex entries' (ipAdEntIfIndex)")

        #
        # go try old deprecated IPv6-MIB interface address entry:
        #
        retval = self.get_snmp_branch(branch_name="ipv6AddrPfxLength", parser=self._parse_mibs_ipv6_interface_address)
        if retval < 0:
            self.add_warning("Error getting 'IPv6-Interface-Address-Entries' (ipv6AddrPfxLength)")

        #
        # also try the newer entry ipAddressIfIndex from IP-MIB ipAddressTable:
        # this can handle IPv4 and IPv6 (see the parser function)
        #
        # 'ipAddressIfIndex' maps IP address to interface ifIndex, but WITHOUT the subnet mask/prefix-length.
        # we can get the address and prefixlen from the ipAddressPrefix entry, see below.
        retval = self.get_snmp_branch(branch_name="ipAddressIfIndex", parser=self._parse_mibs_ip_address_if_index)
        if retval < 0:
            self.add_warning("Error getting 'IP-Address-ifIndex' (ipAddressIfIndex)")

        # only read prefix length if we found ip address info:
        if retval > 0:
            # get 'ipAddressPrefix' from IP-MIB ipAddressTable.
            # this handles both IPv4 and IPv6 interface addresses. Last octed of returned OID is prefix lenght!
            retval = self.get_snmp_branch(branch_name="ipAddressPrefix", parser=self._parse_mibs_ip_address_prefix)
            if retval < 0:
                self.add_warning("Error getting 'IP-Address-Prefix' (ipAddressPrefix)")

        return 1

    def _get_lacp_data(self) -> bool:
        """
        Read the IEEE LACP mib, single mib counter gives us enough to identify
        the physical interfaces that are an LACP member.
        Returns True on success, False on failure
        """

        # Get the admin key or "index" for aggregate interfaces
        retval = self.get_snmp_branch(branch_name="dot3adAggActorAdminKey", parser=self._parse_mibs_lacp_admin_key)
        if retval < 0:
            self.add_warning("Error getting 'LACP-Aggregate-Admin-Key' (dot3adAggActorAdminKey)")
            return False

        # If there are aggregate interfaces, then get the admin key or "index" for physical member interfaces
        # this maps back to the logical or actor aggregates above in dot3adAggActorAdminKey
        if retval > 0:
            retval = self.get_snmp_branch(
                branch_name="dot3adAggPortActorAdminKey", parser=self._parse_mibs_lacp_member_port
            )
            if retval < 0:
                self.add_warning("Error getting 'LACP-Port-Admin-Key' (dot3adAggPortActorAdminKey)")
                return False

        #
        # # this is a shortcut to find aggregates and members all in one, but does not work for every device.
        # retval = self.get_snmp_branch(branch_name='dot3adAggPortAttachedAggID', parser=self._parse_mibs_lacp)
        # if retval < 0:
        #     self.add_warning("Error getting 'LACP-Port-AttachedAggID' (dot3adAggPortAttachedAggID)")
        #     return False
        #

        return True

    def _get_poe_data(self) -> int:
        """
        Read Power-over-Etnernet data, still needs works
        Returns 1 on success, -1 on failure
        """
        # first the PSE entries, ie the power supplies
        retval = self.get_snmp_branch(branch_name="pethMainPseEntry", parser=self._parse_mibs_poe_supply)
        if retval < 0:
            self.add_warning("Error getting 'PoE-PSE-Data' (pethMainPseEntry)")
            return retval
        if retval > 0:
            # found power supplies, look at port power data
            # this is under pethPsePortEntry, but we only need a few entries:
            retval = self.get_snmp_branch(branch_name="pethPsePortAdminEnable", parser=self._parse_mibs_poe_port)
            if retval < 0:
                self.add_warning("Error getting 'PoE-Port-Admin-Status' (pethPsePortAdminEnable)")
            if retval > 0:  # ports with PoE capabilities found!
                retval = self.get_snmp_branch(
                    branch_name="pethPsePortDetectionStatus", parser=self._parse_mibs_poe_port
                )
                if retval < 0:
                    self.add_warning("Error getting 'PoE-Port-Detect-Status' (pethPsePortDetectionStatus)")
                # Currently not used:
                # retval = self.get_snmp_branch(branch_name='pethPsePortPowerPriority', parser=self._parse_mibs_poe_port)
                # if retval < 0:
                #     self.add_warning("Error getting 'PoE-Port-Detect-Status' (pethPsePortPowerPriority)")
                # retval = self.get_snmp_branch(branch_name='pethPsePortType', parser=self._parse_mibs_poe_port)
                # if retval < 0:
                #     self.add_warning("Error getting 'PoE-Port-Description' (pethPsePortType)")
                #
        return 1

    def _get_interface_transceiver_types(self) -> int:
        """
        Get Interface MAU data from the switch. This reads the transceiver type of an physical port.
        Returns 1 on succes, -1 on failure
        """
        # read the MAU MIB to get the interface transceiver types
        # technically, we have to first read the mapping in ifMauIfIndex to get ifIndex
        # but all implementations we've seen use the ifIndex in the OID....so we can parse direct.
        retval = self.get_snmp_branch(branch_name="ifMauType", parser=self._parse_mibs_if_mau_type)
        if retval < 0:
            self.add_warning("Error getting 'Interfaces MAU (Transceiver) data'")
        return retval

    def _get_dot1x_data(self) -> int:
        """
        Read the IEEE 802.1X port authentication settings, if supported.
        Returns 1 on success (including nothing found), -1 on failure.
        """
        retval = self.get_snmp_branch(branch_name="dot1xAuthAuthControlledPortControl", parser=self._parse_mibs_ieee_dot1x)
        if retval < 0:
            self.add_warning("Error getting 'Interfaces MAU (Transceiver) data'")
        return retval

    ##############################################
    # functions called from get_my_client_data() #
    ##############################################

    def _get_known_ethernet_addresses(self) -> bool:
        """
        Read the Bridge-MIB for known ethernet address on the switch.
        Returns True on success (0 or more addresses found), False on error
        """

        # next, read the known ethernet addresses, and add to the Interfaces.
        # Do NOT cache and use a custom parser for speed

        # First, the newer dot1q bridge mib
        retval = self.get_snmp_branch(branch_name="dot1qTpFdbPort", parser=self._parse_mibs_q_bridge_eth)
        if retval < 0:
            # error!
            self.add_warning("Error getting 'Q-Bridge-EthernetAddresses' (dot1qTpFdbPort)")
            return False
        # If nothing found,check the older dot1d bridge mib
        if retval == 0:
            retval = self.get_snmp_branch(branch_name="dot1dTpFdbPort", parser=self._parse_mibs_dot1d_bridge_eth)
            if retval < 0:
                self.add_warning("Error getting 'Bridge-EthernetAddresses' (dot1dTpFdbPort)")
                return False
        return True

    def _get_lldp_data(self) -> bool:
        """
        Read parts of the LLDP mib for neighbors on interfaces
        Note that this needs to be called after _get_known_ethernet_addresses()
        as we need the Bridge-to-IfIndex mapping that is loaded there!
        Returns True on success, False on failure
        """
        # Probably don't need this part, already got most from MIB-2
        # retval = not self.get_snmp_branch(lldpLocPortTable, parser=self._parse_mibs_lldp):
        #    return False

        # this does not appear to be implemented in most gear:
        # retval = not self.get_snmp_branch(lldpRemLocalPortNum, parser=self._parse_mibs_lldp):
        #    return False

        # this should catch all the remote device info:
        # retval = not self.get_snmp_branch(lldpRemEntry, parser=self._parse_mibs_lldp):
        #    return False
        # return True

        # go read and parse LLDP data, we do NOT (False) want to cache this data!
        # we have a custom parser, so we do not have to run this through the long and slow default parser!
        # start with "lldpRemPortId", this gives us the local port a neighbor is heard on
        # so we can start with a NeighborDevice() object attached to the proper device Interface().lldp{}
        # the value of "lldpRemPortId" also gives us the name of the remote device interface we are
        # connected to (see _parse_mibs_lldp() for more)
        retval = self.get_snmp_branch(branch_name="lldpRemPortId", parser=self._parse_mibs_lldp)
        if retval < 0:
            self.add_warning("Error getting 'LLDP-Remote-Ports' (lldpRemPortId)")
            return False
        if retval > 0:  # there are neighbors entries! Go get the details.
            retval = self.get_snmp_branch(branch_name="lldpRemPortIdSubType", parser=self._parse_mibs_lldp)
            if retval < 0:
                self.add_warning("Error getting 'LLDP-Remote-Port-ID-Subtype' (lldpRemPortIdSubType)")
                return False
            retval = self.get_snmp_branch(branch_name="lldpRemPortDesc", parser=self._parse_mibs_lldp)
            if retval < 0:
                self.add_warning("Error getting 'LLDP-Remote-Port-Description' (lldpRemPortDesc)")
                return False
            retval = self.get_snmp_branch(branch_name="lldpRemSysName", parser=self._parse_mibs_lldp)
            if retval < 0:
                self.add_warning("Error getting 'LLDP-Remote-System-Name' (lldpRemSysName)")
                return False
            retval = self.get_snmp_branch(branch_name="lldpRemSysDesc", parser=self._parse_mibs_lldp)
            if retval < 0:
                self.add_warning("Error getting 'LLDP-Remote-System-Decription' (lldpRemSysDesc)")
                return False
            # get the enabled remote device capabilities
            retval = self.get_snmp_branch(branch_name="lldpRemSysCapEnabled", parser=self._parse_mibs_lldp)
            if retval < 0:
                self.add_warning("Error getting 'LLDP-Remote-System-Capabilities' (lldpRemSysCapEnabled)")
                return False
            # and info about the remote chassis:
            retval = self.get_snmp_branch(branch_name="lldpRemChassisIdSubtype", parser=self._parse_mibs_lldp)
            if retval < 0:
                self.add_warning("Error getting 'LLDP-Remote-Chassis-Type' (lldpRemChassisIdSubtype)")
                return False
            retval = self.get_snmp_branch(branch_name="lldpRemChassisId", parser=self._parse_mibs_lldp)
            if retval < 0:
                self.add_warning("Error getting 'LLDP-Remote-Chassis-Id' (lldpRemChassisId)")
                return False
            # remote management info:
            retval = self.get_snmp_branch(branch_name="lldpRemManAddrEntry", parser=self._parse_mibs_lldp_management)
            if retval < 0:
                self.add_warning("Error getting 'LLDP-Remote-Management-Info' (lldpRemManAddrEntry)")
                return False
        return True

    def _get_arp_data(self) -> bool:
        """
        Read the arp tables from both old style ipNetToMedia,
        and eventually, new style ipNetToPhysical
        Returns True on success, False on failure
        """
        retval = self.get_snmp_branch(branch_name="ipNetToMediaPhysAddress", parser=self._parse_mibs_net_to_media)
        if retval < 0:
            self.add_warning("Error getting 'ARP-Table' (ipNetToMediaPhysAddress)")
            return False
        # check the newer ipNetToPhysical tables as well:
        retval = self.get_snmp_branch(branch_name="ipNetToPhysicalPhysAddress", parser=self._parse_mibs_net_to_physical)
        if retval < 0:
            self.add_warning("Error getting 'new ARP-Table' (ipNetToPhysicalPhysAddress)")
            return False
        return True

    ###################################################
    # functions called from get_my_hardware_details() #
    ###################################################

    def _get_hardware_data(self) -> int:
        """
        read the various Entity OIDs for the basic data we want
        This reads information about the modules, software revisions, etc.
        Return a negative value if error occured, or 1 if success
        """
        # do NOT just get the whole entity-Physical branch:
        # get physical device class info first, since we filter on some types of classes! this!
        retval = self.get_snmp_branch(branch_name="entPhysicalClass", parser=self._parse_mibs_entity_physical)
        if retval < 0:
            self.add_warning("Error getting 'Entity-Class' ('entPhysicalClass')")
            return retval

        retval = self.get_snmp_branch(branch_name="entPhysicalDescr", parser=self._parse_mibs_entity_physical)
        if retval < 0:
            self.add_warning("Error getting 'Entity-Description' ('entPhysicalDescr')")
            return retval

        retval = self.get_snmp_branch(branch_name="entPhysicalSerialNum", parser=self._parse_mibs_entity_physical)
        if retval < 0:
            self.add_warning("Error getting 'Entity-Serial' (entPhysicalSerialNum)")
            return retval

        retval = self.get_snmp_branch(branch_name="entPhysicalSoftwareRev", parser=self._parse_mibs_entity_physical)
        if retval < 0:
            self.add_warning("Error getting 'Entity-Software' (entPhysicalSoftwareRev)")
            return retval

        retval = self.get_snmp_branch(branch_name="entPhysicalModelName", parser=self._parse_mibs_entity_physical)
        if retval < 0:
            self.add_warning("Error getting 'Entity-Model' (entPhysicalModelName)")
            return retval

        return 1

    # def _get_syslog_msgs(self):
    #     """
    #     Read the SYSLOG-MSG-MIB: note this is meant for notifications, but we can read log size!
    #     Returns True on success, False on failure
    #     """
    #     retval = self.get_snmp_branch(branch_name='syslogMsgTableMaxSize', parser=self._parse_mibs_syslog_msg)
    #     if retval < 0:
    #         self.add_warning("Error getting Log Size Info (syslogMsgTableMaxSize)")

    #####################################
    #                                   #
    # internal class-specific functions #
    #                                   #
    #####################################

    def _parse_mibs_system(self, oid: str, value: str) -> bool:
        """
        parse the basic 6 system mib entries.
        ie.sys-descr, object-id, uptime, contact, name & location
        """
        dprint("_parse_mibs_system()")

        if oid == sysName:
            self.hostname = value
            self.add_more_info("System", "Hostname", value)
            self.set_driver_info(name="hostname", value=value)
            return True
        if oid == sysUpTime:
            self.sys_uptime = int(value)
            self.sys_uptime_timestamp = time.time()
            self.add_more_info("System", "Uptime", str(datetime.timedelta(seconds=self.sys_uptime / 100)))
            return True
        if oid == sysObjectID:
            self.object_id = value
            self.add_more_info("System", "Object ID", value)
            self.set_driver_info(name="snmp_oid", value=value)
            return True
        if oid == sysDescr:
            self.add_more_info("System", "Model", value)
            self.set_driver_info(name="model", value=value)  # can be overwritten by "chassis" info from entities MIB
            return True
        if oid == sysContact:
            self.add_more_info("System", "Contact", value)
            return True
        if oid == sysLocation:
            self.add_more_info("System", "Location", value)
            return True
        return False

    #
    # 802.1Q / VLAN related MIB parsers
    #

    def _parse_mibs_dot1q_base(self, oid: str, val: str) -> bool:
        """Parse entries in the 'dot1qBase' part of the Q-Bridge mib.
        This contains various 'counters' about numbers of vlans, etc.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"Base _parse_mibs_dot1q_base() {oid!s}")

        # these are part of "dot1qBase":
        sub_oid = oid_in_branch(dot1qNumVlans, oid)
        if sub_oid:
            self.vlan_count = int(val)
            return True

        sub_oid = oid_in_branch(dot1qGvrpStatus, oid)
        if sub_oid:
            if int(val) == GVRP_ENABLED:
                self.gvrp_enabled = True
            return True
        # we did not parse the OID.
        return False

    def _parse_mibs_if_table(self, oid: str, val: str) -> bool:
        """Function to parse the original(old) MIB-II ifTable entries
        This contains the interface index, and a number of other attributes
        The newer IF-MIB (see below) also contains interface attributes.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"Base _parse_mibs_if_table() {oid!s}")

        oid_end = oid_in_branch(ifIndex, oid)
        if oid_end:
            # ifIndex branch is special, the snmp return "val" is the index, not the oid ending!
            # create new interface object and store, with index as string key!
            return self.add_interface(Interface(val))

        # this is the old ifDescr, superceded by the IF-MIB name
        if_index = oid_in_branch(ifDescr, oid)
        if if_index:
            # set new 'name'. Latter will later be overwritten with ifName bulkwalk
            return self.set_interface_attribute_by_key(if_index, "name", str(val))

        if_index = oid_in_branch(ifType, oid)
        if if_index:
            if_type = int(val)
            if self.set_interface_attribute_by_key(if_index, "type", if_type) and if_type != IF_TYPE_ETHERNET:
                # non-Ethernet interfaces are NOT manageable, no matter who
                self.set_interface_attribute_by_key(if_index, "manageable", False)
                self.set_interface_attribute_by_key(
                    if_index, "unmanage_reason", "Access denied: not an Ethernet interface!"
                )
            return True

        if_index = oid_in_branch(ifMtu, oid)
        if if_index:
            return self.set_interface_attribute_by_key(if_index, "mtu", int(val))

        # the old speed, but really we want HCSpeed from IF-MIB, see below
        if_index = oid_in_branch(ifSpeed, oid)
        if if_index:
            # save this in 1Mbps, as per IF-MIB hcspeed
            return self.set_interface_attribute_by_key(if_index, "speed", int(val) / 1000000)

        # do we care about this one?
        if_index = oid_in_branch(ifPhysAddress, oid)
        if if_index:
            return self.set_interface_attribute_by_key(if_index, "phys_addr", val)

        if_index = oid_in_branch(ifAdminStatus, oid)
        if if_index:
            # status = True if int(val) == IF_ADMIN_STATUS_UP else False
            status = int(val) == IF_ADMIN_STATUS_UP
            return self.set_interface_attribute_by_key(if_index, "admin_status", status)

        if_index = oid_in_branch(ifOperStatus, oid)
        if if_index:
            # status = True if int(val) == IF_OPER_STATUS_UP else False
            status = int(val) == IF_OPER_STATUS_UP
            return self.set_interface_attribute_by_key(if_index, "oper_status", status)

        #
        # if_index = int(oid_in_branch(ifLastChange, oid))
        # if if_index:
        #     return self.set_interface_attribute_by_key(if_index, "last_change", int(val))
        #

        # we did not parse the OID.
        return False

    def _parse_mibs_if_x_table(self, oid: str, val: str) -> bool:
        """Function to parse the more modern IF-MIB "ifXTable" entries
        that contains additional interface information.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"Base _parse_mibs_if_x_table() {oid!s}")

        if_index = oid_in_branch(ifName, oid)
        if if_index:
            return self.set_interface_attribute_by_key(if_index, "name", str(val))

        if_index = oid_in_branch(ifAlias, oid)
        if if_index:
            return self.set_interface_attribute_by_key(if_index, "description", str(val))

        # ifMIB high speed counter:
        if_index = oid_in_branch(ifHighSpeed, oid)
        if if_index:
            return self.set_interface_attribute_by_key(if_index, "speed", int(val))

        # we did not parse the OID.
        return False

    def _parse_mibs_dot1d_port_to_ifindex_map(self, oid: str, val: str) -> bool:
        """Function to parse the mapping of a (switch) port id to an interface ifIndex value.
        This is used when reading bitmaps that represent vlan port-membership information.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"SnmpConnector()._parse_mibs_dot1d_port_to_ifindex_map(oid={oid!s}, val={val}")

        # Map the Q-BRIDGE port id to the MIB-II if_indexes.
        # PortID=0 indicates known ethernet, but unknown port, i.e. ignore
        port_id = int(oid_in_branch(dot1dBasePortIfIndex, oid))
        if port_id:
            # map port ID (as int, snmp-specific) to interface ID, the key to the interfaces{} dict,
            # where the key is a str(), since other non-snmp drivers also use it!
            if_index = str(val)
            dprint(f"  Found dot1dBasePortIfIndex mapping port {port_id} = ifIndex {if_index}")
            if if_index in self.interfaces:
                dprint(f"  Mapping to if_index = {if_index}")
                self.qbridge_port_to_if_index[port_id] = if_index
                # and map Interface() object back to port ID as well:
                self.set_interface_attribute_by_key(if_index, "port_id", port_id)
            # we parsed it, return true:
            return True

        # we did not parse the OID.
        return False

    def _parse_mibs_vlan_static_row_status(self, oid: str, val: str) -> bool:
        """Function to parse the Q-Bridge VLAN mib static vlan entries.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"SnmpConnector()._parse_mibs_vlan_static_row_status(oid={oid!s}, val={val}")

        # List of all available vlans on this switch as by the command "show vlans"
        vlan_id = int(oid_in_branch(dot1qVlanStaticRowStatus, oid))
        if vlan_id:
            dprint(f"  Found dot1qVlanStaticRowStatus for vlan {vlan_id}")
            # for now, just add to the dictionary,
            # we will fill in the initial name below at "VLAN_NAME"
            if vlan_id in self.vlans:
                # currently we don't parse the status, so nothing to do here
                return True
            # else add entry, should never happen!
            self.add_vlan_by_id(vlan_id=vlan_id)
            # assume vlan_id = vlan_index = fdb_index, unless we learn otherwize
            self.vlan_id_by_index[vlan_id] = vlan_id
            self.dot1tp_fdb_to_vlan_index[vlan_id] = vlan_id
            return True

        # we did not parse the OID.
        return False

    def _parse_mibs_vlan_static_name(self, oid: str, val: str) -> bool:
        """Function to parse the Q-Bridge mib static vlan names.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"SnmpConnector()._parse_mibs_vlan_static_name(oid={oid!s}, val={val}")

        # The VLAN name
        vlan_id = int(oid_in_branch(dot1qVlanStaticName, oid))
        if vlan_id:
            dprint(f"  Found dot1qVlanStaticName for vlan {vlan_id}")
            # not yet sure how to handle this
            if vlan_id in self.vlans:
                self.vlans[vlan_id].name = val
            else:
                # vlan not found yet, create it
                self.add_vlan_by_id(vlan_id=vlan_id, vlan_name=val)
                # self.vlans[vlan_id].name = val
            return True

        # we did not parse the OID.
        return False

    def _parse_mibs_vlan_status(self, oid: str, val: str) -> bool:
        """Function to parse the Q-Bridge vlan status information.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"SnmpConnector()._parse_mibs_vlan_status(oid={oid!s}, val={val}")

        # see if this is static or dynamic vlan
        sub_oid = oid_in_branch(dot1qVlanStatus, oid)
        if sub_oid:
            dprint(f"  Found dot1qVlanStatus for sub_oid {sub_oid}")
            _not_used, v = sub_oid.split(".")
            vlan_id = int(v)
            status = int(val)
            if vlan_id in self.vlans:
                self.vlans[vlan_id].status = status
            else:
                # only should happen for non-permanent vlans, we should know static vlans by now!
                self.add_vlan_by_id(vlan_id=vlan_id)
                self.vlans[vlan_id].status = status
            return True

        # we did not parse the OID.
        return False

    def _parse_mibs_vlan_dot1q_pvid(self, oid: str, val: str) -> bool:
        """Function to parse the VLAN dot1qPvid entry.
        This returns the (switch)port-id as the sub-oid, and the val returned from snmp
        is the "untagged" vlan-id for that port.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"SnmpConnector()._parse_mibs_vlan_dot1q_pvid(oid={oid!s}, val={val}")

        # The VLAN ID assigned to ***untagged*** frames - dot1qPvid, indexed by dot1dBasePort
        # ie. lookup ifIndex with _get_if_index_from_port_id(port_id)
        # IMPORTANT: IF THE INTERFACE IS TAGGED, this value is 1, and typically incorrect!!!
        port_id = int(oid_in_branch(dot1qPvid, oid))
        if port_id:
            dprint(f"  Found dot1qPvid for port_id {port_id}")
            if_index = self._get_if_index_from_port_id(port_id)
            # not yet sure how to handle this. val is 'untagged vlan'
            untagged_vlan = int(val)
            self.set_interface_attribute_by_key(if_index, "untagged_vlan", untagged_vlan)
            if untagged_vlan not in self.vlans:
                # vlan not defined on switch!
                self.set_interface_attribute_by_key(if_index, "disabled", True)
                self.set_interface_attribute_by_key(
                    if_index, "unmanage_reason", f"Untagged vlan {untagged_vlan} is NOT defined on switch"
                )
                warning = f"Undefined untagged vlan {untagged_vlan} on {self.interfaces[if_index].name}"
                dprint(f"WARNING: {warning}")
                self.add_warning(warning)
                # log this as well
                log = Log(
                    user=self.request.user,
                    group=self.group,
                    switch=self.switch,
                    ip_address=get_remote_ip(self.request),
                    if_index=if_index,
                    type=LOG_TYPE_ERROR,
                    action=LOG_UNDEFINED_VLAN,
                    description=f"ERROR: {warning}",
                )
                if self.request:
                    log.user = self.request.user
                log.save()
                # not sure what to do here
            return True

        # we did not parse the OID.
        return False

    ###############################################################################################################
    #                                                                                                             #
    # The following functions all parse BITMAP values that map what (physical switch) ports are active on a vlan. #
    # We have both standard SNMP Q-BRIDGE mib, and IEEE IEEE8021-Q-BRIDGE mib parsers.                            #
    #                                                                                                             #
    # There is a lot of room for improvement of duplicate code here...                                            #
    #                                                                                                             #
    ###############################################################################################################

    def _parse_mibs_vlan_current_untagged_ports(self, oid: str, val: str) -> bool:
        """Function to parse VLAN current active untagged vlans on ports.

        The "val" returned from snmp is a bitmap for a specific vlan (in the sub-oid)
        that has a 1 for each (switch)port-id that is currently actively participating as untagged on this vlan.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"SnmpConnector()._parse_mibs_vlan_current_untagged(oid={oid!s}, val={val}")

        # this is the bitmap of current untagged ports in vlans (see also above dot1qVlanStaticEgressPorts)
        sub_oid = oid_in_branch(dot1qVlanCurrentUntaggedPorts, oid)
        if sub_oid:
            dprint(f"  Found dot1qVlanCurrentUntaggedPorts for sub_oid {sub_oid}")
            # the timestamp is related to when the switchport membership on this vlan was last changed.
            _timestamp, v = sub_oid.split('.')
            self._add_ports_to_vlan_from_bitmap(
                vlan_id=int(v), bitmap=val, handler=self._add_untagged_vlan_to_interface_by_port_id
            )
            return True

        # we did not parse the OID.
        return False

    def _parse_mibs_vlan_static_untagged_ports(self, oid: str, val: str) -> bool:
        """Function to parse VLAN statically defined untagged vlans on ports.

        The "val" returned from snmp is a bitmap for a specific vlan (in the sub-oid)
        that has a 1 for each (switch)port-id that is statically configured as untagged on this vlan.

        This is likely not adding any extra information, as most devices should have proper info
        for all ports in dot1qVlanCurrentUntaggedPorts, the currently active untagged vlan port membership.
        However, we have seen a few vendors that do not set bits in dot1qVlanCurrentUntaggedPorts
        if the interface is not "UP". Reading dot1qVlanStaticUntaggedPorts will catch those configurations!

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"SnmpConnector()._parse_mibs_vlan_static_untagged(oid={oid!s}, val={val}")

        # this is the bitmap of static untagged ports in vlans (see also above dot1qVlanCurrentEgressPorts)
        vlan_id = int(oid_in_branch(dot1qVlanStaticUntaggedPorts, oid))
        if vlan_id:
            dprint(f"  Found dot1qVlanStaticUntaggedPorts for vlan {vlan_id}")
            # now look at all the bits in this multi-byte value to find ports on this vlan:
            self._add_ports_to_vlan_from_bitmap(
                vlan_id=vlan_id, bitmap=val, handler=self._add_untagged_vlan_to_interface_by_port_id
            )
            return True

        # we did not parse the OID.
        return False

    def _parse_mibs_vlan_current_egress_ports(self, oid: str, val: str) -> bool:
        """Function to parse current ports active on a VLAN.

        The "val" returned from snmp is a bitmap for a specific vlan (in the sub-oid)
        that has a 1 for each (switch)port-id that is actively participating in switching on this vlan,
        either as tagged or untagged....

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"SnmpConnector()._parse_mibs_vlan_current_egress(oid={oid!s}, val={val}")

        # List of all egress ports of a VLAN (tagged + untagged) as a bitmap hexstring
        sub_oid = oid_in_branch(dot1qVlanCurrentEgressPorts, oid)
        if sub_oid:
            dprint(f"  Found dot1qVlanCurrentEgressPorts for sub_oid {sub_oid}")

            # sub oid part is dot1qVlanCurrentEgressPorts.timestamp.vlan_id = bitmap
            # timestamp is some value related to when the egress ports on a vlan last changed,
            # and can be different for each vlan!
            # this also causes vlans to be listed "out of order" in the returns when running this mib value...
            # so vlans can be added to ports in non-incremental order!
            _timestamp, v = sub_oid.split(".")
            vlan_id = int(v)

            # parse the bitmap to find ports set (enabled) on vlan
            self._add_ports_to_vlan_from_bitmap(
                vlan_id=vlan_id, bitmap=val, handler=self._add_vlan_to_interface_by_port_id
            )

            # store the egress port list, as some switches need this when setting untagged vlans
            # self.vlans[vlan_id].current_egress_portlist.from_unicode(val) # old, EzSnmp v1
            self.vlans[vlan_id].current_egress_portlist.from_hexadecimal(val)  # new EzSnmp v2

            return True  # parsed

        # we did not parse the OID.
        return False

    def _parse_mibs_vlan_static_egress_ports(self, oid: str, val: str) -> bool:
        """parse the list of all static egress ports of a VLAN (tagged + untagged) as a hexstring

        The "val" returned from snmp is a bitmap for a specific vlan (in the sub-oid)
        that has a 1 for each (switch)port-id that is statically defined to participate in switching on this vlan,
        either as tagged or untagged....

        This is likely not adding any extra information, as most devices should have proper info
        for all ports in dot1qVlanCurrentEgressPorts, the currently active vlan port membership.
        However, we have seen a few vendors that do not set bits in dot1qVlanCurrentEgressPorts
        if the interface is not "UP". Reading dot1qVlanStaticEgressPorts will catch those configurations!

        """
        dprint("SnmpConnector()._parse_mibs_vlan_static_egress_ports()")

        # dot1qVlanStaticEgressPorts - READ-WRITE variable
        vlan_id = int(oid_in_branch(dot1qVlanStaticEgressPorts, oid))
        if vlan_id:
            dprint(f"  Found vlan {vlan_id}")
            # parse the bitmap to find ports set (enabled) on vlan
            self._add_ports_to_vlan_from_bitmap(
                vlan_id=vlan_id, bitmap=val, handler=self._add_vlan_to_interface_by_port_id
            )
            return True

        return False  # not parsed

    #
    # here are the IEEE bridge mib BITMAP parsing functions
    #

    def _parse_mibs_ieee_qbridge_vlan_static_egress_ports(self, oid: str, val: str) -> bool:
        """
        Parse IEEE 802.1Q bridge vlan data for statically configured egress ports.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"SnmpConnector()._parse_mibs_ieee_qbridge_vlan_static_egress_ports() {oid} = {val}")

        sub_oid = oid_in_branch(ieee8021QBridgeVlanStaticEgressPorts, oid)
        if sub_oid:
            # vlans with port members
            dprint(f"Found ieee8021QBridgeVlanStaticEgressPorts, sub_oid = '{sub_oid}'")
            # sub oid part is ieee8021QBridgeVlanStaticEgressPorts.instance.timestamp.vlan_id = bitmap
            # timestamp appears to be related to last member change of this vlan. We don't use it!
            _timestamp, v = sub_oid.split(".")
            vlan_id = int(v)

            # and go figure out what ports are part of this vlan:
            self._add_ports_to_vlan_from_bitmap(
                vlan_id=vlan_id, bitmap=val, handler=self._add_vlan_to_interface_by_port_id
            )

            return True

        return False

    def _parse_mibs_ieee_qbridge_vlan_current_egress_ports(self, oid: str, val: str) -> bool:
        """
        Parse IEEE 802.1Q bridge vlan data for current egress ports.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"SnmpConnector()._parse_mibs_ieee_qbridge_vlan_current_egress_ports() {oid} = {val}")

        sub_oid = oid_in_branch(ieee8021QBridgeVlanCurrentEgressPorts, oid)
        if sub_oid:
            # vlans with port members
            dprint(f"Found ieee8021QBridgeVlanCurrentEgressPorts, sub_oid = '{sub_oid}'")
            # sub oid part is ieee8021QBridgeVlanCurrentEgressPorts.instance.timestamp.vlan_id = bitmap
            # there are 2 vars that we ignore. We don't use it!
            _instance, _timestamp, v = sub_oid.split(".")
            vlan_id = int(v)

            # store the egress port list, as some switches need this when setting untagged vlans
            # self.vlans[vlan_id].current_egress_portlist.from_unicode(val)       # EzSnmp v1
            self.vlans[vlan_id].current_egress_portlist.from_hexadecimal(val)  # EzSnmp v2

            # and go figure out what ports are part of this vlan:
            self._add_ports_to_vlan_from_bitmap(
                vlan_id=vlan_id, bitmap=val, handler=self._add_vlan_to_interface_by_port_id
            )

            return True

        return False

    def _parse_mibs_ieee_qbridge_vlan_static_untagged_ports(self, oid: str, val: str) -> bool:
        """
        Parse IEEE 802.1Q bridge vlan data for statically configured untagged ports.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"SnmpConnector()._parse_mibs_ieee_qbridge_vlan_static_untagged() {oid} = {val}")

        sub_oid = oid_in_branch(ieee8021QBridgeVlanStaticUntaggedPorts, oid)
        if sub_oid:
            dprint("Found ieee8021QBridgeVlanStaticUntaggedPorts ")
            # sub oid part is ieee8021QBridgeVlanStaticUntaggedPorts.<some_value>.<vlan_id> = bitmap
            _ignore, v = sub_oid.split('.')

            # figure out untagged ports based on the bitmap
            self._add_ports_to_vlan_from_bitmap(
                vlan_id=int(v), bitmap=val, handler=self._add_untagged_vlan_to_interface_by_port_id
            )
            return True

        return False

    def _parse_mibs_ieee_qbridge_vlan_current_untagged_ports(self, oid: str, val: str) -> bool:
        """
        Parse IEEE 802.1Q bridge vlan data for current untagged ports.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_ieee_qbridge_vlan_current_untagged() {oid} = {val}")

        sub_oid = oid_in_branch(ieee8021QBridgeVlanCurrentUntaggedPorts, oid)
        if sub_oid:
            dprint("Found ieee8021QBridgeVlanCurrentUntaggedPorts ")
            dprint("parsing ignored for now (not functional!)")
            # sub oid part is ieee8021QBridgeVlanCurrentUntaggedPorts.something.instance.vlan_id = bitmap
            _unknown, _instance, v = sub_oid.split('.')

            # figure out untagged ports based on the bitmap
            self._add_ports_to_vlan_from_bitmap(
                vlan_id=int(v), bitmap=val, handler=self._add_untagged_vlan_to_interface_by_port_id
            )
            return True

        return False

    def _add_ports_to_vlan_from_bitmap(self, vlan_id: int, bitmap: str, handler):
        """Parse a vlan bitmap (OCTETSTRING) returned from an snmp read,
        and look at all the bits in this multi-byte bitmap value to find ports on this vlan.
        Then call the handler to store appropriate Interface() config.

        Unlike EzSnmp v1, which returned the actual byte values, EzSnmp v2 returns this bit as a string with
        hexadecimal numbers representing the bytes in the bitmap. E.g. "00 40 00 C0 00 E2 00 ..."

        Args:
            vlan_id (int): the Vlan ID that the bitmap represents.
            bitmap (str): the bytes that represent the bitmap. Note this is a str() as returned from the ezsnmp return value!
            handler: pointer or name to the function to handle the vlan to port-id mapping. This allows this function
                    to parse bitmaps for untagged vlan, and tagged vlans alike.

        Returns:
            n/a
        """
        dprint("SnmpConnector()._add_ports_to_vlan_from_bitmap()")

        # check if vlan is globally defined on switch:
        if vlan_id not in self.vlans:
            # not likely, we should know vlan by now, but just in case!
            self.add_vlan_by_id(vlan_id=vlan_id)

        # and go figure out what ports are part of this vlan.
        # we loop through all bytes, and then the bits in that byte
        # to find bits that are set (1). This indicates that port-id is part of the vlan given!

        # THIS NEEDS WORK FOR EzSnmp v2 - now return a string of Hex values representing bytes...
        # dprint("PARSING BITMAP, THIS NEEDS WORK!!!!")

        offset = 0
        for hexadecimal in bitmap.split():
            # dprint(f"Found: {hexadecimal}")
            byte = ord(bytes.fromhex(hexadecimal))
            # which bits are set? A hack but it works!
            # note that the bits are actually in system order,
            # ie. bit 1 is first bit in stream, i.e. HIGH order bit!
            if byte & 128:
                port_id = (offset * 8) + 1
                handler(port_id=port_id, vlan_id=vlan_id)
            if byte & 64:
                port_id = (offset * 8) + 2
                handler(port_id=port_id, vlan_id=vlan_id)
            if byte & 32:
                port_id = (offset * 8) + 3
                handler(port_id=port_id, vlan_id=vlan_id)
            if byte & 16:
                port_id = (offset * 8) + 4
                handler(port_id=port_id, vlan_id=vlan_id)
            if byte & 8:
                port_id = (offset * 8) + 5
                handler(port_id=port_id, vlan_id=vlan_id)
            if byte & 4:
                port_id = (offset * 8) + 6
                handler(port_id=port_id, vlan_id=vlan_id)
            if byte & 2:
                port_id = (offset * 8) + 7
                handler(port_id=port_id, vlan_id=vlan_id)
            if byte & 1:
                port_id = (offset * 8) + 8
                handler(port_id=port_id, vlan_id=vlan_id)
            offset += 1  # noqa: SIM113 Use `enumerate()` for index variable `offset` in `for` loop

    #####################################
    #                                   #
    # end of "bitmap" parsing functions #
    #                                   #
    #####################################

    def _parse_mibs_mvrp(self, oid: str, val: str) -> bool:
        """Parse all the GRVP / MVRP related mib entries

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"Base _parse_mibs_mvrp() {oid!s}")

        # the per-switchport GVRP setting:
        port_id = int(oid_in_branch(dot1qPortGvrpStatus, oid))
        if port_id:
            if_index = self._get_if_index_from_port_id(port_id)
            if int(val) == GVRP_ENABLED:
                self.set_interface_attribute_by_key(if_index, "gvrp_enabled", True)
            return True

        # is MVRP globally enabled on device ?
        sub_oid = oid_in_branch(ieee8021QBridgeMvrpEnabledStatus, oid)
        if sub_oid:
            if int(val) == GVRP_ENABLED:
                self.gvrp_enabled = True
            return True

        # we did not parse the OID.
        return False

    def _parse_mibs_ether_like(self, oid: str, val: str) -> bool:
        """Parse a few entries in the ETHER-LIKE MIB.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"Base _parse_mibs_ether_like() {oid!s} = {val}")

        # dot3 interface duplex status information:
        if_index = oid_in_branch(dot3StatsDuplexStatus, oid)
        if if_index:
            # is the snmp return value a valid integer:
            try:
                duplex = int(val)
                # set the duplex parameter on the interface
                return self.set_interface_attribute_by_key(if_index, "duplex", duplex)

            except ValueError:
                # not valid! We parsed this, so return True:
                return True

        # we did not parse the OID.
        return False

    def _parse_and_set_mau_type(self, if_index: str, mau_value: str) -> bool:
        """Parse the MAU MIB value, and if of interest assigned to interface.transceiver
        Params:
            if_index (str): the key to the Interface() object, typically ifIndex
            mau_value (str): the string indicating the MAU type, defined in the MIB.

        Returns:
            (bool): True is assigned, False if not.
        """
        dprint(f"Base _parse_and_set_mau_type() ifIndex {if_index} = {mau_value}")

        # see if this is a type we want to look at:
        if mau_value.startswith(MAU_TYPE_BASE):
            optic_type = mau_value[len(MAU_TYPE_BASE) :]
            # dprint(f"Found MAU type {type}")
            if int(optic_type) in mau_types:
                dprint("  Adding MAU info to interface")
                iface = self.get_interface_by_key(key=if_index)
                if iface:
                    # dprint(f"Found interface {iface.name}")
                    trx = Transceiver()
                    trx.type = mau_types[int(optic_type)]
                    iface.transceiver = trx
                    return True
        return False

    def _parse_mibs_if_mau_type(self, oid: str, val: str) -> bool:
        """Parse a few entries in the MAU MIB.
        See https://github.com/librenms/librenms/blob/master/mibs/MAU-MIB
        This defines transceiver types.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"Base _parse_mibs_if_mau_type() {oid!s} = {val}")

        # get MAU "transceiver" type information:
        # technically, we have to first read the mapping in ifMauIfIndex to get ifIndex
        # but all implementations we've seen use the ifIndex in the OID,
        # so we can parse ifIndex direct from sub_oid !
        sub_oid = oid_in_branch(ifMauType, oid)
        if sub_oid:
            # the sub_oid is "<if_index>.<sub-port>"
            if_index = sub_oid.split(".")[0]
            # dprint("Found interface index {if_index}")
            self._parse_and_set_mau_type(if_index=if_index, mau_value=val)

            # # see if this is a type we want to mark down:
            # if val.startswith(MAU_TYPE_BASE):
            #     type = val[len(MAU_TYPE_BASE) :]
            #     # dprint(f"Found MAU type {type}")
            #     if int(type) in mau_types:
            #         iface = self.get_interface_by_key(key=if_index)
            #         if iface:
            #             # dprint(f"Found interface {iface.name}")
            #             trx = Transceiver()
            #             trx.type = mau_types[int(type)]
            #             iface.transceiver = trx

            # we parsed it
            return True

        # we did not parse the OID.
        return False

    # def _parse_mibs_if_stack(self, oid: str, val: str) -> bool:
    #     """Parse a few entries in the IF-MIB ifStack entries."""
    #     # TO ADD:
    #     # ifStackHigherLayer = '.1.3.6.1.2.1.31.1.2.1.1'
    #     # ifStackLowerLayer =  '.1.3.6.1.2.1.31.1.2.1.2'
    #     # ifStackStatus =      '.1.3.6.1.2.1.31.1.2.1.3'

    #     # we did not parse the OID.
    #     return False

    def _parse_mibs_ieee_qbridge_vlan_static_name(self, oid: str, val: str) -> bool:
        """
        Parse IEEE 802.1Q bridge Mibs vlan static names

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_ieee_qbridge_vlan_static_name() {oid} = {val}")

        retval = oid_in_branch(ieee8021QBridgeVlanStaticName, oid)
        if retval:
            vlan_id = int(retval)
            # dprint(f"Aruba VLAN {vlan_id} name '{val}'")
            v = Vlan(id=vlan_id, name=val)
            self.add_vlan(v)
            return True

        return False

    def _parse_mibs_ieee_qbridge_pvid(self, oid: str, val: str) -> bool:
        """Parse IEEE 802.1Q bridge Mibs
        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.

        """
        dprint(f"_parse_mibs_ieee_qbridge_pvid() {oid} = {val}")

        sub_oid = oid_in_branch(ieee8021QBridgePvid, oid)
        if sub_oid:
            dprint(f"Found ieee8021QBridgePvid for sub_oid '{sub_oid}")
            # sub-oid is <some integer>.<if_index>
            # we dont care about the integer (not sure what it is)
            # we cheat, we know last number is ifIndex:
            if_index = sub_oid.split(".")[-1]
            # val" is the untagged vlan of this ifIndex
            untagged_vlan = int(val)
            self.set_interface_attribute_by_key(if_index, "untagged_vlan", untagged_vlan)
            if untagged_vlan not in self.vlans:
                # vlan not defined on switch!
                # should not happen, unless we missed something with MVRP
                self.set_interface_attribute_by_key(if_index, "disabled", True)
                self.set_interface_attribute_by_key(
                    if_index, "unmanage_reason", f"Untagged vlan {untagged_vlan} is NOT defined on switch"
                )
                warning = f"Undefined untagged vlan {untagged_vlan} on {self.interfaces[if_index].name}"
                dprint(f"WARNING: {warning}")
                self.add_warning(warning)
                # log this as well
                log = Log(
                    user=self.request.user,
                    group=self.group,
                    switch=self.switch,
                    ip_address=get_remote_ip(self.request),
                    if_index=if_index,
                    type=LOG_TYPE_ERROR,
                    action=LOG_UNDEFINED_VLAN,
                    description=f"ERROR: {warning}",
                )
                if self.request:
                    log.user = self.request.user
                log.save()
                # not sure what else to do here
            return True  # parsed!

        return False

    #
    # Original "dot1d Bridge MIB" Known Ethernet MIB parsing
    #
    def _parse_mibs_dot1d_bridge_eth(self, oid: str, val: str) -> bool:
        """
        Parse a single OID with data returned from the Q-Bridge Ethernet MIBs

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint("_parse_mibs_dot1d_bridge_eth()")

        # Q-Bridge Ethernet addresses known
        eth_decimals = oid_in_branch(dot1dTpFdbPort, oid)
        if eth_decimals:
            # the 6 decimals returned past OID are 6 numbers representing the MAC address!
            # they need to be converted to hex values with hyphens aa-bb-cc-11-22-33
            eth_string = decimal_to_hex_string_ethernet(eth_decimals)
            port_id = val
            # PortID=0 indicates known ethernet, but unknown port, i.e. ignore
            if int(port_id) > 0:
                # now port_id should map to the interface_id!
                if_index = self._get_if_index_from_port_id(port_id)
                if if_index in self.interfaces:
                    e = EthernetAddress(eth_string)
                    # make sure we use consistent string representation of this ethernet address:
                    e.dialect = settings.MAC_DIALECT
                    if self.vlan_id_context > 0:
                        e.vlan_id = self.vlan_id_context
                        # we use string representation of the EthernetAddress() object
                        # to make sure we use a consistent key.
                        # See below were we find this entry in _parse_mibs_net_to_media()
                        # and _parse_mibs_q_bridge_eth()
                    if str(e) not in self.interfaces[if_index].eth:
                        self.interfaces[if_index].eth[str(e)] = e
                        dprint(f"  Added MAC address: {e}")
                    else:
                        dprint(f"  Duplicate MAC: {e}")
                else:
                    dprint(f"  if_index = {if_index}: NOT FOUND!")
            return True
        return False

    #
    # Newer Q-Bridge Known Ethernet MIB parsing
    #
    def _parse_mibs_q_bridge_eth(self, oid: str, val: str) -> bool:
        """
        Parse a single OID with data returned from the Q-Bridge Ethernet MIBs

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint("_parse_mibs_q_bridge_eth()")

        # Q-Bridge Ethernet addresses known
        fdb_eth_decimals = oid_in_branch(dot1qTpFdbPort, oid)
        if fdb_eth_decimals:
            # decimals returned are fdb index and then 6 numbers representing the MAC address!
            # e.g.    458752.120.72.89.101.150.155
            # fdb_index maps back to the vlan id!
            fdb_index, eth_decimals = fdb_eth_decimals.split(".", 1)
            # the last 6 decimals need to be converted to hex values with hyphens aa-bb-cc-11-22-33
            eth_string = decimal_to_hex_string_ethernet(eth_decimals)
            port_id = int(val)
            fdb_index = int(fdb_index)
            # PortID=0 indicates known ethernet, but unknown port, i.e. ignore
            if port_id:
                if_index = self._get_if_index_from_port_id(port_id)
                if if_index in self.interfaces:
                    # make sure we use consistent string representation of this ethernet address:
                    e = EthernetAddress(eth_string)
                    e.dialect = settings.MAC_DIALECT
                    if self.vlan_id_context > 0:
                        # we are explicitly in a vlan context! (vendor specific implementation)
                        e.vlan_id = self.vlan_id_context
                    else:
                        # see if we can use Forward DB mapping:
                        # double lookup: from fdb index find vlan index, then from vlan index find vlan id!

                        #
                        # vlan_index = self.dot1tp_fdb_to_vlan_index.get(fdb_index, 0)
                        # vlan_id = self.vlan_id_by_index.get(vlan_index, 0)
                        # dprint(f"Eth found in fdb_index {fdb_index} => vlan_index {vlan_index} => vlan_id {vlan_id}")
                        #
                        e.vlan_id = self.vlan_id_by_index.get(self.dot1tp_fdb_to_vlan_index.get(fdb_index, 0), 0)
                        # if vlan_id is still 0, if could be the fbd_index is the vlan id!
                        # and if fdb_index is a valid vlan id, assume so!
                        if e.vlan_id == 0 and fdb_index in self.vlans:
                            e.vlan_id = fdb_index
                    dprint(f"  NEW MAC: {e}, vlan: {e.vlan_id}, interface {self.interfaces[if_index].name}")
                    if str(e) not in self.interfaces[if_index].eth:
                        self.interfaces[if_index].eth[str(e)] = e
                        dprint("  Ethernet Added!")
                    else:
                        dprint(f"  Duplicate MAC: {e}")
                else:
                    dprint(f"  if_index = {if_index}: NOT FOUND!")
            return True
        return False

    def _parse_mibs_net_to_media(self, oid: str, val: str) -> bool:
        """
        Parse a single OID with data returned from the Old-Style Net-To-Media (ie ARP) mibs

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_net_to_media() OID={oid} = '{val}'")

        # Read the old style ipNetToMedia tables
        # we take some shortcuts here by not using the mappings through ipNetToMediaIfIndex and ipNetToMediaNetAddress
        # OID format is:
        # ipNetToMediaPhysAddress.<ifIndex>.<IPv4 in dotted decimal> = <ethernet as 6 bytes>

        # Net-SNMP has a long-standing bug where some Ethernet addresses in the 'ipNetToMediaPhysAddress' are returned
        # as STRING, instead of Hex-STRING. We can force return of Hex-String with the Session() attribute "print_hex_string"
        # to work around this...This attribute has a 'setter'
        # see https://github.com/carlkidcrypto/ezsnmp/issues/1031
        # and https://github.com/carlkidcrypto/ezsnmp/blob/main/ezsnmp/session.py#L585
        # self._snmp_session.print_hex_strings = True
        # NOTE: this is stored in the session, and appears to not be properly reset, so we are not using this.
        # instead we rely on parsing in hex_string_to_ethernet() for string length to catch this!

        if_ip_string = oid_in_branch(ipNetToMediaPhysAddress, oid)
        if if_ip_string:
            parts = if_ip_string.split(".", 1)  # 1 means one split, two elements!
            if_index = str(parts[0])
            ip = str(parts[1])
            dprint(f"IfIndex={if_index}, IP={ip}")
            # valid interface ?
            iface = self.get_interface_by_key(key=if_index)
            if iface:
                # eth_addr = bytes_ethernet_to_string(val)    # EzSnmp v1 format conversion
                eth_addr = hex_string_to_ethernet(val)  # EzSNMP v2 format conversion
                if eth_addr:
                    dprint(f"  MAC={eth_addr}")
                    # see if we can add this to a known ethernet address
                    # this should work on layer-2 (switch) devices, where we have already learned
                    # the ethernet address from the dot1qTpFdbPort tables.
                    # this maps ethernet address to the switch port interface, whereas the data here
                    # would possibly be the "virtual interface", e.g. interface Vlan100
                    # we show the ethernet on the phsyical port, if known.
                    # Note: on pure layer 3, we do not learn ethernets from the switching side.
                    #
                    # This loops through all interfaces, time consuming, but useful
                    eth = self._find_ethernet_address(eth_address=eth_addr)
                    if eth:
                        eth.add_ipv4_address(ipv4_address=ip)
                    else:
                        dprint("  Eth not found in layer 2, adding from Layer 3 info!")
                        # ethernet not found from the layer 2 tables. Add an entry
                        # this should never fail, as this was already checked above!
                        iface.add_learned_ethernet_address(eth_address=eth_addr, ipv4_address=ip)
                else:
                    dprint("INVALID MAC FOUND - IGNORING!")
            else:
                dprint(f"ERROR: interface not found for ifIndex {if_index}")

            return True

        return False

    def _parse_mibs_net_to_physical(self, oid: str, val: str) -> bool:
        """
        Parse a single OID with data returned from the (various) Net-To-Physical (ie new ARP/ND) mibs
        This mib entry contains an ifIndex, and a protocol field,
        so both IPv4 (ARP) and IPv6 (ND) entries are in this table.

        The returned OID format is:
        ipNetToPhysicalPhysAddress.<if-index>.<address-type>.<length>."ip address in dotted format" = "ethernet address"
        where address-type = IANA_TYPE_IPV4 (1) or IANA_TYPE_IPV6 (2)
        and returned value is ethernet address as 6 bytes.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_net_to_physical() OID {oid} = '{val}")

        # Here is the new style ipNetToPhysicalPhysAddress entry
        if_ip_string = oid_in_branch(ipNetToPhysicalPhysAddress, oid)
        if if_ip_string:
            # the returned OID format is:
            # ipNetToPhysicalPhysAddress.<if-index>.<address-type>.<length>."ip address in dotted format" = "mac address"
            # address-type = IANA_TYPE_IPV4 (1) or IANA_TYPE_IPV6 (2)
            parts = if_ip_string.split(".", 2)  # split in 3: if-index, address-type, and the rest

            if_index = str(parts[0])
            iface = self.get_interface_by_key(key=if_index)
            if not iface:
                # should not happen, not sure what to do here!
                dprint(f"  OID '{oid}' = '{val}', parsed if_index='{if_index}' to unknown interface!")
                return True  # we did parse this, with errors.

            # look at valid address types only:
            addr_type = int(parts[1])
            if addr_type not in (IANA_TYPE_IPV4, IANA_TYPE_IPV6):
                dprint(f"   INVALID INTERFACE IP ADDRESS TYPE {addr_type}")
                return True  # we parsed the entry

            # the rest is IP, either v4 or v6
            ip = get_ip_from_sub_oid(sub_oid=parts[2], addr_type=addr_type, has_length=True)
            if not ip:  # could not decode?
                dprint("INVALID empty IP returned!")
                return True  # we did parse this SNMP entry

            # decode the return value into the ethernet address
            # eth_addr = bytes_ethernet_to_string(val)  # EzSnmp v1 format conversion
            eth_addr = hex_string_to_ethernet(val)  # EzSNMP v2 format conversion
            if eth_addr:
                dprint(f"    MAC={eth_addr}")
                # did we see this ethernet address in the switching tables?
                eth = self._find_ethernet_address(eth_address=eth_addr)
                if addr_type == IANA_TYPE_IPV4:
                    dprint(f"    IPV4={ip}")
                    if eth:
                        # known ethernet, go add IPv4 address
                        eth.add_ipv4_address(ipv4_address=ip)
                    else:
                        # add new ethernet address to this interface:
                        iface.add_learned_ethernet_address(eth_address=eth_addr, ipv4_address=ip)
                elif addr_type == IANA_TYPE_IPV6:
                    dprint(f"    IPv6={ip}")
                    if eth:
                        # known ethernet, go add IPv6 address
                        eth.add_ipv6_address(ipv6_address=ip)
                    else:
                        # add new ethernet address to this interface:
                        iface.add_learned_ethernet_address(eth_address=eth_addr, ipv6_address=ip)
            else:
                dprint("INVALID MAC FOUND - IGNORING!")

            return True

        return False

    #
    # LACP MIB parsing
    #
    def _parse_mibs_lacp_admin_key(self, oid: str, val: str) -> bool:
        """
        Parse a single OID with Actor Admin Key data returned from the LACP MIBs
        This is the ifIndex that is the "aggregate interface, ie the "Bridge-Aggregation" or "Port-Channel" interface.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_lacp() {oid!s}, len = {len(val)}, type = {type(val)!s}")

        #
        # Parse a single OID with data returned from the LACP MIB
        # Will return True if we have parsed this, and False if not.
        #

        # this gets the aggregator interface admin key or "index"
        # note that aggregator index is an integer according to MIB, but
        # we use it as a string value for the interfaces{} dictionary key!!!
        #
        # return format is
        # <dot3adAggActorAdminKey>.<ifIndex> = <locallly-significant-value>
        # ifIndex points to the "port-channel" or "bridge-aggregation" interface
        #
        aggr_if_index = oid_in_branch(dot3adAggActorAdminKey, oid)
        if aggr_if_index:
            # this interface is a aggregator!
            if aggr_if_index in self.interfaces:
                self.interfaces[aggr_if_index].lacp_type = LACP_IF_TYPE_AGGREGATOR
                self.interfaces[aggr_if_index].lacp_admin_key = int(val)
                # some vendors (certain Cisco switches) set the IF-MIB::ifType to Virtual (53) instead of LAGG (161)
                # hardcode to LAGG:
                self.interfaces[aggr_if_index].type = IF_TYPE_LAGG
                dprint(f"LACP MASTER FOUND: {self.interfaces[aggr_if_index].name}")
            return True

        return False

    def _parse_mibs_lacp_member_port(self, oid: str, val: str) -> bool:
        """
        Parse a single OID with data returned from the LACP MIBs

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_lacp_member_port() {oid!s}, len = {len(val)}, type = {type(val)!s}")

        #
        # Parse a single OID with data returned from the LACP MIB
        # Will return True if we have parsed this, and False if not.
        #

        # this get the member interfaces admin key ("index"), which maps back to the aggregator interface above!
        member_if_index = oid_in_branch(dot3adAggPortActorAdminKey, oid)
        # note that member_index is an integer according to MIB, but
        # we use it as a string value for the interfaces{} dictionary key!!!
        if member_if_index:
            # this interface is an lacp member!
            if member_if_index in self.interfaces:
                # can we find an aggregate with this key value ?
                lacp_key = int(val)
                for lacp_index, iface in self.interfaces.items():
                    if iface.lacp_type == LACP_IF_TYPE_AGGREGATOR and iface.lacp_admin_key == lacp_key:
                        # the current interface is a member of this aggregate iface !
                        self.interfaces[member_if_index].lacp_type = LACP_IF_TYPE_MEMBER
                        # note that lacp_index is an integer according to MIB, but
                        # we use it as a string value for the interfaces{} dictionary key!!!
                        self.interfaces[member_if_index].lacp_master_index = int(lacp_index)
                        self.interfaces[member_if_index].lacp_master_name = iface.name
                        # add our name to the list of the aggregate interface
                        self.interfaces[lacp_index].lacp_members[member_if_index] = self.interfaces[
                            member_if_index
                        ].name
                        dprint(f"LACP MEMBER FOUND: {self.interfaces[member_if_index].name}")
            return True

        #
        # # LACP port membership, may only valid once an interface is "up" and has joined the aggregate
        # member_if_index = int(oid_in_branch(dot3adAggPortAttachedAggID, oid))
        # if member_if_index:
        #     lacp_if_index = int(val)
        #     if lacp_if_index > 0:
        #         dprint(f"Member ifIndex {member_if_index} is part of LACP ifIndex {lacp_if_index})
        #         if member_if_index in self.interfaces and lacp_if_index in self.interfaces:
        #             # from this one read, we can get the aggregate ifIndex for the virtual interface
        #             # (and name, for display convenience)
        #             self.interfaces[member_if_index].lacp_master_index = lacp_if_index
        #             self.interfaces[member_if_index].lacp_master_name = self.interfaces[lacp_if_index].name
        #             # and also the member interface (i.e. the physical interface!)
        #             self.interfaces[lacp_if_index].lacp_members[member_if_index] = self.interfaces[member_if_index].name
        #     return True
        #

        # we did not parse the OID.
        return False

    #
    # Interface IP Address MIB parsing, using the old, deprecated part of IP-MIB
    # under ipAddrTable = '.1.3.6.1.2.1.4.20', we parse ifIndex here
    #
    def _parse_mibs_ip_addr_table_ifindex(self, oid: str, val: str) -> bool:
        """
        Parse a single OID with data returned from the "ipAddrTable" Interface IP address MIBs.
        This is an OLD deprecated part of the IP-MIB, that only handles IPv4 addresses.
        Some devices still support this!

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_ip_addr_table_ifindex() {oid!s}, len = {len(val)}, type = {type(val)!s}")

        #
        # Handle the device IP addresses, e.g. interface ip, vlan ip, etc.
        #
        ip = oid_in_branch(ipAdEntIfIndex, oid)
        if ip:
            # snmp oid return value is the string "if_index"
            # Interfaces are indexed by string index, ie the 'val' returned:
            if val in self.interfaces:
                # store IP and interface index (as str) for lookup of netmask below
                self.ipv4_to_if_index[ip] = val
                # no need to store yet:
                # self.interfaces[val].add_ipv4_network(address=ip)
            return True

        # we did not parse the OID.
        return False

    #
    # Interface IP Address MIB parsing, using the old, deprecated part of IP-MIB
    # under ipAddrTable = '.1.3.6.1.2.1.4.20', we parse Netmask here  here
    #
    def _parse_mibs_ip_addr_table_netmask(self, oid: str, val: str) -> bool:
        """
        Parse a single OID with data returned from the "ipAddrTable" ipAdEntNetMask Interface IP address MIBs.
        This is an OLD deprecated part of the IP-MIB, that only handles IPv4 addresses.
        Some devices still support this!

        NOTE: if we find an IPv4/6 address on an Ethernet or LAG interface,
              we assume this interface is in routing mode,
              as only routing mode Ethernet or LAG interfaces can have IP addresses!

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_ip_addr_table_netmask() {oid!s}, len = {len(val)}, type = {type(val)!s}")

        #
        # Handle the device IP addresses netmask entry.
        #
        ip = oid_in_branch(ipAdEntNetMask, oid)
        if ip:
            # OID return value is netmask
            # we should have found the IP address already above!
            if ip in self.ipv4_to_if_index:
                if_key = self.ipv4_to_if_index[ip]
                # make sure we have an interface for this key:
                # if if_key in self.interfaces:
                #     # now add this IP / Netmask combo to this interface:
                #     self.interfaces[if_key].add_ipv4_network(address=ip, netmask=val)
                iface = self.get_interface_by_key(key=if_key)
                if iface:
                    iface.add_ipv4_network(address=ip, netmask=val)
                    # these types are routed if they have an IP address of any kind!
                    if iface.type in (IF_TYPE_ETHERNET, IF_TYPE_LAGG):
                        iface.is_routed = True
            return True

        # we did not parse the OID.
        return False

    #
    # IP-MIB - New way of Interface IP Address MIB parsing, under ipAddressTable = '.1.3.6.1.2.1.4.34'
    # handles both IPv4 and IPv6 with address type field, see parsing below.
    #

    #
    # IP-MIB ipAddressIfIndex has IPv4/6 addresses for an interface. Does NOT have the subnet prefix!
    # (See below ipAddressPrefix parsing to get subnet prefix length!)
    #
    def _parse_mibs_ip_address_if_index(self, oid: str, val: str) -> bool:
        """
        Parse a single OID from IP-MIB with data returned from the "ipAddressIfIndex" Interface IP address MIBs.
        This can return both IPv4 and IPv6 with address type field, see parsing below.

        NOTE: if we find an IPv4/6 address on an Ethernet interface,
              we assume this interface is in routing mode,
              as only routing mode Ethernet interfaces can have IP addresses!
              Same for Aggregate interfaces...

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_ip_address_if_index() {oid!s}, len = {len(val)}, type = {type(val)!s}")

        #
        # Find a device IP addresses. Returned OID is ipAddressIfIndex.<address-type>.<length>.<dotted-decimal-ip-address> = <if-index>
        #
        oid_ip_string = oid_in_branch(ipAddressIfIndex, oid)
        if oid_ip_string:
            # oid_ip_string return value is the string "<ip-type>.<length>.<ip-address>"
            # "val" is ifIndex, validate that first. Note 'val' is already a "str" object:
            iface = self.get_interface_by_key(key=val)
            if iface:
                # go parse the IP address:
                parts = oid_ip_string.split(".", 1)  # split in 2, address-type, and the address
                addr_type = int(parts[0])
                dprint(f"  Interface '{iface.name}', IP type={addr_type}")
                # the rest is IP, either v4 or v6
                if addr_type not in (IANA_TYPE_IPV4, IANA_TYPE_IPV6):
                    dprint(f"   INVALID INTERFACE IP ADDRESS TYPE {addr_type}")
                    return True  # we parsed the entry
                # parse oid sub-string for IP, still includes length field!
                ip_address = get_ip_from_sub_oid(sub_oid=parts[1], addr_type=addr_type, has_length=True)
                if ip_address:
                    # we currently only deal with IPv4:
                    if addr_type == IANA_TYPE_IPV4:
                        dprint(f"   INTERFACE IPV4={ip_address} (/32)")
                        # add to the interface, making the INVALID assumption that we have a /32.
                        # note that the ipAddressPrefix parsing below, if found, can set the proper prefix length.
                        iface.add_ipv4_network(address=ip_address, prefix_len=32)
                    elif addr_type == IANA_TYPE_IPV6:
                        dprint(f"   INTERFACE IPV6={ip_address} (/64)")
                        # add to the interface, assume a /64:
                        iface.add_ipv6_network(address=ip_address, prefix_len=64)
                    # these types are routed if they have an IP address of any kind!
                    if iface.type in (IF_TYPE_ETHERNET, IF_TYPE_LAGG):
                        iface.is_routed = True
                else:
                    dprint("INVALID empty IP!")
            else:
                # should not happen!
                dprint(f"ERROR: Interface NOT found for key '{val}'")
            return True  # we parsed the entry

        # we did not parse the OID.
        return False

    #
    # IP-MIB ipAddressPrefix has both IPv4/6 data, with ifIndex and Prefix Length!
    #
    def _parse_mibs_ip_address_prefix(self, oid: str, val: str) -> bool:
        """
        Parse a single OID from IP-MIB with data returned from the "ipAddressPrefix" Interface IP address MIBs.
        This can return both IPv4 and IPv6 with address type field, see parsing below.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_ip_address_prefix() {oid!s}, len = {len(val)}, type = {type(val)!s}")

        #
        # Find a device IP addresses. Returned OID is
        # ipAddressPrefix.<address-type>.<length>.<interface-dotted-decimal-ip-address> =
        #     ipAddressPrefixOrigin.<ifIndex>.<add-type>.<addr-lenght>.<subnet-ip-in-dotted-decimal>.<subnet-prefix-length>
        # where ipAddressPrefixOrigin = ".1.3.6.1.2.1.4.32.1.5"
        #
        oid_ip_string = oid_in_branch(ipAddressPrefix, oid)
        if oid_ip_string:
            # go parse the interface IP address in the returned OID:
            parts = oid_ip_string.split(".", 2)  # split in 3, address-type, length, and the address
            addr_type = int(parts[0])
            # addr_len = int(parts[1])
            dotted_decimal_ip = parts[2]

            # we can handle either IPv4 or IPv6
            if addr_type not in (IANA_TYPE_IPV4, IANA_TYPE_IPV6):
                dprint(f"   INVALID INTERFACE IP ADDRESS TYPE {addr_type}")
                return True  # we parsed the entry

            # interface IP is in returned sub-oid:
            ip_address = get_ip_from_sub_oid(sub_oid=dotted_decimal_ip, addr_type=addr_type, has_length=False)
            if not ip_address:
                dprint("    INVALID IP address (type={addr_type}) found in sub-OID!")
                return True  # we did parse this!

            # Now let's look at returned value, this contains the interface-index, and ip address prefix length!
            # Check that it starts with "ipAddressPrefixOrigin" string.
            if not val.startswith(ipAddressPrefixOrigin):
                dprint(f"   INVALID RETURN VALUE, does not start with ipAddressPrefixOrigin({ipAddressPrefixOrigin})")
                return True  # we did parse this!

            # all OK, let see if we can find some useful data out of the return value.
            # start after the ipAddressPrefixOrigin string
            val_ip_string = val[len(ipAddressPrefixOrigin) + 1 :]
            dprint(f"Addr type={addr_type}, returned substring={val_ip_string}")
            if not val_ip_string:   # nothing after the ipAddressPrefixOrigin !
                dprint(f"   INVALID RETURN VALUE, nothing after ipAddressPrefixOrigin({ipAddressPrefixOrigin})")
                return True  # we did parse this!

            # split into <if-index>.<addr-type>.<addr-len>.<ip-address-dotted-decimal>.<prefix-len>
            ip_parts = val_ip_string.split(".", maxsplit=3)  # split into 4
            if len(ip_parts) < 4:
                dprint(f"   INVALID RETURN VALUE, not enough parts after ipAddressPrefixOrigin({ipAddressPrefixOrigin})")
                return True  # we did parse this!

            # parse the parts:
            if_index = ip_parts[0]  # leave as str() since interface keys are strings!
            # we already know add_type and addr_length from the OID returned, so ignore ip_parts[1] and [2]

            # now split second part to find the dotted-decimal IP and prefix len field!
            # split from end, aka rsplit(), to isolate prefix-length!
            prefix_split = ip_parts[3].rsplit(".", 1)
            ip_dotted_decimal = prefix_split[0]  # we don't care about this
            prefix_len = int(prefix_split[1])
            dprint(f"Split into: if_index={if_index}, ip={ip_dotted_decimal}, prefix_len={prefix_len}")

            # check that this is a valid inteface:
            iface = self.get_interface_by_key(key=if_index)
            if not iface:
                # should not happen!
                dprint(f"ERROR: Interface NOT found for key '{if_index}'")
                return True  # we parsed the entry.

            # we have enough to assign to interface!
            if addr_type == IANA_TYPE_IPV4:
                dprint(f"   INTERFACE '{iface.name}' IPV4={ip_address} / {prefix_len}")
                # add to the interface:
                iface.add_ipv4_network(address=ip_address, prefix_len=prefix_len)
            elif addr_type == IANA_TYPE_IPV6:
                dprint(f"   INTERFACE '{iface.name}' IPV6={ip_address} / {prefix_len}")
                # add to the interface:
                iface.add_ipv6_network(address=ip_address, prefix_len=prefix_len)

            return True  # we parsed the entry

        # we did not parse the OID.
        return False

    #
    # Parse the OLD deprecated IPV6-MIB entries for interface ipv6 addresses.
    #
    def _parse_mibs_ipv6_interface_address(self, oid: str, val: str) -> bool:
        """Parse the OLD, deprecated IPV6-MIB entry "ipv6AddrPfxLength" for interface IPv6 addresses.

        NOTE: if we find an IPv4/6 address on an Ethernet or LAG interface,
              we assume this interface is in routing mode,
              as only routing mode Ethernet or LAG interfaces can have IP addresses!

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_ipv6_interface_address() {oid!s}, len = {len(val)}, type = {type(val)!s}")

        # this reads the IPv6 address, and the prefix length all in one:
        # ipv6AddrPfxLength = ".1.3.6.1.2.1.55.1.8.1.2"
        # return value is .1.3.6.1.2.1.55.1.8.1.2.<ifIndex>.<ipv6 in 16 decimals> = <prefix-len>
        # e.g.:
        # .1.3.6.1.2.1.55.1.8.1.2.2153.254.128.0.0.0.0.0.0.0.0.0.0.105.8.0.0 = INTEGER: 10 # Link-Local fe80::6908:0/10
        # ifIndex 2153, rest is IPv6: 254 = feh, 128 = 80h, etc. ==> fe80::6908:0000/10

        sub_oid = oid_in_branch(ipv6AddrPfxLength, oid)
        if sub_oid:
            parts = sub_oid.split(".", 1)  # split in 2, if-index, and the IPv6 address in dotted decimal
            if_index = int(parts[0])
            dprint(f"IPMIB IPv6 ipv6AddrPfxLength for ifIndex {if_index}")
            iface = self.get_interface_by_key(key=if_index)
            if iface:
                dprint(f"Found interface '{iface.name}'")
                ip = get_ip_from_sub_oid(sub_oid=parts[1], addr_type=IANA_TYPE_IPV6, has_length=False)
                if ip:
                    # add to interface
                    iface.add_ipv6_network(
                        address=ip, prefix_len=int(val)
                    )  # Link-Local is handled by add_ipv6_network()!
                    # these types are routed if they have an IP address of any kind!
                    if iface.type in (IF_TYPE_ETHERNET, IF_TYPE_LAGG):
                        iface.is_routed = True
                else:
                    dprint("INVALID empty IP returned!")
            else:
                self.add_warning(warning=f"'ipv6AddrPfxLength' returned invalid interface index: '{if_index}'")
            return True

        # we did not parse the OID.
        return False

    # #
    # # SYSLOG-MSG MIB
    # #
    # def _parse_mibs_syslog_msg(self, oid: str, val: str) -> bool:
    #     """
    #     Parse a single OID with data returned from the "SYSLOG-MSG" MIB.

    #     Params:
    #         oid (str): the SNMP OID to parse
    #         val (str): the value of the SNMP OID we are parsing

    #     Returns:
    #         (boolean): True if we parse the OID, False if not.
    #     """
    #     dprint(f"_parse_mibs_syslog_msg() {str(oid)}, len = {len(val)}, type = {str(type(val))}")

    #     #
    #     # SYSLOG-MSG-MIB - mostly meant to define notification, but we can read the log size
    #     #
    #     sub_oid = oid_in_branch(syslogMsgTableMaxSize, oid)
    #     if sub_oid:
    #         # this is the max number of syslog messages stored.
    #         self.syslog_max_msgs = int(val)
    #         return True
    #     #
    #     # Note: the rest of the SYSLOG_MSG_MIB is meant to define OID's for sending
    #     # SNMP traps with syslog messages, NOT to poll messages from snmp reads !!!
    #     #
    #     return False     # we did not parsed it

    #
    # POE parsing - first Power Supplies
    #
    def _parse_mibs_poe_supply(self, oid: str, val: str) -> bool:
        """
        Parse a single OID with data returned from the Poe MIBs related to power supplies.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_poe_supply() {oid!s}, len = {len(val)}, type = {type(val)!s}")

        #
        # PoE related entries:
        # the pethMainPseEntry table entries with device-level PoE info
        # the OID is <base><device-id>.1 = <value>,
        # where <device-id> is stack member number, vendor and device specific!
        #

        pse_id = int(oid_in_branch(pethMainPsePower, oid))
        if pse_id:
            self.poe_capable = True
            self.poe_max_power += int(val)  # in Watts
            # store data about individual PSE unit:
            if pse_id not in self.poe_pse_devices:
                self.poe_pse_devices[pse_id] = PoePSE(pse_id)
            # update max power
            self.poe_pse_devices[pse_id].max_power = int(val)  # in Watts
            return True

        pse_id = int(oid_in_branch(pethMainPseOperStatus, oid))
        if pse_id:
            # not yet sure how to handle this, for now just read
            self.poe_capable = True
            self.poe_enabled = int(val)
            # store data about individual PSE unit:
            if pse_id not in self.poe_pse_devices:
                self.poe_pse_devices[pse_id] = PoePSE(pse_id)
            # update status
            self.poe_pse_devices[pse_id].status = int(val)
            return True

        pse_id = int(oid_in_branch(pethMainPseConsumptionPower, oid))
        if pse_id:
            self.poe_capable = True
            self.poe_power_consumed += int(val)  # this is in Watts (not milliWatts !)
            # store data about individual PSE unit:
            if pse_id not in self.poe_pse_devices:
                self.poe_pse_devices[pse_id] = PoePSE(pse_id)
            # update max power
            self.poe_pse_devices[pse_id].power_consumed = int(val)  # in Watts !
            return True

        pse_id = int(oid_in_branch(pethMainPseUsageThreshold, oid))
        if pse_id:
            self.poe_capable = True
            # store data about individual PSE unit:
            if pse_id not in self.poe_pse_devices:
                self.poe_pse_devices[pse_id] = PoePSE(pse_id)
            # update max power
            self.poe_pse_devices[pse_id].threshold = int(val)
            return True

        # we did not parse the OID.
        return False

    #
    # PoE - the Power Per Port data.
    #

    def _parse_mibs_poe_port(self, oid: str, val: str) -> bool:
        """
        Parse a single OID with data returned from the Poe MIBs related to port power.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_poe_port() {oid!s}, len = {len(val)}, type = {type(val)!s}")

        #
        # the pethPsePortEntry tables with port-level PoE info
        # OID is followed by PortEntry index (pe_index). This is typically
        # or module_num.port_num for modules switch chassis, or
        # device_id.port_num for stack members.
        # This gets mapped to an interface later on in
        # self._map_poe_port_entries_to_interface(), which is typically device specific
        # (i.e. implemented in the device-specific classes in
        # vendor/cisco/snmp.py, vendor/comware/snmp.py, etc.)
        #

        pe_index = oid_in_branch(pethPsePortAdminEnable, oid)
        if pe_index:
            self.poe_port_entries[pe_index] = PoePort(pe_index, int(val))
            return True

        pe_index = oid_in_branch(pethPsePortDetectionStatus, oid)
        if pe_index:
            if pe_index in self.poe_port_entries:
                self.poe_port_entries[pe_index].detect_status = int(val)
            return True

        #
        # These are currently not used:
        # pe_index = oid_in_branch(pethPsePortPowerPriority, oid)
        # if pe_index:
        #     if pe_index in self.poe_port_entries:
        #         self.poe_port_entries[pe_index].priority = int(val)
        #     return True

        # pe_index = oid_in_branch(pethPsePortType, oid)
        # if pe_index:
        #     if pe_index in self.poe_port_entries:
        #         self.poe_port_entries[pe_index].description = str(val)
        #     return True
        #

        # we did not parse the OID.
        return False

    #
    # LLDP MIB parsing
    #

    def _parse_mibs_lldp(self, oid: str, val: str) -> bool:
        """
        Parse a single OID with data returned from the LLDP MIBs

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_lldp() {oid!s}, len = {len(val)}, type = {type(val)!s}")

        # we are not looking at this at this time, already have it from IF MIB
        # lldp = oid_in_branch(lldpLocPortTable, oid)
        # if lldp:
        #    dprint(f"LLDP LOCAL PORT ENTRY {lldp} = {str(val)}")
        #    return True

        # the following 'lldpRemEntry" items are indexed by  <lldpRemTimeMark>.<lldpRemLocalPortNum>.<lldpRemIndex>
        #
        # from the MIB:
        #   lldpRemEntry:
        #   INDEX {
        #            lldpRemTimeMark,
        #            lldpRemLocalPortNum,
        #            lldpRemIndex
        #     }
        #
        # lldpRemLocalPortNum (of type LldpPortNumber) identifies the port on which the remote system information is received.
        # lldpRemLocalPortNum is the Q-BRIDGE <port-id>, mapped to ifIndex in self.qbridge_port_to_if_index[port_id]
        # if Q-BRIDGE is NOT implemented, <port-id> = <ifIndex>, ie without the mapping
        #
        # LldpPortNumber ::=
        #         "Each port contained in the chassis (that is known to the
        #         LLDP agent) is uniquely identified by a port number.

        #         A port number has no mandatory relationship to an
        #         InterfaceIndex object (of the interfaces MIB, IETF RFC 2863).
        #         If the LLDP agent is a IEEE 802.1D, IEEE 802.1Q bridge, the
        #         LldpPortNumber will have the same value as the dot1dBasePort
        #         object (defined in IETF RFC 1493) associated corresponding
        #         bridge port.  If the system hosting LLDP agent is not an
        #         IEEE 802.1D or an IEEE 802.1Q bridge, the LldpPortNumber
        #         will have the same value as the corresponding interface's
        #         InterfaceIndex object.

        #         Port numbers should be in the range of 1 and 4096 since a
        #         particular port is also represented by the corresponding
        #         port number bit in LldpPortList."

        #
        # lldpRemIndex is "an arbitrary local integer value used by this agent to identify a particular connection instance,
        # unique only for the indicated remote system

        # this does not appear to be implemented in most gear:
        # lldp = oid_in_branch(lldpRemLocalPortNum, oid)
        # if lldp:
        #    dprint(f"LLDP REMOTE_LOCAL PORT ENTRY {lldp} = {str(val)}")
        #    return True

        lldp_index = oid_in_branch(lldpRemPortId, oid)
        if lldp_index:
            _unused_one, port_id, _unused_two = lldp_index.split(".")
            # store the new lldp object, based on the string index.
            # need to find the ifIndex first.
            # did we find Q-Bridge mappings?
            if_index = self._get_if_index_from_port_id(int(port_id))
            if if_index in self.interfaces:
                # add new LLDP neighbor
                # self.interfaces[if_index].lldp[lldp_index] = NeighborDevice(lldp_index, if_index)
                neighbor = NeighborDevice(lldp_index)
                # val is likely the "name" of the remote port, depending on the value of "lldapRemPortIdSubType" !
                neighbor.port_name = val
                # and add to interface lldp info:
                self.interfaces[if_index].lldp[lldp_index] = neighbor
            return True

        # lldpRemPortIdSubType is used to indicate what the value from "lldpRemPortId" means.
        lldp_index = oid_in_branch(lldpRemPortIdSubType, oid)
        if lldp_index:
            _unused_one, port_id, _unused_two = lldp_index.split(".")
            # store the new lldp object, based on the string index.
            # need to find the ifIndex first.
            # did we find Q-Bridge mappings?
            if_index = self._get_if_index_from_port_id(int(port_id))
            # validate interface and lldp-neighbor:
            if if_index in self.interfaces and lldp_index in self.interfaces[if_index].lldp:
                sub_type = int(val)
                # depending on type, we may need to blank neighbor.port_name!
                # we 'think' we can handle these: LLDP_PORT_SUBTYPE_INTERFACE_ALIAS, LLDP_PORT_SUBTYPE_MAC_ADDRESS
                # LLDP_PORT_SUBTYPE_NETWORK_ADDRESS, LLDP_PORT_SUBTYPE_INTERFACE_NAME
                # not sure how to interpret these:
                if sub_type in (
                    LLDP_PORT_SUBTYPE_CHASSIS_COMPONENT,
                    LLDP_PORT_SUBTYPE_PORT_COMPONENT,
                    LLDP_PORT_SUBTYPE_LOCAL,
                ):
                    dprint(f"  Clearing LLDP.port_name - interface subtype: {sub_type}")
                    self.interfaces[if_index].lldp[lldp_index].port_name = ""
            return True

        lldp_index = oid_in_branch(lldpRemPortDesc, oid)
        if lldp_index:
            _unused_one, port_id, _unused_two = lldp_index.split(".")
            # at this point, we should have already found the lldp neighbor and created an object
            # did we find Q-Bridge mappings?
            if_index = self._get_if_index_from_port_id(int(port_id))
            if if_index in self.interfaces and lldp_index in self.interfaces[if_index].lldp:
                # now update with system port description
                self.interfaces[if_index].lldp[lldp_index].port_descr = str(val)
            return True

        lldp_index = oid_in_branch(lldpRemSysName, oid)
        if lldp_index:
            _unused_one, port_id, _unused_two = lldp_index.split(".")
            # at this point, we should have already found the lldp neighbor and created an object
            # did we find Q-Bridge mappings?
            if_index = self._get_if_index_from_port_id(int(port_id))
            if if_index in self.interfaces and lldp_index in self.interfaces[if_index].lldp:
                # now update with system name
                self.interfaces[if_index].lldp[lldp_index].sys_name = str(val)
            return True

        lldp_index = oid_in_branch(lldpRemSysDesc, oid)
        if lldp_index:
            _unused_one, port_id, _unused_two = lldp_index.split(".")
            port_id = int(port_id)
            # at this point, we should have already found the lldp neighbor and created an object
            # did we find Q-Bridge mappings?
            if_index = self._get_if_index_from_port_id(int(port_id))
            if if_index in self.interfaces and lldp_index in self.interfaces[if_index].lldp:
                # now update with system description
                self.interfaces[if_index].lldp[lldp_index].sys_descr = str(val)
            return True

        # parse enabled capabilities
        lldp_index = oid_in_branch(lldpRemSysCapEnabled, oid)
        # we have seen empty string being returned, so only parse a valid return value (github ticket #113)
        if lldp_index and val:
            _unused_one, port_id, _unused_two = lldp_index.split(".")
            # at this point, we should have already found the lldp neighbor and created an object
            # did we find Q-Bridge mappings?
            if_index = self._get_if_index_from_port_id(int(port_id))
            if if_index in self.interfaces and lldp_index in self.interfaces[if_index].lldp:
                # now update with system capabilities
                cap_bytes = bytes(val, "utf-8")
                # self.interfaces[if_index].lldp[lldp_index].capabilities = cap_bytes
                self.interfaces[if_index].lldp[lldp_index].capabilities = int(cap_bytes[0])
            return True

        # this defines the value of the 'lldpRemChassisId' entry (parsed later, see below)
        # the return data is an integer indicating the address type.
        # Most common, and what we can handle, are:
        # LLDP_CHASSIC_TYPE_ETH_ADDR = 4  macAddress(4), standard Ethernet address
        # LLDP_CHASSIC_TYPE_NET_ADDR = 5  networkAddress(5), first byte is address type,
        #                                 next bytes are address.
        lldp_index = oid_in_branch(lldpRemChassisIdSubtype, oid)
        if lldp_index:
            _unused_one, port_id, _unused_two = lldp_index.split(".")
            # at this point, we should have already found the lldp neighbor and created an object
            # did we find Q-Bridge mappings?
            if_index = self._get_if_index_from_port_id(int(port_id))
            if if_index in self.interfaces and lldp_index in self.interfaces[if_index].lldp:
                # now update with system chassis type
                if self.interfaces[if_index].lldp[lldp_index].chassis_type > LLDP_CHASSIS_TYPE_NONE:
                    self.add_warning(
                        f"Chassis Type for {lldp_index} already "
                        "{self.interfaces[if_index].lldp[lldp_index].chassis_type},"
                        " now {val}!"
                    )
                self.interfaces[if_index].lldp[lldp_index].chassis_type = int(val)
            return True

        lldp_index = oid_in_branch(lldpRemChassisId, oid)
        if lldp_index:
            _unused_one, port_id, _unused_two = lldp_index.split(".")
            # at this point, we should have already found the lldp neighbor and created an object
            # did we find Q-Bridge mappings?
            if_index = self._get_if_index_from_port_id(int(port_id))
            if if_index in self.interfaces and lldp_index in self.interfaces[if_index].lldp:
                # now update with system chassis info, but only if chassis type is known (should be by now)
                # Note: EzSNMP v2 returns this as hex-encoded strings, eg "AA BB CC DD EE FF"
                # instead of the byte array returned with EzSNMP v1
                neighbor = self.interfaces[if_index].lldp[lldp_index]
                if neighbor.chassis_type > LLDP_CHASSIS_TYPE_NONE:
                    if neighbor.chassis_type == LLDP_CHASSIC_TYPE_ETH_ADDR:
                        # chassis_info = bytes_ethernet_to_string(val)  # EzSNMP v1 format conversion
                        chassis_info = hex_string_to_ethernet(val)  # EzSNMP v2 format conversion
                    elif neighbor.chassis_type == LLDP_CHASSIC_TYPE_NET_ADDR:
                        # the value is the 'hex string encoded IP bytes with spaces' (EzSNMP v2)
                        # per MIB LldpChassisId, the first byte is the IANA Address Family Number:
                        chassis_info = hex_string_to_ip(val)

                        # this is the old EzSNMP v1 parsing code:
                        # per MIB LldpChassisId, the first byte is the IANA Address Family Number:
                        # net_addr_type = ord(val[0])
                        # if net_addr_type == IANA_TYPE_IPV4:
                        #     neighbor.chassis_string_type = IANA_TYPE_IPV4
                        #     addr_bytes = val[1:]
                        #     chassis_info = ".".join(
                        #         "%d" % ord(b) for b in addr_bytes  # pylint: disable=consider-using-f-string
                        #     )  # pylint: disable=consider-using-f-string
                        # elif net_addr_type == IANA_TYPE_IPV6:
                        #     neighbor.chassis_string_type = IANA_TYPE_IPV6
                        #     addr_bytes = val[1:]
                        #     chassis_info = ":".join(
                        #         "%d" % ord(b) for b in addr_bytes  # pylint: disable=consider-using-f-string
                        #     )  # pylint: disable=consider-using-f-string
                        #     # we should simplify this here - TBD

                    elif neighbor.chassis_type == LLDP_CHASSIC_TYPE_LOCAL:
                        # a locally assigned string, we are going to assume name!
                        chassis_info = ""
                        if not neighbor.sys_name:
                            neighbor.sys_name = str(val)
                    else:
                        dprint(f"WARNING: Can not parse chassis info type: {neighbor.chassis_type}")
                        # we don't parse this chassis_type, so just assume it is a string :-)
                        chassis_info = str(val)
                    neighbor.chassis_string = chassis_info

            return True
        return False

    def _parse_mibs_lldp_management(self, oid: str, val: str) -> bool:
        """Parse LLDP entries related to remote management info.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"_parse_mibs_lldp_management() {oid!s}, len = {len(val)}, type = {type(val)!s}")

        # these 2 do not seems to be implemented!
        # # the management address type, ie ipv4 or ipv6:
        # lldp_index = oid_in_branch(lldpRemManAddrSubtype, oid)
        # if lldp_index:
        #     (extra_one, port_id, extra_two) = lldp_index.split('.')
        #     # at this point, we should have already found the lldp neighbor and created an object
        #     # did we find Q-Bridge mappings?
        #     if_index = self._get_if_index_from_port_id(int(port_id))
        #     if if_index in self.interfaces:
        #         if lldp_index in self.interfaces[if_index].lldp:
        #             # store management address type
        #             self.interfaces[if_index].lldp[lldp_index].management_address_type = int(val)
        #     return True

        # # the actual management address:
        # lldp_index = oid_in_branch(lldpRemManAddr, oid)
        # if lldp_index:
        #     (extra_one, port_id, extra_two) = lldp_index.split('.')
        #     # at this point, we should have already found the lldp neighbor and created an object
        #     # did we find Q-Bridge mappings?
        #     if_index = self._get_if_index_from_port_id(int(port_id))
        #     if if_index in self.interfaces:
        #         if lldp_index in self.interfaces[if_index].lldp:
        #             # set management address
        #             self.interfaces[if_index].lldp[lldp_index].management_address_V4_OR_V6 = val
        #     return True

        sub_oid = oid_in_branch(lldpRemManAddrIfSubtype, oid)
        if sub_oid:
            # some bizarre "checking" for the right OID format. It appears to be:
            # 3 digits for LLDP index (index, port_id, extra), followed by the sub-OID-encoded
            # representation of the management address:
            # # <IANA protocol type>.<address length in bytes>.<encoded management ip>
            if int(val) in (LLDP_REM_MAN_ADDR_TYPE_IFINDEX, LLDP_REM_MAN_ADDR_TYPE_SYSTEMPORTNUMBER):
                # this appears to be an IP address embedded in sub-OID
                numbers = sub_oid.split(".")
                # dprint(f"  FOUND lldpRemManAddrIfSubtype, size {len(numbers)}, val = {int(val)}")
                # at this point, we should have already found the lldp neighbor and created an object
                port_id = int(numbers[1])
                # get the Q-Bridge mapping port-id to interface
                if_index = self._get_if_index_from_port_id(port_id)
                # dprint(f"  INFO: lldp_index='{lldp_index}', port_id='{port_id}', if_index='{if_index}'")
                if if_index in self.interfaces:
                    lldp_index = f"{numbers[0]}.{numbers[1]}.{numbers[2]}"
                    if lldp_index in self.interfaces[if_index].lldp:
                        # parse out the address type (numbers[3]) and the rest containing length,
                        # and dotted decimal IP info, from numbers[4] and on.
                        addr_type = int(numbers[3])
                        mgmt_ip = get_ip_from_sub_oid(
                            sub_oid=".".join(numbers[4:]), addr_type=addr_type, has_length=True
                        )
                        if mgmt_ip:
                            if addr_type == IANA_TYPE_IPV4:
                                dprint(f"  SETTING MGMT IPv4 = {mgmt_ip}")
                                self.interfaces[if_index].lldp[lldp_index].management_address_v4 = mgmt_ip

                            if addr_type == IANA_TYPE_IPV6:
                                dprint(f"  SETTING MGMT IPv6 = {mgmt_ip}")
                                self.interfaces[if_index].lldp[lldp_index].management_address_v6 = mgmt_ip
                    else:
                        dprint("lldp_index NOT found!")
                else:
                    dprint("LLDP interface NOT found!")

            return True  # i.e. we parsed the OID.
        return False

    def _parse_mibs_entity_physical(self, oid: str, val: str) -> bool:
        """
        Parse a single OID with data returned from the (various) Entity-Physical mib entries.
        ENTITY MIB, info about the device, eg stack or single unit, # of units, serials
        and other interesting pieces. We are looking at Chassis, Stack, or Module info only,
        not sensors, etc.

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint("")
        hw_to_check = [ENTITY_CLASS_STACK, ENTITY_CLASS_CHASSIS, ENTITY_CLASS_MODULE]
        dprint("_parse_mibs_entity_physical()")
        dev_id = int(oid_in_branch(entPhysicalClass, oid))
        if dev_id:
            dev_type = int(val)
            if dev_type in hw_to_check:
                # save this info!
                member = StackMember(dev_id, dev_type)
                self.stack_members[dev_id] = member
            return True

        dev_id = int(oid_in_branch(entPhysicalDescr, oid))
        if dev_id:
            if dev_id in self.stack_members:
                self.stack_members[dev_id].description = str(val)
                # if we found CHASSIS info, overwrite data into driver_info
                if self.stack_members[dev_id].type == ENTITY_CLASS_CHASSIS:
                    self.set_driver_info(name="model", value=str(val))
            return True

        dev_id = int(oid_in_branch(entPhysicalSerialNum, oid))
        if dev_id:
            if dev_id in self.stack_members:
                self.stack_members[dev_id].serial = str(val)
                # if we found CHASSIS info, overwrite data into driver_info
                if self.stack_members[dev_id].type == ENTITY_CLASS_CHASSIS:
                    self.set_driver_info(name="serial_number", value=str(val))
            return True

        dev_id = int(oid_in_branch(entPhysicalSoftwareRev, oid))
        if dev_id:
            if dev_id in self.stack_members:
                self.stack_members[dev_id].version = str(val)
                # if we found CHASSIS info, overwrite data into driver_info
                if self.stack_members[dev_id].type == ENTITY_CLASS_CHASSIS:
                    self.set_driver_info(name="os_version", value=str(val))
            return True

        dev_id = int(oid_in_branch(entPhysicalModelName, oid))
        if dev_id:
            if dev_id in self.stack_members:
                self.stack_members[dev_id].model = str(val)
            return True

        # not parsed here!
        return False

    def _parse_mibs_mpls_l3vpn(self, oid: str, val: str) -> bool:
        """
        Parse standard VRF mib entries from MPLS-L3VPN-STD-MIB. This gets added to self.vrfs

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"SnmpConnector._parse_vrf_entries() {oid!s}")

        # VRF name
        sub_oid = oid_in_branch(mplsL3VpnVrfName, oid)
        if sub_oid:
            vrf_name = self._get_string_from_oid_index(oid_index=sub_oid)
            dprint(f"  VRF NAME = '{vrf_name}'")
            vrf = self.get_vrf_by_name(name=vrf_name)
            return True

        # VRF description
        sub_oid = oid_in_branch(mplsL3VpnVrfDescription, oid)
        if sub_oid:
            vrf_name = self._get_string_from_oid_index(oid_index=sub_oid)
            dprint(f"  VRF DESCR for '{vrf_name}'")
            vrf = self.get_vrf_by_name(name=vrf_name)
            vrf.description = val
            return True

        # the VRF RD:
        sub_oid = oid_in_branch(mplsL3VpnVrfRD, oid)
        if sub_oid:
            vrf_name = self._get_string_from_oid_index(oid_index=sub_oid)
            dprint(f"  VRF RD for '{vrf_name}'")
            vrf = self.get_vrf_by_name(name=vrf_name)
            vrf.rd = val
            return True

        # state is enabled or disabled
        sub_oid = oid_in_branch(mplsL3VpnVrfOperStatus, oid)
        if sub_oid:
            vrf_name = self._get_string_from_oid_index(oid_index=sub_oid)
            dprint(f"  VRF State for'{vrf_name}'")
            vrf = self.get_vrf_by_name(name=vrf_name)
            # set the state, active=True
            if int(val) == MPLS_VRF_STATE_ENABLED:
                vrf.state = True
            else:
                vrf.state = False
            return True

        # number of active interfaces in this VRF
        sub_oid = oid_in_branch(mplsL3VpnVrfActiveInterfaces, oid)
        if sub_oid:
            vrf_name = self._get_string_from_oid_index(oid_index=sub_oid)
            dprint(f"  VRF Active count for'{vrf_name}'")
            vrf = self.get_vrf_by_name(name=vrf_name)
            vrf.active_interfaces = int(val)
            return True

        # we did not parse:
        return False

    def _parse_mibs_mpls_vrf_members(self, oid: str, val: str) -> bool:
        """
        Parse standard VRF interface membership entries from MPLS-L3VPN-STD-MIB.
        This gets added to Interface().vrfs

        Params:
            oid (str): the SNMP OID to parse
            val (str): the value of the SNMP OID we are parsing

        Returns:
            (boolean): True if we parse the OID, False if not.
        """
        dprint(f"SnmpConnector._parse_mibs_mpls_vrf_members() {oid!s}")

        # find ifIndex entries that are part of a VRF.
        sub_oid = oid_in_branch(mplsL3VpnIfVpnClassification, oid)
        if sub_oid:
            # sub-oid is <vrf-name-as-oid-encoded>.<if_index>
            # for now we dont care about "val"
            # we cheat, we know last number is ifIndex:
            if_index = sub_oid.split(".")[-1]
            vrf_name = self._get_string_from_oid_index(oid_index=sub_oid)
            dprint(f"  mplsL3VpnIfVpnClassification: vrf '{vrf_name}' interface index {if_index} = {val}")
            iface = self.get_interface_by_key(key=str(if_index))
            if iface:
                dprint(f"    interface '{iface.name}'")
                # add to the list of interfaces for this vrf
                if iface.name not in self.vrfs[vrf_name].interfaces:
                    self.vrfs[vrf_name].interfaces.append(iface.name)
                # assing this vrf name to the interface:
                iface.vrf_name = vrf_name
                # see if this is a routed "vlan-interface" to assign VRF to vlan
                vlan_id = get_vlan_id_from_l3_interface(iface)
                if vlan_id > 0:
                    dprint("    Vlan ID {vlan_id} is part of vrf '{vrf_name}'")
                    vlan = self.get_vlan_by_id(vlan_id=vlan_id)
                    vlan.vrf = vrf_name
            return True

        sub_oid = oid_in_branch(mplsL3VpnIfVpnRouteDistProtocol, oid)
        if sub_oid:
            # sub-oid is <vrf-name-as-oid-encoded>.<if_index>
            # for now we dont care about "val"
            # we cheat, we know last number is ifIndex:
            if_index = sub_oid.split(".")[-1]
            vrf_name = self._get_string_from_oid_index(oid_index=sub_oid)
            dprint(f"  mplsL3VpnIfVpnRouteDistProtocol: vrf '{vrf_name}' interface index {if_index} = {val}")
            iface = self.get_interface_by_key(key=str(if_index))
            if iface:
                dprint(f"    interface '{iface.name}'")
                # add to the list of interfaces for this vrf
                if iface.name not in self.vrfs[vrf_name].interfaces:
                    self.vrfs[vrf_name].interfaces[iface.name] = True
                # assing this vrf name to the interface:
                iface.vrf_name = vrf_name
                # see if this is a routed "vlan-interface" to assign VRF to vlan
                vlan_id = get_vlan_id_from_l3_interface(iface)
                if vlan_id > 0:
                    dprint("    Vlan ID {vlan_id} is part of vrf '{vrf_name}'")
                    vlan = self.get_vlan_by_id(vlan_id=vlan_id)
                    vlan.vrf = vrf_name
            return True

        # we did not parse:
        return False


    def _parse_mibs_ieee_dot1x(self, oid: str, val: str) -> bool:
        """
        parse the IEEE8021-PAE-MIB for ports configured for 802.1x authentication.
        """
        dprint("_parse_mibs_ieee_dot1x()")

        sub_oid = oid_in_branch(mib_branch=dot1xAuthAuthControlledPortControl, oid=oid)
        # only interesting if state is AUTO:
        if sub_oid and int(val) == DOT1X_AUTO:       
            dprint("DOT1X_AUTO found!")

    #################################################################
    #                                                               #
    # Data handler functions, called by MIB parser functions above. #
    #                                                               #
    #################################################################

    def _add_vlan_to_interface_by_port_id(self, port_id: int, vlan_id: int):
        """
        Add a given vlan to the interface identified by the dot1d bridge port id
        """
        dprint(f"_add_vlan_to_interface_by_port_id() port id {port_id} vlan {vlan_id}")

        # get the interface index first:
        if_index = self._get_if_index_from_port_id(port_id)
        if if_index in self.interfaces:
            if self.interfaces[if_index].untagged_vlan == vlan_id:
                dprint("  Already set as untagged!")
                # interface already has this untagged vlan, not adding
                return True

            # only add vlan once, and only if defined!
            if vlan_id in self.vlans:
                if vlan_id not in self.interfaces[if_index].vlans:
                    dprint("  Add as tagged!")
                    self.interfaces[if_index].vlans.append(vlan_id)
                    self.interfaces[if_index].is_tagged = True
                else:
                    dprint("  Already set as tagged!")
            else:  # should not happen
                dprint("  INVALID vlan!")
            return True

        # should not happen:
        dprint(f"  Invalid ifIndex {if_index} - ignoring.")
        return False

    def _add_untagged_vlan_to_interface_by_port_id(self, port_id: int, vlan_id: int) -> bool:
        """Add a given vlan as untagged to the interface identified by the dot1d bridge port id
        This is called when parsing dot1qVlanStaticUntaggedPorts and dot1qVlanCurrentUntaggedPorts
        Note this similar (identical ?) to the untagged vlan found from reading dot1qPvid

        If interface.untagged_vlan is already set, and the same, we don't do anything.
        If not set (ie = -1), we set. If set, and not the same as read here, we don't change,
        and set a warning!

        Args:
            port_id (int):  the (switch) port_id that maps to the interface ifIndex.
            vlan_id (int):  the vlan ID.

        Returns:
            (boo): True on success, False on error/failure, and will set self.error()
        """
        dprint(f"SnmpConnector()._add_untagged_vlan_to_interface_by_port_id() port id {port_id} vlan {vlan_id}")

        # get the interface index first:
        if_index = self._get_if_index_from_port_id(port_id)
        if if_index in self.interfaces:
            interface = self.interfaces[if_index]
            if interface.untagged_vlan < 1:
                dprint("   PVID was < 1, now set!")
                self.interfaces[if_index].untagged_vlan = vlan_id
                return True

            if interface.untagged_vlan == vlan_id:
                dprint("   PVID already set!")
                # interface already has this untagged vlan, not adding
                return True

            # this case should not happen, but we see this on some Aruba AOS-CX switches...
            # Not sure how to handle this, for now just add a log entry...
            warning = (
                f"{interface.name}: PVID is {interface.untagged_vlan}, untagged vlan bitmap would set vlan {vlan_id}"
            )
            dprint(f"   WARNING on {warning}!")
            # self.add_warning(warning=warning)
            self.add_log(
                description=warning,
                type=LOG_TYPE_WARNING,
                action=LOG_VIEW_INTERFACE,
            )
            # we are NOT going to set the untagged vlan!
            # self.interfaces[if_index].untagged_vlan = vlan_id

            return True
        dprint(f"if_index '{if_index}' not found!")
        return False

    def _get_if_index_from_port_id(self, port_id: int) -> str:
        """
        Return the ifIndex from the Q-Bridge port_id. This assumes we have walked
        the Q-Bridge mib that maps bridge port id to interfaceId.

        params:
            port_id (str): the string integer port-id associated with an interface,
                           as mapped via q-bridge port-to-if-index!

        returns:
            (str): the string representation of the interface index for this Q-Bridge port.
        """
        dprint(f"_get_if_index_from_port_id(port_id={port_id} ({type(port_id)})")
        port_id = int(port_id)  # make sure we have the proper type!
        # if len(self.qbridge_port_to_if_index) > 0 and port_id in self.qbridge_port_to_if_index:
        if port_id in self.qbridge_port_to_if_index:
            dprint(f"  Found if_index = {self.qbridge_port_to_if_index[port_id]}")
            return self.qbridge_port_to_if_index[port_id]

        # we did not find the Q-BRIDGE mib. port_id = ifIndex !
        dprint("  port_id NOT FOUND, returning port_id as if_index")
        return str(port_id)  # if_index is the interface key as string!

    def _get_port_id_from_if_index(self, if_index: str) -> int:
        """
        Return the bridge PortId for the given interface index. This assumes we have walked
        the Q-Bridge mib that maps bridge port id to interfaceId.

        params:
            if_index (str): the index for an interface.

        returns:
            (str): the string representation of theQ-Bridge port id for this interface index.
        """
        if_index = str(if_index)
        if if_index in self.interfaces and len(self.qbridge_port_to_if_index) > 0:
            for port_id, index in self.qbridge_port_to_if_index.items():
                if if_index == index:
                    return port_id
        # we did not find the Q-BRIDGE mib. or could not find if_index,
        # return if_index as port_id !
        return int(if_index)  # port_id is integer!

    def _get_port_id_from_interface(self, interface: Interface) -> int:
        """
        Return the bridge PortId for the given interface object. This assumes we have walked
        the Q-Bridge mib that maps bridge port id to interfaceId.

        params:
            interface (Interface): a valid Interface for this device.

        returns:
            (int): the Q-Bridge port_id for this interface.
        """
        if interface.port_id != -1:
            return interface.port_id

        # we did not find the Q-BRIDGE mib. port_id = ifIndex !
        return int(interface.index)  # port_id is integer!

    def _get_sys_uptime(self) -> None:
        """
        Get the current sysUpTime timetick for the device.
        """
        self.get(sysUpTime, parser=self._parse_mibs_system)
        # sysUpTime is ticks in 1/100th of second since boot
        self.sys_uptime_timestamp = time.time()

    def _map_poe_port_entries_to_interface(self) -> None:
        """
        This function maps the "pethPsePortEntry" indices that are stored in self.poe_port_entries{}
        to interface ifIndex values, so we can store them with the interface and display as needed.
        In general, you can generate the interface ending "x/y" from the index by substituting "." for "/"
        E.g. "5.12" from the index becomes "5/12", and you then search for an interface with matching ending
        e.g. GigabitEthernet5/12
        """
        for port_entry in self.poe_port_entries.values():
            end = port_entry.index.replace(".", "/")
            count = len(end)
            for iface in self.interfaces.values():
                if iface.name[-count:] == end:
                    iface.poe_entry = port_entry
                    break

    def _get_string_from_oid_index(self, oid_index: str) -> str:
        """Get the "string name as index" from a MIB table element.
        This is used as 'index' for a number of MIB table entries.
        First digit is length, the rest the ascii representation of the name.
        eg. "4.78.97.109.101", is the 4-character string "Name" (N=78, a=97, m=109, e=101)

        Note: there are instances where this 'oid string' is followed by more oid numbers
        (e.g. in Vrf Interface membership) so we check the length,
        and break out when that number of chracters is found!

        Args:
            oid_index (str): represents the "oid index" to decode.

        Returns:
            (str): value of the decoded string, or ""
        """
        dprint(f"_get_string_from_oid_index('{oid_index}')")
        value = ""
        try:
            chars = oid_index.split(".")
            length = int(chars.pop(0))  # remove length entry
            dprint(f"  String size: {length}")
            for char in chars:
                value += chr(int(char))  # add the character represented by the ascii number.
                if len(value) == length:
                    dprint(f"  Max size found, string = '{value}'")
                    break
        except Exception as err:
            self.add_log(
                description=f"Error decoding string for oid index '{oid_index}': {err}",
                action=LOG_SNMP_ERROR,
                type=LOG_TYPE_ERROR,
            )
            value = ""  # reset to default, just in case
        return value

    def _find_ethernet_address(self, eth_address):
        """Search for an ethernet address on all interface. Return EthernetAddress() if found.

        Args:
            eth_address (str): the ethernet address to search for.

        Returns:
            EthernetAddress(): the object of the found address, if any
        """
        dprint(f"_find_ethernet_address() for '{eth_address}'")
        for iface in self.interfaces.values():
            if eth_address in iface.eth:
                dprint(f"  Found on interface '{iface.name}'")
                return iface.eth[eth_address]
        return None

    ###########################################
    #                                         #
    # "Public" set / change interface methods #
    #                                         #
    ###########################################

    def set_interface_admin_status(self, interface: Interface, new_state: bool) -> bool:
        """
        Set the interface to the requested state (up or down)

        Args:
            interface = Interface() object for the requested port
            new_state = True / False  (enabled/disabled)

        Returns:
            return True on success, False on error and set self.error variables

        """
        if not interface:
            self.error = Error(status=True, description="set_interface_admin_status(): Invalid interface (not set)!")
            return False

        dprint(f"SnmpConnector.set_interface_admin_status(interface={interface.name}, state={new_state})")

        # make sure we cast the proper type here! Ie this needs an Integer()
        status_int = IF_OPER_STATUS_UP if new_state else IF_OPER_STATUS_DOWN
        if self.set(
            oid=f"{ifAdminStatus}.{interface.index}", value=status_int, snmp_type="i", parser=self._parse_mibs_if_table
        ):
            super().set_interface_admin_status(interface=interface, new_state=new_state)
            return True
        return False

    def set_interface_poe_status(self, interface: Interface, new_state: int) -> bool:
        """
        Set the interface Power-over-Ethernet state as given

        Args:
            interface = Interface() object for the requested port
            new_state = POE_PORT_ADMIN_ENABLED or POE_PORT_ADMIN_DISABLED

        Returns:
            return True on success, False on error and set self.error variables
        """
        if not interface:
            self.error = Error(status=True, description="set_interface_poe_status(): Invalid interface (not set)!")
            return False

        dprint(f"SnmpConnector.set_interface_poe_status(interface={interface.name}, state={new_state})")

        # the PoE index is kept in the iface.poe_entry
        if not interface.poe_entry:
            self.error = Error(status=True, description="set_interface_poe_status(): interface has no poe_entry!")
            return False
        # proper status value?
        # if new_state != POE_PORT_ADMIN_ENABLED and new_state != POE_PORT_ADMIN_DISABLED:
        if new_state not in (POE_PORT_ADMIN_ENABLED, POE_PORT_ADMIN_DISABLED):
            self.error = Error(status=True, description=f"set_interface_poe_status(): Invalid status: {new_state}")
            return False

        # make sure we cast the proper type here! Ie this needs an Integer()
        if self.set(
            oid=f"{pethPsePortAdminEnable}.{interface.poe_entry.index}",
            value=new_state,
            snmp_type="i",
            parser=self._parse_mibs_poe_port,
        ):
            super().set_interface_poe_status(interface=interface, new_state=new_state)
            return True
        return False

    def set_interface_description(self, interface: Interface, description: str) -> bool:
        """
        Set a description on an interface.
        return True on success, False on error and set self.error variables
        """
        if not interface:
            self.error = Error(status=True, description="set_interface_description(): Invalid interface (not set)!")
            return False

        dprint(f"SnmpConnector.set_interface_description(interface={interface.name}, descr='{description}')")

        # make sure we cast the proper type here! I.e. this needs an string
        if self.set(
            oid=f"{ifAlias}.{interface.index}",
            value=description,
            snmp_type="s",
            parser=self._parse_mibs_if_x_table,
        ):
            super().set_interface_description(interface=interface, description=description)
            return True
        return False

    def set_interface_untagged_vlan(self, interface: Interface, new_vlan_id: int) -> bool:
        """
        Change the VLAN via the Q-BRIDGE MIB (ie generic)
        return True on success, False on error and set self.error variables
        """
        if not interface:
            self.error = Error(status=True, description="set_interface_untagged_vlan(): Invalid interface (not set)!")
            return False

        dprint(f"SnmpConnector.set_interface_untagged_vlan(interface={interface.name}, vlan={new_vlan_id})")

        # now check the Q-Bridge PortID
        if interface.port_id < 0:
            dprint(f"  Invalid interface.port_id ({interface.port_id}), returning False")
            return False
        dprint("   valid interface and port_id")
        old_vlan_id = interface.untagged_vlan
        # set this switch port on the new vlan:
        # Q-BIRDGE mib: VlanIndex = Unsigned32
        dprint("Setting NEW VLAN on port")
        if not self.set(
            oid=f"{dot1qPvid}.{interface.port_id}",
            value=int(new_vlan_id),
            snmp_type="u",
            parser=self._parse_mibs_vlan_dot1q_pvid,
        ):
            return False

        # some switches need a little "settling time" here (value is in seconds)
        time.sleep(0.5)

        # should this be using "dot1qVlanCurrentEgressPorts" ?
        #        old_vlan_portlist = PortList()
        #        # old_vlan_portlist.from_unicode(snmpval.value)    # EzSnmp v1
        #        old_vlan_portlist.from_decimal(snmpval.value)      # EzSnmp v2
        #        dprint(f"OLD VLAN Static Egress Ports = {old_vlan_portlist.to_hex_string()}")
        #
        #        # dot1qVlanCurrentEgressPorts Read-Only field! .0. is timestamp.
        #        (error_status, snmpval) = self.get(f"{dot1qVlanCurrentEgressPorts}.0.{old_vlan_id}")

        # Remove port from list of ports on old vlan,
        # i.e. read current Egress PortList bitmap first:
        dprint("Reading egress ports:")
        error_status, snmpval = self.get(f"{dot1qVlanStaticEgressPorts}.{old_vlan_id}")
        if error_status:
            # Hmm, not sure what to do
            dprint("  ERROR: reading egress ports!")
            return False

        # now calculate new bitmap by removing this switch port
        old_vlan_portlist = PortList()
        # old_vlan_portlist.from_unicode(snmpval.value)     # EzSNmp v1
        old_vlan_portlist.from_hexadecimal(snmpval.value)  # EzSnmp v2
        dprint(f"OLD VLAN Current Egress Ports = {old_vlan_portlist.to_hex_string()}")

        # unset bit for port, i.e. remove from active portlist on vlan:
        old_vlan_portlist[interface.port_id] = 0

        dprint(
            f"Updating OLD VLAN Current Egress Ports with removed port {interface.port_id}, now  = {old_vlan_portlist.to_hex_string()}"
        )

        # now send update to switch:
        # use PySNMP to do this work:
        octet_string = OctetString(hexValue=old_vlan_portlist.to_hex_string())
        try:
            pysnmp = pysnmpHelper(self.switch)
        except Exception as err:
            self.error.status = True
            self.error.description = "Error getting snmp connection object (pysnmpHelper())"
            self.error.details = f"Caught Error: {err!r} ({type(err)!s})\n{traceback.format_exc()}"
            dprint("SnmpConnector.set_interface_untagged_vlan() -> False from pysnmpHelper()")
            return False
        if not pysnmp.set(f"{dot1qVlanStaticEgressPorts}.{old_vlan_id}", octet_string):
            self.error.status = True
            self.error.description += "\nError in setting port (dot1qVlanStaticEgressPorts)"
            # copy over the error details from the call:
            self.error.details = pysnmp.error.details
            dprint("SnmpConnector.set_interface_untagged_vlan() -> False from pysnmp.set(dot1qVlanStaticEgressPorts)")
            return False

        # and re-read the dot1qVlanCurrentEgressPorts, all ports
        # tagged/untagged on the old and new vlan
        # note the 0 to hopefully deactivate time filter!
        dprint("Get OLD VLAN Current Egress Ports")
        error_status, snmpval = self.get(
            f"{dot1qVlanCurrentEgressPorts}.0.{old_vlan_id}", parser=self._parse_mibs_vlan_current_egress_ports
        )
        dprint("Get NEW VLAN Current Egress Ports")
        error_status, snmpval = self.get(
            f"{dot1qVlanCurrentEgressPorts}.0.{new_vlan_id}", parser=self._parse_mibs_vlan_current_egress_ports
        )
        interface.untagged_vlan = new_vlan_id
        dprint("SnmpConnector.set_interface_untagged_vlan() -> True")
        return True

    # def set_interface_tagged_vlans(
    #     self, interface: Interface, tagged_vlans: list[int], allow_all: bool = False
    # ) -> bool:
    #     """
    #     Set the tagged vlans on an interface. This uses the standard Q-Bridge MIB
    #     to set vlan egress ports with dot1qVlanStaticEgressPorts.<vlan-id>

    #     Note: this will ALSO set the pvid/untagged-vlan of an interface as tagged
    #           if this is in the list of allowed tagged vlans!

    #           Some devices cannot handle this (e.g. Aruba switches), others appear to need this for
    #           the pvid vlan to work properly (e.g. Comware)

    #           It is up to the caller (driver) to remove the pvid vlan from tagged-vlans is this is problematic!

    #     Args:
    #         interface = Interface() object for the requested port
    #         tagged_vlans = a List() of integer vlan id's that should be allowed as 802.1q tagged vlans.
    #         allow_all = boolean indicating if all vlans should be allow (True), or just the given list (False)

    #     Returns:
    #         True on success, False on error and set self.error variables
    #     """
    #     dprint(
    #         f"SnmpConnector.set_interface_tagged_vlans() for {interface.name} to tagged {tagged_vlans}, allow_all={allow_all}"
    #     )

    #     #
    #     # get snmp helper to handle bitmapping
    #     #
    #     try:
    #         pysnmp = pysnmpHelper(self.switch)
    #     except Exception as err:
    #         dprint(f"ERROR getting pysnmpHelper(): {err}")
    #         self.error.status = True
    #         self.error.description = "Error getting snmp connection object (pysnmpHelper())"
    #         self.error.details = f"Caught Error: {repr(err)} ({str(type(err))})\n{traceback.format_exc()}"
    #         return False

    #     try:
    #         for vlan_id in self.vlans:
    #             dprint(f"Checking vlan {vlan_id}")

    #             # Since we don't deal with dynamic vlans, we read and write the static port bitmap for each vlan!
    #             # Note some implementations read vlan member ports from dot1qVlanCurrentEgressPorts bitmap,
    #             # but this appears to result in errors for vlan 1 port membership when writing back the modified
    #             # bitmap. In our testing, using dot1qVlanStaticEgressPorts vlan port bitmap does not!

    #             # read the static ports active on this vlan.
    #             error_status, snmpval = self.get(f"{dot1qVlanStaticEgressPorts}.{vlan_id}")
    #             if error_status:
    #                 raise Exception(f"IGNORING Error reading dot1qVlanStaticEgressPorts.{vlan_id}")
    #             vlan_port_bitmap = PortList()
    #             # vlan_port_bitmap.from_unicode(snmpval.value)    # for EzSnmp v1
    #             vlan_port_bitmap.from_hexadecimal(snmpval.value)  # for EzSnmp v2
    #             dprint(f"  Static Egress Ports = {vlan_port_bitmap.to_hex_string()}")

    #             # # read all the static and dynamic ports active on this vlan.
    #             # # Note 0 is some kind of 'time filter'...
    #             # (error_status, snmpval) = self.get(f"{dot1qVlanCurrentEgressPorts}.0.{vlan_id}", parser=False)
    #             # if error_status:
    #             #     raise Exception(f"Error reading dot1qVlanCurrentEgressPorts.{vlan_id}")
    #             # vlan_port_bitmap = PortList()
    #             # # vlan_port_bitmap.from_unicode(snmpval.value)      # for EzSnmp v1
    #             # vlan_port_bitmap.from_hexadecimal(snmpval.value)  # for EzSnmp v1
    #             # dprint(f"  Current Egress Ports = {vlan_port_bitmap.to_hex_string()}")

    #             # now check the status of this port (interface.port_id) on this vlan:
    #             active = vlan_port_bitmap[interface.port_id]

    #             # do we need this vlan as 802.1q-tagged ?
    #             if allow_all or vlan_id in tagged_vlans:
    #                 dprint("  TRUNK ADD!")
    #                 desired = 1
    #             else:
    #                 dprint("  TRUNK REMOVE!")
    #                 desired = 0

    #             dprint(f"  Port active={active}, desired={desired}")

    #             if active != desired:
    #                 dprint("  VLAN PORT CHANGE NEEDED!")
    #                 # set of clear the bit for this port!
    #                 vlan_port_bitmap[interface.port_id] = desired
    #                 dprint(f"  NEW Egress Ports = {vlan_port_bitmap.to_hex_string()}")
    #                 # and write it back to the vlan bitmap! We use PySNMP to do this work
    #                 octet_string = OctetString(hexValue=vlan_port_bitmap.to_hex_string())
    #                 if not pysnmp.set(f"{dot1qVlanStaticEgressPorts}.{vlan_id}", octet_string):
    #                     self.error.status = True
    #                     self.error.description = f"Error setting port tagged vlan {vlan_id}"
    #                     # copy over the error details from the call:
    #                     self.error.details = pysnmp.error.details
    #                     dprint(f"ERROR setting port tagged vlan {vlan_id} using dot1qVlanStaticEgressPorts")
    #                     return False
    #                 dprint("  CHANGE OK!\n-----")
    #             else:
    #                 dprint("  NO CHANGE NEEDED!\n-----")

    #         # all vlans seem OK!
    #         return True

    #     except Exception as err:
    #         self.error.status = True
    #         self.error.description = "Error adding vlans to trunk! Interface is now in UNKNOWN state!"
    #         self.error.details = format(err)
    #         return False

    def set_interface_vlans(
        self, interface: Interface, untagged_vlan: int, tagged_vlans: list[int], allow_all: bool = False
    ) -> bool:
        """
        Set the interface to the untagged and tagged vlans.

        Args:
            interface = Interface() object for the requested port
            untagged_vlan = an integer with the requested untagged vlan
            tagged_vlans = a List() of integer vlan id's that should be allowed as 802.1q tagged vlans.
            allow_all = boolean indicating if all vlans should be allow (True), or just the given list (False)

        Returns:
            True on success, False on error and set self.error variables

        Note: this will ALSO set the pvid/untagged-vlan as tagged if this
              is in the list of allowed tagged vlans!
              Some devices cannot handle this (e.g. Aruba switches)
              some appear to need this for the pvid vlan to work
              properly (e.g. Comware)
              It is up to the caller (driver) to remove the pvid
              vlan from tagged-vlans is this is problematic!
        """
        if not interface:
            self.error = Error(status=True, description="set_interface_vlans(): Invalid interface (not set)!")
            return False

        dprint(
            f"SnmpConnector.set_interface_vlans() for {interface.name} to untagged {untagged_vlan}, tagged {tagged_vlans}, allow_all={allow_all}"
        )

        #
        # get snmp helper to handle bitmapping
        #
        try:
            pysnmp = pysnmpHelper(self.switch)
        except Exception as err:
            dprint(f"ERROR getting pysnmpHelper(): {err}")
            self.error.status = True
            self.error.description = "Error getting snmp connection object (pysnmpHelper())"
            self.error.details = f"Caught Error: {err!r} ({type(err)!s})\n{traceback.format_exc()}"
            return False

        #################################
        # STEP 1:                       #
        # set port untagged vlan (pvid) #
        #################################

        if untagged_vlan != interface.untagged_vlan:
            dprint(f"---\nPVID CHANGE: new vlan {untagged_vlan} (was {interface.untagged_vlan})")
            try:

                old_vlan_id = interface.untagged_vlan
                # set this switch port on the new vlan:
                # Q-BIRDGE mib: VlanIndex = Unsigned32
                if not self.set(
                    oid=f"{dot1qPvid}.{interface.port_id}",
                    value=int(untagged_vlan),
                    snmp_type="u",
                    parser=self._parse_mibs_vlan_dot1q_pvid,
                ):
                    # self.error already set!
                    return False

                # now clear port from OLD vlan from egress port list

                # some switches need a little "settling time" here (value is in seconds)
                time.sleep(0.5)

                # Remove port from list of ports on old vlan,
                # i.e. read current Egress PortList bitmap first:
                dprint("Reading egress ports:")
                error_status, snmpval = self.get(f"{dot1qVlanStaticEgressPorts}.{old_vlan_id}")
                if error_status:
                    # Hmm, not sure what to do
                    dprint("  ERROR: reading egress ports!")
                    return False

                # now calculate new bitmap by removing this switch port
                old_vlan_portlist = PortList()
                # old_vlan_portlist.from_unicode(snmpval.value)     # EzSnmp v1
                old_vlan_portlist.from_hexadecimal(snmpval.value)  # EzSnmp v2
                dprint(f"OLD VLAN Current Egress Ports = {old_vlan_portlist.to_hex_string()}")

                # unset bit for port, i.e. remove from active portlist on vlan:
                old_vlan_portlist[interface.port_id] = 0

                dprint(
                    f"Updating OLD VLAN Current Egress Ports with removed port {interface.port_id}, now  = {old_vlan_portlist.to_hex_string()}"
                )

                # now send update to switch, use PySNMP to do this work
                octet_string = OctetString(hexValue=old_vlan_portlist.to_hex_string())
                if not pysnmp.set(f"{dot1qVlanStaticEgressPorts}.{old_vlan_id}", octet_string):
                    self.error.status = True
                    self.error.description += "\nError in setting port (dot1qVlanStaticEgressPorts)"
                    # copy over the error details from the call:
                    self.error.details = pysnmp.error.details
                    dprint("ERROR removing port from OLD vlan! -> False from pysnmp.set(dot1qVlanStaticEgressPorts)")
                    return False

                dprint("PVID SET OK!")

            except Exception as err:
                self.error.status = True
                self.error.description = "Error setting untagged (pvid) vlan!"
                self.error.details = format(err)
                return False

        ###############################################################
        # STEP 2:                                                     #
        # set all port tagged vlans, and remove port non-tagged vlans #
        #                                                             #
        # Note: this will ALSO set the pvid/untagged-vlan if this     #
        #       is in the list of allowed tagged vlans!               #
        #       Some devices cannot handle this (e.g. Aruba switches) #
        #       some appear to need this for the pvid vlan to work    #
        #       properly (e.g. Comware)                               #
        #       It is up to the caller (driver) to remove the pvid    #
        #       vlan from tagged-vlans is this is problematic!        #
        ###############################################################

        try:
            for vlan_id in self.vlans:
                dprint(f"---\nChecking vlan {vlan_id}")

                # Since we don't deal with dynamic vlans, we read and write the static port bitmap for each vlan!
                # Note some implementations read vlan member ports from dot1qVlanCurrentEgressPorts bitmap,
                # but this appears to result in errors for vlan 1 port membership when writing back the modified
                # bitmap. In our testing, using dot1qVlanStaticEgressPorts vlan port bitmap does not!

                # read the static ports active on this vlan.
                error_status, snmpval = self.get(f"{dot1qVlanStaticEgressPorts}.{vlan_id}")
                if error_status:
                    raise Exception(f"IGNORING Error reading dot1qVlanStaticEgressPorts.{vlan_id}")
                vlan_port_bitmap = PortList()
                # vlan_port_bitmap.from_unicode(snmpval.value)    # EzSnmp v1
                vlan_port_bitmap.from_hexadecimal(snmpval.value)  # EzSnmp v2
                dprint(f"  Static Egress Ports = {vlan_port_bitmap.to_hex_string()}")

                # # read all the static and dynamic ports active on this vlan.
                # # Note 0 is some kind of 'time filter'...
                # (error_status, snmpval) = self.get(f"{dot1qVlanCurrentEgressPorts}.0.{vlan_id}")
                # if error_status:
                #     raise Exception(f"Error reading dot1qVlanCurrentEgressPorts.{vlan_id}")
                # vlan_port_bitmap = PortList()
                # # vlan_port_bitmap.from_unicode(snmpval.value)    # EzSnmp v1
                # vlan_port_bitmap.from_hexadecimal(snmpval.value)      # EzSnmp v2
                # dprint(f"  Current Egress Ports = {vlan_port_bitmap.to_hex_string()}")

                # now check the status of this port (interface.port_id) on this vlan:
                active = vlan_port_bitmap[interface.port_id]

                # do we need this vlan as 802.1q-tagged ?
                if allow_all or vlan_id in tagged_vlans:
                    dprint("  TRUNK ADD!")
                    desired = 1
                else:
                    dprint("  TRUNK REMOVE!")
                    desired = 0

                dprint(f"  Port active={active}, desired={desired}")

                if active != desired:
                    if not desired and vlan_id == untagged_vlan:
                        # this is the PVID, we are NOT going to remove this from dot1qVlanStaticEgressPorts
                        # as this is required for dot1qPvid to function!
                        dprint("  VLAN = Pvid, and active, NOT REMOVING!")
                        continue
                    dprint("  VLAN PORT CHANGE NEEDED!")
                    # set of clear the bit for this port!
                    vlan_port_bitmap[interface.port_id] = desired
                    dprint(f"  NEW Egress Ports = {vlan_port_bitmap.to_hex_string()}")
                    # and write it back to the vlan bitmap! We use PySNMP to do this work
                    octet_string = OctetString(hexValue=vlan_port_bitmap.to_hex_string())
                    if not pysnmp.set(f"{dot1qVlanStaticEgressPorts}.{vlan_id}", octet_string):
                        self.error.status = True
                        self.error.description = f"Error setting port tagged vlan {vlan_id}"
                        # copy over the error details from the call:
                        self.error.details = pysnmp.error.details
                        dprint(f"ERROR setting port tagged vlan {vlan_id} using dot1qVlanStaticEgressPorts")
                        return False
                    dprint("  CHANGE OK!")
                else:
                    dprint("  NO CHANGE NEEDED!")

        except Exception as err:
            self.error.status = True
            self.error.description = "Error adding vlans to trunk! Interface is now in UNKNOWN state!"
            self.error.details = format(err)
            return False

        # all OK, now do the book keeping
        dprint("---\nCalling Bookkeeping...")
        super().set_interface_vlans(
            interface=interface, untagged_vlan=untagged_vlan, tagged_vlans=tagged_vlans, allow_all=allow_all
        )

        return True

    ###########################################################
    #                                                         #
    # These vlan create/edit/delete fucntions are implemented #
    # using the standard SNMP Q-BRIDGE mib.                   #
    # for IEEE-BRIDGE mib, we need different functions...     #
    #                                                         #
    ###########################################################

    def vlan_create(self, vlan_id: int, vlan_name: str) -> bool:
        """
        Create a new vlan on this device. Upon success, this then needs to call the base class for book keeping!

        Note: this uses SNMP dot1qVlanStaticRowStatus set to createAndGo(4). This should work on most devices
        that implement the Q-Bridge MIB. However, some devices may need to set createAndWait(5). If your device
        needs a different sequency, please override this function in your device driver!

        Args:
            vlan_id (int): the vlan id
            vlan_name (str): the name of the vlan

        Returns:
            True on success, False on error and set self.error variables.
        """

        # this is atomic multi-set action. Full tuples with (OID, value, type) calling ezsnmp:
        oid1 = (f"{dot1qVlanStaticRowStatus}.{vlan_id}", vlan_createAndGo, "i")
        oid2 = (f"{dot1qVlanStaticName}.{vlan_id}", vlan_name, "s")
        if not self.set_multiple(oid_values=[oid1, oid2]):
            # we leave self.error.details as is!
            return False
        # all OK, now do the book keeping
        Connector.vlan_create(self=self, vlan_id=vlan_id, vlan_name=vlan_name)
        return True

    def vlan_edit(self, vlan_id: int, vlan_name: str) -> bool:
        """
        Edit the vlan name. Upon success, this then needs to call the base class for book keeping!

        Args:
            vlan_id (int): the vlan id to edit
            vlan_name (str): the new name of the vlan

        Returns:
            True on success, False on error and set self.error variables.
        """

        # this is atomic multi-set action. Full tuples with (OID, value, type) calling ezsnmp:
        oid1 = (f"{dot1qVlanStaticName}.{vlan_id}", vlan_name, "s")
        if not self.set_multiple(oid_values=[oid1]):
            # we leave self.error.details as is!
            return False
        # all OK, now do the book keeping
        Connector.vlan_edit(self=self, vlan_id=vlan_id, vlan_name=vlan_name)
        return True

    def vlan_delete(self, vlan_id: int) -> bool:
        """
        Deletel the vlan. Upon success, this then needs to call the base class for book keeping!

        Args:
            vlan_id (int): the vlan id to edit

        Returns:
            True on success, False on error and set self.error variables.
        """

        # this is atomic multi-set action. Full tuples with (OID, value, type) calling ezsnmp:
        oid1 = (f"{dot1qVlanStaticRowStatus}.{vlan_id}", vlan_destroy, "i")
        if not self.set_multiple(oid_values=[oid1]):
            # we leave self.error.details as is!
            return False
        # all OK, now do the book keeping
        Connector.vlan_delete(self=self, vlan_id=vlan_id)
        return True


# --- End of SnmpConnector() ---


class SnmpProbeConnector(SnmpConnector):
    """
    This class implements a SNMP Probing connector.
    Here we can implement whatever specifics we need to probe devices to find out what vendor/type they are.
    """

    def get_system_oid(self) -> str:
        """Read the SNMP System OID object. Return as string.

        Return:
            (str): string representing the SNMP system OID

        Exceptions:
            If we cannot read the OID, throw generic exception.
        """
        dprint("get_system_oid()")
        error_status, retval = self.get(oid=sysObjectID, parser=self._parse_mibs_system)
        if error_status:
            self.add_log(description=self.error.details, type=LOG_TYPE_ERROR, action=LOG_SNMP_ERROR)
            raise Exception(f"Error getting System OID: {self.error.details}")
        dprint(f"  System OID={retval.value}")
        return retval.value


# --- End of SnmpProbeConnector() --

#
# Additional support functions
#


def oid_in_branch(mib_branch: str, oid: str) -> bool | str:
    """
    Check if a given OID is in the branch, if so, return the 'ending' portion after the mib_branch
    E.g. in many cases, the oid end is the 'ifIndex' or vlan_id, or such.
    mib_branch should contain starting DOT (ezsnmp returns the OID with starting dot), but NOT trailing dot !!!
    """
    # dprint(f"oid_in_branch() checking branch {mib_branch}, oid = {oid}")
    if not isinstance(oid, str):
        dprint("Error: oid not string value")
        return False
    mib_branch += "."  # make sure the OID branch terminates with a . for the next series of data
    oid_len = len(oid)
    branch_len = len(mib_branch)
    if oid_len > branch_len and oid[:branch_len] == mib_branch:  # need to check for trailing .
        return oid[branch_len:]  # get data past the "root" oid + the period (+1)
    return False


def get_switch_enterprise_info(system_oid: str) -> str:
    """
    Return the Enterprise name from the Object ID given
    """
    sub_oid = oid_in_branch(enterprises, system_oid)
    if sub_oid:
        parts = sub_oid.split(".", 1)  # 1 means one split, two elements!
        enterprise_id = int(parts[0])
        # here we go:
        if enterprise_id in enterprise_id_info:
            return enterprise_id_info[enterprise_id]
        return f"Unknown ({enterprise_id})"

    # sub oid, ie enterprise data, not found!
    return "Not found"
