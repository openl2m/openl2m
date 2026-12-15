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
Driver that adds basic REST connectibity to the base Connector() class.
This implements base HTTP(s) GET, POST, PUT, and DELETE to other REST API drivers to inherit.
"""

import json
import time
import ssl
import sys
import urllib3
import xmltodict

from django.conf import settings
from django.http.request import HttpRequest
import requests

from switches.connect.connector import Connector
from switches.connect.utils import debug_response
from switches.models import Switch, SwitchGroup
from switches.utils import dprint


# for python >= 3.13, we need to ignore a number of cert errors for older switches.
# this includes X509, hostname check, and allowing older ciphers
# this also works on v3.10-3.12
class SslFlagAdapter(requests.adapters.HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        # Create a default context
        context = urllib3.util.ssl_.create_urllib3_context()

        # disable hostname verification FIRST
        context.check_hostname = False

        # disable certificate verification SECOND
        context.verify_mode = ssl.CERT_NONE

        # allow old ciphers
        context.set_ciphers('DEFAULT@SECLEVEL=1')

        # Modify verify_flags (e.g., remove STRICT mode)
        # See ssl module docs for flags: https://python.org
        context.verify_flags &= ~ssl.VERIFY_X509_STRICT
        # this flag only exists in 3.13+
        context.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN  # pylint: disable=no-member

        kwargs['ssl_context'] = context
        return super().init_poolmanager(*args, **kwargs)


class RESTConnector(Connector):
    """
    This implements a basic REST interface with HTTP GET, POST, PUT and DELETE functions.
    """

    def __init__(self, request: HttpRequest, group: SwitchGroup, switch: Switch):
        """Set a few things, and then call the Connector.__init__()"""
        dprint("RESTConnector.__init__()")
        self.headers: dict = {}  # contains HTTP headers for GET/POST
        self.response = None  # full response from request, in case user wants it!
        self.server_url: str = ""  # the base server URL, e.g. https://<server-ip-or-name>/
        self.base_url: str = ""  # base URL (host + base rest uri) of REST queries
        self.cookies: dict = {}  # cookies to add to the request
        self.ssl_session = requests.Session()
        self._api_data_type = "json"    # most API's return json data, some xml!

        # call the base connector init:
        super().__init__(request, group, switch)

        self.server_url = f"https://{self.switch.primary_ip4}"

        # do we ignore ssl warnings and errors?
        if not self.switch.netmiko_profile.verify_hostkey:
            dprint("DISABLING SSL Checks!!!")
            # disable unknown cert warnings
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
            # or all warnings:
            # urllib3.disable_warnings()

            if sys.version_info >= (3, 13):
                # set the handler to disable other SSL checks in Python 3.13+
                # this includes X.509 certs, hostname check, and allowing older ciphers
                self.ssl_session.mount("https://", SslFlagAdapter())

    def _set_base_url(self, base_url: str):
        """Set the base URL for all REST queries, and return previous URL"""
        dprint(f"RESTConnector()._set_base_url() = {base_url}")
        old_base_url = self.base_url
        self.base_url = base_url
        return old_base_url

    def _set_headers(self, headers: dict):
        """Set the request headers!"""
        dprint(f"RESTConnector()._set_headers() = {headers}")
        self.headers = headers

    def _add_header(self, name: str, value: str):
        """Add to the request headers!"""
        dprint(f"RESTConnector()._add_header('{name}' = '{value}'")
        self.headers[name] = value

    def _set_cookies(self, cookies: dict):
        """Set the cookie jar!"""
        dprint(f"RESTConnector()._set_cookies() = {cookies}")
        self.cookies = cookies

    def _set_api_data_type(self, data_type: str):
        """ set the data type returned by the device API. Typically "json' (default), or xml
        
        Args:
            data_type (str): the type of data expected from the API

        Returns:
            n/a
        """
        dprint(f"RESTConnector()._set_api_data_type() = {data_type}")
        self._api_data_type = data_type
        
    #
    # we use the request library, see https://requests.readthedocs.io/en/latest/api/
    #
    # In generic REST APIs, the following methods are used:
    #
    # GET is used to read various configurations and operational data from the device.
    # Data is returned in the body of the response.
    #
    # POST can only be used to create new objects or attributes, ie when they are NOT SET YET!
    # Data is sent in the body of the request.
    #
    # PUT will update with value, but NOT clear out! (ie you cannot set description="").
    # Data is send in the body of the request.
    # Success will return code 204 - No content.
    # You can repeatedly PUT with the same value!
    #
    # DELETE needs to be used to remove an object. It does NOT take request body data.
    #

    def _get(self, path: str = "", uri: str = "", headers: dict | None = None, cookies: dict | None = None, message: str = "", allow_redirects=True, add_timing=True):
        """GET a specific REST endpoint and return JSON response.
        Will return parsed json/xml response or None if error is trapped (most likely because API endpoint does not exist).

        Args:
            path (str) - API path (ie withouth host url and rest base path)
            uri (str) - proper (full) URI of the API path, e.g. "/rest/v1/path/"
            headers (dict) - HTTPS headers to override default headers from login.
            cookies (dict) - cookied to add to the request. If not set, will use self.cookies (if set)
            message (str) - debug message added to debug_reponse()
            allow_redirects (bool) - if False, do NOT follow 302 redirects.
            add_timing (bool) - if True (default) and path set, add api call timing the Timing Info for admin views.

        Notes:
            - either path or uri argument is needed.
            - https headers dictionary can be passed to the request library as is!

        Returns:
            (str) - parsed json/xml response or None if error is trapped (most likely because API endpoint does not exist).
        """
        dprint("RESTConnector()._get()")

        if not headers:
            # set to default
            headers = self.headers
        if not cookies:
            cookies = self.cookies

        if path:
            url = self.base_url + path
        elif uri:
            url = self.server_url + uri
        else:
            # we need either path or uri!
            raise Exception("Give either path or uri!")

        # make the request:
        start_time = time.time()
        self.response = self.ssl_session.get(
            url=url,
            headers=headers,
            cookies=cookies,
            verify=self.switch.netmiko_profile.verify_hostkey,
            timeout=settings.REST_CLIENT_TIMEOUT,
            allow_redirects=allow_redirects,
        )
        read_duration = time.time() - start_time
        if not message:
            message = "_GET() Call"
        debug_response(response=self.response, message=message)
        try:
            self.response.raise_for_status()
        except Exception:
            # some error occured (after we had a valid token!), return nothing!
            return None

        # we ignore URI's, as these are plentiful for many interface and vlan attributes...
        if path and add_timing:
            self.add_timing(path, 1, read_duration)

        if self.response.status_code == 200 and self.response.text:  # valid return with content!
            if self._api_data_type == "json":
                return json.loads(self.response.text)
            elif self._api_data_type == "xml":
                return xmltodict.parse(self.response.text)
            else:   # no known format parsing requested, just return the body data
                return self.response.text

        # 200 without content, or likely 204 - Valid return, but No Content
        return None

    def _post(
        self, path: str, params: dict | None = None, data: dict | None = None, headers: dict | None = None, cookies: dict | None = None, message: str = ""
    ):
        """POST a specific REST endpoint and return JSON response.
            will raise exception on error

        Args:
            path (str) - API path (ie withouth host url)
            params (dict) - query string parameters, as string or dict if multiple.
            data (dict) - body data as json-encoded dict, if any.
            headers (dict) - HTTPS headers to override default headers from login.
            cookies (dict) - cookied to add to the request. If not set, will use self.cookies (if set)
            message (str) - debug message added to debug_reponse()

        Note that params, data and headers can be passed to the request library as is!

        Returns:
            (bool) - True on success, False otherwize. HTTP status code is in self.response.status_code, if needed.
        """
        dprint("RESTConnector._post()")

        if not headers:
            # set to default
            headers = self.headers
        if not cookies:
            cookies = self.cookies

        self.response = self.ssl_session.post(
            url=self.base_url + path,
            headers=headers,
            cookies=cookies,
            params=params,
            data=data,
            verify=self.switch.netmiko_profile.verify_hostkey,
            timeout=settings.REST_CLIENT_TIMEOUT,
        )
        if not message:
            message = "_POST() Call"
        debug_response(response=self.response, message=message)
        self.response.raise_for_status()

        # valid returns:
        # 200 - Created, with content returned
        # 201 - Created, not content
        # 202 - Batch accepted (no content) - may still eventyally fail the batch of commands.
        # 204 - Processed, no content returned.
        return self.response.status_code in (200, 201, 202, 204)

    def _put(
        self, path: str, params: dict | None = None, data: dict | None = None, headers: dict | None = None, cookies: dict | None = None, message: str = ""):
        """PUT a specific REST endpoint and return JSON response.
        Intended for full updates of objects. Will raise exception on error

        Args:
            path (str) - API path (ie withouth host url)
            params (dict) - query string parameters, as string or dict if multiple.
            data (dict) - body data as json-encoded dict, if any.
            headers (dict) - HTTPS headers to override default headers from login.
            cookies (dict) - cookied to add to the request. If not set, will use self.cookies (if set)
            message (str) - debug message added to debug_reponse()

        Note that params, data and headers can be passed to the request library as is!

        Returns:
             data as json dict, or None if empty.
        """
        dprint("RESTConnector.put()")

        if not headers:
            # set to default
            headers = self.headers
        if not cookies:
            cookies = self.cookies

        self.response = self.ssl_session.put(
            url=self.base_url + path,
            headers=headers,
            cookies=cookies,
            params=params,
            data=data,
            verify=self.switch.netmiko_profile.verify_hostkey,
            timeout=settings.REST_CLIENT_TIMEOUT,
        )
        if not message:
            message = "_PUT() Call"
        debug_response(response=self.response, message=message)
        self.response.raise_for_status()

        # no errors
        return self.response.status_code in (200, 204)

    def _patch(
        self, path: str, params: dict | None = None, data: dict | None = None, headers: dict | None = None, cookies: dict | None = None, message: str = ""
    ):
        """PUT a specific REST endpoint and return JSON response.
        Intended for partial updates of objects. Will raise exception on HTTP error

        Args:
            path (str) - API path (ie withouth host url)
            params (dict) - query string parameters, as string or dict if multiple.
            data (dict) - body data as json-encoded dict, if any.
            headers (dict) - HTTPS headers to override default headers from login.
            cookies (dict) - cookied to add to the request. If not set, will use self.cookies (if set)
            message (str) - debug message added to debug_reponse()

        Note that params, data and headers can be passed to the request library as is!

        Returns:
             data as json dict, or None if empty.
        """
        dprint("RESTConnector.patch()")

        if not headers:
            # set to default
            headers = self.headers
        if not cookies:
            cookies = self.cookies

        self.response = self.ssl_session.patch(
            url=self.base_url + path,
            headers=headers,
            cookies=cookies,
            params=params,
            data=data,
            verify=self.switch.netmiko_profile.verify_hostkey,
            timeout=settings.REST_CLIENT_TIMEOUT,
        )
        if not message:
            message = "_PATCH() Call"
        debug_response(response=self.response, message=message)
        self.response.raise_for_status()

        # no errors
        return self.response.status_code in (200, 204)

    def _delete(
        self, path: str, params: dict | None = None, data: dict | None = None, headers: dict | None = None, cookies: dict | None = None, message: str = ""
    ):
        """DELETE a specific REST endpoint and return JSON response.
        will raise exception on error

        Args:
            path (str) - API path (ie withouth host url)
            params (dict) - query string parameters, as string or dict if multiple.
            data (dict) - body data as json-encoded dict, if any.
            headers (dict) - HTTPS headers to override default headers from login.
            cookies (dict) - cookied to add to the request. If not set, will use self.cookies (if set)
            message (str) - debug message added to debug_reponse()

        Note that params, data and headers can be passed to the request library as is!

        Returns:
            (bool) - True on success, False on failure. HTTP status code is in self.response.status_code, if needed.
        """
        dprint("RESTConnector.delete()")

        if not headers:
            # set to default
            headers = self.headers
        if not cookies:
            cookies = self.cookies

        self.response = self.ssl_session.delete(
            url=self.base_url + path,
            headers=headers,
            cookies=cookies,
            params=params,
            data=data,
            verify=self.switch.netmiko_profile.verify_hostkey,
            timeout=settings.REST_CLIENT_TIMEOUT,
        )
        if not message:
            message = "_DELETE() Call"
        debug_response(response=self.response, message=message)
        self.response.raise_for_status()

        # no errors
        return self.response.status_code in (200, 204)
