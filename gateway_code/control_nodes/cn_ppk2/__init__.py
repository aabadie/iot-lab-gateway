# -*- coding:utf-8 -*-

# This file is a part of IoT-LAB gateway_code
# Copyright (C) 2015 INRIA (Contact: admin@iot-lab.info)
# Contributor(s) : see AUTHORS file
#
# This software is governed by the CeCILL license under French law
# and abiding by the rules of distribution of free software.  You can  use,
# modify and/ or redistribute the software under the terms of the CeCILL
# license as circulated by CEA, CNRS and INRIA at the following URL
# http://www.cecill.info.
#
# As a counterpart to the access to the source code and  rights to copy,
# modify and redistribute granted by the license, users are provided only
# with a limited warranty  and the software's author,  the holder of the
# economic rights,  and the successive licensors  have only  limited
# liability.
#
# The fact that you are presently reading this means that you have had
# knowledge of the CeCILL license and that you accept its terms.


"""PPK2 control node: a Nordic Power Profiler Kit II powers and measures
the open node, the ppk2_control_node_serial measuring process drives it
with the commands of control_node_serial_interface (no OML)."""

import logging
import os

from gateway_code import config
from gateway_code.common import logger_call
from gateway_code.control_nodes.cn_iotlab import cn_interface, cn_protocol
from gateway_code.nodes import ControlNodeBase

LOGGER = logging.getLogger("gateway_code")

PPK2_CONTROL_NODE_SERIAL = "ppk2_control_node_serial"


class Ppk2Serial(cn_interface.ControlNodeSerial):
    """ppk2_control_node_serial process, the protocol of control_node_serial"""

    def __init__(self, tty, source_mv, pulse_line=None):
        super().__init__(tty)
        self.source_mv = source_mv
        self.pulse_line = pulse_line

    def _cn_interface_args(
        self, oml_xml_config=None, json_paths=None, socket_addr=None, stream_period_ms=0
    ):
        """Arguments of ppk2_control_node_serial: no OML

        >>> Ppk2Serial("/dev/tty", 3000, 17)._cn_interface_args(
        ...     None, {"event": "e.jsonl"}, "127.0.0.1:24224", 1000)
        ... # doctest: +NORMALIZE_WHITESPACE
        ['ppk2_control_node_serial', '-t', '/dev/tty', '--mv', '3000',
         '--pulse-line', '17', '-j', 'event=e.jsonl',
         '-s', '127.0.0.1:24224', '-p', '1000']
        """
        args = [PPK2_CONTROL_NODE_SERIAL, "-t", self.tty, "--mv", str(self.source_mv)]
        if self.pulse_line is not None:
            args += ["--pulse-line", str(self.pulse_line)]
        for stream, path in sorted((json_paths or {}).items()):
            args += ["-j", f"{stream}={path}"]
        if socket_addr is not None:
            args += ["-s", socket_addr]
            if stream_period_ms:
                args += ["-p", str(stream_period_ms)]
        if self.measures_debug is not None:
            args += ["-d"]
        return args


class ControlNodePpk2(ControlNodeBase):
    """PPK2 control node: open node power on the PPK2 source output,
    consumption and the events of its logic inputs D0 to D6. D7 receives
    the pulse of the gateway (one per second) dating the samples."""

    TYPE = "ppk2"
    TTY = "/dev/iotlab/ttyCN_PPK2"
    # Source voltage, the VDD of the board (no choice for the users)
    SOURCE_MV = 3000
    # GPIO line of the gateway wired to D7, conf/ppk2_pulse_line
    PULSE_LINE = 17
    GPIO_EVENTS_LINES = tuple(range(7))
    FEATURES = ["open_node_power", "consumption"]

    def __init__(self, node_id, default_profile):
        self.node_id = node_id
        self.default_profile = default_profile
        self.profile = self.default_profile
        self.open_node_state = "stop"
        source_mv = int(config.read_config("ppk2_source_mv", self.SOURCE_MV))
        pulse_line = config.read_config("ppk2_pulse_line", self.PULSE_LINE)
        pulse_line = None if str(pulse_line) == "none" else int(pulse_line)
        self.cn_serial = Ppk2Serial(self.TTY, source_mv, pulse_line)
        self.protocol = cn_protocol.Protocol(self.cn_serial.send_command)

    @property
    def programmer(self):
        """The open node is flashed through its own probe"""
        return None

    @staticmethod
    @logger_call("Control node: Setup")
    def setup():
        """Nothing to flash on the PPK2"""
        return 0

    @logger_call("Control node: start of the PPK2 measuring process")
    def start(self, exp_id, exp_files=None, socket_addr=None, stream_period_ms=0):
        """Start the measuring process, then the open node power"""
        json_paths = self.cn_serial.json_paths(exp_files)
        ret_val = self.cn_serial.start(None, json_paths, socket_addr, stream_period_ms)
        ret_val += self.open_start()
        return ret_val

    @logger_call("Control node: stop of the PPK2 measuring process")
    def stop(self):
        """Stop the open node power and the measuring process. The PPK2
        resets when its port closes: the source output stays off."""
        ret_val = self.open_stop()
        ret_val += self.cn_serial.stop()
        return ret_val

    @logger_call("Control node: start experiment")
    def start_experiment(self, profile):
        """Configure the experiment"""
        return self.configure_profile(profile)

    @logger_call("Control node: stop of the experiment")
    def stop_experiment(self):
        """Stop the measures, open node powered for the cleanup"""
        ret_val = self.configure_profile(None)
        ret_val += self.open_start()
        return ret_val

    @logger_call("Control node: autotest setup")
    def autotest_setup(self, measures_handler):
        """Measuring process with the measures on its debug output"""
        self.cn_serial.measures_debug = measures_handler
        return self.cn_serial.start()

    @logger_call("Control node: autotest teardown")
    def autotest_teardown(self, stop_on):
        """Stop the measuring process"""
        ret_val = 0
        if stop_on:
            ret_val += self.open_stop()
        self.cn_serial.stop()
        return ret_val

    @logger_call("Control node: profile configuration")
    def configure_profile(self, profile=None):
        """Open node power state and consumption measures of the profile"""
        self.profile = profile or self.default_profile
        ret_val = self.protocol.start_stop(self.open_node_state, "dc")
        ret_val += self.protocol.config_consumption(self.profile.consumption)
        return ret_val

    @logger_call("Control node: GPIO events configuration")
    def config_gpio_events(self, gpios):
        """Configure the events of the logic inputs D0 to D6, empty to stop"""
        if any(line not in self.GPIO_EVENTS_LINES for line in gpios):
            LOGGER.error("Invalid PPK2 logic inputs: %r", gpios)
            return 1
        return self.protocol.config_gpio(gpios)

    @logger_call("Control node: start power of open node")
    def open_start(self, power=None):  # pylint:disable=unused-argument
        """Open node power on (PPK2 source output)"""
        ret = self.protocol.start_stop("start", "dc")
        if ret == 0:
            self.open_node_state = "start"
        return ret

    @logger_call("Control node: stop power of open node")
    def open_stop(self, power=None):  # pylint:disable=unused-argument
        """Open node power off (PPK2 source output)"""
        ret = self.protocol.start_stop("stop", "dc")
        if ret == 0:
            self.open_node_state = "stop"
        return ret

    @logger_call("Control node: Flash")
    def flash(self, firmware_path=None, binary=False, offset=0):
        # pylint:disable=unused-argument
        """Nothing to flash on the PPK2"""
        return 0

    def status(self):
        """The PPK2 port is there"""
        if os.path.exists(self.TTY):
            return 0
        LOGGER.error("PPK2 not found: %s", self.TTY)
        return 1
