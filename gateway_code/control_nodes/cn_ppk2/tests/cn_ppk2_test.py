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


"""gateway_code.control_nodes.cn_ppk2 unit tests"""

# pylint:disable=protected-access

import mock
import pytest

from gateway_code.control_nodes.cn_ppk2 import ControlNodePpk2, Ppk2Serial
from gateway_code.profile import Consumption


class _Profile:  # pylint:disable=too-few-public-methods
    """Profile with a consumption"""

    def __init__(self, consumption=None):
        self.consumption = consumption
        self.power = "dc"


@pytest.fixture(name="cn")
def fixture_cn():
    """PPK2 control node with its commands answered by ACK"""
    with mock.patch("gateway_code.config.read_config", side_effect=lambda k, d=None: d):
        cn = ControlNodePpk2("nrf52840dk-1", _Profile())
    sent = []

    def send_command(cmd):
        sent.append(" ".join(cmd))
        return [cmd[0], "ACK"]

    cn.protocol.sender = send_command
    cn.sent = sent
    return cn


def test_args_defaults():
    """Default source and pulse line, no OML, no debug"""
    with mock.patch("gateway_code.config.read_config", side_effect=lambda k, d=None: d):
        cn = ControlNodePpk2("nrf52840dk-1", _Profile())
    args = cn.cn_serial._cn_interface_args(None, {}, None, 0)
    assert args == [
        "ppk2_control_node_serial",
        "-t",
        "/dev/iotlab/ttyCN_PPK2",
        "--mv",
        "3000",
        "--pulse-line",
        "17",
    ]


def test_args_config():
    """conf/ppk2_source_mv and conf/ppk2_pulse_line"""
    conf = {"ppk2_source_mv": "1800", "ppk2_pulse_line": "none"}
    with mock.patch(
        "gateway_code.config.read_config", side_effect=lambda k, d=None: conf.get(k, d)
    ):
        cn = ControlNodePpk2("nrf52840dk-1", _Profile())
    serial = cn.cn_serial
    serial.measures_debug = print
    args = serial._cn_interface_args(None, {"consumption": "c.jsonl"}, "h:1", 0)
    assert args == [
        "ppk2_control_node_serial",
        "-t",
        "/dev/iotlab/ttyCN_PPK2",
        "--mv",
        "1800",
        "-j",
        "consumption=c.jsonl",
        "-s",
        "h:1",
        "-d",
    ]
    assert isinstance(serial, Ppk2Serial)


def test_start_stop(cn):
    """Measuring process started without OML, power on then off"""
    exp_files = {
        "consumption": "c.oml",
        "jsonl_consumption": "c.jsonl",
        "jsonl_event": "e.jsonl",
    }
    with mock.patch.object(cn.cn_serial, "start", return_value=0) as start:
        assert cn.start(123, exp_files, "127.0.0.1:24224", 1000) == 0
    start.assert_called_with(
        None, {"consumption": "c.jsonl", "event": "e.jsonl"}, "127.0.0.1:24224", 1000
    )
    assert cn.open_node_state == "start"
    with mock.patch.object(cn.cn_serial, "stop", return_value=0) as stop:
        assert cn.stop() == 0
    stop.assert_called_once()
    assert cn.open_node_state == "stop"
    assert cn.sent == ["start dc", "stop dc"]


def test_experiment(cn):
    """Profile consumption on the PPK2, stopped at the end, node powered"""
    conso = Consumption("3.3V", "dc", 1100, 4, True, False, True)
    cn.open_node_state = "start"
    assert cn.start_experiment(_Profile(conso)) == 0
    assert cn.sent == [
        "start dc",
        "config_consumption_measure start 3.3V p 1 v 0 c 1 -p 1100 -a 4",
    ]
    del cn.sent[:]
    assert cn.stop_experiment() == 0
    assert cn.sent == ["start dc", "config_consumption_measure stop", "start dc"]


def test_gpio_events(cn):
    """D0 to D6 only"""
    assert cn.config_gpio_events([0, 6]) == 0
    assert cn.config_gpio_events([]) == 0
    assert cn.config_gpio_events([7]) == 1
    assert cn.sent == ["config_gpio start gpio0,gpio6", "config_gpio stop"]


def test_nothing_to_flash(cn):
    """No firmware, no programmer"""
    assert ControlNodePpk2.setup() == 0
    assert cn.flash() == 0
    assert cn.programmer is None


def test_status(cn):
    """Status from the udev name of the PPK2"""
    with mock.patch("os.path.exists", return_value=True):
        assert cn.status() == 0
    with mock.patch("os.path.exists", return_value=False):
        assert cn.status() == 1


def test_autotest(cn):
    """Measuring process with the debug measures"""
    handler = mock.Mock()
    with mock.patch.object(cn.cn_serial, "start", return_value=0):
        assert cn.autotest_setup(handler) == 0
    assert cn.cn_serial.measures_debug is handler
    with mock.patch.object(cn.cn_serial, "stop", return_value=0):
        assert cn.autotest_teardown(True) == 0
    assert cn.sent == ["stop dc"]
