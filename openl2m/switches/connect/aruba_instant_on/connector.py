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
import datetime
import re
import urllib.parse

# This is a custom Aruba Instant-On REST connector based on https://github.com/melle/aruba1830cli
# and the api endpoint in https://github.com/melle/aruba1830cli/blob/main/ARUBA_1830_API_REFERENCE.md
#
# NOTE: this driver was written "because we could write it". This uses an API that is UNSUPPORTED by HPE/Aruba !
# While we expect this driver to work on all Aruba Instant-On switches, this has only been tested on a 1930 JL680a.
# You mileage may vary, so test before using on a production switch.
#
# Here are how the REST api uses the various HTTP methods (from the REST API docs):
#
# The GET method is a read method that gets the resource specified by the URI. Data is returned
# in JSON format in the response body. Using GET on a resource collection results in a list of
# URIs. Each URI in the list corresponds to a specific resource in the collection.
# Using GET on a specific resource returns the attributes of that resource.
#
# The POST method creates an instance of a resource in the collection specified by the URI.
#
# The PUT method updates an instance of a resource by replacing the existing resource
# with the resource provided in the request body. When using the PUT method to modify a
# resource, only writable attributes can be included in the request body.
# In REST v10.04 and later versions, the GET method 'selector' parameter includes a value of 'writable',
# which enables you to get only the mutable configuration attributes of a resource.
#
# The PATCH method updates values in an existing resource using only the desired values
# in the request body. It cannot be used to remove JSON keys or array elements.
#
# The DELETE method deletes an instance of a resource.

from django.conf import settings

from switches.utils import dprint, dvar
from switches.constants import LOG_TYPE_ERROR, LOG_DEVICE_REST_OPEN

from switches.connect.restconnector import RESTConnector
from switches.connect.classes import Interface, Transceiver, IPNetworkHostname, NeighborDevice
from switches.connect.constants import (
    IF_TYPE_VIRTUAL,
    IF_TYPE_ETHERNET,
    IF_TYPE_LAGG,
    LACP_IF_TYPE_MEMBER,
    LACP_IF_TYPE_AGGREGATOR,
    IF_DUPLEX_UNKNOWN,
    IF_DUPLEX_HALF,
    IF_DUPLEX_FULL,
    IPV6_LINK_LOCAL_NETWORK,
)
from switches.connect.utils import expand_ranges, subnet_mask_to_cidr


#####################################################################
# NOTE: each function call is enclosed by an open / close API call, #
# in order to avoid token time out and resource overload.           #
#####################################################################

class ArubaInstantOnConnector(RESTConnector):
    """
    This class implements a Connector() to get switch information from Aruba AOS-CX devices.
    """

    def __init__(self, request=False, group=False, switch=False):
        """
        Initialize the object
        """
        dprint("ArubaInstantOnConnector() __init__")
        super().__init__(request, group, switch)
        self.description = "Aruba Instant-On REST API driver"
        self.vendor_name = "Aruba Networks"

        # Netmiko is used for SSH connections. Here are some defaults a class can set.
        #
        # device_type:
        # if set, will be a value that will override (ie. hardcode) values from the
        # "Credentials Profile" (aka the NetmikoProfile() object)
        self.netmiko_device_type = "hp_procurve"
        # no need to override default of netmiko_valid_device_types[]
        # also no need to set the 'disable paging' command.
        # even though there is now a Netmiko 'aruba_aoscx' driver, we still see prompt time-outs.
        # setting this to True disables prompt checking, and uses send_command_timing() calls.
        self.netmiko_ignore_prompt = True

        # REST driver settings
        self._set_api_data_type(data_type="xml")    # not a json api, make sure we parse xml!
        self.api_prefix = ""  # rest uri prefix, ie. "/rest/v10.13"
        self.latest_api_version = ""  # the latest version supported by thye device
        self._session = False   # no open REST session
        self._session_id = ""   # the string indicating the session ID from the login URL string.


        # we can override the settings calculated from switch.read_only, group.ready_only and user.profile.read_only
        # but we should only do this to create a Read-Only driver!
        self.read_only = True

        # capabilities of current driver:
        self.can_change_admin_status = True
        self.can_change_vlan = True
        self.can_edit_vlans = True
        self.can_change_poe_status = True
        self.can_change_description = True
        self.can_save_config = True
        self.can_reload_all = True
        self.can_edit_tags = True  # True if this driver can edit 802.1q tagged vlans on interfaces

        self.add_warning(warning="This Aruba Instant-On driver is based on a reverse-engineered API that is not supported by Aruba! Use at your own risk!")

    def __del__(self):
        """when we close the object, release the REST ticket, so the switch does not run out of resources!"""
        self._close_device()

    def get_my_basic_info(self) -> bool:
        """
        load 'basic' list of interfaces with status.
        return True on success, False on error and set self.error variables
        """
        dprint("ArubaInstantOnConnector().get_my_basic_info()")

        if not self._open_device():
            # self.error already set!
            return False

        # test some endpoints:
        # dprint("*** TESTING ENDPOINTS ***")

        # for endpoint in (
        #     "{SystemGlobalSetting}",        # Global system settings
        #     "{ImageUnitList}",              # Firmware images
        #     "{ForwardingGlobalSetting}",    # Forwarding/switching settings
        #     "{MulticastGlobalSetting}",     # Multicast settings
        #     "{BoardProfileList}",           # Board profiles"
        #     "{ManagementIpv4AddressTable}", # Management IP addresses"
        #     "{ForwardingGlobalSetting}",    # Forwarding settings"
        #     "{Ports}",                      # All ports information
        #     "{VLANInterfaceISList}",        # VLAN interface-specific
        #     "{VLANInterfaceList}",
        #     ):
        #     info = self._get(path=endpoint, message=f"Getting {endpoint}")
        #     dvar(var=info, header=f"--- {endpoint} ---")

        # dprint("*** END TESTING ENDPOINTS ***")

        ##############################################
        # get system facts first, ie OS, model, etc. #
        ##############################################

        sys_info = self._get(path="{SystemGlobalSetting}", message="SYSTEM")
        dvar(var=sys_info, header="--- SYSTEM Info ---")

        hostname = sys_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("SystemGlobalSetting", {}).get("systemName", "")
        if hostname:
            self.add_more_info("System", "Hostname", hostname)
            self.set_driver_info("hostname", hostname)

        description = sys_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("SystemGlobalSetting", {}).get("systemDescription", "")
        if description:
            self.add_more_info("System", "Description", description)

        firmware = sys_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("SystemGlobalSetting", {}).get("firmwareVersion", "")
        if firmware:
            self.add_more_info("System", "Firmware Version", firmware)
            self.set_driver_info("os_version", firmware)

        contact = sys_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("SystemGlobalSetting", {}).get("systemContact", "")
        if contact:
            self.add_more_info("System", "Contact", contact)

        location = sys_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("SystemGlobalSetting", {}).get("systemLocation", "")
        if location:
            self.add_more_info("System", "Location", location)

        serial = sys_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("SystemGlobalSetting", {}).get("serialNumber", "")
        if serial:
            self.add_more_info("System", "Serial #", serial)
            self.set_driver_info("serial_number", serial)

        id = sys_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("SystemGlobalSetting", {}).get("systemObjectID", "")
        if id:
            self.add_more_info("System", "Object ID", id)
            self.set_driver_info("snmp_oid", id)

        uptime = sys_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("SystemGlobalSetting", {}).get("systemUpTime", "")
        if uptime:
            # need to calculate from seconds-as-string
            self.add_more_info("System", "Uptime", str(datetime.timedelta(seconds=int(uptime))))

        #################
        # management IP #
        #################
        mgmt_info = self._get(path="{ManagementIpv4AddressTable}", message="Management IPv4")
        dvar(var=mgmt_info, header="--- Mgmt IPv4 Info ---")

        try:
            # this call returns a single entry !
            m  = mgmt_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("ManagementIpv4AddressTable", {}).get("Entry", {})
            if m:
                # will look like
                # {'IPAddr': '192.168.101.252',
                #  'gwIPAddr': '192.168.101.1',
                #  'owner': '1',
                #  'subnetMask': '255.255.255.0'}},
                cidr = subnet_mask_to_cidr(m["subnetMask"])
                self.add_more_info("System", "Management IPv4", f"{m['IPAddr']}{cidr}")

        except Exception as err:
            err_string = f"ERROR parsing ManagementIpv4AddressTable: {err}"
            dprint(err_string)
            self.add_warning(warning=err_string)

        # IPv6
        mgmt_info = self._get(path="{ManagementIpv6AddressTable}", message="Management IPv4")
        dvar(var=mgmt_info, header="--- Mgmt IPv6 Info ---")

        try:
            # this call may return multiple entries !
            # will look like:
            # {'EUI64Enable': '2',
            #  'IPv6Address': 'fd00:101::ee50:aaff:fe47:640a',
            #  'origin': '5',
            #  'prefixLength': '64',
            #  'type': '2'},
            # {'EUI64Enable': '2',
            #  'IPv6Address': 'fe80::ee50:aaff:fe47:640a',
            #  'origin': '5',
            #  'prefixLength': '64',
            #  'type': '1'}
            for m in mgmt_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("ManagementIpv6AddressTable", {}).get("Entry", {}):
                ipv6_str = f"{m['IPv6Address']}/{m['prefixLength']}"
                ipv6 = IPNetworkHostname(ipv6_str)
                if ipv6 in IPV6_LINK_LOCAL_NETWORK:
                    self.add_more_info("System", "IPv6 Link-Local", ipv6_str)
                else:
                    self.add_more_info("System", "Management IPv6", ipv6_str)
                    if settings.LOOKUP_HOSTNAME_ROUTED_IP:
                        ipv6.resolve_ip_address()
                        if ipv6.hostname:
                            self.add_more_info("System", "IPv6 Reverse Name", ipv6.hostname)

        except Exception as err:
            err_string = f"ERROR parsing ManagementIpv4AddressTable: {err}"
            dprint(err_string)
            self.add_warning(warning=err_string)



        #############################################################
        # get hardware Sub-System info, ie PoE power, Chassis, etc. #
        #############################################################

        ###########################
        # get any VRF information #
        ###########################
        # not supported by Instant-On devices.

        ######################
        # get the interfaces #
        ######################

        interface_info = self._get(path="{Standard802_3List}", message="INTERFACES")
        dvar(var=interface_info, header="--- Interface Info ---")

        # parse it
        try:
            for i in interface_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("Standard802_3List", {}).get("Entry", {}):

                # add an OpenL2M Interface() object
                iface = Interface(i["interfaceName"])
                iface.name = i["interfaceName"]

                # NOTE: all interface attribute values are returned as string types!

                if i["adminState"] == "1":    # 1-enable, while 2-disabled is the default
                    iface.admin_status = True
                if i["linkState"] == "1":     # 1-link up, 2-link down
                    iface.oper_status = True

                match i["interfaceType"]:
                    case "1":
                        iface.type = IF_TYPE_ETHERNET
                    case "2":
                        iface.type = IF_TYPE_LAGG
                    case _:     # others marked as virtual
                        iface.type = IF_TYPE_VIRTUAL

                match i["duplexOperMode"]:
                    case "1":
                        iface.duplex = IF_DUPLEX_HALF
                    case "2":
                        iface.duplex = IF_DUPLEX_FULL
                    case _:
                        iface.duplex = IF_DUPLEX_UNKNOWN


                if i["sfpGbicModuleType"] == '2': # sfp slot!
                    dprint("   SFP slot!")
                    trx = Transceiver()
                    trx.description = "SFP slot"
                    trx.type = "SFP 1G"
                    iface.transceiver = trx

                iface.speed = int(i["speedOper"])   # in Mbps, so no conversion needed!

                descr = i["interfaceDescription"]
                if descr:
                    iface.description = descr

                # add finally add this interface!
                self.add_interface(iface)

        except Exception as err:
            err_string = f"ERROR parsing Standard802_3List (ports): {err}"
            dprint(err_string)
            self.add_warning(warning=err_string)

        #####################
        # get the VLAN info #
        #####################
        #
        # NOTE: this same information can be gathered from the VLAN Membership List (ie. ports on vlans)
        # so we skip this call !
        #
        # vlan_info = self._get(path="{VLANList}", message="VLANs")
        # dvar(var=vlan_info, header="--- VLAN Info ---")

        # # parse it
        # try:
        #     for vlan in vlan_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("VLANList", {}).get("VLAN", {}):
        #         # vlan is of format:
        #         # {'VLANID': '1',
        #         #  'VLANName': None,
        #         #  'VLANType': '2',
        #         #  'authorizationType': '1'},
        #         vlan_id = vlan["VLANID"]
        #         if vlan["VLANName"]:
        #             vlan_name = vlan["VLANName"]
        #         else:
        #             vlan_name = f"VLAN {vlan_id}"
        #         self.add_vlan_by_id(vlan_id=vlan_id, vlan_name=vlan_name)
        # except Exception as err:
        #     dprint("ERROR parsing VLANList: {err}")
        #     self.add_warning(warning=f"Error parsing the VLANList return: {err}")

        #############################
        # VLAN interface membership #
        #############################
        vlan_member_info = self._get(path="{VLANInterfaceMembershipTable}", message="VLAN Member Info")
        dvar(var=vlan_member_info, header="--- VLAN Member Info ---")

        # parse it
        try:
            for membership in vlan_member_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("VLANInterfaceMembershipTable", {}).get("Entry", {}):
                # looks like:
                # {'VLANID': '1',
                #  'VLANName': None,
                #  'VLANType': '10000',
                #  'adminState': '1',
                #  'linkStateTrapEnabled': '1',
                #  'operStatus': '1',
                #  'taggedPorts': '8',
                #  'untaggedPorts': '1-7,9-10,TRK1-4'},

                # first add the vlan
                vlan_id = membership["VLANID"]
                if membership["VLANName"]:
                    vlan_name = membership["VLANName"]
                else:
                    vlan_name = f"VLAN {vlan_id}"
                self.add_vlan_by_id(vlan_id=vlan_id, vlan_name=vlan_name)

                # parse the untagged ports
                untagged = membership.get('untaggedPorts')      # can be string with ports listed, or None
                if untagged:
                    untagged_ports = expand_ranges(untagged)
                    for port in untagged_ports:
                        iface = self.get_interface_by_key(key=port)
                        iface.untagged_vlan = int(vlan_id)

                # and the tagged ports
                tagged = membership.get('taggedPorts')      # can be string with ports listed, or None
                if tagged:
                    tagged_ports = expand_ranges(tagged)
                    for port in tagged_ports:
                        iface = self.get_interface_by_key(key=port)
                        iface.add_tagged_vlan(vlan_id=int(vlan_id))

        except Exception as err:
            err_string = f"ERROR parsing VLANInterfaceMembershipTable: {err}"
            dprint(err_string)
            self.add_warning(warning=err_string)

        dprint("--- END PARSING VLAN MEMBERSHIP ---")


        ############
        # PoE Info #
        ############
        # {PoEPSEInterfaceList}	PoE per-port settings
        # {PoEStatisticsTable}	PoE statistics
        #
        # we have no device to test against!
        # ie. currently NOT being parsed. Will look something like this:

        # poe_info = self._get(path="{PoEPSEInterfaceList}", message="PoE Info")
        # dvar(var=poe_info, header="--- PoE Info ---")

        # try:
        #     for poe in vlan_member_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("PoEPSEInterfaceList", {}).get("Entry", {}):
        #         dvar(var=poe, header="PoE Entry")

        # except Exception as err:
        #     err_string = f"ERROR parsing PoEPSEInterfaceList: {err}"
        #     dprint(err_string)
        #     self.add_warning(warning=err_string)

        ########
        # LACP #
        ########
        lag_member_info = self._get(path="{LAGList}", message="LACP Member Info")
        dvar(var=lag_member_info, header="--- LACP Member Info ---")

        # parse it
        try:
            for m in lag_member_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("LAGList", {}).get("LAGEntry", {}):
                # looks like:
                # {'LACPType': '3',
                # 'PortList': None,
                # 'interfaceID': '1',
                # 'interfaceName': 'TRK1',
                # 'interfaceType': '2'},
                #
                # {'LACPType': '1',
                #  'PortList': {'PortEntry': [{'membershipType': '2',
                #                             'portName': '7'},
                #                             {'membershipType': '2',
                #                             'portName': '8'}]},
                #  'interfaceID': '2',
                #  'interfaceName': 'TRK2',
                #  'interfaceType': '2'},


                lag_iface = self.get_interface_by_key(key=m["interfaceName"])
                if lag_iface:
                    lag_iface.lacp_type = LACP_IF_TYPE_AGGREGATOR
                    # parse member PortList
                    if m["PortList"]:
                        for member in  m["PortList"].get("PortEntry", {}):
                            # if port["membershipType"] == 2:     # static
                            #    type = STATIC_TYPE
                            member_name = member["portName"]
                            member_iface = self.get_interface_by_key(member_name)
                            if member_iface:
                                member_iface.lacp_type = LACP_IF_TYPE_MEMBER
                                member_iface.lacp_master_index = 1  # integer required!
                                member_iface.lacp_master_name = lag_iface.name
                                # and add to the TRK port:
                                lag_iface.lacp_members[member_name] = member_name
                            else:
                                # should not happen!
                                self.add_warning(f"ERROR: LACP port {lag_iface.name} member interface {port['portName']} NOT FOUND!")
                else:
                    # should NOT happen
                    dprint(f"ERROR: LAG interface {m['interfaceName']} NOT FOUND!")

        except Exception as err:
            err_string = f"ERROR parsing LAGList: {err}"
            dprint(err_string)
            self.add_warning(warning=err_string)

        ############
        # get logs #
        ############
        # log_info = self._get(path="{MemoryLogTable}", message="Logs")
        # var(var=log_info, header="--- Log Info ---")
        #
        # this can be large!

        self._close_device()
        return True

    # hardware details are already read in get_my_basic_info() above, so this is not needed!
    #
    # def get_my_hardware_details(self) -> bool:
    #     """
    #     TBD: Placeholder to read more hardware details of the AOS-CX device.
    #     """
    #     dprint("AosCxConnector().get_my_hardware_details()")

    #     if not self._open_device():
    #         # self.error already set!
    #         return False

    #     # get more hardware details here...

    #     self.save_driver_info()

    #     self._close_device()
    #     return True

    def get_my_client_data(self) -> bool:
        """
        read mac addressess, and lldp neigbor info.
        return True on success, False on error and set self.error variables
        """
        dprint("ArubaInstantOnConnector.get_my_client_data()")

        if not self._open_device():
            return False

        # get mac address table, this is based on vlans:
        dprint("Getting MAC table per VLAN:")

        ##########################
        # get ethernet addresses #
        ##########################
        # {ForwardingTable}	MAC address table
        # {ForwardingGlobalSetting}	Forwarding settings

        eth_info = self._get(path="{ForwardingTable}", message="Ethernet Table")
        dvar(var=eth_info, header="--- Ethernet Info ---")

        # parse it
        try:
            for e in eth_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("ForwardingTable", {}).get("Entry", {}):
                # looks like:
                # {'MACAddress': 'xx:xx:xx:04:85:2f',
                #  'VLANID': '1',
                #  'VLANName': None,
                #  'addressType': '3',
                #  'interfaceName': '10',
                #  'interfaceType': '1'},

                # add this to the known addressess:
                self.add_learned_ethernet_address(if_name=e["interfaceName"], eth_address=e["MACAddress"], vlan_id=int(e["VLANID"]))

        except Exception as err:
            err_string = f"ERROR parsing ForwardingTable: {err}"
            dprint(err_string)
            self.add_warning(warning=err_string)

        ###############################
        # get LLDP Info per-interface #
        ###############################
        # not useful: this is the list of interfaces with their lldp settings
        # lldp_info = self._get(path="{LLDPInterfaceList}", message="LLDP Table")
        # dvar(var=lldp_info, header="--- LLDP Info ---")

        # this LLDP neighbor data:
        lldp_info = self._get(path="{LLDPMEDNeighborList}", message="LLDP Neighbors")
        dvar(var=lldp_info, header="--- LLDP Neighbors ---")

        # parse it
        try:
            for l in lldp_info.get("ResponseData", {}).get("DeviceConfiguration", {}).get("LLDPMEDNeighborList", {}).get("NeighborEntry", {}):
                # looks like:
                # {'InvntryAssetID': None,
                # 'InvntryFWRev': None,
                # 'InvntryHWRev': None,
                # 'InvntryMfrName': None,
                # 'InvntryModelName': None,
                # 'InvntrySWRev': None,
                # 'InvntrySerNo': None,
                # 'Locations': {'ECSELIN': None,
                #             'civicAddress': None,
                #             'coordinate': None,
                #             'unknown': None},
                # 'MACPHYAOperationalMAUType': '30',
                # 'MACPHYAutoNegtnCapblt': '0110110010000001',
                # 'MACPHYAutoNegtnEnbl': '1',
                # 'MACPHYAutoNegtnSuprt': '1',
                # 'MEDDeviceType': None,
                # 'MEDOptionalTLVs': None,
                # 'MEDSupportedTLVs': None,
                # 'MngAddrList': {'AddrEntry': {'addr': '127.0.1.1',
                #                             'addrIfID': '1',
                #                             'addrIfSubtype': '2',
                #                             'addrOID': '0.0',
                #                             'addrSubtype': '1'}},
                # 'NetworkPolicyList': None,
                # 'PDPowerPriority': None,
                # 'PDPowerRequired': None,
                # 'PDPowerSource': None,
                # 'PSEPowerAvailable': None,
                # 'PSEPowerPriority': None,
                # 'PSEPowerSource': None,
                # 'PoEDeviceType': None,
                # 'TTL': '16',
                # 'UnknownTLVList': None,
                # 'advertisedPortID': 'xx:xx:xx:41:e9:c8',
                # 'advertisedPortIDSubtype': '3',
                # 'deviceID': 'xx:xx:xx:41:e9:c8',
                # 'deviceIDSubtype': '4',
                # 'dot1PVID': None,
                # 'interfaceID': '1',
                # 'interfaceName': '1',
                # 'interfaceType': '1',
                # 'neighborID': '3',
                # 'portDescription': 'eth4',
                # 'systemCapabilitiesEnabled': '0010000000000000',
                # 'systemCapabilitiesSupported': '0011100100000000',
                # 'systemDescription': 'Linux '
                #                     '4.1.52 '
                #                     '#1 '
                #                     'SMP '
                #                     'PREEMPT '
                #                     'Sun '
                #                     'Nov '
                #                     '17 '
                #                     '14:24:43 '
                #                     'EST '
                #                     '2024 '
                #                     'armv7l',
                # 'systemName': 'wifi'},
                dprint(f"-----\nLLDP Found {l['systemName']}")

                neighbor = NeighborDevice(l["deviceID"])
                neighbor.set_sys_name(l["systemName"])
                neighbor.set_sys_description(l["systemDescription"])

                mgmt_ip = l.get("MngAddrList").get("AddrEntry")
                if mgmt_ip:
                    # this can be a single entry, or a list of entries!
                    if isinstance(mgmt_ip, list):
                        dprint("LLDP Addr is LIST")
                        for addr in mgmt_ip:
                            dprint(f"  Addr entry = {addr}")
                            self._set_lldp_mgmt_address(neighbor=neighbor, addr=addr)
                    else:
                        dprint(f"LLDP Addr is ITEM = {mgmt_ip}")
                        self._set_lldp_mgmt_address(neighbor=neighbor, addr=mgmt_ip)

                # capabilities need to be moved to binary, let's see if this works
                neighbor.capabilities = int(l["systemCapabilitiesEnabled"], 2)

                # add to device interface, we need to do this on the Connector (ie self.)
                # to track lldp count:
                self.add_neighbor_object(if_name=l["interfaceName"], neighbor=neighbor)


        except Exception as err:
            err_string = f"ERROR parsing LLDPMEDNeighborList: {err}"
            dprint(err_string)
            self.add_warning(warning=err_string)

        ################################
        # get LLDP Stats per interface #
        ################################
        # not useful:
        # lldp_stats = self._get(path="{LLDPStatisticsInterfaceList}", message="LLDP Stats")
        # dvar(var=lldp_stats, header="--- LLDP Stats ---")


        # done...
        self._close_device()
        return True

    def _set_lldp_mgmt_address(self, neighbor: NeighborDevice, addr: dict):
        """ Set the NeigborDevice management address based on the info passed in.

            Args:
                neighbor (NeighborDevice):  the object to update
                addr (dict):   dictionary with address info

            Returns:
                    n/a
        """
        match addr["addrSubtype"]:
            case "1":
                neighbor.set_management_address_v4(address=addr["addr"])
            case "2":
                neighbor.set_management_address_v6(address=addr["addr"])
            case _:     # should not happen!
                dprint("Management Address Type Unknown!")


    def _can_manage_interface(self, interface: Interface) -> bool:
        """
        vendor-specific override of function to check if this interface can be managed.
        Returns True for normal interfaces, but False for other ports.
        """
        return True

    def set_interface_admin_status(self, interface: Interface, new_state: bool) -> bool:
        """
        set the interface to the requested state (up or down)
        interface = Interface() object for the requested port
        new_state = True / False  (enabled/disabled)
        return True on success, False on error and set self.error variables
        """
        # interface.admin_status = new_state
        dprint(f"ArubaInstantOnConnector().set_interface_admin_status() for {interface.name} to {bool(new_state)}")

        if not self._open_device():
            return False

        if new_state:
            state = "up"
        else:
            state = "down"

        # Implement here...
        success = True

        self._close_device()

        if not success:
            dprint(f"   Interface change to '{state}' FAILED!")
            self.error.status = True
            self.error.description = "Error changing interface status!"
            if self.response.text:
                self.error.details = f"Response: {self.response.status_code} - {self.response.text}"
            else:
                self.error.details = "We're not sure what happened, sorry... :-("
            dprint("ERROR: set_interface_admin_status() failed, not sure why?")
            # we need to add error info here!!!
            return False

        dprint(f"  Interface change to '{state}' OK!")
        # call the super class for bookkeeping.
        super().set_interface_admin_status(interface, new_state)
        return True

    def set_interface_description(self, interface: Interface, description: str) -> bool:
        """
        set the interface description (aka. description) to the string
        interface = Interface() object for the requested port
        new_description = a string with the requested text
        return True on success, False on error and set self.error variables
        """
        dprint(f"ArubaInstantOnConnector().set_interface_description() for {interface.name} to '{description}'")

        if not self._open_device():
            return False

        # implement here
        success = True

        self._close_device()

        if not success:
            dprint("ERROR: Interface description change FAILED, not sure why?")
            # we need to add error info here!!!
            self.error.status = True
            self.error.description = "Error changing interface description!"
            if self.response.text:
                self.error.details = f"Response: {self.response.status_code} - {self.response.text}"
            else:
                self.error.details = "We're not sure what happened, sorry... :-("
            return False

        dprint("   Descr Set OK!")
        # call the super class for bookkeeping.
        super().set_interface_description(interface, description)
        self._close_device()
        return True

    def set_interface_poe_status(self, interface: Interface, new_state: int) -> bool:
        """
        set the interface Power-over-Ethernet status as given
        interface = Interface() object for the requested port

        Args:
            interface: the Interface to modify
            new_state = POE_PORT_ADMIN_ENABLED or POE_PORT_ADMIN_DISABLED

        Returns:
            True on success, False on error and set self.error variables
        """
        dprint(f"ArubaInstantOnConnector().set_interface_poe_status() for {interface.name} to {new_state}")

        if not interface.poe_entry:
            # this should never happen!
            dprint("PoE change requested, but interface does not support PoE!!!")
            self.error.status = True
            self.error.description = "PoE change requested, but interface does not support PoE!!!"
            self.error.details = ""
            return False

        if not self._open_device():
            return False

        # implement here...
        success = True

        self._close_device()

        if not success:
            dprint("   Interface PoE change FAILED, not sure why?")
            # we need to add error info here!!!
            self.error.status = True
            self.error.description = "Error changing interface PoE!"
            if self.response.text:
                self.error.details = f"Response: {self.response.status_code} - {self.response.text}"
            else:
                self.error.details = "We're not sure what happened, sorry... :-("
            return False

        dprint("   PoE change OK!")
        # call the super class for bookkeeping.
        super().set_interface_poe_status(interface, new_state)
        self._close_device()
        return True

    def set_interface_untagged_vlan(self, interface: Interface, new_vlan_id: int) -> bool:
        """
        set the interface untagged vlan to the given vlan
        interface = Interface() object for the requested port
        new_vlan_id = an integer with the requested untagged vlan
        return True on success, False on error and set self.error variables
        """
        dprint(f"ArubaInstantOnConnector().set_interface_untagged_vlan() for {interface.name} to vlan {new_vlan_id}")

        if not self._open_device():
            return False

        # 802.1q-tagged or untagged?
        if interface.is_tagged:
            dprint("  tagged mode port - hand-off to set_interface_vlans() !")
            vlan_mode = "tagged"
            # implement here...

        else:
            # untagged, ie set access mode vlan
            dprint("  access mode port!")
            vlan_mode = "access-mode"
            # implement here

        success = False

        if not success:
            dprint("   Vlan Change FAILED for Unknown Reasons!")
            # we need to add error info here!!!
            self.error.status = True
            self.error.description = f"Error setting vlan on {vlan_mode} interface!"
            if self.response.text:
                self.error.details = f"Response: {self.response.status_code} - {self.response.text}"
            else:
                self.error.details = "We're not sure what happened, sorry... :-("
            self._close_device()
            return False

        dprint("   Vlan Change OK!")
        # call the super class for bookkeeping.
        super().set_interface_untagged_vlan(interface, new_vlan_id)
        self._close_device()
        return True

    def set_interface_vlans(
        self, interface: Interface, untagged_vlan: int, tagged_vlans: list[int], allow_all: bool = False
    ) -> bool:
        """
        Set the interface to the untagged and tagged vlans.

        Args:
            interface = Interface() object for the requested port
            untagged_vlan = an integer with the requested untagged vlan
            tagged_vlans = a list() of integer vlan id's that should be allowed as 802.1q tagged vlans.

        Returns:
            True on success, False on error and set self.error variables
        """
        dprint(
            f"ArubaInstantOnConnector().set_interface_vlans() for {interface.name} to untagged {untagged_vlan}, tagged {tagged_vlans}, allow_all={allow_all}"
        )

        # open to set access mode
        if not self._open_device():
            return False

        # implement here...
        success = True

        if not success:
            dprint("   Setting Mode and Vlans FAILED for Unknown Reasons!")
            self.error.status = True
            self.error.description = "Error setting vlans!"
            if self.response.text:
                self.error.details = f"Response: {self.response.status_code} - {self.response.text}"
            else:
                self.error.details = "We're not sure what happened, sorry... :-("
            self._close_device()
            return False

        dprint("ALL OK!")

        # call the base Connector() for bookkeeping:
        super().set_interface_vlans(
            interface=interface, untagged_vlan=untagged_vlan, tagged_vlans=tagged_vlans, allow_all=allow_all
        )
        self._close_device()
        return True

    def vlan_create(self, vlan_id: int, vlan_name: str) -> bool:
        """
        Create a new vlan on this device. Upon success, this then needs to call the base class for book keeping!

        Args:
            id (int): the vlan id
            name (str): the name of the vlan

        Returns:
            True on success, False on error and set self.error variables.
        """
        dprint(f"ArubaInstantOnConnector().vlan_create() for vlan {vlan_id} = '{vlan_name}'")
        if not self._open_device():
            return False

        # implement here
        success = False

        if not success:
            self.error.status = True
            self.error.description = f"Error creating new vlan {vlan_id}!"
            if self.response.text:
                self.error.details = f"Response: {self.response.status_code} - {self.response.text}"
            else:
                self.error.details = "We're not sure what happened, sorry... :-("
            return False

        # all OK, now do the book keeping
        super().vlan_create(vlan_id=vlan_id, vlan_name=vlan_name)
        self._close_device()
        return True

    def vlan_edit(self, vlan_id: int, vlan_name: str) -> bool:
        """
        Edit the vlan name. Upon success, this then needs to call the base class for book keeping!

        Args:
            id (int): the vlan id to edit
            name (str): the new name of the vlan

        Returns:
            True on success, False on error and set self.error variables.
        """
        dprint(f"ArubaInstantOnConnector().vlan_edit() for vlan {vlan_id} = '{vlan_name}'")
        if not self._open_device():
            return False

        # implement here
        success = False

        if not success:
            self.error.status = True
            self.error.description = f"Error updating vlan {vlan_id}"
            if self.response.text:
                self.error.details = f"Response: {self.response.status_code} - {self.response.text}"
            else:
                self.error.details = "We're not sure what happened, sorry... :-("
            self._close_device()
            return False

        # all OK, now do the book keeping
        super().vlan_edit(vlan_id=vlan_id, vlan_name=vlan_name)
        self._close_device()
        return True

    def vlan_delete(self, vlan_id: int) -> bool:
        """
        Delete the vlan. Upon success, this then needs to call the base class for book keeping!

        Args:
            id (int): the vlan id to edit

        Returns:
            True on success, False on error and set self.error variables.
        """
        dprint(f"ArubaInstantOnConnector().vlan_delete() for vlan {vlan_id}")
        if not self._open_device():
            return False

        # implement here...
        success = False

        if not success:
            self.error.status = True
            self.error.description = f"Error deleting vlan {vlan_id}"
            if self.response.text:
                self.error.details = f"Response: {self.response.status_code} - {self.response.text}"
            else:
                self.error.details = "We're not sure what happened, sorry... :-("
            self._close_device()
            return False

        # all OK, now do the book keeping
        super().vlan_delete(vlan_id=vlan_id)
        self._close_device()
        return True

    def save_running_config(self) -> bool:
        """
        save the current config to startup via api.

        Returns:
            (bool) - True if this succeeds, False on failure. self.error() will be set in that case
        """
        dprint("ArubaInstantOnConnector().save_running_config()")

        if not self._open_device():
            return False

        # implement here...
        success = False

        if not success:
            self.error.status = True
            self.error.description = "Error saving configuration"
            if self.response.text:
                self.error.details = f"Response: {self.response.status_code} - {self.response.text}"
            else:
                self.error.details = "We're not sure what happened, sorry... :-("
            self._close_device()
            return False

        self._close_device()
        return True

    def _open_device(self) -> bool:
        """
        open a "connection" to the device
        return True on success, False on failure, and will set self.error
        """
        dprint("ArubaInstantOnConnector()._open_device()")

        if self._session:
            dprint("  Aruba-InstantOn Session already OPEN!")
            return True

        # do we have creds set?
        if not self.switch.netmiko_profile:
            self.error.status = True
            self.error.description = "Please configure a Credentials Profile to be able to connect to this device!"
            self.error.details = ""
            dprint("  _open_device: No Credentials!")
            return False

        # get the 'top' level URL, it should return a 302-Redirect to the login url which will contain the session ID.
        try:
            self._set_base_url(base_url=f"https://{self.switch.primary_ip4}/")
            # get the "rest" uri to see what versions are supported:
            self._get(path="/", message="Get LOGIN session ID", allow_redirects=False, add_timing=False)
            if self.response.status_code == 302:     # the redirect we're looking for!
                # go find the session ID:
                redirect_location = self.response.headers["Location"]
                dprint(f"SESSION 302-Redirect to: {redirect_location}")
                if not self._get_session_id_token(location=redirect_location):
                    dprint("SESSION ID NOT FOUND!")
                    self.error.description = "Login Error. Session ID not found!"
                    self.error.status = True
                    self.error.details = f"HTTPS get '/' did NOT return a 302-redirect with session id. Not sure what happened! (Returned redirect: {redirect_location})"
                    self.add_log(
                        description=self.error.details,
                        type=LOG_TYPE_ERROR,
                        action=LOG_DEVICE_REST_OPEN,
                    )
                    return False
                # use session ID to login to:
                query_string = urllib.parse.urlencode({
                    "user": self.switch.netmiko_profile.username,
                    "password": self.switch.netmiko_profile.password,
                    "action": "login",
                    "ssd": "true",
                })
                login_uri = f"{self._session_id}/htdocs/login/system.xml?{query_string}"
                self._get(path=login_uri, message="Login get request", add_timing=False)

                if self.response.status_code != 200:
                    dprint("ERROR Authenticating!")
                    self.error.description = "Login Error. Check your username and password!"
                    self.error.status = True
                    self.error.details = f"HTTPS login returned code {self.response.status_code}. Likely a credential error!"
                    self.add_log(
                        description=self.error.details,
                        type=LOG_TYPE_ERROR,
                        action=LOG_DEVICE_REST_OPEN,
                    )
                    return False

                # 200-OK, get the session cookie!
                self._set_cookies(cookies=self.response.cookies)
                # additional headers needed:
                headers = {
                    "csrftoken": self.response.headers["csrftoken"],
                    "sessionID": self.response.headers["sessionID"],
                }
                self._set_headers(headers=headers)

                # set base url for subsequent API calls:
                self._set_base_url(base_url=f"https://{self.switch.primary_ip4}/{self._session_id}/hpe/wcd?")

                # that's it, we are logged in!
                dprint("LOGIN OK!")
                return True

            else:
                # not sure what happened, but NOT what we want!
                dprint(f"get(/) returned code {self.response.status_code}, not sure what happened!")
                self.error.description = "Login Error. Session ID not found!"
                self.error.status = True
                self.error.details = f"HTTPS get '/' did NOT return a 302-redirect with session id. Not sure what happened! (Returned status code: {self.response.status_code})"
                self.add_log(
                    description=self.error.details,
                    type=LOG_TYPE_ERROR,
                    action=LOG_DEVICE_REST_OPEN,
                )
                return False

        except Exception as err:
            dprint(f"ERROR caught: {err}")
            self.error.description = "Cannot login!."
            self.error.status = True
            self.error.details = f"Error caught during get '/': {err}"
            self.add_log(
                description=self.error.details,
                type=LOG_TYPE_ERROR,
                action=LOG_DEVICE_REST_OPEN,
            )
            return False


    def _close_device(self) -> bool:
        """
        make sure we properly close the Aruba-Instant-On REST Session
        """
        dprint("ArubaInstantOnConnector()._close_device()")

        if self._session:
            # implement logout
            self._session = False
            dprint("  session close OK!")
            # if error:
            #     self.add_log(
            #         description=f"Session Close Error: {traceback.format_exc()}",
            #         type=LOG_TYPE_ERROR,
            #         action=LOG_DEVICE_REST_CLOSE,
            #     )
        else:
            dprint("  NOT Needed (no session!)")

        # no matter what, we return True
        return True

    def _get_session_id_token(self, location: str) -> str:
        """Extract the session token from the location in the form of '/<token>/hpe/<more-stuff>'
           Sets self._session if found.

        Params:
            location (str): the redirect string to parse

        Returns:
            (bool): True if session ID found, False if not.

        """
        dprint(f"_get_session_token_from_url({location})")

        pattern = "/([a-z0-9]{8,12})/hpe/"
        result = re.match(pattern, location)
        if result:
            self._session_id= result.group(1)
            dprint(f"FOUND SESSION in url: {self._session_id}")
            return True
        return False