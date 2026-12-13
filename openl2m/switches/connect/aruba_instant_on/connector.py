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
import json
import traceback
import urllib.parse

# This is a custom Aruba Instant-On REST connector based on https://github.com/melle/aruba1830cli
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


from switches.utils import dprint, dvar
from switches.constants import LOG_TYPE_ERROR, LOG_DEVICE_REST_OPEN, LOG_DEVICE_REST_CLOSE, LOG_DEVICE_REST_GET

from switches.connect.restconnector import RESTConnector
from switches.connect.classes import Interface, PoePort, Transceiver, NeighborDevice, StackMember
from switches.connect.aruba_aoscx.utils import aoscx_parse_duplex
from switches.connect.constants import (
    POE_PORT_ADMIN_DISABLED,
    POE_PORT_ADMIN_ENABLED,
    VLAN_ADMIN_DISABLED,
    IF_TYPE_VIRTUAL,
    IF_TYPE_ETHERNET,
    IF_TYPE_LAGG,
    LACP_IF_TYPE_MEMBER,
    LACP_IF_TYPE_AGGREGATOR,
    LLDP_CHASSIC_TYPE_ETH_ADDR,
    LLDP_CAPABILITIES_BRIDGE,
    LLDP_CAPABILITIES_ROUTER,
    LLDP_CAPABILITIES_WLAN,
    LLDP_CAPABILITIES_PHONE,
    # IANA_TYPE_OTHER,
    # IANA_TYPE_IPV4,
    # IANA_TYPE_IPV6,
    ENTITY_CLASS_CHASSIS,
    ENTITY_CLASS_POWERSUPPLY,
)
from switches.connect.aruba_aoscx.constants import VSX_NONE, VSX_ISL, VSX_KEEPALIVE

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

        # we can override the settings calculated from switch.read_only, group.ready_only and user.profile.read_only
        # but we should only do this to create a Read-Only driver!
        # self.read_only = True

        # REST driver settings
        self.api_prefix = ""  # rest uri prefix, ie. "/rest/v10.13"
        self.latest_api_version = ""  # the latest version supported by thye device
        self._session = False  # no open REST session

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
            dprint("  _open_device() failed!")
            # self.error already set!
            return False

        ##############################################
        # get system facts first, ie OS, model, etc. #
        ##############################################
       
        # self.add_more_info("System", "Firmware Version", system["software_version"])
        # self.set_driver_info("os_version", system["software_version"])
        
        # this is typically the same as software_version:
        # self.add_more_info('System', 'Firmware Version', system["firmware_version"])

        # if "hostname" in system:
        #     self.hostname = system["hostname"]
        #     self.add_more_info('System', 'Hostname', self.hostname)
        #     self.set_driver_info("hostname", self.hostname)
        # else:
        #     self.add_more_info('System', 'Hostname', '<not set>')

        # if 'system_contact' in system["other_config"] and system["other_config"]['system_contact']:
        #     self.add_more_info('System', 'Contact', system["other_config"]['system_contact'])
        # if 'system_location' in in system["other_config"] and system["other_config"]['system_location']:
        #     self.add_more_info('System', 'Location', system["other_config"]['system_location'])
        # if 'system_contact' in in system["other_config"] and system["other_config"]['system_description']:
        #     self.add_more_info('System', 'Description', system["other_config"]['system_description'])

        #############################################################
        # get hardware Sub-System info, ie PoE power, Chassis, etc. #
        # as this contains PoE power info, we call this now,        #
        # instead of in get_my_hardware_details()                   #
        #############################################################


        #####################
        # get the VLAN info #
        #####################

        ###########################
        # get any VRF information #
        ###########################

        ######################
        # get the interfaces #
        ######################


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
    #         dprint("  _open_device() failed!")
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
            dprint("_open_device() failed!")
            return False

        # get mac address table, this is based on vlans:
        dprint("Getting MAC table per VLAN:")

        # implement here...

        # done...
        self._close_device()
        return True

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
            dprint("_open_device() failed!")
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
            dprint("_open_device() failed!")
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
            dprint("_open_device() failed!")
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
            dprint("_open_device() failed!")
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
            dprint("_open_device() failed!")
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
            dprint("_open_device() failed!")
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
            dprint("_open_device() failed!")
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
            dprint("_open_device() failed!")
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
            dprint("_open_device() failed!")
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

        self._session = True

        dprint("  _open_device(): OK!")
        return True

    def _close_device(self) -> bool:
        """
        make sure we properly close the Aruba-Instant-On REST Session
        """
        dprint("ArubaInstantOnConnector()._close_device()")

        if self._session:
            # implement logout
            self._session = False
            dprint("  session close OK!")

        else:
            dprint("  NOT Needed (no session!)")

        # no matter what, we return True
        return True
