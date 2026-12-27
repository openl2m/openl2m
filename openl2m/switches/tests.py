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
from django.test import SimpleTestCase

from switches.connect.classes import Interface, NeighborDevice


class NeighborDeviceTests(SimpleTestCase):
    """Check how interfaces store and retrieve neighbors."""

    def test_neighbor_index(self) -> None:
        """Use the same index for construction and lookup."""
        interface = Interface(key="1")
        neighbor = NeighborDevice(index="0.1.2")
        interface.add_neighbor(neighbor=neighbor)

        self.assertIs(interface.get_neighbor(index="0.1.2"), neighbor)
