"""Tests for the Touchstone reader.

Each malformed-input test corresponds to a behaviour of scikit-rf 2.3.0 that
was confirmed experimentally: the reader is permissive, and several of its
failure modes are silent. These tests pin the loud behaviour this toolkit
provides instead, and will fail if a future scikit-rf changes any of it.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest

from si_toolkit.errors import (
    MalformedTouchstoneError,
    TouchstoneNotFoundError,
    UnsupportedFormatError,
)
from si_toolkit.io.loader import load_network, load_networks
from tests.conftest import VALID_S2P, VALID_S2P_GHZ

Writer = Callable[[str, str], Path]

# --------------------------------------------------------------- happy path


def test_reads_a_two_port_file(s2p_path: Path) -> None:
    network = load_network(s2p_path)

    assert network.n_ports == 2
    assert network.label == "thru"
    assert network.path == s2p_path
    assert network.frequency.n_points == 3
    assert network.s(2, 1) == pytest.approx([0.90, 0.80, 0.70])
    assert network.s(1, 2) == pytest.approx([0.50, 0.40, 0.30])


def test_reads_a_one_port_file(s1p_path: Path) -> None:
    network = load_network(s1p_path)

    assert network.n_ports == 1
    assert network.s(1, 1) == pytest.approx([0.5, 0.5])


def test_reads_a_four_port_file(s4p_path: Path) -> None:
    network = load_network(s4p_path)

    assert network.n_ports == 4
    assert network.s_matrix.shape == (5, 4, 4)
    assert network.s(2, 1) == pytest.approx(0.9)
    assert network.s(3, 1) == pytest.approx(0.0)


def test_frequency_is_normalized_to_hertz(write_touchstone: Writer) -> None:
    """A sweep declared in GHz must come back in Hz, matching the Hz file exactly."""
    in_hz = load_network(write_touchstone("hz.s2p", VALID_S2P))
    in_ghz = load_network(write_touchstone("ghz.s2p", VALID_S2P_GHZ))

    assert in_ghz.frequency.hz == pytest.approx([1e9, 2e9, 3e9])
    assert in_ghz.frequency.matches(in_hz.frequency)


def test_magnitude_angle_format_is_converted_to_complex(write_touchstone: Writer) -> None:
    """A magnitude/angle file must yield the complex value the numbers describe."""
    path = write_touchstone(
        "ma.s2p",
        "# HZ S MA R 50\n1e9 0.5 90.0 0.8 -45.0 0.8 -45.0 0.5 0.0\n",
    )

    network = load_network(path)

    assert network.s(1, 1)[0] == pytest.approx(0.5j, abs=1e-12)
    assert network.s(2, 1)[0] == pytest.approx(0.8 * np.exp(-1j * np.pi / 4), abs=1e-12)


def test_label_can_be_overridden(s2p_path: Path) -> None:
    assert load_network(s2p_path, label="Reference build").label == "Reference build"


def test_a_file_may_carry_noise_data_without_tripping_the_record_check(
    write_touchstone: Writer,
) -> None:
    """Two-port noise rows have five fields and must not be counted as records."""
    path = write_touchstone(
        "with_noise.s2p",
        VALID_S2P + "! noise data follows\n1e9 1.2 0.5 20.0 0.4\n2e9 1.4 0.5 22.0 0.4\n",
    )

    assert load_network(path).frequency.n_points == 3


# ------------------------------------------------------------- file problems


def test_missing_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(TouchstoneNotFoundError, match="not found"):
        load_network(tmp_path / "absent.s2p")


def test_directory_is_not_a_file(tmp_path: Path) -> None:
    (tmp_path / "folder.s2p").mkdir()

    with pytest.raises(TouchstoneNotFoundError, match="not a regular file"):
        load_network(tmp_path / "folder.s2p")


def test_unknown_extension_is_rejected(write_touchstone: Writer) -> None:
    path = write_touchstone("data.txt", VALID_S2P)

    with pytest.raises(UnsupportedFormatError, match=r"Touchstone version 1\.0 extension"):
        load_network(path)


def test_touchstone_v2_is_rejected_explicitly(write_touchstone: Writer) -> None:
    path = write_touchstone("data.ts", VALID_S2P)

    with pytest.raises(UnsupportedFormatError, match="version 2"):
        load_network(path)


def test_zero_port_extension_is_rejected(write_touchstone: Writer) -> None:
    path = write_touchstone("odd.s0p", VALID_S2P)

    with pytest.raises(UnsupportedFormatError, match="declares 0 ports"):
        load_network(path)


# -------------------------------------------------------- content problems


def test_missing_option_line_is_rejected(write_touchstone: Writer) -> None:
    """Without the option line scikit-rf would silently read hertz as gigahertz."""
    path = write_touchstone(
        "no_option.s2p",
        "1e9 0.1 0.0 0.9 0.0 0.9 0.0 0.1 0.0\n2e9 0.2 0.0 0.8 0.0 0.8 0.0 0.2 0.0\n",
    )

    with pytest.raises(MalformedTouchstoneError, match="option line"):
        load_network(path)


def test_header_without_data_is_rejected(write_touchstone: Writer) -> None:
    """scikit-rf returns an empty network here rather than raising."""
    path = write_touchstone("header_only.s2p", "! nothing but a header\n# HZ S RI R 50\n")

    with pytest.raises(MalformedTouchstoneError, match="no frequency data"):
        load_network(path)


def test_discarded_rows_are_reported(write_touchstone: Writer) -> None:
    """scikit-rf drops non-monotonic rows silently; the loss must be surfaced."""
    path = write_touchstone(
        "nonmono.s2p",
        "# HZ S RI R 50\n"
        "2e9 0.1 0.0 0.9 0.0 0.9 0.0 0.1 0.0\n"
        "1e9 0.2 0.0 0.8 0.0 0.8 0.0 0.2 0.0\n",
    )

    with pytest.raises(MalformedTouchstoneError, match="discarded"):
        load_network(path)


@pytest.mark.filterwarnings("ignore:Frequency values are not monotonously increasing")
def test_duplicated_frequency_is_rejected(write_touchstone: Writer) -> None:
    """scikit-rf warns here but keeps both points; the axis check must reject them."""
    path = write_touchstone(
        "duplicate.s2p",
        "# HZ S RI R 50\n"
        "1e9 0.1 0.0 0.9 0.0 0.9 0.0 0.1 0.0\n"
        "1e9 0.2 0.0 0.8 0.0 0.8 0.0 0.2 0.0\n",
    )

    with pytest.raises(MalformedTouchstoneError, match="strictly increasing"):
        load_network(path)


def test_negative_frequency_is_rejected(write_touchstone: Writer) -> None:
    path = write_touchstone(
        "negative.s2p",
        "# HZ S RI R 50\n"
        "-1e9 0.1 0.0 0.9 0.0 0.9 0.0 0.1 0.0\n"
        "2e9 0.2 0.0 0.8 0.0 0.8 0.0 0.2 0.0\n",
    )

    with pytest.raises(MalformedTouchstoneError, match="negative"):
        load_network(path)


def test_non_finite_values_are_rejected(write_touchstone: Writer) -> None:
    path = write_touchstone(
        "nan.s2p",
        "# HZ S RI R 50\n"
        "1e9 nan 0.0 0.9 0.0 0.9 0.0 0.1 0.0\n"
        "2e9 0.2 0.0 0.8 0.0 0.8 0.0 0.2 0.0\n",
    )

    with pytest.raises(MalformedTouchstoneError, match="non-finite"):
        load_network(path)


def test_unparsable_content_is_reported(write_touchstone: Writer) -> None:
    path = write_touchstone("junk.s2p", "# HZ S RI R 50\nthis is not data at all\n")

    with pytest.raises(MalformedTouchstoneError, match="could not parse"):
        load_network(path)


def test_row_with_missing_columns_is_reported(write_touchstone: Writer) -> None:
    path = write_touchstone("short.s2p", "# HZ S RI R 50\n1e9 0.1 0.0 0.9 0.0\n")

    with pytest.raises(MalformedTouchstoneError, match="could not parse"):
        load_network(path)


def test_empty_file_is_reported(write_touchstone: Writer) -> None:
    path = write_touchstone("empty.s2p", "")

    with pytest.raises(MalformedTouchstoneError):
        load_network(path)


# ------------------------------------------------------------- load_networks


def test_several_files_are_loaded_in_order(s2p_path: Path, s1p_path: Path) -> None:
    networks = load_networks([s2p_path, s1p_path])

    assert [n.label for n in networks] == ["thru", "load"]
    assert [n.n_ports for n in networks] == [2, 1]


def test_labels_are_applied_positionally(s2p_path: Path, s1p_path: Path) -> None:
    networks = load_networks([s2p_path, s1p_path], labels=["Reference", "Termination"])

    assert [n.label for n in networks] == ["Reference", "Termination"]


def test_label_count_must_match_path_count(s2p_path: Path, s1p_path: Path) -> None:
    with pytest.raises(ValueError, match="they must match"):
        load_networks([s2p_path, s1p_path], labels=["only one"])


def test_loading_fails_on_the_first_invalid_file(s2p_path: Path, tmp_path: Path) -> None:
    with pytest.raises(TouchstoneNotFoundError):
        load_networks([s2p_path, tmp_path / "absent.s2p"])
